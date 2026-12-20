"""Hero forge: builds the lifelike monster heroes from scratch (no scanned or purchased meshes).

    python forge.py [hero ...]        -> deps/avatars/hero_<id>.glb

Pipeline per character: proportioned skeleton (bone orientations of a Mixamo-compatible template, so every pose, gesture
and animation clip fits) -> signed-distance anatomy + gear (anatomy.py, heroes.py) -> marching cubes -> smoothing ->
quadric decimation -> material per face (which layer forms the surface) -> skin weights from primitive proximity ->
face blend shapes (ARKit 52 + Oculus visemes: jaw hinge, lid rotation about the eyeball, lip / cheek / brow regions) ->
eyeballs with a generated iris texture, teeth, tongue -> glTF binary."""
import io, os, sys, time
import numpy as np
import fast_simplification
import trimesh
from skimage.measure import marching_cubes
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sdf as S
import anatomy as A
from rig import Skeleton, GLB
import heroes

F = np.float32
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
AVATARS = os.path.join(ROOT, 'deps', 'avatars')
TEMPLATE = os.path.join(AVATARS, 'mpfb.glb')

MORPHS = ['browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight', 'cheekPuff', 'cheekSquintLeft', 'cheekSquintRight',
          'eyeBlinkLeft', 'eyeBlinkRight', 'eyeLookDownLeft', 'eyeLookDownRight', 'eyeLookInLeft', 'eyeLookInRight', 'eyeLookOutLeft', 'eyeLookOutRight',
          'eyeLookUpLeft', 'eyeLookUpRight', 'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight', 'jawForward', 'jawLeft', 'jawOpen', 'jawRight',
          'mouthClose', 'mouthDimpleLeft', 'mouthDimpleRight', 'mouthFrownLeft', 'mouthFrownRight', 'mouthFunnel', 'mouthLeft', 'mouthLowerDownLeft',
          'mouthLowerDownRight', 'mouthPressLeft', 'mouthPressRight', 'mouthPucker', 'mouthRight', 'mouthRollLower', 'mouthRollUpper', 'mouthShrugLower',
          'mouthShrugUpper', 'mouthSmileLeft', 'mouthSmileRight', 'mouthStretchLeft', 'mouthStretchRight', 'mouthUpperUpLeft', 'mouthUpperUpRight',
          'noseSneerLeft', 'noseSneerRight', 'tongueOut', 'viseme_CH', 'viseme_DD', 'viseme_E', 'viseme_FF', 'viseme_I', 'viseme_O', 'viseme_PP',
          'viseme_RR', 'viseme_SS', 'viseme_TH', 'viseme_U', 'viseme_aa', 'viseme_kk', 'viseme_nn', 'viseme_sil']


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


# ------------------------------------------------------------------ meshing
def _interp_axis(a, axis, coords):
    i0 = np.clip(np.floor(coords).astype(np.int64), 0, a.shape[axis] - 2); t = (coords - i0).astype(F)
    sh = [1, 1, 1]; sh[axis] = -1; t = t.reshape(sh)
    return np.take(a, i0, axis=axis) * (1 - t) + np.take(a, i0 + 1, axis=axis) * t


def _eval_points(sc, P, chunk=1_500_000):
    out = np.empty(len(P), F)
    for i in range(0, len(P), chunk):
        out[i:i + chunk] = sc.eval(P[i:i + chunk])
    return out


def sample_volume(sc, lo, hi, vox, coarse=3):
    """Distance volume: a coarse pass everywhere, the exact field only in a narrow band around the surface."""
    axes = [np.arange(l, h + vox, vox, dtype=F) for l, h in zip(lo, hi)]
    c = vox * coarse; caxes = [np.arange(l, h + 2 * c, c, dtype=F) for l, h in zip(lo, hi)]
    G = np.stack(np.meshgrid(*caxes, indexing='ij'), -1).reshape(-1, 3)
    cv = _eval_points(sc, G).reshape([len(a) for a in caxes])
    v = cv
    for ax in range(3):
        v = _interp_axis(v, ax, (axes[ax] - lo[ax]) / c)
    band = np.nonzero(np.abs(v) < 2.2 * c)
    P = np.column_stack([axes[0][band[0]], axes[1][band[1]], axes[2][band[2]]]).astype(F)
    v[band] = _eval_points(sc, P)
    return v


