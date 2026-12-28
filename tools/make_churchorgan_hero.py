#!/usr/bin/env python3
"""Ray-traced hero image for the Church Organ plugin UI (numpy + Pillow).

Renders an ornate church pipe organ console + pipe facade at a slight 3/4
angle: dark walnut/oak case, gilded brass and polished tin pipes in a
five-section facade (towers + flats, speaking mouths with lips), carved
pilasters and molded impost, stop jambs with turned ivory drawknobs and brass
collars, three manuals with ivory naturals and ebony sharps, a tilted oak
music desk with open sheet music, a glimpse of the pedalboard, and a warm
church interior with a stained-glass lancet window, light shafts, bloom and
dust.
Outputs (same convention as the other heroes):
  assets/churchorgan_hero.png   2080x1320 RGB (2x)
  assets/churchorgan_hero.jpg   2080x1320 RGB, quality 94, 4:4:4
  assets/churchorgan_hero.rgba  1040x660 raw RGBA (LANCZOS downscale of the
                                JPG, alpha = 255) for the Linux pkg/ui hero
Env HERO_PREVIEW=1 renders a 1x preview to /tmp/churchorgan_preview.png only.
"""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

W, H = 1040, 660
PREVIEW = bool(os.environ.get("HERO_PREVIEW"))
SS = 1 if PREVIEW else 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 305.0, 330.0, 1250.0
rng = np.random.default_rng(20261231)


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


# ---- camera (slight 3/4 view from the right, above the console) ----
CAM = np.array([1.16, 1.98, 3.82], dtype=np.float64)
TGT = np.array([-0.07, 1.30, -0.28], dtype=np.float64)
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


def add_full(t, nx, ny, nz, mat, extra=None):
    valid = (t > 1e-3) & (t < best_t)
    if extra is not None:
        valid &= extra
    if not np.any(valid):
        return
    best_t[valid] = t[valid]
    best_mat[valid] = mat
    best_nx[valid] = nx if np.isscalar(nx) else nx[valid]
    best_ny[valid] = ny if np.isscalar(ny) else ny[valid]
    best_nz[valid] = nz if np.isscalar(nz) else nz[valid]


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
    """Vertical truncated cone (for pipe feet and finial spires)."""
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
(M_WOOD, M_TRIM, M_KEYBED, M_SLIP, M_IVORY, M_EBONY, M_PAGE, M_KNOB, M_COLLAR, M_STEM,
 M_PIPE_TIN, M_PIPE_BRASS, M_GILT, M_BACK, M_PEDAL, M_PEDAL_SH, M_DESK) = range(1, 18)

# ==== GEOMETRY ====

# Console layout constants
CX_HALF = 0.72
KEY_X0, KEY_X1 = -0.45, 0.45
N_NAT = 28
KEY_PITCH = (KEY_X1 - KEY_X0) / N_NAT
NAT_W = KEY_PITCH - 0.0042
SH_W = 0.017
NAT_X = np.array([KEY_X0 + KEY_PITCH * (i + 0.5) for i in range(N_NAT)])
SHARP_AFTER = [i for i in range(N_NAT - 1) if (i % 7) in (0, 1, 3, 4, 5)]
SHARP_X = np.array([KEY_X0 + KEY_PITCH * (i + 1) for i in SHARP_AFTER])
N_SH = len(SHARP_X)
YK = np.array([0.900, 1.008, 1.116])          # natural-key top heights (3 manuals)
Z_KEY_BACK, Z_KEY_FRONT = 0.144, 0.372
Z_SLIP_FRONT = 0.428
M_STAGGER = 0.032          # each manual above is terraced back from the one below
SLIP_H = 0.036             # short key slips so lower manuals' sharps stay visible
SH_FRONT_OFF = 0.062       # sharp front edge set back from the natural front
Z_FALL = 0.140
Y_KEYBED_TOP = 0.840
Y_CONSOLE_TOP = 1.235
Y_IMPOST = 1.42
Y_MOUTH = 1.56
PZ_PIPE = -0.22

# ---- console body, keybed, jambs ----
add_aabb((-CX_HALF, 0.62, -0.36), (CX_HALF, Y_KEYBED_TOP, 0.42), M_KEYBED)
add_aabb((-CX_HALF, Y_KEYBED_TOP, -0.36), (CX_HALF, Y_CONSOLE_TOP, Z_FALL), M_WOOD)
# keybed front molding + gilt rail under the lowest key slip
add_aabb((-CX_HALF - 0.012, 0.826, 0.42), (CX_HALF + 0.012, 0.842, 0.434), M_TRIM)
add_aabb((-0.70, 0.818, 0.434), (0.70, 0.827, 0.438), M_GILT)
# jamb top caps + gilt inlay lines
for sgn in (-1, 1):
    xa, xb = sorted((sgn * 0.445, sgn * 0.735))
    add_aabb((xa, Y_CONSOLE_TOP, -0.36), (xb, 1.258, 0.156), M_TRIM)
    add_aabb((xa + 0.008, 1.241, 0.156), (xb - 0.008, 1.248, 0.160), M_GILT)
    # brass frame around the drawknob field on the jamb face
    fx0, fx1 = sorted((sgn * 0.478, sgn * 0.692))
    fy0, fy1 = 0.862, 1.226
    add_aabb((fx0, fy0, Z_FALL), (fx1, fy0 + 0.006, Z_FALL + 0.004), M_GILT)
    add_aabb((fx0, fy1 - 0.006, Z_FALL), (fx1, fy1, Z_FALL + 0.004), M_GILT)
    add_aabb((fx0, fy0, Z_FALL), (fx0 + 0.006, fy1, Z_FALL + 0.004), M_GILT)
    add_aabb((fx1 - 0.006, fy0, Z_FALL), (fx1, fy1, Z_FALL + 0.004), M_GILT)

# ---- three manuals: dark key beds, slips, ivory naturals, ebony sharps ----
for m in range(3):
    yk = YK[m]
    zf = Z_KEY_FRONT - M_STAGGER * m               # terraced: lower manuals project forward
    zb = max(Z_FALL + 0.004, zf - 0.228)
    shf = zf - SH_FRONT_OFF
    shb = max(Z_FALL + 0.006, shf - 0.148)
    add_aabb((KEY_X0, yk - SLIP_H, Z_FALL), (KEY_X1, yk - 0.022, zf), M_BACK)
    add_aabb((KEY_X0, yk - SLIP_H, zf), (KEY_X1, yk - 0.004, zf + 0.056), M_SLIP)
    for i in range(N_NAT):
        cx = NAT_X[i]
        add_aabb((cx - NAT_W * 0.5, yk - 0.022, zb), (cx + NAT_W * 0.5, yk, zf), M_IVORY, aux=m * 64 + i)
    for j in range(N_SH):
        cx = SHARP_X[j]
        add_aabb((cx - SH_W * 0.5, yk - 0.004, shb), (cx + SH_W * 0.5, yk + 0.017, shf), M_EBONY, aux=m * 64 + j)
# engraved brass manual name plates on the fallboard
for ypl in (0.926, 1.034, 1.142):
    add_aabb((-0.095, ypl, Z_FALL), (0.095, ypl + 0.012, Z_FALL + 0.007), M_GILT)
    add_aabb((-0.085, ypl + 0.003, Z_FALL + 0.007), (0.085, ypl + 0.006, Z_FALL + 0.0075), M_STEM)

