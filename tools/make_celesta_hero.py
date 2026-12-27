#!/usr/bin/env python3
"""Ray-traced hero image for the Celesta plugin UI (numpy + Pillow).

Renders an open celesta instrument at a slight 3/4 angle: polished dark
ebony/lacquer case with the lid propped open (brass inlay + stay rod), two
staggered rows of graduated polished steel plates over mahogany resonator
boxes, brass rails/screws, a burgundy felt damper strip, cream felt hammers
on maple shanks above a walnut action rail, and a glimpse of ebony/ivory keys.
Outputs (same convention as the Gong/Chimes/Handbell/Music Box heroes):
  assets/celesta_hero.png   2080x1320 RGB (2x)
  assets/celesta_hero.jpg   2080x1320 RGB, quality 94, 4:4:4
  assets/celesta_hero.rgba  1040x660 raw RGBA (LANCZOS downscale of the JPG,
                            alpha = 255) for the Linux pkg/ui hero texture
"""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

W, H = 1040, 660
SS = 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 292.0, 330.0, 1400.0
rng = np.random.default_rng(20261230)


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


# ---- camera (slight 3/4 view from above-front) ----
CAM = np.array([1.02, 2.86, 3.18], dtype=np.float64)
TGT = np.array([-0.055, 0.225, -0.06], dtype=np.float64)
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


def add_plane(axis, val, a_axis, a_lo, a_hi, b_axis, b_lo, b_hi, n, mat, extra_base=None):
    D = (DX, DY, DZ)
    da = D[axis]
    ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
    t = (val - CAM[axis]) / ds
    pa = CAM[a_axis] + t * D[a_axis]
    pb = CAM[b_axis] + t * D[b_axis]
    extra = (pa >= a_lo) & (pa <= a_hi) & (pb >= b_lo) & (pb <= b_hi)
    if extra_base is not None:
        extra &= extra_base
    nv = [0.0, 0.0, 0.0]
    nv[axis] = n
    add_full(t, nv[0], nv[1], nv[2], mat, extra)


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


def add_cyl(axis, a0, a1, cb, cc, r, mat, cap_lo=False, cap_hi=True, pad=1.08):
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
    update_hit(sl, t, nrm[0], nrm[1], nrm[2], mat)
    if cap_hi:
        ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
        t2 = (a1 - CAM[axis]) / ds
        pb = ob + t2 * db; pc = oc + t2 * dc
        ok2 = (t2 > 1e-3) & (pb * pb + pc * pc <= r * r)
        nrm = [np.zeros_like(t2), np.zeros_like(t2), np.zeros_like(t2)]
        nrm[axis] = np.ones_like(t2)
        update_hit(sl, np.where(ok2, t2, -1.0), nrm[0], nrm[1], nrm[2], mat)
    if cap_lo:
        ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
        t2 = (a0 - CAM[axis]) / ds
        pb = ob + t2 * db; pc = oc + t2 * dc
        ok2 = (t2 > 1e-3) & (pb * pb + pc * pc <= r * r)
        nrm = [np.zeros_like(t2), np.zeros_like(t2), np.zeros_like(t2)]
        nrm[axis] = -np.ones_like(t2)
        update_hit(sl, np.where(ok2, t2, -1.0), nrm[0], nrm[1], nrm[2], mat)


def add_cyl_between(A, B, r, mat, pad=1.12):
    """Finite cylinder between arbitrary world points A and B."""
    A = np.asarray(A, dtype=np.float64); B = np.asarray(B, dtype=np.float64)
    d = B - A
    length = float(np.linalg.norm(d))
    if length < 1e-6:
        return
    d = d / length
    h = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = normalize(np.cross(d, h)); v = np.cross(d, u)
    C = A + d * (length * 0.5)
    sl = roi_sphere(C, math.hypot(length * 0.5, r), pad)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    rel = O - A
    ox = float(rel @ u); oy = float(rel @ d); oz = float(rel @ v)
    du = dx * u[0] + dy * u[1] + dz * u[2]
    dd = dx * d[0] + dy * d[1] + dz * d[2]
    dv = dx * v[0] + dy * v[1] + dz * v[2]
    a2 = du * du + dv * dv
    b = ox * du + oz * dv
    c = ox * ox + oz * oz - r * r
    disc = b * b - a2 * c
    sq = np.sqrt(np.maximum(disc, 0.0))
    a2s = np.where(a2 > 1e-14, a2, 1.0)
    t = (-b - sq) / a2s
    y = oy + t * dd
    ok = (disc > 0.0) & (a2 > 1e-14) & (t > 1e-3) & (y >= 0.0) & (y <= length)
    t = np.where(ok, t, -1.0)
    xl = ox + t * du; zl = oz + t * dv
    inv = 1.0 / r
    nx = (u[0] * xl + v[0] * zl) * inv; ny = (u[1] * xl + v[1] * zl) * inv; nz = (u[2] * xl + v[2] * zl) * inv
    update_hit(sl, t, nx, ny, nz, mat)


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


def add_sdf(C, bound, sdf_fn, mat, steps=56, eps=0.0009, pad=1.10, aux=0.0):
    sl = roi_sphere(C, bound, pad)
    if sl is None:
        return
    shp = best_t[sl].shape
    dx, dy, dz = DX[sl].ravel(), DY[sl].ravel(), DZ[sl].ravel()
    ox, oy, oz = CAM[0] - C[0], CAM[1] - C[1], CAM[2] - C[2]
    b = ox * dx + oy * dy + oz * dz
    c = ox * ox + oy * oy + oz * oz - bound * bound
    disc = b * b - c
    ok = disc > 0.0
    sq = np.sqrt(np.maximum(disc, 0.0))
    t = np.maximum(-b - sq, 0.01)
    tmax = -b + sq
    hit = np.zeros(t.shape, dtype=bool)
    for _ in range(steps):
        act = ok & ~hit & (t < tmax)
        if not np.any(act):
            break
        px = CAM[0] + t[act] * dx[act]
        py = CAM[1] + t[act] * dy[act]
        pz = CAM[2] + t[act] * dz[act]
        dd = sdf_fn(px, py, pz)
        hh = dd < eps
        if np.any(hh):
            act_idx = np.flatnonzero(act)
            hit[act_idx[hh]] = True
        t[act] = t[act] + np.maximum(dd, eps * 0.5)
    if not np.any(hit):
        return
    hi = hit
    px = CAM[0] + t[hi] * dx[hi]; py = CAM[1] + t[hi] * dy[hi]; pz = CAM[2] + t[hi] * dz[hi]
    e = 0.0008
    nx = sdf_fn(px + e, py, pz) - sdf_fn(px - e, py, pz)
    ny = sdf_fn(px, py + e, pz) - sdf_fn(px, py - e, pz)
    nz = sdf_fn(px, py, pz + e) - sdf_fn(px, py, pz - e)
    nn = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-12
    NX = np.zeros_like(t); NY = np.zeros_like(t); NZ = np.zeros_like(t)
    NX[hi] = nx / nn; NY[hi] = ny / nn; NZ[hi] = nz / nn
    update_hit(sl, np.where(hit, t, -1.0).reshape(shp), NX.reshape(shp), NY.reshape(shp), NZ.reshape(shp), mat, aux=aux)


