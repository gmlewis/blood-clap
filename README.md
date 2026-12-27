# SoundMatch + CLAP Harness

Three native macOS desktop apps written in [Blood](https://github.com/anomalyco/blood):

- **SoundMatch.app** turns a short recording of a sound into a playable CLAP instrument plugin
  for Bitwig Studio (or any CLAP host).
- **CLAP Harness.app** is a standalone test harness that loads **any** CLAP 1.x plugin, draws a
  knob for every parameter the plugin declares, lets you play notes, and streams the plugin's
  audio output to your speakers — no DAW needed.
- **ScoreToDAW.app** turns photos of sheet music pages (PNG/JPG) into a Bitwig `.dawproject`
  file using a local Ollama vision model, capturing notes, parts, tempo, time signatures,
  dynamics, chords, slurs, ties, repeats and form as editable tracks and cue markers.

All ship as `.app` bundles with custom icons (`assets/icons/`).

## Quick start

```sh
# Build all binaries and package SoundMatch.app, CLAP Harness.app and ScoreToDAW.app
tools/build_apps.sh

open SoundMatch.app
open "CLAP Harness.app"
open ScoreToDAW.app
```

Or run the binaries directly:

```sh
blood build soundmatch.main -o soundmatch         # optimized binary (~5 s)
blood build clap_harness.main -o clap_harness
blood build scoretodaw.main -o scoretodaw_app
./soundmatch
./clap_harness
./scoretodaw_app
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

## ScoreToDAW

1. **Pages**: click **Add photos…** and choose one or more PNG/JPG photos of the sheet-music
   pages (or launch with `SCORETODAW_PAGES=/a/page-1.jpg:/a/page-2.jpg`). Each row shows the
   filename, size, validity (magic-byte/PNG-JPEG check) and any filename page-number hint
   (`p.1`, `p.2`, …); reorder with ↑/↓ or remove with ✕.
2. **Verify order**: **Verify page order** checks every image and that filename page numbers
   ascend; the Analyze button stays disabled until the order is verified. Editing the page list
   resets verification and any analysis results.
3. **Configure**: Ollama URL (default `http://localhost:11434`) and vision model (default
   `deepseek-v4.1-flash:1214-cloud`) are editable fields; the output `.dawproject` path is
   auto-derived from the first page filename (e.g. `~/Downloads/mary-did-you-know.dawproject`).
