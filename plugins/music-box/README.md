# Music Box

![Music Box hero](../../assets/musicbox_hero.jpg)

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

See also the note-monotonicity test: `blood run note_monotonic.main -- MusicBox`.
