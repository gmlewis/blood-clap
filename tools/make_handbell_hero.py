#!/usr/bin/env python3
"""Ray-traced hero image for the Handbell Choir plugin UI (numpy + Pillow)."""
import math, os
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

W, H = 1040, 660
SS = 2
WR, HR = W * SS, H * SS
CAM = np.array([0.0, 0.46, 4.05])
PX, PY, FOCAL = 292.0, 330.0, 1400.0
rng = np.random.default_rng(20261228)

def normalize(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)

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

best_t = np.full((HR, WR), 1e9)
best_mat = np.full((HR, WR), -1, dtype=np.int16)
best_nx = np.zeros((HR, WR)); best_ny = np.zeros((HR, WR)); best_nz = np.zeros((HR, WR))
best_aux = np.zeros((HR, WR))

def roi_for(C, R, pad=1.25):
    depth = max(0.4, CAM[2] - float(C[2]))
    cx = PX + (float(C[0]) - CAM[0]) / depth * FOCAL
    cy = PY - (float(C[1]) - CAM[1]) / depth * FOCAL
    rad = R / depth * FOCAL * pad
    x0 = int(max(0, math.floor((cx - rad) * SS)))
    x1 = int(min(WR, math.ceil((cx + rad) * SS)))
    y0 = int(max(0, math.floor((cy - rad) * SS)))
    y1 = int(min(HR, math.ceil((cy + rad) * SS)))
    if x1 <= x0 or y1 <= y0: return None
    return (slice(y0, y1), slice(x0, x1))

def update_hit(sl, t, nx, ny, nz, mat, aux=0.0):
    if sl is None: return
    valid = (t > 1e-3) & (t < best_t[sl])
    if not np.any(valid): return
    best_t[sl][valid] = t[valid]
    best_mat[sl][valid] = mat
    best_nx[sl][valid] = nx[valid]
    best_ny[sl][valid] = ny[valid]
    best_nz[sl][valid] = nz[valid]
    if np.isscalar(aux):
        best_aux[sl][valid] = aux
    else:
        best_aux[sl][valid] = aux[valid]

def rays(sl):
    return DX[sl], DY[sl], DZ[sl]

def add_sphere(C, r, mat, aux=0.0):
    C = np.asarray(C, dtype=np.float64)
    sl = roi_for(C, r)
    if sl is None: return
    dx, dy, dz = rays(sl)
    ocx, ocy, ocz = O - C
    b = ocx*dx + ocy*dy + ocz*dz
    c = ocx*ocx + ocy*ocy + ocz*ocz - r*r
    disc = b*b - c
    sq = np.sqrt(np.maximum(disc, 0.0))
    t = -b - sq
    ok = (disc > 0.0) & (t > 1e-3)
    t = np.where(ok, t, -1.0)
    px = O[0] + t*dx - C[0]; py = O[1] + t*dy - C[1]; pz = O[2] + t*dz - C[2]
    inv = 1.0/max(r, 1e-9)
    update_hit(sl, t, px*inv, py*inv, pz*inv, mat, aux)

# ---- bell local frame ----
S = 0.74
P0 = np.array([0.0, 0.03, 0.0])
Yw = normalize([0.20, 0.84, -0.50])
Xw = normalize(np.cross(Yw, np.array([0.0, 0.0, 1.0])))
Zw = normalize(np.cross(Xw, Yw))
ROT = np.stack([Xw, Yw, Zw], axis=1)  # columns -> local to world
ROT_T = ROT.T

def to_local_vec(v):
    return (ROT_T @ v)

def world_pt(local):
    return P0 + S * (ROT @ np.asarray(local, dtype=np.float64))

def local_rays(sl):
    dx, dy, dz = rays(sl)
    ol = to_local_vec(O - P0) / S
    dlx = dx*Xw[0] + dy*Xw[1] + dz*Xw[2]
    dly = dx*Yw[0] + dy*Yw[1] + dz*Yw[2]
    dlz = dx*Zw[0] + dy*Zw[1] + dz*Zw[2]
    return ol, dlx, dly, dlz

def local_to_world_n(nl):
    nwx = nl[...,0]*Xw[0] + nl[...,1]*Yw[0] + nl[...,2]*Zw[0]
    nwy = nl[...,0]*Xw[1] + nl[...,1]*Yw[1] + nl[...,2]*Zw[1]
    nwz = nl[...,0]*Xw[2] + nl[...,1]*Yw[2] + nl[...,2]*Zw[2]
    return nwx, nwy, nwz