# ---- stop jambs: turned ivory drawknobs on brass collars over ebony stems ----
KNOB_X, KNOB_Y, KNOB_PULL = [], [], []
kidx = 0
for sgn in (-1, 1):
    for col in (0.535, 0.635):
        for row in (0.896, 0.970, 1.044, 1.118, 1.192):
            kx, ky = sgn * col, row
            pull = 0.034 if ((kidx * 29 + 5) % 7) in (0, 1) else 0.0
            z_cap = Z_FALL + 0.007 + 0.040 + pull
            add_cyl(2, Z_FALL - 0.002, Z_FALL + 0.007, kx, ky, 0.0265, M_COLLAR, cap_hi=True, aux=kidx)
            add_cyl(2, Z_FALL + 0.006, z_cap, kx, ky, 0.0085, M_STEM, cap_hi=False, aux=kidx)
            add_cyl(2, z_cap, z_cap + 0.011, kx, ky, 0.0225, M_KNOB, cap_lo=True, cap_hi=True, aux=kidx)
            KNOB_X.append(kx); KNOB_Y.append(ky); KNOB_PULL.append(pull)
            kidx += 1
KNOB_X = np.array(KNOB_X); KNOB_Y = np.array(KNOB_Y); KNOB_PULL = np.array(KNOB_PULL)

# ---- music desk (tilted oak board with open sheet music) ----
B_DESK = np.array([0.0, 1.236, 0.070])
_dd = np.array([0.0, 0.239, -0.105])
DESK_LEN = float(np.linalg.norm(_dd))
E1 = np.array([1.0, 0.0, 0.0])
E2 = _dd / DESK_LEN
E3 = np.cross(E1, E2)
DESK_C = B_DESK + E2 * (0.5 * DESK_LEN)
hh = 0.5 * DESK_LEN
add_local_box(DESK_C, E1, E2, E3, [-0.24, 0.24], [-hh, hh], [-0.010, 0.010], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [-0.240, -0.212], [-hh, hh], [0.010, 0.026], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [0.212, 0.240], [-hh, hh], [0.010, 0.026], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [-0.240, 0.240], [hh - 0.027, hh], [0.010, 0.028], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [-0.252, 0.252], [-hh, -hh + 0.032], [0.010, 0.040], M_DESK)
add_local_box(DESK_C, E1, E2, E3, [-0.075, 0.075], [hh, hh + 0.026], [-0.006, 0.018], M_TRIM)
add_local_box(DESK_C, E1, E2, E3, [-0.206, -0.003], [-0.090, 0.100], [0.010, 0.0128], M_PAGE, aux=0.0)
add_local_box(DESK_C, E1, E2, E3, [0.003, 0.206], [-0.090, 0.100], [0.010, 0.0128], M_PAGE, aux=1.0)
add_ellipsoid(DESK_C + E2 * (hh + 0.013) + E3 * 0.020, (0.019, 0.015, 0.010), M_GILT)
for sgn in (-1, 1):
    add_ellipsoid(DESK_C + E1 * (sgn * 0.226) + E2 * (hh + 0.010) + E3 * 0.004, (0.011, 0.011, 0.011), M_GILT)

# ---- impost, frieze, cornice ----
add_aabb((-0.74, Y_CONSOLE_TOP, -0.34), (0.74, 1.32, -0.10), M_TRIM)      # frieze
add_aabb((-0.74, 1.32, -0.36), (0.74, 1.405, -0.08), M_TRIM)              # impost beam
add_aabb((-0.765, 1.402, -0.08), (0.765, 1.428, -0.045), M_TRIM)          # cornice lip
add_aabb((-0.745, 1.409, -0.045), (0.745, 1.417, -0.041), M_GILT)         # gilt inlay

# ---- organ case back panel behind the pipes ----
add_aabb((-0.74, Y_IMPOST, -0.43), (0.74, 2.70, -0.405), M_BACK)

# ---- carved pilasters between facade sections + gilt finials ----
PILASTERS = [(-0.685, 0.056, 2.20), (-0.445, 0.044, 2.14), (-0.185, 0.044, 2.10),
             (0.185, 0.044, 2.10), (0.445, 0.044, 2.14), (0.685, 0.056, 2.20)]
for xc, w, top in PILASTERS:
    add_aabb((xc - w * 0.5 - 0.010, Y_IMPOST, -0.30), (xc + w * 0.5 + 0.010, Y_IMPOST + 0.055, -0.122), M_TRIM)
    add_aabb((xc - w * 0.5, Y_IMPOST + 0.055, -0.30), (xc + w * 0.5, top - 0.062, -0.135), M_TRIM)
    add_aabb((xc - w * 0.5 - 0.004, top - 0.070, -0.30), (xc + w * 0.5 + 0.004, top - 0.056, -0.126), M_GILT)
    add_aabb((xc - w * 0.5 - 0.012, top - 0.056, -0.30), (xc + w * 0.5 + 0.012, top, -0.118), M_TRIM)
    add_ellipsoid((xc, top + 0.013, -0.215), (0.017, 0.017, 0.017), M_GILT)
    add_frustum(xc, -0.215, top + 0.024, top + 0.090, 0.013, 0.002, M_GILT)
PIL_XC = np.array([p[0] for p in PILASTERS]); PIL_W = np.array([p[1] for p in PILASTERS])

# ---- pipes (5 center tower + 4+4 inner flats + 3+3 outer towers) ----
PIPE_SPECS = []
for off, r, h in zip((-0.127, -0.0635, 0.0, 0.0635, 0.127), (0.030, 0.0315, 0.0325, 0.0315, 0.030), (0.74, 0.82, 0.90, 0.82, 0.74)):
    PIPE_SPECS.append((off, r, Y_IMPOST + h, 1))
for sgn in (-1, 1):
    for dxp, r, h in zip((0.240, 0.292, 0.344, 0.396), (0.0235, 0.024, 0.0245, 0.025), (0.575, 0.545, 0.515, 0.485)):
        PIPE_SPECS.append((sgn * dxp, r, Y_IMPOST + h, 0))
for sgn in (-1, 1):
    for dxp, r, h in zip((0.507, 0.561, 0.615), (0.025, 0.0265, 0.025), (0.62, 0.70, 0.62)):
        PIPE_SPECS.append((sgn * dxp, r, Y_IMPOST + h, 1))
N_PIPES = len(PIPE_SPECS)
PIPE_X = np.array([p[0] for p in PIPE_SPECS])
PIPE_R = np.array([p[1] for p in PIPE_SPECS])
PIPE_TOP = np.array([p[2] for p in PIPE_SPECS])
PIPE_KIND = np.array([p[3] for p in PIPE_SPECS])
PIPE_YM0 = np.full(N_PIPES, Y_MOUTH)
PIPE_MH = 1.18 * PIPE_R
for i in range(N_PIPES):
    cx, r, top, kind = PIPE_SPECS[i]
    bmat = M_PIPE_BRASS if kind == 1 else M_PIPE_TIN
    ym0 = Y_MOUTH
    ym1 = ym0 + PIPE_MH[i]
    add_cyl(1, ym0, top, cx, PZ_PIPE, r, bmat, cap_hi=True, aux=i)                    # pipe body
    add_frustum(cx, PZ_PIPE, Y_IMPOST, ym0, r * 0.30, r, bmat, aux=i)                 # conical foot
    add_cyl(1, ym0 - 0.016, ym0 + 0.003, cx, PZ_PIPE, r * 1.05, M_GILT, cap_hi=True, aux=i)   # lower lip
    add_cyl(1, ym1 - 0.003, ym1 + 0.022, cx, PZ_PIPE, r * 1.08, M_GILT, cap_hi=True, aux=i)    # upper lip