def sd_rbox(px, py, pz, c, h, r):
    qx = np.abs(px - c[0]) - (h[0] - r)
    qy = np.abs(py - c[1]) - (h[1] - r)
    qz = np.abs(pz - c[2]) - (h[2] - r)
    outside = np.sqrt(np.maximum(qx, 0.0) ** 2 + np.maximum(qy, 0.0) ** 2 + np.maximum(qz, 0.0) ** 2)
    inside = np.minimum(np.maximum(qx, np.maximum(qy, qz)), 0.0)
    return outside + inside - r


# ---- materials ----
(M_CASE, M_BED, M_BAR, M_RES, M_BRASS, M_FELT_H, M_FELT_D, M_IVORY, M_EBONY,
 M_SHANK, M_LID, M_SCREW, M_ACTION, M_SIDE, M_PLAQUE) = range(1, 16)

# ---- case geometry ----
WI, DI, TW = 0.46, 0.36, 0.056      # inner half extents (x, z), wall thickness
WO, DO = WI + TW, DI + TW
YB, HH, HK = -0.15, 0.30, 0.125     # bottom, back/side rim height, front rail height
BED_Y = 0.040
Z_ACT = 0.105                       # keybed starts here (belly rail face)

xx_g = (np.arange(WR) + 0.5) / SS
yy_g = (np.arange(HR) + 0.5) / SS
Xg, Yg = np.meshgrid(xx_g, yy_g)

# cavity + keybed planes
add_plane(1, 0.0, 0, -WI, WI, 2, -DI, DI, 1.0, M_CASE)                               # floor
add_plane(2, -DI, 0, -WI, WI, 1, 0.0, HH, 1.0, M_CASE)                               # back inner
add_plane(0, -WI, 2, -DI, DI, 1, 0.0, HH, 1.0, M_CASE)                               # left inner
add_plane(0, WI, 2, -DI, DI, 1, 0.0, HH, -1.0, M_CASE)                               # right inner
add_plane(2, DI, 0, -WI, WI, 1, 0.0, HK, -1.0, M_CASE)                               # front inner (low)
add_plane(2, Z_ACT, 0, -WI, WI, 1, BED_Y, HK, -1.0, M_SIDE)                          # belly rail face
add_plane(1, HK, 0, -WI, WI, 2, Z_ACT, DI, 1.0, M_CASE)                              # keybed
# rim top at HH: back strip + left/right wall tops (full depth)
rim_t = (HH - CAM[1]) / np.where(np.abs(DY) < 1e-12, 1e-12, DY)
rx_g = CAM[0] + rim_t * DX
rz_g = CAM[2] + rim_t * DZ
rim_extra = (np.abs(rx_g) <= WO) & (rz_g >= -DO) & (rz_g <= DO) & ((np.abs(rx_g) >= WI) | (rz_g <= -DI))
add_full(rim_t, 0.0, 1.0, 0.0, M_CASE, extra=rim_extra)
# front rail top at HK (between DI and DO)
add_plane(1, HK, 0, -WO, WO, 2, DI, DO, 1.0, M_CASE)
# outer faces
add_plane(2, DO, 0, -WO, WO, 1, YB, HK, 1.0, M_CASE)                                 # front outer
add_plane(0, -WO, 2, -DO, DO, 1, YB, HH, -1.0, M_CASE)                               # left outer
add_plane(0, WO, 2, -DO, DO, 1, YB, HH, 1.0, M_CASE)                                 # right outer

# brass bedplate (behind the action rail)
add_plane(1, BED_Y, 0, -(WI - 0.006), WI - 0.006, 2, -(DI - 0.006), Z_ACT - 0.004, 1.0, M_BED)

# ---- steel bars (plates) + resonator boxes ----
N_NAT = 14
KEY_PITCH = (2.0 * WI) / N_NAT
NAT_X = np.array([-WI + KEY_PITCH * (i + 0.5) for i in range(N_NAT)])
SHARP_PAT = (0, 1, 3, 4, 5)
SHARP_AFTER = [i for i in range(N_NAT - 1) if (i % 7) in SHARP_PAT]
SHARP_X = np.array([-WI + KEY_PITCH * (i + 1) for i in SHARP_AFTER])
N_SH = len(SHARP_X)

NAT_W, NAT_TH, NAT_YB = 0.042, 0.020, 0.222
SH_W, SH_TH, SH_YB = 0.034, 0.018, 0.262
BAR_BACK = -DI + 0.014
Z_TIP_L, Z_TIP_R = 0.050, -0.135
nat_tip = np.array([Z_TIP_L + (Z_TIP_R - Z_TIP_L) * (i / (N_NAT - 1)) ** 0.95 for i in range(N_NAT)])
sh_tip = np.array([-0.045 - 0.100 * (SHARP_AFTER[j] / (N_NAT - 1)) for j in range(N_SH)])

