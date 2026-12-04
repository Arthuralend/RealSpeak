"""Dependency-free engine that produces a synthetic "voice" for testing the app."""

from __future__ import annotations

import numpy as np

from .base import Engine, SynthParams, VoiceRef


class MockEngine(Engine):
    id = "mock"
    name = "Test tone (no model)"
    languages = ("hy", "ru", "en")
    backend = "NumPy"
    supports_cloning = False

    def synthesize(self, text: str, lang: str, voice: VoiceRef | None, params: SynthParams) -> tuple[np.ndarray, int]:
        sr = 24_000
        rng = np.random.default_rng(params.seed if params.seed is not None else len(text))
        base = {"hy": 140.0, "ru": 120.0, "en": 160.0}.get(lang, 140.0)
        out = []
        for word in text.split():
            dur = (0.12 + 0.045 * len(word)) / max(params.speed, 0.1)
            t = np.arange(int(sr * dur)) / sr
            f0 = base * (1 + 0.1 * rng.standard_normal())
            tone = 0.25 * np.sin(2 * np.pi * f0 * t) + 0.08 * np.sin(4 * np.pi * f0 * t)
            env = np.sin(np.pi * np.linspace(0, 1, t.size)) ** 0.5
            out.append((tone * env).astype(np.float32))
            out.append(np.zeros(int(sr * 0.05), dtype=np.float32))
        audio = np.concatenate(out) if out else np.zeros(sr // 4, dtype=np.float32)
        return audio, sr
