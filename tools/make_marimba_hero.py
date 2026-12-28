#!/usr/bin/env python3
"""Ray-traced hero image for the Marimba plugin UI (numpy + Pillow).

Renders a concert marimba on a warm, dark stage from an elevated front-left
3/4 view: two staggered rows of graduated rosewood bars (long bass bars on
the left, short treble bars on the right, brass node pins), golden brass
resonator tubes hanging beneath with curved (J-bend) bottom ends sweeping
back, a walnut frame with brass corner brackets, low stretchers, tapered legs
and brass casters, and two crossed yarn mallets (crimson + ivory wool heads,
maple shafts) resting on the bars.  A polished dark stage floor carries a warm
spotlight pool with soft contact shadows and golden tube reflections.
Outputs (same convention as the other heroes):
  assets/marimba_hero.png   2080x1320 RGB (2x)
  assets/marimba_hero.jpg   2080x1320 RGB, quality 94, 4:4:4
  assets/marimba_hero.rgba  1040x660 raw RGBA (LANCZOS downscale of the JPG,
                            alpha = 255) for the Linux pkg/ui hero texture

Env: MRB_PREVIEW=1 renders at 1040x660 into /tmp/marimba_preview.jpg (fast).
"""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

PREVIEW = os.environ.get("MRB_PREVIEW") == "1"
W, H = 1040, 660
SS = 1 if PREVIEW else 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 286.0, 322.0, 1450.0
rng = np.random.default_rng(20261227)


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


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b * (1.0 - h) + a * h - k * h * (1.0 - h)


# ---- camera ----
CAM = np.array([-0.70, 1.62, 2.80], dtype=np.float64)
TGT = np.array([-0.04, -0.15, 0.02], dtype=np.float64)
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


def add_plane(axis, val, a_axis, a_lo, a_hi, b_axis, b_lo, b_hi, n, mat, extra_base=None):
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


def add_sdf(C, bound, sdf_fn, mat, steps=48, eps=0.0008, pad=1.08, aux=0.0):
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
    e = 0.0007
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


def sd_resonator(px, py, pz, xc, zc, y_top, y_arc, Rb, T, r, dirz=1.0):
    """Vertical brass tube bending in a quarter arc toward +z (dirz=+1, front row)
    or -z (dirz=-1, back row), then a straight horizontal tail."""
    rxz = np.sqrt((px - xc) ** 2 + (pz - zc) ** 2)
    d_vert = np.maximum(rxz - r, py - y_top)
    v = py - y_arc
    if dirz > 0.0:
        u = pz - (zc + Rb)
        th = np.clip(np.arctan2(-v, -u), 0.0, 0.5 * np.pi)
        dxa = u + Rb * np.cos(th)
        dya = v + Rb * np.sin(th)
        z0 = zc + Rb
        z1 = z0 + T
        qz = np.maximum(z0 - pz, np.maximum(0.0, pz - z1))
    else:
        u = pz - (zc - Rb)
        th = np.clip(np.arctan2(-v, u), 0.0, 0.5 * np.pi)
        dxa = u - Rb * np.cos(th)
        dya = v + Rb * np.sin(th)
        z0 = zc - Rb
        z1 = z0 - T
        qz = np.maximum(z1 - pz, np.maximum(0.0, pz - z0))
    d_arc = np.sqrt(dxa * dxa + dya * dya + (px - xc) ** 2) - r
    d_tail = np.sqrt((px - xc) ** 2 + (py - (y_arc - Rb)) ** 2 + qz * qz) - r
    return smin(smin(d_vert, d_arc, 0.03), d_tail, 0.035)


# ---- materials ----
(M_BAR, M_TUBE, M_LIP, M_FRAME, M_RAIL, M_BRASS, M_RUBBER, M_YARN_A, M_YARN_B,
 M_SHAFT, M_FLOOR, M_PLAQUE) = range(1, 13)

# ---- layout constants ----
N_NAT = 15
PITCH = 0.0657
X_N = -0.46 + PITCH * np.arange(N_NAT)
T_N = np.arange(N_NAT) / (N_NAT - 1.0)
L_N = 0.265 * np.power(1.0475, 14 - np.arange(N_NAT))
W_N = 0.060 - 0.017 * T_N
TH_N = 0.030 - 0.008 * T_N
YB_N = 0.027
ZF_N = 0.215
ZC_N = ZF_N - 0.5 * L_N
CY_N = YB_N + 0.5 * TH_N

SHARP_AFTER = [i for i in range(N_NAT - 1) if (i % 7) in (0, 1, 3, 4, 5)]
N_SH = len(SHARP_AFTER)
T_S = (np.array(SHARP_AFTER) + 0.5) / (N_NAT - 1.0)
X_S = X_N[SHARP_AFTER] + 0.5 * PITCH
L_S = 0.265 * np.power(1.0475, 14 - (np.array(SHARP_AFTER) + 0.5)) * 0.97
W_S = 0.050 - 0.013 * T_S
TH_S = 0.028 - 0.008 * T_S
YB_S = 0.095
ZF_S = 0.078
ZC_S = ZF_S - 0.5 * L_S
CY_S = YB_S + 0.5 * TH_S
FLOOR_Y = -0.744

