import io
import sys
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from realspeak_engine.engines.chatterbox_worker_client import ChatterboxWorker
from realspeak_engine.server import create_app


def wav_bytes(seconds=8.0, sr=22050):
    t = np.arange(int(seconds * sr)) / sr
    # "speech-like": amplitude-modulated harmonics with short pauses
    x = 0.3 * np.sin(2 * np.pi * 150 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    buf = io.BytesIO()
    sf.write(buf, x.astype(np.float32), sr, format="WAV")
    return buf.getvalue()


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path, token="secret"), headers={"X-RealSpeak-Token": "secret"})


def wait(client, job_id, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] in ("done", "error", "cancelled"):
            return job
        time.sleep(0.05)
    raise TimeoutError


def test_token_required(tmp_path):
    c = TestClient(create_app(tmp_path, token="secret"))
    assert c.get("/health").status_code == 401


def test_health_lists_engines(client):
    h = client.get("/health").json()
    ids = {e["id"] for e in h["engines"]}
    assert {"omnivoice", "chatterbox", "mock"} <= ids
    assert set(h["languages"]) == {"hy", "ru", "en"}


def test_voice_requires_consent(client):
    r = client.post("/voices", data={"name": "X"}, files={"files": ("a.wav", wav_bytes(), "audio/wav")})
    assert r.status_code == 403


def test_voice_lifecycle_and_synthesis(client):
    r = client.post(
        "/voices",
        data={"name": "Anna", "language": "hy", "consent": "true", "transcript": "Բարև"},
        files={"files": ("a.wav", wav_bytes(), "audio/wav")},
    )
    assert r.status_code == 200, r.text
    voice = r.json()
    assert voice["sample_count"] == 1
    assert voice["samples"][0]["transcript"] == "Բարև"
    vid = voice["id"]

    r = client.post(f"/voices/{vid}/samples", files={"files": ("b.wav", wav_bytes(15), "audio/wav")})
    assert r.json()["sample_count"] == 2
    assert client.get(f"/voices/{vid}/samples/1/audio").status_code == 200

    body = {"text": "Բարև ձեզ։ Привет! Hello world.", "voice_id": vid, "engine": "mock", "format": "flac"}
    job = client.post("/synthesize", json=body).json()
    job = wait(client, job["id"])
    assert job["status"] == "done", job
    hist = client.get("/history").json()
    assert hist[0]["id"] == job["result_id"]
    assert hist[0]["language"] == "en+hy+ru"
    audio = client.get(f"/history/{job['result_id']}/audio")
    assert audio.status_code == 200
    data, sr = sf.read(io.BytesIO(audio.content))
    assert sr == 24000 and len(data) > sr

    assert client.patch(f"/voices/{vid}", json={"name": "Anna 2", "primary": 0}).json()["name"] == "Anna 2"
    assert client.delete(f"/voices/{vid}/samples/1").json()["sample_count"] == 1
    assert client.delete(f"/voices/{vid}").status_code == 200
    assert client.get(f"/voices/{vid}").status_code == 404


def test_auto_engine_without_models_reports_error(client):
    job = client.post("/synthesize", json={"text": "Hello"}).json()
    job = wait(client, job["id"])
    # On a machine without MLX this must fail with a clear message, not crash.
    if job["status"] == "error":
        assert "No engine available" in job["error"]


def test_bad_requests(client):
    assert client.post("/synthesize", json={"text": "x", "format": "ogg"}).status_code == 400
    assert client.post("/synthesize", json={"text": "x", "language": "de"}).status_code == 400
    assert client.post("/synthesize", json={"text": "x", "voice_id": "nope"}).status_code == 404


def test_preview(client):
    chunks = client.post("/preview", json={"text": "Привет. Hello."}).json()["chunks"]
    assert [c["lang"] for c in chunks] == ["ru", "en"] or [c["lang"] for c in chunks] == ["ru"]


def test_worker_protocol(tmp_path):
    """Drive the real worker client against a fake chatterbox worker."""
    fake = tmp_path / "fake_worker.py"
    fake.write_text(
        "import json,sys,numpy as np,soundfile as sf\n"
        "print(json.dumps({'ok':True}),flush=True)\n"
        "for line in sys.stdin:\n"
        "  r=json.loads(line)\n"
        "  if r['cmd']=='quit': print(json.dumps({'ok':True}),flush=True); break\n"
        "  if r['cmd']=='tts': sf.write(r['out'],np.zeros(24000,dtype='float32'),24000)\n"
        "  if r['cmd']=='boom': print(json.dumps({'ok':False,'error':'bad'}),flush=True); continue\n"
        "  print(json.dumps({'ok':True,'sr':24000}),flush=True)\n"
    )
    w = ChatterboxWorker(sys.executable, "cpu", script=fake)
    out = tmp_path / "o.wav"
    assert w.call({"cmd": "tts", "out": str(out)})["sr"] == 24000
    assert out.exists()
    with pytest.raises(RuntimeError):
        w.call({"cmd": "boom"})
    w.stop()
    assert not w.running


def test_models_report_and_delete(client, tmp_path, monkeypatch):
    cache = tmp_path / "hf"
    monkeypatch.setenv("HF_HUB_CACHE", str(cache))
    blob = cache / "models--ResembleAI--chatterbox" / "blobs" / "abc"
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"x" * 1000)
    r = client.get("/models").json()
    assert r["cache_dir"] == str(cache)
    assert r["engines"]["chatterbox"]["bytes"] == 1000
    assert r["engines"]["chatterbox"]["downloaded"] is True
    assert r["engines"]["omnivoice"]["downloaded"] is False
    assert client.delete("/models/chatterbox").json()["freed_bytes"] == 1000
    assert not blob.exists()
    assert client.delete("/models/nope").status_code == 404


def test_reference_prefers_sample_in_text_language(tmp_path):
    from realspeak_engine.voices import VoiceLibrary

    lib = VoiceLibrary(tmp_path)
    v = lib.create("Ani", "hy", "", consent=True)
    src = tmp_path / "a.wav"
    src.write_bytes(wav_bytes(10))
    lib.add_sample(v.id, src, "a.wav", transcript="Բարև ձեզ, ինչպես եք։")
    lib.add_sample(v.id, src, "b.wav", transcript="Здравствуйте, как дела?")
    lib.update(v.id, {"primary": 0})
    assert lib.reference(v.id, "ru")[1].startswith("Здравствуйте")
    assert lib.reference(v.id, "hy")[1].startswith("Բարև")
    # no English sample: fall back to the primary one
    assert lib.reference(v.id, "en")[1].startswith("Բարև")
