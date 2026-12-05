#!/usr/bin/env bash
# Chatterbox Multilingual (PyTorch + Metal/MPS) for Russian/English with emotion
# control, plus voice conversion used to boost Armenian timbre similarity.
# It lives in its own venv because its pinned dependencies clash with mlx-audio.
#   ./scripts/setup_chatterbox.sh [--preload]
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

SUPPORT="$HOME/Library/Application Support/RealSpeak"
VENV="$SUPPORT/chatterbox-venv"

command -v uv >/dev/null 2>&1 || { echo "Run scripts/setup_engine.sh first (installs uv)." >&2; exit 1; }

mkdir -p "$SUPPORT"
uv venv --python 3.11 --allow-existing "$VENV"
# setuptools<81 provides pkg_resources: without it Chatterbox's watermarker
# (resemble-perth) silently fails to import and every model load crashes with
# "'NoneType' object is not callable". uv venvs don't include setuptools.
# ruaccent marks Russian stress (Chatterbox was trained on stress-marked Russian)
uv pip install --python "$VENV/bin/python" "chatterbox-tts>=0.1.7" "setuptools<81" "ruaccent>=1.6"

echo "==> Checking Chatterbox installation…"
"$VENV/bin/python" -W ignore - <<'PY'
import perth
if perth.PerthImplicitWatermarker is None:
    raise SystemExit("resemble-perth watermarker failed to import (pkg_resources missing?)")
import chatterbox.mtl_tts, chatterbox.vc  # noqa: F401
import ruaccent  # noqa: F401
print("Chatterbox imports OK")
PY

# Point the engine at this interpreter
"$VENV/bin/python" - "$SUPPORT/settings.json" "$VENV/bin/python" <<'PY'
import json, sys, pathlib
path, py = pathlib.Path(sys.argv[1]), sys.argv[2]
data = json.loads(path.read_text()) if path.exists() else {}
data["chatterbox_python"] = py
path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
print(f"Configured chatterbox_python = {py}")
PY

if [[ "${1:-}" == "--preload" ]]; then
  echo "==> Downloading Chatterbox models (~3 GB)…"
  # A failed download is not fatal: the models are fetched again on first use.
  "$VENV/bin/python" -W ignore -c "
from chatterbox.mtl_tts import ChatterboxMultilingualTTS as M
M.from_pretrained(device='cpu')
from chatterbox.vc import ChatterboxVC as V
V.from_pretrained('cpu')
print('Chatterbox models ready.')
" || echo "REALSPEAK-WARNING: Модели Chatterbox не скачались сейчас — они скачаются при первом использовании."
  echo "==> Downloading Russian stress models (RUAccent)…"
  "$VENV/bin/python" -W ignore -c "
from ruaccent import RUAccent
a = RUAccent(); a.load(omograph_model_size='turbo3.1', use_dictionary=True)
print('RUAccent ready:', a.process_all('В старинном замке на горе жил мастер.'))
" || echo "REALSPEAK-WARNING: Модели ударений не скачались сейчас — они скачаются при первой озвучке на русском."
fi
echo "Chatterbox installed."
