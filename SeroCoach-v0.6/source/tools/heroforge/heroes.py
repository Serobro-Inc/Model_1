"""The five monster heroes, designed from scratch: proportions, anatomy parameters, gear (raised geometry: armour, suits,
boots, belts, emblems, horns, crowns, sculpted hair) and materials. Original designs in the spirit of pop-culture
archetypes (gamma brute, rock hero, symbiote, hellfire demon, frost giant), no copied names, logos or costumes."""
import numpy as np
import sdf as S
import anatomy as A

F = np.float32


def lin(hexc):
    c = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


def mat(hexc, metal=0.0, rough=0.6, glow=0.0, double=False):
    c = lin(hexc); return {'color': c, 'metal': metal, 'rough': rough, 'emissive': tuple(x * glow for x in c), 'double': double}


# ------------------------------------------------------------------ region helpers (negative inside)
def yband(y0, y1):
    return lambda P: np.maximum(y0 - P[:, 1], P[:, 1] - y1)


def xband(x0, x1):
    return lambda P: np.maximum(x0 - P[:, 0], P[:, 0] - x1)


def inter(*fs):
    return lambda P: np.max(np.stack([f(P) for f in fs]), 0)


def union(*fs):
    return lambda P: np.min(np.stack([f(P) for f in fs]), 0)


def along(a, b, t0, t1, r):
    a = np.asarray(a, F); b = np.asarray(b, F); ba = b - a; L = float(np.linalg.norm(ba))
    def f(P):
        t = (P - a) @ ba / (L * L); cap = S.capsule(P, a, b, r)
        return np.maximum(cap, np.maximum(t0 - t, t - t1) * L)
    return f


def S_cap(a, b, r):
    a = np.asarray(a, F); b = np.asarray(b, F)
    return lambda P: S.capsule(P, a, b, r)


def above_v(y0, slope, z0=None):
    """Region above a V line y = y0 + slope * |x| (chevron yokes)."""
    return lambda P: (y0 + slope * np.abs(P[:, 0])) - P[:, 1]


def surface_z(sc, x, y, z0=0.5, z1=-0.5, step=0.0008):
    """Front surface z of a scene at (x, y), marching from the front."""
    zs = np.arange(z0, z1, -step, dtype=F); P = np.column_stack([np.full(len(zs), x, F), np.full(len(zs), y, F), zs])
    d = sc.eval(P); i = np.argmax(d < 0); return float(zs[i]) if d[i] < 0 else None


def strands(h, period=0.0045, width=0.0009, axis=0):
    """Soft parallel grooves (sculpted hair strands): shallow rounded channels, wavy along the strand."""
    k = 2 * np.pi / (period * h)
    return lambda P: (np.abs(np.sin(P[:, axis] * k + np.sin(P[:, 2] * k * 0.17) * 0.9)) - 0.12) * width * h * 1.6


def plates(y0, period, width, front_z=None):
    """Horizontal gaps between armour plates (negative inside a gap)."""
    return lambda P: (0.5 - np.abs(((P[:, 1] - y0) / period) % 1.0 - 0.5)) * period - width


def crystal(a, b, r):
    """A tapered ice crystal (hexagonal-ish via a round cone with a pointed tip)."""
    return lambda P: S.roundcone(P, a, b, r, 0.0008)


# ------------------------------------------------------------------ shared gear builders
def boots(sc, J, H, mat_, top, thick=0.006, cuff=None, cuff_mat='HeroTrim'):
    sc.shells.append(A.Shell(mat_, thick, yband(-1, top), 0.002))
    if cuff:
        sc.shells.append(A.Shell(cuff_mat, thick + cuff, yband(top - 0.018 * H, top), 0.0015))


def belt(sc, J, H, y, mat_, w=0.022, thick=0.009, buckle_mat='HeroTrim', buckle=(0.026, 0.02, 0.006)):
    sc.shells.append(A.Shell(mat_, thick, inter(yband(y - w * H, y + w * H), xband(-0.3 * H, 0.3 * H)), 0.002))
    z = surface_z(sc, 0.0, y)
    if z is not None:
        c = F([0, y, z + thick - buckle[2] * 0.4])
        sc.solids.append(A.Solid(lambda P, c=c: S.roundbox(P, c, F(buckle) * H, None, 0.004 * H), buckle_mat, 'Hips', 'torso', 0.001))


