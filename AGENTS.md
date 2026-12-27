# AGENTS.md — working notes for this repo

SoundMatch ("rl-clap"): a Blood desktop app that loads a target audio recording, learns
synthesizer/DSP parameters with a black-box RL/evolutionary policy search to match the sound,
and exports the learned instrument as a CLAP plugin (Blood + a small C shim) for Bitwig Studio.

## Blood + CLAP findings (verified with blood 0.0.23 on macOS arm64)

These were established by building a throwaway probe package (`--emit cdylib` and
`--emit staticlib`) and loading the result from a C host via `dlopen`/`dlsym`. Do not redo the
analysis; trust these unless the compiler version changes.

### What works

- **C ABI output**: `blood build PKG --emit cdylib --emit-header out.h -o libfoo.dylib` and
  `blood build PKG --emit staticlib --emit-header out.h -o libfoo.a` both work on macOS arm64.
  `--emit-header` emits `_Static_assert`s for every crossing `@repr(C)` struct's size/align.
- **Vtables of C function pointers**: a `@repr(C)` struct whose fields are
  `std.ffi.CFn<fn(...) -> ...>` is a real C function-pointer table (8 bytes per slot) and
  crosses to C by value or pointer. Plain `fn(...)` fields are Blood function pointers and do
  NOT cross (no "C function signature").
- **Addresses of your own C-ABI functions**: `@c_fn("sym") fn ...` defines a C-ABI entry and
  `priv extern service Syms { @c_symbol("sym") fn f() -> std.ffi.CFn<fn(...) -> ...> }` takes
  its link-time address; the returned `CFn` can fill a `@repr(C)` vtable. No C shim needed for
  Blood-owned vtables.
- **Calling function pointers handed in from C**: declare
  `priv extern service Indirect { @indirect fn op(f: u64, args...) -> R }`, then call it inside
  `provide { std.Unsafe } { provide { Indirect } { Indirect.op(std.ffi.CFn.raw(cb), args...) } }`.
  (`provide { std.Unsafe, Indirect }` in one block is refused: `@indirect` needs
  `std.Unsafe` in an enclosing `provide`.)
