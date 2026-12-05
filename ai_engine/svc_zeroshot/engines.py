"""Zero-shot SVC: SpectralTimbreSVC (runnable anywhere) + Seed-VC GPU adapter."""

from __future__ import annotations

import json
import logging
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import numpy as np
from scipy.signal import istft, resample_poly, stft

from ..audio_io import load_audio, save_wav
from ..config import get_ai_config
from ..quality import extract_timbre_envelope

logger = logging.getLogger(__name__)


@dataclass
class ConversionConfig:
    pitch_shift_semitones: int = 0
    timbre_strength: float = 0.82
    target_timbre_envelope: Optional[List[float]] = None


@dataclass
class ConversionResult:
    converted_vocal_path: Path
    engine_used: str


def _phase_vocoder_time_stretch(audio: np.ndarray, rate: float, n_fft: int = 2048, hop: int = 512) -> np.ndarray:
    """Stretch or compress duration by `rate` without altering pitch."""
    if abs(rate - 1.0) < 1e-4 or audio.size < n_fft:
        return audio.astype(np.float32, copy=False)

    _, _, zxx = stft(audio, nperseg=n_fft, noverlap=n_fft - hop)
    n_bins, n_frames = zxx.shape
    time_steps = np.arange(0, n_frames - 1, rate)
    if time_steps.size < 2:
        return audio.astype(np.float32, copy=False)

    omega = 2.0 * np.pi * hop * np.arange(n_bins) / n_fft
    phase_acc = np.angle(zxx[:, 0])
    out = np.zeros((n_bins, len(time_steps)), dtype=np.complex64)

    for idx, t in enumerate(time_steps):
        i0 = int(np.floor(t))
        i1 = min(i0 + 1, n_frames - 1)
        frac = t - i0
        mag = (1.0 - frac) * np.abs(zxx[:, i0]) + frac * np.abs(zxx[:, i1])
        if idx > 0:
            dphi = np.angle(zxx[:, i1]) - np.angle(zxx[:, i0]) - omega
            dphi = dphi - 2.0 * np.pi * np.round(dphi / (2.0 * np.pi))
            phase_acc = phase_acc + omega + dphi
        out[:, idx] = mag * np.exp(1j * phase_acc)

    _, stretched = istft(out, nperseg=n_fft, noverlap=n_fft - hop)
    return stretched.astype(np.float32)


def pitch_shift_keep_duration(audio: np.ndarray, sr: int, semitones: int) -> np.ndarray:
    """Shift vocal pitch by `semitones` while preserving exact audio length for accompaniment sync."""
    if semitones == 0 or audio.size == 0:
        return audio.astype(np.float32, copy=False)

    factor = 2.0 ** (semitones / 12.0)
    # Time-stretch first, then resample back to original length
    stretched = _phase_vocoder_time_stretch(audio, rate=factor)
    orig_len = audio.shape[0]
    x_old = np.linspace(0.0, 1.0, len(stretched))
    x_new = np.linspace(0.0, 1.0, orig_len)
    shifted = np.interp(x_new, x_old, stretched).astype(np.float32)
    return shifted


class SVCEngine(ABC):
    @abstractmethod
    def convert(
        self,
        source_vocal_path: Path,
        reference_voice_path: Path,
        output_vocal_path: Path,
        config: ConversionConfig,
    ) -> ConversionResult:
        """Convert source singing vocal to match the reference speaker's voice timbre."""


