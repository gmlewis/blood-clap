# Handbell Choir

![Handbell Choir hero](../../assets/handbell_hero.jpg)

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

See also the note-monotonicity test: `blood run note_monotonic.main -- HandbellChoir`.
