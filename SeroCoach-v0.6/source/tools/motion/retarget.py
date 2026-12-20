"""Retarget 3D joint-position motions onto the mentors' skeleton (Mixamo bone names, the template's rest orientations, so the
same clip plays on every lifelike body).

    python retarget.py              # models/motion/out/*.npy (AI) -> deps/avatars/motions/<id>.json + index.json
    python retarget.py <src dir> [id ...]   # another source, e.g. models/motion/out_video (video_motions.py), all or some clips

Input: frames x 22 joints (HumanML3D order), metres, y-up, facing +z, +x = the character's left.
Per frame: Hips = full orientation from the pelvis frame; every other driven bone = its rest pose carried by the parent, then the
shortest rotation that aims it along the source segment (no added twist); Spine2 twist follows the shoulder line. Fingers / hands
/ toes are not written (the app keeps its own relaxed pose for them). Hips position: pelvis, scaled to the body's hip height
at play time (stored relative to the first frame)."""
import json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'heroforge'))
from rig import Skeleton  # noqa: E402

SRC = os.path.join(PKG, 'models', 'motion', 'out')
OUT = os.path.join(PKG, 'deps', 'avatars', 'motions')
TEMPLATE = os.path.join(PKG, 'deps', 'avatars', 'mpfb.glb')
ONLY = set()
# HumanML3D joints
J = dict(pelvis=0, lhip=1, rhip=2, sp1=3, lknee=4, rknee=5, sp2=6, lank=7, rank=8, sp3=9, lfoot=10, rfoot=11, neck=12, lcol=13, rcol=14,
         head=15, lsho=16, rsho=17, lelb=18, relb=19, lwri=20, rwri=21)
# bone -> (source segment start, end); bones are processed parent-first
AIM = [('Spine', 'pelvis', 'sp2'), ('Spine1', 'sp2', 'sp3'), ('Spine2', 'sp3', 'neck'), ('Neck', 'neck', 'head'),
       ('LeftShoulder', 'lcol', 'lsho'), ('LeftArm', 'lsho', 'lelb'), ('LeftForeArm', 'lelb', 'lwri'),
       ('RightShoulder', 'rcol', 'rsho'), ('RightArm', 'rsho', 'relb'), ('RightForeArm', 'relb', 'rwri'),
       ('LeftUpLeg', 'lhip', 'lknee'), ('LeftLeg', 'lknee', 'lank'), ('LeftFoot', 'lank', 'lfoot'),
       ('RightUpLeg', 'rhip', 'rknee'), ('RightLeg', 'rknee', 'rank'), ('RightFoot', 'rank', 'rfoot')]
CHILD = {'Spine': 'Spine1', 'Spine1': 'Spine2', 'Spine2': 'Neck', 'Neck': 'Head', 'LeftShoulder': 'LeftArm', 'LeftArm': 'LeftForeArm',
         'LeftForeArm': 'LeftHand', 'RightShoulder': 'RightArm', 'RightArm': 'RightForeArm', 'RightForeArm': 'RightHand',
         'LeftUpLeg': 'LeftLeg', 'LeftLeg': 'LeftFoot', 'LeftFoot': 'LeftToeBase', 'RightUpLeg': 'RightLeg', 'RightLeg': 'RightFoot', 'RightFoot': 'RightToeBase'}


def q_to_m(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def m_to_q(m):
    t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1) * 2; return np.array([(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s])
    i = np.argmax(np.diag(m))
    if i == 0:
        s = np.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2; return np.array([0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s])
    if i == 1:
        s = np.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2; return np.array([(m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s])
    s = np.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2; return np.array([(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s])


def arc(a, b):
    """Rotation matrix taking unit vector a onto unit vector b (shortest arc)."""
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b); v = np.cross(a, b); c = float(a @ b)
    if c < -0.999999:
        p = np.cross(a, [1, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1, 0]); p /= np.linalg.norm(p); return 2 * np.outer(p, p) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def axis_rot(axis, ang):
    axis = axis / np.linalg.norm(axis); x, y, z = axis; c, s = np.cos(ang), np.sin(ang); C = 1 - c
    return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s], [y * x * C + z * s, c + y * y * C, y * z * C - x * s], [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])