def snap(sc, V, vox, iters=3):
    """Move vertices onto the exact zero surface of the field (Newton steps along the gradient, at most 1.5 voxels each)."""
    V = V.copy(); e = vox * 0.5
    for _ in range(iters):
        d = sc.eval(V)
        g = np.column_stack([(sc.eval(V + F([e, 0, 0])) - sc.eval(V - F([e, 0, 0]))), (sc.eval(V + F([0, e, 0])) - sc.eval(V - F([0, e, 0]))),
                             (sc.eval(V + F([0, 0, e])) - sc.eval(V - F([0, 0, e])))]) / (2 * e)
        n2 = np.maximum(np.sum(g * g, 1), 1e-6)
        step = (d / n2)[:, None] * g
        L = np.linalg.norm(step, axis=1, keepdims=True); step *= np.minimum(1, 1.5 * vox / np.maximum(L, 1e-9))
        V -= step.astype(F)
    return V


def laplace(V, Fc, lam=0.5):
    """One umbrella smoothing step (towards the neighbour average)."""
    n = len(V); i = np.concatenate([Fc[:, 0], Fc[:, 1], Fc[:, 2], Fc[:, 1], Fc[:, 2], Fc[:, 0]]); j = np.concatenate([Fc[:, 1], Fc[:, 2], Fc[:, 0], Fc[:, 0], Fc[:, 1], Fc[:, 2]])
    acc = np.zeros((n, 3), np.float64); np.add.at(acc, i, V[j]); cnt = np.bincount(i, minlength=n)[:, None]
    avg = acc / np.maximum(cnt, 1)
    return (V + lam * (avg - V) * (cnt > 0)).astype(F)


def mesh_scene(sc, lo, hi, vox, faces, smooth=True):
    lo = np.asarray(lo, F); hi = np.asarray(hi, F)
    vol = sample_volume(sc, lo, hi, vox)
    v, f, _, _ = marching_cubes(vol, 0.0, spacing=(vox, vox, vox))
    v = (v + lo).astype(F); f = f[:, ::-1]
    if len(f) > faces:
        v, f = fast_simplification.simplify(v, f, target_reduction=1 - faces / len(f), agg=7)
    if smooth:   # relax the decimated triangulation (removes creases), then put every vertex back on the exact surface
        v = np.asarray(v, F); v = snap(sc, v, vox)
        for _ in range(2):
            v = snap(sc, laplace(v, f, 0.5), vox, 2)
    m = trimesh.Trimesh(v, f, process=True)
    m.update_faces(m.nondegenerate_faces()); m.remove_unreferenced_vertices()
    if m.volume < 0:   # outward-facing triangles
        m.invert()
    return np.asarray(m.vertices, F), np.asarray(m.faces, np.int64), np.asarray(m.vertex_normals, F)


def face_labels(sc, V, Fc, extra=None):
    """Material per face: the layer whose surface the face lies on (smallest |distance| at the face centre)."""
    C = V[Fc].mean(axis=1)
    _, layers = sc.eval(C, layers=True)
    names = [n for n, _ in layers]; D = np.stack([np.abs(d) for _, d in layers], 1)
    lab = np.array(names, object)[np.argmin(D, axis=1)]
    if extra is not None:
        lab = extra(C, lab)
    return lab


# ------------------------------------------------------------------ skinning
GROUP_LINKS = {('torso', 'LeftArm'), ('torso', 'RightArm'), ('torso', 'LeftLeg'), ('torso', 'RightLeg'), ('torso', 'neck'), ('neck', 'head'),
               ('hand', 'LeftArm'), ('hand', 'RightArm')}


def skin_weights(V, prims, names, tau=0.012, tau_x=0.0035):
    """Bone weights from primitive proximity. prims: objects with f, bone, group. Groups not linked to the nearest
    primitive's group (another finger, the other leg) blend over tau_x only."""
    cand = [p for p in prims if p.bone in names]
    D = np.stack([p.f(V) for p in cand], 1)                          # (N, M)
    near = np.argmin(D, 1); groups = np.array([p.group for p in cand], object)
    g0 = groups[near]
    dmin = D[np.arange(len(V)), near][:, None]
    same = (groups[None, :] == g0[:, None])
    linked = np.zeros_like(same)
    for a, b in GROUP_LINKS:
        linked |= ((g0[:, None] == a) & (groups[None, :] == b)) | ((g0[:, None] == b) & (groups[None, :] == a))
    linked |= np.vectorize(lambda a, b: (a.startswith('f') and b == 'hand') or (b.startswith('f') and a == 'hand'))(g0[:, None], groups[None, :])
    t = np.where(same, tau, np.where(linked, tau * 0.6, tau_x))
    W = np.exp(-np.clip((D - dmin) / t, 0, 60))
    bix = np.array([names.index(p.bone) for p in cand])
    B = np.zeros((len(V), len(names)), F)
    for j in range(len(cand)):
        B[:, bix[j]] += W[:, j]
    top = np.argsort(-B, 1)[:, :4]
    w = np.take_along_axis(B, top, 1); w[w < 0.02 * w[:, :1]] = 0; w /= w.sum(1, keepdims=True)
    return top.astype(np.uint16), w.astype(F)


