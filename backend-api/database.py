from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./nexora_voice.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class CallLog(Base):
    __tablename__ = "call_logs"

    id = Column(Integer, primary_key=True, index=True)
    room_name = Column(String, unique=True, index=True)
    contact_name = Column(String, default="Unknown")
    phone_number = Column(String, index=True)
    village_name = Column(String, default="")
    direction = Column(String, default="OUTBOUND")
    status = Column(String, default="QUEUED")       # QUEUED, DISPATCHED, COMPLETED, FAILED
    retry_count = Column(Integer, default=0)
    transcript = Column(Text, default="")
    ai_summary = Column(Text, default="")
    sentiment = Column(String, default="NEUTRAL")
    recording_file = Column(String, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

class SHGMeeting(Base):
    __tablename__ = "shg_meetings"

    id = Column(Integer, primary_key=True, index=True)
    booking_code = Column(String, unique=True, index=True)
    contact_name = Column(String)
    phone_number = Column(String)
    village_name = Column(String)
    shg_group_name = Column(String)
    preferred_date = Column(String)
    preferred_time = Column(String)
    participants_count = Column(String, default="Not specified")
    status = Column(String, default="CONFIRMED")
    created_at = Column(DateTime, default=datetime.utcnow)

def init_db():
    Base.metadata.create_all(bind=engine)
