# Fitted sportswear built on a mentor's own body mesh (SEROBRO spec rev 4, NOVA wardrobe sheet): racerback sports top (grey-green,
# scoop neck, ~4 cm straps, 4 cm underbust band), high-waisted training shorts (turquoise, darker teal side panels, 8 cm waistband,
# 2 cm hem band), short light-grey socks and low trainers (off-white mesh upper, rubber toe cap, 22 mm sole, laces, teal heel tab).
# Garments are offset shells of the body surface (so they fit exactly), solidified, with knit / mesh / rubber materials, skinned to the
# body's skeleton by weight transfer. Renders a Cycles preview and saves the .blend + garment FBX for Unreal.
#   blender -b -P mh_clothes.py -- <id>
import bpy, bmesh, sys, os, math
import numpy as np
from mathutils import Vector, kdtree

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
MID = args[0] if args else 'nova'
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
SRC = ROOT + os.environ.get('SERO_GEOM', 'v3') + '/'   # full body / face meshes from mh_geom.py
# SERO_CUT=crop (NOVA, 2026-11-25: asked for a more revealing look): sports bra ending under the bust (4 cm band, bare midriff),
# low-rise fitted shorts ending high on the thigh. Written to clothes_crop/ so the previous set stays.
CROP = os.environ.get('SERO_CUT') == 'crop'
OUT = ROOT + ('clothes_crop/' if CROP else 'clothes/')
os.makedirs(OUT, exist_ok=True)
name = 'MH_' + MID.capitalize()
C = dict(top='626F67', shorts='49C9C5', panel='287E80', shoe='E4E6DE', rubber='D9DBD2', sole='EFEFEA', tab='287E80', sock='C9CCCC',
         lace='F2F2EE', accent='49C9C5')