def bracers(sc, J, H, mat_, thick=0.006, t0=0.3, r=0.075, trim=None):
    for L in ('Left', 'Right'):
        E, W = J[L + 'ForeArm'], J[L + 'Hand']
        sc.shells.append(A.Shell(mat_, thick, along(E, W, t0, 1.2, r * H), 0.002))
        if trim:
            sc.shells.append(A.Shell(trim, thick + 0.003, along(E, W, t0, t0 + 0.07, r * H), 0.0012))


def hairline(fc, front=0.055, slope=0.7):
    ec = fc.ec; h = fc.hs
    return lambda P: (ec[1] + h * front + slope * (P[:, 2] - ec[2])) - P[:, 1]


def horn_chain(pts, radii, mat_, bone='Head'):
    out = []
    for i in range(len(pts) - 1):
        out.append(A.Solid(lambda P, a=pts[i], b=pts[i + 1], r1=radii[i], r2=radii[i + 1]: S.roundcone(P, a, b, r1, r2), mat_, bone, 'head', 0.004 if i == 0 else 0.0015))
    return out


# ------------------------------------------------------------------ the heroes
def _titan_body(sc, J, p):
    H = p['scale']; g = lambda n: np.asarray(J[n], F); hips, sp, sp1, sp2 = g('Hips'), g('Spine'), g('Spine1'), g('Spine2')
    knee = float(J['LeftLeg'][1])
    torso = union(inter(yband(sp[1] - 0.04 * H, sp2[1] + 0.085 * H), xband(-0.235 * H, 0.235 * H)),
                  inter(yband(sp2[1], sp2[1] + 0.17 * H), xband(-0.13 * H, 0.13 * H)))   # plated vest with a yoke up to the collar
    sc.shells.append(A.Shell('HeroTrim', 0.0045, torso, 0.002))                                   # glowing under-layer
    sc.shells.append(A.Shell('HeroArmour', 0.0095, torso, 0.003, grooves=lambda P: np.maximum(plates(sp[1], 0.052 * H, 0.0024 * H)(P), -(P[:, 2] - sp1[2] + 0.02))))
    sc.shells.append(A.Shell('HeroSuit', 0.004, yband(knee + 0.0, hips[1] + 0.07 * H), 0.002))
    boots(sc, J, H, 'HeroBoot', knee - 0.02 * H, 0.0075, cuff=0.004)
    belt(sc, J, H, hips[1] + 0.055 * H, 'HeroBelt', 0.028, 0.012)
    bracers(sc, J, H, 'HeroArmour', 0.008, 0.28, 0.09, trim='HeroTrim')
    for L in ('Left', 'Right'):   # knee guards
        K = g(L + 'Leg'); z = K[2] + 0.06 * H
        sc.solids.append(A.Solid(lambda P, c=K + F([0, 0.0, 0.045 * H]): S.ellipsoid(P, c, F([0.05, 0.06, 0.03]) * H), 'HeroArmour', L + 'Leg', L + 'Leg', 0.004))


