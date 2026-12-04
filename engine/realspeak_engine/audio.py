"""Audio helpers: loading, cleanup of reference samples, stitching and export."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf

TARGET_SR = 24_000


# --------------------------------------------------------------------------- #
# I/O
# --------------------------------------------------------------------------- #
def load_audio(path: str | Path, sr: int = TARGET_SR) -> np.ndarray:
    """Load any audio file as mono float32 at ``sr``.

    soundfile handles WAV/FLAC/OGG/MP3; anything else (m4a, aac, caf ...) is
    converted with macOS' built-in ``afconvert`` or ``ffmpeg`` if present.
    """
    path = Path(path)
    try:
        data, file_sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception:
        data, file_sr = _load_via_converter(path)
    mono = data.mean(axis=1) if data.ndim == 2 else data
    return resample(mono.astype(np.float32), file_sr, sr)


def _load_via_converter(path: Path) -> tuple[np.ndarray, int]:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "converted.wav"
        if shutil.which("afconvert"):
            cmd = ["afconvert", "-f", "WAVE", "-d", "LEI16", str(path), str(out)]
        elif shutil.which("ffmpeg"):
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), str(out)]
        else:
            raise ValueError(f"Unsupported audio format: {path.suffix}")
        subprocess.run(cmd, check=True, capture_output=True)
        data, file_sr = sf.read(str(out), dtype="float32", always_2d=True)
        return data, file_sr


def resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    if orig_sr == target_sr or audio.size == 0:
        return audio.astype(np.float32)
    from scipy.signal import resample_poly

    g = gcd(int(orig_sr), int(target_sr))
    return resample_poly(audio, target_sr // g, orig_sr // g).astype(np.float32)


def save_audio(audio: np.ndarray, sr: int, path: str | Path, fmt: str = "wav") -> Path:
    """Write ``audio`` as wav / flac / mp3 / m4a (AAC). Returns the final path."""
    path = Path(path).with_suffix("." + fmt)
    path.parent.mkdir(parents=True, exist_ok=True)
    audio = np.clip(audio, -1.0, 1.0)
    if fmt in ("wav", "flac"):
        sf.write(str(path), audio, sr, subtype="PCM_24" if fmt == "wav" else "PCM_24")
        return path
    if fmt == "mp3":
        try:
            sf.write(str(path), audio, sr, format="MP3")
            return path
        except Exception:
            pass
    # Fall back to system converters for compressed formats
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "out.wav"
        sf.write(str(wav), audio, sr, subtype="PCM_16")
        if fmt == "m4a" and shutil.which("afconvert"):
            subprocess.run(
                ["afconvert", "-f", "m4af", "-d", "aac", "-b", "192000", str(wav), str(path)],
                check=True,
                capture_output=True,
            )
            return path
        if shutil.which("ffmpeg"):
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), str(path)],
                check=True,
                capture_output=True,
            )
            return path
    raise ValueError(f"Cannot export format '{fmt}' on this system; use wav or flac")


# --------------------------------------------------------------------------- #
# Analysis / cleanup
# --------------------------------------------------------------------------- #
def _frame_rms(audio: np.ndarray, frame: int) -> np.ndarray:
    n = len(audio) // frame
    if n == 0:
        return np.array([float(np.sqrt(np.mean(audio**2))) if audio.size else 0.0])
    frames = audio[: n * frame].reshape(n, frame)
    return np.sqrt(np.mean(frames**2, axis=1) + 1e-12)


def trim_silence(audio: np.ndarray, sr: int, threshold_db: float = -42.0, pad_ms: int = 60) -> np.ndarray:
    """Remove leading/trailing silence relative to the loudest part."""
    if audio.size == 0:
        return audio
    frame = max(1, sr // 100)  # 10 ms
    rms = _frame_rms(audio, frame)
    ref = rms.max()
    if ref <= 1e-6:
        return audio[:0]
    active = np.where(20 * np.log10(rms / ref) > threshold_db)[0]
    if active.size == 0:
        return audio[:0]
    pad = int(sr * pad_ms / 1000)
    start = max(0, active[0] * frame - pad)
    end = min(len(audio), (active[-1] + 1) * frame + pad)
    return audio[start:end]


def highpass(audio: np.ndarray, sr: int, cutoff: float = 70.0) -> np.ndarray:
    from scipy.signal import butter, sosfiltfilt

    if audio.size < 64:
        return audio
    sos = butter(2, cutoff, btype="highpass", fs=sr, output="sos")
    return sosfiltfilt(sos, audio).astype(np.float32)


def loudness_normalize(audio: np.ndarray, sr: int, target_lufs: float = -18.0) -> np.ndarray:
    """Approximate integrated-loudness normalization (gated RMS, K-weighting-free).

    Good enough to make every clip sound equally loud; peaks are limited to -1 dBFS.
    """
    if audio.size == 0:
        return audio
    rms = _frame_rms(audio, max(1, int(sr * 0.4)))
    gated = rms[20 * np.log10(rms + 1e-12) > -50]
    level = float(np.sqrt(np.mean(gated**2))) if gated.size else float(np.sqrt(np.mean(audio**2)))
    if level <= 1e-6:
        return audio
    current_db = 20 * np.log10(level) - 0.691  # rough LUFS offset for speech
    gain = 10 ** ((target_lufs - current_db) / 20)
    out = audio * gain
    peak = float(np.max(np.abs(out)))
    ceiling = 10 ** (-1 / 20)
    if peak > ceiling:
        out = soft_limit(out, ceiling)
    return out.astype(np.float32)


def soft_limit(audio: np.ndarray, ceiling: float) -> np.ndarray:
    return (np.tanh(audio / ceiling) * ceiling).astype(np.float32)


def speech_quality_report(audio: np.ndarray, sr: int) -> dict:
    """Simple diagnostics shown to the user when they add a voice sample."""
    duration = len(audio) / sr if sr else 0.0
    if audio.size == 0:
        return {"duration": 0.0, "speech_ratio": 0.0, "clipping": 0.0, "snr_db": 0.0, "warnings": ["Empty audio"]}
    frame = max(1, sr // 50)
    rms = _frame_rms(audio, frame)
    db = 20 * np.log10(rms / (rms.max() + 1e-12) + 1e-12)
    speech = db > -30
    speech_ratio = float(speech.mean())
    noise = rms[~speech]
    signal = rms[speech]
    snr = 20 * np.log10((signal.mean() + 1e-9) / (noise.mean() + 1e-9)) if noise.size and signal.size else 60.0
    clipping = float(np.mean(np.abs(audio) > 0.99))
    warnings = []
    if duration < 5:
        warnings.append("Sample is shorter than 5 s: cloning will be less accurate (10-30 s recommended).")
    if snr < 20:
        warnings.append("Background noise is high: record in a quieter room or closer to the mic.")
    if clipping > 0.001:
        warnings.append("Audio is clipping: lower the input gain.")
    if speech_ratio < 0.4:
        warnings.append("Sample contains a lot of silence or non-speech.")
    return {
        "duration": round(duration, 2),
        "speech_ratio": round(speech_ratio, 3),
        "clipping": round(clipping, 4),
        "snr_db": round(float(snr), 1),
        "warnings": warnings,
    }


def best_window(audio: np.ndarray, sr: int, seconds: float) -> np.ndarray:
    """Pick the ``seconds``-long window with the most continuous speech energy."""
    win = int(seconds * sr)
    if len(audio) <= win:
        return audio
    frame = sr // 50
    rms = _frame_rms(audio, frame)
    active = (20 * np.log10(rms / (rms.max() + 1e-12) + 1e-12) > -30).astype(np.float32)
    frames_per_win = win // frame
    scores = np.convolve(active, np.ones(frames_per_win), mode="valid")
    start_frame = int(np.argmax(scores))
    # Snap start/end to quiet points so we don't cut words in half
    start = _snap_to_quiet(audio, start_frame * frame, sr)
    end = _snap_to_quiet(audio, min(len(audio), start + win), sr, backwards=True)
    return audio[start:end] if end - start > sr else audio[start : start + win]


def _snap_to_quiet(audio: np.ndarray, pos: int, sr: int, backwards: bool = False, search_ms: int = 400) -> int:
    frame = sr // 100
    span = int(sr * search_ms / 1000)
    lo, hi = (max(0, pos - span), pos) if backwards else (pos, min(len(audio), pos + span))
    seg = audio[lo:hi]
    if len(seg) < frame * 2:
        return pos
    rms = _frame_rms(seg, frame)
    return lo + int(np.argmin(rms)) * frame


def prepare_reference(audio: np.ndarray, sr: int, max_seconds: float = 12.0) -> np.ndarray:
    """Clean a voice sample for cloning: high-pass, trim, best window, level."""
    audio = highpass(audio, sr)
    audio = trim_silence(audio, sr)
    audio = best_window(audio, sr, max_seconds)
    audio = trim_silence(audio, sr, pad_ms=120)
    return loudness_normalize(audio, sr, -20.0)


# --------------------------------------------------------------------------- #
# Stitching
# --------------------------------------------------------------------------- #
def fade(audio: np.ndarray, sr: int, in_ms: int = 8, out_ms: int = 25) -> np.ndarray:
    audio = audio.copy()
    n_in = min(len(audio), int(sr * in_ms / 1000))
    n_out = min(len(audio), int(sr * out_ms / 1000))
    if n_in:
        audio[:n_in] *= np.linspace(0, 1, n_in, dtype=np.float32)
    if n_out:
        audio[-n_out:] *= np.linspace(1, 0, n_out, dtype=np.float32)
    return audio


def silence(sr: int, ms: int) -> np.ndarray:
    return np.zeros(int(sr * ms / 1000), dtype=np.float32)


def concat_with_pauses(pieces: list[tuple[np.ndarray, int]], sr: int) -> np.ndarray:
    """``pieces`` = list of (audio, pause_after_ms)."""
    out: list[np.ndarray] = []
    for audio, pause in pieces:
        out.append(fade(audio, sr))
        if pause > 0:
            out.append(silence(sr, pause))
    return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)


def time_stretch(audio: np.ndarray, sr: int, rate: float) -> np.ndarray:
    """Change tempo without changing pitch (WSOLA). rate > 1 = faster."""
    if abs(rate - 1.0) < 0.01 or audio.size == 0:
        return audio
    frame = int(sr * 0.040)
    hop_out = frame // 2
    hop_in = int(hop_out * rate)
    tolerance = int(sr * 0.010)
    window = np.hanning(frame).astype(np.float32)
    n_frames = max(1, (len(audio) - frame - tolerance) // max(1, hop_in))
    out = np.zeros(n_frames * hop_out + frame, dtype=np.float32)
    norm = np.zeros_like(out)
    padded = np.concatenate([audio, np.zeros(frame + 2 * tolerance, dtype=np.float32)])
    prev_tail = padded[:frame]
    pos_in = 0
    for i in range(n_frames):
        nominal = i * hop_in
        lo = max(0, nominal - tolerance)
        hi = nominal + tolerance
        # Find the offset whose start best matches the natural continuation
        target = prev_tail[hop_out : hop_out + frame // 2]
        best, best_score = nominal, -np.inf
        for cand in range(lo, hi + 1, 4):
            seg = padded[cand : cand + frame // 2]
            if len(seg) < len(target):
                break
            score = float(np.dot(seg, target))
            if score > best_score:
                best, best_score = cand, score
        pos_in = best
        grain = padded[pos_in : pos_in + frame]
        o = i * hop_out
        out[o : o + frame] += grain * window
        norm[o : o + frame] += window
        prev_tail = padded[pos_in : pos_in + frame + hop_out]
    norm[norm < 1e-3] = 1.0
    return (out / norm).astype(np.float32)
