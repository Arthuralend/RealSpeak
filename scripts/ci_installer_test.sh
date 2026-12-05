#!/usr/bin/env bash
# CI only: reproduce exactly what RealSpeak.app does on first launch on a clean
# Mac, then start the engine and try to speak. Collects logs into build/ci-logs.
set -uo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP="$REPO/build/RealSpeak.app"
RES="$APP/Contents/Resources"
SUP="$HOME/Library/Application Support/RealSpeak"
LOGS="$REPO/build/ci-logs"
mkdir -p "$LOGS"
step() { echo; echo "######## $*"; }

{
step "system"; sw_vers; uname -m; /bin/bash --version | head -1; df -h "$HOME" | tail -1

step "installer (/bin/bash, like the app)"
export ENGINE_SRC="$RES/engine" ENGINE_VERSION="$(cat "$RES/engine-version.txt")" COMPONENTS="omnivoice,chatterbox"
env -u VIRTUAL_ENV /bin/bash "$RES/scripts/setup_engine.sh" --preload
echo "installer exit=$?"
echo "bundled version : $ENGINE_VERSION"
echo "installed version: $(cat "$SUP/engine-version" 2>/dev/null || echo MISSING)"
ls -la "$SUP" "$SUP/venv/bin/python" "$SUP/chatterbox-venv/bin/python" 2>&1
cat "$SUP/settings.json" 2>&1

step "engine start"
REALSPEAK_TOKEN=t PYTORCH_ENABLE_MPS_FALLBACK=1 "$SUP/venv/bin/python" -m realspeak_engine --port 47821 > "$LOGS/engine.log" 2>&1 &
ENGINE_PID=$!
for i in $(seq 1 60); do curl -sf -H 'X-RealSpeak-Token: t' localhost:47821/health > "$LOGS/health.json" && break; sleep 2; done
python3 -m json.tool "$LOGS/health.json" || echo "ENGINE DID NOT START"

speak() {  # engine language text [voice_id]
  step "synthesize engine=$1 lang=$2 voice=${4:-none}"
  VOICE=null; [[ -n "${4:-}" ]] && VOICE="\"$4\""
  JOB=$(curl -s -H 'X-RealSpeak-Token: t' -H 'Content-Type: application/json' \
    -d "{\"text\": \"$3\", \"engine\": \"$1\", \"language\": \"$2\", \"quality\": \"fast\", \"voice_id\": $VOICE}" localhost:47821/synthesize)
  echo "$JOB"
  ID=$(echo "$JOB" | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])' 2>/dev/null) || return
  for i in $(seq 1 180); do
    R=$(curl -s -H 'X-RealSpeak-Token: t' "localhost:47821/jobs/$ID")
    echo "$R" | grep -qE '"status":"(done|error|cancelled)"' && break
    sleep 5
  done
  echo "$R"
}
speak chatterbox ru "Привет! Это проверка русского языка."
speak omnivoice hy "Բարև ձեզ։ Սա հայերենի ստուգում է։"
speak auto en "Hello, this is a test."

step "hybrid: macOS voice -> Chatterbox VC"
say -v '?' | grep -E "ru_RU|en_US" | head -40
curl -s -H 'X-RealSpeak-Token: t' localhost:47821/macos/voices | python3 -m json.tool | head -30
# A "cloned" voice made from a different macOS voice, so the timbre change is audible
say -v Samantha -o "$LOGS/ref.wav" --file-format=WAVE --data-format=LEI16@24000 \
  "This is my reference recording. I speak calmly and clearly, so the voice converter can learn my timbre from it."
VOICE_ID=$(curl -s -H 'X-RealSpeak-Token: t' -F name=CI -F language=en -F consent=true \
  -F "transcript=This is my reference recording." -F "files=@$LOGS/ref.wav" localhost:47821/voices \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')
echo "voice=$VOICE_ID"
speak macos ru "Привет! Это гибридный режим: голос macOS и мой тембр." "$VOICE_ID"
speak macos en "Hello from the hybrid mode." "$VOICE_ID"
LAST=$(curl -s -H 'X-RealSpeak-Token: t' localhost:47821/history | python3 -c 'import sys,json; print(json.load(sys.stdin)[0]["id"])')
curl -s -H 'X-RealSpeak-Token: t' -o "$LOGS/hybrid-en.wav" "localhost:47821/history/$LAST/audio"
ls -la "$LOGS"/*.wav
kill $ENGINE_PID 2>/dev/null
step "russian stress as sent to Chatterbox"
grep -E "chatterbox-worker\] ru text|RUAccent|stress|macos|VC" "$LOGS/engine.log" || echo "no stress lines"

step "app launch screenshot"
open "$APP"; sleep 25
screencapture -x "$LOGS/app.png" 2>&1 || echo "screencapture failed"
osascript -e 'tell application "RealSpeak" to quit' 2>/dev/null
} 2>&1 | tee "$LOGS/ci-run.txt"

cp "$SUP/setup.log" "$LOGS/" 2>/dev/null || true
exit 0
