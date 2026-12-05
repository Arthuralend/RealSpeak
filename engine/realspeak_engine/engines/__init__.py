"""Engine registry and routing (which engine speaks which language)."""

from __future__ import annotations

from ..config import Settings
from .base import Engine, EngineInfo, SynthParams, VoiceRef
from .chatterbox_worker_client import ChatterboxEngine
from .macos_say import MacOSVoiceEngine
from .mock import MockEngine
from .omnivoice_mlx import OmniVoiceEngine

__all__ = ["Engine", "EngineInfo", "EngineRegistry", "SynthParams", "VoiceRef"]


class EngineRegistry:
    def __init__(self, settings: Settings):
        self.engines: dict[str, Engine] = {}
        self.configure(settings)

    def configure(self, settings: Settings) -> None:
        old = self.engines
        omni = old.get("omnivoice")
        if not isinstance(omni, OmniVoiceEngine) or omni.model_id != settings.omnivoice_model:
            if omni:
                omni.unload()
            omni = OmniVoiceEngine(settings.omnivoice_model)
        cb = old.get("chatterbox")
        if (
            not isinstance(cb, ChatterboxEngine)
            or cb.python != settings.chatterbox_python
            or cb.device != settings.chatterbox_device
        ):
            if cb:
                cb.unload()
            cb = ChatterboxEngine(settings.chatterbox_python, settings.chatterbox_device)
        cb.auto_stress = settings.russian_auto_stress
        mac = old.get("macos")
        if not isinstance(mac, MacOSVoiceEngine):
            mac = MacOSVoiceEngine()
        mac.voice_names = {"ru": settings.macos_voice_ru, "en": settings.macos_voice_en}
        self.engines = {
            "omnivoice": omni,
            "chatterbox": cb,
            "macos": mac,
            "mock": old.get("mock") or MockEngine(),
        }
        self.settings = settings

    def get(self, engine_id: str) -> Engine:
        if engine_id not in self.engines:
            raise KeyError(f"Unknown engine '{engine_id}'")
        return self.engines[engine_id]

    def infos(self) -> list[EngineInfo]:
        return [e.info() for e in self.engines.values()]

    def resolve(self, requested: str, lang: str) -> tuple[Engine, str | None]:
        """Return (engine, warning) for a chunk in ``lang``."""
        if requested and requested != "auto":
            engine = self.get(requested)
            if lang in engine.languages:
                ok, reason = engine.availability()
                if not ok:
                    raise RuntimeError(f"{engine.name}: {reason}")
                return engine, None
            fallback, _ = self.resolve("auto", lang)
            return fallback, f"{engine.name} does not support '{lang}', used {fallback.name} instead"

        candidates = []
        if lang in ("ru", "en"):
            candidates.append(self.settings.preferred_engine_ru_en)
        candidates += ["omnivoice", "chatterbox"]
        reasons = []
        for cid in candidates:
            engine = self.engines.get(cid)
            if engine is None or lang not in engine.languages:
                continue
            ok, reason = engine.availability()
            if ok:
                return engine, None
            reasons.append(f"{engine.name}: {reason}")
        raise RuntimeError("No engine available for '%s'. %s" % (lang, " | ".join(reasons)))
