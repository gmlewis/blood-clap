# Pipe Organ

![Pipe Organ hero](../../assets/pipeorgan_hero.jpg)

A second sustained multi-rank pipe organ synthesizer fitted from the seven supplied
`PipeOrganC2/C3/C4/C5/B5/C6/C7` recordings (scientific pitch names; anchors at MIDI
36/48/60/72/83/84/96). Fit data is checked in at `assets/pipeorgan_fit.json`.

```sh
blood run tools.modal_pipeorgan.main -- --out ~/Documents/SoundMatch
```

- **Analysis / registration**: bright principal plenum on the same organ/tuning as Church
  Organ (A4 ≈ 442.2 Hz; per-note offsets +5.2 to +12.2 cents; upper-rank stretch 2–8 cents
  below 8'). 8' + 4' + 2⅔' + 2' + 1⅗' + 1⅓' + 1' plus upper mixtures up to ~8.4 kHz,
  with **no 16' rank** and **no 10⅔'**; 5⅓' appears only from C5 upward. Compared with
  Church Organ: weaker 8' at C2/B5/C6, stronger 2'/1'/mixtures at C2–C4 (brighter, thinner
  plenum), recordings ~1–1.8 dB quieter. Same stereo character (L/R correlation
  0.737–0.892, median 0.771; diffuse ~0 tail).
- **Model**: seven per-register sustained pipe-rank tables (up to 112 oscillators × 32
  voices), held indefinitely at constant amplitude until note-off. Fitted harmonic/mixture
  components with per-line stereo pan/phase (greedy CLEAN + joint complex L/R least squares
  on a 2^21 FFT; duplicate spacing 3e-5·f was essential for dense split/beating clusters).
  Stop-level macros (5⅓' Quint, 8', 4', Mixture) scale rank groups; Quint maps ratio
  1.40–1.60 (the C5+ 5⅓' rank) separately from Mixture. Celeste scales chorus/satellite
  partner modes; Brightness tilts the spectrum.
- **Rank speech**: per-mode smoothstep rises derived from measured rank attack times
  (mixtures speak in ~10 ms, 8' principals up to ~460 ms at C4), with per-anchor attack
  trims baked into `rise`; Attack scales all speech times. A per-anchor band-limited SVF
  chiff layer (slow shoulder factor 1.27) covers early broadband speech residual.
- **Release + reverb**: note-off triggers a per-voice release into a shared stereo reverb
  (8-stage series allpass chain per channel, 67–158 ms delays, flat magnitude, diffuse
  tail, one-pole return low-pass); default Release .30 / Room .45 match the recordings'
  two-stage release (~6–9 s effective RT60 in the −10..−30 dB region, ~1 dB drier than
  Church Organ). `AMP_SCALE=4.10` trims the reverb dry+wet double-count to the recordings'
  quieter steady level. State size is 524288 bytes.
- **Pitch monotonicity**: raw anchors had inconsistent 8'-vs-upper-rank balance (C2 8'
  nearly absent vs C4 4'-dominant vs C3/C7 8'-led) and slow 8' speech rises (up to 1.85 s
  on C4), so switching nearest anchors at F#2→G2 and F#4→G4 caused perceived octave
  drops. `load_fit_tables` normalizes each anchor's 8' fundamental rank against its
  strongest harmonic rank, attenuates sub-harmonic mutation ranks per stereo channel, caps
  the 8' speech rise at 0.10 s, and preserves total modal energy and upper-rank balance;
  the 5⅓' Quint mutation is reduced at default level (its knob can restore it). Expected
  low-anchor spectral-cosine change vs raw recordings; `blood run note_monotonic.main --
  PipeOrgan` passes all 84 transitions (keys 24–108; 0–127 full MIDI).
- **17 parameters**: Volume, Tune, 5⅓' Quint (C5+ rank), 8' Level, 4' Level, Mixture,
  Brightness, Attack, Release, Chiff, Chiff Tone, Celeste, Tone, Width, Trem Rate,
  Trem Depth, Room. Defaults: Volume .5, Tune .5 (anchors keep measured tuning offsets),
  stop levels .5 (=1.0×), Brightness .5, Attack .5, Release .30, Chiff .5, Chiff Tone .5,
  Celeste .5, Tone 1.0 bypass, Width .5, Trem Rate .5, Trem Depth .17, Room .45.
- **Match to recordings**: pre-normalization sustain spectral cosine 0.976–0.990, waveform
  correlation 0.926–0.975, RMS ratio 0.92–1.04, stereo L/R correlation close to recordings
  (0.70–0.85 vs 0.72–0.86), attack envelopes within ~1.7 dB MAE, release/reverb tail
  windows ~3 dB MAE (2.2 dB if note-off is triggered ~60 ms before the −3 dB knee). The
  recordings' non-stationary rank beating/breathing (0.6–1.4 Hz plus 2.5–4.5 Hz in C5–C7)
  is approximated by fitted split/chorus modes plus slow tremulant; C7's late tail
  plateau/beating is not reproduced by the generic reverb.
- **GUI**: 1040×660 hero window with a ray-traced rose-window pipe organ — three-bay
  gothic-revival facade with seven silver center pipes and gilded brass wings in front of a
  glowing rose window, carved mahogany console, three terraced manuals with all white and
  black keys visible, 24 ivory drawknobs, music desk and pedalboard
  (`tools/make_pipeorgan_hero.py` → `assets/pipeorgan_hero.png/.jpg/.rgba`). 17 knobs
  in a compact 3×6 grid (last two centered); **TEST · PLAY C4** (key 60; clicking the organ
  also plays C4). Linux Blood `pkg/ui` helper dispatches `MODAL_GUI_TITLE=Pipe Organ` as
  kind `pipeorgan` (same 17 params as Church Organ).
- Add `--no-gui` for a headless build or `--no-build` to only write the generated project.
  Validate with `tools/validate_modal.sh <bundle>`.
