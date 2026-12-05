"""End-to-end tests for VoiceCover AI (ai_engine + FastAPI REST + WebSocket + watermark)."""

from __future__ import annotations

import io
import os
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy.io import wavfile

from ai_engine.postprocess import ReverbPreset, apply_vocal_mastering, detect_watermark, embed_watermark
from ai_engine.quality import analyze_voice_recording, compute_vocal_match_score, recommend_pitch_shift
from ai_engine.svc_zeroshot import ConversionConfig, SpectralTimbreSVC


def _make_voice_wav_bytes(freq_hz: float = 185.0, duration_sec: float = 3.0, sr: int = 44100) -> bytes:
    """Synthesize a clean vocal-like harmonic WAV with natural silence lead-in for SNR measurement."""
    n = int(duration_sec * sr)
    t = np.linspace(0.0, duration_sec, n, endpoint=False, dtype=np.float32)
    # 0.35s quiet room ambiance + 2.3s clear voiced signal + 0.35s quiet tail
    rng = np.random.default_rng(7)
    sig = rng.normal(0.0, 0.001, size=n).astype(np.float32)

    start = int(0.35 * sr)
    end = int((duration_sec - 0.35) * sr)
    tv = t[start:end]
    f0 = freq_hz * (1.0 + 0.015 * np.sin(2.0 * np.pi * 5.0 * tv))
    phase = 2.0 * np.pi * np.cumsum(f0) / sr
    voice = (
        0.42 * np.sin(phase)
        + 0.24 * np.sin(2.0 * phase)
        + 0.14 * np.sin(3.0 * phase)
        + 0.08 * np.sin(4.0 * phase)
    )
    sig[start:end] += voice.astype(np.float32) * 0.6
    pcm16 = (np.clip(sig, -1.0, 1.0) * 32767.0).astype(np.int16)

    buf = io.BytesIO()
    wavfile.write(buf, sr, pcm16)
    return buf.getvalue()


def test_quality_analysis_and_pitch_recommendation() -> None:
    sr = 44100
    wav_bytes = _make_voice_wav_bytes(freq_hz=150.0, duration_sec=3.0, sr=sr)
    _, pcm = wavfile.read(io.BytesIO(wav_bytes))
    audio = pcm.astype(np.float32) / 32768.0

    report = analyze_voice_recording(audio, sr=sr, min_active_sec=1.5)
    assert report.passed is True
    assert 135.0 <= report.f0_median_hz <= 165.0
    assert report.snr_db > 15.0
    assert len(report.timbre_envelope) == 128

    # Male 150 Hz vs higher 220 Hz song -> recommends downward shift
    shift = recommend_pitch_shift(150.0, 220.0)
    assert -6 <= shift < 0
    assert 55 <= compute_vocal_match_score(150.0, 220.0) <= 99


def test_watermark_embed_and_detect() -> None:
    sr = 44100
    wav_bytes = _make_voice_wav_bytes(freq_hz=220.0, duration_sec=3.0, sr=sr)
    _, pcm = wavfile.read(io.BytesIO(wav_bytes))
    clean = pcm.astype(np.float32) / 32768.0

    detected_before, _ = detect_watermark(clean, sr=sr)
    assert detected_before is False

    mastered = apply_vocal_mastering(clean, sr=sr, reverb=ReverbPreset.STUDIO)
    watermarked = embed_watermark(mastered, sr=sr)
    detected_after, z_score = detect_watermark(watermarked, sr=sr)
    assert detected_after is True
    assert z_score >= 4.5


def test_spectral_timbre_svc_preserves_duration(tmp_path: Path) -> None:
    sr = 44100
    src_path = tmp_path / "src.wav"
    ref_path = tmp_path / "ref.wav"
    out_path = tmp_path / "out.wav"
    src_path.write_bytes(_make_voice_wav_bytes(freq_hz=240.0, duration_sec=2.0, sr=sr))
    ref_path.write_bytes(_make_voice_wav_bytes(freq_hz=145.0, duration_sec=2.0, sr=sr))

    svc = SpectralTimbreSVC()
    res = svc.convert(src_path, ref_path, out_path, ConversionConfig(pitch_shift_semitones=-3))
    assert res.converted_vocal_path.exists()
    out_sr, out_pcm = wavfile.read(str(out_path))
    assert out_sr == sr
    assert abs(len(out_pcm) - int(2.0 * sr)) < 512


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    storage_dir = tmp_path / "storage"
    monkeypatch.setenv("VOICECOVER_STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(storage_dir / 'test.db').as_posix()}")

    from backend import config as backend_config
    from backend import database as backend_db
    from backend.main import create_app

    backend_config.get_settings.cache_clear()
    backend_db._engine = None
    backend_db._SessionLocal = None

    app = create_app()
    with TestClient(app) as client:
        yield client, storage_dir

    backend_config.get_settings.cache_clear()


