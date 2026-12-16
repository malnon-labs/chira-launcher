#!/usr/bin/env bash
# Build Chira Launcher as an AppImage: PyInstaller bundles Python + Qt into one folder, appimagetool packs it.
#
#   packaging/build-appimage.sh            -> dist/Chira_Launcher-<version>-x86_64.AppImage
#
# Needs Python 3.12+ (PYTHON=... to pick one) and internet for pip and appimagetool. Build on the oldest
# distro you want to support (the release workflow uses Ubuntu 22.04): an AppImage runs only on systems
# with the same or a newer glibc.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
APPIMAGETOOL_VERSION="${APPIMAGETOOL_VERSION:-1.9.0}"
BUILD="$ROOT/build/appimage"
VERSION="$(sed -n 's/^APP_VERSION = "\(.*\)".*/\1/p' "$ROOT/chira_settings.py")"
[ -n "$VERSION" ] || { echo "APP_VERSION not found in chira_settings.py" >&2; exit 1; }

for tool in curl file desktop-file-validate; do
    command -v "$tool" >/dev/null || { echo "Missing $tool (Debian/Ubuntu: apt install curl file desktop-file-utils)" >&2; exit 1; }
done

rm -rf "$BUILD"
mkdir -p "$BUILD" "$ROOT/dist"

echo "== Python environment"
"$PYTHON" -m venv "$BUILD/venv"
"$BUILD/venv/bin/pip" install --quiet --upgrade pip
"$BUILD/venv/bin/pip" install --quiet -r "$ROOT/requirements.txt" "pyinstaller>=6.10"

echo "== Translations"
rm -rf "$BUILD/translations"; mkdir -p "$BUILD/translations"
for ts in "$ROOT"/translations/chira_*.ts; do
    name=$(basename "$ts" .ts)
    [ "$name" = chira_template ] || "$BUILD/venv/bin/pyside6-lrelease" "$ts" -qm "$BUILD/translations/$name.qm"
done

echo "== PyInstaller"
"$BUILD/venv/bin/pyinstaller" --noconfirm --clean --onedir --name chira \
    --distpath "$BUILD/dist" --workpath "$BUILD/work" --specpath "$BUILD" \
    --add-data "$ROOT/packaging/chira.png:." \
    --add-data "$ROOT/icons:icons" \
    --add-data "$BUILD/translations:translations" \
    --paths "$ROOT" "$ROOT/launcher.py"

echo "== AppDir"
APPDIR="$BUILD/Chira.AppDir"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp -a "$BUILD/dist/chira" "$APPDIR/usr/lib/chira"
cp "$ROOT/packaging/chira.desktop" "$APPDIR/chira.desktop"
cp "$ROOT/packaging/chira.desktop" "$APPDIR/usr/share/applications/chira.desktop"
cp "$ROOT/packaging/chira.svg" "$APPDIR/chira.svg"
cp "$ROOT/packaging/chira.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/chira.svg"
cp "$ROOT/LICENSE" "$APPDIR/usr/lib/chira/LICENSE"
# Qt 6.5+ needs libxcb-cursor for X11 and many distros (Mint, Ubuntu) don't install it. Next to
# libQt6XcbQpa.so (RUNPATH $ORIGIN), so only Qt finds it: the environment games inherit is untouched.
XCB_CURSOR="$(ldconfig -p | sed -n 's/.*libxcb-cursor\.so\.0 (libc6,x86-64) => //p' | head -n1)"
[ -n "$XCB_CURSOR" ] || { echo "Missing libxcb-cursor.so.0 (Debian/Ubuntu: apt install libxcb-cursor0)" >&2; exit 1; }
QPA="$(find "$APPDIR/usr/lib/chira" -name 'libQt6XcbQpa.so.6' -type f | head -n1)"   # not the symlink
[ -n "$QPA" ] || { echo "libQt6XcbQpa.so.6 not found in the bundle" >&2; exit 1; }
cp -L "$XCB_CURSOR" "$(dirname "$QPA")/libxcb-cursor.so.0"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/chira/chira" "$@"
EOF
chmod +x "$APPDIR/AppRun"

echo "== appimagetool $APPIMAGETOOL_VERSION"
TOOL="$BUILD/appimagetool"
curl -fsSL -o "$TOOL" \
    "https://github.com/AppImage/appimagetool/releases/download/$APPIMAGETOOL_VERSION/appimagetool-x86_64.AppImage"
chmod +x "$TOOL"
RUNTIME="$BUILD/runtime-x86_64"
curl -fsSL -o "$RUNTIME" "https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64"
OUT="$ROOT/dist/Chira_Launcher-$VERSION-x86_64.AppImage"
# Extract-and-run: works without FUSE (containers, CI).
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$TOOL" --no-appstream --runtime-file "$RUNTIME" "$APPDIR" "$OUT"
( cd "$ROOT/dist" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256" )
echo "== Done: $OUT"
