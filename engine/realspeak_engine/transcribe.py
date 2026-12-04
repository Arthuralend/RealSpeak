"""Speech-to-text for voice samples (Whisper on MLX).

OmniVoice clones noticeably better when it knows what is said in the reference
clip, so new samples are transcribed automatically when Whisper is available.
"""

from __future__ import annotations

import importlib.util
import platform
import threading
from pathlib import Path


class Transcriber:
    def __init__(self, model_id: str):
        self.model_id = model_id
        self._model = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return (
            platform.system() == "Darwin"
            and platform.machine() == "arm64"
            and importlib.util.find_spec("mlx_audio") is not None
        )

    def transcribe(self, path: Path, language: str | None = None) -> str:
        if not self.available():
            return ""
        with self._lock:
            if self._model is None:
                from mlx_audio.stt.utils import load

                self._model = load(self.model_id)
            lang = language if language in ("hy", "ru", "en") else None
            result = self._model.generate(str(path), language=lang)
            return (getattr(result, "text", "") or "").strip()
