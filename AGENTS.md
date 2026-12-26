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
  with `clap-validator` (cargo) and a local C host harness under `tests/` if present.

### Blood syntax reminders learned while writing the probe

- No `let mut` (`let` is mutable); `;` optional; one statement per line; no `/* */`.
- Call a function-pointer field via a local (`let f = s.f; f(x)`), not `(s.f)(x)`.
- `str` has `.len()`; use `"$x ${expr}"`; `std.text.*`.
- `extern service` ops take `= "c_symbol"` suffix or `@c_symbol(...)` attribute; end each op
  with `;` if followed by another op (or just separate lines as shown).

## Blood packages used by this app

- `pkg/ui` + `pkg/ui/app` (`ui.app.run` / `ui.run`) for the native desktop window; `ui.desktop`
  (`ui.desktop.Host.Live` + `DesktopSys`) for native file dialogs.
- `pkg/audio`: WAV decode/encode (`audio.decode_wav_mono`, `audio.encode_wav_mono_*`,
  `audio.write_wav*`), FFT (`audio.fft_radix2_inplace`, `audio.hann_window`), oscillators
  (`PolyBlepOsc`, `OscShape`), filters (`CytomicSvf`, `LadderFilter`, `SvfMode`), etc.
- Desktop UI wiring in `main`: `provide { ui.WindowHost, ui.desktop.DesktopSys, std.sys.FsSys,
  ..., std.tasks.Tasks = std.tasks.PoolTasks } { provide { ui.desktop.Host.Live } { ... } }`.
  Manifest deps need `allow_ffi: true` for `ui`, `ui.app`, `ui.desktop`; `ui` also
  `allow_callbacks: ["blood_ui_live_relayout_cb"]`.
- Audio playback in the app: spawn `/usr/bin/afplay <file>` detached (macOS) via
  `std.sys.spawn_io` + `IoChild.detach`; no CoreAudio bindings exist in Blood packages.
- Other input formats (mp3/m4a/aiff/...): convert with macOS `/usr/bin/afconvert -f WAVE -d
  LEI16 ...` to a temp WAV, then decode with `audio.decode_wav_mono`.

## Project layout (SoundMatch)

- `src/target.blood` — load WAV (or convert) → mono f32 target at 48 kHz, normalized.
- `src/features.blood` — multi-resolution log-magnitude STFT features + reward.
- `src/synth.blood` — learned instrument architecture (single-voice synth: oscillators /
  FM / modal partials / noise / pitch & amp envelopes / SVF filter) + parameter mapping.
- `src/optimizer.blood` — cross-entropy-method policy search (sampled population, elite
  refit, exploration decay), deterministic with a seed; reports best reward per iteration.
- `src/codegen.blood` — writes the learned instrument as a CLAP plugin project: `plugin.blood`
  (synth + `@c_fn` exports), `shim.c` (clap_entry/factory/vtables/params/state allocation),
  `clap_min.h` (CLAP ABI subset), `build.sh` (blood staticlib → cc -dynamiclib -force_load →
  `Name.clap/Contents/MacOS/Name` + Info.plist).
- `src/main.blood` — desktop UI: load file, train (tick-driven via `ui.Cmds.after`), play
  target/result, export & build plugin.

## Commands

- `blood test` (inner loop; selects tests reached) ; final gate: `blood check`, `blood lint`.
- `blood build soundmatch.main -o soundmatch` (or `--dev`).
- Generated plugin build lives in `src/codegen.blood`'s `build.sh` (runs `blood build` from
  the generated package dir, linking against the installed `blood` on PATH).
