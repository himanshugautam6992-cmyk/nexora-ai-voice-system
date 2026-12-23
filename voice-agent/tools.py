import json
import os
from datetime import datetime
from pathlib import Path
import httpx

APPOINTMENTS_FILE = Path("./shg_meetings.json")
OPT_OUT_FILE = Path("./opt_out_list.json")
BACKEND_API_URL = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8000")

def _load_json(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []

def _save_json(path: Path, data: list[dict]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

def save_shg_meeting(
    contact_name: str,
    village_name: str,
    shg_group_name: str,
    preferred_date: str,
    preferred_time: str,
    participants_count: str = "Not specified",
    phone_number: str = "Unknown",
) -> str:
    """SHG village meeting ko local JSON aur FastAPI Dashboard DB dono mein save karta hai."""
    meetings = _load_json(APPOINTMENTS_FILE)
    meeting_id = f"SHG-{len(meetings) + 101}"
    
    record = {
        "meeting_id": meeting_id,
        "contact_name": contact_name,
        "village_name": village_name,
        "shg_group_name": shg_group_name,
        "preferred_date": preferred_date,
        "preferred_time": preferred_time,
        "participants_count": participants_count,
        "phone_number": phone_number,
        "status": "CONFIRMED",
        "created_at": datetime.now().isoformat(),
    }
    
    # 1. Local JSON backup save karein
    meetings.append(record)
    _save_json(APPOINTMENTS_FILE, meetings)

    # 2. FastAPI Dashboard Backend ko sync karein
    try:
        resp = httpx.post(
            f"{BACKEND_API_URL}/api/meetings",
            json={
                "contact_name": contact_name,
                "phone_number": phone_number,
                "village_name": village_name,
                "shg_group_name": shg_group_name,
                "preferred_date": preferred_date,
                "preferred_time": preferred_time,
                "participants_count": participants_count,
            },
            timeout=3.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            meeting_id = data.get("booking_code", meeting_id)
    except Exception:
        pass  # Agar backend server abhi band hai toh bhi local JSON save ho chuka hai

    return (
        f"Meeting register ho gayi hai. Booking ID {meeting_id} hai. "
        f"{contact_name} ji ke gaon {village_name} mein {preferred_date} ko {preferred_time} par meeting schedule kar di gayi hai."
    )

def register_opt_out(phone_number: str, reason: str = "Customer requested no further calls") -> str:
    """Agar customer mana kare ki dobara call na karein toh opt-out list mein save karta hai."""
    opt_outs = _load_json(OPT_OUT_FILE)
    opt_outs.append({
        "phone_number": phone_number,
        "reason": reason,
        "timestamp": datetime.now().isoformat(),
    })
    _save_json(OPT_OUT_FILE, opt_outs)
    return "Opt-out request record kar li gayi hai. Ab dobara call nahi jayegi."

async def send_whatsapp_message(phone_number: str, message: str) -> str:
    """Meta WhatsApp Cloud API ke zariye confirmation bhejta hai."""
    wa_token = os.getenv("WHATSAPP_ACCESS_TOKEN")
    wa_phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")

    if not wa_token or not wa_phone_id or phone_number == "Unknown":
        print(f"\n[WHATSAPP LOG] To: {phone_number} | Msg: {message}\n")
        return "WhatsApp confirmation log mein save kar di gayi hai."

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
        if resp.status_code == 200:
            return "WhatsApp par confirmation message bhej diya gaya hai."
        return "Meeting save ho gayi hai, lekin WhatsApp message pending hai."
