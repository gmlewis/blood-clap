#!/usr/bin/env python3
"""Render the blood-clap mascot: all ten CLAP plugin hero artworks orbiting a glossy
central drop of red blood. Writes assets/blood-clap-mascot.png (2048x2048).

Requires numpy + Pillow; the hero JPEGs and Avenir Next (macOS) are optional for captions
(otherwise a Pillow default font is used).
"""
import math, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ASSETS = os.path.join(REPO, "assets")

W = H = 2048
CX, CY = 1024.0, 1010.0
ORBIT_R = 742.0
DROP_S = 200.0
DROP_T = 2.0
DROP_B = 0.95
DROP_YC = (DROP_B - DROP_T) * 0.5


def _orbit_pt(deg):
    a = math.radians(deg)
    return (CX + ORBIT_R * math.cos(a), CY + ORBIT_R * math.sin(a))


# All ten CLAP plugin hero artworks, clockwise from the top.
MED = [
    ("modal_gong_hero.jpg", "MODAL GONG", _orbit_pt(-90), 145.0, (660.0, 660.0), (255, 190, 108)),
    ("chimes_hero.jpg", "ORCHESTRAL CHIMES", _orbit_pt(-54), 145.0, (635.0, 680.0), (255, 211, 134)),
    ("handbell_hero.jpg", "HANDBELL CHOIR", _orbit_pt(-18), 145.0, (630.0, 680.0), (255, 199, 114)),
    ("musicbox_hero.jpg", "MUSIC BOX", _orbit_pt(18), 145.0, (650.0, 680.0), (240, 170, 105)),
    ("celesta_hero.jpg", "CELESTA", _orbit_pt(54), 145.0, (650.0, 700.0), (235, 200, 150)),
    ("churchorgan_hero.jpg", "CHURCH ORGAN", _orbit_pt(90), 145.0, (630.0, 680.0), (215, 175, 110)),
    ("pipeorgan_hero.jpg", "PIPE ORGAN", _orbit_pt(126), 145.0, (620.0, 680.0), (210, 195, 220)),
    ("marimba_hero.jpg", "MARIMBA", _orbit_pt(162), 145.0, (610.0, 700.0), (240, 170, 105)),
    ("vibraphone_hero.jpg", "VIBRAPHONE", _orbit_pt(198), 145.0, (590.0, 720.0), (175, 205, 240)),
    ("dulcimer_hero.jpg", "DULCIMER", _orbit_pt(234), 145.0, (565.0, 740.0), (240, 190, 120)),
]


def clamp01(x):
    return np.clip(x, 0.0, 1.0)