# ---- pedalboard glimpsed at the bottom front ----
PED_B = np.array([0.0, 0.575, 0.50])
_pd = np.array([0.0, -0.105, 0.34])
PED_LEN = float(np.linalg.norm(_pd))
PE2 = _pd / PED_LEN
PE3 = np.array([0.0, PE2[2], -PE2[1]])
PE1 = np.array([1.0, 0.0, 0.0])
PED_MID = PED_B + PE2 * (0.5 * PED_LEN) - PE3 * 0.015
N_PED = 16
PED_PITCH = 1.20 / N_PED
for i in range(N_PED):
    cx = -0.60 + PED_PITCH * (i + 0.5)
    add_local_box(PED_MID + PE1 * cx, PE1, PE2, PE3, [-0.032, 0.032], [-0.5 * PED_LEN, 0.5 * PED_LEN], [-0.015, 0.015], M_PEDAL, aux=i)
for i in range(N_PED - 1):
    if (i % 7) in (0, 1, 3, 4, 5):
        cx = -0.60 + PED_PITCH * (i + 1)
        add_local_box(PED_MID + PE1 * cx + PE3 * 0.020, PE1, PE2, PE3, [-0.018, 0.018], [-0.06, 0.14], [-0.020, 0.020], M_PEDAL_SH, aux=i)

