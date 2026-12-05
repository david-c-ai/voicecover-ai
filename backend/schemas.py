"""Pydantic schemas for REST & WebSocket API contracts."""

from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class LivenessChallengeOut(BaseModel):
    challenge_id: str
    prompt_text: str
    verification_code: str
    recommended_scripts: List[str]


class AudioQualityOut(BaseModel):
    passed: bool
    duration_sec: float
    active_voice_sec: float
    rms_dbfs: float
    noise_floor_dbfs: float
    snr_db: float
    peak_dbfs: float
    clipping_ratio: float
    f0_median_hz: float
    vocal_range: str
    voice_register_tag: str
    issues: List[str]


class VoiceProfileOut(BaseModel):
    id: str
    name: str
    mode: str
    status: str
    f0_median_hz: float
    f0_low_hz: float
    f0_high_hz: float
    vocal_range: str
    voice_register_tag: str
    snr_db: float
    active_voice_sec: float
    liveness_verified: bool
    recording_url: Optional[str] = None
    created_at: dt.datetime


class VoiceCreateResponse(BaseModel):
    voice: VoiceProfileOut
    quality: AudioQualityOut


class LyricLine(BaseModel):
    time: float
    text: str


class SongTrackOut(BaseModel):
    id: str
    title: str
    artist: str
    genre: str
    language: str
    source_type: str
    duration_sec: int
    chorus_start_sec: int
    chorus_end_sec: int
    orig_f0_median_hz: float
    vocal_range: str
    lyrics: List[LyricLine] = Field(default_factory=list)
    full_mix_url: Optional[str] = None
    orig_vocal_url: Optional[str] = None
    instrumental_url: Optional[str] = None
    match_score: Optional[int] = None
    recommended_pitch_shift: Optional[int] = None


class CoverJobCreateIn(BaseModel):
    voice_profile_id: str
    song_track_id: str
    job_scope: str = Field(default="chorus_preview", pattern="^(chorus_preview|full_song)$")
    pitch_shift_semitones: Optional[int] = Field(default=None, ge=-6, le=6)
    reverb_preset: str = Field(default="studio", pattern="^(dry|studio|ktv|livehouse)$")


class CoverJobOut(BaseModel):
    id: str
    voice_profile_id: str
    song_track_id: str
    song_title: Optional[str] = None
    voice_name: Optional[str] = None
    job_scope: str
    pitch_shift_semitones: int
    reverb_preset: str
    status: str
    stage_message: str
    progress_pct: int
    engine_used: str
    watermarked: bool
    ai_generated_notice: str = "本音频由 VoiceCover AI 合成并嵌入隐形数字水印，仅供个人试听体验"
    ai_vocal_url: Optional[str] = None
    orig_vocal_url: Optional[str] = None
    instrumental_url: Optional[str] = None
    mixed_audio_url: Optional[str] = None
    lyrics: List[LyricLine] = Field(default_factory=list)
    error_message: str = ""
    created_at: dt.datetime


class WatermarkVerifyOut(BaseModel):
    job_id: str
    watermarked: bool
    z_score: float
    notice: str
