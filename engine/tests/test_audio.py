import numpy as np

from realspeak_engine import audio as au


def tone(sec, sr=24000, f=200.0, amp=0.3):
    t = np.arange(int(sec * sr)) / sr
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def test_trim_silence():
    sr = 24000
    x = np.concatenate([np.zeros(sr), tone(1.0), np.zeros(sr)])
    y = au.trim_silence(x, sr, pad_ms=0)
    assert abs(len(y) / sr - 1.0) < 0.05


def test_time_stretch_changes_duration():
    sr = 24000
    x = tone(2.0)
    fast = au.time_stretch(x, sr, 1.5)
    slow = au.time_stretch(x, sr, 0.75)
    assert abs(len(fast) / sr - 2.0 / 1.5) < 0.1
    assert abs(len(slow) / sr - 2.0 / 0.75) < 0.15


def test_loudness_and_peak_limit():
    sr = 24000
    y = au.loudness_normalize(tone(2.0, amp=0.01), sr, -18)
    assert np.max(np.abs(y)) <= 10 ** (-1 / 20) + 1e-4
    assert np.sqrt(np.mean(y**2)) > 0.05


def test_prepare_reference_picks_window(tmp_path):
    sr = 24000
    x = np.concatenate([np.zeros(sr), tone(20.0), np.zeros(sr)])
    y = au.prepare_reference(x, sr, max_seconds=12)
    assert 5 * sr < len(y) <= 12.5 * sr


def test_save_and_load_roundtrip(tmp_path):
    p = au.save_audio(tone(0.5, sr=16000), 16000, tmp_path / "x", "wav")
    y = au.load_audio(p, 24000)
    assert abs(len(y) - 12000) < 10