# ---- rosewood bars (SDF rounded boxes) ----
for i in range(N_NAT):
    w, th = float(W_N[i]), float(TH_N[i])
    C = (float(X_N[i]), float(CY_N[i]), float(ZC_N[i]))
    hz = 0.5 * float(L_N[i])
    add_sdf(C, math.sqrt((w * 0.5) ** 2 + (th * 0.5) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz, w=w, th=th: sd_rbox(px, py, pz, C, (w * 0.5, th * 0.5, hz), 0.0062),
            M_BAR, steps=46, eps=0.0007, pad=1.02, aux=float(i))
for j in range(N_SH):
    w, th = float(W_S[j]), float(TH_S[j])
    C = (float(X_S[j]), float(CY_S[j]), float(ZC_S[j]))
    hz = 0.5 * float(L_S[j])
    add_sdf(C, math.sqrt((w * 0.5) ** 2 + (th * 0.5) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz, w=w, th=th: sd_rbox(px, py, pz, C, (w * 0.5, th * 0.5, hz), 0.0055),
            M_BAR, steps=46, eps=0.0007, pad=1.02, aux=float(100 + j))


# ---- wooden rails (oriented boxes along slanted node lines) ----
def add_rail(ax, az, bx, bz, y_lo, y_hi, half_w, mat):
    A = np.array([ax, 0.0, az]); B = np.array([bx, 0.0, bz])
    dirv = B - A
    ln = float(np.linalg.norm(dirv))
    e1 = dirv / ln
    e2 = np.array([0.0, 1.0, 0.0])
    e3 = np.cross(e1, e2)
    C = np.array([0.5 * (ax + bx), 0.5 * (y_lo + y_hi), 0.5 * (az + bz)])
    add_local_box(C, e1, e2, e3, (-0.5 * ln, 0.5 * ln), (y_lo - C[1], y_hi - C[1]), (-half_w, half_w), mat)


add_rail(-0.605, 0.094, 0.605, 0.156, -0.032, 0.027, 0.026, M_RAIL)     # main front rail
add_rail(-0.605, -0.186, 0.605, 0.011, -0.032, 0.027, 0.026, M_RAIL)    # main back rail
add_rail(-0.605, -0.033, 0.605, 0.021, 0.060, 0.095, 0.016, M_RAIL)     # sharp front rail
add_rail(-0.605, -0.304, 0.605, -0.119, 0.060, 0.095, 0.016, M_RAIL)    # sharp back rail

# ---- end panels (trapezoidal frame) ----
PANEL_H = (0.040 + 0.085) * 0.5
add_sdf((-0.57, -0.0225, -0.0565), 0.36,
        lambda px, py, pz: sd_rbox(px, py, pz, (-0.570, -0.0225, -0.0565), (0.035, 0.0625, 0.2885), 0.012),
        M_FRAME, steps=46, eps=0.0008, pad=1.03)
add_sdf((0.57, -0.0225, 0.0485), 0.30,
        lambda px, py, pz: sd_rbox(px, py, pz, (0.570, -0.0225, 0.0485), (0.035, 0.0625, 0.1835), 0.012),
        M_FRAME, steps=46, eps=0.0008, pad=1.03)

# brass corner brackets wrapping the panel top corners
for bx0, bx1 in ((-0.612, -0.531), (0.531, 0.612)):
    zs_ = ((-0.351, -0.326), (0.211, 0.238)) if bx0 < 0 else ((-0.141, -0.116), (0.211, 0.238))
    for z0, z1 in zs_:
        add_aabb((bx0, 0.026, z0), (bx1, 0.045, z1), M_BRASS)
        add_aabb((bx0, -0.030, z0), (bx1, -0.010, z1), M_BRASS)

# engraved brass plaque on the bass outer face (-x)
PLQ_X0, PLQ_X1 = -0.613, -0.604
PLQ_Y0, PLQ_Y1 = -0.066, 0.004
PLQ_Z0, PLQ_Z1 = -0.150, 0.040
add_aabb((PLQ_X0, PLQ_Y0, PLQ_Z0), (PLQ_X1, PLQ_Y1, PLQ_Z1), M_PLAQUE)

# ---- legs, stretchers, casters ----
STRETCH_Y = -0.662
LEG_BOT = -0.662
LEGS = [((-0.570, -0.080, 0.185), (-0.600, LEG_BOT, 0.215)),
        ((-0.570, -0.080, -0.285), (-0.605, LEG_BOT, -0.315)),
        ((0.570, -0.080, 0.185), (0.600, LEG_BOT, 0.215)),
        ((0.570, -0.080, -0.075), (0.605, LEG_BOT, -0.105))]
for A, B in LEGS:
    A = np.array(A); B = np.array(B)
    u = normalize(B - A)
    e2 = normalize(np.cross(u, np.array([0.0, 0.0, 1.0])))
    e3 = np.cross(u, e2)
    C = 0.5 * (A + B)
    hl = 0.5 * float(np.linalg.norm(B - A))
    add_local_box(C, u, e2, e3, (-hl, hl), (-0.031, 0.031), (-0.031, 0.031), M_FRAME)
    # brass sleeve where the stretchers meet the leg
    fx = A[0] + (B[0] - A[0]) * ((STRETCH_Y - A[1]) / (B[1] - A[1]))
    fz = A[2] + (B[2] - A[2]) * ((STRETCH_Y - A[1]) / (B[1] - A[1]))
    add_aabb((fx - 0.041, STRETCH_Y - 0.042, fz - 0.041), (fx + 0.041, STRETCH_Y + 0.042, fz + 0.041), M_BRASS)
    # caster
    bx, bz = float(B[0]), float(B[2])
    add_cyl(1, -0.686, -0.652, bx, bz, 0.015, M_BRASS, cap_lo=False, cap_hi=True)
    add_ellipsoid((bx, -0.683, bz + 0.012), (0.029, 0.022, 0.036), M_BRASS)
    add_cyl(0, bx - 0.016, bx + 0.016, -0.6965, bz + 0.012, 0.0475, M_RUBBER, cap_lo=True, cap_hi=True)
    add_cyl(0, bx - 0.021, bx + 0.021, -0.6965, bz + 0.012, 0.013, M_BRASS, cap_lo=True, cap_hi=True)

# low stretcher ring connecting the legs (below the resonator tails)
add_rail(-0.595, 0.205, 0.595, 0.205, STRETCH_Y - 0.018, STRETCH_Y + 0.018, 0.016, M_RAIL)
add_rail(-0.598, -0.305, 0.598, -0.098, STRETCH_Y - 0.018, STRETCH_Y + 0.018, 0.016, M_RAIL)
add_rail(-0.597, -0.305, -0.593, 0.205, STRETCH_Y - 0.018, STRETCH_Y + 0.018, 0.016, M_RAIL)
add_rail(0.597, -0.098, 0.593, 0.205, STRETCH_Y - 0.018, STRETCH_Y + 0.018, 0.016, M_RAIL)

# ---- golden resonator tubes with curved bottom ends ----
TUBES = []      # (xc, zc, y_top, y_arc, Rb, T, r, aux, t, dirz)
for i in range(N_NAT):
    t = float(T_N[i]); s = 1.0 - t
    xc = float(X_N[i]); zc = float(ZC_N[i])
    r = 0.0230 - 0.0060 * t
    y_top = 0.023
    V = 0.12 + 0.40 * s
    Rb = 0.058 + 0.050 * s
    T = 0.030 + 0.170 * s
    TUBES.append((xc, zc, y_top, y_top - V, Rb, T, r, float(i), t, 1.0))
for j in range(N_SH):
    t = float(T_S[j]); s = 1.0 - t
    xc = float(X_S[j]); zc = float(ZC_S[j])
    r = 0.0205 - 0.005 * t
    y_top = -0.036
    V = 0.09 + 0.37 * s
    Rb = 0.058 + 0.050 * s
    T = 0.030 + 0.150 * s
    TUBES.append((xc, zc, y_top, y_top - V, Rb, T, r, float(100 + j), t, -1.0))

for (xc, zc, y_top, y_arc, Rb, T, r, aux, t, dirz) in TUBES:
    y_mid = 0.5 * (y_top + (y_arc - Rb))
    z_mid = zc + dirz * 0.5 * (Rb + T)
    hy = 0.5 * (y_top - (y_arc - Rb))
    hz = 0.5 * (Rb + T) + r
    bound = math.sqrt(r * r + hy * hy + hz * hz) + 0.002
    add_sdf((xc, y_mid, z_mid), bound,
            lambda px, py, pz, xc=xc, zc=zc, y_top=y_top, y_arc=y_arc, Rb=Rb, T=T, r=r, dirz=dirz:
                sd_resonator(px, py, pz, xc, zc, y_top, y_arc, Rb, T, r, dirz),
            M_TUBE, steps=46, eps=0.0008, pad=1.05, aux=aux)
    # polished brass lip collar around the tube mouth
    add_cyl(1, y_top - 0.006, y_top + 0.004, xc, zc, r + 0.0045, M_LIP, cap_lo=True, cap_hi=True, aux=aux)

# ---- two crossed yarn mallets ----
R_HA = 0.050
R_HB = 0.048
H_A = np.array([-0.235, 0.1075, 0.115])
D_A = normalize(np.array([0.88, -0.10, 0.46]))
END_A = H_A + 0.42 * D_A
H_B = np.array([0.130, 0.1045, 0.045])
D_B = normalize(np.array([-0.86, 0.025, 0.50]))
END_B = H_B + 0.42 * D_B

add_ellipsoid(H_A, (R_HA, R_HA, R_HA), M_YARN_A)
add_cyl_between(H_A + D_A * 0.040, END_A, 0.0125, M_SHAFT)
add_cyl_between(H_A + D_A * 0.043, H_A + D_A * 0.064, 0.0152, M_BRASS)
add_ellipsoid(END_A + D_A * 0.004, (0.0145, 0.0145, 0.0145), M_RUBBER)

add_ellipsoid(H_B, (R_HB, R_HB, R_HB), M_YARN_B)
add_cyl_between(H_B + D_B * 0.040, END_B, 0.0120, M_SHAFT)
add_cyl_between(H_B + D_B * 0.043, H_B + D_B * 0.062, 0.0146, M_BRASS)
add_ellipsoid(END_B + D_B * 0.004, (0.0140, 0.0140, 0.0140), M_RUBBER)

# ---- polished stage floor ----
add_plane(1, FLOOR_Y, 0, -14.0, 14.0, 2, -14.0, 6.0, 1.0, M_FLOOR)

# ---- background (linear HDR-ish; only faintly visible beyond the floor) ----
yy_g = (np.arange(HR) + 0.5) / SS
xx_g = (np.arange(WR) + 0.5) / SS
Xg, Yg = np.meshgrid(xx_g, yy_g)
bg = np.zeros((HR, WR, 3))
gx = Xg; gy = Yg
bg[..., 0] = 0.003 + 0.006 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 1] = 0.006 + 0.010 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 2] = 0.014 + 0.020 * np.clip(1.0 - (gx + 300) / 800, 0, 1)
right = np.clip((gx - 45.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.78 * right[..., None])
gd = np.sqrt(((gx - 280.0) * 0.85) ** 2 + ((gy - 300.0) * 0.68) ** 2)
glow1 = np.exp(-(gd / 220.0) ** 2) * 0.22
glow2 = np.exp(-(gd / 105.0) ** 2) * 0.26
bg[..., 0] += glow1 * 1.0 + glow2 * 1.0
bg[..., 1] += glow1 * 0.33 + glow2 * 0.44
bg[..., 2] += glow1 * 0.08 + glow2 * 0.13
bg += (rng.random((HR, WR, 1)) - 0.5) * 0.008


# ---- environment ----
def env_map(rd):
    y = rd[..., 1]
    e = np.zeros_like(rd)
    up = np.clip(y * 0.5 + 0.5, 0.0, 1.0)
    low = np.array([0.012, 0.005, 0.002])
    mid = np.array([0.014, 0.011, 0.012])
    high = np.array([0.004, 0.007, 0.016])
    for c in range(3):
        e[..., c] = np.where(up < 0.52, low[c] + (mid[c] - low[c]) * (up / 0.52),
                             mid[c] + (high[c] - mid[c]) * ((up - 0.52) / 0.48))
    e += (np.exp(-((y - 0.03) / 0.10) ** 2))[..., None] * np.array([0.26, 0.075, 0.018])
    L1 = normalize([-0.46, 0.72, 0.52]); d1 = np.clip(rd @ L1, 0.0, 1.0)
    e += (d1 ** 130 * 3.4 + d1 ** 24 * 1.25 + d1 ** 5 * 0.08)[..., None] * np.array([1.0, 0.74, 0.42])
    L2 = normalize([0.62, -0.10, 0.78]); d2 = np.clip(rd @ L2, 0.0, 1.0)
    e += (d2 ** 42 * 2.0 + d2 ** 10 * 0.20)[..., None] * np.array([1.0, 0.42, 0.10])
    L3 = normalize([0.56, 0.50, 0.40]); d3 = np.clip(rd @ L3, 0.0, 1.0)
    e += (d3 ** 110 * 2.8 + d3 ** 22 * 0.45)[..., None] * np.array([0.30, 0.52, 1.0])
    L0 = normalize([-0.66, 0.10, 0.74]); d0 = np.clip(rd @ L0, 0.0, 1.0)
    e += (d0 ** 90 * 3.2 + d0 ** 18 * 1.0)[..., None] * np.array([1.0, 0.70, 0.32])
    front = np.exp(-((rd[..., 0] - 0.03) / 0.50) ** 2 - ((rd[..., 1] - 0.17) / 0.38) ** 2) * np.clip(rd[..., 2], 0.0, 1.0)
    e += front[..., None] * np.array([2.2, 1.34, 0.46]) * 0.82
    strip = np.exp(-((rd[..., 1] - 0.72) / 0.040) ** 2) * np.exp(-(rd[..., 0] / 0.13) ** 2)
    strip = np.where(rd[..., 2] > 0.2, strip, 0.0)
    e += strip[..., None] * np.array([1.0, 0.80, 0.48]) * 2.0
    # broad overhead warm softbox (gives glossy bar tops / frame a rich sheen)
    over = np.clip(rd[..., 1], 0.0, 1.0) ** 1.6 * np.exp(-((rd[..., 0] + 0.05) / 0.75) ** 2 - ((rd[..., 2] + 0.45) / 0.75) ** 2)
    e += over[..., None] * np.array([1.85, 1.42, 0.86]) * 1.0
    win = np.exp(-((rd[..., 0] + 0.28) / 0.24) ** 2 - ((rd[..., 1] - 0.46) / 0.20) ** 2) * np.clip(rd[..., 2] + 0.15, 0.0, 1.0)
    e += win[..., None] * np.array([1.3, 0.88, 0.42]) * 0.58
    back_panel = np.exp(-((rd[..., 0] + 0.25) / 0.52) ** 2 - ((rd[..., 1] - 0.60) / 0.36) ** 2)
    back_panel *= np.clip(-rd[..., 2] * 1.3 + 0.25, 0.0, 1.0)
    e += back_panel[..., None] * np.array([1.22, 1.04, 0.76]) * 0.80
    band = np.exp(-((rd[..., 1] - 0.47) / 0.085) ** 2 - ((rd[..., 0] + 0.18) / 0.55) ** 2)
    band *= np.clip(-rd[..., 2] * 1.5 + 0.1, 0.0, 1.0)
    e += band[..., None] * np.array([1.0, 0.84, 0.56]) * 1.9
    cool_back = np.exp(-((rd[..., 0] - 0.48) / 0.34) ** 2 - ((rd[..., 1] - 0.52) / 0.34) ** 2)
    cool_back *= np.clip(-rd[..., 2] * 1.4 + 0.1, 0.0, 1.0)
    e += cool_back[..., None] * np.array([0.40, 0.62, 1.0]) * 0.95
    e *= (1.0 - 0.88 * np.clip((-rd[..., 1] - 0.02) / 0.22, 0.0, 1.0))[..., None]
    down = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.7
    e += down[..., None] * np.array([0.32, 0.14, 0.05]) * 0.55
    return e


# === SHADING ===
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
velvet = np.zeros(len(P))           # yarn fuzz amount


def set_mat(mask, base, met, rgh, spec=1.0):
    albedo[mask] = base
    metallic[mask] = met
    rough[mask] = rgh
    spec_extra[mask] = spec


set_mat(mat_hit == M_LIP, (1.0, 0.60, 0.16), 1.0, 0.12, 1.0)
set_mat(mat_hit == M_BRASS, (0.96, 0.58, 0.16), 1.0, 0.19, 1.0)
set_mat(mat_hit == M_RUBBER, (0.022, 0.020, 0.019), 0.0, 0.70, 0.28)
set_mat(mat_hit == M_SHAFT, (0.60, 0.43, 0.23), 0.0, 0.28, 0.55)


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


# ---- rosewood bars ----
mb = mat_hit == M_BAR
if np.any(mb):
    pb_ = P[mb]; nb_ = N[mb].copy()
    ib = np.clip(np.rint(aux_hit[mb]).astype(np.int64), 0, 200)
    is_nat = ib < 100
    inat = np.clip(ib, 0, N_NAT - 1); ish = np.clip(ib - 100, 0, N_SH - 1)
    xc = np.where(is_nat, X_N[inat], X_S[ish])
    hw = np.where(is_nat, W_N[inat] * 0.5, W_S[ish] * 0.5)
    hth = np.where(is_nat, TH_N[inat] * 0.5, TH_S[ish] * 0.5)
    cy = np.where(is_nat, CY_N[inat], CY_S[ish])
    zfr = np.where(is_nat, ZF_N, ZF_S)
    blen = np.where(is_nat, L_N[inat], L_S[ish])
    hsh = hash1(ib.astype(np.float64) * 1.31, 5.0)
    lx = (pb_[:, 0] - xc) / hw
    dfront = zfr - pb_[:, 2]              # distance from front edge
    # rosewood grain (runs along bar length, varies across width)
    warp = (0.6 * np.sin(pb_[:, 2] * 9.0 + pb_[:, 0] * 14.0 + ib * 0.9) +
            0.35 * np.sin(pb_[:, 2] * 23.0 - pb_[:, 0] * 31.0 + ib * 1.7))
    l1 = 0.5 + 0.5 * np.sin((pb_[:, 0] - xc) * 430.0 + warp * 3.0 + ib * 0.6)
    l2 = 0.5 + 0.5 * np.sin((pb_[:, 0] - xc) * 1180.0 + warp * 6.0 + ib * 1.9)
    brd = 0.5 + 0.5 * np.sin((pb_[:, 0] - xc) * 95.0 + warp * 1.5 + ib * 0.5)
    fig = np.clip(0.38 * brd + 0.42 * l1 + 0.20 * l2, 0.0, 1.0)
    dark = np.array([0.095, 0.024, 0.010]); light = np.array([0.42, 0.145, 0.052])
    alb_b = dark[None, :] + (light - dark)[None, :] * (fig ** 1.10)[:, None]
    alb_b *= (0.84 + 0.30 * hsh)[:, None]
    top = nb_[:, 1] > 0.55
    endf = np.abs(nb_[:, 2]) > 0.55
    sidef = (np.abs(nb_[:, 0]) > 0.55) & ~endf
    # end grain: darker, matte, with faint growth rings
    rings = 0.5 + 0.5 * np.sin(lx * 11.0 + 3.0 * np.sin(pb_[:, 1] * 30.0 + ib))
    alb_b = np.where(endf[:, None], alb_b * (0.62 + 0.30 * rings)[:, None], alb_b)
    alb_b = np.where(sidef[:, None], alb_b * 0.80, alb_b)
    # brass node pins (two per bar, 0.224L from each end)
    n1z = zfr - 0.224 * blen; n2z = zfr - 0.776 * blen
    d1 = np.sqrt((pb_[:, 0] - xc) ** 2 + (pb_[:, 2] - n1z) ** 2)
    d2 = np.sqrt((pb_[:, 0] - xc) ** 2 + (pb_[:, 2] - n2z) ** 2)
    pin_r = np.where(is_nat, 0.0062, 0.0048)
    dpin = np.minimum(d1, d2)
    pin = top & (dpin < pin_r)
    ringm = top & (dpin < pin_r * 1.45) & ~pin
    alb_b = np.where(ringm[:, None], alb_b * 0.45, alb_b)
    rough_b = np.where(top, 0.050 + 0.070 * (1.0 - fig), np.where(endf, 0.34, 0.20))
    albedo[mb] = np.where(pin[:, None], np.array([0.90, 0.66, 0.26])[None, :], alb_b)
    metallic[mb] = np.where(pin, 1.0, 0.0)
    rough[mb] = np.where(pin, 0.16, rough_b)
    spec_extra[mb] = np.where(top, 3.6, np.where(endf, 0.30, 0.85))
    # gentle dome on the pins + subtle bar-to-bar tilt so each top catches light differently
    tx = hash1(ib.astype(np.float64) * 2.17, 6.0) - 0.5
    tz = hash1(ib.astype(np.float64) * 3.71, 7.0) - 0.5
    nb_[:, 0] += tx * 0.055
    nb_[:, 2] += tz * 0.045
    pin_n = pin & top
    if np.any(pin_n):
        dxp = np.where(d1 < d2, pb_[:, 0] - xc, pb_[:, 0] - xc)
        dzp = np.where(d1 < d2, pb_[:, 2] - n1z, pb_[:, 2] - n2z)
        nb_[pin_n, 0] -= (dxp[pin_n] / pin_r[pin_n]) * 0.55
        nb_[pin_n, 2] -= (dzp[pin_n] / pin_r[pin_n]) * 0.55
    N[mb] = normalize(nb_)
    ao_b = np.where(top, 0.97, 0.86)
    ao_b *= 0.86 + 0.14 * sstep(0.0, 0.03, dfront)          # slight darkening right at the front edge
    ao[mb] = ao_b

# ---- golden resonator tubes ----
mt = mat_hit == M_TUBE
if np.any(mt):
    pt_ = P[mt]; nt_ = N[mt]
    ib = np.clip(np.rint(aux_hit[mt]).astype(np.int64), 0, 200)
    hsh = hash1(ib.astype(np.float64) * 1.77, 11.0)
    hsh2 = hash1(ib.astype(np.float64) * 2.39, 12.0)
    # per-tube brass tint: warm golden <-> slightly rosier bronze
    gold = np.array([1.00, 0.60, 0.15]); rose = np.array([0.96, 0.47, 0.14])
    alb_t = gold[None, :] * (1.0 - 0.45 * hsh2[:, None]) + rose[None, :] * (0.45 * hsh2[:, None])
    alb_t *= (0.88 + 0.22 * hsh)[:, None]
    # brushed streaks: around the vertical tube or along the tail
    # vectorized via arrays indexed by aux
    TBL = np.zeros((201, 8))
    for (xc_, zc_, y_top_, y_arc_, Rb_, T_, r_, aux_i, t_, dirz_) in TUBES:
        TBL[int(aux_i)] = (xc_, zc_, y_top_, y_arc_, Rb_, T_, r_, dirz_)
    xc = TBL[ib, 0]; zc = TBL[ib, 1]; y_top = TBL[ib, 2]; y_arc = TBL[ib, 3]
    Rb = TBL[ib, 4]; Tt = TBL[ib, 5]; rt = TBL[ib, 6]
    ang = np.arctan2(pt_[:, 2] - zc, pt_[:, 0] - xc)
    on_vert = (pt_[:, 1] > y_arc - Rb * 0.5) & (np.abs(nt_[:, 1]) < 0.6)
    streak = np.where(on_vert,
                      0.5 + 0.5 * np.sin(ang * 80.0 + pt_[:, 1] * 34.0 + ib * 0.7),
                      0.5 + 0.5 * np.sin((pt_[:, 0] - xc) * 260.0 + pt_[:, 1] * 130.0 + ib * 1.3))
    alb_t *= (0.90 + 0.13 * streak)[:, None]
    rough_t = 0.085 + 0.07 * streak
    # dark open mouth at the tube top
    rad = np.sqrt((pt_[:, 0] - xc) ** 2 + (pt_[:, 2] - zc) ** 2) / rt
    topf = (nt_[:, 1] > 0.82) & (np.abs(pt_[:, 1] - (y_top + 0.004)) < 0.010)
    mouth = topf & (rad < 0.84)
    alb_t = np.where(mouth[:, None], np.array([0.014, 0.009, 0.005])[None, :], alb_t)
    rough_t = np.where(mouth, 0.75, rough_t)
    albedo[mt] = alb_t
    rough[mt] = rough_t
    metallic[mt] = np.where(mouth, 0.0, 1.0)
    spec_extra[mt] = np.where(mouth, 0.04, 1.0)
    # AO: shadowed right under the bar / rails, fully open lower down
    ao_t = 0.55 + 0.45 * np.clip((y_top - pt_[:, 1]) / 0.06, 0.0, 1.0)
    ao_t = np.where(pt_[:, 1] < y_arc, 0.88, ao_t)
    ao[mt] = ao_t
    N[mt] = normalize(nt_)

# ---- polished brass lip collars ----
ml = mat_hit == M_LIP
if np.any(ml):
    pl_ = P[ml]; nl_ = N[ml]
    ib = np.clip(np.rint(aux_hit[ml]).astype(np.int64), 0, 200)
    brush = 0.5 + 0.5 * np.sin(py[ml] * 1500.0 + px[ml] * 90.0)
    albedo[ml] *= (0.92 + 0.12 * brush)[:, None]
    rough[ml] = 0.11 + 0.05 * brush
    ao[ml] = 0.92
    # dark mouth inside the lip ring
    TBL = np.zeros((201, 8))
    for (xc_, zc_, y_top_, y_arc_, Rb_, T_, r_, aux_i, t_, dirz_) in TUBES:
        TBL[int(aux_i)] = (xc_, zc_, y_top_, y_arc_, Rb_, T_, r_, dirz_)
    xc = TBL[ib, 0]; zc = TBL[ib, 1]; y_top = TBL[ib, 2]; rt = TBL[ib, 6]
    rad = np.sqrt((pl_[:, 0] - xc) ** 2 + (pl_[:, 2] - zc) ** 2) / rt
    mouth = (nl_[:, 1] > 0.8) & (rad < 0.84)
    if np.any(mouth):
        idx = np.flatnonzero(ml)[mouth]
        albedo[idx] = (0.014, 0.009, 0.005)
        metallic[idx] = 0.0
        rough[idx] = 0.75
        spec_extra[idx] = 0.04

# ---- walnut frame panels + legs ----
mf = mat_hit == M_FRAME
if np.any(mf):
    pf = P[mf]; nf = N[mf].copy()
    u = pf[:, 2] + 0.35 * pf[:, 0]
    v = pf[:, 1] + 0.10 * pf[:, 0]
    fig, g2 = wood_fig(u, v, seed=0.4, density=1.0)
    dark = np.array([0.036, 0.014, 0.007]); light = np.array([0.185, 0.072, 0.030])
    alb_f = dark[None, :] + (light - dark)[None, :] * (fig ** 1.1)[:, None]
    alb_f *= (0.90 + 0.10 * g2)[:, None]
    topf = nf[:, 1] > 0.7
    alb_f *= np.where(topf, 1.05, 1.0)[:, None]
    albedo[mf] = alb_f
    rough[mf] = 0.26 + 0.14 * (1.0 - fig)
    spec_extra[mf] = 0.42
    ao_f = 0.74 + 0.26 * sstep(-0.085, 0.02, pf[:, 1])
    ao[mf] = ao_f

# ---- walnut rails + stretchers ----
mr = mat_hit == M_RAIL
if np.any(mr):
    pr_ = P[mr]; nr_ = N[mr]
    u = pr_[:, 0] + 0.6 * pr_[:, 2]
    v = pr_[:, 1] + 0.35 * pr_[:, 2] + 0.25 * pr_[:, 0] * 0.0
    fig, g2 = wood_fig(u * 0.8, v * 1.15 + 0.4 * pr_[:, 2], seed=1.7, density=1.0)
    dark = np.array([0.042, 0.016, 0.008]); light = np.array([0.200, 0.078, 0.032])
    alb_r = dark[None, :] + (light - dark)[None, :] * (fig ** 1.1)[:, None]
    albedo[mr] = alb_r * (0.42 + 0.58 * sstep(-0.10, 0.02, pr_[:, 1]))[:, None]
    rough[mr] = 0.28 + 0.14 * (1.0 - fig)
    spec_extra[mr] = 0.40
    ao[mr] = np.where(pr_[:, 1] < -0.3, 0.62, 0.88)

# ---- polished brass (brackets, caster parts, ferrules, sleeves) ----
mbr = mat_hit == M_BRASS
if np.any(mbr):
    brush = 0.5 + 0.5 * np.sin(px[mbr] * 34.0 + py[mbr] * 820.0 + 0.7 * np.sin(pz[mbr] * 25.0))
    albedo[mbr] *= (0.92 + 0.11 * brush)[:, None]
    rough[mbr] = 0.16 + 0.07 * brush
    ao[mbr] = np.where(N[mbr, 1] < -0.4, 0.72, 0.90)

# ---- engraved brass maker's plaque (bass outer face, faces -x) ----
mpl = mat_hit == M_PLAQUE
if np.any(mpl):
    pp = P[mpl]; np_ = N[mpl].copy()
    cy_ = 0.5 * (PLQ_Y0 + PLQ_Y1); hy_ = 0.5 * (PLQ_Y1 - PLQ_Y0)
    cz_ = 0.5 * (PLQ_Z0 + PLQ_Z1); hz_ = 0.5 * (PLQ_Z1 - PLQ_Z0)
    ly = (pp[:, 1] - cy_) / hy_; lz = (pp[:, 2] - cz_) / hz_
    brush = 0.5 + 0.5 * np.sin(pp[:, 1] * 900.0 + 0.7 * np.sin(pp[:, 2] * 30.0))
    alb_p = np.array([0.90, 0.65, 0.26])[None, :] * (0.90 + 0.12 * brush)[:, None]
    front = np_[:, 0] < -0.7
    border = np.abs(np.maximum(np.abs(ly), np.abs(lz)) - 0.88) < 0.045
    letters = (np.abs(ly) < 0.30) & (np.abs(lz) < 0.74) & (np.sin(lz * 66.0 + 0.6 * np.sin(lz * 9.0)) > -0.15) & (np.sin(lz * 13.0 + 0.8) > -0.45)
    sub = (ly < -0.48) & (ly > -0.64) & (np.abs(lz) < 0.50) & (np.sin(lz * 40.0) > 0.1)
    engr = front & (border | letters | sub)
    for ry_ in (-0.86, 0.86):
        for rz_ in (-0.86, 0.86):
            dr = np.sqrt((ly - ry_) ** 2 + (lz - rz_) ** 2)
            alb_p = np.where((dr < 0.075)[:, None], np.array([0.98, 0.80, 0.42])[None, :], alb_p)
            engr &= ~(dr < 0.10)
    alb_p[engr] = alb_p[engr] * 0.26 + np.array([0.05, 0.032, 0.014])[None, :]
    albedo[mpl] = alb_p
    rough[mpl] = np.where(engr, 0.42, 0.17 + 0.05 * brush)
    ao[mpl] = 0.88
    N[mpl] = normalize(np_)

# ---- rubber (caster wheels, mallet end caps) ----
mru = mat_hit == M_RUBBER
if np.any(mru):
    pu = P[mru]
    # subtle tread texture on the caster tyres
    tread = 0.5 + 0.5 * np.sin(np.arctan2(pu[:, 1] + 0.6965, pu[:, 2]) * 46.0)
    albedo[mru] = np.array([0.024, 0.022, 0.021])[None, :] * (0.86 + 0.28 * tread)[:, None]
    rough[mru] = 0.62 + 0.14 * tread
    ao[mru] = 0.78 + 0.22 * sstep(FLOOR_Y, -0.68, pu[:, 1])

# ---- maple mallet shafts ----
ms = mat_hit == M_SHAFT
if np.any(ms):
    ps_ = P[ms]
    gr = 0.5 + 0.5 * np.sin(ps_[:, 0] * 26.0 + ps_[:, 1] * 240.0 + ps_[:, 2] * 150.0)
    gr2 = 0.5 + 0.5 * np.sin(ps_[:, 0] * 70.0 - ps_[:, 1] * 610.0 + ps_[:, 2] * 380.0)
    albedo[ms] = np.array([0.62, 0.45, 0.24])[None, :] * (0.88 + 0.12 * gr + 0.06 * gr2)[:, None]
    rough[ms] = 0.24 + 0.10 * gr
    spec_extra[ms] = 0.60
    ao[ms] = 0.90

# ---- yarn mallet heads ----
for mat_y, hc, col in ((M_YARN_A, H_A, np.array([0.56, 0.032, 0.060])),
                       (M_YARN_B, H_B, np.array([0.86, 0.78, 0.62]))):
    my = mat_hit == mat_y
    if not np.any(my):
        continue
    pyy = P[my]; nyy = N[my].copy()
    rx = pyy[:, 0] - hc[0]; ry = pyy[:, 1] - hc[1]; rz = pyy[:, 2] - hc[2]
    rr = np.sqrt(rx * rx + ry * ry + rz * rz) + 1e-9
    lx_ = rx / rr; ly_ = ry / rr; lz_ = rz / rr
    theta = np.arctan2(lx_, lz_)
    lat = np.arcsin(np.clip(ly_, -1.0, 1.0))
    # wound-yarn meridian strands + fine fuzzy fibers
    strand = 0.5 + 0.5 * np.sin(theta * 46.0 + 1.8 * np.sin(lat * 2.6 + 0.5))
    fiber = 0.5 + 0.5 * np.sin(lat * 120.0 + 2.2 * np.sin(theta * 7.0)) * np.sin(theta * 90.0 + lat * 30.0)
    fuzz = np.clip(0.62 * strand + 0.38 * fiber, 0.0, 1.0)
    alb_y = col[None, :] * (0.70 + 0.50 * fuzz)[:, None]
    albedo[my] = alb_y
    rough[my] = 0.92 + 0.06 * fiber
    spec_extra[my] = 0.05
    velvet[my] = fuzz
    # bump along the strand tangent so the yarn wraps read as raised ridges
    tang = normalize(np.stack([np.cos(theta), np.zeros_like(theta), -np.sin(theta)], axis=-1))
    bump = np.sin(theta * 46.0 + 1.8 * np.sin(lat * 2.6 + 0.5)) * np.clip(np.cos(lat), 0.0, 1.0)
    nyy = normalize(nyy + tang * (bump * 0.12)[:, None])
    N[my] = nyy
    # soft self-occlusion toward the contact underside (yarn darkens where it meets the bar / shaft)
    ao[my] = 0.68 + 0.32 * np.clip((ly_ * 0.5 + 0.5), 0.0, 1.0) ** 0.6

# ---- polished stage floor ----
mfl = mat_hit == M_FLOOR
if np.any(mfl):
    pfl_ = P[mfl]
    xf = pfl_[:, 0]; zf = pfl_[:, 2]
    dfl_x = dxh[mfl]; dfl_y = dyh[mfl]; dfl_z = dzh[mfl]
    # dark stage floorboards running front-to-back
    bx = xf / 0.115 + 0.25 * np.sin(zf * 0.7)
    bi = np.floor(bx)
    fr = bx - bi
    seam_d = np.minimum(fr, 1.0 - fr) * 0.115
    seam = np.exp(-(seam_d / 0.0022) ** 2)
    bsh = hash1(bi * 1.37 + 0.5, 21.0)
    grn = 0.5 + 0.5 * np.sin(xf * 160.0 + 2.6 * np.sin(zf * 2.1 + bi * 1.7))
    grn2 = 0.5 + 0.5 * np.sin(xf * 520.0 + 6.0 * np.sin(zf * 1.1 + xf * 2.0))
    alb_f = np.array([0.062, 0.028, 0.012])[None, :] * (0.62 + 0.22 * grn + 0.10 * grn2)[:, None]
    alb_f *= (0.82 + 0.36 * bsh)[:, None] * (1.0 - 0.72 * seam)[:, None]
    rough_f = 0.16 + 0.10 * (1.0 - grn) + 0.25 * seam
    # warm spotlight pool
    dxc = xf + 0.08; dzc = zf - 0.02
    pool = np.exp(-(dxc / 0.78) ** 2 - (dzc / 0.56) ** 2) * 1.35 + np.exp(-(dxc / 1.30) ** 2 - (dzc / 0.95) ** 2) * 0.22
    distc = np.sqrt(xf * xf + (zf - 0.05) ** 2)
    pool *= np.exp(-(distc / 2.0) ** 2)
    light_f = np.array([1.0, 0.78, 0.52])[None, :] * pool[:, None] * 1.9 + np.array([0.012, 0.011, 0.013])[None, :]
    # soft contact shadows from casters, legs, resonator tubes and the frame
    Lx, Ly, Lz = -0.46, 0.72, 0.52
    shadow = np.zeros(len(xf))
    blob = [(-0.600, 0.227, 0.075, 0.85), (-0.605, -0.303, 0.075, 0.85),
            (0.600, 0.227, 0.075, 0.85), (0.605, -0.093, 0.075, 0.85),
            (-0.07, -0.06, 0.42, 0.30)]
    for (ox_, oz_, sg, st) in blob:
        if sg > 0.3:
            d2 = ((xf - ox_) / 1.25) ** 2 + ((zf - oz_) / 0.72) ** 2
            shadow = np.maximum(shadow, st * np.exp(-d2 / (2 * sg * sg)))
        else:
            d2 = (xf - ox_) ** 2 + (zf - oz_) ** 2
            shadow = np.maximum(shadow, st * np.exp(-d2 / (2 * sg * sg)))
    for (xc, zc, y_top, y_arc, Rb, T, r, aux_i, t, dirz) in TUBES:
        yb = y_arc - Rb
        h = yb - FLOOR_Y
        qx_ = xc - (Lx / Ly) * h
        qz_ = (zc + dirz * (Rb + 0.6 * T)) - (Lz / Ly) * h
        sg = 0.035 + 0.16 * h
        st = 0.50 * math.exp(-0.9 * h) * (1.0 if aux_i < 100 else 0.7)
        d2 = (xf - qx_) ** 2 + (zf - qz_) ** 2
        shadow = np.maximum(shadow, st * np.exp(-d2 / (2 * sg * sg)))
    shadow = np.clip(shadow, 0.0, 0.88)
    diff_f = alb_f * light_f * (1.0 - shadow)[:, None] * 1.7
    # glossy floor reflection: Fresnel environment sheen + blurred golden tube reflections
    ndv = np.clip(-dfl_y, 0.0, 1.0)
    Fres = 0.035 + 0.965 * (1.0 - ndv) ** 5
    rdx, rdy, rdz = dfl_x, -dfl_y, dfl_z
    rdv = np.stack([rdx, rdy, rdz], axis=-1)
    env_r = env_map(rdv)
    fade_r = np.exp(-(distc / 1.9) ** 2)
    glint = np.zeros(len(xf))
    for (xc, zc, y_top, y_arc, Rb, T, r, aux_i, t, dirz) in TUBES:
        h1 = 0.5 * (y_top + y_arc)
        samples = [(xc, y_arc - Rb, zc + dirz * (Rb + 0.6 * T), 1.0),
                   (xc, y_arc - 0.35 * Rb, zc + dirz * 0.35 * Rb, 1.3),
                   (xc, h1, zc, 0.75)]
        for (qx_, qy_, qz_, wgt) in samples:
            mir_y = 2.0 * FLOOR_Y - qy_
            s = (qx_ - xf) * rdx + (mir_y - FLOOR_Y) * rdy + (qz_ - zf) * rdz
            s = np.maximum(s, 0.0)
            pxr = xf + s * rdx; pyr = FLOOR_Y + s * rdy; pzr = zf + s * rdz
            d2 = (pxr - qx_) ** 2 + (pyr - mir_y) ** 2 + (pzr - qz_) ** 2
            rad = 0.030 + 0.040 * s
            glint += wgt * np.exp(-d2 / (2.0 * rad * rad)) * np.exp(-s * 0.50) / (1.0 + 0.8 * s)
    refl_col = env_r * (0.42 * fade_r)[:, None] + glint[:, None] * np.array([1.0, 0.66, 0.27])[None, :] * (3.4 * fade_r)[:, None]
    spec_f = refl_col * Fres[:, None] * (1.0 - 0.45 * np.clip(rough_f, 0.0, 1.0))[:, None]
    lit_f = diff_f + spec_f
    albedo[mfl] = 0.0; metallic[mfl] = 0.0; rough[mfl] = 0.2; ao[mfl] = 1.0
    # store partial result directly (floor is self-lit)
    floor_lit = np.zeros((len(P), 3))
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
    (normalize([-0.46, 0.72, 0.52]), np.array([1.0, 0.82, 0.56]), 2.4),
    (normalize([0.56, 0.50, 0.40]), np.array([0.62, 0.74, 0.96]), 0.90),
    (normalize([0.22, 0.22, 0.95]), np.array([1.0, 0.74, 0.46]), 0.75),
]
for Ldir, Lcol, Lint in LIGHTS:
    ndl = np.clip(N @ Ldir, 0.0, 1.0)
    Hvec = normalize(Ldir + V)
    ndh = np.clip(np.sum(N * Hvec, axis=-1), 0.0, 1.0)
    expo = 30.0 + 240.0 * (1.0 - np.clip(rough, 0.05, 0.95)) ** 2
    spec_direct = (ndh ** expo) * Lint * (1.0 - 0.97 * velvet)
    tint = np.where(metallic[:, None] > 0.5, albedo, np.ones_like(albedo))
    spec_env += (spec_direct * ndl)[:, None] * tint * (0.04 + 0.96 * metallic)[:, None] * 0.24
    diffuse += (albedo * (1.0 - metallic)[:, None] * ndl[:, None] * Lint * 0.55) * (Lcol[None, :] / max(Lcol.max(), 1e-6))

