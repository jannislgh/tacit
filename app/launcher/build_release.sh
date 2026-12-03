#!/bin/bash
# Baut eine eigenstaendige Tacit.app fuer GitHub Releases (Apple Silicon).
#
# Im Unterschied zu build_app.sh steckt hier alles im Bundle: eine eigene Python-Laufzeit,
# alle Pakete und der App-Code. Die Lippenlese-Modelle (~1 GB) laedt die App beim ersten Start
# nach ~/Library/Application Support/Tacit/ (siehe app/models.py).
#
# Aufruf:  app/launcher/build_release.sh          -> dist/Tacit.app und dist/Tacit-macOS-arm64.zip
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$(pwd)"
DIST="$ROOT/dist"
APP="$DIST/Tacit.app"
RES="$APP/Contents/Resources"
PYVER=3.12
VERSION="${VERSION:-0.3}"

command -v uv >/dev/null || { echo "uv fehlt (brew install uv)"; exit 1; }
command -v clang >/dev/null || { echo "Xcode-Befehlszeilenwerkzeuge fehlen (xcode-select --install)"; exit 1; }
[ "$(uname -m)" = "arm64" ] || { echo "Bitte auf einem Mac mit Apple Silicon bauen."; exit 1; }

rm -rf "$APP" "$DIST/Tacit-macOS-arm64.zip"
mkdir -p "$APP/Contents/MacOS" "$RES"

# 1) Eigenstaendige Python-Laufzeit (python-build-standalone ueber uv) ins Bundle kopieren
uv python install "$PYVER" >/dev/null
PYSRC="$(ls -d "$(uv python dir)"/cpython-$PYVER.*-macos-aarch64-none | sort -V | tail -1)"
[ -f "$PYSRC/lib/libpython$PYVER.dylib" ] || { echo "Python-Laufzeit nicht gefunden: $PYSRC"; exit 1; }
echo "Python: $PYSRC"
cp -R "$PYSRC" "$RES/python"
PY="$RES/python/bin/python$PYVER"
rm -f "$RES/python/lib/python$PYVER/EXTERNALLY-MANAGED"
install_name_tool -id "@rpath/libpython$PYVER.dylib" "$RES/python/lib/libpython$PYVER.dylib"

# 2) Pakete direkt in diese Laufzeit installieren
uv pip install --python "$PY" -r requirements.txt

# 3) App-Code (ohne Modelle, Aufnahmen, venv usw.)
mkdir -p "$RES/tacit"
cp -R app pipelines espnet configs hydra_configs chaplin.py LICENSE "$RES/tacit/"
rm -rf "$RES/tacit/app/launcher"

# 4) Aufraeumen: Caches, Testordner, Header und Skripte mit festen Pfaden entfernen
find "$RES" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$RES/python/lib/python$PYVER/site-packages" -type d \( -name tests -o -name test \) -prune -exec rm -rf {} +
rm -rf "$RES/python/lib/python$PYVER/test" "$RES/python/share" \
       "$RES/python/lib/python$PYVER/site-packages/torch/include"
find "$RES/python/bin" -type f ! -name "python$PYVER" ! -name python3 -delete
find "$RES/python/lib/python$PYVER/site-packages" -name "direct_url.json" -delete
find "$RES/python/lib/python$PYVER/site-packages" -name "RECORD" -path "*.dist-info/*" -delete

# Build-Pfad dieses Rechners aus der Python-Konfiguration entfernen
sed -i '' "s#$PYSRC#/install#g" "$RES/python/lib/python$PYVER"/_sysconfigdata_*.py
find "$RES/python/lib" -name "*.pc" -type f -exec sed -i '' "s#$PYSRC#/install#g" {} +

# 5) Python-Dateien vorab kompilieren (die App schreibt nichts ins signierte Bundle).
#    -s/-p: in den .pyc steht dann nur Tacit.app/..., nicht der Pfad dieses Rechners.
"$PY" -m compileall -q -j 0 -s "$DIST" -p "/Applications" "$RES/python/lib/python$PYVER" "$RES/tacit" >/dev/null || true

# 6) Nativer Starter, gegen die mitgelieferte Laufzeit gelinkt
clang -O2 -DTACIT_STANDALONE -o "$APP/Contents/MacOS/Tacit" app/launcher/main.c \
  -I"$RES/python/include/python$PYVER" -L"$RES/python/lib" -lpython"$PYVER" \
  -Wl,-rpath,@executable_path/../Resources/python/lib -mmacosx-version-min=13.0

# 7) Icon und Info.plist
ICONSET="$(mktemp -d)/AppIcon.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s app/web/icon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d app/web/icon.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$RES/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Tacit</string>
  <key>CFBundleDisplayName</key><string>Tacit</string>
  <key>CFBundleIdentifier</key><string>app.tacit.Tacit</string>
  <key>CFBundleExecutable</key><string>Tacit</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSArchitecturePriority</key><array><string>arm64</string></array>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSCameraUsageDescription</key><string>Tacit reads your lips while you record to recognize what you silently say. Images never leave your Mac.</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict>
</plist>
EOF

# 8) Ad-hoc signieren (ohne Apple-Entwicklerkonto nicht notarisiert)
codesign --force --deep --sign - "$APP"

# 9) Keine Pfade dieses Rechners im Bundle lassen
LEAKS="$(grep -rlaF -e "$HOME" -e "$(whoami)" "$APP" 2>/dev/null || true)"
if [ -n "$LEAKS" ]; then
  echo "Abbruch: Diese Dateien enthalten noch Pfade/Namen dieses Rechners:"
  echo "$LEAKS" | head -20
  exit 1
fi

# 10) Zip fuer GitHub Releases
(cd "$DIST" && ditto -c -k --keepParent Tacit.app Tacit-macOS-arm64.zip)
du -sh "$APP" "$DIST/Tacit-macOS-arm64.zip"
echo "Fertig: $DIST/Tacit-macOS-arm64.zip"