# ------------------------------------------------------------------ face blend shapes
def _rotX(Pq, pivot, ang):
    q = Pq - pivot; c, s = np.cos(ang), np.sin(ang)
    y = q[:, 1] * c - q[:, 2] * s; z = q[:, 1] * s + q[:, 2] * c
    return np.column_stack([q[:, 0], y, z]) + pivot


def face_morphs(V, fc, p, kind='head'):
    """Blend shape deltas (N, 3) in metres for the head mesh, lower teeth / tongue ('jaw') or an eyeball ('eyeL' / 'eyeR')."""
    h = fc.hs; ec = fc.ec; q = (V - ec) / h; N = len(V); Z = np.zeros((N, 3), F)
    m = (fc.mouth - ec) / h; mw = fc.mw / h; piv = (fc.hinge - ec) / h
    out = {}
    g = lambda c, r: np.exp(-np.sum((q - np.asarray(c, F)) ** 2, 1) / (r * r))[:, None]
    sm = S.smoothstep
    JAW = p.get('jawOpen', 0.33)
    # jaw weight: everything under the lip line in front of the ears; sharp across the lips, soft beyond the corners
    if kind in ('jaw', 'tongue'):
        wj = np.ones(N, F)
    elif kind == 'head':
        ax = np.abs(q[:, 0]); deep = np.clip((m[2] - 0.006 - q[:, 2]) / 0.02, 0, 1)   # inside the mouth the back wall blends gradually
        bw = 0.0012 + 0.03 * np.clip((ax - mw * 0.95) / 0.02, 0, 1) + 0.022 * deep
        yc = m[1] + 0.0012 * np.clip(1 - (ax / mw) ** 2, 0, 1)
        wy = sm(yc + bw / 2, yc - bw / 2, q[:, 1])
        wj = (wy * sm(-0.1, -0.06, q[:, 2]) * sm(-0.17, -0.125, q[:, 1]) * sm(0.075, 0.055, ax)).astype(F)
    else:
        wj = np.zeros(N, F)

    def jaw(f):
        if not wj.any():
            return Z.copy()
        return (_jaw_field(q, piv, JAW * f, wj) - q) * h

    def comb(*parts):
        d = Z.copy()
        for a in parts:
            d = d + a
        return d.astype(F)
    if kind in ('eyeL', 'eyeR'):
        e = ((fc.eL if kind == 'eyeL' else fc.eR) - ec) / h; sgn = 1 if kind == 'eyeL' else -1
        def rot_eye(axis, ang):
            R = S.rot(axis, ang); return (((q - e) @ R.T) + e - q) * h
        for nm in MORPHS:
            out[nm] = Z
        A_ = 0.42
        side = 'Left' if kind == 'eyeL' else 'Right'
        out['eyeLookUp' + side] = rot_eye([1, 0, 0], -A_ * 0.75); out['eyeLookDown' + side] = rot_eye([1, 0, 0], A_ * 0.7)
        out['eyeLookOut' + side] = rot_eye([0, 1, 0], sgn * A_); out['eyeLookIn' + side] = rot_eye([0, 1, 0], -sgn * A_)
        return {k: v.astype(F) for k, v in out.items()}
    # lips / corners / regions
    ax = np.abs(q[:, 0]); front = sm(m[2] - 0.022, m[2] - 0.01, q[:, 2])[:, None]
    lipx = np.exp(-(q[:, 0] / (mw * 1.05)) ** 6)[:, None]
    Mu = lipx * np.exp(-((q[:, 1] - (m[1] + 0.0065)) / 0.0075) ** 2)[:, None] * front * (q[:, 1] > m[1])[:, None]
    Ml = lipx * np.exp(-((q[:, 1] - (m[1] - 0.0075)) / 0.0085) ** 2)[:, None] * front * (q[:, 1] <= m[1])[:, None]
    if kind != 'head':
        Mu = Mu * 0; Ml = Ml * 0
    Mm = g(m + F([0, 0, -0.004]), 0.024) * (1 if kind == 'head' else 0)
    C = {s: g(m + F([s * mw, 0.0, -0.008]), 0.013) * (1 if kind == 'head' else 0) for s in (1, -1)}
    half = {1: (q[:, 0] > 0)[:, None].astype(F), -1: (q[:, 0] <= 0)[:, None].astype(F)}
    v3 = lambda x, y, z: np.asarray([x, y, z], F)
    sideL = {1: 'Left', -1: 'Right'}
    for s in (1, -1):
        L = sideL[s]
        out['mouthSmile' + L] = (C[s] * v3(s * 0.0045, 0.0055, -0.004) + g(v3(s * 0.036, -0.04, 0.0), 0.016) * v3(0, 0.003, 0.001) * (kind == 'head')) * h
        out['mouthFrown' + L] = C[s] * v3(0, -0.005, -0.001) * h
        out['mouthStretch' + L] = C[s] * v3(s * 0.006, -0.0015, -0.002) * h
        out['mouthDimple' + L] = C[s] * v3(s * 0.0015, 0, -0.003) * h
        out['mouthPress' + L] = (Mu * v3(0, -0.0012, -0.0008) + Ml * v3(0, 0.0014, -0.0008)) * half[s] * h
        out['mouthUpperUp' + L] = Mu * half[s] * v3(0, 0.0042, 0.001) * h
        out['mouthLowerDown' + L] = Ml * half[s] * v3(0, -0.0045, 0.001) * h
        out['cheekSquint' + L] = g(v3(s * 0.04, -0.024, 0.004), 0.016) * v3(0, 0.003, 0.001) * h * (kind == 'head')
        out['noseSneer' + L] = g(v3(s * 0.013, -0.036, 0.019), 0.011) * v3(0, 0.0032, 0.0008) * h * (kind == 'head')
        out['browDown' + L] = g(v3(s * 0.028, 0.02, 0.008), 0.018) * v3(-s * 0.001, -0.0035, 0.001) * h * (kind == 'head')
        out['browOuterUp' + L] = g(v3(s * 0.045, 0.024, -0.002), 0.016) * v3(0, 0.0045, 0) * h * (kind == 'head')
    out['browInnerUp'] = (g(v3(0.014, 0.026, 0.012), 0.014) + g(v3(-0.014, 0.026, 0.012), 0.014)) * v3(0, 0.0045, 0) * h * (kind == 'head')
    out['cheekPuff'] = sum(g(v3(s * 0.042, -0.055, -0.01), 0.02) * v3(s * 0.0065, 0, 0.003) for s in (1, -1)) * h * (kind == 'head')
    pull = np.column_stack([-q[:, 0] * 0.38, np.zeros(N), np.full(N, 0.0075)]).astype(F)
    out['mouthPucker'] = Mm * pull * h
    out['mouthFunnel'] = (Mm * np.column_stack([-q[:, 0] * 0.26, np.zeros(N), np.full(N, 0.006)]) + Mu * v3(0, 0.003, 0.002) + Ml * v3(0, -0.0035, 0.002)) * h
    out['mouthRollLower'] = Ml * v3(0, 0.002, -0.0045) * h
    out['mouthRollUpper'] = Mu * v3(0, -0.002, -0.0045) * h
    out['mouthShrugUpper'] = Mu * v3(0, 0.002, 0.001) * h
    out['mouthShrugLower'] = (Ml * v3(0, 0.0028, 0.002) + g((fc.chin - ec) / h, 0.018) * v3(0, 0.002, 0.001) * (kind == 'head')) * h
    out['mouthClose'] = (Mu * v3(0, -0.003, 0) + Ml * v3(0, 0.009, 0.002)) * h
    out['mouthLeft'] = Mm * v3(0.006, 0, 0) * h
    out['mouthRight'] = Mm * v3(-0.006, 0, 0) * h
    # jaw (hinge rotation, weighted)
    out['jawOpen'] = jaw(1.0)
    jf = (wj > 0.5)[:, None].astype(F) * (wj[:, None])
    out['jawForward'] = jf * v3(0, 0, 0.005) * h
    out['jawLeft'] = jf * v3(0.005, 0, 0) * h
    out['jawRight'] = jf * v3(-0.005, 0, 0) * h
    out['tongueOut'] = (v3(0, -0.001, 0.02) * np.ones((N, 1), F) * h) if kind == 'tongue' else Z
    # eyelids: rotate about each eyeball's horizontal axis (upper lid down, lower lid up)
    for nm in ('eyeBlinkLeft', 'eyeBlinkRight', 'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight',
               'eyeLookUpLeft', 'eyeLookUpRight', 'eyeLookDownLeft', 'eyeLookDownRight', 'eyeLookInLeft', 'eyeLookInRight', 'eyeLookOutLeft', 'eyeLookOutRight'):
        out[nm] = Z
    if kind == 'head':
        re = fc.re / h
        for s, e3, L in ((1, (fc.eL - ec) / h, 'Left'), (-1, (fc.eR - ec) / h, 'Right')):
            r = q - e3; dist = np.linalg.norm(r, axis=1); alpha = np.arctan2(r[:, 1], r[:, 2])
            base = sm(re * 2.15, re * 1.3, dist) * sm(0.019, 0.013, np.abs(r[:, 0])) * (r[:, 2] > -0.004)
            up = base * sm(-0.06, 0.22, alpha) * sm(1.45, 1.0, alpha)
            lo = base * sm(0.06, -0.2, alpha) * sm(-1.3, -0.9, alpha)
            def lid(wu, au, wl, al):
                d = Z.copy()
                for w, a in ((wu, au), (wl, al)):
                    if a:
                        d = d + (_jaw_field(q, e3, a, w) - q)
                return d * h
            out['eyeBlink' + L] = lid(up, 0.56, lo, -0.2)
            out['eyeSquint' + L] = lid(up, 0.1, lo, -0.17)
            out['eyeWide' + L] = lid(up, -0.17, lo, 0.04)
    # visemes = jaw + lip combinations
    J = lambda f: jaw(f)
    out['viseme_sil'] = Z
    out['viseme_PP'] = comb(out['mouthPressLeft'], out['mouthPressRight'], out['mouthClose'] * 0.25, J(0.02))
    out['viseme_FF'] = comb(Ml * v3(0, 0.0032, -0.0055) * h, J(0.12), (out['mouthUpperUpLeft'] + out['mouthUpperUpRight']) * 0.25)
    out['viseme_TH'] = comb(J(0.18), out['tongueOut'] * 0.35, (out['mouthUpperUpLeft'] + out['mouthUpperUpRight']) * 0.2)
    out['viseme_DD'] = comb(J(0.22), (out['mouthStretchLeft'] + out['mouthStretchRight']) * 0.25)
    out['viseme_kk'] = comb(J(0.27), (out['mouthStretchLeft'] + out['mouthStretchRight']) * 0.3)
    out['viseme_CH'] = comb(J(0.17), out['mouthPucker'] * 0.45, out['mouthFunnel'] * 0.35, (out['mouthUpperUpLeft'] + out['mouthUpperUpRight']) * 0.25)
    out['viseme_SS'] = comb(J(0.1), (out['mouthStretchLeft'] + out['mouthStretchRight']) * 0.5, (out['mouthSmileLeft'] + out['mouthSmileRight']) * 0.15)
    out['viseme_nn'] = comb(J(0.18), (out['mouthStretchLeft'] + out['mouthStretchRight']) * 0.12)
    out['viseme_RR'] = comb(J(0.18), out['mouthPucker'] * 0.35, out['mouthFunnel'] * 0.4)
    out['viseme_aa'] = comb(J(0.75), (out['mouthStretchLeft'] + out['mouthStretchRight']) * 0.12)
    out['viseme_E'] = comb(J(0.38), (out['mouthStretchLeft'] + out['mouthStretchRight']) * 0.45, (out['mouthSmileLeft'] + out['mouthSmileRight']) * 0.2)
    out['viseme_I'] = comb(J(0.25), (out['mouthStretchLeft'] + out['mouthStretchRight']) * 0.55, (out['mouthSmileLeft'] + out['mouthSmileRight']) * 0.25)
    out['viseme_O'] = comb(J(0.5), out['mouthFunnel'] * 0.85, out['mouthPucker'] * 0.2)
    out['viseme_U'] = comb(J(0.25), out['mouthPucker'] * 0.95, out['mouthFunnel'] * 0.15)
    return {k: np.asarray(v, F).reshape(N, 3) for k, v in out.items()}


