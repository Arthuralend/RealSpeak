"""Local HTTP API used by the SwiftUI app (bound to 127.0.0.1 only)."""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import tempfile
import threading
from dataclasses import asdict, fields
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import SettingsStore, data_dir
from .engines import EngineRegistry
from .history import History
from .models import delete_models, models_report
from .pipeline import JobQueue, SynthRequest, Synthesizer
from .text import LANGUAGES, segment
from .transcribe import Transcriber
from .voices import VoiceLibrary

AUDIO_TYPES = {"wav": "audio/wav", "flac": "audio/flac", "mp3": "audio/mpeg", "m4a": "audio/mp4"}


class SynthBody(BaseModel):
    text: str = Field(..., max_length=100_000)
    voice_id: Optional[str] = None
    language: str = "auto"
    engine: str = "auto"
    speed: float = Field(1.0, ge=0.5, le=2.0)
    quality: str = "balanced"
    stability: float = Field(0.6, ge=0, le=1)
    expressiveness: float = Field(0.5, ge=0, le=1)
    style: str = ""
    seed: Optional[int] = None
    format: str = "wav"
    sentence_pause_ms: int = Field(250, ge=0, le=3000)
    paragraph_pause_ms: int = Field(650, ge=0, le=5000)


class VoicePatch(BaseModel):
    name: Optional[str] = None
    language: Optional[str] = None
    description: Optional[str] = None
    primary: Optional[int] = None
    transcripts: Optional[dict[str, str]] = None


class PreviewBody(BaseModel):
    text: str
    language: str = "auto"
    engine: str = "auto"


def body_engine(body: "PreviewBody") -> str:
    return body.engine or "auto"