def smoothstep(e0, e1, x):
    t = clamp01((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def normalize(v):
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-9)


# ------------------------------------------------------------------ background
def make_background():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    x = (xx - CX) / (W * 0.5)
    y = (yy - CY) / (H * 0.5)
    r = np.sqrt(x * x + y * y)
    top = np.array([0.005, 0.007, 0.019], dtype=np.float32)
    bot = np.array([0.014, 0.003, 0.008], dtype=np.float32)
    v = clamp01(yy / H)[..., None]
    bg = top[None, None, :] * (1.0 - v) + bot[None, None, :] * v
    # central crimson/orange aura
    glow = np.exp(-((x / 0.38) ** 2 + ((y + 0.02) / 0.42) ** 2))
    glow2 = np.exp(-((x / 0.20) ** 2 + ((y + 0.02) / 0.23) ** 2))
    bg += glow[..., None] * np.array([0.36, 0.020, 0.022], dtype=np.float32) * 0.50
    bg += glow2[..., None] * np.array([0.58, 0.035, 0.024], dtype=np.float32) * 0.34
    # soft colored aura around each plugin medallion
    for _src, _label, (mx, my), _rad, _crop, accent in MED:
        d2 = ((xx - mx) ** 2 + (yy - my) ** 2) / (470.0 * 470.0)
        col = np.array(accent, dtype=np.float32) / 255.0 * 0.30
        bg += np.exp(-d2)[..., None] * col * 0.22
    # soft orbital halo
    orbd = np.abs(np.sqrt((xx - CX) ** 2 + (yy - CY) ** 2) - ORBIT_R)
    ring = np.exp(-(orbd / 40.0) ** 2) * 0.065
    bg += ring[..., None] * np.array([0.95, 0.55, 0.22], dtype=np.float32)
    # cool top-left fill
    cool = np.exp(-(((xx - 240.0) / 760.0) ** 2 + ((yy - 120.0) / 520.0) ** 2)) * 0.09
    bg += cool[..., None] * np.array([0.35, 0.52, 1.0], dtype=np.float32)
    # fine grain
    rng = np.random.default_rng(4207)
    bg += (rng.random((H, W, 1), dtype=np.float32) - 0.5) * 0.04
    # vignette
    vig = 1.0 - 0.66 * smoothstep(0.52, 1.42, r)
    bg *= vig[..., None]
    bg = 1.0 - np.exp(-np.maximum(bg, 0.0) * 1.06)
    bg = np.power(clamp01(bg), 1.0 / 2.2)
    return Image.fromarray((clamp01(bg) * 255.0 + 0.5).astype(np.uint8), "RGB")


# ------------------------------------------------------------------ blood drop
def drop_width(y, T=DROP_T, B=DROP_B):
    top = y < 0.0
    w_top = 1.0 - (y / T) ** 2
    w_bot = np.sqrt(np.maximum(1.0 - (y / B) ** 2, 0.0))
    w = np.where(top, w_top, w_bot)
    dw = np.where(top, -2.0 * y / (T * T), -y / (B * B * np.maximum(w_bot, 1e-4)))
    valid = (y >= -T) & (y <= B)
    return np.where(valid, np.maximum(w, 0.0), 0.0), np.where(valid, dw, 0.0)


def env_look(rd):
    """Simple studio environment for liquid reflections."""
    rx, ry, rz = rd[..., 0], rd[..., 1], rd[..., 2]
    up = clamp01(rz * 0.5 + 0.5)
    e = np.zeros(rd.shape, dtype=np.float32)
    e += (0.045 + 0.13 * up)[..., None] * np.array([0.12, 0.16, 0.28], dtype=np.float32)
    def lobe(dx, dy, dz, power, amp, col):
        d = clamp01(rx * dx + ry * dy + rz * dz)
        return (d ** power * amp)[..., None] * np.array(col, dtype=np.float32)
    # big white/pink softbox upper-left
    e += lobe(-0.50, -0.67, 0.55, 26.0, 2.5, (1.0, 0.93, 0.86))
    e += lobe(-0.50, -0.67, 0.55, 7.0, 0.20, (1.0, 0.86, 0.72))
    # warm gold key from upper-right (medallion light)
    e += lobe(0.72, -0.38, 0.42, 46.0, 1.35, (1.0, 0.60, 0.22))
    # small crisp strip on the right
    e += lobe(0.80, 0.18, 0.55, 140.0, 2.0, (1.0, 0.84, 0.64))
    # warm red bounce from lower-right / below
    e += lobe(0.38, 0.78, 0.28, 12.0, 0.95, (1.0, 0.12, 0.045))
    # gold hint from bottom medallion
    e += lobe(0.0, 0.82, 0.45, 70.0, 0.85, (1.0, 0.62, 0.26))
    return e


def render_drop(cx, cy, S, T=DROP_T, B=DROP_B, ss=2):
    """Returns a final-size RGBA PIL layer with the glossy drop centered at (cx, cy)
    (cy is the widest-point center)."""
    yc = (B - T) * 0.5
    half_w = int(S * 1.08) + 80
    half_h = int((T + B) * 0.5 * S) + 90
    top = half_h
    bottom = half_h
    rw, rh = 2 * half_w, top + bottom
    W2, H2 = rw * ss, rh * ss
    cols = (np.arange(W2, dtype=np.float32) + 0.5) / ss - half_w
    rows = (np.arange(H2, dtype=np.float32) + 0.5) / ss - top
    X = np.broadcast_to(cols[None, :] / S, (H2, W2))
    Y = np.broadcast_to(rows[:, None] / S + yc, (H2, W2))
    w, dw = drop_width(Y, T, B)
    inside = (np.abs(X) < w) & (Y > -T) & (Y < B)
    # clamp coordinates for stable shading outside the silhouette
    Xs = np.clip(X, -np.maximum(w, 1e-5) * 0.999, np.maximum(w, 1e-5) * 0.999)
    z = np.sqrt(np.maximum(w * w - Xs * Xs, 0.0))
    nx = Xs
    ny = -w * dw
    nz = np.maximum(z, 1e-4)
    N = normalize(np.stack([nx, ny, nz], axis=-1))
    Nx, Ny, Nz = N[..., 0], N[..., 1], N[..., 2]

    L1 = normalize([-0.52, -0.68, 0.60])
    L2 = normalize([0.74, 0.05, 0.62])
    L3 = normalize([0.20, 0.80, 0.36])
    ndl1 = clamp01(Nx * L1[0] + Ny * L1[1] + Nz * L1[2])
    ndl2 = clamp01(Nx * L2[0] + Ny * L2[1] + Nz * L2[2])
    ndl3 = clamp01(Nx * L3[0] + Ny * L3[1] + Nz * L3[2])
    H1 = normalize(L1 + np.array([0, 0, 1], dtype=np.float32))
    H2 = normalize(L2 + np.array([0, 0, 1], dtype=np.float32))
    H3 = normalize(L3 + np.array([0, 0, 1], dtype=np.float32))
    spec1 = clamp01(Nx * H1[0] + Ny * H1[1] + Nz * H1[2]) ** 420 * 3.0
    spec2 = clamp01(Nx * H2[0] + Ny * H2[1] + Nz * H2[2]) ** 240 * 1.4
    spec3 = clamp01(Nx * H3[0] + Ny * H3[1] + Nz * H3[2]) ** 120 * 0.75
    fres = 0.035 + 0.965 * (1.0 - clamp01(Nz)) ** 4.5
    # reflection vector: R = 2 (N.V) N - V, V=(0,0,1)
    Rw = np.stack([2.0 * Nz * Nx, 2.0 * Nz * Ny, 2.0 * Nz * Nz - 1.0], axis=-1)
    env = env_look(Rw)

    # blood body: deep oxblood rim, glowing crimson core, backlit ruby transmission
    thick = clamp01(z)
    core = smoothstep(0.05, 0.90, thick)
    deep = np.array([0.055, 0.0002, 0.0012], dtype=np.float32)
    bright = np.array([0.55, 0.0035, 0.010], dtype=np.float32)
    hot = np.array([0.96, 0.065, 0.014], dtype=np.float32)
    body = deep[None, None, :] + (bright - deep)[None, None, :] * (
        0.06 + 0.64 * ndl1 + 0.30 * core)[..., None]
    body *= (0.30 + 0.70 * ndl1)[..., None]
    trans = hot[None, None, :] * (
        0.17 * core * clamp01(0.12 + 0.88 * ndl2) +
        0.09 * core * ndl3 + 0.02 * core)[..., None]
    # bright caustic near the bottom-right inside the bulb
    caust = np.exp(-(((X + 0.20) / 0.38) ** 2 + ((Y - 0.52) / 0.26) ** 2)) * core
    trans += caust[..., None] * hot[None, None, :] * 0.20
    refl = env * fres[..., None] * 1.18
    spec = (spec1[..., None] * np.array([1.0, 0.96, 0.93], dtype=np.float32) +
            spec2[..., None] * np.array([1.0, 0.72, 0.40], dtype=np.float32) +
            spec3[..., None] * np.array([1.0, 0.22, 0.10], dtype=np.float32))
    # thin luminous rim halo
    rim = ((1.0 - clamp01(Nz)) ** 3.0) * (0.30 + 0.70 * clamp01(ndl1)) * 0.18
    col = body + trans + refl + spec + rim[..., None] * np.array([1.0, 0.16, 0.10], dtype=np.float32)
    # a small crisp liquid highlight on the upper-left shoulder
    hl = np.exp(-(((X + 0.36) / 0.036) ** 2 + ((Y + 0.78) / 0.17) ** 2)) * 0.95
    hl2 = np.exp(-(((X + 0.22) / 0.022) ** 2 + ((Y + 1.08) / 0.070) ** 2)) * 1.20
    hl3 = np.exp(-(((X - 0.36) / 0.050) ** 2 + ((Y - 0.16) / 0.14) ** 2)) * 0.55
    hl4 = np.exp(-(((X + 0.42) / 0.020) ** 2 + ((Y + 0.52) / 0.055) ** 2)) * 2.2
    col += (hl + hl2 + hl4)[..., None] * np.array([1.0, 0.97, 0.95], dtype=np.float32)
    col += hl3[..., None] * np.array([1.0, 0.72, 0.38], dtype=np.float32)
    col *= (0.72 + 0.28 * clamp01(Nz ** 0.45))[..., None]
    col = 1.0 - np.exp(-np.maximum(col, 0.0) * 1.12)
    col = np.power(clamp01(col), 1.0 / 2.2)
    rgb = (clamp01(col) * 255.0 + 0.5).astype(np.uint8)
    alpha = (inside.astype(np.float32) * 255.0 + 0.5).astype(np.uint8)
    rgba = np.dstack([rgb, alpha])
    layer = Image.fromarray(rgba, "RGBA").resize((rw, rh), Image.LANCZOS)
    # paste into a full-canvas layer
    full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    full.alpha_composite(layer, (int(round(cx)) - half_w, int(round(cy)) - top))
    return full


# ------------------------------------------------------------------ medallions
def circle_mask(size, cx, cy, r, ss=3):
    m = Image.new("L", (size * ss, size * ss), 0)
    d = ImageDraw.Draw(m)
    d.ellipse([(cx - r) * ss, (cy - r) * ss, (cx + r) * ss, (cy + r) * ss], fill=255)
    return m.resize((size, size), Image.LANCZOS)


def make_medallion(src_name, crop_center, radius):
    hero = Image.open(os.path.join(ASSETS, src_name)).convert("RGB")
    # crop a square around the instrument (source artwork is 2080x1320)
    half = 560
    cx, cy = crop_center
    box = (int(cx - half), int(cy - half), int(cx + half), int(cy + half))
    crop = hero.crop(box).resize((int(radius * 4), int(radius * 4)), Image.LANCZOS)
    size = crop.size[0]
    # inner vignette to seat the artwork in the dark medallion
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    nx = (xx - size * 0.5) / (size * 0.5)
    ny = (yy - size * 0.5) / (size * 0.5)
    rr = np.sqrt(nx * nx + ny * ny)
    arr = np.asarray(crop).astype(np.float32) / 255.0
    arr *= (1.0 - 0.34 * smoothstep(0.60, 1.02, rr))[..., None]
    crop = Image.fromarray((clamp01(arr) * 255.0 + 0.5).astype(np.uint8), "RGB")
    mask = circle_mask(size, size * 0.5, size * 0.5, size * 0.5 - 2)
    crop.putalpha(mask)
    # downscale the 4x medallion to 1x final diameter for smooth edges
    final = crop.resize((int(radius * 2), int(radius * 2)), Image.LANCZOS)
    return final


def paste_medallion(canvas, center, radius, med_img, accent):
    cx, cy = center
    # shadow + warm glow behind the medallion
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(sh)
    rr = radius + 26
    d.ellipse([cx - rr, cy - rr + 16, cx + rr, cy + rr + 16], fill=(0, 0, 0, 190))
    sh = sh.filter(ImageFilter.GaussianBlur(34))
    canvas.alpha_composite(sh)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    rg = radius + 22
    dg.ellipse([cx - rg, cy - rg, cx + rg, cy + rg], fill=(accent[0], accent[1], accent[2], 68))
    glow = glow.filter(ImageFilter.GaussianBlur(38))
    canvas.alpha_composite(glow)
    # crisp bronze/gold rim drawn at 2x then downscaled
    SS = 2
    rim = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    dr = ImageDraw.Draw(rim)
    def ell(rad, width, col):
        dr.ellipse([(cx - rad) * SS, (cy - rad) * SS, (cx + rad) * SS, (cy + rad) * SS],
                   outline=col, width=int(round(width * SS)))
    ell(radius + 10, 12, (24, 15, 8, 255))
    ell(radius + 5, 7, (172, 112, 44, 255))
    ell(radius + 1, 4, (255, 205, 120, 255))
    ell(radius - 3, 2, (255, 238, 198, 205))
    ell(radius + 17, 2, (255, 190, 105, 115))
    rim = rim.resize((W, H), Image.LANCZOS)
    # clip rim so the inner rim rings only outline; the outer rings appear around the image
    # (a full circle outline is desired, so composite directly)
    canvas.alpha_composite(rim)
    # paste the medallion artwork
    canvas.alpha_composite(med_img, (int(round(cx - radius)), int(round(cy - radius))))
    # crisp inner top-left highlight arc
    arc = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    da = ImageDraw.Draw(arc)
    da.arc([(cx - radius - 1) * SS, (cy - radius - 1) * SS,
            (cx + radius + 1) * SS, (cy + radius + 1) * SS],
           start=195, end=292, fill=(255, 244, 212, 230), width=int(4 * SS))
    arc = arc.resize((W, H), Image.LANCZOS)
    canvas.alpha_composite(arc)


# ------------------------------------------------------------------ fonts / vector overlay
def load_font(size, face=2):
    for path in ("/System/Library/Fonts/Avenir Next.ttc",
                 "/System/Library/Fonts/Avenir.ttc"):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size, index=face)
            except Exception:
                pass
    return ImageFont.load_default()


