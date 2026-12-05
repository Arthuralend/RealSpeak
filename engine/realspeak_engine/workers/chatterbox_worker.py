#!/usr/bin/env python3
"""Standalone Chatterbox worker. Runs inside its own venv (see scripts/setup_chatterbox.sh).

Protocol: one JSON object per line on stdin, one JSON reply per line on stdout.
  {"cmd": "load"}            (TTS model + Russian stress)
  {"cmd": "load_vc"}         (voice-conversion model only)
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


# --------------------------------------------------------------------------- #
# Russian stress. Chatterbox was trained on Russian text with stress marks
# (its tokenizer calls `russian_text_stresser`, which is not on PyPI and so is
# normally missing). We mark stress with RUAccent instead: it resolves
# homographs from context (за́мок / замо́к) and restores ё. Users can force a
# stress by typing "+" before the vowel: "з+амок".
# --------------------------------------------------------------------------- #
STRESS_MARK = "\u0301"  # combining acute accent, placed after the stressed vowel
_VOWELS = "аеёиоуыэюяАЕЁИОУЫЭЮЯ"


def plus_to_mark(text):
    """'прив+ет' -> 'приве́т' (the form Chatterbox's tokenizer expects)."""
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "+" and i + 1 < len(text) and text[i + 1] in _VOWELS:
            out.append(text[i + 1] + STRESS_MARK)
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


class Stresser:
    def __init__(self):
        self.model = None
        self.error = None

    def load(self):
        if self.model is None and self.error is None:
            try:
                from ruaccent import RUAccent

                acc = RUAccent()
                acc.load(omograph_model_size="turbo3.1", use_dictionary=True)
                self.model = acc
            except Exception as e:  # stress is an improvement, never a blocker
                self.error = f"{type(e).__name__}: {e}"
                print(f"[chatterbox-worker] RUAccent unavailable: {self.error}", file=sys.stderr)
        return self.model

    def apply(self, text, auto=True):
        if auto and self.load() is not None:
            try:
                text = self.model.process_all(text)
            except Exception as e:
                print(f"[chatterbox-worker] RUAccent failed: {e}", file=sys.stderr)
        return plus_to_mark(text)


class Worker:
    def __init__(self, device):
        self.device = device
        self.tts = None
        self.vc = None
        # Reference voice prepared last time: (path, mtime). Preparing a voice
        # (resample, speaker embedding, speech tokens) costs ~1-2 s, so do it
        # only when the voice changes, not for every sentence.
        self._tts_ref = None
        self._default_conds = None
        self._vc_ref = None
        self.stresser = Stresser()

    def _device(self):
        import torch

        if self.device == "mps" and not torch.backends.mps.is_available():
            return "cpu"
        return self.device

    def load_tts(self):
        if self.tts is None:
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS

            self.tts = ChatterboxMultilingualTTS.from_pretrained(device=self._device())
            self._default_conds = self.tts.conds  # built-in voice
        return self.tts

    @staticmethod
    def _key(path):
        return (path, os.path.getmtime(path)) if path else None

    def _use_voice(self, model, ref, exaggeration):
        key = self._key(ref)
        if key == self._tts_ref:
            return
        if ref:
            model.prepare_conditionals(ref, exaggeration=exaggeration)
        else:
            model.conds = self._default_conds
        self._tts_ref = key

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
            if req.get("stress", True):
                self.stresser.load()
            return {"stress": self.stresser.model is not None, "stress_error": self.stresser.error}
        if cmd == "load_vc":
            self.load_vc()
            return {}
        if cmd == "stress":  # for previews and tests
            return {"text": self.stresser.apply(req["text"], req.get("auto", True))}
        if cmd == "tts":
            model = self.load_tts()
            if req.get("seed") is not None:
                torch.manual_seed(int(req["seed"]))
            exaggeration = float(req.get("exaggeration", 0.5))
            self._use_voice(model, req.get("ref"), exaggeration)
            text = req["text"]
            if req["lang"] == "ru":
                text = self.stresser.apply(text, auto=req.get("stress", True))
                print(f"[chatterbox-worker] ru text: {text}", file=sys.stderr)
            wav = model.generate(
                text,
                language_id=req["lang"],
                audio_prompt_path=None,
                exaggeration=exaggeration,
                cfg_weight=float(req.get("cfg_weight", 0.5)),
                temperature=float(req.get("temperature", 0.8)),
            )
            torchaudio.save(req["out"], wav, model.sr)
            return {"sr": model.sr}
        if cmd == "vc":
            model = self.load_vc()
            key = self._key(req["ref"])
            if key != self._vc_ref:
                model.set_target_voice(req["ref"])
                self._vc_ref = key
            wav = model.generate(req["src"])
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