amb_col = np.array([0.034, 0.028, 0.024])
diffuse += albedo * (1.0 - metallic)[:, None] * amb_col[None, :] * 0.5
# warm floor-pool bounce light from below (brass tubes, frame undersides)
bounce = np.clip(0.5 - 0.5 * N[:, 1], 0.0, 1.0) * np.exp(-((px + 0.08) / 1.05) ** 2) * np.clip((py - FLOOR_Y) / 1.0, 0.0, 1.0)
bounce_col = np.array([0.26, 0.115, 0.040])
spec_env += (bounce * metallic)[:, None] * bounce_col[None, :] * 0.75
# velvet rim sheen on the yarn mallet heads
diffuse += (velvet * (1.0 - ndv) ** 2 * spec_extra)[:, None] * albedo * 0.6

lit = spec_env * (0.55 + 0.45 * metallic)[:, None] + diffuse
lit *= ao[:, None]
lit = np.where((mat_hit == M_FLOOR)[:, None], floor_lit, lit)
lit = np.clip(lit * 1.12, 0.0, 7.5)
TON = np.array([1.07, 1.0, 0.84])[None, :]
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
bloom = (b1 * 0.62 + b2 * 0.38) * np.array([1.0, 0.86, 0.68], dtype=np.float32)[None, None, :]
arr = np.clip(arr + bloom, 0.0, 1.0)

