#!/usr/bin/env python3
"""Ray-traced hero image for the Modal Gong plugin UI (pure numpy + Pillow)."""
import os, math
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

W, H = 1040, 660
SS = 2
WR, HR = W * SS, H * SS
GX, GY = 296.0, 330.0           # gong centre in final pixels
RPX = 216.0                     # gong radius in final pixels

rng = np.random.default_rng(20261226)

def normalize(v):
    n = np.sqrt(np.sum(v * v, axis=-1, keepdims=True))
    return v / np.maximum(n, 1e-9)

# ---- rotation of the gong plane ----
def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1,0,0],[0,c,-s],[0,s,c]], dtype=np.float64)
def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c,0,s],[0,1,0],[-s,0,c]], dtype=np.float64)
def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c,-s,0],[s,c,0],[0,0,1]], dtype=np.float64)
Rg = rot_z(-0.05) @ rot_x(0.30) @ rot_y(-0.46)
e1, e2, gn = Rg[:,0], Rg[:,1], Rg[:,2]
if gn[2] < 0:
    gn = -gn
    e1 = -e1
    e2 = -e2

# ---- procedural gong normal/albedo texture on local (u,v) in [-1.05, 1.05] ----
TEX = 640
lim = 1.06
xs = np.linspace(-lim, lim, TEX)
ys = np.linspace(-lim, lim, TEX)
UU, VV = np.meshgrid(xs, ys)
RR = np.sqrt(UU*UU + VV*VV)
ANG = np.arctan2(VV, UU)

# hammered dimples
height = np.zeros_like(UU)
for _ in range(125):
    ang = rng.uniform(0, 2*math.pi)
    rad = math.sqrt(rng.uniform(0.03, 0.92))
    cu, cv = rad * math.cos(ang), rad * math.sin(ang)
    if rad < 0.28:
        continue
    sigma = rng.uniform(0.020, 0.050)
    depth = rng.uniform(-0.050, 0.012)
    # local patch for speed
    m = (np.abs(UU - cu) < 3.2*sigma) & (np.abs(VV - cv) < 3.2*sigma)
    d2 = (UU[m] - cu)**2 + (VV[m] - cv)**2
    height[m] += depth * np.exp(-d2 / (2*sigma*sigma))
# concentric hammered / lathe rings
for k, (rf, amp, width) in enumerate([
    (0.33, 0.050, 0.026), (0.44, 0.022, 0.030), (0.56, 0.028, 0.034),
    (0.68, 0.020, 0.030), (0.80, 0.028, 0.030), (0.90, 0.042, 0.026),
    (0.972, 0.095, 0.026),
]):
    height += amp * np.exp(-((RR - rf) / width)**2)
# central boss (raised dome) + ring
boss = np.clip(1.0 - (RR / 0.255)**2, 0.0, 1.0)
height += 0.190 * np.sqrt(boss)
height += 0.040 * np.exp(-((RR - 0.275) / 0.022)**2)
# very subtle radial brush (kept low to avoid noisy normals)
height += 0.0015 * np.sin(ANG * 43.0 + 7.0 * RR) * (0.25 + 0.75 * np.exp(-((RR-0.66)/0.3)**2))
# outer edge drop
height -= 0.075 * np.clip((RR - 0.99) / 0.07, 0.0, 1.0)

# normal map from height (local coords, z toward camera)
hx = np.gradient(height, xs, axis=1)
hy = np.gradient(height, ys, axis=0)
NX = -hx * 1.15
NY = -hy * 1.15
NZ = np.ones_like(NX)
nl = np.stack([NX, NY, NZ], axis=-1)
nl = normalize(nl)
NLX, NLY, NLZ = nl[...,0], nl[...,1], nl[...,2]

# albedo / patina / roughness from height and radius
# base bronze/gold with darker hammered depressions and greener/browner patina in grooves
depression = np.clip((0.0 - height) / 0.03, 0.0, 1.0)
patina_noise = 0.5 + 0.5*np.sin(UU*19.0 + 1.7*np.sin(VV*13.0)) * np.sin(VV*17.0 + 0.9*np.cos(UU*11.0))
patina = np.clip(depression * (0.55 + 0.45*patina_noise) + 0.18*np.exp(-((RR-0.90)/0.05)**2), 0.0, 1.0)
boss_mask = np.clip(1.0 - RR / 0.27, 0.0, 1.0)
base = np.stack([
    0.78 + 0.22*boss_mask - 0.18*patina,
    0.44 + 0.26*boss_mask - 0.20*patina,
    0.11 + 0.13*boss_mask - 0.11*patina,
], axis=-1)
patina_col = np.array([0.10, 0.15, 0.10])
albedo = base * (1.0 - 0.72*patina[...,None]) + patina_col * (0.72*patina[...,None])
albedo = np.clip(albedo * (0.72 + 0.36*np.clip(height*9.0 + 0.5, 0.0, 1.0))[...,None], 0.0, 1.2)
# darker decorative etched rings
for rf, wdt, dark in [(0.255,0.010,0.55),(0.34,0.007,0.25),(0.62,0.006,0.22),(0.90,0.008,0.28),(1.0,0.012,0.45)]:
    albedo *= (1.0 - dark*np.exp(-((RR-rf)/wdt)**2))[...,None]
