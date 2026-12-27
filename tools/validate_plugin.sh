#!/bin/sh
# Validate a SoundMatch-generated .clap plugin without a DAW.
#   tools/validate_plugin.sh path/to/SoundMatch-foo.clap
# Works with macOS .clap bundles (Foo.clap/Contents/MacOS/Foo) and Linux shared objects
# (Foo.clap). Runs the standalone C host harness and, when installed, clap-validator.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
bundle=${1:?usage: tools/validate_plugin.sh path/to/Some.clap}
name=$(basename "$bundle" .clap)
exe="$bundle/Contents/MacOS/$name"
plugin="$bundle"
if [ ! -f "$exe" ]; then
  if [ -f "$bundle" ]; then
    exe="$bundle"
  else
    echo "missing plugin binary: $exe" >&2
    exit 2
  fi
fi
cc -std=c11 -O2 -Wall -Wextra -I"$here/vendor/clap/include" "$here/tests/clap_host.c" -lm -ldl -o /tmp/soundmatch_clap_host
/tmp/soundmatch_clap_host "$exe"
if command -v clap-validator >/dev/null 2>&1; then
  clap-validator validate "$plugin"
else
  echo "clap-validator not on PATH; skipped (install: cargo install --git https://github.com/free-audio/clap-validator --locked)"
fi