# warm stage-light haze + soft diagonal beams behind/above the instrument (screen space)
yy_, xx_ = np.mgrid[0:HR, 0:WR].astype(np.float32)
xx_ = xx_ / SS; yy_ = yy_ / SS
halo = np.exp(-(((xx_ - 240.0) / 250.0) ** 2 + ((yy_ - 140.0) / 185.0) ** 2))
haze = halo * 0.075
for (cx_, w_, sl_, amt_) in ((90.0, 58.0, 0.44, 0.060), (215.0, 44.0, 0.28, 0.050),
                             (330.0, 74.0, 0.10, 0.030)):
    bx_ = xx_ - (cx_ + sl_ * (yy_ - 60.0))
    haze += np.exp(-(bx_ / w_) ** 2) * np.exp(-((yy_ - 200.0) / 250.0) ** 2) * amt_
haze *= np.clip((1.0 - (xx_ - 430.0) / 130.0), 0.0, 1.0)
arr = np.clip(arr + haze[..., None] * np.array([1.0, 0.74, 0.44], dtype=np.float32)[None, None, :], 0.0, 1.0)

# subtle four-point glints on the brightest brass highlights (left side only)
lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
glint_im = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dgl = ImageDraw.Draw(glint_im)
cand = []
for gy0 in range(120, 500, 56):
    for gx0 in range(40, 500, 56):
        if gx0 + 56 > WR or gy0 + 56 > HR:
            continue
        sub = lum[gy0 * SS: (gy0 + 56) * SS, gx0 * SS: (gx0 + 56) * SS]
        k = int(np.argmax(sub))
        v = float(sub.ravel()[k])
        if v > 0.80:
            yy_, xx_ = divmod(k, sub.shape[1])
            cand.append((v, (gx0 * SS) + xx_, (gy0 * SS) + yy_))
