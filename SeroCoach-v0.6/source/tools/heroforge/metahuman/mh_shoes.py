# Low-top training sneakers + ankle socks for a mentor, built on the CURRENT body (<export>/built/body.fbx, cmd/expmesh.py), replacing
# the shoe part of mh_clothes.py (blob upper, rods floating as laces, torn socks). Modelled like a game-character trainer:
#   upper     the foot volume inflated ~5 mm, voxel-remeshed (toes merged), toe box lengthened / rounded, toe spring, cut along a
#             real collar line (high at the heel, low under the ankle bones, open throat at the front); panels by plane cuts so
#             their edges are clean: rubber mudguard, teal heel counter, teal side stripe, grey eyestay
#   collar    padded roll along the cut edge;  tongue  padded, rising above the throat
#   laces     six eyelet rows on the eyestay, straight bars + criss-cross runs that follow the surface, bow with two loops + tails
#   sole      white midsole (heel 32 / forefoot 24 mm, flared, toe spring) on a grey gum outsole
#   socks     ankle socks from the body surface, cuff 2.5 cm above the collar
# Everything is skinned to the body skeleton (weights from the nearest skin) and written as <export>/clothes/<id>_sportswear.fbx
# (the file mh_update_look.py / dress2 import into Unreal and mh_glb.py adds to the app GLB), plus a Blender preview sheet.
#   blender -b -P mh_shoes.py -- <id>
import bpy, bmesh, sys, os, math
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
MID = args[0] if args else 'nova'
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
OUT = ROOT + 'clothes/'; os.makedirs(OUT, exist_ok=True)
# slot: sRGB hex, roughness (same names as the Unreal MI_<slot> instances, mh_outfit_mats.py, and mh_glb.py FABRIC)
COL = {'ShoeUpper': ('E8E9E3', 0.75), 'ShoeRubber': ('DCDDD6', 0.5), 'HeelTab': ('287E80', 0.45), 'Accent': ('3FB3AF', 0.4),
       'Eyestay': ('B9BEB9', 0.6), 'Collar': ('287E80', 0.8), 'Tongue': ('E8E9E3', 0.8), 'Sole': ('F2F2EE', 0.6),
       'Outsole': ('5E6361', 0.85), 'Lace': ('F4F4F0', 0.7), 'Eyelet': ('8E9494', 0.35), 'Sock': ('D3D6D6', 0.9)}
COL.update({'Boot': ('2B2522', 0.55), 'BootSole': ('1C1A19', 0.8)})
import json as _json
COL.update({k: tuple(v) for k, v in _json.loads(os.environ.get('SERO_SHOE_COLORS', '{}')).items()})   # per-mentor palette (e.g. HALE's grey utility shoes)
BOOT = os.environ.get('SERO_SHOE_STYLE', 'trainer') == 'boot'   # ankle boots (KADE): leather shaft over the ankle, flat 15 mm heel, no laces
OFF_UP = 0.005          # upper surface off the skin (m)
UP_T = 0.0025           # upper wall thickness


