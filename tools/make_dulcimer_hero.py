#!/usr/bin/env python3
"""Ray-traced hero image for the Dulcimer plugin UI (numpy + Pillow).

Renders a hammered dulcimer on a warm dark stage from an elevated front-left
3/4 view: a trapezoidal (wing-shaped) instrument with a glossy figured
amber-koa soundboard bound in dark rosewood with maple/ebony/brass purfling
and a diamond-marquetry border, three carved rosette soundholes with brass
inlay rings, 23 courses of gleaming metal strings (bronze-wound bass courses
and bright steel treble courses) stretched over two staggered trapezoid
rosewood bridges with pale boxwood cap saddles, rows of polished brass tuning
pins and steel hitch pins, and a brass maker's plaque engraved DULCIMER on the
front rail.  Two crossed bent-shaft maple dulcimer hammers (peacock-teal and
ivory yarn-wrapped heads) rest on the strings.  The instrument sits on a dark
walnut stand with brass-shod splayed legs and low stretchers over a polished
near-black stage floor with warm spotlight pool, contact shadows and shallow
bridge/pin reflections.

Outputs (same convention as the other heroes):
  assets/dulcimer_hero.png   2080x1320 RGB (2x)
  assets/dulcimer_hero.jpg   2080x1320 RGB, quality 94, 4:4:4
  assets/dulcimer_hero.rgba  1040x660 raw RGBA (LANCZOS downscale of the JPG,
                             alpha = 255) for the Linux pkg/ui hero texture

Display coordinates (1040x660, top-left origin, for GUI hit-testing):
  dulcimer artwork bounds      x ~ 9..556, y ~ 196..588
  soundboard top face corners  BL (9, 242)  BR (499, 196)  FR (556, 292)  FL (36, 405)
  stand (legs + stretchers)    y ~ 400..588 (leg bottoms: FL (83, 586), FR (499, 487),
                               BL (58, 445), BR (457, 397))
  bass bridge cap              (62, 272) .. (328, 233)      treble bridge cap (235, 286) .. (502, 245)
  tuning-pin row               (59, 240) .. (468, 204)      hitch-pin row    (85, 369) .. (504, 277)
  rosettes (centres)           big left (128, 345), right (449, 291), small back-left (109, 269)
  hammer heads                 teal (217, 303), ivory (316, 273); shafts cross at ~ (281, 311)
  engraved DULCIMER plaque     centre ~ (308, 360), spans x ~ 238..378, y ~ 340..382
  pulse center (string field)  ~ (282, 262)  (hammers cross slightly lower at ~ (281, 311))
  recommended click region     x 12..556, y 198..586 (click target center ~ (282, 300))
  right scrim starts           x ~ 500, near-dark by x ~ 560, clean dark by x ~ 600;
                               knob panel x 552..1000

Env: DUL_PREVIEW=1 renders at 1040x660 into /tmp/dulcimer_preview.jpg (fast).
"""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

PREVIEW = os.environ.get("DUL_PREVIEW") == "1"
W, H = 1040, 660
SS = 1 if PREVIEW else 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 260.0, 332.0, 1420.0
rng = np.random.default_rng(20261228)


