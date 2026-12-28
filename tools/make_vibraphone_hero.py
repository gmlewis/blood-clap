#!/usr/bin/env python3
"""Ray-traced hero image for the Vibraphone plugin UI (numpy + Pillow).

Renders a concert vibraphone on a warm dark stage from an elevated front-left
3/4 view: two staggered rows of graduated SILVER/ALUMINUM alloy bars (brushed
and polished, blue-silver reflections, dark grommet node pins), gleaming
GOLD/BRASS resonator tubes with curved (J-bend) bottom ends, and the signature
MOTOR TREMOLO assembly: two staggered rows of round 3-vane rotating fan discs
on spindles at the upper portion of the resonators, linked by brass bevel gears
to a slim polished-steel drive shaft, which is driven through a small pulley
belt by a dark gunmetal motor housing (finned barrel + brass nameplate) bolted
to the front-left of a dark ebony frame with brass corner brackets, inlay,
engraved maker's plaque, low stretchers, tapered legs and brass casters.  Two
crossed yarn mallets (royal blue + golden yellow wool heads, rattan shafts)
rest on the bars.  A glossy near-black stage floor carries a warm spotlight
pool, soft contact shadows and shallow golden / cool silver reflections.

Outputs (same convention as the other heroes):
  assets/vibraphone_hero.png   2080x1320 RGB (2x)
  assets/vibraphone_hero.jpg   2080x1320 RGB, quality 94, 4:4:4
  assets/vibraphone_hero.rgba  1040x660 raw RGBA (LANCZOS downscale of the JPG,
                               alpha = 255) for the Linux pkg/ui hero texture

Display coordinates (1040x660, top-left origin, for GUI hit-testing):
  vibraphone artwork bounds   x ~ 10..565, y ~ 135..615
  bar / mallet zone           x ~ 80..560, y ~ 140..335
  fan / tremolo row           x ~ 85..505, y ~ 285..370  (discs + drive shaft)
  motor housing + nameplate   x ~ 30..105, y ~ 345..415
  tube / curved-end zone      x ~ 100..490, y ~ 330..565
  pulse center (bar row)      ~ (295, 265)   (current GUI top_pt(300, 235) is fine)
  recommended click region    x 25..562, y 135..600 (click target center ~ (292, 330))
  right scrim starts          x ~ 500, clean dark by x ~ 625; knob panel x 552..1000

Env: VIB_PREVIEW=1 renders at 1040x660 into /tmp/vibraphone_preview.jpg (fast).
"""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

PREVIEW = os.environ.get("VIB_PREVIEW") == "1"
W, H = 1040, 660
SS = 1 if PREVIEW else 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 272.0, 324.0, 1570.0
rng = np.random.default_rng(20261231)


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


# ---- camera (elevated front-left 3/4 view; instrument fills the left ~55%) ----
CAM = np.array([-0.66, 1.88, 2.55], dtype=np.float64)
TGT = np.array([-0.02, -0.19, 0.0], dtype=np.float64)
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


def sd_torus_y(px, py, pz, xc, yc, zc, Rmaj, rmin):
    """Horizontal torus ring (axis along y) centred at (xc, yc, zc)."""
    q = np.sqrt((px - xc) ** 2 + (pz - zc) ** 2) - Rmaj
    return np.sqrt(q * q + (py - yc) ** 2) - rmin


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
 M_SHAFT, M_FLOOR, M_PLAQUE, M_VANE, M_FAN_HUB, M_STEEL, M_GEAR, M_MOTOR,
 M_MOTOR_PLAQUE, M_BELT) = range(1, 20)

# ---- layout constants ----
N_NAT = 15
PITCH = 0.0580
X_N = -0.5 * PITCH * (N_NAT - 1) + PITCH * np.arange(N_NAT)
T_N = np.arange(N_NAT) / (N_NAT - 1.0)
L_N = 0.245 * np.power(1.0475, 14 - np.arange(N_NAT))
W_N = 0.050 - 0.013 * T_N
TH_N = 0.026 - 0.007 * T_N
YB_N = 0.027
ZF_N = 0.205
ZC_N = ZF_N - 0.5 * L_N
CY_N = YB_N + 0.5 * TH_N

SHARP_AFTER = [i for i in range(N_NAT - 1) if (i % 7) in (0, 1, 3, 4, 5)]
N_SH = len(SHARP_AFTER)
T_S = (np.array(SHARP_AFTER) + 0.5) / (N_NAT - 1.0)
X_S = X_N[SHARP_AFTER] + 0.5 * PITCH
L_S = 0.245 * np.power(1.0475, 14 - (np.array(SHARP_AFTER) + 0.5)) * 0.97
W_S = 0.044 - 0.011 * T_S
TH_S = 0.024 - 0.006 * T_S
YB_S = 0.094
ZF_S = 0.088
ZC_S = ZF_S - 0.5 * L_S
CY_S = YB_S + 0.5 * TH_S
FLOOR_Y = -0.710

# fan / drive-train layout (two aligned rows of spinning vanes)
Z_FAN_N, Y_FAN_N, R_FAN_N = 0.196, -0.045, 0.0285
Z_FAN_S, Y_FAN_S, R_FAN_S = 0.075, -0.078, 0.0255
Y_SHAFT_N = -0.010
Y_SHAFT_S = -0.043