def _granite_body(sc, J, p):
    H = p['scale']; g = lambda n: np.asarray(J[n], F); hips, sp2 = g('Hips'), g('Spine2')
    knee = float(J['LeftLeg'][1]); vor = S.Voronoi3(11, [-0.8, 0, -0.5], [0.8, 2.3, 0.5], 0.075)
    nz = S.Noise3(5, 0.05)
    def rock(P):   # stone plates: shallow bulge per plate, deep cracks along the cell edges
        _, edge, hsh = vor(P); crack = S.smoothstep(0.0055, 0.0, edge)
        return crack * 0.0065 - 0.0025 * (nz(P) - 0.5) - 0.0015 * hsh
    sc.detail = rock
    arms = union(*[S_cap(np.asarray(J[L + a], F) + (np.asarray(J[L + b], F) - np.asarray(J[L + a], F)) * t0, J[L + b], 0.085 * H) for L in ('Left', 'Right') for a, b, t0 in (('Arm', 'ForeArm', 0.25), ('ForeArm', 'Hand', 0.0))])
    torso = inter(yband(-1, sp2[1] + 0.1 * H), lambda P: -arms(P))   # everything below the collar except the (bare stone) arms
    sleeves = union(*[along(J[L + 'Arm'], J[L + 'ForeArm'], -0.3, 0.4, 0.11 * H) for L in ('Left', 'Right')])
    suit = union(torso, sleeves)
    sc.shells.append(A.Shell('HeroSuit', 0.0045, suit, 0.002))
    sc.shells.append(A.Shell('HeroSuit2', 0.0075, inter(union(torso, sleeves), above_v(sp2[1] - 0.07 * H, 0.95)), 0.0025))   # black chevron yoke
    boots(sc, J, H, 'HeroBoot', knee - 0.01 * H, 0.008)
    belt(sc, J, H, hips[1] + 0.06 * H, 'HeroBoot', 0.026, 0.011)
    y = sp2[1] - 0.02 * H; z = surface_z(sc, 0.0, y)
    if z is not None:   # raised diamond emblem
        c = F([0, y, z + 0.004]); R = S.rot([0, 0, 1], np.pi / 4)
        sc.solids.append(A.Solid(lambda P, c=c, R=R: S.roundbox(P, c, F([0.03, 0.03, 0.009]) * H, R, 0.003 * H), 'HeroTrim', 'Spine2', 'torso', 0.001))


def _vex_body(sc, J, p):
    H = p['scale']; g = lambda n: np.asarray(J[n], F); sp2 = g('Spine2')
    nz = S.Noise3(21, 0.09); nz2 = S.Noise3(22, 0.035)
    def sinew(P):   # raised living-suit sinews: ridged noise lines
        n = nz.fbm(P, 3) * 0.7 + nz2(P) * 0.3; r = 1 - np.abs(n * 2 - 1)
        return -0.0028 * S.smoothstep(0.86, 0.97, r)
    sc.detail = sinew
    y = sp2[1] - 0.005 * H; z = surface_z(sc, 0.0, y)
    if z is not None:   # sigil: a diamond core with four sweeping tendrils
        c = F([0, y, z + 0.002]); R = S.rot([0, 0, 1], np.pi / 4)
        sc.solids.append(A.Solid(lambda P, c=c, R=R: S.roundbox(P, c, F([0.022, 0.022, 0.008]) * H, R, 0.002 * H), 'HeroTrim', 'Spine2', 'torso', 0.001))
        for sx, sy, ex, ey in ((1, 1, 0.13, 0.09), (-1, 1, -0.13, 0.09), (1, -1, 0.11, -0.13), (-1, -1, -0.11, -0.13)):
            a = F([sx * 0.02 * H, y + sy * 0.02 * H, z]); b = F([ex * H, y + ey * H, z - 0.035 * H])
            sc.solids.append(A.Solid(lambda P, a=a, b=b: S.roundcone(P, a, b, 0.008 * H, 0.0015 * H), 'HeroTrim', 'Spine2', 'torso', 0.003))