def normalize(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def sstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def hash1(x, s):
    v = np.sin(np.asarray(x, dtype=np.float64) * 127.1 + s * 311.7) * 43758.5453123
    return v - np.floor(v)


# ---- camera (elevated front-left 3/4 view; instrument fills the left ~55%) ----
CAM = np.array([-0.60, 2.05, 2.35], dtype=np.float64)
TGT = np.array([-0.05, -0.15, 0.0], dtype=np.float64)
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


def add_full(t, nx, ny, nz, mat, extra=None, aux=0.0):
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
    best_aux[valid] = aux


def add_plane(axis, val, a_axis, a_lo, a_hi, b_axis, b_lo, b_hi, n, mat, extra_base=None, aux=0.0):
    D = (DX, DY, DZ)
    da = D[axis]
    ds = np.where(np.abs(da) < 1e-12, 1e-12, da)
    t = (val - CAM[axis]) / ds
    pa = CAM[a_axis] + t * D[a_axis]
    pb = CAM[b_axis] + t * D[b_axis]
    extra = (pa >= a_lo) & (pa <= a_hi) & (pb >= b_lo) & (pb <= b_hi) & (t > 1e-3)
    if extra_base is not None:
        extra &= extra_base
    nv = [0.0, 0.0, 0.0]
    nv[axis] = n
    add_full(t, nv[0], nv[1], nv[2], mat, extra, aux=aux)


def add_plane_gen(n, d, mat, inside_fn, roi=None, aux=0.0):
    """Arbitrary plane n.p = d (n unit) clipped by inside_fn(px, py, pz)."""
    n = np.asarray(n, dtype=np.float64)
    nn = float(np.linalg.norm(n)); n = n / nn; d = d / nn
    sl = roi if roi is not None else (slice(0, HR), slice(0, WR))
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    den = n[0] * dx + n[1] * dy + n[2] * dz
    den = np.where(np.abs(den) < 1e-12, 1e-12, den)
    t = (d - (n[0] * O[0] + n[1] * O[1] + n[2] * O[2])) / den
    px = O[0] + t * dx; py = O[1] + t * dy; pz = O[2] + t * dz
    ok = (t > 1e-3) & inside_fn(px, py, pz)
    update_hit(sl, np.where(ok, t, -1.0), n[0], n[1], n[2], mat, aux=aux)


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
    ol = [float(rel @ e1), float(rel @ e2), float(rel @ e3)]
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


def add_cyl_between(A, B, r, mat, pad=1.12, aux=0.0):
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
    update_hit(sl, t, nx, ny, nz, mat, aux=aux)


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


def add_oellipsoid(C, e1, e2, e3, radii, mat, aux=0.0):
    """Oriented ellipsoid: center C, orthonormal axes e1,e2,e3, radii (r1,r2,r3)."""
    C = np.asarray(C, dtype=np.float64)
    e1 = np.asarray(e1, dtype=np.float64); e2 = np.asarray(e2, dtype=np.float64); e3 = np.asarray(e3, dtype=np.float64)
    r1, r2, r3 = radii
    sl = roi_sphere(C, max(radii), 1.10)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    rel = O - C
    ox = float(rel @ e1) / r1; oy = float(rel @ e2) / r2; oz = float(rel @ e3) / r3
    vx = (dx * e1[0] + dy * e1[1] + dz * e1[2]) / r1
    vy = (dx * e2[0] + dy * e2[1] + dz * e2[2]) / r2
    vz = (dx * e3[0] + dy * e3[1] + dz * e3[2]) / r3
    a = vx * vx + vy * vy + vz * vz
    b = ox * vx + oy * vy + oz * vz
    c = ox * ox + oy * oy + oz * oz - 1.0
    disc = b * b - a * c
    sq = np.sqrt(np.maximum(disc, 0.0))
    t = (-b - sq) / np.maximum(a, 1e-14)
    ok = (disc > 0.0) & (t > 1e-3)
    t = np.where(ok, t, -1.0)
    n1 = (ox + t * vx) / r1; n2 = (oy + t * vy) / r2; n3 = (oz + t * vz) / r3
    nx = e1[0] * n1 + e2[0] * n2 + e3[0] * n3
    ny = e1[1] * n1 + e2[1] * n2 + e3[1] * n3
    nz = e1[2] * n1 + e2[2] * n2 + e3[2] * n3
    nn = np.sqrt(nx * nx + ny * ny + nz * nz)
    nn = np.where(nn > 1e-12, nn, 1.0)
    update_hit(sl, t, nx / nn, ny / nn, nz / nn, mat, aux=aux)


def add_prism_x(x0, x1, taper, H, zc, hw, mat, aux=0.0):
    """Convex trapezoid-profile prism: base [x0,x1] at y=0, flat top
    [x0+taper, x1-taper] at y=H, extruded in z over [zc-hw, zc+hw]."""
    C = np.array([0.5 * (x0 + x1), 0.5 * H, zc])
    R = math.sqrt((0.5 * (x1 - x0)) ** 2 + (0.5 * H) ** 2 + hw ** 2)
    sl = roi_sphere(C, R, 1.03)
    if sl is None:
        return
    dx, dy, dz = DX[sl], DY[sl], DZ[sl]
    L = math.hypot(H, taper)
    planes = [
        (np.array([0.0, -1.0, 0.0]), 0.0),
        (np.array([0.0, 1.0, 0.0]), H),
        (np.array([H / L, taper / L, 0.0]), H * x1 / L),
        (np.array([-H / L, taper / L, 0.0]), -H * x0 / L),
        (np.array([0.0, 0.0, 1.0]), zc + hw),
        (np.array([0.0, 0.0, -1.0]), -(zc - hw)),
    ]
    t_enter = np.full(dx.shape, -1e9)
    t_exit = np.full(dx.shape, 1e9)
    n_idx = np.zeros(dx.shape, dtype=np.int8)
    ok = np.ones(dx.shape, dtype=bool)
    for k, (n, d) in enumerate(planes):
        den = n[0] * dx + n[1] * dy + n[2] * dz
        num = d - (n[0] * O[0] + n[1] * O[1] + n[2] * O[2])
        par = np.abs(den) < 1e-12
        ok &= ~(par & (num < 0.0))
        dens = np.where(par, 1.0, den)
        t = num / dens
        is_enter = den < 0.0
        upd_enter = is_enter & (t > t_enter)
        t_enter = np.where(upd_enter, t, t_enter)
        n_idx = np.where(upd_enter, k, n_idx)
        t_exit = np.where((~is_enter) & (~par) & (t < t_exit), t, t_exit)
    hit = ok & (t_enter > 1e-3) & (t_enter < t_exit)
    NXp = np.zeros_like(dx); NYp = np.zeros_like(dx); NZp = np.zeros_like(dx)
    for k, (n, d) in enumerate(planes):
        m = (n_idx == k)
        NXp[m] = n[0]; NYp[m] = n[1]; NZp[m] = n[2]
    update_hit(sl, np.where(hit, t_enter, -1.0), NXp, NYp, NZp, mat, aux=aux)


# ==== GEOMETRY ====
# ---- materials ----
(M_TOP, M_SIDE, M_BIND, M_BRIDGE, M_CAP, M_STRING, M_WOUND, M_PIN, M_HITCH,
 M_PLAQUE, M_LEG, M_FLOOR, M_BRASS, M_YARN_A, M_YARN_B, M_SHAFT, M_RUBBER,
 M_STRETCH) = range(1, 19)

# ---- layout constants ----
TOP_Y = 0.0
BOARD_BOT = -0.070
FLOOR_Y = -0.660
XL, XR = -0.58, 0.58
K = 0.09 / 1.16                      # trapezoid taper: z = +- (0.225 - K*x)
S = math.hypot(1.0, K)
EDGE_OVER = 0.004                    # proud binding lip overhang
BIND_W = 0.036


def z_front(x):
    return 0.225 - K * x


def z_back(x):
    return -0.225 + K * x


def trap_d(px_, pz_):
    """Inside distance to each trapezoid edge (left, right, front, back)."""
    dl = px_ + 0.58
    dr = 0.58 - px_
    df = (0.225 - K * px_ - pz_) / S
    db = (pz_ + 0.225 - K * px_) / S
    return dl, dr, df, db


# ---- trapezoid soundboard body (top face + four side walls) ----
_top_roi = roi_sphere((0.0, 0.0, 0.0), 0.665, 1.0)


def _top_inside(px_, py_, pz_):
    dl, dr, df, db = trap_d(px_, pz_)
    return (dl >= 0.0) & (dr >= 0.0) & (df >= 0.0) & (db >= 0.0)


add_plane_gen((0.0, 1.0, 0.0), TOP_Y, M_TOP, _top_inside, roi=_top_roi)


def _left_inside(px_, py_, pz_):
    dl, dr, df, db = trap_d(px_, pz_)
    return (py_ >= BOARD_BOT) & (py_ <= TOP_Y) & (df >= 0.0) & (db >= 0.0)


def _right_inside(px_, py_, pz_):
    dl, dr, df, db = trap_d(px_, pz_)
    return (py_ >= BOARD_BOT) & (py_ <= TOP_Y) & (df >= 0.0) & (db >= 0.0)


def _front_inside(px_, py_, pz_):
    dl, dr, df, db = trap_d(px_, pz_)
    return (py_ >= BOARD_BOT) & (py_ <= TOP_Y) & (dl >= 0.0) & (dr >= 0.0)


def _back_inside(px_, py_, pz_):
    dl, dr, df, db = trap_d(px_, pz_)
    return (py_ >= BOARD_BOT) & (py_ <= TOP_Y) & (dl >= 0.0) & (dr >= 0.0)


add_plane_gen((-1.0, 0.0, 0.0), 0.58, M_SIDE, _left_inside, roi=roi_sphere((-0.58, -0.035, 0.0), 0.30, 1.0))
add_plane_gen((1.0, 0.0, 0.0), 0.58, M_SIDE, _right_inside, roi=roi_sphere((0.58, -0.035, 0.0), 0.22, 1.0))
add_plane_gen((K, 0.0, 1.0), 0.225, M_SIDE, _front_inside, roi=roi_sphere((0.0, -0.035, 0.225), 0.60, 1.0))
add_plane_gen((K, 0.0, -1.0), 0.225, M_SIDE, _back_inside, roi=roi_sphere((0.0, -0.035, -0.225), 0.60, 1.0))


def add_binding(p0, p1, n_out, y0, y1, width, mat, over=EDGE_OVER, aux=0.0):
    """Rounded-free edge binding box along edge p0->p1 (xz), proud by `over`,
    extending `width` inward."""
    p0 = np.asarray(p0, float); p1 = np.asarray(p1, float)
    mid = 0.5 * (p0 + p1)
    ln = float(np.linalg.norm(p1 - p0))
    e3 = np.array([n_out[0], 0.0, n_out[1]], dtype=np.float64)
    e2 = np.array([0.0, 1.0, 0.0])
    e1 = np.cross(e2, e3)
    yc = 0.5 * (y0 + y1)
    C = np.array([mid[0], yc, mid[1]]) + e3 * (over - 0.5 * width)
    add_local_box(C, e1, e2, e3, (-0.5 * ln, 0.5 * ln), (y0 - yc, y1 - yc), (-0.5 * width, 0.5 * width), mat, aux=aux)


N_F = np.array([K / S, 1.0 / S])     # outward front normal (xz)
N_B = np.array([K / S, -1.0 / S])    # outward back normal (xz)
BIND_Y0, BIND_Y1 = BOARD_BOT + 0.008, 0.006
add_binding((-0.58, -0.27), (-0.58, 0.27), (-1.0, 0.0), BIND_Y0, BIND_Y1, BIND_W, M_BIND)   # left
add_binding((0.58, -0.18), (0.58, 0.18), (1.0, 0.0), BIND_Y0, BIND_Y1, BIND_W, M_BIND)      # right
add_binding((0.58, 0.18), (-0.58, 0.27), N_F, BIND_Y0, BIND_Y1, BIND_W, M_BIND)            # front
add_binding((-0.58, -0.27), (0.58, -0.18), N_B, BIND_Y0, BIND_Y1, BIND_W, M_BIND)          # back

# ---- engraved brass maker's plaque on the front binding face ----
FRONT_MID = np.array([0.0, 0.0, 0.225])
PLQ_E1 = np.array([N_F[1], 0.0, -N_F[0]])          # along front edge (+x-ish)
PLQ_E2 = np.array([0.0, 1.0, 0.0])
PLQ_E3 = np.array([N_F[0], 0.0, N_F[1]])           # outward
PLQ_C = FRONT_MID + PLQ_E3 * (EDGE_OVER + 0.0022) + PLQ_E2 * (-0.034)
PLQ_HL, PLQ_HH, PLQ_HT = 0.150, 0.0245, 0.0024
add_local_box(PLQ_C, PLQ_E1, PLQ_E2, PLQ_E3, (-PLQ_HL, PLQ_HL), (-PLQ_HH, PLQ_HH), (-PLQ_HT, PLQ_HT), M_PLAQUE)
# two tiny brass corner rosettes / screws on the plaque handled in shader

# ---- two staggered trapezoid rosewood bridges + pale boxwood cap saddles ----
BR_BASS_X0, BR_BASS_X1, BR_BASS_Z, H_BASS, BR_BASS_HW = -0.575, 0.205, -0.058, 0.058, 0.0145
BR_TREB_X0, BR_TREB_X1, BR_TREB_Z, H_TREB, BR_TREB_HW = -0.205, 0.575, 0.066, 0.052, 0.0135
BR_TAPER = 0.085
CAP_R, CAP_DROP = 0.0066, 0.0025
add_prism_x(BR_BASS_X0, BR_BASS_X1, BR_TAPER, H_BASS, BR_BASS_Z, BR_BASS_HW, M_BRIDGE)
add_prism_x(BR_TREB_X0, BR_TREB_X1, BR_TAPER, H_TREB, BR_TREB_Z, BR_TREB_HW, M_BRIDGE)
add_cyl(0, BR_BASS_X0 + 0.022, BR_BASS_X1 - 0.022, H_BASS - CAP_DROP, BR_BASS_Z, CAP_R, M_CAP, cap_lo=True, cap_hi=True)
add_cyl(0, BR_TREB_X0 + 0.022, BR_TREB_X1 - 0.022, H_TREB - CAP_DROP, BR_TREB_Z, CAP_R, M_CAP, cap_lo=True, cap_hi=True)

# ---- strings: 23 courses (2 wound bass strings / 3-string courses), pins ----
N_COURSES = 23
COURSE_X = np.linspace(-0.47, 0.47, N_COURSES)
COURSE_DX = float(COURSE_X[1] - COURSE_X[0])
Z_HITCH_OFF = 0.042
Z_PIN_OFF = 0.078
Y_HITCH = 0.024
Y_PIN = 0.042
PIN_R, PIN_TOP = 0.0025, 0.046
HITCH_R, HITCH_TOP = 0.0021, 0.026
BASS_FLAT = (BR_BASS_X0 + BR_TAPER, BR_BASS_X1 - BR_TAPER)   # (-0.49, 0.12)
TREB_FLAT = (BR_TREB_X0 + BR_TAPER, BR_TREB_X1 - BR_TAPER)   # (-0.12, 0.49)


def on_bass(x):
    return BASS_FLAT[0] <= x <= BASS_FLAT[1]


def on_treb(x):
    return TREB_FLAT[0] <= x <= TREB_FLAT[1]


STRINGS = []        # (x, z_pin, z_hitch, kind)  kind 0 = wound, 1 = steel
_n_str = 0
for ci in range(N_COURSES):
    xc = float(COURSE_X[ci])
    if ci <= 8:
        offs, kind, rs = (-0.0044, 0.0044), 0, 0.0021
    elif ci <= 10:
        offs, kind, rs = (-0.0056, 0.0, 0.0056), 0, 0.00185
    else:
        t = (ci - 11) / 11.0
        offs, kind, rs = (-0.0056, 0.0, 0.0056), 1, 0.00165 - 0.00045 * t
    mat_s = M_WOUND if kind == 0 else M_STRING
    for o in offs:
        x = xc + o
        zh = z_front(x) - Z_HITCH_OFF
        zp = z_back(x) + Z_PIN_OFF
        pts = [(zh, Y_HITCH + rs)]
        if on_bass(x) and on_treb(x):
            pts.append((BR_TREB_Z, H_TREB + CAP_R - CAP_DROP + rs))
            pts.append((BR_BASS_Z, H_BASS + CAP_R - CAP_DROP + rs))
        elif on_bass(x):
            pts.append((BR_BASS_Z, H_BASS + CAP_R - CAP_DROP + rs))
        else:
            pts.append((BR_TREB_Z, H_TREB + CAP_R - CAP_DROP + rs))
        pts.append((zp, Y_PIN + rs))
        for k in range(len(pts) - 1):
            A = np.array([x, pts[k][1], pts[k][0]])
            B = np.array([x, pts[k + 1][1], pts[k + 1][0]])
            add_cyl_between(A, B, rs, mat_s, pad=1.06, aux=float(_n_str))
        add_cyl(1, -0.004, PIN_TOP, x, zp, PIN_R, M_PIN, cap_lo=False, cap_hi=True)
        add_cyl(1, -0.004, HITCH_TOP, x, zh, HITCH_R, M_HITCH, cap_lo=False, cap_hi=True)
        STRINGS.append((x, zp, zh, kind))
        _n_str += 1

# ---- two crossed bent-shaft dulcimer hammers (teal + ivory yarn heads) ----
HAM = {}            # aux -> (C, e1, D, e3, radii, yarn_mat)


def add_hammer(aux, C, D_in, radii, yarn_mat, elbow_t, elbow_lift, handle_len, end_drop):
    C = np.asarray(C, dtype=np.float64)
    D = normalize(np.asarray(D_in, dtype=np.float64))
    e1 = normalize(np.array([D[2], 0.0, -D[0]]))          # head long axis (horizontal, perp to shaft)
    Dh = normalize(np.array([D[0], 0.0, D[2]]))            # horizontal shaft dir
    e3 = normalize(np.cross(e1, Dh))
    e2 = Dh
    HAM[aux] = (C, e1, e2, e3, radii, yarn_mat)
    add_oellipsoid(C, e1, e2, e3, radii, yarn_mat, aux=float(aux))
    E = C + Dh * elbow_t + np.array([0.0, elbow_lift, 0.0])
    END = C + Dh * handle_len + np.array([0.0, end_drop, 0.0])
    add_cyl_between(C + Dh * 0.010, C + Dh * 0.040, 0.0110, M_BRASS)       # brass ferrule
    add_cyl_between(C + Dh * 0.036, E, 0.0076, M_SHAFT)
    add_cyl_between(E, END, 0.0070, M_SHAFT)
    De = normalize(END - E)
    add_cyl_between(END - De * 0.085, END - De * 0.004, 0.0092, M_RUBBER)  # leather grip
    add_cyl_between(END - De * 0.014, END + De * 0.008, 0.0092, M_BRASS)   # pommel collar
    add_ellipsoid(END + De * 0.008, (0.0098, 0.0098, 0.0098), M_BRASS)


add_hammer(1, (-0.170, 0.061, 0.115), (0.86, 0.0, 0.51), (0.050, 0.0190, 0.0195), M_YARN_A,
           0.145, 0.006, 0.295, -0.002)
add_hammer(2, (0.055, 0.075, 0.085), (-0.72, 0.0, 0.70), (0.048, 0.0185, 0.0190), M_YARN_B,
           0.140, 0.022, 0.300, -0.002)

# ---- dark walnut stand: splayed legs with brass sabots, aprons, stretchers ----
STRETCH_Y = -0.555
LEGS = [((-0.500, -0.064, 0.195), (-0.535, FLOOR_Y + 0.020, 0.230)),
        ((-0.500, -0.064, -0.205), (-0.535, FLOOR_Y + 0.020, -0.240)),
        ((0.500, -0.064, 0.125), (0.535, FLOOR_Y + 0.020, 0.160)),
        ((0.500, -0.064, -0.135), (0.535, FLOOR_Y + 0.020, -0.170))]
for A, B in LEGS:
    A = np.array(A, dtype=np.float64); B = np.array(B, dtype=np.float64)
    u = normalize(B - A)
    e2 = normalize(np.cross(u, np.array([0.0, 0.0, 1.0])))
    e3 = np.cross(u, e2)
    C = 0.5 * (A + B)
    hl = 0.5 * float(np.linalg.norm(B - A))
    add_local_box(C, u, e2, e3, (-hl, hl), (-0.030, 0.030), (-0.030, 0.030), M_LEG)
    # brass collar just under the apron
    f0 = A + u * 0.10
    add_local_box(f0, u, e2, e3, (-0.022, 0.022), (-0.035, 0.035), (-0.035, 0.035), M_BRASS)
    # brass sabot + rubber foot pad at floor
    bx, bz = float(B[0]), float(B[2])
    by = float(B[1])
    add_local_box(np.array([bx, by + 0.026, bz]), u, e2, e3, (-0.034, 0.034), (-0.031, 0.031), (-0.031, 0.031), M_BRASS)
    add_cyl(1, FLOOR_Y, by + 0.011, bx, bz, 0.026, M_RUBBER, cap_lo=False, cap_hi=True)


def add_rail_xz(ax, az, bx, bz, y_lo, y_hi, half_w, mat, off_y=0.0):
    A = np.array([ax, 0.0, az]); B = np.array([bx, 0.0, bz])
    dirv = B - A
    ln = float(np.linalg.norm(dirv))
    e1 = dirv / ln
    e2 = np.array([0.0, 1.0, 0.0])
    e3 = np.cross(e1, e2)
    C = np.array([0.5 * (ax + bx), 0.5 * (y_lo + y_hi), 0.5 * (az + bz)])
    add_local_box(C, e1, e2, e3, (-0.5 * ln, 0.5 * ln), (y_lo - C[1], y_hi - C[1]), (-half_w, half_w), mat)


# aprons just under the soundboard
add_rail_xz(-0.500, 0.195, 0.500, 0.125, -0.104, -0.068, 0.013, M_LEG)
add_rail_xz(-0.500, -0.205, 0.500, -0.135, -0.104, -0.068, 0.013, M_LEG)
add_rail_xz(-0.500, -0.205, -0.500, 0.195, -0.104, -0.068, 0.013, M_LEG)
add_rail_xz(0.500, -0.135, 0.500, 0.125, -0.104, -0.068, 0.013, M_LEG)
# low stretchers near the floor
add_rail_xz(-0.520, 0.222, 0.520, 0.152, STRETCH_Y - 0.016, STRETCH_Y + 0.016, 0.014, M_STRETCH)
add_rail_xz(-0.520, -0.232, 0.520, -0.162, STRETCH_Y - 0.016, STRETCH_Y + 0.016, 0.014, M_STRETCH)
add_rail_xz(-0.520, -0.232, -0.520, 0.222, STRETCH_Y - 0.016, STRETCH_Y + 0.016, 0.014, M_STRETCH)
add_rail_xz(0.520, -0.162, 0.520, 0.152, STRETCH_Y - 0.016, STRETCH_Y + 0.016, 0.014, M_STRETCH)

# ---- polished dark stage floor ----
add_plane(1, FLOOR_Y, 0, -14.0, 14.0, 2, -14.0, 6.0, 1.0, M_FLOOR)

# ---- background (linear HDR-ish; cool midnight stage with a warm amber pool) ----
yy_g = (np.arange(HR) + 0.5) / SS
xx_g = (np.arange(WR) + 0.5) / SS
Xg, Yg = np.meshgrid(xx_g, yy_g)
bg = np.zeros((HR, WR, 3))
gx = Xg; gy = Yg
fade_bg = np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 0] = 0.0014 + 0.002 * fade_bg
bg[..., 1] = 0.0024 + 0.0035 * fade_bg
bg[..., 2] = 0.0070 + 0.012 * fade_bg
right = np.clip((gx - 45.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.80 * right[..., None])
gd = np.sqrt(((gx - 260.0) * 0.85) ** 2 + ((gy - 290.0) * 0.68) ** 2)
glow1 = np.exp(-(gd / 225.0) ** 2) * 0.16
glow2 = np.exp(-(gd / 105.0) ** 2) * 0.20
bg[..., 0] += glow1 * 1.0 + glow2 * 1.0
bg[..., 1] += glow1 * 0.40 + glow2 * 0.46
bg[..., 2] += glow1 * 0.10 + glow2 * 0.14
cool_halo = np.exp(-(((gx - 160.0) / 250.0) ** 2 + ((gy - 140.0) / 180.0) ** 2)) * 0.10
bg[..., 0] += cool_halo * 0.32
bg[..., 1] += cool_halo * 0.55
bg[..., 2] += cool_halo * 1.0
bg += (rng.random((HR, WR, 1)) - 0.5) * 0.008


# ---- environment ----
def env_map(rd):
    y = rd[..., 1]
    e = np.zeros_like(rd)
    up = np.clip(y * 0.5 + 0.5, 0.0, 1.0)
    low = np.array([0.020, 0.010, 0.006])
    mid = np.array([0.010, 0.012, 0.020])
    high = np.array([0.004, 0.008, 0.020])
    for c in range(3):
        e[..., c] = np.where(up < 0.52, low[c] + (mid[c] - low[c]) * (up / 0.52),
                             mid[c] + (high[c] - mid[c]) * ((up - 0.52) / 0.48))
    e += (np.exp(-((y - 0.03) / 0.10) ** 2))[..., None] * np.array([0.28, 0.095, 0.025])
    L1 = normalize([-0.46, 0.72, 0.52]); d1 = np.clip(rd @ L1, 0.0, 1.0)
    e += (d1 ** 130 * 4.2 + d1 ** 24 * 1.35 + d1 ** 5 * 0.08)[..., None] * np.array([1.0, 0.78, 0.48])
    L2 = normalize([0.62, -0.10, 0.78]); d2 = np.clip(rd @ L2, 0.0, 1.0)
    e += (d2 ** 42 * 2.2 + d2 ** 10 * 0.20)[..., None] * np.array([1.0, 0.42, 0.10])
    L3 = normalize([0.56, 0.50, 0.40]); d3 = np.clip(rd @ L3, 0.0, 1.0)
    e += (d3 ** 110 * 3.2 + d3 ** 22 * 0.55)[..., None] * np.array([0.26, 0.54, 1.0])
    L0 = normalize([-0.66, 0.10, 0.74]); d0 = np.clip(rd @ L0, 0.0, 1.0)
    e += (d0 ** 90 * 3.4 + d0 ** 18 * 1.0)[..., None] * np.array([1.0, 0.70, 0.34])
    Lc = normalize([0.58, 0.03, 0.81]); dc = np.clip(rd @ Lc, 0.0, 1.0)
    e += (dc ** 85 * 2.6 + dc ** 16 * 0.35)[..., None] * np.array([0.42, 0.66, 1.0])
    front = np.exp(-((rd[..., 0] - 0.03) / 0.50) ** 2 - ((rd[..., 1] - 0.17) / 0.38) ** 2) * np.clip(rd[..., 2], 0.0, 1.0)
    e += front[..., None] * np.array([1.62, 1.46, 1.28]) * 0.62
    strip = np.exp(-((rd[..., 1] - 0.72) / 0.040) ** 2) * np.exp(-(rd[..., 0] / 0.13) ** 2)
    strip = np.where(rd[..., 2] > 0.2, strip, 0.0)
    e += strip[..., None] * np.array([1.0, 0.88, 0.70]) * 2.0
    stripb = np.exp(-((rd[..., 1] - 0.72) / 0.045) ** 2) * np.exp(-((rd[..., 0] + 0.30) / 0.13) ** 2)
    stripb = np.where(rd[..., 2] < 0.0, stripb, 0.0)
    e += stripb[..., None] * np.array([0.62, 0.82, 1.0]) * 2.4
    over = np.clip(rd[..., 1], 0.0, 1.0) ** 1.6 * np.exp(-((rd[..., 0] + 0.05) / 0.75) ** 2 - ((rd[..., 2] + 0.45) / 0.75) ** 2)
    e += over[..., None] * np.array([1.55, 1.24, 0.86]) * 0.68
    win = np.exp(-((rd[..., 0] + 0.28) / 0.24) ** 2 - ((rd[..., 1] - 0.46) / 0.20) ** 2) * np.clip(rd[..., 2] + 0.15, 0.0, 1.0)
    e += win[..., None] * np.array([1.3, 0.90, 0.46]) * 0.62
    back_panel = np.exp(-((rd[..., 0] + 0.22) / 0.55) ** 2 - ((rd[..., 1] - 0.60) / 0.36) ** 2)
    back_panel *= np.clip(-rd[..., 2] * 1.3 + 0.25, 0.0, 1.0)
    e += back_panel[..., None] * np.array([0.74, 0.96, 1.40]) * 0.88
    band = np.exp(-((rd[..., 1] - 0.47) / 0.085) ** 2 - ((rd[..., 0] + 0.18) / 0.55) ** 2)
    band *= np.clip(-rd[..., 2] * 1.5 + 0.1, 0.0, 1.0)
    e += band[..., None] * np.array([0.80, 1.02, 1.38]) * 2.05
    cool_back = np.exp(-((rd[..., 0] - 0.48) / 0.34) ** 2 - ((rd[..., 1] - 0.52) / 0.34) ** 2)
    cool_back *= np.clip(-rd[..., 2] * 1.4 + 0.1, 0.0, 1.0)
    e += cool_back[..., None] * np.array([0.34, 0.60, 1.0]) * 1.25
    strip2 = np.exp(-((rd[..., 1] - 0.70) / 0.055) ** 2 - ((rd[..., 0] + 0.24) / 0.11) ** 2)
    strip2 = np.where(rd[..., 2] < 0.05, strip2, 0.0)
    e += strip2[..., None] * np.array([0.78, 0.92, 1.0]) * 2.0
    for (sx_, sw_, col_, amt_) in ((-0.02, 0.050, (0.46, 0.74, 1.0), 2.1),
                                   (0.19, 0.050, (1.0, 0.90, 0.78), 1.7),
                                   (0.38, 0.055, (0.36, 0.64, 1.0), 2.1)):
        st = np.exp(-((rd[..., 1] - 0.66) / 0.060) ** 2) * np.exp(-((rd[..., 0] - sx_) / sw_) ** 2)
        st = np.where(rd[..., 2] < 0.15, st, 0.0)
        e += st[..., None] * np.array(col_) * amt_
    # extra narrow overhead strips so strings pick up crisp glints along their length
    for (sx_, col_, amt_) in ((0.09, (0.72, 0.86, 1.0), 2.4), (-0.11, (1.0, 0.82, 0.56), 2.0), (0.28, (0.80, 0.90, 1.0), 2.2)):
        st = np.exp(-((rd[..., 1] - 0.60) / 0.035) ** 2) * np.exp(-((rd[..., 0] - sx_) / 0.030) ** 2)
        st = np.where(rd[..., 2] > 0.05, st, 0.0)
        e += st[..., None] * np.array(col_) * amt_
    e *= (1.0 - 0.86 * np.clip((-rd[..., 1] - 0.02) / 0.22, 0.0, 1.0))[..., None]
    down = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.7
    e += down[..., None] * np.array([0.55, 0.27, 0.10]) * 0.72
    dn = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.45
    fl1 = np.exp(-((rd[..., 0] + 0.30) / 0.30) ** 2 - ((rd[..., 2] - 0.72) / 0.50) ** 2) * dn
    e += fl1[..., None] * np.array([1.00, 0.62, 0.24]) * 2.3
    fl2 = np.exp(-((rd[..., 0] - 0.52) / 0.34) ** 2 - ((rd[..., 2] - 0.55) / 0.50) ** 2) * dn
    e += fl2[..., None] * np.array([1.00, 0.46, 0.13]) * 1.35
    fl3 = np.exp(-((rd[..., 0] - 0.02) / 0.26) ** 2 - ((rd[..., 2] + 0.78) / 0.42) ** 2) * dn
    e += fl3[..., None] * np.array([0.30, 0.52, 0.95]) * 1.35
    return e


# ==== SHADING ====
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
velvet = np.zeros(len(P))


def set_mat(mask, base, met, rgh, spec=1.0):
    albedo[mask] = base
    metallic[mask] = met
    rough[mask] = rgh
    spec_extra[mask] = spec


def wood_fig(u, v, seed=0.0, density=1.0):
    warp = (0.95 * np.sin(u * 2.1 + v * 1.6 + 0.5 + seed) + 0.55 * np.sin(u * 4.9 - v * 2.7 + 2.1 + seed * 1.3) +
            0.30 * np.sin(u * 1.3 + v * 0.9 + 1.4 + seed * 0.7))
    g1 = 0.5 + 0.5 * np.sin(v * 78.0 * density + warp * 4.6 + 0.3)
    g2 = 0.5 + 0.5 * np.sin(v * 240.0 * density + warp * 10.5 + 1.1)
    broad = 0.5 + 0.5 * np.sin(v * 17.0 * density + warp * 1.9 + 0.9)
    mod = 0.72 + 0.28 * np.sin(u * 3.3 + v * 21.0 + warp)
    fig = np.clip(0.40 * broad + 0.42 * g1 + 0.18 * g2, 0.0, 1.0)
    fig = 0.24 + 0.58 * (fig ** 1.25) * mod + 0.10 * (1.0 - mod)
    return fig, g2


set_mat(mat_hit == M_BRASS, (0.97, 0.64, 0.21), 1.0, 0.16, 1.0)
set_mat(mat_hit == M_CAP, (0.82, 0.66, 0.42), 0.0, 0.22, 0.90)
set_mat(mat_hit == M_STRING, (0.88, 0.92, 0.98), 1.0, 0.085, 1.0)
set_mat(mat_hit == M_HITCH, (0.88, 0.90, 0.95), 1.0, 0.09, 1.0)
set_mat(mat_hit == M_RUBBER, (0.026, 0.018, 0.013), 0.0, 0.62, 0.35)

ROSETTES = [(-0.370, 0.135, 0.056, 8, 0.15),
            (0.350, 0.125, 0.036, 8, 0.55),
            (-0.370, -0.122, 0.030, 6, 0.35)]

# ---- glossy figured amber-koa soundboard + purfling + rosettes + marquetry ----
mtop = mat_hit == M_TOP
if np.any(mtop):
    pt_ = P[mtop]
    pxt = pt_[:, 0]; pzt = pt_[:, 2]
    warp = (1.10 * np.sin(pxt * 2.7 + pzt * 2.3 + 0.6) + 0.55 * np.sin(pxt * 6.3 - pzt * 3.2 + 1.7)
            + 0.25 * np.sin(pxt * 13.0 + pzt * 7.5 + 0.4))
    vv = pzt + 0.040 * np.sin(pxt * 3.3 + pzt * 1.6) + 0.012 * np.sin(pxt * 7.7 + 0.5)
    g1 = 0.5 + 0.5 * np.sin(vv * 230.0 + warp * 7.5)
    g2 = 0.5 + 0.5 * np.sin(vv * 610.0 + warp * 16.0 + 1.3)
    broad = 0.5 + 0.5 * np.sin(vv * 23.0 + warp * 2.2 + 0.5)
    bands = 0.5 + 0.5 * np.sin(vv * 55.0 + warp * 4.6 + 0.9 * np.sin(pxt * 8.0 + 0.4))
    flame = 0.5 + 0.5 * np.sin(pxt * 23.0 + vv * 64.0 + warp * 2.6)
    fig = np.clip(0.30 * broad + 0.30 * bands + 0.26 * g1 + 0.14 * g2, 0.0, 1.0)
    dark = np.array([0.075, 0.021, 0.006]); midc = np.array([0.42, 0.160, 0.036]); lite = np.array([0.84, 0.43, 0.105])
    tfig = np.clip(fig * 1.25, 0.0, 1.0)[:, None]
    alb_w = dark[None, :] + (midc - dark)[None, :] * tfig
    hi_mix = (np.clip((fig - 0.55) * 2.2, 0.0, 1.0) * (0.35 + 0.65 * flame))[:, None]
    alb_w = alb_w + (lite - midc)[None, :] * hi_mix
    alb_w *= (0.86 + 0.26 * flame * (0.35 + 0.65 * bands))[:, None]
    rough_w = 0.085 + 0.075 * (1.0 - fig) + 0.035 * flame
    met_w = np.zeros(len(pxt))
    spec_w = np.full(len(pxt), 1.55)
    ao_w = np.full(len(pxt), 0.97)

    cream = np.array([0.80, 0.62, 0.36]); ebony = np.array([0.030, 0.016, 0.010]); brassc = np.array([0.93, 0.68, 0.28])

    def paint(mask, base, rgh, met=0.0, spec=1.0):
        if np.any(mask):
            alb_w[mask] = base
            rough_w[mask] = rgh
            met_w[mask] = met
            spec_w[mask] = spec

    # purfling / marquetry border following the trapezoid perimeter
    dl_, dr_, df_, db_ = trap_d(pxt, pzt)
    Dst = np.stack([dl_, dr_, df_, db_], 0)
    eidx = np.argmin(Dst, 0)
    d_edge = Dst[eidx, np.arange(len(pxt))]
    s_edge = np.choose(eidx, [pzt, pzt,
                              0.9974 * pxt - 0.0774 * pzt,
                              0.9974 * pxt + 0.0774 * pzt])
    paint((d_edge > 0.0400) & (d_edge < 0.0455), cream, 0.12, 0.0, 1.35)
    paint((d_edge > 0.0485) & (d_edge < 0.0535), ebony, 0.16, 0.0, 1.15)
    paint((d_edge > 0.0580) & (d_edge < 0.0612), brassc, 0.22, 1.0, 1.0)
    paint(((d_edge > 0.0640) & (d_edge < 0.0660)) | ((d_edge > 0.0900) & (d_edge < 0.0920)), ebony, 0.16, 0.0, 1.15)
    band = (d_edge > 0.0665) & (d_edge < 0.0895)
    sfrac = s_edge / 0.030
    uu = sfrac - np.floor(sfrac) - 0.5
    vv2 = (d_edge - 0.0780) / 0.0112
    in_d = band & (np.abs(uu) + np.abs(vv2) < 0.46)
    par = (np.floor(sfrac).astype(np.int64) & 1) == 0
    paint(in_d & par, cream, 0.12, 0.0, 1.35)
    paint(in_d & ~par, ebony, 0.16, 0.0, 1.15)

    # center-front diamond marquetry medallion
    dxm = np.abs(pxt - 0.0); dzm = np.abs(pzt - 0.140)
    am = dxm + dzm
    paint((am < 0.0365) & (am > 0.0295), brassc, 0.20, 1.0, 1.0)
    paint((am < 0.0295) & (am > 0.0215), ebony, 0.15, 0.0, 1.2)
    paint(am < 0.0215, cream, 0.12, 0.0, 1.35)
    paint(am < 0.0105, ebony, 0.15, 0.0, 1.2)
    am2 = np.abs(pxt - 0.064) + dzm
    am3 = np.abs(pxt + 0.064) + dzm
    paint((am2 < 0.0125) | (am3 < 0.0125), brassc, 0.20, 1.0, 1.0)
    paint(((am2 < 0.0075) | (am3 < 0.0075)), ebony, 0.15, 0.0, 1.2)

    # carved rosette soundholes with brass inlay rings
    for (rcx, rcz, RR, npet, ph) in ROSETTES:
        rdx = pxt - rcx; rdz = pzt - rcz
        rr_ = np.sqrt(rdx * rdx + rdz * rdz) / RR
        th = np.arctan2(rdz, rdx)
        near = rr_ < 1.07
        if not np.any(near):
            continue
        ao_w *= 1.0 - 0.34 * np.exp(-((rr_ - 1.02) / 0.07) ** 2)
        paint((rr_ >= 0.935) & (rr_ < 1.0), brassc, 0.18, 1.0, 1.0)
        field = rr_ < 0.935
        lobe = 0.5 + 0.5 * np.cos(npet * (th + ph))
        rn = np.clip((rr_ - 0.22) / 0.60, 0.0, 1.0)
        petals = (rr_ > 0.22) & (rr_ < 0.86) & (lobe > 0.00 + 1.00 * rn ** 1.65)
        pcut = (rr_ > 0.46) & (rr_ < 0.66) & (lobe > 0.72)
        tracery = (petals & ~pcut) | ((rr_ > 0.20) & (rr_ <= 0.25)) | ((rr_ >= 0.885) & (rr_ < 0.915))
        hole_m = field & ~tracery & ~(rr_ < 0.125)
        paint(hole_m, np.array([0.008, 0.005, 0.004]), 0.85, 0.0, 0.12)
        mask_t = field & tracery
        if np.any(mask_t):
            emb = 0.74 + 0.36 * np.clip(lobe * 1.25 - 0.30 * rn + 0.18 * np.cos(npet * th + 0.9), -0.4, 1.2)
            trac_col = np.array([0.86, 0.63, 0.31])[None, :] * emb[:, None]
            alb_w[mask_t] = trac_col[mask_t]
            rough_w[mask_t] = 0.20
            spec_w[mask_t] = 1.1
        boss = rr_ < 0.125
        paint(boss, brassc, 0.16, 1.0, 1.0)
        ao_w = np.where(field & ~tracery, ao_w * 0.80, ao_w)

    # contact AO under string courses, bridges and pin rows
    ci_ = (pxt - COURSE_X[0]) / COURSE_DX
    ci_r = np.rint(ci_)
    valid_c = (ci_r >= 0) & (ci_r < N_COURSES)
    dstr = np.abs(pxt - (COURSE_X[0] + np.clip(ci_r, 0, N_COURSES - 1) * COURSE_DX))
    ao_w *= 1.0 - 0.18 * np.exp(-(dstr / 0.0040) ** 2) * valid_c
    dbz = np.abs(pzt - BR_BASS_Z); dtz = np.abs(pzt - BR_TREB_Z)
    inb = (pxt > BR_BASS_X0) & (pxt < BR_BASS_X1)
    int_ = (pxt > BR_TREB_X0) & (pxt < BR_TREB_X1)
    shb = np.where(inb, np.exp(-(np.maximum(dbz - BR_BASS_HW, 0.0) / 0.010) ** 2), 0.0)
    sht = np.where(int_, np.exp(-(np.maximum(dtz - BR_TREB_HW, 0.0) / 0.010) ** 2), 0.0)
    ao_w *= 1.0 - 0.42 * np.maximum(shb, sht)
    zpin_ = z_back(pxt) + Z_PIN_OFF
    zhit_ = z_front(pxt) - Z_HITCH_OFF
    ao_w *= 1.0 - 0.30 * np.exp(-((pzt - zpin_) / 0.007) ** 2) * valid_c
    ao_w *= 1.0 - 0.24 * np.exp(-((pzt - zhit_) / 0.007) ** 2) * valid_c

    albedo[mtop] = alb_w
    rough[mtop] = rough_w
    metallic[mtop] = met_w
    spec_extra[mtop] = spec_w
    ao[mtop] = ao_w

# ---- soundboard side walls (dark rosewood) ----
msd = mat_hit == M_SIDE
if np.any(msd):
    ps = P[msd]
    u = ps[:, 2] + 0.45 * ps[:, 0]
    v = ps[:, 1] * 2.6 + 0.35 * ps[:, 2] + 0.25 * ps[:, 0]
    fig, g2 = wood_fig(u, v, seed=0.9, density=1.0)
    dark = np.array([0.022, 0.009, 0.006]); light = np.array([0.17, 0.072, 0.032])
    albedo[msd] = (dark[None, :] + (light - dark)[None, :] * (fig ** 1.1)[:, None]) * (0.88 + 0.12 * g2)[:, None]
    rough[msd] = 0.24 + 0.14 * (1.0 - fig)
    spec_extra[msd] = 0.75
    ao[msd] = 0.62 + 0.38 * sstep(BOARD_BOT, -0.02, ps[:, 1])

# ---- dark rosewood bindings & legs / stretchers ----
for mat_w, seed_, shade_ in ((M_BIND, 0.35, 1.08), (M_LEG, 2.1, 1.0), (M_STRETCH, 3.4, 1.0)):
    mw = mat_hit == mat_w
    if not np.any(mw):
        continue
    pw = P[mw]; nw = N[mw]
    u = pw[:, 0] * 0.9 + pw[:, 2] * 0.9
    v = (pw[:, 1] + 0.35 * pw[:, 2] + 0.25 * pw[:, 0]) * 2.2
    fig, g2 = wood_fig(u, v, seed=seed_, density=1.0)
    dark = np.array([0.018, 0.009, 0.006]); light = np.array([0.155, 0.066, 0.030])
    alb_l = (dark[None, :] + (light - dark)[None, :] * (fig ** 1.1)[:, None]) * (0.90 + 0.10 * g2)[:, None]
    topf = nw[:, 1] > 0.7
    alb_l *= np.where(topf, 1.25, 1.0)[:, None] * shade_
    albedo[mw] = alb_l
    rough[mw] = 0.19 + 0.14 * (1.0 - fig)
    spec_extra[mw] = 0.70
    ao[mw] = 0.72 + 0.28 * sstep(FLOOR_Y, FLOOR_Y + 0.5, pw[:, 1])

# ---- dark rosewood bridge bodies ----
mbg = mat_hit == M_BRIDGE
if np.any(mbg):
    pb = P[mbg]
    u = pb[:, 0]
    v = pb[:, 2] * 3.2 + pb[:, 1] * 1.5
    fig, g2 = wood_fig(u, v, seed=1.3, density=1.0)
    dark = np.array([0.034, 0.014, 0.008]); light = np.array([0.27, 0.115, 0.048])
    albedo[mbg] = (dark[None, :] + (light - dark)[None, :] * (fig ** 1.1)[:, None]) * (0.9 + 0.1 * g2)[:, None]
    rough[mbg] = 0.20 + 0.14 * (1.0 - fig)
    spec_extra[mbg] = 0.75
    ao[mbg] = 0.70 + 0.30 * sstep(0.0, 0.022, pb[:, 1])

# ---- pale boxwood / bone bridge cap saddles ----
mcp = mat_hit == M_CAP
if np.any(mcp):
    pc = P[mcp]
    grain = 0.5 + 0.5 * np.sin(pc[:, 0] * 520.0 + 2.2 * np.sin(pc[:, 2] * 90.0 + pc[:, 1] * 60.0))
    grain2 = 0.5 + 0.5 * np.sin(pc[:, 0] * 1400.0 + pc[:, 2] * 300.0)
    albedo[mcp] = np.array([0.84, 0.68, 0.44])[None, :] * (0.88 + 0.14 * grain + 0.05 * grain2)[:, None]
    rough[mcp] = 0.17 + 0.09 * grain
    spec_extra[mcp] = 0.95
    ao[mcp] = 0.82 + 0.18 * sstep(H_TREB - 0.01, H_TREB + 0.005, pc[:, 1])

# ---- steel strings ----
mst = mat_hit == M_STRING
if np.any(mst):
    ast = np.rint(aux_hit[mst]).astype(np.float64)
    hst = hash1(ast * 0.37 + 0.11, 31.0)
    albedo[mst] = np.array([0.88, 0.92, 0.98])[None, :] * (0.90 + 0.12 * hst)[:, None]
    rough[mst] = 0.075 + 0.045 * hst
    ao[mst] = 0.95

# ---- bronze-wound bass strings ----
mwd = mat_hit == M_WOUND
if np.any(mwd):
    pwd = P[mwd]
    awd = np.rint(aux_hit[mwd]).astype(np.float64)
    hwd = hash1(awd * 0.53 + 0.07, 33.0)
    coil = 0.5 + 0.5 * np.sin(pwd[:, 2] * 1900.0 + pwd[:, 1] * 500.0 + awd * 1.7)
    coil2 = 0.5 + 0.5 * np.sin(pwd[:, 2] * 4700.0 + pwd[:, 0] * 900.0 + awd * 0.9)
    bronze = np.array([0.86, 0.52, 0.24]); copper = np.array([0.95, 0.64, 0.32])
    mixc = (0.25 + 0.55 * hwd)[:, None]
    albedo[mwd] = (bronze[None, :] * (1.0 - mixc) + copper[None, :] * mixc) * (0.80 + 0.26 * coil + 0.08 * coil2)[:, None]
    rough[mwd] = 0.20 + 0.10 * coil + 0.05 * coil2
    ao[mwd] = 0.95

# ---- polished brass tuning pins (threaded / coiled top) ----
mpin = mat_hit == M_PIN
if np.any(mpin):
    pp = P[mpin]
    coil = 0.5 + 0.5 * np.sin(pp[:, 1] * 1500.0 + 0.8 * np.sin(pp[:, 0] * 420.0 + pp[:, 2] * 150.0))
    wrap_h = sstep(0.026, 0.034, pp[:, 1])
    albedo[mpin] = np.array([0.97, 0.57, 0.12])[None, :] * (0.84 + 0.28 * (0.35 + 0.65 * wrap_h * coil))[:, None] * (0.92 + 0.12 * coil)[:, None]
    rough[mpin] = 0.09 + 0.12 * wrap_h * coil
    ao[mpin] = 0.62 + 0.38 * sstep(0.0, 0.024, pp[:, 1])
    ao[mpin] *= 0.9 + 0.1 * sstep(0.0, 0.012, np.sqrt((pp[:, 0] % 1.0) * 0.0 + 1.0))

# ---- steel hitch pins ----
mht = mat_hit == M_HITCH
if np.any(mht):
    ph = P[mht]
    albedo[mht] = np.array([0.89, 0.91, 0.96])[None, :] * (0.9 + 0.12 * np.sin(ph[:, 1] * 1200.0))[:, None]
    rough[mht] = 0.085
    ao[mht] = 0.80 + 0.20 * sstep(0.0, 0.015, ph[:, 1])

# ---- polished brass ferrules / collars ----
mbr = mat_hit == M_BRASS
if np.any(mbr):
    brush = 0.5 + 0.5 * np.sin(px[mbr] * 60.0 + py[mbr] * 950.0 + 0.7 * np.sin(pz[mbr] * 35.0))
    albedo[mbr] *= (0.92 + 0.11 * brush)[:, None]
    rough[mbr] = 0.13 + 0.07 * brush
    ao[mbr] = 0.88

# ---- engraved brass maker's plaque (faces the front) ----
FONT57 = {
    'D': ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    'U': ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    'L': ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    'C': [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    'I': ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    'M': ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    'E': ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    'R': ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
}
PLQ_TEXT = "DULCIMER"
PLQ_BITS = np.array([[1 if ch == '#' else 0 for ch in row] for row in FONT57['D']], dtype=np.float64)
mpl = mat_hit == M_PLAQUE
if np.any(mpl):
    pq = P[mpl]; nq = N[mpl]
    rel_ = pq - PLQ_C
    s_l = rel_ @ PLQ_E1
    y_l = rel_ @ PLQ_E2
    front = (nq @ PLQ_E3) > 0.7
    brush = 0.5 + 0.5 * np.sin(s_l * 900.0 + 0.8 * np.sin(y_l * 80.0))
    alb_p = np.array([0.97, 0.74, 0.30])[None, :] * (0.88 + 0.14 * brush)[:, None]
    # border + screws
    border = ((np.abs(s_l) > PLQ_HL - 0.012) & (np.abs(s_l) < PLQ_HL - 0.008)) | \
             ((np.abs(y_l) > PLQ_HH - 0.011) & (np.abs(y_l) < PLQ_HH - 0.007))
    screws = np.zeros(len(s_l), dtype=bool)
    for ss in (-1.0, 1.0):
        for yy_ in (-1.0, 1.0):
            dr_ = np.sqrt((s_l - ss * (PLQ_HL - 0.007)) ** 2 + (y_l - yy_ * (PLQ_HH - 0.007)) ** 2)
            alb_p = np.where((dr_ < 0.0045)[:, None], np.array([1.0, 0.86, 0.52])[None, :], alb_p)
            screws |= dr_ < 0.0065
    # 5x7 bitmap text "DULCIMER"
    tlen = 8
    txt_s0 = -0.122
    cell_w = (2.0 * 0.122) / tlen
    uu_ = (s_l - txt_s0) / cell_w
    lidx = np.floor(uu_).astype(np.int64)
    cuf = uu_ - lidx
    colf = (cuf - 0.10) / 0.80 * 5.0
    rowf = (0.0135 - y_l) / 0.027 * 7.0
    in_txt = (lidx >= 0) & (lidx < tlen) & (colf >= 0.0) & (colf < 5.0) & (rowf >= 0.0) & (rowf < 7.0)
    ci_c = np.clip(np.floor(colf).astype(np.int64), 0, 4)
    ri_c = np.clip(np.floor(rowf).astype(np.int64), 0, 6)
    # assemble per-letter glyph bits using a precomputed (8, 7, 5) table
    if 'PLQ_TAB' not in globals():
        PLQ_TAB = np.zeros((tlen, 7, 5), dtype=np.float64)
        for li, ch in enumerate(PLQ_TEXT):
            g = FONT57[ch]
            PLQ_TAB[li] = [[1.0 if c == '#' else 0.0 for c in g[r]] for r in range(7)]
    li_c = np.clip(lidx, 0, tlen - 1)
    bits = PLQ_TAB[li_c, ri_c, ci_c] > 0.5
    engr = front & ((bits & in_txt) | border) & ~screws
    alb_p[engr] = alb_p[engr] * 0.22 + np.array([0.045, 0.028, 0.012])[None, :]
    albedo[mpl] = alb_p
    rough[mpl] = np.where(engr, 0.44, 0.15 + 0.06 * brush)
    ao[mpl] = 0.90
    N[mpl] = normalize(nq)

# ---- wound-yarn hammer heads (peacock teal + warm ivory) ----
for aux_i, col_y in ((1, np.array([0.018, 0.235, 0.275])), (2, np.array([0.92, 0.86, 0.70]))):
    my = (mat_hit == (M_YARN_A if aux_i == 1 else M_YARN_B))
    if not np.any(my):
        continue
    Cy, e1y, e2y, e3y, rady, _ = HAM[aux_i]
    pyy = P[my]; nyy = N[my].copy()
    rly = pyy - Cy
    lx_ = (rly @ e1y) / rady[0]; ly_ = (rly @ e2y) / rady[1]; lz_ = (rly @ e3y) / rady[2]
    ll = np.sqrt(lx_ * lx_ + ly_ * ly_ + lz_ * lz_) + 1e-9
    lx_ /= ll; ly_ /= ll; lz_ /= ll
    psi = np.arctan2(lz_, ly_)
    strand = 0.5 + 0.5 * np.sin(lx_ * 62.0 + 1.9 * np.sin(psi * 2.0 + 0.7) + aux_i * 1.3)
    strand2 = 0.5 + 0.5 * np.sin(psi * 46.0 + 1.4 * np.sin(lx_ * 4.0 + 0.4))
    fiber = 0.5 + 0.5 * np.sin(psi * 120.0 + 2.0 * np.sin(lx_ * 6.0)) * np.sin(lx_ * 90.0 + psi * 26.0)
    fuzz = np.clip(0.52 * strand + 0.24 * strand2 + 0.24 * fiber, 0.0, 1.0)
    albedo[my] = col_y[None, :] * (0.60 + 0.66 * fuzz)[:, None]
    rough[my] = 0.90 + 0.07 * fiber
    spec_extra[my] = 0.06
    velvet[my] = fuzz
    # emboss along the wrap strands (bump in the local y/z plane, perpendicular to long axis)
    tang = normalize(np.stack([np.zeros_like(psi), np.cos(psi), -np.sin(psi)], axis=-1))
    bump = np.sin(lx_ * 62.0 + 1.9 * np.sin(psi * 2.0 + 0.7) + aux_i * 1.3)
    nloc = np.stack([lx_, ly_, lz_], axis=-1)
    nl = normalize(nloc + tang * (bump * 0.10)[:, None])
    nyy = nl[:, 0:1] * e1y[None, :] + nl[:, 1:2] * e2y[None, :] + nl[:, 2:3] * e3y[None, :]
    N[my] = normalize(nyy)
    ao[my] = 0.66 + 0.34 * np.clip((ly_ * 0.5 + 0.5), 0.0, 1.0) ** 0.6

# ---- maple hammer shafts ----
msh = mat_hit == M_SHAFT
if np.any(msh):
    psh = P[msh]
    t_ = psh[:, 0] * 0.7 + psh[:, 2] * 0.65
    gr = 0.5 + 0.5 * np.sin(t_ * 240.0 + 2.4 * np.sin(psh[:, 1] * 60.0 + t_ * 30.0))
    gr2 = 0.5 + 0.5 * np.sin(t_ * 700.0 + 5.0 * np.sin(psh[:, 1] * 40.0 + t_ * 15.0))
    albedo[msh] = np.array([0.62, 0.39, 0.17])[None, :] * (0.86 + 0.16 * gr + 0.06 * gr2)[:, None]
    rough[msh] = 0.24 + 0.09 * gr
    spec_extra[msh] = 0.65
    ao[msh] = 0.90

# ---- dark leather grips / rubber feet ----
mru = mat_hit == M_RUBBER
if np.any(mru):
    pu_ = P[mru]
    gr = 0.5 + 0.5 * np.sin(pu_[:, 0] * 260.0 + pu_[:, 1] * 200.0 + pu_[:, 2] * 240.0 + 1.6 * np.sin(pu_[:, 1] * 70.0))
    albedo[mru] = np.array([0.032, 0.020, 0.014])[None, :] * (0.82 + 0.32 * gr)[:, None]
    rough[mru] = 0.58 + 0.14 * gr
    ao[mru] = 0.80 + 0.20 * sstep(FLOOR_Y, FLOOR_Y + 0.06, pu_[:, 1])


# ==== LIGHTS ====
# ---- polished near-black stage floor with warm pool + shallow reflections ----
floor_lit = np.zeros((len(P), 3))
mfl = mat_hit == M_FLOOR
if np.any(mfl):
    pfl_ = P[mfl]
    xf = pfl_[:, 0]; zf = pfl_[:, 2]
    dfl_x = dxh[mfl]; dfl_y = dyh[mfl]; dfl_z = dzh[mfl]
    bx = xf / 0.115 + 0.25 * np.sin(zf * 0.7)
    bi = np.floor(bx)
    fr = bx - bi
    seam_d = np.minimum(fr, 1.0 - fr) * 0.115
    seam = np.exp(-(seam_d / 0.0022) ** 2)
    bsh = hash1(bi * 1.37 + 0.5, 21.0)
    grn = 0.5 + 0.5 * np.sin(xf * 160.0 + 2.6 * np.sin(zf * 2.1 + bi * 1.7))
    grn2 = 0.5 + 0.5 * np.sin(xf * 520.0 + 6.0 * np.sin(zf * 1.1 + xf * 2.0))
    alb_f = np.array([0.023, 0.015, 0.010])[None, :] * (0.62 + 0.22 * grn + 0.10 * grn2)[:, None]
    alb_f *= (0.82 + 0.36 * bsh)[:, None] * (1.0 - 0.72 * seam)[:, None]
    rough_f = 0.10 + 0.085 * (1.0 - grn) + 0.22 * seam
    dxc = xf + 0.02; dzc = zf - 0.04
    pool = np.exp(-(dxc / 0.58) ** 2 - (dzc / 0.40) ** 2) * 1.75 + np.exp(-(dxc / 1.05) ** 2 - (dzc / 0.78) ** 2) * 0.075
    distc = np.sqrt(xf * xf + (zf - 0.05) ** 2)
    pool *= np.exp(-(distc / 2.0) ** 2)
    light_f = np.array([1.0, 0.70, 0.38])[None, :] * pool[:, None] * 2.05 + np.array([0.010, 0.010, 0.014])[None, :]
    Lx, Ly, Lz = -0.46, 0.72, 0.52
    shadow = np.zeros(len(xf))
    # leg contact shadows + soft board shadow cast behind-right
    for (ox_, oz_, sg, st) in ((-0.53, 0.23, 0.070, 0.85), (-0.53, -0.24, 0.070, 0.85),
                               (0.53, 0.16, 0.070, 0.85), (0.53, -0.17, 0.070, 0.85)):
        d2 = (xf - ox_) ** 2 + (zf - oz_) ** 2
        shadow = np.maximum(shadow, st * np.exp(-d2 / (2 * sg * sg)))
    d2b = ((xf - 0.30) / 1.35) ** 2 + ((zf + 0.30) / 0.78) ** 2
    shadow = np.maximum(shadow, 0.36 * np.exp(-d2b / 2.0))
    d2c = ((xf - 0.03) / 0.95) ** 2 + ((zf - 0.02) / 0.52) ** 2
    shadow = np.maximum(shadow, 0.22 * np.exp(-d2c / 2.0))
    shadow = np.clip(shadow, 0.0, 0.88)
    diff_f = alb_f * light_f * (1.0 - shadow)[:, None] * 1.7
    ndv_f = np.clip(-dfl_y * 0.92, 0.0, 1.0)
    Fres = 0.105 + 0.895 * (1.0 - ndv_f) ** 5
    rdx, rdy, rdz = dfl_x, -dfl_y, dfl_z
    rdv = np.stack([rdx, rdy, rdz], axis=-1)
    env_r = env_map(rdv)
    fade_r = np.exp(-(distc / 1.95) ** 2)
    glint_warm = np.zeros(len(xf))
    glint_cool = np.zeros(len(xf))
    warm_samples = []
    for xs_ in np.linspace(BR_BASS_X0 + 0.05, BR_BASS_X1 - 0.05, 7):
        warm_samples.append((xs_, H_BASS + 0.004, BR_BASS_Z, 0.80))
    for xs_ in np.linspace(BR_TREB_X0 + 0.05, BR_TREB_X1 - 0.05, 7):
        warm_samples.append((xs_, H_TREB + 0.004, BR_TREB_Z, 0.80))
    for xs_ in np.linspace(-0.45, 0.45, 11):
        warm_samples.append((xs_, 0.050, z_back(xs_) + Z_PIN_OFF, 1.05))
    for xs_ in np.linspace(-0.45, 0.45, 7):
        warm_samples.append((xs_, 0.030, z_front(xs_) - Z_HITCH_OFF, 0.6))
    warm_samples.append((0.0, -0.036, 0.232, 0.9))
    for (qx_, qy_, qz_, wgt) in warm_samples:
        mir_y = 2.0 * FLOOR_Y - qy_
        s_ = (qx_ - xf) * rdx + (mir_y - FLOOR_Y) * rdy + (qz_ - zf) * rdz
        s_ = np.maximum(s_, 0.0)
        pxr = xf + s_ * rdx; pyr = FLOOR_Y + s_ * rdy; pzr = zf + s_ * rdz
        d2 = (pxr - qx_) ** 2 + (pyr - mir_y) ** 2 + (pzr - qz_) ** 2
        rad = 0.040 + 0.060 * s_
        glint_warm += wgt * np.exp(-d2 / (2.0 * rad * rad)) * np.exp(-s_ * 0.50) / (1.0 + 0.8 * s_)
    cool_samples = [(-0.28, 0.052, 0.04, 0.8), (-0.10, 0.054, 0.066, 0.9), (0.10, 0.052, 0.066, 0.9),
                    (0.30, 0.050, 0.066, 0.8), (0.24, 0.050, -0.058, 0.8), (-0.30, 0.050, -0.058, 0.7)]
    for (qx_, qy_, qz_, wgt) in cool_samples:
        mir_y = 2.0 * FLOOR_Y - qy_
        s_ = (qx_ - xf) * rdx + (mir_y - FLOOR_Y) * rdy + (qz_ - zf) * rdz
        s_ = np.maximum(s_, 0.0)
        pxr = xf + s_ * rdx; pyr = FLOOR_Y + s_ * rdy; pzr = zf + s_ * rdz
        d2 = (pxr - qx_) ** 2 + (pyr - mir_y) ** 2 + (pzr - qz_) ** 2
        rad = 0.042 + 0.060 * s_
        glint_cool += wgt * np.exp(-d2 / (2.0 * rad * rad)) * np.exp(-s_ * 0.55) / (1.0 + 0.8 * s_)
    refl_col = env_r * (0.62 * fade_r)[:, None]
    refl_col += glint_warm[:, None] * np.array([1.0, 0.64, 0.26])[None, :] * (9.5 * fade_r)[:, None]
    refl_col += glint_cool[:, None] * np.array([0.68, 0.83, 1.0])[None, :] * (5.2 * fade_r)[:, None]
    # broad glossy sheen: warm front-rail / soundboard glow + cool string shimmer reflected in front of the stand
    sheen_w = np.exp(-((xf + 0.06) / 0.44) ** 2 - ((zf - 0.34) / 0.15) ** 2) * 0.90
    sheen_w += np.exp(-((xf - 0.16) / 0.22) ** 2 - ((zf - 0.30) / 0.10) ** 2) * 0.45
    sheen_c = np.exp(-((xf - 0.08) / 0.52) ** 2 - ((zf - 0.27) / 0.11) ** 2) * 0.34
    refl_col += sheen_w[:, None] * np.array([1.0, 0.60, 0.25])[None, :]
    refl_col += sheen_c[:, None] * np.array([0.52, 0.70, 1.0])[None, :]
    spec_f = refl_col * Fres[:, None] * (1.0 - 0.28 * np.clip(rough_f, 0.0, 1.0))[:, None]
    lit_f = diff_f + spec_f
    albedo[mfl] = 0.0; metallic[mfl] = 0.0; rough[mfl] = 0.2; ao[mfl] = 1.0
    floor_lit[mfl] = lit_f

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
    (normalize([-0.46, 0.72, 0.52]), np.array([1.0, 0.84, 0.62]), 2.30),
    (normalize([0.56, 0.50, 0.40]), np.array([0.50, 0.72, 1.00]), 1.15),
    (normalize([0.22, 0.22, 0.95]), np.array([1.0, 0.76, 0.48]), 0.65),
]
for Ldir, Lcol, Lint in LIGHTS:
    ndl = np.clip(N @ Ldir, 0.0, 1.0)
    Hvec = normalize(Ldir + V)
    ndh = np.clip(np.sum(N * Hvec, axis=-1), 0.0, 1.0)
    expo = 30.0 + 240.0 * (1.0 - np.clip(rough, 0.05, 0.95)) ** 2
    spec_direct = (ndh ** expo) * Lint * (1.0 - 0.97 * velvet)
    tint = np.where(metallic[:, None] > 0.5, albedo, np.ones_like(albedo))
    spec_env += (spec_direct * ndl)[:, None] * tint * (0.04 + 0.96 * metallic)[:, None] * 0.70
    diffuse += (albedo * (1.0 - metallic)[:, None] * ndl[:, None] * Lint * 0.55) * (Lcol[None, :] / max(Lcol.max(), 1e-6))

amb_col = np.array([0.036, 0.034, 0.038])
diffuse += albedo * (1.0 - metallic)[:, None] * amb_col[None, :] * 0.5
bounce = np.clip(0.5 - 0.5 * N[:, 1], 0.0, 1.0) * np.exp(-((px + 0.02) / 1.05) ** 2) * np.clip((py - FLOOR_Y) / 1.0, 0.0, 1.0)
bounce_col = np.array([0.30, 0.13, 0.05])
spec_env += (bounce * metallic)[:, None] * bounce_col[None, :] * 0.75
diffuse += (velvet * (1.0 - ndv) ** 2 * spec_extra)[:, None] * albedo * 0.6

lit = spec_env * (0.55 + 0.45 * metallic)[:, None] + diffuse
lit *= ao[:, None]
lit = np.where((mat_hit == M_FLOOR)[:, None], floor_lit, lit)
lit = np.clip(lit * 1.12, 0.0, 9.0)
TON = np.array([1.0, 1.0, 1.0])[None, :]
toned = 1.0 - np.exp(-lit * TON)

img = bg.copy()
img[hys, hxs] = toned

# global tone map + gamma
img = np.clip(img, 0.0, 5.0)
img = 1.0 - np.exp(-img * TON * 1.06)
img = np.power(np.clip(img, 0.0, 1.0), 1.0 / 2.2)

hi_img = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")
arr = np.asarray(hi_img).astype(np.float32) / 255.0
bright = np.clip(arr - 0.62, 0.0, 1.0)
bimg = Image.fromarray((bright * 255).astype(np.uint8))
b1 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=18 * SS / 2))).astype(np.float32) / 255.0
b2 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=5 * SS / 2))).astype(np.float32) / 255.0
bloom = (b1 * 0.62 + b2 * 0.38) * np.array([1.0, 0.88, 0.74], dtype=np.float32)[None, None, :]
arr = np.clip(arr + bloom, 0.0, 1.0)

