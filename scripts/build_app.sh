#!/usr/bin/env bash
# Builds RealSpeak.app (SwiftUI) into ./build. Requires Xcode 15+ / Swift 5.9+.
# The Python engine source and its installer are bundled into Resources so the
# app can set itself up on first launch.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/build/RealSpeak.app"
VERSION="$(grep -m1 '^version' "$REPO/engine/pyproject.toml" | cut -d'"' -f2)"
BUILD_ID="${VERSION}-$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || date +%s)"

swift build -c release --arch arm64 --package-path "$REPO/app"
BIN="$(swift build -c release --arch arm64 --package-path "$REPO/app" --show-bin-path)/RealSpeak"

rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources/scripts"
cp "$BIN" "$OUT/Contents/MacOS/RealSpeak"
cp "$REPO/app/Resources/Info.plist" "$OUT/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$OUT/Contents/Info.plist"

# Engine source (without tests/caches) + installer
rsync -a --exclude '__pycache__' --exclude '*.egg-info' --exclude 'tests' --exclude '.pytest_cache' \
  "$REPO/engine/" "$OUT/Contents/Resources/engine/"
cp "$REPO/scripts/setup_engine.sh" "$REPO/scripts/setup_chatterbox.sh" "$OUT/Contents/Resources/scripts/"
echo "$BUILD_ID" > "$OUT/Contents/Resources/engine-version.txt"

if [[ -f "$REPO/app/Resources/AppIcon.icns" ]]; then
  cp "$REPO/app/Resources/AppIcon.icns" "$OUT/Contents/Resources/"
  /usr/libexec/PlistBuddy -c "Add :CFBundleIconFile string AppIcon" "$OUT/Contents/Info.plist" || true
fi

# Ad-hoc signature (required on Apple Silicon; lets macOS grant mic access)
codesign --force --deep --sign - "$OUT"

echo "Built: $OUT ($BUILD_ID)"
