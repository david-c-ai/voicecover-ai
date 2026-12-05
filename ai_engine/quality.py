"""Real-time / server-side audio quality assessment, F0 vocal range analysis & timbre profiling."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy.signal import stft

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def hz_to_note_name(hz: float) -> str:
    if hz <= 20.0 or not math.isfinite(hz):
        return "N/A"
    midi = int(round(69 + 12 * math.log2(hz / 440.0)))
    midi = max(0, min(127, midi))
    octave = (midi // 12) - 1
    return f"{NOTE_NAMES[midi % 12]}{octave}"


def classify_voice_register(f0_median_hz: float) -> str:
    if f0_median_hz <= 0:
        return "未知声线"
    if f0_median_hz < 125:
        return "浑厚男低音"
    if f0_median_hz < 165:
        return "温暖男中音"
    if f0_median_hz < 210:
        return "清亮男高音 / 磁性低女声"
    if f0_median_hz < 275:
        return "温柔女中音"
    return "通透女高音"


def recommend_pitch_shift(user_f0_hz: float, song_f0_hz: float) -> int:
    """Compute recommended semitone shift in [-6, +6] using octave-aware mapping."""
    if user_f0_hz <= 40.0 or song_f0_hz <= 40.0:
        return 0
    raw = 12.0 * math.log2(user_f0_hz / song_f0_hz)
    # Only fold across an octave when voices are more than a fifth (~7.5 semitones) apart
    while raw > 7.5:
        raw -= 12.0
    while raw < -7.5:
        raw += 12.0
    return int(max(-6, min(6, round(raw))))


def compute_vocal_match_score(user_f0_hz: float, song_f0_hz: float) -> int:
    """Return 0-100 compatibility score between user's comfortable register and song register."""
    if user_f0_hz <= 40.0 or song_f0_hz <= 40.0:
        return 75
    shift = abs(recommend_pitch_shift(user_f0_hz, song_f0_hz))
    # 0 semitone difference -> 98%, 6 semitones -> ~68%
    score = int(round(98 - shift * 5.0))
    return max(55, min(99, score))


def estimate_f0_track(
    audio: np.ndarray,
    sr: int = 44100,
    fmin: float = 75.0,
    fmax: float = 650.0,
    frame_ms: float = 40.0,
    hop_ms: float = 20.0,
) -> np.ndarray:
    """Estimate frame-level F0 (Hz) using normalized autocorrelation."""
    frame_len = max(512, int(sr * frame_ms / 1000.0))
    hop_len = max(256, int(sr * hop_ms / 1000.0))
    if audio.size < frame_len:
        return np.array([], dtype=np.float32)

    min_lag = max(1, int(sr / fmax))
    max_lag = min(frame_len - 1, int(sr / fmin))
    window = np.hanning(frame_len).astype(np.float32)

    f0_values: List[float] = []
    for start in range(0, audio.size - frame_len + 1, hop_len):
        frame = audio[start : start + frame_len]
        rms = float(np.sqrt(np.mean(frame * frame)) + 1e-12)
        if rms < 0.012:
            continue
        wframe = (frame - np.mean(frame)) * window
        # Fast FFT-based autocorrelation
        nfft = 1 << (2 * frame_len - 1).bit_length()
        spec = np.fft.rfft(wframe, n=nfft)
        acf = np.fft.irfft(spec * np.conj(spec), n=nfft)[:frame_len]
        if acf[0] <= 1e-9:
            continue
        acf /= acf[0]
        region = acf[min_lag:max_lag]
        if region.size == 0:
            continue
        peak_offset = int(np.argmax(region))
        peak_val = float(region[peak_offset])
        if peak_val >= 0.35:
            lag = min_lag + peak_offset
            # Parabolic interpolation around peak
            if 1 <= lag < frame_len - 1:
                y0, y1, y2 = acf[lag - 1], acf[lag], acf[lag + 1]
                denom = (y0 - 2 * y1 + y2)
                if abs(denom) > 1e-9:
                    lag = lag + 0.5 * (y0 - y2) / denom
            f0_values.append(float(sr / lag))

    return np.asarray(f0_values, dtype=np.float32)


