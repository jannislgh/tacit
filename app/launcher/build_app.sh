#!/bin/bash
# Baut Tacit.app im Projektordner (nativer Starter + Info.plist + Icon).
# Wird von start.sh automatisch aufgerufen, wenn noetig.
set -e
cd "$(dirname "$0")/../.."
ROOT="$(pwd)"
APP="$ROOT/Tacit.app"

if ! command -v clang >/dev/null 2>&1; then
  echo "Hinweis: Ohne Xcode-Befehlszeilenwerkzeuge (xcode-select --install) kann Tacit.app nicht gebaut werden."
  exit 1
fi

PYHOME="$(.venv/bin/python -c 'import sys; print(sys.base_prefix)')"
PYVER="$(.venv/bin/python -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

clang -O2 -o "$APP/Contents/MacOS/Tacit" app/launcher/main.c \
  -I"$PYHOME/include/python$PYVER" -L"$PYHOME/lib" -lpython"$PYVER" \
  -Wl,-rpath,"$PYHOME/lib" -mmacosx-version-min=13.0

# App-Icon (.icns) aus dem PNG erzeugen
ICONSET="$(mktemp -d)/AppIcon.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s app/web/icon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d app/web/icon.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Tacit</string>
  <key>CFBundleDisplayName</key><string>Tacit</string>
  <key>CFBundleIdentifier</key><string>local.tacit.app</string>
  <key>CFBundleExecutable</key><string>Tacit</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.3</string>
  <key>CFBundleVersion</key><string>3</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSSupportsAutomaticGraphicsSwitching</key><true/>
  <key>NSCameraUsageDescription</key><string>Tacit schaut dir während der Aufnahme auf die Lippen, um zu erkennen, was du stumm sagst. Die Bilder verlassen deinen Mac nicht.</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict>
</plist>
EOF

# Lokal (ad hoc) signieren, damit macOS die Berechtigungen der App zuordnen kann
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
echo "Tacit.app gebaut."
