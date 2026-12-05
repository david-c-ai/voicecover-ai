"""Async background job execution & real-time WebSocket progress broadcasting."""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Set

from ai_engine.audio_io import load_audio, save_wav, slice_audio
from ai_engine.config import get_ai_config
from ai_engine.postprocess import (
    ReverbPreset,
    apply_vocal_mastering,
    embed_watermark,
    mix_vocal_and_instrumental,
)
from ai_engine.svc_finetune import RVCFineTuneAdapter
from ai_engine.svc_zeroshot import ConversionConfig, get_svc_engine

from ..config import get_settings
from ..database import CoverJob, SongTrack, VoiceProfile, get_session_factory
from .media import to_media_url

logger = logging.getLogger(__name__)


class JobBroker:
    """In-process pub/sub broker streaming cover/training job progress over WebSockets."""

    def __init__(self) -> None:
        self._subscribers: Dict[str, Set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, job_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers[job_id].add(q)
        return q

    def unsubscribe(self, job_id: str, q: asyncio.Queue) -> None:
        self._subscribers[job_id].discard(q)
        if not self._subscribers[job_id]:
            self._subscribers.pop(job_id, None)

    async def publish(self, job_id: str, payload: Dict[str, Any]) -> None:
        for q in list(self._subscribers.get(job_id, ())):
            await q.put(payload)


broker = JobBroker()


def _update_cover_job(
    job_id: str,
    *,
    status: str | None = None,
    stage_message: str | None = None,
    progress_pct: int | None = None,
    engine_used: str | None = None,
    ai_vocal_path: str | None = None,
    orig_vocal_path: str | None = None,
    instrumental_path: str | None = None,
    mixed_audio_path: str | None = None,
    error_message: str | None = None,
) -> Dict[str, Any]:
    factory = get_session_factory()
    with factory() as db:
        job = db.get(CoverJob, job_id)
        if not job:
            return {}
        if status is not None:
            job.status = status
        if stage_message is not None:
            job.stage_message = stage_message
        if progress_pct is not None:
            job.progress_pct = progress_pct
        if engine_used is not None:
            job.engine_used = engine_used
        if ai_vocal_path is not None:
            job.ai_vocal_path = ai_vocal_path
        if orig_vocal_path is not None:
            job.orig_vocal_path = orig_vocal_path
        if instrumental_path is not None:
            job.instrumental_path = instrumental_path
        if mixed_audio_path is not None:
            job.mixed_audio_path = mixed_audio_path
        if error_message is not None:
            job.error_message = error_message
        db.commit()
        db.refresh(job)
        return {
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


def _execute_cover_pipeline_sync(job_id: str) -> Dict[str, Any]:
    """Run synchronous DSP/GPU vocal conversion, mastering, watermarking & mixing."""
    settings = get_settings()
    ai_cfg = get_ai_config()
    factory = get_session_factory()

    with factory() as db:
        job = db.get(CoverJob, job_id)
        if not job:
            raise ValueError(f"CoverJob {job_id} not found")
        voice = db.get(VoiceProfile, job.voice_profile_id)
        song = db.get(SongTrack, job.song_track_id)
        if not voice or not song:
            raise ValueError("Associated VoiceProfile or SongTrack no longer exists")

        timbre_env = json.loads(voice.timbre_envelope_json or "[]")
        rec_path = Path(voice.recording_path) if voice.recording_path else None
        orig_vocal_src = Path(song.orig_vocal_path)
        inst_src = Path(song.instrumental_path)
        scope = job.job_scope
        c_start = song.chorus_start_sec
        c_end = song.chorus_end_sec
        pitch_shift = job.pitch_shift_semitones
        reverb_name = job.reverb_preset

    job_dir = settings.covers_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # 1. Prepare target slice (chorus preview vs full song)
    orig_vocal_audio, sr = load_audio(orig_vocal_src, target_sr=ai_cfg.sample_rate, mono=True, ffmpeg_bin=ai_cfg.ffmpeg_bin)
    inst_audio, _ = load_audio(inst_src, target_sr=ai_cfg.sample_rate, mono=True, ffmpeg_bin=ai_cfg.ffmpeg_bin)
    if scope == "chorus_preview" and c_end > c_start:
        orig_vocal_audio = slice_audio(orig_vocal_audio, sr, c_start, c_end)
        inst_audio = slice_audio(inst_audio, sr, c_start, c_end)

    sliced_orig_vocal = save_wav(job_dir / "orig_vocal.wav", orig_vocal_audio, sr=sr)
    sliced_inst = save_wav(job_dir / "instrumental.wav", inst_audio, sr=sr)

    # 2. Run SVC Engine
    raw_ai_vocal = job_dir / "ai_vocal_raw.wav"
    svc = get_svc_engine()
    ref_path = rec_path if (rec_path and rec_path.exists()) else sliced_orig_vocal
    res = svc.convert(
        source_vocal_path=sliced_orig_vocal,
        reference_voice_path=ref_path,
        output_vocal_path=raw_ai_vocal,
        config=ConversionConfig(
            pitch_shift_semitones=pitch_shift,
            target_timbre_envelope=timbre_env if len(timbre_env) == 128 else None,
        ),
    )

    # 3. Mastering + Imperceptible AI Watermark
    ai_audio, sr = load_audio(res.converted_vocal_path, target_sr=ai_cfg.sample_rate, mono=True, ffmpeg_bin=ai_cfg.ffmpeg_bin)
    try:
        preset = ReverbPreset(reverb_name)
    except ValueError:
        preset = ReverbPreset.STUDIO

    mastered = apply_vocal_mastering(ai_audio, sr=sr, reverb=preset)
    if ai_cfg.enable_watermark:
        mastered = embed_watermark(mastered, sr=sr)

    final_ai_vocal = save_wav(job_dir / "ai_vocal.wav", mastered, sr=sr)
    final_mix = mix_vocal_and_instrumental(
        vocal_path=final_ai_vocal,
        instrumental_path=sliced_inst,
        output_mix_path=job_dir / "mixed_cover.wav",
    )

    # Clean up raw intermediate vocal
    raw_ai_vocal.unlink(missing_ok=True)

    return {
        "engine_used": res.engine_used,
        "ai_vocal_path": str(final_ai_vocal),
        "orig_vocal_path": str(sliced_orig_vocal),
        "instrumental_path": str(sliced_inst),
        "mixed_audio_path": str(final_mix),
    }


async def run_cover_job(job_id: str) -> None:
    """Async orchestrator updating DB state and pushing real-time WebSocket progress."""
    try:
        ev = _update_cover_job(job_id, status="separating", stage_message="正在加载伴奏与原唱干声特征...", progress_pct=20)
        await broker.publish(job_id, ev)

        ev = _update_cover_job(job_id, status="converting", stage_message="正在将你的声纹音色注入旋律...", progress_pct=55)
        await broker.publish(job_id, ev)

        result = await asyncio.to_thread(_execute_cover_pipeline_sync, job_id)

        ev = _update_cover_job(job_id, status="mixing", stage_message="正在执行母带混音与隐形水印嵌入...", progress_pct=88)
        await broker.publish(job_id, ev)

        done_ev = _update_cover_job(
            job_id,
            status="completed",
            stage_message="AI 试唱合成完成，可随时切换原唱对比！",
            progress_pct=100,
            engine_used=result["engine_used"],
            ai_vocal_path=result["ai_vocal_path"],
            orig_vocal_path=result["orig_vocal_path"],
            instrumental_path=result["instrumental_path"],
            mixed_audio_path=result["mixed_audio_path"],
        )
        await broker.publish(job_id, done_ev)
    except Exception as exc:
        logger.exception("Cover job %s failed", job_id)
        fail_ev = _update_cover_job(
            job_id,
            status="failed",
            stage_message="合成任务失败",
            error_message=str(exc),
        )
        await broker.publish(job_id, fail_ev)


async def run_voice_finetune_job(voice_id: str, recording_path: Path, delete_raw_after: bool = False) -> None:
    """Async fine-tuning job for high-fidelity voice profile mode."""
    settings = get_settings()
    factory = get_session_factory()
    adapter = RVCFineTuneAdapter()

    try:
        result = await asyncio.to_thread(
            adapter.train,
            voice_id,
            recording_path,
            settings.voices_dir / voice_id,
        )
        with factory() as db:
            voice = db.get(VoiceProfile, voice_id)
            if voice:
                voice.status = "ready"
                voice.model_artifact_path = str(result.artifact_path)
                voice.f0_median_hz = result.f0_median_hz
                voice.vocal_range = result.vocal_range
                if delete_raw_after and recording_path.exists():
                    recording_path.unlink(missing_ok=True)
                    voice.recording_path = ""
                db.commit()
    except Exception:
        logger.exception("Fine-tune job failed for voice %s", voice_id)
        with factory() as db:
            voice = db.get(VoiceProfile, voice_id)
            if voice:
                voice.status = "failed"
                db.commit()
