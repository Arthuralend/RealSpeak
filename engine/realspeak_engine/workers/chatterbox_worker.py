#!/usr/bin/env python3
"""Standalone Chatterbox worker. Runs inside its own venv (see scripts/setup_chatterbox.sh).

Protocol: one JSON object per line on stdin, one JSON reply per line on stdout.
  {"cmd": "load"}
  {"cmd": "tts", "text", "lang", "ref", "out", "exaggeration", "cfg_weight", "temperature", "seed"}
  {"cmd": "vc", "src", "ref", "out"}
  {"cmd": "quit"}
Only stdlib + chatterbox/torch are used so this file can live outside the engine venv.
"""

import argparse
import json
import os
import sys
import traceback

# Keep the protocol channel clean: anything the libraries print goes to stderr.
_PROTO = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
os.dup2(2, 1)
sys.stdout = sys.stderr


def reply(**payload):
    _PROTO.write(json.dumps(payload, ensure_ascii=False) + "\n")
    _PROTO.flush()


class Worker:
    def __init__(self, device):
        self.device = device
        self.tts = None
        self.vc = None

    def _device(self):
        import torch

        if self.device == "mps" and not torch.backends.mps.is_available():
            return "cpu"
        return self.device

    def load_tts(self):
        if self.tts is None:
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS

            self.tts = ChatterboxMultilingualTTS.from_pretrained(device=self._device())
        return self.tts

    def load_vc(self):
        if self.vc is None:
            from chatterbox.vc import ChatterboxVC

            self.vc = ChatterboxVC.from_pretrained(device=self._device())
        return self.vc

    def handle(self, req):
        import torch
        import torchaudio

        cmd = req.get("cmd")
        if cmd == "load":
            self.load_tts()
            return {}
        if cmd == "tts":
            model = self.load_tts()
            if req.get("seed") is not None:
                torch.manual_seed(int(req["seed"]))
            wav = model.generate(
                req["text"],
                language_id=req["lang"],
                audio_prompt_path=req.get("ref"),
                exaggeration=float(req.get("exaggeration", 0.5)),
                cfg_weight=float(req.get("cfg_weight", 0.5)),
                temperature=float(req.get("temperature", 0.8)),
            )
            torchaudio.save(req["out"], wav, model.sr)
            return {"sr": model.sr}
        if cmd == "vc":
            model = self.load_vc()
            wav = model.generate(req["src"], target_voice_path=req["ref"])
            torchaudio.save(req["out"], wav, model.sr)
            return {"sr": model.sr}
        raise ValueError(f"unknown command: {cmd}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="mps")
    args = ap.parse_args()
    try:
        import chatterbox  # noqa: F401
        import perth
    except Exception as e:  # pragma: no cover - depends on the venv
        reply(ok=False, error=f"chatterbox-tts is not installed in {sys.executable}: {e}")
        return
    if perth.PerthImplicitWatermarker is None:  # pragma: no cover - depends on the venv
        reply(ok=False, error="Chatterbox environment is incomplete (pkg_resources missing). "
                              "Reinstall Chatterbox in Settings → Models.")
        return
    worker = Worker(args.device)
    reply(ok=True, ready=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if req.get("cmd") == "quit":
                reply(ok=True)
                break
            reply(ok=True, **worker.handle(req))
        except Exception as e:
            traceback.print_exc()
            reply(ok=False, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