def create_app(root: Path | None = None, token: str | None = None, warmup: bool = False) -> FastAPI:
    root = root or data_dir()
    settings = SettingsStore(root / "settings.json")
    registry = EngineRegistry(settings.get())
    voices = VoiceLibrary(root)
    history = History(root, settings.get().max_history)
    synth = Synthesizer(settings, registry, voices, history)
    jobs = JobQueue(synth)
    transcriber = Transcriber(settings.get().whisper_model)

    def auth(x_realspeak_token: Optional[str] = Header(default=None)) -> None:
        if token and not secrets.compare_digest(x_realspeak_token or "", token):
            raise HTTPException(401, "Bad token")

    if settings.get().preload_on_start and warmup:
        threading.Thread(target=_warmup, args=(registry,), daemon=True, name="warmup").start()

    app = FastAPI(title="RealSpeak Engine", version=__version__, dependencies=[Depends(auth)])
    app.state.jobs = jobs
    app.state.registry = registry

    # ------------------------------------------------------------------ #
    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "version": __version__,
            "data_dir": str(root),
            "languages": LANGUAGES,
            "engines": [asdict(i) for i in registry.infos()],
            "transcription": transcriber.available(),
        }

    @app.get("/settings")
    def get_settings():
        return asdict(settings.get())

    @app.put("/settings")
    def put_settings(changes: dict):
        known = {f.name for f in fields(type(settings.get()))}
        new = settings.update({k: v for k, v in changes.items() if k in known})
        registry.configure(new)
        transcriber.model_id = new.whisper_model
        return asdict(new)

    @app.post("/engines/{engine_id}/load")
    def load_engine(engine_id: str):
        try:
            engine = registry.get(engine_id)
        except KeyError as e:
            raise HTTPException(404, str(e))
        ok, reason = engine.availability()
        if not ok:
            raise HTTPException(409, reason)
        # Loading may download several GB: do it in the background
        threading.Thread(target=_safe_load, args=(engine,), daemon=True).start()
        return {"status": "loading"}

    @app.get("/macos/voices/refresh")
    def macos_voices_refresh():
        return macos_voices(refresh=True)

    @app.get("/macos/voices")
    def macos_voices(refresh: bool = False):
        """Installed macOS voices for the hybrid engine, and the ones it will use."""
        mac = registry.engines["macos"]
        voices = mac.system_voices(refresh=refresh)
        current = {}
        for lang in ("ru", "en"):
            try:
                current[lang] = mac.voice_for(lang)
            except Exception:
                current[lang] = ""
        return {
            "voices": [v.to_dict() for v in voices if v.lang in ("ru", "en")],
            "current": current,
        }

    @app.get("/models")
    def get_models():
        return models_report(settings.get())

    @app.delete("/models/{engine_id}")
    def remove_models(engine_id: str):
        try:
            registry.get(engine_id).unload()
            freed = delete_models(settings.get(), engine_id)
        except KeyError:
            raise HTTPException(404, "Unknown engine")
        return {"deleted": engine_id, "freed_bytes": freed}

    @app.post("/engines/{engine_id}/unload")
    def unload_engine(engine_id: str):
        try:
            registry.get(engine_id).unload()
        except KeyError as e:
            raise HTTPException(404, str(e))
        return {"status": "unloaded"}

    # ------------------------------------------------------------------ #
    @app.post("/preview")
    def preview(body: PreviewBody):
        """Show how the text will be split, normalized and routed."""
        out = []
        cb = registry.engines.get("chatterbox")
        for c in segment(body.text, body.language):
            item = asdict(c)
            if c.lang == "ru" and cb is not None:
                try:
                    engine, _ = registry.resolve(body_engine(body), "ru")
                    if engine is cb:
                        item["stressed"] = cb.stressed(c.text)
                except Exception:
                    pass
            out.append(item)
        return {"chunks": out}

    @app.post("/synthesize")
    def synthesize(body: SynthBody):
        if body.format not in AUDIO_TYPES:
            raise HTTPException(400, f"format must be one of {list(AUDIO_TYPES)}")
        if body.language not in ("auto", *LANGUAGES):
            raise HTTPException(400, "language must be auto, hy, ru or en")
        if body.voice_id:
            try:
                voices.get(body.voice_id)
            except KeyError:
                raise HTTPException(404, "Voice not found")
        job = jobs.submit(SynthRequest(**body.model_dump()))
        return job.public()

    @app.get("/jobs/{job_id}")
    def job_status(job_id: str):
        job = jobs.jobs.get(job_id)
        if not job:
            raise HTTPException(404, "Job not found")
        return job.public()

    @app.post("/jobs/{job_id}/cancel")
    def job_cancel(job_id: str):
        if job_id not in jobs.jobs:
            raise HTTPException(404, "Job not found")
        return jobs.cancel(job_id).public()

    # ------------------------------------------------------------------ #
    @app.get("/voices")
    def list_voices():
        return [v.to_dict() for v in voices.list()]

    @app.post("/voices")
    def create_voice(
        name: str = Form(...),
        language: str = Form("auto"),
        description: str = Form(""),
        consent: bool = Form(False),
        transcript: str = Form(""),
        files: list[UploadFile] = File(...),
    ):
        try:
            voice = voices.create(name, language, description, consent)
        except PermissionError as e:
            raise HTTPException(403, str(e))
        try:
            for f in files:
                voice = _add_sample(voice.id, f, transcript if len(files) == 1 else "")
        except ValueError as e:
            voices.delete(voice.id)
            raise HTTPException(422, str(e))
        return voice.to_dict()

    @app.get("/voices/{voice_id}")
    def get_voice(voice_id: str):
        return _voice_or_404(voice_id).to_dict()

    @app.patch("/voices/{voice_id}")
    def patch_voice(voice_id: str, body: VoicePatch):
        _voice_or_404(voice_id)
        return voices.update(voice_id, body.model_dump()).to_dict()

    @app.delete("/voices/{voice_id}")
    def delete_voice(voice_id: str):
        _voice_or_404(voice_id)
        voices.delete(voice_id)
        return {"deleted": voice_id}

    @app.post("/voices/{voice_id}/samples")
    def add_samples(voice_id: str, transcript: str = Form(""), files: list[UploadFile] = File(...)):
        _voice_or_404(voice_id)
        voice = None
        try:
            for f in files:
                voice = _add_sample(voice_id, f, transcript if len(files) == 1 else "")
        except ValueError as e:
            raise HTTPException(422, str(e))
        return voice.to_dict()

    @app.delete("/voices/{voice_id}/samples/{index}")
    def delete_sample(voice_id: str, index: int):
        _voice_or_404(voice_id)
        try:
            return voices.delete_sample(voice_id, index).to_dict()
        except KeyError:
            raise HTTPException(404, "Sample not found")

    @app.get("/voices/{voice_id}/samples/{index}/audio")
    def sample_audio(voice_id: str, index: int):
        _voice_or_404(voice_id)
        try:
            return FileResponse(voices.sample_path(voice_id, index), media_type="audio/wav")
        except IndexError:
            raise HTTPException(404, "Sample not found")

    @app.post("/voices/{voice_id}/samples/{index}/transcribe")
    def transcribe_sample(voice_id: str, index: int):
        voice = _voice_or_404(voice_id)
        if not transcriber.available():
            raise HTTPException(409, "Transcription needs mlx-audio on Apple Silicon")
        if not 0 <= index < len(voice.samples):
            raise HTTPException(404, "Sample not found")
        text = transcriber.transcribe(voices.sample_path(voice_id, index), voice.language)
        return voices.update(voice_id, {"transcripts": {str(index): text}}).to_dict()

    def _add_sample(voice_id: str, f: UploadFile, transcript: str):
        suffix = Path(f.filename or "sample.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            shutil.copyfileobj(f.file, tmp)
            tmp_path = Path(tmp.name)
        try:
            voice = voices.add_sample(voice_id, tmp_path, f.filename or "sample.wav", transcript)
        finally:
            tmp_path.unlink(missing_ok=True)
        idx = len(voice.samples) - 1
        if not transcript and transcriber.available():
            try:
                text = transcriber.transcribe(voices.sample_path(voice_id, idx), voice.language)
                voice = voices.update(voice_id, {"transcripts": {str(idx): text}})
            except Exception as e:  # transcription is a nice-to-have
                print(f"[realspeak] transcription failed: {e}")
        return voice

    def _voice_or_404(voice_id: str):
        try:
            return voices.get(voice_id)
        except KeyError:
            raise HTTPException(404, "Voice not found")

    # ------------------------------------------------------------------ #
    @app.get("/history")
    def list_history():
        return [asdict(i) for i in history.list()]

    @app.get("/history/{item_id}/audio")
    def history_audio(item_id: str):
        try:
            item = history.get(item_id)
        except KeyError:
            raise HTTPException(404, "Not found")
        path = history.path(item)
        ext = path.suffix.lstrip(".")
        return FileResponse(path, media_type=AUDIO_TYPES.get(ext, "application/octet-stream"), filename=path.name)

    @app.delete("/history/{item_id}")
    def delete_history(item_id: str):
        history.delete(item_id)
        return {"deleted": item_id}

    return app


def _warmup(registry) -> None:
    """Load every installed model in the background right after start."""
    hybrid = registry.settings.preferred_engine_ru_en == "macos"
    for engine in list(registry.engines.values()):
        if engine.id in ("mock", "macos") or not engine.availability()[0] or engine.loaded:
            continue
        if engine.id == "chatterbox" and hybrid:
            # Russian/English go through macOS voices: only the VC model is needed
            print("[realspeak] warming up Chatterbox VC…", flush=True)
            try:
                engine.load_vc()
            except Exception as e:
                print(f"[realspeak] failed to load Chatterbox VC: {e}", flush=True)
            continue
        print(f"[realspeak] warming up {engine.name}…", flush=True)
        _safe_load(engine)


def _safe_load(engine) -> None:
    try:
        engine.load()
        engine.last_error = ""
    except Exception as e:
        engine.last_error = f"Ошибка загрузки: {e}"
        print(f"[realspeak] failed to load {engine.id}: {e}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="RealSpeak local TTS engine")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("REALSPEAK_PORT", "47821")))
    ap.add_argument("--data-dir", default=None)
    args = ap.parse_args()
    if args.data_dir:
        os.environ["REALSPEAK_HOME"] = args.data_dir
    # The app passes a per-launch token so other local processes can't drive the engine.
    token = os.environ.get("REALSPEAK_TOKEN") or None

    import uvicorn

    app = create_app(token=token, warmup=True)
    print(f"[realspeak] engine {__version__} on http://{args.host}:{args.port} data={data_dir()}", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
