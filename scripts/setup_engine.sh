#!/usr/bin/env bash
# Installs the RealSpeak engine on an Apple Silicon Mac.
#
#   COMPONENTS=omnivoice,chatterbox ./scripts/setup_engine.sh --preload
#
# COMPONENTS (comma-separated, default "omnivoice"):
#   omnivoice   OmniVoice on MLX: Armenian + Russian + English, and Whisper (~3 GB)
#   chatterbox  Chatterbox Multilingual on PyTorch MPS: Russian + English (~4 GB)
# --preload downloads the model weights now instead of on first use.
# Re-running only adds what is missing; installed components are kept.
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
SUPPORT="$HOME/Library/Application Support/RealSpeak"
VENV="$SUPPORT/venv"
# When run by RealSpeak.app the engine source comes from the app bundle.
ENGINE_SRC="${ENGINE_SRC:-$REPO/engine}"
COMPONENTS=",${COMPONENTS:-omnivoice},"
PRELOAD="${1:-}"

want() { [[ "$COMPONENTS" == *",$1,"* ]]; }

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "RealSpeak needs macOS on Apple Silicon (M1 or newer) for MLX / Metal." >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "==> Installing uv (Python package manager)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

mkdir -p "$SUPPORT"
# Keep a copy of everything in setup.log (shown by the app, handy for bug reports)
exec > >(tee "$SUPPORT/setup.log") 2>&1
echo "==> RealSpeak setup $(date) · components: ${COMPONENTS//,/ }"
echo "==> Python environment: $VENV"
uv venv --python 3.12 --allow-existing "$VENV"

# Keep OmniVoice if it was installed before (app updates re-run this script)
EXTRAS=""
if want omnivoice || "$VENV/bin/python" -c "import mlx_audio" >/dev/null 2>&1; then
  EXTRAS="[mlx]"
fi

echo "==> Installing engine ${EXTRAS:-(core)}"
if [[ -n "${ENGINE_VERSION:-}" ]]; then
  # From the app bundle: copy the source next to the venv (the bundle may move)
  rm -rf "$SUPPORT/engine-src"
  cp -R "$ENGINE_SRC" "$SUPPORT/engine-src"
  uv pip install --python "$VENV/bin/python" --reinstall-package realspeak-engine "$SUPPORT/engine-src$EXTRAS"
else
  uv pip install --python "$VENV/bin/python" -e "$ENGINE_SRC$EXTRAS"
fi

# The engine itself is ready: from here on, failures only affect optional parts
# and must not make the app ask for installation again.
if [[ -n "${ENGINE_VERSION:-}" ]]; then
  echo "$ENGINE_VERSION" > "$SUPPORT/engine-version"
fi

if want omnivoice && [[ "$PRELOAD" == "--preload" ]]; then
  echo "==> Downloading OmniVoice and Whisper (~3 GB)…"
  "$VENV/bin/python" - <<'PY' || echo "REALSPEAK-WARNING: Модели OmniVoice/Whisper не скачались сейчас — они скачаются при первом использовании."
from mlx_audio.tts.utils import load as load_tts
from mlx_audio.stt.utils import load as load_stt
load_tts("mlx-community/OmniVoice-bfloat16")
load_stt("mlx-community/whisper-large-v3-turbo")
print("OmniVoice and Whisper ready.")
PY
fi

if want chatterbox; then
  echo "==> Installing Chatterbox (Russian/English)…"
  bash "$SCRIPTS/setup_chatterbox.sh" "$PRELOAD" \
    || echo "REALSPEAK-WARNING: Chatterbox не установился (подробности в журнале). Русский и английский будет озвучивать OmniVoice."
fi

echo "SETUP COMPLETE"
