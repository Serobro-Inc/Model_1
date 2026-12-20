"""Studio motion capture (BVH) from open datasets -> the same 22-joint format as the other sources -> retarget.py ->
deps/avatars/motions. Non-commercial use: several sources are CC BY-NC (credit kept in each clip's index entry).

    python mocap_motions.py              # convert every clip in picks.json -> models/motion/out_mocap (+ index.json)
    python mocap_motions.py --publish    # ... and put them into the app (the replaced clips are backed up first, once)
    python mocap_motions.py --publish walk bow   # just these

Sources (models/motion/<dir>, see SOURCES): Bandai Namco Research Motion Dataset 1+2, CMU Graphics Lab (cgspeed BVH), Ubisoft
LaFAN1, 100STYLE, Ubisoft ZeroEGGS. Joints are found by name, so any humanoid BVH works; the spine is resampled along the
real hips->neck chain, units are normalised from the leg length.
Output: frames x 22 joints (HumanML3D order), metres, y-up, facing +z, +x = the character's left, the source frame rate."""
import json, os, re, shutil, subprocess, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MOT = os.path.join(PKG, 'models', 'motion')
OUT = os.path.join(MOT, 'out_mocap')
APP = os.path.join(PKG, 'deps', 'avatars', 'motions')
BACKUP = os.path.join(MOT, 'app_backup')
PICKS = os.path.join(HERE, 'mocap_picks.json')
SOURCES = {   # name -> (folder under models/motion, credit)
    'bandai': ('bandai/repo/dataset', 'Bandai Namco Research Motion Dataset (CC BY-NC 4.0)'),
    'cmu': ('cmu/repo', 'CMU Graphics Lab Motion Capture Database (mocap.cs.cmu.edu)'),
    'lafan1': ('lafan1', 'Ubisoft La Forge Animation Dataset LaFAN1 (CC BY-NC-ND 4.0)'),
    '100style': ('100style', '100STYLE dataset, Mason et al. (CC BY 4.0)'),
    'zeggs': ('zeggs', 'Ubisoft La Forge ZeroEGGS dataset (CC BY-NC-ND 4.0)'),
}
# HumanML3D joint -> BVH joint names tried in order (case-insensitive)
NAMES = {
    'pelvis': ['Hips', 'Pelvis', 'Root'],
    'lhip': ['LeftUpLeg', 'UpperLeg_L', 'LeftHip', 'LHip', 'LeftThigh'], 'rhip': ['RightUpLeg', 'UpperLeg_R', 'RightHip', 'RHip', 'RightThigh'],
    'lknee': ['LeftLeg', 'LowerLeg_L', 'LeftKnee', 'LeftShin'], 'rknee': ['RightLeg', 'LowerLeg_R', 'RightKnee', 'RightShin'],
    'lank': ['LeftFoot', 'Foot_L', 'LeftAnkle'], 'rank': ['RightFoot', 'Foot_R', 'RightAnkle'],
    'lfoot': ['LeftToeBase', 'LeftToe', 'Toes_L', 'LeftToes', 'LeftToe_End'], 'rfoot': ['RightToeBase', 'RightToe', 'Toes_R', 'RightToes', 'RightToe_End'],
    'neck': ['Neck', 'Neck1'], 'head': ['Head'],
    'lcol': ['LeftShoulder', 'Shoulder_L', 'LeftCollar', 'LeftClavicle'], 'rcol': ['RightShoulder', 'Shoulder_R', 'RightCollar', 'RightClavicle'],
    'lsho': ['LeftArm', 'UpperArm_L', 'LeftUpArm', 'LeftUpperArm'], 'rsho': ['RightArm', 'UpperArm_R', 'RightUpArm', 'RightUpperArm'],
    'lelb': ['LeftForeArm', 'LowerArm_L', 'LeftLowArm', 'LeftElbow', 'LeftLowerArm'], 'relb': ['RightForeArm', 'LowerArm_R', 'RightLowArm', 'RightElbow', 'RightLowerArm'],
    'lwri': ['LeftHand', 'Hand_L', 'LeftWrist'], 'rwri': ['RightHand', 'Hand_R', 'RightWrist'],
}
ORDER = ['pelvis', 'lhip', 'rhip', 'sp1', 'lknee', 'rknee', 'sp2', 'lank', 'rank', 'sp3', 'lfoot', 'rfoot', 'neck', 'lcol', 'rcol',
         'head', 'lsho', 'rsho', 'lelb', 'relb', 'lwri', 'rwri']