def bell_profile(y):
    y = np.asarray(y, dtype=np.float64)
    t = np.clip((y - 0.86) / 0.14, 0.0, 1.0)
    Ss = 3*t*t - 2*t*t*t
    dSs = np.where((y > 0.86) & (y < 1.0), (6*t - 6*t*t) / 0.14, 0.0)
    g1 = np.exp(-(y/0.115)**2)
    g2 = np.exp(-((y - 0.80)/0.105)**2)
    g3 = np.exp(-((y - 0.03)/0.018)**2)
    g4 = np.exp(-((y - 0.82)/0.018)**2)
    R = 0.35 + 0.21*g1 + 0.075*g2 - 0.27*Ss + 0.010*g3 + 0.006*g4
    dR = (0.21*g1*(-2.0*y/(0.115**2)) +
          0.075*g2*(-2.0*(y-0.80)/(0.105**2)) -
          0.27*dSs +
          0.010*g3*(-2.0*(y-0.03)/(0.018**2)) +
          0.006*g4*(-2.0*(y-0.82)/(0.018**2)))
    return R, dR

H_BELL = 1.0
R0, _ = bell_profile(np.array([0.0]))
R0 = float(R0[0])
WALL = 0.044
Y_CAV = 0.972

def inner_profile(y):
    y = np.asarray(y, dtype=np.float64)
    Ro, dRo = bell_profile(y)
    base = np.maximum(Ro - WALL, 0.0)
    tt = np.clip((y - 0.82) / (Y_CAV - 0.82), 0.0, 1.0)
    cap = 1.0 - (3*tt*tt - 2*tt*tt*tt)
    dcap = np.where((y > 0.82) & (y < Y_CAV), -(6*tt - 6*tt*tt) / (Y_CAV - 0.82), 0.0)
    Ri = np.where(y < Y_CAV, base * cap, 0.0)
    dRi = np.where(y < Y_CAV, dRo * cap + base * dcap, 0.0)
    return Ri, dRi

Ri0, _ = inner_profile(np.array([0.0]))
Ri0 = float(Ri0[0])

def bell_sdf(px, py, pz):
    r = np.sqrt(px*px + pz*pz)
    yc = np.clip(py, 0.0, H_BELL)
    R, dR = bell_profile(yc)
    denom = np.sqrt(1.0 + dR*dR)
    d = (r - R) / denom
    rb = np.sqrt((r - R0)**2 + py*py)
    RH = 0.08
    rt = np.sqrt((r - RH)**2 + (py - H_BELL)**2)
    d = np.where(py < 0.0, rb, np.where(py > H_BELL, rt, d))
    return d

def bell_normal_local(px, py, pz):
    r = np.sqrt(px*px + pz*pz)
    yc = np.clip(py, 0.0, H_BELL)
    R, dR = bell_profile(yc)
    nx = px / np.maximum(r, 1e-6)
    nz = pz / np.maximum(r, 1e-6)
    ny = -dR
    return normalize(np.stack([nx, ny, nz], axis=-1))

def march_local_sdf(C_local, radius_local, sdf_fn, mat, steps=90, eps=0.0011, pad=1.15, aux_val=0.0):
    Cw_ = world_pt(C_local)
    sl_ = roi_for(Cw_, S * radius_local, pad=pad)
    if sl_ is None:
        return
    ol, dlx, dly, dlz = local_rays(sl_)
    C = np.asarray(C_local, dtype=np.float64)
    ocx = ol[0] - C[0]; ocy = ol[1] - C[1]; ocz = ol[2] - C[2]
    bq = ocx*dlx + ocy*dly + ocz*dlz
    cq = ocx*ocx + ocy*ocy + ocz*ocz - radius_local*radius_local
    disc = bq*bq - cq
    good = disc > 0.0
    sq = np.sqrt(np.maximum(disc, 0.0))
    u = np.where(good, np.maximum(-bq - sq, 0.0), 0.0)
    u_end = np.where(good, -bq + sq, -1.0)
    active = good & (u_end > 0.0)
    hit = np.zeros_like(active)
    u_hit = np.zeros_like(u)
    for _ in range(steps):
        if not np.any(active): break
        px = ol[0] + u*dlx; py = ol[1] + u*dly; pz = ol[2] + u*dlz
        d = sdf_fn(px, py, pz)
        near = active & (d <= eps)
        hit |= near
        u_hit = np.where(near, u, u_hit)
        active &= ~near
        u = u + np.maximum(d, 0.0) * 0.85 + 0.0010
        active &= (u < u_end)
    if not np.any(hit):
        return
    hpx = ol[0] + u_hit*dlx; hpy = ol[1] + u_hit*dly; hpz = ol[2] + u_hit*dlz
    e = 0.0012
    gx = sdf_fn(hpx+e, hpy, hpz) - sdf_fn(hpx-e, hpy, hpz)
    gy = sdf_fn(hpx, hpy+e, hpz) - sdf_fn(hpx, hpy-e, hpz)
    gz = sdf_fn(hpx, hpy, hpz+e) - sdf_fn(hpx, hpy, hpz-e)
    nl = normalize(np.stack([gx, gy, gz], axis=-1))
    nwx, nwy, nwz = local_to_world_n(nl)
    tw = np.where(hit, u_hit*S, -1.0)
    update_hit(sl_, tw, nwx, nwy, nwz, mat, aux_val)

