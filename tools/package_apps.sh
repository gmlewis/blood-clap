#!/bin/sh
# Package the built SoundMatch, CLAP Harness and ScoreToDAW binaries as macOS .app bundles with icons.
#   tools/package_apps.sh [soundmatch-binary] [clap-harness-binary] [scoretodaw-binary]
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
sm_bin=${1:-"$here/soundmatch"}
hx_bin=${2:-"$here/clap_harness"}
sd_bin=${3:-"$here/scoretodaw_app"}
[ -x "$sm_bin" ] || { echo "missing $sm_bin (build: blood build soundmatch.main -o soundmatch)" >&2; exit 1; }
[ -x "$hx_bin" ] || { echo "missing $hx_bin (build: blood build clap_harness.main -o clap_harness)" >&2; exit 1; }
[ -x "$sd_bin" ] || { echo "missing $sd_bin (build: blood build scoretodaw.main -o scoretodaw_app)" >&2; exit 1; }
[ -f "$here/assets/icons/SoundMatch.icns" ] || { echo "missing icons (run: python3 tools/make_icons.py)" >&2; exit 1; }

write_plist() {
  plist=$1; name=$2; ident=$3; exe=$4; version=$5; category=$6
  cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleDisplayName</key><string>$name</string>
  <key>CFBundleExecutable</key><string>$exe</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleIconName</key><string>AppIcon</string>
  <key>CFBundleIdentifier</key><string>$ident</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>$name</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSApplicationCategoryType</key><string>$category</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
}

# --- SoundMatch.app ---
sm_app="$here/SoundMatch.app"
rm -rf "$sm_app"
mkdir -p "$sm_app/Contents/MacOS" "$sm_app/Contents/Resources/src" "$sm_app/Contents/Resources/vendor/clap"
cp "$sm_bin" "$sm_app/Contents/MacOS/soundmatch"
chmod +x "$sm_app/Contents/MacOS/soundmatch"
cp "$here/assets/icons/SoundMatch.icns" "$sm_app/Contents/Resources/AppIcon.icns"
cp "$here/src/synth.blood" "$sm_app/Contents/Resources/src/synth.blood"
cp -R "$here/vendor/clap/include" "$sm_app/Contents/Resources/vendor/clap/include"
printf 'APPL????' > "$sm_app/Contents/PkgInfo"
write_plist "$sm_app/Contents/Info.plist" "SoundMatch" "com.soundmatch.app" "soundmatch" "1.0.0" "public.app-category.music"

# --- CLAP Harness.app ---
hx_app="$here/CLAP Harness.app"
rm -rf "$hx_app"
mkdir -p "$hx_app/Contents/MacOS" "$hx_app/Contents/Resources"
cp "$hx_bin" "$hx_app/Contents/MacOS/clap_harness"
chmod +x "$hx_app/Contents/MacOS/clap_harness"
cp "$here/assets/icons/CLAPHarness.icns" "$hx_app/Contents/Resources/AppIcon.icns"
printf 'APPL????' > "$hx_app/Contents/PkgInfo"
write_plist "$hx_app/Contents/Info.plist" "CLAP Harness" "com.soundmatch.clap-harness" "clap_harness" "1.0.0" "public.app-category.developer-tools"

# --- ScoreToDAW.app ---
sd_app="$here/ScoreToDAW.app"
rm -rf "$sd_app"
mkdir -p "$sd_app/Contents/MacOS" "$sd_app/Contents/Resources"
cp "$sd_bin" "$sd_app/Contents/MacOS/scoretodaw"
chmod +x "$sd_app/Contents/MacOS/scoretodaw"
cp "$here/assets/icons/ScoreToDAW.icns" "$sd_app/Contents/Resources/AppIcon.icns"
printf 'APPL????' > "$sd_app/Contents/PkgInfo"
write_plist "$sd_app/Contents/Info.plist" "ScoreToDAW" "com.soundmatch.scoretodaw" "scoretodaw" "1.0.0" "public.app-category.music"

# Refresh Launch Services' icon/bundle cache for these bundles.
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister \
  -f "$sm_app" "$hx_app" "$sd_app" >/dev/null 2>&1 || true
touch "$sm_app" "$hx_app" "$sd_app"
echo "Packaged $sm_app"
echo "Packaged $hx_app"
echo "Packaged $sd_app"
