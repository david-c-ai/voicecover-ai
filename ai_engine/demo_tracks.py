"""Synthesizes built-in multi-track demo songs (vocal + accompaniment + lyrics) for instant MVP auditioning."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import numpy as np
from scipy.signal import butter, sosfiltfilt

from .audio_io import save_wav
from .postprocess.mastering import ReverbPreset, apply_vocal_mastering


@dataclass(frozen=True)
class DemoSongSpec:
    id: str
    title: str
    artist: str
    genre: str
    language: str
    orig_f0_median_hz: float
    vocal_range: str
    bpm: int
    melody_midi: List[int]
    chord_roots_midi: List[int]
    lyrics: List[Dict[str, object]]


DEMO_SPECS: List[DemoSongSpec] = [
    DemoSongSpec(
        id="demo_starlight",
        title="星夜微光 (Starlight Breeze)",
        artist="原唱示范 · 男中音",
        genre="流行抒情",
        language="中文",
        orig_f0_median_hz=196.0,  # G3
        vocal_range="D3 - D4",
        bpm=92,
        melody_midi=[55, 57, 59, 62, 60, 59, 57, 55, 59, 62, 64, 62, 60, 59, 57, 55],
        chord_roots_midi=[43, 40, 48, 50],  # G - Em - C - D
        lyrics=[
            {"time": 0.0, "text": "晚风轻轻吹过城市的霓虹"},
            {"time": 3.0, "text": "星光落进眼底像一场旧梦"},
            {"time": 6.0, "text": "如果这一刻换我开口唱给你听"},
            {"time": 9.0, "text": "每一句旋律都藏着我的心跳声"},
        ],
    ),
    DemoSongSpec(
        id="demo_summer_wave",
        title="夏日晴海 (Summer Horizon)",
        artist="原唱示范 · 女中音",
        genre="轻快民谣",
        language="中文",
        orig_f0_median_hz=293.7,  # D4
        vocal_range="A3 - F#4",
        bpm=108,
        melody_midi=[62, 66, 69, 66, 67, 66, 64, 62, 64, 67, 71, 69, 67, 66, 64, 62],
        chord_roots_midi=[50, 47, 43, 45],  # D - Bm - G - A
        lyrics=[
            {"time": 0.0, "text": "蓝白色的浪花翻涌在海岸线"},
            {"time": 2.8, "text": "汽水气泡冒出夏天的甜"},
            {"time": 5.6, "text": "戴上耳机把副歌调到最合适音阶"},
            {"time": 8.4, "text": "让自己的声音飞过这片晴天"},
        ],
    ),
    DemoSongSpec(
        id="demo_midnight_neon",
        title="午夜霓虹 (Midnight Pulse)",
        artist="原唱示范 · 动感流行",
        genre="都市 R&B",
        language="中英",
        orig_f0_median_hz=233.1,  # A#3 / Bb3
        vocal_range="F3 - F4",
        bpm=100,
        melody_midi=[58, 60, 62, 65, 63, 62, 60, 58, 62, 65, 67, 65, 63, 62, 60, 58],
        chord_roots_midi=[46, 43, 48, 41],  # Bb - Gm - Cm - F
        lyrics=[
            {"time": 0.0, "text": "Midnight lights are glowing on the avenue"},
            {"time": 3.0, "text": "节拍响起让我听见真实的声线"},
            {"time": 6.0, "text": "Spin the melody and make it mine tonight"},
            {"time": 9.0, "text": "此刻舞台中央由我来领衔"},
        ],
    ),
]


def _midi_to_hz(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def _synth_sung_note(freq: float, dur: float, sr: int, vowel_idx: int) -> np.ndarray:
    """Synthesize a singing-like vocal note using glottal harmonics + vowel formant resonators + vibrato."""
    n = int(dur * sr)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    # Gentle vibrato starting after attack
    vib_depth = 0.008 * np.clip((t - 0.12) / 0.25, 0.0, 1.0)
    inst_freq = freq * (1.0 + vib_depth * np.sin(2.0 * np.pi * 5.4 * t))
    phase = 2.0 * np.pi * np.cumsum(inst_freq) / sr

    # Rich glottal-like harmonic series
    sig = np.zeros(n, dtype=np.float32)
    for k in range(1, 14):
        if freq * k < sr * 0.42:
            sig += (1.0 / (k ** 1.15)) * np.sin(k * phase)

    # Vowel formants (ah / eh / ee / oh)
    formants = [
        (720.0, 1180.0, 2650.0),
        (530.0, 1840.0, 2480.0),
        (310.0, 2200.0, 2950.0),
        (480.0, 920.0, 2550.0),
    ]
    f1, f2, f3 = formants[vowel_idx % len(formants)]
    out = np.zeros(n, dtype=np.float32)
    for fc, gain in [(f1, 0.55), (f2, 0.32), (f3, 0.18)]:
        bw = max(90.0, fc * 0.16)
        lo = max(60.0, fc - bw)
        hi = min(sr * 0.45, fc + bw)
        sos = butter(2, [lo, hi], btype="bandpass", fs=sr, output="sos")
        out += gain * sosfiltfilt(sos, sig).astype(np.float32)

    # Smooth ADSR vocal envelope
    attack = max(1, int(0.045 * sr))
    release = max(1, int(0.08 * sr))
    env = np.ones(n, dtype=np.float32)
    env[:attack] = np.linspace(0.0, 1.0, attack, dtype=np.float32)
    env[-release:] = np.linspace(1.0, 0.0, release, dtype=np.float32)
    return (out * env * 0.55).astype(np.float32)


def _synth_accompaniment(spec: DemoSongSpec, total_sec: float, sr: int) -> np.ndarray:
    """Synthesize warm electric-piano chords + bass + soft percussion pulse."""
    n = int(total_sec * sr)
    inst = np.zeros(n, dtype=np.float32)
    chord_dur = total_sec / len(spec.chord_roots_midi)

    for idx, root in enumerate(spec.chord_roots_midi):
        start = int(idx * chord_dur * sr)
        end = min(n, int((idx + 1) * chord_dur * sr))
        seg_n = end - start
        t = np.linspace(0.0, seg_n / sr, seg_n, endpoint=False, dtype=np.float32)
        env = np.exp(-1.1 * t) * (1.0 - np.exp(-35.0 * t))
        # Warm triad + bass
        chord = np.zeros(seg_n, dtype=np.float32)
        for interval, amp in [(0, 0.25), (12, 0.22), (16 if idx != 1 else 15, 0.18), (19, 0.18)]:
            f = _midi_to_hz(root + interval)
            chord += amp * (np.sin(2.0 * np.pi * f * t) + 0.25 * np.sin(4.0 * np.pi * f * t))
        inst[start:end] += chord * env

    # Subtle rhythmic kick/hi-hat pulse aligned to BPM
    beat_sec = 60.0 / spec.bpm
    beat_idx = 0
    while beat_idx * beat_sec < total_sec:
        pos = int(beat_idx * beat_sec * sr)
        kick_len = min(int(0.12 * sr), n - pos)
        if kick_len > 16:
            kt = np.linspace(0.0, kick_len / sr, kick_len, endpoint=False, dtype=np.float32)
            k_freq = 110.0 * np.exp(-26.0 * kt) + 42.0
            kick = 0.22 * np.sin(2.0 * np.pi * np.cumsum(k_freq) / sr) * np.exp(-18.0 * kt)
            inst[pos : pos + kick_len] += kick
        beat_idx += 1

    peak = float(np.max(np.abs(inst)) + 1e-6)
    return (inst / peak * 0.42).astype(np.float32)


def ensure_demo_tracks(base_dir: Path, sr: int = 44100) -> List[Dict[str, object]]:
    """Generate demo songs once if missing and return their catalog metadata."""
    base_dir.mkdir(parents=True, exist_ok=True)
    catalog: List[Dict[str, object]] = []

    for spec in DEMO_SPECS:
        song_dir = base_dir / spec.id
        vocal_path = song_dir / "orig_vocal.wav"
        inst_path = song_dir / "instrumental.wav"
        mix_path = song_dir / "full_mix.wav"
        meta_path = song_dir / "meta.json"

        beat_sec = 60.0 / spec.bpm
        note_dur = beat_sec * 1.25
        total_sec = round(note_dur * len(spec.melody_midi), 2)

        if not (vocal_path.exists() and inst_path.exists() and mix_path.exists()):
            song_dir.mkdir(parents=True, exist_ok=True)
            vocal_chunks = [
                _synth_sung_note(_midi_to_hz(m), dur=note_dur, sr=sr, vowel_idx=i)
                for i, m in enumerate(spec.melody_midi)
            ]
            vocal = np.concatenate(vocal_chunks)
            vocal = apply_vocal_mastering(vocal, sr=sr, reverb=ReverbPreset.STUDIO)
            inst = _synth_accompaniment(spec, total_sec=len(vocal) / sr, sr=sr)
            length = min(len(vocal), len(inst))
            vocal = vocal[:length]
            inst = inst[:length]
            mix = np.clip(vocal * 0.85 + inst * 0.85, -1.0, 1.0)

            save_wav(vocal_path, vocal, sr=sr)
            save_wav(inst_path, inst, sr=sr)
            save_wav(mix_path, mix, sr=sr)

        meta = {
            "id": spec.id,
            "title": spec.title,
            "artist": spec.artist,
            "genre": spec.genre,
            "language": spec.language,
            "duration_sec": int(round(total_sec)),
            "chorus_start_sec": 0,
            "chorus_end_sec": int(round(total_sec)),
            "orig_f0_median_hz": spec.orig_f0_median_hz,
            "vocal_range": spec.vocal_range,
            "lyrics": spec.lyrics,
            "orig_vocal_path": str(vocal_path),
            "instrumental_path": str(inst_path),
            "full_mix_path": str(mix_path),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        catalog.append(meta)

    return catalog
