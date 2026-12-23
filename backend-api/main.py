import os
import uuid
import io
import json
import asyncio
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
import httpx
import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, Depends, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session
from livekit import api

from database import SessionLocal, init_db, CallLog, SHGMeeting

load_dotenv()
init_db()

app = FastAPI(title="Nexora AI Voice Command Center API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

VOICE_AGENT_DIR = Path(__file__).resolve().parent.parent / "voice-agent"
DOCS_DIR = VOICE_AGENT_DIR / "docs"
RECORDINGS_DIR = VOICE_AGENT_DIR / "recordings"
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
PROMPT_OVERRIDE_FILE = VOICE_AGENT_DIR / "custom_prompt.txt"
VOICE_CONFIG_FILE = VOICE_AGENT_DIR / "voice_config.json"

app.mount("/recordings", StaticFiles(directory=str(RECORDINGS_DIR)), name="recordings")

VOICE_PRESETS = {
    "male": {
        "gender": "male",
        "agent_name": "Himanshu",
        "voice_id": "f786b574-daa5-4673-aa0c-cbe3e8534c02",
        "label": "Male (Himanshu - Natural Indian)",
    },
    "female": {
        "gender": "female",
        "agent_name": "Ananya",
        "voice_id": "3b554273-4299-48b9-9aaf-eefd438e3941",
        "label": "Female (Ananya - Warm Indian)",
    },
}

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ==========================================
# WHATSAPP REMINDER HELPER
# ==========================================
async def dispatch_whatsapp_reminder(phone_number: str, message: str) -> str:
    wa_token = os.getenv("WHATSAPP_ACCESS_TOKEN")
    wa_phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    if not wa_token or not wa_phone_id or not phone_number or phone_number == "Unknown":
        print(f"\n[24H WHATSAPP REMINDER LOG] To: {phone_number} | Msg: {message}\n")
        return "Reminder logged (Simulation mode)"

    url = f"https://facebook.com{wa_phone_id}/messages"
    headers = {"Authorization": f"Bearer {wa_token}", "Content-Type": "application/json"}
    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "text",
        "text": {"body": message},
    }
    async with httpx.AsyncClient() as client:
        resp = await client.post(url, json=payload, headers=headers)
        return "Sent via Meta WhatsApp API" if resp.status_code == 200 else "WhatsApp API pending"

# ==========================================
# BACKGROUND WORKERS (BULK DIALER + 24H REMINDERS)
# ==========================================
async def dispatch_livekit_call(call_obj: CallLog):
    lk_url = os.getenv("LIVEKIT_URL", "").replace("wss://", "https://")
    lk_api = api.LiveKitAPI(
        url=lk_url,
        api_key=os.getenv("LIVEKIT_API_KEY"),
        api_secret=os.getenv("LIVEKIT_API_SECRET"),
    )
    try:
        metadata = json.dumps({
            "contact_name": call_obj.contact_name,
            "phone_number": call_obj.phone_number,
            "village": call_obj.village_name,
        })
        await lk_api.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(
                agent_name="sapiens-research-development",
                room=call_obj.room_name,
                metadata=metadata,
            )
        )
        trunk_id = os.getenv("LIVEKIT_OUTBOUND_TRUNK_ID")
        if trunk_id and call_obj.phone_number.startswith("+"):
            await lk_api.sip.create_sip_participant(
                api.CreateSIPParticipantRequest(
                    sip_trunk_id=trunk_id,
                    sip_call_to=call_obj.phone_number,
                    room_name=call_obj.room_name,
                    participant_identity=f"caller-{call_obj.id}",
                    participant_name=call_obj.contact_name,
                )
            )
    finally:
        await lk_api.aclose()

async def bulk_queue_worker():
    while True:
        await asyncio.sleep(15)
        now_hour = datetime.now().hour
        if now_hour < 9 or now_hour >= 20:
            continue
        db = SessionLocal()
        try:
            queued_call = (
                db.query(CallLog)
                .filter(CallLog.status == "QUEUED", CallLog.retry_count < 2)
                .order_by(CallLog.id.asc())
                .first()
            )
            if queued_call:
                try:
                    await dispatch_livekit_call(queued_call)
                    queued_call.status = "DISPATCHED"
                except Exception as e:
                    print(f"[QUEUE DISPATCH ERROR]: {e}")
                    queued_call.retry_count += 1
                    if queued_call.retry_count >= 2:
                        queued_call.status = "FAILED"
                db.commit()
        finally:
            db.close()

