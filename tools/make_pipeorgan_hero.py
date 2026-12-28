#!/usr/bin/env python3
"""Ray-traced hero image for the Pipe Organ plugin UI (numpy + Pillow).

Renders a grand gothic-revival pipe organ at a slight 3/4 angle from the
high left: an open three-bay facade standing in front of a great glowing
cathedral rose window -- a center tower of polished silver pipes flanked by
two gilded brass wings, framed by fluted columns with gilded capitals,
crocketed gables and pinnacles. Below: a mahogany console with three
terraced manuals whose ivory naturals and ebony sharps are all clearly
visible, turned ivory drawknobs with brass collars and crimson felt washers,
a carved music desk with open sheet music and a burgundy ribbon, gilded
rosette panels and a glimpse of the pedalboard. Warm rose-window shafts,
bloom, bokeh and glints; the right third falls off to dark for the knob
panel overlay.
Outputs (same convention as the other heroes):
  assets/pipeorgan_hero.png   2080x1320 RGB (2x)
  assets/pipeorgan_hero.jpg   2080x1320 RGB, quality 94, 4:4:4
  assets/pipeorgan_hero.rgba  1040x660 raw RGBA (LANCZOS downscale of the
                              JPG, alpha = 255) for the Linux pkg/ui hero
Env HERO_PREVIEW=1 renders a 1x preview to /tmp/pipeorgan_preview.png only.
"""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

W, H = 1040, 660
PREVIEW = bool(os.environ.get("HERO_PREVIEW"))
SS = 1 if PREVIEW else 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 305.0, 340.0, 1120.0
rng = np.random.default_rng(20261232)


