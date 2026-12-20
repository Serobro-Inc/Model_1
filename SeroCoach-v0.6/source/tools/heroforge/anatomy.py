"""Procedural anatomy as signed-distance scenes, built around the joints of the (proportioned) skeleton.

Three skin meshes per character, as in production avatars: BODY (torso, limbs, feet; 4-5 mm detail), HEAD (skull, face,
mouth cavity, eye sockets, ears, neck; ~1.2 mm detail, carries the face blend shapes) and HANDS (1.5 mm, fingers). Seams are
overlaps hidden inside the finer mesh (the body's neck / wrists are a little thinner and end inside the head / hand meshes).

Every primitive carries the bone it moves with; skin weights come from primitive proximity (sdf distances at the final
vertices), gated by limb group so fingers / arms / legs never pull on each other."""
import numpy as np
import sdf as S

F = np.float32


class Prim:
    def __init__(self, f, bone, group, k=0.02, sub=False, mat=None):
        self.f = f; self.bone = bone; self.group = group; self.k = k; self.sub = sub; self.mat = mat


class Shell:
    """Clothing / armour layer: the skin surface pushed out by `thick`, kept where region(P) < 0, edges bevelled."""
    def __init__(self, mat, thick, region, bevel=0.003, grooves=None):
        self.mat = mat; self.thick = thick; self.region = region; self.bevel = bevel; self.grooves = grooves


class Solid:
    """Extra geometry (buckles, pauldrons, horns, crowns) unioned onto the surface with its own material and bone."""
    def __init__(self, f, mat, bone, group='torso', k=0.002):
        self.f = f; self.mat = mat; self.bone = bone; self.group = group; self.k = k


class Scene:
    def __init__(self, skin_mat='HeroSkin'):
        self.prims = []; self.shells = []; self.solids = []; self.detail = None; self.cut = None; self.skin_mat = skin_mat

    def add(self, *a, **k):
        p = Prim(*a, **k); self.prims.append(p); return p

    def eval(self, P, layers=False):
        d = None
        for p in self.prims:
            if p.sub:
                continue
            v = p.f(P); d = v if d is None else S.smin(d, v, p.k)
        for p in self.prims:
            if p.sub:
                d = S.smax(d, -p.f(P), p.k)
        d0 = d
        if self.detail is not None:
            d = d + self.detail(P)
        out = [(self.skin_mat, d)]; best = d
        for s in self.shells:
            g = S.smax(d0 - s.thick, s.region(P), s.bevel)
            if s.grooves is not None:
                g = S.smax(g, -s.grooves(P), 0.0008)
            out.append((s.mat, g)); best = np.minimum(best, g)
        for so in self.solids:
            g = so.f(P); out.append((so.mat, g)); best = S.smin(best, g, so.k)
        if self.cut is not None:
            best = S.smax(best, self.cut(P), 0.002)
        return (best, out) if layers else best


# ------------------------------------------------------------------ helpers on joints
def unit(v):
    v = np.asarray(v, float); return v / np.linalg.norm(v)


def segframe(a, b, side):
    """Frame of a limb segment a->b: y along the bone, z towards the front, x outward (side = +1 left, -1 right)."""
    R = S.frame(np.asarray(b) - np.asarray(a))
    out = R[:, 0] * (1 if R[:, 0][0] * side >= 0 else -1)
    return R[:, 1], R[:, 2], out   # along, front, out


def at(a, b, t, front=0.0, out=0.0, side=1):
    al, fr, ou = segframe(a, b, side)
    return (np.asarray(a) + (np.asarray(b) - np.asarray(a)) * t + fr * front + ou * out).astype(F)


def limb_ell(a, b, t, radii, front=0.0, out=0.0, side=1):
    """Ellipsoid on a limb segment (radii: out, along, front)."""
    al, fr, ou = segframe(a, b, side)
    R = np.stack([ou, al, fr], axis=1).astype(F); c = at(a, b, t, front, out, side)
    return lambda P: S.ellipsoid(P, c, radii, R)


