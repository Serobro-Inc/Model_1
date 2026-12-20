"""Video -> clean 3D joint motion (runs in models/motion/venv_mp: MediaPipe Pose Landmarker heavy, Apache-2.0).

    venv_mp/Scripts/python.exe video_pose.py <video dir> <out dir> id1 id2 ...

Per clip: track 33 landmarks per frame (VIDEO mode, temporal tracking) -> fill dropped frames -> undo left/right label flips ->
y-up, facing +z -> 22 HumanML3D joints -> spike removal + zero-phase low-pass (no lag) -> level the floor -> fixed, symmetric bone
lengths (no stretching) -> root path from the planted foot / hand (no skating) and from the picture for jumps -> facing +z at
the start -> resampled to 20 fps. Writes <out>/<id>.npy + index.json (with tracking quality) and <video dir>/<id>_check.png."""
import json, os, sys, time
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision
from scipy.interpolate import CubicSpline
from scipy.ndimage import median_filter
from scipy.signal import butter, filtfilt

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'models', 'motion', 'pose_landmarker_heavy.task'))
FPS_OUT = 20
CUT_HZ = 4.5          # body low-pass: keeps a punch or a clap, removes the tracker's frame-to-frame shake
ROOT_HZ = 2.5         # whole-body travel is slower still

# HumanML3D joints and their parents (retarget.py reads this order)
NAMES = ['pelvis', 'lhip', 'rhip', 'sp1', 'lknee', 'rknee', 'sp2', 'lank', 'rank', 'sp3', 'lfoot', 'rfoot', 'neck', 'lcol', 'rcol',
         'head', 'lsho', 'rsho', 'lelb', 'relb', 'lwri', 'rwri']
J = {n: i for i, n in enumerate(NAMES)}
PARENT = dict(lhip='pelvis', rhip='pelvis', sp1='pelvis', lknee='lhip', rknee='rhip', sp2='sp1', lank='lknee', rank='rknee', sp3='sp2',
              lfoot='lank', rfoot='rank', neck='sp3', lcol='sp3', rcol='sp3', head='neck', lsho='lcol', rsho='rcol', lelb='lsho',
              relb='rsho', lwri='lelb', rwri='relb')
# MediaPipe landmark pairs (left, right) that can swap labels, as arm / leg groups
ARM_PAIRS = [(11, 12), (13, 14), (15, 16), (17, 18), (19, 20), (21, 22)]
LEG_PAIRS = [(23, 24), (25, 26), (27, 28), (29, 30), (31, 32)]
FACE_PAIRS = [(1, 4), (2, 5), (3, 6), (7, 8), (9, 10)]
CONTACT = ['lank', 'rank', 'lfoot', 'rfoot', 'lwri', 'rwri', 'lknee', 'rknee', 'pelvis', 'head']


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def track(path):
    """-> world (T,33,3) metres hip-centred, img (T,33,3) pixels x,y + visibility, ok (T,) bool, fps, (w, h)."""
    cap = cv2.VideoCapture(path); fps = cap.get(cv2.CAP_PROP_FPS) or 16
    opt = vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_path=MODEL), running_mode=vision.RunningMode.VIDEO,
                                       min_pose_detection_confidence=0.5, min_tracking_confidence=0.5)
    world, img, ok = [], [], []
    with vision.PoseLandmarker.create_from_options(opt) as lm:
        f = 0
        while True:
            r, bgr = cap.read()
            if not r:
                break
            h, w = bgr.shape[:2]
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)), int(f * 1000 / fps))
            if res.pose_world_landmarks:
                world.append([[p.x, p.y, p.z] for p in res.pose_world_landmarks[0]])
                img.append([[p.x * w, p.y * h, p.visibility] for p in res.pose_landmarks[0]]); ok.append(True)
            else:
                world.append(np.zeros((33, 3))); img.append(np.zeros((33, 3))); ok.append(False)
            f += 1
    if not world:
        raise RuntimeError('no frames could be read from ' + path)
    return np.array(world, float), np.array(img, float), np.array(ok), fps, (w, h)


def fill_gaps(A, ok):
    """Linear fill of frames the tracker dropped (edges: hold the nearest good frame)."""
    t = np.arange(len(A)); g = np.where(ok)[0]
    if len(g) == len(A):
        return A
    flat = A.reshape(len(A), -1).copy()
    for k in range(flat.shape[1]):
        flat[:, k] = np.interp(t, g, flat[g, k])
    return flat.reshape(A.shape)