def normalize(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def sstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def hash2(i, j, s):
    v = np.sin(i.astype(np.float64) * 127.1 + j.astype(np.float64) * 311.7 + s * 74.7) * 43758.5453123
    return v - np.floor(v)


# ---- camera (3/4 view from the high left) ----
CAM = np.array([-1.25, 2.05, 5.05], dtype=np.float64)
TGT = np.array([0.10, 1.62, -0.25], dtype=np.float64)
f_axis = normalize(TGT - CAM)
r_axis = normalize(np.cross(f_axis, np.array([0.0, 1.0, 0.0])))
u_axis = np.cross(r_axis, f_axis)

xs = (np.arange(WR) + 0.5) / SS
ys = (np.arange(HR) + 0.5) / SS
sx = (xs[None, :] - PX)
sy = (ys[:, None] - PY)
DX = np.broadcast_to(f_axis[0] * FOCAL + r_axis[0] * sx - u_axis[0] * sy, (HR, WR)).copy()
DY = np.broadcast_to(f_axis[1] * FOCAL + r_axis[1] * sx - u_axis[1] * sy, (HR, WR)).copy()
DZ = np.broadcast_to(f_axis[2] * FOCAL + r_axis[2] * sx - u_axis[2] * sy, (HR, WR)).copy()
DN = np.sqrt(DX * DX + DY * DY + DZ * DZ)
DX /= DN; DY /= DN; DZ /= DN
O = CAM

best_t = np.full((HR, WR), 1e9)
best_mat = np.full((HR, WR), -1, dtype=np.int16)
best_nx = np.zeros((HR, WR)); best_ny = np.zeros((HR, WR)); best_nz = np.zeros((HR, WR))
best_aux = np.zeros((HR, WR))

xx_g = (np.arange(WR) + 0.5) / SS
yy_g = (np.arange(HR) + 0.5) / SS
Xg, Yg = np.meshgrid(xx_g, yy_g)


def project(P):
    v = np.asarray(P, dtype=np.float64) - CAM
    depth = max(0.25, float(v @ f_axis))
    return PX + FOCAL * float(v @ r_axis) / depth, PY - FOCAL * float(v @ u_axis) / depth, depth


def roi_sphere(C, R, pad=1.1):
    cx, cy, depth = project(C)
    rad = R / depth * FOCAL * pad
    x0 = int(max(0, math.floor((cx - rad) * SS)))
    x1 = int(min(WR, math.ceil((cx + rad) * SS)))
    y0 = int(max(0, math.floor((cy - rad) * SS)))
    y1 = int(min(HR, math.ceil((cy + rad) * SS)))
    if x1 <= x0 or y1 <= y0:
        return None
    return (slice(y0, y1), slice(x0, x1))


def update_hit(sl, t, nx, ny, nz, mat, aux=0.0):
    if sl is None:
        return
    bt = best_t[sl]
    valid = (t > 1e-3) & (t < bt)
    if not np.any(valid):
        return
    bt[valid] = t[valid]
    best_mat[sl][valid] = mat
    best_nx[sl][valid] = nx[valid] if not np.isscalar(nx) else nx
    best_ny[sl][valid] = ny[valid] if not np.isscalar(ny) else ny
    best_nz[sl][valid] = nz[valid] if not np.isscalar(nz) else nz
    if np.isscalar(aux):
        best_aux[sl][valid] = aux
    else:
        best_aux[sl][valid] = aux[valid]


def add_aabb(lo, hi, mat, aux=0.0, pad=1.05):
    lo = np.asarray(lo, dtype=np.float64); hi = np.asarray(hi, dtype=np.float64)
    C = 0.5 * (lo + hi)
    R = float(np.linalg.norm(0.5 * (hi - lo)))
    sl = roi_sphere(C, R, pad)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    d = (dx, dy, dz)
    tlo = np.empty((3,) + dx.shape); thi = np.empty((3,) + dx.shape)
    for a in range(3):
        da = d[a]
        ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
        t1 = (lo[a] - CAM[a]) / ds
        t2 = (hi[a] - CAM[a]) / ds
        tlo[a] = np.minimum(t1, t2)
        thi[a] = np.maximum(t1, t2)
    axis = np.argmax(tlo, axis=0)
    tmin = np.take_along_axis(tlo, axis[None], 0)[0]
    tmax = np.min(thi, axis=0)
    hit = (tmax >= np.maximum(tmin, 1e-3)) & (tmin > 1e-3)
    nx = np.where(axis == 0, np.where(dx > 0, -1.0, 1.0), 0.0)
    ny = np.where(axis == 1, np.where(dy > 0, -1.0, 1.0), 0.0)
    nz = np.where(axis == 2, np.where(dz > 0, -1.0, 1.0), 0.0)
    update_hit(sl, np.where(hit, tmin, -1.0), nx, ny, nz, mat, aux=aux)


def add_local_box(C, e1, e2, e3, l1, l2, l3, mat, aux=0.0, pad=1.08):
    """Oriented box: center C, orthonormal axes e1,e2,e3, local ranges [l1,l2,l3]."""
    C = np.asarray(C, dtype=np.float64)
    e1 = np.asarray(e1, dtype=np.float64); e2 = np.asarray(e2, dtype=np.float64); e3 = np.asarray(e3, dtype=np.float64)
    h = [0.5 * abs(l[1] - l[0]) for l in (l1, l2, l3)]
    R = math.sqrt(h[0] ** 2 + h[1] ** 2 + h[2] ** 2)
    sl = roi_sphere(C, R, pad)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    rel = O - C
    ol = [rel @ e1, rel @ e2, rel @ e3]
    dl = [dx * e1[0] + dy * e1[1] + dz * e1[2],
          dx * e2[0] + dy * e2[1] + dz * e2[2],
          dx * e3[0] + dy * e3[1] + dz * e3[2]]
    lo = (l1[0], l2[0], l3[0])
    hi_ = (l1[1], l2[1], l3[1])
    tlo = np.empty((3,) + dx.shape); thi = np.empty((3,) + dx.shape)
    for a in range(3):
        da = dl[a]
        ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
        t1 = (lo[a] - ol[a]) / ds
        t2 = (hi_[a] - ol[a]) / ds
        tlo[a] = np.minimum(t1, t2)
        thi[a] = np.maximum(t1, t2)
    axis = np.argmax(tlo, axis=0)
    tmin = np.take_along_axis(tlo, axis[None], 0)[0]
    tmax = np.min(thi, axis=0)
    hit = (tmax >= np.maximum(tmin, 1e-3)) & (tmin > 1e-3)
    sgn = np.where(axis == 0, np.where(dl[0] > 0, -1.0, 1.0),
                   np.where(axis == 1, np.where(dl[1] > 0, -1.0, 1.0), np.where(dl[2] > 0, -1.0, 1.0)))
    ex = np.where(axis == 0, sgn, 0.0)
    ey = np.where(axis == 1, sgn, 0.0)
    ez = np.where(axis == 2, sgn, 0.0)
    nx = ex * e1[0] + ey * e2[0] + ez * e3[0]
    ny = ex * e1[1] + ey * e2[1] + ez * e3[1]
    nz = ex * e1[2] + ey * e2[2] + ez * e3[2]
    update_hit(sl, np.where(hit, tmin, -1.0), nx, ny, nz, mat, aux=aux)


def add_cyl(axis, a0, a1, cb, cc, r, mat, cap_lo=False, cap_hi=True, pad=1.08, aux=0.0):
    """Finite cylinder along `axis`; cb/cc are the center coords on the other two axes."""
    other = {0: (1, 2), 1: (0, 2), 2: (0, 1)}[axis]
    b, c = other
    C = [0.0, 0.0, 0.0]
    C[axis] = 0.5 * (a0 + a1); C[b] = cb; C[c] = cc
    R = math.hypot(0.5 * (a1 - a0), r)
    sl = roi_sphere(C, R, pad)
    if sl is None:
        return
    d = (DX[sl], DY[sl], DZ[sl])
    da, db, dc = d[axis], d[b], d[c]
    ob, oc = CAM[b] - cb, CAM[c] - cc
    A = db * db + dc * dc
    B = ob * db + oc * dc
    Cc = ob * ob + oc * oc - r * r
    disc = B * B - A * Cc
    sq = np.sqrt(np.maximum(disc, 0.0))
    As = np.where(A > 1e-14, A, 1.0)
    t = (-B - sq) / As
    ah = CAM[axis] + t * da
    ok = (disc > 0.0) & (A > 1e-14) & (t > 1e-3) & (ah >= a0) & (ah <= a1)
    t = np.where(ok, t, -1.0)
    inv = 1.0 / r
    pb = ob + t * db
    pc = oc + t * dc
    nrm = [np.zeros_like(t), np.zeros_like(t), np.zeros_like(t)]
    nrm[b] = pb * inv; nrm[c] = pc * inv
    update_hit(sl, t, nrm[0], nrm[1], nrm[2], mat, aux=aux)
    if cap_hi:
        ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
        t2 = (a1 - CAM[axis]) / ds
        pb = ob + t2 * db; pc = oc + t2 * dc
        ok2 = (t2 > 1e-3) & (pb * pb + pc * pc <= r * r)
        nrm = [np.zeros_like(t2), np.zeros_like(t2), np.zeros_like(t2)]
        nrm[axis] = np.ones_like(t2)
        update_hit(sl, np.where(ok2, t2, -1.0), nrm[0], nrm[1], nrm[2], mat, aux=aux)
    if cap_lo:
        ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
        t2 = (a0 - CAM[axis]) / ds
        pb = ob + t2 * db; pc = oc + t2 * dc
        ok2 = (t2 > 1e-3) & (pb * pb + pc * pc <= r * r)
        nrm = [np.zeros_like(t2), np.zeros_like(t2), np.zeros_like(t2)]
        nrm[axis] = -np.ones_like(t2)
        update_hit(sl, np.where(ok2, t2, -1.0), nrm[0], nrm[1], nrm[2], mat, aux=aux)


def add_frustum(cx, cz, y0, y1, r0, r1, mat, aux=0.0, pad=1.10):
    """Vertical truncated cone (pipe feet, column capitals, finial spires)."""
    C = (cx, 0.5 * (y0 + y1), cz)
    R = math.hypot(0.5 * (y1 - y0), max(r0, r1))
    sl = roi_sphere(C, R, pad)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    ox = CAM[0] - cx; oz = CAM[2] - cz
    k = (r1 - r0) / (y1 - y0)
    u0 = r0 + k * (CAM[1] - y0)
    A = dx * dx + dz * dz - (k * dy) ** 2
    B = 2.0 * (ox * dx + oz * dz) - 2.0 * u0 * k * dy
    Cc = ox * ox + oz * oz - u0 * u0
    disc = B * B - 4.0 * A * Cc
    sq = np.sqrt(np.maximum(disc, 0.0))
    okA = np.abs(A) > 1e-12
    Bs = np.where(np.abs(B) > 1e-12, B, 1e-12)
    t1 = np.where(okA, (-B - sq) / np.where(okA, 2.0 * A, 1.0), -Cc / Bs)
    t2 = np.where(okA, (-B + sq) / np.where(okA, 2.0 * A, 1.0), t1)

    def valid(t):
        y = CAM[1] + t * dy
        return (disc >= 0.0) & (t > 1e-3) & (y >= y0) & (y <= y1)
    v1 = valid(t1); v2 = valid(t2)
    t = np.where(v1, t1, np.where(v2, t2, -1.0))
    ok = v1 | v2
    yh = CAM[1] + t * dy
    rh = np.maximum(r0 + k * (yh - y0), 1e-6)
    nx = (ox + t * dx) / rh; nz = (oz + t * dz) / rh
    ny = np.full_like(t, -k)
    nn = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-12
    update_hit(sl, np.where(ok, t, -1.0), nx / nn, ny / nn, nz / nn, mat, aux=aux)


def add_ellipsoid(C, radii, mat, aux=0.0):
    C = np.asarray(C, dtype=np.float64)
    radii = np.asarray(radii, dtype=np.float64)
    sl = roi_sphere(C, float(radii.max()), 1.08)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    rx, ry, rz = radii
    ox, oy, oz = (CAM[0] - C[0]) / rx, (CAM[1] - C[1]) / ry, (CAM[2] - C[2]) / rz
    vx, vy, vz = dx / rx, dy / ry, dz / rz
    a = vx * vx + vy * vy + vz * vz
    b = ox * vx + oy * vy + oz * vz
    c = ox * ox + oy * oy + oz * oz - 1.0
    disc = b * b - a * c
    sq = np.sqrt(np.maximum(disc, 0.0))
    t = (-b - sq) / np.maximum(a, 1e-14)
    ok = (disc > 0.0) & (t > 1e-3)
    t = np.where(ok, t, -1.0)
    nx = (ox + t * vx) / rx; ny = (oy + t * vy) / ry; nz = (oz + t * vz) / rz
    nn = np.sqrt(nx * nx + ny * ny + nz * nz)
    update_hit(sl, t, nx / nn, ny / nn, nz / nn, mat, aux=aux)


# ---- materials ----
(M_WOOD, M_TRIM, M_DARKWOOD, M_SLIP, M_IVORY, M_EBONY, M_PAGE, M_KNOB, M_COLLAR, M_STEM,
 M_FELT, M_PIPE_SILVER, M_PIPE_BRASS, M_GILT, M_COLUMN, M_PEDAL, M_PEDAL_SH, M_DESK) = range(1, 19)

# ==== GEOMETRY ====
CX_HALF = 0.80
KEY_X0, KEY_X1 = -0.44, 0.44
N_NAT = 28
KEY_PITCH = (KEY_X1 - KEY_X0) / N_NAT
NAT_W = KEY_PITCH - 0.0042
SH_W = 0.0165
NAT_X = np.array([KEY_X0 + KEY_PITCH * (i + 0.5) for i in range(N_NAT)])
SHARP_AFTER = [i for i in range(N_NAT - 1) if (i % 7) in (0, 1, 3, 4, 5)]
SHARP_X = np.array([KEY_X0 + KEY_PITCH * (i + 1) for i in SHARP_AFTER])
N_SH = len(SHARP_X)
YK = np.array([0.900, 1.010, 1.120])           # natural-key top heights (3 manuals)
Z_FALL = 0.120
Z_KEY_FRONT = 0.455
KEY_LEN = 0.205
M_STAGGER = 0.060          # generous terrace: every key on the lower manuals stays visible
SLIP_H = 0.030
SLIP_D = 0.038
SH_FRONT_OFF = 0.070
SH_LEN = 0.130
SH_H = 0.018
Y_KEYBED_TOP = 0.842
Y_CONSOLE_TOP = 1.238
Y_IMPOST = 1.42
Y_MOUTH = 1.63
PZ_PIPE = -0.24

# ---- console body, keybed, jambs ----
add_aabb((-CX_HALF, 0.56, -0.36), (CX_HALF, Y_KEYBED_TOP, 0.50), M_WOOD)           # keybed plinth
add_aabb((-CX_HALF, Y_KEYBED_TOP, -0.36), (CX_HALF, Y_CONSOLE_TOP, Z_FALL), M_WOOD)  # upper console / fallboard
add_aabb((-CX_HALF - 0.014, 0.545, 0.50), (CX_HALF + 0.014, 0.565, 0.514), M_TRIM)   # plinth base molding
add_aabb((-CX_HALF - 0.014, 0.826, 0.50), (CX_HALF + 0.014, Y_KEYBED_TOP, 0.518), M_TRIM)  # keybed front lip
add_aabb((-0.78, 0.818, 0.518), (0.78, 0.828, 0.523), M_GILT)                         # gilt rail under key slip
for sgn in (-1, 1):
    xa, xb = sorted((sgn * 0.50, sgn * 0.80))
    # jamb top cap + gilt inlay
    add_aabb((xa - 0.010, Y_CONSOLE_TOP, -0.36), (xb + 0.010, 1.262, 0.145), M_TRIM)
    add_aabb((xa + 0.006, 1.242, 0.145), (xb - 0.006, 1.249, 0.150), M_GILT)
    # gilt frame around the drawknob field on the jamb face
    fx0, fx1 = sorted((sgn * 0.522, sgn * 0.778))
    fy0, fy1 = 0.872, 1.218
    add_aabb((fx0, fy0, Z_FALL), (fx1, fy0 + 0.006, Z_FALL + 0.005), M_GILT)
    add_aabb((fx0, fy1 - 0.006, Z_FALL), (fx1, fy1, Z_FALL + 0.005), M_GILT)
    add_aabb((fx0, fy0, Z_FALL), (fx0 + 0.006, fy1, Z_FALL + 0.005), M_GILT)
    add_aabb((fx1 - 0.006, fy0, Z_FALL), (fx1, fy1, Z_FALL + 0.005), M_GILT)

# ---- three terraced manuals: dark key beds, slips, ivory naturals, ebony sharps ----
for m in range(3):
    yk = YK[m]
    zf = Z_KEY_FRONT - M_STAGGER * m
    zb = zf - KEY_LEN
    shf = zf - SH_FRONT_OFF
    shb = max(Z_FALL + 0.006, shf - SH_LEN)
    # key-bed floor behind the keys + key slip at the front
    add_aabb((KEY_X0, yk - 0.045, Z_FALL), (KEY_X1, yk - 0.022, zf + 0.004), M_DARKWOOD)
    add_aabb((KEY_X0, yk - SLIP_H, zf), (KEY_X1, yk - 0.004, zf + SLIP_D), M_SLIP)
    # burgundy felt strip along the back of the keys
    add_aabb((KEY_X0, yk - 0.022, Z_FALL), (KEY_X1, yk + 0.002, Z_FALL + 0.009), M_FELT)
    for i in range(N_NAT):
        cx = NAT_X[i]
        add_aabb((cx - NAT_W * 0.5, yk - 0.022, zb), (cx + NAT_W * 0.5, yk, zf), M_IVORY, aux=m * 64 + i)
    for j in range(N_SH):
        cx = SHARP_X[j]
        add_aabb((cx - SH_W * 0.5, yk - 0.004, shb), (cx + SH_W * 0.5, yk + SH_H, shf), M_EBONY, aux=m * 64 + j)
    # carved key cheeks at both ends of each manual
    for sgn in (-1, 1):
        xa, xb = sorted((sgn * 0.440, sgn * 0.502))
        add_aabb((xa, yk - 0.052, Z_FALL), (xb, yk + 0.030, zf + 0.006), M_TRIM)
        add_aabb((xa - 0.004, yk + 0.030, Z_FALL), (xb + 0.004, yk + 0.040, zf + 0.014), M_GILT)
# engraved brass manual name plates on the fallboard
for ypl in (yk0 + 0.030 for yk0 in YK):
    add_aabb((-0.090, ypl, Z_FALL), (0.090, ypl + 0.013, Z_FALL + 0.006), M_GILT)
    add_aabb((-0.080, ypl + 0.004, Z_FALL + 0.006), (0.080, ypl + 0.008, Z_FALL + 0.007), M_STEM)

# ---- stop jambs: ivory drawknobs, brass collars, crimson felt washers, ebony stems ----
KNOB_X, KNOB_Y, KNOB_PULL = [], [], []
kidx = 0
for sgn in (-1, 1):
    for col in (0.555, 0.650, 0.745):
        for row in (0.905, 0.990, 1.075, 1.160):
            kx, ky = sgn * col, row
            pull = 0.030 if ((kidx * 37 + 11) % 9) in (0, 1, 4) else 0.0
            z_cap = Z_FALL + 0.011 + 0.030 + pull
            add_cyl(2, Z_FALL - 0.002, Z_FALL + 0.008, kx, ky, 0.0265, M_COLLAR, cap_hi=True, aux=kidx)
            add_cyl(2, Z_FALL + 0.007, Z_FALL + 0.0125, kx, ky, 0.0238, M_FELT, cap_hi=True, aux=kidx)
            add_cyl(2, Z_FALL + 0.011, z_cap, kx, ky, 0.0075, M_STEM, cap_hi=False, aux=kidx)
            add_cyl(2, z_cap, z_cap + 0.012, kx, ky, 0.0215, M_KNOB, cap_lo=True, cap_hi=True, aux=kidx)
            KNOB_X.append(kx); KNOB_Y.append(ky); KNOB_PULL.append(pull)
            kidx += 1
KNOB_X = np.array(KNOB_X); KNOB_Y = np.array(KNOB_Y); KNOB_PULL = np.array(KNOB_PULL)

# ---- music desk (tilted mahogany board with open sheet music + burgundy ribbon) ----
B_DESK = np.array([0.0, 1.242, 0.035])
_dd = np.array([0.0, 0.255, -0.105])
DESK_LEN = float(np.linalg.norm(_dd))
E1 = np.array([1.0, 0.0, 0.0])
E2 = _dd / DESK_LEN
E3 = np.cross(E1, E2)
DESK_C = B_DESK + E2 * (0.5 * DESK_LEN)
hh = 0.5 * DESK_LEN
EZ = np.array([0.0, 0.0, 1.0])
add_local_box(DESK_C, E1, E2, E3, [-0.250, 0.250], [-hh, hh], [-0.010, 0.010], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [-0.250, -0.222], [-hh, hh], [0.010, 0.028], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [0.222, 0.250], [-hh, hh], [0.010, 0.028], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [-0.250, 0.250], [hh - 0.028, hh], [0.010, 0.030], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [-0.262, 0.262], [-hh, -hh + 0.034], [0.010, 0.042], M_DESK)
# carved cresting with gilded trefoil at the top of the desk
add_local_box(DESK_C, E1, E2, E3, [-0.085, 0.085], [hh, hh + 0.024], [-0.006, 0.020], M_TRIM)
add_ellipsoid(DESK_C + E2 * (hh + 0.030) + E3 * 0.022, (0.022, 0.019, 0.012), M_GILT)
for sgn in (-1, 1):
    add_ellipsoid(DESK_C + E1 * (sgn * 0.060) + E2 * (hh + 0.026) + E3 * 0.020, (0.014, 0.013, 0.010), M_GILT)
    add_ellipsoid(DESK_C + E1 * (sgn * 0.232) + E2 * (hh + 0.012) + E3 * 0.006, (0.013, 0.013, 0.013), M_GILT)
# open pages + ribbon
add_local_box(DESK_C, E1, E2, E3, [-0.214, -0.003], [-0.100, 0.100], [0.010, 0.0128], M_PAGE, aux=0.0)
add_local_box(DESK_C, E1, E2, E3, [0.003, 0.214], [-0.100, 0.100], [0.010, 0.0128], M_PAGE, aux=1.0)
RIB_C = DESK_C + E1 * 0.158 + E2 * (-0.013) + E3 * 0.0138
add_local_box(RIB_C, E1, E2, E3, [-0.008, 0.008], [-0.105, 0.105], [-0.0010, 0.0010], M_FELT)

# ---- frieze, impost, cornice ----
add_aabb((-0.82, Y_CONSOLE_TOP, -0.34), (0.82, 1.325, -0.085), M_TRIM)      # frieze
add_aabb((-0.82, 1.325, -0.36), (0.82, 1.405, -0.055), M_TRIM)              # impost beam
add_aabb((-0.84, 1.402, -0.055), (0.84, 1.428, -0.020), M_TRIM)             # cornice lip
add_aabb((-0.82, 1.409, -0.020), (0.82, 1.417, -0.014), M_GILT)             # gilt inlay
add_aabb((-0.74, Y_IMPOST, -0.36), (0.74, 1.478, -0.17), M_TRIM)            # windchest base behind pipes

# ---- gable helper: two sloped carved bars + gilt capping + crockets + apex ball ----
def add_gable(x_lo, x_hi, y_base, y_apex, zc, thick=0.030, depth=0.035, crockets=5):
    xm = 0.5 * (x_lo + x_hi)
    for xb in (x_lo, x_hi):
        dx_ = xm - xb
        dy_ = y_apex - y_base
        L = math.hypot(dx_, dy_)
        e2 = np.array([dx_ / L, dy_ / L, 0.0])
        e1 = np.array([e2[1], -e2[0], 0.0])   # into the gable triangle; e1 x e2 = +z
        mid = np.array([0.5 * (xb + xm), 0.5 * (y_base + y_apex), zc])
        add_local_box(mid, e1, e2, EZ, [-thick - 0.026, 0.024], [-0.5 * L - 0.020, 0.5 * L + 0.020],
                      [-depth, 0.018], M_TRIM)
        add_local_box(mid + e1 * 0.030, e1, e2, EZ, [-0.008, 0.010], [-0.5 * L - 0.028, 0.5 * L + 0.030],
                      [-depth - 0.004, 0.025], M_GILT)
        for k in range(crockets):
            t = (-0.36 + 0.72 * k / max(1, crockets - 1)) * L
            cx_ = mid[0] + e1[0] * 0.054 + e2[0] * t
            cy_ = mid[1] + e1[1] * 0.054 + e2[1] * t
            rr = 0.010 + 0.007 * math.sin(math.pi * (k + 0.5) / crockets)
            add_ellipsoid((cx_, cy_, zc + 0.004), (rr, rr, rr), M_GILT)
    add_ellipsoid((xm, y_apex + 0.012, zc), (0.026, 0.026, 0.024), M_GILT)


# ---- facade columns / piers ----
INNER_COLS = (-0.245, 0.245)
CORNER_PIERS = (-0.665, 0.665)
for xc in INNER_COLS:
    add_aabb((xc - 0.060, Y_IMPOST, -0.305), (xc + 0.060, 1.495, -0.115), M_TRIM)
    add_cyl(1, 1.495, 1.520, xc, -0.21, 0.054, M_GILT, cap_hi=True)
    add_cyl(1, 1.520, 2.600, xc, -0.21, 0.040, M_COLUMN, cap_hi=False)
    add_cyl(1, 2.585, 2.610, xc, -0.21, 0.047, M_GILT, cap_hi=True)
    add_frustum(xc, -0.21, 2.610, 2.690, 0.044, 0.080, M_GILT)
    add_aabb((xc - 0.092, 2.690, -0.302), (xc + 0.092, 2.716, -0.118), M_GILT)
    add_ellipsoid((xc, 2.738, -0.21), (0.026, 0.026, 0.026), M_GILT)
    add_frustum(xc, -0.21, 2.745, 2.935, 0.026, 0.002, M_GILT)
for xc in CORNER_PIERS:
    add_aabb((xc - 0.064, Y_IMPOST, -0.315), (xc + 0.064, 1.505, -0.110), M_TRIM)
    add_aabb((xc - 0.058, 1.505, -0.330), (xc + 0.058, 2.575, -0.120), M_TRIM)
    add_aabb((xc - 0.064, 2.575, -0.334), (xc + 0.064, 2.600, -0.114), M_GILT)
    add_frustum(xc, -0.218, 2.600, 2.905, 0.050, 0.003, M_GILT)
    add_ellipsoid((xc, 2.618, -0.218), (0.032, 0.032, 0.030), M_GILT)

# ---- pipes: centre bay = 9 silver pipes, side bays = 7 brass pipes each, in V arrays ----
PIPE_SPECS = []
for off in (0.192, 0.128, 0.064, 0.0, -0.064, -0.128, -0.192):
    top = 2.975 - 0.42 * (abs(off) / 0.235) - 0.072
    PIPE_SPECS.append((off, 0.0205, top, 0))
for sgn in (-1, 1):
    for i in range(5):
        ax = 0.320 + 0.066 * i
        top = 2.90 - 1.371 * abs(ax - 0.4505) - 0.068
        PIPE_SPECS.append((sgn * ax, 0.0215, top, 1))
N_PIPES = len(PIPE_SPECS)
PIPE_X = np.array([p[0] for p in PIPE_SPECS])
PIPE_R = np.array([p[1] for p in PIPE_SPECS])
PIPE_TOP = np.array([p[2] for p in PIPE_SPECS])
PIPE_KIND = np.array([p[3] for p in PIPE_SPECS])
PIPE_YM0 = np.full(N_PIPES, Y_MOUTH)
PIPE_MH = 1.18 * PIPE_R
for i in range(N_PIPES):
    cx, r, top, kind = PIPE_SPECS[i]
    bmat = M_PIPE_BRASS if kind == 1 else M_PIPE_SILVER
    ym0 = Y_MOUTH
    ym1 = ym0 + PIPE_MH[i]
    add_cyl(1, ym0, top, cx, PZ_PIPE, r, bmat, cap_hi=True, aux=i)                    # pipe body
    add_frustum(cx, PZ_PIPE, Y_IMPOST, ym0, r * 0.30, r, bmat, aux=i)                 # conical foot
    add_cyl(1, Y_IMPOST, Y_IMPOST + 0.020, cx, PZ_PIPE, r * 1.18, M_GILT, cap_hi=True, aux=i)  # foot ring
    add_cyl(1, ym0 - 0.016, ym0 + 0.003, cx, PZ_PIPE, r * 1.06, M_GILT, cap_hi=True, aux=i)    # lower lip
    add_cyl(1, ym1 - 0.003, ym1 + 0.022, cx, PZ_PIPE, r * 1.09, M_GILT, cap_hi=True, aux=i)    # upper lip

# ---- crocketed gables over the three bays + central finial cross ----
add_gable(-0.235, 0.235, 2.555, 2.975, -0.170)
for sgn in (-1, 1):
    add_gable(sgn * 0.270, sgn * 0.620, 2.660, 2.900, -0.170, thick=0.026, depth=0.032, crockets=4)
add_frustum(0.0, -0.170, 2.996, 3.076, 0.020, 0.002, M_GILT)
add_aabb((-0.006, 3.052, -0.178), (0.006, 3.108, -0.162), M_GILT)
add_aabb((-0.024, 3.076, -0.178), (0.024, 3.086, -0.162), M_GILT)

# ---- pedalboard glimpsed at the bottom front ----
PED_B = np.array([0.0, 0.585, 0.545])
_pd = np.array([0.0, -0.105, 0.335])
PED_LEN = float(np.linalg.norm(_pd))
PE2 = _pd / PED_LEN
PE3 = np.array([0.0, PE2[2], -PE2[1]])
PE1 = np.array([1.0, 0.0, 0.0])
PED_MID = PED_B + PE2 * (0.5 * PED_LEN) - PE3 * 0.015
N_PED = 17
PED_PITCH = 1.24 / N_PED
for i in range(N_PED):
    cx = -0.62 + PED_PITCH * (i + 0.5)
    add_local_box(PED_MID + PE1 * cx, PE1, PE2, PE3, [-0.031, 0.031], [-0.5 * PED_LEN, 0.5 * PED_LEN],
                  [-0.015, 0.015], M_PEDAL, aux=i)
for i in range(N_PED - 1):
    if (i % 7) in (0, 1, 3, 4, 5):
        cx = -0.62 + PED_PITCH * (i + 1)
        add_local_box(PED_MID + PE1 * cx + PE3 * 0.020, PE1, PE2, PE3, [-0.017, 0.017], [-0.055, 0.135],
                      [-0.020, 0.020], M_PEDAL_SH, aux=i)

# ==== BACKGROUND + SHADING ====
# ---- background: midnight stone wall + glowing gothic rose window (linear HDR) ----
gx, gy = Xg, Yg
RW_CX, RW_CY, RW_R = 280.0, 151.0, 149.0
RW_GLASS = 134.5
dxw = gx - RW_CX
dyw = gy - RW_CY
rw = np.sqrt(dxw * dxw + dyw * dyw)
aw = np.arctan2(dyw, dxw) / (2.0 * np.pi) + 0.5

bg = np.zeros((HR, WR, 3), dtype=np.float64)
leftw = np.clip(1.0 - gx / 600.0, 0.0, 1.0)
bg[..., 0] = 0.0014 + 0.0028 * leftw
bg[..., 1] = 0.0026 + 0.0052 * leftw
bg[..., 2] = 0.0075 + 0.0155 * leftw
# stone ashlar courses (subtle)
rowf = gy / 44.0
rowi = np.floor(rowf)
fxb = gx / 98.0 + 0.5 * (rowi % 2.0)
horb = (0.5 - np.abs(rowf - rowi - 0.5)) * 44.0
ver = (0.5 - np.abs(fxb - np.floor(fxb) - 0.5)) * 98.0
joint = np.minimum(horb, ver)
tone = 0.90 + 0.22 * (hash2(np.floor(fxb) % 53.0 + rowi * 7.0, rowi % 41.0, 3.0) - 0.5) * 2.0
ash = tone * (0.84 + 0.16 * sstep(0.0, 2.2, joint))
bg *= ash[..., None]

# rose window tracery + glass
IN_GLASS = rw < RW_GLASS
fr24 = aw * 24.0; fr24 -= np.floor(fr24)
d_s24 = np.minimum(fr24, 1.0 - fr24) * (2.0 * np.pi * rw / 24.0)
fr12 = aw * 12.0; fr12 -= np.floor(fr12)
d_s12 = np.minimum(fr12, 1.0 - fr12) * (2.0 * np.pi * rw / 12.0)
fr8 = aw * 8.0; fr8 -= np.floor(fr8)
d_s8 = np.minimum(fr8, 1.0 - fr8) * (2.0 * np.pi * rw / 8.0)
R_BOSS, R_I2, R_IN, R_MID, R_OUTG = 26.5, 44.0, 60.0, 88.5, 117.0
MW = 2.0
mull = (np.abs(rw - R_BOSS) < MW) | (np.abs(rw - R_I2) < MW) | (np.abs(rw - R_IN) < MW) | \
       (np.abs(rw - R_MID) < MW) | (np.abs(rw - R_OUTG) < MW) | (np.abs(rw - RW_GLASS) < MW)
mull |= (d_s24 < MW) & (rw > R_OUTG - 2) & (rw < RW_GLASS + 2)
mull |= (d_s12 < MW) & (rw > R_IN - 2) & (rw < R_OUTG + 2)
mull |= (d_s8 < MW) & (rw > R_BOSS) & (rw < R_IN + 2)
mull &= IN_GLASS

s24 = np.floor(aw * 24.0).astype(np.int64) % 24
s12 = np.floor(aw * 12.0).astype(np.int64) % 12
s8 = np.floor(aw * 8.0).astype(np.int64) % 8
col = np.zeros((HR, WR, 3), dtype=np.float64)
GOLD = np.array([1.30, 0.86, 0.28]); ORANGE = np.array([1.25, 0.56, 0.13])
RUBY = np.array([1.08, 0.15, 0.11]); ROSE = np.array([1.05, 0.28, 0.22])
EMER = np.array([0.08, 0.58, 0.30]); SAPH = np.array([0.09, 0.29, 0.98])
VIOL = np.array([0.44, 0.14, 0.86]); AMBR = np.array([1.18, 0.68, 0.17])
for mask, cond, ca, cb in (
        ((rw >= R_BOSS) & (rw < R_I2), (s8 % 2 == 0), GOLD, ORANGE),
        ((rw >= R_I2) & (rw < R_IN), (s8 % 2 == 0), RUBY, AMBR),
        ((rw >= R_IN) & (rw < R_MID), (s12 % 2 == 0), EMER, RUBY),
        ((rw >= R_MID) & (rw < R_OUTG), (s12 % 2 == 0), SAPH, AMBR),
        ((rw >= R_OUTG) & (rw < RW_GLASS), (s24 % 2 == 0), SAPH, VIOL)):
    col[mask & cond] = ca
    col[mask & ~cond] = cb
# outer ring ruby/emerald accents every sixth bay
om = (rw >= R_OUTG) & (rw < RW_GLASS)
col[om & (s24 == 3)] = RUBY
col[om & (s24 == 15)] = RUBY
col[om & (s24 == 9)] = EMER
col[om & (s24 == 21)] = EMER
# cathedral glass texture + per-cell variation + radial brightening
zone = ((rw > R_I2).astype(np.int64) + (rw > R_IN) + (rw > R_MID) + (rw > R_OUTG)).astype(np.float64)
hc = hash2(np.floor(aw * 24.0).astype(np.float64), zone, 5.0)
col *= (0.72 + 0.52 * hc)[..., None]
tex = 0.80 + 0.26 * np.sin(rw * 0.23 + aw * 46.0 + hc * 6.0) * np.sin(rw * 0.09 - aw * 17.0 + hc * 3.0)
col *= tex[..., None]
col *= (1.0 + 0.55 * np.exp(-(rw / 62.0) ** 2))[..., None]
# richer glass chroma
_lum = col @ np.array([0.30, 0.59, 0.11])
col = np.clip(_lum[..., None] + (col - _lum[..., None]) * 1.30, 0.0, None)
# radiant center boss
mb = rw < R_BOSS
bpet = 0.72 + 0.28 * np.cos(aw * 2.0 * np.pi * 8.0) * np.clip(rw / 12.0, 0.0, 1.0)
bring = 0.86 + 0.14 * np.sin(rw * 0.9)
bcol = np.array([2.6, 1.85, 0.80])[None, None, :] * (bpet * bring)[..., None]
bcol += np.exp(-(rw / 10.0) ** 2)[..., None] * np.array([2.0, 1.5, 0.8])[None, None, :]
col[mb] = bcol[mb]

glass_emit = (IN_GLASS & ~mull)
ring_m = (rw >= RW_GLASS) & (rw < RW_R)
tr_col = np.array([0.052, 0.044, 0.038])[None, None, :] * (0.72 + 0.60 * np.exp(-((rw - 70.0) / 55.0) ** 2))[..., None]
vtone = 0.72 + 0.42 * hash2(s24.astype(np.float64), np.ones_like(rw), 9.0)
vjoint = np.minimum(d_s24, np.minimum(np.abs(rw - RW_GLASS), np.abs(rw - RW_R))) < 1.4
vcol = np.array([0.072, 0.061, 0.050])[None, None, :] * vtone[..., None] * \
       (0.50 + 0.55 * np.exp(-np.maximum(rw - RW_GLASS, 0.0) / 9.0))[..., None]
vcol *= np.where(vjoint, 0.42, 1.0)[..., None]
win_repl = IN_GLASS | ring_m
bg *= (1.0 - win_repl[..., None])
bg += np.where(glass_emit[..., None], col * 1.12, 0.0)
bg += np.where((mull & IN_GLASS)[..., None], tr_col, 0.0)
bg += np.where(ring_m[..., None], vcol, 0.0)
# outer molding ring
mold_m = (rw >= RW_R) & (rw < RW_R + 8.0)
mg = 0.85 + 0.35 * np.sin(np.clip((rw - RW_R) / 8.0, 0, 1) * np.pi)
bg = np.where(mold_m[..., None], bg * 0.25 + np.array([0.055, 0.046, 0.040])[None, None, :] * mg[..., None] * 0.85, bg)

# glow from the glass
src = np.where(glass_emit[..., None], col * 0.55, 0.0)
simg = Image.fromarray((np.clip(src, 0.0, 1.0) * 255 + 0.5).astype(np.uint8), "RGB")
gb1 = np.asarray(simg.filter(ImageFilter.GaussianBlur(radius=24.0 * SS))).astype(np.float64) / 255.0
gb2 = np.asarray(simg.filter(ImageFilter.GaussianBlur(radius=6.0 * SS))).astype(np.float64) / 255.0
bg += (gb1 * 0.80 + gb2 * 0.40) * 0.95
# halos + aura
gd = np.sqrt(((gx - RW_CX) * 0.92) ** 2 + ((gy - RW_CY) * 0.74) ** 2)
halo1 = np.exp(-(gd / 225.0) ** 2) * 0.040
halo2 = np.exp(-(gd / 115.0) ** 2) * 0.052
bg[..., 0] += halo1 * 1.0 + halo2 * 1.0
bg[..., 1] += halo1 * 0.50 + halo2 * 0.56
bg[..., 2] += halo1 * 0.22 + halo2 * 0.26
aura = np.exp(-(((gx - RW_CX) / 320.0) ** 2 + ((gy - RW_CY + 20.0) / 250.0) ** 2)) * 0.022
bg[..., 0] += aura * 0.35; bg[..., 1] += aura * 0.42; bg[..., 2] += aura * 0.95
# sunburst rays around the window
ray = (0.5 + 0.5 * np.cos(aw * 2.0 * np.pi * 12.0 + 0.7 * np.sin(aw * 2.0 * np.pi * 5.0 + 0.4))) ** 7
raymask = sstep(RW_R - 6.0, RW_R + 36.0, rw) * np.exp(-np.maximum(rw - RW_R, 0.0) / 125.0)
rayl = ray * raymask * 0.042
bg[..., 0] += rayl * 1.0; bg[..., 1] += rayl * 0.62; bg[..., 2] += rayl * 0.34
# diagonal shafts descending to the right across the organ
for sxv, sw_, amp in ((122.0, 22.0, 0.030), (214.0, 34.0, 0.022), (312.0, 20.0, 0.014)):
    sbeam = np.exp(-((gx - (sxv + 0.46 * (gy - 60.0))) / sw_) ** 2) * \
            np.exp(-((gy - 330.0) / 235.0) ** 2) * amp
    sbeam *= np.clip((585.0 - gx) / 130.0, 0.0, 1.0)
    bg[..., 0] += sbeam * 1.0; bg[..., 1] += sbeam * 0.68; bg[..., 2] += sbeam * 0.38
# warm pool on the floor / base glow at bottom left
pool = np.exp(-(((gx - 190.0) / 220.0) ** 2 + ((gy - 628.0) / 60.0) ** 2)) * 0.050
bg[..., 0] += pool * 1.0; bg[..., 1] += pool * 0.46; bg[..., 2] += pool * 0.20
# dark floor plane catching a warm sheen
fl = sstep(596.0, 620.0, gy)
fl_t = np.clip((gy - 596.0) / 64.0, 0.0, 1.0)
flc = np.array([0.028, 0.013, 0.007])[None, None, :] * (1.0 - 0.60 * fl_t)[..., None]
flc += (np.exp(-((gx - 270.0) / 200.0) ** 2) * (1.0 - 0.35 * fl_t))[..., None] * np.array([0.040, 0.018, 0.009])[None, None, :]
bg = bg * (1.0 - fl[..., None]) + flc * fl[..., None]
# fade to dark on the right
fade = 1.0 - 0.96 * sstep(400.0, 560.0, gx)
bg *= fade[..., None]
bg += (rng.random((HR, WR, 1)) - 0.5) * 0.008


# ---- environment ----
def env_map(rd):
    y = rd[..., 1]
    e = np.zeros_like(rd)
    up = np.clip(y * 0.5 + 0.5, 0.0, 1.0)
    low = np.array([0.016, 0.007, 0.004])
    mid = np.array([0.012, 0.012, 0.020])
    high = np.array([0.002, 0.005, 0.016])
    for c in range(3):
        e[..., c] = np.where(up < 0.52, low[c] + (mid[c] - low[c]) * (up / 0.52),
                             mid[c] + (high[c] - mid[c]) * ((up - 0.52) / 0.48))
    e += (np.exp(-((y - 0.04) / 0.10) ** 2))[..., None] * np.array([0.30, 0.10, 0.03])
    # key: warm golden light upper-left-front
    L1 = normalize([-0.52, 0.62, 0.58]); d1 = np.clip(rd @ L1, 0.0, 1.0)
    e += (d1 ** 150 * 22.0 + d1 ** 28 * 1.6 + d1 ** 5 * 0.07)[..., None] * np.array([1.0, 0.89, 0.73])
    # cool blue rim from the right
    L3 = normalize([0.62, 0.40, 0.42]); d3 = np.clip(rd @ L3, 0.0, 1.0)
    e += (d3 ** 120 * 12.0 + d3 ** 24 * 0.55 + d3 ** 6 * 0.05)[..., None] * np.array([0.34, 0.60, 1.0])
    # warm front fill (console-facing)
    L0 = normalize([-0.58, 0.10, 0.80]); d0 = np.clip(rd @ L0, 0.0, 1.0)
    e += (d0 ** 95 * 13.0 + d0 ** 18 * 0.9)[..., None] * np.array([1.0, 0.86, 0.64])
    # rose-window glow from behind-left (ruby/amber heart)
    rwd = normalize([-0.32, 0.22, -0.92]); dwin = np.clip(rd @ rwd, 0.0, 1.0)
    e += (dwin ** 22 * 2.4 + dwin ** 6 * 0.5)[..., None] * np.array([1.0, 0.42, 0.28])
    e += (dwin ** 90 * 8.0)[..., None] * np.array([1.0, 0.72, 0.36])
    # front softbox for the console faces
    front = np.exp(-((rd[..., 0] - 0.02) / 0.52) ** 2 - ((rd[..., 1] - 0.18) / 0.40) ** 2) * np.clip(rd[..., 2], 0.0, 1.0)
    e += front[..., None] * np.array([2.2, 1.55, 0.82]) * 0.20
    # overhead warm strip light
    strip = np.exp(-((rd[..., 1] - 0.74) / 0.040) ** 2) * np.exp(-(rd[..., 0] / 0.16) ** 2)
    strip = np.where(rd[..., 2] > 0.15, strip, 0.0)
    e += strip[..., None] * np.array([1.0, 0.88, 0.70]) * 3.0
    # warm window reflection seen from the front-left (reflected in pipe bellies)
    win = np.exp(-((rd[..., 0] + 0.34) / 0.24) ** 2 - ((rd[..., 1] - 0.42) / 0.24) ** 2) * np.clip(rd[..., 2] + 0.25, 0.0, 1.0)
    e += win[..., None] * np.array([1.30, 0.72, 0.38]) * 0.32
    # back panel + cool side
    back_panel = np.exp(-((rd[..., 0] + 0.20) / 0.55) ** 2 - ((rd[..., 1] - 0.56) / 0.38) ** 2)
    back_panel *= np.clip(-rd[..., 2] * 1.3 + 0.25, 0.0, 1.0)
    e += back_panel[..., None] * np.array([1.15, 1.02, 0.86]) * 0.42
    band = np.exp(-((rd[..., 1] - 0.46) / 0.085) ** 2 - ((rd[..., 0] + 0.15) / 0.55) ** 2)
    band *= np.clip(-rd[..., 2] * 1.5 + 0.1, 0.0, 1.0)
    e += band[..., None] * np.array([1.0, 0.92, 0.80]) * 1.5
    cool_back = np.exp(-((rd[..., 0] - 0.48) / 0.34) ** 2 - ((rd[..., 1] - 0.50) / 0.34) ** 2)
    cool_back *= np.clip(-rd[..., 2] * 1.4 + 0.1, 0.0, 1.0)
    e += cool_back[..., None] * np.array([0.42, 0.66, 1.0]) * 0.55
    # vertical strip lights -> clean cylindrical highlights on the pipes
    az = np.arctan2(rd[..., 0], rd[..., 2])
    azm = np.clip((rd[..., 1] + 0.35) / 0.95, 0.0, 1.0)
    stL = np.exp(-((az + 0.58) / 0.095) ** 2) * azm
    e += stL[..., None] * np.array([1.02, 0.93, 0.80]) * 13.0
    stC = np.exp(-((az + 0.05) / 0.030) ** 2) * azm
    e += stC[..., None] * np.array([0.88, 0.95, 1.0]) * 10.0
    stR = np.exp(-((az - 0.47) / 0.12) ** 2) * azm
    e += stR[..., None] * np.array([0.42, 0.62, 1.0]) * 6.0
    stA = np.exp(-((az - 0.92) / 0.16) ** 2) * azm
    e += stA[..., None] * np.array([1.0, 0.56, 0.24]) * 3.2
    e *= (1.0 - 0.86 * np.clip((-rd[..., 1] - 0.02) / 0.22, 0.0, 1.0))[..., None]
    down = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.7
    e += down[..., None] * np.array([0.30, 0.135, 0.055]) * 0.5
    return e


# ---- shading setup ----
hys, hxs = np.where(best_mat >= 0)
t_hit = best_t[hys, hxs]
mat_hit = best_mat[hys, hxs]
aux_hit = best_aux[hys, hxs]
dxh = DX[hys, hxs]; dyh = DY[hys, hxs]; dzh = DZ[hys, hxs]
P = np.stack([O[0] + t_hit * dxh, O[1] + t_hit * dyh, O[2] + t_hit * dzh], axis=-1)
N = normalize(np.stack([best_nx[hys, hxs], best_ny[hys, hxs], best_nz[hys, hxs]], axis=-1))
V = -np.stack([dxh, dyh, dzh], axis=-1)
flip = np.sum(N * V, axis=-1) < 0.0
N[flip] *= -1.0
px = P[:, 0]; py = P[:, 1]; pz = P[:, 2]

albedo = np.zeros_like(P)
metallic = np.zeros(len(P))
rough = np.full(len(P), 0.5)
ao = np.ones(len(P))
spec_extra = np.ones(len(P))


def set_mat(mask, base, met, rgh, spec=1.0):
    albedo[mask] = base
    metallic[mask] = met
    rough[mask] = rgh
    spec_extra[mask] = spec


MAHOG_DARK = np.array([0.020, 0.0055, 0.0030])
MAHOG_LIGHT = np.array([0.185, 0.052, 0.0200])
CASE_DARK = np.array([0.013, 0.0055, 0.0028])
CASE_LIGHT = np.array([0.105, 0.042, 0.0170])
GOLD_ALB = np.array([0.93, 0.70, 0.29])


def wood_alb(u, v, dark, light, gs=1.0):
    warp = (0.95 * np.sin(u * 2.1 + v * 1.6 + 0.5) + 0.55 * np.sin(u * 4.9 - v * 2.7 + 2.1) +
            0.30 * np.sin(u * 1.3 + v * 0.9 + 1.4))
    g1 = 0.5 + 0.5 * np.sin(v * 74.0 * gs + warp * 4.8 + 0.3)
    g2 = 0.5 + 0.5 * np.sin(v * 235.0 * gs + warp * 10.5 + 1.1)
    broad = 0.5 + 0.5 * np.sin(v * 18.0 * gs + warp * 1.9 + 0.9)
    mod = 0.72 + 0.28 * np.sin(u * 3.3 + v * 21.0 + warp)
    fig = np.clip(0.34 * broad + 0.42 * g1 + 0.24 * g2, 0.0, 1.0)
    fig = 0.30 + 0.50 * (fig ** 1.1) * mod + 0.10 * (1.0 - mod)
    alb = dark[None, :] + (light - dark)[None, :] * fig[:, None]
    alb *= (0.90 + 0.12 * g2)[:, None]
    alb *= (0.84 + 0.22 * (0.5 + 0.5 * np.sin(u * 4.7 + v * 2.3 + 1.1)) * (0.6 + 0.4 * np.sin(u * 1.9 - v * 3.1)))[:, None]
    return alb, fig, g2


set_mat(mat_hit == M_COLLAR, (0.90, 0.66, 0.28), 1.0, 0.20, 1.0)
set_mat(mat_hit == M_STEM, (0.020, 0.016, 0.013), 0.0, 0.16, 0.85)
set_mat(mat_hit == M_GILT, GOLD_ALB, 1.0, 0.17, 1.06)
set_mat(mat_hit == M_PEDAL_SH, (0.020, 0.016, 0.013), 0.0, 0.14, 0.85)
set_mat(mat_hit == M_FELT, (0.115, 0.009, 0.013), 0.0, 0.90, 0.12)

# ==== SHADING BLOCKS ====
# ---- console case / jambs / fallboard (polished mahogany) ----
mw = mat_hit == M_WOOD
if np.any(mw):
    pw_ = P[mw]; nw_ = N[mw]
    is_top = nw_[:, 1] > 0.7
    is_front = nw_[:, 2] > 0.5
    side_r = (nw_[:, 0] > 0.5) & (pw_[:, 0] > CX_HALF - 0.02) & (pw_[:, 1] < Y_CONSOLE_TOP)
    side_l = (nw_[:, 0] < -0.5) & (pw_[:, 0] < -CX_HALF + 0.02) & (pw_[:, 1] < Y_CONSOLE_TOP)
    u = np.where(is_top, pw_[:, 0], np.where(is_front, pw_[:, 0], pw_[:, 2]))
    v = np.where(is_top, pw_[:, 2], pw_[:, 1])
    alb_w, fig, g2 = wood_alb(u, v, MAHOG_DARK, MAHOG_LIGHT)
    tone = np.ones(len(pw_))
    jamb_f = is_front & (np.abs(pw_[:, 0]) > 0.505) & (pw_[:, 1] < Y_CONSOLE_TOP)
    fall_f = is_front & (np.abs(pw_[:, 0]) <= 0.505) & (pw_[:, 1] < Y_CONSOLE_TOP)
    low_f = is_front & (pw_[:, 2] > 0.45)
    tone = np.where(jamb_f, 1.05, tone)
    tone = np.where(fall_f, 0.86, tone)
    tone = np.where(side_r | side_l, 0.88, tone)
    tone = np.where(is_top, 0.94, tone)
    alb_w *= tone[:, None]
    aow = np.ones(len(pw_))
    gilts = np.zeros(len(pw_), dtype=bool)
    # --- keybed front: three recessed panels, gilt fillets, gilded rose medallion ---
    if np.any(low_f):
        sub = np.flatnonzero(low_f)
        fx = pw_[sub, 0]; fy = pw_[sub, 1]
        axp = np.abs(fx)
        d_center = np.minimum(0.235 - axp, np.minimum(fy - 0.585, 0.800 - fy))
        d_side = np.minimum(np.minimum(axp - 0.265, 0.705 - axp), np.minimum(fy - 0.585, 0.800 - fy))
        in_center = (axp < 0.235) & (fy > 0.585) & (fy < 0.800)
        in_side = (axp > 0.265) & (axp < 0.705) & (fy > 0.585) & (fy < 0.800)
        in_panel = in_center | in_side
        d_in = np.where(in_center, d_center, d_side)
        in_outer = (axp < 0.735) & (fy > 0.560) & (fy < 0.822)
        panel_t = np.where(in_panel, 0.58 + 0.42 * sstep(0.0, 0.016, d_in), 1.0)
        bevel = np.where(in_panel, 1.0 + 0.10 * sstep(0.028, 0.007, d_in), 1.0)
        frame = in_outer & ~in_panel & (d_in > -0.013) & (d_in < -0.004)
        rcx = fx; rcy = fy - 0.6925
        rr = np.sqrt(rcx * rcx + rcy * rcy); th = np.arctan2(rcy, rcx)
        ring = (rr > 0.086) & (rr < 0.097)
        star = rr < 0.080 * (0.50 + 0.50 * np.abs(np.cos(4.0 * th)))
        boss = rr < 0.020
        petal_cut = (rr > 0.050) & (rr < 0.058) & (np.abs(np.cos(2.0 * th)) < 0.25)
        ros = (ring | star | boss) & ~petal_cut
        for sgn_ in (-1.0, 1.0):
            rx2 = fx - sgn_ * 0.485; ry2 = fy - 0.6925
            l1_ = np.abs(rx2) + np.abs(ry2)
            ros |= (l1_ < 0.060) & (l1_ > 0.036)
        gm = frame | ros
        alb_sub = alb_w[sub] * (panel_t * bevel)[:, None]
        alb_sub[gm] = GOLD_ALB
        alb_w[sub] = alb_sub
        gilts[sub[gm]] = True
        aol = np.where(in_panel, 0.64 + 0.36 * sstep(0.0, 0.014, d_in), 0.92)
        aol *= 0.86 + 0.14 * sstep(0.565, 0.64, fy)
        aol *= 0.82 + 0.18 * sstep(0.826, 0.74, fy)
        aol[gm] = 0.95
        aow[sub] = aol
    # --- jamb faces: AO around drawknobs + recessed knob field ---
    if np.any(jamb_f):
        sub = np.flatnonzero(jamb_f)
        jx = pw_[sub, 0]; jy = pw_[sub, 1]
        near = np.zeros(len(jx))
        for i in range(len(KNOB_X)):
            near = np.maximum(near, sstep(0.050, 0.026, np.hypot(jx - KNOB_X[i], jy - KNOB_Y[i])))
        aoj = 1.0 - 0.36 * near
        aoj *= 0.62 + 0.38 * sstep(1.238, 1.180, jy)
        infld = (np.abs(jx) > 0.525) & (np.abs(jx) < 0.775) & (jy > 0.875) & (jy < 1.215)
        aoj *= np.where(infld, 0.88, 0.66)
        aow[sub] = aoj
    if np.any(fall_f):
        sub = np.flatnonzero(fall_f)
        fy = pw_[sub, 1]
        aow[sub] = 0.70 + 0.30 * sstep(0.84, 1.21, fy)
    if np.any(side_r | side_l):
        sub = np.flatnonzero(side_r | side_l)
        sz = pw_[sub, 2]; sy_ = pw_[sub, 1]
        aos = (0.52 + 0.48 * sstep(-0.36, 0.14, sz)) * (0.80 + 0.20 * sstep(0.84, 1.05, sy_))
        inp = (np.abs(sz + 0.11) < 0.135) & (np.abs(sy_ - 1.02) < 0.115)
        edge = np.maximum(0.135 - np.abs(sz + 0.11), 0.115 - np.abs(sy_ - 1.02))
        aos = np.where(inp, aos * 1.10 * (0.72 + 0.28 * sstep(0.0, 0.016, edge)), aos * 0.84)
        aow[sub] = aos
    aow = np.where(is_top & ~low_f, 0.78, aow)
    ao[mw] = aow
    albedo[mw] = alb_w
    rough[mw] = np.where(gilts, 0.20, 0.26 + 0.14 * (1.0 - fig))
    metallic[mw] = np.where(gilts, 1.0, 0.0)
    spec_extra[mw] = np.where(gilts, 1.0, np.where(is_front | side_r | side_l | is_top, 0.78, 0.40))
    tv = np.where(is_top[:, None], np.array([[0.0, 0.0, 1.0]]), np.array([[0.0, 1.0, 0.0]]))
    N[mw] = normalize(nw_ + tv * (0.05 * (g2 - 0.5))[:, None])

# ---- carved case wood: frieze, impost (dentils), piers, columns' plinths, gables ----
mt = mat_hit == M_TRIM
if np.any(mt):
    pt = P[mt]; nt = N[mt]
    is_front = nt[:, 2] > 0.5
    is_top = nt[:, 1] > 0.7
    is_pil = (pt[:, 1] > 1.43) & (pt[:, 2] < -0.09)
    u = np.where(is_pil, pt[:, 1], pt[:, 0])
    v = np.where(is_pil, pt[:, 0], np.where(is_top, pt[:, 2], pt[:, 1]))
    alb_t, fig_t, g2_t = wood_alb(u, v, CASE_DARK, CASE_LIGHT)
    aot = np.ones(len(pt))
    gm = np.zeros(len(pt), dtype=bool)
    # dentil band on the impost front
    dent = is_front & (pt[:, 2] > -0.075) & (pt[:, 2] < -0.045) & (pt[:, 1] > 1.340) & (pt[:, 1] < 1.394) & (np.abs(pt[:, 0]) < 0.815)
    if np.any(dent):
        fx = (pt[dent, 0] + 0.008) / 0.032; fr = fx - np.floor(fx)
        tooth = sstep(0.0, 0.08, fr) * sstep(0.62, 0.54, fr)
        alb_t[dent] *= (0.78 + 0.26 * tooth)[:, None]
        aot[dent] = 0.48 + 0.52 * tooth
    # gilded quatrefoil frieze
    fz = is_front & (pt[:, 2] > -0.10) & (pt[:, 2] < -0.07) & (pt[:, 1] > 1.240) & (pt[:, 1] < 1.325) & (np.abs(pt[:, 0]) < 0.818)
    if np.any(fz):
        sub = np.flatnonzero(fz)
        fx = pt[sub, 0]; fy = pt[sub, 1]
        uu = (fx + 0.819) / 0.117
        ci = np.floor(uu); fx0 = (uu - ci - 0.5) * 0.117
        cy = fy - 1.2815
        rho = np.sqrt(fx0 * fx0 + cy * cy); th = np.arctan2(cy, fx0)
        rq = 0.034 * (0.70 + 0.30 * np.abs(np.cos(2.0 * th)))
        inf_ = (fy > 1.248) & (fy < 1.318) & (np.abs(fx) < 0.805)
        qm = inf_ & (rho < rq) & (rho > 0.0075) & (np.abs(fx0) < 0.049) & (ci >= 0) & (ci < 14)
        rule = inf_ & ((fy < 1.2515) | (fy > 1.3145))
        g = qm | rule
        alb_t[sub[g]] = GOLD_ALB
        gm[sub[g]] = True
        a = np.where(inf_, 0.78, 0.86)
        a[g] = 0.95
        aot[sub] = a
    # corner piers: recessed panels with gilt borders
    pier = is_front & (pt[:, 2] > -0.14) & (pt[:, 2] < -0.115) & (pt[:, 1] > 1.505) & (pt[:, 1] < 2.575) & (np.abs(pt[:, 0]) > 0.60)
    if np.any(pier):
        sub = np.flatnonzero(pier)
        px_ = pt[sub, 0]; py_ = pt[sub, 1]
        xc_ = np.where(px_ > 0, 0.665, -0.665)
        d_p = np.minimum(np.minimum(0.033 - np.abs(px_ - xc_), py_ - 1.560), 2.520 - py_)
        inside = d_p > 0.0
        frame = (d_p > -0.012) & (d_p < -0.003) & (py_ > 1.535) & (py_ < 2.545)
        alb_t[sub[frame]] = GOLD_ALB
        gm[sub[frame]] = True
        alb_t[sub[inside]] *= (0.60 + 0.40 * sstep(0.0, 0.014, d_p[inside]))[:, None]
        a = np.ones(len(sub))
        a[inside] = 0.68 + 0.32 * sstep(0.0, 0.02, d_p[inside])
        a[frame] = 0.95
        aot[sub] = a
    aot = np.where(is_pil, aot * (0.72 + 0.28 * np.clip((pt[:, 1] - Y_IMPOST) / 0.20, 0.0, 1.0)), aot)
    aot = np.where(is_top & (pt[:, 1] > 1.50) & ~is_pil, 1.0, aot)
    ao[mt] = aot
    albedo[mt] = alb_t
    rough[mt] = np.where(gm, 0.18, 0.25 + 0.13 * (1.0 - fig_t))
    metallic[mt] = np.where(gm, 1.0, 0.0)
    spec_extra[mt] = np.where(gm, 1.05, np.where(is_front | is_top, 0.80, 0.42))
    tv = np.where((is_pil | ~is_top)[:, None], np.array([[0.0, 0.0, 1.0]]), np.array([[0.0, 1.0, 0.0]]))
    N[mt] = normalize(nt + tv * (0.05 * (g2_t - 0.5))[:, None])

# ---- dark key-bed floor ----
mdw = mat_hit == M_DARKWOOD
if np.any(mdw):
    albedo[mdw] = np.array([0.012, 0.0045, 0.0025])
    rough[mdw] = 0.55
    metallic[mdw] = 0.0
    spec_extra[mdw] = 0.25
    ao[mdw] = 0.5

# ---- polished key slips (rounded front lip) ----
msl = mat_hit == M_SLIP
if np.any(msl):
    ps = P[msl]; ns = N[msl].copy()
    mi_ = np.clip(np.rint((ps[:, 1] - 0.880) / 0.110).astype(np.int64), 0, 2)
    top_y = YK[mi_] - 0.004
    zsf = Z_KEY_FRONT - M_STAGGER * mi_ + SLIP_D
    is_top = ns[:, 1] > 0.7
    is_front = ns[:, 2] > 0.7
    u = ps[:, 0]; v = np.where(is_top, ps[:, 2], ps[:, 1])
    alb_s, fig_s, g2_s = wood_alb(u, v, MAHOG_DARK * 0.9, MAHOG_LIGHT * 0.95, 1.15)
    alb_s *= 1.10
    nose_t = np.clip((ps[:, 2] - (zsf - 0.013)) / 0.013, 0.0, 1.0)
    nose_f = np.clip((ps[:, 1] - (top_y - 0.013)) / 0.013, 0.0, 1.0)
    ns[:, 2] = np.where(is_top, ns[:, 2] + nose_t * 0.65, ns[:, 2])
    ns[:, 1] = np.where(is_front, ns[:, 1] + nose_f * 0.65, ns[:, 1])
    N[msl] = normalize(ns)
    a_s = np.where(is_top, 0.92 + 0.08 * nose_t, 0.86)
    a_s *= 0.58 + 0.42 * sstep(top_y - SLIP_H, top_y - 0.010, ps[:, 1])
    ao[msl] = a_s
    albedo[msl] = alb_s
    rough[msl] = 0.15 + 0.10 * (1.0 - fig_s)
    metallic[msl] = 0.0
    spec_extra[msl] = 1.45

# ---- fluted facade column shafts ----
mcol = mat_hit == M_COLUMN
if np.any(mcol):
    pcl = P[mcol]; ncl = N[mcol]
    xc_ = np.where(pcl[:, 0] > 0, 0.245, -0.245)
    angc = np.arctan2(pcl[:, 0] - xc_, pcl[:, 2] + 0.21)
    flute = 0.5 + 0.5 * np.cos(angc * 14.0)
    alb_c, fig_c, g2_c = wood_alb(pcl[:, 1] * 0.7, angc * 0.35, MAHOG_DARK, MAHOG_LIGHT, 1.2)
    alb_c *= (0.66 + 0.42 * flute)[:, None]
    albedo[mcol] = alb_c
    rough[mcol] = 0.20 + 0.10 * (1.0 - flute)
    metallic[mcol] = 0.0
    ao[mcol] = 0.72 + 0.28 * flute
    spec_extra[mcol] = 0.95

# ---- pedal naturals (oak) ----
mpd = mat_hit == M_PEDAL
if np.any(mpd):
    pp_ = P[mpd]
    gr = 0.5 + 0.5 * np.sin(pp_[:, 2] * 95.0 + pp_[:, 0] * 20.0 + pp_[:, 1] * 30.0)
    albedo[mpd] = np.array([0.125, 0.060, 0.020])[None, :] * (0.86 + 0.20 * gr)[:, None]
    rough[mpd] = 0.28 + 0.10 * (1.0 - gr)
    metallic[mpd] = 0.0
    spec_extra[mpd] = 0.62
    pdi = np.clip(np.rint(aux_hit[mpd]).astype(np.int64), 0, N_PED - 1)
    pcx = -0.62 + PED_PITCH * (pdi + 0.5)
    lxp = np.clip(np.abs(pp_[:, 0] - pcx) / 0.033, 0.0, 1.0)
    aop = 0.58 + 0.42 * (1.0 - lxp * lxp) ** 0.5
    aop *= 0.72 + 0.28 * sstep(0.50, 0.60, pp_[:, 2])
    ao[mpd] = aop

# ---- music desk mahogany frame (vertical grain) ----
mdk = mat_hit == M_DESK
if np.any(mdk):
    pd_ = P[mdk]; nd_ = N[mdk]
    rely_ = pd_[:, 1] - B_DESK[1]; relz_ = pd_[:, 2] - B_DESK[2]
    ly_ = rely_ * E2[1] + relz_ * E2[2]
    lx_ = pd_[:, 0] - B_DESK[0]
    alb_d, fig_d, g2_d = wood_alb(ly_, lx_, CASE_DARK * 0.9, CASE_LIGHT * 0.9)
    alb_d *= 1.04
    ao[mdk] = 0.80 + 0.20 * sstep(0.0, 0.03, np.minimum(0.25 - np.abs(lx_), hh - np.abs(ly_)))
    albedo[mdk] = alb_d
    rough[mdk] = 0.24 + 0.12 * (1.0 - fig_d)
    metallic[mdk] = 0.0
    spec_extra[mdk] = 0.72

# ==== SHADING BLOCKS 2 ====
# ---- organ pipes: polished silver centre / gilded brass wings, speaking mouths ----
mp = (mat_hit == M_PIPE_SILVER) | (mat_hit == M_PIPE_BRASS)
if np.any(mp):
    pidx = np.clip(np.rint(aux_hit[mp]).astype(np.int64), 0, N_PIPES - 1)
    kindp = PIPE_KIND[pidx]
    is_silver = kindp == 0
    cxp = PIPE_X[pidx]; rrp = PIPE_R[pidx]
    lxp = px[mp] - cxp
    lzp = pz[mp] - PZ_PIPE
    ang = np.arctan2(lxp, np.maximum(lzp, 1e-6))
    s_arc = ang * rrp
    ym0 = PIPE_YM0[pidx]; mh = PIPE_MH[pidx]; ym1 = ym0 + mh
    is_foot = py[mp] < ym0 - 0.0005
    streak = 0.5 + 0.5 * np.sin(ang * 13.0 + pidx * 2.1)
    streak2 = 0.5 + 0.5 * np.sin(ang * 41.0 + pidx * 0.9)
    shade = 0.90 + 0.12 * streak + 0.05 * streak2
    alb_sil = np.array([0.90, 0.915, 0.945])[None, :] * shade[:, None]
    alb_brs = np.array([0.98, 0.63, 0.19])[None, :] * shade[:, None]
    alb_p = np.where(is_silver[:, None], alb_sil, alb_brs)
    alb_p *= np.where(is_foot, 0.64, 1.0)[:, None]
    nzh = np.abs(N[mp][:, 2])
    front_face = (lzp > 0.0) & (nzh > 0.12)
    in_mouth = (~is_foot) & front_face & (np.abs(s_arc) < 0.76 * rrp) & (py[mp] > ym0) & (py[mp] < ym1)
    ao_p = 0.58 + 0.42 * np.clip((py[mp] - Y_IMPOST) / 0.26, 0.0, 1.0)
    cheek = (~is_foot) & front_face & (np.abs(s_arc) >= 0.76 * rrp) & (np.abs(s_arc) < 0.88 * rrp) & \
            (py[mp] > ym0 - 0.004) & (py[mp] < ym1 + 0.004)
    alb_p[cheek] *= 1.12
    alb_p[in_mouth] = np.array([0.012, 0.009, 0.006])
    ao_p[in_mouth] = 0.30
    low_bar = in_mouth & (py[mp] < ym0 + 0.28 * mh)
    alb_p[low_bar] = np.array([0.80, 0.58, 0.24])
    ao_p[low_bar] = 0.88
    slot = in_mouth & (py[mp] >= ym0 + 0.28 * mh) & (py[mp] < ym0 + 0.40 * mh)
    alb_p[slot] = np.array([0.004, 0.003, 0.002])
    ao_p[slot] = 0.12
    top_sh = in_mouth & (py[mp] > ym1 - 0.20 * mh) & ~low_bar & ~slot
    ao_p[top_sh] = 0.18
    albedo[mp] = alb_p
    cavity = in_mouth & ~low_bar
    metallic[mp] = np.where(cavity, 0.0, 1.0)
    rough[mp] = np.where(cavity, 0.88, np.where(is_foot, 0.30, np.where(is_silver, 0.075, 0.11) + 0.04 * streak))
    ao[mp] = ao_p
    spec_extra[mp] = np.where(cavity, 0.1, 1.14)
    if np.any(in_mouth):
        idxm = np.flatnonzero(mp)[in_mouth]
        s_n = s_arc[in_mouth] / rrp[in_mouth]
        nn = np.stack([-0.55 * s_n, np.zeros_like(s_n), np.ones_like(s_n)], axis=-1)
        N[idxm] = normalize(nn)

# ---- open sheet music on the desk (ink staves, notes, barlines) ----
mpg = mat_hit == M_PAGE
if np.any(mpg):
    pgp = P[mpg]
    side = np.rint(aux_hit[mpg]).astype(np.int64)
    relx = pgp[:, 0] - B_DESK[0]
    rely = pgp[:, 1] - B_DESK[1]; relz = pgp[:, 2] - B_DESK[2]
    ly = rely * E2[1] + relz * E2[2] - 0.5 * DESK_LEN
    u = np.abs(relx); v = ly
    line_mask = np.zeros(len(u), dtype=bool)
    note_mask = np.zeros(len(u), dtype=bool)
    stem_mask = np.zeros(len(u), dtype=bool)
    bar_mask = np.zeros(len(u), dtype=bool)
    in_px = (u > 0.022) & (u < 0.205)
    for k in range(4):
        v0 = -0.086 + k * 0.047
        for j in range(5):
            line_mask |= (np.abs(v - (v0 + j * 0.0060)) < 0.00075) & in_px
        for ub in (0.086, 0.150):
            bar_mask |= (np.abs(u - ub) < 0.0009) & (v > v0 - 0.001) & (v < v0 + 0.025)
        for ni in range(7):
            h = hash2(ni + k * 7.0 + side * 13.0, np.full(len(u), 2.0), 5.0)
            un = 0.030 + ni * 0.0245 + (h - 0.5) * 0.005
            h2 = hash2(ni + k * 5.0 + side * 3.0, np.full(len(u), 5.0), 8.0)
            vn = v0 + np.floor(h2 * 8.0) * 0.0030
            du = (u - un) / 0.0036; dv = (v - vn) / 0.0025
            note_mask |= (du * du + dv * dv < 1.0)
            stem_mask |= (np.abs(u - (un + 0.0032)) < 0.00055) & (v > vn - 0.0005) & (v < vn + 0.011)
    paper = np.array([0.80, 0.74, 0.59])
    alb_pg = paper[None, :] * (0.94 + 0.06 * np.sin(u * 180.0 + v * 40.0 + side * 2.0))[:, None]
    alb_pg *= (1.0 - 0.07 * sstep(0.030, 0.004, u))[:, None]
    alb_pg *= (1.0 - 0.06 * sstep(0.202, 0.214, u))[:, None]
    ink = np.array([0.19, 0.11, 0.055])
    alb_pg = np.where(line_mask[:, None], ink, alb_pg)
    alb_pg = np.where((note_mask | stem_mask | bar_mask)[:, None], ink * 0.8, alb_pg)
    albedo[mpg] = alb_pg
    rough[mpg] = 0.72
    metallic[mpg] = 0.0
    spec_extra[mpg] = 0.18
    ao[mpg] = (0.62 + 0.38 * sstep(0.0, 0.035, u)) * (0.85 + 0.15 * sstep(0.214, 0.196, u))

# ---- turned ivory drawknobs (engraved ring, burgundy inset on every fifth stop) ----
mkn = mat_hit == M_KNOB
if np.any(mkn):
    pk_ = P[mkn]; nk_ = N[mkn].copy()
    ai = np.clip(np.rint(aux_hit[mkn]).astype(np.int64), 0, len(KNOB_X) - 1)
    kx = KNOB_X[ai]; ky = KNOB_Y[ai]
    dx_ = pk_[:, 0] - kx; dy_ = pk_[:, 1] - ky
    rho = np.sqrt(dx_ * dx_ + dy_ * dy_) / 0.0215
    is_capface = nk_[:, 2] > 0.7
    bevel = np.clip((rho - 0.74) / 0.26, 0.0, 1.0)
    dome = 0.42 * rho * (0.55 + 0.45 * (1.0 - bevel))
    nx_ = np.where(is_capface, (dx_ / 0.0215) * (dome + 1.05 * bevel), nk_[:, 0])
    ny_ = np.where(is_capface, (dy_ / 0.0215) * (dome + 1.05 * bevel), nk_[:, 1])
    nz_ = np.where(is_capface, np.where(bevel > 0.02, 1.0 - 0.35 * bevel, nk_[:, 2]), nk_[:, 2])
    nk_[:, 0] = nx_; nk_[:, 1] = ny_; nk_[:, 2] = np.where(is_capface, nz_, nk_[:, 2])
    N[mkn] = normalize(nk_)
    rings = 0.5 + 0.5 * np.cos(rho * 26.0)
    alb_k = np.array([0.82, 0.73, 0.56])[None, :] * (0.93 + 0.07 * rings + 0.05 * (hash2(ai.astype(float), np.zeros(len(ai)), 6.0) - 0.5))[:, None]
    eng = is_capface & (((rho > 0.60) & (rho < 0.67)) | (rho < 0.10))
    alb_k[eng] *= 0.42
    inset = is_capface & (rho > 0.67) & (rho < 0.73) & ((ai % 5) == 2)
    alb_k[inset] = np.array([0.34, 0.022, 0.028])
    alb_k *= (1.0 - 0.14 * sstep(0.82, 1.05, rho))[:, None]
    albedo[mkn] = alb_k
    rough[mkn] = 0.20 + 0.06 * rings
    metallic[mkn] = 0.0
    ao[mkn] = np.where(is_capface, 0.86 + 0.14 * sstep(1.0, 0.55, rho), 0.70)
    spec_extra[mkn] = 0.85

# ---- ivory naturals ----
miv = mat_hit == M_IVORY
if np.any(miv):
    pi_ = P[miv]; ni_ = N[miv].copy()
    ik = np.rint(aux_hit[miv]).astype(np.int64)
    mman = np.clip(ik // 64, 0, 2)
    ki = np.clip(ik % 64, 0, N_NAT - 1)
    cx = NAT_X[ki]
    lx = (pi_[:, 0] - cx) / (NAT_W * 0.5)
    is_top = ni_[:, 1] > 0.7
    grain = 0.5 + 0.5 * np.sin(pi_[:, 2] * 70.0 + lx * 3.0 + ki * 1.3) * np.sin(lx * 9.0 + ki * 0.7)
    alb_i = np.array([0.82, 0.735, 0.565])[None, :] * (0.94 + 0.07 * grain + 0.05 * (hash2(ki.astype(float), mman + 2.0, 4.0) - 0.5))[:, None]
    zf_arr = Z_KEY_FRONT - M_STAGGER * mman
    zb_arr = zf_arr - KEY_LEN
    nose = np.clip((pi_[:, 2] - (zf_arr - 0.014)) / 0.014, 0.0, 1.0)
    edge = np.clip((np.abs(lx) - 0.84) / 0.16, 0.0, 1.0)
    ni_[:, 2] = np.where(is_top, ni_[:, 2] + nose * 0.60, ni_[:, 2])
    ni_[:, 0] = np.where(is_top, ni_[:, 0] + np.sign(lx) * edge * 0.60, ni_[:, 0])
    N[miv] = normalize(ni_)
    aoi = 0.64 + 0.36 * sstep(0.985, 0.80, np.abs(lx))
    aoi *= 0.70 + 0.30 * sstep(zb_arr, zb_arr + 0.080, pi_[:, 2])
    alb_i *= (1.0 - 0.05 * nose)[:, None] * (np.array([1.0, 0.985, 0.95])[None, :] ** nose[:, None])
    sh = np.zeros(len(pi_))
    for j in range(N_SH):
        sxj = SHARP_X[j]
        fx_ = np.clip((SH_W * 0.5 + 0.013 - np.abs(pi_[:, 0] - sxj)) / 0.013, 0.0, 1.0)
        fz_ = np.clip((zf_arr - SH_FRONT_OFF + 0.014 - pi_[:, 2]) / 0.014, 0.0, 1.0)
        sh = np.maximum(sh, fx_ * fz_)
    aoi = np.where(is_top, aoi * (1.0 - 0.62 * sh), aoi * 0.92)
    albedo[miv] = alb_i
    rough[miv] = 0.22 + 0.08 * grain
    metallic[miv] = 0.0
    ao[miv] = aoi
    spec_extra[miv] = 0.70

# ---- ebony sharps ----
meb = mat_hit == M_EBONY
if np.any(meb):
    pe_ = P[meb]; ne_ = N[meb].copy()
    isk = np.rint(aux_hit[meb]).astype(np.int64)
    em = np.clip(isk // 64, 0, 2)
    sj = np.clip(isk % 64, 0, N_SH - 1)
    eshf = Z_KEY_FRONT - M_STAGGER * em - SH_FRONT_OFF
    cx = SHARP_X[sj]
    lx = (pe_[:, 0] - cx) / (SH_W * 0.5)
    is_top = ne_[:, 1] > 0.7
    nose = np.clip((pe_[:, 2] - (eshf - 0.016)) / 0.016, 0.0, 1.0)
    edge = np.clip((np.abs(lx) - 0.78) / 0.22, 0.0, 1.0)
    ne_[:, 2] = np.where(is_top, ne_[:, 2] + nose * 0.70, ne_[:, 2])
    ne_[:, 0] = np.where(is_top, ne_[:, 0] + np.sign(lx) * edge * 0.70, ne_[:, 0])
    N[meb] = normalize(ne_)
    albedo[meb] = np.array([0.018, 0.015, 0.013])[None, :] * (0.9 + 0.3 * (hash2(sj.astype(float), np.zeros(len(pe_)), 3.0) - 0.5))[:, None]
    rough[meb] = 0.085
    metallic[meb] = 0.0
    ao[meb] = np.where(is_top, 0.95, 0.75)
    spec_extra[meb] = 0.95

# ==== LIGHTING + POST ====
N = normalize(N)
ndv = np.clip(np.sum(N * V, axis=-1), 0.0, 1.0)
Rw = normalize(2.0 * ndv[:, None] * N - V)
env = env_map(Rw)

F0 = np.where(metallic[:, None] > 0.5, albedo, np.full_like(albedo, 0.04))
F = F0 + (1.0 - F0) * ((1.0 - ndv) ** 5)[:, None]
spec_scale = np.where(metallic > 0.5, 1.0, 0.16) * spec_extra
spec_env = env * F * (1.0 - 0.32 * np.clip(rough, 0.0, 1.0))[:, None] * spec_scale[:, None]
diffuse = np.zeros_like(P)

LIGHTS = [
    (normalize([-0.52, 0.62, 0.58]), np.array([1.0, 0.84, 0.62]), 1.75),
    (normalize([0.60, 0.42, 0.40]), np.array([0.42, 0.64, 1.0]), 1.0),
    (normalize([0.18, 0.22, 0.95]), np.array([1.0, 0.78, 0.52]), 0.55),
    (normalize([-0.76, 0.20, 0.40]), np.array([1.0, 0.42, 0.36]), 0.55),
]
for Ldir, Lcol, Lint in LIGHTS:
    ndl = np.clip(N @ Ldir, 0.0, 1.0)
    Hvec = normalize(Ldir + V)
    ndh = np.clip(np.sum(N * Hvec, axis=-1), 0.0, 1.0)
    expo = 24.0 + 180.0 * (1.0 - np.clip(rough, 0.05, 0.95)) ** 2
    spec_direct = (ndh ** expo) * Lint
    tint = np.where(metallic[:, None] > 0.5, albedo, np.ones_like(albedo))
    spec_env += (spec_direct * ndl)[:, None] * tint * (0.04 + 0.96 * metallic)[:, None] * 0.75
    diffuse += (albedo * (1.0 - metallic)[:, None] * ndl[:, None] * Lint * 0.55) * (Lcol[None, :] / max(Lcol.max(), 1e-6))

amb_col = np.array([0.034, 0.030, 0.028])
diffuse += albedo * (1.0 - metallic)[:, None] * amb_col[None, :] * 0.5
# warm wood-bounce fill for metals inside the organ case
bounce = np.clip(0.5 - 0.5 * N[:, 1], 0.0, 1.0) * np.clip(1.0 - (py - Y_IMPOST) / 1.25, 0.0, 1.0)
spec_env += (bounce * metallic)[:, None] * np.array([0.20, 0.085, 0.032])[None, :] * 0.55

lit = spec_env * (0.55 + 0.45 * metallic)[:, None] + diffuse
lit *= ao[:, None]
lit = np.clip(lit * 1.12, 0.0, 12.0)
toned = 1.0 - np.exp(-lit)

img = bg.copy()
img[hys, hxs] = toned

# global tone map + gamma
img = np.clip(img, 0.0, 5.0)
img = 1.0 - np.exp(-img * 1.06)
img = np.power(np.clip(img, 0.0, 1.0), 1.0 / 2.2)

hi_img = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")
arr = np.asarray(hi_img).astype(np.float32) / 255.0
bright = np.clip(arr - 0.62, 0.0, 1.0)
bimg = Image.fromarray((bright * 255).astype(np.uint8))
b1 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=18 * SS / 2))).astype(np.float32) / 255.0
b2 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=5 * SS / 2))).astype(np.float32) / 255.0
bloom = (b1 * 0.62 + b2 * 0.38) * np.array([1.0, 0.86, 0.68], dtype=np.float32)[None, None, :]
arr = np.clip(arr + bloom, 0.0, 1.0)

