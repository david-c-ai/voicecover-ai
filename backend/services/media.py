"""Helpers to map internal storage file paths to public `/media/...` URLs."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..config import get_settings


def to_media_url(file_path: str | Path | None) -> Optional[str]:
    if not file_path:
        return None
    p = Path(file_path).resolve()
    if not p.exists():
        return None
    storage_root = get_settings().storage_dir.resolve()
    try:
        rel = p.relative_to(storage_root)
        return f"/media/{rel.as_posix()}"
    except ValueError:
        return None
