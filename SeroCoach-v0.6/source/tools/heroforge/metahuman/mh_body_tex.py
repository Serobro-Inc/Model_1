# Body skin detail for a mentor, in texture space (system Python: numpy, scipy, OpenCV, Pillow):
#   1. removes the MetaHuman underwear baked into the body maps (grey crop top + briefs in the base colour, its hems in the normal
#      map, fabric roughness in SRMF): inpainted with the surrounding skin, fabric bumps smoothed out of the normals;
#   2. "shredded" definition: boosts the normal map's mid-frequency muscle detail;
#   3. veins: vein trees laid on the 3D skin around the forearm / upper arm / calf / inner thigh bones (cylindrical coordinates
#      about each bone, wandering paths with branches), turned into a height field through the body position map
#      (mh_body_posmap.py) and blended into the normals (DirectX convention: +G = image down) and, lightly, the base colour.
# Output: <export>/bodytex/body_bc.png (4096), body_n.png + body_srmf.png (8192), preview crops.
#   python mh_body_tex.py [id]
import sys, os, json
import numpy as np, cv2
from PIL import Image
from scipy.spatial import cKDTree
Image.MAX_IMAGE_PIXELS = None

MID = (sys.argv[1:] or ['nova'])[0]
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
SRC = ROOT + 'assembled/Body/Baked/'; OUT = ROOT + 'bodytex/'
rng = np.random.default_rng(7)
log = lambda *a: print('[bodytex]', *a, flush=True)

d = np.load(OUT + 'body_posmap.npz'); pos = d['pos'].astype(np.float32); cov = d['cov']; verts = d['verts']; dom = d['dom']
J = {k: np.array(v) for k, v in json.load(open(OUT + 'joints.json')).items()}
R4 = pos.shape[0]

# ---------------------------------------------------------------- 1. underwear removal
bc = np.asarray(Image.open(SRC + 'T_Body_BC.tga').convert('RGB')).copy()
# skin is warm (R well above B); the baked underwear is neutral grey to bluish. Not limited to the UV coverage: the islands' edge
# padding carries the grey hems too, and left there it bleeds back into the inpaint.
rb = bc[..., 0].astype(np.int16) - bc[..., 2].astype(np.int16)
uw = (rb < 45).astype(np.uint8)
uw = cv2.morphologyEx(uw, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
n, lab, stats, _ = cv2.connectedComponentsWithStats(uw)
uw = np.isin(lab, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] > 4000]).astype(np.uint8)
uw = cv2.dilate(uw, np.ones((11, 11), np.uint8))
log('underwear texels %.1f%%' % (100 * uw.mean()))


def inpaint(img, mask, size):
    """inpaint at a reduced size (fast, smooth skin), back to the image size"""
    H = img.shape[0]; s = cv2.resize(img, (1024, 1024), interpolation=cv2.INTER_AREA)
    m = cv2.dilate(cv2.resize(mask, (1024, 1024), interpolation=cv2.INTER_NEAREST), np.ones((3, 3), np.uint8))
    f = cv2.inpaint(s, m, 10, cv2.INPAINT_TELEA)
    return cv2.resize(f, (H, H), interpolation=cv2.INTER_CUBIC)


fill = inpaint(bc, uw, 4096).astype(np.float32)
bcf = bc.astype(np.float32)
hp = bcf - cv2.GaussianBlur(bcf, (0, 0), 3)                       # skin grain, borrowed from limb skin 1300 px to the right
grain = np.roll(hp, 1300, axis=1) * np.roll(1 - uw, 1300, axis=1)[..., None] * 0.8
a = np.clip(cv2.GaussianBlur(uw.astype(np.float32), (0, 0), 3) * 1.5, 0, 1)[..., None]
bcf = bcf * (1 - a) + (fill + grain) * a

srmf = np.asarray(Image.open(SRC + 'T_Body_SRMF.tga')).copy(); R8 = srmf.shape[0]
uw8 = cv2.resize(uw, (R8, R8), interpolation=cv2.INTER_NEAREST)
a8 = np.clip(cv2.GaussianBlur(cv2.dilate(uw8, np.ones((9, 9), np.uint8)).astype(np.float32), (0, 0), 6) * 1.5, 0, 1)[..., None]
sf = np.dstack([inpaint(np.ascontiguousarray(srmf[..., :3]), uw, R8), inpaint(np.ascontiguousarray(srmf[..., 3]), uw, R8)[..., None]])
srmf = (srmf * (1 - a8) + sf * a8).astype(np.uint8); del sf
log('SRMF underwear removed')

nm = np.asarray(Image.open(SRC + 'T_Body_N.tga').convert('RGB')).copy()
xy = nm[..., :2].astype(np.float32) / 127.5 - 1.0; del nm
# the fabric's hems and wrinkles are broad in the normal map: replace them with a heavy blur (keeps the large muscle forms)
an = np.clip(cv2.GaussianBlur(cv2.dilate(uw8, np.ones((61, 61), np.uint8)).astype(np.float32), (0, 0), 20) * 1.5, 0, 1)[..., None]
small = cv2.resize(xy, (1024, 1024), interpolation=cv2.INTER_AREA)
xy = xy * (1 - an) + cv2.resize(cv2.GaussianBlur(small, (0, 0), 12), (R8, R8), interpolation=cv2.INTER_CUBIC) * an; del an, small
log('normals: fabric hems smoothed')