def log(*a): print('[shoes]', *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.fbx(filepath=ROOT + 'built/body.fbx')
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
for o in [o for o in bpy.data.objects if o.type == 'MESH' and '_LOD' in o.name and not o.name.endswith('LOD0')]: bpy.data.objects.remove(o)
body = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
J = lambda b: arm.matrix_world @ arm.data.bones[b].head_local
Wb = body.matrix_world
V = np.array([Wb @ v.co for v in body.data.vertices])
body_tree = BVHTree.FromPolygons([Vector(p) for p in V], [list(p.vertices) for p in body.data.polygons])
log('body', body.name, len(V), 'verts; foot_l', tuple(round(x, 3) for x in J('foot_l')))


def mat(slot):
    m = bpy.data.materials.get(slot)
    if m: return m
    m = bpy.data.materials.new(slot); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
    hx, r = COL[slot]; b.inputs['Base Color'].default_value = tuple((int(hx[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)) + (1,)
    b.inputs['Roughness'].default_value = r
    if slot == 'Eyelet': b.inputs['Metallic'].default_value = 0.8
    return m


def new_obj(nm, bm, mats):
    me = bpy.data.meshes.new(nm); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(nm, me); sc.collection.objects.link(o)
    for s in mats: me.materials.append(mat(s))
    for p in me.polygons: p.use_smooth = True
    return o


def apply_mods(o):
    bpy.context.view_layer.objects.active = o
    for m in list(o.modifiers): bpy.ops.object.modifier_apply(modifier=m.name)


def tube(nm, pts, r, slot, closed=False):
    """a round cord through world points (curve with bevel, converted to a mesh)"""
    cu = bpy.data.curves.new(nm, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = r; cu.bevel_resolution = 3; cu.use_fill_caps = True
    sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1); sp.use_cyclic_u = closed
    for i, p in enumerate(pts): sp.points[i].co = (p[0], p[1], p[2], 1)
    o = bpy.data.objects.new(nm, cu); sc.collection.objects.link(o); cu.materials.append(mat(slot))
    for x in bpy.context.selected_objects: x.select_set(False)
    o.select_set(True); bpy.context.view_layer.objects.active = o; bpy.ops.object.convert(target='MESH'); o.select_set(False)
    for p in o.data.polygons: p.use_smooth = True
    return o


def chaikin(P, n=3, closed=True):
    for _ in range(n):
        Q = []
        m = len(P) if closed else len(P) - 1
        for i in range(m):
            a, b = P[i], P[(i + 1) % len(P)]; Q += [a * 0.75 + b * 0.25, a * 0.25 + b * 0.75]
        P = Q if closed else [P[0]] + Q + [P[-1]]
    return P


def convex_hull(P):
    P = sorted(map(tuple, P)); cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in P:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0: lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0: up.pop()
        up.append(p)
    return np.array(lo[:-1] + up[:-1])


def resample(P, n):   # closed polyline -> n points evenly spaced by arc length
    P = np.array(P); seg = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1); s = np.concatenate([[0], np.cumsum(seg)])
    t = np.linspace(0, s[-1], n, endpoint=False); out = []
    for x in t:
        i = min(np.searchsorted(s, x, side='right') - 1, len(P) - 1); f = (x - s[i]) / max(seg[i], 1e-9)
        out.append(P[i] * (1 - f) + P[(i + 1) % len(P)] * f)
    return np.array(out)


parts = []
Z = Vector((0, 0, 1))


def sup(c, n):   # signed superellipse term
    return math.copysign(abs(c) ** (2.0 / n), c)


for side, sx in (('l', 1), ('r', -1)):
    ank, ball = J('foot_' + side), J('ball_' + side)
    F = V[(np.sign(V[:, 0]) == sx) & (np.abs(V[:, 0]) > 0.03) & (V[:, 2] < 0.16)]
    # foot frame: a = heel -> toe (the foot points out a little), b = lateral, s = distance from the heel along a
    a2 = np.array([ball.x - ank.x, ball.y - ank.y]); a2 /= np.linalg.norm(a2)
    Fl = F[F[:, 2] < 0.03]; heel2 = Fl[np.argmin(Fl[:, :2] @ a2), :2]
    a = Vector((a2[0], a2[1], 0)); b = Vector((-a2[1], a2[0], 0))
    if b.x * sx < 0: b = -b
    S = (F[:, :2] - heel2) @ a2; Bq = (F[:, :2] - heel2) @ np.array([b.x, b.y])
    L = S[F[:, 2] < 0.03].max()
    H0 = Vector((heel2[0], heel2[1], 0))
    W3 = lambda s, d, z: H0 + a * s + b * d + Z * z
    log(side, 'foot length %.3f' % L)
    t_of = lambda s: s / L
    spring = lambda s: 0.010 * max(0.0, (s - 0.70 * L) / (0.30 * L + 0.012)) ** 2   # toe spring lift
    zsole = lambda s: float(np.interp(s / L, [-0.05, 0.25, 0.70, 1.1], [0.027, 0.026, 0.019, 0.015] if not BOOT else [0.019, 0.018, 0.012, 0.011]))   # midsole top edge
    # collar line (heel cup high, under the ankle bones low) and the laced throat (a slot over the instep)
    zcol = lambda s: float(np.interp(s / L, [0.0, 0.10, 0.22, 0.30], [0.073, 0.069, 0.057, 0.055] if not BOOT else [0.128, 0.125, 0.122, 0.122]))
    T0, T1 = 0.28, 0.60                              # throat from the ankle front to the first eyelets
    tw = lambda s: float(np.interp(s / L, [T0, 0.40, T1], [0.020, 0.013, 0.004]))   # half width of the slot

    # ---- stations: cross-section of the foot every 2.5 mm -> superellipse (flat bottom, rounded top), smoothed along the foot
    TIP = 0.0095 if not BOOT else 0.017   # toe allowance past the toes (a man's boot: longer, higher toe)
    st = np.concatenate([[-0.0045], np.arange(-0.002, L + TIP - 0.0015, 0.004), [L + TIP]]); NS = len(st)   # exact closed ends
    bc, w, zt = np.zeros(NS), np.zeros(NS), np.zeros(NS)
    for i, s in enumerate(st):
        cap = (0.105 if not BOOT else 0.16) if s / L < (0.36 if not BOOT else 0.42) else 0.2
        m = (np.abs(S - np.clip(s, 0.004, L - 0.004)) < 0.006) & (F[:, 2] < cap)
        if m.sum() < 5: m = np.abs(S - np.clip(s, 0.01, L - 0.01)) < 0.012
        bq = Bq[m]; bc[i] = (bq.max() + bq.min()) / 2; w[i] = (bq.max() - bq.min()) / 2 + (0.0045 if not BOOT else 0.008)
        zt[i] = min(F[m, 2].max(), cap) + (0.006 if not BOOT else 0.010)
    k = np.exp(-0.5 * (np.arange(-8, 9) / 3.0) ** 2); k /= k.sum()
    pad = lambda x: np.concatenate([[x[0]] * 8, x, [x[-1]] * 8])
    bc, w, zt = [np.convolve(pad(x), k, 'valid') for x in (bc, w, zt)]
    zt = np.maximum(zt, 0.036)                        # a trainer's toe box stays ~4 cm tall
    z0 = 0.004
    secs = []
    for i, s in enumerate(st):
        fw, fh = 1.0, 1.0
        if s < 0.03: f = math.sqrt(max(0.0, 1 - ((0.03 - s) / 0.0345) ** 2)); fw = max(0.0, f)            # rounded heel
        if s > L - 0.075:   # toe: narrows from the ball into a rounded tip, lower toward the end
            f = math.sqrt(max(0.0, 1 - ((s - (L - 0.075)) / (L + TIP - (L - 0.075))) ** 2)); fw = 0.30 + 0.70 * f; fh = 1.0
        if s > L - 0.025:   # rounded tip in side and top view (closes to a point at the end; welded below)
            g = math.sqrt(max(0.0, 1 - ((s - (L - 0.025)) / (L + TIP - (L - 0.025))) ** 2)); fw = min(fw, g); fh = g ** 0.7
        h = (zt[i] - z0) / 2 * fh; ztip = 0.018; zm = ztip + (z0 + (zt[i] - z0) / 2 - ztip) * fh if not BOOT else z0 + h   # boots: the tip shrinks from the top, its bottom stays on the sole
        secs.append((s, bc[i], w[i] * fw, zm, h))
    NT = 56
    bm = bmesh.new(); grid = []
    for (s, c, ww, zm, h) in secs:
        row = []
        for j in range(NT):
            th = 2 * math.pi * j / NT; n = 2.4 if math.cos(th) > 0 else 6.0     # top rounded, bottom flat
            d = c + ww * sup(math.sin(th), n); z = zm + h * sup(math.cos(th), n)
            p = W3(s, d, z); p.z += spring(s) * max(0.0, 1 - p.z / 0.07); row.append(bm.verts.new(p))
        grid.append(row)
    # panels follow the loft's own edge loops (stations along the foot x rows around the section): clean edges after subdivision
    def panel(i, j):
        s, th = (st[i] + st[i + 1]) / 2, 2 * math.pi * (j + 0.5) / NT
        deg = math.degrees(th); low = abs(deg - 180)            # 0 at the bottom centre, 180 at the top
        side_deg = deg if deg <= 180 else 360 - deg              # 0 top .. 180 bottom, either side
        if BOOT: return 0
        if s < 0.062: return 2                                                              # teal heel counter
        if s > 0.80 * L and side_deg > 112: return 1                                        # rubber toe bumper
        if s > 0.66 * L and side_deg > 128: return 1                                        # mudguard along the forefoot
        if 0.14 * L < s < 0.64 * L and 66 <= side_deg <= 76: return 3                      # side stripe (follows the shoe's height)
        if (T0 - 0.03) * L < s < (T1 + 0.05) * L and side_deg < 48: return 4               # eyestay
        return 0
    for i in range(NS - 1):
        for j in range(NT):
            f = bm.faces.new((grid[i][j], grid[i][(j + 1) % NT], grid[i + 1][(j + 1) % NT], grid[i + 1][j])); f.material_index = panel(i, j)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0012)    # the end sections shrink to nothing: weld them shut
    bmesh.ops.dissolve_degenerate(bm, dist=0.0002, edges=bm.edges[:])
    bm.normal_update()
    sloc = lambda p: (Vector((p.x, p.y, 0)) - H0).dot(a)
    dloc = lambda p, s: (Vector((p.x, p.y, 0)) - H0).dot(b) - float(np.interp(s, st, bc))
    def opening(p):
        s = sloc(p)
        if p.z > zcol(s) and s / L < (T0 + 0.02 if not BOOT else 0.45): return True   # collar
        if BOOT: return False
        if T0 - 0.03 <= s / L <= T1 and abs(dloc(p, s)) < tw(s) and p.z > 0.035: return True   # throat slot
        return False
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if opening(f.calc_center_median())], context='FACES')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    nb = {}
    for e in bm.edges:
        if e.is_boundary:
            p, q = e.verts; nb.setdefault(p, []).append(q); nb.setdefault(q, []).append(p)
    free = [v for v, n in nb.items() if len(n) == 2]
    for _ in range(30):
        new = {v: v.co * 0.5 + (nb[v][0].co + nb[v][1].co) * 0.25 for v in free}
        for v, c in new.items(): v.co = c
    # the opening's rim as one loop (for the padded collar)
    loop, used = [], set()
    if nb:
        v0 = max(nb, key=lambda v: v.co.z); loop = [v0]; used.add(v0); prev, cur = None, v0
        while True:
            nx = [q for q in nb[cur] if q is not prev and q not in used]
            if not nx: break
            prev, cur = cur, nx[0]; loop.append(cur); used.add(cur)
    rim = [(v.co.copy(), sloc(v.co)) for v in loop]
    up = new_obj('ShoeUpper_' + side, bm, ['ShoeUpper', 'ShoeRubber', 'HeelTab', 'Accent', 'Eyestay'] if not BOOT else ['Boot'])
    for p_, f in zip(up.data.polygons, range(len(up.data.polygons))): p_.use_smooth = True
    sd = up.modifiers.new('sd', 'SUBSURF'); sd.levels = 2
    so = up.modifiers.new('thick', 'SOLIDIFY'); so.thickness = UP_T; so.offset = -1.0; so.use_rim = True; so.use_even_offset = True
    apply_mods(up)
    # the loft's normals point outward (verts ordered around the section): check and flip the shell if needed
    if sum((p.center - (H0 + a * L / 2 + Z * 0.03)).dot(p.normal) for p in up.data.polygons) < 0:
        bm2 = bmesh.new(); bm2.from_mesh(up.data); bmesh.ops.reverse_faces(bm2, faces=bm2.faces[:]); bm2.to_mesh(up.data); bm2.free()

    def top_pt(s, d, lift):   # the upper's (uncut) top surface above lateral offset d at station s
        c, ww, zm, h = [float(np.interp(s, st, [x[k_] for x in secs])) for k_ in (1, 2, 3, 4)]
        q = min(1.0, abs(d) / ww); z = zm + h * (1 - q ** 2.4) ** (1 / 2.4)
        p = W3(s, c + d, z + lift); p.z += spring(s) * max(0.0, 1 - p.z / 0.07); return p

    # ---- collar: padded roll along the rim (thick around the ankle, thin piping along the throat)
    if len(rim) > 20:
        cu = bpy.data.curves.new('Collar_' + side, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = 1.0; cu.bevel_resolution = 3
        sp = cu.splines.new('POLY'); sp.points.add(len(rim) - 1); sp.use_cyclic_u = True
        for i, (p, s) in enumerate(rim):
            sp.points[i].co = (p.x, p.y, p.z, 1)
            sp.points[i].radius = float(np.interp(s / L, [T0 - 0.04, T0 + 0.04], [0.0040, 0.0016])) if not BOOT else 0.0028
        o = bpy.data.objects.new('Collar_' + side, cu); sc.collection.objects.link(o); cu.materials.append(mat('Collar' if not BOOT else 'Boot'))
        for x in bpy.context.selected_objects: x.select_set(False)
        o.select_set(True); bpy.context.view_layer.objects.active = o; bpy.ops.object.convert(target='MESH'); o.select_set(False)
        for p_ in o.data.polygons: p_.use_smooth = True
        parts.append(o)

    if not BOOT:   # trainers only
        # ---- tongue: under the slot (2 mm below the upper's surface), its top rising 2.4 cm above the collar, leaning on the shin
        bm = bmesh.new(); rows = []
        tv = np.linspace((T0 - 0.02) * L, (T1 + 0.04) * L, 16)
        for s in tv[::-1]:
            rows.append([top_pt(s, d, -0.0015) for d in np.linspace(-1, 1, 9) * (tw(s) + 0.008)])
        s0 = tv[0]; base = rows[-1]
        for k_ in range(1, 6):   # rise: up and slightly back over the ankle front
            rows.append([p + Z * (0.0042 * k_) - a * (0.0016 * k_) for p in base])
        grid = [[bm.verts.new(p) for p in r] for r in rows]
        for i in range(len(grid) - 1):
            for j in range(len(grid[0]) - 1): bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
        tg = new_obj('Tongue_' + side, bm, ['Tongue'])
        s_ = tg.modifiers.new('t', 'SOLIDIFY'); s_.thickness = 0.004; s_.offset = 0.0; s_.use_even_offset = True
        d_ = tg.modifiers.new('s', 'SUBSURF'); d_.levels = 2
        apply_mods(tg); parts.append(tg)

        # ---- eyelets on the slot edges, laces: straight bars + criss-cross, a bow with two loops and tails
        ER = [s / 1.0 for s in np.linspace((T0 + 0.05) * L, (T1 - 0.01) * L, 6)]
        for i, s in enumerate(ER):
            for sg_ in (-1, 1):
                p = top_pt(s, sg_ * (tw(s) + 0.005), 0.0006)
                bpy.ops.mesh.primitive_torus_add(major_radius=0.0024, minor_radius=0.0008, major_segments=16, minor_segments=6, location=p)
                t = bpy.context.active_object; t.name = 'Eyelet_%s%d%d' % (side, i, sg_ > 0)
                nrm = (top_pt(s, sg_ * (tw(s) + 0.005), 0.001) - top_pt(s, sg_ * (tw(s) + 0.0035), 0.0)).normalized()
                nrm = (Z * 0.8 + b * (0.3 * sg_)).normalized()
                t.rotation_euler = nrm.to_track_quat('Z', 'Y').to_euler(); t.data.materials.append(mat('Eyelet')); parts.append(t)

        def run(s_a, d_a, s_b, d_b, lift, n=11):
            return [top_pt(s_a + (s_b - s_a) * u, d_a + (d_b - d_a) * u, lift + 0.0012 * math.sin(math.pi * u)) for u in np.linspace(0, 1, n)]
        ci = 0
        for i, s in enumerate(ER):
            e = tw(s) + 0.005; parts.append(tube('Lace_%s%d' % (side, ci), run(s, -e, s, e, 0.0022), 0.0016, 'Lace')); ci += 1
        for i in range(len(ER) - 1):
            sa, sb = ER[i], ER[i + 1]
            parts.append(tube('Lace_%s%d' % (side, ci), run(sa, tw(sa) + 0.005, sb, -(tw(sb) + 0.005), 0.0010, 9), 0.0015, 'Lace')); ci += 1
        s = ER[0]; k0 = top_pt(s, 0, 0.0045)
        for sg_ in (-1, 1):
            loop = [k0 + b * (sg_ * 0.017 * math.sin(u)) + Z * (0.003 * math.sin(2 * u)) + a * (0.008 * math.sin(u) * math.cos(u) * sg_)
                    for u in np.linspace(0, math.pi, 16)]
            parts.append(tube('Lace_%sbow%d' % (side, sg_ > 0), loop, 0.0016, 'Lace'))
            tail = [k0 + b * (sg_ * (0.004 + 0.008 * u)) + a * (0.020 * u) - Z * (0.016 * u * u) for u in np.linspace(0, 1, 9)]
            parts.append(tube('Lace_%stail%d' % (side, sg_ > 0), tail, 0.0016, 'Lace'))

    # ---- sole: midsole hugging the upper's base (flared sidewall, toe spring) + grey gum outsole
    outline_l, outline_r = [], []
    for (s, c, ww, zm, h) in secs:
        zs = zsole(s); q = (zm - zs) / h
        e = ww * (1 - min(1.0, abs(q)) ** 6.0) ** (1 / 6.0) if abs(q) < 1 else ww * 0.2
        outline_l.append(np.array(tuple(W3(s, c + e, 0))[:2])); outline_r.append(np.array(tuple(W3(s, c - e, 0))[:2]))
    ring = np.array(outline_l + outline_r[::-1])
    ring = resample(chaikin([p for p in ring], 2), 120)
    sring = np.array([(Vector((p[0], p[1], 0)) - H0).dot(a) for p in ring])
    c2 = ring.mean(0); nrm2 = []
    for i in range(len(ring)):
        t = ring[(i + 1) % len(ring)] - ring[i - 1]; n = np.array([t[1], -t[0]]); n /= np.linalg.norm(n) + 1e-9
        if np.dot(n, ring[i] - c2) < 0: n = -n
        nrm2.append(n)
    nrm2 = np.array(nrm2)
    def solebody(nm, slot, levels):
        bm = bmesh.new(); R = []
        for z_of, off in levels:
            R.append([bm.verts.new((p[0] + n[0] * off, p[1] + n[1] * off, z_of(s) + spring(s) * max(0.0, 1 - z_of(s) / 0.07)))
                      for p, n, s in zip(ring, nrm2, sring)])
        for r0, r1 in zip(R[:-1], R[1:]):
            for i in range(len(ring)): bm.faces.new((r0[i], r0[(i + 1) % len(ring)], r1[(i + 1) % len(ring)], r1[i]))
        bot = bm.faces.new(R[0][::-1]); top = bm.faces.new(R[-1])
        bmesh.ops.triangulate(bm, faces=[bot, top])
        o = new_obj(nm, bm, [slot])
        bv = o.modifiers.new('b', 'BEVEL'); bv.width = 0.0015; bv.segments = 2; bv.limit_method = 'ANGLE'
        apply_mods(o); return o
    mid = solebody('Sole_' + side, 'Sole' if not BOOT else 'BootSole', [(lambda s: -0.0072, 0.0040), (lambda s: -0.004, 0.0052), (lambda s: zsole(s) - 0.008, 0.0044),
                                            (lambda s: zsole(s) - 0.0015, 0.0030), (lambda s: zsole(s), 0.0008)])
    outs = solebody('Sole_out_' + side, 'Outsole' if not BOOT else 'BootSole', [(lambda s: -0.0125, 0.0022), (lambda s: -0.0070, 0.0033)])
    parts += [up, mid, outs]

    if not BOOT:   # trainers only
        # ---- sock: the skin from the foot to 2.2 cm above the heel collar, 1.6 mm off, 1 mm thick
        zcut = zcol(0) + 0.022; c0 = W3(L / 2, 0, 0.04)
        bm = bmesh.new(); bm.from_mesh(body.data); bm.transform(Wb)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if not all(np.sign(v.co.x) == sx and abs(v.co.x) > 0.03 and v.co.z < zcut + 0.02 for v in f.verts)], context='FACES')
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, zcut), plane_no=(0, 0, 1), clear_outer=True)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0002)
        bm.normal_update(); sg = 1.0 if sum((v.co - c0).dot(v.normal) for v in bm.verts) > 0 else -1.0
        for v in bm.verts: v.co += v.normal * sg * 0.0016
        sk = new_obj('Socks_' + side, bm, ['Sock'])
        s_ = sk.modifiers.new('t', 'SOLIDIFY'); s_.thickness = 0.001; s_.offset = -sg; apply_mods(sk)
        parts.append(sk)
    log(side, 'rim verts', len(rim), 'upper verts', len(up.data.vertices))


