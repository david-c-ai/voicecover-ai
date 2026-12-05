"""Pluggable vocal separation: BS-RoFormer/Demucs GPU adapter + zero-dependency DSP separator."""

from __future__ import annotations

import logging
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt, stft, istft

from ..audio_io import load_audio, save_wav
from ..config import get_ai_config

logger = logging.getLogger(__name__)


@dataclass
class SeparationResult:
    vocal_path: Path
    instrumental_path: Path
    engine_used: str


class VocalSeparator(ABC):
    @abstractmethod
    def separate(self, input_audio_path: Path, output_dir: Path) -> SeparationResult:
        """Separate an input song into clean vocal & instrumental WAV files."""


class DSPVocalSeparator(VocalSeparator):
    """Fast CPU vocal separator using Mid/Side center extraction & vocal-band masking."""

    def separate(self, input_audio_path: Path, output_dir: Path) -> SeparationResult:
        cfg = get_ai_config()
        output_dir.mkdir(parents=True, exist_ok=True)
        audio, sr = load_audio(input_audio_path, target_sr=cfg.sample_rate, mono=False, ffmpeg_bin=cfg.ffmpeg_bin)

        if audio.ndim == 2 and audio.shape[1] >= 2:
            left = audio[:, 0]
            right = audio[:, 1]
            mid = 0.5 * (left + right)
            side = 0.5 * (left - right)

            # Soft spectral mask keeping center-panned vocal band (140 Hz - 6500 Hz)
            f, _, z_mid = stft(mid, fs=sr, nperseg=2048, noverlap=1536)
            _, _, z_side = stft(side, fs=sr, nperseg=2048, noverlap=1536)
            mag_m = np.abs(z_mid)
            mag_s = np.abs(z_side) + 1e-7
            center_ratio = mag_m / (mag_m + mag_s * 1.4)
            band_mask = ((f >= 130.0) & (f <= 6800.0)).astype(np.float32)[:, None]
            vocal_mask = np.clip((center_ratio - 0.35) / 0.45, 0.0, 1.0) * band_mask
            _, vocal = istft(z_mid * vocal_mask, fs=sr, nperseg=2048, noverlap=1536)
            _, inst_mid = istft(z_mid * (1.0 - vocal_mask * 0.85), fs=sr, nperseg=2048, noverlap=1536)
            length = min(len(vocal), len(inst_mid), len(side))
            vocal = vocal[:length]
            instrumental = 0.65 * inst_mid[:length] + 0.75 * side[:length]
        else:
            mono = audio if audio.ndim == 1 else audio[:, 0]
            # Band-pass vocal presence region vs residual accompaniment
            sos_vocal = butter(4, [150.0, 4800.0], btype="bandpass", fs=sr, output="sos")
            vocal = sosfiltfilt(sos_vocal, mono).astype(np.float32)
            instrumental = (mono - 0.75 * vocal).astype(np.float32)

        vocal_path = save_wav(output_dir / "orig_vocal.wav", vocal, sr=sr)
        inst_path = save_wav(output_dir / "instrumental.wav", instrumental, sr=sr)
        return SeparationResult(vocal_path=vocal_path, instrumental_path=inst_path, engine_used="dsp")


class BSRoFormerSeparator(VocalSeparator):
    """Production GPU adapter invoking `audio-separator` (BS-RoFormer) or `demucs`."""

    def __init__(self, model_name: str = "model_bs_roformer_ep_317_sdr_12.9755.ckpt") -> None:
        self.model_name = model_name
        self._fallback = DSPVocalSeparator()

    def separate(self, input_audio_path: Path, output_dir: Path) -> SeparationResult:
        output_dir.mkdir(parents=True, exist_ok=True)
        try:
            cmd = [
                "audio-separator",
                str(input_audio_path),
                "--model_filename",
                self.model_name,
                "--output_dir",
                str(output_dir),
                "--output_format",
                "WAV",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                vocals = sorted(output_dir.glob("*Vocals*.wav"))
                insts = sorted(output_dir.glob("*Instrumental*.wav"))
                if vocals and insts:
                    v_dst = output_dir / "orig_vocal.wav"
                    i_dst = output_dir / "instrumental.wav"
                    vocals[0].replace(v_dst)
                    insts[0].replace(i_dst)
                    return SeparationResult(
                        vocal_path=v_dst,
                        instrumental_path=i_dst,
                        engine_used="bs_roformer",
                    )
            logger.warning("BS-RoFormer unavailable or failed (%s); falling back to DSP separator.", proc.stderr[:200])
        except FileNotFoundError:
            logger.warning("audio-separator CLI not found; falling back to DSP separator.")
        return self._fallback.separate(input_audio_path, output_dir)


def get_separator(mode: str | None = None) -> VocalSeparator:
    selected = (mode or get_ai_config().separator_engine_mode).lower()
    if selected in ("bs_roformer", "demucs"):
        return BSRoFormerSeparator()
    return DSPVocalSeparator()
