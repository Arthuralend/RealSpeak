#!/usr/bin/env bash
# Packs build/RealSpeak.app into build/RealSpeak.dmg (drag-to-Applications layout).
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP="$REPO/build/RealSpeak.app"
DMG="$REPO/build/RealSpeak.dmg"
[[ -d "$APP" ]] || "$REPO/scripts/build_app.sh"

STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cat > "$STAGE/Как установить.txt" <<'TXT'
1. Перетащите RealSpeak в папку Applications.
2. Первый запуск: правый клик по RealSpeak → «Открыть» → «Открыть»
   (приложение не подписано сертификатом Apple Developer).
   Если macOS всё равно не пускает, выполните в Терминале:
     xattr -dr com.apple.quarantine /Applications/RealSpeak.app
3. При первом запуске нажмите «Установить движок»: скачаются Python-библиотеки
   и нейросети (~5–6 ГБ, 10–30 минут). Дальше всё работает офлайн.
TXT
rm -f "$DMG"
hdiutil create -volname "RealSpeak" -srcfolder "$STAGE" -ov -format UDZO "$DMG"
rm -rf "$STAGE"
echo "DMG: $DMG"
