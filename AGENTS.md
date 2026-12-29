# AGENTS.md — technical notes

`blood-clap` is a Blood-language repo containing cross-platform CLAP 1.2.2 synthesizer plugins
(Modal Gong, Orchestral Chimes, Handbell Choir, Music Box, Celesta, Church Organ, Pipe Organ, Marimba, Vibraphone, Dulcimer) plus macOS desktop tools (SoundMatch, CLAP
Harness, ScoreToDAW). Plugin DSP is Blood; CLAP ABI shims are C; plugin GUIs are Cocoa on macOS
and a Blood `pkg/ui` helper on Linux.

## Quick commands

```sh
blood check
blood test -k soundmatch     # 22 tests
blood test -k scoretodaw     # 5 tests
blood test -k harness_logic  # 2 tests
blood test -k note_monotonic # 10 tests
blood run note_monotonic.main --release   # pitch monotonicity across all 10 modal plugins
blood lint src harness scoretodaw modal_gui_linux note_monotonic tools
blood build soundmatch.main -o soundmatch
blood build clap_harness.main -o clap_harness
blood build scoretodaw.main -o scoretodaw_app
tools/build_apps.sh

tools/build_modal_plugins.sh   # all ten modal plugins -> ~/Documents/SoundMatch
blood run tools.modal_chimes.main   -- --out ~/Documents/SoundMatch
blood run tools.modal_handbell.main -- --out ~/Documents/SoundMatch
blood run tools.modal_musicbox.main -- --out ~/Documents/SoundMatch
blood run tools.modal_celesta.main  -- --out ~/Documents/SoundMatch
blood run tools.modal_churchorgan.main -- --out ~/Documents/SoundMatch
blood run tools.modal_pipeorgan.main -- --out ~/Documents/SoundMatch
blood run tools.modal_marimba.main -- --out ~/Documents/SoundMatch
blood run tools.modal_vibraphone.main -- --out ~/Documents/SoundMatch
blood run tools.modal_dulcimer.main -- --out ~/Documents/SoundMatch
blood run tools.modal_gong.main     -- --out ~/Documents/SoundMatch   # uses assets/modal_gong_fit.json
blood run tools.modal_gong.main -- path/to/gong-hit.wav --strike 0.56 --out ~/Documents/SoundMatch
# add --no-gui for headless builds or --no-build to only generate the project

tools/validate_modal.sh path/to/Plugin.clap
tools/validate_plugin.sh path/to/SoundMatch-plugin.clap
tools/validate_modal_gui.sh path/to/Linux-modal-plugin.clap   # Linux Xvfb/X11 test
tools/install_plugin.sh path/to/Plugin.clap [user@host]
```

## Blood + CLAP ABI findings

### What works

- **C ABI output**: `blood build PKG --emit cdylib --emit-header out.h -o libfoo.dylib` and
  `--emit staticlib` work; `--emit-header` emits `_Static_assert`s for crossing `@repr(C)`
  struct size/alignment.
- **C vtables**: a `@repr(C)` struct whose fields are `std.ffi.CFn<fn(...) -> ...>` crosses as
  a real C function-pointer table (8 bytes/slot, by value or pointer). Plain `fn(...)` fields
  are Blood function pointers and do not cross.
- **C-ABI function addresses**: `@c_fn("sym") fn ...` defines a C-ABI entry; an extern service
  op with `@c_symbol("sym") fn f() -> std.ffi.CFn<fn(...) -> ...>` takes its link-time address
  (no C shim needed for Blood-owned vtables).
- **Calling C function pointers**: `priv extern service Indirect { @indirect fn op(f: u64,
  args...) -> R }` called inside `provide { std.Unsafe } { provide { Indirect } { ... } }`.
  `provide { std.Unsafe, Indirect }` in one block is refused (`@indirect` needs `std.Unsafe`
  in an enclosing `provide`).
- **Calling C functions**: `extern service S { fn f(args) -> R = "c_symbol" }` +
  `provide { S } { ... }`. For a function address use `@c_symbol` (returns `CFn<F>`).
- **C sources**: `ffi: Ffi { symbols: ["prefix_*", "@indirect"], common: Link { c_sources:
  ["shim.c"], include_dirs: ["."] } }`. Every referenced C symbol must match a `symbols` entry
  (exact or trailing `*`).
- **Persistent state**: Blood frees call-scoped allocations when an `@export` returns. Put
  state in C-owned memory (shim `calloc`/static), pass `std.ffi.MutPtr<State>` /
  `Ptr<State>` where `State` is `@repr(C) @derive(Copy)`; read/write under
  `provide { std.Unsafe }` with `read()`/`write()` or `read_at`/`write_at`. `MutPtr<State>`
  crosses as `State *` — do not mark the parameter `mut` (becomes `State **`).
- **CFn params**: `cb: std.ffi.CFn<fn(A) -> R>` crosses as a C function-pointer parameter
  (`blood_cfn_t` in headers for complex signatures; cast in C).
- **Atomics/threads/SIMD**: `std.rt.atomic_load_at`/`atomic_store_at`/`atomic_swap_at`/
  `atomic_cas_at` on raw addresses; `std.sync.Mutex`/`Shared`/`Atomic`; `std.tasks` with
  `provide { std.tasks.Tasks = std.tasks.PoolTasks }`; `std.simd`; `@overflow(wrap)`,
  `@inline(always)`. Walk C arrays with `Ptr.read_at`/`MutPtr.write_at` under `std.Unsafe`.
- **`--emit-header` caveat**: `CFn<fn(...)>` fields may render as `blood_cfn_t`
  (`void (*)(void)`) while layout/size stays exact. `@export` functions have default
  visibility; Mach-O names have a leading `_`.

### What does not work, and the fix

- **Exporting a data symbol (CLAP `clap_entry`)**: `@export` only applies to functions, and a
  `--emit cdylib` passes a closed linker export allowlist (Mach-O `-exported_symbols_list`,
  ELF `local: *` version script), stripping C globals. Fix: define `clap_entry` in the C shim,
  build Blood with `--emit staticlib -o libplugin.a`, then link:
  `cc -dynamiclib -Wl,-force_load,libplugin.a -o Foo.clap/Contents/MacOS/Foo` (Linux:
  `cc -shared -Wl,--whole-archive libplugin.a -Wl,--no-whole-archive shim.o -o Foo.clap ...`).
  The host's `dlsym(lib, "clap_entry")` finds the data symbol; its vtables point at
  `@c_fn`/`@export` Blood functions.
- **No mutable globals**: C shim owns `clap_entry`, factory, `clap_plugin_t`, instance state.
- **`@c_fn`/`@export` functions are not Blood `fn(...)` values**: build tables from
  `std.ffi.CFn` via `@c_symbol` in an `@export`, or let the C shim take addresses.
- **Crossing params**: scalars, bool, `[T]` slices (ptr+len), `Ptr`/`MutPtr`/`Option<Ptr>`,
  `CStr`, `CFn`, flat `@repr(C)` structs (use `CFn`, not `fn`), `@repr(C)` payload enums,
  `@repr(transparent)` handles. `Option<MutPtr<T>>` as `@c_symbol` return is refused — return
  `MutPtr<T>` and check `is_null()`. `str` does not cross; use `CStr`/`[u8]`.

### Blood syntax reminders

No `let mut`; `;` optional; one statement per line; no `/* */`; no `impl` (use `fn Type.method`).
Function-pointer fields must go through a local (`let f = s.f; f(x)`). `str` has `.len()`;
interpolate with `"$x ${expr}"`. Extern service ops use `= "c_symbol"` or `@c_symbol(...)`;
separate ops by newlines/semicolon as needed. Struct fields need defaults for `@derive(std.Json)`
(missing fields fall back to defaults; `null` needs `Option<T>`). Fixed array lengths must be
literal (`[f32; 31]`, not a const name). `@derive(std.Json)` errors use owning struct/enum.

## CLAP 1.2.2 ABI notes

Official headers are vendored at `vendor/clap/include/clap/` (MIT); `harness/clap/` is a
flattened copy for `host_engine.c` (keep in sync). Key shapes:

- `clap_entry` is a **data** symbol `{ clap_version_t {u32 major, minor, revision};
  bool (*init)(const char *plugin_path); void (*deinit)(void);
  const void *(*get_factory)(const char *factory_id); }` with `CLAP_VERSION_INIT {1,2,2}`.
  `get_factory("clap.plugin-factory")` returns a factory with `get_plugin_count`,
  `get_plugin_descriptor`, `create_plugin`.
- `clap_plugin_descriptor_t`: version, id, name, vendor, urls, version, description,
  null-terminated `features` (e.g. `"instrument"`, `"synthesizer"`, `"stereo"`).
- `clap_plugin_t` embeds its function pointers directly (no separate vtable pointer):
  desc, plugin_data, init, destroy, activate, deactivate, start_processing, stop_processing,
  reset, process, get_extension, on_main_thread. Host calls `init(plugin)` after
  `create_plugin`; `destroy` only when deactivated.
- `process_status`: ERROR=0, CONTINUE=1, CONTINUE_IF_NOT_QUIET=2, TAIL=3, SLEEP=4.
- `"clap.audio-ports"`: `clap_audio_port_info_t { u32 id; char name[256]; u32 flags;
  u32 channel_count; const char *port_type; u32 in_place_pair; }`; `port_type` is `"mono"` /
  `"stereo"`; `CLAP_AUDIO_PORT_IS_MAIN = 1<<0`, `SUPPORTS_64BITS = 1<<1`,
  `CLAP_INVALID_ID = UINT32_MAX`.
- `"clap.note-ports"`: `clap_note_port_info_t { u32 id; u32 supported_dialects;
  u32 preferred_dialect; char name[256]; }`; dialects CLAP=1<<0, MIDI=1<<1, MIDI_MPE=1<<2,
  MIDI2=1<<3.
- `"clap.params"`: count, get_info, get_value, value_to_text, text_to_value, flush.
  `clap_param_info_t { u32 id; u32 flags; void *cookie; char name[256]; char module[1024];
  f64 min_value; f64 max_value; f64 default_value; }` (`cookie` sits after `flags`).
  Flags: `IS_STEPPED=1<<0`, `IS_READONLY=1<<3`, `IS_AUTOMATABLE=1<<5`, `IS_MODULATABLE=1<<10`,
  `REQUIRES_PROCESS=1<<15`, `IS_ENUM=1<<16`.
- `"clap.preset-load/2"` and compat `"clap.preset-load.draft/2"`: `from_location(plugin,
  location_kind, location, load_key)`; host extension `clap_host_preset_load_t { on_error,
  loaded }` optional. Needed for non-`.clap-preset` preset files.
- **Bitwig `.clap-preset` container**: ASCII `"clap"`, big-endian u32 plugin-ID length,
  plugin-ID bytes (descriptor `id`), then raw `clap.state.load` payload. Bitwig state streams
  use big-endian 4-byte string lengths. Bitwig's importer copies `<State>` only if the
  destination basename does not already exist under
  `~/Library/Application Support/Bitwig/Bitwig Studio/plugin-states`; use unique preset
  filenames and remove stale copies when formats change.
- `"clap.state"`: save/load `clap_ostream_t`/`clap_istream_t` (loop until all bytes moved;
  `<= 0` is EOF/error). After `load` changes params, call host params
  `rescan(CLAP_PARAM_RESCAN_VALUES | CLAP_PARAM_RESCAN_TEXT)`; validator reproducibility tests
  require it. Optional `"clap.latency"` (`u32 get(plugin)`).
- Events: input `clap_input_events_t { ctx; size; get }`, output
  `clap_output_events_t { ctx; try_push }`. Header `{ u32 size; u32 time; u16 space_id;
  u16 type; u32 flags }`; core space 0. Types NOTE_ON=0, NOTE_OFF=1, NOTE_CHOKE=2, NOTE_END=3,
  NOTE_EXPRESSION=4, PARAM_VALUE=5, PARAM_MOD=6, PARAM_GESTURE_BEGIN=7, PARAM_GESTURE_END=8,
  TRANSPORT=9, MIDI=10, MIDI_SYSEX=11, MIDI2=12. Note event `{ header; i32 note_id (signed,
  -1 wildcard); i16 port_index; i16 channel; i16 key; f64 velocity }`. Param event `{ header;
  u32 param_id; void *cookie; i32 note_id; i16 port_index; i16 channel; i16 key; f64 value }`.
  MIDI event `{ header; u16 port_index; u8 data[3] }`.
- Audio: `clap_process_t { i64 steady_time; u32 frames_count; const transport;
  const clap_audio_buffer_t *audio_inputs; clap_audio_buffer_t *audio_outputs;
  u32 audio_inputs_count; u32 audio_outputs_count; in_events; out_events }`.
  `clap_audio_buffer_t { float **data32; double **data64; u32 channel_count; u32 latency;
  u64 constant_mask }`; respect `channel_count` (mono or stereo).