4. **Analyze & export**: each page is sent (base64 JPEG/PNG) to Ollama `POST /api/chat` with
   `stream: false`, `format: json` and a schema prompt that also carries running context (previous
   pages' measure count and beats) so measure numbering continues across pages. Each response
   yields strict JSON with title/composer, page number, key/time signature, tempo marking and
   estimate, instruments, form sections, chords, dynamics, tempo/time-signature changes,
   articulations, slurs, ties, repeats, lyrics, notes (measure, beat, duration_beats, MIDI,
   pitch, part, lyric, tie/slur) and observations. The app writes a schema-valid DAWproject 1.0
   archive (`project.xml` + `metadata.xml` zipped as `<name>.dawproject`): master track plus one
   note track per part (Melody first; ties merged), transport tempo/time signature with
   `TempoAutomation`/`TimeSignatureAutomation` for changes, and arrangement cue markers for
   pages, sections, chords, dynamics, tempo changes, slurs, ties and repeats. Lyrics, key,
   instruments, articulations and observations go into the master track / metadata comments.
   Every part track gets a playable CLAP instrument in `<Devices>`: **SoundMatch Bell**
   (`com.soundmatch.bell-wav`) for Melody/voice/lead parts and **SoundMatch Pluck**
   (`com.soundmatch.pluck-wav`) for piano/accompaniment parts, each with an embedded
   `plugins/scoretodaw-track-N-*.clap-preset` Bitwig state file (`"clap"` magic + plugin ID +
   `SMDF` default-state marker, so Bitwig keeps the SoundMatch learned patch).
5. **Reveal output** opens the generated `.dawproject` in Finder; open it in Bitwig Studio with
   File → Open (or double-click). Make sure the SoundMatch plugins are installed and scanned in
   Bitwig (`tools/install_plugin.sh`); Bitwig ignores DAWproject `<BuiltinDevice>` instruments,
   so plugins are referenced by their CLAP descriptor IDs.

Environment preloads for the UI: `SCORETODAW_PAGES` (colon-separated paths), `SCORETODAW_OUT`,
`SCORETODAW_MODEL`, `SCORETODAW_URL`.

Headless equivalent (same prompt, parser and project builder):

```sh
blood run --release scoretodaw.cli.main -- --out ~/Downloads/mary-did-you-know.dawproject \
  ~/Downloads/mary-did-you-know-page-1.jpg ... ~/Downloads/mary-did-you-know-page-5.jpg
# flags: --out FILE --model NAME --url URL --json-dir DIR
```

`--json-dir DIR` caches each page's raw Ollama analysis JSON as `page_N.json` and reuses it on
later runs (useful for regenerating the `.dawproject` after tweaks without re-querying Ollama).

The model must support vision; Ollama cloud models need a logged-in local Ollama server. The
DAWproject XML is validated in tests against the official `Project.xsd` / `MetaData.xsd`
(`xmllint`) from `/Users/glenn/src/github.com/bitwig/dawproject`.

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
   audio/note ports, 31 host-automatable parameters, state save/load, sample-accurate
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

## Modal Gong (modal-resonator CLAP synth)

A dedicated modal synthesizer fitted from `~/Downloads/top-gun-gong.wav`:

```sh
python3 tools/modal_gong.py ~/Downloads/top-gun-gong.wav \
  --out ~/Documents/SoundMatch --strike 0.56 --modes 64
```

It extracts the 64 strongest exponentially-decaying inharmonic partials (frequency, phase,
amplitude, decay, stereo gains) from the strike window, generates a Blood modal DSP plugin
(`~/Documents/SoundMatch/ModalGong.source`) plus C CLAP shim, and builds `ModalGong.clap`.
Rather than searching a generic subtractive synth, the modal bank directly reproduces the
measured modes and adds:

- 15 macro parameters: Volume, Tune, Inharmony (stretches mode ratios), Brightness (spectral
  tilt), Decay (scale decay times), Attack, Release (key-up damping), Tone (SVF low-pass),
  Resonance, Drive, Strike noise level/decay, Air noise level/decay, Width (stereo).
  Strike/Air noise defaults are 0 (silent); when enabled, the noise is low-passed (~2.2 kHz)
  rather than raw white hiss. Tone defaults to an 8 kHz-ish low-pass.
- 4-voice polyphony with quietest-voice stealing, stereo modal output, and a state format
  (`MGP1` + 15 f64) compatible with CLAP state and `.clap-preset` loading.
- Root key D2 (~73.4 Hz) plays the fitted frequencies; all notes transpose the modal bank.

Installed as `ModalGong.clap` locally (`~/Library/Audio/Plug-Ins/CLAP`) and on
`glenn-macm2pro`. Preview render: `~/Documents/SoundMatch/modal-gong-preview.wav`. Validate with
`cc -std=c11 -Ivendor/clap/include tests/modal_host.c -ldl -o /tmp/modal_host` and
`/tmp/modal_host path/to/ModalGong.clap/Contents/MacOS/ModalGong`, plus `clap-validator`.

## Orchestral Chimes (tubular-bell modal synth)

CLAP instrument built from tubular-bell physics, with a matching ray-traced UI:

```sh
python3 tools/modal_chimes.py --out ~/Documents/SoundMatch
```

- 10 free-free tube bending modes (`β_n` roots → ratios 1, 2.756, 5.404, 8.933, 13.344,
  18.64, 24.81, 31.87, 39.84, 48.71), each with a slightly detuned partner polarization
  (doublets) for natural shimmer/beating.
- 8-voice polyphony, velocity-dependent brightness/level, pitch-dependent decay, short
  low-passed mallet noise, stereo-spread partials, global low-pass tone + soft-clip drive.
- 14 macro parameters: Volume, Tune, Brightness, Decay, Release, Attack, Strike, Mallet Tone,
  Shimmer, Stretch, Tone, Drive, Width, Clang. CLAP state `MGP1` + 14 doubles, preset-load.
- **GUI** (`clap.gui`, Cocoa): 1040×660 Retina window with a ray-traced image of a freestanding
  orchestral chimes stand (18 graduated brass tubes, dark wooden frame, casters) struck near the
  top rim by a tiny wooden judge's gavel (`tools/make_chimes_hero.py` →
  `assets/chimes_hero.png/.jpg`), 14 custom draggable knobs (double-click resets), a
  **TEST · STRIKE C4** button, and tube-click playing (click a tube for chromatic C4–F5).
  Works embedded in Bitwig Studio and as a floating window via **Plugin UI** in CLAP Harness.
- Installed as `OrchestralChimes.clap` locally and on `glenn-macm2pro`; previews:
  `~/Documents/SoundMatch/chimes-preview.wav` (arpeggio) and `chimes-c4.wav` (single C4).
  Validate with `tests/modal_host.c` + `clap-validator` (35/44, 0 failed).

## Handbell Choir (gyratory handbell modal synth)

A tuned cast-handbell modal synthesizer with simulated circular handbell swinging (gyratory
ringing):

```sh
python3 tools/modal_handbell.py --out ~/Documents/SoundMatch
```

