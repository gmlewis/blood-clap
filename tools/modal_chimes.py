#!/usr/bin/env python3
"""Build the Orchestral Chimes CLAP instrument (tubular-bell modal synthesis).

Usage:
    python3 tools/modal_chimes.py [--out DIR] [--name OrchestralChimes]
        [--display "Orchestral Chimes"] [--id com.soundmatch.orchestral-chimes]
        [--no-gui] [--no-build]

Physically motivated free-free tube bending modes (ratios 1, 2.756, 5.404, 8.933, ...)
with split doublets (beating/shimmer), mallet noise, velocity brightness, sample-rate
independent modal complex oscillators, 8-voice polyphony. Builds a macOS bundle with a
Cocoa GUI, or a headless plugin with --no-gui (also automatic on Linux, where the output
is a shared-object `.clap` file); the plugin exposes 14 automatable macros.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys

import modal_linux_gui

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

PARAM_NAMES = [
    "Volume", "Tune", "Brightness", "Decay", "Release", "Attack", "Strike",
    "Mallet Tone", "Shimmer", "Stretch", "Tone", "Drive", "Width", "Clang",
]
PARAM_DEFAULTS = [
    0.50, 0.50, 0.50, 0.50, 0.68, 0.32, 0.16, 0.50, 0.50, 0.50, 0.82, 0.08, 0.50, 0.50,
]
N_VOICES = 8
STATE_BYTES = 16384
MODAL_GAIN = 0.30


def f32(v):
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
        txt = ", ".join(f32(v) for v in chunk)
        if i + per_line < len(vals):
            txt += ","
        lines.append("    " + txt)
    return "\n".join(lines)


def build_modes():
    # Free-free beam/tube transverse bending roots cosh(b)cos(b)=1.
    betas = [
        4.73004074, 7.85320462, 10.9956078, 14.1371655, 17.2787597,
        20.4203522, 23.5619449, 26.7035376, 29.8451302, 32.9867229,
    ]
    ratios = [(b / betas[0]) ** 2 for b in betas]
    # Struck-bar partial strength and decay (lower modes ring longer).
    amps = [1.00, 0.45, 0.28, 0.19, 0.13, 0.085, 0.055, 0.036, 0.024, 0.016]
    taus = [3.20, 2.20, 1.40, 0.85, 0.52, 0.32, 0.20, 0.13, 0.085, 0.060]
    # Each bending mode has two close polarizations (slightly split -> shimmer/beating).
    mode_ratio = []
    mode_oct = []
    mode_amp = []
    mode_tau = []
    mode_partner = []
    mode_detune = []
    mode_phase01 = []
    mode_pan = []
    for n, (r, a, t) in enumerate(zip(ratios, amps, taus)):
        split = 0.00110 + 0.00025 * n
        spread = 0.0 if n == 0 else 0.16 + 0.20 * min(n / 9.0, 1.0)
        pan_a = 0.0 if n == 0 else spread * math.sin(1.7 * n + 0.6)
        for pair in (0, 1):
            ratio = r * (1.0 + (-0.5 if pair == 0 else 0.5) * split)
            mode_ratio.append(ratio)
            mode_oct.append(math.log2(ratio))
            if pair == 0:
                mode_amp.append(a * 0.72)
                mode_tau.append(t)
                mode_partner.append(0.0)
                mode_detune.append(-0.5 * split)
                mode_phase01.append(0.0)
                mode_pan.append(pan_a)
            else:
                mode_amp.append(a * 0.26)
                mode_tau.append(t * 0.86)
                mode_partner.append(1.0)
                mode_detune.append(+0.5 * split)
                # deterministic, varied phases for rich beating transients
                mode_phase01.append(0.015 + 0.025 * ((n * 7 + 1) % 5) / 4.0)
                mode_pan.append(-0.75 * pan_a)
    return {
        "ratio": mode_ratio,
        "oct": mode_oct,
        "amp": mode_amp,
        "tau": mode_tau,
        "partner": mode_partner,
        "detune": mode_detune,
        "phase01": mode_phase01,
        "pan": mode_pan,
    }


BLOOD_TEMPLATE = r'''/// Orchestral chimes: tubular-bell modal synthesizer (free-free tube bending modes with
/// split doublet polarizations, velocity-dependent brightness, low-passed mallet noise).
namespace modalgong_plugin

pub const N_MODES: u64 = __NMODES__u64
pub const N_VOICES: u64 = __NVOICES__u64
pub const N_PARAMS: u64 = __NPARAMS__u64
pub const MODAL_GAIN: f32 = __MODAL_GAIN__

pub const P_VOLUME: u64 = 0u64
pub const P_TUNE: u64 = 1u64
pub const P_BRIGHT: u64 = 2u64
pub const P_DECAY: u64 = 3u64
pub const P_RELEASE: u64 = 4u64
pub const P_ATTACK: u64 = 5u64
pub const P_STRIKE: u64 = 6u64
pub const P_MALLET_TONE: u64 = 7u64
pub const P_SHIMMER: u64 = 8u64
pub const P_STRETCH: u64 = 9u64
pub const P_TONE: u64 = 10u64
pub const P_DRIVE: u64 = 11u64
pub const P_WIDTH: u64 = 12u64
pub const P_CLANG: u64 = 13u64

pub const PARAM_NAMES: [str; 14] = [
__PARAM_NAMES__
]

const PI_F32: f32 = 3.14159265
const INV_TAU_F32: f32 = 0.15915494
const INV_PI_F32: f32 = 0.31830989

const MODE_RATIO: [f32; __NMODES__] = [
__MODE_RATIO__
]
const MODE_OCT: [f32; __NMODES__] = [
__MODE_OCT__
]
const MODE_AMP: [f32; __NMODES__] = [
__MODE_AMP__
]
const MODE_TAU: [f32; __NMODES__] = [
__MODE_TAU__
]
const MODE_PARTNER: [f32; __NMODES__] = [
__MODE_PARTNER__
]
const MODE_DETUNE: [f32; __NMODES__] = [
__MODE_DETUNE__
]
const MODE_PHASE01: [f32; __NMODES__] = [
__MODE_PHASE01__
]
const MODE_PAN: [f32; __NMODES__] = [
__MODE_PAN__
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
fn log2_f32(x: f32) -> f32 {
    if x > 1.0e-20 { std.f32.log2(x) } else { -64.0 }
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
    bright_slope: f32
    decay_scale: f32
    stretch: f32
    attack_s: f32
    attack_inc: f32
    release_k: f32
    strike_level: f32
    mallet_a: f32
    strike_k: f32
    shimmer_scale: f32
    partner_weight: f32
    clang_scale: f32
    drive_gain: f32
    drive_comp: f32
    svf_a1: f32
    svf_a2: f32
    svf_a3: f32
}

fn Patch.from_norm(p: [f32], sr: f32) -> Patch {
    let dt = 1.0 / sr
    let attack_s = map_log(p[P_ATTACK], 0.0003, 0.05)
    let release_s = map_log(p[P_RELEASE], 0.05, 6.0)
    let cutoff_hz = map_log(p[P_TONE], 150.0, 18000.0)
    let fc = clamp_f32(cutoff_hz, 30.0, sr * 0.45)
    let om = PI_F32 * fc / sr
    let om2 = om * om
    let g = om * (15.0 - om2) / (15.0 - 6.0 * om2)
    let k = 1.0
    let a1 = 1.0 / (1.0 + g * (g + k))
    let a2 = g * a1
    let a3 = g * a2
    let drive = clamp01(p[P_DRIVE])
    let drive_gain = 1.0 + drive * 6.0
    let drive_comp = 1.0 / tanh7(drive_gain)
    let shimmer = clamp01(p[P_SHIMMER])
    Patch {
        dt
        volume: map_lin(p[P_VOLUME], 0.0, 1.5)
        width: map_lin(p[P_WIDTH], 0.0, 2.0)
        tune_ratio: fast_exp2((clamp01(p[P_TUNE]) - 0.5) * 2.0 * 100.0 / 1200.0)
        bright_slope: (clamp01(p[P_BRIGHT]) - 0.5) * 2.0 * (12.0 / 6.0206)
        decay_scale: map_log(p[P_DECAY], 0.25, 4.0)
        stretch: fast_exp2((clamp01(p[P_STRETCH]) - 0.5) * 0.8)
        attack_s
        attack_inc: if attack_s <= dt { 1.0 } else { dt / attack_s }
        release_k: fast_exp(-dt / release_s)
        strike_level: clamp01(p[P_STRIKE]) * 0.75
        mallet_a: map_log(p[P_MALLET_TONE], 0.15, 0.85)
        strike_k: fast_exp(-dt / 0.016)
        shimmer_scale: 0.15 + 1.70 * shimmer
        partner_weight: 0.20 + 0.65 * shimmer
        clang_scale: map_log(p[P_CLANG], 0.35, 2.8)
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
    pub p: [f32; 14]
    pub active: [u32; __NVOICES__]
    pub releasing: [u32; __NVOICES__]
    pub key: [i32; __NVOICES__]
    pub velocity: [f32; __NVOICES__]
    pub t: [f32; __NVOICES__]
    pub env_amp: [f32; __NVOICES__]
    pub rel_gain: [f32; __NVOICES__]
    pub strike_env: [f32; __NVOICES__]
    pub noise: [u64; __NVOICES__]
    pub prev_noise: [f32; __NVOICES__]
    pub re: [f32; __TOTALMODES__]
    pub im: [f32; __TOTALMODES__]
    pub cw: [f32; __TOTALMODES__]
    pub sw: [f32; __TOTALMODES__]
    pub gl: [f32; __TOTALMODES__]
    pub gr: [f32; __TOTALMODES__]
    pub flt_ic1: [f32; 2]
    pub flt_ic2: [f32; 2]
}

pub fn new_state(sr: f32) -> GongState {
    let rate = if std.f32.is_finite(sr) && sr > 1000.0 && sr < 768000.0 { sr } else { 48000.0 }
    GongState {
        sample_rate: rate
        p: [0.5; 14]
        active: [0u32; __NVOICES__]
        releasing: [0u32; __NVOICES__]
        key: [0i32; __NVOICES__]
        velocity: [0.0; __NVOICES__]
        t: [0.0; __NVOICES__]
        env_amp: [0.0; __NVOICES__]
        rel_gain: [1.0; __NVOICES__]
        strike_env: [1.0; __NVOICES__]
        noise: [0u64; __NVOICES__]
        prev_noise: [0.0; __NVOICES__]
        re: [0.0; __TOTALMODES__]
        im: [0.0; __TOTALMODES__]
        cw: [0.0; __TOTALMODES__]
        sw: [0.0; __TOTALMODES__]
        gl: [0.0; __TOTALMODES__]
        gr: [0.0; __TOTALMODES__]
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
    let vel = clamp01(velocity)
    let vel_gain = 0.15 + 0.85 * fast_exp2(log2_f32(vel) * 1.3)
    let vel_hi = 0.30 + 0.70 * fast_exp2(log2_f32(vel) * 1.7)
    st.active[v] = 1u32
    st.releasing[v] = 0u32
    st.key[v] = key
    st.velocity[v] = vel_gain
    st.t[v] = 0.0
    st.env_amp[v] = 0.0
    st.rel_gain[v] = 1.0
    st.strike_env[v] = 1.0
    st.prev_noise[v] = 0.0
    st.noise[v] = 0x9E3779B97F4A7C15u64 ^ (key.to_u64().wrapping_mul(0x9E3779B97F4A7C15u64))
    let f0 = midi_hz(key) * patch.tune_ratio
    let tau_pitch = clamp_f32(fast_exp2(log2_f32(261.6256 / f0) * 0.45), 0.45, 1.8)
    let base = v * N_MODES
    for k in 0..N_MODES {
        let ratio = fast_exp2(MODE_OCT[k] * patch.stretch)
        let f = f0 * ratio * (1.0 + MODE_DETUNE[k] * patch.shimmer_scale)
        let idx = base + k
        if f <= 12.0 || f >= sr * 0.45 {
            st.re[idx] = 0.0
            st.im[idx] = 0.0
            st.cw[idx] = 1.0
            st.sw[idx] = 0.0
            st.gl[idx] = 0.0
            st.gr[idx] = 0.0
        } else {
            let ph = f / sr
            let c = fast_sin01(ph + 0.25)
            let s = fast_sin01(ph)
            let tau0 = MODE_TAU[k] * tau_pitch * patch.decay_scale
            let tau = if MODE_OCT[k] > 2.0 { tau0 * patch.clang_scale } else { tau0 }
            let tau_safe = if tau < 0.015 { 0.015 } else { tau }
            let d = fast_exp(-patch.dt / tau_safe)
            let gain0 = MODE_AMP[k] * fast_exp2(MODE_OCT[k] * patch.bright_slope)
            let gain1 = if MODE_PARTNER[k] > 0.5 { gain0 * patch.partner_weight } else { gain0 }
            let gain2 = if MODE_OCT[k] > 0.1 { gain1 * vel_hi } else { gain1 }
            let g = gain2 * MODAL_GAIN
            let cp = fast_sin01(MODE_PHASE01[k] + 0.25)
            let sp = fast_sin01(MODE_PHASE01[k])
            st.re[idx] = g * cp
            st.im[idx] = g * sp
            st.cw[idx] = c * d
            st.sw[idx] = s * d
            let pan = clamp_f32(MODE_PAN[k] * patch.width, -1.0, 1.0)
            let ang = (pan + 1.0) * 0.78539816
            let ang01 = ang * INV_TAU_F32
            st.gl[idx] = fast_sin01(ang01 + 0.25) * 1.41421356
            st.gr[idx] = fast_sin01(ang01) * 1.41421356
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
            vl += ni * st.gl[idx]
            vr += ni * st.gr[idx]
        }
        let ns = st.noise[v]
        let w = next_noise(mut ns)
        st.noise[v] = w
        let nf = ((w >> 40u32).to_f32() * (1.0 / 8388608.0)) - 1.0
        let prev = st.prev_noise[v]
        let lp = prev + patch.mallet_a * (nf - prev)
        st.prev_noise[v] = lp
        let noise_part = lp * patch.strike_level * st.strike_env[v] * MODAL_GAIN
        let g = st.env_amp[v] * st.rel_gain[v] * st.velocity[v]
        ml_tot += (vl + noise_part) * g
        mr_tot += (vr + noise_part) * g
    }
    let xl = ml_tot
    let xr = mr_tot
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
    name: "orchestral_chimes_plugin"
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
"$BLOOD" build orchestral_chimes_plugin --emit staticlib -o libmgplugin.a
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
"$BLOOD" build orchestral_chimes_plugin --emit staticlib -o libmgplugin.a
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
    ap.add_argument("--out", default=os.path.expanduser("~/Documents/SoundMatch"))
    ap.add_argument("--name", default="OrchestralChimes")
    ap.add_argument("--display", default="Orchestral Chimes")
    ap.add_argument("--id", default="com.soundmatch.orchestral-chimes")
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--no-gui", action="store_true")
    args = ap.parse_args()
    on_linux = sys.platform.startswith("linux")

    modes = build_modes()
    n_modes = len(modes["ratio"])
    total = n_modes * N_VOICES
    tables = {
        "__NMODES__": n_modes,
        "__NVOICES__": N_VOICES,
        "__NPARAMS__": len(PARAM_NAMES),
        "__MODAL_GAIN__": f32(MODAL_GAIN),
        "__TOTALMODES__": total,
        "__PARAM_NAMES__": "\n".join(
            "    " + ", ".join(f'"{s}"' for s in PARAM_NAMES[i:i + 5]) +
            ("," if i + 5 < len(PARAM_NAMES) else "")
            for i in range(0, len(PARAM_NAMES), 5)
        ),
        "__MODE_RATIO__": array_text(modes["ratio"]),
        "__MODE_OCT__": array_text(modes["oct"]),
        "__MODE_AMP__": array_text(modes["amp"]),
        "__MODE_TAU__": array_text(modes["tau"]),
        "__MODE_PARTNER__": array_text(modes["partner"]),
        "__MODE_DETUNE__": array_text(modes["detune"]),
        "__MODE_PHASE01__": array_text(modes["phase01"]),
        "__MODE_PAN__": array_text(modes["pan"]),
    }

    def sub(text, **kw):
        for k, v in kw.items():
            text = text.replace(k, str(v))
        return text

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
                  "@DESCRIPTION@": "Tubular-bell modal synthesizer with split inharmonic modes and mallet strike."})

    out_root = os.path.abspath(os.path.expanduser(args.out))
    proj = os.path.join(out_root, args.name + ".source")
    os.makedirs(proj, exist_ok=True)
    open(os.path.join(proj, "plugin.blood"), "w").write(blood)
    open(os.path.join(proj, "package.blood"), "w").write(PACKAGE_TEMPLATE)
    open(os.path.join(proj, "shim.c"), "w").write(shim)
    open(os.path.join(proj, "Info.plist"), "w").write(
        sub(PLIST_TEMPLATE, __NAME__=args.name, __ID__=args.id, __DISPLAY__=args.display))
    open(os.path.join(proj, "modes.json"), "w").write(json.dumps(modes, indent=1))
    if not args.no_gui:
        shutil.copyfile(os.path.join(HERE, "modal_gui.h"), os.path.join(proj, "modal_gui.h"))
        if not on_linux:
            shutil.copyfile(os.path.join(HERE, "chimes_gui.m"), os.path.join(proj, "gui.m"))
            hero_path = os.path.join(REPO, "assets", "chimes_hero.jpg")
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
            proj, os.path.join(REPO, "assets", "chimes_hero.rgba"), blood_bin)
        if linux_gui:
            print("Linux GUI: Blood pkg/ui helper staged (gui_helper + hero.rgba)")
    no_gui = args.no_gui or (on_linux and not linux_gui)
    build_tpl = BUILD_TEMPLATE if no_gui else BUILD_TEMPLATE_GUI
    build_sh = sub(build_tpl, __BLOOD__=blood_bin, __CLAP_INC__=clap_inc, __NAME__=args.name)
    bp = os.path.join(proj, "build.sh")
    open(bp, "w").write(build_sh)
    os.chmod(bp, 0o755)
    print(f"modes={n_modes} ratios={['%.3f' % r for r in modes['ratio'][:4]]}...")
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
