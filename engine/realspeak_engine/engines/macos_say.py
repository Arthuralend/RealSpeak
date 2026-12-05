"""Built-in macOS voices (the `say` command / Apple speech synthesis).

Used on its own it reads text with a stock Apple voice (Milena, Yuri,
Samantha…): instant, offline, nothing to download, and Apple's Russian stress
is usually right. With a cloned voice selected the pipeline then re-voices the
result with Chatterbox voice conversion, so the words and stress come from
macOS and the timbre from the user's sample ("hybrid" mode).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .. import audio as au
from .base import Engine, SynthParams, VoiceRef

# Joke / sound-effect voices and the retro Eloquence voices: never pick these
# automatically (they can still be chosen by hand).
_NOVELTY = {
    "albert", "bad news", "bahh", "bells", "boing", "bubbles", "cellos", "good news",
    "jester", "organ", "superstar", "trinoids", "whisper", "wobble", "zarvox",
    "fred", "junior", "kathy", "ralph", "eddy", "flo", "grandma", "grandpa",
    "reed", "rocko", "sandy", "shelley",
}
# Natural-sounding stock voices, best first (used when no Premium/Enhanced voice is installed)
_PREFERRED = {
    "ru": ["milena", "yuri", "katya"],
    "en": ["ava", "zoe", "evan", "nathan", "samantha", "allison", "susan", "tom", "alex", "daniel", "karen"],
}
_LINE = re.compile(r"^(?P<name>.+?)\s+(?P<locale>[a-z]{2,3}[_-][A-Za-z0-9]+)\s+#\s?(?P<sample>.*)$")
# The default speaking rate of Apple voices, in words per minute
_BASE_RATE = 180


@dataclass
class SystemVoice:
    name: str
    locale: str  # ru_RU, en_US, ...
    lang: str  # ru, en, ...
    quality: str  # premium | enhanced | default
    novelty: bool

    def to_dict(self) -> dict:
        return asdict(self)


def parse_voices(output: str) -> list[SystemVoice]:
    """Parse ``say -v '?'`` output."""
    voices = []
    for line in output.splitlines():
        m = _LINE.match(line.rstrip())
        if not m:
            continue
        name = m["name"].strip()
        locale = m["locale"].replace("-", "_")
        low = name.lower()
        quality = "premium" if "(premium)" in low else "enhanced" if "(enhanced)" in low else "default"
        base = re.sub(r"\s*\(.*\)\s*$", "", low)
        voices.append(SystemVoice(name, locale, locale.split("_")[0].lower(), quality, base in _NOVELTY))
    return voices


def pick_voice(voices: list[SystemVoice], lang: str) -> SystemVoice | None:
    """Best installed voice for ``lang``: Premium > Enhanced > known natural voices > any."""
    usable = [v for v in voices if v.lang == lang and not v.novelty]
    if not usable:
        return None
    preferred = _PREFERRED.get(lang, [])

    def rank(v: SystemVoice):
        base = re.sub(r"\s*\(.*\)\s*$", "", v.name.lower())
        q = {"premium": 0, "enhanced": 1}.get(v.quality, 2)
        pref = preferred.index(base) if base in preferred else len(preferred)
        us = 0 if v.locale in ("en_US", "ru_RU") else 1
        return (q, pref, us, v.name)

    return sorted(usable, key=rank)[0]


def clean_for_say(text: str) -> str:
    """Drop RealSpeak's manual stress marks and keep `say` from reading options."""
    text = re.sub(r"\+(?=[аеёиоуыэюяАЕЁИОУЫЭЮЯ])", "", text)
    text = text.replace("́", "")
    return text.lstrip("-– ").strip()


class MacOSVoiceEngine(Engine):
    id = "macos"
    name = "Голос macOS → ваш тембр"
    languages = ("ru", "en")
    backend = "Apple Speech + Chatterbox VC"
    supports_cloning = True  # through Chatterbox voice conversion in the pipeline
    supports_expressiveness = False
    max_chunk_chars = 400
    #: Re-voice the output with the selected cloned voice (done by the pipeline)
    wants_voice_conversion = True

    def __init__(self, voice_ru: str = "", voice_en: str = ""):
        self.voice_names = {"ru": voice_ru, "en": voice_en}
        self._voices: list[SystemVoice] | None = None
        self._lock = threading.Lock()

    def availability(self) -> tuple[bool, str]:
        if sys.platform != "darwin" or not shutil.which("say"):
            return False, "Только на macOS"
        return True, ""

    @property
    def loaded(self) -> bool:
        return self.availability()[0]

    def system_voices(self, refresh: bool = False) -> list[SystemVoice]:
        with self._lock:
            if self._voices is None or refresh:
                if not self.availability()[0]:
                    return []
                out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=30).stdout
                self._voices = parse_voices(out)
            return list(self._voices)

    def voice_for(self, lang: str) -> str:
        chosen = self.voice_names.get(lang) or ""
        voices = self.system_voices()
        if chosen and any(v.name == chosen for v in voices):
            return chosen
        best = pick_voice(voices, lang)
        if best is None:
            raise RuntimeError(
                f"В macOS нет голоса для языка «{lang}». Добавьте его: Системные настройки → "
                "Универсальный доступ → Устный контент → Системный голос → Управление голосами."
            )
        return best.name

    def synthesize(self, text: str, lang: str, voice: VoiceRef | None, params: SynthParams) -> tuple[np.ndarray, int]:
        ok, reason = self.availability()
        if not ok:
            raise RuntimeError(reason)
        text = clean_for_say(text)
        name = self.voice_for(lang)
        sr = au.TARGET_SR
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "say.wav"
            cmd = ["say", "-v", name, "-o", str(out), "--file-format=WAVE", f"--data-format=LEI16@{sr}"]
            if abs(params.speed - 1.0) > 0.01:
                cmd += ["-r", str(int(_BASE_RATE * params.speed))]
            proc = subprocess.run([*cmd, text], capture_output=True, text=True, timeout=120)
            if proc.returncode != 0 or not out.exists():
                raise RuntimeError(f"macOS не смог озвучить текст голосом «{name}»: {proc.stderr.strip()}")
            audio = au.load_audio(out, sr)
        return audio, sr