rough = np.clip(0.11 + 0.42*depression + 0.22*patina + 0.08*np.exp(-((RR-0.9)/0.1)**2), 0.05, 0.92)

def sample_tex(field, u, v):
    fx = (u + lim) / (2*lim) * (TEX - 1)
    fy = (v + lim) / (2*lim) * (TEX - 1)
    fx = np.clip(fx, 0.0, TEX - 1.001)
    fy = np.clip(fy, 0.0, TEX - 1.001)
    x0 = fx.astype(np.int32); y0 = fy.astype(np.int32)
    x1 = np.minimum(x0 + 1, TEX - 1); y1 = np.minimum(y0 + 1, TEX - 1)
    tx = (fx - x0); ty = (fy - y0)
    if field.ndim == 3:
        tx = tx[...,None]; ty = ty[...,None]
    return ((field[y0,x0]*(1-tx) + field[y0,x1]*tx)*(1-ty) +
            (field[y1,x0]*(1-tx) + field[y1,x1]*tx)*ty)

# ---- camera rays (perspective) ----
cam_z = 2.6
sx = (np.arange(WR) + 0.5) / SS - GX
sy = -((np.arange(HR) + 0.5) / SS - GY)
SX, SY = np.meshgrid(sx, sy)
ox, oy, oz = SX / RPX, SY / RPX, np.full_like(SX, cam_z)
dx, dy, dz = SX / RPX, SY / RPX, np.full_like(SX, -cam_z)
# note: origin at (0,0,cam_z), image plane at z=0; direction = image - origin
dx = SX / RPX - 0.0
dy = SY / RPX - 0.0
D = normalize(np.stack([dx, dy, np.full_like(dx, -cam_z)], axis=-1))
O = np.array([0.0, 0.0, cam_z])

denom = D @ gn
t = -np.dot(O, gn) / np.where(np.abs(denom) < 1e-9, 1e-9, denom)
P = O + D * t[...,None]
rel = P - np.array([0.0,0.0,0.0])
U = rel @ e1
V = rel @ e2
r = np.sqrt(U*U + V*V)
inside = (r <= 1.0) & (t > 0.0)

# ---- background ----
bg = np.zeros((HR, WR, 3), dtype=np.float64)
gx = SX; gy = SY
# deep teal/indigo stage gradient
bg[...,0] = 0.003 + 0.005*np.clip(1.0 - (gx + 400)/900, 0, 1)
bg[...,1] = 0.006 + 0.010*np.clip(1.0 - (gx + 400)/900, 0, 1)
bg[...,2] = 0.013 + 0.025*np.clip(1.0 - (gx + 400)/900, 0, 1)
# right side UI-friendly darkening
right = np.clip((gx - 30.0) / 420.0, 0.0, 1.0)
bg *= (1.0 - 0.72*right[...,None])
# warm radial glow behind the gong
gd = np.sqrt((gx - 0.0)**2 + (gy + 22.0)**2)
glow1 = np.exp(-(gd / 190.0)**2) * 0.20
glow2 = np.exp(-(gd / 78.0)**2) * 0.42
glow3 = np.exp(-(gd / 28.0)**2) * 0.38
bg[...,0] += glow1*1.00 + glow2*1.00 + glow3*0.95
bg[...,1] += glow1*0.26 + glow2*0.34 + glow3*0.50
bg[...,2] += glow1*0.05 + glow2*0.07 + glow3*0.18
# cool rim haze from upper right of left area
bg[...,2] += np.exp(-(((gx-180)/330.0)**2 + ((gy+220)/260.0)**2)) * 0.12
bg[...,1] += np.exp(-(((gx-180)/330.0)**2 + ((gy+220)/260.0)**2)) * 0.05
# subtle floor glow
floor = np.exp(-((gy-255.0)/70.0)**2) * np.exp(-(gx/300.0)**2)
bg[...,0] += floor * 0.10; bg[...,1] += floor * 0.045; bg[...,2] += floor * 0.02
# fine grain
bg += (rng.random((HR, WR, 1)) - 0.5) * 0.012

