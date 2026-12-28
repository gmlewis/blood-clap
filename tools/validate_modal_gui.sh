#!/bin/sh
# Validate a Linux modal plugin's Blood pkg/ui GUI (embedding + knob IPC) under Xvfb.
#   tools/validate_modal_gui.sh path/to/HandbellChoir.clap or path/to/MusicBox.clap or path/to/Celesta.clap or path/to/ChurchOrgan.clap or path/to/PipeOrgan.clap or path/to/Marimba.clap or path/to/Vibraphone.clap or path/to/Dulcimer.clap
# Needs Xvfb, X11 headers (libx11-dev), optional xdotool for the knob click test, and a
# working wgpu-native/Vulkan runtime (LIBGL/vulkan + LD_LIBRARY_PATH if not rpath'd).
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
bundle=${1:?usage: tools/validate_modal_gui.sh path/to/Some.clap}
if [ "$(uname -s)" != "Linux" ]; then echo "Linux only"; exit 0; fi
plugin="$bundle"
if [ -d "$bundle" ]; then plugin="$bundle/Contents/MacOS/$(basename "$bundle" .clap)"; fi
cc -O2 -I"$here/vendor/clap/include" "$here/tests/gui_host_linux.c" -lX11 -lm -ldl -o /tmp/clap_gui_host
if [ -d "$HOME/.local/wgpu-native/lib" ]; then
  LD_LIBRARY_PATH="$HOME/.local/wgpu-native/lib:${LD_LIBRARY_PATH:-}"; export LD_LIBRARY_PATH
fi
if [ -f /usr/share/vulkan/icd.d/lvp_icd.json ]; then
  VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json; export VK_ICD_FILENAMES
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/run.sh" <<'EOS'
#!/bin/sh
set -eu
plugin=$1
if command -v xdotool >/dev/null 2>&1; then
  /tmp/clap_gui_host "$plugin" > "$TMPDIR/out" 2> "$TMPDIR/err" &
  HP=$!
  sleep 2
  xdotool mousemove 640 55 click 1 >/dev/null 2>&1 || true
  sleep 3
  xdotool mousemove 640 55 click 1 >/dev/null 2>&1 || true
else
  GUI_HOST_NO_CLICK=1 /tmp/clap_gui_host "$plugin" > "$TMPDIR/out" 2> "$TMPDIR/err" &
  HP=$!
fi
wait $HP || true
cat "$TMPDIR/out"; if [ -s "$TMPDIR/err" ]; then echo '--- stderr ---'; cat "$TMPDIR/err"; fi
grep -q "ALL CHECKS PASSED" "$TMPDIR/out"
EOS
chmod +x "$tmp/run.sh"
TMPDIR="$tmp" xvfb-run -a -s "-screen 0 1100x700x24" "$tmp/run.sh" "$plugin"