async def daily_meeting_reminder_worker():
    """Har ghante check karta hai ki kal hone wali meetings ke liye WhatsApp reminder bhejna hai ya nahi."""
    sent_ids = set()
    while True:
        await asyncio.sleep(3600)
        tomorrow_str = (datetime.now() + timedelta(days=1)).strftime("%d/%m/%Y")
        db = SessionLocal()
        try:
            meetings = db.query(SHGMeeting).filter(SHGMeeting.status == "CONFIRMED").all()
            for m in meetings:
                if m.id not in sent_ids and (tomorrow_str in m.preferred_date or "kal" in m.preferred_date.lower()):
                    msg = (
                        f"Namaste {m.contact_name} ji! Sapiens Research Development, Lucknow se yaad dilana tha "
                        f"ki kal ({m.preferred_date}) {m.preferred_time} par aapke gaon {m.village_name} mein SHG meeting hai. Dhanyavaad!"
                    )
                    await dispatch_whatsapp_reminder(m.phone_number, msg)
                    sent_ids.add(m.id)
        finally:
            db.close()

@app.on_event("startup")
async def start_background_workers():
    asyncio.create_task(bulk_queue_worker())
    asyncio.create_task(daily_meeting_reminder_worker())

# ==========================================
# SCHEMAS & ENDPOINTS
# ==========================================
class OutboundCallRequest(BaseModel):
    contact_name: str
    phone_number: str
    village_name: str = ""

class CallCompleteRequest(BaseModel):
    room_name: str
    transcript: str
    ai_summary: str
    sentiment: str = "NEUTRAL"
    recording_file: str = ""

class MeetingCreateRequest(BaseModel):
    contact_name: str
    phone_number: str
    village_name: str
    shg_group_name: str
    preferred_date: str
    preferred_time: str
    participants_count: str = "Not specified"

class PromptUpdateRequest(BaseModel):
    prompt: str

class VoiceUpdateRequest(BaseModel):
    gender: str
    custom_voice_id: str = ""

@app.get("/api/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):
    return {
        "total_calls": db.query(CallLog).count(),
        "completed_calls": db.query(CallLog).filter(CallLog.status == "COMPLETED").count(),
        "queued_calls": db.query(CallLog).filter(CallLog.status == "QUEUED").count(),
        "total_meetings": db.query(SHGMeeting).count(),
        "positive_sentiment": db.query(CallLog).filter(CallLog.sentiment == "POSITIVE").count(),
    }

@app.get("/api/livekit/active-rooms")
async def get_active_rooms():
    """LiveKit Cloud par abhi chal rahe active call rooms dikhata hai."""
    lk_url = os.getenv("LIVEKIT_URL", "").replace("wss://", "https://")
    lk_api = api.LiveKitAPI(
        url=lk_url,
        api_key=os.getenv("LIVEKIT_API_KEY"),
        api_secret=os.getenv("LIVEKIT_API_SECRET"),
    )
    try:
        res = await lk_api.room.list_rooms(api.ListRoomsRequest())
        return [
            {
                "name": r.name,
                "num_participants": r.num_participants,
                "creation_time": r.creation_time,
            }
            for r in res.rooms
        ]
    except Exception:
        return []
    finally:
        await lk_api.aclose()

@app.post("/api/livekit/end-room/{room_name}")
async def force_end_room(room_name: str):
    """Kisi bhi chalti hui live call ko dashboard se turant end karta hai."""
    lk_url = os.getenv("LIVEKIT_URL", "").replace("wss://", "https://")
    lk_api = api.LiveKitAPI(
        url=lk_url,
        api_key=os.getenv("LIVEKIT_API_KEY"),
        api_secret=os.getenv("LIVEKIT_API_SECRET"),
    )
    try:
        await lk_api.room.delete_room(api.DeleteRoomRequest(room=room_name))
        return {"message": f"Call room {room_name} disconnected."}
    finally:
        await lk_api.aclose()

@app.get("/api/field-route")
def get_field_team_google_maps_route(db: Session = Depends(get_db)):
    """Lucknow office se saare booked gaon ka optimized Google Maps route URL banata hai."""
    meetings = db.query(SHGMeeting).filter(SHGMeeting.status == "CONFIRMED").all()
    villages = []
    for m in meetings:
        v = m.village_name.strip()
        if v and v.lower() not in [x.lower() for x in villages]:
            villages.append(f"{v}, Uttar Pradesh")

    if not villages:
        return {"url": "https://google.com", "stops": []}

    origin = urllib.parse.quote("Lucknow, Uttar Pradesh")
    destination = urllib.parse.quote(villages[-1])
    waypoints = "|".join(urllib.parse.quote(v) for v in villages[:-1])
    maps_url = f"https://google.com{origin}&destination={destination}"
    if waypoints:
        maps_url += f"&waypoints={waypoints}"

    return {"url": maps_url, "stops": villages}

@app.post("/api/meetings/{meeting_id}/remind")
async def send_manual_meeting_reminder(meeting_id: int, db: Session = Depends(get_db)):
    """Dashboard se ek click mein WhatsApp meeting reminder bhejta hai."""
    m = db.query(SHGMeeting).filter(SHGMeeting.id == meeting_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Meeting not found")
    msg = (
        f"Namaste {m.contact_name} ji! Sapiens Research Development, Lucknow ki taraf se reminder: "
        f"aapke gaon {m.village_name} ({m.shg_group_name}) mein meeting {m.preferred_date} ko {m.preferred_time} par fixed hai. Dhanyavaad!"
    )
    status = await dispatch_whatsapp_reminder(m.phone_number, msg)
    return {"message": f"WhatsApp reminder triggered for {m.contact_name} ({status})"}

@app.get("/api/livekit/test-token")
async def generate_browser_test_token():
    room_name = f"dashboard-test-{uuid.uuid4().hex[:6]}"
    api_key = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")
    lk_url = os.getenv("LIVEKIT_URL")

    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity("admin-tester")
        .with_name("Dashboard Admin")
        .with_grants(api.VideoGrants(room_join=True, room=room_name))
        .to_jwt()
    )

    http_url = lk_url.replace("wss://", "https://")
    lk_api = api.LiveKitAPI(url=http_url, api_key=api_key, api_secret=api_secret)
    try:
        await lk_api.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(
                agent_name="sapiens-research-development",
                room=room_name,
            )
        )
    finally:
        await lk_api.aclose()

    return {"token": token, "url": lk_url, "room_name": room_name}