# ---- skin everything to the body skeleton (weights of the nearest skin), parent to the armature
for o in parts:
    for g in body.vertex_groups: o.vertex_groups.new(name=g.name)
    dt = o.modifiers.new('w', 'DATA_TRANSFER'); dt.object = body; dt.use_vert_data = True; dt.data_types_verts = {'VGROUP_WEIGHTS'}
    dt.vert_mapping = 'POLYINTERP_NEAREST'
    bpy.context.view_layer.objects.active = o; bpy.ops.object.modifier_apply(modifier='w')
    mw = o.matrix_world.copy(); o.parent = arm; o.matrix_world = mw
    a = o.modifiers.new('Armature', 'ARMATURE'); a.object = arm
bpy.ops.wm.save_as_mainfile(filepath=OUT + '%s_shoes.blend' % MID)

# ---- FBX for Unreal (skeletal mesh on the body skeleton) / mh_glb.py
for o in bpy.data.objects: o.select_set(False)
for o in parts: o.select_set(True)
arm.select_set(True); bpy.context.view_layer.objects.active = arm
FBX = OUT + ('%s_boots.fbx' if BOOT else '%s_sportswear.fbx') % MID   # boots are merged into the outfit FBX by mh_robe.py
bpy.ops.export_scene.fbx(filepath=FBX, use_selection=True, object_types={'ARMATURE', 'MESH'}, add_leaf_bones=False,
                         use_armature_deform_only=False, bake_anim=False, mesh_smooth_type='FACE', axis_forward='-Y', axis_up='Z', global_scale=1.0,
                         apply_unit_scale=True)
