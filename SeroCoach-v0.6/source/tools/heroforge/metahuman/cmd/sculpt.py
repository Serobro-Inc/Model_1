# mh_server command: sculpts NOVA's face by moving the MetaHuman Creator face landmarks (the Creator's own sculpt handles: the face
# model solves a plausible face around them). Starts from the saved original coefficients each time, so runs don't accumulate.
# Sculpt = game-heroine proportions, kept realistic: larger almond eyes with a positive canthal tilt, lifted brow tails, narrower
# upturned nose, higher cheekbones with a soft hollow under them, slimmer V jaw, smaller chin / shorter lower third, fuller lips.
# Strength from Saved/sculpt.json {"k": 1.0, "tag": "v1"}. (Unreal's Python has no numpy: plain lists.)
import json, os, math
cfg = json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'sculpt.json')))
k = cfg.get('k', 1.0); S = cfg.get('scale', {})   # per-feature multipliers, e.g. {"eyes": 1.5, "jaw": 0.5}
mh.set_face_model_coefficients(NOVA, json.load(open(SCULPT + 'coefficients_orig.json')))
L = lm(); D = [[0.0, 0.0, 0.0] for _ in L]
sgn = lambda v: (v > 0) - (v < 0)


def add(i, d, f=1.0):
    for a in range(3): D[i][a] += d[a] * f


def mv(i, dx=0.0, dy=0.0, dz=0.0, mirror=None, f=1.0):
    """move landmark i (cm, dx outward from the face centreline); mirror = its left/right twin"""
    for j in (i, mirror):
        if j is not None: add(j, (dx * sgn(L[j][0]), dy, dz), f)


def narrow(i, s, f=1.0): D[i][0] -= L[i][0] * s * f


fe, fb, fn, fc, fj, fl = (S.get(n, 1.0) for n in ('eyes', 'brows', 'nose', 'cheeks', 'jaw', 'lips'))
# eyes: scale about each eye centre (+7 %), outer corner up, inner corner a touch down
for idx in ((33, 22, 44, 52, 51, 53), (19, 18, 20, 36, 35, 37)):
    c = [sum(L[i][a] for i in idx) / len(idx) for a in range(3)]
    for i in idx: add(i, ((L[i][0] - c[0]) * 0.07, (L[i][1] - c[1]) * 0.02, (L[i][2] - c[2]) * 0.07), fe)
for o, inn in ((22, 33), (18, 19)): add(o, (0, 0, 0.18), fe); add(inn, (0, 0, -0.05), fe)
for i in (51, 35): add(i, (0, 0, 0.1), fe)
# brows: lifted tail and arch, inner brow stays
mv(78, 0.05, 0, 0.22, 25, f=fb); mv(10, 0, 0, 0.12, 26, f=fb); mv(0, 0.03, 0, 0.12, 27, f=fb)
# nose: narrower wings and sides, tip slightly up / smaller
for a, b, s in ((67, 45, 0.10), (70, 74, 0.07), (11, 17, 0.07)): narrow(a, s, fn); narrow(b, s, fn)
add(64, (0, -0.12, 0.12), fn); add(65, (0, -0.05, 0.08), fn); add(6, (0, -0.05, 0), fn)
# cheekbones up and out, a soft hollow under them
mv(58, 0.15, 0.1, 0.15, 41, f=fc); mv(66, 0.12, 0.12, 0.15, 23, f=fc); mv(2, -0.18, -0.15, 0, 29, f=fc)
# jaw: slimmer, V-tapered; chin smaller, lower third shorter
for a, b, s in ((80, 79, 0.06), (68, 46, 0.09), (63, 43, 0.08), (1, 28, 0.05), (3, 30, 0.10)): narrow(a, s, fj); narrow(b, s, fj)
for i in (68, 46): add(i, (0, 0, 0.3), fj)
add(62, (0, 0.1, 0.18), fj); add(8, (0, 0, 0.25), fj); add(15, (0, 0, 0.2), fj)
# lips: fuller (forward), defined bow, corners lifted slightly
add(50, (0, 0.12, 0.06), fl); add(47, (0, 0.06, 0.1), fl); add(31, (0, 0.06, 0.1), fl)
add(4, (0, 0.15, -0.03), fl); add(9, (0, 0.08, -0.05), fl); add(16, (0, 0.08, -0.05), fl)
add(48, (0, 0, 0.06), fl); add(32, (0, 0, 0.06), fl)
idx = [i for i in range(len(L)) if max(abs(v) for v in D[i]) > 1e-6]
mh.translate_face_landmarks(NOVA, idx, [unreal.Vector(D[i][0] * k, D[i][1] * k, D[i][2] * k) for i in idx])
mh.commit_face_state(NOVA)
L2 = lm(); sh = [math.dist(a, b) for a, b in zip(L, L2)]
print('moved %d landmarks: mean landmark shift %.3f cm, max %.3f' % (len(idx), sum(sh) / len(sh), max(sh)))
refresh()
DEFER = 20
