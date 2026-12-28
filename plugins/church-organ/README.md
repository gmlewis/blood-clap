# Church Organ

![Church Organ hero](../../assets/churchorgan_hero.jpg)

A sustained multi-rank church organ synthesizer fitted from the seven supplied
`ChurchOrganC2/C3/C4/C5/B5/C6/C7` recordings (scientific pitch names; anchors at MIDI
36/48/60/72/83/84/96). Fit data is checked in at `assets/churchorgan_fit.json`.

```sh
blood run tools.modal_churchorgan.main -- --out ~/Documents/SoundMatch
```

- **Model**: seven per-register sustained pipe-rank tables (up to 112 oscillators × 32
  voices). Unlike the decaying modal plugins, held notes sustain indefinitely at constant
  amplitude until note-off; each voice uses fitted harmonic/mixture components (16', 8',
  4', 2⅔', 2', 1⅓', 1', mutations, mixtures up to ~8.4 kHz) with per-mode stereo pan/phase.
  Stop-level macros (16', 8', 4', Mixture) scale rank groups; Celeste scales chorus/satellite
  partner modes; Brightness tilts the spectrum.
- **Rank speech**: every mode has an exponential/smoothstep onset rise fitted from the
  recording's per-rank attack times (high mixture ranks speak first, 16'/8' low pipes bloom
  later); Attack scales all speech times. A subtle per-anchor band-limited chiff layer
  (SVF noise, 20+80 ms envelopes) covers the early inharmonic speech residual.
- **Release + church reverb**: note-off triggers a per-voice release (default ~0.34 s) into
  a shared stereo church reverb: 8-stage series allpass chain per channel with long delays
  (67–158 ms) and flat magnitude response, RT60 ≈5.7 s, with a one-pole low-pass on the
  return to darken the late tail. Slow breathing/tremulant is available via Trem Rate/Depth
  (default Depth 15%, Rate ~0.63 Hz).
- **Pitch monotonicity**: fitted register recordings had inconsistent 8'-vs-upper-rank
  balance (e.g. C2 4'-dominant vs C3 8'-dominant), so switching nearest anchors at
  F#2→G2 / F#4→G4 / F#6→G6 dropped the perceived base pitch an octave. `load_fit_tables`
  normalizes each anchor's 8' fundamental rank against its strongest harmonic rank and
  attenuates sub-harmonic mutation ranks while preserving total anchor modal energy;
  the 8' speech rise is capped at 0.10 s so the fundamental speaks promptly. This changes
  low-anchor spectral balance vs the raw recordings (steady spectral cosine vs recordings
  is lower on low anchors) in exchange for unambiguous monotonic pitch; `blood run
  note_monotonic.main -- ChurchOrgan` passes all 84 transitions (keys 24–108, and 0–127
  full MIDI).
- **17 parameters**: Volume, Tune, 16' Level, 8' Level, 4' Level, Mixture, Brightness,
  Attack, Release, Chiff, Chiff Tone, Celeste, Tone, Width, Trem Rate, Trem Depth, Room.
  Defaults: Volume .5, Tune .5 (anchors retain measured A≈442 Hz tuning offsets), stop
  levels .5 (=1.0×), Brightness .5, Attack .5, Release .4, Chiff .5, Chiff Tone .5,
  Celeste .5 (=1.0×), Tone 1.0 bypass, Width .5, Trem Rate .5, Trem Depth .15, Room .5.
  State size is 524288 bytes.
- **Match to recordings**: sustain spectral cosine 0.94–0.967 before pitch normalization
  (raw fit), RMS ratio 0.92–1.08, stereo L/R correlation 0.91–0.98 vs recording 0.93–0.98,
  attack 0–500 ms envelopes within a few dB, and release/reverb tail windows within ~2.7 dB
  mean error (RT60 ~5.7 s, diffuse). The recordings' long non-stationary rank
  beating/breathing is approximated by the fitted chorus components plus optional
  tremulant; waveform correlation during sustain is 0.82–0.92.
- **GUI**: 1040×660 hero window with a ray-traced church organ interior — gilded pipe
  facade, carved oak case, walnut console with stop jambs and ivory drawknobs, three terraced
  manuals with visible white and black keys, music desk, pedals, stained-glass window
  (`tools/make_churchorgan_hero.py` → `assets/churchorgan_hero.png/.jpg/.rgba`). 17 knobs
  in a compact 3×6 grid (last two centered); **TEST · PLAY C4** (key 60; clicking the organ
  also plays C4). Linux Blood `pkg/ui` helper dispatches `MODAL_GUI_NPARAMS=17` as kind
  `churchorgan`.
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.
