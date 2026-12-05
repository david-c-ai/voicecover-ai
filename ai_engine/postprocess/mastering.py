"""Automated vocal mastering chain (HPF, compression, de-esser, reverb, LUFS normalization) & mixing."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfiltfilt

from ..audio_io import load_audio, save_wav
from ..config import get_ai_config


class ReverbPreset(str, Enum):
    DRY = "dry"
    STUDIO = "studio"
    KTV = "ktv"
    LIVEHOUSE = "livehouse"


def _highpass(audio: np.ndarray, sr: int, cutoff_hz: float = 80.0) -> np.ndarray:
    sos = butter(2, cutoff_hz, btype="highpass", fs=sr, output="sos")
    return sosfiltfilt(sos, audio).astype(np.float32)


def _soft_compressor(audio: np.ndarray, threshold: float = 0.35, ratio: float = 3.0) -> np.ndarray:
    abs_x = np.abs(audio)
    over = np.maximum(0.0, abs_x - threshold)
    gain_num = threshold + over / ratio
    gain = np.where(abs_x > threshold, gain_num / (abs_x + 1e-7), 1.0)
    return (audio * gain).astype(np.float32)


def _de_esser(audio: np.ndarray, sr: int, reduction: float = 0.35) -> np.ndarray:
    """Attenuate harsh sibilance in 5.5kHz - 9.5kHz band."""
    nyq = sr * 0.5
    high = min(9500.0, nyq * 0.92)
    low = min(5500.0, high * 0.65)
    sos = butter(2, [low, high], btype="bandpass", fs=sr, output="sos")
    sibilant = sosfiltfilt(sos, audio).astype(np.float32)
    env = np.abs(sibilant)
    thresh = float(np.percentile(env, 92)) + 1e-5
    excess = np.where(env > thresh, (env - thresh) / (env + 1e-6), 0.0)
    return (audio - sibilant * excess * reduction).astype(np.float32)


def _make_reverb_ir(sr: int, rt60: float, wet: float, seed: int = 42) -> tuple[np.ndarray, float]:
    length = max(128, int(sr * rt60))
    rng = np.random.default_rng(seed)
    t = np.linspace(0.0, rt60, length, dtype=np.float32)
    decay = np.exp(-6.9078 * t / max(rt60, 0.05))
    noise = rng.standard_normal(length).astype(np.float32)
    ir = noise * decay
    # Low-pass damp the reverb tail for warm studio decay
    sos = butter(2, min(6000.0, sr * 0.42), btype="lowpass", fs=sr, output="sos")
    ir = sosfiltfilt(sos, ir).astype(np.float32)
    ir /= np.sqrt(np.sum(ir * ir)) + 1e-6
    return ir, wet


def _apply_reverb(audio: np.ndarray, sr: int, preset: ReverbPreset) -> np.ndarray:
    params = {
        ReverbPreset.DRY: (0.0, 0.0),
        ReverbPreset.STUDIO: (0.45, 0.16),
        ReverbPreset.KTV: (0.95, 0.28),
        ReverbPreset.LIVEHOUSE: (1.35, 0.34),
    }
    rt60, wet = params.get(preset, (0.45, 0.16))
    if wet <= 0.0 or rt60 <= 0.0:
        return audio
    ir, mix = _make_reverb_ir(sr, rt60=rt60, wet=wet)
    wet_sig = fftconvolve(audio, ir, mode="full")[: len(audio)]
    return ((1.0 - mix) * audio + mix * wet_sig).astype(np.float32)


def _normalize_rms(audio: np.ndarray, target_dbfs: float = -16.0) -> np.ndarray:
    rms = float(np.sqrt(np.mean(audio * audio)) + 1e-7)
    target_rms = 10.0 ** (target_dbfs / 20.0)
    scaled = audio * (target_rms / rms)
    peak = float(np.max(np.abs(scaled)) + 1e-7)
    if peak > 0.94:
        scaled = scaled * (0.94 / peak)
    return scaled.astype(np.float32)


def apply_vocal_mastering(
    vocal_audio: np.ndarray,
    sr: int = 44100,
    reverb: ReverbPreset = ReverbPreset.STUDIO,
) -> np.ndarray:
    """Run HPF -> Compressor -> De-Esser -> Reverb -> Loudness Normalization."""
    if vocal_audio.size < 64:
        return vocal_audio.astype(np.float32, copy=False)
    x = _highpass(vocal_audio, sr=sr, cutoff_hz=80.0)
    x = _soft_compressor(x, threshold=0.32, ratio=3.0)
    x = _de_esser(x, sr=sr, reduction=0.3)
    x = _apply_reverb(x, sr=sr, preset=reverb)
    x = _normalize_rms(x, target_dbfs=-15.5)
    return x


def mix_vocal_and_instrumental(
    vocal_path: Path,
    instrumental_path: Path,
    output_mix_path: Path,
    vocal_gain: float = 1.0,
    inst_gain: float = 0.85,
) -> Path:
    """Align and mix mastered AI vocal track with instrumental accompaniment."""
    cfg = get_ai_config()
    vocal, sr = load_audio(vocal_path, target_sr=cfg.sample_rate, mono=True, ffmpeg_bin=cfg.ffmpeg_bin)
    inst, _ = load_audio(instrumental_path, target_sr=cfg.sample_rate, mono=True, ffmpeg_bin=cfg.ffmpeg_bin)

    length = min(len(vocal), len(inst))
    if length == 0:
        mixed = vocal if len(vocal) > 0 else inst
    else:
        mixed = vocal[:length] * vocal_gain + inst[:length] * inst_gain

    mixed = _normalize_rms(mixed, target_dbfs=-14.0)
    return save_wav(output_mix_path, mixed, sr=sr)