def tracked_text_width(draw, text, font, tracking):
    w = 0.0
    for i, ch in enumerate(text):
        bb = draw.textbbox((0, 0), ch, font=font)
        w += draw.textlength(ch, font=font)
        if i != len(text) - 1:
            w += tracking
    return w


def draw_tracked(draw, x, y, text, font, fill, tracking):
    cur = x
    for ch in text:
        draw.text((cur, y), ch, font=font, fill=fill)
        cur += draw.textlength(ch, font=font) + tracking


def make_vector_overlay():
    """Orbit rings, ticks and captions at 2x for crisp antialiasing."""
    SS = 2
    overlay = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    glow = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    g = ImageDraw.Draw(glow)
    ccx, ccy = CX * SS, CY * SS
    # main orbit ring + thin companions
    def ring(rad, width, col, target, draw_ctx):
        draw_ctx.ellipse([ccx - rad * SS, ccy - rad * SS, ccx + rad * SS, ccy + rad * SS],
                         outline=col, width=max(1, int(round(width * SS))))
    ring(ORBIT_R, 4.0, (255, 198, 116, 128), overlay, d)
    ring(ORBIT_R + 1.5, 9.0, (255, 150, 70, 40), glow, g)
    ring(ORBIT_R - 24.0, 1.6, (255, 214, 152, 58), overlay, d)
    ring(ORBIT_R + 26.0, 1.6, (255, 214, 152, 46), overlay, d)
    ring(340.0, 1.8, (255, 206, 132, 44), overlay, d)
    ring(315.0, 1.2, (255, 214, 152, 30), overlay, d)
    # small degree ticks on the ring
    for deg in range(0, 360, 10):
        a = math.radians(deg)
        r0 = ORBIT_R - 10.0 if deg % 30 else ORBIT_R - 18.0
        r1 = ORBIT_R + 10.0 if deg % 30 else ORBIT_R + 18.0
        col = (255, 205, 130, 95 if deg % 30 else 175)
        d.line([(ccx + math.cos(a) * r0 * SS, ccy + math.sin(a) * r0 * SS),
                (ccx + math.cos(a) * r1 * SS, ccy + math.sin(a) * r1 * SS)], fill=col, width=SS * (2 if deg % 30 == 0 else 1))
    # captions under each medallion
    font = load_font(21 * SS, face=2)
    for _name, label, (mx, my), rad, _c, _col in MED:
        # small gold rule + tracked uppercase caption
        caption = label
        tracking = 2.4 * SS
        tw = tracked_text_width(d, caption, font, tracking)
        ty = (my + rad + 18.0) * SS
        tx = mx * SS - tw * 0.5
        # shadow
        draw_tracked(g, tx + 2 * SS, ty + 3 * SS, caption, font, (0, 0, 0, 220), tracking)
        draw_tracked(d, tx, ty, caption, font, (255, 231, 190, 245), tracking)
        # fine rules left/right of caption
        rule_y = ty + 16 * SS
        gap = 12 * SS
        line_w = 50 * SS
        for sgn in (-1.0, 1.0):
            x0 = tx - gap - line_w if sgn < 0 else tx + tw + gap
            x1 = x0 + line_w
            d.line([(x0, rule_y), (x1, rule_y)], fill=(255, 200, 120, 135), width=SS * 2)
            # small diamond at outer end
            dx0 = x0 if sgn < 0 else x1
            d.polygon([(dx0, rule_y - 4 * SS), (dx0 + 4 * SS, rule_y),
                       (dx0, rule_y + 4 * SS), (dx0 - 4 * SS, rule_y)],
                      fill=(255, 214, 145, 195))
    overlay = overlay.resize((W, H), Image.LANCZOS)
    glow = glow.resize((W, H), Image.LANCZOS)
    return overlay, glow