log('exported', len(parts), 'parts ->', FBX)
_cf = OUT + '%s_slot_colors.json' % MID; _cur = _json.load(open(_cf)) if os.path.exists(_cf) else {}
_used = {m.name.split('.')[0] for o in parts if o.type == 'MESH' for m in o.data.materials if m}
_cur.update({k: list(v) for k, v in COL.items() if k in _used}); _json.dump(_cur, open(_cf, 'w'), indent=1)   # read by mh_outfit_mats.py / mh_glb.py

# ---- preview sheet: feet close-up from four sides (Eevee), skin in a plain tone
bm_ = bpy.data.materials.new('Skin'); bm_.use_nodes = True; bm_.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.62, 0.42, 0.33, 1)
body.data.materials.clear(); body.data.materials.append(bm_)
sc.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
sc.render.resolution_x, sc.render.resolution_y = 900, 700; sc.render.film_transparent = False
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (0.16, 0.17, 0.19, 1)
w.node_tree.nodes['Background'].inputs[1].default_value = 0.8
for nm, rot, e in (('key', (0.9, 0.2, 0.6), 4.0), ('fill', (1.1, 0, -2.2), 1.5), ('rim', (0.6, 0, 3.0), 2.5)):
    l = bpy.data.lights.new(nm, 'SUN'); l.energy = e; lo = bpy.data.objects.new(nm, l); lo.rotation_euler = rot; sc.collection.objects.link(lo)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam; cam.data.lens = 60
tgt = Vector((0, -0.05, 0.05))
for nm, az, el, dist in (('front', -90, 18, 0.95), ('side', 0, 12, 0.85), ('q34', -40, 28, 0.85), ('back', 90, 15, 0.95)):
    a, e = math.radians(az), math.radians(el)
    cam.location = tgt + Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e))) * dist
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = OUT + ('boots_%s.png' if BOOT else 'shoes_%s.png') % nm
    bpy.ops.render.render(write_still=True)
log('preview rendered')