# ------------------------------------------------------------------ body
def body(J, p):
    """p: muscle (0..1.6), fat, female (0/1), chest, waist, hips, thigh, calf, arm, neck, trap, delt, abs."""
    sc = Scene(); H = p.get('scale', 1.0); m = p.get('muscle', 1.0); fem = p.get('female', 0)
    g = lambda n: np.asarray(J[n], F)
    hips, sp, sp1, sp2, nk, hd = g('Hips'), g('Spine'), g('Spine1'), g('Spine2'), g('Neck'), g('Head')
    # torso core
    hw = abs(J['LeftUpLeg'][0] - J['Hips'][0])
    sc.add(lambda P, c=hips + F([0, -0.015 * H, -0.01 * H]), r=F([hw * 1.62 * p.get('hips', 1), 0.105 * H, 0.112 * H]): S.ellipsoid(P, c, r), 'Hips', 'torso', 0.04)
    sc.add(lambda P, c=sp + F([0, 0.015 * H, 0.006 * H]), r=F([0.128 * H * p.get('waist', 1), 0.1 * H, 0.098 * H]): S.ellipsoid(P, c, r), 'Spine', 'torso', 0.05)
    sc.add(lambda P, c=sp1 + F([0, 0.03 * H, 0.008 * H]), r=F([0.142 * H * p.get('chest', 1), 0.11 * H, 0.104 * H * p.get('chestD', 1)]): S.ellipsoid(P, c, r), 'Spine1', 'torso', 0.05)
    sc.add(lambda P, c=sp2 + F([0, 0.01 * H, 0.012 * H]), r=F([0.158 * H * p.get('chest', 1), 0.12 * H, 0.112 * H * p.get('chestD', 1)]): S.ellipsoid(P, c, r), 'Spine2', 'torso', 0.05)
    # back: shoulder blades, lats
    for s in (1, -1):
        sc.add(lambda P, c=sp2 + F([s * 0.07 * H, 0.0, -0.06 * H]), r=F([0.065 * H, 0.085 * H, 0.05 * H]): S.ellipsoid(P, c, r), 'Spine2', 'torso', 0.03)
        lat = 1 + 0.35 * (m - 1)
        sc.add(lambda P, c=sp1 + F([s * 0.115 * H * lat, 0.05 * H, -0.02 * H]), r=F([0.045 * H * lat, 0.12 * H, 0.065 * H]): S.ellipsoid(P, c, r, S.rot([0, 0, 1], s * 0.25)), 'Spine1', 'torso', 0.03)
    # chest: pecs (male / athletic) or breasts
    for s in (1, -1):
        if fem:
            b = g('LeftBreast' if s > 0 else 'RightBreast'); r = 0.052 * H * p.get('bust', 1)
            sc.add(lambda P, c=b + F([0, -0.012 * H, -0.006 * H]), r=F([r * 1.02, r * 0.95, r * 0.9]): S.ellipsoid(P, c, r), 'Spine2', 'torso', 0.03)
        pk = max(0.0, m - (0.5 if fem else 0.0))
        if pk > 0:
            c = sp2 + F([s * 0.068 * H, -0.01 * H, 0.088 * H * p.get('chestD', 1)])
            sc.add(lambda P, c=c, r=F([0.078 * H, 0.05 * H, 0.03 * H * pk + 0.004]): S.ellipsoid(P, c, r, S.rot([0, 1, 0], s * 0.35)), 'Spine2', 'torso', 0.025)
    # abdominals: six bumps + the obliques
    if p.get('abs', 0) > 0:
        a = p['abs']; fz = sp[2] + 0.098 * H * 0.93
        for row, y in enumerate([sp1[1] + 0.005, sp[1] + 0.045 * H, sp[1] - 0.005 * H]):
            for s in (1, -1):
                c = F([s * 0.026 * H, y, fz - 0.004 + 0.006 * (row == 0)])
                sc.add(lambda P, c=c, r=F([0.022 * H, 0.021 * H, 0.012 * H * a]): S.ellipsoid(P, c, r), 'Spine' if row else 'Spine1', 'torso', 0.008)
    for s in (1, -1):
        sc.add(lambda P, c=sp + F([s * 0.115 * H * p.get('waist', 1), 0.0, 0.01 * H]), r=F([0.035 * H, 0.08 * H, 0.06 * H]): S.ellipsoid(P, c, r), 'Spine', 'torso', 0.03)
    # neck (ends inside the head mesh) + traps
    nr = 0.052 * H * p.get('neck', 1) - 0.004
    sc.add(lambda P: S.roundcone(P, sp2 + F([0, 0.05 * H, 0]), hd + F([0, 0.03 * H, 0]), nr * 1.08, nr), 'Neck', 'torso', 0.03)
    tr = p.get('trap', 1)
    for s in (1, -1):
        A = g('LeftArm' if s > 0 else 'RightArm')
        sc.add(lambda P, a=nk + F([s * 0.02 * H, -0.03 * H, -0.03 * H]), b=A + F([-s * 0.05 * H, 0.012 * H, -0.02 * H]), r=0.038 * H * tr: S.capsule(P, a, b, r), 'Spine2', 'torso', 0.045)
    # glutes
    for s in (1, -1):
        U = g('LeftUpLeg' if s > 0 else 'RightUpLeg')
        sc.add(lambda P, c=U + F([-s * 0.005, -0.035 * H, -0.065 * H]), r=F([0.078 * H * p.get('hips', 1), 0.085 * H, 0.07 * H]): S.ellipsoid(P, c, r), 'Hips', 'torso', 0.035)
    # arms
    for s, L in ((1, 'Left'), (-1, 'Right')):
        grp = L + 'Arm'; sh, A, E, W = g(L + 'Shoulder'), g(L + 'Arm'), g(L + 'ForeArm'), g(L + 'Hand')
        dl, ar = p.get('delt', 1) * (0.8 + 0.25 * m), p.get('arm', 1) * (0.85 + 0.2 * m)
        sc.add(lambda P, a=sh + F([0, 0.012 * H, 0]), b=A, r=0.028 * H: S.capsule(P, a, b, r), L + 'Shoulder', 'torso', 0.03)
        sc.add(lambda P, c=A + F([s * 0.012 * H, 0.006 * H, 0.0]), r=F([0.062 * H * dl, 0.068 * H * dl, 0.064 * H * dl]): S.ellipsoid(P, c, r), L + 'Arm', grp, 0.03)
        sc.add(lambda P, a=A, b=E, r1=0.047 * H * ar, r2=0.037 * H * ar: S.roundcone(P, a, b, r1, r2), L + 'Arm', grp, 0.02)
        sc.add(limb_ell(A, E, 0.55, F([0.032, 0.075, 0.03 + 0.012 * m]) * H * ar, front=0.018 * H * ar, side=s), L + 'Arm', grp, 0.015)
        sc.add(limb_ell(A, E, 0.42, F([0.034, 0.085, 0.03 + 0.006 * m]) * H * ar, front=-0.02 * H * ar, side=s), L + 'Arm', grp, 0.015)
        sc.add(lambda P, c=E, r=0.036 * H * ar: S.sphere(P, c, r), L + 'ForeArm', grp, 0.02)
        wr = p.get('wrist', 0.027) * H - 0.003
        sc.add(lambda P, a=E, b=W, r1=0.041 * H * ar, r2=wr: S.roundcone(P, a, b, r1, r2), L + 'ForeArm', grp, 0.02)
        sc.add(limb_ell(E, W, 0.3, F([0.034, 0.07, 0.03]) * H * ar, front=0.006 * H, out=0.01 * H, side=s), L + 'ForeArm', grp, 0.02)
    # legs
    for s, L in ((1, 'Left'), (-1, 'Right')):
        grp = L + 'Leg'; U, K, A, T = g(L + 'UpLeg'), g(L + 'Leg'), g(L + 'Foot'), g(L + 'ToeBase')
        th, cf = p.get('thigh', 1) * (0.85 + 0.2 * m), p.get('calf', 1) * (0.85 + 0.2 * m)
        sc.add(lambda P, a=U, b=K, r1=0.082 * H * th, r2=0.052 * H: S.roundcone(P, a, b, r1, r2), L + 'UpLeg', grp, 0.03)
        sc.add(limb_ell(U, K, 0.5, F([0.055, 0.16, 0.045 + 0.012 * m]) * H * th, front=0.03 * H * th, side=s), L + 'UpLeg', grp, 0.02)
        sc.add(limb_ell(U, K, 0.8, F([0.035, 0.06, 0.03]) * H * th, front=0.022 * H, out=-0.025 * H, side=s), L + 'UpLeg', grp, 0.015)
        sc.add(limb_ell(U, K, 0.45, F([0.05, 0.15, 0.045]) * H * th, front=-0.03 * H * th, side=s), L + 'UpLeg', grp, 0.02)
        sc.add(lambda P, c=K + F([0, 0.0, 0.012 * H]), r=0.048 * H: S.sphere(P, c, r), L + 'Leg', grp, 0.025)
        sc.add(lambda P, a=K, b=A, r1=0.048 * H * cf, r2=0.03 * H: S.roundcone(P, a, b, r1, r2), L + 'Leg', grp, 0.02)
        sc.add(limb_ell(K, A, 0.3, F([0.048, 0.11, 0.045]) * H * cf, front=-0.03 * H * cf, side=s), L + 'Leg', grp, 0.02)
        sc.add(lambda P, c=A, r=0.032 * H: S.sphere(P, c, r), L + 'Foot', grp, 0.02)
        heel = A + F([0, -0.035 * H, -0.045 * H]); toe = T + F([0, 0.006 * H, 0.055 * H])
        sc.add(lambda P, a=heel, b=T + F([0, 0.008 * H, 0]), r1=0.034 * H, r2=0.036 * H: S.roundcone(P, a, b, r1, r2), L + 'Foot', grp, 0.02)
        sc.add(lambda P, a=T + F([0, 0.006 * H, 0]), b=toe, r1=0.034 * H, r2=0.024 * H: S.roundcone(P, a, b, r1, r2), L + 'ToeBase', grp, 0.015)
    # flat soles, nothing above the neck cut (the head mesh takes over)
    cutY = J['Head'][1] + 0.035 * H
    sc.cut = lambda P: np.maximum(-P[:, 1] + 0.0005, P[:, 1] - cutY)
    return sc