def add_sparkles(canvas):
    rng = np.random.default_rng(9917)
    SS = 2
    layer = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    # floating embers / motes avoiding the medallion interiors
    for _ in range(150):
        x = rng.uniform(30, W - 30)
        y = rng.uniform(30, H - 30)
        r = rng.uniform(1.0, 5.5) * SS
        warm = rng.random() < 0.8
        if warm:
            col = (255, int(rng.uniform(150, 225)), int(rng.uniform(70, 150)), int(rng.uniform(35, 155)))
        else:
            col = (175, 205, 255, int(rng.uniform(25, 85)))
        d.ellipse([x * SS - r, y * SS - r, x * SS + r, y * SS + r], fill=col)
    # a few four-point glints
    for _ in range(26):
        x = rng.uniform(80, W - 80)
        y = rng.uniform(80, H - 80)
        length = rng.uniform(7, 18) * SS
        if min((x - mx) ** 2 + (y - my) ** 2 for (mx, my), _ in
               [((m[2][0], m[2][1]), m[3]) for m in MED]) < (170 * SS) ** 2:
            continue
        col = (255, 232, 185, int(rng.uniform(95, 200)))
        d.line([(x * SS - length, y * SS), (x * SS + length, y * SS)], fill=col, width=SS)
        d.line([(x * SS, y * SS - length), (x * SS, y * SS + length)], fill=col, width=SS)
        d.ellipse([x * SS - 2.4 * SS, y * SS - 2.4 * SS, x * SS + 2.4 * SS, y * SS + 2.4 * SS],
                  fill=(255, 248, 230, 220))
    layer = layer.resize((W, H), Image.LANCZOS)
    glow = layer.filter(ImageFilter.GaussianBlur(3.5))
    canvas.alpha_composite(glow)
    canvas.alpha_composite(layer)