def unflip(W, I):
    """MediaPipe sometimes swaps left / right labels for a few frames; swap them back where that is clearly closer to the
    previous frame (arms and legs judged separately). Returns the number of fixed frames."""
    n = 0
    for f in range(1, len(W)):
        for pairs in (ARM_PAIRS, LEG_PAIRS + FACE_PAIRS):
            a = np.array([p[0] for p in pairs]); b = np.array([p[1] for p in pairs])
            keep = np.linalg.norm(W[f, a] - W[f - 1, a], axis=1).sum() + np.linalg.norm(W[f, b] - W[f - 1, b], axis=1).sum()
            swap = np.linalg.norm(W[f, b] - W[f - 1, a], axis=1).sum() + np.linalg.norm(W[f, a] - W[f - 1, b], axis=1).sum()
            if swap < 0.6 * keep and keep > 0.08:
                for M in (W, I):
                    M[f, list(a) + list(b)] = M[f, list(b) + list(a)]
                n += 1
    return n


def to_joints(W):
    """MediaPipe world (x right on screen, y down, z away from the camera) -> y up, facing +z, +x = the character's left;
    33 landmarks -> 22 HumanML3D joints (spine / collars placed along the torso, as in the SMPL proportions)."""
    W = W * np.array([1, -1, -1])
    L = lambda i: W[:, i]
    hipL, hipR = L(23), L(24); shL, shR = L(11), L(12)
    mid_hip = (hipL + hipR) / 2; mid_sh = (shL + shR) / 2
    up = mid_sh - mid_hip
    pelvis = mid_hip + 0.06 * up                          # MediaPipe hips sit on the outer hip; the joint is a little higher and inward
    neck = mid_sh + 0.08 * up
    P = np.zeros((len(W), 22, 3))
    P[:, J['pelvis']] = pelvis
    P[:, J['lhip']] = pelvis + 0.75 * (hipL - mid_hip) - 0.06 * up
    P[:, J['rhip']] = pelvis + 0.75 * (hipR - mid_hip) - 0.06 * up
    P[:, J['sp1']] = pelvis + 0.22 * (neck - pelvis)
    P[:, J['sp2']] = pelvis + 0.45 * (neck - pelvis)
    P[:, J['sp3']] = pelvis + 0.68 * (neck - pelvis)
    P[:, J['neck']] = neck
    P[:, J['lcol']] = neck - 0.1 * up + 0.35 * (shL - mid_sh)
    P[:, J['rcol']] = neck - 0.1 * up + 0.35 * (shR - mid_sh)
    P[:, J['head']] = (L(7) + L(8)) / 2                  # between the ears
    for n, i in (('lsho', 11), ('rsho', 12), ('lelb', 13), ('relb', 14), ('lwri', 15), ('rwri', 16), ('lknee', 25), ('rknee', 26),
                 ('lank', 27), ('rank', 28), ('lfoot', 31), ('rfoot', 32)):
        P[:, J[n]] = L(i)
    return P


def lowpass(X, fps, hz):
    b, a = butter(2, min(hz / (fps / 2), 0.95))
    return filtfilt(b, a, X, axis=0, padtype='odd', padlen=min(len(X) - 1, 3 * max(len(a), len(b)) * 4))


def level(P):
    """Rotate so the body's up direction (measured in frames where the torso is upright) is exactly +y: removes the camera tilt."""
    up = P[:, J['neck']] - P[:, J['pelvis']]; up = up / np.linalg.norm(up, axis=1, keepdims=True)
    good = up[:, 1] > 0.85
    if good.sum() < 5:
        return P, 0.0
    u = up[good].mean(0); u /= np.linalg.norm(u)
    tilt = np.degrees(np.arccos(np.clip(u[1], -1, 1)))
    if tilt < 0.5 or tilt > 20:
        return P, tilt
    v = np.cross(u, [0, 1, 0]); s = np.linalg.norm(v); c = u[1]; vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    R = np.eye(3) + vx + vx @ vx * ((1 - c) / s ** 2)
    return P @ R.T, tilt


def rigid_bones(P):
    """Fixed bone lengths (the clip's median, left = right), rebuilt from the pelvis out along the measured directions."""
    lens = {n: np.median(np.linalg.norm(P[:, J[n]] - P[:, J[p]], axis=1)) for n, p in PARENT.items()}
    for n in list(lens):
        if n[0] in 'lr' and n[1:] in ('hip', 'knee', 'ank', 'foot', 'col', 'sho', 'elb', 'wri'):
            o = ('r' if n[0] == 'l' else 'l') + n[1:]; lens[n] = lens[o] = (lens[n] + lens[o]) / 2
    stretch = max(np.percentile(np.abs(np.linalg.norm(P[:, J[n]] - P[:, J[p]], axis=1) / lens[n] - 1), 95) for n, p in PARENT.items())
    Q = P.copy()
    for n in NAMES[1:]:   # NAMES is parent-first
        p = PARENT[n]; d = P[:, J[n]] - P[:, J[p]]; d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
        Q[:, J[n]] = Q[:, J[p]] + d * lens[n]
    return Q, float(stretch)


