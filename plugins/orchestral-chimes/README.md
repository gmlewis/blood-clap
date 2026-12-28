# Orchestral Chimes

![Orchestral Chimes hero](../../assets/chimes_hero.jpg)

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
  Validate with `tools/validate_modal.sh <bundle>`.

See also the note-monotonicity test: `blood run note_monotonic.main -- OrchestralChimes`.