# ---------------------------------------------------------------- 2. shredded: boost mid-frequency muscle definition
DEF = float(os.environ.get('SERO_DEF', '0.3'))     # 1.0 = "shredded" bodybuilder; 0.3 = toned, soft petite skin
xy = xy + 1.0 * DEF * (xy - cv2.GaussianBlur(xy, (0, 0), 60))   # muscle separations (~1-2 cm features)
xy = xy + 0.4 * DEF * (xy - cv2.GaussianBlur(xy, (0, 0), 18))   # finer striation-scale detail
xy *= 1.0 + 0.15 * DEF
log('normals: definition boosted')

# ---------------------------------------------------------------- 3. veins
def limb(prefix, side, a_j, b_j):
    A, B = J[a_j % side], J[b_j % side]; ax = B - A; L = np.linalg.norm(ax); ax /= L
    front = np.array([0.0, -1.0, 0.0]); u = front - front.dot(ax) * ax; u /= np.linalg.norm(u)
    w = np.cross(ax, u); lat = np.array([np.sign(A[0]), 0.0, 0.0])
    if w.dot(lat) < 0: w = -w
    sel = np.array([s.startswith(prefix) and s.endswith('_' + side) for s in dom])
    P = verts[sel]; rel = P - A; t = rel @ ax / L; rad = rel - np.outer(rel @ ax, ax)
    th = np.arctan2(rad @ w, rad @ u); r = np.linalg.norm(rad, axis=1)
    k = (t > -0.15) & (t < 1.15); P, t, th, r = P[k], t[k], th[k], r[k]
    rm = np.median(r)
    pts = np.vstack([np.c_[t * L, th * rm], np.c_[t * L, (th + 2 * np.pi) * rm], np.c_[t * L, (th - 2 * np.pi) * rm]])
    return dict(L=L, rm=rm, P=np.vstack([P, P, P]), kd=cKDTree(pts))


def surf(lb, t, th):
    q = np.c_[np.asarray(t) * lb['L'], np.asarray(th) * lb['rm']]
    dd, ii = lb['kd'].query(q, k=4); wgt = 1.0 / (dd + 1e-4); wgt /= wgt.sum(1, keepdims=True)
    return (lb['P'][ii] * wgt[..., None]).sum(1)


VP, VR, VS = [], [], []   # vein sample points (m), radius (mm), strength


def vein(lb, t0, t1, th0, drift, radius, strength, branches=2, depth=0):
    nstep = max(8, int(abs(t1 - t0) * lb['L'] / 0.0008)); t = np.linspace(t0, t1, nstep); s = np.linspace(0, 1, nstep)
    wander = sum(rng.uniform(0.04, 0.10) * np.sin(2 * np.pi * (rng.uniform(1, 3.5) * s + rng.uniform(0, 1))) for _ in range(3))
    th = th0 + drift * s + wander
    fade = np.clip(np.minimum(s / 0.12, (1 - s) / 0.18), 0, 1); fade = fade * fade * (3 - 2 * fade)
    rad = 1.3 * radius * (1.0 - 0.35 * s) * (0.85 + 0.15 * np.sin(2 * np.pi * rng.uniform(2, 5) * s))
    P = surf(lb, t, th)   # the vertex interpolation jitters between neighbours: smooth the path along its length (~6 mm)
    k = np.exp(-0.5 * (np.arange(-24, 25) / 8.0) ** 2); k /= k.sum()
    P = np.stack([np.convolve(np.pad(P[:, c], 24, mode='edge'), k, mode='valid') for c in range(3)], 1)
    VP.append(P); VR.append(rad); VS.append(strength * fade)
    if depth == 0:
        for _ in range(branches):
            sb = rng.uniform(0.15, 0.75); tb = t0 + (t1 - t0) * sb; ln = rng.uniform(0.12, 0.3) * np.sign(t1 - t0)
            vein(lb, tb, tb + ln, th[int(sb * (nstep - 1))], rng.choice([-1, 1]) * rng.uniform(0.25, 0.5), radius * 0.6, strength * 0.75, depth=1)


