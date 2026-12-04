#!/usr/bin/env bash
# Creates the RealSpeak engine environment (MLX + OmniVoice) on an Apple Silicon Mac.
#   ./scripts/setup_engine.sh            install
#   ./scripts/setup_engine.sh --preload  install and download models now (~3 GB)
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SUPPORT="$HOME/Library/Application Support/RealSpeak"
VENV="$SUPPORT/venv"
# When run by RealSpeak.app the engine source comes from the app bundle.
ENGINE_SRC="${ENGINE_SRC:-$REPO/engine}"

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
if [[ -n "${ENGINE_VERSION:-}" ]]; then
  # Installed from the app bundle: copy the source next to the venv (bundle may move)
  rm -rf "$SUPPORT/engine-src"
  cp -R "$ENGINE_SRC" "$SUPPORT/engine-src"
  uv pip install --python "$VENV/bin/python" --reinstall-package realspeak-engine "$SUPPORT/engine-src[mlx]"
else
  uv pip install --python "$VENV/bin/python" -e "$ENGINE_SRC[mlx]"
fi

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

# Chatterbox (Russian/English) in its own venv. Optional: a failure here
# leaves OmniVoice working for all three languages.
if [[ "${WITH_CHATTERBOX:-0}" == "1" ]]; then
  echo "Installing Chatterbox for Russian/English…"
  bash "$(dirname "$0")/setup_chatterbox.sh" "${1:-}" \
    || echo "WARNING: Chatterbox was not installed; Russian/English will use OmniVoice."
fi

if [[ -n "${ENGINE_VERSION:-}" ]]; then
  echo "$ENGINE_VERSION" > "$SUPPORT/engine-version"
fi
echo "SETUP COMPLETE"