# gong drop shadow (offset dark ellipse behind the gong)
# screen-space shadow approx using local r at offset; simpler: soft dark halo just outside silhouette
shadow_mask = np.exp(-np.clip((r - 1.02) / 0.10, 0, 1)**2) * 0.35
shadow_only = ~inside
bg *= (1.0 - shadow_mask[...,None] * shadow_only[...,None] * 0.55)

# ---- gong shading ----
Uc = np.clip(U, -lim, lim); Vc = np.clip(V, -lim, lim)
tNX = sample_tex(NLX, Uc, Vc); tNY = sample_tex(NLY, Uc, Vc); tNZ = sample_tex(NLZ, Uc, Vc)
tcol = np.clip(sample_tex(albedo, Uc, Vc), 0.0, 1.0)
trough = np.clip(sample_tex(rough, Uc, Vc), 0.05, 0.98)
Nw = normalize(tNX[...,None]*e1 + tNY[...,None]*e2 + tNZ[...,None]*gn)
Vw = -D
ndv = np.clip(np.sum(Nw * Vw, axis=-1), 0.0, 1.0)
Rw = 2.0*ndv[...,None]*Nw - Vw
Rw = normalize(Rw)

def env_map(rd):
    # studio environment: dark gradient + warm key softbox + cool rim + strip lights
    y = rd[...,1]
    # base gradient: dark studio with warm/cool zones
    e = np.zeros_like(rd)
    up = np.clip(y*0.5 + 0.5, 0.0, 1.0)
    low = np.array([0.035, 0.014, 0.008])
    mid = np.array([0.040, 0.035, 0.040])
    high = np.array([0.012, 0.022, 0.050])
    for c in range(3):
        e[...,c] = np.where(up < 0.52, low[c] + (mid[c]-low[c])*(up/0.52),
                            mid[c] + (high[c]-mid[c])*((up-0.52)/0.48))
    # horizon warm band
    e += (np.exp(-((y - 0.04)/0.10)**2))[...,None] * np.array([0.55, 0.22, 0.07])
    # key softbox upper left/front (broad + hot core)
    L1 = np.array([-0.50, 0.60, 0.62]); L1 = L1 / np.linalg.norm(L1)
    d1 = np.clip(rd @ L1, 0.0, 1.0)
    e += (d1**40 * 7.0 + d1**10 * 1.0 + d1**3 * 0.18)[...,None] * np.array([1.0, 0.87, 0.68])
    # large warm bounce lower right
    L2 = np.array([0.58, -0.22, 0.78]); L2 = L2 / np.linalg.norm(L2)
    d2 = np.clip(rd @ L2, 0.0, 1.0)
    e += (d2**16 * 2.2 + d2**4 * 0.35)[...,None] * np.array([1.0, 0.58, 0.24])
    # cool rim light from right/up
    L3 = np.array([0.60, 0.44, 0.36]); L3 = L3 / np.linalg.norm(L3)
    d3 = np.clip(rd @ L3, 0.0, 1.0)
    e += (d3**30 * 5.0 + d3**8 * 0.6)[...,None] * np.array([0.42, 0.66, 1.0])
    # narrow vertical softbox strip high left
    strip = np.exp(-((rd[...,1] - 0.72)/0.045)**2) * np.exp(-(rd[...,0]/0.16)**2)
    strip = np.where(rd[...,2] > 0.2, strip, 0.0)
    e += strip[...,None] * np.array([1.0, 0.90, 0.75]) * 3.0
    # dark horizon floor reflection
    e *= (1.0 - 0.70*np.clip((-rd[...,1] - 0.02)/0.22, 0.0, 1.0))[...,None]
    return e

env = env_map(Rw)
# Fresnel for bronze/gold
F0 = np.clip(tcol * 1.02, 0.0, 1.0)
F = F0 + (1.0 - F0) * ((1.0 - ndv)**5)[...,None]
# metallic reflection tinted by albedo; roughness blurs/dims highlights via simple lobe mix
spec_env = env * F
# roughness attenuation: rougher metal looks darker/blurrier; approximate by mixing toward average env
spec_env *= (1.0 - 0.20*np.clip((trough - 0.15)/0.85, 0, 1))[...,None]
# direct key / rim specular highlights (GGX-like)
def direct_spec(Ldir, color, power, gain):
    L = np.array(Ldir); L = L / np.linalg.norm(L)
    H = normalize(L + Vw)
    ndh = np.clip(np.sum(Nw*H, axis=-1), 0.0, 1.0)
    ndl = np.clip(np.sum(Nw*L, axis=-1), 0.0, 1.0)
    expo = power * (1.0 - 0.75*np.clip(trough, 0, 1)) + 6.0
    hs = (ndh ** expo) * gain
    return (hs * ndl)[...,None] * np.array(color)
