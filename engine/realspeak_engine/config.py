"""Paths and persistent settings."""

from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path


def data_dir() -> Path:
    """Root folder for voices, history, settings and model caches."""
    env = os.environ.get("REALSPEAK_HOME")
    if env:
        root = Path(env).expanduser()
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support" / "RealSpeak"
    else:
        root = Path.home() / ".realspeak"
    root.mkdir(parents=True, exist_ok=True)
    return root


@dataclass
class Settings:
    # Which engine handles Russian/English when "auto" is requested (falls back
    # to OmniVoice if Chatterbox is not installed). Armenian always uses OmniVoice.
    # "macos" = hybrid: a built-in macOS voice reads the text, Chatterbox VC
    # then gives it the timbre of the selected cloned voice.
    preferred_engine_ru_en: str = "chatterbox"
    # macOS voices for the hybrid engine ("" = pick the best installed one)
    macos_voice_ru: str = ""
    macos_voice_en: str = ""
    omnivoice_model: str = "mlx-community/OmniVoice-bfloat16"
    whisper_model: str = "mlx-community/whisper-large-v3-turbo"
    # Python interpreter of a separate venv with `chatterbox-tts` installed (optional).
    chatterbox_python: str = ""
    # Device for the chatterbox worker: "mps" (Metal) or "cpu".
    chatterbox_device: str = "mps"
    # Re-run Armenian output through Chatterbox voice conversion to push timbre
    # closer to the reference (only when the chatterbox worker is configured).
    armenian_similarity_boost: bool = False
    # Load installed models into memory when the engine starts, so the first
    # synthesis doesn't wait 15-30 s. Turn off on Macs with 8 GB of memory.
    preload_on_start: bool = True
    # Mark Russian stress automatically (RUAccent) before Chatterbox reads it
    russian_auto_stress: bool = True
    target_lufs: float = -18.0
    max_history: int = 500
    extra: dict = field(default_factory=dict)


class SettingsStore:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "settings.json"
        self._lock = threading.Lock()
        self._settings = self._load()

    def _load(self) -> Settings:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text("utf-8"))
                known = {k: v for k, v in raw.items() if k in Settings.__dataclass_fields__}
                return Settings(**known)
            except Exception:
                pass
        s = Settings()
        env_cb = os.environ.get("REALSPEAK_CHATTERBOX_PYTHON")
        if env_cb:
            s.chatterbox_python = env_cb
        return s

    def get(self) -> Settings:
        with self._lock:
            return Settings(**asdict(self._settings))

    def update(self, changes: dict) -> Settings:
        with self._lock:
            current = asdict(self._settings)
            for k, v in changes.items():
                if k in current and v is not None:
                    current[k] = v
            self._settings = Settings(**current)
            self.path.write_text(json.dumps(current, ensure_ascii=False, indent=2), "utf-8")
            return Settings(**current)
