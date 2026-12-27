#!/usr/bin/env python3
"""Ray-traced hero image for the Orchestral Chimes plugin UI (numpy + Pillow)."""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

W, H = 1040, 660
SS = 2
WR, HR = W * SS, H * SS
PX, PY, FOCAL = 298.0, 330.0, 1400.0
CAM = np.array([0.0, 0.48, 4.2])
rng = np.random.default_rng(20261227)

def normalize(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)

# ---- camera rays at render resolution ----
xs = (np.arange(WR) + 0.5) / SS
ys = (np.arange(HR) + 0.5) / SS
PXg, PYg = np.meshgrid(xs, ys)
U = (PXg - PX) / FOCAL
V = (PY - PYg) / FOCAL
DX = np.broadcast_to(U, (HR, WR)).copy()
DY = np.broadcast_to(V, (HR, WR)).copy()
DZ = np.full((HR, WR), -1.0)
DN = np.sqrt(DX*DX + DY*DY + DZ*DZ)
DX /= DN; DY /= DN; DZ /= DN
O = CAM

# ---- hit buffers ----
best_t = np.full((HR, WR), 1e9, dtype=np.float64)
best_mat = np.full((HR, WR), -1, dtype=np.int16)
best_nx = np.zeros((HR, WR), dtype=np.float64)
best_ny = np.zeros((HR, WR), dtype=np.float64)
best_nz = np.zeros((HR, WR), dtype=np.float64)
best_aux = np.zeros((HR, WR), dtype=np.float64)
best_u = np.zeros((HR, WR), dtype=np.float64)  # material-local coord (e.g. tube y)

def roi_for(C, R, pad=1.25):
    depth = max(0.4, CAM[2] - float(C[2]))
    cx = PX + (float(C[0]) - CAM[0]) / depth * FOCAL
    cy = PY - (float(C[1]) - CAM[1]) / depth * FOCAL
    rad = R / depth * FOCAL * pad  # logical pixels
    # convert logical coords to render pixel indices
    x0 = int(max(0, math.floor((cx - rad) * SS)))
    x1 = int(min(WR, math.ceil((cx + rad) * SS)))
    y0 = int(max(0, math.floor((cy - rad) * SS)))
    y1 = int(min(HR, math.ceil((cy + rad) * SS)))
    if x1 <= x0 or y1 <= y0:
        return None
    return (slice(y0, y1), slice(x0, x1))

def update_hit(sl, t, nx, ny, nz, mat, aux=0.0, ucoord=None):
    if sl is None:
        return
    valid = (t > 1e-3) & (t < best_t[sl])
    if not np.any(valid):
        return
    bt = best_t[sl]
    bt[valid] = t[valid]
    mat_a = best_mat[sl]
    mat_a[valid] = mat
    nxa = best_nx[sl]; nya = best_ny[sl]; nza = best_nz[sl]
    nxa[valid] = nx[valid]; nya[valid] = ny[valid]; nza[valid] = nz[valid]
    if np.isscalar(aux):
        auxa = best_aux[sl]; auxa[valid] = aux
    else:
        auxa = best_aux[sl]; auxa[valid] = aux[valid]
    if ucoord is not None:
        ua = best_u[sl]; ua[valid] = ucoord[valid]

def ray_slice(sl):
    return DX[sl], DY[sl], DZ[sl]

def add_sphere(C, r, mat, aux=0.0):
    C = np.asarray(C, dtype=np.float64)
    sl = roi_for(C, r)
    if sl is None: return
    dx, dy, dz = ray_slice(sl)
    ocx, ocy, ocz = O[0]-C[0], O[1]-C[1], O[2]-C[2]
    b = ocx*dx + ocy*dy + ocz*dz
    c = ocx*ocx + ocy*ocy + ocz*ocz - r*r
    disc = b*b - c
    hit = disc > 0.0
    sq = np.sqrt(np.maximum(disc, 0.0))
    t = -b - sq
    mask = hit & (t > 1e-3)
    t = np.where(mask, t, -1.0)
    px = O[0] + t*dx - C[0]; py = O[1] + t*dy - C[1]; pz = O[2] + t*dz - C[2]
    inv = 1.0 / max(r, 1e-9)
    update_hit(sl, t, px*inv, py*inv, pz*inv, mat, aux)