- Plugin layout: macOS bundle `Name.clap/Contents/MacOS/Name` (+ optional `Info.plist`);
  Linux `.clap` shared object. Validate with `tests/clap_host.c`/`tests/modal_host.c` and
  `clap-validator` (`cargo install --git https://github.com/free-audio/clap-validator --locked`);
  a plugin with audio-ports + note-ports + params + state passes 35/44 tests with 9 optional
  extension tests skipped.

## Workspace and dependencies

- Required Blood packages are vendored under `pkg/` (`ui` plus nested `app`/`desktop`/`tokens`/
  `authority`/`doc`/`handoff`/`render_plan`, and `abi`, `color`, `gpu`, `motion`, `verify`;
  unused nested package dirs removed), synced from anomalyco/blood v0.0.26. Omitted:
  `ui/android`, `ui/examples`, `ui/terminal`, `ui/web`, `abi/export_tests`, and
  `ui/app/guide_tests.blood` (it only checks because no other workspace package depends on
  `ui.app`). Do not rely on `blood pkg add`; it clones the whole Blood repository and can
  fail on slow networks.
- `workspace.blood`: `members: ["pkg/**", ".", "harness", "harness_logic", "scoretodaw",
  "modal_gui_linux", "tools", "note_monotonic"]` — root `"."` is required or `src/` is ignored. Root `package.blood` has `src:
  "src"` and caps `.Clock, .Env, .Fs, .Process, .Random, .Scheduler, .Stdio`; deps `ui`,
  `ui.app`, `ui.desktop` with `allow_ffi: true`. Local workspace deps refuse `allow_callbacks`;
  plain `allow_ffi: true` suffices. `tools/package.blood` (`name: "tools"`, `src: "."`) is a
  Blood-only package of standalone generator mains (`tools.modal_gong.main`,
  `tools.modal_chimes.main`, `tools.modal_handbell.main`, `tools.modal_musicbox.main`, `tools.modal_celesta.main`, `tools.modal_churchorgan.main`, `tools.modal_pipeorgan.main`, `tools.modal_marimba.main`, `tools.modal_vibraphone.main`, `tools.modal_dulcimer.main`) with the same caps.
- `note_monotonic/` is a Blood workspace package (FFI symbols `dlopen/dlsym/dlclose/dlerror/@indirect`,
  Linux `-ldl`) that dynamically loads built `.clap` binaries and asserts every upward half-step
  raises estimated base pitch (default keys 24..108; `--keys A:B`; `--verbose`; exit 1 on any
  failure). `logic.blood` holds FFT/estimator/defaults; `logic_tests.blood` has 10 unit tests.
  Plugin discovery uses `$HOME/Library/Audio/Plug-Ins/CLAP`, `$HOME/.clap`, and
  `SOUNDMATCH_EXPORT_DIR`/`$HOME/Documents/SoundMatch/*.source/dist` — no hard-coded user paths.
- **Generated-build path helpers**: `tools/modal-common.shell_home_expr` and
  `soundmatch.paths.shell_home_expr` replace a leading `$HOME` directory with literal `$HOME`
  for generated `build.sh` files; templates use `BLOOD="${BLOOD:-...}"` and
  `CLAP_INC="${SOUNDMATCH_CLAP_INCLUDE:-...}"`, so no `/Users/<name>` or `/home/<name>` is
  baked into generated projects. `tools/modal-common.exists`/`home_dir`/`expand_user` and
  `soundmatch.paths.resolve_*` resolve env overrides (`BLOOD`, `SOUNDMATCH_HOME`,
  `SOUNDMATCH_CLAP_INCLUDE`, `SOUNDMATCH_EXPORT_DIR`) and Linux/macOS `$HOME` paths at runtime.
- Tests needing files/processes use `provide { std.sys.Host } { ... }`. Non-entry mains should
  put needs on a private `fn run() needs { ... }` called inside `provide { std.sys.Host } { run() }`;
  putting needs directly on a non-entry main can force every Host capability.
- App wiring: `provide { std.sys.Host, ui.WindowHost, ui.desktop.DesktopSys } { provide {
  ui.desktop.Host.Live } { ... ui.app.run("Title", w, h, state, draw, { mut s, move msg,
  mut cmds => on(mut s, move msg, mut cmds) }) } }`. Inline callbacks may declare needs.
- File dialogs: `ui.desktop.open_files(ui.desktop.OpenFileOptions { title: .Some(..),
  prompt: .Some(..), allowed_extensions: [...] })` returns `Option<Vec<str>>`.
- Async playback: `std.sys.spawn_io(std.sys.command(prog) + arg, SpawnOptions { stdin: .Null,
  stdout: .Null, stderr: .Null, own_group: false, reset_sigpipe: true, detached: true })`,
  then consume `child.detach()` (`.Ok(_) => ()`, `.Err(IoDetachError { child, .. }) =>
  child.abort()`); discarding `detach()` fails `linear_not_consumed`.
- `std.sys.Process.run` returns `Output { status, stdout, stderr }`; use `run_status` when
  inspecting non-zero exit codes. `std.enc.base64_str(bytes, std.enc.Base64.Standard)` encodes
  images.

## SoundMatch (`src/`, `package.blood`)

- **Pure Blood DSP/audio**: WAV decode/encode, FFT, Hann window and feature extraction live in
  `src/io.blood` and `src/features.blood`; no `pkg/audio` dependency, so the synth core and
  generated plugin are std-only. Target analysis uses native sample rate (8–192 kHz);
  `MAX_TARGET_SECONDS = 1.5`.
- **Synth** (`src/synth.blood`, `N_PARAMS = 31`): log pitch 55–4186 Hz; normalized
  sine/saw/square/triangle blend (all <= 0.05 => sine); detune/unison; 2-op FM
  ratio/index/decay; pitch env; ADSR amp env (note-off release uses decay time); SVF filter
  cutoff/resonance/env amount/env decay with `P_FILTER_MODE` (0 LP -> 0.5 BP -> 1 HP) and
  `P_FILTER_BLEND`; noise level/decay; drive; three inharmonic sine partials
  `P_PARTIAL{1,2,3}_RATIO` (2–32× fundamental), `P_PARTIAL{1,2,3}_LEVEL`, shared
  `P_PARTIAL_DECAY` (0.02–6 s), mixed after the filter. `SynthState` is `@repr(C)
  @derive(Copy)` with `p: [f32; 31]` (C-owned memory in plugins). `Patch.from_norm(p, sr)`
  precomputes coefficients; `step(mut st, patch)` renders a sample; `render_norm(p, sr,
  frames)` is the trainer path. `note_on(st, key, velocity)` uses standard 12-TET
  (`midi_hz`: key 60 = C4 = 261.63 Hz, key 69 = A4 = 440 Hz) and sets
  `pitch_scale = midi_hz(key) / patch.freq_hz`; `step` scales filter cutoff by
  `pitch_scale`, so the patch transposes as a whole (nearest root key:
  `learned_root_key(patch.freq_hz)`). `render_norm` bypasses `note_on` and calls
  `trigger_voice` with `freq_hz = patch.freq_hz`, `pitch_scale = 1.0`.
- **Hot-path perf**: avoid `std.f32.floor` per sample (use `to_i32().to_f32()` floor helper);
  skip FM/unison/noise/filter-env when params are ~0. Release ~7–8 ms per rendered second;
  dev is ~4–5× slower (`blood test`/`blood run` default dev).
- **Features/reward** (`src/features.blood`): scales 512/256, 2048/1024, 4096/2048 with
  band counts 24/36/48. Store window-normalized linear magnitude frames (`m*`), log band
  energies (`b*`, geometric bands 40 Hz–16 kHz, `ln(1e-3 + energy)`), and 10 ms log-RMS frames
  (`env`). Loss = `0.25*SC512 + 0.35*SC2048 + 0.40*SC4096 + 0.10*b0 + 0.12*b1 + 0.12*b2 +
  0.35*env`, SC = mean per-frame `||ref - cand|| / ||ref||`; reward `1/(1+loss)`.
- **Optimizer** (`src/optimizer.blood`): CEM over diagonal Gaussian policy; `Trainer` is
  `@derive(Copy)`; `prior_params()` playable patch; `grid_pitch(target, sr, frames)` sweeps
  25 log pitches × {LP, BP}. UI defaults: 120 iterations, pop 32, elites 6, init_sigma 0.25,
  smoothing 0.75, extra_sigma 0.01, min_sigma 0.02. One iteration per `on` tick
  (`cmds.after(std.time.millis(4), Msg.TrainTick)`).
- **Codegen** (`src/codegen.blood`): writes `<export_root>/SoundMatch-<slug>.source/` with
  `package.blood` (`soundmatch_plugin`, `ffi: Ffi { symbols: ["sm_*"] }`), `plugin.blood`
  (`src/synth.blood` namespace renamed + `sm_*` exports), `shim.c` (embedded template;
  placeholders slug/display/defaults), `Info.plist`, `build.sh`. `build.sh` checks `uname -s`:
  Darwin links `-dynamiclib -Wl,-force_load` to `dist/<Name>.clap/Contents/MacOS/<Name>`;
  Linux compiles `shim.c -fPIC` and links `cc -shared -Wl,--whole-archive libsmplugin.a
  -Wl,--no-whole-archive shim.o -lm -ldl -lpthread -o dist/<Name>.clap`. `export_plugin` runs
  `/bin/sh build.sh` in the project dir and returns `{ ok, dir, bundle, log }`; `abs_dir()`
  prepends `$PWD` for relative include paths (build.sh `cd`s first). `plugin.blood` is copied
  from `resolve_synth_src()` (repo `src/synth.blood`; env `SOUNDMATCH_SRC` overrides).
  C shim implements entry/factory/plugin/audio-ports (stereo out)/note-ports (CLAP+MIDI)/
  31 automatable params/state (`SMP1` + 31 f64, rescan on load)/preset-load
  (`clap.preset-load/2` + `.draft/2`; `SMP1` restores params, `SMDF`/other keeps baked
  defaults, calls host `loaded`)/sample-accurate splitting of NOTE_ON/OFF/CHOKE, PARAM_VALUE
  and MIDI 0x90/0x80. Host pointer is stored for state-load rescan and preset-load `loaded`.
- **Host/tests**: `tests/clap_host.c` (40+ checks incl. preset-load; param count dynamic so
  24- and 31-param plugins pass; compile `cc -std=c11 -Ivendor/clap/include tests/clap_host.c
  -lm -ldl -o /tmp/clap_host`). `tools/validate_plugin.sh` builds/runs it plus `clap-validator`
  for macOS bundle or Linux `.clap`. `tools/install_plugin.sh <bundle> [host]` copies locally
  to `~/Library/Audio/Plug-Ins/CLAP` (macOS) or `~/.clap` (Linux), or `scp`s to a remote macOS
  host; Linux file bundles also copy sibling `<stem>-gui` and `<stem>.rgba` if present.
- **Env**: `SOUNDMATCH_TARGET` (preload audio), `SOUNDMATCH_EXPORT_DIR` (default
  `~/Documents/SoundMatch`), `SOUNDMATCH_SRC`, `SOUNDMATCH_CLAP_INCLUDE`, `SOUNDMATCH_HOME`,
  `BLOOD`.
- **Dev helpers**: `src/train-cli.blood` (target, out_dir, iterations, population, init_sigma,
  smoothing, extra_sigma, seed, optional normalized pitch override; writes best.wav), `src/
  export-demo.blood` (fixed patch to `/tmp/soundmatch-demo`), `src/profile.blood` (reward
  probe). Keep `src/synth.blood` and `SHIM_TEMPLATE` param names/count in sync when changing
  `N_PARAMS` (31).
- **Input/playback**: WAV decoded natively; other formats convert via `/usr/bin/afconvert -f
  WAVE -d LEI16` (macOS) or `ffmpeg -ac 1 -c:a pcm_s16le -f wav` (Linux). `play_file` picks
  `/usr/bin/afplay`, then `/usr/bin/pw-play`, `/usr/bin/ffplay`, else `aplay`
  (`play_file` needs `std.sys.Fs` to probe).

## Modal plugins (shared)

Generators are pure Blood scripts in the `tools` workspace package (`tools/package.blood`):
`tools/modal-gong.blood`, `tools/modal-chimes.blood`, `tools/modal-handbell.blood`,
`tools/modal-musicbox.blood`, `tools/modal-celesta.blood`, `tools/modal-churchorgan.blood`, `tools/modal-pipeorgan.blood`, `tools/modal-marimba.blood`, `tools/modal-vibraphone.blood`, `tools/modal-dulcimer.blood`, sharing
`tools/modal-common.blood` and `tools/modal-linux-gui.blood`, run via
`blood run tools.modal_gong.main -- ...` etc. Generated-file templates live in
`tools/templates/*.in` (`modal_*_plugin.blood.in`, `package.blood.in`, `info.plist.in`,
`build.sh.in`, `build_gui.sh.in`); shared C shim template `tools/modal_shim.c.in`; Cocoa GUI
`tools/modal_gui.m/.h` (gong) and `chimes_gui.m`/`handbell_gui.m`/`musicbox_gui.m`/`celesta_gui.m`/`churchorgan_gui.m`/`pipeorgan_gui.m`/`marimba_gui.m`/`vibraphone_gui.m`/`dulcimer_gui.m`; Linux GUI backend
`tools/modal_gui_linux.c` + helper package `modal_gui_linux/`; staging helper
`tools/modal-linux-gui.blood`. `tools/build_modal_plugins.sh` runs all ten. Artwork
renderers (`tools/make_*.py`, `make_icons.py`, `make_blood_clap_mascot.py`) remain Python +
numpy/Pillow and are optional (outputs checked in).