# warm stage-light haze + soft diagonal beams behind/above the instrument (left side)
yy_, xx_ = np.mgrid[0:HR, 0:WR].astype(np.float32)
xx_ = xx_ / SS; yy_ = yy_ / SS
halo = np.exp(-(((xx_ - 235.0) / 250.0) ** 2 + ((yy_ - 150.0) / 185.0) ** 2))
haze = halo * 0.040
for (cx_, w_, sl_, amt_) in ((85.0, 58.0, 0.44, 0.030), (210.0, 44.0, 0.28, 0.026),
                             (325.0, 74.0, 0.10, 0.016)):
    bx_ = xx_ - (cx_ + sl_ * (yy_ - 60.0))
    haze += np.exp(-(bx_ / w_) ** 2) * np.exp(-((yy_ - 200.0) / 250.0) ** 2) * amt_
haze *= np.clip((1.0 - (xx_ - 430.0) / 130.0), 0.0, 1.0)
arr = np.clip(arr + haze[..., None] * np.array([1.0, 0.76, 0.48], dtype=np.float32)[None, None, :], 0.0, 1.0)
cool_beam = np.exp(-((xx_ - (345.0 + 0.30 * (yy_ - 40.0))) / 66.0) ** 2) * np.exp(-((yy_ - 170.0) / 210.0) ** 2)
cool_beam *= np.clip(1.0 - (xx_ - 130.0) / 390.0, 0.0, 1.0) * 0.034
arr = np.clip(arr + cool_beam[..., None] * np.array([0.50, 0.72, 1.0], dtype=np.float32)[None, None, :], 0.0, 1.0)