def smin(a, b, k=0.02):
    h = np.clip(0.5 + 0.5*(b - a)/k, 0.0, 1.0)
    return b*(1.0 - h) + a*h - k*h*(1.0 - h)

def capsule_sdf(px, py, pz, A, B, r):
    ax, ay, az = A; bx, by, bz = B
    pax = px - ax; pay = py - ay; paz = pz - az
    bax = bx - ax; bay = by - ay; baz = bz - az
    h = np.clip((pax*bax + pay*bay + paz*baz) / (bax*bax + bay*bay + baz*baz + 1e-12), 0.0, 1.0)
    qx = pax - bax*h; qy = pay - bay*h; qz = paz - baz*h
    return np.sqrt(qx*qx + qy*qy + qz*qz) - r

def ellipsoid_sdf(px, py, pz, C, R):
    qx = (px - C[0]) / R[0]; qy = (py - C[1]) / R[1]; qz = (pz - C[2]) / R[2]
    k0 = np.sqrt(qx*qx + qy*qy + qz*qz)
    k1 = np.sqrt((qx/R[0])**2 + (qy/R[1])**2 + (qz/R[2])**2)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)

def torus_y_sdf(px, py, pz, cy, Rmaj, rtube):
    rr = np.sqrt(px*px + pz*pz)
    return np.sqrt((rr - Rmaj)**2 + (py - cy)**2) - rtube

# ---- ray-march outer bell body ----
Cb = np.array([0.0, 0.55, 0.0])
Rb = 0.80
Cw = world_pt(Cb)
Rw = S * Rb
sl = roi_for(Cw, Rw, pad=1.10)
if sl is not None:
    ol, dlx, dly, dlz = local_rays(sl)
    ocx = ol[0] - Cb[0]; ocy = ol[1] - Cb[1]; ocz = ol[2] - Cb[2]
    bq = ocx*dlx + ocy*dly + ocz*dlz
    cq = ocx*ocx + ocy*ocy + ocz*ocz - Rb*Rb
    disc = bq*bq - cq
    good = disc > 0.0
    sq = np.sqrt(np.maximum(disc, 0.0))
    u = np.where(good, np.maximum(-bq - sq, 0.0), 0.0)
    u_end = np.where(good, -bq + sq, -1.0)
    u_plane = (0.0 - ol[1]) / np.where(np.abs(dly) > 1e-9, dly, 1e-9)
    mxp = ol[0] + u_plane*dlx
    mzp = ol[2] + u_plane*dlz
    mouth_r = np.sqrt(mxp*mxp + mzp*mzp)
    mouth_open = (dly > 1e-7) & (u_plane > 1e-4) & (mouth_r < R0*0.999)
    active = good & (u_end > 0.0) & (~mouth_open)
    hit = np.zeros_like(active)
    u_hit = np.zeros_like(u)
    eps = 0.0011
    for _ in range(88):
        if not np.any(active): break
        px = ol[0] + u*dlx
        py = ol[1] + u*dly
        pz = ol[2] + u*dlz
        d = bell_sdf(px, py, pz)
        near = active & (d <= eps)
        hit |= near
        u_hit = np.where(near, u, u_hit)
        active &= ~near
        u = u + np.maximum(d, 0.0) * 0.85 + 0.0010
        active &= (u < u_end)
    hpx = ol[0] + u_hit*dlx; hpy = ol[1] + u_hit*dly; hpz = ol[2] + u_hit*dlz
    nloc = bell_normal_local(hpx, hpy, hpz)
    nwx, nwy, nwz = local_to_world_n(nloc)
    tw = np.where(hit, u_hit*S, -1.0)
    update_hit(sl, tw, nwx, nwy, nwz, 1)

# ---- mouth rim annulus (wall thickness at the lip) ----
sl_rim = roi_for(world_pt([0.0, 0.0, 0.0]), S*R0*1.1, pad=1.15)
if sl_rim is not None:
    ol, dlx, dly, dlz = local_rays(sl_rim)
    u_plane = (0.0 - ol[1]) / np.where(np.abs(dly) > 1e-9, dly, 1e-9)
    mxp = ol[0] + u_plane*dlx
    mzp = ol[2] + u_plane*dlz
    rr = np.sqrt(mxp*mxp + mzp*mzp)
    rim_ok = (dly > 1e-7) & (u_plane > 1e-4) & (rr >= Ri0) & (rr < R0)
    nx_r = np.full_like(u_plane, -Yw[0]); ny_r = np.full_like(u_plane, -Yw[1]); nz_r = np.full_like(u_plane, -Yw[2])
    tw = np.where(rim_ok, u_plane*S, -1.0)
    update_hit(sl_rim, tw, nx_r, ny_r, nz_r, 7)

