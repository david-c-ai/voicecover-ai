"""Configuration for the AI audio and SVC pipeline."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class AIEngineConfig:
    sample_rate: int = 44100
    svc_engine_mode: str = "dsp"  # dsp | seed_vc | rvc
    separator_engine_mode: str = "dsp"  # dsp | bs_roformer | demucs
    seed_vc_repo_dir: str = ""
    rvc_weights_dir: str = ""
    enable_watermark: bool = True
    ffmpeg_bin: str = "ffmpeg"

    @property
    def has_ffmpeg(self) -> bool:
        return shutil.which(self.ffmpeg_bin) is not None


@lru_cache(maxsize=1)
def get_ai_config() -> AIEngineConfig:
    return AIEngineConfig(
        sample_rate=int(os.getenv("AUDIO_SAMPLE_RATE", "44100")),
        svc_engine_mode=os.getenv("SVC_ENGINE_MODE", "dsp").strip().lower(),
        separator_engine_mode=os.getenv("SEPARATOR_ENGINE_MODE", "dsp").strip().lower(),
        seed_vc_repo_dir=os.getenv("SEED_VC_REPO_DIR", "").strip(),
        rvc_weights_dir=os.getenv("RVC_WEIGHTS_DIR", "").strip(),
        enable_watermark=os.getenv("ENABLE_AUDIO_WATERMARK", "true").lower() != "false",
        ffmpeg_bin=os.getenv("FFMPEG_BIN", "ffmpeg"),
    )