def hexc(h, a=1.0): return tuple((int(h[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)) + (a,)
def log(*a): print('[clothes]', *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def imp(path):
    before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        if o.type == 'MESH' and '_LOD' in o.name and not o.name.split('_LOD')[-1].startswith('0'): bpy.data.objects.remove(o)
    return [o for o in bpy.data.objects if o not in before]


BUILT = os.environ.get('SERO_GEOM') == 'built'   # the current build (cmd/expmesh.py: built/body.fbx, face.fbx)
bobjs = imp(SRC + ('body.fbx' if BUILT else 'SKM_%s_BodyMesh.fbx' % name))
arm = next(o for o in bobjs if o.type == 'ARMATURE'); body = next(o for o in bobjs if o.type == 'MESH')
fobjs = imp(SRC + ('face.fbx' if BUILT else 'SKM_%s_FaceMesh.fbx' % name))
face = next((o for o in fobjs if o.type == 'MESH'), None)
J = lambda b: arm.matrix_world @ arm.data.bones[b].head_local
# garments are cut from a denser copy of the body (one simple subdivision): finer, cleaner hems; weights interpolate
dense = body.copy(); dense.data = body.data.copy(); dense.name = 'BodyDense'; sc.collection.objects.link(dense)
for m in list(dense.modifiers): dense.modifiers.remove(m)
sd = dense.modifiers.new('sd', 'SUBSURF'); sd.subdivision_type = 'SIMPLE'; sd.levels = 1
bpy.context.view_layer.objects.active = dense; bpy.ops.object.modifier_apply(modifier='sd')
src_body = body; body = dense
Mw = body.matrix_world
V = np.array([Mw @ v.co for v in body.data.vertices]); N = np.array([(Mw.to_3x3() @ v.normal).normalized() for v in body.data.vertices])
H = (arm.matrix_world @ arm.data.bones['head'].head_local).z / 0.87   # full height (the body mesh stops at the neck; head joint ~87 %)
log('body verts', len(V), 'height %.3f' % H)

# dominant bone per vertex (for region masks)
gname = {g.index: g.name for g in body.vertex_groups}
dom = []
for v in body.data.vertices:
    best = max(v.groups, key=lambda g: g.weight, default=None); dom.append(gname[best.group] if best else '')
dom = np.array(dom)


def chain(prefixes): return np.array([any(d.startswith(p) or (p == 'toe' and 'toe' in d) for p in prefixes) for d in dom])


torso = chain(['spine_0', 'clavicle_pec', 'clavicle_scap', 'spine_04_latissimus', 'pelvis', 'breast'])
arms = chain(['upperarm', 'lowerarm', 'hand', 'thumb', 'index', 'middle', 'ring', 'pinky', 'wrist'])
legs = chain(['thigh', 'calf', 'foot', 'ball', 'toe'])
z_neck = J('neck_01').z; z_sp5 = J('spine_05').z; z_sp4 = J('spine_04').z; z_sp3 = J('spine_03').z; z_sp2 = J('spine_02').z
z_pel = J('pelvis').z; z_knee = J('calf_l').z; z_hipj = J('thigh_l').z; z_ank = J('foot_l').z
front = V[:, 1] < (J('spine_03').y)   # MetaHuman faces -Y
# bust line: most forward points of the chest
chest = torso & (V[:, 2] > z_sp3) & (V[:, 2] < z_sp5)
z_bust = V[chest][np.argmin(V[chest][:, 1]), 2] if chest.any() else (z_sp4 + z_sp5) / 2
z_under = z_bust - 0.085
log('z neck %.3f bust %.3f underbust %.3f pelvis %.3f knee %.3f ankle %.3f' % (z_neck, z_bust, z_under, z_pel, z_knee, z_ank))

# ---- region masks
ax = np.abs(V[:, 0])
sh_x = abs(J('upperarm_l').x)
# top: torso from underbust band to a scoop neckline in front / higher at the back; straps over the shoulders; racerback
neck_front = z_neck - 0.07; neck_back = z_neck - 0.045
strap_c = sh_x * 0.52; strap_w = 0.04
EXT = 0.015   # masks reach 1.5 cm past each horizontal hem; shell() then cuts the hem exactly there with a plane (clean straight edge)
z_tank = z_sp2 + 0.05                                            # loose tank: hem just above the navel / shorts
BAND = 0.025
if CROP: z_tank, BAND = z_under - 0.005, 0.03                     # sports bra: firm 3 cm band just under the bust
top = (torso | chain(['clavicle'])) & (V[:, 2] > z_tank - EXT)
upper_lim = np.where(front, neck_front, neck_back)
body_part = top & (V[:, 2] < upper_lim + EXT)
strap = (torso | chain(['clavicle'])) & (V[:, 2] >= upper_lim) & (V[:, 2] < z_neck + 0.02) & (np.abs(ax - strap_c) < strap_w)
armhole = ax > np.interp(V[:, 2], [z_under, z_sp5, z_neck], [sh_x * 0.95, sh_x * 0.78, sh_x * 0.6])
racer = (~front) & (V[:, 2] > z_sp5 - 0.02) & (ax > np.interp(V[:, 2], [z_sp5 - 0.02, z_neck], [sh_x * 0.75, strap_c + strap_w]))
top_mask = (body_part & ~armhole & ~racer & ~arms) | (strap & ~arms)
# the tank's outline as one smooth level function (< 0 inside): scoop neckline (deeper in front), ~4 cm straps running from the
# front panel over the shoulders into the back panel, armholes curving from the strap's outer edge down to the side seam. One
# function -> one continuous edge: straps meet the neckline and armholes without notches.
y_sp3 = J('spine_03').y
S_IN, S_OUT = sh_x * 0.45, sh_x * 0.45 + 0.04                 # strap inner / outer edge (|x|): mid-shoulder, 4 cm wide
z_arm = z_under + 0.6 * (z_sp5 - z_under)                       # armpit height: the armhole bottom


def smin(a, b, k=0.012):   # smooth minimum (rounded corners where two edges meet)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1); return b * (1 - h) + a * h - k * h * (1 - h)


def smax(a, b, k=0.012): return -smin(-a, -b, k)


def top_level(P):
    x, z, fr = np.abs(P[:, 0]), P[:, 2], P[:, 1] < y_sp3
    t = np.clip(x / S_IN, 0, 1)
    neck = np.where(fr, neck_front - (0.055 if CROP else 0.035) + 0.035 * t ** 2, neck_back - 0.01 + 0.012 * t ** 2)   # U scoop
    f_neck = z - neck
    f_strap = smax(S_IN - x, x - S_OUT, 0.008)                 # < 0 inside the strap band
    f_up = smin(f_neck, f_strap * 4.0, 0.015)                   # above the neckline only outside the straps
    arm_x = S_OUT + (sh_x * 0.98 - S_OUT) * np.clip((z_arm + 0.08 - z) / 0.08, 0, 1) ** 0.6   # armhole curve
    f_arm = np.where(z > z_arm - 0.12, x - arm_x, x - sh_x * 0.98)
    return smax(smax(f_up, f_arm, 0.015), z_tank - z, 0.004)


if CROP:   # bandeau sports bra (2026-11-26): sweetheart top edge over the bust, low at the sides, a straight band at the back
    def top_level(P):
        x, z = np.abs(P[:, 0]), P[:, 2]
        t = np.clip(x / (sh_x * 0.95), 0, 1)
        top_f = z_bust + 0.05 - 0.025 * np.exp(-(x / 0.03) ** 2) - 0.06 * t ** 2
        top_b = np.full_like(z, z_under + 0.07)
        s_ = np.clip((P[:, 1] - (y_sp3 - 0.04)) / 0.08, 0, 1); s_ = s_ * s_ * (3 - 2 * s_)   # front -> back, smooth round the sides
        return smax(z - (top_f * (1 - s_) + top_b * s_), z_tank - z, 0.004)
top_lv = top_level(V)
_pr = (np.abs(V[:, 0]) > S_IN) & (np.abs(V[:, 0]) < S_OUT) & (V[:, 2] > z_under + 0.08) & (V[:, 2] < z_neck)
log('strap probe: n %d, level<0 %.2f, torso %.2f, clav/neck %.2f, arms %.2f, z %.3f..%.3f, S_IN %.3f S_OUT %.3f sh_x %.3f z_arm %.3f neck_front %.3f' % (
    _pr.sum(), (top_lv[_pr] < 0).mean(), torso[_pr].mean(), chain(['clavicle', 'neck'])[_pr].mean(), arms[_pr].mean(), V[_pr, 2].min(), V[_pr, 2].max(), S_IN, S_OUT, sh_x, z_arm, neck_front))
log('strap probe dominant bones', dict(zip(*np.unique(dom[_pr], return_counts=True))))
top_mask = (top_lv < 0.015) & (torso | chain(['clavicle', 'neck'])) & ~arms & (V[:, 2] < z_neck + 0.12)
band_mask = top_mask & (V[:, 2] < z_tank + BAND)                # hem band
# shorts: high waist (8 cm band above the navel line) to mid-thigh
z_waist_top = z_sp2 + 0.01; z_hem = z_hipj - 0.5 * (z_hipj - z_knee) * 0.62 - 0.03
WB = 0.08
if CROP: z_waist_top, z_hem, WB = z_sp2 - 0.03, z_hipj - 0.075, 0.05   # low rise, high on the thigh, 5 cm waistband
shorts_mask = (V[:, 2] < z_waist_top + EXT) & (V[:, 2] > z_hem - EXT) & (torso | legs) & ~arms
waistband = shorts_mask & (V[:, 2] > z_waist_top - WB)
hemband = shorts_mask & (V[:, 2] < z_hem + 0.02)
side_panel = shorts_mask & ~waistband & ~hemband & (np.abs(V[:, 0]) > np.interp(V[:, 2], [z_hem, z_pel], [0.10, 0.13])) & (np.abs(V[:, 1] - J('pelvis').y) < 0.07)
# feet / socks
foot = chain(['foot', 'ball', 'toe']) | (legs & (V[:, 2] < z_ank + 0.03))
sock_mask = legs & (V[:, 2] > z_ank - 0.01) & (V[:, 2] < z_ank + 0.075 + EXT)
log('masks: top %d band %d shorts %d side %d foot %d sock %d' % (top_mask.sum(), band_mask.sum(), shorts_mask.sum(), side_panel.sum(), foot.sum(), sock_mask.sum()))


_kd = []
NSIGN = [None]


def body_kd():
    if not _kd:
        t = kdtree.KDTree(len(V))
        for i, p in enumerate(V): t.insert(Vector(p), i)
        t.balance(); _kd.append(t)
    return _kd[0]


_bvh = []


def body_bvh():
    if not _bvh:
        from mathutils.bvhtree import BVHTree
        _bvh.append(BVHTree.FromPolygons([Vector(p) for p in V], [list(p.vertices) for p in body.data.polygons]))
    return _bvh[0]


def level_grad(level, p, h=0.002):
    f0 = level(np.array([p]))[0]
    gx = (level(np.array([p + Vector((h, 0, 0))]))[0] - f0) / h; gz = (level(np.array([p + Vector((0, 0, h))]))[0] - f0) / h
    gy = (level(np.array([p + Vector((0, h, 0))]))[0] - f0) / h
    return f0, Vector((gx, gy, gz))


def shell(nm, mask, offset, thick, mats, mat_of=None, subdiv=0, zcuts=(), fcut=None, level=None):
    """garment from the body faces whose vertices are all in mask, pushed out along the normals, solidified.
    zcuts: world heights where the faces are split by a horizontal plane (hems, colour bands); fcut(world centre) -> True drops a
    face after the split, so hems run exactly along those planes instead of stair-stepping along the body's faces.
    level(P (n,3) world) -> <0 inside: a smooth garment outline (neckline / straps / armholes); faces outside it are dropped and
    the remaining edge vertices are projected onto level = 0 on the body surface, so curved edges are clean curves too"""
    me = body.data; bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table()
    keep = set(f.index for f in bm.faces if sum(mask[v.index] for v in f.verts) * 2 > len(f.verts))
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context='FACES')
    loose = [v for v in bm.verts if not v.link_faces]; bmesh.ops.delete(bm, geom=loose, context='VERTS')
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.01)   # weld the body's UV-seam splits (cm units) so the shell is one piece
    Mw_ = body.matrix_world; Mi_ = Mw_.inverted(); up = (Mw_.to_3x3().transposed() @ Vector((0, 0, 1))).normalized()
    for z in zcuts:
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=Mi_ @ Vector((0, 0, z)), plane_no=up)
    if fcut or level:
        cut = fcut or (lambda p: False)
        lv = (lambda p: level(np.array([p]))[0] > 0) if level else (lambda p: False)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if cut(Mw_ @ f.calc_center_median()) or lv(Mw_ @ f.calc_center_median())], context='FACES')
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
        # keep the largest connected piece (stray islands left by the outline)
        seen, parts = set(), []
        for f0 in bm.faces:
            if f0 in seen: continue
            comp, stack = [], [f0]; seen.add(f0)
            while stack:
                f = stack.pop(); comp.append(f)
                for e in f.edges:
                    for g in e.link_faces:
                        if g not in seen: seen.add(g); stack.append(g)
            parts.append(comp)
        parts.sort(key=len)
        for comp in parts[:-1] if len(parts) > 1 and nm in ('SportsTop',) else []:
            bmesh.ops.delete(bm, geom=comp, context='FACES')
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    on_cut = lambda v: any(abs((Mw_ @ v.co).z - z) < 0.001 for z in zcuts)
    seen, dup = set(), []
    for f in bm.faces:   # coincident duplicate faces (they z-fight once the shell is offset) -> keep one
        k = frozenset(v.index for v in f.verts)
        if k in seen: dup.append(f)
        else: seen.add(k)
    if dup: bmesh.ops.delete(bm, geom=dup, context='FACES_ONLY'); log(nm, 'removed', len(dup), 'duplicate faces')
    # relax the curved hems (armholes, strap sides) as 1D curves: each boundary vertex moves toward its two boundary neighbours only
    # (smoothing with all neighbours drags the edge into the fabric and leaves it ragged); plane-cut hems stay put
    bnb = {}
    for e in bm.edges:
        if e.is_boundary:
            a, b = e.verts; bnb.setdefault(a, []).append(b); bnb.setdefault(b, []).append(a)
    free = [v for v, nb in bnb.items() if len(nb) == 2 and not on_cut(v)]
    for _ in range(40):
        new = {v: v.co * 0.5 + (bnb[v][0].co + bnb[v][1].co) * 0.25 for v in free}
        for v, c in new.items(): v.co = c
    if level:   # outline edges: onto level = 0, on the body surface
        bvh = body_bvh(); nproj = 0
        for v in free:
            p0 = p = Mw_ @ v.co
            if abs(level(np.array([p]))[0]) > 0.03: continue   # an edge of another kind (plane hem)
            for _ in range(5):
                f, g = level_grad(level, p)
                if abs(f) < 2e-4 or g.length < 1e-6: break
                step = g * (f / g.length_squared)
                if step.length > 0.006: step = step * (0.006 / step.length)   # small steps: the outline has corners
                p = p - step
                hit = bvh.find_nearest(p)
                if hit[0] is not None: p = hit[0]
            # only short moves onto the outline: a vertex that would travel far belongs to a corner region -> leave it
            if (p - p0).length < 0.012 and abs(level(np.array([p]))[0]) < 0.003: v.co = Mi_ @ p; nproj += 1
        log(nm, 'outline vertices', nproj)
    inner = [v for v in bm.verts if not v.is_boundary]
    for _ in range(4):    # iron the fabric: fabric bridges small skin creases instead of following them
        bmesh.ops.smooth_vert(bm, verts=inner, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    m = bpy.data.meshes.new(nm); bm.to_mesh(m); bm.free()
    o = bpy.data.objects.new(nm, m); sc.collection.objects.link(o); o.matrix_world = body.matrix_world.copy()
    # per-vertex offset (world metres -> object space), outward: the imported normals can point into the body, so the sign is
    # taken from the body's own normals (N, computed on the source mesh) checked against the direction away from the limb axis
    s = 1.0 / o.matrix_world.to_scale()[0]
    W = o.matrix_world; R = W.to_3x3()
    out_sign = 1.0
    if NSIGN[0] is None:
        ctr = np.array([0.0, J('spine_03').y]); d = V[:, :2] - ctr; dot = (N[:, 0] * d[:, 0] + N[:, 1] * d[:, 1])
        tor = torso & (np.abs(V[:, 0]) < 0.12); NSIGN[0] = 1.0 if np.mean(dot[tor]) > 0 else -1.0; log('body normals point', 'out' if NSIGN[0] > 0 else 'IN')
    out_sign = NSIGN[0]
    kd = body_kd(); Ri = W.inverted().to_3x3()
    for v in m.vertices:   # push along the BODY's smooth normal at the nearest body point (the cut piece's own normals are noisy)
        off = offset(v) if callable(offset) else offset
        _, idx, _ = kd.find(W @ v.co)
        n = Ri @ Vector(N[idx]); n.normalize()
        v.co += n * off * s * out_sign
    # guard: any vertex more than 3 cm off the body (stray geometry from the hem relax, or fabric over the cleavage) is pulled back
    # onto the body surface + its offset. Deleting them instead tore ragged holes into the neckline.
    kd = body_kd(); W = o.matrix_world; Wi = W.inverted(); far = 0
    for v in m.vertices:
        q, idx, d = kd.find(W @ v.co)
        if d > 0.03:
            off = offset(v) if callable(offset) else offset
            v.co = Wi @ (Vector(V[idx]) + Vector(N[idx]) * off * out_sign); far += 1
    if far: log(nm, 'pulled back', far, 'stray verts')
    m.materials.clear()
    for mt in mats: m.materials.append(mt)
    if mat_of:
        for p in m.polygons: p.material_index = mat_of(o.matrix_world @ p.center)
    for p in m.polygons: p.use_smooth = True
    # drop the custom split normals copied from the body (MetaHuman's, stale after the body edits): shade from the shell itself
    bpy.context.view_layer.objects.active = o
    try: bpy.ops.mesh.customdata_custom_splitnormals_clear()
    except Exception as e: log('normals clear', e)
    so = o.modifiers.new('thick', 'SOLIDIFY'); so.thickness = thick * s; so.offset = -1.0 * NSIGN[0]; so.use_rim = True; so.use_even_offset = False; so.use_quality_normals = True
    if subdiv: sd = o.modifiers.new('smooth', 'SUBSURF'); sd.levels = subdiv; sd.render_levels = subdiv
    log(nm, len(m.vertices), 'verts')
    return o


def drape(o, iters, min_off, max_off, lam=0.5):
    """fabric tension: Laplacian relaxation of the shell (fabric bridges hollows such as the cleavage, the under-bust fold, the crotch,
    instead of shrink-wrapping every contour) with the distance to the body kept between min_off and max_off (metres; callables of
    the world position array give per-vertex ease, e.g. shorts that loosen toward the hem). Edges relax only along themselves."""
    m = o.data; W = o.matrix_world; Wi = W.inverted()
    P = np.array([W @ v.co for v in m.vertices]); n = len(P)
    E = np.array([e.vertices[:] for e in m.edges])
    bm = bmesh.new(); bm.from_mesh(m); bm.verts.ensure_lookup_table()
    bnd = np.array([v.is_boundary for v in bm.verts]); bm.free()
    Eb = E[bnd[E[:, 0]] & bnd[E[:, 1]]]   # edges along the garment's edges
    kd = body_kd()

    def nbr_mean(EE):
        acc = np.zeros_like(P); cnt = np.zeros(n)
        np.add.at(acc, EE[:, 0], P[EE[:, 1]]); np.add.at(acc, EE[:, 1], P[EE[:, 0]])
        np.add.at(cnt, EE[:, 0], 1); np.add.at(cnt, EE[:, 1], 1)
        return acc / np.maximum(cnt, 1)[:, None], cnt > 0

    for it in range(iters):
        # interior verts relax toward all neighbours; edge verts stay put (relaxing a closed edge loop such as the neck opening
        # contracts it into a membrane across the neck)
        ai, _ = nbr_mean(E)
        P = P + lam * (ai - P) * (~bnd)[:, None]
        idx = np.array([kd.find(Vector(p))[1] for p in P])
        d = ((P - V[idx]) * N[idx]).sum(1) * NSIGN[0]
        lo = min_off(P) if callable(min_off) else np.full(n, min_off); hi = max_off(P) if callable(max_off) else np.full(n, max_off)
        down = (N[idx, 2] * NSIGN[0]) < -0.45   # skin facing down (crotch, under the bust): ease there would hang a flap
        lo = np.where(down, np.minimum(lo, 0.008), lo)
        P = P + (N[idx] * NSIGN[0]) * (np.clip(d, lo, hi) - d)[:, None]
    for v, p in zip(m.vertices, P): v.co = Wi @ Vector(p)
    log(o.name, 'draped', iters, 'iterations; ease %.1f..%.1f mm' % (float(np.percentile(d, 5) * 1000), float(np.percentile(d, 95) * 1000)))


# ---- materials
def knit(nm, col, rough=0.72, sheen=0.25, scale=9.0):   # scale per cm (object units are cm)
    m = bpy.data.materials.new(nm); m.use_nodes = True; nt = m.node_tree; b = nt.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = hexc(col); b.inputs['Roughness'].default_value = rough
    b.inputs['Sheen Weight'].default_value = sheen; b.inputs['Sheen Roughness'].default_value = 0.4
    b.inputs['Sheen Tint'].default_value = tuple(min(1.0, c * 1.6) for c in hexc(col)[:3]) + (1.0,)   # fabric-coloured sheen (white read as bleached straps)
    tc = nt.nodes.new('ShaderNodeTexCoord'); wv = nt.nodes.new('ShaderNodeTexWave'); wv.wave_type = 'BANDS'; wv.inputs['Scale'].default_value = scale
    wv.inputs['Distortion'].default_value = 0.3; nt.links.new(tc.outputs['Object'], wv.inputs['Vector'])
    bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 0.035; bump.inputs['Distance'].default_value = 0.0002
    nt.links.new(wv.outputs['Fac'], bump.inputs['Height']); nt.links.new(bump.outputs['Normal'], b.inputs['Normal'])
    return m


def meshfab(nm, col):
    m = knit(nm, col, rough=0.6, sheen=0.1); nt = m.node_tree
    vo = nt.nodes.new('ShaderNodeTexVoronoi'); vo.inputs['Scale'].default_value = 7; vo.feature = 'DISTANCE_TO_EDGE'
    nt.links.new(nt.nodes['Texture Coordinate'].outputs['Object'], vo.inputs['Vector'])
    bump = nt.nodes['Bump']; nt.links.new(vo.outputs['Distance'], bump.inputs['Height']); bump.inputs['Strength'].default_value = 0.35
    return m


def plain(nm, col, rough=0.5, metal=0.0, emit=0.0):
    m = bpy.data.materials.new(nm); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = hexc(col); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if emit: b.inputs['Emission Color'].default_value = hexc(col); b.inputs['Emission Strength'].default_value = emit
    return m


if CROP: C.update(top='16161A', band='16161A', shorts='2B4466', panel='2B4466')   # black bra + indigo denim (2026-11-26)   # one deep-teal set: the band reads as part of the bra
M_top, M_band = knit('Top', C['top']), knit('TopBand', C.get('band', '4F5A53'), scale=12)
M_sh, M_panel, M_wb = knit('Shorts', C['shorts']), knit('ShortsPanel', C['panel']), knit('Waistband', '3FB3AF', scale=12)
if CROP: M_sh = M_panel = M_wb = knit('Denim', '1E3354', rough=0.82, sheen=0.12, scale=14); M_band = M_top   # dark indigo; one-colour bra   # mid-blue denim hot pants
M_sock = knit('Sock', C['sock'], rough=0.85, sheen=0.4, scale=6)
M_upper, M_rubber, M_sole = meshfab('ShoeUpper', C['shoe']), plain('ShoeRubber', C['rubber'], 0.55), plain('Sole', C['sole'], 0.65)
M_tab, M_lace, M_accent = plain('HeelTab', C['tab'], 0.45), plain('Lace', C['lace'], 0.7), plain('Accent', C['accent'], 0.3, emit=0.6)

# ---- garments
z_bust_ = z_bust


def top_off(v):   # more ease over the bust (a sports top bridges, it does not shrink-wrap), little elsewhere
    p = body.matrix_world @ v.co
    w = max(0.0, 1 - abs(p.z - z_bust_) / 0.09); w = w * w * (3 - 2 * w)      # smoothstep: no kink in the shell
    return 0.004 + 0.004 * w * (1.0 if p.y < J('spine_03').y else 0.3)


top = shell('SportsTop', top_mask, top_off, 0.0015, [M_top, M_band, M_accent],
            lambda p: 1 if p.z < z_tank + BAND else 0, zcuts=(z_tank, z_tank + BAND), fcut=lambda p: p.z < z_tank, level=top_level)
# a sports tank: firm over the bust and band, bridging the cleavage and the under-bust fold (up to 4 cm), not painted on
# loose tank: 9 mm over the bust and shoulders, falling away below the bust to ~25 mm at the hem (fabric hangs from the bust)
top_ease = lambda P: 0.009 + 0.016 * np.clip((z_bust - P[:, 2]) / max(0.05, z_bust - z_tank), 0, 1) ** 0.8
if CROP: top_ease = lambda P: 0.005 + 0.003 * np.clip(1 - np.abs(P[:, 2] - z_bust) / 0.06, 0, 1)   # firm, bridging the cleavage a little
drape(top, 400, top_ease, 0.09)
z_hipwide = J('thigh_l').z - 0.02
shorts_ease = lambda P: 0.015 + 0.02 * np.clip((z_hipwide - P[:, 2]) / max(0.05, z_hipwide - z_hem), 0, 1) ** 1.3   # 15 mm at the hips -> 35 mm at the hem: loose running shorts
if CROP: shorts_ease = lambda P: 0.005 + 0.004 * np.clip((z_hipwide - P[:, 2]) / max(0.05, z_hipwide - z_hem), 0, 1)   # fitted
shorts = shell('Shorts', shorts_mask, 0.0035, 0.0015, [M_sh, M_panel, M_wb],
               lambda p: 2 if (p.z > z_waist_top - WB or p.z < z_hem + 0.02) else (1 if (abs(p.x) > 0.115 and abs(p.y - J('pelvis').y) < 0.07) else 0),
               zcuts=(z_waist_top, z_waist_top - WB, z_hem + 0.02, z_hem), fcut=lambda p: p.z > z_waist_top or p.z < z_hem)
# athletic shorts: fitted waistband, relaxed seat and legs that loosen toward the hem, crotch and glute fold bridged
drape(shorts, 80, shorts_ease, 0.09)
socks = shell('Socks', sock_mask, 0.0018, 0.001, [M_sock], zcuts=(z_ank + 0.075,), fcut=lambda p: p.z > z_ank + 0.075)
upper_mask = foot & (V[:, 2] < z_ank + 0.05)


def shoe_upper(side, sx):
    """trainer upper: the foot region thickened into a volume, voxel-remeshed into one smooth closed form (toes merged), cut at the
    collar; material by height / position: rubber toe cap + foxing band low, teal heel tab at the back, mesh upper elsewhere"""
    m = side_mask = upper_mask & (np.sign(V[:, 0]) == sx)
    o = shell('ShoeUpper_' + side, side_mask, 0.002, 0.012, [M_upper, M_rubber, M_tab])
    o.modifiers['thick'].offset = 1.0 * NSIGN[0]   # trainers grow OUTWARD around the foot (fabric grows inward)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier='thick')
    rm = o.modifiers.new('rm', 'REMESH'); rm.mode = 'VOXEL'; rm.voxel_size = 0.6; bpy.ops.object.modifier_apply(modifier='rm')   # 6 mm (cm units)
    sm = o.modifiers.new('sm', 'LAPLACIANSMOOTH'); sm.iterations = 12; sm.lambda_factor = 0.8; bpy.ops.object.modifier_apply(modifier='sm')
    bm = bmesh.new(); bm.from_mesh(o.data)
    cut = (o.matrix_world.inverted() @ Vector((0, 0, z_ank + 0.035))).z
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, cut), plane_no=(0, 0, 1), clear_outer=True)
    bm.to_mesh(o.data); bm.free()
    W = o.matrix_world; fy, by = J('foot_' + side).y, J('ball_' + side).y
    for pl in o.data.polygons:
        p = W @ pl.center
        pl.material_index = 1 if p.z < 0.03 or (p.y < by - 0.025 and p.z < 0.055) else (2 if (p.y > fy + 0.03 and p.z > 0.05) else 0)
        pl.use_smooth = True
    sd = o.modifiers.new('smooth', 'SUBSURF'); sd.levels = 1; sd.render_levels = 2
    return o