# ---- hollow interior: march to the inner shell ----
sl_in = roi_for(Cw, Rw*1.12, pad=1.20)
if sl_in is not None:
    ol, dlx, dly, dlz = local_rays(sl_in)
    u_plane = (0.0 - ol[1]) / np.where(np.abs(dly) > 1e-9, dly, 1e-9)
    mxp = ol[0] + u_plane*dlx
    mzp = ol[2] + u_plane*dlz
    mouth_r = np.sqrt(mxp*mxp + mzp*mzp)
    inside = (dly > 1e-7) & (u_plane > 1e-4) & (mouth_r < Ri0*0.998)
    u_cur = u_plane + 0.0012
    active = inside.copy()
    hit = np.zeros_like(inside)
    u_hit = np.zeros_like(u_cur)

    def clear_at(uu):
        px = ol[0] + uu*dlx; py = ol[1] + uu*dly; pz = ol[2] + uu*dlz
        rr = np.sqrt(px*px + pz*pz)
        Ri, _ = inner_profile(py)
        return Ri - rr

    f_prev = clear_at(u_cur)
    start_hit = active & (f_prev <= 0.0)
    hit |= start_hit
    u_hit = np.where(start_hit, u_cur, u_hit)
    active &= ~start_hit
    DU = 0.030
    for _ in range(80):
        if not np.any(active): break
        u_next = u_cur + DU
        f_next = clear_at(u_next)
        cross = active & (f_next <= 0.0)
        denom = f_prev - f_next
        frac = np.clip(f_prev / np.where(np.abs(denom) > 1e-9, denom, 1e-9), 0.0, 1.0)
        u_root = u_cur + frac*DU
        hit |= cross
        u_hit = np.where(cross, u_root, u_hit)
        active &= ~cross
        u_cur = u_next
        f_prev = f_next
        active &= ((u_cur - u_plane) < 2.6)
    if np.any(hit):
        hpx = ol[0] + u_hit*dlx; hpy = ol[1] + u_hit*dly; hpz = ol[2] + u_hit*dlz
        hr = np.sqrt(hpx*hpx + hpz*hpz)
        Ri_h, dRi_h = inner_profile(hpy)
        nx_i = -hpx / np.maximum(hr, 1e-6)
        ny_i = dRi_h
        nz_i = -hpz / np.maximum(hr, 1e-6)
        nl = normalize(np.stack([nx_i, ny_i, nz_i], axis=-1))
        nwx, nwy, nwz = local_to_world_n(nl)
        tw = np.where(hit, u_hit*S, -1.0)
        update_hit(sl_in, tw, nwx, nwy, nwz, 4, hpy)

# ---- clapper ball + rod inside the bell ----
M_BRONZE = 1
M_HANDLE = 2
M_INSIDE = 4
M_CLAPPER = 5
M_LEATHER = 6
M_RIM = 7
M_RUBBER = 8

# Rubber clapper: a small black rubber disk (~1 inch across relative to a ~5.5 inch
# bell mouth; local bell mouth diameter is 1.14) mounted perpendicular to the handle
# (disk plane = local XZ, normal = local Y). Its circular rim edge strikes the inner
# bell wall as the bell swings.
DISK_Y = 0.155
DISK_R = 0.105
DISK_H = 0.030
DISK_RB = 0.0015

def rubber_disk_sdf(px, py, pz):
    rr = np.sqrt(px*px + pz*pz)
    qx = rr - (DISK_R - DISK_RB)
    qy = np.abs(py - DISK_Y) - (DISK_H - DISK_RB)
    ax = np.maximum(qx, 0.0)
    ay = np.maximum(qy, 0.0)
    return np.minimum(np.maximum(qx, qy), 0.0) + np.sqrt(ax*ax + ay*ay) - DISK_RB

march_local_sdf(np.array([0.0, DISK_Y, 0.0]), DISK_R + 0.04, rubber_disk_sdf,
                M_RUBBER, steps=110, eps=0.0009, pad=1.16)

# thin metal stem from the disk center up to the inner crown
hub_w = world_pt([0.0, DISK_Y + DISK_H - 0.002, 0.0])
rod_a = world_pt([0.0, 0.88, 0.0])

def add_cyl_world(A, axis, length, r, mat):
    d = normalize(axis)
    h = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = normalize(np.cross(d, h)); v = np.cross(d, u)
    C = A + d*(length*0.5)
    slc = roi_for(C, math.sqrt((length*0.5)**2 + r*r), pad=1.15)
    if slc is None: return
    dx, dy, dz = rays(slc)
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
    inv = 1.0/max(r, 1e-9)
    nx = (u[0]*xl + v[0]*zl)*inv; ny = (u[1]*xl + v[1]*zl)*inv; nz = (u[2]*xl + v[2]*zl)*inv
    update_hit(slc, t, nx, ny, nz, mat)

rax = normalize(hub_w - rod_a)
add_cyl_world(rod_a, rax, float(np.linalg.norm(hub_w - rod_a)), 0.012*S, M_CLAPPER)