# ==== BACKGROUND + SHADING ====
# ---- background (warm church interior + stained-glass lancet, linear HDR-ish) ----
bg = np.zeros((HR, WR, 3))
gx = Xg; gy = Yg
leftw = np.clip(1.0 - gx / 640.0, 0.0, 1.0)
bg[..., 0] = 0.003 + 0.005 * leftw
bg[..., 1] = 0.005 + 0.007 * leftw
bg[..., 2] = 0.012 + 0.017 * leftw
right = np.clip((gx - 45.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.78 * right[..., None])
gd = np.sqrt(((gx - 285.0) * 0.85) ** 2 + ((gy - 315.0) * 0.68) ** 2)
glow1 = np.exp(-(gd / 220.0) ** 2) * 0.24
glow2 = np.exp(-(gd / 105.0) ** 2) * 0.30
bg[..., 0] += glow1 * 1.0 + glow2 * 1.0
bg[..., 1] += glow1 * 0.34 + glow2 * 0.45
bg[..., 2] += glow1 * 0.08 + glow2 * 0.14
sx1 = gx - (70.0 + 0.42 * (gy - 10.0))
sx2 = gx - (150.0 + 0.50 * (gy - 10.0))
sx3 = gx - (245.0 + 0.40 * (gy - 10.0))
shaft = (np.exp(-(sx1 / 42.0) ** 2) * 0.055 + np.exp(-(sx2 / 58.0) ** 2) * 0.040 + np.exp(-(sx3 / 36.0) ** 2) * 0.026) * np.exp(-((gy - 210.0) / 250.0) ** 2)
bg[..., 0] += shaft * 1.0; bg[..., 1] += shaft * 0.62; bg[..., 2] += shaft * 0.30
rose = np.exp(-(sx2 / 34.0) ** 2) * 0.016 * np.exp(-((gy - 150.0) / 170.0) ** 2)
bg[..., 0] += rose * 1.0; bg[..., 1] += rose * 0.20; bg[..., 2] += rose * 0.25
cool = np.exp(-(((gx - 200) / 300.0) ** 2 + ((gy - 55) / 180.0) ** 2)) * 0.20
bg[..., 2] += cool; bg[..., 1] += cool * 0.58; bg[..., 0] += cool * 0.24
for sxv, sw, amp in ((58.0, 30.0, 0.070), (118.0, 46.0, 0.052), (196.0, 34.0, 0.034), (292.0, 52.0, 0.030)):
    sb = np.exp(-((gx - (sxv + 0.52 * (gy - 10.0))) / sw) ** 2) * np.exp(-((gy - 230.0) / 250.0) ** 2) * amp
    sb *= np.clip((560.0 - gx) / 120.0, 0.0, 1.0)
    bg[..., 0] += sb * 1.0; bg[..., 1] += sb * 0.64; bg[..., 2] += sb * 0.32
floor = np.exp(-((gy - 600.0) / 52.0) ** 2) * np.exp(-((gx - 290.0) / 250.0) ** 2)
bg[..., 0] += floor * 0.14; bg[..., 1] += floor * 0.06; bg[..., 2] += floor * 0.022
hor = np.exp(-((gy - 636.0) / 7.0) ** 2) * np.exp(-((gx - 290.0) / 290.0) ** 2)
bg[..., 0] += hor * 0.03; bg[..., 1] += hor * 0.035; bg[..., 2] += hor * 0.045
pool = np.exp(-(((gx - 85.0) / 150.0) ** 2 + ((gy - 606.0) / 44.0) ** 2)) * 0.18
bg[..., 0] += pool * 1.0; bg[..., 1] += pool * 0.50; bg[..., 2] += pool * 0.20
bg *= (1.0 - 0.24 * np.clip((gx - 420.0) / 160.0, 0.0, 1.0))[..., None]

# stained-glass lancet window peeking at the left edge behind the organ case
wx0, wy0, wy1, whw, warch = 31.0, 16.0, 336.0, 25.0, 74.0
t_arch = np.clip((gy - wy0) / warch, 0.0, 1.0)
half_w = np.where(gy < wy0 + warch, whw * (t_arch ** 0.62), whw)
lxw = gx - wx0
in_win = (np.abs(lxw) < half_w) & (gy > wy0) & (gy < wy1)
frame = (np.abs(lxw) < half_w + 4.0) & (gy > wy0 - 4.0) & (gy < wy1 + 4.0) & ~in_win
bg[frame] = bg[frame] * 0.35 + np.array([0.040, 0.032, 0.025])[None, :]
gl = np.zeros((HR, WR, 3))
if np.any(in_win):
    d1 = (gx + gy) * 0.5 / 11.5
    d2 = (gx - gy) * 0.5 / 11.5
    ci = np.floor(d1).astype(np.int64); cj = np.floor(d2).astype(np.int64)
    f1 = d1 - ci; f2 = d2 - cj
    lead = np.minimum(np.minimum(f1, 1.0 - f1), np.minimum(f2, 1.0 - f2)) * 2.0 * 11.5
    mull = (np.abs(lxw) < 2.2)
    trans = np.zeros_like(in_win)
    for ty in (86.0, 128.0, 170.0, 212.0, 254.0, 296.0):
        trans |= (np.abs(gy - ty) < 2.0)
    leadm = (lead < 1.7) | mull | trans
    core = in_win & ((half_w - np.abs(lxw)) > 2.2) & (gy < wy1 - 2.0) & (gy > wy0 + 2.0)
    leadm |= in_win & ~core
    hv = hash2((ci % 97).astype(np.float64), (cj % 89).astype(np.float64), 7.0)
    PAL = np.array([[1.05, 0.46, 0.07], [0.07, 0.24, 1.00], [1.00, 0.07, 0.09],
                    [0.06, 0.55, 0.22], [1.25, 0.86, 0.24], [0.36, 0.10, 0.72],
                    [1.15, 0.17, 0.06], [0.10, 0.42, 0.80]], dtype=np.float32)
    yb = np.clip((gy - wy0) / (wy1 - wy0), 0.0, 1.0)
    pick = (hv * 8.0 + np.where(yb < 0.30, 1.0 + 4.0 * (hash2(ci.astype(float), cj.astype(float), 9.0) > 0.45), 0.0)).astype(np.int64) % 8
    col = PAL[pick]
    tex = 0.72 + 0.42 * (0.5 + 0.5 * np.sin(gx * 1.9 + gy * 1.3 + hv * 6.0)) * (0.6 + 0.4 * np.sin(gx * 0.7 - gy * 2.1))
    col = col * tex[..., None] * (0.78 + 0.34 * hash2(ci.astype(float), cj.astype(float), 13.0))[..., None]
    col = np.where(leadm[..., None], np.array([0.015, 0.012, 0.010])[None, None, :], col)
    gl[in_win] = col[in_win]
    bg += gl * 0.95
    wg = np.exp(-(((gx - wx0) / 125.0) ** 2 + ((gy - 160.0) / 175.0) ** 2)) * 0.27
    bg[..., 0] += wg * 1.0; bg[..., 1] += wg * 0.55; bg[..., 2] += wg * 0.24
    wg2 = np.exp(-(((gx - wx0 + 8.0) / 70.0) ** 2 + ((gy - 265.0) / 100.0) ** 2)) * 0.10
    bg[..., 0] += wg2 * 1.0; bg[..., 1] += wg2 * 0.28; bg[..., 2] += wg2 * 0.34
    gl8 = np.clip(gl * 0.35, 0.0, 1.0)
    gl_img = Image.fromarray((gl8 * 255 + 0.5).astype(np.uint8), "RGB")
    gb1 = np.asarray(gl_img.filter(ImageFilter.GaussianBlur(radius=14 * SS / 2))).astype(np.float32) / 255.0
    gb2 = np.asarray(gl_img.filter(ImageFilter.GaussianBlur(radius=4 * SS / 2))).astype(np.float32) / 255.0
    bg += (gb1 * 0.65 + gb2 * 0.35) / 0.35 * 0.55
bg += (rng.random((HR, WR, 1)) - 0.5) * 0.010


# ---- environment ----
def env_map(rd):
    y = rd[..., 1]
    e = np.zeros_like(rd)
    up = np.clip(y * 0.5 + 0.5, 0.0, 1.0)
    low = np.array([0.014, 0.006, 0.003])
    mid = np.array([0.012, 0.012, 0.016])
    high = np.array([0.003, 0.006, 0.016])
    for c in range(3):
        e[..., c] = np.where(up < 0.52, low[c] + (mid[c] - low[c]) * (up / 0.52),
                             mid[c] + (high[c] - mid[c]) * ((up - 0.52) / 0.48))
    e += (np.exp(-((y - 0.03) / 0.10) ** 2))[..., None] * np.array([0.24, 0.072, 0.018])
    L1 = normalize([-0.50, 0.62, 0.60]); d1 = np.clip(rd @ L1, 0.0, 1.0)
    e += (d1 ** 140 * 18.0 + d1 ** 26 * 1.4 + d1 ** 5 * 0.06)[..., None] * np.array([1.0, 0.83, 0.60])
    L2 = normalize([0.60, -0.18, 0.78]); d2 = np.clip(rd @ L2, 0.0, 1.0)
    e += (d2 ** 45 * 4.0 + d2 ** 10 * 0.15)[..., None] * np.array([1.0, 0.46, 0.14])
    L3 = normalize([0.58, 0.46, 0.37]); d3 = np.clip(rd @ L3, 0.0, 1.0)
    e += (d3 ** 120 * 11.0 + d3 ** 24 * 0.42)[..., None] * np.array([0.30, 0.56, 1.0])
    L0 = normalize([-0.62, 0.06, 0.78]); d0 = np.clip(rd @ L0, 0.0, 1.0)
    e += (d0 ** 95 * 15.0 + d0 ** 18 * 1.1)[..., None] * np.array([1.0, 0.78, 0.46])
    Lc = normalize([0.58, 0.03, 0.81]); dc = np.clip(rd @ Lc, 0.0, 1.0)
    e += (dc ** 85 * 8.0 + dc ** 16 * 0.45)[..., None] * np.array([0.42, 0.66, 1.0])
    front = np.exp(-((rd[..., 0] - 0.03) / 0.50) ** 2 - ((rd[..., 1] - 0.17) / 0.38) ** 2) * np.clip(rd[..., 2], 0.0, 1.0)
    e += front[..., None] * np.array([2.3, 1.55, 0.72]) * 0.20
    strip = np.exp(-((rd[..., 1] - 0.72) / 0.040) ** 2) * np.exp(-(rd[..., 0] / 0.13) ** 2)
    strip = np.where(rd[..., 2] > 0.2, strip, 0.0)
    e += strip[..., None] * np.array([1.0, 0.88, 0.70]) * 3.0
    win = np.exp(-((rd[..., 0] + 0.30) / 0.24) ** 2 - ((rd[..., 1] - 0.46) / 0.20) ** 2) * np.clip(rd[..., 2] + 0.15, 0.0, 1.0)
    e += win[..., None] * np.array([1.25, 0.92, 0.55]) * 0.35
    back_panel = np.exp(-((rd[..., 0] + 0.25) / 0.52) ** 2 - ((rd[..., 1] - 0.60) / 0.36) ** 2)
    back_panel *= np.clip(-rd[..., 2] * 1.3 + 0.25, 0.0, 1.0)
    e += back_panel[..., None] * np.array([1.20, 1.14, 1.02]) * 0.45
    band = np.exp(-((rd[..., 1] - 0.47) / 0.085) ** 2 - ((rd[..., 0] + 0.18) / 0.55) ** 2)
    band *= np.clip(-rd[..., 2] * 1.5 + 0.1, 0.0, 1.0)
    e += band[..., None] * np.array([1.0, 0.93, 0.80]) * 1.6
    cool_back = np.exp(-((rd[..., 0] - 0.48) / 0.34) ** 2 - ((rd[..., 1] - 0.52) / 0.34) ** 2)
    cool_back *= np.clip(-rd[..., 2] * 1.4 + 0.1, 0.0, 1.0)
    e += cool_back[..., None] * np.array([0.46, 0.70, 1.0]) * 0.55
    strip2 = np.exp(-((rd[..., 1] - 0.70) / 0.055) ** 2 - ((rd[..., 0] + 0.24) / 0.11) ** 2)
    strip2 = np.where(rd[..., 2] < 0.05, strip2, 0.0)
    e += strip2[..., None] * np.array([1.0, 0.90, 0.72]) * 2.6
    e *= (1.0 - 0.88 * np.clip((-rd[..., 1] - 0.02) / 0.22, 0.0, 1.0))[..., None]
    down = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.7
    e += down[..., None] * np.array([0.30, 0.135, 0.052]) * 0.55
    # stained-glass rose/gold reflection from the left window for metal pipes
    sg = np.exp(-((rd[..., 0] + 0.62) / 0.20) ** 2 - ((rd[..., 1] - 0.30) / 0.38) ** 2) * np.clip(rd[..., 2] + 0.1, 0.0, 1.0)
    e += sg[..., None] * np.array([1.05, 0.36, 0.30]) * 1.2
    # vertical soft-box / window stripes seen in reflections on the organ pipes
    az = np.arctan2(rd[..., 0], rd[..., 2])
    azm = np.clip((rd[..., 1] + 0.35) / 0.95, 0.0, 1.0)
    stL = np.exp(-((az + 0.62) / 0.092) ** 2) * azm
    e += stL[..., None] * np.array([1.05, 0.88, 0.62]) * 12.5
    stC = np.exp(-((az + 0.03) / 0.032) ** 2) * azm
    e += stC[..., None] * np.array([1.0, 0.92, 0.78]) * 9.5
    stR = np.exp(-((az - 0.50) / 0.14) ** 2) * azm
    e += stR[..., None] * np.array([1.0, 0.58, 0.24]) * 5.8
    stB = np.exp(-((az - 0.95) / 0.18) ** 2) * azm
    e += stB[..., None] * np.array([0.35, 0.55, 1.0]) * 2.8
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


WALNUT_DARK = np.array([0.017, 0.0060, 0.0022])
WALNUT_LIGHT = np.array([0.150, 0.050, 0.0170])
OAK_DARK = np.array([0.023, 0.0095, 0.0030])
OAK_LIGHT = np.array([0.180, 0.078, 0.0250])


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


set_mat(mat_hit == M_COLLAR, (0.86, 0.62, 0.25), 1.0, 0.20, 1.0)
set_mat(mat_hit == M_STEM, (0.020, 0.016, 0.013), 0.0, 0.16, 0.85)
set_mat(mat_hit == M_GILT, (0.89, 0.65, 0.26), 1.0, 0.17, 1.05)
set_mat(mat_hit == M_PEDAL_SH, (0.020, 0.016, 0.013), 0.0, 0.14, 0.85)

# ==== SHADING BLOCKS ====
# ---- console case / jambs / fallboard (dark walnut) ----
mw = mat_hit == M_WOOD
if np.any(mw):
    pw_ = P[mw]; nw_ = N[mw]
    is_top = nw_[:, 1] > 0.7
    is_front = nw_[:, 2] > 0.5
    is_right = nw_[:, 0] > 0.5
    u = np.where(is_top, pw_[:, 0], np.where(is_front, pw_[:, 0], pw_[:, 2]))
    v = np.where(is_top, pw_[:, 2], pw_[:, 1])
    alb_w, fig, g2 = wood_alb(u, v, WALNUT_DARK, WALNUT_LIGHT)
    tone = np.ones(len(pw_))
    jamb_f = is_front & (np.abs(pw_[:, 0]) > 0.455) & (pw_[:, 2] > 0.12) & (pw_[:, 1] < 1.235)
    fall_f = is_front & (np.abs(pw_[:, 0]) <= 0.455) & (pw_[:, 2] > 0.12)
    side_r = is_right & (pw_[:, 0] > CX_HALF - 0.01) & (pw_[:, 1] < Y_CONSOLE_TOP)
    tone = np.where(jamb_f, 1.10, tone)
    tone = np.where(fall_f, 0.88, tone)
    tone = np.where(side_r, 0.90, tone)
    tone = np.where(is_top, 0.95, tone)
    alb_w *= tone[:, None]
    aow = np.ones(len(pw_))
    # jamb: soft AO around the drawknobs + recessed-field shading
    if np.any(jamb_f):
        jx = pw_[jamb_f, 0]; jy = pw_[jamb_f, 1]
        near = np.zeros(len(jx))
        for i in range(len(KNOB_X)):
            d = np.hypot(jx - KNOB_X[i], jy - KNOB_Y[i])
            near = np.maximum(near, sstep(0.052, 0.027, d))
        aow_j = 1.0 - 0.34 * near
        # shadow cast under the cap molding at the top of the jamb
        aow_j *= 0.60 + 0.40 * sstep(1.235, 1.175, jy)
        infld = (np.abs(jx) > 0.484) & (np.abs(jx) < 0.686) & (jy > 0.868) & (jy < 1.220)
        aow_j *= np.where(infld, 0.86, 0.70)
        aow[np.flatnonzero(jamb_f)] = aow_j
    if np.any(fall_f):
        fy = pw_[fall_f, 1]
        aow_f = 0.72 + 0.28 * sstep(0.86, 1.20, fy)
        aow[np.flatnonzero(fall_f)] = aow_f
    if np.any(side_r):
        sz = pw_[side_r, 2]; sy_ = pw_[side_r, 1]
        aow_s = (0.52 + 0.48 * sstep(-0.36, 0.14, sz)) * (0.80 + 0.20 * sstep(0.84, 1.05, sy_))
        # carved panel on the right side of the console
        inp = (np.abs(sz + 0.11) < 0.135) & (np.abs(sy_ - 1.045) < 0.115)
        aow_s = np.where(inp, aow_s * 1.12, aow_s * 0.86)
        edge = np.maximum(0.135 - np.abs(sz + 0.11), 0.115 - np.abs(sy_ - 1.045))
        aow_s *= np.where(inp, 0.72 + 0.28 * sstep(0.0, 0.016, edge), 1.0)
        aow[np.flatnonzero(side_r)] = aow_s
    aow = np.where(is_top, 0.78, aow)
    ao[mw] = aow
    albedo[mw] = alb_w
    rough[mw] = 0.26 + 0.14 * (1.0 - fig)
    metallic[mw] = 0.0
    spec_extra[mw] = np.where(is_front | is_right | is_top, 0.78, 0.40)
    tv = np.where((is_top)[:, None], np.array([[0.0, 0.0, 1.0]]), np.array([[0.0, 1.0, 0.0]]))
    N[mw] = normalize(nw_ + tv * (0.05 * (g2 - 0.5))[:, None])

# ---- carved oak trim: frieze, impost (dentils), pilasters (flutes), moldings ----
mt = mat_hit == M_TRIM
if np.any(mt):
    pt = P[mt]; nt = N[mt]
    is_pil = (pt[:, 1] > 1.428) & (pt[:, 2] < -0.10)
    is_front = nt[:, 2] > 0.5
    is_top = nt[:, 1] > 0.7
    u = np.where(is_pil, pt[:, 1], pt[:, 0])
    v = np.where(is_pil, pt[:, 0], np.where(is_top, pt[:, 2], pt[:, 1]))
    alb_t, fig_t, g2_t = wood_alb(u, v, OAK_DARK, OAK_LIGHT)
    aot = np.ones(len(pt))
    # impost dentil band on the front face
    dent = is_front & (pt[:, 2] > -0.10) & (pt[:, 2] < -0.07) & (pt[:, 1] > 1.345) & (pt[:, 1] < 1.392) & (np.abs(pt[:, 0]) < 0.725)
    if np.any(dent):
        fx = (pt[dent, 0] + 0.008) / 0.032
        fr = fx - np.floor(fx)
        tooth = sstep(0.0, 0.08, fr) * sstep(0.62, 0.54, fr)
        aot_d = 0.48 + 0.52 * tooth
        alb_t[dent] *= (0.78 + 0.26 * tooth)[:, None]
        aot[dent] = aot_d
    # frieze shadow under the impost
    frieze = is_front & (pt[:, 2] < -0.09) & (pt[:, 2] > -0.12) & (pt[:, 1] < 1.325)
    aot = np.where(frieze, aot * 0.72, aot)
    # pilaster flutes on the front faces
    pil_f = is_pil & is_front & (np.abs(nt[:, 0]) < 0.5) & (pt[:, 2] > -0.15)
    if np.any(pil_f):
        xi = pt[pil_f, 0]; yi = pt[pil_f, 1]
        idx = np.argmin(np.abs(xi[:, None] - PIL_XC[None, :]), axis=1)
        tt = (xi - (PIL_XC[idx] - PIL_W[idx] * 0.5)) / PIL_W[idx]
        groove = np.zeros(len(xi))
        for gc in (0.26, 0.50, 0.74):
            groove = np.maximum(groove, sstep(0.095, 0.035, np.abs(tt - gc)))
        # capitals/plinths stay unfluted
        shaft = (yi > 1.49) & (yi < 2.02)
        groove *= shaft
        sub = np.flatnonzero(pil_f)
        alb_t[sub] *= (1.0 - 0.30 * groove)[:, None]
        aot[sub] *= (1.0 - 0.46 * groove)
    # AO at pilaster bases / near impost
    aot = np.where(is_pil, aot * (0.74 + 0.26 * np.clip((pt[:, 1] - Y_IMPOST) / 0.16, 0.0, 1.0)), aot)
    aot = np.where(is_top & (pt[:, 1] > 1.40), 1.0, aot)
    ao[mt] = aot
    albedo[mt] = alb_t
    rough[mt] = 0.25 + 0.13 * (1.0 - fig_t)
    metallic[mt] = 0.0
    spec_extra[mt] = np.where(is_front | is_top, 0.80, 0.42)
    tv = np.where((is_pil | ~is_top)[:, None], np.array([[0.0, 0.0, 1.0]]), np.array([[0.0, 1.0, 0.0]]))
    N[mt] = normalize(nt + tv * (0.05 * (g2_t - 0.5))[:, None])

# ---- polished key slips (rounded front lip) ----
msl = mat_hit == M_SLIP
if np.any(msl):
    ps = P[msl]; ns = N[msl].copy()
    mi_ = np.clip(np.rint((ps[:, 1] - 0.880) / 0.108).astype(np.int64), 0, 2)
    top_y = YK[mi_] - 0.004
    zsf = Z_KEY_FRONT - M_STAGGER * mi_ + 0.056
    is_top = ns[:, 1] > 0.7
    is_front = ns[:, 2] > 0.7
    u = ps[:, 0]; v = np.where(is_top, ps[:, 2], ps[:, 1])
    alb_s, fig_s, g2_s = wood_alb(u, v, WALNUT_DARK * 0.9, WALNUT_LIGHT * 0.95, 1.15)
    alb_s *= 1.10
    nose_t = np.clip((ps[:, 2] - (zsf - 0.013)) / 0.013, 0.0, 1.0)
    nose_f = np.clip((ps[:, 1] - (top_y - 0.013)) / 0.013, 0.0, 1.0)
    ns[:, 2] = np.where(is_top, ns[:, 2] + nose_t * 0.65, ns[:, 2])
    ns[:, 1] = np.where(is_front, ns[:, 1] + nose_f * 0.65, ns[:, 1])
    N[msl] = normalize(ns)
    a_s = np.where(is_top, 0.92 + 0.08 * nose_t, 0.86)
    a_s *= 0.55 + 0.45 * sstep(top_y - SLIP_H, top_y - 0.012, ps[:, 1])
    ao[msl] = a_s
    albedo[msl] = alb_s
    rough[msl] = 0.15 + 0.10 * (1.0 - fig_s)
    metallic[msl] = 0.0
    spec_extra[msl] = 1.45

# ---- keybed front (carved panel + gilt diamond medallion) ----
mkb = mat_hit == M_KEYBED
if np.any(mkb):
    pk_ = P[mkb]; nk_ = N[mkb]
    is_front = nk_[:, 2] > 0.5
    is_top = nk_[:, 1] > 0.7
    u = np.where(is_top, pk_[:, 0], pk_[:, 0]); v = np.where(is_top, pk_[:, 2], pk_[:, 1])
    alb_k, fig_k, g2_k = wood_alb(u, v, WALNUT_DARK, WALNUT_LIGHT)
    aok = np.ones(len(pk_))
    is_gilt = np.zeros(len(pk_), dtype=bool)
    if np.any(is_front):
        fx = pk_[is_front, 0]; fy = pk_[is_front, 1]
        inp = (fy > 0.655) & (fy < 0.812) & (np.abs(fx) < 0.645)
        edge = np.minimum(np.minimum(fy - 0.655, 0.812 - fy), 0.645 - np.abs(fx))
        panel = np.where(inp, 0.62 + 0.38 * sstep(0.0, 0.016, edge), 1.0)
        bevel = np.where(inp, 1.0 + 0.10 * sstep(0.03, 0.008, edge), 1.0)
        alb_k[is_front] *= (panel * bevel)[:, None]
        dd = np.abs(fx) / 0.125 + np.abs(fy - 0.735) / 0.085
        gband = (dd < 1.0) & (dd > 0.86)
        gcore = dd < 0.42
        gmask = gband | gcore
        alb_k[is_front] = np.where(gmask[:, None], np.array([0.90, 0.66, 0.27])[None, :], alb_k[is_front])
        idxf = np.flatnonzero(mkb)[is_front]
        is_gilt[np.flatnonzero(is_front)[gmask]] = True
        aok[is_front] = np.where(gmask, 0.95, panel) * (0.9 + 0.1 * sstep(0.62, 0.70, fy)) * (0.78 + 0.22 * sstep(0.62, 0.84, fy))
    aok = np.where(is_top, 0.55, aok)
    ao[mkb] = aok
    albedo[mkb] = alb_k
    metallic[mkb] = np.where(is_gilt, 1.0, 0.0)
    rough[mkb] = np.where(is_gilt, 0.20, 0.28 + 0.13 * (1.0 - fig_k))
    spec_extra[mkb] = np.where(is_gilt, 1.0, np.where(is_front, 0.70, 0.35))

# ---- dark back panel behind the pipes ----
mbk = mat_hit == M_BACK
if np.any(mbk):
    pb_ = P[mbk]
    seam = np.abs(((pb_[:, 0] + 0.08) / 0.16) % 1.0 - 0.5)
    seam_line = sstep(0.035, 0.012, seam)
    alb_b, fig_b, g2_b = wood_alb(pb_[:, 0], pb_[:, 1], np.array([0.016, 0.007, 0.003]), np.array([0.060, 0.024, 0.009]))
    alb_b *= (1.0 - 0.45 * seam_line)[:, None] * 0.85
    ao[mbk] = (0.42 + 0.30 * sstep(Y_IMPOST, Y_IMPOST + 0.35, pb_[:, 1])) * (1.0 - 0.35 * seam_line)
    albedo[mbk] = alb_b
    rough[mbk] = 0.55
    metallic[mbk] = 0.0
    spec_extra[mbk] = 0.10

# ---- pedal naturals (oak) ----
mpd = mat_hit == M_PEDAL
if np.any(mpd):
    pp_ = P[mpd]
    gr = 0.5 + 0.5 * np.sin(pp_[:, 2] * 95.0 + pp_[:, 0] * 20.0 + pp_[:, 1] * 30.0)
    albedo[mpd] = np.array([0.140, 0.070, 0.024])[None, :] * (0.86 + 0.20 * gr)[:, None]
    rough[mpd] = 0.28 + 0.10 * (1.0 - gr)
    metallic[mpd] = 0.0
    spec_extra[mpd] = 0.62
    pdi = np.clip(np.rint(aux_hit[mpd]).astype(np.int64), 0, N_PED - 1)
    pcx = -0.60 + PED_PITCH * (pdi + 0.5)
    lxp = np.clip(np.abs(pp_[:, 0] - pcx) / 0.034, 0.0, 1.0)
    aop = 0.58 + 0.42 * (1.0 - lxp * lxp) ** 0.5
    aop *= 0.72 + 0.28 * sstep(0.50, 0.60, pp_[:, 2])
    ao[mpd] = aop

# ---- music desk oak frame (vertical grain) ----
mdk = mat_hit == M_DESK
if np.any(mdk):
    pd_ = P[mdk]; nd_ = N[mdk]
    rely_ = pd_[:, 1] - B_DESK[1]; relz_ = pd_[:, 2] - B_DESK[2]
    ly_ = rely_ * E2[1] + relz_ * E2[2]
    lx_ = pd_[:, 0] - B_DESK[0]
    alb_d, fig_d, g2_d = wood_alb(ly_, lx_, OAK_DARK * 0.85, OAK_LIGHT * 0.85)
    alb_d *= 1.02
    # bevel shadow near the pages / rails
    ao[mdk] = 0.80 + 0.20 * sstep(0.0, 0.03, np.minimum(0.24 - np.abs(lx_), hh - np.abs(ly_)))
    albedo[mdk] = alb_d
    rough[mdk] = 0.24 + 0.12 * (1.0 - fig_d)
    metallic[mdk] = 0.0
    spec_extra[mdk] = 0.70

# ==== SHADING BLOCKS 2 ====
# ---- organ pipes: polished tin / gilded brass with speaking mouths ----
mp = (mat_hit == M_PIPE_TIN) | (mat_hit == M_PIPE_BRASS)
if np.any(mp):
    pidx = np.clip(np.rint(aux_hit[mp]).astype(np.int64), 0, N_PIPES - 1)
    cxp = PIPE_X[pidx]; rrp = PIPE_R[pidx]; kindp = PIPE_KIND[pidx]
    lxp = px[mp] - cxp
    lzp = pz[mp] - PZ_PIPE
    ang = np.arctan2(lxp, np.maximum(lzp, 1e-6))
    s_arc = ang * rrp
    ym0 = PIPE_YM0[pidx]; mh = PIPE_MH[pidx]; ym1 = ym0 + mh
    is_foot = py[mp] < ym0 - 0.0005
    streak = 0.5 + 0.5 * np.sin(ang * 11.0 + pidx * 1.7)
    streak2 = 0.5 + 0.5 * np.sin(ang * 37.0 + pidx * 0.6)
    shade = 0.88 + 0.14 * streak + 0.05 * streak2
    alb_tin = np.array([0.84, 0.83, 0.78])[None, :] * shade[:, None]
    alb_brass = np.array([0.95, 0.63, 0.21])[None, :] * shade[:, None]
    alb_p = np.where(kindp[:, None] > 0, alb_brass, alb_tin)
    alb_p *= np.where(is_foot, 0.62, 1.0)[:, None]
    nzh = np.abs(N[mp][:, 2])
    front_face = (lzp > 0.0) & (nzh > 0.12)
    in_mouth = (~is_foot) & front_face & (np.abs(s_arc) < 0.76 * rrp) & (py[mp] > ym0) & (py[mp] < ym1)
    ao_p = 0.55 + 0.45 * np.clip((py[mp] - Y_IMPOST) / 0.26, 0.0, 1.0)
    cheek = (~is_foot) & front_face & (np.abs(s_arc) >= 0.76 * rrp) & (np.abs(s_arc) < 0.88 * rrp) & (py[mp] > ym0 - 0.004) & (py[mp] < ym1 + 0.004)
    alb_p[cheek] *= 1.12
    alb_p[in_mouth] = np.array([0.012, 0.009, 0.006])
    ao_p[in_mouth] = 0.30
    low_bar = in_mouth & (py[mp] < ym0 + 0.28 * mh)
    alb_p[low_bar] = np.array([0.62, 0.42, 0.16])
    ao_p[low_bar] = 0.85
    slot = in_mouth & (py[mp] >= ym0 + 0.28 * mh) & (py[mp] < ym0 + 0.40 * mh)
    alb_p[slot] = np.array([0.004, 0.003, 0.002])
    ao_p[slot] = 0.12
    top_sh = in_mouth & (py[mp] > ym1 - 0.20 * mh) & ~low_bar & ~slot
    ao_p[top_sh] = 0.18
    albedo[mp] = alb_p
    cavity = in_mouth & ~low_bar
    metallic[mp] = np.where(cavity, 0.0, 1.0)
    rough[mp] = np.where(cavity, 0.88, np.where(is_foot, 0.30, 0.12) + 0.05 * streak)
    ao[mp] = ao_p
    spec_extra[mp] = np.where(cavity, 0.1, 1.12)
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
    ly = rely * E2[1] + relz * E2[2]
    u = np.abs(relx); v = ly - (0.5 * DESK_LEN - 0.090)
    line_mask = np.zeros(len(u), dtype=bool)
    note_mask = np.zeros(len(u), dtype=bool)
    stem_mask = np.zeros(len(u), dtype=bool)
    bar_mask = np.zeros(len(u), dtype=bool)
    in_px = (u > 0.016) & (u < 0.196)
    for k in range(4):
        v0 = 0.020 + k * 0.043
        for j in range(5):
            line_mask |= (np.abs(v - (v0 + j * 0.0062)) < 0.00075) & in_px
        for ub in (0.078, 0.146):
            bar_mask |= (np.abs(u - ub) < 0.0009) & (v > v0 - 0.001) & (v < v0 + 0.026)
        for ni in range(7):
            h = hash2(ni + k * 7.0 + side * 13.0, np.full(len(u), 2.0), 5.0)
            un = 0.026 + ni * 0.0235 + (h - 0.5) * 0.006
            h2 = hash2(ni + k * 5.0 + side * 3.0, np.full(len(u), 5.0), 8.0)
            vn = v0 + np.floor(h2 * 8.0) * 0.0031
            du = (u - un) / 0.0036; dv = (v - vn) / 0.0025
            note_mask |= (du * du + dv * dv < 1.0)
            stem_mask |= (np.abs(u - (un + 0.0032)) < 0.00055) & (v > vn - 0.0005) & (v < vn + 0.011)
    paper = np.array([0.80, 0.74, 0.59])
    alb_pg = paper[None, :] * (0.94 + 0.06 * np.sin(u * 180.0 + v * 40.0 + side * 2.0))[:, None]
    alb_pg *= (1.0 - 0.07 * sstep(0.03, 0.0, u))[:, None]
    alb_pg *= (1.0 - 0.06 * sstep(0.196, 0.206, u))[:, None]
    ink = np.array([0.19, 0.11, 0.055])
    alb_pg = np.where(line_mask[:, None], ink, alb_pg)
    alb_pg = np.where((note_mask | stem_mask | bar_mask)[:, None], ink * 0.8, alb_pg)
    albedo[mpg] = alb_pg
    rough[mpg] = 0.72
    metallic[mpg] = 0.0
    spec_extra[mpg] = 0.18
    ao[mpg] = (0.62 + 0.38 * sstep(0.0, 0.035, u)) * (0.85 + 0.15 * sstep(0.208, 0.190, u))

# ---- turned ivory drawknobs ----
mkn = mat_hit == M_KNOB
if np.any(mkn):
    pk_ = P[mkn]; nk_ = N[mkn].copy()
    ai = np.clip(np.rint(aux_hit[mkn]).astype(np.int64), 0, len(KNOB_X) - 1)
    kx = KNOB_X[ai]; ky = KNOB_Y[ai]
    dx_ = pk_[:, 0] - kx; dy_ = pk_[:, 1] - ky
    rho = np.sqrt(dx_ * dx_ + dy_ * dy_) / 0.0225
    is_capface = nk_[:, 2] > 0.7
    bevel = np.clip((rho - 0.74) / 0.26, 0.0, 1.0)
    dome = 0.42 * rho * (0.55 + 0.45 * (1.0 - bevel))
    nx_ = np.where(is_capface, (dx_ / 0.0225) * (dome + 1.05 * bevel), nk_[:, 0])
    ny_ = np.where(is_capface, (dy_ / 0.0225) * (dome + 1.05 * bevel), nk_[:, 1])
    nz_ = np.where(is_capface, np.where(bevel > 0.02, 1.0 - 0.35 * bevel, nk_[:, 2]), nk_[:, 2])
    nk_[:, 0] = nx_; nk_[:, 1] = ny_; nk_[:, 2] = np.where(is_capface, nz_, nk_[:, 2])
    N[mkn] = normalize(nk_)
    rings = 0.5 + 0.5 * np.cos(rho * 26.0)
    alb_k = np.array([0.80, 0.71, 0.54])[None, :] * (0.93 + 0.07 * rings + 0.05 * (hash2(ai.astype(float), np.zeros(len(ai)), 6.0) - 0.5))[:, None]
    eng = is_capface & (((rho > 0.50) & (rho < 0.57)) | (rho < 0.10))
    alb_k[eng] *= 0.42
    alb_k *= (1.0 - 0.14 * sstep(0.82, 1.05, rho))[:, None]
    albedo[mkn] = alb_k
    rough[mkn] = 0.20 + 0.06 * rings
    metallic[mkn] = 0.0
    ao[mkn] = np.where(is_capface, 0.86 + 0.14 * sstep(1.0, 0.55, rho), 0.70)
    spec_extra[mkn] = 0.85

# ---- ivory keys ----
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
    alb_i = np.array([0.80, 0.715, 0.545])[None, :] * (0.94 + 0.07 * grain + 0.05 * (hash2(ki.astype(float), mman + 2.0, 4.0) - 0.5))[:, None]
    zf_arr = Z_KEY_FRONT - M_STAGGER * mman
    nose = np.clip((pi_[:, 2] - (zf_arr - 0.014)) / 0.014, 0.0, 1.0)
    edge = np.clip((np.abs(lx) - 0.84) / 0.16, 0.0, 1.0)
    ni_[:, 2] = np.where(is_top, ni_[:, 2] + nose * 0.60, ni_[:, 2])
    ni_[:, 0] = np.where(is_top, ni_[:, 0] + np.sign(lx) * edge * 0.60, ni_[:, 0])
    N[miv] = normalize(ni_)
    aoi = 0.62 + 0.38 * sstep(0.985, 0.80, np.abs(lx))
    aoi *= 0.70 + 0.30 * sstep(Z_KEY_BACK, 0.215, pi_[:, 2])
    alb_i *= (1.0 - 0.05 * nose)[:, None] * (np.array([1.0, 0.985, 0.95])[None, :] ** nose[:, None])
    sh = np.zeros(len(pi_))
    for j in range(N_SH):
        sxj = SHARP_X[j]
        fx_ = np.clip((SH_W * 0.5 + 0.013 - np.abs(pi_[:, 0] - sxj)) / 0.013, 0.0, 1.0)
        fz_ = np.clip((zf_arr - SH_FRONT_OFF + 0.014 - pi_[:, 2]) / 0.014, 0.0, 1.0)
        sh = np.maximum(sh, fx_ * fz_)
    aoi = np.where(is_top, aoi * (1.0 - 0.66 * sh), aoi * 0.92)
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
    (normalize([-0.50, 0.62, 0.60]), np.array([1.0, 0.84, 0.62]), 1.7),
    (normalize([0.58, 0.46, 0.37]), np.array([0.42, 0.66, 1.0]), 1.0),
    (normalize([0.20, 0.20, 0.96]), np.array([1.0, 0.78, 0.52]), 0.55),
    (normalize([-0.78, 0.18, 0.42]), np.array([1.0, 0.42, 0.36]), 0.55),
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

amb_col = np.array([0.034, 0.028, 0.024])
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

# subtle coloured bokeh drifting near the stained-glass window
bok = Image.new("RGB", (WR, HR), (0, 0, 0))
db = ImageDraw.Draw(bok)
BOK_COLS = [(255, 170, 70), (255, 90, 80), (90, 140, 255), (120, 230, 150), (255, 215, 120)]
for _ in range(16):
    bx_ = rng.uniform(10, 250) * SS
    by_ = rng.uniform(20, 420) * SS
    br_ = rng.uniform(3.0, 8.5) * SS
    c = BOK_COLS[int(rng.integers(0, 5))]
    a = rng.uniform(0.08, 0.22)
    db.ellipse([bx_ - br_, by_ - br_, bx_ + br_, by_ + br_], fill=tuple(int(v * a) for v in c))
bok = bok.filter(ImageFilter.GaussianBlur(radius=5.5 * SS))
arr = np.clip(arr + np.asarray(bok).astype(np.float32) / 255.0, 0.0, 1.0)

# four-point glints on the brightest metal highlights (left side only)
lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
glint = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dgl = ImageDraw.Draw(glint)
cand = []
for gy0 in range(0, 520, 56):
    for gx0 in range(48, 548, 56):
        if gx0 + 56 > WR or gy0 + 56 > HR:
            continue
        sub = lum[gy0 * SS: (gy0 + 56) * SS, gx0 * SS: (gx0 + 56) * SS]
        k = int(np.argmax(sub))
        v = float(sub.ravel()[k])
        if v > 0.74:
            yy_, xx_ = divmod(k, sub.shape[1])
            cand.append((v, (gx0 * SS) + xx_, (gy0 * SS) + yy_))
cand.sort(reverse=True)
for v, cx_, cy_ in cand[:8]:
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
for _ in range(110):
    px_ = rng.uniform(10, 540) * SS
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
vx = (xx - 285.0) / (W * 0.72); vy = (yy - 330.0) / (H * 0.62)
vig = 1.0 - 0.32 * np.clip((vx * vx + vy * vy) * 0.8, 0.0, 1.0)
arr *= vig[..., None]
scrim = np.clip((xx - 510.0) / 120.0, 0.0, 1.0)
arr *= (1.0 - 0.42 * scrim)[..., None] * np.array([1.0, 0.98, 0.95])[None, None, :]
arr = np.clip(arr, 0, 1)
out = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

if PREVIEW:
    out.save("/tmp/churchorgan_preview.png")
    print("preview wrote /tmp/churchorgan_preview.png", out.size)
else:
    asset_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
    os.makedirs(asset_dir, exist_ok=True)
    png_path = os.path.join(asset_dir, "churchorgan_hero.png")
    jpg_path = os.path.join(asset_dir, "churchorgan_hero.jpg")
    rgba_path = os.path.join(asset_dir, "churchorgan_hero.rgba")
    out.save(png_path)
    out.save(jpg_path, quality=94, subsampling=0, optimize=True)
    # raw 1040x660 RGBA (alpha 255) derived from the saved JPG, matching the other heroes
    small = Image.open(jpg_path).convert("RGB").resize((W, H), Image.LANCZOS)
    raw = np.dstack([np.asarray(small), np.full((H, W), 255, dtype=np.uint8)]).astype(np.uint8)
    raw.tofile(rgba_path)
    print("wrote", png_path, out.size, "and", rgba_path, raw.shape)
