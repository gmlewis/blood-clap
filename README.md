# SoundMatch + CLAP Harness

Two native macOS desktop apps written in [Blood](https://github.com/anomalyco/blood):

- **SoundMatch.app** turns a short recording of a sound into a playable CLAP instrument plugin
  for Bitwig Studio (or any CLAP host).
- **CLAP Harness.app** is a standalone test harness that loads **any** CLAP 1.x plugin, draws a
  knob for every parameter the plugin declares, lets you play notes, and streams the plugin's
  audio output to your speakers — no DAW needed.

Both ship as `.app` bundles with custom icons (`assets/icons/`).

## Quick start

```sh
# Build both binaries, package SoundMatch.app and CLAP Harness.app (icons included)
tools/build_apps.sh

open SoundMatch.app
open "CLAP Harness.app"
```

Or run the binaries directly:

```sh
blood build soundmatch.main -o soundmatch         # optimized binary (~5 s)
blood build clap_harness.main -o clap_harness
./soundmatch
./clap_harness
```

`blood run --release soundmatch.main` / `blood run --release clap_harness.main` also work.
(`blood run` without `--release` uses the unoptimized dev build, ~5× slower training.)

## CLAP Harness

- **Plugin browser**: scans `~/Library/Audio/Plug-Ins/CLAP`, `/Library/Audio/Plug-Ins/CLAP`,
  every entry in `CLAP_PATH`, and `~/Documents/SoundMatch` (SoundMatch exports) for `.clap`
  bundles; the list deduplicates identical names. **Open .clap…** loads any bundle/folder
  directly. A bundle exposing several plugins shows a sub-selection row.
- **Play controls**: **Audition C4**, **All notes off**, **Reset plugin**, **Save state** /
  **Load state** (uses the plugin's `clap.state` extension; file at
  `~/Documents/SoundMatch/clap_harness_state.bin`), **Hold notes** toggle, volume slider,
  output level meter (peak), **Start/Stop audio**.
- **Keyboard**: 25 on-screen keys (C3–C5) plus the computer keyboard `A W S E D F T G Y H U J K`
  for C4–C5. Click a key to play a short note, or turn on **Hold notes** to latch on-screen
  keys until clicked again.
- **Parameter knobs**: one rotary knob per `clap.params` parameter (up to 96 shown), drawn from
  the plugin's own `get_info` (name, min, max, default, stepped flag) and formatted with
  `value_to_text`. Drag horizontally across a knob (clicking anywhere jumps to that position);
  **Reset to defaults** restores every parameter. Stepped parameters round to integers.
- **Engine**: `harness/host_engine.c` (C, linked into the Blood app) implements the CLAP host
  side with `dlopen`/`dlsym` and CoreAudio `AudioQueue` output at 48 kHz: audio-ports (stereo
  output; a quiet 220 Hz test tone is fed into audio inputs so effects make sound), note-ports
  (CLAP core notes, or raw MIDI when the plugin only advertises MIDI), params (events at block
  start), state (save/load with rescan on load), latency/tail, thread-check, and the host
  extension callbacks (`request_restart`, `request_callback`, params/state/latency/note-ports/
  audio-ports). One plugin instance is open at a time.
- `CLAP_HARNESS_PLUGIN=/path/to/Foo.clap ./clap_harness` preloads a plugin at launch.

## SoundMatch

1. **Load** a recording of a sound (WAV natively; AIFF, MP3, M4A, FLAC, CAF, OGG through macOS
   `afconvert`). SoundMatch trims silence, peak-normalizes, estimates a pitch prior, and builds
   multi-resolution spectral features.
2. **Train** with reinforcement learning: a cross-entropy policy search samples 32 candidate
   synthesizer patches per iteration, renders each one, scores it against the target
   (multi-resolution spectral convergence + log-frequency band energies + RMS envelope), and
   refits its Gaussian policy to the 6 best elites for 120 iterations (~10–25 s). The app shows
   the live best/mean reward and the 24 learned parameter values.
3. **Listen** to the target and to the learned instrument with one click (`afplay`).
4. **Export** the learned instrument as a CLAP plugin: SoundMatch writes a self-contained Blood
   project (the trained synth + `@export` entry points), a small C CLAP shim (entry, factory,
   audio/note ports, 24 host-automatable parameters, state save/load, sample-accurate
   note/MIDI/param event handling), and a `build.sh`. It then runs the build with your installed
   `blood` compiler and Clang, producing a macOS `.clap` bundle at
   `~/Documents/SoundMatch/<Name>.source/dist/<Name>.clap`.

Optional environment variables for SoundMatch:

| Variable | Meaning |
|---|---|
| `SOUNDMATCH_TARGET` | Preload this audio file at launch (e.g. `testdata/pluck.wav`). |
| `SOUNDMATCH_EXPORT_DIR` | Where exported projects/bundles are written (default `~/Documents/SoundMatch`). |
| `SOUNDMATCH_SRC` | Path to `src/synth.blood` copied into generated plugins. |
| `SOUNDMATCH_CLAP_INCLUDE` | Directory containing `clap/clap.h` for the generated shim. |
| `SOUNDMATCH_HOME` | Repo root used to find `src/synth.blood` and `vendor/clap/include`. |
| `BLOOD` | `blood` binary used by generated `build.sh`. |

When launched from `SoundMatch.app`, the bundle carries `src/synth.blood` and the CLAP headers
under `Contents/Resources/`, and `blood` is found at `~/.local/bin/blood` or `~/.blood/bin/blood`
even under Finder's minimal `PATH`.

## Try plugins in Bitwig Studio

Copy a built bundle to `~/Library/Audio/Plug-Ins/CLAP` (or to the Mac running Bitwig):

```sh
tools/install_plugin.sh ~/Documents/SoundMatch/SoundMatch-pluck-wav.source/dist/SoundMatch-pluck-wav.clap
tools/install_plugin.sh ~/Documents/SoundMatch/SoundMatch-pluck-wav.source/dist/SoundMatch-pluck-wav.clap glenn-macm2pro
```

`SoundMatch-bell-wav.clap` and `SoundMatch-pluck-wav.clap` (trained on `testdata/bell.wav` and
`testdata/pluck.wav`) are already installed in `~/Library/Audio/Plug-Ins/CLAP` locally and on
`glenn-macm2pro`. In Bitwig: rescan plugins, add **SoundMatch …** on an instrument track, play
notes (standard tuning: C4 = 261.63 Hz, A4 = 440 Hz; the learned pitch lands on its nearest MIDI key — bell on C5, pluck on A3 — and transposes cleanly across the keyboard), and tweak the 24 knobs. Plugins pass
`clap-validator` (35/44; 0 failed, 9 skipped optional extensions) and the standalone host.

Without a DAW, open the plugin in **CLAP Harness.app** and use its knobs, keyboard and state
buttons instead.

## Icons and app bundles

- `assets/icons/SoundMatch.icns`, `assets/icons/CLAPHarness.icns` (+ `_1024.png` masters) are
  generated by `python3 tools/make_icons.py` (Pillow + numpy + `iconutil`).
- `tools/package_apps.sh [soundmatch-binary] [clap-harness-binary]` creates `SoundMatch.app` and
  `CLAP Harness.app` (Info.plist, `AppIcon.icns`, PkgInfo, plus `Contents/Resources/` copies of
  `src/synth.blood` and the CLAP headers for SoundMatch), refreshes Launch Services and touches
  the bundles. `tools/build_apps.sh` builds both binaries and calls it.
- `.app` bundles and loose binaries are build outputs (gitignored).

## Requirements

- macOS 15+ on Apple Silicon, Clang 16+, `blood` 0.0.23 (`~/.local/bin/blood` or on `PATH`).
- Network is **not** needed: `pkg/` vendors the required Blood UI packages (`ui`, `ui.app`,
  `ui.desktop` and dependencies); `vendor/clap/` and `harness/clap/` vendor the official CLAP
  1.2.2 headers (MIT).
- Re-running `tools/make_icons.py` needs Python 3 with Pillow and numpy; the generated `.icns`
  files are already checked in under `assets/icons/`.

## Headless trainer and validators

```sh
# train on a fixture, print progress, write best.wav and build a .clap bundle
blood run --release soundmatch.train_cli.main -- testdata/pluck.wav /tmp/out 120 32
# args: <target.wav> [out_dir] [iterations] [population] [init_sigma] [smoothing] [extra_sigma] [seed]

# validate any generated bundle without a DAW: C host harness (36 checks) + clap-validator
tools/validate_plugin.sh /tmp/out/SoundMatch-pluck-wav.source/dist/SoundMatch-pluck-wav.clap
```

`clap-validator` is optional: `cargo install --git https://github.com/free-audio/clap-validator --locked`.

## How it works

- **Synth model** (`src/synth.blood`, std-only pure Blood): a single-voice, sample-rate-
  independent instrument with 24 normalized parameters — pitch (55–4186 Hz, key-tracked),
  sines/saw/square/triangle waveform blend, detuned unison, 2-op FM (ratio, index, decay),
  pitch envelope, ADSR amp envelope (note-off releases with the decay time), state-variable
  filter (cutoff, resonance, envelope amount/decay, continuous LP↔BP↔HP mode, dry/filter
  blend), noise burst with decay, and soft-clip drive. The same file is compiled into the app
  and copied (namespace-renamed) into every generated plugin.
- **Reward** (`src/features.blood`): for STFT windows 512/2048/4096, mean per-frame spectral
  convergence (`‖M_target − M_candidate‖ / ‖M_target‖`), log-frequency band-energy distance
  (24/36/48 bands), and log-RMS envelope distance. Reward = `1 / (1 + loss)`.
- **RL / policy search** (`src/optimizer.blood`): cross-entropy method over a diagonal Gaussian
  policy. Starts from a musical prior patch with the pitch chosen by a coarse 25-point × 2-mode
  sweep; each iteration samples a population, scores each episode by rendering the instrument,
  keeps the elites, and refits mean/variance with smoothing and a small exploration floor.
- **Code generation** (`src/codegen.blood`): writes `package.blood`, `plugin.blood`
  (synth + `sm_init`, `sm_set_params`, `sm_note_on`, `sm_note_off`, `sm_reset`, `sm_process`
  `@export`s), `shim.c` (CLAP 1.2.2 entry/factory/vtables with the learned parameters baked in
  as the parameter defaults), `Info.plist`, and `build.sh`. The build runs
  `blood build soundmatch_plugin --emit staticlib -o libsmplugin.a`, compiles `shim.c` against
  the vendored CLAP headers, and links
  `cc -dynamiclib -Wl,-force_load,libsmplugin.a shim.o -o dist/<Name>.clap/Contents/MacOS/<Name>`.
  (A data symbol like `clap_entry` cannot be exported by `blood build --emit cdylib`, which is
  why the staticlib + explicit link step is used — see `AGENTS.md`.)

## Tests

```sh
blood test -k soundmatch     # 19 tests: synth, WAV I/O, features, optimizer, codegen, pipeline
blood test -k clap_harness   # 2 tests: keyboard/note helpers, path/text helpers
blood check
blood lint src harness
```

The codegen/pipeline tests write a plugin project to a temp dir, run `blood build` on it, and
assert the `.clap` bundle exists. `tools/validate_plugin.sh` additionally runs the C host
harness and `clap-validator` on a built bundle.

## Layout

```
src/                     SoundMatch app (Blood)
  synth.blood            instrument model (shared with generated plugins)
  features.blood         STFT/band/envelope features + reward
  optimizer.blood        CEM policy search, prior patch, pitch grid
  io.blood               WAV codec, target loading/trim/normalize, afplay playback
  paths.blood            runtime path resolution
  codegen.blood          generated CLAP plugin project (Blood + C shim) and build
  main.blood             desktop UI (pkg/ui)
  train_cli.blood        headless trainer
  export_demo.blood      demo exporter for a fixed patch
  profile.blood          reward probe / micro-benchmark
harness/                 CLAP Harness app (Blood UI + C host engine)
  package.blood
  main.blood             plugin browser, knob grid, keyboard, state/audio controls
  host_engine.c          CLAP host + AudioQueue engine exposed as hx_* C ABI
  clap/                  vendored CLAP 1.2.2 headers for host_engine.c
  harness_tests.blood
tests/clap_host.c        standalone CLAP host harness for generated plugins
tools/
  make_icons.py          generates assets/icons/*.icns (Pillow + iconutil)
  package_apps.sh        builds SoundMatch.app and CLAP Harness.app bundles
  build_apps.sh          builds both apps and packages them
  validate_plugin.sh     C host + clap-validator on a .clap bundle
  install_plugin.sh      copies a .clap bundle locally or scp to a host
assets/icons/            SoundMatch.icns, CLAPHarness.icns (+ 1024px PNG previews)
vendor/clap/             official CLAP 1.2.2 headers (MIT)
pkg/                     vendored Blood UI packages (from the blood checkout)
testdata/                pluck.wav, bell.wav fixtures
```