# ------------------------------------------------------------------ hands
def hand(J, p, L):
    sc = Scene(); H = p.get('scale', 1.0); g = lambda n: np.asarray(J[n], F); s = 1 if L == 'Left' else -1
    W, E = g(L + 'Hand'), g(L + 'ForeArm'); M1 = g(L + 'HandMiddle1')
    u = unit(M1 - W); side = unit(g(L + 'HandIndex1') - g(L + 'HandPinky1')); side = unit(side - u * (side @ u)); nrm = np.cross(u, side)
    R = np.stack([side, u, nrm], axis=1).astype(F)
    fw = p.get('finger', 1.0) * H; pw = p.get('palm', 1.0) * H
    wr = p.get('wrist', 0.027) * H
    fa = unit(W - E)
    sc.add(lambda P, a=W - fa * 0.05 * H, b=W - fa * 0.022 * H, r1=wr * 1.08, r2=wr * 1.04: S.roundcone(P, a, b, r1, r2), L + 'ForeArm', 'hand', 0.012)
    sc.add(lambda P, a=W - fa * 0.022 * H, b=W, r1=wr * 1.04, r2=wr: S.roundcone(P, a, b, r1, r2), L + 'Hand', 'hand', 0.012)
    c = W + u * 0.048 * pw
    sc.add(lambda P, c=c: S.roundbox(P, c, F([0.04, 0.046, 0.015]) * pw, R, 0.012 * pw), L + 'Hand', 'hand', 0.012)
    sc.add(lambda P, a=W + u * 0.012 * pw + side * 0.012 * pw, b=g(L + 'HandThumb1') + u * 0.006, r=0.017 * pw: S.capsule(P, a, b, r), L + 'Hand', 'hand', 0.012)
    sc.add(lambda P, c=W + u * 0.06 * pw - side * 0.03 * pw - nrm * 0.004, r=F([0.012, 0.03, 0.012]) * pw: S.ellipsoid(P, c, r, R), L + 'Hand', 'hand', 0.012)
    tips = {}
    for f, r0 in (('Thumb', 0.0115), ('Index', 0.0092), ('Middle', 0.0095), ('Ring', 0.009), ('Pinky', 0.0078)):
        j1, j2, j3 = g(L + 'Hand' + f + '1'), g(L + 'Hand' + f + '2'), g(L + 'Hand' + f + '3')
        tip = j3 + (j3 - j2) * (0.9 if f != 'Thumb' else 0.8); tips[f] = tip
        r = r0 * fw; grp = 'f' + f
        if f != 'Thumb':   # knuckle bridge from the palm
            sc.add(lambda P, a=W + u * 0.07 * pw + (j1 - W - u * 0.07 * pw) * 0.4, b=j1, r=r * 1.05: S.capsule(P, a, b, r), L + 'Hand', 'hand', 0.01)
        sc.add(lambda P, a=j1, b=j2, r1=r, r2=r * 0.93: S.roundcone(P, a, b, r1, r2), L + 'Hand' + f + '1', grp, 0.006)
        sc.add(lambda P, a=j2, b=j3, r1=r * 0.93, r2=r * 0.86: S.roundcone(P, a, b, r1, r2), L + 'Hand' + f + '2', grp, 0.005)
        sc.add(lambda P, a=j3, b=tip, r1=r * 0.86, r2=r * 0.78: S.roundcone(P, a, b, r1, r2), L + 'Hand' + f + '3', grp, 0.005)
        # nail / claw on the back of the last joint
        d3 = unit(tip - j3); back = unit(nrm - d3 * (nrm @ d3)) * (1 if f != 'Thumb' else 1)
        if p.get('claws'):
            ct = tip + d3 * 0.016 * fw - back * 0.004
            sc.solids.append(Solid(lambda P, a=tip - d3 * 0.006 + back * r * 0.4, b=ct, r1=r * 0.55, r2=0.0012: S.roundcone(P, a, b, r1, r2), 'HeroClaw', L + 'Hand' + f + '3', grp, 0.002))
        else:
            sc.solids.append(Solid(lambda P, c=tip - d3 * 0.004 + back * r * 0.62, R2=np.stack([np.cross(d3, back), d3, back], 1).astype(F), rr=F([r * 0.62, r * 0.85, r * 0.16]):
                                   S.ellipsoid(P, c, rr, R2), 'HeroNail', L + 'Hand' + f + '3', grp, 0.0015))
    # the wrist end of the hand mesh stays open inside the forearm
    cutp = W - fa * 0.045 * H
    sc.cut = lambda P: -((P - cutp) @ fa.astype(F))
    sc.frame = (W, u, side, nrm)
    return sc