class Target:
    def __init__(self):
        sk = Skeleton(TEMPLATE); self.sk = sk
        self.Rl = {n: q_to_m(sk.R[n]) for n in sk.names}                     # rest local rotations
        self.axis = {b: sk.T[c] / np.linalg.norm(sk.T[c]) for b, c in CHILD.items()}   # bone -> local axis towards its child joint
        self.parent = sk.parent
        G = sk.globals(); self.Grest = {n: G[n][:3, :3] / np.linalg.norm(G[n][:3, 0]) for n in sk.names}

    def frame(self, P):
        """P: 22 x 3 joint positions -> {bone: local quaternion}."""
        left = P[J['lhip']] - P[J['rhip']]; up = P[J['sp1']] - P[J['pelvis']]
        left /= np.linalg.norm(left); up -= left * (up @ left); up /= np.linalg.norm(up); fwd = np.cross(left, up)
        Gl = {'Hips': np.stack([left, up, fwd], 1) @ self.Grest['Hips']}
        out = {}
        for b, s, e in AIM:
            p = self.parent[b]; G0 = Gl[p] @ self.Rl[b]
            d = P[J[e]] - P[J[s]]
            if np.linalg.norm(d) < 1e-6:
                Gl[b] = G0
            else:
                Gl[b] = arc(G0 @ self.axis[b], d) @ G0
            if b == 'Spine2':   # twist the chest so the shoulder line matches the source's
                ax = Gl[b] @ self.axis[b]; ax /= np.linalg.norm(ax)
                want = P[J['lsho']] - P[J['rsho']]; want -= ax * (want @ ax)
                have = Gl[b] @ (self.Grest['Spine2'].T @ np.array([1.0, 0, 0])); have -= ax * (have @ ax)
                if np.linalg.norm(want) > 1e-6 and np.linalg.norm(have) > 1e-6:
                    ang = np.arctan2(np.cross(have, want) @ ax, have @ want); Gl[b] = axis_rot(ax, ang) @ Gl[b]
            out[b] = Gl[p].T @ Gl[b]
        out['Hips'] = Gl['Hips']   # the Hips' parent is the armature: local = global
        return {k: m_to_q(v) for k, v in out.items()}


def retarget(P, tgt):
    bones = ['Hips'] + [b for b, _, _ in AIM]
    Q = np.zeros((len(P), len(bones), 4), np.float32)
    for f in range(len(P)):
        q = tgt.frame(P[f].astype(np.float64))
        for i, b in enumerate(bones):
            Q[f, i] = q[b]
    for i in range(len(bones)):   # keep consecutive quaternions in the same hemisphere (clean interpolation)
        for f in range(1, len(P)):
            if Q[f, i] @ Q[f - 1, i] < 0:
                Q[f, i] = -Q[f, i]
    hips = P[:, J['pelvis']] - P[:1, J['pelvis']] * np.array([1, 0, 1])   # x/z relative to the start, y absolute
    return bones, Q, hips


def stand_height(P):
    """The source body's standing pelvis height (the app scales hips motion by body hip height / this), from its leg bones, so
    clips that start on the floor (get up, lie down) scale like the rest: thigh + shin + ankle height + pelvis above the hip joints."""
    leg = np.median(np.linalg.norm(P[:, J['lhip']] - P[:, J['lknee']], axis=1) + np.linalg.norm(P[:, J['lknee']] - P[:, J['lank']], axis=1))
    ankle = np.percentile(np.minimum(P[:, J['lank'], 1], P[:, J['rank'], 1]), 5)
    up = np.median(np.linalg.norm(P[:, J['pelvis']] - (P[:, J['lhip']] + P[:, J['rhip']]) / 2, axis=1))
    est = leg + max(ankle, 0.04) + up
    # frames standing upright on both feet, when the clip has them, measure it directly
    y = P[:, J['pelvis'], 1]
    ok = (np.maximum(P[:, J['lank'], 1], P[:, J['rank'], 1]) < ankle + 0.05) & (y > 0.9 * est)
    return float(np.median(y[ok])) if ok.sum() >= 10 else est


def main():
    os.makedirs(OUT, exist_ok=True); tgt = Target()
    src_index = json.load(open(os.path.join(SRC, 'index.json')))
    ip = os.path.join(OUT, 'index.json'); index = json.load(open(ip)) if os.path.exists(ip) else {}
    for mid, meta in src_index.items():
        if mid.startswith('test_') or (ONLY and mid not in ONLY):
            continue
        P = np.load(os.path.join(SRC, mid + '.npy'))
        bones, Q, hips = retarget(P, tgt)
        clip = {'id': mid, 'fps': meta['fps'], 'bones': bones, 'frames': len(P), 'hipsY0': round(float(stand_height(P)), 4),
                'rot': [[round(float(v), 4) for v in Q[:, i].reshape(-1)] for i in range(len(bones))],
                'hips': [round(float(v), 4) for v in hips.reshape(-1)]}
        json.dump(clip, open(os.path.join(OUT, mid + '.json'), 'w'), separators=(',', ':'))
        index[mid] = {'text': meta['text'], 'frames': len(P), 'fps': meta['fps'], 'dur': round(len(P) / meta['fps'], 2), 'source': meta['source'],
                      'travel': round(float(np.linalg.norm(hips[-1, [0, 2]])), 2)}
        if meta.get('credit'):   # licence attribution (CC BY / BY-NC sources)
            index[mid]['credit'] = meta['credit']
    json.dump(index, open(ip, 'w'), indent=1)
    print('retargeted', len(index), 'clips ->', OUT)


if __name__ == '__main__':
    if len(sys.argv) > 1:   # another source folder (video_motions.py: models/motion/out_video), optionally just some clips
        SRC = os.path.abspath(sys.argv[1])
    ONLY = set(sys.argv[2:])
    main()