# coloured bokeh drifting around the rose window and left shafts
bok = Image.new("RGB", (WR, HR), (0, 0, 0))
db = ImageDraw.Draw(bok)
BOK_COLS = [(255, 168, 70), (255, 86, 76), (86, 136, 255), (110, 226, 150), (255, 214, 122), (176, 110, 255)]
for k in range(22):
    if k < 14:
        bx_ = rng.uniform(110, 450) * SS
        by_ = rng.uniform(15, 400) * SS
    else:
        bx_ = rng.uniform(10, 260) * SS
        by_ = rng.uniform(20, 440) * SS
    br_ = rng.uniform(3.0, 8.5) * SS
    c = BOK_COLS[int(rng.integers(0, 6))]
    a = rng.uniform(0.07, 0.20)
    db.ellipse([bx_ - br_, by_ - br_, bx_ + br_, by_ + br_], fill=tuple(int(v * a) for v in c))
bok = bok.filter(ImageFilter.GaussianBlur(radius=5.5 * SS))
arr = np.clip(arr + np.asarray(bok).astype(np.float32) / 255.0, 0.0, 1.0)

# four-point glints on the brightest metal highlights (left side only)
lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
glint = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dgl = ImageDraw.Draw(glint)
cand = []
for gy0 in range(0, 600, 56):
    for gx0 in range(40, 550, 56):
        if gx0 + 56 > WR or gy0 + 56 > HR:
            continue
        sub = lum[gy0 * SS: (gy0 + 56) * SS, gx0 * SS: (gx0 + 56) * SS]
        k = int(np.argmax(sub))
        v = float(sub.ravel()[k])
        if v > 0.74:
            yy_, xx_ = divmod(k, sub.shape[1])
            cand.append((v, (gx0 * SS) + xx_, (gy0 * SS) + yy_))
