"""SQLAlchemy database setup and ORM models."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Generator

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import get_settings


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex[:16]


class Base(DeclarativeBase):
    pass


class LivenessChallenge(Base):
    __tablename__ = "liveness_challenges"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    prompt_text: Mapped[str] = mapped_column(String(256), nullable=False)
    verification_code: Mapped[str] = mapped_column(String(16), nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class VoiceProfile(Base):
    __tablename__ = "voice_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="zero_shot")  # zero_shot | fine_tuned
    status: Mapped[str] = mapped_column(String(32), default="ready")  # uploading | training | ready | failed
    f0_median_hz: Mapped[float] = mapped_column(Float, default=196.0)
    f0_low_hz: Mapped[float] = mapped_column(Float, default=146.8)
    f0_high_hz: Mapped[float] = mapped_column(Float, default=293.7)
    vocal_range: Mapped[str] = mapped_column(String(32), default="D3 - D4")
    voice_register_tag: Mapped[str] = mapped_column(String(64), default="温暖男中音")
    snr_db: Mapped[float] = mapped_column(Float, default=20.0)
    active_voice_sec: Mapped[float] = mapped_column(Float, default=0.0)
    liveness_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    timbre_envelope_json: Mapped[str] = mapped_column(Text, default="[]")
    recording_path: Mapped[str] = mapped_column(String(512), default="")
    model_artifact_path: Mapped[str] = mapped_column(String(512), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SongTrack(Base):
    __tablename__ = "song_tracks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    artist: Mapped[str] = mapped_column(String(120), default="未知歌手")
    genre: Mapped[str] = mapped_column(String(64), default="流行")
    language: Mapped[str] = mapped_column(String(32), default="中文")
    source_type: Mapped[str] = mapped_column(String(32), default="official_catalog")  # official_catalog | user_upload
    duration_sec: Mapped[int] = mapped_column(Integer, default=0)
    chorus_start_sec: Mapped[int] = mapped_column(Integer, default=0)
    chorus_end_sec: Mapped[int] = mapped_column(Integer, default=30)
    orig_f0_median_hz: Mapped[float] = mapped_column(Float, default=220.0)
    vocal_range: Mapped[str] = mapped_column(String(32), default="E3 - E4")
    lyrics_json: Mapped[str] = mapped_column(Text, default="[]")
    orig_vocal_path: Mapped[str] = mapped_column(String(512), default="")
    instrumental_path: Mapped[str] = mapped_column(String(512), default="")
    full_mix_path: Mapped[str] = mapped_column(String(512), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class CoverJob(Base):
    __tablename__ = "cover_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    voice_profile_id: Mapped[str] = mapped_column(String(32), ForeignKey("voice_profiles.id", ondelete="CASCADE"))
    song_track_id: Mapped[str] = mapped_column(String(64), ForeignKey("song_tracks.id", ondelete="CASCADE"))
    job_scope: Mapped[str] = mapped_column(String(32), default="chorus_preview")  # chorus_preview | full_song
    pitch_shift_semitones: Mapped[int] = mapped_column(Integer, default=0)
    reverb_preset: Mapped[str] = mapped_column(String(32), default="studio")
    status: Mapped[str] = mapped_column(String(32), default="queued")
    stage_message: Mapped[str] = mapped_column(String(256), default="任务已排队")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    engine_used: Mapped[str] = mapped_column(String(64), default="")
    watermarked: Mapped[bool] = mapped_column(Boolean, default=True)
    ai_vocal_path: Mapped[str] = mapped_column(String(512), default="")
    orig_vocal_path: Mapped[str] = mapped_column(String(512), default="")
    instrumental_path: Mapped[str] = mapped_column(String(512), default="")
    mixed_audio_path: Mapped[str] = mapped_column(String(512), default="")
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


_engine = None
_SessionLocal = None


def init_db(database_url: str | None = None) -> None:
    global _engine, _SessionLocal
    url = database_url or get_settings().database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    _engine = create_engine(url, connect_args=connect_args, future=True)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=_engine)


def get_session_factory() -> sessionmaker:
    if _SessionLocal is None:
        init_db()
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