SPINE_AT = {'sp1': 0.2, 'sp2': 0.5, 'sp3': 0.8}   # fraction of the hips->neck chain length
LEG = 0.86   # hip-to-ankle length the clips are scaled to (metres)
MAX_S = 15   # longer takes are cut here unless the pick gives a segment


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def read_bvh(path):
    """-> joint names (None for end sites), parents, offsets, channel lists, frame time, motion array."""
    names, parents, offs, chans, stack = [], [], [], [], []
    lines = open(path, errors='replace').read().split('\n'); i = 0
    while not lines[i].strip().startswith('MOTION'):
        t = lines[i].split()
        if t and t[0] in ('ROOT', 'JOINT'):
            names.append(t[1]); parents.append(stack[-1] if stack else -1); offs.append(np.zeros(3))
        elif t and t[0] == 'End':
            names.append(None); parents.append(stack[-1]); offs.append(np.zeros(3))
        elif t and t[0] == '{':
            stack.append(len(names) - 1)
        elif t and t[0] == '}':
            stack.pop()
        elif t and t[0] == 'OFFSET':
            offs[-1] = np.array([float(v) for v in t[1:4]])
        elif t and t[0] == 'CHANNELS':
            chans.append((len(names) - 1, t[2:]))
        i += 1
    n = int(lines[i + 1].split()[1]); dt = float(lines[i + 2].split()[2])
    M = np.array([[float(v) for v in l.split()] for l in lines[i + 3:i + 3 + n] if l.strip()])
    return names, parents, offs, chans, dt, M


def rot(axis, deg):
    a = np.radians(deg); c, s = np.cos(a), np.sin(a); R = np.zeros(a.shape + (3, 3)); R[..., :, :] = np.eye(3)
    i, j = {'X': (1, 2), 'Y': (2, 0), 'Z': (0, 1)}[axis]
    R[..., i, i] = c; R[..., j, j] = c; R[..., i, j] = -s; R[..., j, i] = s
    return R


def fk(path):
    """World positions of every joint (frames x joints x 3, file units) by forward kinematics."""
    names, parents, offs, chans, dt, M = read_bvh(path)
    F = len(M); ch = dict(chans); G = [None] * len(names); P = [None] * len(names); col = {}
    c = 0
    for j, cl in chans:
        col[j] = c; c += len(cl)
    for j in range(len(names)):
        T = np.tile(offs[j], (F, 1)); R = np.broadcast_to(np.eye(3), (F, 3, 3)).copy()
        for k, cn in enumerate(ch.get(j, [])):
            v = M[:, col[j] + k]
            if cn.endswith('position'):
                T[:, 'XYZ'.index(cn[0])] = v
            else:
                R = R @ rot(cn[0], v)
        p = parents[j]
        if p < 0:
            G[j], P[j] = R, T
        else:
            G[j] = G[p] @ R; P[j] = P[p] + np.einsum('fij,fj->fi', G[p], T)
    return names, parents, np.stack(P, 1), 1.0 / dt


def find(names, cands):
    low = {n.lower(): j for j, n in enumerate(names) if n}
    for c in cands:
        if c.lower() in low:
            return low[c.lower()]
    return None


def to22(names, parents, P):
    J = {k: find(names, v) for k, v in NAMES.items()}
    for s in ('Left', 'Right'):   # Collar/Shoulder/Elbow naming (100STYLE): "Shoulder" is the upper arm there
        if find(names, [s + 'Collar']) is not None and find(names, [s + 'Elbow']) is not None:
            c = s[0].lower()
            J[c + 'col'], J[c + 'sho'] = find(names, [s + 'Collar']), find(names, [s + 'Shoulder'])
    miss = [k for k, v in J.items() if v is None and k not in ('lcol', 'rcol', 'lfoot', 'rfoot')]
    if miss:
        raise ValueError('joints not found: %s' % miss)
    out = np.zeros((len(P), 22, 3))
    for k, j in J.items():
        if j is not None:
            out[:, ORDER.index(k)] = P[:, j]
    if J['lcol'] is None:
        out[:, 13] = out[:, 12] + (out[:, 16] - out[:, 12]) * 0.35; out[:, 14] = out[:, 12] + (out[:, 17] - out[:, 12]) * 0.35
    for s, k in (('lfoot', 'lank'), ('rfoot', 'rank')):   # no toe joint: a point ahead of the ankle along the foot's facing
        if J[s] is None:
            out[:, ORDER.index(s)] = out[:, ORDER.index(k)] + [0, -0.05, 0.12]
    # spine: resample the real hips -> neck chain
    chain, j = [], J['neck']
    while j is not None and j != J['pelvis'] and j >= 0:
        chain.append(j); j = parents[j]
    pts = np.concatenate([P[:, [J['pelvis']]], P[:, chain[::-1]]], 1)                   # F x n x 3, pelvis first, neck last
    seg = np.linalg.norm(np.diff(pts, axis=1), axis=2); cum = np.concatenate([np.zeros((len(P), 1)), np.cumsum(seg, 1)], 1)
    for k, f in SPINE_AT.items():
        tgt = cum[:, -1] * f; out_k = np.zeros((len(P), 3))
        for fr in range(len(P)):
            i = min(np.searchsorted(cum[fr], tgt[fr]) - 1, pts.shape[1] - 2); i = max(i, 0)
            w = (tgt[fr] - cum[fr, i]) / max(seg[fr, i], 1e-9); out_k[fr] = pts[fr, i] + (pts[fr, i + 1] - pts[fr, i]) * w
        out[:, ORDER.index(k)] = out_k
    return out