def _ember_body(sc, J, p):
    H = p['scale']; g = lambda n: np.asarray(J[n], F); hips, sp, sp1, sp2 = g('Hips'), g('Spine'), g('Spine1'), g('Spine2')
    knee = float(J['LeftLeg'][1]); torso = xband(-0.2 * H, 0.2 * H)
    sc.shells.append(A.Shell('HeroSuit', 0.0025, yband(-1, hips[1] + 0.06 * H), 0.0015))             # leggings
    boots(sc, J, H, 'HeroBoot', knee + 0.06 * H, 0.006, cuff=0.0035)
    lace = lambda P: np.maximum(np.abs(np.abs(P[:, 0]) - 0.011 * H) - 0.0011, -(P[:, 2] - sp[2]))
    sc.shells.append(A.Shell('HeroArmour', 0.0048, inter(yband(hips[1] + 0.02 * H, sp1[1] + 0.035 * H), torso), 0.002, grooves=lace))   # corset
    for s, b in ((1, 'LeftBreast'), (-1, 'RightBreast')):
        sc.shells.append(A.Shell('HeroArmour', 0.0052, inter(lambda P, c=g(b): S.sphere(P, c, 0.07 * H), yband(sp1[1] + 0.0 * H, sp2[1] + 0.06 * H)), 0.002))
    k = 0.62; y0 = sp1[1] + 0.02 * H
    strap = lambda P: np.minimum(np.abs(P[:, 0] - k * (P[:, 1] - y0)), np.abs(P[:, 0] + k * (P[:, 1] - y0))) - 0.011 * H
    sc.shells.append(A.Shell('HeroTrim', 0.0075, inter(strap, yband(hips[1] + 0.03 * H, sp2[1] + 0.09 * H), torso), 0.0015))   # glowing harness
    belt(sc, J, H, hips[1] + 0.045 * H, 'HeroBelt', 0.018, 0.009)
    bracers(sc, J, H, 'HeroArmour', 0.0055, 0.35, 0.07, trim='HeroTrim')
    A_ = g('LeftArm')   # spiked pauldron on the left shoulder
    c = A_ + F([0.012, 0.025, 0]) * H
    pd = lambda P, c=c: np.maximum(S.smax(S.ellipsoid(P, c, F([0.08, 0.055, 0.08]) * H), -S.ellipsoid(P, c, F([0.068, 0.045, 0.068]) * H), 0.002), (c[1] - 0.012 * H) - P[:, 1])
    sc.solids.append(A.Solid(pd, 'HeroArmour', 'LeftArm', 'LeftArm', 0.003))
    for i, (dx, dz) in enumerate(((0.02, 0.03), (0.05, 0.0), (0.02, -0.035))):
        a = c + F([dx, 0.04, dz]) * H; b = a + F([0.04 + 0.01 * i, 0.06, dz * 0.6]) * H
        sc.solids.append(A.Solid(lambda P, a=a, b=b: S.roundcone(P, a, b, 0.011 * H, 0.0008), 'HeroHorn', 'LeftArm', 'LeftArm', 0.002))


def _rime_body(sc, J, p):
    H = p['scale']; g = lambda n: np.asarray(J[n], F); hips, sp1, sp2 = g('Hips'), g('Spine1'), g('Spine2')
    knee = float(J['LeftLeg'][1]); torso = xband(-0.21 * H, 0.21 * H)
    suit = union(yband(-1, sp2[1] + 0.07 * H), *[along(J[L + 'Arm'], J[L + 'Hand'], -0.3, 1.1, 0.1 * H) for L in ('Left', 'Right')])
    sc.shells.append(A.Shell('HeroSuit', 0.0025, suit, 0.0015))
    sc.shells.append(A.Shell('HeroIce', 0.0068, inter(torso, above_v(sp2[1] - 0.075 * H, 0.85), yband(-1, sp2[1] + 0.06 * H)), 0.0025,
                             grooves=lambda P: np.abs(np.abs(P[:, 0]) - 0.035 * H) - 0.0012))   # ice chevron plate
    boots(sc, J, H, 'HeroBoot', knee + 0.03 * H, 0.0055, cuff=0.004, cuff_mat='HeroIce')
    belt(sc, J, H, hips[1] + 0.05 * H, 'HeroBoot', 0.015, 0.008, 'HeroIce')
    bracers(sc, J, H, 'HeroIce', 0.0055, 0.45, 0.07)
    rng = np.random.default_rng(3)
    for L, s in (('Left', 1), ('Right', -1)):   # crystal clusters on the shoulders, shard guards on the shins
        A_ = g(L + 'Arm')
        for i in range(6):
            a = A_ + F([s * (0.0 + 0.02 * rng.random()), 0.03, (rng.random() - 0.5) * 0.06]) * H
            d = np.array([s * (0.4 + 0.5 * rng.random()), 0.8 + 0.4 * rng.random(), (rng.random() - 0.5) * 0.6]); d /= np.linalg.norm(d)
            b = a + F(d) * (0.05 + 0.05 * rng.random()) * H
            sc.solids.append(A.Solid(crystal(a, b, (0.009 + 0.006 * rng.random()) * H), 'HeroIce', L + 'Arm', L + 'Arm', 0.002))
        K, Ft = g(L + 'Leg'), g(L + 'Foot')
        for t in (0.2, 0.42):
            a = K + (Ft - K) * t + F([0, 0, 0.045 * H]); b = a + F([0, 0.05, 0.035]) * H
            sc.solids.append(A.Solid(crystal(a, b, 0.012 * H), 'HeroIce', L + 'Leg', L + 'Leg', 0.003))