def _jaw_field(q, piv, ang, w):
    """Rotate points about the x axis through piv by ang * w (per point)."""
    a = ang * np.asarray(w, F).reshape(-1)
    qq = q - piv; c, s = np.cos(a), np.sin(a)
    y = qq[:, 1] * c - qq[:, 2] * s; z = qq[:, 1] * s + qq[:, 2] * c
    return np.column_stack([qq[:, 0], y, z]) + piv


# ------------------------------------------------------------------ eye texture
def iris_png(col, size=1024, pupil=0.36, seed=1):
    """Equirectangular eyeball texture: sclera with faint veins, fibrous iris, limbal ring, pupil (front of the eye = centre)."""
    H, W = size // 2, size; rng = np.random.default_rng(seed)
    v, u = np.mgrid[0:H, 0:W].astype(F); lon = (u / W - 0.5) * 2 * np.pi; lat = (0.5 - v / H) * np.pi
    x = np.cos(lat) * np.sin(lon); y = np.sin(lat); z = np.cos(lat) * np.cos(lon)
    ang = np.arccos(np.clip(z, -1, 1)); th = np.arctan2(y, x)
    ir = 0.58                                             # iris angular radius (rad)
    sclera = np.stack([np.full_like(ang, 0.93), np.full_like(ang, 0.9), np.full_like(ang, 0.87)], -1)
    vein = np.clip(np.sin(th * 23 + np.sin(th * 7) * 2) * np.sin(ang * 9), 0, 1) ** 12 * S.smoothstep(ir * 1.2, 1.5, ang)
    sclera = sclera * (1 - 0.25 * vein[..., None] * np.array([0.1, 0.8, 0.8]))
    t = np.clip(ang / ir, 0, 1); c = np.asarray(col, F)
    fib = 0.55 + 0.45 * np.abs(np.sin(th * 61 + rng.random() * 6 + np.sin(th * 13) * 1.5)) * (0.7 + 0.3 * np.sin(t * 20))
    iris = c[None, None, :] * fib[..., None] * (0.55 + 0.6 * t[..., None] * (1 - t[..., None]) * 4) * (1 - 0.55 * S.smoothstep(0.8, 1.0, t)[..., None])
    iris = iris + np.asarray([0.9, 0.7, 0.35], F) * 0.25 * S.smoothstep(0.55, 0.3, t)[..., None] * S.smoothstep(pupil, pupil + 0.12, t)[..., None]
    img = np.where((ang < ir)[..., None], iris, sclera)
    img = img * (1 - 0.95 * S.smoothstep(pupil + 0.02, pupil - 0.02, t)[..., None] * (ang < ir)[..., None])
    img = img * (1 - 0.35 * S.smoothstep(ir * 0.94, ir, ang) * S.smoothstep(ir * 1.08, ir, ang))[..., None]
    b = io.BytesIO(); Image.fromarray((np.clip(img, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).save(b, 'PNG'); return b.getvalue()


# ------------------------------------------------------------------ build one hero
def used_targets(targets):
    """Blend shape names that move anything on this mesh (GPU memory: every target is a full per-vertex array)."""
    return [k for k in MORPHS if np.abs(targets[k]).max() > 1e-7] if targets is not None else None


def split_prims(glb, V, N, Fc, lab, joints, weights, mats, targets=None, colors=None, names=None):
    prims = []; names = names or MORPHS
    for name in sorted(set(lab)):
        fi = Fc[lab == name]; used = np.unique(fi); remap = -np.ones(len(V), np.int64); remap[used] = np.arange(len(used))
        p = {'pos': V[used], 'nrm': N[used], 'idx': remap[fi].reshape(-1), 'joints': joints[used], 'weights': weights[used], 'material': mats[name]}
        if colors is not None:
            p['color'] = colors[used]
        if targets is not None:
            p['targets'] = [targets[k][used] for k in names]
        prims.append(p)
    return prims


def build(hid):
    spec = heroes.HEROES[hid]; t0 = time.time(); log('==', hid)
    base = Skeleton(TEMPLATE); sk = base.scaled(heroes.proportions(spec)); J = sk.joints(); names = sk.names
    p = spec['body']; glb = GLB(); mats = {}
    for name, m in spec['materials'].items():
        mats[name] = glb.material(name, m['color'], m.get('metal', 0), m.get('rough', 0.6), m.get('emissive', (0, 0, 0)), double=m.get('double', False))
    meshes = []; mnames = []; parts = os.environ.get('HF_PARTS', 'body,hands,head')
    # body
    if 'body' in parts:
        sc = A.body(J, p); spec.get('gear_body', lambda *a: None)(sc, J, p)
        lo = np.min(np.stack(list(J.values())), 0) - 0.14; hi = np.max(np.stack(list(J.values())), 0) + 0.14; lo[1] = -0.01; hi[1] = J['Head'][1] + 0.06
        V, Fc, N = mesh_scene(sc, lo, hi, p.get('vox', 0.0045), p.get('bodyFaces', 60000))
        lab = face_labels(sc, V, Fc)
        jn, wt = skin_weights(V, sc.prims + [s for s in sc.solids], names)
        meshes.append(glb.mesh('HeroBody', split_prims(glb, V, N, Fc, lab, jn, wt, mats, colors=heroes.vertex_colors(spec, 'body', V, lab_vertex(V, Fc, lab)))))
        mnames.append('HeroBody'); log('body', len(V), 'verts', sorted(set(lab)))
    # hands
    for L in (('Left', 'Right') if 'hands' in parts else ()):
        hs = A.hand(J, p, L); spec.get('gear_hand', lambda *a: None)(hs, J, p, L)
        pts = np.stack([J[n] for n in names if n.startswith(L + 'Hand')]); lo = pts.min(0) - 0.06; hi = pts.max(0) + 0.06
        V, Fc, N = mesh_scene(hs, lo, hi, p.get('handVox', 0.0016), p.get('handFaces', 14000))
        lab = face_labels(hs, V, Fc); jn, wt = skin_weights(V, hs.prims + hs.solids, names, tau=0.008, tau_x=0.0025)
        meshes.append(glb.mesh('HeroHand' + L, split_prims(glb, V, N, Fc, lab, jn, wt, mats, colors=heroes.vertex_colors(spec, 'hand', V, lab_vertex(V, Fc, lab)))))
        mnames.append('HeroHand' + L); log('hand', L, len(V))
    # head
    fc = A.Face(J, spec['face']); hsc = A.head(J, spec['face'], fc); spec.get('gear_head', lambda *a: None)(hsc, J, spec['face'], fc)
    h = fc.hs; lo = fc.ec + F([-0.12, -0.0, -0.265]) * h; hi = fc.ec + F([0.12, 0.2, 0.08]) * h; lo[1] = J['Spine2'][1] + 0.03 * h
    lo, hi = spec.get('head_bounds', lambda lo, hi, fc: (lo, hi))(lo, hi, fc)
    V, Fc, N = mesh_scene(hsc, lo, hi, spec['face'].get('vox', 0.0011), spec['face'].get('faces', 70000))
    m = fc.mouth; mw = fc.mw
    # unzip the lips: decimation can bridge the thin gap between them; no triangle may cross the lip line in the lips
    q = (V - m) / h; yc = 0.0012 * np.clip(1 - (np.abs(q[:, 0]) / (mw / h)) ** 2, 0, 1); side = np.sign(q[:, 1] - yc)
    lipzone = (np.abs(q[:, 0]) < (mw / h) * 1.02) & (q[:, 2] > -0.012) & (np.abs(q[:, 1]) < 0.012)
    cross = (side[Fc].min(1) < 0) & (side[Fc].max(1) > 0) & lipzone[Fc].all(1)
    if cross.any():
        log('unzipped lips:', int(cross.sum()), 'faces')
        Fc = Fc[~cross]
        # the cut leaves a sawtooth lip edge: relax the open boundary along the lips, then back onto the surface
        e = np.sort(np.concatenate([Fc[:, [0, 1]], Fc[:, [1, 2]], Fc[:, [2, 0]]]), 1); u, cnt = np.unique(e, axis=0, return_counts=True)
        be = u[(cnt == 1) & lipzone[u].all(1)]
        if len(be):
            V = V.copy()
            for _ in range(4):
                acc = np.zeros_like(V, dtype=np.float64); n_ = np.zeros(len(V))
                np.add.at(acc, be[:, 0], V[be[:, 1]]); np.add.at(acc, be[:, 1], V[be[:, 0]]); np.add.at(n_, be[:, 0], 1); np.add.at(n_, be[:, 1], 1)
                k = n_ > 0; V[k] = (0.5 * V[k] + 0.5 * acc[k] / n_[k, None]).astype(F)
            bv = np.unique(be); V[bv] = snap(hsc, V[bv], 0.001 * h, 2)
        mm = trimesh.Trimesh(V, Fc, process=False); N = np.asarray(mm.vertex_normals, F)
    def inner(C, lab):   # mouth cavity walls + the socket behind the eyeballs read as inner mouth
        lab = lab.copy(); sk_ = lab == hsc.skin_mat
        cav = ((C - (m + F([0, -0.001, -0.027]) * h)) / (F([0.0265, 0.0195, 0.0215]) * h)); inside = np.sum(cav ** 2, 1) < 1.0
        behind = (C[:, 2] < m[2] - 0.0035 * h) & (np.abs(C[:, 0] - m[0]) < mw * 1.05) & (np.abs(C[:, 1] - m[1]) < 0.004 * h)
        lab[sk_ & (inside | behind)] = 'HeroMouth'
        for e in (fc.eL, fc.eR):
            lab[sk_ & (np.linalg.norm(C - e, axis=1) < fc.re * 1.02)] = 'HeroMouth'
        return lab
    lab = face_labels(hsc, V, Fc, inner)
    jn, wt = skin_weights(V, hsc.prims + hsc.solids, names)
    T = face_morphs(V, fc, spec['face'], 'head')
    meshes.append(glb.mesh('HeroHead', split_prims(glb, V, N, Fc, lab, jn, wt, mats, T, colors=heroes.vertex_colors(spec, 'head', V, lab_vertex(V, Fc, lab), fc)), MORPHS))
    mnames.append('HeroHead'); log('head', len(V), sorted(set(lab)))
    # teeth, tongue
    for nm, sc_, kind in (('HeroTeethUpper', A.teeth(fc, spec['face'], True), None), ('HeroTeethLower', A.teeth(fc, spec['face'], False), 'jaw'), ('HeroTongue', A.tongue(fc, spec['face']), 'tongue')):
        lo = fc.mouth + F([-0.035, -0.025, -0.05]) * h; hi = fc.mouth + F([0.04, 0.03, 0.005]) * h
        V, Fc, N = mesh_scene(sc_, lo, hi, 0.00035 * h, 16000)
        lab = face_labels(sc_, V, Fc); jn, wt = skin_weights(V, sc_.prims + sc_.solids, names)
        T = face_morphs(V, fc, spec['face'], kind) if kind else None; tn = used_targets(T)
        meshes.append(glb.mesh(nm, split_prims(glb, V, N, Fc, lab, jn, wt, mats, T, names=tn), tn)); mnames.append(nm)
    # eyeballs (own bones, look blend shapes, generated iris)
    tex = glb.texture_png(iris_png(spec['face'].get('iris', (0.25, 0.45, 0.3))))
    em = glb.material('HeroEye', (1, 1, 1), 0, 0.08, tex=tex); mats['HeroEye'] = em
    for L, e in (('Left', fc.eL), ('Right', fc.eR)):
        pos, nrm, uv, idx = A.eyeball(e, fc.re)
        bone = names.index(L + 'Eye'); jn = np.zeros((len(pos), 4), np.uint16); jn[:, 0] = bone; wt = np.zeros((len(pos), 4), F); wt[:, 0] = 1
        T = face_morphs(pos, fc, spec['face'], 'eye' + L[0]); tn = used_targets(T)
        meshes.append(glb.mesh('HeroEye' + L, [{'pos': pos, 'nrm': nrm, 'idx': idx.reshape(-1), 'joints': jn, 'weights': wt, 'material': em, 'uv': uv,
                                               'targets': [T[k] for k in tn]}], tn)); mnames.append('HeroEye' + L)
    out = os.path.join(AVATARS, 'hero_%s%s.glb' % (hid, '' if parts == 'body,hands,head' else '_part'))
    glb.write(out, sk, mnames); log('wrote', out, '%.1f MB' % (os.path.getsize(out) / 1e6), '%.0f s' % (time.time() - t0))


def lab_vertex(V, Fc, lab):
    """Per-vertex material label (the label of any face using it)."""
    out = np.empty(len(V), object); out[Fc[:, 0]] = lab; out[Fc[:, 1]] = lab; out[Fc[:, 2]] = lab
    return out


if __name__ == '__main__':
    for hid in (sys.argv[1:] or list(heroes.HEROES)):
        build(hid)