def skip_tpose(P, fps):
    """Leading calibration T-pose frames (CMU / LaFAN1 takes start with one): both arms straight out at shoulder height."""
    arm = np.linalg.norm(P[:, 16] - P[:, 20], axis=1) + np.linalg.norm(P[:, 17] - P[:, 21], axis=1)
    reach = np.linalg.norm(P[:, 16] - P[:, 20], axis=1)
    t = (np.abs(P[:, 20, 1] - P[:, 16, 1]) < 0.15 * reach) & (np.abs(P[:, 21, 1] - P[:, 17, 1]) < 0.15 * reach) & \
        (np.linalg.norm(P[:, 20] - P[:, 21], axis=1) > 0.9 * (arm + np.linalg.norm(P[:, 16] - P[:, 17], axis=1)))
    n = 0
    while n < min(len(P) - 1, int(fps)) and t[n]:
        n += 1
    return P[n:]


def tile(P, cycles):
    """A single-cycle loop repeated: each copy continues from where the last one ended."""
    if cycles <= 1:
        return P
    d = (P[-1, 0] - P[0, 0]) * [1, 0, 1]
    return np.concatenate([P[:-1] + d * k for k in range(cycles)] + [P[-1:] + d * (cycles - 1)])


def normalise(P):
    """Metres from the leg length, y-up as given, feet on the floor, start at the origin, facing +z (+x = the character's left)."""
    leg = np.median(np.linalg.norm(P[:, 1] - P[:, 4], axis=1) + np.linalg.norm(P[:, 4] - P[:, 7], axis=1))
    P = P * (LEG / leg)
    P = P - [0, np.percentile(P[:, [7, 8, 10, 11], 1].min(1), 2), 0]
    left = P[0, 1] - P[0, 2]; left[1] = 0; left /= np.linalg.norm(left)
    a = np.arctan2(left[2], left[0]); c, s = np.cos(a), np.sin(a)
    P = P @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]).T
    return P - P[0, 0] * [1, 0, 1]


def resolve(src, f):
    root = os.path.join(MOT, SOURCES[src][0])
    p = os.path.join(root, f)
    if os.path.exists(p):
        return p
    hits = [os.path.join(d, n) for d, _, fs in os.walk(root) for n in fs if n.lower() == os.path.basename(f).lower()]
    if not hits:
        raise FileNotFoundError(f)
    return hits[0]


def convert(only=()):
    picks = json.load(open(PICKS)); os.makedirs(OUT, exist_ok=True)
    ip = os.path.join(OUT, 'index.json'); index = json.load(open(ip)) if os.path.exists(ip) else {}
    for mid, pk in picks.items():
        if only and mid not in only:
            continue
        try:
            names, parents, P, fps = fk(resolve(pk['src'], pk['file']))
            P = skip_tpose(to22(names, parents, P), fps)
            a = int(pk.get('start', 0) * fps); P = P[a:a + int(pk.get('len', MAX_S) * fps)]
            P = normalise(tile(P, pk.get('cycles', 1)))
            if fps > 45:   # 60/120 fps captures: every 2nd/4th frame is plenty for the app
                k = int(round(fps / 30)); P = P[::k]; fps = fps / k
            np.save(os.path.join(OUT, mid + '.npy'), P.astype(np.float32))
            index[mid] = {'text': pk.get('note', mid), 'fps': fps, 'source': 'mocap', 'credit': SOURCES[pk['src']][1], 'file': pk['src'] + ':' + pk['file']}
            log(mid, '%d frames %.1fs' % (len(P), len(P) / fps), pk['src'], pk['file'])
        except Exception as e:
            log('FAILED', mid, repr(e)[:200])
    json.dump(index, open(ip, 'w'), indent=1)
    return index


def publish(ids):
    """Back up the clips being replaced (once), then retarget into the app."""
    os.makedirs(BACKUP, exist_ok=True)
    for f in [m + '.json' for m in ids] + ['index.json']:
        if os.path.exists(os.path.join(APP, f)) and not os.path.exists(os.path.join(BACKUP, f)):
            shutil.copy2(os.path.join(APP, f), BACKUP)
    subprocess.run([sys.executable, os.path.join(HERE, 'retarget.py'), OUT] + list(ids))


if __name__ == '__main__':
    only = [a for a in sys.argv[1:] if not a.startswith('--')]
    idx = convert(only)
    if '--publish' in sys.argv:
        publish(only or list(idx))