- **Bell model**: modal table fitted to a real C5 handbell reference recording
  (`~/Downloads/KeyboardPlay.net 2026-12-26.mp3`): 30 partial entries × split doublets
  = 60 modes × 8 voices. The dominant partials are 3× (1570 Hz), 1× (523 Hz) and 2× (1046 Hz),
  with a short bright attack cluster around 1.77–2.03× and quiet inharmonic upper partials
  (3.77×, 4×, 4.72×, 5.69×, 6×, 7.03×, 8.38×, 9.64×, 9.87×, 10.89×, plus fast-decaying
  11.5–28× shimmer). Each partial has a split doublet whose beating reproduces the recording's
  warble/shimmer; the strike is a short contact click + soft "thock". At C5 the rendered
  spectrum matches the reference's attack/early/late band balance and spectral centroid.
- **Gyratory swing** (simulates circular motion away/up/back): directional-projection tremolo
  (`Swing Depth`), timbral brightness sweep as high partials beam differently (`Tone Sweep`),
  per-partial phase-shift/chorus modulation (`Phase`), stereo swirl panning, a very subtle
  radial-velocity Doppler pitch modulation (~±4 cents default, `Doppler`), and a stereo
  modulated cross-feedback room delay whose echoes shift with the swing (`Room`).
- **18 macro parameters**: Volume, Tune, Brightness, Decay, Release, Attack, Strike,
  Mallet Tone, Shimmer, Tone, Drive, Width, Swing Rate, Swing Depth, Tone Sweep, Doppler,
  Phase, Room.
- **GUI** (`clap.gui`, Cocoa): 1040×660 Retina window with a ray-traced shiny bronze handbell
  swinging inside golden motion-swirl arcs (`tools/make_handbell_hero.py` →
  `assets/handbell_hero.png/.jpg`). The render shows a genuine hollow underside (inner bronze
  shell, rim wall) with a small (~1 inch) matte-black rubber clapper disk with sharp edges, mounted perpendicular to
  the handle so its rim edge strikes the bell wall, plus a large turned handle with bronze collars, a
  leather-wrapped grip, and pommel. 18 custom draggable knobs (double-click resets), and
  **TEST · STRIKE C4** (clicking the bell also strikes it). Works embedded in Bitwig Studio and
  as a floating window via **Plugin UI** in CLAP Harness.
- Installed as `HandbellChoir.clap` locally and on `glenn-macm2pro`; previews:
  `~/Documents/SoundMatch/handbell-c4.wav` and `handbell-preview.wav`. Validate with
  `tests/modal_host.c` + `clap-validator` (35/44, 0 failed).

## Try plugins in Bitwig Studio

Copy a built bundle to `~/Library/Audio/Plug-Ins/CLAP` (or to the Mac running Bitwig):

```sh
tools/install_plugin.sh ~/Documents/SoundMatch/SoundMatch-pluck-wav.source/dist/SoundMatch-pluck-wav.clap
tools/install_plugin.sh ~/Documents/SoundMatch/SoundMatch-pluck-wav.source/dist/SoundMatch-pluck-wav.clap glenn-macm2pro
```

`SoundMatch-bell-wav.clap` and `SoundMatch-pluck-wav.clap` (trained on `testdata/bell.wav` and
`testdata/pluck.wav`) plus `SoundMatch-top-gun-gong-wav.clap` (trained on
`~/Downloads/top-gun-gong.wav`, 31-param synth with inharmonic partials; native root key ~D2)
are installed in `~/Library/Audio/Plug-Ins/CLAP` locally and on `glenn-macm2pro`. In Bitwig: rescan plugins, add **SoundMatch …** on an instrument track, play
notes (standard tuning: C4 = 261.63 Hz, A4 = 440 Hz; the learned pitch lands on its nearest MIDI key — bell on C5, pluck on A3 — and transposes cleanly across the keyboard), and tweak the knobs. Plugins pass
`clap-validator` (35/44; 0 failed, 9 skipped optional extensions) and the standalone host.
Generated plugins implement `clap.preset-load/2` (and `.draft/2`) for non-`.clap-preset` preset
files, and `clap.state.load` accepts either `SMP1` + parameter doubles (restore parameters) or the
`SMDF` default-state marker (keep the baked-in learned defaults, used by ScoreToDAW). Bitwig's
`.clap-preset` files are a container: ASCII `clap`, big-endian u32 plugin-ID length, plugin-ID
bytes, then the raw `clap.state` payload.

Without a DAW, open the plugin in **CLAP Harness.app** and use its knobs, keyboard and state
buttons instead.

## Icons and app bundles