@app.get("/api/caller-history/{phone_number}")
def get_caller_history(phone_number: str, db: Session = Depends(get_db)):
    clean_phone = phone_number.strip()
    meetings = db.query(SHGMeeting).filter(SHGMeeting.phone_number.contains(clean_phone[-10:])).all()
    calls = db.query(CallLog).filter(CallLog.phone_number.contains(clean_phone[-10:])).all()
    if not meetings and not calls:
        return {"found": False, "message": "New caller, koi purana record nahi hai."}
    latest_meeting = meetings[-1] if meetings else None
    summary = f"Returning caller ({calls[-1].contact_name if calls else 'Known'}). "
    if latest_meeting:
        summary += f"Inki meeting {latest_meeting.village_name} mein {latest_meeting.preferred_date} ko {latest_meeting.preferred_time} par pehle se scheduled hai (ID: {latest_meeting.booking_code})."
    return {"found": True, "message": summary}

@app.post("/api/calls/outbound")
async def trigger_outbound_call(req: OutboundCallRequest, db: Session = Depends(get_db)):
    room_name = f"call-{uuid.uuid4().hex[:8]}"
    new_call = CallLog(
        room_name=room_name,
        contact_name=req.contact_name,
        phone_number=req.phone_number,
        village_name=req.village_name,
        direction="OUTBOUND",
        status="DISPATCHED",
    )
    db.add(new_call)
    db.commit()
    db.refresh(new_call)
    await dispatch_livekit_call(new_call)
    return {"message": "Outbound call dispatched", "room_name": room_name, "call_id": new_call.id}

@app.post("/api/calls/complete")
def save_completed_call(req: CallCompleteRequest, db: Session = Depends(get_db)):
    call = db.query(CallLog).filter(CallLog.room_name == req.room_name).first()
    if not call:
        call = CallLog(
            room_name=req.room_name,
            contact_name="Dashboard / Inbound Caller",
            phone_number="Web/Inbound",
            direction="INBOUND",
        )
        db.add(call)
    call.status = "COMPLETED"
    call.transcript = req.transcript
    call.ai_summary = req.ai_summary
    call.sentiment = req.sentiment
    if req.recording_file:
        call.recording_file = req.recording_file
    db.commit()
    return {"status": "saved"}

