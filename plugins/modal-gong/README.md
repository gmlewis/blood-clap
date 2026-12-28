# Modal Gong

![Modal Gong hero](../../assets/modal_gong_hero.jpg)

A dedicated modal synthesizer fitted from a short recording of a struck gong. The generator
is `tools/modal-gong.blood` (run with `blood run`). The fitted 64-mode table for the shipped
gong is checked in as `assets/modal_gong_fit.json`, so anyone can rebuild the plugin from the
repo with no recording:

```sh
blood run tools.modal_gong.main -- --out ~/Documents/SoundMatch
```

To re-fit from a recording instead, pass a gong WAV and the strike time (`--strike`, seconds
from the start of the clip); `--save-fit` can write the resulting table into the repo. The
WAV fitter (WAV decoder, 131072-point FFT, peak picker, least-squares complex modal fit) is
implemented in the same Blood script; `--release` is recommended for 64-mode fits:

```sh
blood run --release tools.modal_gong.main -- path/to/gong-hit.wav \
  --out ~/Documents/SoundMatch --strike 0.56 --modes 64 \
  --save-fit assets/modal_gong_fit.json
```

It extracts the 64 strongest exponentially-decaying inharmonic partials (frequency, phase,
amplitude, decay, stereo gains) from the strike window, generates a Blood modal DSP plugin
(`~/Documents/SoundMatch/ModalGong.source`) plus C CLAP shim, and builds `ModalGong.clap`.
Rather than searching a generic subtractive synth, the modal bank directly reproduces the
measured modes and adds:

- 15 macro parameters: Volume, Tune, Inharmony (stretches mode ratios), Brightness (spectral
  tilt), Decay (scale decay times), Attack, Release (key-up damping), Tone (SVF low-pass),
  Resonance, Drive, Strike noise level/decay, Air noise level/decay, Width (stereo).
  Strike/Air noise defaults are 0 (silent); when enabled, the noise is low-passed (~2.2 kHz)
  rather than raw white hiss. Tone defaults to an 8 kHz-ish low-pass.
- 32-voice polyphony (`clap.voice-info` reports 32 voices/capacity) with quietest-voice
  stealing so long modal tails can overlap, stereo modal output, and a state format
  (`MGP1` + 15 f64) compatible with CLAP state and `.clap-preset` loading.
- Root key D2 (~73.4 Hz) plays the exact fitted frequencies; all notes transpose the modal
  bank. Close partials within 15% form a group anchored by the strongest mode: anchors
  transpose 1:1 (preserving the gong's partial ratios), while satellite modes' detuning
  scales more slowly with pitch (`pitch^0.25`), so upper octaves sound like a smaller gong
  instead of a sped-up tremolo. D2 and lower notes keep the original exact mapping.

The generator writes `~/Documents/SoundMatch/ModalGong.source` and builds
`.../dist/ModalGong.clap` (install with `tools/install_plugin.sh <bundle>`). Validate with:

```sh
tools/validate_modal.sh path/to/ModalGong.clap
```

See also the note-monotonicity test: `blood run note_monotonic.main -- ModalGong`.