def add_cylinder(A, axis, length, r, mat, aux=0.0, caps=False):
    A = np.asarray(A, dtype=np.float64)
    d = normalize(axis)
    h = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = normalize(np.cross(d, h))
    v = np.cross(d, u)
    C = A + d * (length * 0.5)
    R = math.sqrt((length*0.5)**2 + r*r)
    sl = roi_for(C, R)
    if sl is None: return
    dx, dy, dz = ray_slice(sl)
    rel = O - A
    ox = float(rel @ u); oy = float(rel @ d); oz = float(rel @ v)
    du = dx*u[0] + dy*u[1] + dz*u[2]
    dd = dx*d[0] + dy*d[1] + dz*d[2]
    dv = dx*v[0] + dy*v[1] + dz*v[2]
    a2 = du*du + dv*dv
    b = ox*du + oz*dv
    c = ox*ox + oz*oz - r*r
    disc = b*b - a2*c
    hit = (disc > 0.0) & (a2 > 1e-14)
    sq = np.sqrt(np.maximum(disc, 0.0))
    t = (-b - sq) / np.where(a2 > 1e-14, a2, 1.0)
    y = oy + t*dd
    ok = hit & (t > 1e-3) & (y >= 0.0) & (y <= length)
    t = np.where(ok, t, -1.0)
    xl = ox + t*du; zl = oz + t*dv
    inv = 1.0 / max(r, 1e-9)
    nx = (u[0]*xl + v[0]*zl) * inv
    ny = (u[1]*xl + v[1]*zl) * inv
    nz = (u[2]*xl + v[2]*zl) * inv
    update_hit(sl, t, nx, ny, nz, mat, aux, ucoord=y)
    if caps:
        # top and bottom disks
        for yplane, sgn in ((0.0, -1.0), (length, 1.0)):
            t2 = (yplane - oy) / np.where(np.abs(dd) > 1e-12, dd, 1e-12)
            x2 = ox + t2*du; z2 = oz + t2*dv
            ok2 = (t2 > 1e-3) & (x2*x2 + z2*z2 <= r*r) & (np.abs(dd) > 1e-12)
            t2m = np.where(ok2, t2, -1.0)
            update_hit(sl, t2m, np.full_like(t2, sgn*d[0]), np.full_like(t2, sgn*d[1]), np.full_like(t2, sgn*d[2]), mat, aux)

def add_box(C, axes, half, mat, aux=0.0):
    C = np.asarray(C, dtype=np.float64)
    u, v, w = [np.asarray(a, dtype=np.float64) for a in axes]
    R = math.sqrt(half[0]**2 + half[1]**2 + half[2]**2)
    sl = roi_for(C, R)
    if sl is None: return
    dx, dy, dz = ray_slice(sl)
    oc = O - C
    # local origin and direction
    o = [float(oc @ u), float(oc @ v), float(oc @ w)]
    d = [dx*u[0]+dy*u[1]+dz*u[2], dx*v[0]+dy*v[1]+dz*v[2], dx*w[0]+dy*w[1]+dz*w[2]]
    ax = [u, v, w]
    tmin = np.full_like(dx, -1e9)
    tmax = np.full_like(dx, 1e9)
    axis_idx = np.zeros_like(dx, dtype=np.int8)
    sign = np.ones_like(dx)
    for i in range(3):
        di = d[i]
        small = np.abs(di) < 1e-12
        inv = 1.0 / np.where(small, 1.0, di)
        t1 = (-half[i] - o[i]) * inv
        t2 = ( half[i] - o[i]) * inv
        swap = t1 > t2
        lo = np.where(swap, t2, t1)
        hi = np.where(swap, t1, t2)
        upd = lo > tmin
        tmin = np.where(upd, lo, tmin)
        axis_idx = np.where(upd, i, axis_idx)
        # entry normal sign: negative if ray goes +axis (enters at min face)
        sign = np.where(upd, np.where(di > 0.0, -1.0, 1.0), sign)
        tmax = np.minimum(tmax, hi)
    ok = (tmax >= np.maximum(tmin, 1e-3)) & (tmax > 0.0) & (tmin > 1e-3)
    t = np.where(ok, tmin, -1.0)
    # normal from entry axis
    nx = np.zeros_like(dx); ny = np.zeros_like(dx); nz = np.zeros_like(dx)
    for i in range(3):
        m = axis_idx == i
        nx = np.where(m, sign*ax[i][0], nx)
        ny = np.where(m, sign*ax[i][1], ny)
        nz = np.where(m, sign*ax[i][2], nz)
    update_hit(sl, t, nx, ny, nz, mat, aux)