shoes = [shoe_upper('l', 1), shoe_upper('r', -1)]

def convex_hull(P):   # Andrew's monotone chain (Blender has no scipy)
    P = sorted(map(tuple, P)); cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in P:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0: lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0: up.pop()
        up.append(p)
    return np.array(lo[:-1] + up[:-1])


# soles: the foot outline (convex hull of the low foot vertices per side), extruded 22 mm, bevelled
for side, sx in (('l', 1), ('r', -1)):
    pts = V[foot & (V[:, 2] < 0.035) & (np.sign(V[:, 0]) == sx) & (np.abs(V[:, 0]) > 0.03)][:, :2]
    if len(pts) < 10: continue
    hull = convex_hull(pts)
    c = hull.mean(0); hull = c + (hull - c) * 1.1
    log('sole', side, 'size %.3f x %.3f' % tuple(hull.max(0) - hull.min(0)))
    bm = bmesh.new(); vs = [bm.verts.new((x, y, -0.004)) for x, y in hull]; f = bm.faces.new(vs)
    r = bmesh.ops.extrude_face_region(bm, geom=[f]); top_vs = [e for e in r['geom'] if isinstance(e, bmesh.types.BMVert)]
    for v in top_vs: v.co.z = 0.018
    m = bpy.data.meshes.new('Sole_' + side); bm.to_mesh(m); bm.free()
    o = bpy.data.objects.new('Sole_' + side, m); sc.collection.objects.link(o); m.materials.append(M_sole)
    bv = o.modifiers.new('bevel', 'BEVEL'); bv.width = 0.004; bv.segments = 3
    # laces: five thin rods across the instep
    ball, ank = J('ball_' + side), J('foot_' + side)
    for k in range(5):
        t = 0.25 + 0.13 * k; p = ball.lerp(ank, t); y = p.y
        nearby = V[upper_mask & (np.abs(V[:, 1] - y) < 0.006) & (np.sign(V[:, 0]) == sx)]
        if not len(nearby): continue
        ztop = nearby[:, 2].max() + 0.007; xc = nearby[:, 0].mean()
        bpy.ops.mesh.primitive_cylinder_add(radius=0.0018, depth=0.045, location=(xc, y, ztop), rotation=(0, math.pi / 2, 0.15 * (-1) ** k))
        bpy.context.active_object.data.materials.append(M_lace); bpy.context.active_object.name = 'Lace_%s%d' % (side, k)

