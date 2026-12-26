#!/usr/bin/env python3
"""Generate macOS app icons (.icns) for SoundMatch and CLAP Harness.

Run from the repo root:  python3 tools/make_icons.py
Writes assets/icons/<Name>.icns and assets/icons/<Name>_1024.png.
Requires Pillow and numpy; uses macOS `iconutil` to assemble the .icns.
"""
import math
import os
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "icons")
os.makedirs(OUT, exist_ok=True)

S = 2048  # supersampled master (output downscaled to 1024)
K = S / 1024.0


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(len(a)))


def linear_gradient(size, c0, c1, c2=None, angle_deg=135.0):
    """3-stop (or 2-stop) linear gradient RGBA image."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rad = math.radians(angle_deg)
    t = (xx / (w - 1)) * math.cos(rad) + (yy / (h - 1)) * math.sin(rad)
    t = (t - t.min()) / (t.max() - t.min())
    img = np.zeros((h, w, 4), dtype=np.float32)
    stops = [(0.0, np.array(c0, dtype=np.float32))]
    if c2 is None:
        stops.append((1.0, np.array(c1, dtype=np.float32)))
    else:
        stops.append((0.5, np.array(c1, dtype=np.float32)))
        stops.append((1.0, np.array(c2, dtype=np.float32)))
    out = np.zeros((h, w, 4), dtype=np.float32)
    for i in range(len(stops) - 1):
        t0, col0 = stops[i]
        t1, col1 = stops[i + 1]
        u = np.clip((t - t0) / (t1 - t0), 0.0, 1.0)
        mask = ((t >= t0) & (t <= t1)) | ((i == len(stops) - 2) & (t >= t0))
        blend = col0[None, None, :] * (1 - u[..., None]) + col1[None, None, :] * u[..., None]
        out = np.where(mask[..., None], blend, out)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


def rounded_mask(size, box, radius):
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle(box, radius=radius, fill=255)
    return mask


def soft_glow(size, draw_fn, blur, color):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    draw_fn(d)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    arr = np.array(layer, dtype=np.float32)
    arr[..., :3] = np.array(color[:3], dtype=np.float32)
    arr[..., 3] = np.clip(arr[..., 3] * (color[3] / 255.0 if len(color) > 3 else 1.0), 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def base_plate(bg_image, inset=64 * K, radius=210 * K):
    """Rounded-square app plate clipped from a full-bleed gradient."""
    size = bg_image.size
    mask = rounded_mask(size, (inset, inset, size[0] - inset, size[1] - inset), radius)
    plate = Image.new("RGBA", size, (0, 0, 0, 0))
    plate.paste(bg_image, (0, 0), mask)

    # Soft outer shadow (below plate) and subtle inner top rim.
    shadow = Image.new("RGBA", size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(shadow)
    ds.rounded_rectangle((inset, inset + 14 * K, size[0] - inset, size[1] - inset + 14 * K), radius=radius, fill=(0, 0, 0, 110))
    shadow = shadow.filter(ImageFilter.GaussianBlur(20 * K))
    out = Image.alpha_composite(shadow, plate)
    d = ImageDraw.Draw(out)
    d.rounded_rectangle((inset + 3 * K, inset + 3 * K, size[0] - inset - 3 * K, size[1] - inset - 3 * K), radius=radius - 3 * K, outline=(255, 255, 255, 36), width=int(5 * K))
    return out, mask


def sparkle(d, cx, cy, r, fill):
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.28
        pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
    d.polygon(pts, fill=fill)


def thick_arc(d, cx, cy, r, a0_deg, a1_deg, width, fill):
    bbox = (cx - r, cy - r, cx + r, cy + r)
    d.arc(bbox, start=a0_deg, end=a1_deg, fill=fill, width=int(width))
    for ang in (a0_deg, a1_deg):
        rad = math.radians(ang)
        px = cx + math.cos(rad) * r
        py = cy + math.sin(rad) * r
        rr = width / 2.0
        d.ellipse((px - rr, py - rr, px + rr, py + rr), fill=fill)


def thick_line(d, p0, p1, width, fill):
    d.line((p0, p1), fill=fill, width=int(width))
    rr = width / 2.0
    for (x, y) in (p0, p1):
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=fill)


def soundmatch_icon():
    bg = linear_gradient((S, S), (22, 20, 56, 255), (58, 36, 160, 255), (124, 58, 237, 255), angle_deg=130.0)
    # Cool radial glow top-left-ish
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dist = np.sqrt((xx - S * 0.30) ** 2 + (yy - S * 0.26) ** 2)
    glow = np.clip(1.0 - dist / (S * 0.62), 0.0, 1.0) ** 2.2
    arr = np.array(bg, dtype=np.float32)
    arr[..., 0] = np.clip(arr[..., 0] + glow * 26, 0, 255)
    arr[..., 1] = np.clip(arr[..., 1] + glow * 120, 0, 255)
    arr[..., 2] = np.clip(arr[..., 2] + glow * 150, 0, 255)
    bg = Image.fromarray(arr.astype(np.uint8), "RGBA")
    img, mask = base_plate(bg)

    # Faint orbit ring behind the waveform.
    ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ring)
    thick_arc(dr, S / 2, S / 2, 366 * K, 205, 325, 10 * K, (255, 255, 255, 58))
    thick_arc(dr, S / 2, S / 2, 366 * K, 40, 118, 10 * K, (255, 255, 255, 96))
    # arrow head at end of second arc (118 deg)
    ang = math.radians(118)
    tipx = S / 2 + math.cos(ang) * 366 * K
    tipy = S / 2 + math.sin(ang) * 366 * K
    for da in (-11, 11):
        a2 = math.radians(118 + da)
        px = S / 2 + math.cos(a2) * 366 * K
        py = S / 2 + math.sin(a2) * 366 * K
        thick_line(dr, (tipx, tipy), (px, py), 10 * K, (255, 255, 255, 96))
    img = Image.alpha_composite(img, ring)

    # Waveform bars: gradient cyan -> white -> pink, left to right.
    n = 9
    heights = [0.26, 0.48, 0.76, 1.0, 0.86, 0.62, 0.40, 0.60, 0.30]
    bar_w = 52 * K
    gap = 26 * K
    total_w = n * bar_w + (n - 1) * gap
    x0 = S / 2 - total_w / 2
    cy = S / 2
    max_h = 470 * K
    grad = linear_gradient((S, S), (56, 217, 240, 255), (248, 250, 252, 255), (244, 114, 182, 255), angle_deg=0.0)

    def bar_rects(inset=0):
        rects = []
        for i, hfrac in enumerate(heights):
            h = max_h * hfrac
            x = x0 + i * (bar_w + gap)
            rects.append((x, cy - h / 2, x + bar_w, cy + h / 2))
        return rects

    rects = bar_rects()
    # Glow layer behind bars.
    def draw_bars(d):
        for r in rects:
            d.rounded_rectangle(r, radius=bar_w / 2, fill=(120, 220, 255, 150))
    img = Image.alpha_composite(img, soft_glow((S, S), draw_bars, 26 * K, (120, 210, 255, 125)))

    bars_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bmask = Image.new("L", (S, S), 0)
    db = ImageDraw.Draw(bmask)
    for r in rects:
        db.rounded_rectangle(r, radius=bar_w / 2, fill=255)
    bars_layer.paste(grad, (0, 0), bmask)
    # Subtle top sheen on each bar.
    dsh = ImageDraw.Draw(bars_layer)
    for r in rects:
        dsh.rounded_rectangle((r[0] + 7 * K, r[1] + 7 * K, r[0] + bar_w * 0.42, r[3] - 7 * K), radius=bar_w * 0.2, fill=(255, 255, 255, 46))
    img = Image.alpha_composite(img, bars_layer)

    # Sparkles: learning / magic.
    sp = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dsp = ImageDraw.Draw(sp)
    sparkle(dsp, 792 * K, 250 * K, 62 * K, (253, 224, 71, 255))
    sparkle(dsp, 848 * K, 330 * K, 27 * K, (255, 255, 255, 220))
    sparkle(dsp, 246 * K, 792 * K, 38 * K, (255, 255, 255, 200))
    img = Image.alpha_composite(img, soft_glow((S, S), lambda d: (sparkle(d, 792 * K, 250 * K, 78 * K, (253, 224, 71, 170))), 24 * K, (253, 224, 71, 120)))
    img = Image.alpha_composite(img, sp)
    # Re-clip to plate so glow never leaves the rounded square.
    clipped = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    clipped.paste(img, (0, 0), mask)
    return clipped


def harness_icon():
    bg = linear_gradient((S, S), (8, 15, 32, 255), (15, 76, 104, 255), (20, 184, 166, 255), angle_deg=130.0)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dist = np.sqrt((xx - S * 0.72) ** 2 + (yy - S * 0.24) ** 2)
    glow = np.clip(1.0 - dist / (S * 0.60), 0.0, 1.0) ** 2.2
    arr = np.array(bg, dtype=np.float32)
    arr[..., 0] = np.clip(arr[..., 0] + glow * 40, 0, 255)
    arr[..., 1] = np.clip(arr[..., 1] + glow * 130, 0, 255)
    arr[..., 2] = np.clip(arr[..., 2] + glow * 120, 0, 255)
    bg = Image.fromarray(arr.astype(np.uint8), "RGBA")
    img, mask = base_plate(bg)

    cx, cy = S / 2, S * 0.455
    r_track = 248 * K
    ring_w = 42 * K

    # Outer tick marks around the 270-degree sweep.
    ticks = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dt = ImageDraw.Draw(ticks)
    for i in range(11):
        frac = i / 10.0
        ang_deg = 135 + 270 * frac
        rad = math.radians(ang_deg)
        outer = r_track + ring_w / 2 + 34 * K
        inner = r_track + ring_w / 2 + 16 * K
        active = frac <= 0.72
        col = (253, 191, 36, 255) if active else (255, 255, 255, 120)
        p0 = (cx + math.cos(rad) * inner, cy + math.sin(rad) * inner)
        p1 = (cx + math.cos(rad) * outer, cy + math.sin(rad) * outer)
        thick_line(dt, p0, p1, 10 * K, col)
    img = Image.alpha_composite(img, ticks)

    # Track ring and active arc.
    ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ring)
    thick_arc(dr, cx, cy, r_track, 135, 405, ring_w, (255, 255, 255, 44))
    # Bright active arc, value 0.72 of the sweep (135..329 deg).
    glow_arc = soft_glow((S, S), lambda d: thick_arc(d, cx, cy, r_track, 135, 329, ring_w, (253, 191, 36, 255)), 26 * K, (253, 191, 36, 140))
    img = Image.alpha_composite(img, glow_arc)
    thick_arc(dr, cx, cy, r_track, 135, 329, ring_w, (253, 191, 36, 255))
    img = Image.alpha_composite(img, ring)

    # Knob body shadow + light knob disc with gradient.
    body_r = 188 * K
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ds = ImageDraw.Draw(shadow)
    ds.ellipse((cx - body_r, cy - body_r + 18 * K, cx + body_r, cy + body_r + 18 * K), fill=(0, 0, 0, 140))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18 * K))
    img = Image.alpha_composite(img, shadow)

    knob_grad = linear_gradient((S, S), (250, 252, 255, 255), (226, 232, 240, 255), (168, 181, 199, 255), angle_deg=110.0)
    knob_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    kmask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(kmask).ellipse((cx - body_r, cy - body_r, cx + body_r, cy + body_r), fill=255)
    knob_layer.paste(knob_grad, (0, 0), kmask)
    dk = ImageDraw.Draw(knob_layer)
    dk.ellipse((cx - body_r, cy - body_r, cx + body_r, cy + body_r), outline=(255, 255, 255, 200), width=int(5 * K))
    # faint inner ring
    r_inner = body_r * 0.80
    dk.ellipse((cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner), outline=(148, 163, 184, 120), width=int(4 * K))
    img = Image.alpha_composite(img, knob_layer)

    # Pointer: dark tapered bar with round cap from hub toward 329 degrees.
    ang = math.radians(135 + 270 * 0.72)
    p0 = (cx + math.cos(ang) * 42 * K, cy + math.sin(ang) * 42 * K)
    p1 = (cx + math.cos(ang) * (body_r - 42 * K), cy + math.sin(ang) * (body_r - 42 * K))
    ptr = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dp = ImageDraw.Draw(ptr)
    thick_line(dp, p0, p1, 26 * K, (15, 23, 42, 255))
    # hub dot
    hub = 26 * K
    dp.ellipse((cx - hub, cy - hub, cx + hub, cy + hub), fill=(15, 23, 42, 255))
    img = Image.alpha_composite(img, ptr)

    # Mini equalizer bars below the knob (audio output).
    bars_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    db = ImageDraw.Draw(bars_layer)
    bar_heights = [0.50, 0.82, 0.62, 1.0, 0.44]
    bw = 46 * K
    gap = 22 * K
    total = len(bar_heights) * bw + (len(bar_heights) - 1) * gap
    bx0 = S / 2 - total / 2
    baseline = 886 * K
    maxh = 118 * K
    grad_b = linear_gradient((S, S), (103, 232, 249, 255), (45, 212, 191, 255), (253, 191, 36, 255), angle_deg=0.0)
    bmask = Image.new("L", (S, S), 0)
    dbm = ImageDraw.Draw(bmask)
    for i, hf in enumerate(bar_heights):
        h = maxh * hf
        x = bx0 + i * (bw + gap)
        dbm.rounded_rectangle((x, baseline - h, x + bw, baseline), radius=bw / 2, fill=255)
    bars_layer.paste(grad_b, (0, 0), bmask)
    img = Image.alpha_composite(img, bars_layer)

    # Small sparkle top-left.
    sp = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sparkle(ImageDraw.Draw(sp), 236 * K, 236 * K, 46 * K, (255, 255, 255, 215))
    img = Image.alpha_composite(img, sp)

    clipped = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    clipped.paste(img, (0, 0), mask)
    return clipped



def scoretodaw_icon():
    """Cute beamed eighth-note pair with a smiling face on a warm pink-coral-amber plate."""
    bg = linear_gradient((S, S), (255, 104, 134, 255), (255, 158, 112, 255), (255, 211, 110, 255), angle_deg=135.0)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dist = np.sqrt((xx - S * 0.32) ** 2 + (yy - S * 0.24) ** 2)
    glow = np.clip(1.0 - dist / (S * 0.62), 0.0, 1.0) ** 2.2
    arr = np.array(bg, dtype=np.float32)
    arr[..., 0] = np.clip(arr[..., 0] + glow * 10, 0, 255)
    arr[..., 1] = np.clip(arr[..., 1] + glow * 55, 0, 255)
    arr[..., 2] = np.clip(arr[..., 2] + glow * 80, 0, 255)
    bg = Image.fromarray(arr.astype(np.uint8), "RGBA")
    img, mask = base_plate(bg)

    # Soft white halo behind the note.
    halo = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dh = ImageDraw.Draw(halo)
    dh.ellipse((S * 0.5 - 430 * K, S * 0.52 - 430 * K, S * 0.5 + 430 * K, S * 0.52 + 430 * K), fill=(255, 255, 255, 46))
    halo = halo.filter(ImageFilter.GaussianBlur(30 * K))
    img = Image.alpha_composite(img, halo)

    # Five wavy staff lines in low alpha behind the note.
    staff = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ds = ImageDraw.Draw(staff)
    for li in range(5):
        base_y = S * 0.52 + (li - 2) * 62 * K
        pts = []
        for px in range(0, 241):
            x = S * 0.16 + (S * 0.68) * px / 240.0
            y = base_y - 0.10 * (x - S * 0.5) + 22 * K * math.sin((x / S) * math.pi * 2.2)
            pts.append((x, y))
        ds.line(pts, fill=(255, 255, 255, 58), width=int(11 * K), joint="curve")
    img = Image.alpha_composite(img, staff)

    # Note drawn upright on its own layer, then rotated slightly for playfulness.
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cream = (255, 250, 240, 255)
    shade = (255, 226, 196, 255)
    face = (91, 35, 51, 255)
    blush = (255, 143, 163, 190)

    # Geometry in 1024-space (scaled by K): two plump noteheads, two stems, a thick beam.
    left_head = (348.0 * K, 704.0 * K, 106.0 * K, 80.0 * K)
    right_head = (688.0 * K, 660.0 * K, 106.0 * K, 80.0 * K)
    stem_w = 58.0 * K
    d.rounded_rectangle((414.0 * K, 322.0 * K, 414.0 * K + stem_w, 704.0 * K), radius=stem_w / 2, fill=cream)
    d.rounded_rectangle((754.0 * K, 278.0 * K, 754.0 * K + stem_w, 660.0 * K), radius=stem_w / 2, fill=cream)
    thick_line(d, (443.0 * K, 352.0 * K), (783.0 * K, 308.0 * K), 86.0 * K, cream)
    thick_line(d, (443.0 * K, 374.0 * K), (783.0 * K, 330.0 * K), 10.0 * K, shade)

    for (cx, cy, rx, ry) in (left_head, right_head):
        # soft shadow behind the notehead
        d.ellipse((cx - rx + 7 * K, cy - ry + 11 * K, cx + rx + 7 * K, cy + ry + 11 * K), fill=(150, 50, 60, 64))
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=cream)
        # light lower shading arc
        d.arc((cx - rx + 8 * K, cy - ry + 8 * K, cx + rx - 8 * K, cy + ry - 8 * K), start=20, end=160, fill=shade, width=int(9 * K))
        # cute face: eyes with highlights, blush cheeks, tiny smile
        ex = rx * 0.34
        ey = -ry * 0.12
        ew = rx * 0.095
        eh = ry * 0.17
        for dx in (-ex, ex):
            d.ellipse((cx + dx - ew, cy + ey - eh, cx + dx + ew, cy + ey + eh), fill=face)
            d.ellipse((cx + dx - ew * 0.25, cy + ey - eh * 0.65, cx + dx + ew * 0.35, cy + ey - eh * 0.05), fill=(255, 255, 255, 230))
        for dx in (-ex * 1.72, ex * 1.72):
            by = cy + ry * 0.26
            d.ellipse((cx + dx - rx * 0.16, by - ry * 0.10, cx + dx + rx * 0.16, by + ry * 0.10), fill=blush)
        d.arc((cx - rx * 0.22, cy + ry * 0.06, cx + rx * 0.22, cy + ry * 0.46), start=25, end=155, fill=face, width=int(7 * K))

    # Rotate the note layer around the image centre for a playful tilt.
    layer = layer.rotate(-8.0, resample=Image.BICUBIC, center=(S * 0.5, S * 0.5))

    # Soft drop shadow of the rotated note.
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shadow.paste(layer, (0, int(16 * K)), layer.split()[3])
    arrs = np.array(shadow, dtype=np.float32)
    arrs[..., :3] = np.array([120, 35, 55], dtype=np.float32)
    arrs[..., 3] = np.clip(arrs[..., 3] * 0.45, 0, 255)
    shadow = Image.fromarray(arrs.astype(np.uint8), "RGBA").filter(ImageFilter.GaussianBlur(14 * K))
    img = Image.alpha_composite(img, shadow)
    img = Image.alpha_composite(img, layer)

    # Sparkles around the note.
    sp = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dsp = ImageDraw.Draw(sp)
    sparkle(dsp, 300 * K, 300 * K, 58 * K, (255, 255, 255, 235))
    sparkle(dsp, 840 * K, 270 * K, 62 * K, (255, 246, 170, 255))
    sparkle(dsp, 892 * K, 362 * K, 26 * K, (255, 255, 255, 220))
    sparkle(dsp, 205 * K, 790 * K, 30 * K, (255, 255, 255, 210))
    sparkle(dsp, 880 * K, 640 * K, 24 * K, (255, 255, 255, 210))
    # Tiny heart.
    hx, hy, hr = 856 * K, 790 * K, 44 * K
    dsp.ellipse((hx - hr, hy - hr, hx, hy + hr * 0.2), fill=(255, 255, 255, 220))
    dsp.ellipse((hx, hy - hr, hx + hr, hy + hr * 0.2), fill=(255, 255, 255, 220))
    dsp.polygon([(hx - hr * 0.95, hy - hr * 0.05), (hx + hr * 0.95, hy - hr * 0.05), (hx, hy + hr * 1.05)], fill=(255, 255, 255, 220))
    img = Image.alpha_composite(img, sp)

    clipped = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    clipped.paste(img, (0, 0), mask)
    return clipped


def write_iconset(master, name):
    out_icns = os.path.join(OUT, name + ".icns")
    master.resize((1024, 1024), Image.LANCZOS).save(os.path.join(OUT, name + "_1024.png"))
    sizes = [(16, "icon_16x16.png"), (32, "icon_16x16@2x.png"), (32, "icon_32x32.png"),
             (64, "icon_32x32@2x.png"), (128, "icon_128x128.png"), (256, "icon_128x128@2x.png"),
             (256, "icon_256x256.png"), (512, "icon_256x256@2x.png"), (512, "icon_512x512.png"),
             (1024, "icon_512x512@2x.png")]
    with tempfile.TemporaryDirectory() as td:
        iconset = os.path.join(td, "AppIcon.iconset")
        os.makedirs(iconset)
        for px, fname in sizes:
            master.resize((px, px), Image.LANCZOS).save(os.path.join(iconset, fname))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", out_icns], check=True)
    print("wrote", out_icns)


if __name__ == "__main__":
    write_iconset(soundmatch_icon(), "SoundMatch")
    write_iconset(harness_icon(), "CLAPHarness")
    write_iconset(scoretodaw_icon(), "ScoreToDAW")
