"""Engine interface shared by all TTS back-ends."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class SynthParams:
    speed: float = 1.0  # 0.5 .. 2.0
    quality: str = "balanced"  # fast | balanced | best
    stability: float = 0.6  # 0 = more varied/creative, 1 = consistent
    expressiveness: float = 0.5  # emotion intensity (engines that support it)
    seed: int | None = None
    style: str = ""  # optional free-form style instruction (engine-specific)


@dataclass
class VoiceRef:
    path: Path  # cleaned 24 kHz reference wav
    transcript: str = ""
    name: str = ""


@dataclass
class EngineInfo:
    id: str
    name: str
    languages: list[str]
    backend: str  # "MLX (Metal)", "PyTorch MPS", ...
    supports_cloning: bool
    supports_expressiveness: bool
    available: bool = False
    loaded: bool = False
    reason: str = ""
    extra: dict = field(default_factory=dict)


class Engine:
    id = "base"
    name = "Base"
    languages: tuple[str, ...] = ()
    backend = ""
    supports_cloning = True
    supports_expressiveness = False
    #: Longest chunk (characters) the model handles reliably in one pass
    max_chunk_chars = 220
    #: Last error from loading the model (shown in the app), cleared on success
    last_error = ""

    def availability(self) -> tuple[bool, str]:
        return True, ""

    @property
    def loaded(self) -> bool:
        return False

    def load(self) -> None:
        """Load weights (downloads them on first use)."""

    def unload(self) -> None:
        """Free memory."""

    def synthesize(self, text: str, lang: str, voice: VoiceRef | None, params: SynthParams) -> tuple[np.ndarray, int]:
        raise NotImplementedError

    def info(self) -> EngineInfo:
        ok, reason = self.availability()
        if ok and self.last_error:
            reason = self.last_error
        return EngineInfo(
            id=self.id,
            name=self.name,
            languages=list(self.languages),
            backend=self.backend,
            supports_cloning=self.supports_cloning,
            supports_expressiveness=self.supports_expressiveness,
            available=ok,
            loaded=self.loaded,
            reason=reason,
        )