# ------------------------------------------------------------------ head
class Face:
    """Facial landmarks (metres) for this head + its scale hs. Offsets are anatomical, relative to the eye centres:
    cornea +1.2 cm, brow +2 cm, nose tip ~+3.7 cm, lips +2.1 cm, chin +1.8 cm, skull back -17 cm, crown +12 cm."""
    def __init__(self, J, p):
        self.eL = np.asarray(J['LeftEye'], F); self.eR = np.asarray(J['RightEye'], F)
        self.ec = (self.eL + self.eR) / 2; self.hs = float(np.linalg.norm(self.eL - self.eR) / 0.064)
        h = self.hs; fl = p.get('faceLen', 1.0); self.re = 0.0118 * h * p.get('eyeSize', 1)
        self.mouth = (self.ec + F([0, -0.072 * fl, 0.021]) * h).astype(F)
        self.mw = 0.025 * h * p.get('mouthW', 1)
        self.hinge = (self.ec + F([0, -0.04, -0.075]) * h).astype(F)
        self.chin = (self.ec + F([0, -0.113 * fl, 0.004]) * h).astype(F)
        self.neck = np.asarray(J['Neck'], F); self.head = np.asarray(J['Head'], F)


def head(J, p, fc):
    sc = Scene(); h = fc.hs; ec = fc.ec; E = lambda x, y, z: (ec + F([x, y, z]) * h).astype(F)
    fl = p.get('faceLen', 1.0); jw = p.get('jaw', 1.0); br = p.get('brow', 1.0); nz = p.get('nose', 1.0); mwf = p.get('mouthW', 1)
    # skull, forehead, temples
    sc.add(lambda P, c=E(0, 0.03, -0.075), r=F([0.075, 0.09, 0.095]) * h * F(p.get('skull', [1, 1, 1])): S.ellipsoid(P, c, r), 'Head', 'head', 0.03)
    sc.add(lambda P, c=E(0, 0.045, -0.02), r=F([0.062, 0.05, 0.035]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.025)
    for s in (1, -1):
        sc.add(lambda P, c=E(s * 0.062, 0.005, -0.045), r=F([0.016, 0.035, 0.04]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.02)
    # brow ridge + glabella
    sc.add(lambda P, a=E(-0.043, 0.017, 0.006), b=E(0.043, 0.017, 0.006), r=0.0095 * h * br: S.capsule(P, a, b, r), 'Head', 'head', 0.016)
    sc.add(lambda P, c=E(0, 0.012, 0.013), r=F([0.012, 0.01, 0.008]) * h * br: S.ellipsoid(P, c, r), 'Head', 'head', 0.012)
    # orbit fill around each eye (the lids rest on the eyeball), cheekbones
    for s, e in ((1, fc.eL), (-1, fc.eR)):
        sc.add(lambda P, c=e + F([0, 0.0, 0.0015]) * h, r=F([0.021, 0.0165, 0.0118]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.008)
        sc.add(lambda P, c=E(s * 0.045, -0.025, -0.006), r=F([0.022, 0.016, 0.02]) * h * p.get('cheek', 1): S.ellipsoid(P, c, r, S.rot([0, 1, 0], s * 0.5)), 'Head', 'head', 0.02)
    # mid face (maxilla) + muzzle over the teeth
    sc.add(lambda P, c=E(0, -0.05 * fl, -0.012), r=F([0.05, 0.045 * fl, 0.032]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.02)
    sc.add(lambda P, c=(fc.mouth + F([0, 0.0, -0.022]) * h).astype(F), r=F([0.037 * mwf, 0.03, 0.026]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.012)
    # jaw: rami, body to the chin, chin
    for s in (1, -1):
        a = E(s * 0.06 * jw, -0.035, -0.075); go = E(s * 0.054 * jw, -0.088 * fl, -0.058); ch = E(s * 0.016 * jw, -0.11 * fl, 0.0)
        sc.add(lambda P, a=a, b=go, r=0.0095 * h * jw: S.capsule(P, a, b, r), 'Head', 'head', 0.03)
        sc.add(lambda P, a=go, b=ch, r1=0.0105 * h * jw, r2=0.0115 * h: S.roundcone(P, a, b, r1, r2), 'Head', 'head', 0.03)
        sc.add(lambda P, c=E(s * 0.04, -0.062 * fl, -0.018), r=F([0.022, 0.03, 0.026]) * h * p.get('cheek', 1): S.ellipsoid(P, c, r), 'Head', 'head', 0.025)
    sc.add(lambda P, c=fc.chin, r=F([0.0165 * jw, 0.0145, 0.0125]) * h * p.get('chinS', 1): S.ellipsoid(P, c, r), 'Head', 'head', 0.02)
    # nose: bridge, tip, wings, nostrils
    sc.add(lambda P, a=E(0, -0.004, 0.014), b=E(0, -0.04 * fl, 0.028 * nz), r1=0.0072 * h, r2=0.0092 * h * nz: S.roundcone(P, a, b, r1, r2), 'Head', 'head', 0.008)
    sc.add(lambda P, c=E(0, -0.044 * fl, 0.026 * nz), r=0.011 * h * nz: S.sphere(P, c, r), 'Head', 'head', 0.006)
    for s in (1, -1):
        sc.add(lambda P, c=E(s * 0.0145 * nz, -0.049 * fl, 0.016), r=F([0.0095, 0.0075, 0.009]) * h * nz: S.ellipsoid(P, c, r), 'Head', 'head', 0.005)
        sc.add(lambda P, c=E(s * 0.0072 * nz, -0.0545 * fl, 0.0225 * nz), r=F([0.0038, 0.0024, 0.005]) * h * nz: S.ellipsoid(P, c, r, S.rot([1, 0, 0], 0.5)), 'Head', 'head', 0.003, sub=True)
    # lips (upper with a cupid's bow, lower fuller), philtrum, mouth slit + cavity
    m = fc.mouth; mw = fc.mw; lp = p.get('lips', 1.0)
    for s in (1, -1):
        sc.add(lambda P, c=(m + F([s * 0.009, 0.0062, -0.0045]) * h).astype(F), r=F([0.0165 * mwf, 0.0055 * lp, 0.0085 * lp]) * h: S.ellipsoid(P, c, r, S.rot([0, 0, 1], -s * 0.12)), 'Head', 'head', 0.004)
    sc.add(lambda P, c=(m + F([0, -0.0068, -0.0058]) * h).astype(F), r=F([0.019 * mwf, 0.0068 * lp, 0.0092 * lp]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.005)
    sc.add(lambda P, a=(m + F([0, 0.009, 0.0002]) * h).astype(F), b=(m + F([0, 0.02, -0.0025]) * h).astype(F), r=0.0018 * h: S.capsule(P, a, b, r), 'Head', 'head', 0.0035, sub=True)

    def slit(P, m=m, mw=mw):   # thin curved slab between the lips, closing towards the corners
        q = (P - m) / h; x = np.abs(q[:, 0]) / (mw / h)
        yc = 0.0012 * (1 - x * x)
        th = 0.0008 * np.clip(1 - x ** 6, 0, 1) + 0.0001
        d = np.maximum(np.abs(q[:, 1] - yc) - th, np.maximum(x - 1.02, 0) * (mw / h))
        d = np.maximum(d, -(q[:, 2] + 0.03))
        return d * h
    sc.add(slit, 'Head', 'head', 0.0006, sub=True)
    sc.add(lambda P, c=(m + F([0, -0.001, -0.027]) * h).astype(F), r=F([0.0235 * mwf, 0.0165, 0.0185]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.003, sub=True)   # oral cavity right behind the lips
    # eye openings (almond, carved through the lids around the eyeball), lid folds
    for s, e in ((1, fc.eL), (-1, fc.eR)):
        re = fc.re
        sc.add(lambda P, c=e + F([0, 0.0115, 0.0035]) * h, r=F([0.0175, 0.0058, 0.0105]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.004)
        sc.add(lambda P, c=e + F([0, -0.0105, 0.004]) * h, r=F([0.0165, 0.0052, 0.0098]) * h: S.ellipsoid(P, c, r), 'Head', 'head', 0.004)
        def almond(P, e=e, s=s, re=re):
            q = (P - e) / h; x = q[:, 0] * s; y = q[:, 1] - 0.018 * x * x / 0.0145 - 0.0006 - 0.03 * x * p.get('eyeTilt', 0.0)
            A_ = 0.0145 * p.get('eyeSize', 1); B = np.where(y > 0, 0.0059, 0.0046) * p.get('eyeSize', 1) * p.get('eyeOpen', 1)
            d2 = (np.sqrt((x / A_) ** 2 + (y / B) ** 2) - 1) * B
            return np.maximum(d2, -(q[:, 2] + 0.35 * re / h)) * h
        sc.add(almond, 'Head', 'head', 0.0012, sub=True)
    # nasolabial folds (soft creases from the nose wings past the mouth corners)
    if p.get('folds', 1) > 0:
        for s in (1, -1):
            sc.add(lambda P, a=E(s * 0.0185, -0.047 * fl, 0.011), b=E(s * 0.031 * mwf, -0.08 * fl, 0.004), r=0.0024 * h * p.get('folds', 1): S.capsule(P, a, b, r), 'Head', 'head', 0.005, sub=True)
    # sculpted eyebrows: a raised strip of combed hair along the brow ridge
    if p.get('brows'):
        def browband(P):   # a tapered band in the face's x-y plane (any depth in front of the temples)
            q = (P - fc.ec) / h; x = np.abs(q[:, 0]); t = np.clip((x - 0.013) / 0.04, 0, 1)
            yc = 0.0208 + 0.006 * np.sin(np.pi * t * 0.8) - 0.002 * t; w = 0.0043 * (1 - t) + 0.0022 * t
            d = np.maximum(np.abs(q[:, 1] - yc) - w, np.maximum(0.013 - x, x - 0.054))
            return np.maximum(d, -(q[:, 2] + 0.03)) * h
        comb = lambda P: (np.abs(np.sin((P[:, 0] - fc.ec[0]) / h * 900 + (P[:, 1] - fc.ec[1]) / h * 400)) - 0.2) * 0.0006 * h
        sc.shells.append(Shell('HeroBrow', 0.0017 * h, browband, 0.0008, grooves=comb))
    # ears
    if p.get('ears', 1) > 0:
        for s in (1, -1):
            pt = p.get('earPoint', 0.0); c = E(s * 0.073, -0.015, -0.085)
            R = S.rot([0, 1, 0], s * 0.35) @ S.rot([1, 0, 0], -0.15 - 0.4 * pt)
            sc.add(lambda P, c=c, R=R, r=F([0.0075, 0.029 + 0.02 * pt, 0.019]) * h * p.get('ears', 1): S.ellipsoid(P, c, r, R), 'Head', 'head', 0.004)
            sc.add(lambda P, c=c + F([s * 0.006, -0.004, 0.004]) * h, r=0.0085 * h: S.sphere(P, c, r), 'Head', 'head', 0.002, sub=True)
    # neck down into the torso (the body's neck ends inside it)
    nr = 0.052 * h * p.get('neck', 1); sp2 = np.asarray(J['Spine2'], F)
    sc.add(lambda P, a=sp2 + F([0, 0.03 * h, 0.005 * h]), b=fc.head + F([0, 0.03 * h, 0.0]), r1=nr * 1.08, r2=nr: S.roundcone(P, a, b, r1, r2), 'Neck', 'neck', 0.03)
    sc.add(lambda P, a=sp2 + F([0, 0.02 * h, 0.005 * h]), b=sp2 + F([0, 0.065 * h, 0.005 * h]), r=nr * 1.06: S.capsule(P, a, b, r), 'Spine2', 'neck', 0.02)
    for s in (1, -1):   # sternocleidomastoids
        sc.add(lambda P, a=E(s * 0.05, -0.045, -0.08), b=sp2 + F([s * 0.016 * h, 0.075 * h, 0.06 * h]), r=0.0105 * h * p.get('neck', 1): S.capsule(P, a, b, r), 'Neck', 'neck', 0.016)
    cy = float(sp2[1] + 0.045 * h)
    sc.cut = lambda P: -(P[:, 1] - cy)
    return sc


# ------------------------------------------------------------------ teeth, tongue, eyeballs
def teeth(fc, p, upper=True):
    sc = Scene('HeroTeeth'); h = fc.hs; m = fc.mouth
    sharp = p.get('fangs', 0)
    base = (m + F([0, 0.0045 if upper else -0.0045, -0.0155]) * h).astype(F); Ra = 0.023 * h * p.get('mouthW', 1) * (1 if upper else 0.94)
    n = 7 if not sharp else 9
    for i in range(-n, n + 1):
        if i == 0:
            continue
        ph = (i - np.sign(i) * 0.5) / n * 1.25
        c = base + F([Ra * np.sin(ph), 0, Ra * (np.cos(ph) - 1)])
        w = (0.0042 if abs(i) <= 2 else 0.0045 if abs(i) <= 3 else 0.0055) * h
        ht = (0.0095 if upper else 0.0085) * h * (1 - 0.15 * (abs(i) > 3))
        R = S.rot([0, 1, 0], ph)
        cy = c + F([0, -ht * 0.5 if upper else ht * 0.5, 0])
        if sharp:
            tip = c + F([0, (-1 if upper else 1) * ht * (1.15 + 0.5 * (abs(i) == 3)), 0])
            sc.add(lambda P, a=c, b=tip, r1=w * 0.55, r2=0.0004: S.roundcone(P, a, b, r1, r2), 'Head', 'teeth', 0.0006)
        else:
            sc.add(lambda P, c=cy, R=R, hh=F([w * 0.47, ht * 0.5, 0.003 * h]): S.roundbox(P, c, hh, R, 0.0016 * h), 'Head', 'teeth', 0.0006)
    # gum strip
    gy = F([0, 0.006 if upper else -0.006, -0.002]) * h
    sc.solids.append(Solid(lambda P, c=(base + gy).astype(F), R_=Ra, r=0.0042 * h: _arch(P, c, R_, r, 1.4), 'HeroGum', 'Head', 'teeth', 0.002))
    return sc


def _arch(P, c, R, r, ang):
    q = P - c; a = np.arctan2(q[:, 0], q[:, 2] + R); a = np.clip(a, -ang, ang)
    pc = np.stack([R * np.sin(a), np.zeros_like(a), R * (np.cos(a) - 1)], 1)
    return np.linalg.norm(q - pc, axis=1) - r


def tongue(fc, p):
    sc = Scene('HeroTongue'); h = fc.hs; m = fc.mouth
    sc.add(lambda P, c=(m + F([0, -0.0075, -0.026]) * h).astype(F), r=F([0.019, 0.0065, 0.026]) * h: S.ellipsoid(P, c, r), 'Head', 'tongue', 0.003)
    return sc


def eyeball(center, re, nu=64, nv=40):
    """UV sphere with a cornea bulge; uv: front of the eye (+z) at (0.5, 0.5)."""
    us = np.linspace(-np.pi, np.pi, nu + 1); vs = np.linspace(-np.pi / 2, np.pi / 2, nv + 1)
    V, U = np.meshgrid(vs, us, indexing='ij')
    x = np.cos(V) * np.sin(U); y = np.sin(V); z = np.cos(V) * np.cos(U)
    dirs = np.stack([x, y, z], -1).reshape(-1, 3)
    cos = dirs[:, 2]; bulge = 1 + 0.085 * np.clip((cos - 0.82) / 0.18, 0, 1) ** 1.5
    pos = center + dirs * (re * bulge)[:, None]
    uv = np.stack([0.5 + U.reshape(-1) / (2 * np.pi), 0.5 - V.reshape(-1) / np.pi], 1)
    idx = []
    for i in range(nv):
        for j in range(nu):
            a = i * (nu + 1) + j; b = a + nu + 1
            idx += [a, a + 1, b, b, a + 1, b + 1]
    return pos.astype(F), dirs.astype(F), uv.astype(F), np.array(idx, np.uint32).reshape(-1, 3)
