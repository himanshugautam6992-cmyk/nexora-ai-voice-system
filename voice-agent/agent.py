import os
import json
import asyncio
from pathlib import Path
import httpx
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    Agent,
    AgentSession,
    AgentServer,
    TurnHandlingOptions,
    RunContext,
    BackgroundAudioPlayer,
    AudioConfig,
    BuiltinAudioClip,
    function_tool,
    cli,
)
from livekit.plugins import deepgram, openai, cartesia, silero

from prompts import (
    SYSTEM_PROMPT,
    AGENT_NAME,
    COMPANY_NAME,
    COMPANY_LOCATION,
)
from rag_engine import search_knowledge
from tools import (
    save_shg_meeting,
    register_opt_out,
    send_whatsapp_message,
)

load_dotenv(override=True)
server = AgentServer()
BACKEND_API_URL = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8000")
BASE_DIR = Path(__file__).resolve().parent
VOICE_CONFIG_FILE = BASE_DIR / "voice_config.json"

def get_required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value

def load_active_voice() -> dict:
    default_cfg = {
        "gender": "male",
        "agent_name": AGENT_NAME,
        "voice_id": "f786b574-daa5-4673-aa0c-cbe3e8534c02",
    }
    if VOICE_CONFIG_FILE.exists():
        try:
            return json.loads(VOICE_CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default_cfg

class CustomerSupportAgent(Agent):
    def __init__(self, dynamic_prompt: str = "", active_name: str = AGENT_NAME, gender: str = "male", caller_meta: dict = None) -> None:
        base_prompt = dynamic_prompt if dynamic_prompt else SYSTEM_PROMPT
        base_prompt = base_prompt.replace("Himanshu", active_name)
        caller_meta = caller_meta or {}

        gender_rule = (
            "Speak as a warm, natural Indian male coordinator (use 'bol raha hoon', 'sakta hoon')."
            if gender == "male"
            else "Speak as a warm, natural Indian female coordinator (use 'bol rahi hoon', 'sakti hoon')."
        )

        meta_context = ""
        if caller_meta.get("contact_name"):
            meta_context += f"\nAuthorized Contact Name: {caller_meta['contact_name']}"
        if caller_meta.get("phone_number"):
            meta_context += f"\nCaller Phone Number: {caller_meta['phone_number']}"
        if caller_meta.get("village"):
            meta_context += f"\nCaller Village: {caller_meta['village']}"

        instructions = base_prompt + f"""

ADDITIONAL AGENT CONFIGURATION
Your Name: {active_name}
Company Name: {COMPANY_NAME}
Company Location: {COMPANY_LOCATION}
Gender Style: {gender_rule}
{meta_context}

TOOL USAGE RULES:
1. If the caller shares their phone number or asks about an existing booking, call `check_caller_history` first.
2. Whenever a caller asks specific details about company policies, research details, or services, call `search_knowledge_base`.
3. When a caller agrees to schedule an SHG village meeting and provides their name, village name, preferred date, and preferred time, you MUST call `book_shg_meeting` to register it in the system before confirming.
4. If a caller explicitly requests not to receive further calls, call `mark_opt_out` immediately and politely end the call.
5. Keep every spoken reply short (1 to 2 sentences) with natural fillers and zero markdown symbols.
"""
        super().__init__(instructions=instructions)

    @function_tool()
    async def check_caller_history(self, context: RunContext, phone_number: str) -> str:
        """Caller ke phone number se unka purana record aur booked meeting check karne ke liye."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{BACKEND_API_URL}/api/caller-history/{phone_number}")
                if res.status_code == 200:
                    return res.json().get("message", "Koi purana record nahi mila.")
        except Exception:
            pass
        return "Caller history abhi check nahi ho paayi."

    @function_tool()
    async def search_knowledge_base(self, context: RunContext, query: str) -> str:
        """Company ke documents, research policies, aur FAQs search karne ke liye use karein."""
        return await asyncio.to_thread(search_knowledge, query)

    @function_tool()
    async def book_shg_meeting(
        self,
        context: RunContext,
        contact_name: str,
        village_name: str,
        shg_group_name: str,
        preferred_date: str,
        preferred_time: str,
        participants_count: str = "Not specified",
        phone_number: str = "Unknown",
    ) -> str:
        """SHG mahilaon ke saath gaon mein meeting schedule aur confirm karne ke liye."""
        booking_result = await asyncio.to_thread(
            save_shg_meeting,
            contact_name,
            village_name,
            shg_group_name,
            preferred_date,
            preferred_time,
            participants_count,
            phone_number,
        )
        wa_msg = (
            f"Namaste {contact_name} ji! {COMPANY_NAME} ki taraf se gaon {village_name} "
            f"({shg_group_name}) mein aapki meeting {preferred_date} ko {preferred_time} "
            f"par schedule ho gayi hai. Dhanyavaad!"
        )
        wa_status = await send_whatsapp_message(phone_number, wa_msg)
        return f"{booking_result} {wa_status}"

    @function_tool()
    async def mark_opt_out(
        self,
        context: RunContext,
        phone_number: str = "Unknown",
        reason: str = "Customer requested no further calls",
    ) -> str:
        """Jab customer mana kare ki unhe dobara call na ki jaye."""
        return await asyncio.to_thread(register_opt_out, phone_number, reason)

async def analyze_and_save_call(room_name: str, transcript_lines: list[str], groq_key: str):
    if not transcript_lines:
        return
    full_transcript = "\n".join(transcript_lines)
    summary = "Call completed."
    sentiment = "NEUTRAL"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(
                "https://groq.com",
                headers={"Authorization": f"Bearer {groq_key}"},
                json={
                    "model": "llama-3.1-8b-instant",
                    "messages": [
                        {
                            "role": "system",
                            "content": 'Analyze this call transcript and reply ONLY in valid JSON: {"summary": "2-line Hinglish summary", "sentiment": "POSITIVE or NEUTRAL or NEGATIVE"}',
                        },
                        {"role": "user", "content": full_transcript},
                    ],
                    "response_format": {"type": "json_object"},
                },
            )
            if res.status_code == 200:
                parsed = json.loads(res.json()["choices"][0]["message"]["content"])
                summary = parsed.get("summary", summary)
                sentiment = parsed.get("sentiment", sentiment).upper()
    except Exception as e:
        print(f"[POST-CALL ANALYSIS ERROR]: {e}")

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(
                f"{BACKEND_API_URL}/api/calls/complete",
                json={
                    "room_name": room_name,
                    "transcript": full_transcript,
                    "ai_summary": summary,
                    "sentiment": sentiment,
                    "recording_file": "",
                },
            )
    except Exception as e:
        print(f"[POST-CALL SAVE ERROR]: {e}")

@server.rtc_session(agent_name="sapiens-research-development")
async def entrypoint(ctx: agents.JobContext):
    groq_api_key = get_required_env("GROQ_API_KEY")
    get_required_env("DEEPGRAM_API_KEY")
    get_required_env("CARTESIA_API_KEY")

    voice_cfg = load_active_voice()
    active_gender = voice_cfg.get("gender", "male")
    active_name = voice_cfg.get("agent_name", AGENT_NAME)
    active_voice_id = voice_cfg.get("voice_id", "f786b574-daa5-4673-aa0c-cbe3e8534c02")

    caller_meta = {}
    if ctx.job and ctx.job.metadata:
        try:
            caller_meta = json.loads(ctx.job.metadata)
        except Exception:
            pass

    dynamic_prompt = ""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            p_res = await client.get(f"{BACKEND_API_URL}/api/config/prompt")
            if p_res.status_code == 200:
                dynamic_prompt = p_res.json().get("prompt", "")
    except Exception:
        pass

    await ctx.connect()
    transcript_history: list[str] = []

    session = AgentSession(
        vad=silero.VAD.load(),
        turn_handling=TurnHandlingOptions(
            turn_detection="vad",
            interruption={"mode": "vad", "min_words": 1},
        ),
        stt=deepgram.STT(model="nova-2", language="en-IN"),
        # Ultra-fast 200ms human-like response latency
        llm=openai.LLM(
            model="llama-3.1-8b-instant",
            base_url="https://groq.com",
            api_key=groq_api_key,
        ),
        tts=cartesia.TTS(
            model="sonic-3",
            voice=active_voice_id,
        ),
    )

    @session.on("conversation_item_added")
    def on_item(event):
        role = getattr(event.item, "role", "unknown")
        text = getattr(event.item, "text_content", "") or str(getattr(event.item, "content", ""))
        if text:
            label = "Customer" if role == "user" else active_name
            transcript_history.append(f"{label}: {text}")

    ctx.add_shutdown_callback(
        lambda: analyze_and_save_call(ctx.room.name, transcript_history, groq_api_key)
    )

    await session.start(
        room=ctx.room,
        agent=CustomerSupportAgent(
            dynamic_prompt=dynamic_prompt,
            active_name=active_name,
            gender=active_gender,
            caller_meta=caller_meta,
        ),
    )

    # Halka office background ambience (real office call feel ke liye)
    try:
        bg_audio = BackgroundAudioPlayer(
            ambient_sound=AudioConfig(BuiltinAudioClip.OFFICE_AMBIENCE, volume=0.08),
        )
        await bg_audio.start(room=ctx.room, agent_session=session)
    except Exception:
        pass

    target_name = caller_meta.get("contact_name", "")
    if active_gender == "female":
        greeting = (
            f"Namaste ji! Main {active_name} bol rahi hoon, "
            f"{COMPANY_NAME}, Lucknow se. "
            + (f"Kya meri baat {target_name} ji se ho rahi hai?" if target_name else "Ji, kya main aapka shubh naam jaan sakti hoon?")
        )
    else:
        greeting = (
            f"Namaste ji! Main {active_name} bol raha hoon, "
            f"{COMPANY_NAME}, Lucknow se. "
            + (f"Kya meri baat {target_name} ji se ho rahi hai?" if target_name else "Ji, kya main aapka shubh naam jaan sakta hoon?")
        )

    await session.say(greeting)

if __name__ == "__main__":
    cli.run_app(server)