- **C shim (`modal_shim.c.in`)**: exports `mg_init`, `mg_set_params`, `mg_note_on`,
  `mg_note_off(state, key)`, `mg_reset`, `mg_process`; per-voice release passes key.
  `mg_plugin_t.params` is `_Atomic double[MG_N_PARAMS]` with helpers `mg_param_get/set` and
  snapshot before `mg_set_params`; pending test note atomics (`pending_test_key/vel`)
  consumed in `mg_render_segment` on the audio thread. State magic `MGP1` + param doubles,
  default marker `MGDF`; preset-load accepts `MGP1` (and `SMDF` default for SoundMatch).
  `module` = display name. GUI callbacks update atomics and call host params
  `rescan(VALUES|TEXT)` + `request_flush` + host `request_process`; test callback sets pending
  note + `request_process`. `mg_plugin_destroy` guards GUI destruction.
- **Params/state**: `MGP1` state payload is `4 + 8*N_PARAMS` bytes. `clap.preset-load` handles
  `MGP1`; state load rescans values/text. `note_off` sets per-voice releasing; `release` env
  decays to silence (tests wait enough blocks).
- **Build templates**: platform-aware `build.sh` (`uname -s`):
  - macOS GUI: compile `shim.c`, `gui.m -fobjc-arc`, link `-dynamiclib -Wl,-force_load
    libmgplugin.a shim.o gui.o -framework Cocoa -framework QuartzCore -framework CoreGraphics`
    into `dist/<Name>.clap/Contents/MacOS/<Name>` + copy `Info.plist`. `--no-gui`/headless
    compiles shim with `-DMG_NO_GUI` and omits gui.m/frameworks.
  - Linux GUI (when `gui_helper`, `modal_gui_linux.c`, `hero.rgba` are staged): compile
    `shim.c -fPIC` (no `-DMG_NO_GUI`) and `modal_gui_linux.c -fPIC`, link
    `cc -shared -Wl,--whole-archive libmgplugin.a -Wl,--no-whole-archive shim.o
    modal_gui_linux.o -lm -ldl -lpthread -o dist/<Name>.clap`, copy `gui_helper` to
    `dist/<Name>-gui` and `hero.rgba` to `dist/<Name>.rgba`.
  - Linux headless fallback (`--no-gui` or helper unavailable): shim `-DMG_NO_GUI`, link
    `cc -shared -Wl,--whole-archive libmgplugin.a -Wl,--no-whole-archive shim.o -lm -ldl
    -lpthread -o dist/<Name>.clap`.
- **Linux Blood `pkg/ui` GUI**:
  - `modal_gui_linux/main.blood` is a Blood `pkg/ui` helper executable. It reads
    `MODAL_GUI_NPARAMS` (14 chimes/15 gong or vibraphone/16 music box/13 celesta, marimba or dulcimer/17 church organ or pipe organ/18 handbell) + `MODAL_GUI_TITLE` for same-count disambiguation (`Marimba`, `Vibraphone`, `Dulcimer`, `Pipe Organ`), `MODAL_GUI_DIR`, optional
    `MODAL_GUI_HERO` (1040×660 raw RGBA). A custom Runner loop uploads hero via
    `ui.WindowHost.image(handle,...)` from `Runner.window_handle`, draws a 3-column knob grid
    with custom `paint_knob` canvas and Cocoa-equivalent value formatters, artwork click +
    TEST button (strike key 38 D2 for gong, 60 C4 otherwise), polls `state.txt` every 50 ms.
    Layout ~matches Cocoa 1040×660: left hero + title/subtitle, right 448×592 dark squircle
    panel, gold accents, captions.
  - `tools/modal_gui_linux.c` finds sibling `<base>-gui` and `<base>.rgba` via `dladdr`,
    forks the helper with `BLOOD_UI_X11_PARENT=<parent XID>` when CLAP `set_parent` provides
    an X11 window (XEmbed child), or unset for floating/Wayland. Shim `clap.gui` advertises
    `CLAP_WINDOW_API_X11` (embedded/floating) and `CLAP_WINDOW_API_WAYLAND` floating only;
    Cocoa on Apple. Hide kills the helper and show respawns it; destroy stops the poller/helper
    and removes the temp dir; unexpected helper exit calls `closed`.
  - IPC uses `/tmp/modal-gui-*`: helper writes `event.txt` (`<seq> P <idx> <val>` or
    `<seq> T <key> <vel>`); shim poller pthread reads it → `set_param`/`test_note` + host
    callbacks and writes `state.txt` (`ack_seq\n<space-separated floats>`) for host
    automation/state loads; helper only applies state when `ack >= pending_seq`.
  - `pkg/ui` local patches: `pkg/ui/linux/x11_linux.c` parses `BLOOD_UI_X11_PARENT=<XID>` in
    `x11_create_window`, creates a child of that XID and sets `_XEMBED_INFO`;
    `pkg/ui/linux/shaders_wgsl.h` keeps C23 `#embed` for Clang 19+ and falls back to
    checked-in `shaders_wgsl_fallback.inc` (comma bytes + 0) for Clang < 19.
  - Linux GUI prerequisites: wgpu-native v29 headers/libs (`webgpu/webgpu.h`,
    `webgpu/wgpu.h`, `libwgpu_native.so`), Vulkan driver, Wayland/XCB/xkbcommon/FreeType/
    HarfBuzz/Fontconfig dev packages, and a `BLOOD_CC` wrapper (e.g. `~/.local/bin/wgpu-cc`:
    `clang -DUI_LINUX_HAS_WGPU=1 -I<prefix>/include -L<prefix>/lib
    -Wl,-rpath,<prefix>/lib "$@"`). `tools/modal-linux-gui.blood:prepare_linux_gui` builds
    `modal_gui_linux.main` into `<proj>/gui_helper`, copies `hero.rgba` from
    `assets/*_hero.rgba` and `modal_gui_linux.c`; auto-uses `~/.local/bin/wgpu-cc` when
    `BLOOD_CC` is unset; if build fails or `--no-gui`, generators fall back to headless.
  - Raw hero assets `assets/*_hero.rgba` are 1040×660 RGBA (2.7 MB each), derived from the
    hero JPEGs with Pillow.
  - Validation: `tests/modal_host.c` adapts to 12+ params (current 13 celesta, marimba or dulcimer/14 chimes/15 gong or vibraphone/16 music/17 organ or pipe organ/18 handbell; audio, stereo, hold, note-off
    damping, params, state MGP1, preset-load); `tools/validate_modal.sh` compiles it with
    `-lm -ldl` and runs `clap-validator`. `tools/validate_modal_gui.sh` compiles
    `tests/gui_host_linux.c` (`-lX11 -lm -ldl`) and under `xvfb-run` creates a parent X11
    window, checks `create/get_size/set_parent/show`, optionally xdotool-clicks Volume at
    (640,55), checks param IPC/host callbacks, hide/show/destroy. GUI plugins pass
    `clap-validator` 35/44 (0 failed, 9 optional skipped).
- **Cocoa GUI (`modal_gui.m`)**: `clap.gui` Cocoa extension (`CLAP_WINDOW_API_COCOA`; embedded
  via `set_parent(NSView*)`, floating NSWindow for CLAP Harness). Custom `MGView` draws 2x
  ray-traced hero JPEG embedded as `hero_image.h`, custom knobs, drag/double-click reset,
  TEST button, pulse; polls params every 50 ms. Compile `gui.m -fobjc-arc`; link Cocoa,
  QuartzCore, CoreGraphics. CLAP vtable callbacks are prefixed `mg_pgui_*` to avoid ObjC name
  collisions with backend `mg_gui_*`.
- **CLAP Harness GUI hosting** (`harness/host_engine.c` + `main.blood`): implements
  `clap_host_gui_t`; `g_gui_ext` fetched on open; `hx_gui_supported/shown/toggle` create
  floating Cocoa GUI (`create(api,true)`), show/hide, destroy on close/open. Harness UI has a
  **Plugin UI** button (Primary; disabled without GUI); `Msg.TogglePluginGui`; `Tick` syncs
  `gui_open` with `hx_gui_shown()`; host rescan updates harness knobs when GUI changes params.

### Modal Gong (`tools/modal-gong.blood`, `tools/modal_gui.m/.h`)

- **Fit**: `blood run [--release] tools.modal_gong.main -- TARGET.wav --strike SECONDS --modes N
  [--save-fit FILE]` (pure Blood: WAV decode, 131072-point radix-2 FFT, peak pick over 20–6 kHz
  in `[strike+0.04, strike+0.48]`, early/late decay estimate with tau clamp 0.15–3.5 s, normal
  equations + Cholesky least-squares of damped cos/sin for mono/L/R sharing one Gram matrix,
  shared complex-oscillator stereo gains from ref a/b, reconstruction SNR). Verified against
  the former numpy fit on `testdata/bell.wav`: identical frequencies (≤1e-15 rel) and SNR;
  coefficients agree to ~1e-8. Writes `ModalGong.source/{plugin.blood,shim.c,package.blood,
  Info.plist,build.sh,modal_fit.json}`. The shipped gong's original fitted mode table is
  checked in at `assets/modal_gong_fit.json` (64 modes, `sr=48000`, `strike_t=0.56`,
  `root_hz=73.416`, `snr_db=8.14`; JSON fields `freq/oct/tau/a/b/gimL/greL/gimR/greR`). Running
  `tools.modal_gong.main` with no TARGET (or `--fit-json FILE`) rebuilds from that table; templates live in `tools/templates/`. `tools/build_modal_plugins.sh [--no-gui] [OUT_DIR]` rebuilds all ten
  plugins. Short target window (~0.44 s) limits decay accuracy; an isolated hit and
  multi-window nonlinear fit improve fits.
- **DSP**: 64 modes × 32 voices, complex rotation `(re,im) *= (cw,sw)` with decay folded into
  `cw/sw` at note-on; per-note frequency stretch (`Inharmony`), brightness tilt, decay scale;
  stereo `gIm*im + gRe*re`; strike/air noise layers (one-pole low-passed ~2.2 kHz at 48 kHz);
  SVF LP tone + tanh drive + Width. State `@repr(C) @derive(Copy)` arrays `re/im/cw/sw:
  [f32; 2048]`; C state bytes 131072. 15 params: Volume, Tune, Inharmony, Brightness, Decay,
  Attack, Release, Tone, Resonance, Drive, Strike, Strike Decay, Air, Air Decay, Width.
  Root D2 (73.416 Hz). Defaults Strike=0, Air=0; default Tone .80 (~6.9 kHz LP). CPU
  ~44 ms per 10 s offline at 1 voice.
- **Beat decoupling across pitch**: generator computes `MODE_ANCHOR_OCT` / `MODE_SPREAD_OCT`
  by grouping modes within `ANCHOR_RADIUS=1.15` around the strongest mode (anchor). Anchors
  transpose 1:1 (partial ratios preserved); satellite modes scale their log-ratio spread from
  anchor by `pitch^(BEAT_EXP-1)` (`BEAT_EXP=0.25`), so beat/shimmer rates in Hz grow as
  `pitch^0.25` instead of 1:1. At/below key D2 (38) spread_scale=1 -> exact old `MODE_OCT`
  path (bit-identical D2). CLI `--beat-exp` / `--anchor-radius` override for experiments.
  Verified D2 output bit-exact vs original installed plugin; D3–D6 envelope mod peaks
  5.5/6.8/8.2/9.8 Hz vs old 9.2/18.5/36.8/26.2 Hz.
- **GUI**: 15 knobs in 3×5 grid, TEST · STRIKE D2 (key 38), clicking gong strikes; hero
  `tools/make_gong_hero.py` → `assets/modal_gong_hero.png/.jpg`; Linux helper uses same
  medallion/hero and parameter formatters.

### Orchestral Chimes (`tools/modal-chimes.blood`, `tools/chimes_gui.m`)

- **Modes** (20 = 10 bending pairs): free-free beam roots β ∈ {4.7300, 7.8532, 10.9956,
  14.1372, 17.2788, 20.4204, 23.5619, 26.7035, 29.8451, 32.9867}; ratios `(β/β1)²` ≈ 1,
  2.756, 5.404, 8.933, 13.344, 18.64, 24.81, 31.87, 39.84, 48.71; base amps [1,.45,.28,.19,
  .13,.085,.055,.036,.024,.016]; taus [3.2,2.2,1.4,.85,.52,.32,.20,.13,.085,.060] s; pair
  main amp×0.72, partner amp×0.26 (partner level `Shimmer=0.20+0.65p`; detune
  `±(0.0011+0.00025n)/2 × (0.15+1.7p)`; partner tau×0.86; small partner phases). Fundamental
  centered; upper pairs spread in stereo.