- **Calling C functions from Blood**: `extern service S { fn f(args) -> R = "c_symbol" }` and
  `provide { S } { ... }`. (Using `@c_symbol` on an op with parameters is for taking a
  *function's address* as `CFn`, not for direct calls; `@c_symbol` returns `CFn<F>`.)
- **C sources in a package**: `ffi: Ffi { symbols: ["...", "@indirect"], common: Link { c_sources:
  ["shim.c"], include_dirs: ["."] } }`. Every C symbol Blood references must match an entry in
  `symbols` (exact or trailing `*`).
- **Persistent state**: Blood frees call-scoped allocations (Vec/Box/arena) when an `@export`
  returns. Keep state in C-owned memory (the shim's `calloc`/static block), pass it to Blood as
  `std.ffi.MutPtr<State>` / `Ptr<State>` where `State` is a `@repr(C) @derive(Copy)` struct in
  Blood; read/write it under `provide { std.Unsafe }` with `read()`/`write()` (whole struct) or
  `read_at`/`write_at`. `MutPtr<State>` crosses as `State *`. Do not mark the parameter `mut`
  (that turns the header into `State **`).
- **C function pointer params in `@export`**: `cb: std.ffi.CFn<fn(A) -> R>` crosses as a C
  function-pointer parameter (`blood_cfn_t` in the generated header for complex signatures;
  cast in C).
- **Atomics / threads**: `std.rt.atomic_load_at<T>(addr, order)` / `atomic_store_at` /
  `atomic_swap_at` / `atomic_cas_at` etc. operate on raw addresses (works on C-owned state).
  `std.sync.Mutex`, `Shared`, `Atomic`, `std.tasks` exist; `provide { std.tasks.Tasks =
  std.tasks.PoolTasks }` for threads.
- **SIMD / DSP**: `std.simd` (e.g. `simd<f32, 4>`), `@overflow(wrap)`, `@inline(always)`. No
  raw-pointer-to-slice constructor in `std`: walk C arrays with `Ptr.read_at` / `MutPtr.write_at`
  (each is an unchecked load/store under `std.Unsafe`).
- **`--emit-header` caveats**: the header renders a `CFn<fn(...)>` field as `blood_cfn_t`
  (`void (*)(void)`) in some positions; layout/size is still exact (verified with 16-byte
  struct containing two CFn fields). The Blood package's `@export` functions are exported with
  default visibility; Mach-O names have a leading `_` (`_probe_entry`).

### What does NOT work (and the fix)

- **Exporting a data symbol (e.g. CLAP's `const clap_plugin_entry_t clap_entry`)**:
  `@export` only applies to functions; `@export` on a `const` only creates a C macro in the
  header. A `--emit cdylib` build passes a closed linker export allowlist (`-exported_symbols_list`
  on Mach-O, `local: *` ELF version script) containing only `@export` function names + runtime
  hooks, so a C-defined global in `c_sources` is stripped (observed: symbol absent from `nm`).
  Also `c_sources` are compiled with `-fvisibility=hidden` by default (you can override with
  `__attribute__((visibility("default")))`, but the export allowlist still strips it).
  **Verified fix**: define `clap_entry` (a data symbol) in the C shim, build Blood as
  `--emit staticlib` (`blood build PKG --emit staticlib --emit-header out.h -o libplugin.a`),
  then link once yourself:
  `cc -dynamiclib -Wl,-force_load,libplugin.a -o Foo.clap/Contents/MacOS/Foo`
  (`-force_load` / `-all_load` is required, otherwise archive members are not pulled in).
  Then `dlsym(lib, "clap_entry")` finds the C data symbol and its function pointers can point
  directly at `@c_fn`/`@export` Blood functions. Verified end-to-end (vtable call and callback
  round trip worked).
- **No mutable globals**: Blood has no top-level `let`/`static mut`; C shim/static storage must
  own `clap_entry`, the factory, `clap_plugin_t`, and instance pointers.
- **`@c_fn`/`@export` functions can't be used as Blood `fn(...)` values** (e.g. in a `const`
  table). Build tables as `std.ffi.CFn` from `@c_symbol` within an `@export` function, or let
  the C shim take their addresses.
- **`provide { std.Unsafe, Indirect }`** is refused; nest `provide { std.Unsafe } { provide {
  Indirect } { .. } }`.
- `@export`/`@c_fn` parameters must cross to C: scalars, bool, `[T]` slices (ptr+len), pointers
  `Ptr`/`MutPtr`/`Option<Ptr>`, `CStr`, `CFn`, flat `@repr(C)` structs (no `fn(...)` fields —
  use `CFn`), `@repr(C)` payload enums, `@repr(transparent)` handles. `Option<MutPtr<T>>` as a
  `@c_symbol` return is refused; use plain `MutPtr<T>` and test `is_null()`.
- **`str` does not cross the C ABI**; use `CStr` / `[u8]` in exported signatures.

### CLAP ABI shape (what the generated plugin must provide)

Official CLAP 1.2.2 headers are vendored under `vendor/clap/include/clap/` (MIT). Read them
there; the generated `shim.c` includes a self-contained copy of the needed declarations.
Note: `clap_plugin_t` embeds its function pointers **directly** (there is no separate vtbl
pointer for the plugin itself; extensions returned by `get_extension` are vtables).

- `clap_entry` is a `clap_plugin_entry_t` **data** symbol:
  `{ clap_version_t {u32 major, minor, revision}; bool (*init)(const char *plugin_path);
  void (*deinit)(void); const void *(*get_factory)(const char *factory_id); }`.
  `CLAP_VERSION_INIT = {1, 2, 2}`.
- `init` returns bool; `get_factory("clap.plugin-factory")` returns `const clap_plugin_factory_t *`
  with `get_plugin_count(factory)`, `get_plugin_descriptor(factory, index)`,
  `create_plugin(factory, host, plugin_id)`.
- `clap_plugin_descriptor_t`: `{ clap_version_t clap_version; const char *id; name; vendor;
  url; manual_url; support_url; version; description; const char *const *features; }`
  (`features` null-terminated; e.g. `"instrument"`, `"synthesizer"`, `"stereo"`, "mono").
- `clap_plugin_t`: `{ const clap_plugin_descriptor_t *desc; void *plugin_data;
  bool (*init)(plugin); void (*destroy)(plugin); bool (*activate)(plugin, f64 sample_rate,
  u32 min_frames, u32 max_frames); void (*deactivate)(plugin); bool (*start_processing)(plugin);
  void (*stop_processing)(plugin); void (*reset)(plugin); clap_process_status (*process)(plugin,
  const clap_process_t *); const void *(*get_extension)(plugin, const char *id);
  void (*on_main_thread)(plugin); }`. Note `init(plugin)` must be called by the host after
  `create_plugin` returns (it returns true); `destroy` only when deactivated.
- `process_status`: ERROR=0, CONTINUE=1, CONTINUE_IF_NOT_QUIET=2, TAIL=3, SLEEP=4.
- Extensions:
  - `"clap.audio-ports"`: `clap_plugin_audio_ports_t { count(plugin, bool is_input);
    get(plugin, index, is_input, clap_audio_port_info_t*) }` with
    `clap_audio_port_info_t { u32 id; char name[256]; u32 flags; u32 channel_count;
    const char *port_type; u32 in_place_pair; }`. `CLAP_AUDIO_PORT_IS_MAIN = 1 << 0`,
    `CLAP_AUDIO_PORT_SUPPORTS_64BITS = 1 << 1`, `CLAP_INVALID_ID = UINT32_MAX`, port types are
    `"mono"` / `"stereo"` (NOT `"clap_port_stereo"`).
  - `"clap.note-ports"`: `clap_plugin_note_ports_t { count; get(plugin, index, is_input,
    clap_note_port_info_t*) }` with `clap_note_port_info_t { u32 id; u32 supported_dialects;
    u32 preferred_dialect; char name[256]; }` (dialects: CLAP=1<<0, MIDI=1<<1, MIDI_MPE=1<<2,
    MIDI2=1<<3).
  - `"clap.params"`: `clap_plugin_params_t { count(plugin); get_info(plugin, index,
    clap_param_info_t*); get_value(plugin, id, double*); value_to_text(plugin, id, value,
    char *out, u32 cap); text_to_value(plugin, id, const char *text, double *out);
    flush(plugin, const clap_input_events_t*, const clap_output_events_t*); }`.
    `clap_param_info_t { u32 id; u32 flags; void *cookie; char name[256]; char module[1024];
    f64 min_value; f64 max_value; f64 default_value; }`. Flags:
    `CLAP_PARAM_IS_STEPPED=1<<0`, `CLAP_PARAM_IS_READONLY=1<<3`, `CLAP_PARAM_IS_AUTOMATABLE=1<<5`,
    `CLAP_PARAM_IS_MODULATABLE=1<<10`, `CLAP_PARAM_REQUIRES_PROCESS=1<<15`, `CLAP_PARAM_IS_ENUM=1<<16`.
    The `cookie` field sits between `flags` and `name` — easy to miss.
  - `"clap.preset-load/2"` (and compat `"clap.preset-load.draft/2"`, header
    `clap/ext/preset-load.h` from upstream main, now vendored): `clap_plugin_preset_load_t {
    bool (*from_location)(plugin, u32 location_kind, const char *location, const char *load_key); }`.
    Bitwig's CLAP plugin host uses it for preset files whose extension is NOT `.clap-preset`
    (`missing clap_preset_load implementation` / `clap preset load failed` if absent). For
    `.clap-preset` files Bitwig uses a Bitwig state container + `clap.state.load` instead (see
    below). Host extension `clap_host_preset_load_t { on_error, loaded }` is optional. Generated
    SoundMatch plugins accept `SMP1` + parameter doubles (restore params) or `SMDF`/other (keep baked
    defaults) and call host `loaded` if available.
  - **Bitwig `.clap-preset` container** (verified by disassembling
    `BitwigPluginHost-ARM64-NEON` in `Bitwig Plug-in Host ARM64-NEON.app`, `ClapPluginInstance`):
    ASCII magic `"clap"`, then a **big-endian u32 length** + that many plugin-ID bytes (the
    plugin descriptor `id`, e.g. `com.soundmatch.bell-wav`), then the raw `clap.state.load`
    payload (no length prefix). Bitwig's file stream has endian flag 0 = big-endian 4-byte
    string lengths. Errors: `invalid magic in plugin state file` (bad magic) and
    `plugin ID do not match` (ID mismatch). Bitwig saves the same container via
    magic + ID string + `clap.state.save`. Initial state loading calls `clap.state.load`, so
    SoundMatch `state.load` accepts the `SMDF` marker (keep baked learned defaults) in addition
    to `SMP1` + parameter doubles. Bitwig's importer copies `<State>` only if the destination basename
    does not already exist in `~/Library/Application Support/Bitwig/Bitwig Studio/plugin-states`
    — use unique preset filenames (e.g. `scoretodaw-track-N-*.clap-preset`) and remove stale
    cached copies when changing the format.
  - `"clap.state"`: `clap_plugin_state_t { bool (*save)(plugin, const clap_ostream_t*);
    bool (*load)(plugin, const clap_istream_t*); }`; `clap_ostream_t { void *ctx; i64 (*write)(
    stream, const void *buf, u64 size); }`, `clap_istream_t { void *ctx; i64 (*read)(stream,
    void *buf, u64 size); }` (loop until all bytes transferred; `<= 0` means EOF/error). After
    `load` updates parameter values, call `host_params->rescan(host, CLAP_PARAM_RESCAN_VALUES |
    CLAP_PARAM_RESCAN_TEXT)` (validator's state-reproducibility tests require it) — get the
    host params vtable via `host->get_extension(host, CLAP_EXT_PARAMS)`.
  - Optional `"clap.latency"`: `clap_plugin_latency_t { u32 (*get)(const clap_plugin_t*) }`.
- Event input: `const clap_input_events_t *in_events { void *ctx; u32 (*size)(list); const
  clap_event_header_t *(*get)(list, u32 index); }`. Core event space is 0 (`space_id`).
  `clap_event_header_t { u32 size; u32 time; u16 space_id; u16 type; u32 flags; }`.
  Types: NOTE_ON=0, NOTE_OFF=1, NOTE_CHOKE=2, NOTE_END=3, NOTE_EXPRESSION=4, PARAM_VALUE=5,
  PARAM_MOD=6, PARAM_GESTURE_BEGIN=7, PARAM_GESTURE_END=8, TRANSPORT=9, MIDI=10, MIDI_SYSEX=11,
  MIDI2=12.
  `clap_event_note_t { header; i32 note_id; i16 port_index; i16 channel; i16 key; f64 velocity; }`
  (note_id is **signed** i32; -1 wildcard). `clap_event_param_value_t { header; u32 param_id;
  void *cookie; i32 note_id; i16 port_index; i16 channel; i16 key; f64 value; }`.
  `clap_event_midi_t { header; u16 port_index; u8 data[3]; }`.
  Output events: `clap_output_events_t { void *ctx; bool (*try_push)(list, const
  clap_event_header_t*) }`.
- Audio: `clap_process_t { i64 steady_time; u32 frames_count; const clap_event_transport_t
  *transport; const clap_audio_buffer_t *audio_inputs; clap_audio_buffer_t *audio_outputs;
  u32 audio_inputs_count; u32 audio_outputs_count; const clap_input_events_t *in_events;
  const clap_output_events_t *out_events; }`.
  `clap_audio_buffer_t { float **data32; double **data64; u32 channel_count; u32 latency;
  u64 constant_mask; }`. Host may give mono (1 channel) or stereo (2 channels); respect
  `channel_count`.
- On macOS a CLAP plugin is a bundle `Name.clap/Contents/MacOS/Name` (+ optional `Info.plist`);
  the host `dlopen`s the inner Mach-O and looks up `clap_entry`. Validate generated plugins
  with `clap-validator` (install: `cargo install --git https://github.com/free-audio/clap-validator
  --locked`; the crates.io crate of that name is an empty placeholder) and `tests/clap_host.c`
  (compiled by `tools/validate_plugin.sh`). A plugin with audio-ports + note-ports + params +
  state passes 35/44 validator tests; the 9 skipped are unimplemented optional extensions
  (gui, tail, latency, audio-ports-config, voice-info, ...).

### Blood syntax reminders learned while writing the probe

- No `let mut` (`let` is mutable); `;` optional; one statement per line; no `/* */`.
- Call a function-pointer field via a local (`let f = s.f; f(x)`), not `(s.f)(x)`.
- `str` has `.len()`; use `"$x ${expr}"`; `std.text.*`.
- `extern service` ops take `= "c_symbol"` suffix or `@c_symbol(...)` attribute; end each op
  with `;` if followed by another op (or just separate lines as shown).

## Dependencies and workspace (important)

- `blood pkg add` clones the whole `anomalyco/blood` repository into its cache; on this network
  that took >4 minutes and failed mid-clone ("pkg: /usr/bin/git failed"). Do **not** rely on it.
  Instead, the required packages are vendored under `pkg/` (copied from a local checkout of
  `~/src/github.com/anomalyco/blood/pkg`: `ui` with nested `app`/`desktop`/`tokens`/`authority`/
  `doc`/`handoff`/`render_plan`, plus `abi`, `gpu`, `motion`, `verify`; unused nested packages
  `ui/android`, `ui/examples`, `ui/inbox`, `ui/terminal`, `ui/web`, `abi/export_tests` were
  removed to keep the workspace loadable).
- `workspace.blood` is `Workspace { members: ["pkg/**", "."] }` — the root package must be
  listed with `"."` or `blood` ignores `src/` entirely (`blood test --list` shows nothing).
- Root `package.blood` has `src: "src"`, `caps: [.Clock, .Env, .Fs, .Process, .Random, .Scheduler,
  .Stdio]` and deps `ui`, `ui.app`, `ui.desktop` each with `allow_ffi: true`. For local workspace
  deps, `allow_callbacks` is refused ("wants callbacks approved only on an external (.Blood or
  .Git) dependency"); plain `allow_ffi: true` is enough.
- Tests that need files/processes use `provide { std.sys.Host } { ... }` (providing
  `std.sys.FsSys` directly fails: "package does not declare capability .Ffi"). A non-entry
  `pub fn main()` (e.g. `src/profile.blood`) should call a private `fn run() needs { std.sys.Fs,
  std.sys.Process, std.sys.Stdio }` from `provide { std.sys.Host } { run() }`; putting the needs
  directly in a non-entry main made the compiler demand every Host capability (e.g. `.Net`).
- App main wiring: `provide { std.sys.Host, ui.WindowHost, ui.desktop.DesktopSys } { provide {
  ui.desktop.Host.Live } { ... ui.app.run("SoundMatch", w, h, state, draw, { mut s, move msg,
  mut cmds => on(mut s, move msg, mut cmds) }) } }`; `on` may declare
  `needs { std.sys.Env, std.sys.Fs, std.sys.Process, ui.desktop.Host }` because it is called from
  an inline closure passed to the `@inline` runner.
- File dialogs: `ui.desktop.open_files(ui.desktop.OpenFileOptions { title: .Some(..), prompt:
  .Some(..), allowed_extensions: [...] })` returns `Option<Vec<str>>`. Tested via coordinate
  clicks (AppleScript `System Events click at {x, y}` in points = screenshot-pixels / 2 on a
  Retina display; UI buttons are not exposed as AX buttons, `click button ...` fails).
- Audio playback: `std.sys.spawn_io(std.sys.command("/usr/bin/afplay") + arg, SpawnOptions {
  stdin: .Null, stdout: .Null, stderr: .Null, own_group: false, reset_sigpipe: true, detached:
  true })` then `match child.detach() { .Ok(_) => (), .Err(IoDetachError { child, .. }) =>
  child.abort() }` (`let _ = child.detach()` fails `linear_not_consumed`).
- Input formats: try native WAV decode; on failure run `/usr/bin/afconvert -f WAVE -d LEI16 in
  out.wav` and decode that. `std.sys.Process.run` returns `Output` with `.status`, `.stdout`,
  `.stderr`; use `run_status` when a non-zero exit should be inspected rather than failing.
- `provide { std.sys.Host }` is not allowed in non-entry mains with limited caps; see above.

## SoundMatch implementation notes (current state)

- **No dependency on `pkg/audio`**: WAV decode/encode, FFT, Hann window, and playback live in
  `src/io.blood` and `src/features.blood` (pure Blood), so the synth core and generated plugin
  are self-contained beyond `std`. Target analysis runs at the recording's native sample rate
  (8–192 kHz allowed); the synth is parameterized in Hz/seconds so it renders identically at a
  host's sample rate. `MAX_TARGET_SECONDS = 1.5`.
- **Synth** (`src/synth.blood`, `N_PARAMS = 24`): pitch (log 55–4186 Hz), waveform weights
  (sine/saw/square/triangle, normalized; all <= 0.05 -> sine), detune cents, unison level, FM
  ratio/index/decay, pitch env amount/decay, attack/decay/sustain amp env (note-off release
  uses the decay time), SVF filter cutoff/resonance/env amount/env decay plus `P_FILTER_MODE`
  (0 LP -> 0.5 BP -> 1 HP) and `P_FILTER_BLEND` (dry/filter mix), noise level/decay, drive, and
  three inharmonic sine partials `P_PARTIAL{1,2,3}_RATIO` (2–32× fundamental) /
  `P_PARTIAL{1,2,3}_LEVEL` plus shared `P_PARTIAL_DECAY` (0.02–6 s), mixed after the filter so
  gong/bell/metallic shimmer survives low-pass cutoff. `N_PARAMS = 31` (24 legacy params +
  7 partial params appended). `SynthState` is `@repr(C) @derive(Copy)` with `p: [f32; 31]` (kept in C-owned memory in the
  plugin). `Patch.from_norm(p, sr)` computes all per-sample coefficients; `step(mut st, patch)`
  renders one sample; `render_norm(p, sr, frames)` is the trainer path; `note_on(st, key,
  velocity)` uses standard 12-TET (`midi_hz(key)`: key 60 = C4 = 261.63 Hz, key 69 = A4 = 440 Hz) and sets `pitch_scale = midi_hz(key) / patch.freq_hz`; `step` multiplies the filter cutoff by `pitch_scale`, so the patch transposes as a whole and the nearest MIDI root key `learned_root_key(patch.freq_hz)` reproduces the trained timbre. `render_norm` bypasses `note_on` and calls `trigger_voice` with `freq_hz = patch.freq_hz` and `pitch_scale = 1.0`, so training is unchanged. (Earlier builds mapped key 60 to the learned base pitch for every plugin, which made the harness's C4 wildly different between instruments — e.g. bell ~524 Hz and pluck ~221 Hz; fixed. Re-export existing `.source` plugin projects by replacing their `plugin.blood` synth section with the new `src/synth.blood` (namespace renamed) and rerunning `build.sh`.)
  Hot-path perf: avoid `std.f32.floor` in per-sample code (use `to_i32().to_f32()` floor helper),
  skip FM/unison/noise/filter-env work when their parameters are ~0. Release build: ~7–8 ms to
  render 1 s of audio; dev build ~4–5x slower (`blood test`/`blood run` default to dev).
- **Features / reward** (`src/features.blood`): three scales (512/256, 2048/1024, 4096/2048 with
  band counts 24/36/48). Per scale store window-normalized linear magnitude frames (`m*`) and
  log band energies (`b*`, geometric bands 40 Hz–16 kHz, `ln(1e-3 + energy)`); plus 10 ms
  log-RMS frames (`env`). Loss = `0.25*SC512 + 0.35*SC2048 + 0.40*SC4096 + 0.10*b0 + 0.12*b1 +
  0.12*b2 + 0.35*env`, where SC is mean per-frame spectral convergence
  `||ref - cand|| / ||ref||`; reward = `1/(1 + loss)`. Rationale: pure log-mag STFT loss was
  dominated by near-silent high bins (candidate scored ~44% while sounding like a sine);
  log-band-only loss matched the envelope/tilt but let a single tone score ~65%; adding
  spectral convergence + a BP filter mode made the optimizer find the real harmonic series
  (bell ~70% reward / loss 0.42, pluck ~60% / loss 0.66 after 120–180 iters at pop 32).
- **Optimizer** (`src/optimizer.blood`): CEM over a diagonal Gaussian policy, `Trainer` is
  `@derive(Copy)`; `prior_params()` is a playable patch, `grid_pitch(target, sr, frames)` sweeps
  25 log pitches × {LP, BP} modes (~0.5 s in release) to seed the pitch mean. UI config:
  120 iterations, population 32, elites 6, init_sigma 0.25, smoothing 0.75, extra_sigma 0.01,
  min_sigma 0.02. Each iteration is one `on` tick (`cmds.after(std.time.millis(4),
  Msg.TrainTick)`), ~0.1–0.3 s per iteration in release, so the UI stays responsive (Stop
  takes effect between iterations). Training runs ~10–25 s for 0.6–0.9 s fixtures.
- **Codegen** (`src/codegen.blood`): generated project dir `<export_root>/SoundMatch-<slug>.source`
  with `package.blood` (name `soundmatch_plugin`, `ffi: Ffi { symbols: ["sm_*"] }`),
  `plugin.blood` (= `src/synth.blood` text with `namespace soundmatch.synth` replaced by
  `namespace soundmatch_plugin.synth`, plus `sm_*` `@export`s), `shim.c` (embedded in
  `SHIM_TEMPLATE` with `@SLUG@`, `@DISPLAY@`, `@DEFAULTS@` placeholders; defaults are the
  learned params formatted to 6 decimals), `Info.plist`, `build.sh` (blood staticlib ->
  `cc -O2 -std=c11 -c shim.c -I<abs clap include>` -> `cc -dynamiclib -Wl,-force_load,
  libsmplugin.a shim.o -o dist/<Name>.clap/Contents/MacOS/<Name>`). `export_plugin` runs
  `/bin/sh build.sh` with `in_dir`, checks `status is .Code { code: 0 }`, and returns
  `{ ok, dir, bundle, log }`. `abs_dir()` prepends `$PWD` when the clap include path is
  relative (build.sh `cd`s to its own dir first). The generated `plugin.blood` reads the synth
  source at export time via `resolve_synth_src()` (so the app must be run from the repo or
  have a binary beside `src/`; env `SOUNDMATCH_SRC` overrides). The C shim implements entry,
  factory, plugin vtable, audio-ports (stereo out), note-ports (CLAP + MIDI), params (31
  automatables with default = learned value), state (magic "SMP1" + 31 f64, rescan on load),
  preset-load (`clap.preset-load/2` + `.draft/2`; `SMP1` restores params, `SMDF`/other keeps
  baked defaults, calls host `loaded`), and sample-accurate event splitting (NOTE_ON/OFF/CHOKE,
  PARAM_VALUE, MIDI 0x90/0x80). It ignores host callbacks (host pointer stored only for the
  state-load rescan and preset-load `loaded` notification).
- **Standalone host**: `tests/clap_host.c` (40+ checks incl. preset-load, compile with
  `cc -std=c11 -Ivendor/clap/include tests/clap_host.c -ldl`); `tools/validate_plugin.sh`
  compiles and runs it plus `clap-validator`. `tools/install_plugin.sh <bundle> [host]` copies
  to `~/Library/Audio/Plug-Ins/CLAP` locally or via `scp` to a remote host.
- **Env vars**: `SOUNDMATCH_TARGET` preloads an audio file at app launch; `SOUNDMATCH_EXPORT_DIR`
  overrides the export root (`~/Documents/SoundMatch` default); `SOUNDMATCH_SRC`,
  `SOUNDMATCH_CLAP_INCLUDE`, `SOUNDMATCH_HOME`, `BLOOD` as in README.
- **Dev helpers**: `src/train_cli.blood` (headless trainer: target, out_dir, iterations,
  population, init_sigma, smoothing, extra_sigma, seed, optional normalized initial pitch
  override; writes best.wav + prints breakdown), `src/export_demo.blood` (fixed patch export
  to `/tmp/soundmatch-demo`), `src/profile.blood` (hand-patch reward probe). Keep
  `src/synth.blood` and the `SHIM_TEMPLATE` param names/count in sync when changing
  `N_PARAMS` (currently 31). Note `tests/clap_host.c` reads the param count dynamically so
  old 24-param plugins (bell/pluck) and new 31-param plugins both pass.

## Modal Gong plugin (tools/modal_gong.py, tools/modal_shim.c.in, tests/modal_host.c)

- **Why**: SoundMatch's 31-param subtractive/FM synth could not perceptually match a real gong
  hit (CEM plateaued ~50% reward; output sounded like a low drone). A modal bank fitted directly
  to the recording captures inharmonic partial frequencies/decays and sounds much closer.
- **Fit** (`tools/modal_gong.py`): assumes `--strike` time (0.56 s for
  `~/Downloads/top-gun-gong.wav`; the clip is a full mix with the gong hit embedded at 0.56 s).
  FFT peak-picks over 20–6 kHz in `[strike+0.04, strike+0.48]`, estimates per-mode decay via
  early/late window amplitude ratios (clamped tau 0.15–3.5 s), fits complex amplitudes at the
  strike anchor with `np.linalg.lstsq` for mono/L/R, and derives shared complex-oscillator
  stereo gains (`gIm/gRe` from ref a/b). Writes `ModalGong.source/{plugin.blood,shim.c,
  package.blood,Info.plist,build.sh,modal_fit.json}` and builds `ModalGong.clap`.
- **DSP** (`plugin.blood`): 64 modes × 4 voices, complex rotation recurrence
  `(re,im) *= (cw,sw)` with decay folded into `cw/sw` at note-on, precomputed per-note frequency
  stretch (`Inharmony`), brightness tilt, decay scale; stereo via `gIm*im+gRe*re`; noise
  strike/air layers (high-passed difference noise), global SVF LP tone filter + tanh drive +
  Width; state `@repr(C) @derive(Copy)` arrays `re/im/cw/sw: [f32; 256]`; C state bytes 16384.
  15 params: Volume, Tune, Inharmony, Brightness, Decay, Attack, Release, Tone, Resonance,
  Drive, Strike, Strike Decay, Air, Air Decay, Width. Root D2 (73.416 Hz). CPU is tiny (~44 ms
  to render 10 s offline with 1 voice). Defaults: Strike=0 and Air=0 (no white hiss; the modal
  bank + attack envelope carries the strike); when raised, noise is one-pole low-passed
  (~2.2 kHz at 48 kHz), not the earlier difference high-pass. Tone default 0.80 (~6.9 kHz LP).
- **Shim** (`tools/modal_shim.c.in`): adapted from SoundMatch shim; exports `mg_*`, state magic
  `MGP1` + 15 doubles, `MGDF` default marker, preset-load accepts `MGP1`; note-off passes key
  (`mg_note_off(state,key)`) for per-voice release. `module` = display name.
- **Validation**: `cc -std=c11 -O2 -Ivendor/clap/include tests/modal_host.c -ldl -o /tmp/modal_host`
  then `/tmp/modal_host .../ModalGong.clap/Contents/MacOS/ModalGong` (24 checks: audio,
  stereo, hold, note-off damping, params, state MGP1, preset-load) + `clap-validator`
  (35/44, 0 failed). Preview: `~/Documents/SoundMatch/modal-gong-preview.wav` (rendered by
  clap host at key 38). Installed `ModalGong.clap` locally and on `glenn-macm2pro`.
- **Tool caveat**: target window is only ~0.44 s; decays are estimated from early/late ratio
  and extrapolated. A clean isolated hit and multi-window nonlinear fit would improve further.
- **GUI** (`tools/modal_gui.m/.h` + `assets/modal_gong_hero.png/.jpg`): `clap.gui` Cocoa
  extension (`CLAP_WINDOW_API_COCOA`, supports both embedded via `set_parent(NSView*)` for
  Bitwig and floating NSWindow for CLAP Harness). Embedded view is a custom `MGView` drawing
  the 2x ray-traced hero image (2080×1320 JPEG embedded as `hero_image.h`), 15 custom knobs
  (3×5 grid; drag vertically, double-click reset), and a TEST · STRIKE D2 button (clicking the
  gong also strikes). Knob values format like real units in `format_param_value`. `gui.m` is
  compiled with `cc -fobjc-arc` and linked with `-framework Cocoa -framework QuartzCore
  -framework CoreGraphics`; `hero_image.h` is generated from the JPEG asset by
  `tools/modal_gong.py`. Hero image generated by `tools/make_gong_hero.py` (numpy ray tracer:
  tilted hammered bronze disc, normal/albedo maps, environment reflections, softboxes, bloom,
  particles; save 2x for Retina).
- **GUI/shim threading**: `mg_plugin_t.params` is `_Atomic double[MG_N_PARAMS]` (helpers
  `mg_param_get/set`, snapshot before `mg_set_params`); GUI callbacks run on main thread and
  update params atomically, call host params `rescan(VALUES|TEXT)` + `request_flush` +
  `request_process`. Test button sets atomic `pending_test_key=38`/vel; `mg_render_segment`
  consumes it on the audio thread and calls `mg_note_on`. `gui.m` polls params every 50 ms to
  reflect host automation/preset changes and animates a test pulse. Destroy GUI before plugin
  destroy; `mg_plugin_destroy` also guards. Avoid ObjC method name collisions with C shim
  functions: CLAP vtable callbacks are prefixed `mg_pgui_*` while backend C API is `mg_gui_*`.
- **CLAP Harness GUI hosting** (`harness/host_engine.c` + `main.blood`): host implements
  `clap_host_gui_t` in `host_get_extension`; `g_gui_ext` fetched on open; `hx_gui_supported()`,
  `hx_gui_shown()`, `hx_gui_toggle()` create floating cocoa GUI (`create(api,true)`), show/hide,
  destroy on close/open. Harness UI has a **Plugin UI** button (Primary; disabled unless plugin
  exposes GUI); `Msg.TogglePluginGui`; `Tick` syncs `gui_open` with `hx_gui_shown()`; host
  rescan callback updates harness's own parameter knobs when plugin GUI changes params. Tested
  both floating in CLAP Harness and embedded via a Cocoa test host (`/tmp/embed_host.m`).

## Orchestral Chimes plugin (tools/modal_chimes.py, tools/chimes_gui.m)

- **Synth**: tubular-bell modal synth in
  `~/Documents/SoundMatch/OrchestralChimes.source`, bundle `OrchestralChimes.clap`, id
  `com.soundmatch.orchestral-chimes`; installed local + remote. Generator
  `tools/modal_chimes.py` writes `plugin.blood` + `modes.json` and reuses
  `tools/modal_shim.c.in` compiled with `-DMG_NO_GUI` (no gui.m, no clap.gui extension).
- **Modes** (20 total = 10 bending pairs): free-free beam roots β ∈ {4.7300, 7.8532, 10.9956,
  14.1372, 17.2788, 20.4204, 23.5619, 26.7035, 29.8451, 32.9867}; ratios = (β/β1)² ≈ 1,
  2.756, 5.404, 8.933, 13.344, 18.64, 24.81, 31.87, 39.84, 48.71; base amps [1,.45,.28,.19,
  .13,.085,.055,.036,.024,.016]; taus [3.2,2.2,1.4,.85,.52,.32,.20,.13,.085,.060]s. Each pair
  has main amp×0.72 and partner amp×0.26 (partner level scaled by Shimmer=0.20+0.65p; detune
  ±(0.0011+0.00025n)/2 × (0.15+1.7p); partner tau×0.86; small partner phases). Fundamental
  pan centered; upper pairs spread ±.
- **DSP** (`tools/modal_chimes.py` Blood template): 8 voices × 20 complex-oscillator modes
  (total 160, state 16384 bytes); per-note freq f = midi_hz(key)·tune·ratio^stretch
  ·(1+detune), ratio^stretch = fast_exp2(MODE_OCT·stretch); tau_pitch =
  exp2(log2(261.6256/f0)·0.45) clamp 0.45–1.8; high modes (oct>2) decay × Clang
  (0.35–2.8); lowpass SVF (fixed k=1) + tanh drive; width via per-mode equal-power gl/gr
  computed at note-on; low-passed noise burst (16 ms, Mallet Tone one-pole α 0.15–0.85);
  velocity gain 1.3 exponent + high-mode brightness exponent 1.7. 14 params: Volume, Tune,
  Brightness, Decay, Release, Attack, Strike, Mallet Tone, Shimmer, Stretch, Tone, Drive,
  Width, Clang. MODAL_GAIN=0.30 (single C4 peak ~0.56; 7-note arpeggio peak ~0.8). Defaults
  in `PARAM_DEFAULTS`.
- **GUI**: `tools/chimes_gui.m` (copied as `gui.m`) reuses `modal_gui.h` C API; default
  generator build embeds `assets/chimes_hero.jpg` (2x 2080×1320) into `hero_image.h`, compiles
  `gui.m -fobjc-arc`, links Cocoa/QuartzCore/CoreGraphics (`--no-gui` still supported via
  `-DMG_NO_GUI`). 14 knobs in 3×5 grid (last cell = small 3-tube emblem "FREESTANDING CHIMES");
  value formatters for all chimes params (Mallet Tone displays one-pole LP cutoff Hz, etc.).
  TEST button strikes C4 (MIDI 60); clicking a tube maps x in 121..466 logical to chromatic
  C4–F5. Pulse ripples draw at the gavel contact screen point (283,182).
- **Hero image** (`tools/make_chimes_hero.py`, `assets/chimes_hero.png/.jpg`): numpy ray tracer
  with bounding-sphere ROI per primitive (~2 s). 18 brass tubes (radius .0235, top .925, lengths
  0.80·sqrt(261.6/f)), dark wooden frame with brass strips/finials, casters, reflective stage
  floor streaks, low studio panels in env_map so vertical tubes get bright vertical highlights.
  Mallet is a **very small judge's gavel**: turned wooden barrel head (len .086, r .027, end
  rings, brass center band) striking the very top rim of tube 8 (contact y .920), slim short
  handle (len .18, r .0105, collars + butt knob) angled down-right/front (dvec=(.68,−.58,.45),
  hdir=(-dvec.z,0,dvec.x)); contact screen ~ (283,182). Wood/frame diffuse & dielectric spec
  scaled down for dark mahogany; gavel intentionally tiny vs chime lengths.
- **Validation**: `tests/modal_host.c` uses plugin param count dynamically (works for 14/15
  params; note-off wait 600 blocks); all checks pass; `clap-validator` 35/44 0 failed. Previews
  `chimes-c4.wav`, `chimes-preview.wav` in `~/Documents/SoundMatch`. UI verified in CLAP Harness
  floating window; embedded path uses same `MGView` as ModalGong.

## Handbell Choir plugin (tools/modal_handbell.py, tools/handbell_gui.m)

- **Sound**: modal table fitted directly to the user-supplied C5 handbell reference
  `~/Downloads/KeyboardPlay.net 2026-12-26.mp3` (single strike at ~2.11 s, ~5 s ring). Analysis
  found dominant partials at 3× (1570 Hz), 1× (523 Hz), 2× (1046 Hz), a strong fast attack
  cluster at 1.77–2.03× (937/977/1031 Hz etc. sidebands), and quiet inharmonic uppers
  (3.77, 4.0, 4.72, 5.69, 6.0, 7.03, 8.38, 9.64, 9.87, 10.89×) plus fast-decaying bright
  modes 11.49–28.14×; split doublets up to 18 Hz apart. Table in `build_modes()` has 30 rows:
  `(ratio, amp, tau, split, partner_ratio, partner_phase01, partner_tau_mult)`. Frequencies
  are base ratios only — `MODE_DETUNE` (±split/2) is applied once in `note_on`
  (`f = f0*ratio*(1+detune*shimmer_scale)`); earlier builds double-applied split via ratio
  too. Default Shimmer .5 gives `shimmer_scale=1.0`, `partner_weight=1.0` (exact reference
  doublets); `partner_weight = .25+1.50p`, `shimmer_scale=.35+1.30p`. MODAL_GAIN .30.
  Strike noise: short contact click + rubber thock (`prev_noise` mallet LP → `prev_noise_slow`
  LP2; `prev_noise_raw` slow average α .12 gives `hp=nf-slow`; `(lp2*.45+hp*1.25)*strike`,
  tau .010 s). Defaults: Volume .5, Tune .5, Bright .5, Decay .5, Release .72, Attack .35,
  Strike .32, Mallet Tone .50, Shimmer .50, Tone .95, Drive .05, Width .5, Swing Rate .5,
  Swing Depth .30, Tone Sweep .35, Doppler .25, Phase .25, Room .18. C5 dry-check bands
  (400–800/800–1200/1200–2000/2000–3000/3000–5000/5000–8000/8000–16000 Hz): attack
  ~[17,30,47,2,1,1,2]% vs ref [15,35,45,2,0.4,0.8,1.7]; early [20,7,68,1,2,1,0] vs
  [21,11,65,1,1.7,0.3,0]; late [66,6,27,0.4,0,0,0] vs [64,8,28,1,0,0,0]; centroids
  ~1434/1380/822 vs ref 1431/1374/873 (attack/early/late). With gentle default swing the C5
  attack bands are [20.5,29.9,43.8,1.9,0.9,1.0,2.0]%, centroid 1434. Reference C5 preview
  saved as `~/Documents/SoundMatch/handbell-c5.wav`.
- **Gyratory swing DSP**: per-voice `swing_ph` phase starts 0 on note-on; Swing Rate =
  map_log(.15..2.5Hz) (default .5→0.61Hz); swing phase gives sw_s/sw_c; projection
  `proj=.5+.5*cos`; `dir_gain=1-swing_depth*(1-proj)` tremolo; per-mode gain
  `1 - (1-proj)*hi_mod*MODE_BEAM[k]` where hi_mod=swing_depth*(.25+1.1*ToneSweep); stereo
  swirl pan `pan_sw=swing_depth*.32*sin*min(width,1)` (L* (1+pan), R*(1-pan)); Doppler
  `dop=1+dop_amt*sin` with dop_amt=Doppler*swing_depth*.012 (default ±.0023 = ±4 cents), applied
  by recomputing mode rotation `cw/sw` every 16 samples (`w[k]*dop`); phase/chorus modulation
  adds `pm = pm_amt*MODE_BEAM[k]*cos(swing_ph+MODE_PMOFF[k])*swing_inc` to the rotation
  increment (pm_amt=Phase*swing_depth*.35 cycles). Room: stereo cross-feedback delayed
  lines (4096-sample buffers each, base delays 23ms/31ms clamped, delay lengths modulated
  ±1.1ms*swing_depth by global room_ph; one-pole damping .32; room_mix=Room*.70, fb=.36+.16*Room)
  inserted after global SVF tone filter before drive.
- **Params (18)**: Volume, Tune, Brightness, Decay, Release, Attack, Strike, Mallet Tone,
  Shimmer, Tone, Drive, Width, Swing Rate, Swing Depth, Tone Sweep, Doppler, Phase, Room.
  State bytes 65536 (room buffers). Shim `-DMG_NO_GUI` supported for testing; default build
  compiles `gui.m`.
- **UI** (`tools/handbell_gui.m`, hero `tools/make_handbell_hero.py` → `assets/handbell_hero.
  png/.jpg`): 3×6 compact knob grid (18 knobs, radius 23, row spacing 72, top 92); value
  formatters incl. Doppler ±cents (depends on Swing Depth), Phase ±degrees, Swing Rate Hz, Room
  %. Title "HANDBELL CHOIR" / "GYRATORY SWING SYNTHESIZER". Test button + clicking bell strike
  C4; pulse draws two tilted elliptical golden swirl rings around bell. Hero raytracer: bronze
  bell profile R(y)=analytic (flared lip, waist, shoulder, crown) via vectorized SDF sphere
  trace; mouth is genuinely hollow: rays entering the mouth skip the outer shell, a rim
  annulus renders lip wall thickness `WALL=.044`, and a separate inner-shell march (step .03
  local along ray to interior profile `R_i(y) = (R_o(y)-WALL)*top_cap`, cap closes cavity
  smoothly at y≈.972) shades the curved bronze interior with depth AO. Clapper is a thick
  small (~1 inch) matte-black rubber disk (`M_RUBBER`, sharp-edged rounded-cylinder SDF
  r=.105, half-height .030, rounding .0015, centered local y=.155, plane perpendicular to
  handle/local Y, base albedo .0035, rough .78–.86) with a thin metal stem up to inner crown.
  Large turned handle: bronze crown boss + neck + bead torus rings + top ferrule + cap ring +
  pommel, and a big leather-wrapped barrel grip (capsule+ellipsoid SDF union, radius ~.096–.132
  local, y≈1.11–1.68) with spiral wrap seam/grain and dark leather albedo. Foreground `toned`
  is stored linear (not gamma-encoded) before the global tone-map+gamma pass — earlier code
  double-gamma'd foreground and made dark materials pale. Golden PIL swirl arcs, warm front env
  panel; renders 2x in ~5s (~2.1M px ROI). Installed local+remote; previews `handbell-c4.wav`,
  `handbell-preview.wav`; modal_host ALL PASS, clap-validator 35/44.

## CLAP Harness app (harness/ package)

- **Architecture**: Blood UI (`harness/main.blood`, `pkg/ui`) + a C host engine (`harness/host_engine.c`)
  linked into the same executable via `ffi: Ffi { symbols: ["hx_*"], common: Link { c_sources:
  ["host_engine.c"], include_dirs: ["."] }, macos: Link { frameworks: ["AudioToolbox", "CoreAudio",
  "CoreFoundation", "Foundation"] } }`. Blood calls the `hx_*` C ABI under `provide { Hx, ... }`
  (Hx is an `extern service` declared in `harness/main.blood`); no Blood code runs on the audio
  thread. Register the package in workspace.blood as a member (`"harness"`); build with
  `blood build clap_harness.main -o clap_harness`.
- **CLAP headers for the C source**: `Link.include_dirs` is confined to the package directory, so
  `vendor/clap/include/clap` is copied to `harness/clap/` (`#include "clap/clap.h"` resolves from
  the source file's directory). Keep the two copies in sync when upgrading CLAP.
- **Engine details**: single global library (dlopen + `clap_entry.init/get_factory`) and single
  open plugin instance; host extensions implemented: params (rescan/clear/request_flush),
  state (mark_dirty), latency/tail (changed), note-ports, audio-ports, thread-check
  (`_Thread_local bool t_audio_thread`); host callbacks request_restart/request_callback are
  handled in `hx_poll()` on the UI thread (`hx_poll` reactivates the plugin and restarts the
  audio queue). `AudioQueue` 48 kHz stereo float32, 3 × 512-frame buffers; callback runs
  `plugin->process` under `g_plugin_lock` with events popped from a mutex-protected queue
  (note on/off, param value) converted to `clap_event_note_t` or `clap_event_midi_t` depending on
  the port's `supported_dialects`, and `clap_event_param_value_t`. Input audio ports receive a
  quiet 220 Hz sine test tone. Output supports up to `HX_MAX_PORTS=8` ports (first port's two
  channels are interleaved to AudioQueue; extra channels share a scratch buffer). Buffer
  capacity is 4096 frames; params capped at 512; events 64/block.
- **C gotchas**: C11 has no `atomic_float` typedef (`_Atomic float` works); declare forward
  prototypes (`hx_close`) before use; `-fvisibility=hidden` on `c_sources` is fine because the
  executable's own objects resolve the symbols internally.
- **Blood UI**: knobs are custom: `v.col` → `v.stack` → `v.canvas` (`ui.canvas.Ctx.tri_solid` fan
  for the knob body, `arc` rim, `ring` value track/fill, `line` pointer) + `v.on_drag` mapping
  `(ev.x - ev.rect.x) / ev.rect.w` to a 0..1 ratio (same pattern as `ui.kit.slider`; real mouse
  drags work, AX `click at` via System Events does not trigger drag Start). Canvas limits per
  canvas: 256 strokes, 128 triangles, 128 tris/32 triangles per knob. `ui.kit.switch` has
  padding `left 16, right size.w + 32`, so in a row after `v.space()` give it a fixed-width
  parent of ~176 pt or its label truncates to "Hold...". `ui.kit.slider`/`ui.kit.meter` work
  directly. Use `v.key(ui.KeyIn.Char { ch: 'a' }, ui.Mods {}, Msg.NoteDown(60))` for computer
  keyboard shortcuts (uppercase folds to lowercase in the UI engine).
- **Scanning**: Blood uses `std.sys.Fs.list` recursively (depth-limited) on
  `~/Library/Audio/Plug-Ins/CLAP`, `/Library/Audio/Plug-Ins/CLAP`, `CLAP_PATH`, and
  `~/Documents/SoundMatch` (depth 4 reaches `.source/dist/*.clap`). `CLAP_HARNESS_PLUGIN` preloads
  a bundle at launch (if the env path differs from the scanned copy it is appended to the list).
  `open_bundle_path` resolves a bundle dir or executable file in C (`Contents/MacOS/<stem>`, then
  any regular file), stores `g_bundle_path` for `clap_entry.init(plugin_path)`.
- **State**: Save/Load state writes `~/Documents/SoundMatch/clap_harness_state.bin` via the
  plugin's `clap.state` extension; on load the engine re-reads `params.get_value` and Blood
  refreshes knobs. After `state.load` the plugin may call host-params `rescan`, which sets
  `g_params_dirty` and makes the UI re-fetch params on the next tick.
- **Meter/tick**: level is `hx_level()` = peak since last call (atomic exchange), decayed in the
  UI tick (`Msg.Tick` scheduled every 50 ms; first tick is armed at the end of any `on` turn
  because `ui.app.run` has no initial message).
- `blood lint harness` is clean (0 findings); tests in `harness/harness_tests.blood` cover pure
  helpers only (engine needs a real audio device/plugin).

## App bundles and icons

- Icons: `tools/make_icons.py` draws 2048px supersampled masters with Pillow/numpy and builds
  `.icns` via `iconutil -c icns` (10 iconset sizes) into `assets/icons/{SoundMatch,
  CLAPHarness}.icns` plus `_1024.png` previews. Re-run only when editing artwork.
- `tools/package_apps.sh [soundmatch_bin] [clap_harness_bin]` creates `SoundMatch.app` and
  `CLAP Harness.app` at the repo root (Info.plist with `CFBundleIconFile=AppIcon`, PkgInfo,
  AppIcon.icns, copied binaries). `SoundMatch.app/Contents/Resources/` also carries
  `src/synth.blood` and `vendor/clap/include`. `tools/build_apps.sh` builds both binaries and
  packages them. `.app` bundles and loose binaries are gitignored build outputs.
- **Finder-launch requirements**: double-clicked apps get cwd `/` and a minimal PATH. `paths.blood`
  therefore also checks `$self_dir/../Resources/src/synth.blood`, `$self_dir/../../../src/synth.blood`
  (and the same for `vendor/clap/include`) and `~/.local/bin/blood`, `~/.blood/bin/blood` before
  falling back to `which blood`. Verified: launching `SoundMatch.app/Contents/MacOS/soundmatch`
  from `/` with `PATH=/usr/bin:/bin:/usr/sbin:/sbin` trained and exported a plugin successfully.
- `qlmanage -t` hung when rendering app thumbnails in this session; `iconutil`, `plutil -lint`,
  and a Finder window screenshot confirmed the bundles/icons.


## ScoreToDAW app (scoretodaw/ package)

- **Layout**: `scoretodaw/main.blood` (pkg/ui desktop UI), `scoretodaw/cli.blood` (headless
  `blood run --release scoretodaw.cli.main -- --out FILE [--model NAME] [--url URL] PAGES...`),
  `scoretodaw/ollama.blood` (JSON schema structs, prompt, request builder, response parsing),
  `scoretodaw/project.blood` (DAWproject builder + report), `scoretodaw/pages.blood` (image
  validation, page hints, order verification, default output path), `scoretodaw/analysis_tests.blood`.
  Workspace member `"scoretodaw"`; deps ui, ui.app, ui.desktop (allow_ffi); no own FFI.
- **Binary name conflict**: the package directory is `scoretodaw/`, so `blood build scoretodaw.main
  -o scoretodaw` fails with `native link failed ... errno 21` (EISDIR: the directory exists at
  root). Build `-o scoretodaw_app`; `tools/package_apps.sh` copies it into
  `ScoreToDAW.app/Contents/MacOS/scoretodaw` (executable name inside bundle is `scoretodaw`).
- **Ollama**: POST `<url>/api/chat` (`DEFAULT_URL = http://localhost:11434`,
  `DEFAULT_MODEL = deepseek-v4.1-flash:1214-cloud`) with
  `{"model":..,"stream":false,"format":"json","messages":[{"role":"user","content":..,
  "images":["<base64>"]}]}`. `std.enc.base64_str(bytes, std.enc.Base64.Standard)` encodes images
  (3 MB JPG → 3.9 MB base64 string; building the request str via pushes is fine). The cloud
  vision model took ~107 s per page and returned clean JSON (message.content); outer response
  has unknown keys (`thinking`, `eval_count`) skipped by `@derive(std.Json)`. CLI uses
  `/usr/bin/curl --data-binary @req.json` via `Process.run_status`; GUI writes `req_<i>.json`,
  `run_<i>.sh` and spawns `/bin/sh run_<i>.sh` detached (spawn_io + detach, same as afplay),
  polling `exit_<i>.txt` every 400 ms in `Msg.Tick` (UI stays responsive). Cancel just ignores
  the detached curl.
- **JSON decode quirks**: `@derive(std.Json)` structs skip unknown keys and fill declared
  defaults; missing fields need defaults (use `= ""`, `= []`, `= .None`, `= 0.0`, `= false`);
  `null` requires `Option<T>` (model emits null for `tempo_bpm`, `page_number`, `lyric`).
  `Result<T, E>` error type must be an owning struct/enum (not `str`): `OllamaError { message }`.
  `@derive(std.Show)` on error struct for display. Prompt asks for `tempo_bpm` as a number with
  estimate; fallback `estimate_tempo_bpm(marking, 84)`.
- **Multi-page context**: prompt for page index k>0 includes measures/beats so far and the
  previous title/key/time signature; model continues absolute measure numbering. Builder
  also detects page-local numbering (first measure ≤ 2 and max ≤ offset+page measures → shift by
  measures before) and `page_measure_count` defaults to max measure seen or 4. Time table
  `starts[m]` built from initial signature + `time_signature_changes` (beat = starts[m] +
  beat). Tempo/time-sig changes become `TempoAutomation`/`TimeSignatureAutomation` (`Target
  parameter="idTempo/idSig"` + `RealPoint`/`TimeSignaturePoint`).
- **DAWproject 1.0**: ZIP with `project.xml` + `metadata.xml` + `plugins/*.clap-preset` (zip via
  `/usr/bin/zip -q -X -r out project.xml metadata.xml plugins` with `in_dir(job_dir)`; `-r` is
  required or Info-ZIP stores only the `plugins/` directory entry; remove existing out first).
  Element order matters for Project.xsd: Project → Application, Transport (Tempo, TimeSignature),
  Structure, Arrangement, Scenes; Arrangement → Lanes, Markers, TempoAutomation,
  TimeSignatureAutomation; Channel → Devices, Mute, Pan, Volume; Track → Channel. `Note` has no
  id/name. Master Track + Channel role="master"; part tracks `contentType="notes"` with `Channel
  destination="<master channel id>" role="regular"` + `<Devices><ClapPlugin ...>` + Mute/Pan/Volume;
  arrangement `<Lanes timeUnit="beats">` containing per-
  track `<Lanes track="id">` → `<Clips>` → `<Clip time="0.0" duration=... playStart="0.0"
  contentTimeUnit="beats">` → `<Notes>` with absolute beats; empty master Lanes+Clips; markers
  sorted by time with name/comment/color. Validate generated XML with
  `xmllint --noout --schema /Users/glenn/src/github.com/bitwig/dawproject/Project.xsd project.xml`
  (and MetaData.xsd); tests do this. Note `Note` keys 0..127, times/durations finite & positive.
- **Instruments in Bitwig**: importing a DAWproject with no `<Devices>` gives empty silent tracks.
  Decompiled `ApiDawProjectImporter` (in `~/Bitwig Studio.app/Contents/Java/bitwig.jar` on
  `glenn-macm2pro`) shows `importDevice` handles only ClapPlugin/Vst3Plugin/Vst2Plugin and a few
  builtins (Equalizer, Limiter, Compressor, NoiseGate); `<BuiltinDevice>`/Polysynth are ignored.
  `createClapPlugin` returns null unless both `deviceID` and `<State path="...">` are present, and
  Bitwig loads the copied `.clap-preset` file via the container above (magic `"clap"` + BE u32
  ID length + plugin ID + raw `clap.state.load` payload; `SMDF` keeps defaults). Builder maps
  Melody/voice/lead parts → `com.soundmatch.bell-wav` ("SoundMatch Bell") and other parts
  (Piano RH/LH etc.) → `com.soundmatch.pluck-wav` ("SoundMatch Pluck"), emitting
  `<Devices><ClapPlugin deviceID="..." deviceName="..." deviceRole="instrument" loaded="true"
  id=".." name="..."><Parameters/><Enabled .../><State path="plugins/scoretodaw-track-N-slug.clap-preset"/>
  </ClapPlugin></Devices>` and `BuiltProject.preset_files` (binary `Vec<u8>` written with
  `std.sys.Fs.write` to `<job_dir>/plugins/` before zipping). Both installed plugins implement
  `clap.state.load` `SMDF` + `clap.preset-load/2`; rebuild `.source` shims + reinstall with
  `tools/install_plugin.sh` if regenerating.
- **CLI caching**: `--json-dir DIR` saves each page's raw analysis JSON as `page_N.json` and
  reuses it on later runs instead of calling Ollama (`--out FILE --model NAME --url URL`).
- **UI**: `v.field(key, label, value, ui.FieldSpec { w: .Fixed(..), h: .Fixed(32.0) }, { move val
  => Msg.X(val) })` works for editable str fields when Msg has `str` variants (enum with str is
  Clone+Storable). Page list reorder uses `s.pages.swap(i, j)`; remove uses
  `try { s.pages.remove(i)?; true } catch { NotFound { .. } => false }`. `Vec<PageItem>` from
  pages.blood; `v.row_ix` rows with ui.kit Ghost buttons for ↑/↓/✕. Env preload
  `SCORETODAW_PAGES` (colon list), `SCORETODAW_OUT`, `SCORETODAW_MODEL`, `SCORETODAW_URL` for
  UI testing. Lint 0 warnings (advice-only `needless_clone` passed-to-borrow notes remain).
- **Cute icon**: `scoretodaw_icon()` in `tools/make_icons.py`: warm pink→coral→amber plate,
  smiling beamed eighth-note pair with blush/eyes/smile, staff lines, sparkles, heart.
  `tools/package_apps.sh` third arg / `tools/build_apps.sh` build `ScoreToDAW.app`
  (com.soundmatch.scoretodaw, executable `scoretodaw`).
- **Result**: `~/Downloads/mary-did-you-know.dawproject` generated from the 5
  `~/Downloads/mary-did-you-know-page-*.jpg` photos with deepseek-v4.1-flash:1214-cloud.

## Linux port (verified on glenn-OMEN-875, Linux Mint 22.3 / Ubuntu 24.04 x86-64)

- **Toolchain**: remote has Blood 0.0.24 at `~/.local/bin/blood` (non-interactive ssh needs
  `export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"`), GCC 13 / Clang, Python 3.12 with
  numpy, `libasound2-dev`, `ffmpeg`, `xvfb-run`, `xmllint`, `zip`, `curl`. `clap-validator`
  installed remotely via `cargo install --git https://github.com/free-audio/clap-validator
  --locked` (`~/.cargo/bin`). Local macOS Blood was 0.0.23 during early work, 0.0.24/0.0.25
  later; tests pass on 0.0.24 (remote) and 0.0.25 (local).
- **Sync**: `rsync -az --delete --exclude '.git' --exclude '*.app' --exclude '/soundmatch'
  --exclude '/clap_harness' --exclude '/scoretodaw_app' --exclude '__pycache__' --exclude
  '*.o' --exclude '*.a' ~/src/learn-clap-blood/rl-clap/ glenn-OMEN-875:src/learn-clap-blood/`.
- **Plugin output layout**: macOS `.clap` is a bundle directory
  (`Foo.clap/Contents/MacOS/Foo`); Linux `.clap` is a shared object file (`dist/Foo.clap`,
  built `-fPIC`, linked `cc -shared -Wl,--whole-archive lib*.a -Wl,--no-whole-archive shim.o
  -lm -ldl -lpthread`; `clap_entry` resolves directly via `dlopen`). All four plugin types
  (SoundMatch-generated, ModalGong, Chimes, Handbell) pass `clap_host`/`modal_host` and
  `clap-validator` 35/44 0 failed on Linux. `blood test -k soundmatch` (22), `-k scoretodaw`
  (5), `-k clap_harness` (2) all pass on Linux (0.0.24); same on local macOS (0.0.25).
- **SoundMatch codegen** (`src/codegen.blood`): generated `build.sh` detects `uname -s`:
  Darwin keeps the bundle/`-dynamiclib` route; Linux uses `-fPIC` shim + `cc -shared
  -Wl,--whole-archive ... -o dist/<Name>.clap`. `codegen_tests.blood` asserts `res.bundle`
  exists (works for dir or file). `src/io.blood` non-WAV conversion tries `/usr/bin/afconvert`
  then `ffmpeg -i ... -ac 1 -c:a pcm_s16le`; playback picks `/usr/bin/afplay`, then
  `/usr/bin/pw-play`, `/usr/bin/ffplay`, else `aplay` (`play_file` now needs `std.sys.Fs`).
  Verified Linux MP3 target load (`KeyboardPlay` ref) via `train_cli` + export.
- **Modal generators** (`tools/modal_gong.py`, `modal_chimes.py`, `modal_handbell.py`):
  build templates are platform-aware (`uname -s` Darwin/Linux branches; Linux always compiles
  shim with `-DMG_NO_GUI`, skips gui.m/Cocoa frameworks). `modal_gong.py` gained `--no-gui`.
  Generators detect `sys.platform.startswith("linux")` and force effective `no_gui` (print a
  notice); GUI copy/heros skipped on Linux. Generated build.sh has both branches so a source
  project can be moved across OSes.
- **Validation/install scripts**: `tools/validate_plugin.sh` (SoundMatch) and new
  `tools/validate_modal.sh` (modal) accept either a macOS bundle dir or Linux `.clap` file,
  compile hosts with `-lm -ldl`, and run `clap-validator` if present. `tools/install_plugin.sh`
  picks `~/Library/Audio/Plug-Ins/CLAP` on Darwin and `~/.clap` on Linux (remote scp arg stays
  macOS).
- **CLAP Harness host engine** (`harness/host_engine.c`): refactored plugin processing into
  `hx_render_block(float*, frames)`; macOS keeps AudioQueue callback; Linux uses ALSA
  (`snd_pcm_open("default")`, `snd_pcm_set_params(FLOAT_LE, RW_INTERLEAVED, 2, rate, 1,
  50000us)`, pthread loop writing 512-frame stereo floats, `snd_pcm_recover` on error, stop via
  `g_audio_stop` + join/close). `harness/package.blood` adds `linux: Link { libs: ["asound"] }`.
  `hx_gui_supported/toggle` are Apple-only (return 0/-1 on Linux; host GUI is Cocoa).
  Plugin scan adds `~/.clap`, `/usr/lib/clap`, `/usr/local/lib/clap`. `host_engine.c` uses
  `nanosleep` (not `usleep`, hidden by `_POSIX_C_SOURCE 200809L`). Smoke-tested on Linux with
  `ALSA_CONFIG_PATH` null PCM: loads Handbell plugin, starts audio, note peak 0.584, 0 errors.
- **Linux desktop UI caveat**: `blood build soundmatch.main`, `clap_harness.main`, and
  `scoretodaw.main` all compile on Linux, but `pkg/ui` Linux runtime requires wgpu-native v29
  headers/libs ("built without the wgpu-native v29 renderer"); desktop apps remain macOS-first
  and were not GUI-run on Linux. `~/.clap` already exists on the remote box (Dexed, u-he).
- **README updated**: platform support table, Linux requirements/headless plugin builds,
  ffmpeg/pw-play/ffplay fallbacks, validate_modal.sh/install paths, Blood 0.0.24/0.0.25 noted.

## Linux Blood pkg/ui plugin GUI (modal Gong/Chimes/Handbell)

- **Architecture**: Linux modal CLAP GUI is a Blood `pkg/ui` helper executable
  (`modal_gui_linux/main.blood`, new workspace member `modal_gui_linux`) launched by the plugin
  C shim (`tools/modal_gui_linux.c`). It is not linked into the plugin; the plugin finds the
  sibling `<Name>-gui` and `<Name>.rgba` next to `<Name>.clap` via `dladdr`. The shim's `clap.gui`
  backend (`mg_pgui_*` in `modal_shim.c.in`, now API-aware for Cocoa on Apple vs X11/Wayland on
  Linux) passes the host's X11 parent XID to the helper via `BLOOD_UI_X11_PARENT`; patched
  `pkg/ui/linux/x11_linux.c` creates the window as a child of that XID and sets `_XEMBED_INFO`
  (XEmbed), or opens a normal floating window when unset. Wayland plugin GUI is floating-only.
- **pkg/ui patches**: `x11_linux.c` parses `BLOOD_UI_X11_PARENT=<XID>` in `x11_create_window`
  and sets `_XEMBED_INFO`; `pkg/ui/linux/shaders_wgsl.h` keeps C23 `#embed` for Clang 19+ but
  includes checked-in `shaders_wgsl_fallback.inc` (comma-separated bytes + 0) for Clang 18
  (remote clang is 18.1.3, so this was required to build wgpu_linux.c; verified against wgpu
  native v29.0.1.1 Linux release in `~/.local/wgpu-native` with `BLOOD_CC=~/.local/bin/wgpu-cc`).
- **Helper UI** (`modal_gui_linux/main.blood`): reads `MODAL_GUI_NPARAMS` (14 chimes/15 gong/
  18 handbell), `MODAL_GUI_DIR`, optional `MODAL_GUI_HERO` raw 1040×660 RGBA; custom Runner loop
  uploads the hero via `ui.WindowHost.image` on `Runner.window_handle`, draws 3-column knob grid
  (custom `paint_knob` canvas) with Cocoa-equivalent value formatters, artwork click + TEST
  button (D2 for gong, C4 otherwise), poll `state.txt` every 50 ms. Layout ~matches Cocoa
  1040×660 (left hero/title, right 448×592 panel, squircle dark panel, gold accent).
- **IPC**: shim poller pthread reads `${dir}/event.txt` (`<seq> P <idx> <val>` or
  `<seq> T <key> <vel>`) → `set_param`/`test_note` callbacks + host rescan/flush/request_process;
  writes `${dir}/state.txt` (`ack_seq\n<space floats>`) so host automation/state loads update the
  helper; helper tracks pending_seq and only applies state when ack >= pending. Hide kills the
  helper (respawn on next show); destroy stops poller/helper and removes temp dir; unexpected
  helper exit calls `closed` callback.
- **Generators**: `tools/modal_linux_gui.py:prepare_linux_gui` builds
  `modal_gui_linux.main` (auto-detects `~/.local/bin/wgpu-cc` if `BLOOD_CC` unset) into
  `<proj>/gui_helper`, copies `hero.rgba` (from checked-in `assets/*_hero.rgba`, generated from
  jpg with Pillow) and `tools/modal_gui_linux.c`. On Linux without `--no-gui` it stages those;
  BUILD_TEMPLATE_GUI Linux branch links shim+modal_gui_linux.o without `-DMG_NO_GUI` and copies
  `dist/<Name>-gui` + `<Name>.rgba`; if helper build fails or --no-gui it falls back to the
  headless shim. Mac branch unchanged. `modal_gong.py` also gained `--no-gui`.
- **Install/validate**: `tools/install_plugin.sh` Linux copies `.clap` plus sibling `-gui` and
  `.rgba` into `~/.clap`. `tools/validate_modal_gui.sh` compiles `tests/gui_host_linux.c`
  (`-lX11 -lm -ldl`) and under `xvfb-run` creates a parent X11 window, calls
  `create/get_size/set_parent/show`, optionally xdotool-clicks Volume at (640,55), checks param
  IPC/host callbacks, hide/show/destroy. Verified on remote: `ALL CHECKS PASSED`, screenshots
  look like the Cocoa GUI for all 3 plugins; host param 0 changed 0.5→0.611111 with rescans=1,
  flush=1, proc=1; `modal_host` + `clap-validator` (35/44 0 failed) pass on Linux GUI plugins.
- **Linux GUI prerequisites (remote)**: wgpu-native v29.0.1.1 unpacked at
  `~/.local/wgpu-native/{include,lib}`; wrapper `~/.local/bin/wgpu-cc` executes
  `clang -DUI_LINUX_HAS_WGPU=1 -I"$prefix/include" -L"$prefix/lib" -Wl,-rpath,"$prefix/lib" "$@"`;
  raw hero assets `assets/*_hero.rgba` (2.7 MB each; 1040×660 RGBA); runtime needs Vulkan ICD
  (lvp_icd.json present on remote) and libwgpu_native.so via rpath/LD_LIBRARY_PATH.