def extract_timbre_envelope(
    audio: np.ndarray,
    sr: int = 44100,
    n_fft: int = 2048,
    n_bins: int = 128,
) -> List[float]:
    """Extract a smoothed log-magnitude spectral envelope representing vocal formant timbre."""
    if audio.size < n_fft:
        padded = np.pad(audio, (0, n_fft - audio.size))
    else:
        padded = audio

    _, _, zxx = stft(padded, fs=sr, nperseg=n_fft, noverlap=n_fft // 2)
    mag = np.abs(zxx)
    # Weight frames by RMS energy so silence does not dilute formant profile
    frame_energy = np.sqrt(np.mean(mag * mag, axis=0)) + 1e-9
    threshold = float(np.percentile(frame_energy, 40))
    active = mag[:, frame_energy >= threshold]
    if active.shape[1] == 0:
        active = mag

    log_spec = np.mean(np.log1p(active * 100.0), axis=1)
    # Lifter (smooth via cepstrum) to keep broad vocal tract formants, discard pitch harmonics
    cepstrum = np.fft.irfft(log_spec)
    lifter_cutoff = 28
    cepstrum[lifter_cutoff : len(cepstrum) - lifter_cutoff] = 0.0
    smooth_env = np.real(np.fft.rfft(cepstrum))

    # Resample envelope to compact n_bins vector
    x_old = np.linspace(0.0, 1.0, len(smooth_env))
    x_new = np.linspace(0.0, 1.0, n_bins)
    compact = np.interp(x_new, x_old, smooth_env)
    return [round(float(v), 5) for v in compact]


@dataclass
class AudioQualityReport:
    passed: bool
    duration_sec: float
    active_voice_sec: float
    rms_dbfs: float
    noise_floor_dbfs: float
    snr_db: float
    peak_dbfs: float
    clipping_ratio: float
    f0_median_hz: float
    f0_low_hz: float
    f0_high_hz: float
    vocal_range: str
    voice_register_tag: str
    issues: List[str]
    timbre_envelope: List[float]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def analyze_voice_recording(
    audio: np.ndarray,
    sr: int = 44100,
    min_active_sec: float = 2.0,
) -> AudioQualityReport:
    """Perform full voice recording quality check, vocal range detection & timbre extraction."""
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    audio = audio.astype(np.float32, copy=False)

    duration_sec = float(audio.size) / float(sr) if sr > 0 else 0.0
    if audio.size == 0:
        return AudioQualityReport(
            passed=False,
            duration_sec=0.0,
            active_voice_sec=0.0,
            rms_dbfs=-96.0,
            noise_floor_dbfs=-96.0,
            snr_db=0.0,
            peak_dbfs=-96.0,
            clipping_ratio=0.0,
            f0_median_hz=0.0,
            f0_low_hz=0.0,
            f0_high_hz=0.0,
            vocal_range="N/A",
            voice_register_tag="未知声线",
            issues=["音频为空，请重新录制"],
            timbre_envelope=[0.0] * 128,
        )

    peak = float(np.max(np.abs(audio)))
    peak_dbfs = 20.0 * math.log10(max(peak, 1e-6))
    rms = float(np.sqrt(np.mean(audio * audio)))
    rms_dbfs = 20.0 * math.log10(max(rms, 1e-6))
    clipping_ratio = float(np.mean(np.abs(audio) >= 0.985))

    # Frame-level energy VAD (30ms windows)
    win = max(256, int(sr * 0.03))
    n_frames = max(1, audio.size // win)
    trimmed = audio[: n_frames * win].reshape(n_frames, win)
    frame_rms = np.sqrt(np.mean(trimmed * trimmed, axis=1)) + 1e-7
    frame_db = 20.0 * np.log10(frame_rms)

    noise_floor_dbfs = float(np.percentile(frame_db, 15))
    speech_level_dbfs = float(np.percentile(frame_db, 85))
    snr_db = max(0.0, speech_level_dbfs - noise_floor_dbfs)

    vad_thresh = max(-48.0, noise_floor_dbfs + 8.0)
    active_frames = int(np.sum(frame_db > vad_thresh))
    active_voice_sec = float(active_frames * win) / float(sr)

    # F0 & vocal range
    f0_vals = estimate_f0_track(audio, sr=sr)
    if f0_vals.size >= 3:
        f0_low_hz = float(np.percentile(f0_vals, 10))
        f0_median_hz = float(np.median(f0_vals))
        f0_high_hz = float(np.percentile(f0_vals, 90))
        vocal_range = f"{hz_to_note_name(f0_low_hz)} - {hz_to_note_name(f0_high_hz)}"
    else:
        f0_low_hz, f0_median_hz, f0_high_hz = 165.0, 196.0, 261.6
        vocal_range = "E3 - C4"

    issues: List[str] = []
    if active_voice_sec < min_active_sec:
        issues.append(f"有效人声时长不足（当前 {active_voice_sec:.1f}s，建议至少 {min_active_sec:.0f}s）")
    if rms_dbfs < -44.0:
        issues.append("录音音量过低，请靠近麦克风清晰发声")
    if clipping_ratio > 0.02:
        issues.append("检测到明显爆音削波，请稍微远离麦克风")
    if noise_floor_dbfs > -28.0 and snr_db < 8.0:
        issues.append("环境底噪较高，建议在安静房间或佩戴耳机重录")

    timbre_env = extract_timbre_envelope(audio, sr=sr)

    return AudioQualityReport(
        passed=len(issues) == 0,
        duration_sec=round(duration_sec, 2),
        active_voice_sec=round(active_voice_sec, 2),
        rms_dbfs=round(rms_dbfs, 1),
        noise_floor_dbfs=round(noise_floor_dbfs, 1),
        snr_db=round(snr_db, 1),
        peak_dbfs=round(peak_dbfs, 1),
        clipping_ratio=round(clipping_ratio, 4),
        f0_median_hz=round(f0_median_hz, 1),
        f0_low_hz=round(f0_low_hz, 1),
        f0_high_hz=round(f0_high_hz, 1),
        vocal_range=vocal_range,
        voice_register_tag=classify_voice_register(f0_median_hz),
        issues=issues,
        timbre_envelope=timbre_env,
    )