for sd in ('l', 'r'):
    fa = limb('lowerarm', sd, 'lowerarm_%s', 'hand_%s')        # t 0 elbow .. 1 wrist; veins drawn wrist -> elbow
    for th0, dr, rad in ((0.0, 0.25, 2.3), (0.95, -0.3, 2.1), (-0.85, 0.2, 2.0), (2.2, -0.4, 1.8)):
        vein(fa, 0.97, 0.05, th0, dr, rad, 1.0, branches=3)
    ua = limb('upperarm', sd, 'upperarm_%s', 'lowerarm_%s')    # t 0 shoulder .. 1 elbow
    vein(ua, 0.95, 0.22, 0.3, 0.15, 2.1, 1.0, branches=3)       # the biceps vein
    vein(ua, 0.97, 0.08, 1.2, 0.1, 2.0, 0.9, branches=2)        # cephalic, biceps / deltoid groove
    vein(ua, 0.95, 0.5, -1.3, 0.1, 1.7, 0.7, branches=1)        # basilic, inner arm
    ca = limb('calf', sd, 'calf_%s', 'foot_%s')                 # t 0 knee .. 1 ankle
    vein(ca, 0.95, 0.05, -1.2, 0.2, 1.9, 0.85, branches=2)      # great saphenous, medial
    vein(ca, 0.8, 0.15, -0.35, -0.2, 1.4, 0.6, branches=1)
    vein(ca, 0.85, 0.2, 1.0, 0.15, 1.4, 0.6, branches=1)
    th_ = limb('thigh', sd, 'thigh_%s', 'calf_%s')               # t 0 hip .. 1 knee; mostly under the shorts above ~0.55
    vein(th_, 1.0, 0.45, -1.4, 0.15, 1.7, 0.6, branches=1)
VP = np.vstack(VP); VR = np.concatenate(VR); VS = np.concatenate(VS)
log('vein samples', len(VP))

idx = np.flatnonzero(cov.ravel()); Q = pos.reshape(-1, 3)[idx]
dist, near = cKDTree(VP).query(Q, k=1, distance_upper_bound=0.006, workers=-1)
ok = np.isfinite(dist)
Hm = np.zeros(R4 * R4, np.float32)
dm = dist[ok] * 1000.0; rr = VR[near[ok]]; ss = VS[near[ok]]
Hm[idx[ok]] = ss * rr * 0.55 * np.clip(1 - (dm / rr) ** 2, 0, 1) ** 1.5      # rounded tube, peak ~ 0.55 r (mm)
Hm = cv2.GaussianBlur(Hm.reshape(R4, R4), (0, 0), 1.0) * float(os.environ.get('SERO_VEINS', '0.2'))   # faint veins only
log('vein texels %.2f%%' % (100 * (Hm > 0.05).mean()))
# mm per texel from the position map, for slope = dH(mm) / dx(mm)
dx = np.linalg.norm(np.diff(pos, axis=1), axis=2) * 1000.0; dx = np.pad(dx, ((0, 0), (0, 1)), mode='edge')
dy = np.linalg.norm(np.diff(pos, axis=0), axis=2) * 1000.0; dy = np.pad(dy, ((0, 1), (0, 0)), mode='edge')
med = np.median(dx[cov & (dx > 0)])   # seams / duplicate texels give 0 or huge steps: use the median there
dx = np.where(cov & (dx > 0.25 * med) & (dx < 4 * med), dx, med); dy = np.where(cov & (dy > 0.25 * med) & (dy < 4 * med), dy, med)
log('texel %.3f mm' % med)
gx = cv2.Sobel(Hm, cv2.CV_32F, 1, 0, ksize=3) / 8.0 / dx; gy = cv2.Sobel(Hm, cv2.CV_32F, 0, 1, ksize=3) / 8.0 / dy
vxy = np.dstack([-gx, -gy]); del gx, gy, dx, dy, pos
vxy = cv2.resize(vxy, (R8, R8), interpolation=cv2.INTER_LINEAR)
xy = xy + vxy; del vxy
z = np.sqrt(np.clip(1 - (xy ** 2).sum(2), 0.04, 1))[..., None]
nl = np.sqrt((xy ** 2).sum(2, keepdims=True) + z ** 2); xy /= nl; z /= nl
nm = np.dstack([np.clip((xy + 1) * 127.5, 0, 255).astype(np.uint8), np.clip((z + 1) * 127.5, 0, 255).astype(np.uint8)])
del xy, z, nl
# veins read slightly darker / bluer through the skin
hv = np.clip(Hm / 1.0, 0, 1)[..., None]
bcf = bcf * (1 - 0.10 * hv) + np.array([105, 118, 140], np.float32) * 0.07 * hv
bc = np.clip(bcf, 0, 255).astype(np.uint8)

cv2.imwrite(OUT + 'body_bc.png', cv2.cvtColor(bc, cv2.COLOR_RGB2BGR))
cv2.imwrite(OUT + 'body_n.png', cv2.cvtColor(nm, cv2.COLOR_RGB2BGR))
cv2.imwrite(OUT + 'body_srmf.png', cv2.cvtColor(srmf, cv2.COLOR_RGBA2BGRA))
cv2.imwrite(OUT + 'preview_bc.png', cv2.cvtColor(cv2.resize(bc, (1024, 1024), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR))
cv2.imwrite(OUT + 'preview_n.png', cv2.cvtColor(cv2.resize(nm, (1024, 1024), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR))
cv2.imwrite(OUT + 'preview_veins.png', (np.clip(cv2.resize(Hm, (1024, 1024), interpolation=cv2.INTER_AREA), 0, 1.2) * 210).astype(np.uint8))
log('done')