# accent piping: turquoise line along the top's edges (spec: restrained turquoise lines)
def piping(o, mat, r=0.0012):
    dg = bpy.context.evaluated_depsgraph_get(); src = o.data
    bm = bmesh.new(); bm.from_mesh(src)
    edges = [e for e in bm.edges if e.is_boundary]
    keep = set(edges); bmesh.ops.delete(bm, geom=[e for e in bm.edges if e not in keep], context='EDGES_FACES') if False else None
    me = bpy.data.meshes.new(o.name + '_pipe'); bm2 = bmesh.new()
    vmap = {}
    for e in edges:
        a, b = [vmap.setdefault(v.index, bm2.verts.new(v.co + v.normal * 0.0)) for v in e.verts]
        try: bm2.edges.new((a, b))
        except ValueError: pass
    bm2.to_mesh(me); bm2.free(); bm.free()
    po = bpy.data.objects.new(o.name + '_pipe', me); sc.collection.objects.link(po); po.matrix_world = o.matrix_world.copy()
    bpy.context.view_layer.objects.active = po; po.select_set(True)
    bpy.ops.object.convert(target='CURVE'); po.data.bevel_depth = r / po.matrix_world.to_scale()[0]; po.data.bevel_resolution = 2
    po.data.materials.append(mat); po.select_set(False)
    return po




