"""Signed distance primitives, blends and 3D noise (numpy, vectorised over points P of shape (N, 3)).

Distances are in metres, negative inside. Rotations are 3x3 matrices whose columns are the primitive's local axes in
world space (so world -> local is P @ R)."""
import numpy as np
from scipy.ndimage import map_coordinates
from scipy.spatial import cKDTree

F = np.float32


def _n(v):
    return np.sqrt(np.einsum('ij,ij->i', v, v))


def sphere(P, c, r):
    return _n(P - np.asarray(c, F)) - r


def ellipsoid(P, c, r, R=None):
    q = P - np.asarray(c, F)
    if R is not None:
        q = q @ np.asarray(R, F)
    r = np.asarray(r, F)
    k0 = _n(q / r)
    k1 = _n(q / (r * r))
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)


def capsule(P, a, b, r):
    a = np.asarray(a, F); ba = np.asarray(b, F) - a; pa = P - a
    h = np.clip(pa @ ba / max(float(ba @ ba), 1e-12), 0.0, 1.0)
    return _n(pa - h[:, None] * ba) - r


def roundcone(P, a, b, r1, r2):
    """Cone with spherical caps of radius r1 at a and r2 at b (Inigo Quilez)."""
    a = np.asarray(a, F); b = np.asarray(b, F); ba = b - a
    l2 = float(ba @ ba); rr = r1 - r2; a2 = l2 - rr * rr; il2 = 1.0 / l2
    pa = P - a; y = pa @ ba; z = y - l2
    xv = pa * l2 - y[:, None] * ba; x2 = np.einsum('ij,ij->i', xv, xv)
    y2 = y * y * l2; z2 = z * z * l2
    k = np.sign(rr) * rr * rr * x2
    d = (np.sqrt(np.maximum(x2 * a2 * il2, 0)) + y * rr) * il2 - r1
    c1 = np.sign(z) * a2 * z2 > k
    c2 = (np.sign(y) * a2 * y2 < k) & ~c1
    d = np.where(c1, np.sqrt(x2 + z2) * il2 - r2, d)
    d = np.where(c2, np.sqrt(x2 + y2) * il2 - r1, d)
    return d


def roundbox(P, c, half, R=None, rr=0.0):
    q = P - np.asarray(c, F)
    if R is not None:
        q = q @ np.asarray(R, F)
    q = np.abs(q) - (np.asarray(half, F) - rr)
    return _n(np.maximum(q, 0)) + np.minimum(q.max(axis=1), 0) - rr


def torus(P, c, R_, r, Rm=None):
    """Torus around the local y axis."""
    q = P - np.asarray(c, F)
    if Rm is not None:
        q = q @ np.asarray(Rm, F)
    xz = np.sqrt(q[:, 0] ** 2 + q[:, 2] ** 2) - R_
    return np.sqrt(xz * xz + q[:, 1] ** 2) - r


def plane(P, n, o):
    """Distance above the plane through o with normal n (positive on the normal side)."""
    n = np.asarray(n, F); n = n / np.linalg.norm(n)
    return (P - np.asarray(o, F)) @ n


def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b * (1 - h) + a * h - k * h * (1 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


def rot(axis, ang):
    axis = np.asarray(axis, float); axis = axis / np.linalg.norm(axis)
    x, y, z = axis; c, s = np.cos(ang), np.sin(ang); C = 1 - c
    return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, c + z * z * C]], F)


def frame(u, fwd=(0, 0, 1)):
    """Rotation whose local y axis is u, local z as close as possible to fwd."""
    u = np.asarray(u, float); u = u / np.linalg.norm(u)
    f = np.asarray(fwd, float); f = f - u * (f @ u)
    if np.linalg.norm(f) < 1e-6:
        f = np.array([1.0, 0, 0]) - u * u[0]
    f = f / np.linalg.norm(f); x = np.cross(u, f)
    return np.stack([x, u, f], axis=1).astype(F)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Noise3:
    """Smooth value noise on a periodic random lattice (cubic interpolation)."""
    def __init__(self, seed, cell, n=64):
        self.g = np.random.default_rng(seed).random((n, n, n)).astype(F)
        self.cell = cell; self.n = n

    def __call__(self, P):
        c = (P / self.cell).T
        return map_coordinates(self.g, c, order=3, mode='grid-wrap').astype(F)

    def fbm(self, P, oct=4, lac=2.03, gain=0.5):
        s = np.zeros(len(P), F); a = 0.5; q = P.copy()
        for i in range(oct):
            s += a * self(q + i * 1.37); q = q * lac; a *= gain
        return s


class Voronoi3:
    """Cells around jittered seeds: distance to the nearest seed, distance to the cell boundary, cell id."""
    def __init__(self, seed, lo, hi, spacing, jitter=0.9):
        rng = np.random.default_rng(seed)
        axes = [np.arange(l - spacing, h + 2 * spacing, spacing) for l, h in zip(lo, hi)]
        g = np.stack(np.meshgrid(*axes, indexing='ij'), -1).reshape(-1, 3)
        self.s = (g + (rng.random(g.shape) - 0.5) * spacing * jitter).astype(F)
        self.t = cKDTree(self.s); self.h = rng.random(len(self.s)).astype(F)

    def __call__(self, P):
        d, i = self.t.query(P, k=2, workers=-1)
        a = self.s[i[:, 0]]; b = self.s[i[:, 1]]
        m = 0.5 * (a + b); n = (b - a); n /= np.linalg.norm(n, axis=1, keepdims=True)
        edge = np.abs(np.einsum('ij,ij->i', P - m, n))
        return d[:, 0].astype(F), edge.astype(F), self.h[i[:, 0]]
