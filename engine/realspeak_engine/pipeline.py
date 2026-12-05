"""Text -> speech pipeline and background job queue."""

from __future__ import annotations

import queue
import threading
import time
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable

import numpy as np

from . import audio as au
from .config import SettingsStore
from .engines import EngineRegistry, SynthParams, VoiceRef
from .engines.chatterbox_worker_client import ChatterboxEngine
from .history import History, HistoryItem
from .text import segment
from .voices import VoiceLibrary


@dataclass
class SynthRequest:
    text: str
    voice_id: str | None = None
    language: str = "auto"  # auto | hy | ru | en
    engine: str = "auto"
    speed: float = 1.0
    quality: str = "balanced"
    stability: float = 0.6
    expressiveness: float = 0.5
    style: str = ""
    seed: int | None = None
    format: str = "wav"  # wav | flac | mp3 | m4a
    sentence_pause_ms: int = 250
    paragraph_pause_ms: int = 650


class Cancelled(Exception):
    pass


class Synthesizer:
    def __init__(self, settings: SettingsStore, registry: EngineRegistry, voices: VoiceLibrary, history: History):
        self.settings = settings
        self.registry = registry
        self.voices = voices
        self.history = history

    def run(
        self,
        req: SynthRequest,
        progress: Callable[[float, str], None] = lambda p, m: None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> tuple[HistoryItem, list[str]]:
        if not req.text.strip():
            raise ValueError("Text is empty")
        settings = self.settings.get()
        voice_name = "Default"
        refs: dict[str, VoiceRef] = {}
        if req.voice_id:
            voice = self.voices.get(req.voice_id)
            voice_name = voice.name

        def voice_for(lang: str) -> VoiceRef | None:
            if not req.voice_id:
                return None
            if lang not in refs:
                path, transcript = self.voices.reference(req.voice_id, lang)
                refs[lang] = VoiceRef(path=path, transcript=transcript, name=voice_name)
            return refs[lang]

        # Chunk with the smallest limit among engines that may be used.
        max_chars = min(e.max_chunk_chars for e in self.registry.engines.values() if e.id != "mock")
        chunks = segment(
            req.text,
            req.language,
            max_chars=max_chars,
            sentence_pause_ms=req.sentence_pause_ms,
            paragraph_pause_ms=req.paragraph_pause_ms,
        )
        if not chunks:
            raise ValueError("Nothing to read: text has no words")

        params = SynthParams(
            speed=float(np.clip(req.speed, 0.5, 2.0)),
            quality=req.quality,
            stability=req.stability,
            expressiveness=req.expressiveness,
            seed=req.seed,
            style=req.style,
        )
        warnings: list[str] = []
        pieces: list[tuple[np.ndarray, int]] = []
        engines_used: set[str] = set()
        langs_used: set[str] = set()
        sr = au.TARGET_SR
        started = time.time()

        for i, chunk in enumerate(chunks):
            if cancelled():
                raise Cancelled()
            engine, warn = self.registry.resolve(req.engine, chunk.lang)
            if warn and warn not in warnings:
                warnings.append(warn)
            if not engine.loaded:
                progress(i / len(chunks), f"Loading {engine.name} (first run downloads the model)…")
                try:
                    engine.load()
                    engine.last_error = ""
                except Exception as e:
                    engine.last_error = f"Ошибка загрузки: {e}"
                    raise
            progress(i / len(chunks), f"Speaking {i + 1}/{len(chunks)} · {chunk.lang} · {engine.name}")
            voice_ref = voice_for(chunk.lang)
            t0 = time.time()
            audio, engine_sr = engine.synthesize(chunk.text, chunk.lang, voice_ref, params)
            print(
                f"[realspeak] {engine.id} {chunk.lang} {len(chunk.text)} chars -> "
                f"{len(audio) / engine_sr:.1f} s audio in {time.time() - t0:.1f} s",
                flush=True,
            )
            audio = au.resample(np.asarray(audio, dtype=np.float32).reshape(-1), engine_sr, sr)
            audio = au.trim_silence(audio, sr, threshold_db=-45, pad_ms=40)

            # Hybrid engine (macOS voice) always takes the cloned timbre; Armenian
            # OmniVoice output optionally does (similarity boost).
            hybrid = getattr(engine, "wants_voice_conversion", False)
            boost = chunk.lang == "hy" and settings.armenian_similarity_boost and engine.id != "chatterbox"
            if voice_ref is not None and (hybrid or boost):
                cb = self.registry.engines.get("chatterbox")
                if isinstance(cb, ChatterboxEngine) and cb.availability()[0]:
                    progress(i / len(chunks), f"Переношу тембр «{voice_name}» {i + 1}/{len(chunks)}…")
                    t1 = time.time()
                    audio = cb.convert_voice(audio, sr, voice_ref)
                    audio = au.trim_silence(audio, sr, threshold_db=-45, pad_ms=40)
                    print(f"[realspeak] chatterbox VC {len(audio) / sr:.1f} s in {time.time() - t1:.1f} s", flush=True)
                elif hybrid:
                    warn = "Chatterbox не установлен — текст прочитан голосом macOS без вашего тембра"
                    if warn not in warnings:
                        warnings.append(warn)
            elif hybrid and i == 0:
                warnings.append("Голос для клонирования не выбран — прочитано системным голосом macOS")

            pieces.append((audio, chunk.pause_after_ms))
            engines_used.add(engine.name)
            langs_used.add(chunk.lang)

        progress(0.98, "Finishing…")
        full = au.concat_with_pauses(pieces, sr)
        full = au.loudness_normalize(full, sr, settings.target_lufs)
        item_id, path = self.history.new_path(req.format)
        try:
            final = au.save_audio(full, sr, path, req.format)
        except Exception as e:
            warnings.append(f"{e}; saved as WAV")
            final = au.save_audio(full, sr, path, "wav")

        item = self.history.add(
            HistoryItem(
                id=item_id,
                text=req.text,
                voice_id=req.voice_id,
                voice_name=voice_name,
                language="+".join(sorted(langs_used)),
                engine=", ".join(sorted(engines_used)),
                file=final.name,
                duration=round(len(full) / sr, 2),
                params={**asdict(req), "text": None},
                elapsed=round(time.time() - started, 2),
            )
        )
        return item, warnings


# --------------------------------------------------------------------------- #
@dataclass
class Job:
    id: str
    request: SynthRequest
    status: str = "queued"  # queued | running | done | error | cancelled
    progress: float = 0.0
    message: str = "Queued"
    result_id: str | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    cancel_flag: bool = False

    def public(self) -> dict:
        d = asdict(self)
        d.pop("request")
        d.pop("cancel_flag")
        return d


class JobQueue:
    """One worker thread: the GPU is used by one synthesis at a time."""

    def __init__(self, synth: Synthesizer):
        self.synth = synth
        self.jobs: dict[str, Job] = {}
        self._q: queue.Queue[Job] = queue.Queue()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="synth-worker")
        self._thread.start()

    def submit(self, req: SynthRequest) -> Job:
        job = Job(id=uuid.uuid4().hex[:10], request=req)
        self.jobs[job.id] = job
        self._q.put(job)
        # Forget old finished jobs
        if len(self.jobs) > 200:
            for jid in sorted(self.jobs, key=lambda k: self.jobs[k].created_at)[:50]:
                if self.jobs[jid].status in ("done", "error", "cancelled"):
                    self.jobs.pop(jid, None)
        return job

    def cancel(self, job_id: str) -> Job:
        job = self.jobs[job_id]
        job.cancel_flag = True
        if job.status == "queued":
            job.status = "cancelled"
            job.message = "Cancelled"
        return job

    def _loop(self) -> None:
        while True:
            job = self._q.get()
            if job.cancel_flag:
                continue
            job.status = "running"

            def progress(p: float, msg: str, job=job) -> None:
                job.progress = round(float(p), 3)
                job.message = msg

            try:
                item, warnings = self.synth.run(job.request, progress, lambda job=job: job.cancel_flag)
                job.result_id = item.id
                job.warnings = warnings
                job.status = "done"
                job.progress = 1.0
                job.message = "Done"
            except Cancelled:
                job.status = "cancelled"
                job.message = "Cancelled"
            except Exception as e:
                traceback.print_exc()
                job.status = "error"
                job.error = str(e) or type(e).__name__
                job.message = "Failed"
