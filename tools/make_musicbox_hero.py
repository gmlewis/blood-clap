#!/usr/bin/env python3
"""Ray-traced hero image for the Music Box plugin UI (numpy + Pillow).

Renders an open walnut/mahogany music box interior: brass comb with graduated
steel tines, pinned brass cylinder, brass gear, bearing pedestal and a brass
butterfly winding key on the front wall.  Outputs (same convention as the
Gong/Chimes/Handbell heroes):
  assets/musicbox_hero.png   2080x1320 RGB (2x)
  assets/musicbox_hero.jpg   2080x1320 RGB, quality 94, 4:4:4
  assets/musicbox_hero.rgba  1040x660 raw RGBA (LANCZOS downscale of the JPG,
                             alpha = 255) for the Linux pkg/ui hero texture
"""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

W, H = 1040, 660
SS = 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 292.0, 330.0, 1400.0
rng = np.random.default_rng(20261229)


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
CAM = np.array([1.08, 2.70, 3.02], dtype=np.float64)
TGT = np.array([-0.065, 0.105, -0.02], dtype=np.float64)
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


def add_tube_x(x0, x1, cy, cz, r_in, r_out, mat):
    """Extruded annulus along x (gear wheel rim)."""
    C = (0.5 * (x0 + x1), cy, cz)
    R = math.hypot(0.5 * (x1 - x0), r_out)
    sl = roi_sphere(C, R, 1.08)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    oy, oz = CAM[1] - cy, CAM[2] - cz
    A = dy * dy + dz * dz
    As = np.where(A > 1e-14, A, 1.0)
    B = oy * dy + oz * dz
    ddx = np.where(np.abs(dx) < 1e-12, 1e-12, dx)

    def roots(r):
        disc = B * B - A * (oy * oy + oz * oz - r * r)
        sq = np.sqrt(np.maximum(disc, 0.0))
        return disc, (-B - sq) / As, (-B + sq) / As

    disc_o, to1, _ = roots(r_out)
    xh1 = CAM[0] + to1 * dx
    ok = (disc_o > 0.0) & (A > 1e-14) & (to1 > 1e-3) & (xh1 >= x0) & (xh1 <= x1)
    t1 = np.where(ok, to1, -1.0)
    inv = 1.0 / r_out
    update_hit(sl, t1, np.zeros_like(t1), (oy + t1 * dy) * inv, (oz + t1 * dz) * inv, mat)

    # inner cylindrical wall (visible through the hole: exit root)
    disc_i, _, ti2 = roots(r_in)
    xh2 = CAM[0] + ti2 * dx
    ok = (disc_i > 0.0) & (A > 1e-14) & (ti2 > 1e-3) & (xh2 >= x0) & (xh2 <= x1)
    t2 = np.where(ok, ti2, -1.0)
    inv = -1.0 / r_in
    update_hit(sl, t2, np.zeros_like(t2), (oy + t2 * dy) * inv, (oz + t2 * dz) * inv, mat)

    # end caps (annulus faces)
    for xv, nv in ((x0, -1.0), (x1, 1.0)):
        tc = (xv - CAM[0]) / ddx
        py = oy + tc * dy; pz = oz + tc * dz
        rr = py * py + pz * pz
        ok = (tc > 1e-3) & (rr >= r_in * r_in) & (rr <= r_out * r_out)
        tc = np.where(ok, tc, -1.0)
        update_hit(sl, tc, np.full_like(tc, nv), np.zeros_like(tc), np.zeros_like(tc), mat)


def add_ellipsoid(C, radii, mat):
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
    update_hit(sl, t, nx / nn, ny / nn, nz / nn, mat)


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
M_WOOD, M_BED, M_CYL, M_GEAR, M_BAR, M_TINE, M_SCREW, M_SUPPORT, M_KEY, M_COLLAR = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10

# ---- box geometry ----
WI, DI = 0.56, 0.44          # inner cavity half extents (x, z)
TW = 0.065                   # wall thickness
WO, DO = WI + TW, DI + TW
HH = 0.48                    # rim height
YBOT = -0.14
BED_Y = 0.031