cand.sort(reverse=True)
for v, cx_, cy_ in cand[:10]:
    length = (9.0 + 18.0 * (v - 0.74) / 0.26) * SS
    wdt = max(1, int(round(0.9 * SS)))
    a = int(150 + 80 * (v - 0.74) / 0.26)
    dgl.line([(cx_ - length, cy_), (cx_ + length, cy_)], fill=(255, 232, 180, a), width=wdt)
    dgl.line([(cx_, cy_ - length), (cx_, cy_ + length)], fill=(255, 232, 180, a), width=wdt)
    dgl.ellipse([cx_ - 2.4 * SS, cy_ - 2.4 * SS, cx_ + 2.4 * SS, cy_ + 2.4 * SS], fill=(255, 244, 214, 230))
glint_g = glint.filter(ImageFilter.GaussianBlur(radius=3.0 * SS))
glint_c = glint.filter(ImageFilter.GaussianBlur(radius=0.8 * SS))
g_base = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB").convert("RGBA")
glint_all = Image.alpha_composite(glint_g, glint_c)
hi_img = Image.alpha_composite(g_base, glint_all).convert("RGB")

# dust / sparkles on the left side
part = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dr = ImageDraw.Draw(part)
for _ in range(120):
    px_ = rng.uniform(10, 545) * SS
    py_ = rng.uniform(10, H - 10) * SS
    rad = rng.uniform(0.8, 3.0) * SS * 0.6
    warm = rng.random() < 0.8
    col = (255, int(185 + 45 * rng.random()), int(95 + 70 * rng.random()), int(35 + 100 * rng.random())) if warm else (170, 210, 255, int(30 + 60 * rng.random()))
    dr.ellipse([px_ - rad, py_ - rad, px_ + rad, py_ + rad], fill=col)