- **Low-note pitch reinforcement**: below middle C (`LOW_REF_HZ=261.6256`, MIDI 60 = 261.6 Hz;
  Bitwig calls this C3, so Bitwig F2 = key 53 = 174.6 Hz) only the fundamental pair
  (`MODE_OCT<0.2`) is lifted by `boost = clamp(1 + LOW_BOOST*low_t, 1, LOW_BOOST_MAX)` with
  `low_t = clamp(log2(LOW_REF_HZ/f0)*0.5)` (LOW_BOOST=5.0, LOW_BOOST_MAX=3.0), and all mode
  gains are scaled by `sqrt(sum_e / (sum_e + (boost²-1)*sum_fe))` so total modal energy /
  loudness stays matched. Upper inharmonic partials are **never rolled off** (the original
  chime timbre is preserved; at F2 they stay at their original relative ratios, just scaled
  together with the note). F3+ (349 Hz and up) is bit-identical (`low_t = 0`). This counters
  equal-loudness/small-speaker attenuation of the 174.6 Hz fundamental that previously made
  F2 sound dominated by its 2.756×/5.404× partials.
- **DSP**: 32 voices × 20 complex modes (640 total; state 131072 bytes); per-note
  `f = midi_hz(key)·tune·ratio^stretch·(1+detune)`, `ratio^stretch = fast_exp2(MODE_OCT·stretch)`;
  `tau_pitch = exp2(log2(261.6256/f0)·0.45)` clamp 0.45–1.8; high modes (oct>2) decay ×
  Clang (0.35–2.8); low-pass SVF (k=1) + tanh drive; equal-power per-mode `gl/gr`; noise
  burst 16 ms one-pole α 0.15–0.85 (`Mallet Tone`); velocity gain exponent 1.3, high-mode
  brightness exponent 1.7. 14 params: Volume, Tune, Brightness, Decay, Release, Attack,
  Strike, Mallet Tone, Shimmer, Stretch, Tone, Drive, Width, Clang. `MODAL_GAIN=0.30` (single
  C4 peak ~0.56; 7-note arpeggio ~0.8); defaults in `PARAM_DEFAULTS`.
- **GUI**: 14 knobs in 3×5 grid (last cell shows a small 3-tube "FREESTANDING CHIMES"
  emblem); TEST · STRIKE C4 (key 60); clicking a tube maps logical x 121..466 to chromatic
  C4–F5; pulse ripples at screen point (283,182). Cocoa GUI `gui.m` embeds
  `assets/chimes_hero.jpg` (2x 2080×1320) in `hero_image.h`.
- **Hero** (`tools/make_chimes_hero.py`): numpy ray tracer with bounding-sphere ROI (~2 s):
  18 brass tubes (radius .0235, top .925, length `0.80·sqrt(261.6/f)`), dark wooden frame with
  brass strips/finials/casters, reflective floor streaks, studio panels in env_map; tiny
  wooden judge's gavel (barrel head len .086, r .027, brass center band) striking top rim of
  tube 8 (contact y .920), short handle len .18, r .0105, direction dvec=(.68,−.58,.45),
  hdir=(-dvec.z,0,dvec.x); contact screen ~(283,182).

### Handbell Choir (`tools/modal-handbell.blood`, `tools/handbell_gui.m`)

- **Bell model**: four per-register modal tables fitted from recorded C3/C4/C5/B5 handbells
  in `assets/handbell_fit.json` (keys 48/60/72/83). Each anchor occupies `N_MODES=112` slots
  (4×112=448 table entries) and contains slowly decaying partials, split beating components,
  and fast-decaying strike-transient modes; actual mode counts are C3 111, C4 112, C5 104,
  B5 112 (`ANCHOR_COUNTS`; loops use per-voice `n_modes`, so padding slots cost no CPU). A note
  picks the nearest anchor (`key<54` C3, `<66` C4, `<78` C5, else B5) and transposes it to
  `f0 = midi_hz(key)*tune`; mode frequency `f = f0*ratio`. Long-mode fit: true onset at the
  strike (not MP3 pre-echo), local ESPRIT per spectral cluster, global complex least squares
  on L/R analytic signals (skip 30 ms). Early residual was then fitted with oversampled ESPRIT
  short modes (low/mid + HF, tau ~0.3–150 ms) and coefficients solved jointly over 0–90 ms.
  Export per mode: amplitude `sqrt((|cl|²+|cr|²)/2)` (cosine amplitude), equal-power pan,
  base phase from left channel precompensated by `-f/sr` for the template's one-sample
  oscillator advance, right-channel phase delta `rphase` stored via `TABLE_RCOS/RSIN` and
  applied as `gr*im + gr_re*re` (`gr_re` state array). `tau` clamp lowered to 0.00015 s for
  transient modes. `AMP_SCALE=4.48`, `MODAL_GAIN=0.30`; no low-note boost (fitted C3/C4/C5/B5
  tables are already in tune to <1c). Default `Shimmer=.5` => `partner_weight=1.0`.
- **Strike click**: per-anchor band-limited noise burst (SVF bandpass driven by white noise,
  fast envelope tau 4 ms + slow tau 40 ms) added on top of the fitted transient modes.
  Asset anchor fields `noise_fc/noise_q/noise_slow/noise_gain` are emitted as
  `ANCHOR_NOISE_*` arrays: C3 fc 4085.7 Hz Q 6 slow 1.0 internal gain .0612; C4 fc 5443 Q .18
  slow .85 gain .492; C5 fc 5443 Q .18 slow 1.0 gain .358; B5 fc 3164 Q 4.5 slow 1.0 gain
  .089. `noise_gain` is the template multiplier (already `g/.225`, where `g` is the measured
  final output gain for unit click, because `MODAL_GAIN*Volume` = .30*.75 = .225 at defaults).
  `Strike` default .5 maps `clamp01(Strike)*2` to the fitted level; `Mallet Tone` scales the
  click center frequency by `.4+1.2*p` (default 1.0). Per-voice state stores SVF coeffs
  `click_a1/a2/a3`, `click_ic1/2`, `click_gain`, `click_slow` (no old `prev_noise*` fields).
- **Defaults (dry/neutral for recording fidelity)**: Volume .5, Tune .5, Bright .5, Decay .5,
  Release .72, Attack 0 (0.3 ms ramp), Strike .5, Mallet Tone .5, Shimmer .5, Tone 1.0
  (filter bypass), Drive 0 (linear bypass), Width .5, Swing Rate .5, Swing Depth 0, Tone
  Sweep .35, Doppler .25, Phase .25, Room 0. Swing/room remain live performance controls.
- **Measured match vs the four recordings (defaults, velocity 1)**: mono waveform correlation
  .990/.993/.989/.985 (C3/C4/C5/B5), L/R waveforms .973–.990, spectral cosine (0.05–1.2 s)
  .991/.996/.994/.997, RMS ratio 1.000/1.000/.994/1.002, peak ratio .92/.99/1.15/.98,
  attack-window RMS ratios ~0.9–1.1 and band envelopes within a few dB through 80 ms; first
  0.1–3.5 s envelope ratios ~1.02, tail beyond 3.5 s tiny (C5/B5 model slightly longer).
  Stereo L/R correlation new .979/.966/.992/.965 vs recording .972/.944/.973/.941.
  CPU ~1.2% one core per voice (~19% for 32 voices), new ~1.75× old 60-mode CPU.
- **Gyratory swing DSP** (active when `Swing Depth > 0`): per-voice `swing_ph` starts 0;
  Swing Rate `map_log(.15..2.5 Hz)`; projection `proj=.5+.5*cos`;
  `dir_gain=1-swing_depth*(1-proj)`; per-mode gain `1 - (1-proj)*hi_mod*TABLE_BEAM[ti]`,
  `hi_mod=swing_depth*(.25+1.1*ToneSweep)`; stereo swirl
  `pan_sw=swing_depth*.32*sin*min(width,1)` (L*(1+pan), R*(1-pan)); Doppler
  `dop=1+dop_amt*sin`, `dop_amt=Doppler*swing_depth*.012`, recomputing mode rotation `cw/sw`
  every 16 samples (`w*dop`); phase modulation adds
  `pm=pm_amt*TABLE_BEAM[ti]*cos(swing_ph+TABLE_PMOFF[ti])*swing_inc`
  (`pm_amt=Phase*swing_depth*.35` cycles). Room: stereo cross-feedback 4096-sample delay
  lines (base 23 ms/31 ms clamped, modulated ±1.1 ms*swing_depth, one-pole damping .32,
  `room_mix=Room*.70`, `fb=.36+.16*Room`) after SVF tone and before drive.
- **Params (18)**: Volume, Tune, Brightness, Decay, Release, Attack, Strike, Mallet Tone,
  Shimmer, Tone, Drive, Width, Swing Rate, Swing Depth, Tone Sweep, Doppler, Phase, Room.
  State bytes **196608** (112 modes × 32 voices × 9 f32 arrays + room delay lines + click
  states); fits comfortably with per-voice dynamic mode loops. `tools/validate_modal.sh`
  (modal_host + clap-validator 35/44 when installed) passes; 32-voice CPU/realtime fine.
- **UI** (`tools/handbell_gui.m`): 3×6 compact grid (18 knobs, radius 23, row spacing 72, top
  92); formatters incl. Doppler ±cents (depends on Swing Depth), Phase ±degrees, Swing Rate
  Hz, Room %. Title "HANDBELL CHOIR" / "GYRATORY SWING SYNTHESIZER"; TEST · STRIKE C4 + click
  bell; pulse = two tilted golden swirl rings around bell. Linux Blood UI helper uses
  equivalent layout/formatters.
- **Hero raytracer** (`tools/make_handbell_hero.py`): vectorized SDF raymarch; bell profile
  R(y) analytic (flared lip, waist, shoulder, crown); hollow mouth (rays skip outer shell,
  rim annulus `WALL=.044`, separate inner-shell march step .03 local to
  `R_i(y)=(R_o(y)-WALL)*top_cap`, top cap closes cavity at y≈.972, depth AO); clapper =
  small sharp-edged matte-black rubber disk (`M_RUBBER`, rounded-cylinder SDF r=.105,
  half-height .030, rounding .0015, center local y=.155, plane perpendicular to handle/local
  Y, base albedo .0035, rough .78–.86) on thin stem; large turned handle = bronze crown boss,
  neck, bead rings, top ferrule, cap ring, pommel + leather-wrapped barrel grip
  (capsule+ellipsoid, radius ~.096–.132 local, y≈1.11–1.68) with spiral seam/grain and dark
  leather albedo. Foreground `toned` is stored linear (not gamma-encoded) before global
  tone-map+gamma. Golden PIL swirl arcs, warm front env panel; 2x render ~5 s.
- **Validation**: `tools/validate_modal.sh` + `clap-validator` (35/44, 0 failed).

### Music Box (`tools/modal-musicbox.blood`, `tools/musicbox_gui.m`)