# ---- large turned crown + leather-wrapped handle + bronze pommel ----
def handle_bronze_sdf(px, py, pz):
    d_boss = ellipsoid_sdf(px, py, pz, (0.0, 1.015, 0.0), (0.138, 0.080, 0.138))
    d_neck = capsule_sdf(px, py, pz, (0.0, 1.06, 0.0), (0.0, 1.17, 0.0), 0.084)
    d_bead1 = torus_y_sdf(px, py, pz, 1.105, 0.094, 0.024)
    d_bead2 = torus_y_sdf(px, py, pz, 1.185, 0.090, 0.019)
    d_ferrule_top = ellipsoid_sdf(px, py, pz, (0.0, 1.688, 0.0), (0.110, 0.074, 0.110))
    d_capring = torus_y_sdf(px, py, pz, 1.672, 0.090, 0.021)
    d_pommel = ellipsoid_sdf(px, py, pz, (0.0, 1.772, 0.0), (0.072, 0.056, 0.072))
    d = smin(d_boss, d_neck, 0.025)
    d = smin(d, d_bead1, 0.012)
    d = smin(d, d_bead2, 0.012)
    d = smin(d, d_ferrule_top, 0.020)
    d = smin(d, d_capring, 0.012)
    d = smin(d, d_pommel, 0.022)
    return d

def handle_leather_sdf(px, py, pz):
    d_caps = capsule_sdf(px, py, pz, (0.0, 1.205, 0.0), (0.0, 1.60, 0.0), 0.096)
    d_ell = ellipsoid_sdf(px, py, pz, (0.0, 1.395, 0.0), (0.132, 0.288, 0.132))
    return np.minimum(d_caps, d_ell)

march_local_sdf(np.array([0.0, 1.42, 0.0]), 0.42, handle_bronze_sdf, M_HANDLE, steps=110, eps=0.0010, pad=1.18)
march_local_sdf(np.array([0.0, 1.40, 0.0]), 0.39, handle_leather_sdf, M_LEATHER, steps=110, eps=0.0010, pad=1.18)

# ---- background ----
bg = np.zeros((HR, WR, 3))
gx = PXg; gy = PYg
bg[...,0] = 0.003 + 0.004*np.clip(1.0 - (gx + 300)/800, 0, 1)
bg[...,1] = 0.006 + 0.009*np.clip(1.0 - (gx + 300)/800, 0, 1)
bg[...,2] = 0.015 + 0.026*np.clip(1.0 - (gx + 300)/800, 0, 1)
right = np.clip((gx - 45.0) / 430.0, 0.0, 1.0)
bg *= (1.0 - 0.78*right[...,None])
gd = np.sqrt(((gx - 285.0)*0.85)**2 + ((gy - 310.0)*0.68)**2)
glow1 = np.exp(-(gd/205.0)**2) * 0.22
glow2 = np.exp(-(gd/98.0)**2) * 0.25
bg[...,0] += glow1*1.0 + glow2*1.0
bg[...,1] += glow1*0.32 + glow2*0.42
bg[...,2] += glow1*0.07 + glow2*0.12
shaft = (np.exp(-((gx - (230.0 + 0.08*(gy - 100.0)))/50.0)**2) * np.exp(-((gy - 280.0)/250.0)**2) * 0.04 +
         np.exp(-((gx - (350.0 + 0.05*(gy - 100.0)))/62.0)**2) * np.exp(-((gy - 290.0)/240.0)**2) * 0.03)
bg[...,0] += shaft*1.0; bg[...,1] += shaft*0.60; bg[...,2] += shaft*0.26
cool = np.exp(-(((gx-220)/280.0)**2 + ((gy-80)/190.0)**2)) * 0.12
bg[...,2] += cool; bg[...,1] += cool*0.55; bg[...,0] += cool*0.2
floor = np.exp(-((gy-525.0)/48.0)**2) * np.exp(-((gx-290.0)/220.0)**2)
bg[...,0] += floor*0.15; bg[...,1] += floor*0.065; bg[...,2] += floor*0.025
hor = np.exp(-((gy-558.0)/6.0)**2) * np.exp(-((gx-290.0)/280.0)**2)
bg[...,0] += hor*0.03; bg[...,1] += hor*0.038; bg[...,2] += hor*0.05
bg += (rng.random((HR, WR, 1)) - 0.5) * 0.010