for i in range(N_NAT):
    zc = 0.5 * (BAR_BACK + nat_tip[i]); hz = 0.5 * (nat_tip[i] - BAR_BACK)
    C = (NAT_X[i], NAT_YB + NAT_TH * 0.5, zc)
    add_sdf(C, math.sqrt((NAT_W * 0.5) ** 2 + (NAT_TH * 0.5) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz: sd_rbox(px, py, pz, C, (NAT_W * 0.5, NAT_TH * 0.5, hz), 0.0042),
            M_BAR, steps=48, eps=0.0008, pad=1.03, aux=float(i))
for j in range(N_SH):
    zc = 0.5 * (BAR_BACK - 0.004 + sh_tip[j]); hz = 0.5 * (sh_tip[j] - (BAR_BACK - 0.004))
    C = (SHARP_X[j], SH_YB + SH_TH * 0.5, zc)
    add_sdf(C, math.sqrt((SH_W * 0.5) ** 2 + (SH_TH * 0.5) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz: sd_rbox(px, py, pz, C, (SH_W * 0.5, SH_TH * 0.5, hz), 0.0038),
            M_BAR, steps=48, eps=0.0008, pad=1.03, aux=float(100 + j))

RES_W_N, RES_W_S = 0.058, 0.050
for i in range(N_NAT):
    z0 = BAR_BACK + 0.006; z1 = nat_tip[i] - 0.004
    zc = 0.5 * (z0 + z1); hz = 0.5 * (z1 - z0)
    y0 = BED_Y; y1 = NAT_YB - 0.015
    C = (NAT_X[i], 0.5 * (y0 + y1), zc)
    add_sdf(C, math.sqrt((RES_W_N * 0.5) ** 2 + (0.5 * (y1 - y0)) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz, y0=y0, y1=y1: sd_rbox(px, py, pz, C, (RES_W_N * 0.5, 0.5 * (y1 - y0), hz), 0.006),
            M_RES, steps=44, eps=0.0009, pad=1.03, aux=float(i))
for j in range(N_SH):
    z0 = BAR_BACK; z1 = sh_tip[j] - 0.004
    zc = 0.5 * (z0 + z1); hz = 0.5 * (z1 - z0)
    y0 = BED_Y; y1 = SH_YB - 0.014
    C = (SHARP_X[j], 0.5 * (y0 + y1), zc)
    add_sdf(C, math.sqrt((RES_W_S * 0.5) ** 2 + (0.5 * (y1 - y0)) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz, y0=y0, y1=y1: sd_rbox(px, py, pz, C, (RES_W_S * 0.5, 0.5 * (y1 - y0), hz), 0.005),
            M_RES, steps=44, eps=0.0009, pad=1.03, aux=float(100 + j))

# ---- brass screws on the bars ----
SCREW_R = 0.0075
screw_x, screw_z, screw_top = [], [], []
for i in range(N_NAT):
    screw_x.append(NAT_X[i]); screw_z.append(nat_tip[i] - 0.050); screw_top.append(NAT_YB + NAT_TH)
for j in range(N_SH):
    screw_x.append(SHARP_X[j]); screw_z.append(sh_tip[j] - 0.042); screw_top.append(SH_YB + SH_TH)
SCREW_X = np.array(screw_x); SCREW_Z = np.array(screw_z); SCREW_TOP = np.array(screw_top)
for k in range(len(SCREW_X)):
    add_cyl(1, float(SCREW_TOP[k]) - 0.001, float(SCREW_TOP[k]) + 0.0045, float(SCREW_X[k]), float(SCREW_Z[k]), SCREW_R, M_SCREW, cap_lo=False, cap_hi=True)

# ---- burgundy felt damper strip + brass hold-down rail at the back ----
DAMP_Z0, DAMP_Z1 = -0.338, -0.300
add_aabb((-0.452, SH_YB + SH_TH - 0.002, DAMP_Z0), (0.452, SH_YB + SH_TH + 0.020, DAMP_Z1), M_FELT_D)
add_aabb((-0.448, SH_YB + SH_TH + 0.020, -0.331), (0.448, SH_YB + SH_TH + 0.030, -0.307), M_BRASS)
for sx_ in (-0.455, 0.455):
    add_cyl(1, BED_Y, SH_YB + SH_TH + 0.030, float(sx_), -0.319, 0.009, M_BRASS, cap_lo=False, cap_hi=True)

# ---- action: walnut rail, brass strip, maple shanks, felt hammers ----
ACT_Z0, ACT_Z1, ACT_TOP = 0.072, 0.108, 0.232
add_aabb((-WI + 0.004, HK, ACT_Z0), (WI - 0.004, ACT_TOP, ACT_Z1), M_ACTION)
add_aabb((-WI + 0.006, ACT_TOP - 0.004, ACT_Z0 - 0.006), (WI - 0.006, ACT_TOP + 0.012, ACT_Z0 + 0.006), M_BRASS)   # brass cap rail
for sx_ in (-WI + 0.016, WI - 0.016):                                                                             # brass end brackets
    add_aabb((sx_ - 0.014, HK + 0.004, ACT_Z0 - 0.004), (sx_ + 0.014, ACT_TOP + 0.020, ACT_Z1 + 0.004), M_BRASS)

HAM_Y = 0.262
ham_z = np.zeros(N_NAT)
for i in range(N_NAT):
    z_h = float(nat_tip[i]) + 0.052
    ham_z[i] = z_h
    hsh = float(hash2(np.array([float(i)]), np.array([3.0]), 2.0)[0])
    y_h = HAM_Y + (hsh - 0.5) * 0.006
    add_ellipsoid((NAT_X[i], y_h, z_h), (0.0215, 0.0180, 0.0250), M_FELT_H, aux=float(i))
    add_cyl(2, z_h + 0.010, 0.140, float(NAT_X[i]), y_h - 0.010, 0.0052, M_SHANK, cap_lo=False, cap_hi=False)
    # brass ferrule where the shank meets the hammer
    add_cyl(2, z_h + 0.019, z_h + 0.030, float(NAT_X[i]), y_h - 0.010, 0.0085, M_BRASS, cap_lo=False, cap_hi=True)

# ---- keys: ivory naturals + ebony sharps ----
KEY_Z0, KEY_Z1 = 0.150, DI - 0.004
NAT_TOP, NAT_BOT = 0.180, HK
SH_TOP, SH_Z1 = 0.212, 0.292
KEY_W = KEY_PITCH - 0.008
SH_W_K = 0.033
for i in range(N_NAT):
    x0 = NAT_X[i] - KEY_W * 0.5; x1 = NAT_X[i] + KEY_W * 0.5
    add_aabb((x0, NAT_BOT, KEY_Z0), (x1, NAT_TOP, KEY_Z1), M_IVORY, aux=float(i))
for j, i in enumerate(SHARP_AFTER):
    x0 = SHARP_X[j] - SH_W_K * 0.5; x1 = SHARP_X[j] + SH_W_K * 0.5
    add_aabb((x0, NAT_TOP - 0.002, KEY_Z0 + 0.004), (x1, SH_TOP, SH_Z1), M_EBONY, aux=float(j))

# ---- open lid (hinged at back rim, leaning back) ----
LID_PHI = math.radians(104.0)
LID_LEN, LID_TH = 0.80, 0.042
LID_S, LID_C = math.sin(LID_PHI), math.cos(LID_PHI)
E1 = np.array([1.0, 0.0, 0.0])
E2 = np.array([0.0, LID_S, LID_C])        # hinge -> lid top
E3 = np.array([0.0, -LID_C, LID_S])       # inner-face normal (faces camera)
HINGE = np.array([0.0, HH, -DO])
LID_CENTER = HINGE + E2 * (LID_LEN * 0.5) + E3 * (LID_TH * 0.5)
add_local_box(LID_CENTER, E1, E2, E3, (-WO, WO), (-LID_LEN * 0.5, LID_LEN * 0.5), (-LID_TH * 0.5, LID_TH * 0.5), M_LID, pad=1.04)

# hinge straps on the back rim
for sx_ in (-0.34, 0.34):
    add_aabb((sx_ - 0.036, HH - 0.002, -DO - 0.004), (sx_ + 0.036, HH + 0.011, -DI - 0.008), M_BRASS)

# brass stay rod + pivot knobs
STAY_A = np.array([WI - 0.018, HH + 0.010, -DI + 0.060])
STAY_B = HINGE + E2 * 0.50 + E3 * 0.012 + np.array([0.40, 0.0, 0.0])
add_cyl_between(STAY_A, STAY_B, 0.0085, M_BRASS)
add_ellipsoid(STAY_A, (0.016, 0.012, 0.016), M_BRASS)
add_ellipsoid(STAY_B, (0.014, 0.014, 0.014), M_BRASS)

# engraved brass maker's plaque on the front lacquer wall
PLQ_X0, PLQ_X1, PLQ_Y0, PLQ_Y1 = -0.175, 0.055, 0.030, 0.098
add_aabb((PLQ_X0, PLQ_Y0, DO - 0.001), (PLQ_X1, PLQ_Y1, DO + 0.007), M_PLAQUE)

# ---- background (linear HDR-ish, same family as the other heroes) ----
bg = np.zeros((HR, WR, 3))
gx = Xg; gy = Yg
bg[..., 0] = 0.003 + 0.004 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 1] = 0.006 + 0.009 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 2] = 0.015 + 0.026 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
right = np.clip((gx - 45.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.78 * right[..., None])
gd = np.sqrt(((gx - 285.0) * 0.85) ** 2 + ((gy - 315.0) * 0.68) ** 2)
glow1 = np.exp(-(gd / 215.0) ** 2) * 0.25
glow2 = np.exp(-(gd / 100.0) ** 2) * 0.29
bg[..., 0] += glow1 * 1.0 + glow2 * 1.0
bg[..., 1] += glow1 * 0.32 + glow2 * 0.42
bg[..., 2] += glow1 * 0.07 + glow2 * 0.12
shaft = (np.exp(-((gx - (215.0 + 0.08 * (gy - 100.0))) / 55.0) ** 2) * np.exp(-((gy - 270.0) / 245.0) ** 2) * 0.045 +
         np.exp(-((gx - (355.0 + 0.05 * (gy - 100.0))) / 64.0) ** 2) * np.exp(-((gy - 290.0) / 235.0) ** 2) * 0.032)
bg[..., 0] += shaft * 1.0; bg[..., 1] += shaft * 0.60; bg[..., 2] += shaft * 0.26
cool = np.exp(-(((gx - 205) / 290.0) ** 2 + ((gy - 65) / 190.0) ** 2)) * 0.16
bg[..., 2] += cool; bg[..., 1] += cool * 0.55; bg[..., 0] += cool * 0.2
floor = np.exp(-((gy - 560.0) / 46.0) ** 2) * np.exp(-((gx - 290.0) / 235.0) ** 2)
bg[..., 0] += floor * 0.13; bg[..., 1] += floor * 0.055; bg[..., 2] += floor * 0.02
hor = np.exp(-((gy - 592.0) / 6.0) ** 2) * np.exp(-((gx - 290.0) / 280.0) ** 2)
bg[..., 0] += hor * 0.03; bg[..., 1] += hor * 0.038; bg[..., 2] += hor * 0.05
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
    e += front[..., None] * np.array([2.3, 1.55, 0.72]) * 1.15
    strip = np.exp(-((rd[..., 1] - 0.72) / 0.040) ** 2) * np.exp(-(rd[..., 0] / 0.13) ** 2)
    strip = np.where(rd[..., 2] > 0.2, strip, 0.0)
    e += strip[..., None] * np.array([1.0, 0.88, 0.70]) * 3.0
    # warm soft-box window reflection (broad, for lacquer + steel plates)
    win = np.exp(-((rd[..., 0] + 0.30) / 0.24) ** 2 - ((rd[..., 1] - 0.46) / 0.20) ** 2) * np.clip(rd[..., 2] + 0.15, 0.0, 1.0)
    e += win[..., None] * np.array([1.25, 0.92, 0.55]) * 0.9
    # overhead/back soft-boxes
    back_panel = np.exp(-((rd[..., 0] + 0.25) / 0.52) ** 2 - ((rd[..., 1] - 0.60) / 0.36) ** 2)
    back_panel *= np.clip(-rd[..., 2] * 1.3 + 0.25, 0.0, 1.0)
    e += back_panel[..., None] * np.array([1.20, 1.14, 1.02]) * 1.05
    band = np.exp(-((rd[..., 1] - 0.47) / 0.085) ** 2 - ((rd[..., 0] + 0.18) / 0.55) ** 2)
    band *= np.clip(-rd[..., 2] * 1.5 + 0.1, 0.0, 1.0)
    e += band[..., None] * np.array([1.0, 0.93, 0.80]) * 3.4
    cool_back = np.exp(-((rd[..., 0] - 0.48) / 0.34) ** 2 - ((rd[..., 1] - 0.52) / 0.34) ** 2)
    cool_back *= np.clip(-rd[..., 2] * 1.4 + 0.1, 0.0, 1.0)
    e += cool_back[..., None] * np.array([0.46, 0.70, 1.0]) * 1.10
    strip2 = np.exp(-((rd[..., 1] - 0.70) / 0.055) ** 2 - ((rd[..., 0] + 0.24) / 0.11) ** 2)
    strip2 = np.where(rd[..., 2] < 0.05, strip2, 0.0)
    e += strip2[..., None] * np.array([1.0, 0.90, 0.72]) * 2.6
    e *= (1.0 - 0.88 * np.clip((-rd[..., 1] - 0.02) / 0.22, 0.0, 1.0))[..., None]
    # warm reddish bounce off the wooden cavity floor
    down = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.7
    e += down[..., None] * np.array([0.30, 0.135, 0.052]) * 0.55
    return e


# ---- shading ----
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


set_mat(mat_hit == M_BED, (0.46, 0.31, 0.11), 1.0, 0.26, 1.0)
set_mat(mat_hit == M_BAR, (0.58, 0.63, 0.72), 1.0, 0.07, 1.0)
set_mat(mat_hit == M_BRASS, (0.88, 0.62, 0.24), 1.0, 0.19, 1.0)
set_mat(mat_hit == M_FELT_H, (0.50, 0.39, 0.24), 0.0, 0.92, 0.10)
set_mat(mat_hit == M_FELT_D, (0.26, 0.035, 0.04), 0.0, 0.93, 0.08)
set_mat(mat_hit == M_IVORY, (0.72, 0.63, 0.46), 0.0, 0.20, 0.70)
set_mat(mat_hit == M_EBONY, (0.016, 0.013, 0.011), 0.0, 0.10, 0.70)
set_mat(mat_hit == M_SHANK, (0.40, 0.24, 0.09), 0.0, 0.36, 0.28)
set_mat(mat_hit == M_SCREW, (0.86, 0.63, 0.25), 1.0, 0.22, 1.0)

EBONY_DARK = np.array([0.010, 0.005, 0.003])
EBONY_LIGHT = np.array([0.050, 0.021, 0.010])


def ebony_wood(u, v, fine=1.0):
    warp = (0.95 * np.sin(u * 2.1 + v * 1.6 + 0.5) + 0.55 * np.sin(u * 4.9 - v * 2.7 + 2.1) +
            0.30 * np.sin(u * 1.3 + v * 0.9 + 1.4))
    g1 = 0.5 + 0.5 * np.sin(v * 78.0 + warp * 4.6 + 0.3)
    g2 = 0.5 + 0.5 * np.sin(v * 240.0 + warp * 10.5 + 1.1)
    broad = 0.5 + 0.5 * np.sin(v * 17.0 + warp * 1.9 + 0.9)
    mod = 0.72 + 0.28 * np.sin(u * 3.3 + v * 21.0 + warp)
    fig = np.clip(0.46 * broad + 0.38 * g1 + 0.16 * fine * g2, 0.0, 1.0)
    fig = 0.24 + 0.56 * (fig ** 1.3) * mod + 0.10 * (1.0 - mod)
    alb = EBONY_DARK[None, :] + (EBONY_LIGHT - EBONY_DARK)[None, :] * fig[:, None]
    alb *= (0.92 + 0.10 * fine * g2)[:, None]
    return alb, fig, g2


# ---- case / keybed / front rail (ebony lacquer) ----
mc = (mat_hit == M_CASE) | (mat_hit == M_SIDE)
if np.any(mc):
    pw_ = P[mc]; nw_ = N[mc]
    is_top = nw_[:, 1] > 0.7
    is_rim = is_top & (np.abs(pw_[:, 1] - HH) < 0.01)
    is_front_rim = is_top & ~is_rim & (pw_[:, 2] > DI - 1e-4)
    is_keybed = is_top & ~is_rim & ~is_front_rim
    is_back_in = nw_[:, 2] > 0.7
    is_front_in = (nw_[:, 2] < -0.7) & (pw_[:, 2] < DI + 1e-3)
    is_belly = (mat_hit[mc] == M_SIDE)
    is_front_out = (nw_[:, 2] < -0.7) & ~is_front_in & ~is_belly
    is_left_in = (nw_[:, 0] > 0.7) & (pw_[:, 0] > -WI - 1e-3)
    is_right_in = (nw_[:, 0] < -0.7) & (pw_[:, 0] < WI + 1e-3)
    is_left_out = (nw_[:, 0] > 0.7) & ~is_left_in
    is_right_out = (nw_[:, 0] < -0.7) & ~is_right_in
    use_z_as_v = is_left_in | is_right_in | is_left_out | is_right_out
    u = np.where(use_z_as_v, pw_[:, 0] * 0.0 + pw_[:, 2], pw_[:, 0])   # grain runs horizontally
    v = np.where(use_z_as_v, pw_[:, 1], np.where(is_top, pw_[:, 2], pw_[:, 1]))
    alb_w, fig, g2 = ebony_wood(u, v)
    face_tone = np.ones(len(pw_))
    face_tone = np.where(is_rim, 1.15, face_tone)
    face_tone = np.where(is_front_rim, 1.10, face_tone)
    face_tone = np.where(is_back_in, 0.85, face_tone)
    face_tone = np.where(is_left_in, 0.78, face_tone)
    face_tone = np.where(is_right_in, 0.60, face_tone)
    face_tone = np.where(is_front_in, 0.80, face_tone)
    face_tone = np.where(is_front_out, 1.00, face_tone)
    face_tone = np.where(is_left_out, 0.82, face_tone)
    face_tone = np.where(is_right_out, 1.05, face_tone)
    face_tone = np.where(is_keybed, 0.85, face_tone)
    face_tone = np.where(is_belly, 0.70, face_tone)
    alb_w *= face_tone[:, None]

    y01 = np.clip(pw_[:, 1] / HH, 0.0, 1.0)
    aow = np.ones(len(pw_))
    aow = np.where(is_keybed, 0.50, aow)
    aow = np.where(is_belly, 0.55 + 0.30 * np.clip((pw_[:, 1] - BED_Y) / (HK - BED_Y), 0.0, 1.0), aow)
    aow = np.where(is_back_in, (0.30 + 0.66 * y01 ** 1.25) * (0.55 + 0.45 * np.clip((pw_[:, 0] + WI) / 0.14, 0.0, 1.0)), aow)
    aow = np.where(is_left_in, (0.30 + 0.62 * y01) * (0.55 + 0.45 * np.clip((pw_[:, 2] + DI) / 0.14, 0.0, 1.0)), aow)
    aow = np.where(is_right_in, (0.28 + 0.60 * y01), aow)
    aow = np.where(is_front_in, (0.42 + 0.45 * np.clip((pw_[:, 1] / HK), 0.0, 1.0)), aow)
    aow = np.where(is_front_out, 0.70 + 0.30 * (1.0 - sstep(HK - 0.09, HK, pw_[:, 1])), aow)
    edge_d = np.maximum(WI - np.abs(pw_[:, 0]), -DI - 0.0 + pw_[:, 2])
    edge_d = np.where(is_rim & (pw_[:, 2] <= -DI + 0.02), np.minimum(WI - np.abs(pw_[:, 0]), pw_[:, 2] + DI), edge_d)
    aow = np.where(is_rim, 1.0 - 0.26 * (1.0 - sstep(0.0, 0.020, edge_d)), aow)
    ao[mc] = aow

    albedo[mc] = alb_w
    rough[mc] = 0.11 + 0.12 * (1.0 - fig)
    metallic[mc] = 0.0
    spec_extra[mc] = np.where(is_top | is_front_out | is_right_out, 1.45, 0.42)

    tv = np.where(use_z_as_v[:, None], np.array([[0.0, 1.0, 0.0]]), np.array([[0.0, 0.0, 1.0]]))
    N[mc] = normalize(nw_ + tv * (0.05 * (g2 - 0.5))[:, None])

    # brass inlay border on the case rim top (HH) + thin brass edge line on the front rail
    axp = np.abs(pw_[:, 0]); azp = np.abs(pw_[:, 2])
    inlay = is_rim & (((axp > WO - 0.040) & (axp < WO - 0.026)) | ((azp > DO - 0.040) & (azp < DO - 0.026) & (axp > WI))) & ~((azp > -DI + 0.022) & (azp < -DI + 0.036) & (axp < WI - 0.02))
    if np.any(inlay):
        idx = np.flatnonzero(mc)[inlay]
        albedo[idx] = (0.86, 0.62, 0.25)
        metallic[idx] = 1.0
        rough[idx] = 0.19
        ao[idx] = 1.0

# ---- lid (inner face polished ebony + brass inlay + hinge band) ----
ml = mat_hit == M_LID
if np.any(ml):
    rel = P[ml] - HINGE
    s2 = rel @ E2
    e3n = N[ml] @ E3
    is_inner = e3n > 0.7
    is_edge = ~is_inner & (np.abs(e3n) < 0.7)
    alb_l, fig_l, g2_l = ebony_wood(P[ml, 0] * 0.9 + 0.3 * s2, s2, fine=0.55)
    alb_l *= 1.35
    rough_l = 0.085 + 0.09 * (1.0 - fig_l)
    ao_l = 0.78 + 0.22 * sstep(0.0, 0.30, s2)
    # slight warm falloff toward the top of the lid
    alb_l *= (1.0 - 0.22 * sstep(0.45, LID_LEN, s2))[:, None]

    # hinge band along the bottom of the inner face
    hinge_band = is_inner & (s2 < 0.030 + 0.012 * (1.0 - sstep(0.0, 0.02, np.abs(P[ml, 0]))))
    # rectangular brass inlay border (main) + thin inner companion line
    bx = np.abs(P[ml, 0]); b2 = s2
    in_x = (bx > WO - 0.058) & (bx < WO - 0.042) & (b2 > 0.062) & (b2 < LID_LEN - 0.050)
    in_2 = (((b2 > 0.062) & (b2 < 0.076)) | ((b2 > LID_LEN - 0.064) & (b2 < LID_LEN - 0.050))) & (bx < WO - 0.042)
    thin_x = (bx > WO - 0.090) & (bx < WO - 0.083) & (b2 > 0.096) & (b2 < LID_LEN - 0.086)
    thin_2 = (((b2 > 0.096) & (b2 < 0.103)) | ((b2 > LID_LEN - 0.103) & (b2 < LID_LEN - 0.082))) & (bx < WO - 0.083)
    # central oval marquetry medallion: lighter satin field, brass ring + inner lozenge
    ovx = P[ml, 0] / 0.285; ovy = (s2 - 0.415) / 0.170
    er = np.sqrt(ovx * ovx + ovy * ovy)
    oval_field = is_inner & (er < 0.94) & ~hinge_band
    oval_ring = is_inner & (np.abs(er - 1.0) < 0.050) & ~hinge_band
    loz = np.abs(ovx) * 1.15 + np.abs(ovy)
    loz_ring = is_inner & (np.abs(loz - 0.36) < 0.045) & (er < 0.94)
    loz_dot = is_inner & (loz < 0.10)
    alb_l = np.where(oval_field[:, None], alb_l * 1.55 + np.array([0.016, 0.009, 0.004])[None, :], alb_l)
    rough_l = np.where(oval_field, rough_l * 0.75, rough_l)
    inlay_l = is_inner & (in_x | in_2 | thin_x | thin_2 | oval_ring | loz_ring | loz_dot) & ~hinge_band
    brass_l = is_inner & (hinge_band | inlay_l)

    albedo[ml] = alb_l
    rough[ml] = rough_l
    metallic[ml] = 0.0
    spec_extra[ml] = np.where(is_inner, 2.0, 0.55)
    ao[ml] = ao_l
    if np.any(brass_l):
        idx = np.flatnonzero(ml)[brass_l]
        albedo[idx] = (0.87, 0.63, 0.25)
        metallic[idx] = 1.0
        rough[idx] = 0.20
    if np.any(is_edge):
        idx = np.flatnonzero(ml)[is_edge]
        albedo[idx] *= 1.1
        spec_extra[idx] = 0.42

# ---- resonator boxes (mahogany) ----
mr = mat_hit == M_RES
if np.any(mr):
    pr = P[mr]; nr = N[mr]; ar = aux_hit[mr]
    ix = np.clip(np.rint(ar).astype(np.int64), 0, 200)
    cx = np.where(ix < 100, NAT_X[np.clip(ix, 0, N_NAT - 1)], SHARP_X[np.clip(ix - 100, 0, N_SH - 1)])
    lx = pr[:, 0] - cx
    u = pr[:, 2] + np.where(ix < 100, NAT_X[np.clip(ix, 0, N_NAT - 1)], 0.0) * 0.3
    v = lx + ix * 0.137
    warp = 0.7 * np.sin(u * 3.1 + v * 2.3 + ix * 0.7) + 0.35 * np.sin(u * 7.3 - v * 5.1 + 1.3)
    g1 = 0.5 + 0.5 * np.sin(v * 150.0 + warp * 5.0)
    g2 = 0.5 + 0.5 * np.sin(v * 430.0 + warp * 8.0 + 0.8)
    broad = 0.5 + 0.5 * np.sin(u * 9.0 + v * 23.0 + warp * 1.7)
    fig = np.clip(0.36 * broad + 0.44 * g1 + 0.20 * g2, 0.0, 1.0)
    dark = np.array([0.055, 0.018, 0.008]); light = np.array([0.30, 0.105, 0.040])
    alb_r = dark[None, :] + (light - dark)[None, :] * (fig ** 1.05)[:, None]
    is_rt = nr[:, 1] > 0.7
    is_rf = nr[:, 2] > 0.7
    alb_r *= np.where(is_rt, 1.00, np.where(is_rf, 0.92, 0.78))[:, None]
    albedo[mr] = alb_r
    rough[mr] = 0.27 + 0.15 * (1.0 - fig)
    spec_extra[mr] = 0.36
    # AO: top faces are shaded by the overhanging plate above them
    ao_r = np.where(is_rt, 0.62, 0.84)
    ao_r *= 0.68 + 0.32 * np.clip((pr[:, 1] - BED_Y) / 0.12, 0.0, 1.0)
    ao[mr] = ao_r

# ---- steel bars ----
mb = mat_hit == M_BAR
if np.any(mb):
    pb_ = P[mb]; nb_ = N[mb].copy()
    ib = np.clip(np.rint(aux_hit[mb]).astype(np.int64), 0, 200)
    is_nat = ib < 100
    inat = np.clip(ib, 0, N_NAT - 1); ish = np.clip(ib - 100, 0, N_SH - 1)
    tx = np.where(is_nat, NAT_X[inat], SHARP_X[ish])
    hw = np.where(is_nat, NAT_W * 0.5, SH_W * 0.5)
    hsh = hash2(ib.astype(np.float64), np.full(len(ib), 3.0), 5.0)
    alb_t = np.array([0.58, 0.63, 0.72])[None, :] * (0.60 + 0.48 * hsh)[:, None]
    # warm temper tint toward the free tip
    frac = np.clip(1.0 - (pb_[:, 2] - BAR_BACK) / np.where(is_nat, nat_tip[inat] - BAR_BACK, sh_tip[ish] - BAR_BACK + 0.004), 0.0, 1.0)
    alb_t = alb_t * (1.0 - 0.12 * frac[:, None]) + np.array([0.88, 0.74, 0.48])[None, :] * (0.10 * frac[:, None])
    # longitudinal brushed streaks
    streak = 0.5 + 0.5 * np.sin((pb_[:, 0] - tx) * 1500.0 + ib * 1.7)
    alb_t *= (0.95 + 0.09 * streak)[:, None] * (0.86 + 0.20 * frac)[:, None]
    albedo[mb] = alb_t
    rough[mb] = 0.045 + 0.08 * hsh
    # tiny per-bar tilt so each plate catches the light differently
    hx2 = hash2(ib.astype(np.float64), np.full(len(ib), 11.0), 6.0)
    hx3 = hash2(ib.astype(np.float64), np.full(len(ib), 17.0), 7.0)
    nb_[:, 0] += (hx2 - 0.5) * 0.10
    nb_[:, 2] += (hx3 - 0.5) * 0.08
    N[mb] = normalize(nb_)
    ao[mb] = 0.96

# ---- brass parts (rails, brackets, posts, straps, rod, ferrules) ----
mbr = mat_hit == M_BRASS
if np.any(mbr):
    brush = 0.5 + 0.5 * np.sin(px[mbr] * 34.0 + py[mbr] * 820.0 + 0.7 * np.sin(pz[mbr] * 25.0))
    albedo[mbr] *= (0.92 + 0.11 * brush)[:, None]
    rough[mbr] = 0.16 + 0.06 * brush
    ao[mbr] = np.where(N[mbr, 1] < -0.4, 0.74, 0.88 + 0.12 * sstep(0.0, 0.10, py[mbr] - BED_Y))

# ---- engraved brass maker's plaque ----
mp = mat_hit == M_PLAQUE
if np.any(mp):
    pp = P[mp]; np_ = N[mp].copy()
    pcx = 0.5 * (PLQ_X0 + PLQ_X1); pcy = 0.5 * (PLQ_Y0 + PLQ_Y1)
    hx_ = 0.5 * (PLQ_X1 - PLQ_X0); hy_ = 0.5 * (PLQ_Y1 - PLQ_Y0)
    lx = (pp[:, 0] - pcx) / hx_; ly = (pp[:, 1] - pcy) / hy_
    brush = 0.5 + 0.5 * np.sin(pp[:, 1] * 900.0 + 0.7 * np.sin(pp[:, 0] * 30.0))
    alb_p = np.array([0.90, 0.65, 0.26])[None, :] * (0.90 + 0.12 * brush)[:, None]
    # raised polished rim bevel (slight normal tilt near the edges)
    is_front = np_[:, 2] > 0.7
    edge_x = np.clip((np.abs(lx) - 0.90) / 0.10, 0.0, 1.0)
    edge_y = np.clip((np.abs(ly) - 0.86) / 0.14, 0.0, 1.0)
    np_[:, 0] = np.where(is_front, np_[:, 0] + np.sign(lx) * edge_x * 0.55, np_[:, 0])
    np_[:, 1] = np.where(is_front, np_[:, 1] + np.sign(ly) * edge_y * 0.55, np_[:, 1])
    border = np.abs(np.maximum(np.abs(lx), np.abs(ly)) - 0.86) < 0.035
    # central lozenge emblem
    lzx = lx / 0.20; lzy = ly / 0.50
    loz_m = np.abs(lzx) + np.abs(lzy)
    emb = (np.abs(loz_m - 0.62) < 0.10) | (loz_m < 0.24)
    # engraved "lettering" strokes either side of the emblem
    side = (np.abs(lx) > 0.44) & (np.abs(lx) < 0.86)
    letters = np.zeros(len(pp), dtype=bool)
    for row_y in (-0.34, 0.34):
        row = side & (np.abs(ly - row_y) < 0.085)
        strokes = np.sin((np.abs(lx) - 0.44) * 95.0) > 0.15
        letters |= row & strokes & (np.abs(lx) < 0.83 - 0.05 * (row_y > 0))
    engr = is_front & (border | emb | letters)
    # corner rivets
    for rx_ in (-0.93, 0.93):
        for ry_ in (-0.82, 0.82):
            dr = np.sqrt((lx - rx_) ** 2 + ((ly - ry_) * hy_ / hx_) ** 2)
            alb_p = np.where((dr < 0.050)[:, None], np.array([0.98, 0.80, 0.42])[None, :], alb_p)
            engr &= ~(dr < 0.070)
    alb_p[engr] = alb_p[engr] * 0.28 + np.array([0.05, 0.032, 0.014])[None, :]
    albedo[mp] = alb_p
    rough[mp] = np.where(engr, 0.42, 0.17 + 0.05 * brush)
    ao[mp] = 0.86 + 0.14 * np.clip((pp[:, 2] - DO) / 0.007, 0.0, 1.0)
    N[mp] = normalize(np_)

# ---- screws on the plates ----
ms = mat_hit == M_SCREW
if np.any(ms):
    ps_ = P[ms]; ns_ = N[ms]
    d2 = (ps_[:, 0:1] - SCREW_X[None, :]) ** 2 + (ps_[:, 2:3] - SCREW_Z[None, :]) ** 2
    idx = np.argmin(d2, axis=1)
    lx = ps_[:, 0] - SCREW_X[idx]; lz = ps_[:, 2] - SCREW_Z[idx]
    ang_s = np.array([0.55, -0.35, 0.95, 0.20, 0.75])[idx % 5]
    s_ = lx * np.cos(ang_s) + lz * np.sin(ang_s)
    top = ns_[:, 1] > 0.5
    slot = top & (np.abs(s_) < 0.0016)
    rr = np.sqrt(lx * lx + lz * lz) / SCREW_R
    alb_s = np.array([0.88, 0.64, 0.26])[None, :] * (0.90 + 0.14 * np.cos(rr * 3.0))[:, None]
    alb_s[slot] = (0.045, 0.035, 0.025)
    albedo[ms] = alb_s
    rough[ms] = np.where(slot, 0.5, 0.20)
    ao[ms] = 0.95

# ---- hammer felt ----
mf = mat_hit == M_FELT_H
if np.any(mf):
    pf = P[mf]; af = np.clip(np.rint(aux_hit[mf]).astype(np.int64), 0, N_NAT - 1)
    hsh = hash2(af.astype(np.float64), np.full(len(af), 7.0), 8.0)
    felt_n = (0.5 + 0.5 * np.sin(pf[:, 0] * 880.0 + pf[:, 1] * 640.0 + af) * np.sin(pf[:, 2] * 760.0 + pf[:, 1] * 410.0))
    fib = 0.5 + 0.5 * np.sin((pf[:, 0] - NAT_X[af]) * 1200.0 + pf[:, 2] * 2400.0 + af * 2.1)
    tone = np.array([0.54, 0.385, 0.20])[None, :] * (0.86 + 0.20 * hsh)[:, None] * (0.82 + 0.10 * hsh)[:, None]
    albedo[mf] = tone * (0.86 + 0.16 * felt_n + 0.06 * fib)[:, None]
    rough[mf] = 0.90 + 0.06 * felt_n
    ao[mf] = 0.72 + 0.28 * np.clip((pf[:, 1] - (HAM_Y - 0.020)) / 0.036, 0.0, 1.0)

# ---- damper felt (burgundy) ----
md = mat_hit == M_FELT_D
if np.any(md):
    pd_ = P[md]
    fn = 0.5 + 0.5 * np.sin(pd_[:, 0] * 760.0 + pd_[:, 1] * 900.0) * np.sin(pd_[:, 2] * 820.0 + 1.2)
    albedo[md] = np.array([0.27, 0.036, 0.042])[None, :] * (0.86 + 0.22 * fn)[:, None]
    rough[md] = 0.92 + 0.05 * fn
    ao[md] = 0.78 + 0.22 * np.clip((pd_[:, 1] - (SH_YB + SH_TH)) / 0.022, 0.0, 1.0)

# ---- maple shanks ----
mk = mat_hit == M_SHANK
if np.any(mk):
    pk = P[mk]
    gr = 0.5 + 0.5 * np.sin(pk[:, 0] * 2100.0 + pk[:, 2] * 60.0)
    albedo[mk] = np.array([0.42, 0.25, 0.095])[None, :] * (0.88 + 0.14 * gr)[:, None]
    rough[mk] = 0.34 + 0.08 * gr
    ao[mk] = 0.85

# ---- ivory keys ----
mi = mat_hit == M_IVORY
if np.any(mi):
    pi_ = P[mi]; ni_ = N[mi].copy()
    ik = aux_hit[mi]
    cx = NAT_X[np.clip(np.rint(ik).astype(np.int64), 0, N_NAT - 1)]
    lx = (pi_[:, 0] - cx) / (KEY_W * 0.5)
    is_top = ni_[:, 1] > 0.7
    is_front = ni_[:, 2] > 0.7
    grain = 0.5 + 0.5 * np.sin(pi_[:, 2] * 60.0 + lx * 3.0 + ik * 1.3) * np.sin(lx * 9.0 + ik)
    alb_i = np.array([0.80, 0.715, 0.545])[None, :] * (0.94 + 0.07 * grain + 0.04 * (hash2(ik, ik * 0.0 + 2.0, 4.0) - 0.5))[:, None]
    # rounded nose + side bevel
    nose = np.clip((pi_[:, 2] - (KEY_Z1 - 0.016)) / 0.016, 0.0, 1.0)
    edge = np.clip((np.abs(lx) - 0.86) / 0.14, 0.0, 1.0)
    ni_[:, 2] = np.where(is_top, ni_[:, 2] + nose * 0.55, ni_[:, 2])
    ni_[:, 0] = np.where(is_top, ni_[:, 0] + np.sign(lx) * edge * 0.55, ni_[:, 0])
    N[mi] = normalize(ni_)
    # gap occlusion between neighboring keys
    aoi = 0.66 + 0.34 * sstep(0.985, 0.80, np.abs(lx))
    aoi = np.where(is_top, aoi, 0.95)
    # shadow cast by the ebony sharp above (front part of the white key)
    sh = np.zeros(len(pi_))
    for j, ii in enumerate(SHARP_AFTER):
        sxk = SHARP_X[j]
        m_j = (np.abs(pi_[:, 0] - sxk) < SH_W_K * 0.5 + 0.010) & (pi_[:, 2] < SH_Z1 + 0.012)
        sh = np.maximum(sh, np.where(m_j, 1.0, 0.0))
    aoi = np.where(is_top, aoi * (1.0 - 0.62 * sh), aoi)
    albedo[mi] = alb_i
    rough[mi] = 0.22 + 0.08 * grain
    ao[mi] = aoi

# ---- ebony sharps ----
me = mat_hit == M_EBONY
if np.any(me):
    pe = P[me]; ne = N[me].copy()
    cx = SHARP_X[np.clip(np.rint(aux_hit[me]).astype(np.int64), 0, N_SH - 1)]
    lx = (pe[:, 0] - cx) / (SH_W_K * 0.5)
    is_top = ne[:, 1] > 0.7
    nose = np.clip((pe[:, 2] - (SH_Z1 - 0.014)) / 0.014, 0.0, 1.0)
    edge = np.clip((np.abs(lx) - 0.82) / 0.18, 0.0, 1.0)
    ne[:, 2] = np.where(is_top, ne[:, 2] + nose * 0.65, ne[:, 2])
    ne[:, 0] = np.where(is_top, ne[:, 0] + np.sign(lx) * edge * 0.65, ne[:, 0])
    N[me] = normalize(ne)
    albedo[me] = np.array([0.017, 0.014, 0.012])[None, :] * (0.9 + 0.3 * (hash2(np.clip(np.rint(aux_hit[me]), 0, N_SH - 1), np.zeros(len(pe)), 3.0) - 0.5))[:, None]
    rough[me] = 0.085
    ao[me] = np.where(is_top, 0.95, 0.75)

# ---- bedplate ----
mbed = mat_hit == M_BED
if np.any(mbed):
    xb, yb, zb = px[mbed], py[mbed], pz[mbed]
    brush = 0.5 + 0.5 * np.sin(zb * 320.0 + 1.6 * np.sin(xb * 33.0 + zb * 17.0))
    albedo[mbed] = np.array([0.48, 0.33, 0.12])[None, :] * (0.82 + 0.20 * brush)[:, None]
    rough[mbed] = 0.24 + 0.07 * brush
    near_box = np.zeros(len(xb))
    for i in range(N_NAT):
        dd = np.abs(xb - NAT_X[i])
        near_box = np.maximum(near_box, sstep(RES_W_N * 0.5 + 0.020, RES_W_N * 0.5, dd))
    ao[mbed] = np.clip(1.0 - 0.45 * near_box, 0.30, 1.0)

# ---- lighting ----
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
# warm wood-bounce fill inside the cavity for metals
bounce = np.clip(0.5 - 0.5 * N[:, 1], 0.0, 1.0) * np.clip((HH - py) / HH, 0.0, 1.0) * np.clip(1.0 - np.sqrt(px * px + pz * pz) / 0.72, 0.0, 1.0)
bounce_col = np.array([0.22, 0.095, 0.036])
spec_env += (bounce * metallic)[:, None] * bounce_col[None, :] * 0.60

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

# subtle four-point glints on the brightest steel highlights (left side only)
lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
glint = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dgl = ImageDraw.Draw(glint)
cand = []
for gy0 in range(140, 600, 64):
    for gx0 in range(60, 500, 64):
        if gx0 + 64 > WR or gy0 + 64 > HR:
            continue
        sub = lum[gy0 * SS: (gy0 + 64) * SS, gx0 * SS: (gx0 + 64) * SS]
        k = int(np.argmax(sub))
        v = float(sub.ravel()[k])
        if v > 0.72:
            yy_, xx_ = divmod(k, sub.shape[1])
            cand.append((v, (gx0 * SS) + xx_, (gy0 * SS) + yy_))
cand.sort(reverse=True)
for v, cx_, cy_ in cand[:7]:
    length = (10.0 + 16.0 * (v - 0.72) / 0.28) * SS
    wdt = max(1, int(round(0.9 * SS)))
    a = int(150 + 80 * (v - 0.72) / 0.28)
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

asset_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
os.makedirs(asset_dir, exist_ok=True)
png_path = os.path.join(asset_dir, "celesta_hero.png")
jpg_path = os.path.join(asset_dir, "celesta_hero.jpg")
rgba_path = os.path.join(asset_dir, "celesta_hero.rgba")
out.save(png_path)
out.save(jpg_path, quality=94, subsampling=0, optimize=True)
# raw 1040x660 RGBA (alpha 255) derived from the saved JPG, matching the other heroes
small = Image.open(jpg_path).convert("RGB").resize((W, H), Image.LANCZOS)
raw = np.dstack([np.asarray(small), np.full((H, W), 255, dtype=np.uint8)]).astype(np.uint8)
raw.tofile(rgba_path)
print("wrote", png_path, out.size, "and", rgba_path, raw.shape)