# ---- scene constants ----
YAW = -0.22
EX = np.array([math.cos(YAW), 0.0, math.sin(YAW)])
EY = np.array([0.0, 1.0, 0.0])
EZ = np.array([-math.sin(YAW), 0.0, math.cos(YAW)])

# Material IDs
M_TUBE = 1
M_FRAME = 2
M_BRASS = 3
M_WOOD = 4
M_LEATHER = 5
M_CORD = 6
M_TIRE = 7

def midi_hz(m): return 440.0 * (2.0 ** ((m - 69) / 12.0))

# ---- frame: top rail, posts, feet, finials, wheels ----
add_box((0.0, 1.00, 0.0), (EX, EY, EZ), (0.625, 0.036, 0.045), M_FRAME)
add_box((0.0, 1.00, 0.0) + EZ*0.049, (EX, EY, EZ), (0.605, 0.008, 0.006), M_BRASS)
add_box((0.0, 1.00, 0.0) - EZ*0.049, (EX, EY, EZ), (0.605, 0.008, 0.006), M_BRASS)
for sx in (-0.61, 0.61):
    pbase = EX * sx
    add_cylinder(pbase + np.array([0, -0.04, 0]), (0, 1, 0), 1.07, 0.026, M_FRAME, caps=True)
    add_sphere(pbase + np.array([0, 1.065, 0]), 0.036, M_BRASS)
    # foot along local Z
    add_box(pbase + np.array([0, -0.035, 0]), (EX, EY, EZ), (0.036, 0.026, 0.19), M_FRAME)
    # casters
    for sz in (-0.165, 0.165):
        cpos = pbase + EZ*sz + np.array([0, -0.072, 0])
        add_sphere(cpos, 0.042, M_TIRE)
        add_sphere(cpos + EX*0.026, 0.020, M_BRASS)

# ---- tubes ----
N_TUBES = 18
tube_x = np.linspace(-0.53, 0.53, N_TUBES)
tube_top = 0.925
L0 = 0.80
tube_bottoms = []
tube_centers = []
for i in range(N_TUBES):
    f = midi_hz(60 + i)
    L = L0 * math.sqrt(261.6256 / f)
    bottom = tube_top - L
    tube_bottoms.append(bottom)
    c = EX * tube_x[i]
    tube_centers.append(c)
    add_cylinder(np.array([c[0], bottom, c[2]]), (0, 1, 0), L, 0.0235, M_TUBE, aux=float(i), caps=False)
    # top collar and suspension cord
    add_cylinder(np.array([c[0], tube_top - 0.010, c[2]]), (0, 1, 0), 0.012, 0.0252, M_BRASS, aux=float(i), caps=True)
    add_cylinder(np.array([c[0], tube_top, c[2]]), (0, 1, 0), 0.075, 0.0055, M_CORD)
    # subtle bottom rim ring
    add_cylinder(np.array([c[0], bottom - 0.002, c[2]]), (0, 1, 0), 0.012, 0.0245, M_BRASS, aux=float(i), caps=True)

# ---- small judge's gavel striking the very top rim of a chime tube ----
hit_idx = 8
hc = tube_centers[hit_idx]
tube_r = 0.0235
contact_y = 0.920
# desired handle direction from head to butt: right, down, toward camera
dvec = np.array([0.68, -0.58, 0.45]); dvec = dvec / np.linalg.norm(dvec)
# gavel head axis horizontal and perpendicular to handle (points left/front)
hdir = np.array([-dvec[2], 0.0, dvec[0]]); hdir = hdir / np.linalg.norm(hdir)
contact_p = np.array([hc[0], contact_y, hc[2]]) + hdir * tube_r
head_len = 0.086
head_r = 0.027
head_c = contact_p + hdir * (head_len * 0.5 + 0.001)
# small turned wooden barrel head with delicate end rings and center band
add_cylinder(contact_p + hdir*0.001, hdir, head_len, head_r, M_WOOD, caps=True)
for off in (0.004, head_len - 0.015):
    add_cylinder(contact_p + hdir*off, hdir, 0.011, head_r + 0.0045, M_WOOD, caps=True)