# ---- environment ----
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
    e += (np.exp(-((y - 0.03)/0.09)**2))[...,None] * np.array([0.20, 0.058, 0.014])
    L1 = normalize([-0.50, 0.62, 0.60]); d1 = np.clip(rd @ L1, 0.0, 1.0)
    e += (d1**140*18.0 + d1**26*1.3 + d1**5*0.055)[...,None] * np.array([1.0, 0.83, 0.60])
    L2 = normalize([0.60, -0.18, 0.78]); d2 = np.clip(rd @ L2, 0.0, 1.0)
    e += (d2**45*4.0 + d2**10*0.14)[...,None] * np.array([1.0, 0.46, 0.14])
    L3 = normalize([0.58, 0.46, 0.37]); d3 = np.clip(rd @ L3, 0.0, 1.0)
    e += (d3**120*11.0 + d3**24*0.40)[...,None] * np.array([0.30, 0.56, 1.0])
    L0 = normalize([-0.62, 0.06, 0.78]); d0 = np.clip(rd @ L0, 0.0, 1.0)
    e += (d0**95*15.0 + d0**18*1.1)[...,None] * np.array([1.0, 0.78, 0.46])
    Lc = normalize([0.58, 0.03, 0.81]); dc = np.clip(rd @ Lc, 0.0, 1.0)
    e += (dc**85*8.0 + dc**16*0.45)[...,None] * np.array([0.42, 0.66, 1.0])
    front = np.exp(-((rd[...,0] - 0.03)/0.50)**2 - ((rd[...,1] - 0.17)/0.38)**2) * np.clip(rd[...,2], 0.0, 1.0)
    e += front[...,None] * np.array([2.3, 1.55, 0.72]) * 1.15
    strip = np.exp(-((rd[...,1] - 0.72)/0.040)**2) * np.exp(-(rd[...,0]/0.13)**2)
    strip = np.where(rd[...,2] > 0.2, strip, 0.0)
    e += strip[...,None] * np.array([1.0, 0.88, 0.70]) * 3.0
    e *= (1.0 - 0.88*np.clip((-rd[...,1] - 0.02)/0.22, 0.0, 1.0))[...,None]
    return e

# ---- shading ----
hys, hxs = np.where(best_mat >= 0)
t_hit = best_t[hys, hxs]
mat_hit = best_mat[hys, hxs]
aux_hit = best_aux[hys, hxs]
dxh = DX[hys, hxs]; dyh = DY[hys, hxs]; dzh = DZ[hys, hxs]
P = np.stack([O[0] + t_hit*dxh, O[1] + t_hit*dyh, O[2] + t_hit*dzh], axis=-1)
N = normalize(np.stack([best_nx[hys, hxs], best_ny[hys, hxs], best_nz[hys, hxs]], axis=-1))
V = -np.stack([dxh, dyh, dzh], axis=-1)
flip = np.sum(N*V, axis=-1) < 0.0
N[flip] *= -1.0
ndv = np.clip(np.sum(N*V, axis=-1), 0.0, 1.0)
Rw = normalize(2.0*ndv[:,None]*N - V)
env = env_map(Rw)

albedo = np.zeros_like(P); metallic = np.zeros(len(P)); rough = np.full(len(P), 0.5)
for mid, base, met, rgh in [
    (M_BRONZE, (0.95, 0.57, 0.18), 1.0, 0.10),
    (M_HANDLE, (0.88, 0.50, 0.15), 1.0, 0.13),
    (M_RIM, (0.82, 0.47, 0.14), 1.0, 0.17),
    (M_INSIDE, (0.66, 0.39, 0.12), 0.94, 0.26),
    (M_CLAPPER, (0.55, 0.50, 0.42), 1.0, 0.26),
    (M_RUBBER, (0.0035, 0.0035, 0.0035), 0.0, 0.80),
    (M_LEATHER, (0.105, 0.034, 0.017), 0.0, 0.44),
]:
    m = mat_hit == mid
    albedo[m] = base; metallic[m] = met; rough[m] = rgh

# local coords for surface detail (rings / patina / leather / interior)
pl = (ROT_T @ (P - P0).T).T / S
yl = np.clip(pl[:,1], 0.0, H_BELL)
m_b = mat_hit == M_BRONZE
if np.any(m_b):
    groove = np.zeros(len(P))
    for yy, wdt, amp in [(0.055,0.010,0.55),(0.30,0.008,0.28),(0.72,0.008,0.26),(0.90,0.010,0.35)]:
        groove += amp * np.exp(-((yl - yy)/wdt)**2)
    pat = 0.5 + 0.5*np.sin(pl[:,0]*21.0 + np.sin(pl[:,2]*17.0)) * np.sin(yl*31.0 + pl[:,2]*9.0)
    albedo[m_b] *= (1.0 - 0.55*np.clip(groove[m_b], 0, 1))[:,None]
    albedo[m_b] *= (0.84 + 0.22*pat[m_b])[:,None]
    edge = np.exp(-((yl - 0.0)/0.035)**2) + 0.8*np.exp(-((yl - 1.0)/0.05)**2)
    albedo[m_b] *= (1.0 - 0.32*np.clip(edge[m_b], 0, 1))[:,None]

m_h = mat_hit == M_HANDLE
if np.any(m_h):
    hy = pl[m_h,1]
    pat = 0.5 + 0.5*np.sin(pl[m_h,0]*34.0 + np.sin(pl[m_h,2]*27.0)) * np.sin(hy*44.0 + pl[m_h,2]*12.0)
    albedo[m_h] *= (0.86 + 0.18*pat)[:,None]
    rings = (np.exp(-((hy - 1.125)/0.012)**2) + np.exp(-((hy - 1.165)/0.010)**2) +
             np.exp(-((hy - 1.655)/0.012)**2) + np.exp(-((hy - 1.725)/0.012)**2) +
             0.8*np.exp(-((hy - 1.025)/0.020)**2))
    albedo[m_h] *= (1.0 - 0.30*np.clip(rings, 0, 1))[:,None]