def ponytail(sc, J, fc, radii, mat_, tie=None, length=1.0):
    """A ponytail from the back of the skull, curving down over the nape (rigid with the head, the lower part with the neck)."""
    h = fc.hs; ec = fc.ec; E = lambda y, z: (ec + F([0, y, z]) * h).astype(F)
    pts = [E(0.06, -0.155), E(0.0, -0.198), E(-0.08 * length, -0.214), E(-0.15 * length, -0.212), E(-0.22 * length, -0.198)]
    bones = ['Head', 'Head', 'Neck', 'Neck']
    for i in range(len(pts) - 1):
        sc.solids.append(A.Solid(lambda P, a=pts[i], b=pts[i + 1], r1=radii[i] * h, r2=radii[i + 1] * h: S.roundcone(P, a, b, r1, r2), mat_, bones[i], 'head', 0.012 if i == 0 else 0.006))
    if tie:
        c = pts[0] + (pts[1] - pts[0]) * 0.55; ax = (pts[1] - pts[0]) / np.linalg.norm(pts[1] - pts[0])
        sc.solids.append(A.Solid(lambda P, c=c, R=S.frame(ax): S.torus(P, c, radii[1] * h * 1.02, 0.0035 * h, R), tie, 'Head', 'head', 0.001))


# heads ---------------------------------------------------------------
def _titan_head(sc, J, p, fc):
    h = fc.hs
    sc.shells.append(A.Shell('HeroHair', 0.0028 * h, hairline(fc, 0.062, 0.65), 0.002, grooves=None))


def _granite_head(sc, J, p, fc):
    vor = S.Voronoi3(12, fc.ec - 0.3, fc.ec + 0.3, 0.032 * fc.hs); nz = S.Noise3(6, 0.02)
    def rock(P):
        _, edge, hsh = vor(P); return S.smoothstep(0.003, 0.0, edge) * 0.0032 - 0.0012 * (nz(P) - 0.5) - 0.0008 * hsh
    sc.detail = rock


def _vex_head(sc, J, p, fc):
    pass


def _ember_head(sc, J, p, fc):
    h = fc.hs; E = lambda x, y, z: (fc.ec + F([x, y, z]) * h).astype(F)
    sc.shells.append(A.Shell('HeroHair', 0.0085 * h, hairline(fc, 0.05, 0.75), 0.005, grooves=strands(h, 0.0065, 0.0007, axis=0)))
    for s in (1, -1):
        pts = [E(s * 0.036, 0.062, 0.0), E(s * 0.056, 0.115, -0.04), E(s * 0.07, 0.14, -0.1), E(s * 0.066, 0.13, -0.165), E(s * 0.058, 0.105, -0.205)]
        rad = [0.0135 * h, 0.012 * h, 0.0095 * h, 0.006 * h, 0.0009]
        sc.solids += horn_chain(pts, rad, 'HeroHorn')
    ponytail(sc, J, fc, [0.02, 0.019, 0.016, 0.012, 0.002], 'HeroHair', tie='HeroTrim')


def _rime_head(sc, J, p, fc):
    h = fc.hs; E = lambda x, y, z: (fc.ec + F([x, y, z]) * h).astype(F)
    sc.shells.append(A.Shell('HeroHair', 0.011 * h, hairline(fc, 0.045, 0.8), 0.006, grooves=strands(h, 0.0075, 0.0009, axis=0)))
    for i, a in enumerate(np.linspace(-1.05, 1.05, 7)):   # crown of ice spikes around the brow
        base = E(0.068 * np.sin(a), 0.085 - 0.012 * abs(a), 0.01 - 0.075 * (1 - np.cos(a)) - 0.02)
        ht = (0.075 if i == 3 else 0.05 if i in (2, 4) else 0.035) * h
        tip = base + F([0.25 * np.sin(a) * ht, ht, -0.15 * ht])
        sc.solids.append(A.Solid(crystal(base, tip, 0.0075 * h), 'HeroIce', 'Head', 'head', 0.002))
    ponytail(sc, J, fc, [0.03, 0.028, 0.024, 0.018, 0.003], 'HeroHair', tie='HeroIce', length=1.35)


