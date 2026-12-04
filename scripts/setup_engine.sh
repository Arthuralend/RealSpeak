#!/usr/bin/env bash
# Creates the RealSpeak engine environment (MLX + OmniVoice) on an Apple Silicon Mac.
#   ./scripts/setup_engine.sh            install
#   ./scripts/setup_engine.sh --preload  install and download models now (~3 GB)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SUPPORT="$HOME/Library/Application Support/RealSpeak"
VENV="$SUPPORT/venv"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "RealSpeak needs macOS on Apple Silicon (M1 or newer) for MLX / Metal." >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv (Python package manager)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

mkdir -p "$SUPPORT"
echo "Creating Python 3.12 environment in: $VENV"
uv venv --python 3.12 --allow-existing "$VENV"
uv pip install --python "$VENV/bin/python" -e "$REPO/engine[mlx]"

echo
echo "Engine installed. Python: $VENV/bin/python"

if [[ "${1:-}" == "--preload" ]]; then
  echo "Downloading OmniVoice and Whisper models…"
  "$VENV/bin/python" - <<'PY'
from mlx_audio.tts.utils import load as load_tts
from mlx_audio.stt.utils import load as load_stt
load_tts("mlx-community/OmniVoice-bfloat16")
load_stt("mlx-community/whisper-large-v3-turbo")
print("Models ready.")
PY
fi
