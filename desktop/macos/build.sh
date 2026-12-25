#!/bin/bash
# Build the universal app shell. Add Resources/runtime and Resources/server.py
# before signing the finished app.
set -euo pipefail
if [[ $# -lt 2 || $# -gt 3 || $1 != *.app || ! $2 =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Usage: $0 '/path/Harness Mux.app' 1.3.0 [app.icns]" >&2
    exit 2
fi
src=$(cd "$(dirname "$0")" && pwd)
out=$1/Contents
version=$2
icon=${3:-"$src/../assets/app.icns"}
build=$(mktemp -d "${TMPDIR:-/tmp}/hmux-shell.XXXXXXXX")
trap 'rm -rf "$build"' EXIT
sdk=$(xcrun --sdk macosx --show-sdk-path)
for arch in arm64 x86_64; do
    xcrun swiftc -sdk "$sdk" -target "$arch-apple-macosx13.0" -O -swift-version 5 \
        -parse-as-library -module-name HarnessMux -module-cache-path "${HMUX_SWIFT_CACHE:-$build/modules}" \
        -framework AppKit -framework WebKit -framework UniformTypeIdentifiers \
        "$src/main.swift" -o "$build/$arch"
done
xcrun lipo -create "$build/arm64" "$build/x86_64" -output "$build/Harness Mux"
xcrun lipo "$build/Harness Mux" -verify_arch arm64 x86_64
mkdir -p "$out/MacOS" "$out/Resources"
install -m 755 "$build/Harness Mux" "$out/MacOS/Harness Mux"
install -m 644 "$icon" "$out/Resources/app.icns"
cat > "$out/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key><string>en</string>
    <key>CFBundleLocalizations</key><array><string>en</string><string>zh-Hans</string></array>
    <key>CFBundleName</key><string>Harness Mux</string>
    <key>CFBundleDisplayName</key><string>Harness Mux</string>
    <key>CFBundleIdentifier</key><string>com.victorxiaoyuye.harnessmux</string>
    <key>CFBundleExecutable</key><string>Harness Mux</string>
    <key>CFBundleIconFile</key><string>app.icns</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$version</string>
    <key>CFBundleVersion</key><string>$version</string>
    <key>LSMinimumSystemVersion</key><string>13.0</string>
    <key>LSApplicationCategoryType</key><string>public.app-category.developer-tools</string>
    <key>NSPrincipalClass</key><string>NSApplication</string>
    <key>NSHighResolutionCapable</key><true/>
    <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict>
</plist>
PLIST
plutil -lint "$out/Info.plist"