cand.sort(reverse=True)
for v, cx_, cy_ in cand[:6]:
    length = (8.0 + 14.0 * (v - 0.80) / 0.20) * SS
    wdt = max(1, int(round(0.9 * SS)))
    a = int(140 + 80 * (v - 0.80) / 0.20)
    dgl.line([(cx_ - length, cy_), (cx_ + length, cy_)], fill=(255, 232, 180, a), width=wdt)
    dgl.line([(cx_, cy_ - length), (cx_, cy_ + length)], fill=(255, 232, 180, a), width=wdt)
    dgl.ellipse([cx_ - 2.2 * SS, cy_ - 2.2 * SS, cx_ + 2.2 * SS, cy_ + 2.2 * SS], fill=(255, 244, 214, 225))
glint_g = glint_im.filter(ImageFilter.GaussianBlur(radius=3.0 * SS))
glint_c = glint_im.filter(ImageFilter.GaussianBlur(radius=0.8 * SS))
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
    warm = rng.random() < 0.8
    col = (255, int(185 + 45 * rng.random()), int(95 + 70 * rng.random()), int(35 + 100 * rng.random())) if warm else (170, 210, 255, int(30 + 60 * rng.random()))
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
scrim = np.clip((xx - 495.0) / 110.0, 0.0, 1.0)
arr *= (1.0 - 0.72 * scrim)[..., None] * np.array([1.0, 0.98, 0.95])[None, None, :]
arr = np.clip(arr, 0, 1)
out = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

if PREVIEW:
    out.save("/tmp/marimba_preview.jpg", quality=92)
    print("preview /tmp/marimba_preview.jpg", out.size)
else:
    asset_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
    os.makedirs(asset_dir, exist_ok=True)
    png_path = os.path.join(asset_dir, "marimba_hero.png")
    jpg_path = os.path.join(asset_dir, "marimba_hero.jpg")
    rgba_path = os.path.join(asset_dir, "marimba_hero.rgba")
    out.save(png_path)
    out.save(jpg_path, quality=94, subsampling=0, optimize=True)
    small = Image.open(jpg_path).convert("RGB").resize((W, H), Image.LANCZOS)
    raw = np.dstack([np.asarray(small), np.full((H, W), 255, dtype=np.uint8)]).astype(np.uint8)
    raw.tofile(rgba_path)
    print("wrote", png_path, out.size, "and", rgba_path, raw.shape)
