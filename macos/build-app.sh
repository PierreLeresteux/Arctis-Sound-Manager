#!/usr/bin/env bash
# Build "Arctis Sound Manager.app", the self-contained macOS app, and a DMG
# to hand it out: dist/<arch>/Arctis Sound Manager.app and
# dist/Arctis-Sound-Manager-<version>-<arch>.dmg. See docs/macos.md.
#
#   ./macos/build-app.sh            for this Mac's processor
#   ./macos/build-app.sh x86_64     for Intel Macs, from Apple silicon (Rosetta)
#   ./macos/build-app.sh arm64      for Apple silicon
#
# Needs uv and Xcode's command line tools; nothing from Homebrew.
set -euo pipefail

cd "$(dirname "$0")/.."

ARCH=${1:-$(uname -m)}
case $ARCH in
    arm64|x86_64) ;;
    *) echo "usage: $0 [arm64|x86_64]" >&2; exit 2 ;;
esac

# The oldest macOS the app runs on: PySide6 6.11's binaries need 15
# (pyproject.toml). The spec writes it in Info.plist, build-dbus.sh builds
# for it, and check-bundle.py checks every binary against it.
export MACOSX_DEPLOYMENT_TARGET=15.0

# A Python for that processor (an Intel one runs through Rosetta, and uv
# then picks the Intel wheels), in its own environment, managed by uv and
# downloaded if missing: PyInstaller needs libpython as a shared library,
# which the Python behind a checkout's .venv often lacks (pyenv's default
# build, for one).
export UV_PROJECT_ENVIRONMENT="$PWD/build/app-venv-$ARCH"
export UV_PYTHON_PREFERENCE=only-managed
export UV_PYTHON="cpython-3.13-macos-$ARCH-none"
uv python install -q "$UV_PYTHON"
uv sync --frozen --no-dev

./macos/build-dbus.sh

# The app icon, at every size macOS asks for.
iconset=build/ASM.iconset
rm -rf "$iconset" && mkdir -p "$iconset"
for size in 16 32 128 256 512; do
    sips -z $size $size docs/images/asm-logo.png --out "$iconset/icon_${size}x${size}.png" >/dev/null
    double=$((size * 2))
    sips -z $double $double docs/images/asm-logo.png --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o build/ASM.icns

dist=dist/$ARCH
uv run --frozen --no-dev --with 'pyinstaller>=6.11' pyinstaller --noconfirm --clean \
    --distpath "$dist" --workpath "build/pyinstaller-$ARCH" macos/asm.spec
app="$dist/Arctis Sound Manager.app"

# Every binary for this processor and that macOS, and the whole bundle
# signed (ad hoc: no Apple developer certificate) and unaltered.
python3 macos/check-bundle.py "$app" "$MACOSX_DEPLOYMENT_TARGET" "$ARCH"
codesign --verify --deep --strict "$app"

# The DMG: the app next to a link to Applications, to drag it onto.
version=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -1)
dmg="dist/Arctis-Sound-Manager-$version-$ARCH.dmg"
stage=build/dmg-$ARCH
rm -rf "$stage" && mkdir -p "$stage"
ditto "$app" "$stage/Arctis Sound Manager.app"
ln -s /Applications "$stage/Applications"
hdiutil create -quiet -volname "Arctis Sound Manager" -srcfolder "$stage" -ov -format UDZO "$dmg"
rm -rf "$stage"

echo "Built: $app"
echo "       $dmg"