add_cylinder(contact_p + hdir*(head_len*0.5 - 0.005), hdir, 0.010, head_r + 0.0025, M_BRASS, caps=True)
# slim turned handle
handle_len = 0.18
butt = head_c + dvec * handle_len
add_cylinder(head_c + dvec*0.020, dvec, handle_len - 0.020, 0.0105, M_WOOD, caps=True)
add_cylinder(head_c + dvec*0.021, dvec, 0.018, 0.0140, M_WOOD, caps=True)
add_cylinder(head_c + dvec*0.070, dvec, 0.007, 0.0125, M_WOOD, caps=True)
add_cylinder(head_c + dvec*0.085, dvec, 0.006, 0.0125, M_WOOD, caps=True)
add_cylinder(head_c + dvec*(handle_len - 0.032), dvec, 0.028, 0.0120, M_WOOD, caps=True)
add_sphere(butt, 0.0175, M_WOOD)

# ---- background ----
bg = np.zeros((HR, WR, 3), dtype=np.float64)
gx = PXg; gy = PYg
# deep concert-hall midnight blue gradient
bg[...,0] = 0.003 + 0.004*np.clip(1.0 - (gx + 300)/800, 0, 1)
bg[...,1] = 0.006 + 0.009*np.clip(1.0 - (gx + 300)/800, 0, 1)
bg[...,2] = 0.014 + 0.027*np.clip(1.0 - (gx + 300)/800, 0, 1)
# right-side dark scrim for UI panel
right = np.clip((gx - 40.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.78*right[...,None])
# warm stage glow behind the chimes
gd = np.sqrt(((gx - 280.0)*0.85)**2 + ((gy - 300.0)*0.65)**2)
glow1 = np.exp(-(gd/175.0)**2) * 0.20
glow2 = np.exp(-(gd/82.0)**2) * 0.26
bg[...,0] += glow1*1.0 + glow2*1.0
bg[...,1] += glow1*0.30 + glow2*0.42
bg[...,2] += glow1*0.06 + glow2*0.12
# soft stage light shafts behind the stand
shaft = (np.exp(-((gx - (235.0 + 0.10*(gy - 100.0)))/42.0)**2) * np.exp(-((gy - 285.0)/240.0)**2) * 0.045 +
         np.exp(-((gx - (345.0 + 0.06*(gy - 100.0)))/55.0)**2) * np.exp(-((gy - 280.0)/230.0)**2) * 0.035)
bg[...,0] += shaft*1.0; bg[...,1] += shaft*0.62; bg[...,2] += shaft*0.28
# cool blue rim haze upper-right
cool = np.exp(-(((gx-230)/300.0)**2 + ((gy-90)/210.0)**2)) * 0.14
bg[...,2] += cool * 1.0; bg[...,1] += cool * 0.55; bg[...,0] += cool * 0.22
# stage floor pool of light below stand
floor = np.exp(-((gy-500.0)/48.0)**2) * np.exp(-((gx-285.0)/210.0)**2)
bg[...,0] += floor*0.14; bg[...,1] += floor*0.06; bg[...,2] += floor*0.025
# fake reflection streaks on glossy floor under tubes
for i in range(N_TUBES):
    c = tube_centers[i]
    # approximate projected x of tube bottom
    sx_i = PX + c[0] / max(0.5, CAM[2] - c[2]) * FOCAL
    streak = np.exp(-((gx - sx_i)/5.0)**2) * np.exp(-((gy - (520.0 + 4.0*np.sin(i*1.7)))/38.0)**2) * 0.075
    bg[...,0] += streak*1.0; bg[...,1] += streak*0.60; bg[...,2] += streak*0.22
# horizontal stage horizon glow
hor = np.exp(-((gy - 545.0)/6.0)**2) * np.exp(-((gx-285.0)/280.0)**2)
bg[...,0] += hor*0.035; bg[...,1] += hor*0.045; bg[...,2] += hor*0.06
# grain
bg += (rng.random((HR, WR, 1)) - 0.5) * 0.010

# ---- environment map ----
def env_map(rd):
    y = rd[...,1]
    e = np.zeros_like(rd)
    up = np.clip(y*0.5 + 0.5, 0.0, 1.0)
    low = np.array([0.010, 0.004, 0.003])
    mid = np.array([0.009, 0.011, 0.016])
    high = np.array([0.002, 0.005, 0.015])
    for c in range(3):
        e[...,c] = np.where(up < 0.52, low[c] + (mid[c]-low[c])*(up/0.52),
                            mid[c] + (high[c]-mid[c])*((up-0.52)/0.48))
    # warm horizon
    e += (np.exp(-((y - 0.03)/0.09)**2))[...,None] * np.array([0.20, 0.058, 0.014])
    # key softbox upper left/front: narrow hot core + soft surround
    L1 = np.array([-0.50, 0.62, 0.60]); L1 /= np.linalg.norm(L1)
    d1 = np.clip(rd @ L1, 0.0, 1.0)
    e += (d1**140 * 18.0 + d1**26 * 1.3 + d1**5 * 0.055)[...,None] * np.array([1.0, 0.83, 0.60])
    # warm bounce lower right
    L2 = np.array([0.60, -0.18, 0.78]); L2 /= np.linalg.norm(L2)
    d2 = np.clip(rd @ L2, 0.0, 1.0)
    e += (d2**45 * 4.0 + d2**10 * 0.14)[...,None] * np.array([1.0, 0.46, 0.14])
    # cool rim from right/top
    L3 = np.array([0.58, 0.46, 0.37]); L3 /= np.linalg.norm(L3)
    d3 = np.clip(rd @ L3, 0.0, 1.0)
    e += (d3**120 * 11.0 + d3**24 * 0.40)[...,None] * np.array([0.30, 0.56, 1.0])
    # low studio panels reflected by vertical brass tubes
    L0 = np.array([-0.62, 0.06, 0.78]); L0 /= np.linalg.norm(L0)
    d0 = np.clip(rd @ L0, 0.0, 1.0)
    e += (d0**95 * 15.0 + d0**18 * 1.1)[...,None] * np.array([1.0, 0.78, 0.46])
    Lc = np.array([0.58, 0.03, 0.81]); Lc /= np.linalg.norm(Lc)
    dc = np.clip(rd @ Lc, 0.0, 1.0)
    e += (dc**85 * 8.0 + dc**16 * 0.45)[...,None] * np.array([0.42, 0.66, 1.0])
    # narrow vertical softbox strip high left
    strip = np.exp(-((rd[...,1] - 0.72)/0.040)**2) * np.exp(-(rd[...,0]/0.13)**2)
    strip = np.where(rd[...,2] > 0.2, strip, 0.0)
    e += strip[...,None] * np.array([1.0, 0.88, 0.70]) * 3.0
    # dark floor reflection
    e *= (1.0 - 0.88*np.clip((-rd[...,1] - 0.02)/0.22, 0.0, 1.0))[...,None]
    return e

# ---- shade hit pixels ----
hit_mask = best_mat >= 0
hys, hxs = np.where(hit_mask)
if len(hys) == 0:
    raise SystemExit("no hits!")
hit_t = best_t[hys, hxs]
hit_mat = best_mat[hys, hxs]
hit_aux = best_aux[hys, hxs]
hit_u = best_u[hys, hxs]
dx = DX[hys, hxs]; dy = DY[hys, hxs]; dz = DZ[hys, hxs]
P = np.stack([O[0] + hit_t*dx, O[1] + hit_t*dy, O[2] + hit_t*dz], axis=-1)
N = normalize(np.stack([best_nx[hys, hxs], best_ny[hys, hxs], best_nz[hys, hxs]], axis=-1))
# make normals face camera
flip = np.sum(N * np.stack([dx, dy, dz], axis=-1), axis=-1) > 0.0
N[flip] *= -1.0
V = -np.stack([dx, dy, dz], axis=-1)
ndv = np.clip(np.sum(N * V, axis=-1), 0.0, 1.0)
Rw = normalize(2.0*ndv[:,None]*N - V)
env = env_map(Rw)

# per-material properties
albedo = np.zeros_like(P)
metallic = np.zeros(len(P))
rough = np.full(len(P), 0.5)
emissive = np.zeros_like(P)
for mid, base, met, rgh in [
    (M_TUBE, (0.95, 0.55, 0.11), 1.0, 0.075),
    (M_FRAME, (0.020, 0.006, 0.0022), 0.0, 0.36),
    (M_BRASS, (1.00, 0.72, 0.24), 1.0, 0.07),
    (M_WOOD, (0.022, 0.0055, 0.0018), 0.0, 0.23),
    (M_LEATHER, (0.34, 0.22, 0.11), 0.0, 0.56),
    (M_CORD, (0.085, 0.020, 0.014), 0.0, 0.72),
    (M_TIRE, (0.008, 0.008, 0.010), 0.0, 0.68),
]:
    m = hit_mat == mid
    albedo[m] = base
    metallic[m] = met
    rough[m] = rgh

# subtle material detail
m_tube = hit_mat == M_TUBE
if np.any(m_tube):
    # slight vertical brushed / patina variation on brass tubes
    y = P[m_tube, 1]
    idx = hit_aux[m_tube]
    streak = 0.5 + 0.5*np.sin(y*135.0 + idx*1.9) * np.sin(y*37.0 + idx*0.7)
    albedo[m_tube] *= (0.86 + 0.20*streak)[:,None]
    # slightly darker near ends
    edge = np.clip((0.92 - y) * 2.2, 0.0, 1.0) * np.clip((y - 0.05) * 2.5, 0.0, 1.0)
    albedo[m_tube] *= (0.80 + 0.28*edge)[:,None]
    # perturb normal a bit for brushed metal
    perturb = (streak - 0.5) * 0.10
    tangent = normalize(np.stack([-N[m_tube,2], np.zeros(np.sum(m_tube)), N[m_tube,0]], axis=-1))
    N[m_tube] = normalize(N[m_tube] + tangent * perturb[:,None])
m_frame = hit_mat == M_FRAME
if np.any(m_frame):
    fg = 0.5 + 0.5*np.sin(P[m_frame,0]*58.0 + P[m_frame,1]*17.0 + np.sin(P[m_frame,2]*32.0))
    albedo[m_frame] *= (0.72 + 0.38*fg)[:,None]
m_wood = hit_mat == M_WOOD
if np.any(m_wood):
    # wood grain along handle: use local coords approximated from position
    g = 0.5 + 0.5*np.sin(P[m_wood,0]*70.0 + P[m_wood,1]*23.0 + np.sin(P[m_wood,2]*40.0))
    albedo[m_wood] *= (0.72 + 0.45*g)[:,None]
m_leather = hit_mat == M_LEATHER
if np.any(m_leather):
    grain = 0.5 + 0.5*np.sin(P[m_leather,0]*190.0 + P[m_leather,1]*160.0) * np.sin(P[m_leather,2]*170.0)
    albedo[m_leather] *= (0.76 + 0.32*grain)[:,None]
    # gentle rawhide bump
    bt = normalize(np.cross(N[m_leather], np.array([0.31, 0.74, 0.59])))
    N[m_leather] = normalize(N[m_leather] + bt * ((grain - 0.5) * 0.28)[:,None])

# direct lights
def light_dir(v):
    v = np.array(v, dtype=np.float64); return v / np.linalg.norm(v)

LIGHTS = [
    (light_dir([-0.50, 0.62, 0.60]), np.array([1.0, 0.84, 0.62]), 1.7),
    (light_dir([0.58, 0.46, 0.37]), np.array([0.42, 0.66, 1.0]), 1.0),
    (light_dir([0.20, 0.20, 0.96]), np.array([1.0, 0.78, 0.52]), 0.55),
]
# metallic reflection
F0 = np.where(metallic[:,None] > 0.5, albedo, np.full_like(albedo, 0.04))
F = F0 + (1.0 - F0) * ((1.0 - ndv)**5)[:,None]
spec_scale = np.where(metallic > 0.5, 1.0, 0.12)
spec_scale[hit_mat == M_FRAME] = 0.22
spec_scale[hit_mat == M_WOOD] = 0.35
spec_scale[hit_mat == M_LEATHER] = 0.18
spec_env = env * F * (1.0 - 0.35*np.clip(rough, 0, 1))[:,None] * spec_scale[:,None]
# diffuse (nonmetals)
diffuse = np.zeros_like(P)
for Ldir, Lcol, Lint in LIGHTS:
    ndl = np.clip(N @ Ldir, 0.0, 1.0)
    Hvec = normalize(Ldir + V)
    ndh = np.clip(np.sum(N * Hvec, axis=-1), 0.0, 1.0)
    expo = 24.0 + 180.0 * (1.0 - np.clip(rough, 0.05, 0.95))**2
    spec_direct = (ndh ** expo) * Lint
    # metal direct spec is tinted; dielectric has white highlight
    tint = np.where(metallic[:,None] > 0.5, albedo, np.ones_like(albedo))
    spec_env += (spec_direct * ndl)[:,None] * tint * (0.04 + 0.96*metallic)[:,None] * 0.75
    diffuse += (albedo * (1.0 - metallic)[:,None] * ndl[:,None] * Lint * 0.55) * (Lcol[None,:] / max(Lcol.max(), 1e-6))
# ambient diffuse
amb_col = np.array([0.030, 0.026, 0.024])
diffuse += albedo * (1.0 - metallic)[:,None] * amb_col[None,:] * 0.45
lit = spec_env * (0.55 + 0.45*metallic)[:,None] + diffuse + emissive
lit = np.clip(lit * 1.05, 0.0, 12.0)
toned = 1.0 - np.exp(-lit)
srgb = np.power(np.clip(toned, 0.0, 1.0), 1.0/2.2)
img = bg.copy()
img[hys, hxs] = srgb

# contact spark/glow at gavel/tube contact
contact_w = contact_p
depth_c = max(0.5, CAM[2] - contact_w[2])
csx = PX + (contact_w[0] - CAM[0]) / depth_c * FOCAL
csy = PY - (contact_w[1] - CAM[1]) / depth_c * FOCAL
cd = np.sqrt((gx - csx)**2 + (gy - csy)**2)
spark = np.exp(-(cd/18.0)**2)*0.30 + np.exp(-(cd/5.5)**2)*0.35 + np.exp(-(cd/65.0)**2)*0.07
img[...,0] += spark*1.0; img[...,1] += spark*0.58; img[...,2] += spark*0.16

# final tonemap / gamma (background values are already display-ish; treat same)
img = np.clip(img, 0.0, 5.0)
img = 1.0 - np.exp(-img * 1.06)
img = np.power(np.clip(img, 0.0, 1.0), 1.0/2.2)

# ---- PIL bloom, particles, downsample? keep 2x ----
hi_img = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")
arr = np.asarray(hi_img).astype(np.float32) / 255.0
bright = np.clip(arr - 0.62, 0.0, 1.0)
bimg = Image.fromarray((bright * 255).astype(np.uint8))
b1 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=18 * SS / 2))).astype(np.float32) / 255.0
b2 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=5 * SS / 2))).astype(np.float32) / 255.0
arr = np.clip(arr + b1 * 0.55 + b2 * 0.35, 0.0, 1.0)
hi_img = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")