# ------------------------------------------------------------------ registry
MAT_COMMON = {'HeroMouth': mat('#3E1418', rough=0.7), 'HeroTeeth': mat('#E6DFD0', rough=0.35), 'HeroGum': mat('#8C3B40', rough=0.5),
              'HeroTongue': mat('#A9474D', rough=0.5), 'HeroNail': mat('#C9A9A0', rough=0.4)}

HEROES = {
    'titan': {
        'prop': {'H': 1.16, 'shoulder': 1.5, 'torso': 1.08, 'hipW': 1.18, 'leg': 1.0, 'arm': 1.06, 'neck': 0.62, 'head': 0.97, 'hand': 1.12},
        'body': {'muscle': 1.6, 'abs': 1.0, 'chest': 1.38, 'chestD': 1.28, 'waist': 1.15, 'hips': 1.1, 'thigh': 1.4, 'calf': 1.35, 'arm': 1.5,
                 'delt': 1.55, 'trap': 1.9, 'neck': 1.55, 'wrist': 0.035, 'finger': 1.18, 'palm': 1.3},
        'face': {'brow': 1.8, 'jaw': 1.35, 'chinS': 1.3, 'cheek': 1.25, 'nose': 1.15, 'lips': 1.0, 'faceLen': 1.05, 'skull': [1.06, 0.95, 1.0],
                 'ears': 0.85, 'neck': 1.65, 'eyeSize': 0.93, 'iris': (0.3, 0.55, 0.12), 'brows': True, 'folds': 1.3},
        'gear_body': _titan_body, 'gear_head': _titan_head,
        'materials': {'HeroSkin': mat('#5C9A3C', rough=0.55), 'HeroArmour': mat('#3A4733', metal=0.55, rough=0.42), 'HeroTrim': mat('#7CFF4F', rough=0.4, glow=1.6),
                      'HeroSuit': mat('#2A2D31', rough=0.8), 'HeroBoot': mat('#1C1F1B', metal=0.2, rough=0.5), 'HeroBelt': mat('#23261F', metal=0.3, rough=0.5),
                      'HeroHair': mat('#141510', rough=0.75), 'HeroBrow': mat('#161711', rough=0.8), 'HeroNail': mat('#3F5A2E', rough=0.4)},
    },
    'granite': {
        'prop': {'H': 1.08, 'shoulder': 1.45, 'torso': 1.04, 'hipW': 1.18, 'leg': 0.95, 'arm': 1.0, 'neck': 0.5, 'head': 1.04, 'hand': 1.2},
        'body': {'muscle': 1.45, 'abs': 0.6, 'chest': 1.38, 'chestD': 1.32, 'waist': 1.28, 'hips': 1.18, 'thigh': 1.45, 'calf': 1.4, 'arm': 1.42,
                 'delt': 1.45, 'trap': 1.8, 'neck': 1.65, 'wrist': 0.036, 'finger': 1.35, 'palm': 1.4, 'vox': 0.0038},
        'face': {'brow': 2.3, 'jaw': 1.45, 'chinS': 1.4, 'cheek': 1.35, 'nose': 1.3, 'lips': 0.85, 'faceLen': 1.0, 'skull': [1.1, 0.9, 1.0],
                 'ears': 0.0, 'neck': 1.85, 'eyeSize': 0.88, 'folds': 0},
        'gear_body': _granite_body, 'gear_head': _granite_head, 'gear_hand': lambda sc, J, p, L: setattr(sc, 'detail', _granite_hand_detail(L)),
        'materials': {'HeroSkin': mat('#B4652C', rough=0.92), 'HeroSuit': mat('#2457AE', rough=0.7), 'HeroSuit2': mat('#15181E', rough=0.6),
                      'HeroBoot': mat('#15181E', metal=0.15, rough=0.55), 'HeroTrim': mat('#F2F4F8', rough=0.4), 'HeroNail': mat('#8F4E22', rough=0.9)},
    },
    'vex': {
        'prop': {'H': 1.07, 'shoulder': 1.1, 'torso': 1.0, 'hipW': 0.98, 'leg': 1.08, 'arm': 1.07, 'neck': 1.05, 'head': 1.0, 'hand': 1.05},
        'body': {'female': 1, 'bust': 0.72, 'muscle': 0.95, 'abs': 0.8, 'waist': 0.82, 'hips': 0.95, 'chest': 1.0, 'thigh': 0.95, 'calf': 0.95,
                 'arm': 0.9, 'delt': 1.0, 'trap': 0.9, 'neck': 0.9, 'wrist': 0.025, 'finger': 1.0, 'claws': True},
        'face': {'folds': 0, 'brow': 1.1, 'jaw': 0.95, 'chinS': 0.9, 'cheek': 1.2, 'nose': 0.35, 'lips': 0.6, 'faceLen': 1.08, 'skull': [0.95, 1.12, 1.05],
                 'ears': 0.0, 'mouthW': 1.45, 'fangs': 1, 'eyeSize': 1.3, 'eyeTilt': 0.45, 'neck': 0.95},
        'gear_body': _vex_body, 'gear_head': _vex_head,
        'materials': {'HeroSkin': mat('#0E0F14', rough=0.2), 'HeroTrim': mat('#F4F8FF', rough=0.3, glow=0.25), 'HeroClaw': mat('#E8ECF2', rough=0.3),
                      'HeroMouth': mat('#22060A', rough=0.6), 'HeroTongue': mat('#7A1E2A', rough=0.4)},
    },
    'ember': {
        'prop': {'H': 1.03, 'shoulder': 1.06, 'torso': 1.0, 'hipW': 1.0, 'leg': 1.06, 'arm': 1.0, 'neck': 1.0, 'head': 0.98, 'hand': 0.98},
        'body': {'female': 1, 'muscle': 0.7, 'abs': 0.55, 'waist': 0.86, 'hips': 1.05, 'bust': 1.0, 'chest': 0.95, 'thigh': 1.0, 'calf': 1.0,
                 'arm': 0.92, 'delt': 0.95, 'trap': 0.8, 'neck': 0.9, 'wrist': 0.025, 'finger': 0.95, 'palm': 0.95, 'claws': True},
        'face': {'brow': 0.9, 'jaw': 0.86, 'chinS': 0.88, 'cheek': 1.15, 'nose': 0.88, 'lips': 1.2, 'faceLen': 0.98, 'mouthW': 0.96,
                 'ears': 1.0, 'earPoint': 1.0, 'neck': 0.9, 'iris': (0.9, 0.5, 0.1), 'brows': True, 'folds': 0.7},
        'gear_body': _ember_body, 'gear_head': _ember_head,
        'materials': {'HeroSkin': mat('#A3302A', rough=0.5), 'HeroSuit': mat('#1E1416', rough=0.55), 'HeroBoot': mat('#160F0F', metal=0.1, rough=0.4),
                      'HeroArmour': mat('#2E1C1A', metal=0.35, rough=0.42), 'HeroTrim': mat('#FF6A1F', rough=0.4, glow=1.5), 'HeroBelt': mat('#2A1C18', rough=0.5),
                      'HeroHorn': mat('#1A1414', rough=0.32), 'HeroHair': mat('#130A0B', rough=0.45), 'HeroBrow': mat('#140809', rough=0.7), 'HeroClaw': mat('#1A0C0C', rough=0.3)},
    },
    'rime': {
        'prop': {'H': 1.1, 'shoulder': 1.08, 'torso': 1.03, 'hipW': 1.0, 'leg': 1.08, 'arm': 1.02, 'neck': 1.06, 'head': 0.98, 'hand': 1.0},
        'body': {'female': 1, 'muscle': 0.6, 'abs': 0.4, 'waist': 0.86, 'hips': 1.02, 'bust': 1.0, 'chest': 0.96, 'thigh': 0.98, 'calf': 0.98,
                 'arm': 0.9, 'delt': 0.9, 'trap': 0.75, 'neck': 0.9, 'wrist': 0.025, 'finger': 1.0},
        'face': {'brow': 0.8, 'jaw': 0.85, 'chinS': 0.85, 'cheek': 1.2, 'nose': 0.92, 'lips': 1.05, 'faceLen': 1.0, 'ears': 1.0, 'earPoint': 0.3,
                 'neck': 0.92, 'iris': (0.55, 0.8, 0.95), 'brows': True, 'folds': 0.6},
        'gear_body': _rime_body, 'gear_head': _rime_head,
        'materials': {'HeroSkin': mat('#7FA9C9', rough=0.45), 'HeroSuit': mat('#D8E6F0', rough=0.45), 'HeroIce': mat('#9FD8F2', metal=0.1, rough=0.12, glow=0.18),
                      'HeroBoot': mat('#8FB2CC', metal=0.2, rough=0.35), 'HeroHair': mat('#E3F1FA', rough=0.3), 'HeroBrow': mat('#CFE6F4', rough=0.5)},
    },
}
for _h in HEROES.values():
    _h['materials'] = dict(MAT_COMMON, **_h['materials'])
    _h['body']['scale'] = _h['prop']['H']