m_i = mat_hit == M_INSIDE
if np.any(m_i):
    iy = pl[m_i,1]
    th = np.arctan2(pl[m_i,2], pl[m_i,0])
    pat = 0.5 + 0.5*np.sin(th*19.0 + iy*41.0) * np.sin(iy*57.0 + th*7.0)
    albedo[m_i] *= (0.80 + 0.24*pat)[:,None]
    albedo[m_i] *= (1.0 - 0.22*np.clip(np.exp(-((iy)/0.035)**2), 0, 1))[:,None]

m_l = mat_hit == M_LEATHER
if np.any(m_l):
    lx = pl[m_l,0]; ly = pl[m_l,1]; lz = pl[m_l,2]
    th = np.arctan2(lz, lx)
    wrap_ph = 4.0*th + 92.0*(ly - 1.12)
    ridge = 0.5 + 0.5*np.sin(wrap_ph)
    seam = np.clip(1.0 - np.abs(np.sin(wrap_ph))*6.0, 0.0, 1.0)
    fine = 0.5 + 0.5*np.sin(wrap_ph*4.0 + 0.7)
    albedo[m_l] *= (0.78 + 0.28*ridge + 0.05*fine)[:,None] * (1.0 - 0.35*seam)[:,None]
    # subtle leather grain
    grain = 0.5 + 0.5*np.sin(lx*180.0 + ly*140.0) * np.sin(lz*170.0 + ly*90.0)
    albedo[m_l] *= (0.90 + 0.16*grain)[:,None]
    rough[m_l] = 0.36 + 0.22*(1.0 - ridge) + 0.06*grain

m_c = mat_hit == M_CLAPPER
if np.any(m_c):
    albedo[m_c] *= (0.88 + 0.16*(0.5 + 0.5*np.sin(P[m_c,0]*90.0 + P[m_c,1]*75.0)))[:,None]

m_r = mat_hit == M_RUBBER
if np.any(m_r):
    # matte black rubber with crisp sharp disk edges (no molding ribs/tread)
    rx_ = pl[m_r,0]; ry_ = pl[m_r,1]; rz_ = pl[m_r,2]
    grain = 0.5 + 0.5*np.sin(rx_*260.0 + rz_*230.0) * np.sin(ry_*210.0)
    rough[m_r] = 0.78 + 0.08*grain

def light_dir(v):
    v = np.array(v, dtype=np.float64); return v/np.linalg.norm(v)
LIGHTS = [
    (light_dir([-0.50, 0.62, 0.60]), np.array([1.0, 0.84, 0.62]), 1.7),
    (light_dir([0.58, 0.46, 0.37]), np.array([0.42, 0.66, 1.0]), 1.0),
    (light_dir([0.20, 0.20, 0.96]), np.array([1.0, 0.78, 0.52]), 0.55),
]
F0 = np.where(metallic[:,None] > 0.5, albedo, np.full_like(albedo, 0.04))
F = F0 + (1.0 - F0)*((1.0 - ndv)**5)[:,None]
spec_scale = np.where(metallic > 0.5, 1.0, 0.18)
spec_env = env * F * (1.0 - 0.35*np.clip(rough, 0, 1))[:,None] * spec_scale[:,None]
diffuse = np.zeros_like(P)
for Ldir, Lcol, Lint in LIGHTS:
    ndl = np.clip(N @ Ldir, 0.0, 1.0)
    Hvec = normalize(Ldir + V)
    ndh = np.clip(np.sum(N*Hvec, axis=-1), 0.0, 1.0)
    expo = 24.0 + 180.0*(1.0 - np.clip(rough, 0.05, 0.95))**2
    spec_direct = (ndh**expo) * Lint
    tint = np.where(metallic[:,None] > 0.5, albedo, np.ones_like(albedo))
    spec_env += (spec_direct*ndl)[:,None] * tint * (0.04 + 0.96*metallic)[:,None] * 0.75
    diffuse += (albedo * (1.0 - metallic)[:,None] * ndl[:,None] * Lint * 0.55) * (Lcol[None,:] / max(Lcol.max(), 1e-6))
amb_col = np.array([0.030, 0.026, 0.024])
diffuse += albedo * (1.0 - metallic)[:,None] * amb_col[None,:] * 0.45
lit = spec_env * (0.55 + 0.45*metallic)[:,None] + diffuse
# warm cavity occlusion for inner shell and clapper
cav_mask = (mat_hit == M_INSIDE) | (mat_hit == M_CLAPPER) | (mat_hit == M_RUBBER)
if np.any(cav_mask):
    cy = np.clip(pl[cav_mask,1], 0.0, 1.0)
    ao = 0.16 + 0.84*np.exp(-cy*1.38)
    lit[cav_mask] *= ao[:,None]