# subtle four-point glints on the brightest metallic highlights (left side only)
lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
glint = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dgl = ImageDraw.Draw(glint)
cand = []
for gy0 in range(150, 600, 56):
    for gx0 in range(20, 520, 56):
        if gx0 + 56 > WR or gy0 + 56 > HR:
            continue
        sub = lum[gy0 * SS: (gy0 + 56) * SS, gx0 * SS: (gx0 + 56) * SS]
        k = int(np.argmax(sub))
        v = float(sub.ravel()[k])
        if v > 0.82:
            yq, xq = divmod(k, sub.shape[1])
            cand.append((v, (gx0 * SS) + xq, (gy0 * SS) + yq))
cand.sort(reverse=True)
for v, cx_, cy_ in cand[:9]:
    length = (8.0 + 14.0 * (v - 0.82) / 0.18) * SS
    wdt = max(1, int(round(0.9 * SS)))
    a = int(140 + 80 * (v - 0.82) / 0.18)
    col_gl = (255, 240, 205, a) if (cx_ // SS) < 250 else (210, 230, 255, a)
    dgl.line([(cx_ - length, cy_), (cx_ + length, cy_)], fill=col_gl, width=wdt)
    dgl.line([(cx_, cy_ - length), (cx_, cy_ + length)], fill=col_gl, width=wdt)
    dgl.ellipse([cx_ - 2.2 * SS, cy_ - 2.2 * SS, cx_ + 2.2 * SS, cy_ + 2.2 * SS], fill=(255, 248, 228, 225))
glint_g = glint.filter(ImageFilter.GaussianBlur(radius=3.0 * SS))
glint_c = glint.filter(ImageFilter.GaussianBlur(radius=0.8 * SS))
g_base = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB").convert("RGBA")
glint_all = Image.alpha_composite(glint_g, glint_c)
hi_img = Image.alpha_composite(g_base, glint_all).convert("RGB")

# dust / bokeh sparkles on the left side
part = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dr = ImageDraw.Draw(part)
for _ in range(120):
    px_ = rng.uniform(10, 540) * SS
    py_ = rng.uniform(10, H - 10) * SS
    rad = rng.uniform(0.8, 3.0) * SS * 0.6
    warm = rng.random() < 0.7
    col = (255, int(185 + 45 * rng.random()), int(95 + 70 * rng.random()), int(35 + 100 * rng.random())) if warm else (170, 210, 255, int(30 + 70 * rng.random()))
    dr.ellipse([px_ - rad, py_ - rad, px_ + rad, py_ + rad], fill=col)
part = part.filter(ImageFilter.GaussianBlur(radius=1.1 * SS))
hi_img = Image.alpha_composite(hi_img.convert("RGBA"), part).convert("RGB")

# vignette + right scrim (clean dark area for the 3-column knob panel)
arr = np.asarray(hi_img).astype(np.float32) / 255.0
yy, xx = np.mgrid[0:HR, 0:WR].astype(np.float32)
xx /= SS; yy /= SS
vx = (xx - 285.0) / (W * 0.72); vy = (yy - 330.0) / (H * 0.62)
vig = 1.0 - 0.32 * np.clip((vx * vx + vy * vy) * 0.8, 0.0, 1.0)
arr *= vig[..., None]
scrim = np.clip((xx - 500.0) / 125.0, 0.0, 1.0)
arr *= (1.0 - 0.62 * scrim)[..., None] * np.array([1.0, 0.985, 0.96])[None, None, :]
scrim2 = np.clip((xx - 560.0) / 240.0, 0.0, 1.0)
arr *= (1.0 - 0.35 * scrim2)[..., None]
arr = np.clip(arr, 0, 1)
out = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

if PREVIEW:
    out.save("/tmp/dulcimer_preview.jpg", quality=92)
    print("preview /tmp/dulcimer_preview.jpg", out.size)
else:
    asset_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
    os.makedirs(asset_dir, exist_ok=True)
    png_path = os.path.join(asset_dir, "dulcimer_hero.png")
    jpg_path = os.path.join(asset_dir, "dulcimer_hero.jpg")
    rgba_path = os.path.join(asset_dir, "dulcimer_hero.rgba")
    out.save(png_path)
    out.save(jpg_path, quality=94, subsampling=0, optimize=True)
    small = Image.open(jpg_path).convert("RGB").resize((W, H), Image.LANCZOS)
    raw = np.dstack([np.asarray(small), np.full((H, W), 255, dtype=np.uint8)]).astype(np.uint8)
    raw.tofile(rgba_path)
    print("wrote", png_path, out.size, "and", rgba_path, raw.shape)