# ---- skin the garments to the body skeleton (weights from the nearest body surface)
for o in [x for x in bpy.data.objects if x.name.startswith(('Sole_', 'Lace_'))]:
    side = 'l' if ('_l' in o.name or o.name.startswith('Lace_l')) else 'r'
    mw = o.matrix_world.copy(); o.parent = arm; o.parent_type = 'BONE'; o.parent_bone = 'foot_' + side; o.matrix_world = mw
straps = []
if CROP:
    bvh = body_bvh(); yc = J('spine_05').y; zc = z_under + 0.03
    fbvh = None
    if face:   # the head mesh's skirt lies over the shoulders: the cord must rest on whichever skin is outermost
        from mathutils.bvhtree import BVHTree
        dg_ = bpy.context.evaluated_depsgraph_get(); fe = face.evaluated_get(dg_); fm = fe.to_mesh(); Fw = face.matrix_world
        fbvh = BVHTree.FromPolygons([Fw @ v.co for v in fm.vertices], [list(pl.vertices) for pl in fm.polygons]); fe.to_mesh_clear()
    for sx in (1, -1):
        pts = []
        for k in range(121):
            th = math.pi * k / 120                                   # 0 = horizontal front ... pi = horizontal back
            u = math.sin(th) ** 0.7
            x = sx * ((0.085 if th < math.pi / 2 else 0.075) * (1 - u) + 0.095 * u)   # over the trapezius, clear of the open neck
            d = Vector((0, -math.cos(th), math.sin(th)))
            c = Vector((x, yc, zc)); o_ = c + d * 0.6; best = None
            for tree in ([bvh] + ([fbvh] if fbvh else [])):          # outermost skin of body + head skirt
                h_ = tree.ray_cast(o_, -d)
                if h_[0] is None or (Vector(h_[0]) - c).length > 0.32: continue   # through the neck opening
                if best is None or (Vector(h_[0]) - o_).length < (best - o_).length: best = Vector(h_[0])
            if best is None: continue
            p = best
            if top_level(np.array([p]))[0] < -0.01: continue        # inside the bra: no cord
            n = d.copy() if (p - Vector(V[body_kd().find(p)[1]])).length > 0.004 else Vector(N[body_kd().find(p)[1]]) * NSIGN[0]
            pts.append(p + n * (0.0045 + 0.003 * min(1.0, max(0.0, (p.z - (z_bust + 0.06)) / 0.08))))   # clear the head skirt on the shoulders
        if len(pts) < 10: log('strap', sx, 'too few points', len(pts)); continue
        P_ = np.array(pts)
        for _ in range(30): P_[1:-1] = 0.5 * P_[1:-1] + 0.25 * (P_[:-2] + P_[2:])   # smooth the run; ends stay on the bra edge
        cu = bpy.data.curves.new('SportsTopStrap_%d' % sx, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = 0.0035; cu.bevel_resolution = 3
        sp = cu.splines.new('POLY'); sp.points.add(len(P_) - 1)
        for q, p in zip(sp.points, P_): q.co = (p[0], p[1], p[2], 1)
        co = bpy.data.objects.new('SportsTopStrap_%d' % sx, cu); sc.collection.objects.link(co); cu.materials.append(M_top)
        for o_ in bpy.data.objects: o_.select_set(False)
        co.select_set(True); bpy.context.view_layer.objects.active = co; bpy.ops.object.convert(target='MESH')
        co = bpy.context.active_object
        for pl in co.data.polygons: pl.use_smooth = True
        straps.append(co); log('strap', sx, len(P_), 'points')
for o in [top, shorts, socks] + shoes + straps:
    if o.type != 'MESH':
        continue
    for g in body.vertex_groups: o.vertex_groups.new(name=g.name)
    dt = o.modifiers.new('weights', 'DATA_TRANSFER'); dt.object = body; dt.use_vert_data = True
    dt.data_types_verts = {'VGROUP_WEIGHTS'}; dt.vert_mapping = 'NEAREST'
    bpy.context.view_layer.objects.active = o
    try: bpy.ops.object.datalayer_transfer(data_type='VGROUP_WEIGHTS') if False else bpy.ops.object.modifier_apply(modifier='weights')
    except Exception as e: log('weights', o.name, e)
    a = o.modifiers.new('Armature', 'ARMATURE'); a.object = arm
    for m in list(o.modifiers):   # keep the armature first so solidify/subsurf follow the deformation
        pass
    while o.modifiers[0].name != 'Armature': bpy.ops.object.modifier_move_up(modifier='Armature')
    mw = o.matrix_world.copy(); o.parent = arm; o.matrix_world = mw

bpy.data.objects.remove(dense); body = src_body
# ---- preview render (body with its baked skin textures, garments, studio light)
A = ROOT + 'assembled/'
def tex_mat(nm, bc, n=None, rough=0.5):
    m = bpy.data.materials.new(nm); m.use_nodes = True; nt = m.node_tree; b = nt.nodes['Principled BSDF']; b.inputs['Roughness'].default_value = rough
    if os.path.exists(bc): t = nt.nodes.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(bc); nt.links.new(t.outputs[0], b.inputs['Base Color'])
    if n and os.path.exists(n):
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(n); t.image.colorspace_settings.name = 'Non-Color'
        nm_ = nt.nodes.new('ShaderNodeNormalMap'); nt.links.new(t.outputs[0], nm_.inputs['Color']); nt.links.new(nm_.outputs[0], b.inputs['Normal'])
    b.inputs['Subsurface Weight'].default_value = 0.15; b.inputs['Subsurface Radius'].default_value = (1, 0.35, 0.2); b.inputs['Subsurface Scale'].default_value = 0.003
    return m
_bt = ROOT + 'bodytex/'
body.data.materials.clear(); body.data.materials.append(tex_mat('Skin', _bt + 'body_bc.png' if os.path.exists(_bt + 'body_bc.png') else A + 'Body/Baked/T_Body_BC.tga', _bt + 'body_n.png' if os.path.exists(_bt + 'body_n.png') else A + 'Body/Baked/T_Body_N.tga'))
if face:
    _hb = ROOT + 'makeup/head_bc.png'   # painted make-up, MetaHuman's underwear straps removed (what Unreal uses)
    sk = tex_mat('FaceSkin', _hb if os.path.exists(_hb) else A + 'Face/Baked/T_Head_LOD1_BC.tga', A + 'Face/Baked/T_Head_LOD1_N.tga')
    hide = bpy.data.materials.new('Hide'); hide.use_nodes = True; hide.node_tree.nodes['Principled BSDF'].inputs['Alpha'].default_value = 0; hide.blend_method = 'HASHED'
    for i in range(len(face.data.materials)): face.data.materials[i] = sk if i == 0 else hide

sc.render.engine = 'CYCLES'; sc.cycles.samples = 96; sc.cycles.use_denoising = True
try:
    pr = bpy.context.preferences.addons['cycles'].preferences; pr.compute_device_type = 'OPTIX'; pr.get_devices()
    for d in pr.devices: d.use = True
    sc.cycles.device = 'GPU'
except Exception as e: log('gpu', e)
sc.view_settings.view_transform = 'AgX'; sc.render.resolution_x, sc.render.resolution_y = 1000, 1400
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (0.32, 0.33, 0.35, 1)
tgt = Vector((0, J('pelvis').y, H * 0.52))
def L(nm, loc, e, size):
    l = bpy.data.lights.new(nm, 'AREA'); l.energy = e; l.size = size; o = bpy.data.objects.new(nm, l); sc.collection.objects.link(o)
    o.location = loc; o.rotation_euler = (tgt - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
L('key', (-1.6, -2.4, 2.3), 900, 2.0); L('fill', (2.0, -2.0, 1.4), 300, 2.5); L('rim', (1.0, 2.2, 2.2), 600, 1.2)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
for nm, off, lens, t in (('front', (0.35, -4.2, 0.15), 50, tgt), ('back', (-0.5, 4.2, 0.2), 50, tgt),
                         ('shoes', (0.45, -1.3, 0.25), 60, Vector((0, J('foot_l').y - 0.05, 0.08))),
                         ('torso', (0.4, -1.9, 0.1), 60, Vector((0, J('spine_03').y, z_bust - 0.08)))):
    cam.data.lens = lens; cam.location = t + Vector(off); cam.rotation_euler = (t - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = OUT + '%s_%s.png' % (MID, nm); bpy.ops.render.render(write_still=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT + '%s_clothes.blend' % MID)
log('done')
