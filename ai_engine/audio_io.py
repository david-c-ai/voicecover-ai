"""Audio I/O helpers supporting WAV natively and MP3/M4A/WebM/Opus/FLAC via FFmpeg."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Tuple

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly


def _to_float32(data: np.ndarray) -> np.ndarray:
    if data.dtype == np.float32:
        return data
    if data.dtype == np.float64:
        return data.astype(np.float32)
    if data.dtype == np.int16:
        return (data.astype(np.float32) / 32768.0).clip(-1.0, 1.0)
    if data.dtype == np.int32:
        return (data.astype(np.float32) / 2147483648.0).clip(-1.0, 1.0)
    if data.dtype == np.uint8:
        return ((data.astype(np.float32) - 128.0) / 128.0).clip(-1.0, 1.0)
    return data.astype(np.float32)


def resample_audio(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    if orig_sr == target_sr or audio.size == 0:
        return audio.astype(np.float32, copy=False)
    gcd = int(np.gcd(orig_sr, target_sr))
    up = target_sr // gcd
    down = orig_sr // gcd
    if audio.ndim == 1:
        return resample_poly(audio, up, down).astype(np.float32)
    channels = [resample_poly(audio[:, ch], up, down) for ch in range(audio.shape[1])]
    return np.stack(channels, axis=1).astype(np.float32)


def load_audio(
    path: str | Path,
    target_sr: int = 44100,
    mono: bool = True,
    ffmpeg_bin: str = "ffmpeg",
) -> Tuple[np.ndarray, int]:
    """Load audio from WAV or any FFmpeg-supported container into float32 numpy array."""
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"Audio file not found: {src}")

    if src.suffix.lower() == ".wav":
        try:
            sr, data = wavfile.read(str(src))
            audio = _to_float32(data)
            if mono and audio.ndim == 2:
                audio = audio.mean(axis=1)
            audio = resample_audio(audio, sr, target_sr)
            return audio.astype(np.float32, copy=False), target_sr
        except Exception:
            # Fall through to FFmpeg if WAV header is non-standard (e.g. extensible PCM)
            pass

    if shutil.which(ffmpeg_bin) is None:
        raise RuntimeError(
            f"Cannot decode non-WAV audio ({src.suffix}) because '{ffmpeg_bin}' is not installed."
        )

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-ar",
            str(target_sr),
            "-ac",
            "1" if mono else "2",
            "-c:a",
            "pcm_s16le",
            str(tmp_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg decode failed for {src.name}: {result.stderr.strip()}")
        sr, data = wavfile.read(str(tmp_path))
        audio = _to_float32(data)
        if mono and audio.ndim == 2:
            audio = audio.mean(axis=1)
        return audio.astype(np.float32, copy=False), sr
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def save_wav(path: str | Path, audio: np.ndarray, sr: int = 44100) -> Path:
    """Save float32 audio [-1, 1] as 16-bit PCM WAV."""
    dst = Path(path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(audio, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    wavfile.write(str(dst), sr, pcm16)
    return dst


def slice_audio(
    audio: np.ndarray,
    sr: int,
    start_sec: float = 0.0,
    end_sec: float | None = None,
) -> np.ndarray:
    start_idx = max(0, int(start_sec * sr))
    end_idx = audio.shape[0] if end_sec is None else min(audio.shape[0], int(end_sec * sr))
    if end_idx <= start_idx:
        return audio
    return audio[start_idx:end_idx]


def get_duration_sec(audio: np.ndarray, sr: int) -> float:
    return float(audio.shape[0]) / float(sr)
