# Vibraphone

![Vibraphone hero](../../assets/vibraphone_hero.jpg)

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

See also the note-monotonicity test: `blood run note_monotonic.main -- Vibraphone`.