lit = np.clip(lit * 1.10, 0.0, 12.0)
# Foreground is already tone-mapped; keep it linear here because the global
# tone-map + gamma pass below runs over the whole image.
toned = 1.0 - np.exp(-lit)
img = bg.copy()
img[hys, hxs] = toned

# tone map background + gamma
img = np.clip(img, 0.0, 5.0)
img = 1.0 - np.exp(-img * 1.06)
img = np.power(np.clip(img, 0.0, 1.0), 1.0/2.2)

hi_img = Image.fromarray((np.clip(img, 0, 1)*255 + 0.5).astype(np.uint8), "RGB")
arr = np.asarray(hi_img).astype(np.float32) / 255.0
bright = np.clip(arr - 0.62, 0.0, 1.0)
bimg = Image.fromarray((bright*255).astype(np.uint8))
b1 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=18*SS/2))).astype(np.float32)/255.0
b2 = np.asarray(bimg.filter(ImageFilter.GaussianBlur(radius=5*SS/2))).astype(np.float32)/255.0
arr = np.clip(arr + b1*0.55 + b2*0.35, 0.0, 1.0)
hi_img = Image.fromarray((arr*255 + 0.5).astype(np.uint8), "RGB")

# ---- swirling golden motion arcs (gyratory swing trails) ----
layer = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dl = ImageDraw.Draw(layer)
cx, cy = 292.0 * SS, 355.0 * SS
def rot_pt(x, y, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (cx + x*c - y*s, cy + x*s + y*c)
arcs = [
    (245.0*SS, 92.0*SS, math.radians(-16), 0.55, 1.00, 7.5*SS, 130),
    (300.0*SS, 112.0*SS, math.radians(-22), 0.10, 0.48, 5.5*SS, 100),
    (205.0*SS, 76.0*SS, math.radians(-8), 0.60, 0.95, 4.5*SS, 110),
]
for rx, ry, rot, t0, t1, width, alpha in arcs:
    n = 220
    pts = []
    for i in range(n):
        t = t0 + (t1 - t0) * i / (n - 1)
        ang = 2*math.pi*t
        px, py = rot_pt(rx*math.cos(ang), ry*math.sin(ang), rot)
        pts.append((px, py, math.sin(math.pi * i / (n - 1))))
    for i in range(n - 1):
        x0, y0, f0 = pts[i]; x1, y1, f1 = pts[i+1]
        fade = 0.5 * (f0 + f1)
        w = max(1.0, width * (0.25 + 0.75 * fade))
        a = int(alpha * (0.15 + 0.85 * fade))
        col = (255, int(188 + 40*fade), int(92 + 62*fade), a)
        dl.line([(x0, y0), (x1, y1)], fill=col, width=int(round(w)))
layer_glow = layer.filter(ImageFilter.GaussianBlur(radius=9*SS/2))
layer_core = layer.filter(ImageFilter.GaussianBlur(radius=1.5*SS/2))
hi_img = Image.alpha_composite(hi_img.convert("RGBA"), layer_glow).convert("RGB")
hi_img = Image.alpha_composite(hi_img.convert("RGBA"), layer_core).convert("RGB")

# dust/sparkles
part = Image.new("RGBA", (WR, HR), (0, 0, 0, 0))
dr = ImageDraw.Draw(part)
for _ in range(120):
    px = rng.uniform(10, 540) * SS
    py = rng.uniform(10, H - 10) * SS
    rad = rng.uniform(0.8, 3.0) * SS * 0.6
    warm = rng.random() < 0.8
    col = (255, int(185 + 45*rng.random()), int(95 + 70*rng.random()), int(35 + 100*rng.random())) if warm else (170, 210, 255, int(30 + 60*rng.random()))
    dr.ellipse([px-rad, py-rad, px+rad, py+rad], fill=col)
part = part.filter(ImageFilter.GaussianBlur(radius=1.1*SS))
hi_img = Image.alpha_composite(hi_img.convert("RGBA"), part).convert("RGB")

# vignette + right scrim
arr = np.asarray(hi_img).astype(np.float32)/255.0
yy, xx = np.mgrid[0:HR, 0:WR].astype(np.float32)
xx /= SS; yy /= SS
vx = (xx - 285.0) / (W*0.72); vy = (yy - 335.0) / (H*0.62)
vig = 1.0 - 0.32*np.clip((vx*vx + vy*vy)*0.8, 0.0, 1.0)
arr *= vig[..., None]
scrim = np.clip((xx - 510.0)/120.0, 0.0, 1.0)
arr *= (1.0 - 0.42*scrim)[..., None] * np.array([1.0, 0.98, 0.95])[None,None,:]
arr = np.clip(arr, 0, 1)
out = Image.fromarray((arr*255 + 0.5).astype(np.uint8), "RGB")
out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "handbell_hero.png")
os.makedirs(os.path.dirname(out_path), exist_ok=True)
out.save(out_path)
out.save(out_path.replace(".png", ".jpg"), quality=94, subsampling=0, optimize=True)
print("wrote", out_path, out.size)