# cavity planes
add_plane(1, 0.0, 0, -WI, WI, 2, -DI, DI, 1.0, M_WOOD)                      # floor (under bedplate)
add_plane(2, -DI, 0, -WI, WI, 1, 0.0, HH, 1.0, M_WOOD)                      # back inner wall
add_plane(2, DI, 0, -WI, WI, 1, 0.0, HH, -1.0, M_WOOD)                      # front inner wall
add_plane(0, -WI, 2, -DI, DI, 1, 0.0, HH, 1.0, M_WOOD)                      # left inner wall
add_plane(0, WI, 2, -DI, DI, 1, 0.0, HH, -1.0, M_WOOD)                      # right inner wall
# rim top (outer rect minus inner rect)
yy_g = (np.arange(HR) + 0.5) / SS
xx_g = (np.arange(WR) + 0.5) / SS
Xg, Yg = np.meshgrid(xx_g, yy_g)
rim_t = (HH - CAM[1]) / np.where(np.abs(DY) < 1e-12, 1e-12, DY)
rx_g = CAM[0] + rim_t * DX
rz_g = CAM[2] + rim_t * DZ
rim_extra = (np.abs(rx_g) <= WO) & (np.abs(rz_g) <= DO) & ((np.abs(rx_g) >= WI) | (np.abs(rz_g) >= DI))
add_full(rim_t, 0.0, 1.0, 0.0, M_WOOD, extra=rim_extra)
# outer faces
add_plane(2, DO, 0, -WO, WO, 1, YBOT, HH, 1.0, M_WOOD)                     # outer front
add_plane(0, -WO, 2, -DO, DO, 1, YBOT, HH, -1.0, M_WOOD)                    # outer left
add_plane(0, WO, 2, -DO, DO, 1, YBOT, HH, 1.0, M_WOOD)                     # outer right

# brass bedplate
add_plane(1, BED_Y, 0, -(WI - 0.01), WI - 0.01, 2, -(DI - 0.01), DI - 0.01, 1.0, M_BED)

# ---- pinned cylinder ----
CYL_X0, CYL_X1 = -0.45, 0.45
CYL_Y, CYL_Z, CYL_R = 0.235, 0.075, 0.16
add_cyl(0, CYL_X0, CYL_X1, CYL_Y, CYL_Z, CYL_R, M_CYL, cap_lo=True, cap_hi=True)

# ---- bearing collar + pedestal (left end) ----
add_cyl(0, -0.555, -0.445, CYL_Y, CYL_Z, 0.062, M_COLLAR, cap_lo=True, cap_hi=True)
add_sdf((-0.505, 0.112, CYL_Z), 0.12,
        lambda px, py, pz: sd_rbox(px, py, pz, (-0.505, 0.112, CYL_Z), (0.052, 0.082, 0.074), 0.010),
        M_SUPPORT, steps=44)

# ---- gear on the right end of the cylinder ----
GEAR_X = 0.482
GEAR_X0, GEAR_X1 = GEAR_X - 0.012, GEAR_X + 0.012
GEAR_RIN, GEAR_ROUT = 0.112, 0.164
GEAR_TOOTH_R = 0.193
N_TEETH = 30
add_cyl(0, 0.44, 0.514, CYL_Y, CYL_Z, 0.050, M_GEAR, cap_lo=False, cap_hi=True)
add_tube_x(GEAR_X0, GEAR_X1, CYL_Y, CYL_Z, GEAR_RIN, GEAR_ROUT, M_GEAR)
for k in range(N_TEETH):
    ang = 2.0 * math.pi * k / N_TEETH
    er = np.array([0.0, math.cos(ang), math.sin(ang)])
    et = np.array([0.0, -math.sin(ang), math.cos(ang)])
    ex = np.array([1.0, 0.0, 0.0])
    add_local_box((GEAR_X, CYL_Y, CYL_Z), ex, er, et,
                  (-0.011, 0.011), (GEAR_ROUT - 0.004, GEAR_TOOTH_R), (-0.0115, 0.0115), M_GEAR)
