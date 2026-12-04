#!/usr/bin/env bash
# Optional: Chatterbox Multilingual (PyTorch + Metal/MPS) for Russian/English with
# emotion control, plus voice conversion to boost Armenian timbre similarity.
# It lives in its own venv because its pinned dependencies clash with mlx-audio.
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

SUPPORT="$HOME/Library/Application Support/RealSpeak"
VENV="$SUPPORT/chatterbox-venv"

command -v uv >/dev/null 2>&1 || { echo "Run scripts/setup_engine.sh first (installs uv)." >&2; exit 1; }

mkdir -p "$SUPPORT"
uv venv --python 3.11 --allow-existing "$VENV"
uv pip install --python "$VENV/bin/python" "chatterbox-tts>=0.1.7"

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
  "$VENV/bin/python" -c "from chatterbox.mtl_tts import ChatterboxMultilingualTTS as M; M.from_pretrained(device='cpu'); from chatterbox.vc import ChatterboxVC as V; V.from_pretrained('cpu'); print('Chatterbox ready.')"
fi
echo "Restart RealSpeak (or the engine in Settings → Engine) to use Chatterbox."