def root_path(P, I, fps, size):
    """Hip-centred joints -> joints in the room. Height: the lowest point stands on the floor, plus the jump height seen in the
    picture. Travel: while a foot (or hand, knee...) is planted it must not slide, so the body moves by the opposite of that joint's
    motion; in the air it keeps its take-off speed."""
    T = len(P)
    # pixels per metre each frame: on-screen size of the torso + legs against their 3D length seen side-on to the camera
    segs = [(11, 23), (12, 24), (23, 25), (24, 26), (25, 27), (26, 28), (11, 12), (23, 24)]
    px = sum(np.linalg.norm(I[:, a, :2] - I[:, b, :2], axis=1) for a, b in segs)
    W = P   # already y-up / +z forward; the camera plane is x-y at the start of the clip
    m = sum(np.linalg.norm((W[:, J[x]] - W[:, J[y]])[:, :2], axis=1) for x, y in
            (('lsho', 'lhip'), ('rsho', 'rhip'), ('lhip', 'lknee'), ('rhip', 'rknee'), ('lknee', 'lank'), ('rknee', 'rank'), ('lsho', 'rsho'), ('lhip', 'rhip')))
    scale = lowpass(np.clip(px / np.maximum(m, 0.2), 50, 5000), fps, 0.5)
    lowest_px = I[:, 23:33, 1].max(1)                    # image y grows downwards: the lowest leg point
    floor_px = np.percentile(lowest_px, 85)
    air = np.clip((floor_px - lowest_px) / scale, 0, None)
    air = lowpass(np.where(air > 0.05, air - 0.05, 0.0), fps, 3.0).clip(0)
    lowest = P[:, :, 1].min(1)
    ry = lowpass(-lowest, fps, ROOT_HZ) + air
    # horizontal travel from planted joints
    C = np.array([J[n] for n in CONTACT])
    hy = P[:, C, 1] + ry[:, None]
    rxz = np.zeros((T, 2)); v = np.zeros(2)
    for f in range(1, T):
        planted = [k for k in range(len(C)) if hy[f, k] < 0.07 and hy[f - 1, k] < 0.07 and air[f] < 0.02]
        if planted:
            d = np.mean([P[f, C[k], [0, 2]] - P[f - 1, C[k], [0, 2]] for k in planted], axis=0)
            v = -d
        rxz[f] = rxz[f - 1] + v
    rxz = lowpass(rxz, fps, ROOT_HZ)
    out = P.copy(); out[:, :, 1] += ry[:, None]; out[:, :, 0] += rxz[:, :1]; out[:, :, 2] += rxz[:, 1:]
    return out, float(air.max())


def face_forward(P):
    """Start facing +z at x = z = 0."""
    k = min(5, len(P))
    left = (P[:k, J['lhip']] - P[:k, J['rhip']]).mean(0) + (P[:k, J['lsho']] - P[:k, J['rsho']]).mean(0)
    fwd = np.cross(left, [0, 1, 0]); ang = np.arctan2(fwd[0], fwd[2])
    c, s = np.cos(-ang), np.sin(-ang); R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    P = P @ R.T; o = P[0, J['pelvis']].copy(); o[1] = 0
    return P - o


def resample(P, fps):
    t = np.arange(len(P)) / fps; n = int(t[-1] * FPS_OUT) + 1
    return CubicSpline(t, P, axis=0)(np.arange(n) / FPS_OUT)


def trim_still(P):
    """The video model often stands still before it starts the move (and sometimes after): cut those parts, so the clip begins in
    motion. Only for clips with real movement (held poses like a plank or meditation are kept whole); at least 1.5 s remain.
    Returns the trimmed clip and the seconds removed."""
    v = np.linalg.norm(np.diff(P, axis=0), axis=2).mean(1) * FPS_OUT          # mean joint speed per frame, m/s
    v = np.convolve(v, np.ones(5) / 5, mode='same')
    hi = np.percentile(v, 90)
    if hi < 0.3 or len(P) < 2 * FPS_OUT:
        return P, 0.0
    moving = np.where(v > 0.2 * hi)[0]
    a, b = max(0, moving[0] - 3), min(len(P), moving[-1] + 5)
    if b - a < 1.5 * FPS_OUT:
        return P, 0.0
    Q = P[a:b].copy(); o = Q[0, J['pelvis']].copy(); o[1] = 0
    return Q - o, round((len(P) - (b - a)) / FPS_OUT, 2)


def jitter(P, fps):
    """RMS joint acceleration change (jerk, m/s^3): the smoothness number used to compare clips."""
    return float(np.sqrt((np.diff(P, 3, axis=0) * fps ** 3) ** 2).mean())