def main():
    canvas = make_background().convert("RGBA")
    orbit, orbit_glow = make_vector_overlay()
    canvas.alpha_composite(orbit_glow)
    canvas.alpha_composite(orbit)

    # medallions
    for src, label, center, radius, crop_center, accent in MED:
        med = make_medallion(src, crop_center, radius)
        paste_medallion(canvas, center, radius, med, accent)

    # luminous aura + drop + satellite droplets
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dh = ImageDraw.Draw(halo)
    dh.ellipse([CX - 280, CY - 420, CX + 280, CY + 460], fill=(200, 18, 14, 42))
    dh.ellipse([CX - 170, CY - 290, CX + 170, CY + 330], fill=(255, 72, 24, 28))
    halo = halo.filter(ImageFilter.GaussianBlur(95))
    canvas.alpha_composite(halo)

    # tiny satellites: (x, y, scale)
    for sx, sy, ss in [(832, 1218, 0.16), (1218, 770, 0.12), (1242, 1158, 0.075), (866, 760, 0.065)]:
        # soft shadow/glow under each
        sat_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dg = ImageDraw.Draw(sat_glow)
        rr = int(DROP_S * ss * 1.75)
        dg.ellipse([sx - rr, sy - rr, sx + rr, sy + rr], fill=(225, 28, 16, 55))
        sat_glow = sat_glow.filter(ImageFilter.GaussianBlur(16))
        canvas.alpha_composite(sat_glow)
        sat = render_drop(sx, sy, DROP_S * ss)
        canvas.alpha_composite(sat)

    main_drop = render_drop(CX, CY, DROP_S)
    # glow/reflection halo just around the main drop
    drop_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(drop_glow)
    dg.ellipse([CX - 250, CY - 355, CX + 250, CY + 365], fill=(255, 35, 18, 34))
    drop_glow = drop_glow.filter(ImageFilter.GaussianBlur(46))
    canvas.alpha_composite(drop_glow)
    canvas.alpha_composite(main_drop)
    # subtle reflected rim glow on the ground side
    refl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(refl)
    dr.ellipse([CX - 130, CY + 370, CX + 130, CY + 405], fill=(255, 45, 22, 42))
    refl = refl.filter(ImageFilter.GaussianBlur(24))
    canvas.alpha_composite(refl)

    add_sparkles(canvas)

    # final gentle vignette + grain (in RGB)
    arr = np.asarray(canvas.convert("RGB")).astype(np.float32) / 255.0
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    vx = (xx - W * 0.5) / (W * 0.5)
    vy = (yy - H * 0.5) / (H * 0.5)
    vig = 1.0 - 0.24 * smoothstep(0.62, 1.45, np.sqrt(vx * vx + vy * vy))
    arr *= vig[..., None]
    rng = np.random.default_rng(77)
    arr = np.clip(arr + (rng.random((H, W, 1), dtype=np.float32) - 0.5) * 0.012, 0.0, 1.0)
    out = Image.fromarray((arr * 255.0 + 0.5).astype(np.uint8), "RGB")
    out_path = os.path.join(ASSETS, "blood-clap-mascot.png")
    out.save(out_path, optimize=True)
    print("wrote", out_path, out.size)


if __name__ == "__main__":
    main()
