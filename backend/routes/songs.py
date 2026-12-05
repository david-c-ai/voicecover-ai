"""Song catalog, vocal-range matching recommendations & local song import APIs."""

from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.audio_io import get_duration_sec, load_audio
from ai_engine.config import get_ai_config
from ai_engine.quality import (
    analyze_voice_recording,
    compute_vocal_match_score,
    recommend_pitch_shift,
)
from ai_engine.separator import get_separator

from ..config import get_settings
from ..database import SongTrack, VoiceProfile, get_db
from ..schemas import LyricLine, SongTrackOut
from ..services.media import to_media_url

router = APIRouter(prefix="/api/v1/songs", tags=["Songs"])


def _serialize_song(song: SongTrack, voice: Optional[VoiceProfile] = None) -> SongTrackOut:
    lyrics_raw = json.loads(song.lyrics_json or "[]")
    lyrics = [LyricLine(time=float(item["time"]), text=str(item["text"])) for item in lyrics_raw]
    match_score = None
    rec_shift = None
    if voice is not None:
        match_score = compute_vocal_match_score(voice.f0_median_hz, song.orig_f0_median_hz)
        rec_shift = recommend_pitch_shift(voice.f0_median_hz, song.orig_f0_median_hz)

    return SongTrackOut(
        id=song.id,
        title=song.title,
        artist=song.artist,
        genre=song.genre,
        language=song.language,
        source_type=song.source_type,
        duration_sec=song.duration_sec,
        chorus_start_sec=song.chorus_start_sec,
        chorus_end_sec=song.chorus_end_sec,
        orig_f0_median_hz=song.orig_f0_median_hz,
        vocal_range=song.vocal_range,
        lyrics=lyrics,
        full_mix_url=to_media_url(song.full_mix_path),
        orig_vocal_url=to_media_url(song.orig_vocal_path),
        instrumental_url=to_media_url(song.instrumental_path),
        match_score=match_score,
        recommended_pitch_shift=rec_shift,
    )


@router.get("", response_model=List[SongTrackOut])
def list_songs(
    recommended_for_voice: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[SongTrackOut]:
    voice = db.get(VoiceProfile, recommended_for_voice) if recommended_for_voice else None
    songs = db.scalars(select(SongTrack).order_by(SongTrack.created_at.desc())).all()
    items = [_serialize_song(s, voice=voice) for s in songs]
    if voice is not None:
        items.sort(key=lambda x: x.match_score or 0, reverse=True)
    return items


@router.get("/{song_id}", response_model=SongTrackOut)
def get_song(
    song_id: str,
    recommended_for_voice: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> SongTrackOut:
    song = db.get(SongTrack, song_id)
    if not song:
        raise HTTPException(status_code=404, detail="歌曲不存在")
    voice = db.get(VoiceProfile, recommended_for_voice) if recommended_for_voice else None
    return _serialize_song(song, voice=voice)


@router.post("/import", response_model=SongTrackOut)
async def import_local_song(
    file: UploadFile = File(...),
    title: str = Form("本地导入歌曲"),
    artist: str = Form("个人私有素材"),
    genre: str = Form("自定义"),
    db: Session = Depends(get_db),
) -> SongTrackOut:
    """Upload a personal audio file (MP3/WAV/M4A), run vocal/instrumental separation & F0 analysis."""
    settings = get_settings()
    ai_cfg = get_ai_config()
    song_id = f"upload_{uuid.uuid4().hex[:12]}"
    song_dir = settings.songs_dir / song_id
    song_dir.mkdir(parents=True, exist_ok=True)

    suffix = Path(file.filename or "song.wav").suffix or ".wav"
    full_path = song_dir / f"source{suffix}"

    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="上传的歌曲文件为空")
        full_path.write_bytes(content)

        separator = get_separator()
        sep_res = await asyncio.to_thread(separator.separate, full_path, song_dir)
        vocal_audio, sr = await asyncio.to_thread(
            load_audio, sep_res.vocal_path, ai_cfg.sample_rate, True, ai_cfg.ffmpeg_bin
        )
        duration = int(round(get_duration_sec(vocal_audio, sr)))
        report = await asyncio.to_thread(analyze_voice_recording, vocal_audio, sr, 0.5)
    except HTTPException:
        shutil.rmtree(song_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(song_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"歌曲分离失败: {exc}") from exc

    chorus_start = min(max(0, duration // 4), max(0, duration - 30)) if duration > 35 else 0
    chorus_end = min(duration, chorus_start + 30)

    song = SongTrack(
        id=song_id,
        title=title.strip() or Path(file.filename or "本地歌曲").stem,
        artist=artist.strip() or "个人私有素材",
        genre=genre.strip() or "自定义",
        language="自定义",
        source_type="user_upload",
        duration_sec=max(1, duration),
        chorus_start_sec=chorus_start,
        chorus_end_sec=max(1, chorus_end),
        orig_f0_median_hz=report.f0_median_hz,
        vocal_range=report.vocal_range,
        lyrics_json=json.dumps([{"time": 0.0, "text": "个人导入音频 · 仅本人私有试听"}], ensure_ascii=False),
        orig_vocal_path=str(sep_res.vocal_path),
        instrumental_path=str(sep_res.instrumental_path),
        full_mix_path=str(full_path),
    )
    db.add(song)
    db.commit()
    db.refresh(song)
    return _serialize_song(song)
