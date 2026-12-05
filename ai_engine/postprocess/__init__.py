"""Audio mastering, auto-mixing & imperceptible AI watermark helpers."""

from .mastering import ReverbPreset, apply_vocal_mastering, mix_vocal_and_instrumental
from .watermark import detect_watermark, embed_watermark

__all__ = [
    "ReverbPreset",
    "apply_vocal_mastering",
    "mix_vocal_and_instrumental",
    "embed_watermark",
    "detect_watermark",
]