def _granite_hand_detail(L):
    vor = S.Voronoi3(13 if L == 'Left' else 14, [-1, 0.5, -0.5], [1, 1.6, 0.6], 0.03); nz = S.Noise3(7, 0.015)
    return lambda P: S.smoothstep(0.0028, 0.0, vor(P)[1]) * 0.0022 - 0.0008 * (nz(P) - 0.5)


def proportions(spec):
    pr = spec['prop']; H = pr.get('H', 1.0)
    head = {'Jaw', 'Eye', 'OrbicularisBottom', 'OrbicularisTop', 'PonytailRoot', 'Ponytail1', 'Ponytail2', 'Ponytail3'}
    def f(name, T):
        b = name.replace('Left', '').replace('Right', '')
        if b in ('Leg', 'Foot'):
            k = pr.get('leg', 1)
        elif b == 'ToeBase':
            k = pr.get('foot', 1)
        elif b in ('UpLeg', 'Buttock'):
            k = pr.get('hipW', 1)
        elif b in ('Spine', 'Spine1', 'Spine2', 'Breast', 'Neck', 'Shoulder'):
            k = pr.get('torso', 1)
        elif b == 'Head':
            k = pr.get('neck', 1)
        elif b == 'Arm':
            k = pr.get('shoulder', 1)
        elif b in ('ForeArm', 'Hand'):
            k = pr.get('arm', 1)
        elif b.startswith('Hand'):
            k = pr.get('hand', 1)
        elif b in head:
            k = pr.get('head', 1)
        else:
            k = 1.0
        return H * k
    return f


