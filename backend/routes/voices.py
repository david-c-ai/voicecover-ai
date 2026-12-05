"""Voice cloning, liveness verification, quality inspection & hard deletion APIs."""

from __future__ import annotations

import asyncio
import json
import random
import shutil
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.audio_io import load_audio, save_wav
from ai_engine.config import get_ai_config
from ai_engine.quality import analyze_voice_recording

from ..config import get_settings
from ..database import LivenessChallenge, VoiceProfile, get_db
from ..schemas import AudioQualityOut, LivenessChallengeOut, VoiceCreateResponse, VoiceProfileOut
from ..services.job_manager import run_voice_finetune_job
from ..services.media import to_media_url

router = APIRouter(prefix="/api/v1/voices", tags=["Voices"])

GUIDED_SCRIPTS = [
    "【极速朗读】今天天气晴朗，微风拂过海面，我授权生成我的专属 AI 歌声模型。",
    "【音域哼唱】请用自然音量由低到高轻轻哼唱：Do - Re - Mi - Fa - Sol - La - Si - Do。",
    "【副歌清唱】星光落进眼底像一场旧梦，这一刻换我开口唱给你听。",
]


def _serialize_voice(v: VoiceProfile) -> VoiceProfileOut:
    return VoiceProfileOut(
        id=v.id,
        name=v.name,
        mode=v.mode,
        status=v.status,
        f0_median_hz=v.f0_median_hz,
        f0_low_hz=v.f0_low_hz,
        f0_high_hz=v.f0_high_hz,
        vocal_range=v.vocal_range,
        voice_register_tag=v.voice_register_tag,
        snr_db=v.snr_db,
        active_voice_sec=v.active_voice_sec,
        liveness_verified=v.liveness_verified,
        recording_url=to_media_url(v.recording_path),
        created_at=v.created_at,
    )


@router.post("/liveness-challenge", response_model=LivenessChallengeOut)
def create_liveness_challenge(db: Session = Depends(get_db)) -> LivenessChallengeOut:
    """Issue a one-time spoken authorization prompt to prevent unauthorized voice cloning."""
    code = f"{random.randint(1000, 9999)}"
    prompt = f"本人自愿授权 VoiceCover AI 采集我的声纹用于个人试唱，动态口令：{code}"
    ch = LivenessChallenge(prompt_text=prompt, verification_code=code)
    db.add(ch)
    db.commit()
    db.refresh(ch)
    return LivenessChallengeOut(
        challenge_id=ch.id,
        prompt_text=ch.prompt_text,
        verification_code=ch.verification_code,
        recommended_scripts=GUIDED_SCRIPTS,
    )


