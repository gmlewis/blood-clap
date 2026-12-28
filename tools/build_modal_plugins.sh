#!/bin/sh
# Rebuild all ten modal CLAP plugins (ModalGong, OrchestralChimes, HandbellChoir, MusicBox,
# Celesta, ChurchOrgan, PipeOrgan, Marimba, Vibraphone, Dulcimer) from the sources in this repo. No external recordings are
# required: ModalGong uses assets/modal_gong_fit.json; Handbell Choir uses
# assets/handbell_fit.json; Music Box, Celesta, Church Organ and Pipe Organ use
# assets/musicbox_fit.json, assets/celesta_fit.json, assets/churchorgan_fit.json,
# assets/pipeorgan_fit.json, assets/marimba_fit.json, assets/vibraphone_fit.json and assets/dulcimer_fit.json; Chimes is procedural.
#
# Usage: tools/build_modal_plugins.sh [--no-gui] [OUT_DIR]
#   OUT_DIR defaults to ~/Documents/SoundMatch
#   --no-gui builds headless plugins on macOS too (Linux auto-detects the GUI helper)
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
cd "$here"

NO_GUI=""
OUT="${HOME}/Documents/SoundMatch"
for arg in "$@"; do
  case "$arg" in
    --no-gui) NO_GUI="--no-gui" ;;
    -h|--help)
      echo "usage: tools/build_modal_plugins.sh [--no-gui] [OUT_DIR]"
      exit 0
      ;;
    -*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) OUT="$arg" ;;
  esac
done

BLOOD_BIN="${BLOOD:-blood}"
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_gong.main -- --fit-json assets/modal_gong_fit.json --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_chimes.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_handbell.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_musicbox.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_celesta.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_churchorgan.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_pipeorgan.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_marimba.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_vibraphone.main -- --out "$OUT" $NO_GUI
# shellcheck disable=SC2086
"$BLOOD_BIN" run tools.modal_dulcimer.main -- --out "$OUT" $NO_GUI

for name in ModalGong OrchestralChimes HandbellChoir MusicBox Celesta ChurchOrgan PipeOrgan Marimba Vibraphone Dulcimer; do
  bundle="$OUT/$name.source/dist/$name.clap"
  if [ -d "$bundle" ] || [ -f "$bundle" ]; then
    printf 'Built %s\n' "$bundle"
  else
    echo "missing build output: $bundle" >&2
    exit 1
  fi
done
