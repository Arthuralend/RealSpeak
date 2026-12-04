#!/usr/bin/env bash
# Runs the engine in the foreground (useful for debugging). In the app set
# Settings → Engine → External engine URL to http://127.0.0.1:47821
set -euo pipefail
PY="${REALSPEAK_PYTHON:-$HOME/Library/Application Support/RealSpeak/venv/bin/python}"
exec "$PY" -m realspeak_engine --port "${REALSPEAK_PORT:-47821}"