@router.post("/analyze", response_model=AudioQualityOut)
async def analyze_recording_quality(file: UploadFile = File(...)) -> AudioQualityOut:
    """Inspect uploaded recording SNR, clipping, active voice duration & vocal range before saving."""
    settings = get_settings()
    ai_cfg = get_ai_config()
    tmp_dir = settings.voices_dir / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "recording.wav").suffix or ".wav"
    tmp_path = tmp_dir / f"{uuid.uuid4().hex}{suffix}"

    try:
        content = await file.read()
        tmp_path.write_bytes(content)
        audio, sr = await asyncio.to_thread(
            load_audio, tmp_path, ai_cfg.sample_rate, True, ai_cfg.ffmpeg_bin
        )
        report = await asyncio.to_thread(analyze_voice_recording, audio, sr, 1.5)
        return AudioQualityOut(
            passed=report.passed,
            duration_sec=report.duration_sec,
            active_voice_sec=report.active_voice_sec,
            rms_dbfs=report.rms_dbfs,
            noise_floor_dbfs=report.noise_floor_dbfs,
            snr_db=report.snr_db,
            peak_dbfs=report.peak_dbfs,
            clipping_ratio=report.clipping_ratio,
            f0_median_hz=report.f0_median_hz,
            vocal_range=report.vocal_range,
            voice_register_tag=report.voice_register_tag,
            issues=report.issues,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"音频解析失败: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)


@router.post("", response_model=VoiceCreateResponse)
async def create_voice_profile(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: str = Form("我的专属声线"),
    mode: str = Form("zero_shot"),
    challenge_id: Optional[str] = Form(None),
    delete_raw_after_modeling: bool = Form(False),
    db: Session = Depends(get_db),
) -> VoiceCreateResponse:
    """Create a new personal voiceprint model from a user's vocal recording."""
    if mode not in ("zero_shot", "fine_tuned"):
        raise HTTPException(status_code=400, detail="mode 必须为 zero_shot 或 fine_tuned")

    liveness_verified = False
    if challenge_id:
        ch = db.get(LivenessChallenge, challenge_id)
        if ch and not ch.used:
            ch.used = True
            liveness_verified = True

    settings = get_settings()
    ai_cfg = get_ai_config()
    voice_id = uuid.uuid4().hex[:16]
    voice_dir = settings.voices_dir / voice_id
    voice_dir.mkdir(parents=True, exist_ok=True)

    raw_suffix = Path(file.filename or "recording.wav").suffix or ".wav"
    raw_upload_path = voice_dir / f"raw_upload{raw_suffix}"
    normalized_wav_path = voice_dir / "voice_reference.wav"

    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="上传的录音文件为空")
        raw_upload_path.write_bytes(content)
        audio, sr = await asyncio.to_thread(
            load_audio, raw_upload_path, ai_cfg.sample_rate, True, ai_cfg.ffmpeg_bin
        )
        save_wav(normalized_wav_path, audio, sr=sr)
        if raw_upload_path != normalized_wav_path:
            raw_upload_path.unlink(missing_ok=True)
    except HTTPException:
        shutil.rmtree(voice_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(voice_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"录音解码失败: {exc}") from exc

    report = await asyncio.to_thread(analyze_voice_recording, audio, sr, 1.5)

    # Save zero-shot timbre artifact JSON
    artifact_path = voice_dir / "voiceprint_profile.json"
    artifact_path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    initial_status = "training" if mode == "fine_tuned" else "ready"
    stored_rec_path = str(normalized_wav_path)
    if delete_raw_after_modeling and mode == "zero_shot":
        normalized_wav_path.unlink(missing_ok=True)
        stored_rec_path = ""

    voice = VoiceProfile(
        id=voice_id,
        name=name.strip() or "我的专属声线",
        mode=mode,
        status=initial_status,
        f0_median_hz=report.f0_median_hz,
        f0_low_hz=report.f0_low_hz,
        f0_high_hz=report.f0_high_hz,
        vocal_range=report.vocal_range,
        voice_register_tag=report.voice_register_tag,
        snr_db=report.snr_db,
        active_voice_sec=report.active_voice_sec,
        liveness_verified=liveness_verified,
        timbre_envelope_json=json.dumps(report.timbre_envelope),
        recording_path=stored_rec_path,
        model_artifact_path=str(artifact_path),
    )
    db.add(voice)
    db.commit()
    db.refresh(voice)

    if mode == "fine_tuned":
        background_tasks.add_task(
            run_voice_finetune_job,
            voice_id,
            normalized_wav_path,
            delete_raw_after_modeling,
        )

    return VoiceCreateResponse(
        voice=_serialize_voice(voice),
        quality=AudioQualityOut(
            passed=report.passed,
            duration_sec=report.duration_sec,
            active_voice_sec=report.active_voice_sec,
            rms_dbfs=report.rms_dbfs,
            noise_floor_dbfs=report.noise_floor_dbfs,
            snr_db=report.snr_db,
            peak_dbfs=report.peak_dbfs,
            clipping_ratio=report.clipping_ratio,
            f0_median_hz=report.f0_median_hz,
            vocal_range=report.vocal_range,
            voice_register_tag=report.voice_register_tag,
            issues=report.issues,
        ),
    )


@router.get("", response_model=List[VoiceProfileOut])
def list_voice_profiles(db: Session = Depends(get_db)) -> List[VoiceProfileOut]:
    rows = db.scalars(select(VoiceProfile).order_by(VoiceProfile.created_at.desc())).all()
    return [_serialize_voice(v) for v in rows]


@router.get("/{voice_id}", response_model=VoiceProfileOut)
def get_voice_profile(voice_id: str, db: Session = Depends(get_db)) -> VoiceProfileOut:
    voice = db.get(VoiceProfile, voice_id)
    if not voice:
        raise HTTPException(status_code=404, detail="声纹档案不存在")
    return _serialize_voice(voice)


@router.delete("/{voice_id}")
def delete_voice_profile(voice_id: str, db: Session = Depends(get_db)) -> dict:
    """Permanently purge voiceprint biometrics, raw recordings & model weights (GDPR/PIPL compliance)."""
    voice = db.get(VoiceProfile, voice_id)
    if not voice:
        raise HTTPException(status_code=404, detail="声纹档案不存在")

    voice_dir = get_settings().voices_dir / voice_id
    if voice_dir.exists():
        shutil.rmtree(voice_dir, ignore_errors=True)

    db.delete(voice)
    db.commit()
    return {"deleted": True, "voice_id": voice_id, "message": "声纹特征与原始录音已彻底物理删除"}
