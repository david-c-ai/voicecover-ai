"""FastAPI application entrypoint for VoiceCover AI."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ai_engine.config import get_ai_config
from ai_engine.demo_tracks import ensure_demo_tracks

from .config import get_settings
from .database import SongTrack, get_session_factory, init_db
from .routes import covers, songs, voices


def _seed_demo_songs() -> None:
    settings = get_settings()
    ai_cfg = get_ai_config()
    demo_catalog = ensure_demo_tracks(settings.demo_songs_dir, sr=ai_cfg.sample_rate)

    factory = get_session_factory()
    with factory() as db:
        for item in demo_catalog:
            existing = db.get(SongTrack, item["id"])
            if existing is None:
                db.add(
                    SongTrack(
                        id=str(item["id"]),
                        title=str(item["title"]),
                        artist=str(item["artist"]),
                        genre=str(item["genre"]),
                        language=str(item["language"]),
                        source_type="official_catalog",
                        duration_sec=int(item["duration_sec"]),
                        chorus_start_sec=int(item["chorus_start_sec"]),
                        chorus_end_sec=int(item["chorus_end_sec"]),
                        orig_f0_median_hz=float(item["orig_f0_median_hz"]),
                        vocal_range=str(item["vocal_range"]),
                        lyrics_json=json.dumps(item["lyrics"], ensure_ascii=False),
                        orig_vocal_path=str(item["orig_vocal_path"]),
                        instrumental_path=str(item["instrumental_path"]),
                        full_mix_path=str(item["full_mix_path"]),
                    )
                )
        db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.ensure_dirs()
    init_db()
    _seed_demo_songs()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    settings.ensure_dirs()

    app = FastAPI(
        title="VoiceCover AI API",
        description="跨平台 AI 声纹克隆与歌声替换试唱后端服务",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(voices.router)
    app.include_router(songs.router)
    app.include_router(covers.router)

    # Serve generated & uploaded audio files
    app.mount("/media", StaticFiles(directory=str(settings.storage_dir)), name="media")

    web_preview_dir = settings.project_root / "web_preview"

    @app.get("/health", tags=["System"])
    def health() -> JSONResponse:
        ai_cfg = get_ai_config()
        return JSONResponse(
            {
                "status": "ok",
                "svc_engine_mode": ai_cfg.svc_engine_mode,
                "separator_engine_mode": ai_cfg.separator_engine_mode,
                "ffmpeg_available": ai_cfg.has_ffmpeg,
                "watermark_enabled": ai_cfg.enable_watermark,
            }
        )

    @app.get("/", include_in_schema=False)
    def serve_web_preview():
        index_html = web_preview_dir / "index.html"
        if index_html.exists():
            return FileResponse(str(index_html))
        return JSONResponse({"message": "VoiceCover AI API is running. Visit /docs for Swagger UI."})

    return app


app = create_app()
