"""Voice library: cloned voices built from user-provided samples."""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import audio as au


@dataclass
class Sample:
    file: str  # cleaned 24 kHz wav, relative to the voice folder
    original: str  # original upload, relative to the voice folder
    transcript: str = ""
    report: dict = field(default_factory=dict)


@dataclass
class Voice:
    id: str
    name: str
    language: str = "auto"  # native language of the speaker (hint)
    description: str = ""
    created_at: float = field(default_factory=time.time)
    samples: list[Sample] = field(default_factory=list)
    primary: int = 0  # index of the sample used as cloning reference
    consent: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        d["sample_count"] = len(self.samples)
        return d


class VoiceLibrary:
    def __init__(self, root: Path):
        self.root = root / "voices"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ #
    def _dir(self, voice_id: str) -> Path:
        if not voice_id or "/" in voice_id or ".." in voice_id:
            raise KeyError(voice_id)
        return self.root / voice_id

    def _save(self, voice: Voice) -> None:
        d = self._dir(voice.id)
        d.mkdir(parents=True, exist_ok=True)
        (d / "voice.json").write_text(json.dumps(asdict(voice), ensure_ascii=False, indent=2), "utf-8")

    def _read(self, path: Path) -> Voice:
        raw = json.loads(path.read_text("utf-8"))
        raw["samples"] = [Sample(**s) for s in raw.get("samples", [])]
        return Voice(**raw)

    # ------------------------------------------------------------------ #
    def list(self) -> list[Voice]:
        with self._lock:
            voices = []
            for p in sorted(self.root.glob("*/voice.json")):
                try:
                    voices.append(self._read(p))
                except Exception:
                    continue
            return sorted(voices, key=lambda v: v.created_at)

    def get(self, voice_id: str) -> Voice:
        with self._lock:
            path = self._dir(voice_id) / "voice.json"
            if not path.exists():
                raise KeyError(voice_id)
            return self._read(path)

    def create(self, name: str, language: str, description: str, consent: bool) -> Voice:
        if not consent:
            raise PermissionError(
                "Voice cloning requires confirmation that you own this voice or have the speaker's permission."
            )
        voice = Voice(id=uuid.uuid4().hex[:12], name=name.strip() or "Voice", language=language,
                      description=description, consent=True)
        with self._lock:
            self._save(voice)
        return voice

    def add_sample(self, voice_id: str, upload: Path, filename: str, transcript: str = "") -> Voice:
        with self._lock:
            voice = self.get(voice_id)
            d = self._dir(voice_id)
            idx = len(voice.samples)
            suffix = Path(filename).suffix.lower() or ".wav"
            original = f"original_{idx}{suffix}"
            shutil.copy(upload, d / original)
            raw = au.load_audio(d / original, au.TARGET_SR)
            report = au.speech_quality_report(raw, au.TARGET_SR)
            cleaned = au.prepare_reference(raw, au.TARGET_SR)
            if cleaned.size < au.TARGET_SR:  # < 1 s of speech
                (d / original).unlink(missing_ok=True)
                raise ValueError("No usable speech found in the sample (need at least a few seconds).")
            clean_name = f"sample_{idx}.wav"
            au.save_audio(cleaned, au.TARGET_SR, d / clean_name, "wav")
            report["used_seconds"] = round(len(cleaned) / au.TARGET_SR, 2)
            voice.samples.append(Sample(file=clean_name, original=original, transcript=transcript, report=report))
            # Prefer the sample with the best duration/SNR as primary reference
            voice.primary = max(
                range(len(voice.samples)),
                key=lambda i: _sample_score(voice.samples[i].report),
            )
            self._save(voice)
            return voice

    def update(self, voice_id: str, changes: dict) -> Voice:
        with self._lock:
            voice = self.get(voice_id)
            for key in ("name", "language", "description"):
                if changes.get(key) is not None:
                    setattr(voice, key, changes[key])
            if changes.get("primary") is not None:
                p = int(changes["primary"])
                if 0 <= p < len(voice.samples):
                    voice.primary = p
            transcripts = changes.get("transcripts")
            if isinstance(transcripts, dict):
                for k, text in transcripts.items():
                    i = int(k)
                    if 0 <= i < len(voice.samples):
                        voice.samples[i].transcript = text
            self._save(voice)
            return voice

    def delete_sample(self, voice_id: str, index: int) -> Voice:
        with self._lock:
            voice = self.get(voice_id)
            if not 0 <= index < len(voice.samples):
                raise KeyError(index)
            s = voice.samples.pop(index)
            d = self._dir(voice_id)
            (d / s.file).unlink(missing_ok=True)
            (d / s.original).unlink(missing_ok=True)
            voice.primary = min(voice.primary, max(0, len(voice.samples) - 1))
            self._save(voice)
            return voice

    def delete(self, voice_id: str) -> None:
        with self._lock:
            shutil.rmtree(self._dir(voice_id), ignore_errors=True)

    def reference(self, voice_id: str, lang: str | None = None) -> tuple[Path, str]:
        """Cleaned sample to clone from, and its transcript.

        Intonation and accent are copied from the sample, so for each language
        prefer a sample spoken in that language (detected from its transcript);
        otherwise use the primary (★) sample.
        """
        voice = self.get(voice_id)
        if not voice.samples:
            raise ValueError(f"Voice '{voice.name}' has no samples yet")
        index = voice.primary
        if lang:
            from .text import detect_language

            def lang_of(i: int) -> str | None:
                t = voice.samples[i].transcript.strip()
                return detect_language(t) if t else None

            if lang_of(voice.primary) != lang:
                matches = [i for i in range(len(voice.samples)) if lang_of(i) == lang]
                if matches:
                    index = max(matches, key=lambda i: _sample_score(voice.samples[i].report))
        s = voice.samples[index]
        return self._dir(voice_id) / s.file, s.transcript

    def sample_path(self, voice_id: str, index: int) -> Path:
        voice = self.get(voice_id)
        return self._dir(voice_id) / voice.samples[index].file


def _sample_score(report: dict) -> float:
    dur = min(report.get("used_seconds", report.get("duration", 0.0)), 12.0)
    snr = min(report.get("snr_db", 0.0), 40.0)
    return dur * 2 + snr * 0.5 - report.get("clipping", 0.0) * 1000
