"""AI cover synthesis jobs, real-time WebSocket progress & watermark verification APIs."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.audio_io import load_audio
from ai_engine.config import get_ai_config
from ai_engine.postprocess import detect_watermark
from ai_engine.quality import recommend_pitch_shift

from ..database import CoverJob, SongTrack, VoiceProfile, get_db, get_session_factory
from ..schemas import CoverJobCreateIn, CoverJobOut, LyricLine, WatermarkVerifyOut
from ..services.job_manager import broker, run_cover_job
from ..services.media import to_media_url

router = APIRouter(tags=["Covers"])


def _serialize_job(job: CoverJob, db: Session) -> CoverJobOut:
    song = db.get(SongTrack, job.song_track_id)
    voice = db.get(VoiceProfile, job.voice_profile_id)
    lyrics_raw = json.loads(song.lyrics_json or "[]") if song else []
    lyrics = [LyricLine(time=float(i["time"]), text=str(i["text"])) for i in lyrics_raw]
    return CoverJobOut(
        id=job.id,
        voice_profile_id=job.voice_profile_id,
        song_track_id=job.song_track_id,
        song_title=song.title if song else None,
        voice_name=voice.name if voice else None,
        job_scope=job.job_scope,
        pitch_shift_semitones=job.pitch_shift_semitones,
        reverb_preset=job.reverb_preset,
        status=job.status,
        stage_message=job.stage_message,
        progress_pct=job.progress_pct,
        engine_used=job.engine_used,
        watermarked=job.watermarked,
        ai_vocal_url=to_media_url(job.ai_vocal_path),
        orig_vocal_url=to_media_url(job.orig_vocal_path),
        instrumental_url=to_media_url(job.instrumental_path),
        mixed_audio_url=to_media_url(job.mixed_audio_path),
        lyrics=lyrics,
        error_message=job.error_message,
        created_at=job.created_at,
    )


@router.post("/api/v1/covers", response_model=CoverJobOut)
async def create_cover_job(
    payload: CoverJobCreateIn,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> CoverJobOut:
    """Start an AI vocal replacement job (chorus preview or full song)."""
    voice = db.get(VoiceProfile, payload.voice_profile_id)
    if not voice:
        raise HTTPException(status_code=404, detail="指定的声纹档案不存在")
    song = db.get(SongTrack, payload.song_track_id)
    if not song:
        raise HTTPException(status_code=404, detail="指定的歌曲不存在")

    pitch_shift = (
        payload.pitch_shift_semitones
        if payload.pitch_shift_semitones is not None
        else recommend_pitch_shift(voice.f0_median_hz, song.orig_f0_median_hz)
    )

    job = CoverJob(
        voice_profile_id=voice.id,
        song_track_id=song.id,
        job_scope=payload.job_scope,
        pitch_shift_semitones=pitch_shift,
        reverb_preset=payload.reverb_preset,
        status="queued",
        stage_message="任务已排队，准备合成...",
        progress_pct=5,
        watermarked=get_ai_config().enable_watermark,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    background_tasks.add_task(run_cover_job, job.id)
    return _serialize_job(job, db)


@router.get("/api/v1/covers", response_model=List[CoverJobOut])
def list_cover_jobs(db: Session = Depends(get_db)) -> List[CoverJobOut]:
    jobs = db.scalars(select(CoverJob).order_by(CoverJob.created_at.desc()).limit(30)).all()
    return [_serialize_job(j, db) for j in jobs]


@router.get("/api/v1/covers/{job_id}", response_model=CoverJobOut)
def get_cover_job(job_id: str, db: Session = Depends(get_db)) -> CoverJobOut:
    job = db.get(CoverJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="合成任务不存在")
    return _serialize_job(job, db)


@router.post("/api/v1/covers/{job_id}/verify-watermark", response_model=WatermarkVerifyOut)
async def verify_cover_watermark(job_id: str, db: Session = Depends(get_db)) -> WatermarkVerifyOut:
    """Verify the imperceptible spread-spectrum AI watermark embedded in the generated vocal."""
    job = db.get(CoverJob, job_id)
    if not job or not job.ai_vocal_path or not Path(job.ai_vocal_path).exists():
        raise HTTPException(status_code=404, detail="成品人声音轨尚不可用")
    ai_cfg = get_ai_config()
    audio, sr = await asyncio.to_thread(
        load_audio, job.ai_vocal_path, ai_cfg.sample_rate, True, ai_cfg.ffmpeg_bin
    )
    detected, z_score = await asyncio.to_thread(detect_watermark, audio, sr)
    return WatermarkVerifyOut(
        job_id=job.id,
        watermarked=detected,
        z_score=z_score,
        notice="检测到 VoiceCover AI 隐形数字水印" if detected else "未检测到水印",
    )


@router.websocket("/api/v1/jobs/{job_id}/stream")
async def stream_job_progress(websocket: WebSocket, job_id: str) -> None:
    """Real-time WebSocket progress updates for cover synthesis jobs."""
    await websocket.accept()
    queue = broker.subscribe(job_id)
    try:
        # Send immediate current snapshot
        with get_session_factory()() as db:
            job = db.get(CoverJob, job_id)
            if not job:
                await websocket.send_json({"error": "job_not_found"})
                await websocket.close()
                return
            snapshot = {
                "job_id": job.id,
                "status": job.status,
                "stage_message": job.stage_message,
                "progress_pct": job.progress_pct,
                "engine_used": job.engine_used,
                "ai_vocal_url": to_media_url(job.ai_vocal_path),
                "orig_vocal_url": to_media_url(job.orig_vocal_path),
                "instrumental_url": to_media_url(job.instrumental_path),
                "mixed_audio_url": to_media_url(job.mixed_audio_path),
                "error_message": job.error_message,
            }
            await websocket.send_json(snapshot)
            if job.status in ("completed", "failed"):
                await websocket.close()
                return

        while True:
            event = await asyncio.wait_for(queue.get(), timeout=60.0)
            await websocket.send_json(event)
            if event.get("status") in ("completed", "failed"):
                await websocket.close()
                break
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        broker.unsubscribe(job_id, queue)