part = part.filter(ImageFilter.GaussianBlur(radius=1.1 * SS))
hi_img = Image.alpha_composite(hi_img.convert("RGBA"), part).convert("RGB")

# vignette + right scrim
arr = np.asarray(hi_img).astype(np.float32) / 255.0
yy, xx = np.mgrid[0:HR, 0:WR].astype(np.float32)
xx /= SS; yy /= SS
vx = (xx - 288.0) / (W * 0.72); vy = (yy - 330.0) / (H * 0.62)
vig = 1.0 - 0.32 * np.clip((vx * vx + vy * vy) * 0.8, 0.0, 1.0)
arr *= vig[..., None]
scrim = np.clip((xx - 512.0) / 118.0, 0.0, 1.0)
arr *= (1.0 - 0.44 * scrim)[..., None] * np.array([1.0, 0.98, 0.95])[None, None, :]
arr = np.clip(arr, 0, 1)
out = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

if PREVIEW:
    out.save("/tmp/pipeorgan_preview.png")
    print("preview wrote /tmp/pipeorgan_preview.png", out.size)
else:
    asset_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
    os.makedirs(asset_dir, exist_ok=True)
    png_path = os.path.join(asset_dir, "pipeorgan_hero.png")
    jpg_path = os.path.join(asset_dir, "pipeorgan_hero.jpg")
    rgba_path = os.path.join(asset_dir, "pipeorgan_hero.rgba")
    out.save(png_path)
    out.save(jpg_path, quality=94, subsampling=0, optimize=True)
    # raw 1040x660 RGBA (alpha 255) derived from the saved JPG, matching the other heroes
    small = Image.open(jpg_path).convert("RGB").resize((W, H), Image.LANCZOS)
    raw = np.dstack([np.asarray(small), np.full((H, W), 255, dtype=np.uint8)]).astype(np.uint8)
    raw.tofile(rgba_path)
    print("wrote", png_path, out.size, "and", rgba_path, raw.shape)
