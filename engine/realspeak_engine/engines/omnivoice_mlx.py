"""OmniVoice (k2-fsa) running natively on Apple Silicon through MLX / Metal.

Zero-shot multilingual TTS (646+ languages, incl. Armenian, Russian, English)
with voice cloning from a short reference sample. Implementation lives in the
``mlx-audio`` package; weights: ``mlx-community/OmniVoice-bfloat16``.
"""

from __future__ import annotations

import importlib.util
import platform
import threading
import numpy as np

from .base import Engine, SynthParams, VoiceRef

TOKENS_PER_SECOND = 25  # HiggsAudio codec: 24 kHz / 960

_QUALITY_STEPS = {"fast": 16, "balanced": 32, "best": 48}


class OmniVoiceEngine(Engine):
    id = "omnivoice"
    name = "OmniVoice"
    languages = ("hy", "ru", "en")
    backend = "MLX (Metal GPU)"
    supports_cloning = True
    supports_expressiveness = False
    max_chunk_chars = 200

    def __init__(self, model_id: str = "mlx-community/OmniVoice-bfloat16"):
        self.model_id = model_id
        self._model = None
        self._lock = threading.Lock()
        self._ref_cache: dict[tuple[str, float], object] = {}
        self._estimator = None

    # ------------------------------------------------------------------ #
    def availability(self) -> tuple[bool, str]:
        if platform.system() != "Darwin" or platform.machine() != "arm64":
            return False, "MLX requires a Mac with Apple Silicon (M1 or newer)"
        if importlib.util.find_spec("mlx_audio") is None:
            return False, "Package 'mlx-audio' is not installed (run scripts/setup_engine.sh)"
        return True, ""

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            ok, reason = self.availability()
            if not ok:
                raise RuntimeError(reason)
            from mlx_audio.tts.utils import load

            self._model = load(self.model_id)
            from mlx_audio.tts.models.omnivoice.duration import RuleDurationEstimator

            self._estimator = RuleDurationEstimator()

    def unload(self) -> None:
        with self._lock:
            self._model = None
            self._ref_cache.clear()
            try:
                import mlx.core as mx

                mx.clear_cache()
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    def _ref_tokens(self, voice: VoiceRef):
        """Encode the reference sample once and reuse it for every chunk."""
        key = (str(voice.path), voice.path.stat().st_mtime)
        if key not in self._ref_cache:
            from mlx_audio.tts.models.omnivoice.utils import create_voice_clone_prompt

            self._ref_cache[key] = create_voice_clone_prompt(
                str(voice.path),
                tokenizer=self._model.audio_tokenizer,
                max_duration_s=15.0,
            )
        return self._ref_cache[key]

    def _target_seconds(self, text: str, voice: VoiceRef | None, ref_tokens, speed: float) -> float:
        if voice is not None and voice.transcript.strip() and ref_tokens is not None:
            # Follow the speaking rate of the reference speaker
            tokens = self._estimator.estimate_duration(text, voice.transcript, int(ref_tokens.shape[0]))
            margin = 1.05
        else:
            tokens = self._estimator.estimate_duration(text, "Nice to meet you.", TOKENS_PER_SECOND)
            margin = 1.15
        seconds = max(0.6, tokens * margin / TOKENS_PER_SECOND)
        return seconds / max(0.5, min(2.0, speed))

    def synthesize(self, text: str, lang: str, voice: VoiceRef | None, params: SynthParams) -> tuple[np.ndarray, int]:
        self.load()
        import mlx.core as mx

        if params.seed is not None:
            mx.random.seed(int(params.seed))

        ref_tokens = self._ref_tokens(voice) if voice is not None else None
        stability = float(np.clip(params.stability, 0.0, 1.0))
        text = text.replace("+", "")  # user stress marks are for Chatterbox
        kwargs = dict(
            text=text,
            language=lang,
            duration_s=self._target_seconds(text, voice, ref_tokens, params.speed),
            num_steps=_QUALITY_STEPS.get(params.quality, 32),
            # High stability -> stronger guidance, greedy token choice.
            guidance_scale=1.5 + 1.5 * stability,
            class_temperature=round((1.0 - stability) * 0.5, 3),
        )
        if params.style.strip():
            kwargs["instruct"] = params.style.strip()
        if ref_tokens is not None:
            kwargs["ref_tokens"] = ref_tokens
            if voice.transcript.strip():
                kwargs["ref_text"] = voice.transcript.strip()

        with self._lock:
            result = next(self._model.generate(**kwargs))
            audio = np.array(result.audio, dtype=np.float32).reshape(-1)
        return audio, int(result.sample_rate)