@app.post("/api/calls/bulk-csv")
async def upload_bulk_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    contents = await file.read()
    if file.filename.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(contents))
    elif file.filename.endswith((".xls", ".xlsx")):
        df = pd.read_excel(io.BytesIO(contents))
    else:
        raise HTTPException(status_code=400, detail="Sirf CSV ya Excel file upload karein.")

    added = 0
    for _, row in df.iterrows():
        phone = str(row.get("phone_number", "")).strip()
        name = str(row.get("contact_name", "Unknown")).strip()
        village = str(row.get("village_name", "")).strip()
        if phone and phone != "nan":
            db.add(
                CallLog(
                    room_name=f"bulk-{uuid.uuid4().hex[:8]}",
                    contact_name=name,
                    phone_number=phone,
                    village_name=village,
                    direction="OUTBOUND",
                    status="QUEUED",
                )
            )
            added += 1
    db.commit()
    return {"message": f"{added} contacts queue mein add ho gaye!"}

@app.get("/api/calls")
def list_calls(db: Session = Depends(get_db)):
    return db.query(CallLog).order_by(CallLog.created_at.desc()).limit(100).all()

@app.get("/api/export/meetings")
def export_meetings_csv(db: Session = Depends(get_db)):
    meetings = db.query(SHGMeeting).all()
    rows = [
        {
            "Booking ID": m.booking_code,
            "Contact Name": m.contact_name,
            "Phone": m.phone_number,
            "Village": m.village_name,
            "SHG Group": m.shg_group_name,
            "Date": m.preferred_date,
            "Time": m.preferred_time,
            "Participants": m.participants_count,
            "Status": m.status,
        }
        for m in meetings
    ]
    df = pd.DataFrame(rows)
    stream = io.StringIO()
    df.to_csv(stream, index=False)
    return StreamingResponse(
        iter([stream.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=SHG_Meetings_Report.csv"},
    )

@app.get("/api/export/calls")
def export_calls_csv(db: Session = Depends(get_db)):
    calls = db.query(CallLog).all()
    rows = [
        {
            "Room": c.room_name,
            "Contact": c.contact_name,
            "Phone": c.phone_number,
            "Status": c.status,
            "Sentiment": c.sentiment,
            "AI Summary": c.ai_summary,
            "Transcript": c.transcript,
        }
        for c in calls
    ]
    df = pd.DataFrame(rows)
    stream = io.StringIO()
    df.to_csv(stream, index=False)
    return StreamingResponse(
        iter([stream.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=Call_Logs_Report.csv"},
    )

@app.post("/api/meetings")
def save_meeting_from_agent(req: MeetingCreateRequest, db: Session = Depends(get_db)):
    count = db.query(SHGMeeting).count()
    code = f"SHG-{count + 101}"
    meeting = SHGMeeting(
        booking_code=code,
        contact_name=req.contact_name,
        phone_number=req.phone_number,
        village_name=req.village_name,
        shg_group_name=req.shg_group_name,
        preferred_date=req.preferred_date,
        preferred_time=req.preferred_time,
        participants_count=req.participants_count,
    )
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return {"booking_code": code, "status": "CONFIRMED"}

@app.get("/api/meetings")
def list_meetings(db: Session = Depends(get_db)):
    return db.query(SHGMeeting).order_by(SHGMeeting.created_at.desc()).all()

@app.get("/api/config/prompt")
def get_agent_prompt():
    if PROMPT_OVERRIDE_FILE.exists():
        return {"prompt": PROMPT_OVERRIDE_FILE.read_text(encoding="utf-8")}
    return {"prompt": ""}

@app.post("/api/config/prompt")
def update_agent_prompt(req: PromptUpdateRequest):
    PROMPT_OVERRIDE_FILE.write_text(req.prompt, encoding="utf-8")
    return {"message": "Agent System Prompt live update ho gaya hai!"}

@app.get("/api/config/voice")
def get_voice_config():
    if VOICE_CONFIG_FILE.exists():
        try:
            return json.loads(VOICE_CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return VOICE_PRESETS["male"]

@app.post("/api/config/voice")
def update_voice_config(req: VoiceUpdateRequest):
    preset = VOICE_PRESETS.get(req.gender.lower(), VOICE_PRESETS["male"]).copy()
    if req.custom_voice_id.strip():
        preset["voice_id"] = req.custom_voice_id.strip()
    VOICE_CONFIG_FILE.write_text(json.dumps(preset, indent=2), encoding="utf-8")
    return {"message": f"Voice updated to {preset['label']}!", "config": preset}

@app.post("/api/knowledge/upload")
async def upload_knowledge_doc(file: UploadFile = File(...)):
    if not file.filename.endswith((".txt", ".pdf")):
        raise HTTPException(status_code=400, detail="Sirf .txt ya .pdf file upload karein.")
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    dest = DOCS_DIR / file.filename
    dest.write_bytes(await file.read())
    return {"message": f"'{file.filename}' upload ho gayi hai!"}