# dust / sparkles on left side
part = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dr = ImageDraw.Draw(part)
for _ in range(110):
    px = rng.uniform(10, 540) * SS
    py = rng.uniform(10, H - 10) * SS
    rad = rng.uniform(0.8, 3.0) * SS * 0.6
    warm = rng.random() < 0.8
    col = (255, int(185 + 45*rng.random()), int(95 + 70*rng.random()), int(35 + 100*rng.random())) if warm else (170, 210, 255, int(30 + 60*rng.random()))
    dr.ellipse([px-rad, py-rad, px+rad, py+rad], fill=col)
part = part.filter(ImageFilter.GaussianBlur(radius=1.1 * SS))
hi_img = Image.alpha_composite(hi_img.convert("RGBA"), part).convert("RGB")

# vignette + right scrim at hi-res
arr = np.asarray(hi_img).astype(np.float32) / 255.0
yy, xx = np.mgrid[0:HR, 0:WR].astype(np.float32)
xx /= SS; yy /= SS
vx = (xx - 285.0) / (W * 0.72)
vy = (yy - 330.0) / (H * 0.62)
vig = 1.0 - 0.32 * np.clip((vx*vx + vy*vy) * 0.8, 0.0, 1.0)
arr *= vig[..., None]
scrim = np.clip((xx - 510.0) / 120.0, 0.0, 1.0)
arr *= (1.0 - 0.42 * scrim)[..., None] * np.array([1.0, 0.98, 0.95])[None,None,:]
arr = np.clip(arr, 0, 1)
out = Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGB")
out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "chimes_hero.png")
os.makedirs(os.path.dirname(out_path), exist_ok=True)
out.save(out_path)
out.convert("RGB").save(out_path.replace(".png", ".jpg"), quality=94, subsampling=0, optimize=True)
print("wrote", out_path, out.size, "contact screen", round(csx,1), round(csy,1))