# ---- silver/aluminum bars (SDF rounded boxes) ----
for i in range(N_NAT):
    w, th = float(W_N[i]), float(TH_N[i])
    C = (float(X_N[i]), float(CY_N[i]), float(ZC_N[i]))
    hz = 0.5 * float(L_N[i])
    add_sdf(C, math.sqrt((w * 0.5) ** 2 + (th * 0.5) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz, w=w, th=th: sd_rbox(px, py, pz, C, (w * 0.5, th * 0.5, hz), 0.0058),
            M_BAR, steps=46, eps=0.0007, pad=1.02, aux=float(i))
for j in range(N_SH):
    w, th = float(W_S[j]), float(TH_S[j])
    C = (float(X_S[j]), float(CY_S[j]), float(ZC_S[j]))
    hz = 0.5 * float(L_S[j])
    add_sdf(C, math.sqrt((w * 0.5) ** 2 + (th * 0.5) ** 2 + hz ** 2) + 0.001,
            lambda px, py, pz, C=C, hz=hz, w=w, th=th: sd_rbox(px, py, pz, C, (w * 0.5, th * 0.5, hz), 0.0052),
            M_BAR, steps=46, eps=0.0007, pad=1.02, aux=float(100 + j))


# ---- dark ebony rails (oriented boxes along slanted node lines) ----
def add_rail(ax, az, bx, bz, y_lo, y_hi, half_w, mat):
    A = np.array([ax, 0.0, az]); B = np.array([bx, 0.0, bz])
    dirv = B - A
    ln = float(np.linalg.norm(dirv))
    e1 = dirv / ln
    e2 = np.array([0.0, 1.0, 0.0])
    e3 = np.cross(e1, e2)
    C = np.array([0.5 * (ax + bx), 0.5 * (y_lo + y_hi), 0.5 * (az + bz)])
    add_local_box(C, e1, e2, e3, (-0.5 * ln, 0.5 * ln), (y_lo - C[1], y_hi - C[1]), (-half_w, half_w), mat)


add_rail(-0.475, 0.105, 0.475, 0.170, -0.016, 0.027, 0.022, M_RAIL)     # natural front rail
add_rail(-0.475, -0.200, 0.475, 0.020, -0.016, 0.027, 0.022, M_RAIL)    # natural back rail
add_rail(-0.475, 0.010, 0.475, 0.070, 0.060, 0.095, 0.016, M_RAIL)      # sharp front rail
add_rail(-0.475, -0.305, 0.475, -0.115, 0.060, 0.095, 0.016, M_RAIL)    # sharp back rail

# ---- end panels (trapezoidal ebony frame) ----
add_sdf((-0.475, -0.0225, -0.050), 0.315,
        lambda px, py, pz: sd_rbox(px, py, pz, (-0.475, -0.0225, -0.050), (0.034, 0.0625, 0.295), 0.012),
        M_FRAME, steps=46, eps=0.0008, pad=1.03)
add_sdf((0.475, -0.0225, 0.060), 0.205,
        lambda px, py, pz: sd_rbox(px, py, pz, (0.475, -0.0225, 0.060), (0.034, 0.0625, 0.185), 0.012),
        M_FRAME, steps=46, eps=0.0008, pad=1.03)

# riser blocks on the panel tops carrying the raised sharp rails
for sx in (-0.475, 0.475):
    zs_ = (-0.305, 0.010) if sx < 0 else (-0.115, 0.070)
    for z0 in zs_:
        add_aabb((sx - 0.030, 0.038, z0 - 0.026), (sx + 0.030, 0.062, z0 + 0.026), M_FRAME)
        add_aabb((sx - 0.031, 0.060, z0 - 0.027), (sx + 0.031, 0.064, z0 + 0.027), M_BRASS)

# brass corner brackets wrapping the panel top/bottom corners
for bx0, bx1 in ((-0.515, -0.435), (0.435, 0.515)):
    zs_ = ((-0.345, -0.318), (0.218, 0.245)) if bx0 < 0 else ((-0.125, -0.098), (0.218, 0.245))
    for z0, z1 in zs_:
        add_aabb((bx0, 0.026, z0), (bx1, 0.044, z1), M_BRASS)
        add_aabb((bx0, -0.032, z0), (bx1, -0.014, z1), M_BRASS)

# engraved brass maker's plaque on the bass outer face (-x)
PLQ_X0, PLQ_X1 = -0.516, -0.508
PLQ_Y0, PLQ_Y1 = -0.074, 0.006
PLQ_Z0, PLQ_Z1 = -0.170, 0.060
add_aabb((PLQ_X0, PLQ_Y0, PLQ_Z0), (PLQ_X1, PLQ_Y1, PLQ_Z1), M_PLAQUE)

# ---- legs, stretchers, casters ----
STRETCH_Y = -0.628
LEG_BOT = -0.628
LEGS = [((-0.475, -0.080, 0.190), (-0.505, LEG_BOT, 0.220)),
        ((-0.475, -0.080, -0.285), (-0.510, LEG_BOT, -0.315)),
        ((0.475, -0.080, 0.190), (0.505, LEG_BOT, 0.220)),
        ((0.475, -0.080, -0.080), (0.510, LEG_BOT, -0.110))]
for A, B in LEGS:
    A = np.array(A); B = np.array(B)
    u = normalize(B - A)
    e2 = normalize(np.cross(u, np.array([0.0, 0.0, 1.0])))
    e3 = np.cross(u, e2)
    C = 0.5 * (A + B)
    hl = 0.5 * float(np.linalg.norm(B - A))
    add_local_box(C, u, e2, e3, (-hl, hl), (-0.029, 0.029), (-0.029, 0.029), M_FRAME)
    fx = A[0] + (B[0] - A[0]) * ((STRETCH_Y - A[1]) / (B[1] - A[1]))
    fz = A[2] + (B[2] - A[2]) * ((STRETCH_Y - A[1]) / (B[1] - A[1]))
    add_aabb((fx - 0.039, STRETCH_Y - 0.040, fz - 0.039), (fx + 0.039, STRETCH_Y + 0.040, fz + 0.039), M_BRASS)
    bx, bz = float(B[0]), float(B[2])
    add_cyl(1, -0.652, -0.618, bx, bz, 0.015, M_BRASS, cap_lo=False, cap_hi=True)
    add_ellipsoid((bx, -0.649, bz + 0.012), (0.029, 0.022, 0.036), M_BRASS)
    add_cyl(0, bx - 0.016, bx + 0.016, -0.6625, bz + 0.012, 0.0475, M_RUBBER, cap_lo=True, cap_hi=True)
    add_cyl(0, bx - 0.021, bx + 0.021, -0.6625, bz + 0.012, 0.013, M_BRASS, cap_lo=True, cap_hi=True)

add_rail(-0.500, 0.210, 0.500, 0.210, STRETCH_Y - 0.017, STRETCH_Y + 0.017, 0.015, M_RAIL)
add_rail(-0.503, -0.315, 0.503, -0.110, STRETCH_Y - 0.017, STRETCH_Y + 0.017, 0.015, M_RAIL)
add_rail(-0.502, -0.315, -0.498, 0.210, STRETCH_Y - 0.017, STRETCH_Y + 0.017, 0.015, M_RAIL)
add_rail(0.502, -0.110, 0.498, 0.210, STRETCH_Y - 0.017, STRETCH_Y + 0.017, 0.015, M_RAIL)

# ---- gleaming gold/brass resonator tubes with curved bottom ends ----
TUBES = []      # (xc, zc, y_top, y_arc, Rb, T, r, aux, t, dirz)
for i in range(N_NAT):
    t = float(T_N[i]); s = 1.0 - t
    xc = float(X_N[i]); zc = float(ZC_N[i])
    r = 0.0225 - 0.006 * t
    y_top = -0.032
    V = 0.085 + 0.34 * s
    Rb = 0.050 + 0.045 * s
    TT = 0.030 + 0.160 * s
    TUBES.append((xc, zc, y_top, y_top - V, Rb, TT, r, float(i), t, 1.0))
for j in range(N_SH):
    t = float(T_S[j]); s = 1.0 - t
    xc = float(X_S[j]); zc = float(ZC_S[j])
    r = 0.0200 - 0.005 * t
    y_top = -0.070
    V = 0.060 + 0.28 * s
    Rb = 0.048 + 0.040 * s
    TT = 0.030 + 0.140 * s
    TUBES.append((xc, zc, y_top, y_top - V, Rb, TT, r, float(100 + j), t, -1.0))

for (xc, zc, y_top, y_arc, Rb, TT, r, aux, t, dirz) in TUBES:
    y_mid = 0.5 * (y_top + (y_arc - Rb))
    z_mid = zc + dirz * 0.5 * (Rb + TT)
    hy = 0.5 * (y_top - (y_arc - Rb))
    hz = 0.5 * (Rb + TT) + r
    bound = math.sqrt(r * r + hy * hy + hz * hz) + 0.002
    add_sdf((xc, y_mid, z_mid), bound,
            lambda px, py, pz, xc=xc, zc=zc, y_top=y_top, y_arc=y_arc, Rb=Rb, TT=TT, r=r, dirz=dirz:
                sd_resonator(px, py, pz, xc, zc, y_top, y_arc, Rb, TT, r, dirz),
            M_TUBE, steps=46, eps=0.0008, pad=1.05, aux=aux)
    add_cyl(1, y_top - 0.006, y_top + 0.004, xc, zc, r + 0.0045, M_LIP, cap_lo=True, cap_hi=True, aux=aux)

# ---- MOTOR TREMOLO: rows of rotating 3-vane fan discs on spindles ----
def add_fan(xc, yc, zc, R, phase, aux, n_blades=3):
    Rmaj, rmin = R - 0.0036, 0.0030
    add_sdf((xc, yc, zc), R + 0.002,
            lambda px, py, pz, xc=xc, yc=yc, zc=zc, Rmaj=Rmaj, rmin=rmin: sd_torus_y(px, py, pz, xc, yc, zc, Rmaj, rmin),
            M_VANE, steps=36, eps=0.0006, pad=1.05, aux=aux)
    add_cyl(1, yc - 0.0065, yc + 0.0065, xc, zc, R * 0.26, M_FAN_HUB, cap_lo=True, cap_hi=True, aux=aux)
    for k in range(n_blades):
        a = phase + 2.0 * math.pi * k / n_blades
        e1 = np.array([math.cos(a), 0.0, math.sin(a)])
        e2 = np.array([0.0, 1.0, 0.0])
        e3 = np.cross(e1, e2)
        C = np.array([xc, yc, zc]) + e1 * (R * 0.54)
        add_local_box(C, e1, e2, e3, (-R * 0.365, R * 0.365), (-0.0027, 0.0027), (-R * 0.31, R * 0.31), M_VANE, aux=aux)


for i in range(N_NAT):
    xc = float(X_N[i]); zc = float(Z_FAN_N); yc = float(Y_FAN_N); R = float(R_FAN_N)
    zc_t = float(ZC_N[i]); y_top = -0.032
    phase = 0.45 + 1.9 * float(hash1(i * 1.73 + 0.3, 4.0))
    add_fan(xc, yc, zc, R, phase, float(i))
    add_cyl(1, -0.052, -0.004, xc, zc, 0.0040, M_STEEL, cap_lo=True, cap_hi=True)
    add_cyl(1, Y_SHAFT_N - 0.007, Y_SHAFT_N + 0.007, xc, zc, 0.0098, M_GEAR, cap_lo=True, cap_hi=True, aux=float(i))
    add_cyl(2, zc_t, zc, xc, y_top + 0.004, 0.0054, M_BRASS, cap_lo=False, cap_hi=True)
    add_cyl(1, y_top - 0.002, y_top + 0.010, xc, zc, 0.0066, M_BRASS, cap_lo=False, cap_hi=True)
for j in range(N_SH):
    xc = float(X_S[j]); zc = float(Z_FAN_S); yc = float(Y_FAN_S); R = float(R_FAN_S)
    zc_t = float(ZC_S[j]); y_top = -0.070
    phase = 0.8 + 2.1 * float(hash1(j * 1.97 + 7.3, 9.0))
    add_fan(xc, yc, zc, R, phase, float(100 + j))
    add_cyl(1, -0.086, -0.036, xc, zc, 0.0035, M_STEEL, cap_lo=True, cap_hi=True)
    add_cyl(1, Y_SHAFT_S - 0.006, Y_SHAFT_S + 0.006, xc, zc, 0.0088, M_GEAR, cap_lo=True, cap_hi=True, aux=float(100 + j))
    add_cyl(2, zc_t, zc, xc, y_top + 0.004, 0.0050, M_BRASS, cap_lo=False, cap_hi=True)
    add_cyl(1, y_top - 0.002, y_top + 0.010, xc, zc, 0.0062, M_BRASS, cap_lo=False, cap_hi=True)

# slim dark tremolo rail carrying the drive shaft + brass bearings / struts
add_aabb((-0.458, -0.024, 0.177), (0.442, -0.004, 0.191), M_RAIL)
add_aabb((-0.466, -0.027, 0.174), (-0.452, -0.001, 0.194), M_BRASS)
add_aabb((0.436, -0.027, 0.174), (0.450, -0.001, 0.194), M_BRASS)
for pxb in (-0.377, 0.377):
    add_aabb((pxb - 0.012, -0.028, 0.182), (pxb + 0.012, -0.002, 0.206), M_BRASS)
add_cyl(2, 0.100, 0.178, -0.452, -0.014, 0.007, M_BRASS, cap_lo=False, cap_hi=True)
add_cyl(2, 0.162, 0.178, 0.440, -0.014, 0.007, M_BRASS, cap_lo=False, cap_hi=True)

# polished steel drive shafts through the brass bevel gears
add_cyl(0, -0.445, 0.432, Y_SHAFT_N, Z_FAN_N, 0.0055, M_STEEL, cap_lo=False, cap_hi=True)
add_cyl(0, -0.435, 0.425, Y_SHAFT_S, Z_FAN_S, 0.0045, M_STEEL, cap_lo=False, cap_hi=True)

# ---- small motor housing with finned barrel + brass nameplate (front-left) ----
MOT_XC, MOT_YC, MOT_ZC = -0.489, -0.040, 0.262
add_sdf((MOT_XC, MOT_YC, MOT_ZC), 0.075,
        lambda px, py, pz: sd_rbox(px, py, pz, (MOT_XC, MOT_YC, MOT_ZC), (0.052, 0.034, 0.030), 0.009),
        M_MOTOR, steps=46, eps=0.0008, pad=1.06)
add_cyl(0, -0.548, -0.444, 0.012, 0.256, 0.021, M_MOTOR, cap_lo=True, cap_hi=True)
for xf in (-0.532, -0.508, -0.484, -0.460):
    add_cyl(0, xf - 0.0026, xf + 0.0026, 0.012, 0.256, 0.0235, M_BRASS, cap_lo=True, cap_hi=True)
add_cyl(0, -0.556, -0.548, 0.012, 0.256, 0.0235, M_BRASS, cap_lo=True, cap_hi=True)
add_cyl(0, -0.444, -0.436, 0.012, 0.256, 0.0235, M_BRASS, cap_lo=True, cap_hi=True)
PLQ_M_X0, PLQ_M_X1 = -0.526, -0.452
PLQ_M_Y0, PLQ_M_Y1 = -0.068, -0.030
add_aabb((PLQ_M_X0, PLQ_M_Y0, 0.2905), (PLQ_M_X1, PLQ_M_Y1, 0.2965), M_MOTOR_PLAQUE)

# motor output pulley, shaft pulley and rubber drive belt
add_cyl(0, -0.443, -0.431, -0.036, 0.256, 0.0170, M_STEEL, cap_lo=True, cap_hi=True)
add_cyl(0, -0.445, -0.431, Y_SHAFT_N, 0.196, 0.0125, M_BRASS, cap_lo=True, cap_hi=True)
add_cyl_between((-0.438, -0.019, 0.256), (-0.438, 0.0025, 0.196), 0.0030, M_BELT)
add_cyl_between((-0.438, -0.053, 0.256), (-0.438, -0.0225, 0.196), 0.0030, M_BELT)

# ---- two crossed yarn mallets (royal blue + golden yellow heads) ----
R_HA = 0.050
R_HB = 0.048
H_A = np.array([-0.195, 0.1015, 0.145])
D_A = normalize(np.array([0.88, -0.10, 0.46]))
END_A = H_A + 0.41 * D_A
H_B = np.array([0.125, 0.0960, 0.140])
D_B = normalize(np.array([-0.86, 0.025, 0.50]))
END_B = H_B + 0.41 * D_B

add_ellipsoid(H_A, (R_HA, R_HA, R_HA), M_YARN_A)
add_cyl_between(H_A + D_A * 0.040, END_A, 0.0122, M_SHAFT)
add_cyl_between(H_A + D_A * 0.043, H_A + D_A * 0.064, 0.0152, M_BRASS)
add_ellipsoid(END_A + D_A * 0.004, (0.0145, 0.0145, 0.0145), M_RUBBER)

add_ellipsoid(H_B, (R_HB, R_HB, R_HB), M_YARN_B)
add_cyl_between(H_B + D_B * 0.040, END_B, 0.0118, M_SHAFT)
add_cyl_between(H_B + D_B * 0.043, H_B + D_B * 0.062, 0.0146, M_BRASS)
add_ellipsoid(END_B + D_B * 0.004, (0.0140, 0.0140, 0.0140), M_RUBBER)

# ---- polished dark stage floor ----
add_plane(1, FLOOR_Y, 0, -14.0, 14.0, 2, -14.0, 6.0, 1.0, M_FLOOR)

# ---- background (linear HDR-ish; cool midnight stage with a warm amber pool) ----
yy_g = (np.arange(HR) + 0.5) / SS
xx_g = (np.arange(WR) + 0.5) / SS
Xg, Yg = np.meshgrid(xx_g, yy_g)
bg = np.zeros((HR, WR, 3))
gx = Xg; gy = Yg
fade_bg = np.clip(1.0 - (gx + 300) / 800, 0, 1)
bg[..., 0] = 0.0025 + 0.004 * fade_bg
bg[..., 1] = 0.0045 + 0.007 * fade_bg
bg[..., 2] = 0.012 + 0.022 * fade_bg
right = np.clip((gx - 45.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.80 * right[..., None])
gd = np.sqrt(((gx - 270.0) * 0.85) ** 2 + ((gy - 300.0) * 0.68) ** 2)
glow1 = np.exp(-(gd / 225.0) ** 2) * 0.24
glow2 = np.exp(-(gd / 105.0) ** 2) * 0.27
bg[..., 0] += glow1 * 1.0 + glow2 * 1.0
bg[..., 1] += glow1 * 0.36 + glow2 * 0.48
bg[..., 2] += glow1 * 0.10 + glow2 * 0.18
cool_halo = np.exp(-(((gx - 165.0) / 250.0) ** 2 + ((gy - 145.0) / 180.0) ** 2)) * 0.20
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
    e *= (1.0 - 0.86 * np.clip((-rd[..., 1] - 0.02) / 0.22, 0.0, 1.0))[..., None]
    down = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.7
    e += down[..., None] * np.array([0.55, 0.27, 0.10]) * 0.72
    # warm spotlight-pool / cool rim reflections in the lower hemisphere (gold tube highlights)
    dn = np.clip(-rd[..., 1], 0.0, 1.0) ** 0.45
    fl1 = np.exp(-((rd[..., 0] + 0.30) / 0.30) ** 2 - ((rd[..., 2] - 0.72) / 0.50) ** 2) * dn
    e += fl1[..., None] * np.array([1.00, 0.62, 0.24]) * 2.3
    fl2 = np.exp(-((rd[..., 0] - 0.52) / 0.34) ** 2 - ((rd[..., 2] - 0.55) / 0.50) ** 2) * dn
    e += fl2[..., None] * np.array([1.00, 0.46, 0.13]) * 1.35
    fl3 = np.exp(-((rd[..., 0] - 0.02) / 0.26) ** 2 - ((rd[..., 2] + 0.78) / 0.42) ** 2) * dn
    e += fl3[..., None] * np.array([0.30, 0.52, 0.95]) * 1.35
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


set_mat(mat_hit == M_LIP, (1.0, 0.62, 0.18), 1.0, 0.10, 1.0)
set_mat(mat_hit == M_BRASS, (0.97, 0.62, 0.20), 1.0, 0.17, 1.0)
set_mat(mat_hit == M_RUBBER, (0.020, 0.019, 0.019), 0.0, 0.68, 0.30)
set_mat(mat_hit == M_SHAFT, (0.60, 0.42, 0.21), 0.0, 0.30, 0.50)
set_mat(mat_hit == M_STEEL, (0.87, 0.90, 0.95), 1.0, 0.075, 1.0)
set_mat(mat_hit == M_FAN_HUB, (0.96, 0.66, 0.22), 1.0, 0.16, 1.0)
set_mat(mat_hit == M_GEAR, (0.95, 0.64, 0.22), 1.0, 0.18, 1.0)
set_mat(mat_hit == M_BELT, (0.016, 0.016, 0.018), 0.0, 0.55, 0.35)
set_mat(mat_hit == M_MOTOR, (0.105, 0.118, 0.145), 1.0, 0.28, 1.0)
set_mat(mat_hit == M_MOTOR_PLAQUE, (0.92, 0.68, 0.28), 1.0, 0.17, 1.0)
set_mat(mat_hit == M_PLAQUE, (0.90, 0.65, 0.26), 1.0, 0.17, 1.0)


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


# ---- silver/aluminum bars: brushed + polished, cool blue-silver tint ----
mb = mat_hit == M_BAR
if np.any(mb):
    pb_ = P[mb]; nb_ = N[mb].copy()
    ib = np.clip(np.rint(aux_hit[mb]).astype(np.int64), 0, 200)
    is_nat = ib < 100
    inat = np.clip(ib, 0, N_NAT - 1); ish = np.clip(ib - 100, 0, N_SH - 1)
    xc = np.where(is_nat, X_N[inat], X_S[ish])
    hw = np.where(is_nat, W_N[inat] * 0.5, W_S[ish] * 0.5)
    cy = np.where(is_nat, CY_N[inat], CY_S[ish])
    zfr = np.where(is_nat, ZF_N, ZF_S)
    blen = np.where(is_nat, L_N[inat], L_S[ish])
    hsh = hash1(ib.astype(np.float64) * 1.31, 5.0)
    h2 = hash1(ib.astype(np.float64) * 2.17, 6.0)
    h3 = hash1(ib.astype(np.float64) * 3.71, 7.0)
    lx = (pb_[:, 0] - xc) / hw
    zz = (pb_[:, 2] - zfr) / blen             # 0 at front edge, -1 at back edge
    dfront = zfr - pb_[:, 2]
    # neutral-to-cool polished aluminum with small per-bar tint variation
    cool = np.array([0.46, 0.60, 0.88]); warm = np.array([0.59, 0.66, 0.84])
    mixf = 0.08 + 0.32 * h3
    alb_b = cool[None, :] * (1.0 - mixf)[:, None] + warm[None, :] * mixf[:, None]
    alb_b *= (0.80 + 0.22 * hsh)[:, None]
    # longitudinal brushed streaks (vary across width, drift slowly along length)
    warp = 0.60 * np.sin(pb_[:, 2] * 40.0 + ib * 1.1) + 0.40 * np.sin(pb_[:, 2] * 95.0 - pb_[:, 0] * 60.0 + ib * 2.3)
    streak = 0.5 + 0.5 * np.sin((pb_[:, 0] - xc) * 2600.0 + warp * 4.0 + ib * 1.7)
    streak2 = 0.5 + 0.5 * np.sin((pb_[:, 0] - xc) * 7800.0 + warp * 7.0 + ib * 0.9)
    alb_b *= (0.92 + 0.12 * streak + 0.05 * streak2)[:, None]
    top = nb_[:, 1] > 0.55
    endf = np.abs(nb_[:, 2]) > 0.55
    sidef = (np.abs(nb_[:, 0]) > 0.55) & ~endf
    alb_b = np.where(endf[:, None], alb_b * 0.82, alb_b)
    alb_b = np.where(sidef[:, None], alb_b * 0.88, alb_b)
    # dark grommet rings + polished steel node pins near 0.224L from each end
    n1z = zfr - 0.224 * blen; n2z = zfr - 0.776 * blen
    d1 = np.sqrt((pb_[:, 0] - xc) ** 2 + (pb_[:, 2] - n1z) ** 2)
    d2 = np.sqrt((pb_[:, 0] - xc) ** 2 + (pb_[:, 2] - n2z) ** 2)
    pin_r = np.where(is_nat, 0.0046, 0.0039)
    dpin = np.minimum(d1, d2)
    ring = top & (dpin < pin_r * 1.55) & (dpin >= pin_r)
    pin = top & (dpin < pin_r)
    dimple = top & (dpin < pin_r * 0.34)
    alb_b = np.where(ring[:, None], alb_b * 0.14 + np.array([0.018, 0.018, 0.024])[None, :], alb_b)
    albedo[mb] = np.where(pin[:, None], np.array([0.88, 0.90, 0.94])[None, :], alb_b)
    rough_b = np.where(top, 0.040 + 0.050 * streak + 0.035 * (1.0 - hsh),
                       np.where(endf, 0.20, 0.075 + 0.050 * streak))
    rough_b = np.where(pin, 0.065, np.where(ring, 0.52, rough_b))
    metallic[mb] = 1.0
    rough[mb] = rough_b
    spec_extra[mb] = np.where(top, 1.0, np.where(endf, 0.32, 0.78))
    # subtle crown across the width + gentle arch along the length + per-bar tilt
    nb_[:, 0] += np.clip(lx, -1.0, 1.0) * 0.20 + (h2 - 0.5) * 0.09
    nb_[:, 2] += np.clip(zz, -1.0, 1.0) * 0.04 + (h3 - 0.5) * 0.07
    pin_n = pin & top
    if np.any(pin_n):
        use1 = d1 < d2
        dxp = pb_[:, 0] - xc
        dzp = np.where(use1, pb_[:, 2] - n1z, pb_[:, 2] - n2z)
        rr = np.maximum(pin_r, 1e-6)
        nb_[pin_n, 0] += (dxp[pin_n] / rr[pin_n]) * 0.42
        nb_[pin_n, 2] += (dzp[pin_n] / rr[pin_n]) * 0.42
    if np.any(dimple):
        albedo[np.flatnonzero(mb)[dimple]] = (0.035, 0.038, 0.045)
    N[mb] = normalize(nb_)
    ao_b = np.where(top, 0.97, 0.86) * (0.90 + 0.10 * sstep(0.0, 0.025, dfront))
    ao[mb] = ao_b

# ---- golden resonator tubes ----
mt = mat_hit == M_TUBE
if np.any(mt):
    pt_ = P[mt]; nt_ = N[mt]
    ib = np.clip(np.rint(aux_hit[mt]).astype(np.int64), 0, 200)
    hsh = hash1(ib.astype(np.float64) * 1.77, 11.0)
    hsh2 = hash1(ib.astype(np.float64) * 2.39, 12.0)
    gold = np.array([1.00, 0.66, 0.18]); rose = np.array([0.98, 0.53, 0.14])
    alb_t = gold[None, :] * (1.0 - 0.42 * hsh2[:, None]) + rose[None, :] * (0.42 * hsh2[:, None])
    alb_t *= (0.88 + 0.22 * hsh)[:, None]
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
    rough_t = 0.062 + 0.060 * streak
    # dark open mouth at the tube top (hidden partly by fans)
    rad = np.sqrt((pt_[:, 0] - xc) ** 2 + (pt_[:, 2] - zc) ** 2) / rt
    topf = (nt_[:, 1] > 0.82) & (np.abs(pt_[:, 1] - (y_top + 0.004)) < 0.010)
    mouth = topf & (rad < 0.84)
    alb_t = np.where(mouth[:, None], np.array([0.014, 0.009, 0.005])[None, :], alb_t)
    rough_t = np.where(mouth, 0.75, rough_t)
    albedo[mt] = alb_t
    rough[mt] = rough_t
    metallic[mt] = np.where(mouth, 0.0, 1.0)
    spec_extra[mt] = np.where(mouth, 0.04, 1.0)
    ao_t = 0.64 + 0.36 * np.clip((y_top - pt_[:, 1]) / 0.07, 0.0, 1.0)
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
    rough[ml] = 0.105 + 0.050 * brush
    ao[ml] = 0.92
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

# ---- dark ebony frame panels + risers ----
mf = mat_hit == M_FRAME
if np.any(mf):
    pf = P[mf]; nf = N[mf].copy()
    u = pf[:, 2] + 0.35 * pf[:, 0]
    v = pf[:, 1] + 0.10 * pf[:, 0]
    fig, g2 = wood_fig(u, v, seed=0.4, density=1.0)
    dark = np.array([0.012, 0.006, 0.004]); light = np.array([0.105, 0.048, 0.026])
    alb_f = dark[None, :] + (light - dark)[None, :] * (fig ** 1.1)[:, None]
    alb_f *= (0.90 + 0.10 * g2)[:, None]
    topf = nf[:, 1] > 0.7
    alb_f *= np.where(topf, 1.15, 1.0)[:, None]
    albedo[mf] = alb_f
    rough[mf] = 0.20 + 0.14 * (1.0 - fig)
    spec_extra[mf] = 0.55
    ao_f = 0.74 + 0.26 * sstep(-0.085, 0.02, pf[:, 1])
    ao[mf] = ao_f

# ---- dark ebony rails / stretchers / tremolo rail ----
mr = mat_hit == M_RAIL
if np.any(mr):
    pr_ = P[mr]; nr_ = N[mr]
    u = pr_[:, 0] + 0.6 * pr_[:, 2]
    v = pr_[:, 1] + 0.35 * pr_[:, 2]
    fig, g2 = wood_fig(u * 0.8, v * 1.15 + 0.4 * pr_[:, 2], seed=1.7, density=1.0)
    dark = np.array([0.016, 0.008, 0.005]); light = np.array([0.125, 0.055, 0.028])
    alb_r = dark[None, :] + (light - dark)[None, :] * (fig ** 1.1)[:, None]
    albedo[mr] = alb_r * (0.42 + 0.58 * sstep(-0.10, 0.02, pr_[:, 1]))[:, None]
    rough[mr] = 0.22 + 0.14 * (1.0 - fig)
    spec_extra[mr] = 0.55
    ao[mr] = np.where(pr_[:, 1] < -0.3, 0.62, 0.88)

# ---- polished brass (brackets, caster parts, ferrules, sleeves, hubs, gears) ----
mbr = (mat_hit == M_BRASS)
if np.any(mbr):
    brush = 0.5 + 0.5 * np.sin(px[mbr] * 34.0 + py[mbr] * 820.0 + 0.7 * np.sin(pz[mbr] * 25.0))
    albedo[mbr] *= (0.92 + 0.11 * brush)[:, None]
    rough[mbr] = 0.14 + 0.07 * brush
    ao[mbr] = np.where(N[mbr, 1] < -0.4, 0.72, 0.90)

# ---- engraved brass maker's plaque (bass outer face, faces -x) ----
mpl = mat_hit == M_PLAQUE
if np.any(mpl):
    pp = P[mpl]; np_ = N[mpl].copy()
    cy_ = 0.5 * (PLQ_Y0 + PLQ_Y1); hy_ = 0.5 * (PLQ_Y1 - PLQ_Y0)
    cz_ = 0.5 * (PLQ_Z0 + PLQ_Z1); hz_ = 0.5 * (PLQ_Z1 - PLQ_Z0)
    ly = (pp[:, 1] - cy_) / hy_; lz = (pp[:, 2] - cz_) / hz_
    brush = 0.5 + 0.5 * np.sin(pp[:, 1] * 900.0 + 0.7 * np.sin(pp[:, 2] * 30.0))
    alb_p = np.array([0.92, 0.68, 0.28])[None, :] * (0.90 + 0.12 * brush)[:, None]
    front = np_[:, 0] < -0.7
    border = np.abs(np.maximum(np.abs(ly), np.abs(lz)) - 0.88) < 0.045
    letters = (np.abs(ly) < 0.32) & (np.abs(lz) < 0.76) & (np.sin(lz * 62.0 + 0.6 * np.sin(lz * 9.0)) > -0.10) & (np.sin(lz * 13.0 + 0.8) > -0.40)
    sub = (ly < -0.50) & (ly > -0.68) & (np.abs(lz) < 0.52) & (np.sin(lz * 40.0) > 0.1)
    emblem = (np.abs(lz) < 0.10) & (np.abs(ly - 0.62) < 0.10) & (np.abs(np.abs(lz) * 2.2 + np.abs(ly - 0.62)) > 0.10)
    engr = front & (border | letters | sub | emblem)
    for ry_ in (-0.86, 0.86):
        for rz_ in (-0.86, 0.86):
            dr = np.sqrt((ly - ry_) ** 2 + (lz - rz_) ** 2)
            alb_p = np.where((dr < 0.075)[:, None], np.array([0.99, 0.82, 0.45])[None, :], alb_p)
            engr &= ~(dr < 0.10)
    alb_p[engr] = alb_p[engr] * 0.26 + np.array([0.05, 0.032, 0.014])[None, :]
    albedo[mpl] = alb_p
    rough[mpl] = np.where(engr, 0.42, 0.16 + 0.05 * brush)
    ao[mpl] = 0.88
    N[mpl] = normalize(np_)

# ---- engraved brass nameplate on the motor housing (faces +z) ----
mpq = mat_hit == M_MOTOR_PLAQUE
if np.any(mpq):
    pq = P[mpq]; nq = N[mpq].copy()
    cx_ = 0.5 * (PLQ_M_X0 + PLQ_M_X1); hx_ = 0.5 * (PLQ_M_X1 - PLQ_M_X0)
    cy_ = 0.5 * (PLQ_M_Y0 + PLQ_M_Y1); hy_ = 0.5 * (PLQ_M_Y1 - PLQ_M_Y0)
    lx_ = (pq[:, 0] - cx_) / hx_; ly_ = (pq[:, 1] - cy_) / hy_
    brush = 0.5 + 0.5 * np.sin(pq[:, 0] * 1100.0 + 0.7 * np.sin(pq[:, 1] * 35.0))
    alb_p = np.array([0.99, 0.77, 0.35])[None, :] * (0.92 + 0.12 * brush)[:, None]
    front = nq[:, 2] > 0.7
    border = np.abs(np.maximum(np.abs(lx_), np.abs(ly_)) - 0.86) < 0.055
    letters = (np.abs(ly_ + 0.20) < 0.30) & (np.abs(lx_) < 0.76) & (np.sin(lx_ * 46.0 + 0.5 * np.sin(lx_ * 11.0)) > -0.15) & (np.sin(lx_ * 9.0 + 0.6) > -0.35)
    sub = (ly_ < -0.52) & (ly_ > -0.70) & (np.abs(lx_) < 0.56) & (np.sin(lx_ * 66.0) > 0.1)
    engr = front & (border | letters | sub)
    for rx_ in (-0.88, 0.88):
        for ry_ in (-0.78, 0.78):
            dr = np.sqrt((lx_ - rx_) ** 2 + (ly_ - ry_) ** 2)
            alb_p = np.where((dr < 0.075)[:, None], np.array([0.99, 0.84, 0.48])[None, :], alb_p)
            engr &= ~(dr < 0.11)
    alb_p[engr] = alb_p[engr] * 0.26 + np.array([0.05, 0.032, 0.014])[None, :]
    albedo[mpq] = alb_p
    rough[mpq] = np.where(engr, 0.42, 0.16 + 0.05 * brush)
    ao[mpq] = 0.90
    N[mpq] = normalize(nq)

# ---- rotary fan vane discs (satin aluminum, radial brushed streaks) ----
FANX = np.zeros(201)
FANX[:N_NAT] = X_N
FANX[100:100 + N_SH] = X_S
mv = mat_hit == M_VANE
if np.any(mv):
    pv = P[mv]
    ib = np.clip(np.rint(aux_hit[mv]).astype(np.int64), 0, 200)
    isn = ib < 100
    xc = FANX[ib]
    zc = np.where(isn, Z_FAN_N, Z_FAN_S)
    hsh = hash1(ib.astype(np.float64) * 1.91 + 0.7, 15.0)
    ang = np.arctan2(pv[:, 2] - zc, pv[:, 0] - xc)
    rr = np.sqrt((pv[:, 0] - xc) ** 2 + (pv[:, 2] - zc) ** 2)
    streak = 0.5 + 0.5 * np.sin(ang * 60.0 + rr * 900.0 + hsh * 6.0)
    alb_v = np.array([0.45, 0.55, 0.75])[None, :] * (0.78 + 0.28 * hsh)[:, None] * (0.84 + 0.24 * streak)[:, None]
    albedo[mv] = alb_v
    metallic[mv] = 1.0
    rough[mv] = 0.105 + 0.065 * streak + 0.030 * hsh
    ao[mv] = 0.80 + 0.20 * sstep(0.004, 0.012, rr)
    spec_extra[mv] = 1.0

# ---- brass fan hubs ----
mh = mat_hit == M_FAN_HUB
if np.any(mh):
    brush = 0.5 + 0.5 * np.sin(px[mh] * 1800.0 + py[mh] * 900.0)
    albedo[mh] *= (0.90 + 0.14 * brush)[:, None]
    rough[mh] = 0.13 + 0.06 * brush
    ao[mh] = 0.90

# ---- brass bevel gears (radial tooth pattern) ----
mg = mat_hit == M_GEAR
if np.any(mg):
    pg = P[mg]
    ib = np.clip(np.rint(aux_hit[mg]).astype(np.int64), 0, 200)
    isn = ib < 100
    xc = FANX[ib]
    zc = np.where(isn, Z_FAN_N, Z_FAN_S)
    ang = np.arctan2(pg[:, 2] - zc, pg[:, 0] - xc)
    teeth = 0.5 + 0.5 * np.sin(ang * 16.0 + ib * 1.7)
    albedo[mg] = np.array([0.95, 0.65, 0.23])[None, :] * (0.66 + 0.42 * teeth)[:, None]
    rough[mg] = 0.15 + 0.10 * (1.0 - teeth)
    ao[mg] = 0.90

# ---- polished steel (drive shafts, spindles, pulleys) ----
ms = mat_hit == M_STEEL
if np.any(ms):
    brush = 0.5 + 0.5 * np.sin(px[ms] * 700.0 + py[ms] * 1100.0 + pz[ms] * 500.0)
    albedo[ms] *= (0.92 + 0.12 * brush)[:, None]
    rough[ms] = 0.060 + 0.040 * brush
    ao[ms] = 0.92

# ---- dark gunmetal brushed motor housing ----
mm = mat_hit == M_MOTOR
if np.any(mm):
    brush = 0.5 + 0.5 * np.sin(py[mm] * 2200.0 + px[mm] * 130.0 + 1.3 * np.sin(pz[mm] * 40.0))
    albedo[mm] = np.array([0.125, 0.138, 0.168])[None, :] * (0.80 + 0.30 * brush)[:, None]
    rough[mm] = 0.22 + 0.09 * brush
    ao[mm] = 0.82 + 0.18 * sstep(-0.085, 0.03, py[mm])

# ---- matte black rubber drive belt ----
mbe = mat_hit == M_BELT
if np.any(mbe):
    tex = 0.5 + 0.5 * np.sin(px[mbe] * 2400.0 + py[mbe] * 1900.0 + pz[mbe] * 1700.0)
    albedo[mbe] = np.array([0.018, 0.018, 0.020])[None, :] * (0.85 + 0.25 * tex)[:, None]
    rough[mbe] = 0.55 + 0.10 * tex
    ao[mbe] = 0.90

# ---- rubber (caster wheels, mallet end caps) ----
mru = mat_hit == M_RUBBER
if np.any(mru):
    pu = P[mru]
    tread = 0.5 + 0.5 * np.sin(np.arctan2(pu[:, 1] + 0.6625, pu[:, 2]) * 46.0)
    albedo[mru] = np.array([0.024, 0.022, 0.021])[None, :] * (0.86 + 0.28 * tread)[:, None]
    rough[mru] = 0.62 + 0.14 * tread
    ao[mru] = 0.78 + 0.22 * sstep(FLOOR_Y, -0.65, pu[:, 1])

# ---- rattan mallet shafts ----
msh = mat_hit == M_SHAFT
if np.any(msh):
    psh = P[msh]
    gr = 0.5 + 0.5 * np.sin(psh[:, 0] * 26.0 + psh[:, 1] * 240.0 + psh[:, 2] * 150.0)
    gr2 = 0.5 + 0.5 * np.sin(psh[:, 0] * 70.0 - psh[:, 1] * 610.0 + psh[:, 2] * 380.0)
    albedo[msh] = np.array([0.55, 0.38, 0.19])[None, :] * (0.88 + 0.12 * gr + 0.06 * gr2)[:, None]
    rough[msh] = 0.26 + 0.10 * gr
    spec_extra[msh] = 0.55
    ao[msh] = 0.90

# ---- wound-yarn mallet heads (royal blue + golden yellow) ----
for mat_y, hc, col in ((M_YARN_A, H_A, np.array([0.038, 0.125, 0.580])),
                       (M_YARN_B, H_B, np.array([0.87, 0.63, 0.15]))):
    my = mat_hit == mat_y
    if not np.any(my):
        continue
    pyy = P[my]; nyy = N[my].copy()
    rx = pyy[:, 0] - hc[0]; ry = pyy[:, 1] - hc[1]; rz = pyy[:, 2] - hc[2]
    rr = np.sqrt(rx * rx + ry * ry + rz * rz) + 1e-9
    lx_ = rx / rr; ly_ = ry / rr; lz_ = rz / rr
    theta = np.arctan2(lx_, lz_)
    lat = np.arcsin(np.clip(ly_, -1.0, 1.0))
    strand = 0.5 + 0.5 * np.sin(theta * 46.0 + 1.8 * np.sin(lat * 2.6 + 0.5))
    fiber = 0.5 + 0.5 * np.sin(lat * 120.0 + 2.2 * np.sin(theta * 7.0)) * np.sin(theta * 90.0 + lat * 30.0)
    fuzz = np.clip(0.62 * strand + 0.38 * fiber, 0.0, 1.0)
    albedo[my] = col[None, :] * (0.62 + 0.62 * fuzz)[:, None]
    rough[my] = 0.92 + 0.06 * fiber
    spec_extra[my] = 0.05
    velvet[my] = fuzz
    tang = normalize(np.stack([np.cos(theta), np.zeros_like(theta), -np.sin(theta)], axis=-1))
    bump = np.sin(theta * 46.0 + 1.8 * np.sin(lat * 2.6 + 0.5)) * np.clip(np.cos(lat), 0.0, 1.0)
    nyy = normalize(nyy + tang * (bump * 0.12)[:, None])
    N[my] = nyy
    ao[my] = 0.68 + 0.32 * np.clip((ly_ * 0.5 + 0.5), 0.0, 1.0) ** 0.6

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
    alb_f = np.array([0.044, 0.030, 0.021])[None, :] * (0.62 + 0.22 * grn + 0.10 * grn2)[:, None]
    alb_f *= (0.82 + 0.36 * bsh)[:, None] * (1.0 - 0.72 * seam)[:, None]
    rough_f = 0.10 + 0.085 * (1.0 - grn) + 0.22 * seam
    dxc = xf + 0.08; dzc = zf - 0.02
    pool = np.exp(-(dxc / 0.78) ** 2 - (dzc / 0.56) ** 2) * 1.30 + np.exp(-(dxc / 1.30) ** 2 - (dzc / 0.95) ** 2) * 0.20
    distc = np.sqrt(xf * xf + (zf - 0.05) ** 2)
    pool *= np.exp(-(distc / 2.0) ** 2)
    light_f = np.array([1.0, 0.76, 0.48])[None, :] * pool[:, None] * 1.85 + np.array([0.012, 0.012, 0.016])[None, :]
    Lx, Ly, Lz = -0.46, 0.72, 0.52
    shadow = np.zeros(len(xf))
    blob = [(-0.505, 0.232, 0.075, 0.85), (-0.510, -0.303, 0.075, 0.85),
            (0.505, 0.232, 0.075, 0.85), (0.510, -0.098, 0.075, 0.85),
            (-0.05, -0.06, 0.40, 0.30), (-0.49, 0.25, 0.17, 0.45)]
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
    ndv_f = np.clip(-dfl_y, 0.0, 1.0)
    Fres = 0.035 + 0.965 * (1.0 - ndv_f) ** 5
    rdx, rdy, rdz = dfl_x, -dfl_y, dfl_z
    rdv = np.stack([rdx, rdy, rdz], axis=-1)
    env_r = env_map(rdv)
    fade_r = np.exp(-(distc / 2.15) ** 2)
    glint_gold = np.zeros(len(xf))
    for (xc, zc, y_top, y_arc, Rb, T, r, aux_i, t, dirz) in TUBES:
        h1 = 0.5 * (y_top + y_arc)
        samples = [(xc, y_arc - Rb, zc + dirz * (Rb + 0.6 * T), 1.0),
                   (xc, y_arc - 0.35 * Rb, zc + dirz * 0.35 * Rb, 1.3),
                   (xc, h1, zc, 0.70)]
        for (qx_, qy_, qz_, wgt) in samples:
            mir_y = 2.0 * FLOOR_Y - qy_
            s = (qx_ - xf) * rdx + (mir_y - FLOOR_Y) * rdy + (qz_ - zf) * rdz
            s = np.maximum(s, 0.0)
            pxr = xf + s * rdx; pyr = FLOOR_Y + s * rdy; pzr = zf + s * rdz
            d2 = (pxr - qx_) ** 2 + (pyr - mir_y) ** 2 + (pzr - qz_) ** 2
            rad = 0.034 + 0.045 * s
            glint_gold += wgt * np.exp(-d2 / (2.0 * rad * rad)) * np.exp(-s * 0.50) / (1.0 + 0.8 * s)
    glint_cool = np.zeros(len(xf))
    for i in range(0, N_NAT, 1):
        xc = float(X_N[i]); cyb = float(CY_N[i] + 0.5 * TH_N[i]); zc = float(ZC_N[i])
        samples = [(xc, cyb, zc + 0.30 * float(L_N[i]), 0.85),
                   (xc, cyb, zc - 0.25 * float(L_N[i]), 0.70)]
        for (qx_, qy_, qz_, wgt) in samples:
            mir_y = 2.0 * FLOOR_Y - qy_
            s = (qx_ - xf) * rdx + (mir_y - FLOOR_Y) * rdy + (qz_ - zf) * rdz
            s = np.maximum(s, 0.0)
            pxr = xf + s * rdx; pyr = FLOOR_Y + s * rdy; pzr = zf + s * rdz
            d2 = (pxr - qx_) ** 2 + (pyr - mir_y) ** 2 + (pzr - qz_) ** 2
            rad = 0.038 + 0.050 * s
            glint_cool += wgt * np.exp(-d2 / (2.0 * rad * rad)) * np.exp(-s * 0.55) / (1.0 + 0.8 * s)
    refl_col = env_r * (0.50 * fade_r)[:, None]
    refl_col += glint_gold[:, None] * np.array([1.0, 0.64, 0.25])[None, :] * (4.6 * fade_r)[:, None]
    refl_col += glint_cool[:, None] * np.array([0.68, 0.82, 1.0])[None, :] * (2.6 * fade_r)[:, None]
    spec_f = refl_col * Fres[:, None] * (1.0 - 0.45 * np.clip(rough_f, 0.0, 1.0))[:, None]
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
# warm floor-pool bounce light from below (gold tubes, frame undersides)
bounce = np.clip(0.5 - 0.5 * N[:, 1], 0.0, 1.0) * np.exp(-((px + 0.08) / 1.05) ** 2) * np.clip((py - FLOOR_Y) / 1.0, 0.0, 1.0)
bounce_col = np.array([0.30, 0.13, 0.05])
spec_env += (bounce * metallic)[:, None] * bounce_col[None, :] * 0.75
# velvet rim sheen on the yarn mallet heads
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
halo = np.exp(-(((xx_ - 240.0) / 250.0) ** 2 + ((yy_ - 140.0) / 185.0) ** 2))
haze = halo * 0.075
for (cx_, w_, sl_, amt_) in ((90.0, 58.0, 0.44, 0.060), (215.0, 44.0, 0.28, 0.050),
                             (330.0, 74.0, 0.10, 0.030)):
    bx_ = xx_ - (cx_ + sl_ * (yy_ - 60.0))
    haze += np.exp(-(bx_ / w_) ** 2) * np.exp(-((yy_ - 200.0) / 250.0) ** 2) * amt_
haze *= np.clip((1.0 - (xx_ - 430.0) / 130.0), 0.0, 1.0)
arr = np.clip(arr + haze[..., None] * np.array([1.0, 0.76, 0.48], dtype=np.float32)[None, None, :], 0.0, 1.0)
cool_beam = np.exp(-((xx_ - (350.0 + 0.30 * (yy_ - 40.0))) / 66.0) ** 2) * np.exp(-((yy_ - 170.0) / 210.0) ** 2)
cool_beam *= np.clip(1.0 - (xx_ - 130.0) / 390.0, 0.0, 1.0) * 0.055
arr = np.clip(arr + cool_beam[..., None] * np.array([0.50, 0.72, 1.0], dtype=np.float32)[None, None, :], 0.0, 1.0)

# subtle four-point glints on the brightest metallic highlights (left side only)
lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
glint = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dgl = ImageDraw.Draw(glint)
cand = []
for gy0 in range(130, 560, 56):
    for gx0 in range(30, 520, 56):
        if gx0 + 56 > WR or gy0 + 56 > HR:
            continue
        sub = lum[gy0 * SS: (gy0 + 56) * SS, gx0 * SS: (gx0 + 56) * SS]
        k = int(np.argmax(sub))
        v = float(sub.ravel()[k])
        if v > 0.80:
            yq, xq = divmod(k, sub.shape[1])
            cand.append((v, (gx0 * SS) + xq, (gy0 * SS) + yq))
cand.sort(reverse=True)
for v, cx_, cy_ in cand[:8]:
    length = (8.0 + 14.0 * (v - 0.80) / 0.20) * SS
    wdt = max(1, int(round(0.9 * SS)))
    a = int(140 + 80 * (v - 0.80) / 0.20)
    col_gl = (255, 240, 205, a) if (cx_ // SS) < 260 else (210, 230, 255, a)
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
    out.save("/tmp/vibraphone_preview.jpg", quality=92)
    print("preview /tmp/vibraphone_preview.jpg", out.size)
else:
    asset_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
    os.makedirs(asset_dir, exist_ok=True)
    png_path = os.path.join(asset_dir, "vibraphone_hero.png")
    jpg_path = os.path.join(asset_dir, "vibraphone_hero.jpg")
    rgba_path = os.path.join(asset_dir, "vibraphone_hero.rgba")
    out.save(png_path)
    out.save(jpg_path, quality=94, subsampling=0, optimize=True)
    small = Image.open(jpg_path).convert("RGB").resize((W, H), Image.LANCZOS)
    raw = np.dstack([np.asarray(small), np.full((H, W), 255, dtype=np.uint8)]).astype(np.uint8)
    raw.tofile(rgba_path)
    print("wrote", png_path, out.size, "and", rgba_path, raw.shape)