- **Bell model / fitted tables**: seven per-register modal tables from `assets/musicbox_fit.json`
  (anchors at standard MIDI keys 48/60/72/84/95/96/108 = scientific C3–C8, corresponding to
  the supplied Bitwig/DAW-labeled MusicBoxC2/C3/C4/C5/B5/C6/C7 recordings). Each anchor has
  up to `N_MODES=112` slots; counts are [112, 94, 112, 89, 112, 91, 112] (`ANCHOR_COUNTS`,
  `N_TABLE=784`, shared state bytes 196608). Fitting used true event-A audible onset
  (`/tmp/mb-attack/summary.json` `eventA_audible_sample`) and event-B sample as a delayed
  onset `delay=(B-A0)/48000`; a closed-form delayed-basis complex LS (`delayed_basis_solve`)
  fits group-A modes (delay 0) and group-B modes (delay 0 or the anchor's event-B delay D) with ridge 1e-6,
  then iteratively extracts residual modes and caps at 112 by amplitude*sqrt(tau). Classifier:
  pre-B/post-B band energy ratio <0.15 => B; 4× cluster with ratio<0.60 splits at tau 0.20 s
  (A slow / B fast); else A. Early pre-B slow-rise fundamentals (C2/C3) are matched by multiple
  close components with a small ridge, not explicit attack envelopes.
- **Template additions (`modal_musicbox_plugin.blood.in`)**: per-mode `TABLE_DELAY` and
  `TABLE_RISE`; oscillators are held frozen (`if t_now <= delay + dt*0.5 { continue }`) until
  their delayed onset so they do not decay during the silent pre-B gap, then start with phase
  precompensated only by `-f/sr` (no delay phase shift). `TABLE_DELAY` boundary tolerance
  `+dt*0.5` prevents one-sample activation jitter (critical for 8.4 kHz B modes). No broadband
  click: asset `noise_gain=0`; the template still carries the optional SVF click code with
  zero gain. 16 params: Volume, Tune, Brightness, Decay, Release, Attack, Pluck, Pluck Tone,
  Shimmer, Stretch, Tone, Drive, Width, Sway Rate, Sway Depth, Room. `Pluck` scales event-B
  modes (`0.5+p`), `Pluck Tone` tilts their high-frequency gain (±6 dB/oct slope around 0.5),
  `Shimmer` scales partner (satellite-line) modes (`0.25+1.5p`, default 1.0 at .5),
  `Stretch` scales partial ratios vs fundamental (`0.85+0.30p`), Sway Depth drives the
  handbell-derived projection/stereo swirl with fixed tone-sweep/Doppler/phase constants,
  Tone=1 bypass, Drive=0 bypass, Room=0 dry. Defaults: Volume .5, Tune .5, Bright .5, Decay
  .5, Release .72, Attack 0, Pluck .5, Pluck Tone .5, Shimmer .5, Stretch .5, Tone 1, Drive
  0, Width .5, Sway Rate .5, Sway Depth 0, Room 0.
- **Measured match (defaults, velocity 1)**: waveform correlation C2 .9950, C3 .9943, C4
  .9971, C5 .9948, B5 .9948, C6 .9915, C7 .9939; L/R .986–.996; spectral cosine .9952–.9982;
  RMS ratio .998–1.005; peak ratio .79–.96 (B5 peak is the first event-B sample; rise ramp
  softens it); attack-window RMS within ~1–13% through 0.2 s; stereo L/R correlation .940–.983
  vs recording .931–.977. CPU ~1.8% one core for one voice (5 s render including startup), 6.1% for 8 voices, 23.7% for 32 voices; a post-`delay_end` fast mode loop avoids per-mode delay/rise gates after the first ~70 ms. `delay_end` is stored per voice and set to max(delay+rise)+1 ms in `note_on`.
- **Asset format additions**: per mode `delay` (seconds) and `rise`; anchors carry
  `noise_fc/q/slow/gain` (gain0). Exporter subtracts one-sample phase prep only (no delay
  term because template freezes oscillator); partner flag marks all weaker modes within 4.5%
  frequency clusters. `AMP_SCALE=4.48`, `MODAL_GAIN=.30`.
- **GUI** (`tools/musicbox_gui.m`): 1040×660 hero window with ray-traced walnut music box,
  brass comb/tines, pinned cylinder, gear, winding key (`tools/make_musicbox_hero.py` →
  `assets/musicbox_hero.png/.jpg` 2080×1320, `.rgba` 1040×660). 16 knobs in compact 3×6 grid
  (radius 23, top 92, row spacing 72), Room centered on last row; title "MUSIC BOX" /
  "COMB & TINE SYNTHESIZER"; TEST · PLUCK C4 (key60) + clicking artwork; ripple rings.
  Linux helper `modal_gui_linux/main.blood` dispatches `MODAL_GUI_NPARAMS==16` to kind
  `musicbox` with title/subtitle/16 param defaults/formatters and `PLUCK C4` test hint (unique
  count avoids the shared np==14/15/18 branches).
- **Validation**: `blood check`, `tools/validate_modal.sh` modal_host ALL CHECKS (16 params,
  key38 polyphony/release/stereo/state/preset). `clap-validator` optional (not installed on
  PATH in this session; skipped by script).

### Celesta (`tools/modal-celesta.blood`, `tools/celesta_gui.m`)

- **Fitted tables**: seven per-register modal tables from `assets/celesta_fit.json` (anchors at
  standard MIDI keys 48/60/72/84/95/96/108 = scientific C3–C8; supplied Bitwig/DAW-labeled
  CelestaC2/C3/C4/C5/B5/C6/C7 record at these keys). Counts [112,112,112,112,112,112,50];
  `N_MODES=112`, `N_TABLE=784`, state bytes 196608. True-onset samples in `/tmp/celesta-fit/events.json`
  (C2 56017, C3 78013, C4 58058, C5 64709, B5 62874, C6 50611, C7 56243; MP3 pre-echo excluded).
  Single-stage onset (no event-B delay): fit is a closed-form fixed-onset complex LS (delayed
  solver with all delays 0, ridge 1e-6) on candidate clusters from early/late windows plus
  iterative residual-mode extraction, capped 112 by amp*sqrt(tau). Results: waveform corr
  .9925–.9973 (mid, .9907–.9983 at 50 ms), spectral cosine .9956–.9994, RMS .1.000–1.007.
- **Low-note pitch glide**: C2 +124 cents (tau 16 ms) and C3 +110 cents (tau 5.5 ms) applied by
  template to modes with `TABLE_RATIO < 2.0` only; per-anchor `ANCHOR_GLIDE_CENTS/TAU` arrays,
  per-voice `glide_a/glide_tau` state. Oscillator rotation (already recomputed every 16 samples
  in the Doppler loop) multiplies `ph01` by `1 + glide_a*exp(-t/glide_tau)` for low modes;
  asset phases are pre-shifted by `-freq*a*tau` cycles so late-tail phase stays locked. C4–C7
  glide arrays are 0. C4/C5/C6/C7 recordings are intentionally kept at their measured tuning
  offsets (+0.5/+9.6/+6.0/+5.8 c relative to A440); anchors reproduce recordings as-is.
- **Hammer / contact click**: recordings are tonal with a short band-limited HF contact click
  and no low thump. Template click SVF uses fast tau 1.5 ms + slow tau 25 ms; per-anchor
  `noise_fc/Q/SLOW/GAIN` from fitting residual after the glided modal model: C2 fc1771 Q5 slow1
  gain .061; C3 fc1771 Q5 slow1 gain .106; C4 fc3442 Q5 slow.5 gain .092; C5 fc2915 Q1.7 slow1
  gain .065; B5 fc1771 Q5 slow1 gain .047; C6 fc3442 Q5 slow1 gain .031; C7 fc5665 Q2.5 slow.5
  gain .112 (internal g/.225). `HAMMER` parameter scales click + fast modes (`tau<0.06s` gain
  `0.5+p` and click level `2p`); `HAMMER_TONE` scales click center freq `0.4+1.2p` and tilts fast
  mode gains ±6 dB/oct. Hammer/Tone defaults .5 -> unity.
- **Params (13)**: Volume, Tune, Brightness, Decay, Release, Attack, Hammer, Hammer Tone,
  Shimmer, Stretch, Tone, Width, Room. Tone=1 bypass, Room=0 dry, no Drive/Sway; Shimmer
  partner_weight .25+1.5p (default 1); Stretch .85+.30p; Width map_lin(0,2), Room standard
  cross-feedback 23/31 ms delay mix. Defaults: Volume .5, Tune .5, Bright .5, Decay .5,
  Release .72, Attack 0, Hammer .5, Hammer Tone .5, Shimmer .5, Stretch .5, Tone 1, Width .5,
  Room 0. `AMP_SCALE=4.48`, `MODAL_GAIN=.30`; partner flags mark non-strongest modes in 4.5%
  frequency clusters. `tests/modal_host.c` minimum param check relaxed from 14 to 12 so
  13-param Celesta passes.
- **Measured match**: stereo L/R correlation .833–.954 vs recording .819–.941; peak ratio
  .975–1.034; attack 0–200 ms RMS within a few dB; no delayed event; CPU same architecture as
  Music Box (~112 active modes max, post-delay fast loop).
- **GUI** (`tools/celesta_gui.m`): 1040×660 hero window with ray-traced ebony celesta, propped
  lid, steel plates over mahogany resonators, burgundy damper felt, cream felt hammers, and
  ivory/ebony keys (`tools/make_celesta_hero.py` -> `assets/celesta_hero.png/.jpg` 2080×1320,
  `.rgba` 1040×660). 13 knobs in 3-column grid (top108, row82, index12 centered on row4),
  title "CELESTA" / "METAL BAR & FELT HAMMER SYNTHESIZER"; TEST · STRIKE C4 (key60) + clicking
  artwork; golden ripple pulse. Linux helper `modal_gui_linux/main.blood` dispatches
  `MODAL_GUI_NPARAMS==13` to kind `celesta` with matching defaults/formatters/hint.

### Marimba (`tools/modal-marimba.blood`, `tools/marimba_gui.m`)

- **Decaying bar/resonator model**: `assets/marimba_fit.json` holds seven anchors at
  scientific MIDI keys 36/48/60/72/83/84/96 (C2..C7; recordings `MarimbaC2..C7`), up to 112
  modes each (counts [112,112,112,90,112,112,112]; `N_MODES=112`, `N_TABLE=784`,
  `STATE_BYTES=196608`, `MODAL_GAIN=.30`, `AMP_SCALE=4.48`). Reuses the 13-param Celesta
  template DSP with no DSP changes: delay=0, rise=0.0001, glide_cents=0/glide_tau=0.01,
  per-mode tau/phase/pan/rphase/partner, per-anchor SVF click.
- **Analysis**: dry recordings (digital silence before onset, no reverb tail), active decay
  to −60 dB in 1.8–2.5 s (T60fit 1.41–1.92 s), tuned within ±4c of A440, no low-note pitch
  glide, mallet attack 8–30 ms. Partials: dominant 1× fundamental with dense split/beating
  clusters (e.g. C7 ~2088/2101/2115 Hz), strong tuned 4× second bar mode (C2/C3 largest),
  9.5× third bar mode in C2–C4, weak 3×/5× resonator odd harmonics, negligible 2×. Stereo
  L/R corr 0.83–0.93 (C2 .888, C3 .888, C4 .934, C5 .852, B5 .923, C6 .906, C7 .827).
- **Fit method**: Celesta-style ESPRIT band fits (early 0.002–0.22 s + late 0.05–1.0 s) +
  iterative residual extraction + global complex L/R least squares (`delayed_fit.py`,
  ridge 1e-6, delays 0). C2–C5 3 iters prune .003; B5/C6/C7 5 iters prune .0015 then final
  complex LS on first 1.5 s with tau capped at 0.4 s (removed late-tail over-oscillation).
  Fit quality `corrM02 .9976–.9996`, `corrM05 .9978–.9996`, L/R .9956–.9992, spec cosine
  .9992–.9998 (emulator), RMS 1.005–1.008, stereo match within ~.01.
- **Mallet click**: residual broadband small (−30..−38 dB first 0.15 s, decays ~10–20 ms);
  per-anchor click fields C2 fc2000 Q5 slow1 gain.0075; C3 2000/5/1/.0171; C4 3984/5/.4/.0214;
  C5 3024/5/.4/.0275; B5 3471/2.5/.6/.0406; C6 3984/3.5/1/.0169; C7 5248/.6/1/.0305.
- **Params (13)**: Volume, Tune, Brightness, Decay, Release, Attack, Mallet, Mallet Tone,
  Shimmer, Stretch, Tone, Width, Room (indices/ranges same as Celesta; Hammer renamed
  Mallet). Defaults [0.50,0.50,0.50,0.50,0.72,0.00,0.50,0.50,0.50,0.50,1.00,0.50,0.00] —
  dry/neutral (Room 0, Tone 1 bypass, Attack 0, Mallet .5 = unity, Shimmer .5 = 1.0,
  Stretch .5 = 1.0). Mallet scales fast modes tau<.06 s by .5+p and strike level 2p;
  Mallet Tone scales click fc .4+1.2p and tilts fast modes ±6 dB/oct; Shimmer scales
  partner/satellite modes .25+1.5p; Stretch scales ratios .85+.30p. Standard Celesta
  cross-feedback room is available when dialed up.
- **Measured match (built plugin, defaults)**: corrM02 .9976–.9996, corrM05 .9978–.9996,
  L/R .9956–.9992, spec cosine .9923–.9993, RMS ratio 1.005–1.007, peak .959–1.038,
  stereo corr .893–.960 vs recording .891–.958, attack/decay windows within a few %;
  C7 tail >1 s ~−55 dB (residual ~0.2e-3). Fast canceling modes (C5/C6 max raw amp ~.52)
  encode attack/beating and respond to Mallet/Shimmer by design; low-level ratio<.7 modes
  cancel at defaults; C7 9.5× ~19.9 kHz omitted by 0.45·sr cutoff. Full report
  `/tmp/marimba-fit/REPORT.md`.
- **GUI** (`tools/marimba_gui.m`): 1040×660 hero window with ray-traced concert marimba —
  two staggered rows of graduated rosewood bars with brass node pins, 25 golden J-curved
  resonator tubes, walnut frame with brass brackets/plaque/casters, crossed crimson/ivory
  yarn mallets on a warm stage (`tools/make_marimba_hero.py` -> `assets/marimba_hero.png/.jpg`
  2080×1320, `.rgba` 1040×660; right scrim darkens from x≈495..605). 13 knobs 3-column grid
  (top108, row82, index12 centered on row4), title "MARIMBA"/"ROSEWOOD BAR & RESONATOR
  SYNTHESIZER"; TEST · STRIKE C4 (key60) + artwork click zone x30..560 y140..585; pulse
  center (300,235). Linux helper dispatches `MODAL_GUI_TITLE=Marimba` -> kind `marimba`
  with matching 13 defaults/formatters/hint.

### Vibraphone (`tools/modal-vibraphone.blood`, `tools/vibraphone_gui.m`)

- **Motor-demodulated modal model**: `assets/vibraphone_fit.json` holds seven anchors at
  scientific MIDI keys 36/48/60/72/83/84/96 (C2..C7), 112 modes each (784 total), same
  mode schema as Marimba plus **anchor-level `motor_rate` (4.19 Hz), `motor_depth` (m),
  `motor_phase` (cycles, cosine convention)**. Recordings are dry with long decay (T60
  4.5–4.8 s C2–C4, 3.3 C5, 2.5–2.6 B5/C6, 1.9 C7), tuning ±2.5c A440, no glide, 1–2 ms
  sharp mallet attack; partials 1×, 4×, strong 10.2–10.35× (C2 675 Hz −3 dB, C3 1353 Hz
  −10 dB), weak 2×/3×, inharmonic 6.5–7.7×/17×/22.5×/32.5× fast partials; C6 MP3
  pre-echo plateau excluded by pinned onset. Stereo corr falls from .86/.84 (C2/C3) to
  .28 (C6) and −.12 (C7) from per-mode inter-channel phase.
- **Motor analysis**: global sinusoidal AM at ~4.19 Hz (per-note 4.13–4.22 Hz), depth
  m=.12–.27 (1.1–2.3 dB) constant through decay, in-phase across partials and L/R
  (sidebands at f±4.19 Hz, negligible FM/2nd harmonic); free-running phase differs per
  note (stored per anchor). Fit: raw modal fit → strip ±4.19 Hz sideband modes → global AM
  carrier fit on L/A,R/A → residual modes (ridge 1e-4, delay 0/rise .0001/glide 0).
  Per-anchor click SVF: C2 fc2000 Q5 slow.25 gain.050; C3 3984/5/1/.0123; C4 3984/5/1/.024;
  C5 3984/5/.25/.080; B5 3984/3.5/.25/.0806; C6 4573/3.5/.25/.1025; C7 2635/3.5/.25/.056.
- **Template motor implementation (`modal_vibraphone_plugin.blood.in`)**:
  `P_MOTOR_RATE=13` (map_log 1.5–11.70 Hz, default .5 = 4.19 Hz), `P_MOTOR_DEPTH=14`
  (clamp*2, default .5 = 1× per-anchor depth; 0 off, 1 = 2×). Emit
  `ANCHOR_MOTOR_RATE/DEPTH/PHASE[7]`; `GongState.motor_ph:[f32;N_VOICES]`; note_on sets
  `motor_ph[v] = ANCHOR_MOTOR_PHASE[anchor]`; step advances `mph=wrap01(motor_ph+motor_inc)`
  and multiplies voice output `(vl+noise_part)` by
  `1 + ANCHOR_MOTOR_DEPTH[table]*motor_scale*fast_sin01(mph+0.25)` before tone/room.
  `STATE_BYTES=196608` still fits; `AMP_SCALE=4.48`, `MODAL_GAIN=.30`.
- **Params (15)**: Volume, Tune, Brightness, Decay, Release, Attack, Mallet, Mallet Tone,
  Shimmer, Stretch, Tone, Width, Room, Motor Rate, Motor Depth. Defaults
  [.50,.50,.50,.50,.72,0,.50,.50,.50,.50,1.0,.50,0,.50,.50] (motor ON by default).
- **Measured match (built plugin, defaults)**: corrM02 .9842–.9968, corrM05 .9894–.9978,
  spec cosine .983–.999, RMS ratio .991–1.004, stereo within ~.02 (C6 .283 vs .272, C7
  .182 vs .177), attack/decay windows close; peak ratio .71–1.02 (C2/C3/B5 low due sharp
  1–2 ms attack + dense fast partials in 112 modes); emulated motor depth within ~.5 dB
  (slightly weaker C5/B5). Full report `/tmp/vibraphone-fit/REPORT.md`.
- **GUI** (`tools/vibraphone_gui.m`): 1040×660 hero window with ray-traced concert
  vibraphone — two staggered rows of polished silver bars with steel node pins, gold
  J-curved resonator tubes, rows of rotating 3-blade motor fan discs/brass hubs on steel
  spindles driven by gears/shaft/belt from a gunmetal motor housing with brass nameplate,
  ebony frame with brass brackets/casters, crossed blue/yellow yarn mallets, warm stage
  (`tools/make_vibraphone_hero.py` -> `assets/vibraphone_hero.png/.jpg` 2080×1320,
  `.rgba` 1040×660; right scrim dark from x≈500..625). 15 knobs 3-column grid (top108,
  row82; 5 rows), title "VIBRAPHONE"/"ALUMINUM BAR & MOTOR TREMOLO SYNTHESIZER";
  TEST · STRIKE C4 (key60) + artwork click x25..562 y135..600; pulse center (295,265).
  Linux helper dispatches `MODAL_GUI_TITLE=Vibraphone` -> kind `vibraphone` with matching
  15 defaults/formatters (motor rate display map_log 1.5–11.7 Hz, depth p*200%).

### Dulcimer (`tools/modal-dulcimer.blood`, `tools/dulcimer_gui.m`)

- **Hammered-dulcimer modal model**: `assets/dulcimer_fit.json` holds seven anchors at
  scientific MIDI keys 36/48/60/72/83/84/96 (C2..C7), 112 modes each, same schema as
  Marimba/Celesta (no motor). Analysis: A≈440, no glide; T60 3.0–3.8 s, median mode tau
  0.18–0.3 s; low notes have weak fundamentals (C2/C3 h1 ≈−25 dB, C4 ≈−19 dB) with strong
  2x/4x harmonics, B5/C6 fundamental strongest, C7 strong 2x; strong inharmonic body/string
  partials (~6.22x/7.74x in B5/C6). Each harmonic is 5–20 closely spaced components
  (0.5–2 Hz split) from multiple strings — no global tremolo (per-harmonic mod frequencies
  differ); partner modes + Shimmer capture beating. Stereo L/R corr .73–.88; MP3 pre-echo
  10–23 ms excluded.
- **Fit method**: ESPRIT unstable on dense clusters; used OMP analytic dictionary (FFT peaks
  ± offsets, 18 log taus 0.012–2.5 s, K0=160) + coordinate refinement of (freq,tau) +
  backward pruning to 112 + fine refinement, then global complex stereo LS (ridge 1e-6,
  delay=0). Export Marimba conventions: AMP_SCALE=4.48, MODAL_GAIN=.30, phase −freq/sr,
  partner flags 4.5% clusters, delay=0, rise=.0001, glide=0. Per-anchor click SVF:
  C2 .0323@1674Hz Q5; C3 .0311@3600 Q5; C4 .0637@4017 Q2.5; C5 .1218@4017 Q1.2;
  B5 .0214@3600 Q5; C6 .0244@4017 Q5; C7 .1851@3600 Q0.5 (all slow 1.0). Lower C7
  noise_gain ~.10–.12 if waveform fidelity preferred over hammer click.
- **Params (13)**: Volume, Tune, Brightness, Decay, Release, Attack, Mallet, Mallet Tone,
  Shimmer, Stretch, Tone, Width, Room; defaults
  [.50,.50,.50,.50,.72,0,.50,.50,.50,.50,1.0,.50,0] (dry/neutral; Shimmer .5 optimum;
  Brightness=1 gives huge HF boost due many high partials). STATE_BYTES=196608.
- **Measured match (built plugin, defaults)**: corrM02 .960–.989, L/R .943–.983, spectral
  cosine .945–.987 (Hann 0.05–1 s; emulator .975–.992), RMS .971–.997, peak .896–1.058,
  stereo new/ref .84–.92/.79–.89, attack/decay windows within a few % through .5 s; tails
  >2.4 s slightly long in quiet low notes (≤.3e-3 RMS absolute). C3/C4 lowest (dense high
  partials vs 112-mode cap). Report `/tmp/dulcimer-fit/REPORT.md`.
- **Pitch monotonicity fix**: C2/C3/C4 raw anchors had fundamentals −19..−27 dB below 2x/4x
  harmonics, so F#4→G4 (keys 66→67) switched from 2x-locked C4 anchor to fundamental-led C5
  anchor (739.99→392.00 Hz, −11 st octave drop). `load_fit_tables` now normalizes each
  anchor's decay-window fundamental rank energy (`0.90<ratio<1.15`) to equal the strongest
  upper-harmonic cluster (`FUND_DOMINANCE=1.0`, `mode_window_energy` over 0.05–1.05 s) with
  one common scale preserving total modal energy; boosts C2 x35.8, C3 x33.8, C4 x17.8,
  C5 x1.33, B5 x1.51, C6/C7 ~1.0. `blood run note_monotonic.main -- Dulcimer` PASS 84/84
  (keys 24..108); spectral cosine vs recordings C2 .987→.851, C3 .967→.817, C4 .945→.785,
  C5–C7 nearly unchanged; loudness held within ±0.7 dB.
- **GUI** (`tools/dulcimer_gui.m`): 1040×660 hero with ray-traced hammered dulcimer —
  figured amber-koa trapezoid soundboard, rosewood bindings/purfling/marquetry, three carved
  rosette soundholes, two staggered trapezoid bridges with boxwood saddles, 23 courses of
  bronze-wound/steel strings over brass tuning pins/steel hitch pins, crossed bent-shaft
  maple hammers with teal/ivory yarn heads, walnut stand with brass sabots, engraved
  DULCIMER plaque (`tools/make_dulcimer_hero.py` -> `assets/dulcimer_hero.png/.jpg`
  2080×1320, `.rgba` 1040×660; artwork x≈9..556 y≈196..588; right scrim dark x≈560+).
  13 knobs 3-column grid (top108, row82, index12 centered row4), title
  "DULCIMER"/"HAMMERED DULCIMER STRING SYNTHESIZER"; TEST · STRIKE C4 (key60) + click zone
  x12..556 y198..586; pulse center (282,262). Linux helper dispatches
  `MODAL_GUI_TITLE=Dulcimer` -> kind `dulcimer` with Marimba's 13 defaults/formatters/hint.

### Church Organ (`tools/modal-churchorgan.blood`, `tools/churchorgan_gui.m`)

- **Sustained additive architecture (not decaying modes)**: `assets/churchorgan_fit.json`
  holds seven anchors at scientific MIDI keys 36/48/60/72/83/84/96 (C2..C7); the supplied
  filenames are scientific pitch names. Each anchor has 112 fitted sustained components
  (`N_MODES=112`, `N_TABLE=784`, counts all112) extracted from the steady hold window
  (onset+0.35 s to off−0.05 s) as top-112 high-res FFT peaks fitted with complex L/R
  least squares (`steady_solve`, ridge 1e-6, no damping); frequencies carry measured A≈442 Hz
  tuning (+5.7–11.7 c) and rank stretch. Steady-state fit quality: spectral cosine
  0.937–0.976, RMS 0.826–0.928 vs recording. Plugin holds modes forever (`decay=1`), scales
  by stop categories from `TABLE_RATIO`: ratio<0.65 -> 16'; 0.78<ratio<1.25 -> 8';
  log2(ratio) 0.75..1.25 -> 4'; all other mutation/mixture ranks -> Mixture. `Celeste`
  scales non-primary modes (one primary mode per fitted cluster marked partner0, others
  partner1; default .5 -> 1.0). `Brightness` global ±12 dB/oct; `Tone` SVF LP; `Width`
  equal-power pan width.
- **Attack/rank speech**: asset `rise` per mode = 2×attack_t50 (from `/tmp/co-pipe/partial_tables.json`
  nearest cluster) with per-anchor trims baked at export (C2 1.32, C3 0.574, C4 0.574,
  C5 1.0, B5 0.758, C6 0.66, C7 1.0). Template `on_gain = u²(3-2u)` smoothstep over `rise *
  attack_scale` (`Attack` maps 0.25–4×, default 1), so high mixture ranks (short t50) speak
  before slow 16'/8'/4'; `delay_end` fast path switches to ungated mode loop after all rises.
  Global voice envelope attack is bypassed. Per-anchor chiff noise (SVF bandpass, 20 ms +
  80 ms envelopes, gains fitted to early residual) via `Chiff`/`Chiff Tone`; asset noise
  fields C2 fc1242 Q3.2 slow1 gain.051; C3 fc1242 Q3.2 .065; C4 fc997 Q2.2 .058; C5 fc1242
  Q3.2 .074; B5 fc1548 Q3.2 .088; C6 fc800 Q0.4 .192; C7 fc2404 Q0.7 .070.
  `Trem Depth` (default .15) applies global slow amplitude breathing at `Trem Rate`
  (map_log .2–2 Hz, default .63 Hz); no fast vibrato.
- **Release + church reverb**: `Release` default .40 -> tau=.337s dry decay on note_off,
  then shared stereo reverb. Replaced initial Freeverb/FDN experiments (huge low-frequency
  comb resonance boost) with an **8-stage series allpass chain per channel** using long
  delays (67–158 ms; `REV_LEN_L/R`, cumulative offsets `REV_OFF_L/R`, per-stage `REV_G_L/R`
  computed for RT60≈5.7 s at 48k). Allpass magnitude is flat (no low-frequency boost);
  impulse tail is diffuse; one-pole return low-pass (`room_damp .25`) darkens late tail;
  `REV_WET_GAIN=.72`, `Room` default .50 -> net wet ≈.36 dry. Stereo uses different delay
  lengths L/R for diffuse decorrelated tail. State buffers `rev_buf_l/r:[f32;43008]`
  (sum delays 42326/42558 samples) + 8 indices each; state bytes **524288**; mode arrays
  7×112×32 f32 (~100 KB) because no decay/w arrays. `reset_state` clears indices/lp.
- **Params (17)**: Volume, Tune, 16' Level, 8' Level, 4' Level, Mixture, Brightness,
  Attack, Release, Chiff, Chiff Tone, Celeste, Tone, Width, Trem Rate, Trem Depth, Room.
  Defaults: .5,.5,.5,.5,.5,.5,.5,.5,.40,.5,.5,.5,1.0,.5,.5,.15,.50. `AMP_SCALE=4.48`,
  `MODAL_GAIN=.30`.
- **Measured match**: sustain spectral cosine .940–.971, RMS ratio .90–1.08, mono waveform
  correlation .824–.929 (organ chorus/breathing is non-stationary; stationary carriers
  approximate it), stereo correlation close to recordings; early attack windows 0–0.5 s
  within a few dB after per-anchor rise trims; release/reverb tail windows within ~2.7 dB
  mean error across all four windows (RT60 ~5.7s); note-off dry+reverb decays to silence
  for modal_host. C2/C6 reference tails remain longer/beating; C5/C6 tail plateau not
  exactly reproduced by generic reverb.
- **Pitch monotonicity fix**: raw fitted anchors had inconsistent 8'-vs-upper-rank balance
  (C2 4' dominant vs C3 8' dominant; C4 4' dominant vs C5 8' dominant) and slow 8' rises
  (Pipe C4 1.85 s), so nearest-anchor switches at F#2→G2 (42/43) and F#4→G4 (66/67) dropped
  perceived base pitch an octave. `load_fit_tables` normalizes rank groups: 8' fundamental
  `0.78<ratio<1.25`, non-harmonic mutations (`ratio<0.78` or >0.20 from integer), upper
  harmonic clusters bucketed per quarter-octave; Church Organ `RANK_DOMINANCE=2.2`,
  `MUTATION_DOMINANCE=4.0` per stereo channel, `FUND_RISE_CAP=0.5 s`; Pipe Organ
  `RANK_DOMINANCE=1.0`, `MUTATION_DOMINANCE=2.0`, `FUND_RISE_CAP=0.35 s`; total modal
  energy restored exactly, relative upper-rank balance preserved. Templates lower the
  frequency guard to 5 Hz for full 0..127 MIDI. `blood run note_monotonic.main -- ChurchOrgan
  PipeOrgan` PASS 84/84 each (keys 24..108; 127/127 for 0..127). Fidelity trade-off vs raw
  recordings (steady spectral cosine, old→new): Church C2 .937→.636, C3 .964→.939,
  C4 .930→.868, C5 .954→.868, B5 .966→.804, C6 .884→.708, C7 .963→.832; Pipe C2 .984→.832,
  C3 .987→.959, C4 .980→.895, C5 .987→.894, B5 .991→.932, C6 .992→.820, C7 .976→.962
  (unambiguous fundamental requires rebalancing weak-fundamental anchors).
- **GUI** (`tools/churchorgan_gui.m`): 1040×660 hero window with gilded 19-pipe facade,
  carved oak case, walnut console with stop jambs/20 ivory drawknobs, three terraced manuals
  (white and black keys all visible), music desk, pedals, stained-glass window
  (`tools/make_churchorgan_hero.py` -> `assets/churchorgan_hero.png/.jpg` 2080×1320,
  `.rgba` 1040×660; user-requested key visibility fix terraced manuals by M_STAGGER=.032m,
  shortened SLIP_H=.036, extended SH_FRONT_OFF=.062m). 17 knobs compact 3×6 grid (top92,
  row72, radius23; last two centered), title "CHURCH ORGAN"/"PIPE RANK & CELESTE
  SYNTHESIZER"; TEST · PLAY C4 (key60) + artwork click. Linux helper np==17 -> kind
  `churchorgan` with 17 defaults/formatters/hint.

### Pipe Organ (`tools/modal-pipeorgan.blood`, `tools/pipeorgan_gui.m`)

- **Same session/room as Church Organ, brighter registration**: `assets/pipeorgan_fit.json`
  holds seven anchors at scientific MIDI keys 36/48/60/72/83/84/96 (C2..C7), 112 sustained
  modes each, fitted from the `PipeOrganC2..C7` recordings with greedy CLEAN + joint complex
  L/R least squares on a 2^21 FFT (steady window onset+0.35 s..off−0.05 s, ridge 1e-6,
  duplicate spacing max(0.06 Hz, 3e-5·f); the tighter spacing was essential for dense
  beating clusters — pure FFT peak-pick gave B5 .696/C6 .682 corr). Steady fit quality:
  spectral cosine .981–.996, waveform corr .967–.992, RMS .97–.99 (better than Church
  Organ's shipped fit on every note). Tuning retains measured A4≈442.2 Hz offsets
  (+5.2–12.2 c) and upper-rank stretch.
- **Registration**: bright principal plenum — 8', 4', 2⅔', 2', 1⅗', 1⅓', 1' plus mixtures
  up to ~8.4 kHz; **no 16'**, no 10⅔'; 5⅓' appears only from C5 up (−3.9/−8.0/−9.6/−7.6 dB
  at C5/B5/C6/C7). vs Church Organ: weaker 8' at C2/B5/C6, stronger 2'/1'/mixtures at
  C2–C4; recordings ~1–1.8 dB quieter. Stereo sustain L/R corr .737–.892 (median .771),
  side/mid −8.2..−12.2 dB; diffuse ~0 tail.
- **Template changes vs Church Organ (`tools/templates/modal_pipeorgan_plugin.blood.in`)**:
  `P_SUB`/param 2 relabeled **5 1/3' Quint** and stop classification maps ratio
  1.40–1.60 to `sub_gain` (16' has no material); `AMP_SCALE=4.10` (vs 4.48) trims reverb
  dry+wet double-count to the quieter recording level; defaults Release .30, Trem Depth
  .17, Room .45 (others .50, Tone 1.0). Attack rises use per-anchor ATRIM {C2 1.25,
  C3 1.25, C4 2.0, C5 2.5, B5 1.25, C6 1.5, C7 2.5}; fast mixture ranks (t50<3 ms) derive
  rise from t90 instead of 60 ms fallback. Per-anchor chiff noise (fc/Q/slow1.27/gain):
  C2 1207/4.13/.045, C3 601/4.13/.118, C4 1454/4.13/.039, C5 1161/2.72/.089,
  B5 1450/2.10/.138, C6 1942/1.10/.137, C7 2945/4.13/.037. Same 8-stage allpass reverb
  network (RT60 ~5.7 s design, wet .72, damp .25); tail energy ~1 dB drier than CO,
  Release .30 ~−41 dB/s (matches fast initial release of C3/C5/B5/C6; C2/C4 release slower).
- **Measured match (final build, defaults)**: sustain spectral cosine .976–.990, waveform
  corr .926–.975, RMS ratio .92–1.04, stereo corr .70–.85 vs .72–.86 recordings, attack
  windows MAE ~1.7 dB, tail windows ~3 dB MAE (2.2 dB with note_off ~60 ms before the
  −3 dB knee). Non-stationary rank beating/breathing (0.6–1.4 Hz plus 2.5–4.5 Hz in
  C5–C7) is approximated by split modes + slow tremulant; C7 late tail plateau/beating
  not reproduced. 8 voices ≈4.3% one core. Full analysis in `/tmp/po-fit/REPORT.md`.
  Pitch monotonicity normalization in `load_fit_tables` uses same rank grouping as Church
  Organ (`RANK_DOMINANCE=1.0`, `MUTATION_DOMINANCE=2.0`, `FUND_RISE_CAP=0.35 s`) and a 5 Hz
  template frequency guard; note_monotonic passes 84/84 (24..108) and 127/127 (0..127);
  see Church Organ bullet for spectral-cosine trade-off numbers.
- **GUI** (`tools/pipeorgan_gui.m`): 1040×660 hero window with ray-traced rose-window pipe
  organ — three-bay gothic-revival facade (7 silver center pipes, 5 gilded brass pipes per
  wing) in front of a glowing rose window, mahogany console, three terraced manuals with
  all white and black keys visible, 24 ivory drawknobs, music desk, pedalboard
  (`tools/make_pipeorgan_hero.py` -> `assets/pipeorgan_hero.png/.jpg` 2080×1320,
  `.rgba` 1040×660; right side dark for panel). 17 knobs compact 3×6 grid (top92, row72,
  radius23; last two centered), title "PIPE ORGAN"/"ROSE WINDOW PIPE ORGAN SYNTHESIZER";
  TEST · PLAY C4 (key60) + artwork click; pulse center (285,245); click zone x115..505,
  y80..590. Linux helper dispatches `MODAL_GUI_TITLE=Pipe Organ` -> kind `pipeorgan`
  (same 17 params as Church Organ; `tools/modal_gui_linux.c` passes `MODAL_GUI_TITLE`).

## CLAP Harness app (`harness/`)

- **Architecture**: Blood UI (`harness/main.blood`, `pkg/ui`) + C host engine
  (`harness/host_engine.c`) linked via `ffi: Ffi { symbols: ["hx_*"], common: Link {
  c_sources: ["host_engine.c"], include_dirs: ["."] }, macos: Link { frameworks:
  ["AudioToolbox", "CoreAudio", "CoreFoundation", "Foundation"] }, linux: Link { libs:
  ["asound"] } }`. `Hx` extern service wraps the `hx_*` C ABI; no Blood runs on the audio
  thread. Workspace member `"harness"`; build `blood build clap_harness.main -o clap_harness`.
- **CLAP headers**: `Link.include_dirs` is confined to the package dir, so
  `harness/clap/` holds flattened CLAP headers (`#include "clap/clap.h"` resolves from the
  source dir). Keep in sync with `vendor/clap/include/clap/`.
- **Engine**: single global library (`dlopen` + `clap_entry.init/get_factory`) and one open
  plugin instance. Host extensions: params (rescan/clear/request_flush), state (mark_dirty),
  latency/tail (changed), note-ports, audio-ports, thread-check (`_Thread_local
  bool t_audio_thread`), GUI (Cocoa plugin windows). `hx_poll()` on the UI thread handles
  request_callback/restart (reactivates plugin + restarts audio). Output: CoreAudio AudioQueue
  (macOS, 48 kHz stereo float32, 3×512-frame buffers) or ALSA (Linux:
  `snd_pcm_open("default")`, `snd_pcm_set_params(FLOAT_LE, RW_INTERLEAVED, 2, rate, 1,
  50000us)`, pthread writing 512-frame stereo floats, `snd_pcm_recover`, stop via
  `g_audio_stop` + join/close). `hx_render_block` is shared by backends; `g_plugin_lock`
  guards processing; queued UI events (note on/off, param value) become
  `clap_event_note_t`/`clap_event_midi_t` (based on `supported_dialects`) and
  `clap_event_param_value_t`. Input ports receive a quiet 220 Hz sine test tone. Output up to
  `HX_MAX_PORTS=8` (first port 2 channels to device; extras share scratch); buffer capacity
  4096, params capped 512, events 64/block.
- **Linux/GUI notes**: `hx_gui_supported/toggle` are Apple-only (return 0/-1 on Linux;
  host plugin GUI is Cocoa); `host_engine.c` uses `nanosleep` (not `usleep`, hidden by
  `_POSIX_C_SOURCE 200809L`). C11 lacks `atomic_float` (`_Atomic float` works); declare
  forward prototypes (`hx_close`); `-fvisibility=hidden` is fine for executable-local
  `c_sources`.
- **Blood UI**: custom knobs = `v.col` → `v.stack` → `v.canvas` (`tri_solid` fan, `arc` rim,
  `ring` track/fill, `line` pointer) + `v.on_drag` mapping `(ev.x - ev.rect.x)/ev.rect.w` to
  0..1. Canvas limits per canvas: 256 strokes, 128 triangles; 32 triangles per knob.
  `ui.kit.switch` padding is `left 16, right size.w + 32`; after `v.space()` give it a
  fixed-width parent (~176 pt) or labels truncate. `ui.kit.slider`/`ui.kit.meter` work
  directly. `v.key(ui.KeyIn.Char { ch: 'a' }, ui.Mods {}, Msg.NoteDown(60))` adds shortcuts.
- **Scanning**: recursive `std.sys.Fs.list` (depth-limited) over
  `~/Library/Audio/Plug-Ins/CLAP`, `/Library/Audio/Plug-Ins/CLAP`, `~/.clap`,
  `/usr/lib/clap`, `/usr/local/lib/clap`, `CLAP_PATH`, and `~/Documents/SoundMatch`
  (depth 4 reaches `.source/dist/*.clap`). `CLAP_HARNESS_PLUGIN` preloads a bundle at launch.
  `open_bundle_path` accepts a bundle dir or executable file (`Contents/MacOS/<stem>`, then
  any regular file). Linux plugin `.clap` files are shared objects.
- **State**: save/load writes `~/Documents/SoundMatch/clap_harness_state.bin` via plugin
  `clap.state`; load re-reads `params.get_value` and refreshes knobs. Host `rescan` sets
  `g_params_dirty`.
- **Meter/tick**: `hx_level()` returns peak since last call (atomic exchange), decayed in UI
  `Msg.Tick` every 50 ms; first tick is armed at the end of any `on` turn (`ui.app.run` has no
  initial message).
- **Tests**: pure helpers (`note_name`, `is_black_key`, `base_name`, `strip_clap_suffix`,
  `clipped`, `buf_text`, `take_text`, `fmt_pct`) live in the FFI-free `harness_logic` package
  (`harness_logic/helpers.blood`, tests in `helpers_tests.blood`), so `blood test harness_logic`
  needs no C toolchain, ALSA headers, or Cocoa. The `clap_harness` package itself declares the
  `host_engine.c` FFI, so its tests would compile/link ALSA (`libasound2-dev` on Linux) and
  Cocoa; the engine is covered by building the host (`blood build clap_harness.main`). CI's
  `check.yml` test job installs `libasound2-dev` and runs that build; the `lint` job lists both
  `harness` and `harness_logic`.

## Repository layout

All repository scripts are Blood (including `note_monotonic` and the modal generators);
the only Python scripts are the optional artwork renderers (`tools/make_*.py`).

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
note_monotonic/          Blood pitch-monotonicity integration test + logic unit tests
plugins/                 one detailed README.md per plugin (hero image, model, params, metrics)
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
  make_blood_clap_mascot.py  ten plugin hero medallions + glossy blood drop mascot renderer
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
assets/blood-clap-mascot.png  2048x2048 mascot: all ten CLAP plugin hero artworks around a blood drop
                           (rendered by tools/make_blood_clap_mascot.py)
vendor/clap/             official CLAP 1.2.2 headers (MIT, see vendor/clap/LICENSE)
pkg/                     vendored Blood UI packages (MIT, see pkg/LICENSE.blood)
testdata/                pluck.wav, bell.wav fixtures
LICENSE                  Apache License 2.0 for this repository
```

## App bundles, icons, mascot

- `tools/make_icons.py`: 2048px supersampled Pillow/numpy masters → `assets/icons/
  {SoundMatch,CLAPHarness,ScoreToDAW}.icns` via `iconutil -c icns` (10 sizes) + `_1024.png`
  previews.
- `tools/package_apps.sh [soundmatch_bin] [clap_harness_bin] [scoretodaw_bin]` creates
  `SoundMatch.app`, `CLAP Harness.app`, and `ScoreToDAW.app` at repo root (`Info.plist` with
  `CFBundleIconFile=AppIcon`, `PkgInfo`, `AppIcon.icns`, copied binaries). `SoundMatch.app/
  Contents/Resources/` also carries `src/synth.blood` and `vendor/clap/include`.
  `tools/build_apps.sh` builds all three and packages them. `.app` bundles and loose binaries
  are gitignored.
- **Finder launch**: double-clicked apps get cwd `/` and minimal PATH. `paths.blood` checks
  `$self_dir/../Resources/src/synth.blood`, `$self_dir/../../../src/synth.blood`,
  `$self_dir/../Resources/vendor/clap/include`, `$self_dir/../../../vendor/clap/include`,
  `~/.local/bin/blood`, `~/.blood/bin/blood`, then `which blood`.
- `tools/make_blood_clap_mascot.py` renders `assets/blood-clap-mascot.png` (2048×2048): all
  ten CLAP plugin hero artworks in gold-rimmed medallions around a glossy blood drop, with orbit ring,
  captions, embers. Uses numpy + Pillow and optional Avenir Next font.
- `tools/make_*_hero.py` render `assets/*_hero.png/.jpg` (2x ray tracers); `assets/
  *_hero.rgba` are 1040×660 raw RGBA versions for the Linux Blood GUI.
  `assets/modal_gong_fit.json` is the shipped Modal Gong fitted 64-mode table used by
  `tools/modal-gong.blood` for recording-free rebuilds.

## ScoreToDAW (`scoretodaw/`)

- **Layout**: `main.blood` (pkg/ui desktop UI), `cli.blood` (headless
  `blood run --release scoretodaw.cli.main -- --out FILE [--model NAME] [--url URL] PAGES...`),
  `ollama.blood` (JSON schema structs, prompt, request builder, response parsing),
  `project.blood` (DAWproject builder + report), `pages.blood` (image validation/page
  hints/order verification/default path), `analysis_tests.blood`. Member `"scoretodaw"`; deps
  ui, ui.app, ui.desktop (`allow_ffi`); no own FFI.
- **Binary name**: package dir is `scoretodaw/`, so `-o scoretodaw` fails (EISDIR). Build
  `-o scoretodaw_app`; packaging copies it to `ScoreToDAW.app/Contents/MacOS/scoretodaw`.
- **Ollama**: POST `<url>/api/chat` (`DEFAULT_URL=http://localhost:11434`,
  `DEFAULT_MODEL=deepseek-v4.1-flash:1214-cloud`) with `{"model":..,"stream":false,
  "format":"json","messages":[{"role":"user","content":..,"images":["<base64>"]}]}`.
  `std.enc.base64_str(bytes, std.enc.Base64.Standard)` encodes images; build request str
  via pushes. Outer response has unknown keys (`thinking`, `eval_count`) skipped by
  `@derive(std.Json)`. CLI uses `/usr/bin/curl --data-binary @req.json` via
  `Process.run_status`; GUI writes `req_<i>.json`, `run_<i>.sh`, spawns `/bin/sh
  run_<i>.sh` detached (spawn_io + detach), polls `exit_<i>.txt` every 400 ms in `Msg.Tick`
  (UI stays responsive); Cancel ignores the detached curl.
- **JSON quirks**: `@derive(std.Json)` skips unknown keys and fills defaults; missing fields
  need defaults (`= ""`, `= []`, `= .None`, `= 0.0`, `= false`); `null` needs `Option<T>`
  (model emits null for `tempo_bpm`, `page_number`, `lyric`). `Result<T,E>` error type must
  own data (`OllamaError { message }`), add `@derive(std.Show)`. Prompt asks numeric
  `tempo_bpm`; fallback `estimate_tempo_bpm(marking, 84)`.
- **Multi-page context**: page k>0 prompt includes measures/beats so far and previous
  title/key/time signature; model continues absolute measure numbering. Builder detects
  page-local numbering (first measure ≤ 2 and max ≤ offset+page measures → shift by prior
  measures); `page_measure_count` defaults to max measure seen or 4. `starts[m]` built from
  initial signature + `time_signature_changes` (beat = starts[m] + beat). Changes become
  `TempoAutomation`/`TimeSignatureAutomation` (`Target parameter="idTempo/idSig"` +
  `RealPoint`/`TimeSignaturePoint`).
- **DAWproject 1.0**: ZIP of `project.xml`, `metadata.xml`, `plugins/*.clap-preset` (use
  `/usr/bin/zip -q -X -r out project.xml metadata.xml plugins` with `in_dir(job_dir)`; `-r`
  needed so Info-ZIP stores plugin files; remove existing out first). XSD element order:
  Project → Application, Transport (Tempo, TimeSignature), Structure, Arrangement, Scenes;
  Arrangement → Lanes, Markers, TempoAutomation, TimeSignatureAutomation; Channel → Devices,
  Mute, Pan, Volume; Track → Channel. `Note` has no id/name. Master Track + Channel
  role="master"; part tracks `contentType="notes"`, `Channel destination="<master id>"
  role="regular"` + `<Devices><ClapPlugin ...>` + Mute/Pan/Volume; arrangement
  `<Lanes timeUnit="beats">` → per-track `<Lanes track="id">` → `<Clips>` → `<Clip time="0.0"
  duration=... playStart="0.0" contentTimeUnit="beats">` → `<Notes>` with absolute beats;
  empty master Lanes+Clips; markers sorted by time with name/comment/color. Validate with
  `xmllint --noout --schema $DAWPROJECT_XSD_DIR/Project.xsd project.xml` (and MetaData.xsd;
  tests skip if `DAWPROJECT_XSD_DIR` unset/missing). Note keys 0..127; times/durations finite
  and positive.
- **Bitwig instruments**: DAWproject without `<Devices>` produces empty silent tracks.
  Bitwig's importer (`ApiDawProjectImporter`) handles ClapPlugin/Vst3Plugin/Vst2Plugin and a
  few builtins (Equalizer, Limiter, Compressor, NoiseGate); `<BuiltinDevice>`/Polysynth are
  ignored. `createClapPlugin` requires both `deviceID` and `<State path="...">`; Bitwig loads
  the copied `.clap-preset` via container `"clap"` + BE u32 ID length + plugin ID + raw
  `clap.state.load` payload (`SMDF` keeps defaults). Builder maps Melody/voice/lead parts →
  `com.soundmatch.bell-wav` ("SoundMatch Bell"), other parts (Piano RH/LH etc.) →
  `com.soundmatch.pluck-wav` ("SoundMatch Pluck"), emitting `<Devices><ClapPlugin deviceID="..."
  deviceName="..." deviceRole="instrument" loaded="true" id=".." name="..."><Parameters/>
  <Enabled .../><State path="plugins/scoretodaw-track-N-slug.clap-preset"/></ClapPlugin>
  </Devices>` plus `BuiltProject.preset_files` (binary `Vec<u8>` written with
  `std.sys.Fs.write` to `<job_dir>/plugins/` before zipping). Installed SoundMatch plugins
  implement `clap.state.load` `SMDF` + `clap.preset-load/2`; rebuild `.source` shims +
  reinstall after regeneration.
- **CLI caching**: `--json-dir DIR` saves/reuses raw page JSON as `page_N.json`.
- **UI**: `v.field(key, label, value, ui.FieldSpec { w: .Fixed(..), h: .Fixed(32.0) }, { move
  val => Msg.X(val) })` for editable str fields when `Msg` has str variants (enum with str
  is Clone+Storable). Page reorder `s.pages.swap(i, j)`; remove via `try { s.pages.remove(i)?;
  true } catch { NotFound { .. } => false }`. `Vec<PageItem>` from `pages.blood`; `v.row_ix`
  rows with `ui.kit` Ghost buttons for ↑/↓/✕. Env preload `SCORETODAW_PAGES` (colon list),
  `SCORETODAW_OUT`, `SCORETODAW_MODEL`, `SCORETODAW_URL`.
- **Icon**: `scoretodaw_icon()` in `tools/make_icons.py` (pink→coral→amber plate, smiling
  beamed eighth-note pair, staff lines, sparkles, heart). Packaging third arg /
  `tools/build_apps.sh` build `ScoreToDAW.app` (`com.soundmatch.scoretodaw`, executable
  `scoretodaw`).

## Linux platform notes

- **Plugin output**: macOS `.clap` is a bundle directory (`Foo.clap/Contents/MacOS/Foo`);
  Linux `.clap` is a shared object file (`dist/Foo.clap`, linked `-shared -fPIC` with
  `-Wl,--whole-archive lib*.a -Wl,--no-whole-archive`; `clap_entry` resolves via `dlopen`).
  All plugin types pass `clap_host`/`modal_host` + `clap-validator` 35/44 on both platforms.
- **SoundMatch codegen** (`src/codegen.blood`): generated `build.sh` handles Darwin bundle
  vs Linux shared object; `codegen_tests.blood` checks `res.bundle` exists (dir or file).
  `src/io.blood` non-WAV conversion tries `afconvert` then `ffmpeg`; playback tries
  `afplay`, `pw-play`, `ffplay`, then `aplay` (`play_file` needs `std.sys.Fs`).
- **Modal generators**: platform-aware `build.sh`; on Linux stages/builds the Blood `pkg/ui`
  GUI helper when wgpu-native is configured, else falls back to headless (`--no-gui` forces
  headless). Generated `.source` projects carry both build branches.
- **Validation/install**: `tools/validate_plugin.sh` and `tools/validate_modal.sh` accept
  macOS bundle dirs or Linux `.clap` files and compile hosts with `-lm -ldl`.
  `tools/validate_modal_gui.sh` runs `tests/gui_host_linux.c` under `xvfb-run` for X11
  embedding + knob IPC. `tools/install_plugin.sh` uses `~/Library/Audio/Plug-Ins/CLAP` on
  Darwin, `~/.clap` on Linux; copies sibling `-gui` and `.rgba` for Linux file plugins.
- **CLAP Harness**: engine compiles/runs on Linux with ALSA; `hx_gui_supported/toggle` are
  Apple-only; plugin scan includes Linux CLAP dirs. Linux desktop UI (`pkg/ui`) requires
  wgpu-native v29 headers/libs and dev packages; the desktop apps remain macOS-first (Linux
  sources compile, but GUI is not supported out of the box).
- **Blood versions**: tested with Blood 0.0.24 (Linux) and 0.0.25–0.0.26 (macOS); the C ABI
  notes above also apply to 0.0.23.
