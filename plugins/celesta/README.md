# Celesta

![Celesta hero](../../assets/celesta_hero.jpg)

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

See also the note-monotonicity test: `blood run note_monotonic.main -- Celesta`.