for k in range(5):
    ang = 2.0 * math.pi * (k + 0.5) / 5.0
    er = np.array([0.0, math.cos(ang), math.sin(ang)])
    et = np.array([0.0, -math.sin(ang), math.cos(ang)])
    ex = np.array([1.0, 0.0, 0.0])
    add_local_box((GEAR_X, CYL_Y, CYL_Z), ex, er, et,
                  (-0.009, 0.009), (0.044, GEAR_RIN + 0.004), (-0.015, 0.015), M_GEAR)

# ---- comb: brass base bar + steel tines ----
BAR_C = (0.0, 0.401, -0.300)
BAR_H = (0.455, 0.032, 0.052)
add_sdf(BAR_C, 0.47,
        lambda px, py, pz: sd_rbox(px, py, pz, BAR_C, BAR_H, 0.011),
        M_BAR, steps=52, pad=1.06)

N_TINES = 24
TINE_X0, TINE_X1 = -0.425, 0.425
DX_T = (TINE_X1 - TINE_X0) / (N_TINES - 1)
TINE_W = 0.0295
TINE_TH = 0.011
TINE_Y = 0.425
TINE_ZBASE = -0.305
TIP_Z_LEFT, TIP_Z_RIGHT = 0.150, -0.070
tip_z = np.array([TIP_Z_LEFT + (TIP_Z_RIGHT - TIP_Z_LEFT) * (i / (N_TINES - 1)) ** 0.92 for i in range(N_TINES)])
tine_cx = np.array([TINE_X0 + i * DX_T for i in range(N_TINES)])
for i in range(N_TINES):
    z0 = float(tip_z[i])
    add_aabb((tine_cx[i] - TINE_W * 0.5, TINE_Y - TINE_TH * 0.5, z0),
             (tine_cx[i] + TINE_W * 0.5, TINE_Y + TINE_TH * 0.5, TINE_ZBASE), M_TINE, aux=float(i))

# comb support posts
for px_ in (-0.40, 0.40):
    add_sdf((px_, 0.200, -0.300), 0.19,
            lambda px, py, pz, px_=px_: sd_rbox(px, py, pz, (px_, 0.200, -0.300), (0.030, 0.169, 0.040), 0.007),
            M_SUPPORT, steps=40, pad=1.06)

# comb screws (heads on top of the bar)
SCREW_X = np.array([-0.41, -0.137, 0.137, 0.41])
SCREW_Z = -0.300
SCREW_TOP = 0.441
SCREW_R = 0.016
for sx_ in SCREW_X:
    add_cyl(1, 0.41, SCREW_TOP, float(sx_), SCREW_Z, SCREW_R, M_SCREW, cap_lo=False, cap_hi=True)

# ---- butterfly winding key on the front wall ----
KEY_X, KEY_Y = -0.215, 0.175
KEY_Z0 = DO
add_cyl(2, KEY_Z0 - 0.012, KEY_Z0 + 0.014, KEY_X, KEY_Y, 0.050, M_KEY, cap_lo=False, cap_hi=True)   # escutcheon plate
add_cyl(2, KEY_Z0, KEY_Z0 + 0.105, KEY_X, KEY_Y, 0.017, M_KEY, cap_lo=False, cap_hi=True)           # shaft
add_cyl(2, KEY_Z0 + 0.088, KEY_Z0 + 0.150, KEY_X, KEY_Y, 0.027, M_KEY, cap_lo=False, cap_hi=True)   # hub
add_ellipsoid((KEY_X - 0.060, KEY_Y, KEY_Z0 + 0.128), (0.050, 0.035, 0.013), M_KEY)
add_ellipsoid((KEY_X + 0.060, KEY_Y, KEY_Z0 + 0.128), (0.050, 0.035, 0.013), M_KEY)

