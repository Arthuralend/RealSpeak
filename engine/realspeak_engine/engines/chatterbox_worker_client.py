"""Chatterbox Multilingual (Resemble AI) on PyTorch + Metal (MPS).

Chatterbox pins its own versions of torch/transformers that clash with
mlx-audio, so it runs in its *own* virtual environment as a child process
(``workers/chatterbox_worker.py``) and we talk to it with JSON lines over
stdin/stdout. Strong for Russian and English, supports emotion intensity;
its voice-conversion model can also be used to push Armenian output (made by
OmniVoice) closer to the reference timbre.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

import numpy as np

from .. import audio as au
from .base import Engine, SynthParams, VoiceRef

WORKER = Path(__file__).resolve().parent.parent / "workers" / "chatterbox_worker.py"


class WorkerError(RuntimeError):
    pass


class ChatterboxWorker:
    """Owns the child process. Thread-safe; one request at a time."""

    def __init__(self, python: str, device: str = "mps", script: Path = WORKER):
        self.python = python
        self.device = device
        self.script = script
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _start(self) -> None:
        if self.running:
            return
        env = dict(os.environ, PYTORCH_ENABLE_MPS_FALLBACK="1", PYTHONUNBUFFERED="1")
        self._proc = subprocess.Popen(
            [self.python, str(self.script), "--device", self.device],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,  # inherit: worker logs go to the engine log
            text=True,
            env=env,
        )
        ready = self._read()
        if not ready.get("ok"):
            raise WorkerError(ready.get("error", "Chatterbox worker failed to start"))

    def _read(self) -> dict:
        assert self._proc and self._proc.stdout
        line = self._proc.stdout.readline()
        if not line:
            code = self._proc.poll()
            self._proc = None
            raise WorkerError(f"Chatterbox worker exited (code {code}); see engine log")
        return json.loads(line)

    def call(self, request: dict) -> dict:
        with self._lock:
            self._start()
            assert self._proc and self._proc.stdin
            self._proc.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
            resp = self._read()
            if not resp.get("ok"):
                raise WorkerError(resp.get("error", "unknown worker error"))
            return resp

    def stop(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                    self._proc.stdin.flush()
                    self._proc.wait(timeout=5)
                except Exception:
                    self._proc.kill()
            self._proc = None


class ChatterboxEngine(Engine):
    id = "chatterbox"
    name = "Chatterbox Multilingual"
    languages = ("ru", "en")
    backend = "PyTorch MPS (Metal GPU)"
    supports_cloning = True
    supports_expressiveness = True
    max_chunk_chars = 260

    def __init__(self, python: str = "", device: str = "mps", auto_stress: bool = True):
        self.python = python
        self.device = device
        self.auto_stress = auto_stress
        self.worker = ChatterboxWorker(python, device) if python else None
        self._model_ready = False

    def availability(self) -> tuple[bool, str]:
        if not self.python:
            return False, "Не установлен: установите его в Настройки → Модели"
        if not Path(self.python).exists():
            return False, f"Окружение Chatterbox не найдено ({self.python}): переустановите его в Настройки → Модели"
        return True, ""

    @property
    def loaded(self) -> bool:
        """True once the model is in memory (not merely the worker process started)."""
        return bool(self.worker and self.worker.running and self._model_ready)

    def load(self) -> None:
        ok, reason = self.availability()
        if not ok:
            raise RuntimeError(reason)
        resp = self.worker.call({"cmd": "load", "stress": self.auto_stress})
        self._model_ready = True
        if self.auto_stress and resp.get("stress_error"):
            print(f"[realspeak] Russian auto-stress unavailable: {resp['stress_error']}", flush=True)

    def load_vc(self) -> None:
        """Load only the voice-conversion model (what the macOS hybrid engine needs)."""
        ok, reason = self.availability()
        if not ok:
            raise RuntimeError(reason)
        self.worker.call({"cmd": "load_vc"})

    def unload(self) -> None:
        self._model_ready = False
        if self.worker:
            self.worker.stop()

    def synthesize(self, text: str, lang: str, voice: VoiceRef | None, params: SynthParams) -> tuple[np.ndarray, int]:
        ok, reason = self.availability()
        if not ok:
            raise RuntimeError(reason)
        stability = float(np.clip(params.stability, 0, 1))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.wav"
            self.worker.call(
                {
                    "cmd": "tts",
                    "text": text,
                    "lang": lang,
                    "ref": str(voice.path) if voice else None,
                    "stress": self.auto_stress,
                    "out": str(out),
                    "exaggeration": 0.25 + 0.75 * float(np.clip(params.expressiveness, 0, 1)),
                    "cfg_weight": 0.3 + 0.4 * stability,
                    "temperature": 0.55 + 0.45 * (1 - stability),
                    "seed": params.seed,
                }
            )
            audio = au.load_audio(out, au.TARGET_SR)
        if abs(params.speed - 1.0) > 0.01:
            audio = au.time_stretch(audio, au.TARGET_SR, params.speed)
        return audio, au.TARGET_SR

    def stressed(self, text: str) -> str | None:
        """Russian text with the stress marks Chatterbox will use (None if not running)."""
        if not self.loaded:
            return None
        return self.worker.call({"cmd": "stress", "text": text, "auto": self.auto_stress})["text"]

    def convert_voice(self, audio: np.ndarray, sr: int, voice: VoiceRef) -> np.ndarray:
        """Re-voice ``audio`` with the reference timbre (Chatterbox VC)."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.wav"
            out = Path(tmp) / "vc.wav"
            au.save_audio(audio, sr, src, "wav")
            self.worker.call({"cmd": "vc", "src": str(src), "ref": str(voice.path), "out": str(out)})
            return au.load_audio(out, sr)
