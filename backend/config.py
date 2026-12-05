"""Backend configuration and storage directory management."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    project_root: Path
    storage_dir: Path
    database_url: str
    cors_origins: tuple[str, ...] = ("*",)

    @property
    def voices_dir(self) -> Path:
        return self.storage_dir / "voices"

    @property
    def songs_dir(self) -> Path:
        return self.storage_dir / "songs"

    @property
    def demo_songs_dir(self) -> Path:
        return self.storage_dir / "demo_songs"

    @property
    def covers_dir(self) -> Path:
        return self.storage_dir / "covers"

    def ensure_dirs(self) -> None:
        for d in (self.storage_dir, self.voices_dir, self.songs_dir, self.demo_songs_dir, self.covers_dir):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    project_root = Path(__file__).resolve().parent.parent
    storage_dir = Path(os.getenv("VOICECOVER_STORAGE_DIR", str(project_root / "storage"))).resolve()
    storage_dir.mkdir(parents=True, exist_ok=True)
    default_db = f"sqlite:///{(storage_dir / 'voicecover.db').as_posix()}"
    database_url = os.getenv("DATABASE_URL", default_db)
    return Settings(
        project_root=project_root,
        storage_dir=storage_dir,
        database_url=database_url,
    )