class SpectralTimbreSVC(SVCEngine):
    """Lightweight DSP vocal timbre converter: pitch-shift + cepstral formant envelope transfer."""

    def convert(
        self,
        source_vocal_path: Path,
        reference_voice_path: Path,
        output_vocal_path: Path,
        config: ConversionConfig,
    ) -> ConversionResult:
        cfg = get_ai_config()
        src_audio, sr = load_audio(source_vocal_path, target_sr=cfg.sample_rate, mono=True, ffmpeg_bin=cfg.ffmpeg_bin)
        orig_len = len(src_audio)

        # 1. Pitch shift preserving exact timing
        shifted = pitch_shift_keep_duration(src_audio, sr=sr, semitones=config.pitch_shift_semitones)

        # 2. Compute source vs target vocal tract spectral envelopes
        src_env = np.asarray(extract_timbre_envelope(shifted, sr=sr, n_bins=128), dtype=np.float32)
        if config.target_timbre_envelope and len(config.target_timbre_envelope) == 128:
            tgt_env = np.asarray(config.target_timbre_envelope, dtype=np.float32)
        else:
            ref_audio, _ = load_audio(
                reference_voice_path, target_sr=cfg.sample_rate, mono=True, ffmpeg_bin=cfg.ffmpeg_bin
            )
            tgt_env = np.asarray(extract_timbre_envelope(ref_audio, sr=sr, n_bins=128), dtype=np.float32)

        # 3. Apply bounded smooth formant transfer in STFT domain
        n_fft = 2048
        _, _, zxx = stft(shifted, fs=sr, nperseg=n_fft, noverlap=1536)
        n_freq = zxx.shape[0]
        x_env = np.linspace(0.0, 1.0, len(src_env))
        x_freq = np.linspace(0.0, 1.0, n_freq)

        src_curve = np.interp(x_freq, x_env, src_env)
        tgt_curve = np.interp(x_freq, x_env, tgt_env)

        # Clamp log-ratio gain to avoid unnatural ringing (max ~ +/- 8 dB)
        delta_log = np.clip((tgt_curve - src_curve) * config.timbre_strength, -0.9, 0.9)
        gain_curve = np.exp(delta_log).astype(np.float32)[:, None]

        converted_stft = zxx * gain_curve
        _, converted = istft(converted_stft, fs=sr, nperseg=n_fft, noverlap=1536)
        converted = converted[:orig_len]

        # Match RMS energy back to source vocal so mixing balance stays consistent
        src_rms = float(np.sqrt(np.mean(src_audio * src_audio)) + 1e-6)
        cvt_rms = float(np.sqrt(np.mean(converted * converted)) + 1e-6)
        converted = (converted * (src_rms / cvt_rms)).astype(np.float32)
        peak = float(np.max(np.abs(converted)) + 1e-6)
        if peak > 0.95:
            converted = converted * (0.95 / peak)

        saved = save_wav(output_vocal_path, converted, sr=sr)
        return ConversionResult(converted_vocal_path=saved, engine_used="dsp_timbre_svc")


class SeedVCAdapter(SVCEngine):
    """Production GPU adapter for Seed-VC (Diffusion Transformer Zero-Shot Singing VC)."""

    def __init__(self, repo_dir: str = "") -> None:
        self.repo_dir = Path(repo_dir) if repo_dir else None
        self._fallback = SpectralTimbreSVC()

    def convert(
        self,
        source_vocal_path: Path,
        reference_voice_path: Path,
        output_vocal_path: Path,
        config: ConversionConfig,
    ) -> ConversionResult:
        if self.repo_dir and (self.repo_dir / "inference.py").exists():
            output_vocal_path.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                "python",
                str(self.repo_dir / "inference.py"),
                "--source",
                str(source_vocal_path),
                "--target",
                str(reference_voice_path),
                "--output",
                str(output_vocal_path.parent),
                "--f0-condition",
                "True",
                "--semi-tone-shift",
                str(config.pitch_shift_semitones),
                "--diffusion-steps",
                "25",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                candidates = sorted(
                    output_vocal_path.parent.glob("vc_*.wav"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                if candidates:
                    candidates[0].replace(output_vocal_path)
                    return ConversionResult(converted_vocal_path=output_vocal_path, engine_used="seed_vc_gpu")
            logger.warning("Seed-VC execution failed (%s); falling back to SpectralTimbreSVC.", proc.stderr[:200])
        else:
            logger.info("SEED_VC_REPO_DIR not configured; using SpectralTimbreSVC.")

        return self._fallback.convert(source_vocal_path, reference_voice_path, output_vocal_path, config)


def get_svc_engine(mode: str | None = None) -> SVCEngine:
    cfg = get_ai_config()
    selected = (mode or cfg.svc_engine_mode).lower()
    if selected == "seed_vc":
        return SeedVCAdapter(repo_dir=cfg.seed_vc_repo_dir)
    return SpectralTimbreSVC()
