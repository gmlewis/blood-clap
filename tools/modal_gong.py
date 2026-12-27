#!/usr/bin/env python3
"""Build a modal-resonator CLAP instrument fitted from a recorded hit (gong/bell/plate).

Usage:
    python3 tools/modal_gong.py [TARGET.wav] [--fit-json FILE] [--out DIR]
        [--name ModalGong] [--display "Modal Gong"] [--id com.soundmatch.modal-gong]
        [--strike SECONDS] [--modes 64] [--no-gui] [--no-build]

With TARGET.wav the script extracts exponentially decaying inharmonic partials
(frequency, initial amplitude/phase, decay time, stereo coefficients) from a short
window after the strike (requires numpy). Without TARGET.wav it rebuilds the shipped
gong from `assets/modal_gong_fit.json` (or --fit-json FILE), needing no recording and no
numpy. It writes a self-contained Blood DSP package + C CLAP shim
(`tools/modal_shim.c.in`), builds the platform `.clap` (macOS bundle with Cocoa GUI;
Linux shared object headless — use --no-gui on macOS too), and prints the result path.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import wave

import modal_linux_gui

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

PARAM_NAMES = [
    "Volume", "Tune", "Inharmony", "Brightness", "Decay", "Attack", "Release",
    "Tone", "Resonance", "Drive", "Strike", "Strike Decay", "Air", "Air Decay",
    "Width",
]
PARAM_DEFAULTS = [
    0.5, 0.5, 0.5, 0.5, 0.5, 0.72, 0.65, 0.80, 0.12, 0.10, 0.0, 0.5, 0.0, 0.5, 0.5,
]
MODAL_GAIN = 1.2
STATE_BYTES = 16384
# Pitch transposition of the fitted gong modes. The strongest modes within
# ANCHOR_RADIUS (frequency ratio) of each other form a partial group anchored by the
# strongest mode. Anchors transpose 1:1 with pitch, preserving the gong's partial
# ratios; the neighbouring "satellite" modes that produce the slow beating/shimmer have
# their beat rate scaled by pitch^BEAT_EXP instead of pitch^1, so upper octaves sound
# like a smaller gong rather than a sped-up warble. At the fitted root note D2 (key 38)
# the mapping is exact and bit-identical to plain transpose.
BEAT_EXP = 0.25
ANCHOR_RADIUS = 1.15
ROOT_KEY = 38
DEFAULT_FIT_JSON = os.path.join(REPO, "assets", "modal_gong_fit.json")


def fmt_f32(v):
    v = float(v)
    if abs(v) < 1e-14:
        return "0.0"
    s = f"{v:.9g}"
    if "e" in s or "E" in s:
        m, e = s.lower().split("e")
        if "." not in m:
            m += ".0"
        return f"{m}e{int(e):+d}"
    if "." not in s:
        s += ".0"
    return s


def array_text(vals, per_line=8):
    lines = []
    for i in range(0, len(vals), per_line):
        chunk = vals[i:i + per_line]
        text = ", ".join(fmt_f32(v) for v in chunk)
        if i + per_line < len(vals):
            text += ","
        lines.append("    " + text)
    return "\n".join(lines)


def load_fit_json(path):
    with open(path) as f:
        data = json.load(f)
    n = len(data.get("oct", []))
    for key in ("oct", "tau", "a", "b", "gimL", "greL", "gimR", "greR"):
        if len(data.get(key, [])) != n or n == 0:
            raise SystemExit(f"invalid modal fit JSON: {path}")
    data.setdefault("root_hz", 73.416)
    data.setdefault("sr", 48000)
    data.setdefault("strike_t", 0.56)
    data.setdefault("snr_db", 0.0)
    if "freq" not in data:
        data["freq"] = [data["root_hz"] * (2.0 ** o) for o in data["oct"]]
    return data


def build_anchor_tables(data, radius=ANCHOR_RADIUS):
    """Group close partials around their strongest mode (anchor) for beat decoupling."""
    octs = data["oct"]
    amps = [math.hypot(a, b) for a, b in zip(data["a"], data["b"])]
    root = data["root_hz"]
    freq = [root * (2.0 ** o) for o in octs]
    order = sorted(range(len(octs)), key=lambda k: (-amps[k], k))
    anchor_of = [-1] * len(octs)
    anchors = []
    for k in order:
        best = -1
        best_d = 1.0e9
        for ai in anchors:
            ratio = freq[k] / freq[ai]
            if 1.0 / radius <= ratio <= radius:
                d = abs(math.log(ratio))
                if d < best_d:
                    best_d = d
                    best = ai
        if best >= 0:
            anchor_of[k] = best
        else:
            anchors.append(k)
            anchor_of[k] = k
    anchor_oct = [octs[anchor_of[k]] for k in range(len(octs))]
    spread_oct = [octs[k] - anchor_oct[k] for k in range(len(octs))]
    return anchor_oct, spread_oct


def load_wav(path):
    import numpy as np
    w = wave.open(path, "rb")
    sr = w.getframerate()
    n = w.getnframes()
    ch = w.getnchannels()
    sw = w.getsampwidth()
    raw = w.readframes(n)
    w.close()
    if sw == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    elif sw == 1:
        x = (np.frombuffer(raw, dtype="u1").astype(np.float64) - 128.0) / 128.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype="u1").reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= (1 << 23), v - (1 << 24), v)
        x = v.astype(np.float64) / float(1 << 23)
    else:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float64) / float(1 << 31)
    x = x.reshape(-1, ch)
    left = x[:, 0]
    right = x[:, 1] if ch > 1 else left
    return sr, left, right


def fit_modes(target_path, strike_t, n_modes):
    import numpy as np
    sr, left, right = load_wav(target_path)
    mono = (left + right) * 0.5
    t0 = float(strike_t)
    fit_start = t0 + 0.04
    fit_end = t0 + 0.48
    a0 = int(fit_start * sr)
    a1 = int(fit_end * sr)
    seg = mono[a0:a1]
    wnd = np.hanning(len(seg))
    nfft = 1 << 17
    spec = np.abs(np.fft.rfft(seg * wnd, nfft)) / (np.sum(wnd) * 0.5)
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    peaks = []
    for i in range(1, len(spec) - 1):
        if freqs[i] < 20.0 or freqs[i] > 6000.0:
            continue
        if spec[i] > spec[i - 1] and spec[i] >= spec[i + 1] and spec[i] > 0.00012:
            a, b, c = (np.log(spec[i - 1] + 1e-15), np.log(spec[i] + 1e-15),
                       np.log(spec[i + 1] + 1e-15))
            den = a - 2.0 * b + c
            pp = 0.5 * (a - c) / den if abs(den) > 1e-12 else 0.0
            f0 = freqs[i] + pp * (freqs[1] - freqs[0])
            amp = np.exp(b - 0.25 * (a - c) * pp)
            peaks.append((float(f0), float(amp)))
    peaks.sort(key=lambda p: -p[1])
    selected = []
    for f0, amp in peaks:
        if any(abs(f0 - f2) < 1.2 for f2, _ in selected):
            continue
        selected.append((f0, amp))
        if len(selected) >= n_modes:
            break
    if len(selected) < 4:
        raise SystemExit("not enough spectral peaks found; adjust --strike")
    F = np.array(sorted(f0 for f0, _ in selected), dtype=np.float64)
    M = len(F)

    def solve(sig, t0w, t1w, decay=None):
        y = sig[int(sr * t0w):int(sr * t1w)]
        t = np.arange(len(y)) / sr + t0w - t0
        wt = 2.0 * np.pi * np.outer(t, F)
        if decay is None:
            A = np.concatenate([np.cos(wt), np.sin(wt)], axis=1)
        else:
            d = np.exp(-t[:, None] * decay[None, :])
            A = np.concatenate([d * np.cos(wt), d * np.sin(wt)], axis=1)
        c = np.linalg.lstsq(A, y, rcond=1e-5)[0]
        return c, A, y

    te0, te1 = t0 + 0.04, t0 + 0.26
    tl0, tl1 = t0 + 0.26, t0 + 0.48
    ce, _, _ = solve(mono, te0, te1)
    cl, _, _ = solve(mono, tl0, tl1)
    amp_e = np.hypot(ce[:M], ce[M:])
    amp_l = np.hypot(cl[:M], cl[M:])
    dtc = ((tl0 + tl1) * 0.5) - ((te0 + te1) * 0.5)
    ratio = np.clip(amp_e / (amp_l + 1e-9), 0.08, 16.0)
    alpha = np.log(ratio) / dtc
    tau = 1.0 / np.clip(alpha, 1.0 / 3.5, 1.0 / 0.15)
    decay = 1.0 / tau
    cm, _, _ = solve(mono, fit_start, fit_end, decay)
    cL, _, yL = solve(left, fit_start, fit_end, decay)
    cR, _, yR = solve(right, fit_start, fit_end, decay)
    am, bm = cm[:M], cm[M:]
    aL, bL = cL[:M], cL[M:]
    aR, bR = cR[:M], cR[M:]
    # Use the stronger channel as the shared modal oscillator reference; each output
    # channel is a fixed (gIm*im + gRe*re) linear combination of the shared complex state.
    eL = np.hypot(aL, bL)
    eR = np.hypot(aR, bR)
    use_r = eR > eL
    aref = np.where(use_r, aR, aL)
    bref = np.where(use_r, bR, bL)
    zero = (aref * aref + bref * bref) < 1e-14
    aref = np.where(zero, am, aref)
    bref = np.where(zero, bm, bref)
    den = aref * aref + bref * bref

    def gains(a, b):
        return (a * aref + b * bref) / den, (a * bref - b * aref) / den

    gimL, greL = gains(aL, bL)
    gimR, greR = gains(aR, bR)
    # reconstruction quality check on fit window
    y = yL
    t = np.arange(len(y)) / sr + fit_start - t0
    wt = 2.0 * np.pi * np.outer(t, F)
    d = np.exp(-t[:, None] * decay[None, :])
    rec = d * (np.cos(wt) * aL[None, :] + np.sin(wt) * bL[None, :])
    rec = rec.sum(axis=1)
    snr = 10.0 * np.log10(np.sum(yL * yL) / (np.sum((yL - rec) ** 2) + 1e-18))
    # octave offsets around an arbitrary root D2 (73.416 Hz); key D2 plays the fitted frequencies.
    root_hz = 73.416
    octs = np.log2(F / root_hz)
    return {
        "sr": sr,
        "strike_t": t0,
        "root_hz": root_hz,
        "snr_db": float(snr),
        "freq": F.tolist(),
        "oct": octs.tolist(),
        "tau": tau.tolist(),
        "a": aref.tolist(),
        "b": bref.tolist(),
        "gimL": gimL.tolist(),
        "greL": greL.tolist(),
        "gimR": gimR.tolist(),
        "greR": greR.tolist(),
    }


BLOOD_TEMPLATE = r'''/// Modal-resonator synthesizer (gong/bell/plate) generated by tools/modal_gong.py.
/// Modes are exponentially decaying inharmonic sinusoids with stereo gains; the complex
/// oscillator recurrence runs one shared pair (re, im) per mode per voice, so stereo
/// coefficients and per-mode decay are precomputed at note-on.
namespace modalgong_plugin

pub const N_MODES: u64 = __NMODES__u64
pub const N_VOICES: u64 = 4u64
pub const N_PARAMS: u64 = 15u64
pub const MODAL_GAIN: f32 = __MODAL_GAIN__
pub const ROOT_KEY: i32 = 38i32
// Satellite-mode beat rate scales as pitch^BEAT_EXP (1.0 = old behavior).
pub const BEAT_EXP: f32 = __BEAT_EXP__

pub const P_VOLUME: u64 = 0u64
pub const P_TUNE: u64 = 1u64
pub const P_INHARM: u64 = 2u64
pub const P_BRIGHT: u64 = 3u64
pub const P_DECAY: u64 = 4u64
pub const P_ATTACK: u64 = 5u64
pub const P_RELEASE: u64 = 6u64
pub const P_TONE: u64 = 7u64
pub const P_RESONANCE: u64 = 8u64
pub const P_DRIVE: u64 = 9u64
pub const P_STRIKE: u64 = 10u64
pub const P_STRIKE_DECAY: u64 = 11u64
pub const P_AIR: u64 = 12u64
pub const P_AIR_DECAY: u64 = 13u64
pub const P_WIDTH: u64 = 14u64

pub const PARAM_NAMES: [str; 15] = [
__PARAM_NAMES__
]

const PI_F32: f32 = 3.14159265
const TAU_F32: f32 = 6.28318531
const INV_TAU_F32: f32 = 0.15915494

const MODE_OCT: [f32; __NMODES__] = [
__MODE_OCT__
]
const MODE_ANCHOR_OCT: [f32; __NMODES__] = [
__MODE_ANCHOR_OCT__
]
const MODE_SPREAD_OCT: [f32; __NMODES__] = [
__MODE_SPREAD_OCT__
]
const MODE_TAU: [f32; __NMODES__] = [
__MODE_TAU__
]
const MODE_A: [f32; __NMODES__] = [
__MODE_A__
]
const MODE_B: [f32; __NMODES__] = [
__MODE_B__
]
const MODE_GIM_L: [f32; __NMODES__] = [
__MODE_GIM_L__
]
const MODE_GRE_L: [f32; __NMODES__] = [
__MODE_GRE_L__
]
const MODE_GIM_R: [f32; __NMODES__] = [
__MODE_GIM_R__
]
const MODE_GRE_R: [f32; __NMODES__] = [
__MODE_GRE_R__
]

@inline
fn clamp01(x: f32) -> f32 {
    if !(x > 0.0) { 0.0 } else if x > 1.0 { 1.0 } else { x }
}

@inline
fn clamp_f32(x: f32, lo: f32, hi: f32) -> f32 {
    if !(x > lo) { lo } else if x > hi { hi } else { x }
}

@inline
fn fast_floor(x: f32) -> f32 {
    if x >= -8388608.0 && x < 8388608.0 {
        let ti = x.to_i32().to_f32()
        if x < ti { ti - 1.0 } else { ti }
    } else {
        std.f32.floor(x)
    }
}

@inline
fn fast_exp2(x: f32) -> f32 {
    let xc = clamp_f32(x, -60.0, 60.0)
    let fl = fast_floor(xc + 0.5)
    let f = xc - fl
    let exp_bits = ((fl.to_i32() + 127i32).to_u32()) << 23u32
    let pow2_int = std.f32.from_bits(exp_bits)
    let poly = 1.0 + f * (0.69314718 + f * (0.24022651 + f * (0.05550411 + f * (0.00961813 + f * 0.00133336))))
    pow2_int * poly
}

@inline
fn fast_exp(x: f32) -> f32 {
    fast_exp2(x * 1.44269504)
}

@inline
fn wrap01(u: f32) -> f32 {
    if u >= -1.0 && u < 2.0 {
        let f0 = u + 0.0
        let f1 = if f0 >= 1.0 { f0 - 1.0 } else { f0 }
        let f2 = if f1 < 0.0 { f1 + 1.0 } else { f1 }
        return if f2 >= 1.0 { 0.0 } else { f2 }
    }
    if !std.f32.is_finite(u) { return 0.0 }
    let f = u - fast_floor(u)
    if f < 0.0 { f + 1.0 } else if f >= 1.0 { 0.0 } else { f }
}

@inline
fn fast_sin01(phase01: f32) -> f32 {
    let t = wrap01(phase01)
    let v = if t >= 0.25 { t - 0.25 } else { t + 0.75 }
    let d = std.f32.abs(v - 0.5)
    let y = 4.0 * d - 1.0
    let y2 = y * y
    let p = (((0.0001515 * y2 - 0.0046738) * y2 + 0.0796897) * y2 - 0.6459637) * y2 + 1.5707963
    y * p
}

@inline
fn tanh7(x: f32) -> f32 {
    let xc = clamp_f32(x, -4.97, 4.97)
    let x2 = xc * xc
    let num = xc * (135135.0 + x2 * (17325.0 + x2 * (378.0 + x2)))
    let den = 135135.0 + x2 * (62370.0 + x2 * (3150.0 + x2 * 28.0))
    num / den
}

@inline
fn map_log(p: f32, lo: f32, hi: f32) -> f32 {
    lo * fast_exp2(clamp01(p) * std.f32.log2(hi / lo))
}

@inline
fn map_lin(p: f32, lo: f32, hi: f32) -> f32 {
    lo + clamp01(p) * (hi - lo)
}

@inline
fn next_noise(mut state: u64) -> u64 {
    state = state.wrapping_add(0x9E3779B97F4A7C15u64)
    let z = (state ^ (state >> 30)).wrapping_mul(0xBF58476D1CE4E5B9u64)
    let z2 = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EBu64)
    z2 ^ (z2 >> 31)
}

pub fn midi_hz(key: i32) -> f32 {
    440.0 * fast_exp2((key - 69i32).to_f32() * 0.083333336)
}

@derive(Copy)
struct Patch {
    dt: f32
    volume: f32
    width: f32
    tune_ratio: f32
    stretch: f32
    bright_slope: f32
    decay_scale: f32
    attack_s: f32
    attack_inc: f32
    release_k: f32
    strike_level: f32
    strike_k: f32
    air_level: f32
    air_k: f32
    drive_gain: f32
    drive_comp: f32
    svf_a1: f32
    svf_a2: f32
    svf_a3: f32
}

fn Patch.from_norm(p: [f32], sr: f32) -> Patch {
        let dt = 1.0 / sr
        let attack_s = map_log(p[P_ATTACK], 0.0005, 0.2)
        let release_s = map_log(p[P_RELEASE], 0.05, 3.0)
        let cutoff_hz = map_log(p[P_TONE], 150.0, 18000.0)
        let resonance = map_lin(p[P_RESONANCE], 0.5, 8.0)
        let fc = clamp_f32(cutoff_hz, 30.0, sr * 0.45)
        let om = PI_F32 * fc / sr
        let om2 = om * om
        let g = om * (15.0 - om2) / (15.0 - 6.0 * om2)
        let k = 1.0 / resonance
        let a1 = 1.0 / (1.0 + g * (g + k))
        let a2 = g * a1
        let a3 = g * a2
        let drive = clamp01(p[P_DRIVE])
        let drive_gain = 1.0 + drive * 7.0
        let drive_comp = 1.0 / tanh7(drive_gain)
        let strike_s = map_log(p[P_STRIKE_DECAY], 0.004, 0.25)
        let air_s = map_log(p[P_AIR_DECAY], 0.08, 3.0)
        Patch {
            dt
            volume: map_lin(p[P_VOLUME], 0.0, 1.5)
            width: map_lin(p[P_WIDTH], 0.0, 2.0)
            tune_ratio: fast_exp2((clamp01(p[P_TUNE]) - 0.5) * 2.0 * 100.0 / 1200.0)
            stretch: fast_exp2((clamp01(p[P_INHARM]) - 0.5) * 1.5)
            bright_slope: (clamp01(p[P_BRIGHT]) - 0.5) * 2.0 * (12.0 / 6.0206)
            decay_scale: map_log(p[P_DECAY], 0.25, 4.0)
            attack_s
            attack_inc: if attack_s <= dt { 1.0 } else { dt / attack_s }
            release_k: fast_exp(-dt / release_s)
            strike_level: clamp01(p[P_STRIKE]) * 0.8
            strike_k: fast_exp(-dt / strike_s)
            air_level: clamp01(p[P_AIR]) * 0.6
            air_k: fast_exp(-dt / air_s)
            drive_gain
            drive_comp
            svf_a1: a1
            svf_a2: a2
            svf_a3: a3
        }
}

@repr(C) @derive(Copy)
pub struct GongState {
    pub sample_rate: f32
    pub p: [f32; 15]
    pub active: [u32; 4]
    pub releasing: [u32; 4]
    pub key: [i32; 4]
    pub velocity: [f32; 4]
    pub t: [f32; 4]
    pub env_amp: [f32; 4]
    pub rel_gain: [f32; 4]
    pub strike_env: [f32; 4]
    pub air_env: [f32; 4]
    pub noise: [u64; 4]
    pub prev_noise: [f32; 4]
    pub re: [f32; __TOTALMODES__]
    pub im: [f32; __TOTALMODES__]
    pub cw: [f32; __TOTALMODES__]
    pub sw: [f32; __TOTALMODES__]
    pub flt_ic1: [f32; 2]
    pub flt_ic2: [f32; 2]
}

pub fn new_state(sr: f32) -> GongState {
    let rate = if std.f32.is_finite(sr) && sr > 1000.0 && sr < 768000.0 { sr } else { 48000.0 }
    GongState {
        sample_rate: rate
        p: [0.5; 15]
        active: [0u32; 4]
        releasing: [0u32; 4]
        key: [0i32; 4]
        velocity: [0.0; 4]
        t: [0.0; 4]
        env_amp: [0.0; 4]
        rel_gain: [1.0; 4]
        strike_env: [1.0; 4]
        air_env: [1.0; 4]
        noise: [0u64; 4]
        prev_noise: [0.0; 4]
        re: [0.0; __TOTALMODES__]
        im: [0.0; __TOTALMODES__]
        cw: [0.0; __TOTALMODES__]
        sw: [0.0; __TOTALMODES__]
        flt_ic1: [0.0; 2]
        flt_ic2: [0.0; 2]
    }
}

fn find_voice(mut st: GongState, key: i32) -> u64 {
    for v in 0..N_VOICES {
        if st.active[v] != 0u32 && st.key[v] == key && st.releasing[v] == 0u32 { return v }
    }
    for v in 0..N_VOICES {
        if st.active[v] == 0u32 { return v }
    }
    let chosen: u64 = 0u64
    let min_lvl: f32 = 1.0e9
    for v in 0..N_VOICES {
        let lvl = st.env_amp[v] * st.rel_gain[v]
        if lvl < min_lvl {
            min_lvl = lvl
            chosen = v
        }
    }
    chosen
}

pub fn note_on(mut st: GongState, key: i32, velocity: f32) {
    let patch = Patch.from_norm(st.p, st.sample_rate)
    let v = find_voice(mut st, key)
    let sr = st.sample_rate
    st.active[v] = 1u32
    st.releasing[v] = 0u32
    st.key[v] = key
    st.velocity[v] = clamp01(velocity)
    st.t[v] = 0.0
    st.env_amp[v] = 0.0
    st.rel_gain[v] = 1.0
    st.strike_env[v] = 1.0
    st.air_env[v] = 1.0
    st.prev_noise[v] = 0.0
    st.noise[v] = 0x9E3779B97F4A7C15u64 ^ (key.to_u64().wrapping_mul(0x9E3779B97F4A7C15u64))
    let hz0 = midi_hz(key) * patch.tune_ratio
    // Above the root note, pull each satellite mode's detuning from its anchor closer
    // in proportion to pitch^(BEAT_EXP - 1) in log-ratio, so its beat rate in Hz grows
    // only as pitch^BEAT_EXP. At or below D2 spread_scale is 1 (exact fitted spectrum).
    let spread_scale = if key > ROOT_KEY {
        fast_exp2((key - ROOT_KEY).to_f32() * (0.083333336 * (BEAT_EXP - 1.0)))
    } else {
        1.0
    }
    let base = v * N_MODES
    for k in 0..N_MODES {
        let oct = if spread_scale == 1.0 {
            MODE_OCT[k]
        } else {
            MODE_ANCHOR_OCT[k] + MODE_SPREAD_OCT[k] * spread_scale
        }
        let f = hz0 * fast_exp2(oct * patch.stretch)
        let idx = base + k
        if f <= 10.0 || f >= sr * 0.45 {
            st.re[idx] = 0.0
            st.im[idx] = 0.0
            st.cw[idx] = 1.0
            st.sw[idx] = 0.0
        } else {
            let ph = f / sr
            let c = fast_sin01(ph + 0.25)
            let s = fast_sin01(ph)
            let tau = MODE_TAU[k] * patch.decay_scale
            let tau_safe = if tau < 0.03 { 0.03 } else { tau }
            let d = fast_exp(-patch.dt / tau_safe)
            st.cw[idx] = c * d
            st.sw[idx] = s * d
            let gain = fast_exp2(oct * patch.bright_slope) * MODAL_GAIN
            st.re[idx] = MODE_B[k] * gain
            st.im[idx] = MODE_A[k] * gain
        }
    }
}

pub fn note_off(mut st: GongState, key: i32) {
    for v in 0..N_VOICES {
        if st.active[v] != 0u32 && st.key[v] == key && st.releasing[v] == 0u32 {
            st.releasing[v] = 1u32
        }
    }
}

pub fn reset_state(mut st: GongState) {
    for v in 0..N_VOICES {
        st.active[v] = 0u32
        st.releasing[v] = 0u32
        st.env_amp[v] = 0.0
        st.rel_gain[v] = 1.0
    }
    st.flt_ic1[0] = 0.0
    st.flt_ic1[1] = 0.0
    st.flt_ic2[0] = 0.0
    st.flt_ic2[1] = 0.0
}

@inline
pub fn step(mut st: GongState, patch: Patch) -> (f32, f32) {
    let ml_tot: f32 = 0.0
    let mr_tot: f32 = 0.0
    let dt = patch.dt
    for v in 0..N_VOICES {
        if st.active[v] == 0u32 { continue }
        st.t[v] += dt
        if st.t[v] < patch.attack_s {
            st.env_amp[v] += patch.attack_inc
            if st.env_amp[v] > 1.0 { st.env_amp[v] = 1.0 }
        } else {
            st.env_amp[v] = 1.0
        }
        st.strike_env[v] *= patch.strike_k
        st.air_env[v] *= patch.air_k
        if st.releasing[v] != 0u32 {
            st.rel_gain[v] *= patch.release_k
            if st.rel_gain[v] < 1.0e-4 {
                st.active[v] = 0u32
                continue
            }
        }
        let base = v * N_MODES
        let vl: f32 = 0.0
        let vr: f32 = 0.0
        for k in 0..N_MODES {
            let idx = base + k
            let re = st.re[idx]
            let im = st.im[idx]
            let cw = st.cw[idx]
            let sw = st.sw[idx]
            let nr = re * cw - im * sw
            let ni = re * sw + im * cw
            st.re[idx] = nr
            st.im[idx] = ni
            vl += ni * MODE_GIM_L[k] + nr * MODE_GRE_L[k]
            vr += ni * MODE_GIM_R[k] + nr * MODE_GRE_R[k]
        }
        let ns = st.noise[v]
        let w = next_noise(mut ns)
        st.noise[v] = w
        let nf = ((w >> 40u32).to_f32() * (1.0 / 8388608.0)) - 1.0
        // Warm, low-passed noise (one-pole ~2.2 kHz at 48 kHz) instead of raw white hiss.
        let prev = st.prev_noise[v]
        let lp = prev + 0.25 * (nf - prev)
        st.prev_noise[v] = lp
        let noise_part = (lp * patch.strike_level * st.strike_env[v] + lp * patch.air_level * st.air_env[v]) * MODAL_GAIN
        let g = st.env_amp[v] * st.rel_gain[v] * st.velocity[v]
        ml_tot += (vl + noise_part) * g
        mr_tot += (vr + noise_part) * g
    }
    let mid = (ml_tot + mr_tot) * 0.5
    let side = (ml_tot - mr_tot) * 0.5 * patch.width
    let xl = mid + side
    let xr = mid - side
    let v3l = xl - st.flt_ic2[0]
    let v1l = patch.svf_a1 * st.flt_ic1[0] + patch.svf_a2 * v3l
    let v2l = st.flt_ic2[0] + patch.svf_a2 * st.flt_ic1[0] + patch.svf_a3 * v3l
    st.flt_ic1[0] = 2.0 * v1l - st.flt_ic1[0]
    st.flt_ic2[0] = 2.0 * v2l - st.flt_ic2[0]
    let yl = v2l
    let v3r = xr - st.flt_ic2[1]
    let v1r = patch.svf_a1 * st.flt_ic1[1] + patch.svf_a2 * v3r
    let v2r = st.flt_ic2[1] + patch.svf_a2 * st.flt_ic1[1] + patch.svf_a3 * v3r
    st.flt_ic1[1] = 2.0 * v1r - st.flt_ic1[1]
    st.flt_ic2[1] = 2.0 * v2r - st.flt_ic2[1]
    let yr = v2r
    let out_l = tanh7(yl * patch.drive_gain) * patch.drive_comp * patch.volume
    let out_r = tanh7(yr * patch.drive_gain) * patch.drive_comp * patch.volume
    (out_l, out_r)
}

@export("mg_init")
pub fn mg_init(state: std.ffi.MutPtr<GongState>, sample_rate: f64) {
    provide { std.Unsafe } {
        let sr = sample_rate.to_f32()
        let s = new_state(sr)
        state.write(move s)
    }
}

@export("mg_set_params")
pub fn mg_set_params(state: std.ffi.MutPtr<GongState>, params: std.ffi.Ptr<f64>) {
    provide { std.Unsafe } {
        let s = state.read()
        for k in 0..N_PARAMS {
            let v = params.read_at(k).to_f32()
            s.p[k] = clamp01(v)
        }
        state.write(move s)
    }
}

@export("mg_note_on")
pub fn mg_note_on(state: std.ffi.MutPtr<GongState>, key: i32, velocity: f64) {
    provide { std.Unsafe } {
        let s = state.read()
        note_on(mut s, key, velocity.to_f32())
        state.write(move s)
    }
}

@export("mg_note_off")
pub fn mg_note_off(state: std.ffi.MutPtr<GongState>, key: i32) {
    provide { std.Unsafe } {
        let s = state.read()
        note_off(mut s, key)
        state.write(move s)
    }
}

@export("mg_reset")
pub fn mg_reset(state: std.ffi.MutPtr<GongState>) {
    provide { std.Unsafe } {
        let s = state.read()
        reset_state(mut s)
        state.write(move s)
    }
}

@export("mg_process")
pub fn mg_process(state: std.ffi.MutPtr<GongState>, out_l: std.ffi.MutPtr<f32>, out_r: std.ffi.MutPtr<f32>, frames: u32) {
    provide { std.Unsafe } {
        let s = state.read()
        let n = frames.to_u64()
        let patch = Patch.from_norm(s.p, s.sample_rate)
        let same_out = out_l.raw() == out_r.raw()
        for i in 0..n {
            let (a, b) = step(mut s, patch)
            out_l.write_at(i, a)
            if !same_out { out_r.write_at(i, b) }
        }
        state.write(move s)
    }
}
'''

PACKAGE_TEMPLATE = '''Package {
    name: "modalgong_plugin"
    src: "."
    ffi: Ffi { symbols: ["mg_*"] }
}
'''

PLIST_TEMPLATE = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleExecutable</key><string>__NAME__</string>
  <key>CFBundleIdentifier</key><string>__ID__</string>
  <key>CFBundleName</key><string>__DISPLAY__</string>
  <key>CFBundlePackageType</key><string>BNDL</string>
  <key>CFBundleShortVersionString</key><string>1.0.0</string>
  <key>CFBundleVersion</key><string>1</string>
</dict>
</plist>
'''

BUILD_TEMPLATE = '''#!/bin/sh
set -eu
cd "$(dirname "$0")"
BLOOD='__BLOOD__'
"$BLOOD" build modalgong_plugin --emit staticlib -o libmgplugin.a
UNAME=$(uname -s)
CLAP_INC='__CLAP_INC__'
if [ "$UNAME" = "Darwin" ]; then
  cc -O2 -std=c11 -Wall -Wextra -DMG_NO_GUI -c shim.c -I"$CLAP_INC" -o shim.o
  mkdir -p 'dist/__NAME__.clap/Contents/MacOS'
  cc -dynamiclib -Wl,-force_load,libmgplugin.a shim.o -o 'dist/__NAME__.clap/Contents/MacOS/__NAME__'
  cp Info.plist 'dist/__NAME__.clap/Contents/Info.plist'
elif [ "$UNAME" = "Linux" ]; then
  cc -O2 -std=c11 -Wall -Wextra -fPIC -DMG_NO_GUI -c shim.c -I"$CLAP_INC" -o shim.o
  mkdir -p dist
  cc -shared -Wl,--whole-archive libmgplugin.a -Wl,--no-whole-archive shim.o -lm -ldl -lpthread -o 'dist/__NAME__.clap'
else
  echo "Unsupported platform: $UNAME" >&2
  exit 1
fi
printf 'Built %s\\n' 'dist/__NAME__.clap'
'''

BUILD_TEMPLATE_GUI = '''#!/bin/sh
set -eu
cd "$(dirname "$0")"
BLOOD='__BLOOD__'
"$BLOOD" build modalgong_plugin --emit staticlib -o libmgplugin.a
UNAME=$(uname -s)
CLAP_INC='__CLAP_INC__'
if [ "$UNAME" = "Darwin" ]; then
  cc -O2 -std=c11 -Wall -Wextra -c shim.c -I"$CLAP_INC" -o shim.o
  cc -O2 -fobjc-arc -Wall -Wextra -c gui.m -I. -o gui.o
  mkdir -p 'dist/__NAME__.clap/Contents/MacOS'
  cc -dynamiclib -Wl,-force_load,libmgplugin.a shim.o gui.o -framework Cocoa -framework QuartzCore -framework CoreGraphics -o 'dist/__NAME__.clap/Contents/MacOS/__NAME__'
  cp Info.plist 'dist/__NAME__.clap/Contents/Info.plist'
elif [ "$UNAME" = "Linux" ]; then
  mkdir -p dist
  if [ -x gui_helper ] && [ -f modal_gui_linux.c ] && [ -f hero.rgba ]; then
    cc -O2 -std=c11 -Wall -Wextra -fPIC -c shim.c -I"$CLAP_INC" -o shim.o
    cc -O2 -std=c11 -Wall -Wextra -fPIC -c modal_gui_linux.c -I. -I"$CLAP_INC" -o modal_gui_linux.o
    cc -shared -Wl,--whole-archive libmgplugin.a -Wl,--no-whole-archive shim.o modal_gui_linux.o -lm -ldl -lpthread -o 'dist/__NAME__.clap'
    cp gui_helper 'dist/__NAME__-gui'
    cp hero.rgba 'dist/__NAME__.rgba'
  else
    cc -O2 -std=c11 -Wall -Wextra -fPIC -DMG_NO_GUI -c shim.c -I"$CLAP_INC" -o shim.o
    cc -shared -Wl,--whole-archive libmgplugin.a -Wl,--no-whole-archive shim.o -lm -ldl -lpthread -o 'dist/__NAME__.clap'
  fi
else
  echo "Unsupported platform: $UNAME" >&2
  exit 1
fi
printf 'Built %s\\n' 'dist/__NAME__.clap'
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?",
                    help="source recording WAV (omit to rebuild from --fit-json / the repo fit)")
    ap.add_argument("--fit-json", default=None,
                    help=f"fitted modal table JSON (default: {DEFAULT_FIT_JSON})")
    ap.add_argument("--out", default=os.path.expanduser("~/Documents/SoundMatch"))
    ap.add_argument("--name", default="ModalGong")
    ap.add_argument("--display", default="Modal Gong")
    ap.add_argument("--id", default="com.soundmatch.modal-gong")
    ap.add_argument("--strike", type=float, default=0.56,
                    help="seconds from clip start where the strike/hit begins")
    ap.add_argument("--modes", type=int, default=64)
    ap.add_argument("--beat-exp", type=float, default=BEAT_EXP,
                    help="pitch exponent for satellite-mode beat rate (1=old, 0=constant)")
    ap.add_argument("--anchor-radius", type=float, default=ANCHOR_RADIUS,
                    help="frequency ratio within which modes group around an anchor")
    ap.add_argument("--save-fit", default=None,
                    help="after fitting a TARGET.wav, also write the fit JSON to this path")
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--no-gui", action="store_true")
    args = ap.parse_args()
    on_linux = sys.platform.startswith("linux")

    if args.target is not None and args.fit_json:
        ap.error("give either TARGET.wav or --fit-json, not both")
    if args.target is None:
        fit_path = args.fit_json or DEFAULT_FIT_JSON
        data = load_fit_json(fit_path)
        print(f"loaded modal fit from {fit_path} ({len(data['oct'])} modes)")
    else:
        data = fit_modes(args.target, args.strike, args.modes)
        if args.save_fit:
            with open(args.save_fit, "w") as f:
                json.dump(data, f, indent=1)
            print(f"saved fit JSON: {args.save_fit}")
    n_modes = len(data["freq"])
    total = n_modes * 4
    anchor_oct, spread_oct = build_anchor_tables(data, args.anchor_radius)

    def sub(text, **kw):
        for k, v in kw.items():
            text = text.replace(k, str(v))
        return text

    tables = {
        "__NMODES__": n_modes,
        "__TOTALMODES__": total,
        "__MODAL_GAIN__": fmt_f32(MODAL_GAIN),
        "__BEAT_EXP__": fmt_f32(args.beat_exp),
        "__PARAM_NAMES__": "\n".join(
            "    " + ", ".join(f'"{s}"' for s in PARAM_NAMES[i:i + 5]) +
            ("," if i + 5 < len(PARAM_NAMES) else "")
            for i in range(0, len(PARAM_NAMES), 5)
        ),
        "__MODE_OCT__": array_text(data["oct"]),
        "__MODE_ANCHOR_OCT__": array_text(anchor_oct),
        "__MODE_SPREAD_OCT__": array_text(spread_oct),
        "__MODE_TAU__": array_text(data["tau"]),
        "__MODE_A__": array_text(data["a"]),
        "__MODE_B__": array_text(data["b"]),
        "__MODE_GIM_L__": array_text(data["gimL"]),
        "__MODE_GRE_L__": array_text(data["greL"]),
        "__MODE_GIM_R__": array_text(data["gimR"]),
        "__MODE_GRE_R__": array_text(data["greR"]),
    }
    blood = sub(BLOOD_TEMPLATE, **tables)

    shim_tpl = open(os.path.join(HERE, "modal_shim.c.in")).read()
    param_names_c = "\n".join(
        "   " + ", ".join(f'"{s}"' for s in PARAM_NAMES[i:i + 7]) +
        ("," if i + 7 < len(PARAM_NAMES) else "")
        for i in range(0, len(PARAM_NAMES), 7)
    )
    defaults_c = "\n".join(
        "    " + ", ".join(f"{v:.6f}" for v in PARAM_DEFAULTS[i:i + 6]) +
        ("," if i + 6 < len(PARAM_DEFAULTS) else "")
        for i in range(0, len(PARAM_DEFAULTS), 6)
    )
    shim = sub(shim_tpl,
               **{"@N_PARAMS@": len(PARAM_NAMES),
                  "@STATE_BYTES@": STATE_BYTES,
                  "@PARAM_NAMES@": param_names_c,
                  "@DEFAULTS@": defaults_c,
                  "@PLUGIN_ID@": args.id,
                  "@DISPLAY@": args.display,
                  "@DESCRIPTION@": "Modal resonator synthesizer fitted from a recording (gong, bells, metallic percussion)."})

    out_root = os.path.abspath(os.path.expanduser(args.out))
    proj = os.path.join(out_root, args.name + ".source")
    os.makedirs(proj, exist_ok=True)
    open(os.path.join(proj, "plugin.blood"), "w").write(blood)
    open(os.path.join(proj, "package.blood"), "w").write(PACKAGE_TEMPLATE)
    open(os.path.join(proj, "shim.c"), "w").write(shim)
    open(os.path.join(proj, "Info.plist"), "w").write(
        sub(PLIST_TEMPLATE, __NAME__=args.name, __ID__=args.id, __DISPLAY__=args.display))
    # Copy the Cocoa GUI implementation and embed the ray-traced hero image.
    if not args.no_gui:
        shutil.copyfile(os.path.join(HERE, "modal_gui.h"), os.path.join(proj, "modal_gui.h"))
        if not on_linux:
            shutil.copyfile(os.path.join(HERE, "modal_gui.m"), os.path.join(proj, "gui.m"))
            hero_path = os.path.join(REPO, "assets", "modal_gong_hero.jpg")
            hero_bytes = open(hero_path, "rb").read() if os.path.exists(hero_path) else b""
            with open(os.path.join(proj, "hero_image.h"), "w") as hf:
                hf.write("static const unsigned char kHeroPng[] = {\n")
                for i in range(0, len(hero_bytes), 24):
                    hf.write("  " + ",".join(str(b) for b in hero_bytes[i:i + 24]) + ",\n")
                if not hero_bytes:
                    hf.write("  0\n")
                hf.write("};\nstatic const unsigned long kHeroPngLen = %du;\n" % len(hero_bytes))
    blood_bin = os.environ.get("BLOOD")
    if not blood_bin:
        for cand in (os.path.expanduser("~/.local/bin/blood"),
                     os.path.expanduser("~/.blood/bin/blood")):
            if os.path.isfile(cand):
                blood_bin = cand
                break
    if not blood_bin:
        blood_bin = shutil.which("blood") or "blood"
    clap_inc = os.environ.get("SOUNDMATCH_CLAP_INCLUDE",
                              os.path.join(REPO, "vendor", "clap", "include"))
    linux_gui = False
    if on_linux and not args.no_gui:
        linux_gui = modal_linux_gui.prepare_linux_gui(
            proj, os.path.join(REPO, "assets", "modal_gong_hero.rgba"), blood_bin)
        if linux_gui:
            print("Linux GUI: Blood pkg/ui helper staged (gui_helper + hero.rgba)")
    no_gui = args.no_gui or (on_linux and not linux_gui)
    build_tpl = BUILD_TEMPLATE if no_gui else BUILD_TEMPLATE_GUI
    build_sh = sub(build_tpl, __BLOOD__=blood_bin, __CLAP_INC__=clap_inc, __NAME__=args.name)
    build_path = os.path.join(proj, "build.sh")
    open(build_path, "w").write(build_sh)
    os.chmod(build_path, 0o755)
    # Save the fitted modal analysis next to the source for reference/reuse.
    data["sr"] = int(data["sr"])
    open(os.path.join(proj, "modal_fit.json"), "w").write(json.dumps(data, indent=1))
    if args.target is not None:
        print(f"fitted {n_modes} modes from {args.target} (strike {args.strike}s, SNR {data.get('snr_db', 0.0):.2f} dB)")
    else:
        print(f"modal gong: {n_modes} modes (beat exponent {args.beat_exp}, anchor radius {args.anchor_radius})")
    print(f"project: {proj}")
    if not args.no_build:
        r = subprocess.run(["/bin/sh", "build.sh"], cwd=proj, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(r.stdout.rstrip())
        if r.returncode != 0:
            sys.exit(r.returncode)
        print(f"bundle: {os.path.join(proj, 'dist', args.name + '.clap')}")


if __name__ == "__main__":
    main()
