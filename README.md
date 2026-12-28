# blood-clap

![blood clap mascot](assets/blood-clap-mascot.png)

[github.com/gmlewis/blood-clap](https://github.com/gmlewis/blood-clap) is a
[Blood](https://github.com/anomalyco/blood)-powered collection of **cross-platform CLAP 1.2.2
synthesizer plugins** and **macOS desktop music tools**.

## What works where

| Component | macOS 15+ (Apple Silicon) | Linux x86-64 |
|---|---|---|
| **Modal Gong, Orchestral Chimes, Handbell Choir, Music Box, Celesta, Church Organ** CLAP plugins | Cocoa GUI or headless (`--no-gui`) | **Blood `pkg/ui` GUI** (X11 embedded/XEmbed in Bitwig or floating; requires wgpu-native/Vulkan) or headless (`--no-gui`) |
| Plugins exported by SoundMatch | `.clap` bundle directory | `.clap` shared object |
| **SoundMatch.app**, **CLAP Harness.app**, **ScoreToDAW.app** | Supported and tested; `.app` bundles with icons | Blood sources compile, but the `pkg/ui` Linux desktop renderer needs wgpu-native and the apps are macOS-first (not GUI-tested end-to-end) |
| C host validators (`tests/modal_host.c`, `tests/clap_host.c`, `clap-validator`) | Supported | Supported |

**CLAP plugins are the cross-platform part of this repo.** The ten source-generated modal
plugins are built by Blood generators under `tools/` (Blood DSP + C CLAP shim + GUI), and the
Linux GUI is a Blood `pkg/ui` helper embedded into the host X11 window. See
[Building the modal CLAP plugins](#building-the-modal-clap-plugins-macos-and-linux) and
[Linux Blood UI plugin GUI](#linux-blood-ui-plugin-gui). The desktop apps are macOS-first and
described next.

### Desktop apps (macOS)

- **SoundMatch.app** turns a short recording of a sound into a playable CLAP instrument plugin
  for Bitwig Studio (or any CLAP host).
- **CLAP Harness.app** is a standalone test harness that loads **any** CLAP 1.x plugin, draws a
  knob for every parameter the plugin declares, lets you play notes, and streams the plugin's
  audio output to your speakers — no DAW needed.
- **ScoreToDAW.app** turns photos of sheet music pages (PNG/JPG) into a Bitwig `.dawproject`
  file using a local Ollama vision model, capturing notes, parts, tempo, time signatures,
  dynamics, chords, slurs, ties, repeats and form as editable tracks and cue markers.

All ship as `.app` bundles with custom icons (`assets/icons/`). The repository is licensed
under the [Apache License 2.0](#license); full platform details are under
[Platform support](#platform-support).

## Quick start (macOS desktop apps)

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
(`blood run` without `--release` uses the unoptimized dev build, ~5× slower training).

## Quick start (CLAP plugins, macOS and Linux)

```sh
# Build ALL TEN modal plugins into ~/Documents/SoundMatch:
tools/build_modal_plugins.sh
# ...or build them individually with Blood (Modal Gong uses the checked-in fit table):
blood run tools.modal_chimes.main   -- --out ~/Documents/SoundMatch
blood run tools.modal_handbell.main -- --out ~/Documents/SoundMatch
blood run tools.modal_musicbox.main -- --out ~/Documents/SoundMatch
blood run tools.modal_celesta.main  -- --out ~/Documents/SoundMatch
blood run tools.modal_churchorgan.main -- --out ~/Documents/SoundMatch
blood run tools.modal_pipeorgan.main -- --out ~/Documents/SoundMatch
blood run tools.modal_marimba.main -- --out ~/Documents/SoundMatch
blood run tools.modal_vibraphone.main -- --out ~/Documents/SoundMatch
blood run tools.modal_dulcimer.main -- --out ~/Documents/SoundMatch
blood run tools.modal_gong.main     -- --out ~/Documents/SoundMatch
# re-fit Modal Gong from a new recording instead (pure Blood; --release is faster):
blood run --release tools.modal_gong.main -- path/to/gong-hit.wav --strike 0.56 --out ~/Documents/SoundMatch
# optional: headless build
blood run tools.modal_handbell.main -- --out /tmp/out --no-gui
# install locally (macOS ~/Library/Audio/Plug-Ins/CLAP; Linux ~/.clap)
tools/install_plugin.sh ~/Documents/SoundMatch/HandbellChoir.source/dist/HandbellChoir.clap
```

On Linux the generators stage and build the Blood `pkg/ui` GUI helper automatically when
wgpu-native v29 is configured (see [Requirements](#requirements)); otherwise they fall back to
a headless plugin and print a notice.

## CLAP Harness

- **Plugin browser**: scans `~/Library/Audio/Plug-Ins/CLAP`, `/Library/Audio/Plug-Ins/CLAP`,
  `~/.clap`, `/usr/lib/clap`, `/usr/local/lib/clap`, every entry in `CLAP_PATH`, and
  `~/Documents/SoundMatch` (SoundMatch exports) for `.clap` bundles/shared objects; the list
  deduplicates identical names. **Open .clap…** loads any bundle/file directly. A bundle
  exposing several plugins shows a sub-selection row.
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
  side with `dlopen`/`dlsym` and CoreAudio `AudioQueue` (macOS) or ALSA (Linux) output at
  48 kHz: audio-ports (stereo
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

The model must support vision; Ollama cloud models need a logged-in local Ollama server. When
`xmllint` is installed and a checkout of the official
[bitwig/dawproject](https://github.com/bitwig/dawproject) schemas is available, the tests also
validate generated XML against `Project.xsd` / `MetaData.xsd`. Point `DAWPROJECT_XSD_DIR` at
the schema directory (e.g. `DAWPROJECT_XSD_DIR=~/src/github.com/bitwig/dawproject blood test -k
scoretodaw`); otherwise that check is skipped.

## SoundMatch

1. **Load** a recording of a sound (WAV natively; AIFF, MP3, M4A, FLAC, CAF, OGG through macOS
   `afconvert` or `ffmpeg` on Linux). SoundMatch trims silence, peak-normalizes, estimates a
   pitch prior, and builds multi-resolution spectral features.
2. **Train** with reinforcement learning: a cross-entropy policy search samples 32 candidate
   synthesizer patches per iteration, renders each one, scores it against the target
   (multi-resolution spectral convergence + log-frequency band energies + RMS envelope), and
   refits its Gaussian policy to the 6 best elites for 120 iterations (~10–25 s). The app shows
   the live best/mean reward and the 31 learned parameter values.
3. **Listen** to the target and to the learned instrument with one click (`afplay` on macOS;
   `pw-play`, `ffplay`, or `aplay` on Linux).
4. **Export** the learned instrument as a CLAP plugin: SoundMatch writes a self-contained Blood
   project (the trained synth + `@export` entry points), a small C CLAP shim (entry, factory,
   audio/note ports, 31 host-automatable parameters, state save/load, sample-accurate
   note/MIDI/param event handling), and a platform-aware `build.sh`. It then runs the build
   with your installed `blood` compiler and C compiler, producing a macOS `.clap` bundle
   directory or a Linux `.clap` shared object at
   `~/Documents/SoundMatch/<Name>.source/dist/<Name>.clap`. (The desktop app UI itself is
   macOS-first; headless training/export works on Linux via `train_cli` or codegen tests — see
   [Platform support](#platform-support).)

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

A dedicated modal synthesizer fitted from a short recording of a struck gong. The generator
is `tools/modal-gong.blood` (run with `blood run`). The fitted 64-mode table for the shipped
gong is checked in as `assets/modal_gong_fit.json`, so anyone can rebuild the plugin from the
repo with no recording:

```sh
blood run tools.modal_gong.main -- --out ~/Documents/SoundMatch
```

To re-fit from a recording instead, pass a gong WAV and the strike time (`--strike`, seconds
from the start of the clip); `--save-fit` can write the resulting table into the repo. The
WAV fitter (WAV decoder, 131072-point FFT, peak picker, least-squares complex modal fit) is
implemented in the same Blood script; `--release` is recommended for 64-mode fits:

```sh
blood run --release tools.modal_gong.main -- path/to/gong-hit.wav \
  --out ~/Documents/SoundMatch --strike 0.56 --modes 64 \
  --save-fit assets/modal_gong_fit.json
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
- 32-voice polyphony (`clap.voice-info` reports 32 voices/capacity) with quietest-voice
  stealing so long modal tails can overlap, stereo modal output, and a state format
  (`MGP1` + 15 f64) compatible with CLAP state and `.clap-preset` loading.
- Root key D2 (~73.4 Hz) plays the exact fitted frequencies; all notes transpose the modal
  bank. Close partials within 15% form a group anchored by the strongest mode: anchors
  transpose 1:1 (preserving the gong's partial ratios), while satellite modes' detuning
  scales more slowly with pitch (`pitch^0.25`), so upper octaves sound like a smaller gong
  instead of a sped-up tremolo. D2 and lower notes keep the original exact mapping.

The generator writes `~/Documents/SoundMatch/ModalGong.source` and builds
`.../dist/ModalGong.clap` (install with `tools/install_plugin.sh <bundle>`). Validate with:

```sh
tools/validate_modal.sh path/to/ModalGong.clap
```

## Orchestral Chimes (tubular-bell modal synth)

CLAP instrument built from tubular-bell physics, with a matching ray-traced UI:

```sh
blood run tools.modal_chimes.main -- --out ~/Documents/SoundMatch
```

- 10 free-free tube bending modes (`β_n` roots → ratios 1, 2.756, 5.404, 8.933, 13.344,
  18.64, 24.81, 31.87, 39.84, 48.71), each with a slightly detuned partner polarization
  (doublets) for natural shimmer/beating.
- 32-voice polyphony (`clap.voice-info` reports 32 voices/capacity), velocity-dependent
  brightness/level, pitch-dependent decay, short
  low-passed mallet noise, stereo-spread partials, global low-pass tone + soft-clip drive.
- Below middle C (261.6 Hz) only the fundamental is reinforced (energy-normalized to preserve
  loudness) so low chimes are heard at their true pitch despite equal-loudness/speaker rolloff;
  all upper inharmonic partials keep their original relative levels and timbre, and middle C
  and above are bit-identical to the original.
- 14 macro parameters: Volume, Tune, Brightness, Decay, Release, Attack, Strike, Mallet Tone,
  Shimmer, Stretch, Tone, Drive, Width, Clang. CLAP state `MGP1` + 14 doubles, preset-load.
- **GUI** (`clap.gui`): 1040×660 window (macOS Cocoa or Linux Blood `pkg/ui`) with a ray-traced image of a freestanding
  orchestral chimes stand (18 graduated brass tubes, dark wooden frame, casters) struck near the
  top rim by a tiny wooden judge's gavel (`tools/make_chimes_hero.py` →
  `assets/chimes_hero.png/.jpg`), 14 custom draggable knobs (double-click resets), a
  **TEST · STRIKE C4** button, and tube-click playing (click a tube for chromatic C4–F5).
  Works embedded in Bitwig Studio and as a floating window via **Plugin UI** in CLAP Harness.
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`; see
  [Headless trainer and validators](#headless-trainer-and-validators).

## Handbell Choir (gyratory handbell modal synth)

A tuned cast-handbell modal synthesizer with simulated circular handbell swinging (gyratory
ringing):

```sh
blood run tools.modal_handbell.main -- --out ~/Documents/SoundMatch
```

- **Bell model**: four per-register modal tables fitted to recorded C3, C4, C5, and B5
  handbells (`assets/handbell_fit.json`, no audio input needed to build), each with up to 112
  modes × 32 voices. Each table captures the slowly decaying 1×/2×/3× and inharmonic partials,
  split beating components with per-mode stereo pan and inter-channel phase, plus fast-decaying
  low/mid and high-frequency strike-transient modes (tau ≈ 0.3–150 ms). A note plays the
  nearest anchor table transposed to its pitch, matching each anchor's partial ratios,
  frequencies, amplitudes, decay times, phases and stereo field. A per-anchor band-limited
  clapper-click noise burst (fast 4 ms + slow 40 ms envelope) covers the remaining broadband
  strike transient. Anchor notes reproduce the recordings closely: waveform correlation
  0.985–0.993, spectral cosine 0.991–0.997, RMS within ±1%, and matched peak level and stereo
  balance. Defaults are dry/neutral (`Swing Depth 0`, `Room 0`, `Drive 0` bypass, `Tone 1`
  bypass, `Strike .5`, `Attack 0`, `Mallet Tone .5`) so the raw recorded timbre is heard.
- **Gyratory swing** (simulates circular motion away/up/back): directional-projection tremolo
  (`Swing Depth`), timbral brightness sweep as high partials beam differently (`Tone Sweep`),
  per-partial phase-shift/chorus modulation (`Phase`), stereo swirl panning, a very subtle
  radial-velocity Doppler pitch modulation (~±4 cents default, `Doppler`), and a stereo
  modulated cross-feedback room delay whose echoes shift with the swing (`Room`).
- **18 macro parameters**: Volume, Tune, Brightness, Decay, Release, Attack, Strike,
  Mallet Tone, Shimmer, Tone, Drive, Width, Swing Rate, Swing Depth, Tone Sweep, Doppler,
  Phase, Room.
- **GUI** (`clap.gui`): 1040×660 window (macOS Cocoa or Linux Blood `pkg/ui`) with a ray-traced shiny bronze handbell
  swinging inside golden motion-swirl arcs (`tools/make_handbell_hero.py` →
  `assets/handbell_hero.png/.jpg`). The render shows a genuine hollow underside (inner bronze
  shell, rim wall) with a small (~1 inch) matte-black rubber clapper disk with sharp edges,
  mounted perpendicular to the handle so its rim edge strikes the bell wall, plus a large
  turned handle with bronze collars, a leather-wrapped grip, and pommel. 18 custom draggable
  knobs (double-click resets), and **TEST · STRIKE C4** (clicking the bell also strikes it).
  Works embedded in Bitwig Studio and as a floating window via **Plugin UI** in CLAP Harness.
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Music Box (plucked-comb modal synth)

A tuned music-box comb synthesizer fitted from seven recorded single notes (the supplied
`MusicBoxC2/C3/C4/C5/B5/C6/C7` files; these use DAW/Bitwig octave labels, so they sound
scientific C3–C8 and the plugin anchors them at standard MIDI keys 48, 60, 72, 84, 95, 96,
108). Checked-in fit data lives at `assets/musicbox_fit.json` — no audio input is needed to
build.

```sh
blood run tools.modal_musicbox.main -- --out ~/Documents/SoundMatch
```

- **Bell model**: seven per-register modal tables (C2/C3/C4/C5/B5/C6/C7 anchors), each up to
  112 slots × 32 voices. The recordings have a two-stage onset: low/mid modes (event A) start
  at the first audible sample, while high partials (event B) switch on 19.5–67.9 ms later with
  a sharp pluck. Fitted tables include slowly decaying partials, split-beat clusters with
  per-mode stereo pan/phase, and fast-decaying transient modes; each mode carries an onset
  delay/rise (`TABLE_DELAY`/`TABLE_RISE`). Oscillators are frozen until their delayed onset so
  pluck transient levels stay exact. There is **no broadband click/noise** in the recordings
  (the click layer gain is zero); the pluck is purely the delayed tonal modes.
- **Measured match** (defaults, velocity 1): waveform correlation 0.9915–0.9971 (mid),
  L/R 0.986–0.996, spectral cosine 0.995–0.998, RMS ratio 0.998–1.005, matched peak levels,
  and early 0–80 ms envelope windows within a few dB; stereo L/R correlation 0.940–0.983 vs
  recording 0.931–0.977.
- **16 parameters**: Volume, Tune, Brightness, Decay, Release, Attack, Pluck, Pluck Tone,
  Shimmer, Stretch, Tone, Drive, Width, Sway Rate, Sway Depth, Room. Defaults are dry/neutral
  (`Tone 1` bypass, `Drive 0` bypass, `Swing`/`Sway Depth 0`, `Room 0`, `Attack 0`, `Stretch
  .5` = 1.0); `Pluck` scales/tilts the delayed event-B pluck modes, `Shimmer` scales satellite
  beating partners, `Stretch` scales partial deviations from the fundamental, and `Sway
  Rate/Depth` adds optional gentle movement/tremolo/swirl. State size is 196608 bytes.
- **GUI** (`clap.gui`): 1040×660 window with ray-traced wooden music box + pinned brass
  cylinder + steel/brass comb tines hero (`tools/make_musicbox_hero.py` →
  `assets/musicbox_hero.png/.jpg/.rgba`). 16 knobs in a 3-column compact grid (Room centered on
  the last row), **TEST · PLUCK C4** (key 60; clicking the music box also plucks C4).
  Works embedded in Bitwig Studio and as a floating window via **Plugin UI** in CLAP Harness;
  Linux Blood `pkg/ui` helper uses the same layout/formatters (`MODAL_GUI_NPARAMS=16`).
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Celesta (metal-bar and felt-hammer modal synth)

A tuned celesta synthesizer fitted from seven recorded single notes (the supplied
`CelestaC2/C3/C4/C5/B5/C6/C7` files; these use DAW/Bitwig octave labels, so they sound
scientific C3–C8 and the plugin anchors them at standard MIDI keys 48, 60, 72, 84, 95, 96,
108). Fit data is checked in at `assets/celesta_fit.json`.

```sh
blood run tools.modal_celesta.main -- --out ~/Documents/SoundMatch
```

- **Model**: seven per-register modal tables (up to 112 slots × 32 voices) capturing the
  celesta's split metal-bar clusters, fast hammer-transient modes, per-line stereo pan/phase,
  and low-note attack pitch glide (C2 +124 c, τ 16 ms; C3 +110 c, τ 5.5 ms on fundamental
  modes; C4–C7 steady). Every partial starts at the true strike onset — there is no delayed
  second event. The recordings are tonal with a short band-limited HF contact click and no
  low thump; a per-anchor SVF bandpass click layer (1.5 ms + 25 ms envelopes) reproduces it.
- **Measured match** (defaults, velocity 1): waveform correlation 0.9925–0.9973 (mid) and
  0.9907–0.9983 from 50 ms, L/R 0.986–0.997, spectral cosine 0.9956–0.9994, RMS ratio
  1.000–1.007, peak ratio 0.975–1.034, stereo L/R correlation 0.833–0.954 vs recording
  0.819–0.941. Attack windows 0–200 ms match within a few dB.
- **13 parameters**: Volume, Tune, Brightness, Decay, Release, Attack, Hammer, Hammer Tone,
  Shimmer, Stretch, Tone, Width, Room. Defaults are dry/neutral (`Tone 1` bypass, `Room 0`,
  `Attack 0`, `Stretch .5` = 1.0); `Hammer` scales the contact click and fast transient
  modes, `Hammer Tone` changes click center frequency/transient tilt, `Shimmer` scales
  satellite beating partners, `Stretch` scales partial deviations from the fundamental.
  State size is 196608 bytes.
- **GUI**: 1040×660 hero window with ray-traced dark-lacquer celesta interior — ebony case
  with brass inlay and engraved plaque, propped lid, rows of graduated steel plates over
  mahogany resonator boxes, burgundy damper felt, cream felt hammers on maple shanks, and
  ivory/ebony keys (`tools/make_celesta_hero.py` → `assets/celesta_hero.png/.jpg/.rgba`).
  13 knobs in a 3-column grid with Room centered on the last row; **TEST · STRIKE C4**
  (key 60; clicking the celesta also strikes C4). Linux Blood `pkg/ui` helper dispatches
  `MODAL_GUI_NPARAMS=13` as kind `celesta`.
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Marimba (rosewood-bar modal synth)

A tuned marimba synthesizer fitted from seven recorded single notes
(`MarimbaC2/C3/C4/C5/B5/C6/C7`, scientific pitch names; anchors at MIDI 36/48/60/72/83/84/96).
Fit data is checked in at `assets/marimba_fit.json`.

```sh
blood run tools.modal_marimba.main -- --out ~/Documents/SoundMatch
```

- **Analysis**: dry bar/resonator recordings (pre-onset digital silence, no reverb tail) with
  active decay to −60 dB in 1.8–2.5 s (T60 ≈ 1.4–1.9 s), tuned within ±4 cents of A440, no
  low-note pitch glide, and a mallet attack rising over ~8–30 ms. Partials: dominant 1×
  fundamental with dense split/beating clusters, strong tuned 4× second bar mode (especially
  C2/C3), 9.5× third bar mode in C2–C4, weak 3×/5× resonator odd harmonics. Stereo L/R
  correlation 0.83–0.93.
- **Model**: seven per-register decaying modal tables (up to 112 slots × 32 voices; counts
  [112,112,112,90,112,112,112]) capturing split bar clusters, fast mallet-transient modes,
  per-line stereo pan/phase and per-anchor band-limited SVF contact click (small gains,
  fast 1.5 ms + slow 25 ms envelopes). ESPRIT band fits + global complex L/R least squares;
  B5/C6/C7 use five refinement iterations and a 1.5 s tail refit with τ capped at 0.4 s to
  remove late-tail over-oscillation. No delayed second event and no pitch glide.
- **Measured match** (defaults, velocity 1): waveform correlation 0.9976–0.9996 (2 ms+) and
  0.9978–0.9996 (50 ms+), L/R waveform 0.9956–0.9992, spectral cosine 0.992–0.999, RMS
  ratio 1.005–1.007, peak ratio 0.959–1.038, stereo L/R correlation 0.893–0.960 vs
  recording 0.891–0.958; attack/decay window RMS matches within a few percent. C7 tail
  beyond ~1 s is ~−55 dB (slightly overestimated absolute error ~0.2e-3).
- **13 parameters**: Volume, Tune, Brightness, Decay, Release, Attack, Mallet, Mallet Tone,
  Shimmer, Stretch, Tone, Width, Room. Defaults are dry/neutral (`Tone 1` bypass, `Room 0`,
  `Attack 0`, `Release .72`, `Stretch .5` = 1.0); `Mallet` scales the mallet/click level and
  fast transient modes, `Mallet Tone` changes click center frequency/transient tilt,
  `Shimmer` scales satellite beating partners, `Stretch` scales partial deviations from the
  fundamental (bar overtone ratios). State size is 196608 bytes; `AMP_SCALE=4.48`.
- **GUI**: 1040×660 hero window with a ray-traced concert marimba — two staggered rows of
  graduated rosewood bars with brass node pins, 25 golden J-curved resonator tubes, walnut
  frame with brass brackets/plaque/casters, crossed crimson/ivory yarn mallets, warm stage
  lighting (`tools/make_marimba_hero.py` → `assets/marimba_hero.png/.jpg/.rgba`). 13 knobs
  in a 3-column grid with Room centered on the last row; **TEST · STRIKE C4** (key 60;
  clicking the marimba also strikes C4). Linux Blood `pkg/ui` helper dispatches
  `MODAL_GUI_TITLE=Marimba` as kind `marimba` (same 13 params/formatters as Celesta).
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Vibraphone (aluminum-bar modal synth with motor tremolo)

A tuned vibraphone synthesizer fitted from seven recorded single notes
(`VibraphoneC2/C3/C4/C5/B5/C6/C7`, scientific pitch names; anchors at MIDI
36/48/60/72/83/84/96). Fit data is checked in at `assets/vibraphone_fit.json`.

```sh
blood run tools.modal_vibraphone.main -- --out ~/Documents/SoundMatch
```

- **Analysis**: dry recordings (no reverb/room tail) with long decay (T60 4.5–4.8 s at
  C2–C4, 3.3 s C5, 2.5–2.6 s B5/C6, 1.9 s C7), tuned within ±2.5 cents of A440, no pitch
  glide, very fast 1–2 ms mallet attack. Partials: dominant 1× fundamental with dense
  beating clusters, 4× bar mode, strong 10.2–10.35× third bar mode (C2 675 Hz at −3 dB
  early, C3 1353 Hz −10 dB), weak 2×/3×, inharmonic 6.5–7.7×/17×/22.5×/32.5× attack
  partials. Stereo L/R correlation drops from 0.86/0.84 at C2/C3 to 0.28 at C6 and −0.12
  at C7 due to per-mode inter-channel phase.
- **Motor tremolo**: present on every recording as global sinusoidal AM at ~4.19 Hz
  (per-note 4.13–4.22 Hz), depth m = 0.12–0.27 (1.1–2.3 dB) constant through the decay,
  in phase across partials and L/R (sidebands at f ± 4.19 Hz, negligible FM and 2nd
  harmonic). Motor phase is free-running and differs per note, so per-anchor
  `motor_phase` is stored in the fit.
- **Model**: seven decaying modal tables (112 modes each × 32 voices; state 196608 bytes,
  `AMP_SCALE=4.48`) fitted in the motor-demodulated domain (dividing out
  `1 + m·cos(2π·f_m·t + φ)` before the complex L/R carrier fit, so runtime motor does not
  double-count). Each voice applies its anchor's motor depth/phase with a global motor LFO.
  Per-anchor band-limited SVF mallet click; `delay=0`, `rise=0.0001`, no glide.
- **15 parameters**: Volume, Tune, Brightness, Decay, Release, Attack, Mallet, Mallet Tone,
  Shimmer, Stretch, Tone, Width, Room, **Motor Rate**, **Motor Depth**. Defaults are
  dry/neutral except motor is ON: Volume .5, Tune .5, Brightness .5, Decay .5, Release .72,
  Attack 0, Mallet .5, Mallet Tone .5, Shimmer .5, Stretch .5, Tone 1 bypass, Width .5,
  Room 0, Motor Rate .5 (= 4.19 Hz, log range 1.5–11.7 Hz), Motor Depth .5 (= 1.0×
  per-anchor depth; 0 turns motor off, 1.0 = 2×).
- **Measured match** (built plugin, defaults, velocity 1): waveform correlation
  0.9842–0.9968 (2 ms+) and 0.9894–0.9978 (50 ms+), spectral cosine 0.983–0.999, RMS
  ratio 0.991–1.004, stereo correlation matches recordings to ~0.02 (C6 0.283 vs 0.272,
  C7 0.182 vs 0.177). Attack/decay windows match closely; peak ratio 0.71–1.02 — lowest at
  C2/C3/B5 because the recording attack is very sharp 1–2 ms and its dense fast partials
  are approximated by 112 modes. Emulated motor depth matches within ~0.5 dB (slightly
  weaker at C5/B5); C2/C3 lowest waveform correlation (~0.984/0.992).
- **GUI**: 1040×660 hero window with a ray-traced concert vibraphone — two staggered rows
  of polished silver/aluminum bars with steel node pins, gleaming gold J-curved resonator
  tubes, signature rows of rotating 3-blade motor fan discs on steel spindles driven by a
  gear/shaft/belt from a gunmetal motor housing with brass nameplate, ebony frame with brass
  brackets/casters, crossed royal-blue and golden-yellow yarn mallets, warm stage lighting
  (`tools/make_vibraphone_hero.py` → `assets/vibraphone_hero.png/.jpg/.rgba`). 15 knobs in a
  3-column grid (5 rows); **TEST · STRIKE C4** (key 60; clicking the vibraphone also strikes
  C4). Linux Blood `pkg/ui` helper dispatches `MODAL_GUI_TITLE=Vibraphone` as kind
  `vibraphone` with matching 15 defaults/formatters.
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Dulcimer (hammered-dulcimer string modal synth)

A tuned hammered-dulcimer synthesizer fitted from seven recorded single notes
(`DulcimerC2/C3/C4/C5/B5/C6/C7`, scientific pitch names; anchors at MIDI 36/48/60/72/83/84/96).
Fit data is checked in at `assets/dulcimer_fit.json`.

```sh
blood run tools.modal_dulcimer.main -- --out ~/Documents/SoundMatch
```

- **Analysis**: A≈440, no pitch glide; long multi-string decay (T60 ≈ 3.0–3.8 s, individual
  mode τ median 0.18–0.3 s). Low notes have weak fundamentals (C2/C3 fundamental ≈−25 dB,
  C4 ≈−19 dB) with strong 2nd/4th harmonics, while B5/C6 fundamentals are strongest and C7
  has a strong 2nd harmonic; strong inharmonic body/string partials appear (e.g.
  ~6.22×/7.74× in B5/C6). Each harmonic is a dense cluster of 5–20 closely spaced
  components (0.5–2 Hz splitting) from multiple strings — paired/multi-string beating, not
  a global tremolo (per-harmonic modulation frequencies differ). Stereo L/R correlation
  0.73–0.88. MP3 pre-echo (10–23 ms) excluded by pinned onsets.
- **Model**: seven decaying modal tables (112 modes each × 32 voices; state 196608 bytes,
  `AMP_SCALE=4.48`) with near-frequency partner modes + Shimmer capturing the multi-string
  beating. ESPRIT was unstable on dense clusters, so fits use OMP (analytic dictionary: FFT
  peaks ± offsets, 18 log τ values 0.012–2.5 s, K0=160) + coordinate refinement of
  (freq, τ) + backward pruning to 112 + fine refinement, then global complex stereo LS
  (ridge 1e-6, delay=0). Per-anchor band-limited SVF hammer click (gains 0.021–0.185,
  fc 1674–4017 Hz, Q 0.5–5, slow 1.0); Room default 0 (recordings already contain room).
- **Measured match** (built plugin, defaults, velocity 1): waveform correlation
  **0.960–0.989** (2 ms+), L/R **0.943–0.983**, spectral cosine **0.945–0.987**
  (Hann-windowed 0.05–1 s; emulator 0.975–0.992), RMS ratio **0.971–0.997**, peak ratio
  **0.896–1.058**, stereo L/R correlation **0.84–0.92** vs recordings **0.79–0.89**;
  attack/decay windows match within a few percent through 0.5 s. Tails beyond ~2.4 s run
  slightly long in the quiet low notes (≤0.3×10⁻³ RMS absolute). C3/C4 are lowest in
  correlation/spectral cosine because their many high partials are approximated by 112
  modes; click noise gains trade a little waveform correlation for hammer energy.
- **13 parameters**: Volume, Tune, Brightness, Decay, Release, Attack, Mallet, Mallet Tone,
  Shimmer, Stretch, Tone, Width, Room. Defaults are dry/neutral: Volume .5, Tune .5,
  Brightness .5, Decay .5, Release .72, Attack 0, Mallet .5 (hammer/fast transients unity),
  Mallet Tone .5, Shimmer .5 (partner weight 1.0 — meaningful with 80–100 partners/anchor),
  Stretch .5 (=1.0), Tone 1 bypass, Width .5, Room 0.
- **GUI**: 1040×660 hero window with a ray-traced hammered dulcimer — figured amber-koa
  trapezoid soundboard with rosewood bindings, purfling/marquetry, three carved rosette
  soundholes, two staggered trapezoid rosewood bridges with boxwood saddles, 23 courses of
  bronze-wound/steel strings over brass tuning pins and steel hitch pins, two crossed
  bent-shaft maple hammers with teal/ivory yarn heads, dark walnut stand with brass sabots,
  engraved DULCIMER plaque, warm stage lighting
  (`tools/make_dulcimer_hero.py` → `assets/dulcimer_hero.png/.jpg/.rgba`). 13 knobs in a
  3-column grid (Room centered on last row); **TEST · STRIKE C4** (key 60; clicking the
  dulcimer also strikes C4). Linux Blood `pkg/ui` helper dispatches
  `MODAL_GUI_TITLE=Dulcimer` as kind `dulcimer` (same 13 params/formatters as Marimba).
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Church Organ (sustained pipe-rank synth)

A sustained multi-rank church organ synthesizer fitted from the seven supplied
`ChurchOrganC2/C3/C4/C5/B5/C6/C7` recordings (scientific pitch names; anchors at MIDI
36/48/60/72/83/84/96). Fit data is checked in at `assets/churchorgan_fit.json`.

```sh
blood run tools.modal_churchorgan.main -- --out ~/Documents/SoundMatch
```

- **Model**: seven per-register sustained pipe-rank tables (up to 112 oscillators × 32
  voices). Unlike the decaying modal plugins, held notes sustain indefinitely at constant
  amplitude until note-off; each voice uses fitted harmonic/mixture components (16', 8',
  4', 2⅔', 2', 1⅓', 1', mutations, mixtures up to ~8.4 kHz) with per-mode stereo pan/phase.
  Stop-level macros (16', 8', 4', Mixture) scale rank groups; Celeste scales chorus/satellite
  partner modes; Brightness tilts the spectrum.
- **Rank speech**: every mode has an exponential/smoothstep onset rise fitted from the
  recording's per-rank attack times (high mixture ranks speak first, 16'/8' low pipes bloom
  later); Attack scales all speech times. A subtle per-anchor band-limited chiff layer
  (SVF noise, 20+80 ms envelopes) covers the early inharmonic speech residual.
- **Release + church reverb**: note-off triggers a per-voice release (default ~0.34 s) into
  a shared stereo church reverb: 8-stage series allpass chain per channel with long delays
  (67–158 ms) and flat magnitude response, RT60 ≈5.7 s, with a one-pole low-pass on the
  return to darken the late tail. Slow breathing/tremulant is available via Trem Rate/Depth
  (default Depth 15%, Rate ~0.63 Hz).
- **17 parameters**: Volume, Tune, 16' Level, 8' Level, 4' Level, Mixture, Brightness,
  Attack, Release, Chiff, Chiff Tone, Celeste, Tone, Width, Trem Rate, Trem Depth, Room.
  Defaults: Volume .5, Tune .5 (anchors retain measured A≈442 Hz tuning offsets), stop
  levels .5 (=1.0×), Brightness .5, Attack .5, Release .4, Chiff .5, Chiff Tone .5,
  Celeste .5 (=1.0×), Tone 1.0 bypass, Width .5, Trem Rate .5, Trem Depth .15, Room .5.
  State size is 524288 bytes.
- **Match to recordings**: sustain spectral cosine 0.94–0.967, RMS ratio 0.92–1.08, stereo
  L/R correlation 0.91–0.98 vs recording 0.93–0.98, attack 0–500 ms envelopes within a few
  dB, and release/reverb tail windows within ~2.7 dB mean error (RT60 ~5.7 s, diffuse). The
  recordings' long non-stationary rank beating/breathing is approximated by the fitted
  chorus components plus optional tremulant; waveform correlation during sustain is
  0.82–0.92.
- **GUI**: 1040×660 hero window with a ray-traced church organ interior — gilded pipe
  facade, carved oak case, walnut console with stop jambs and ivory drawknobs, three terraced
  manuals with visible white and black keys, music desk, pedals, stained-glass window
  (`tools/make_churchorgan_hero.py` → `assets/churchorgan_hero.png/.jpg/.rgba`). 17 knobs
  in a compact 3×6 grid (last two centered); **TEST · PLAY C4** (key 60; clicking the organ
  also plays C4). Linux Blood `pkg/ui` helper dispatches `MODAL_GUI_NPARAMS=17` as kind
  `churchorgan`.
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Pipe Organ (rose-window sustained pipe-rank synth)

A second sustained multi-rank pipe organ synthesizer fitted from the seven supplied
`PipeOrganC2/C3/C4/C5/B5/C6/C7` recordings (scientific pitch names; anchors at MIDI
36/48/60/72/83/84/96). Fit data is checked in at `assets/pipeorgan_fit.json`.

```sh
blood run tools.modal_pipeorgan.main -- --out ~/Documents/SoundMatch
```

- **Analysis / registration**: bright principal plenum on the same organ/tuning as Church
  Organ (A4 ≈ 442.2 Hz; per-note offsets +5.2 to +12.2 cents; upper-rank stretch 2–8 cents
  below 8'). 8' + 4' + 2⅔' + 2' + 1⅗' + 1⅓' + 1' plus upper mixtures up to ~8.4 kHz,
  with **no 16' rank** and **no 10⅔'**; 5⅓' appears only from C5 upward. Compared with
  Church Organ: weaker 8' at C2/B5/C6, stronger 2'/1'/mixtures at C2–C4 (brighter, thinner
  plenum), recordings ~1–1.8 dB quieter. Same stereo character (L/R correlation
  0.737–0.892, median 0.771; diffuse ~0 tail).
- **Model**: seven per-register sustained pipe-rank tables (up to 112 oscillators × 32
  voices), held indefinitely at constant amplitude until note-off. Fitted harmonic/mixture
  components with per-line stereo pan/phase (greedy CLEAN + joint complex L/R least squares
  on a 2^21 FFT; duplicate spacing 3e-5·f was essential for dense split/beating clusters).
  Stop-level macros (5⅓' Quint, 8', 4', Mixture) scale rank groups; Quint maps ratio
  1.40–1.60 (the C5+ 5⅓' rank) separately from Mixture. Celeste scales chorus/satellite
  partner modes; Brightness tilts the spectrum.
- **Rank speech**: per-mode smoothstep rises derived from measured rank attack times
  (mixtures speak in ~10 ms, 8' principals up to ~460 ms at C4), with per-anchor attack
  trims baked into `rise`; Attack scales all speech times. A per-anchor band-limited SVF
  chiff layer (slow shoulder factor 1.27) covers early broadband speech residual.
- **Release + reverb**: note-off triggers a per-voice release into a shared stereo reverb
  (8-stage series allpass chain per channel, 67–158 ms delays, flat magnitude, diffuse
  tail, one-pole return low-pass); default Release .30 / Room .45 match the recordings'
  two-stage release (~6–9 s effective RT60 in the −10..−30 dB region, ~1 dB drier than
  Church Organ). `AMP_SCALE=4.10` trims the reverb dry+wet double-count to the recordings'
  quieter steady level. State size is 524288 bytes.
- **17 parameters**: Volume, Tune, 5⅓' Quint (C5+ rank), 8' Level, 4' Level, Mixture,
  Brightness, Attack, Release, Chiff, Chiff Tone, Celeste, Tone, Width, Trem Rate,
  Trem Depth, Room. Defaults: Volume .5, Tune .5 (anchors keep measured tuning offsets),
  stop levels .5 (=1.0×), Brightness .5, Attack .5, Release .30, Chiff .5, Chiff Tone .5,
  Celeste .5, Tone 1.0 bypass, Width .5, Trem Rate .5, Trem Depth .17, Room .45.
- **Match to recordings**: sustain spectral cosine 0.976–0.990, waveform correlation
  0.926–0.975, RMS ratio 0.92–1.04, stereo L/R correlation close to recordings
  (0.70–0.85 vs 0.72–0.86), attack envelopes within ~1.7 dB MAE, release/reverb tail
  windows ~3 dB MAE (2.2 dB if note-off is triggered ~60 ms before the −3 dB knee). The
  recordings' non-stationary rank beating/breathing (0.6–1.4 Hz plus 2.5–4.5 Hz in C5–C7)
  is approximated by fitted split/chorus modes plus slow tremulant; C7's late tail
  plateau/beating is not reproduced by the generic reverb.
- **GUI**: 1040×660 hero window with a ray-traced rose-window pipe organ — three-bay
  gothic-revival facade with seven silver center pipes and gilded brass wings in front of a
  glowing rose window, carved mahogany console, three terraced manuals with all white and
  black keys visible, 24 ivory drawknobs, music desk and pedalboard
  (`tools/make_pipeorgan_hero.py` → `assets/pipeorgan_hero.png/.jpg/.rgba`). 17 knobs
  in a compact 3×6 grid (last two centered); **TEST · PLAY C4** (key 60; clicking the organ
  also plays C4). Linux Blood `pkg/ui` helper dispatches `MODAL_GUI_TITLE=Pipe Organ` as
  kind `pipeorgan` (same 17 params as Church Organ).
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.

## Try plugins in Bitwig Studio

Copy a built plugin into your user CLAP folder (`~/Library/Audio/Plug-Ins/CLAP` on macOS,
`~/.clap` on Linux), or install it on a remote Mac over SSH:

```sh
tools/install_plugin.sh path/to/Some.clap
tools/install_plugin.sh path/to/Some.clap user@host
```

`tools/install_plugin.sh` works for both macOS bundle directories and Linux `.clap` shared
objects locally; the optional second argument is macOS/`scp`-oriented. CLAP Harness also scans
`~/.clap`, `/usr/lib/clap`, `/usr/local/lib/clap`, and `CLAP_PATH`.

The modal plugins (`ModalGong.clap`, `OrchestralChimes.clap`, `HandbellChoir.clap`, `MusicBox.clap`, `Celesta.clap`, `ChurchOrgan.clap`, `PipeOrgan.clap`, `Marimba.clap`, `Vibraphone.clap`, `Dulcimer.clap`) are built by
the generators above. SoundMatch plugins (`SoundMatch-bell-wav.clap`, `SoundMatch-pluck-wav.clap`)
are generated from `testdata/bell.wav` and `testdata/pluck.wav` with SoundMatch.app or the headless
trainer. In Bitwig: rescan plugins, add the instrument on an instrument track, play notes
(standard tuning: C4 = 261.63 Hz, A4 = 440 Hz; SoundMatch learns the nearest MIDI root key — bell
on C5, pluck on A3 — and transposes cleanly across the keyboard), and tweak the knobs. Plugins pass `clap-validator` (35/44; 0 failed, 9 skipped optional extensions) and
the standalone host. Generated SoundMatch plugins implement `clap.preset-load/2` (and `.draft/2`)
for non-`.clap-preset` preset files, and `clap.state.load` accepts either `SMP1` + parameter
doubles (restore parameters) or the `SMDF` default-state marker (keep the baked-in learned
defaults, used by ScoreToDAW). Bitwig's `.clap-preset` files are a container: ASCII `clap`,
big-endian u32 plugin-ID length, plugin-ID bytes, then the raw `clap.state` payload.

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

## Platform support

| Component | macOS 15+ (Apple Silicon) | Linux x86-64 |
|---|---|---|
| SoundMatch.app, CLAP Harness.app, ScoreToDAW.app | Supported and tested | Blood sources build, but the `pkg/ui` Linux renderer needs wgpu-native v29 headers/libraries (not bundled); the desktop apps are not supported out of the box on Linux |
| SoundMatch-exported `.clap` plugins | Supported (`<Name>.clap/Contents/MacOS/<Name>` bundle directory) | Supported (`dist/<Name>.clap` shared object file) |
| Modal Gong / Orchestral Chimes / Handbell Choir / Music Box / Celesta / Church Organ | Supported (Cocoa GUI, or headless with `--no-gui`) | Supported with a **Blood `pkg/ui` GUI** (`dist/<Name>.clap` + `<Name>-gui` + `<Name>.rgba`; X11 embedded or floating) when wgpu-native v29 is available; otherwise headless / `--no-gui` |
| `tools/validate_plugin.sh`, `tools/validate_modal.sh` | Supported | Supported (auto-detects bundle directory vs shared object) |
| `tools/install_plugin.sh` | `~/Library/Audio/Plug-Ins/CLAP` | `~/.clap` |
| CLAP Harness native host engine (`host_engine.c`) | CoreAudio AudioQueue | ALSA (`libasound2-dev`); compiled and smoke-tested loading a Linux plugin and rendering audio |

Tested end-to-end on **macOS 15+ Apple Silicon** (Blood 0.0.23–0.0.25, Clang 16+) and on
**Linux Mint 22.3 / Ubuntu 24.04 x86-64** (GCC 13 / Clang 18, Blood 0.0.24, wgpu-native
v29.0.1.1, Vulkan lavapipe): the original three modal plugins and SoundMatch-exported plugins build on
Linux and pass the C host harnesses plus `clap-validator` (35/44, 0 failed, 9 skipped);
Music Box, Celesta and Church Organ share the same generator/Linux GUI helper framework and
are validated on macOS with `tests/modal_host.c`. On
Linux the modal plugins build with a **Blood `pkg/ui` GUI** embedded into the host X11 window
(XEmbed) or shown as a floating window; knob/test IPC, host rescan/flush/request_process
callbacks, hide/show, and destroy were verified under Xvfb with a C X11 CLAP GUI host. The
desktop app UIs remain macOS-first (their Blood sources compile on Linux, but the `pkg/ui`
Linux renderer needs wgpu-native; `clap_harness` was smoke-tested on Linux through its ALSA
host engine rather than its window). The Cocoa plugin GUIs (`gui.m`) are macOS-only.

## Requirements

- **macOS** 15+ on Apple Silicon (tested with Blood 0.0.23, 0.0.24, and 0.0.25) or **Linux
  x86-64** (tested on Mint 22.3/Ubuntu 24.04 with Blood 0.0.24), plus Clang 16+ (or GCC 13+ on
  Linux), `cc`, `uname`, and a POSIX shell. `blood` is found at `~/.local/bin/blood`,
  `~/.blood/bin/blood`, or on `PATH`; set `BLOOD` to override. The generated modal `build.sh`
  honours `BLOOD` at generation time and `SOUNDMATCH_CLAP_INCLUDE` for the CLAP include
  directory.
- Linux extras: `libasound2-dev` for the CLAP Harness host engine; `ffmpeg` for SoundMatch
  non-WAV decoding and `pw-play`/`ffplay`/`aplay` for SoundMatch preview playback; `zip`,
  `curl`, and optional `xmllint` for ScoreToDAW. The modal plugin generators and WAV fitter
  are Blood scripts (`tools/*.blood`) and need no Python.
- **Linux modal GUI extras**: wgpu-native v29 headers/libs (`webgpu/webgpu.h`,
  `webgpu/wgpu.h`, `libwgpu_native.so`), a Vulkan driver, the Wayland/XCB/xkbcommon/
  FreeType/HarfBuzz/Fontconfig development packages, and a `BLOOD_CC` wrapper that adds the
  wgpu-native include/lib paths and `-DUI_LINUX_HAS_WGPU=1` (see `pkg/ui/README.md`). The
  generators auto-use `~/.local/bin/wgpu-cc` if `BLOOD_CC` is unset. Clang 19+ is recommended;
  Clang 18 works via the checked-in `shaders_wgsl_fallback.inc` byte-array fallback for C23
  `#embed`. If the helper build fails, the Linux generators fall back to a headless plugin.
- Python 3 + Pillow + `numpy` are needed only for the optional artwork generators
  (`tools/make_icons.py`, `tools/make_*_hero.py`, `tools/make_blood_clap_mascot.py`); the
  generated `.icns`, `assets/*_hero.jpg`, and mascot files are already checked in. All modal
  plugin generation and WAV fitting is pure Blood (`blood run tools.modal_*.main`).
- Optional: Rust/Cargo + `clap-validator` for validator tests (`cargo install --git
  https://github.com/free-audio/clap-validator --locked`); `xmllint` + a `bitwig/dawproject`
  checkout for ScoreToDAW XSD validation.
- Network is **not** needed: `pkg/` vendors the required Blood UI packages (`ui`, `ui.app`,
  `ui.desktop` and dependencies); `vendor/clap/` and `harness/clap/` vendor the official CLAP
  1.2.2 headers (MIT).
- The modal generators embed their fitted parameter tables; no reference audio files are
  required to build them.

## Building the modal CLAP plugins (macOS and Linux)

Each modal generator writes a self-contained `<Name>.source/` project under `--out` (default
`~/Documents/SoundMatch`), copies in the C shim, headers, optional `gui.m`/`hero_image.h`, and a
platform-aware `build.sh`. `build.sh` detects `uname -s`:

```sh
# both platforms:
blood build <package> --emit staticlib -o libmgplugin.a
# macOS bundle (GUI unless --no-gui):
cc -O2 -std=c11 -c shim.c -I<clap include> -o shim.o
cc -O2 -fobjc-arc -c gui.m -I. -o gui.o   # when GUI is enabled
cc -dynamiclib -Wl,-force_load,libmgplugin.a shim.o [gui.o] \
   -framework Cocoa -framework QuartzCore -framework CoreGraphics \
   -o dist/<Name>.clap/Contents/MacOS/<Name>
# Linux shared object with Blood pkg/ui GUI (when gui_helper + modal_gui_linux.c + hero.rgba
# are staged by the generator):
cc -O2 -std=c11 -fPIC -c shim.c -I<clap include> -o shim.o
cc -O2 -std=c11 -fPIC -c modal_gui_linux.c -I. -I<clap include> -o modal_gui_linux.o
cc -shared -Wl,--whole-archive libmgplugin.a -Wl,--no-whole-archive \
   shim.o modal_gui_linux.o -lm -ldl -lpthread -o dist/<Name>.clap
cp gui_helper dist/<Name>-gui
cp hero.rgba dist/<Name>.rgba
# Linux headless fallback (--no-gui, or helper unavailable):
cc -O2 -std=c11 -fPIC -DMG_NO_GUI -c shim.c -I<clap include> -o shim.o
cc -shared -Wl,--whole-archive libmgplugin.a -Wl,--no-whole-archive shim.o \
   -lm -ldl -lpthread -o dist/<Name>.clap
```

Quick builds from the repo root (macOS or Linux with `blood` and a C compiler):

```sh
# one command for all ten (Modal Gong, Orchestral Chimes, Handbell Choir, Music Box, Celesta, Church Organ, Pipe Organ, Marimba, Vibraphone, Dulcimer):
tools/build_modal_plugins.sh                 # -> ~/Documents/SoundMatch
tools/build_modal_plugins.sh --no-gui /tmp/out

# or individually (no recording needed; Modal Gong reads assets/modal_gong_fit.json):
blood run tools.modal_chimes.main   -- --out ~/Documents/SoundMatch
blood run tools.modal_handbell.main -- --out ~/Documents/SoundMatch
blood run tools.modal_musicbox.main -- --out ~/Documents/SoundMatch
blood run tools.modal_gong.main     -- --out ~/Documents/SoundMatch

# headless (no Cocoa GUI) on macOS too:
blood run tools.modal_chimes.main   -- --out /tmp/out --no-gui
blood run tools.modal_handbell.main -- --out /tmp/out --no-gui
blood run tools.modal_gong.main     -- --out /tmp/out --no-gui
```

On Linux with wgpu-native configured, the generators build the Blood `pkg/ui` helper
(`modal_gui_linux.main` -> `<Name>.source/gui_helper`) and stage `hero.rgba` and
`modal_gui_linux.c`, so `build.sh` links the Linux GUI shim and emits `<Name>.clap`,
`<Name>-gui`, and `<Name>.rgba` under `dist/`. If the helper cannot be built, or with
`--no-gui`, the generators emit the headless shared object instead (and print a notice). Use
`--no-build` to generate the `.source` project without compiling. The generators resolve
`BLOOD` (environment variable, `~/.local/bin/blood`, `~/.blood/bin/blood`, then `PATH`) and
`SOUNDMATCH_CLAP_INCLUDE` (environment variable, else the repo's `vendor/clap/include`) while
writing `build.sh`; those paths are embedded in the generated script, so re-run the generator
on another machine (or adjust those variables before generating) if the paths differ.

### Linux Blood UI plugin GUI

The Linux modal GUI is generated by the Blood package `modal_gui_linux/` using the vendored
`pkg/ui` toolkit, and launched by the plugin's C guest shim (`tools/modal_gui_linux.c`):

- The helper is a sibling executable `<Name>-gui` next to `<Name>.clap`, with a raw
  1040×660 RGBA hero image `<Name>.rgba` (`assets/*_hero.rgba`). It draws the ray-traced hero,
  title/subtitle, custom canvas knobs with the same value formatters as the Cocoa GUI, and a
  **TEST** button (D2 for Gong, C4 for Chimes/Handbell/Music Box/Celesta/Church Organ); clicking the artwork also strikes/plays.
- `modal_shim.c` advertises `CLAP_WINDOW_API_X11` (and floating Wayland). On `set_parent`, the
  shim receives the host X11 parent XID and passes it to the helper via
  `BLOOD_UI_X11_PARENT`; the vendored `pkg/ui` X11 backend creates the window as a child of
  that XID (with `_XEMBED_INFO`), giving Bitwig-style embedded hosting. Without a parent XID
  the helper opens a floating top-level window.
- Params sync both ways through files in a per-instance `/tmp/modal-gui-*` directory: the
  shim's poller thread reads knob/test events (`event.txt`) and calls the plugin's atomic
  param setter + `clap_host_params` rescan/flush/request_process; host automation and state
  loads are written to `state.txt` for the helper's 50 ms tick.
- `tools/install_plugin.sh` on Linux copies `<Name>.clap`, `<Name>-gui`, and `<Name>.rgba`
  into `~/.clap`. `--no-gui` remains the headless fallback and is also what Clap-validator/C
  hosts exercise when no GUI is needed.
- The Linux GUI can be verified under Xvfb with `tools/validate_modal_gui.sh <Name>.clap`
  (uses `tests/gui_host_linux.c` + xdotool when present): embedded window creation, knob
  drag IPC, host rescan/flush/request_process, hide/show, and destroy all pass. The `pkg/ui` Linux host
  carries two small local patches: `BLOOD_UI_X11_PARENT` embedding support and the C23
  `#embed` fallback header for Clang < 19 (preserving the upstream `#embed` path).

## Headless trainer and validators

```sh
# train on a fixture, print progress, write best.wav and build a macOS .clap bundle
blood run --release soundmatch.train_cli.main -- testdata/pluck.wav /tmp/out 120 32
# args: <target.wav> [out_dir] [iterations] [population] [init_sigma] [smoothing] [extra_sigma] [seed]

# validate a SoundMatch-generated plugin (macOS bundle or Linux .clap shared object)
tools/validate_plugin.sh /tmp/out/SoundMatch-pluck-wav.source/dist/SoundMatch-pluck-wav.clap

# validate a modal plugin (ModalGong / OrchestralChimes / HandbellChoir / MusicBox / Celesta / ChurchOrgan / PipeOrgan) on macOS or Linux
tools/validate_modal.sh ~/Documents/SoundMatch/HandbellChoir.source/dist/HandbellChoir.clap
tools/validate_modal.sh ~/Documents/SoundMatch/HandbellChoir.source/dist/HandbellChoir.clap/Contents/MacOS/HandbellChoir
tools/validate_modal.sh ~/Documents/SoundMatch/MusicBox.source/dist/MusicBox.clap
tools/validate_modal.sh ~/Documents/SoundMatch/Celesta.source/dist/Celesta.clap
tools/validate_modal.sh ~/Documents/SoundMatch/ChurchOrgan.source/dist/ChurchOrgan.clap
```

Both scripts compile the C host with `-lm -ldl` (needed on Linux) and, when `clap-validator`
is on `PATH`, run it against the bundle/shared object; otherwise they print an install hint.

`clap-validator` is optional: `cargo install --git https://github.com/free-audio/clap-validator --locked`.
`tests/modal_host.c` adapts to each modal plugin's parameter count (12+; current 13 celesta, marimba or dulcimer/14 chimes/15 gong or vibraphone/16 music box/17 church organ or pipe organ/18 handbell params).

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
  why the staticlib + explicit link step is used.)

## Tests

```sh
blood test -k soundmatch     # 22 tests: synth, WAV I/O, features, optimizer, codegen, pipeline
blood test -k clap_harness   # 2 tests: keyboard/note helpers, path/text helpers
blood test -k scoretodaw     # 5 tests: escaping, time sigs/pitches, JSON decode, XSD-valid DAWproject, pages
blood check
blood lint src harness scoretodaw modal_gui_linux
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
  io.blood               WAV codec, target loading/trim/normalize, platform playback
  paths.blood            runtime path resolution
  codegen.blood          generated CLAP plugin project (Blood + C shim) and build
  main.blood             desktop UI (pkg/ui)
  train-cli.blood        headless trainer
  export-demo.blood      demo exporter for a fixed patch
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
  host_engine.c          CLAP host + CoreAudio/ALSA engine exposed as hx_* C ABI
  clap/                  vendored CLAP 1.2.2 headers for host_engine.c
  harness_tests.blood
modal_gui_linux/         Blood pkg/ui Linux plugin GUI helper (hero, knobs, TEST, IPC)
tests/clap_host.c        standalone CLAP host harness for generated SoundMatch plugins
tests/modal_host.c       standalone CLAP host harness for ModalGong / Chimes / Handbell / MusicBox / Celesta / ChurchOrgan / PipeOrgan / Marimba / Vibraphone / Dulcimer
tests/gui_host_linux.c   X11 CLAP GUI host for Linux modal GUI embedding/IPC tests
tools/
  package.blood          workspace member for the Blood modal generators (entry: module.main)
  modal-common.blood     shared generator helpers (paths/process/formatting/templates)
  modal-gong.blood       modal partial fitter + Blood/C/ObjC/macOS + Blood UI Linux generator
  modal-chimes.blood     tubular-bell chimes generator (Blood DSP + C shim + Cocoa/Blood UI)
  chimes_gui.m           Orchestral Chimes Cocoa GUI (hero, 14 knobs, tube-click, Test)
  make_chimes_hero.py    ray-traced chimes stand + judge's gavel hero renderer
  modal-handbell.blood   handbell modal + gyratory swing generator (Cocoa/Blood UI)
  handbell_gui.m         Handbell Choir Cocoa GUI (hero, 18 knobs, Test)
  make_handbell_hero.py  ray-traced handbell + swirl arcs hero renderer
  modal-musicbox.blood   music-box plucked-comb modal generator (Cocoa/Blood UI)
  musicbox_gui.m         Music Box Cocoa GUI (hero, 16 knobs, Test)
  make_musicbox_hero.py  ray-traced wooden music box + comb/cylinder hero renderer
  modal-celesta.blood    celesta metal-plate + felt-hammer modal generator (Cocoa/Blood UI)
  celesta_gui.m          Celesta Cocoa GUI (hero, 13 knobs, Test)
  make_celesta_hero.py   ray-traced ebony celesta + steel plates/keys hero renderer
  modal-churchorgan.blood church organ sustained pipe-rank + reverb generator (Cocoa/Blood UI)
  churchorgan_gui.m      Church Organ Cocoa GUI (hero, 17 knobs, Test)
  make_churchorgan_hero.py ray-traced church organ facade/console hero renderer
  modal-pipeorgan.blood  pipe organ sustained pipe-rank + reverb generator (Cocoa/Blood UI)
  pipeorgan_gui.m        Pipe Organ Cocoa GUI (hero, 17 knobs, Test)
  make_pipeorgan_hero.py ray-traced rose-window pipe organ facade/console hero renderer
  modal-marimba.blood    marimba rosewood-bar modal generator (Cocoa/Blood UI)
  marimba_gui.m          Marimba Cocoa GUI (hero, knobs, Test)
  make_marimba_hero.py   ray-traced concert marimba + mallets hero renderer
  modal-vibraphone.blood vibraphone aluminum-bar modal generator (Cocoa/Blood UI)
  vibraphone_gui.m       Vibraphone Cocoa GUI (hero, knobs, Test)
  make_vibraphone_hero.py ray-traced vibraphone + motor/resonators hero renderer
  modal-dulcimer.blood   hammered dulcimer string modal generator (Cocoa/Blood UI)
  dulcimer_gui.m         Dulcimer Cocoa GUI (hero, knobs, Test)
  make_dulcimer_hero.py  ray-traced hammered dulcimer + hammers hero renderer
  modal_shim.c.in        C CLAP shim template (Cocoa/Linux GUI or -DMG_NO_GUI)
  templates/             generated plugin/shim build templates (*.in)
  modal_gui.m/.h         Cocoa plugin UI (hero image, knobs, Test button)
  modal_gui_linux.c      Linux CLAP GUI backend (spawns helper, X11 embed, IPC)
  modal-linux-gui.blood  builds/stages the Blood pkg/ui Linux helper for generators
  make_gong_hero.py      ray-traced hero image renderer (numpy + Pillow)
  make_blood_clap_mascot.py  three hero medallions + glossy blood drop mascot renderer
  make_icons.py          generates assets/icons/*.icns (Pillow + iconutil)
  package_apps.sh        packages SoundMatch.app, CLAP Harness.app and ScoreToDAW.app bundles
  build_apps.sh          builds all three apps and packages them
  validate_plugin.sh     C host + clap-validator on a SoundMatch .clap (macOS bundle or Linux .so)
  validate_modal.sh      C host + clap-validator on a modal .clap (macOS bundle or Linux .so)
  validate_modal_gui.sh  Xvfb X11 embedding + knob IPC test for Linux modal Blood GUIs
  install_plugin.sh      copies a .clap locally (~/Library/... or ~/.clap) or scp to a macOS host
assets/icons/            SoundMatch.icns, CLAPHarness.icns, ScoreToDAW.icns (+ PNG previews)
assets/modal_gong_hero.*  ray-traced 2x gong hero image embedded in ModalGong GUI
assets/chimes_hero.*      ray-traced 2x chimes stand + gavel hero embedded in Chimes GUI
assets/handbell_hero.*    ray-traced 2x handbell + swirl arcs hero embedded in Handbell GUI
assets/musicbox_hero.*    ray-traced 2x music box + comb/cylinder hero embedded in Music Box GUI
assets/celesta_hero.*     ray-traced 2x celesta + steel plates/keys hero embedded in Celesta GUI
assets/churchorgan_hero.* ray-traced 2x church organ facade/console hero embedded in Church Organ GUI
assets/pipeorgan_hero.*  ray-traced 2x rose-window pipe organ facade/console hero embedded in Pipe Organ GUI
assets/marimba_hero.*    ray-traced 2x concert marimba + mallets hero embedded in Marimba GUI
assets/vibraphone_hero.* ray-traced 2x vibraphone + motor/resonators hero embedded in Vibraphone GUI
assets/dulcimer_hero.*   ray-traced 2x hammered dulcimer + hammers hero embedded in Dulcimer GUI
assets/*_hero.rgba        1040x660 raw RGBA hero images uploaded by the Linux Blood GUI helper
                           (derived from the checked-in hero JPEGs with Pillow)
assets/blood-clap-mascot.png  2048x2048 mascot: the three hero artworks around a blood drop
                           (rendered by tools/make_blood_clap_mascot.py)
vendor/clap/             official CLAP 1.2.2 headers (MIT, see vendor/clap/LICENSE)
pkg/                     vendored Blood UI packages (MIT, see pkg/LICENSE.blood)
testdata/                pluck.wav, bell.wav fixtures
LICENSE                  Apache License 2.0 for this repository
```

## License

This repository is licensed under the [Apache License, Version 2.0](LICENSE).

Third-party components and provenance:

- `vendor/clap/` and `harness/clap/` contain the official CLAP 1.2.2 headers, © Alexandre BIQUE,
  MIT License — see `vendor/clap/LICENSE` (and `harness/clap/LICENSE`).
- `pkg/` contains vendored Blood packages copied from
  [anomalyco/blood](https://github.com/anomalyco/blood), MIT License — see `pkg/LICENSE.blood`.
- `testdata/bell.wav` and `testdata/pluck.wav` are small audio fixtures used by tests.
- No third-party audio recordings are included. Fitted parameter data is checked in at
  `assets/modal_gong_fit.json` (Modal Gong), `assets/handbell_fit.json` (Handbell Choir, four
  fitted anchor tables), `assets/musicbox_fit.json` (Music Box, seven fitted anchor tables),
  and `assets/celesta_fit.json` (Celesta, seven fitted anchor tables). Hero/mascot artwork
  (`assets/*_hero.*`, `assets/blood-clap-mascot.png`) is rendered by scripts in `tools/`
  (the mascot still depicts the three original modal plugins).
