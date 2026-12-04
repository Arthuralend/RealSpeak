#!/usr/bin/env bash
# Builds RealSpeak.app (SwiftUI) into ./build. Requires Xcode 15+ / Swift 5.9+.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/build/RealSpeak.app"

swift build -c release --package-path "$REPO/app"
BIN="$(swift build -c release --package-path "$REPO/app" --show-bin-path)/RealSpeak"

rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
cp "$BIN" "$OUT/Contents/MacOS/RealSpeak"
cp "$REPO/app/Resources/Info.plist" "$OUT/Contents/Info.plist"
if [[ -f "$REPO/app/Resources/AppIcon.icns" ]]; then
  cp "$REPO/app/Resources/AppIcon.icns" "$OUT/Contents/Resources/"
  /usr/libexec/PlistBuddy -c "Add :CFBundleIconFile string AppIcon" "$OUT/Contents/Info.plist" || true
fi

# Ad-hoc signature so macOS can grant microphone permission to the bundle
codesign --force --sign - "$OUT"

echo "Built: $OUT"
echo "Run:   open \"$OUT\"   (or drag it to /Applications)"