def check_sheet(path, I, Pfinal, out_png, n=8):
    """Every few frames: the video with the tracked points, and the final skeleton seen from the front and the side."""
    cap = cv2.VideoCapture(path); frames = []
    while True:
        r, im = cap.read()
        if not r:
            break
        frames.append(im)
    T = len(frames); picks = np.linspace(0, T - 1, n).astype(int); tiles = []
    bones = [(J[c], J[p]) for c, p in PARENT.items()]
    ext = np.abs(Pfinal[:, :, [0, 2]]).max() + 0.3
    for f in picks:
        im = frames[f].copy()
        for x, y, vis in I[f]:
            cv2.circle(im, (int(x), int(y)), 4, (0, 220, 0) if vis > 0.5 else (0, 0, 255), -1)
        im = cv2.resize(im, (240, 416))
        g = Pfinal[int(round(f / len(frames) * (len(Pfinal) - 1)))]
        views = []
        for ax in (0, 2):   # front (x, y), side (z, y)
            c = np.full((416, 240, 3), 30, np.uint8); s = 416 / 2.3
            pt = lambda q: (int(120 + q[ax] * s * (1 if ax == 0 else 1)), int(400 - q[1] * s))
            cv2.line(c, (0, 400), (240, 400), (90, 90, 90), 1)
            for a, b in bones:
                cv2.line(c, pt(g[a]), pt(g[b]), (80, 200, 255) if NAMES[a][0] == 'l' else (255, 160, 80) if NAMES[a][0] == 'r' else (230, 230, 230), 2)
            views.append(c)
        tiles.append(np.vstack([im, np.hstack(views)[:, ::2]]))
    cv2.imwrite(out_png, np.hstack(tiles))


def process(vid_dir, out_dir, mid, index):
    path = os.path.join(vid_dir, mid + '.mp4')
    W, I, ok, fps, size = track(path)
    miss = 1 - ok.mean()
    if ok.sum() < 10 or miss > 0.25:
        log('SKIP', mid, 'person not tracked in %.0f%% of frames' % (miss * 100)); return
    W = fill_gaps(W, ok); I = fill_gaps(I, ok)
    flips = unflip(W, I)
    vis = float(np.median(I[ok][:, [11, 12, 23, 24, 25, 26, 27, 28], 2]))
    raw = to_joints(W)
    P = median_filter(raw, size=(3, 1, 1), mode='nearest')          # single-frame spikes
    P = lowpass(P, fps, CUT_HZ)
    I2 = I.copy(); I2[:, :, :2] = lowpass(median_filter(I[:, :, :2], size=(3, 1, 1), mode='nearest'), fps, CUT_HZ)
    P, tilt = level(P)
    P, stretch = rigid_bones(P)
    P, jump = root_path(P, I2, fps, size)
    P = face_forward(P)
    full = resample(P, fps)
    P, trimmed = trim_still(full); P = P.astype(np.float32)
    np.save(os.path.join(out_dir, mid + '.npy'), P)
    q = {'tracked': round(1 - miss, 3), 'visibility': round(vis, 2), 'flips_fixed': flips, 'tilt_deg': round(float(tilt), 1),
         'bone_stretch_raw': round(stretch, 3), 'jerk_raw': round(jitter(to_joints(W), fps), 1), 'jerk': round(jitter(P, FPS_OUT), 1),
         'jump_m': round(jump, 2), 'trimmed_s': trimmed}
    index[mid] = {'text': MOTION_TEXT.get(mid, mid), 'frames': int(len(P)), 'fps': FPS_OUT, 'source': 'video',
                  'model': 'Wan 2.1 T2V 1.3B (Apache-2.0) + MediaPipe Pose heavy (Apache-2.0)', 'quality': q}
    check_sheet(path, I, full, os.path.join(vid_dir, mid + '_check.png'))
    log(mid, len(P), 'frames', json.dumps(q))


MOTION_TEXT = {}

if __name__ == '__main__':
    vid_dir, out_dir, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
    sys.path.insert(0, HERE)
    try:
        import ast   # the motion texts, without importing gen_ai_motions (it needs the project Python's packages)
        src = open(os.path.join(HERE, 'gen_ai_motions.py'), encoding='utf-8').read()
        node = next(n for n in ast.parse(src).body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'MOTIONS')
        MOTION_TEXT = ast.literal_eval(node.value)
    except Exception:
        pass
    os.makedirs(out_dir, exist_ok=True); ip = os.path.join(out_dir, 'index.json')
    index = json.load(open(ip)) if os.path.exists(ip) else {}
    for mid in ids:
        try:
            process(vid_dir, out_dir, mid, index)
        except Exception as e:
            import traceback; traceback.print_exc(); log('FAILED', mid, repr(e)[:200])
        json.dump(index, open(ip, 'w'), indent=1)
