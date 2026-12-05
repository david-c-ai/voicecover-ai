"""Imperceptible spread-spectrum AI audio watermark for compliance & traceability."""

from __future__ import annotations

import hashlib
import numpy as np
from scipy.signal import butter, sosfiltfilt


def _watermark_pn_sequence(length: int, sr: int, secret_key: str) -> np.ndarray:
    seed_bytes = hashlib.sha256(secret_key.encode("utf-8")).digest()
    seed = int.from_bytes(seed_bytes[:8], "big")
    rng = np.random.default_rng(seed)
    raw = rng.choice([-1.0, 1.0], size=length).astype(np.float32)
    # Band-limit watermark into high-frequency 14.5kHz - 18.5kHz band (nearly inaudible to adults)
    low = min(14500.0, sr * 0.35)
    high = min(18500.0, sr * 0.45)
    sos = butter(4, [low, high], btype="bandpass", fs=sr, output="sos")
    shaped = sosfiltfilt(sos, raw).astype(np.float32)
    shaped /= np.sqrt(np.mean(shaped * shaped)) + 1e-7
    return shaped


def embed_watermark(
    audio: np.ndarray,
    sr: int = 44100,
    secret_key: str = "VOICECOVER_AI_SYNTH_V1",
    strength: float = 0.0035,
) -> np.ndarray:
    """Embed a low-energy high-band spread-spectrum watermark into AI-generated audio."""
    if audio.size < 2048:
        return audio.astype(np.float32, copy=False)
    pn = _watermark_pn_sequence(len(audio), sr=sr, secret_key=secret_key)
    out = np.clip(audio + pn * strength, -1.0, 1.0)
    return out.astype(np.float32)


def detect_watermark(
    audio: np.ndarray,
    sr: int = 44100,
    secret_key: str = "VOICECOVER_AI_SYNTH_V1",
    threshold: float = 6.0,
) -> tuple[bool, float]:
    """Return (is_watermarked, z_score) via bandwidth-normalized matched-filter correlation."""
    if audio.size < 2048:
        return False, 0.0
    pn = _watermark_pn_sequence(len(audio), sr=sr, secret_key=secret_key)
    low = min(14500.0, sr * 0.35)
    high = min(18500.0, sr * 0.45)
    sos = butter(4, [low, high], btype="bandpass", fs=sr, output="sos")
    band = sosfiltfilt(sos, audio.astype(np.float32)).astype(np.float32)
    band_rms = float(np.sqrt(np.mean(band * band)))
    if band_rms < 1e-4:
        return False, 0.0

    # Effective degrees of freedom for a band-limited signal of bandwidth (high - low)
    bw_ratio = max(1e-3, (high - low) / (sr * 0.5))
    effective_dof = float(len(audio)) * bw_ratio
    denom = float(np.linalg.norm(band) * np.linalg.norm(pn) + 1e-12)
    pearson_r = float(np.dot(band, pn)) / denom
    z_score = round(pearson_r * float(np.sqrt(effective_dof)), 2)
    return z_score >= threshold, z_score