# ---- background (linear HDR-ish, same family as the other heroes) ----
bg = np.zeros((HR, WR, 3))
gx = Xg; gy = Yg
bg[..., 0] = 0.003 + 0.004 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 1] = 0.006 + 0.009 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 2] = 0.015 + 0.026 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
right = np.clip((gx - 45.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.78 * right[..., None])
gd = np.sqrt(((gx - 285.0) * 0.85) ** 2 + ((gy - 315.0) * 0.68) ** 2)
glow1 = np.exp(-(gd / 215.0) ** 2) * 0.22
glow2 = np.exp(-(gd / 100.0) ** 2) * 0.25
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
    # warm soft-box window reflection (broad, for the large cylinder / wood)
    win = np.exp(-((rd[..., 0] + 0.30) / 0.24) ** 2 - ((rd[..., 1] - 0.46) / 0.20) ** 2) * np.clip(rd[..., 2] + 0.15, 0.0, 1.0)
    e += win[..., None] * np.array([1.25, 0.92, 0.55]) * 0.9
    # overhead/back soft-boxes (seen in reflections off tines, comb bar, cylinder top)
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
spec_extra = np.ones(len(P))            # per-material spec multiplier for nonmetals
tint_pin = np.zeros(len(P), dtype=bool)

for mid, base, met, rgh in [
    (M_BED, (0.78, 0.56, 0.23), 1.0, 0.24),
    (M_CYL, (0.90, 0.66, 0.27), 1.0, 0.15),
    (M_GEAR, (0.86, 0.60, 0.22), 1.0, 0.19),
    (M_BAR, (0.88, 0.62, 0.23), 1.0, 0.21),
    (M_TINE, (0.74, 0.77, 0.82), 1.0, 0.11),
    (M_SCREW, (0.84, 0.61, 0.24), 1.0, 0.23),
    (M_SUPPORT, (0.66, 0.46, 0.17), 1.0, 0.30),
    (M_KEY, (0.88, 0.62, 0.24), 1.0, 0.17),
    (M_COLLAR, (0.80, 0.58, 0.22), 1.0, 0.24),
]:
    m = mat_hit == mid
    albedo[m] = base; metallic[m] = met; rough[m] = rgh

# ---- wood ----
mw = mat_hit == M_WOOD
if np.any(mw):
    pw_ = P[mw]; nw_ = N[mw]
    is_top = nw_[:, 1] > 0.7
    is_floor = is_top & (np.abs(pw_[:, 0]) <= WI + 1e-6) & (np.abs(pw_[:, 2]) <= DI + 1e-6)
    is_rim = is_top & ~is_floor
    is_back = nw_[:, 2] > 0.7
    is_front_in = (nw_[:, 2] < -0.7) & (np.abs(pw_[:, 2]) < DI + 0.005)
    is_front_out = (nw_[:, 2] < -0.7) & ~is_front_in
    is_left_in = (nw_[:, 0] > 0.7) & (np.abs(pw_[:, 0]) < WI + 0.005)
    is_right_in = (nw_[:, 0] < -0.7) & (np.abs(pw_[:, 0]) < WI + 0.005)
    u = np.where(is_back | is_front_in | is_front_out | is_rim | is_floor, pw_[:, 0], pw_[:, 2])
    v = np.where(is_back | is_front_in | is_front_out | is_left_in | is_right_in, pw_[:, 1], pw_[:, 2])
    warp = (0.95 * np.sin(u * 2.1 + v * 1.6 + 0.5) + 0.55 * np.sin(u * 4.9 - v * 2.7 + 2.1) +
            0.30 * np.sin(u * 1.3 + v * 0.9 + 1.4))
    g1 = 0.5 + 0.5 * np.sin(v * 74.0 + warp * 4.8 + 0.3)
    g2 = 0.5 + 0.5 * np.sin(v * 235.0 + warp * 10.5 + 1.1)
    broad = 0.5 + 0.5 * np.sin(v * 18.0 + warp * 1.9 + 0.9)
    mod = 0.72 + 0.28 * np.sin(u * 3.3 + v * 21.0 + warp)
    fig = np.clip(0.34 * broad + 0.42 * g1 + 0.24 * g2, 0.0, 1.0)
    fig = 0.30 + 0.50 * (fig ** 1.1) * mod + 0.10 * (1.0 - mod)
    dark = np.array([0.040, 0.013, 0.006])
    light = np.array([0.185, 0.060, 0.022])
    alb_w = dark[None, :] + (light - dark)[None, :] * fig[:, None]
    alb_w *= (0.90 + 0.12 * g2)[:, None]
    # face-dependent tone
    face_tone = np.ones(len(pw_))
    face_tone = np.where(is_rim, 1.05, face_tone)
    face_tone = np.where(is_back, 0.92, face_tone)
    face_tone = np.where(is_left_in, 0.80, face_tone)
    face_tone = np.where(is_front_out, 0.90, face_tone)
    face_tone = np.where(is_floor, 0.75, face_tone)
    alb_w *= face_tone[:, None]
    alb_w = np.where(is_front_out[:, None], 0.72 * alb_w + 0.28 * np.array([0.105, 0.036, 0.014])[None, :], alb_w)

    y01 = np.clip(pw_[:, 1] / HH, 0.0, 1.0)
    aow = np.ones(len(pw_))
    aow = np.where(is_floor, 0.55, aow)
    aow = np.where(is_back, (0.42 + 0.58 * y01 ** 0.8) * (0.62 + 0.38 * np.clip((pw_[:, 0] + WI) / 0.16, 0.0, 1.0)), aow)
    aow = np.where(is_left_in, (0.36 + 0.52 * y01) * (0.62 + 0.38 * np.clip((pw_[:, 2] + DI) / 0.16, 0.0, 1.0)), aow)
    aow = np.where(is_right_in, (0.36 + 0.52 * y01), aow)
    aow = np.where(is_front_in, (0.36 + 0.45 * y01), aow)
    aow = np.where(is_front_out, 0.72 + 0.28 * (1.0 - sstep(HH - 0.10, HH, pw_[:, 1])), aow)
    aow = np.where(is_rim, 1.0 - 0.18 * sstep(WI + 0.012, WI, np.minimum(np.abs(pw_[:, 0]) - 0.0, 99.0)) * 0.0, aow)
    # soft bevel shadow where inner rim meets the cavity
    edge_d = np.maximum(WI - np.abs(pw_[:, 0]), DI - np.abs(pw_[:, 2]))
    aow = np.where(is_rim, 1.0 - 0.28 * (1.0 - sstep(0.0, 0.022, edge_d)), aow)
    ao[mw] = aow

    albedo[mw] = alb_w
    rough[mw] = 0.29 + 0.15 * (1.0 - fig)
    metallic[mw] = 0.0
    spec_extra[mw] = 0.30

    # grain normal perturbation (across-grain tangent)
    tv = np.where((is_back | is_front_in | is_front_out | is_left_in | is_right_in)[:, None],
                  np.array([[0.0, 1.0, 0.0]]), np.array([[0.0, 0.0, 1.0]]))
    N[mw] = normalize(nw_ + tv * (0.05 * (g2 - 0.5))[:, None])

    # brass inlay border on the rim top
    axp = np.abs(pw_[:, 0]); azp = np.abs(pw_[:, 2])
    inlay = is_rim & (((axp > WO - 0.036) & (axp < WO - 0.020) & (azp < DO - 0.020)) |
                      ((azp > DO - 0.036) & (azp < DO - 0.020) & (axp < WO - 0.020)))
    if np.any(inlay):
        idx = np.flatnonzero(mw)[inlay]
        albedo[idx] = (0.84, 0.60, 0.24)
        metallic[idx] = 1.0
        rough[idx] = 0.20
        ao[idx] = 1.0

# ---- bedplate ----
mb = mat_hit == M_BED
if np.any(mb):
    xb, yb, zb = px[mb], py[mb], pz[mb]
    brush = 0.5 + 0.5 * np.sin(zb * 300.0 + 1.6 * np.sin(xb * 33.0 + zb * 17.0))
    alb_b = np.array([0.78, 0.56, 0.23])[None, :] * (0.86 + 0.15 * brush)[:, None]
    edge = np.minimum(0.60 - np.abs(xb), 0.48 - np.abs(zb))
    alb_b *= (0.66 + 0.34 * np.clip(edge / 0.012, 0.0, 1.0))[:, None]
    # engraved inner border line
    ring = np.minimum(np.abs(edge - 0.045), 1.0)
    alb_b *= (1.0 - 0.30 * np.exp(-(ring / 0.0028) ** 2))[:, None]
    rough[mb] = 0.22 + 0.06 * brush

    L1 = np.array([-0.50, 0.62, 0.60])
    # cylinder shadow
    tp = ((CYL_Y - yb) * L1[1] + (CYL_Z - zb) * L1[2]) / (L1[1] ** 2 + L1[2] ** 2)
    yc = yb + L1[1] * tp; zc_ = zb + L1[2] * tp; xc = xb + L1[0] * tp
    dc = np.sqrt((yc - CYL_Y) ** 2 + (zc_ - CYL_Z) ** 2)
    sh_cyl = sstep(CYL_R + 0.045, CYL_R - 0.015, dc) * sstep(0.52, 0.44, np.abs(xc)) * (tp > 0.0)
    # comb bar shadow
    tb = (BAR_C[1] - yb) / L1[1]
    xb2 = xb + L1[0] * tb; zb2 = zb + L1[2] * tb
    sh_bar = sstep(0.478, 0.440, np.abs(xb2)) * sstep(-0.356, -0.326, zb2) * sstep(-0.244, -0.274, zb2)
    # tine shadows
    tt = (TINE_Y - yb) / L1[1]
    xt = xb + L1[0] * tt; zt = zb + L1[2] * tt
    sh_t = np.zeros(len(xb))
    hw = TINE_W * 0.5
    for i in range(N_TINES):
        z0 = float(tip_z[i])
        sh_i = (sstep(hw + 0.007, hw - 0.003, np.abs(xt - tine_cx[i])) *
                sstep(z0 - 0.006, z0 + 0.006, zt) * sstep(TINE_ZBASE + 0.020, TINE_ZBASE, zt))
        sh_t = np.maximum(sh_t, sh_i)
    ao[mb] = np.clip(1.0 - 0.66 * sh_cyl - 0.48 * sh_bar - 0.36 * sh_t, 0.16, 1.0)
    albedo[mb] = alb_b
    rough[mb] = np.clip(rough[mb], 0.16, 0.32)

# ---- pinned cylinder (pins as procedural bumps) ----
mc = mat_hit == M_CYL
if np.any(mc):
    pc_ = P[mc]; nc_ = N[mc].copy()
    side = np.abs(nc_[:, 0]) < 0.5
    theta = np.arctan2(pc_[:, 1] - CYL_Y, pc_[:, 2] - CYL_Z)
    u = pc_[:, 0]
    lathe = 0.5 + 0.5 * np.sin(u * 340.0 + 0.6 * np.sin(theta * 4.0))
    alb_c = np.array([0.90, 0.66, 0.27])[None, :] * (0.94 + 0.07 * lathe)[:, None]
    ringz = np.abs(u) > 0.395
    ringp = 0.5 + 0.5 * np.cos((np.abs(u) - 0.395) * 2.0 * np.pi / 0.015)
    alb_c *= np.where(ringz, 0.70 + 0.30 * ringp, 1.0)[:, None]
    rough_c = 0.14 + 0.05 * (1.0 - ringp) * ringz + 0.03 * lathe

    # end-cap radial brushing
    cap = ~side
    if np.any(cap):
        rr_c = np.sqrt((pc_[cap, 1] - CYL_Y) ** 2 + (pc_[cap, 2] - CYL_Z) ** 2)
        br = 0.5 + 0.5 * np.sin(rr_c * 420.0)
        alb_c[cap] *= (0.88 + 0.12 * br)[:, None]
        rough_c[cap] = 0.20 + 0.05 * br

    # pin field
    best_d2 = np.full(len(pc_), 1e9)
    best_dU = np.zeros(len(pc_)); best_dT = np.zeros(len(pc_)); best_rr = np.full(len(pc_), 0.005)
    du_g = 0.0215
    Nth = 34
    dth_g = 2.0 * np.pi / Nth
    iu0 = np.floor(u / du_g).astype(np.int64)
    it0 = np.floor((theta + np.pi) / dth_g).astype(np.int64)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            iu = iu0 + di; it = it0 + dj
            ex = (hash2(iu, it, 1.0) < 0.34) & side
            pu = (iu + 0.5 + (hash2(iu, it, 2.0) - 0.5) * 0.62) * du_g
            pth = -np.pi + (it + 0.5 + (hash2(iu, it, 3.0) - 0.5) * 0.62) * dth_g
            ex &= np.abs(pu) < 0.405
            dU = u - pu
            dT = ((theta - pth + np.pi) % (2.0 * np.pi) - np.pi) * CYL_R
            rr = 0.0040 + 0.0024 * hash2(iu, it, 4.0)
            d2 = dU * dU + dT * dT
            upd = ex & (d2 < rr * rr) & (d2 < best_d2)
            if np.any(upd):
                best_d2 = np.where(upd, d2, best_d2)
                best_dU = np.where(upd, dU, best_dU)
                best_dT = np.where(upd, dT, best_dT)
                best_rr = np.where(upd, rr, best_rr)
    pin = best_d2 < 1e8
    if np.any(pin):
        alb_c[pin] = (0.99, 0.80, 0.40)
        rough_c[pin] = 0.07
        dUn = best_dU[pin] / best_rr[pin]
        dTn = best_dT[pin] / best_rr[pin]
        thp = theta[pin]
        bump = np.zeros((int(pin.sum()), 3))
        bump[:, 0] = -dUn * 0.68
        bump[:, 1] = -dTn * 0.68 * np.cos(thp)
        bump[:, 2] = dTn * 0.68 * np.sin(thp)
        nc_[pin] = normalize(nc_[pin] + bump)
    ao[mc] = (0.58 + 0.42 * np.clip((pc_[:, 1] - 0.03) / 0.16, 0.0, 1.0)) * np.where(side, 1.0, 0.85)
    albedo[mc] = alb_c
    rough[mc] = rough_c
    N[mc] = nc_

# ---- gear ----
mg = mat_hit == M_GEAR
if np.any(mg):
    ry = py[mg] - CYL_Y; rz = pz[mg] - CYL_Z
    rad = np.sqrt(ry * ry + rz * rz)
    ang = np.arctan2(rz, ry)
    brush = 0.5 + 0.5 * np.sin(ang * 46.0 + rad * 210.0)
    albedo[mg] *= (0.88 + 0.14 * brush)[:, None]
    rough[mg] = 0.17 + 0.06 * brush
    ao[mg] = 0.66 + 0.34 * np.clip((py[mg] - 0.035) / 0.12, 0.0, 1.0)

# ---- comb base bar ----
mbar = mat_hit == M_BAR
if np.any(mbar):
    brush = 0.5 + 0.5 * np.sin(py[mbar] * 900.0 + 0.7 * np.sin(px[mbar] * 28.0))
    albedo[mbar] *= (0.92 + 0.10 * brush)[:, None]
    rough[mbar] = 0.19 + 0.05 * brush
    ao[mbar] = np.where(N[mbar, 1] < -0.3, 0.72, 1.0)

# ---- tines ----
mt = mat_hit == M_TINE
if np.any(mt):
    pt_ = P[mt]; nt_ = N[mt].copy()
    ti = np.clip(np.rint(aux_hit[mt]).astype(np.int64), 0, N_TINES - 1)
    hw = TINE_W * 0.5
    tx = tine_cx[ti]
    hsh = hash2(ti.astype(np.float64), np.zeros_like(ti) + 3.0, 5.0)
    alb_t = np.array([0.64, 0.70, 0.82])[None, :] * (0.86 + 0.22 * hsh)[:, None]
    z0 = tip_z[ti]
    frac = np.clip((pt_[:, 2] - z0) / np.maximum(TINE_ZBASE - z0, 1e-6), 0.0, 1.0)
    # faint warm temper sheen toward the free tip
    alb_t = alb_t * (1.0 - 0.10 * frac[:, None]) + np.array([0.86, 0.72, 0.46])[None, :] * (0.09 * frac[:, None])
    rough_t = 0.09 + 0.06 * hsh
    # rounded-edge illusion on the long side edges
    xl = (pt_[:, 0] - tx) / hw
    edge_x = np.clip((np.abs(xl) - 0.84) / 0.16, 0.0, 1.0)
    nt_[:, 0] += np.sign(xl) * edge_x * 0.70
    # rounded tip edge (free end at z = z0, the larger z)
    edge_z = np.clip(1.0 - (z0 - pt_[:, 2]) / 0.0035, 0.0, 1.0)
    nt_[:, 2] += edge_z * 0.75
    # tiny per-tine tilt (slightly uneven tuning/leveling) so each tine catches the light differently
    hx2 = hash2(ti.astype(np.float64), np.zeros_like(ti) + 11.0, 6.0)
    hx3 = hash2(ti.astype(np.float64), np.zeros_like(ti) + 17.0, 7.0)
    nt_[:, 0] += (hx2 - 0.5) * 0.22
    nt_[:, 2] += (hx3 - 0.5) * 0.16
    # subtle longitudinal brushed streaks
    streak = 0.5 + 0.5 * np.sin((pt_[:, 0] - tx) * 1900.0 + ti * 1.7)
    alb_t *= (0.96 + 0.07 * streak)[:, None]
    albedo[mt] = alb_t
    rough[mt] = rough_t
    N[mt] = normalize(nt_)
    ao[mt] = 0.96 + 0.04 * np.clip((pt_[:, 2] - z0) / 0.25, 0.0, 1.0)

# ---- screws ----
ms = mat_hit == M_SCREW
if np.any(ms):
    ps_ = P[ms]; ns_ = N[ms]
    idx = np.argmin(np.abs(ps_[:, 0:1] - SCREW_X[None, :]), axis=1)
    lx = ps_[:, 0] - SCREW_X[idx]; lz = ps_[:, 2] - SCREW_Z
    ang_s = np.array([0.55, -0.35, 0.95, 0.20])[idx]
    s_ = lx * np.cos(ang_s) + lz * np.sin(ang_s)
    top = ns_[:, 1] > 0.5
    slot = top & (np.abs(s_) < 0.0022)
    rr = np.sqrt(lx * lx + lz * lz) / SCREW_R
    alb_s = np.array([0.86, 0.63, 0.25])[None, :] * (0.92 + 0.12 * np.cos(rr * 3.0))[:, None]
    alb_s[slot] = (0.05, 0.04, 0.03)
    albedo[ms] = alb_s
    rough[ms] = np.where(slot, 0.5, 0.22)
    ao[ms] = 0.92 + 0.08 * np.clip(ps_[:, 1] - 0.41, 0.0, 1.0)

# ---- supports / collar / key ----
mcoll = mat_hit == M_COLLAR
if np.any(mcoll):
    a = np.clip((py[mcoll] - 0.14) / 0.16, 0.0, 1.0)
    ao[mcoll] = 0.62 + 0.38 * a
mkey = mat_hit == M_KEY
if np.any(mkey):
    brush = 0.5 + 0.5 * np.sin(py[mkey] * 600.0)
    albedo[mkey] *= (0.92 + 0.11 * brush)[:, None]
    rough[mkey] = 0.16 + 0.05 * brush
    # wings sit on front wall; slight contact darkening near plate
    ao[mkey] = 0.86 + 0.14 * np.clip((pz[mkey] - DO - 0.02) / 0.05, 0.0, 1.0)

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
bounce_col = np.array([0.20, 0.085, 0.032])
spec_env += (bounce * metallic)[:, None] * bounce_col[None, :] * 0.55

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
arr = np.clip(arr + b1 * 0.55 + b2 * 0.35, 0.0, 1.0)
hi_img = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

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
png_path = os.path.join(asset_dir, "musicbox_hero.png")
jpg_path = os.path.join(asset_dir, "musicbox_hero.jpg")
rgba_path = os.path.join(asset_dir, "musicbox_hero.rgba")
out.save(png_path)
out.save(jpg_path, quality=94, subsampling=0, optimize=True)
# raw 1040x660 RGBA (alpha 255) derived from the saved JPG, matching the other heroes
small = Image.open(jpg_path).convert("RGB").resize((W, H), Image.LANCZOS)
raw = np.dstack([np.asarray(small), np.full((H, W), 255, dtype=np.uint8)]).astype(np.uint8)
raw.tofile(rgba_path)
print("wrote", png_path, out.size, "and", rgba_path, raw.shape)