- `assets/icons/SoundMatch.icns`, `assets/icons/CLAPHarness.icns`, `assets/icons/ScoreToDAW.icns`
  (+ `_1024.png` masters; ScoreToDAW is a smiling beamed eighth-note pair on a warm
  pink-coral-amber plate) are generated by `python3 tools/make_icons.py` (Pillow + numpy +
  `iconutil`).
- `tools/package_apps.sh [soundmatch-binary] [clap-harness-binary] [scoretodaw-binary]` creates
  `SoundMatch.app`, `CLAP Harness.app` and `ScoreToDAW.app` (Info.plist, `AppIcon.icns`,
  PkgInfo, plus `Contents/Resources/` copies of `src/synth.blood` and the CLAP headers for
  SoundMatch), refreshes Launch Services and touches the bundles. `tools/build_apps.sh` builds
  all three binaries and calls it.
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
  independent instrument with 31 normalized parameters — pitch (55–4186 Hz, key-tracked),
  sines/saw/square/triangle waveform blend, detuned unison, 2-op FM (ratio, index, decay),
  pitch envelope, ADSR amp envelope (note-off releases with the decay time), state-variable
  filter (cutoff, resonance, envelope amount/decay, continuous LP↔BP↔HP mode, dry/filter
  blend), noise burst with decay, soft-clip drive, plus three inharmonic sine partials
  (ratio/level each, shared decay) for bells, gongs and metallic percussion. The same file is
  compiled into the app and copied (namespace-renamed) into every generated plugin.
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
blood test -k soundmatch     # 22 tests: synth, WAV I/O, features, optimizer, codegen, pipeline
blood test -k clap_harness   # 2 tests: keyboard/note helpers, path/text helpers
blood test -k scoretodaw     # 5 tests: escaping, time sigs/pitches, JSON decode, XSD-valid DAWproject, pages
blood check
blood lint src harness scoretodaw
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
scoretodaw/              ScoreToDAW app (Blood UI, Ollama client, DAWproject builder, CLI)
  package.blood
  main.blood             page browser, verification, analysis progress, report UI
  cli.blood              headless verification + Ollama + export pipeline
  ollama.blood           PageAnalysis JSON schema, prompt, request builder, response parsing
  project.blood          DAWproject 1.0 project.xml/metadata.xml builder + report
  pages.blood            PNG/JPG validation, page hints, order verification, output naming
  analysis_tests.blood
harness/                 CLAP Harness app (Blood UI + C host engine)
  package.blood
  main.blood             plugin browser, knob grid, keyboard, state/audio controls
  host_engine.c          CLAP host + AudioQueue engine exposed as hx_* C ABI
  clap/                  vendored CLAP 1.2.2 headers for host_engine.c
  harness_tests.blood
tests/clap_host.c        standalone CLAP host harness for generated SoundMatch plugins
tests/modal_host.c       standalone CLAP host harness for ModalGong
tools/
  modal_gong.py          modal partial fitter + Blood/C/ObjC CLAP plugin generator
  modal_chimes.py        tubular-bell chimes Blood/C/ObjC CLAP plugin generator
  chimes_gui.m           Orchestral Chimes Cocoa GUI (hero, 14 knobs, tube-click, Test)
  make_chimes_hero.py    ray-traced chimes stand + judge's gavel hero renderer
  modal_handbell.py      handbell modal + gyratory swing CLAP plugin generator
  handbell_gui.m         Handbell Choir Cocoa GUI (hero, 18 knobs, Test)
  make_handbell_hero.py  ray-traced handbell + swirl arcs hero renderer
  modal_shim.c.in        C CLAP shim template (GUI or -DMG_NO_GUI)
  modal_gui.m/.h         Cocoa plugin UI (hero image, knobs, Test button)
  make_gong_hero.py      ray-traced hero image renderer (numpy + Pillow)
  make_icons.py          generates assets/icons/*.icns (Pillow + iconutil)
  package_apps.sh        builds SoundMatch.app and CLAP Harness.app bundles
  build_apps.sh          builds both apps and packages them
  validate_plugin.sh     C host + clap-validator on a .clap bundle
  install_plugin.sh      copies a .clap bundle locally or scp to a host
assets/icons/            SoundMatch.icns, CLAPHarness.icns, ScoreToDAW.icns (+ PNG previews)
assets/modal_gong_hero.*  ray-traced 2x gong hero image embedded in ModalGong GUI
assets/chimes_hero.*      ray-traced 2x chimes stand + gavel hero embedded in Chimes GUI
assets/handbell_hero.*    ray-traced 2x handbell + swirl arcs hero embedded in Handbell GUI
vendor/clap/             official CLAP 1.2.2 headers (MIT)
pkg/                     vendored Blood UI packages (from the blood checkout)
testdata/                pluck.wav, bell.wav fixtures
```