def test_full_api_workflow(api_client) -> None:
    client, storage_dir = api_client

    # 1. Health & Web Preview page
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    assert "VoiceCover AI" in home.text

    # 2. Seeded demo songs exist
    songs_res = client.get("/api/v1/songs")
    assert songs_res.status_code == 200
    songs = songs_res.json()
    assert len(songs) >= 3
    demo_song = songs[0]

    # 3. Liveness challenge + create voice profile
    ch = client.post("/api/v1/voices/liveness-challenge").json()
    assert "challenge_id" in ch

    voice_wav = _make_voice_wav_bytes(freq_hz=165.0, duration_sec=3.0)
    v_res = client.post(
        "/api/v1/voices",
        data={
            "name": "测试男中音",
            "mode": "zero_shot",
            "challenge_id": ch["challenge_id"],
        },
        files={"file": ("sample.wav", voice_wav, "audio/wav")},
    )
    assert v_res.status_code == 200, v_res.text
    voice_data = v_res.json()
    voice_id = voice_data["voice"]["id"]
    assert voice_data["voice"]["liveness_verified"] is True
    assert voice_data["quality"]["passed"] is True

    # 4. Vocal range recommendations populated
    rec_songs = client.get(f"/api/v1/songs?recommended_for_voice={voice_id}").json()
    assert rec_songs[0]["match_score"] is not None
    assert rec_songs[0]["recommended_pitch_shift"] is not None

    # 5. Local audio song import & separation
    imp_res = client.post(
        "/api/v1/songs/import",
        data={"title": "个人测试清唱"},
        files={"file": ("my_demo.wav", _make_voice_wav_bytes(220.0, 2.5), "audio/wav")},
    )
    assert imp_res.status_code == 200, imp_res.text
    assert imp_res.json()["source_type"] == "user_upload"

    # 6. Create AI cover job & verify outputs + media download
    cov_res = client.post(
        "/api/v1/covers",
        json={
            "voice_profile_id": voice_id,
            "song_track_id": demo_song["id"],
            "job_scope": "chorus_preview",
            "reverb_preset": "studio",
        },
    )
    assert cov_res.status_code == 200, cov_res.text
    job_id = cov_res.json()["id"]

    # Poll until background task completes (TestClient runs background tasks synchronously or quickly)
    job = None
    for _ in range(30):
        job = client.get(f"/api/v1/covers/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)

    assert job is not None
    assert job["status"] == "completed", job.get("error_message")
    assert job["ai_vocal_url"] and job["orig_vocal_url"] and job["instrumental_url"] and job["mixed_audio_url"]

    # Verify all generated media tracks are downloadable
    for url in (job["ai_vocal_url"], job["orig_vocal_url"], job["instrumental_url"], job["mixed_audio_url"]):
        m = client.get(url)
        assert m.status_code == 200
        assert len(m.content) > 1024

    # 7. WebSocket stream returns final snapshot
    with client.websocket_connect(f"/api/v1/jobs/{job_id}/stream") as ws:
        snap = ws.receive_json()
        assert snap["status"] == "completed"
        assert snap["progress_pct"] == 100

    # 8. Verify imperceptible AI watermark
    wm_res = client.post(f"/api/v1/covers/{job_id}/verify-watermark")
    assert wm_res.status_code == 200
    assert wm_res.json()["watermarked"] is True

    # 9. Hard deletion removes both DB record and physical files
    del_res = client.delete(f"/api/v1/voices/{voice_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True
    assert not (storage_dir / "voices" / voice_id).exists()
    assert client.get(f"/api/v1/voices/{voice_id}").status_code == 404