def vertex_colors(spec, part, V, vlab, fc=None):
    """Albedo multipliers per vertex: lips, nostrils, brows, lid creases on the head; 1 elsewhere."""
    C = np.ones((len(V), 3), F)
    if part != 'head' or fc is None:
        return C
    h = fc.hs; q = (V - fc.ec) / h; m = (fc.mouth - fc.ec) / h; mw = fc.mw / h
    lips = np.exp(-(q[:, 0] / (mw * 1.02)) ** 6) * np.exp(-((q[:, 1] - m[1]) / 0.0105) ** 2) * S.smoothstep(m[2] - 0.016, m[2] - 0.006, q[:, 2])
    lipcol = np.asarray(spec.get('lipTint', (0.78, 0.5, 0.52)), F)
    C = C * (1 - lips[:, None] * (1 - lipcol))
    for s in (1, -1):
        nos = np.exp(-np.sum((q - F([s * 0.0072, -0.0545, 0.02])) ** 2, 1) / 0.004 ** 2)
        C = C * (1 - 0.6 * nos[:, None])
        e = (fc.eL if s > 0 else fc.eR - 0) - fc.ec; e = e / h
        crease = np.exp(-np.sum((q - (e + F([0, 0.012, 0.004]))) ** 2, 1) / 0.006 ** 2)
        C = C * (1 - 0.18 * crease[:, None])
    skin = np.array([str(x) == 'HeroSkin' for x in vlab])
    return np.where(skin[:, None], C, 1.0).astype(F)