hi = direct_spec([-0.48,0.62,0.62], [1.0,0.86,0.62], 140.0, 2.4)
hi += direct_spec([0.62,0.42,0.33], [0.55,0.75,1.0], 110.0, 1.5)
hi += direct_spec([0.1,-0.5,0.86], [1.0,0.60,0.25], 60.0, 0.6)
# subtle diffuse/ambient body
amb = np.array([0.045,0.022,0.010]) * (0.5 + 0.5*np.clip(tNZ,0,1))[...,None]
lit = spec_env + hi + tcol * amb * 0.7
# edge bevel darkening + bright rim
edge = np.clip((r - 0.945)/0.055, 0.0, 1.0)
lit *= (1.0 - 0.50*edge[...,None])
rim_hi = np.exp(-((r - 0.985)/0.018)**2)
lit += rim_hi[...,None] * np.array([1.25, 0.70, 0.22]) * 0.38
# overall exposure / tone mapping (filmic-ish)
lit = np.clip(lit * 1.05, 0.0, 10.0)
toned = 1.0 - np.exp(-lit)
# gamma 2.2
gong_srgb = np.power(np.clip(toned, 0.0, 1.0), 1.0/2.2)

img = bg
img[inside] = gong_srgb[inside]

# soft halo just outside gong rim (warm)
halo = np.exp(-np.clip((r - 1.0) / 0.16, 0.0, 1.0)**2) * (r > 1.0)
halo *= np.clip(1.0 - (r - 1.0)/0.5, 0.0, 1.0)
img += halo[...,None] * np.array([0.30, 0.16, 0.05]) * 0.35

# tone map background + overall
img = np.clip(img, 0.0, 4.0)
img = 1.0 - np.exp(-img * 1.05)
img = np.power(np.clip(img, 0.0, 1.0), 1.0/2.2)

# ---- convert to PIL, add bloom + particles + downsample ----
hi_img = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")
# bloom from bright areas
arr = np.asarray(hi_img).astype(np.float32) / 255.0
bright = np.clip(arr - 0.62, 0.0, 1.0)
bimg = Image.fromarray((bright * 255).astype(np.uint8))
bloom1 = bimg.filter(ImageFilter.GaussianBlur(radius=18 * SS / 2))
bloom2 = bimg.filter(ImageFilter.GaussianBlur(radius=5 * SS / 2))
b1 = np.asarray(bloom1).astype(np.float32) / 255.0
b2 = np.asarray(bloom2).astype(np.float32) / 255.0
arr = np.clip(arr + b1 * 0.55 + b2 * 0.35, 0.0, 1.0)
hi_img = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

# dust/sparkle particles on the left side
part = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dr = ImageDraw.Draw(part)
for _ in range(95):
    px = rng.uniform(10, 520) * SS
    py = rng.uniform(10, H - 10) * SS
    if math.hypot(px/SS - GX, py/SS - GY) < 150:
        continue
    rad = rng.uniform(0.8, 3.2) * SS * 0.6
    warm = rng.random() < 0.8
    col = (255, int(185 + 45*rng.random()), int(95 + 70*rng.random()), int(40 + 110*rng.random())) if warm else (170, 210, 255, int(30 + 70*rng.random()))
    dr.ellipse([px-rad, py-rad, px+rad, py+rad], fill=col)
part = part.filter(ImageFilter.GaussianBlur(radius=1.2 * SS))
hi_img = Image.alpha_composite(hi_img.convert("RGBA"), part).convert("RGB")

# Keep the rendered 2x (Retina) image.
out = hi_img

# subtle vignette and right-side darkening for UI panels (bake gently)
arr = np.asarray(out).astype(np.float32) / 255.0
yy, xx = np.mgrid[0:HR, 0:WR].astype(np.float32)
xx = xx / SS
yy = yy / SS
# radial vignette centered on gong
vx = (xx - GX) / (W * 0.72)
vy = (yy - GY) / (H * 0.62)
vig = 1.0 - 0.32 * np.clip((vx*vx + vy*vy) * 0.8, 0.0, 1.0)
arr *= vig[..., None]
# gentle dark scrim on right ~45% for knobs/text
scrim = np.clip((xx - 500.0) / 140.0, 0.0, 1.0)
arr *= (1.0 - 0.45 * scrim)[..., None] * np.array([1.0, 0.98, 0.95])[None,None,:]
# mild filmic contrast
arr = np.clip(arr, 0, 1)
out = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "modal_gong_hero.png")
os.makedirs(os.path.dirname(out_path), exist_ok=True)
out.save(out_path)
print("wrote", out_path, out.size)
