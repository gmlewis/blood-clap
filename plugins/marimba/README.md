# Marimba

![Marimba hero](../../assets/marimba_hero.jpg)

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

See also the note-monotonicity test: `blood run note_monotonic.main -- Marimba`.
