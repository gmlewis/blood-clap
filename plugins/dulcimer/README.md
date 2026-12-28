# Dulcimer

![Dulcimer hero](../../assets/dulcimer_hero.jpg)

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
- **Pitch monotonicity**: the weak-fundamental low anchors originally made notes below
  C5 pick the octave-up harmonic, causing an audible F#4→G4 octave drop at the C4/C5 anchor
  switch. `load_fit_tables` now normalizes each anchor's sustained fundamental rank
  (`0.90 < ratio < 1.15`) so its RMS energy equals the strongest upper-harmonic cluster
  while preserving total anchor modal energy and all other modes' relative balance; the
  raw fit asset is unchanged and `blood run note_monotonic.main -- Dulcimer` passes all
  84 transitions (keys 24–108). Low-note spectral cosine vs recordings drops as the missing
  fundamental is added (C2 .987→.851, C3 .967→.817, C4 .945→.785); C5–C7 are nearly unchanged.
- **Measured match** (built plugin, defaults, velocity 1): waveform correlation
  **0.960–0.989** (2 ms+), L/R **0.943–0.983**, spectral cosine **0.945–0.987**
  (Hann-windowed 0.05–1 s; emulator 0.975–0.992; post-normalization low-note values above),
  RMS ratio **0.971–0.997**, peak ratio **0.896–1.058**, stereo L/R correlation
  **0.84–0.92** vs recordings **0.79–0.89**; attack/decay windows match within a few
  percent through 0.5 s. Tails beyond ~2.4 s run slightly long in the quiet low notes
  (≤0.3×10⁻³ RMS absolute). C3/C4 are lowest in correlation/spectral cosine because their
  many high partials are approximated by 112 modes; click noise gains trade a little
  waveform correlation for hammer energy.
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

See also the note-monotonicity test: `blood run note_monotonic.main -- Dulcimer`.
