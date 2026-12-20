# Wardrobes of the SEROBRO spec mentors besides KADE (mh_robe.py) and NOVA (MetaHuman garment + mh_shoes.py), built on the mentor's own
# body + head meshes (<export>/built/body.fbx, face.fbx: cmd/expmesh.py) from per-mentor recipes (WEAR below, spec rev 4 p.16-18):
#   HALE   light-grey technical jacket (dark side inserts, yellow collar tab, V opening) over an off-white shirt, charcoal trousers,
#          3 cm belt with a flat buckle, 18 mm yellow headband
#   SAGE   ivory shirt with sleeves, slate waistcoat (V neck, brass buttons), straight trousers, round brass spectacles
#   VESSA  matte charcoal ankle-length robe (yoke + lofted skirt), lighter inner layer at the neck, wrapped sash, ivory sternum light
# Garments are draped shells of the skin (min. clearance over body + head-mesh skirt), skirts are lofted rings; shoes come from
# mh_shoes.py (<id>_boots.fbx / <id>_shoes.fbx) and are merged. Skinned to the body skeleton (head pieces rigid on 'head').
# Writes <export>/clothes/<id>_sportswear.fbx (the Unreal import / mh_glb.py input), <id>_wear.blend and preview wear_<view>.png.
#   blender -b -P mh_wear.py -- <id>
import bpy, bmesh, sys, os, math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
MID = args[0] if args else 'hale'
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
OUT = ROOT + 'clothes/'; os.makedirs(OUT, exist_ok=True)
COL = {}   # filled from WEAR[MID]['colors']


def log(*a): print('[wear]', *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.fbx(filepath=ROOT + 'built/body.fbx')
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
body = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
for o in [o for o in bpy.data.objects if o.type == 'MESH' and o is not body]: bpy.data.objects.remove(o)
J = lambda b: arm.matrix_world @ arm.data.bones[b].head_local
Wb = body.matrix_world
V = np.array([Wb @ v.co for v in body.data.vertices])
gname = {g.index: g.name for g in body.vertex_groups}
dom = np.array([gname[max(v.groups, key=lambda g: g.weight).group] if v.groups else '' for v in body.data.vertices])
is_ = lambda *pre: np.array([any(d.startswith(p) for p in pre) for d in dom])
HANDS = is_('hand', 'thumb', 'index', 'middle', 'ring', 'pinky', 'wrist')
ARMS = is_('upperarm', 'lowerarm', 'clavicle') & ~HANDS
LEGS = is_('thigh', 'calf', 'foot', 'ball')
before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=ROOT + 'built/face.fbx')
_fo = [o for o in set(bpy.data.objects) - before]
_fa = next((o for o in _fo if o.type == 'ARMATURE'), None); _bb = {b.name for b in arm.data.bones}; FACE_UP = {}   # facial joint -> its
for _b in (_fa.data.bones if _fa else []):                                                                        # nearest body-skeleton ancestor
    _q = _b
    while _q is not None and _q.name not in _bb: _q = _q.parent
    FACE_UP[_b.name] = _q.name if _q else 'head'
face = max((o for o in _fo if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
_mw = face.matrix_world.copy(); face.parent = None; face.matrix_world = _mw   # keep the world size (the FBX armature carries 0.01)
for o in _fo:
    if o is not face: bpy.data.objects.remove(o)
for m in list(face.modifiers): face.modifiers.remove(m)
FV = np.array([face.matrix_world @ v.co for v in face.data.vertices])
bmf = bmesh.new(); bmf.from_mesh(face.data); bmf.transform(face.matrix_world); bmf.normal_update()
_cf = Vector(FV.mean(0)); _sf = 1.0 if sum((v.co - _cf).dot(v.normal) for v in bmf.verts) > 0 else -1.0
FN = np.array([tuple(v.normal * _sf) for v in bmf.verts]); bmf.free()
body_tree = BVHTree.FromPolygons([Vector(p) for p in V], [list(p.vertices) for p in body.data.polygons])
# the robe's clearance also respects the head mesh's lower part (its collarbone skirt lies over the body's shoulders)
_fp = [list(p.vertices) for p in face.data.polygons if all(FV[k, 2] < J('neck_01').z + 0.03 for k in p.vertices)]
body_tree = BVHTree.FromPolygons([Vector(p) for p in V] + [Vector(p) for p in FV], [list(p.vertices) for p in body.data.polygons] + [[k + len(V) for k in f] for f in _fp])
bm0 = bmesh.new(); bm0.from_mesh(body.data); bm0.transform(Wb); bm0.normal_update()
c_body = Vector(V.mean(0)); NSG = 1.0 if sum((v.co - c_body).dot(v.normal) for v in bm0.verts) > 0 else -1.0   # outward normals?
N = np.array([tuple(v.normal * NSG) for v in bm0.verts]); bm0.free()
z_neck, z_sp5, z_sp3, z_sp1 = J('neck_01').z, J('spine_05').z, J('spine_03').z, J('spine_01').z
z_pel, z_hip, z_knee, z_ank = J('pelvis').z, J('thigh_l').z, J('calf_l').z, J('foot_l').z
z_waist = z_sp1 + 0.01
log('neck %.3f waist %.3f hip %.3f knee %.3f ankle %.3f' % (z_neck, z_waist, z_hip, z_knee, z_ank))


# the body mesh stops at a seam with the head mesh's lower skirt, which alone covers the neck and the shoulder tops out to the arm
# roots (|x| 0.15): a torso garment from the body alone left skin windows on both shoulders (the old yoke only filled a funnel at the
# neck). src_torso(): body + the skirt below z_cut as one surface, welded at the seam, normals over the joined surface
def src_torso(z_cut):
    kd = KDTree(len(V))
    for i, p in enumerate(V): kd.insert(Vector(p), i)
    kd.balance()
    fsel = [p for p in face.data.polygons if all(FV[k, 2] < z_cut for k in p.vertices)]
    idx, extra = {}, []
    for k in sorted({k for p in fsel for k in p.vertices}):
        q, i, d = kd.find(Vector(FV[k]))
        if d < 2e-4: idx[k] = i
        else: idx[k] = len(V) + len(extra); extra.append(k)
    flip = (_sf > 0) != (NSG > 0)   # the two meshes' windings disagree: turn the skirt's faces to match the body's
    F = [list(p.vertices) for p in body.data.polygons] + [[idx[k] for k in (reversed(p.vertices) if flip else p.vertices)] for p in fsel]
    me = bpy.data.meshes.new('TorsoSrc'); me.from_pydata([tuple(p) for p in V] + [tuple(FV[k]) for k in extra], [], F)
    o = bpy.data.objects.new('TorsoSrc', me)   # never linked: shell() reads its data in world space (identity matrix)
    b_ = bmesh.new(); b_.from_mesh(me); b_.normal_update(); c_ = Vector(V.mean(0))
    s_ = 1.0 if sum((v.co - c_).dot(v.normal) for v in b_.verts) > 0 else -1.0
    NC = np.array([tuple(v.normal * s_) for v in b_.verts]); b_.free()
    log('torso source: %d skirt faces, %d seam verts welded' % (len(fsel), len(idx) - len(extra)))
    return (o, NC), np.array([FV[k] for k in extra]).reshape(-1, 3)


def mat(slot):
    m = bpy.data.materials.get(slot)
    if m: return m
    m = bpy.data.materials.new(slot); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
    hx, r = COL[slot]; b.inputs['Base Color'].default_value = tuple((int(hx[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)) + (1,)
    b.inputs['Roughness'].default_value = r
    if slot in ('Brass', 'Frame'): b.inputs['Metallic'].default_value = 0.85
    if slot == 'Light':   # a soft emissive patch
        b.inputs['Emission Color'].default_value = b.inputs['Base Color'].default_value; b.inputs['Emission Strength'].default_value = 2.0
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
    cu = bpy.data.curves.new(nm, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = r; cu.bevel_resolution = 2; cu.use_fill_caps = True
    sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1); sp.use_cyclic_u = closed
    for i, p in enumerate(pts): sp.points[i].co = (p[0], p[1], p[2], 1)
    o = bpy.data.objects.new(nm, cu); sc.collection.objects.link(o); cu.materials.append(mat(slot))
    for x in bpy.context.selected_objects: x.select_set(False)
    o.select_set(True); bpy.context.view_layer.objects.active = o; bpy.ops.object.convert(target='MESH'); o.select_set(False)
    for p in o.data.polygons: p.use_smooth = True
    return o


def shell(nm, keep_v, off, thick, mats, mat_of=None, zcut=None, smooth=6, src=None, relax=None):
    """body faces whose vertices are all in keep_v, pushed out along the skin normal by off(p) (m), cut by zcut (lo, hi) planes,
    smoothed (fabric bridges skin detail), solidified inward"""
    so_, NN = (body, N) if src is None else src
    bm = bmesh.new(); bm.from_mesh(so_.data); bm.transform(so_.matrix_world); bm.verts.ensure_lookup_table()
    # split vertices on the skin's seams (inner leg, crotch) carry different normals: offset apart they opened a crack down the trousers
    grp = {}
    for v in bm.verts: grp.setdefault((round(v.co.x, 5), round(v.co.y, 5), round(v.co.z, 5)), []).append(v.index)
    NN = np.array(NN, float)
    for ids in grp.values():
        if len(ids) > 1: m_ = NN[ids].mean(0); NN[ids] = m_ / max(np.linalg.norm(m_), 1e-9)
    for v in bm.verts: v.co = v.co + Vector(NN[v.index]) * off(v.co)   # before any delete: indices are still the source mesh's
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not all(keep_v[v.index] for v in f.verts)], context='FACES')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0003)
    if zcut:
        lo, hi = zcut
        if hi is not None:   # a height, or a list of (point, normal) planes
            for co_, no_ in (hi if isinstance(hi, list) else [((0, 0, hi), (0, 0, 1))]):
                bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co_, plane_no=no_, clear_outer=True)
        if lo is not None: bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, lo), plane_no=(0, 0, 1), clear_inner=True)
    nb = {}   # relax the cut edges as 1D curves (masks follow the skin's faces: stair-stepped V necklines / hems otherwise)
    for e in bm.edges:
        if e.is_boundary:
            p_, q_ = e.verts; nb.setdefault(p_, []).append(q_); nb.setdefault(q_, []).append(p_)
    free = [v for v, n in nb.items() if len(n) == 2]
    for _ in range(25):
        new = {v: v.co * 0.5 + (nb[v][0].co + nb[v][1].co) * 0.25 for v in free}
        for v, c in new.items(): v.co = c
    inner = [v for v in bm.verts if not v.is_boundary]
    for it in range(smooth):   # drape: cloth bridges the muscle relief; never closer to the skin than 70 % of its offset
        bmesh.ops.smooth_vert(bm, verts=inner, factor=0.8, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        if it % 4 == 3 or it == smooth - 1:
            for v in bm.verts:
                q, n_, i_, d = body_tree.find_nearest(v.co)
                if q is None or d > 0.08: continue   # far from the skin (sleeve ends, the gap between the legs): leave it
                want = 0.5 * off(v.co)
                if (v.co - q).dot(Vector(n_) * NSG) < want: v.co = q + Vector(n_) * NSG * want
    if relax:   # trouser fronts: the cloth bridges the dips beside the crotch instead of tracing the body's relief. Forward-only
        # averaging (front = -y): a vertex moves only outward toward its neighbours' mean, so the creases fill and nothing cuts into the body
        rv = [v for v in inner if relax(v.co)]
        for it in range(150):
            ny_ = {v: min(v.co.y, sum(e.other_vert(v).co.y for e in v.link_edges) / max(1, len(v.link_edges))) for v in rv}
            for v, y_ in ny_.items(): v.co.y = y_
    far = [v for v in bm.verts if (body_tree.find_nearest(v.co)[3] or 0) > 0.09]   # strays (a vertex snapped across a gap)
    if far: bmesh.ops.delete(bm, geom=far, context='VERTS'); log(nm, 'dropped', len(far), 'stray verts')
    o = new_obj(nm, bm, mats)
    if mat_of:
        for p in o.data.polygons: p.material_index = mat_of(p.center, p.normal)
    if thick > 0:   # thick <= 0: left open (the caller reads its boundary first, e.g. the yoke), solidified later with solidify()
        so = o.modifiers.new('t', 'SOLIDIFY'); so.thickness = thick; so.offset = -1.0; so.use_even_offset = True; so.use_rim = True
        apply_mods(o)
    return o


def solidify(o, thick):
    so = o.modifiers.new('t', 'SOLIDIFY'); so.thickness = thick; so.offset = -1.0; so.use_even_offset = True; so.use_rim = True; apply_mods(o)


def drop_strays(o, lim=0.07):   # spikes: a vertex snapped across a gap during the drape (seen at the wrists / knees)
    bm = bmesh.new(); bm.from_mesh(o.data); W_ = o.matrix_world
    far = [v for v in bm.verts if (body_tree.find_nearest(W_ @ v.co)[3] or 0) > lim]
    if far: bmesh.ops.delete(bm, geom=far, context='VERTS'); log(o.name, 'dropped', len(far), 'far verts')
    bm.to_mesh(o.data); bm.free()



# ---------------------------------------------------------------------------------------------------------------------------------
# per-mentor garment recipes (SEROBRO spec rev 4 wardrobe sheets p.16-18). Offsets in metres off the skin, colours sRGB hex.
WEAR = {
    'hale': dict(   # light-grey technical jacket (dark side inserts, yellow collar tab) open over an off-white shirt, charcoal trousers,
        colors={'Jacket': ('8E9693', 0.8), 'JacketSide': ('4A4F52', 0.8), 'Tab': ('E5BC39', 0.5), 'Shirt': ('E5E3D9', 0.75),
                'Trousers': ('35393B', 0.85), 'Belt': ('2B2E30', 0.7), 'Buckle': ('8E9494', 0.4), 'Band': ('E5BC39', 0.45)},
        # closed jacket (concealed centre-front zip): low 3 cm stand collar on a yoke, yellow collar tab; the open-V + shirt variant
        # showed skin under the neckline (the body mesh ends at the neck base) and the shirt poked through
        upper=dict(slot='Jacket', ease=0.014, sleeve=(0.016, 0.022, 0.020, 0.016, 0.012), hem='belt'),   # ends behind the belt (a hip hem showed a sliver below it)
        yoke=True, collar=dict(slot='Jacket', h=0.02, add=0.008, tab='Tab'),   # 20 mm: a 30 mm stand met her chin in the close-ups
        trousers=dict(slot='Trousers', ease=(0.042, 0.034, 0.030, 0.012), bottom=0.05),   # straight work trousers (wider at the shin: not leggings)
        belt=dict(slot='Belt', h=0.03, add=0.03, closure='Buckle', cw=0.035),
        headband=dict(slot='Band', w=0.018)),
    'sage': dict(   # ivory shirt, slate waistcoat (subtle check: plain here), straight trousers, leather shoes, round brass spectacles
        colors={'Shirt': ('EFEADC', 0.75), 'Waistcoat': ('59626B', 0.8), 'Trousers': ('3E4248', 0.85), 'Button': ('A88C52', 0.4),
                'Frame': ('A88C52', 0.35), 'Lens': ('DDE6EA', 0.05)},
        shirt=dict(slot='Shirt', ease=0.008, sleeves=True, top_only=False),
        upper=dict(slot='Waistcoat', ease=0.018, sleeves=False, hem='hip', open_v=0.11),
        yoke='shirt', collar=dict(slot='Shirt', h=0.025, add=0.007),
        trousers=dict(slot='Trousers', ease=(0.040, 0.034, 0.030, 0.014), bottom=0.05, fly=0.014),   # straight trousers, not leggings; fly: see off_tr
        buttons=dict(slot='Button', n=5),
        glasses=dict(frame='Frame', lens='Lens', r=0.0215)),
    'vessa': dict(  # matte charcoal ankle-length robe, lighter inner layer at the neck, wrapped sash, ivory light patch at the sternum
        colors={'Robe': ('3A3B3D', 0.9), 'Inner': ('A9A6A0', 0.6), 'Sash': ('55524E', 0.85), 'Trousers': ('2E2F31', 0.85),
                'Light': ('F2EAD8', 0.4)},
        upper=dict(slot='Robe', ease=0.022, sleeve=(0.024, 0.045, 0.06, 0.07, 0.07), hem='waist'),
        yoke=True, collar=dict(slot='Inner', h=0.025, add=0.006),
        skirt=dict(slot='Robe', hem='ankle', slits=False, ease=(0.03, 0.05, 0.09)),
        trousers=dict(slot='Trousers', ease=(0.010, 0.012, 0.016, 0.010), bottom=0.05),
        belt=dict(slot='Sash', h=0.07, add=0.034),
        light=dict(slot='Light', r=0.0125)),
}
W = WEAR[MID]; COL.update(W['colors'])
parts = []
front_y = J('spine_03').y   # MetaHuman faces -Y: front is y < front_y
zb = float(V[:, 2].max()); z_jaw = J('neck_01').z
z_hipcut = z_hip + 0.03   # jacket / waistcoat hem: upper hip


def wrist_side(p):   # True beyond the wrist (hand side) for either arm
    for s in ('l', 'r'):
        w, e = J('hand_' + s), J('lowerarm_' + s); ax = (w - e).normalized()
        if (p - w).dot(ax) > -0.015 and (p - e).length < (w - e).length + 0.08: return True
    return False
NOT_WRIST = np.array([not wrist_side(Vector(p)) for p in V])
ARMX = abs(J('upperarm_l').x)
def is_sleeve(p): return abs(p.x) > ARMX + 0.01


NECK_EASE = 0.008   # extra ease on the neck (an 8 mm shirt let SAGE's throat through in the talk clips)
def make_off(ease, sleeve, lift_on=True):
    def off(p):
        up_arm = max(0.0, abs(p.x) - ARMX + 0.02)
        sl = float(np.interp(up_arm, [0.0, 0.08, 0.20, 0.32, 0.45], sleeve)) if sleeve else ease
        torso = ease + 0.006 * max(0.0, min(1.0, (z_sp3 - p.z) / max(0.05, z_sp3 - z_waist)))
        # body-only shells clear the head mesh's shoulder skirt; a src_torso() shell is built over that skirt and needs no lift
        lift = 0.02 * max(0.0, min(1.0, (p.z - (z_sp5 - 0.03)) / max(0.02, zb - z_sp5 + 0.03))) if lift_on else 0.0
        neck = NECK_EASE * max(0.0, min(1.0, (p.z - (zb - 0.03)) / 0.03))   # room at the neck: the head mesh's throat moves with speech
        return (sl if is_sleeve(p) else torso) + (lift if abs(p.x) < ARMX + 0.06 else 0.0) + neck
    return off


def v_open(p, depth):   # True inside a V neckline opening `depth` m deep below the neck base, on the front
    if p.y > front_y - 0.02: return False
    zt = zb - 0.005; z0 = zt - depth
    if p.z < z0: return False
    return abs(p.x) < 0.071 * (p.z - z0) / max(depth, 1e-3) + 0.004   # leaves shoulder straps; meets the 75 mm neck-front cut at the top


# ---- shirt (under the jacket / waistcoat): only the upper torso shows for HALE; SAGE's has sleeves
# Torso garments are shells of src_torso() (body + head skirt): they cover the shoulder tops, and the one that goes up the neck (W['yoke']:
# True = the upper garment, 'shirt' = the shirt) ends in a clean edge at z_nedge, where the stand collar sits
# the neck edge: level at the neck base + 20 mm (tilted / dipped cuts tried 2026-11-19 cut the flaring neck base and opened a wide,
# ragged scoop); the stand collar on it dips 16 mm at the front instead, clearing the chin
NE_B = (0.0, z_jaw + 0.02); z_ne = lambda y: NE_B[1]; NE_PLANE = [((0.0, 0.0, NE_B[1]), (0.0, 0.0, 1.0))]
z_nedge = NE_B[1]   # its highest point (src_torso keeps the head skirt below it)

def torso_keep(keep_b, neck, excl=None):
    src, FX = src_torso(z_nedge + 0.015 if neck else z_jaw)
    kf = np.array([not excl(Vector(p)) for p in FX], bool) if excl and len(FX) else np.ones(len(FX), bool)
    return src, np.concatenate([keep_b, kf])
if 'shirt' in W:
    S_ = W['shirt']; neck = W.get('yoke') == 'shirt'
    keep = (V[:, 2] > (z_sp3 if S_['top_only'] else z_waist - 0.04)) & ~HANDS & ~LEGS & NOT_WRIST
    if not S_['sleeves']: keep &= np.array([not is_sleeve(Vector(p)) for p in V])
    src, keep = torso_keep(keep, neck)
    sh = shell('Shirt', keep, make_off(S_['ease'], None if not S_['sleeves'] else (0.008, 0.012, 0.012, 0.010, 0.008), False), 0.0012,
               [S_['slot']], zcut=(z_waist - 0.03, NE_PLANE if neck else None), smooth=80, src=src)
    parts.append(sh)

# ---- upper garment: jacket / waistcoat / robe torso (+ sleeves), optional V opening, side inserts
U = W['upper']; neck = W.get('yoke') is True
z_hem_u = {'hip': z_hipcut, 'belt': z_waist + 0.018}.get(U['hem'], z_waist)   # 'belt': the cut lands 12 mm under the waist, inside the belt band
keep = (V[:, 2] > z_hem_u - 0.04) & ~HANDS & ~LEGS & NOT_WRIST
if U.get('sleeves') is False: keep &= np.array([not is_sleeve(Vector(p)) for p in V])
# open front (waistcoat): the V, and the whole neck front above it (body top + head skirt; kept, it closed a strap across the V's top)
vcut = (lambda p: v_open(p, U['open_v']) or (p.y < J('neck_01').y - 0.01 and abs(p.x) < 0.075 and p.z > zb - 0.04)) if U.get('open_v') else None   # front of the neck (it leans back of spine_03)
if vcut: keep &= np.array([not vcut(Vector(p)) for p in V])
src, keep = torso_keep(keep, neck, vcut)
mats_u = [U['slot']] + ([U['side']] if U.get('side') else [])
def side_mat(c, n):   # dark side inserts: the flanks of the torso below the armpit
    return 1 if U.get('side') and not is_sleeve(c) and abs(n.x) > 0.75 and c.z < z_sp5 - 0.04 else 0
up = shell('Upper', keep, make_off(U['ease'], U.get('sleeve'), False), 0.0025, mats_u, side_mat,
           zcut=(z_hem_u - 0.03, NE_PLANE if neck else None), smooth=140, src=src)
parts.append(up)

# ---- skirt (robes): lofted rings from the waist down, optional side slits
if 'skirt' in W:
    K_ = W['skirt']; z_hem = (z_ank + 0.07) if K_['hem'] == 'ankle' else (z_knee - 0.08); z_slit = z_hip - 0.15; NR = 96
    zs = np.linspace(z_waist - 0.02, z_hem, 34); rings = []
    for z in zs:
        sl = V[(np.abs(V[:, 2] - z) < 0.012) & ~HANDS & ~ARMS]
        if len(sl) < 8: sl = V[np.abs(V[:, 2] - z) < 0.03]
        cxy = sl[:, :2].mean(0); ease = float(np.interp(z, [z_hem, z_hip - 0.05, z_waist], [K_['ease'][2], K_['ease'][1], K_['ease'][0]])); rg = []
        for k in range(NR):
            a = 2 * math.pi * k / NR - math.pi / 2; d = np.array([math.cos(a), math.sin(a)]); r = (sl[:, :2] - cxy) @ d
            rg.append(cxy + d * (r.max() + ease))
        rings.append(np.array(rg))
    rings = np.array(rings)
    for _ in range(12):
        rings = (np.roll(rings, 1, 1) + 2 * rings + np.roll(rings, -1, 1)) / 4; rings[1:-1] = (rings[:-2] + 2 * rings[1:-1] + rings[2:]) / 4
    bm = bmesh.new(); grid = [[bm.verts.new((p[0], p[1], z)) for p in rg] for rg, z in zip(rings, zs)]; side_k = (NR // 4, 3 * NR // 4)
    for i in range(len(zs) - 1):
        for k in range(NR):
            if K_['slits'] and zs[i + 1] < z_slit and any(k == s or k == s - 1 for s in side_k): continue
            bm.faces.new((grid[i][k], grid[i][(k + 1) % NR], grid[i + 1][(k + 1) % NR], grid[i + 1][k]))
    sk_ = new_obj('RobeSkirt', bm, [K_['slot']])
    for v in sk_.data.vertices:   # soft vertical folds, deeper toward the hem (gravity)
        t = max(0.0, (z_hip - v.co.z) / max(0.05, z_hip - z_hem)); a = math.atan2(v.co.y, v.co.x); c = Vector((v.co.x, v.co.y, 0)); r = c.length
        if r > 1e-6: v.co += (c / r) * (0.009 * t * math.sin(9 * a))
    so = sk_.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.003; so.offset = -1.0; so.use_rim = True; sd = sk_.modifiers.new('s', 'SUBSURF'); sd.levels = 1
    apply_mods(sk_); parts.append(sk_)
    W['_z_hem'] = z_hem

# ---- collar: a band around the neck (stand collar / shirt collar / inner layer)
if 'collar' in W:
    C_ = W['collar']; z_top = (z_jaw + 0.02) if W.get('yoke') else zb - 0.005   # yoke True / 'shirt': on the neck
    NV = np.concatenate([FV[(FV[:, 2] > z_top - 0.03) & (FV[:, 2] < z_top + 0.05)], V[V[:, 2] > z_top - 0.03]])
    nk = NV[np.abs(NV[:, 2] - z_top) < 0.008]; ncx = nk[:, :2].mean(0); bm = bmesh.new(); rows = []
    nk = nk[np.linalg.norm(nk[:, :2] - ncx, axis=1) < 0.10]
    neck_ease = (W['shirt']['ease'] if W.get('yoke') == 'shirt' else U['ease']) if W.get('yoke') else 0.0
    add = max(C_['add'], neck_ease + NECK_EASE + 0.004)   # just outside the garment's neck edge
    # both rows sized from the neck at z_top (a slice at the collar's top caught the chin), just outside the garment's neck edge,
    # dipping 16 mm at the front (clears the chin)
    for z, tk in ((z_top - 0.005, 0.0), (z_top + C_['h'] - 0.002, 1.0)):
        row = []
        for k in range(48):
            a = 2 * math.pi * k / 48; d = np.array([math.cos(a), math.sin(a)]); r = ((nk[:, :2] - ncx) @ d).max() + add - 0.002 * tk
            row.append(bm.verts.new((ncx[0] + d[0] * r, ncx[1] + d[1] * r, z - tk * 0.016 * max(0.0, -math.sin(a)) ** 2)))
        rows.append(row)
    for k in range(48):
        a = 2 * math.pi * (k + 0.5) / 48
        if U.get('open_v') and not W.get('yoke') and abs(math.cos(a)) < 0.2 and math.sin(a) < 0 and C_['slot'] != 'Shirt': continue   # open at the front
        bm.faces.new((rows[0][k], rows[0][(k + 1) % 48], rows[1][(k + 1) % 48], rows[1][k]))
    col = new_obj('Collar', bm, [C_['slot']])
    so = col.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.003; so.use_rim = True; apply_mods(col); parts.append(col)
    if C_.get('tab'):   # small yellow collar tab on the character's left
        a_t = -0.9; d = np.array([math.cos(a_t), math.sin(a_t)]); r = ((nk[:, :2] - ncx) @ d).max() + add + 0.004   # on the collar's face
        bpy.ops.mesh.primitive_cube_add(size=1, location=(ncx[0] + d[0] * r, ncx[1] + d[1] * r, z_top + 0.008))
        t = bpy.context.active_object; t.name = 'Collar_tab'; t.scale = (0.012, 0.004, 0.020); t.rotation_euler = (0, 0, a_t + math.pi / 2)
        b2 = t.modifiers.new('b', 'BEVEL'); b2.width = 0.002; b2.segments = 2; apply_mods(t); t.data.materials.append(mat(C_['tab'])); parts.append(t)

# ---- trousers: waist to just above the shoe / boot
T_ = W['trousers']
tr_keep = (V[:, 2] < z_waist + 0.02) & (V[:, 2] > z_ank + 0.03) & ~HANDS & ~ARMS & (np.abs(V[:, 0]) < 0.30)
def off_tr(p, e=T_['ease']):
    o = float(np.interp(p.z, [z_ank, z_knee, z_hip, z_waist], list(e)))
    if T_.get('fly') and p.y < front_y:   # fly allowance: the front panel stands off the crotch (it traced the body's relief) and drapes flat
        o += T_['fly'] * math.exp(-(p.x / 0.12) ** 2 - ((p.z - (z_hip - 0.06)) / 0.12) ** 2)   # broad: a narrow one grew the bump
    return o
crotch = lambda p: abs(p.x) < 0.10 and z_hip - 0.18 < p.z < z_hip + 0.03 and p.y < front_y + 0.02
parts.append(shell('Trousers', tr_keep, off_tr, 0.0015, [T_['slot']], zcut=(z_ank + T_['bottom'], z_waist - 0.005), smooth=40 if T_.get('fly') else 20, relax=crotch))

# ---- belt / sash
if 'belt' in W:
    B_ = W['belt']; bm = bmesh.new(); rows = []
    for z in (z_waist - B_['h'] / 2 - 0.005, z_waist + B_['h'] / 2 - 0.005):
        sl = V[(np.abs(V[:, 2] - z) < 0.01) & ~HANDS & ~ARMS]; cxy = sl[:, :2].mean(0); row = []
        for k in range(64):
            a = 2 * math.pi * k / 64; d = np.array([math.cos(a), math.sin(a)]); r = ((sl[:, :2] - cxy) @ d).max() + B_['add']
            row.append(bm.verts.new((cxy[0] + d[0] * r, cxy[1] + d[1] * r, z)))
        rows.append(row)
    for k in range(64): bm.faces.new((rows[0][k], rows[0][(k + 1) % 64], rows[1][(k + 1) % 64], rows[1][k]))
    belt = new_obj('Belt', bm, [B_['slot']])
    so = belt.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.004; so.use_rim = True; bv = belt.modifiers.new('b', 'BEVEL'); bv.width = 0.0015; bv.segments = 2
    apply_mods(belt); parts.append(belt)
    if B_.get('closure'):
        bt = BVHTree.FromObject(belt, bpy.context.evaluated_depsgraph_get()); hit = bt.ray_cast(Vector((0.0, front_y - 0.5, z_waist - 0.005)), Vector((0, 1, 0)), 1.0)
        if hit[0] is not None:
            bpy.ops.mesh.primitive_cube_add(size=1, location=hit[0] + Vector((0, -0.003, 0)))
            cl = bpy.context.active_object; cl.name = 'Brass_buckle'; cl.scale = (B_.get('cw', 0.04), 0.006, B_['h'] * 0.9)
            b2 = cl.modifiers.new('b', 'BEVEL'); b2.width = 0.003; b2.segments = 3; apply_mods(cl); cl.data.materials.append(mat(B_['closure'])); parts.append(cl)

# ---- waistcoat buttons down the front (SAGE)
if 'buttons' in W:
    ut = BVHTree.FromObject(up, bpy.context.evaluated_depsgraph_get()); z0 = zb - 0.005 - W['upper']['open_v']
    for i, z in enumerate(np.linspace(z0 - 0.01, z_hipcut + 0.03, W['buttons']['n'])):
        hit = ut.ray_cast(Vector((0.0, front_y - 0.5, z)), Vector((0, 1, 0)), 1.0)
        if hit[0] is None: continue
        bpy.ops.mesh.primitive_cylinder_add(radius=0.0065, depth=0.003, location=hit[0] + Vector((0, -0.0015, 0)), rotation=(math.pi / 2, 0, 0))
        b = bpy.context.active_object; b.name = 'Brass_button%d' % i; b.data.materials.append(mat(W['buttons']['slot'])); parts.append(b)

# ---- head pieces: headband (HALE), spectacles (SAGE); rigid on the head bone
head_parts = []
if 'headband' in W:   # 18 mm yellow band around the head above the ears, over the hair (~12 mm), slim side hinges
    # fitted to the skull: each vertex at the head mesh's support distance in a thin slice at its own height (+4 mm of hair), the band
    # tilted 20 mm higher at the back like a worn sweatband (a ring from one wide slice at a single height floated like a halo)
    zH = J('head').z + 0.105 if 'head' in arm.data.bones else zb + 0.26
    c = FV[np.abs(FV[:, 2] - zH) < 0.004][:, :2].mean(0); bm = bmesh.new(); rows = []
    for dz in (-W['headband']['w'] / 2, W['headband']['w'] / 2):
        row = []
        for k in range(64):
            a = 2 * math.pi * k / 64; d = np.array([math.cos(a), math.sin(a)]); z = zH + dz + 0.010 * math.sin(a)   # +y = back
            s2 = FV[np.abs(FV[:, 2] - z) < 0.0025]; r = ((s2[:, :2] - c) @ d).max() + 0.004
            row.append(bm.verts.new((c[0] + d[0] * r, c[1] + d[1] * r, z)))
        rows.append(row)
    for k in range(64): bm.faces.new((rows[0][k], rows[0][(k + 1) % 64], rows[1][(k + 1) % 64], rows[1][k]))
    hb = new_obj('Headband', bm, [W['headband']['slot']])
    so = hb.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.0025; so.use_rim = True; bv = hb.modifiers.new('b', 'BEVEL'); bv.width = 0.0012; bv.segments = 2
    apply_mods(hb); head_parts.append(hb)
if 'glasses' in W:   # round brass spectacles: two rings at the eyes, a bridge and temples to the ears
    G_ = W['glasses']; ex = [v for v in (J('FACIAL_L_Eye') if 'FACIAL_L_Eye' in arm.data.bones else None,) if v]
    eyes = []
    for s in ('l', 'r'):
        b = next((n for n in ('FACIAL_%s_Eye' % s.upper(), 'FACIAL_%s_EyeParallel' % s.upper()) if n in arm.data.bones), None)
        eyes.append(J(b) if b else Vector((0.032 * (1 if s == 'l' else -1), front_y - 0.09, zb + 0.15)))
    for i, e in enumerate(eyes):
        ctr = e + Vector((0, -0.024, 0))
        bpy.ops.mesh.primitive_torus_add(major_radius=G_['r'], minor_radius=0.0011, major_segments=48, minor_segments=8, location=ctr, rotation=(math.pi / 2, 0, 0))
        fr = bpy.context.active_object; fr.name = 'Frame_%d' % i; fr.data.materials.append(mat(G_['frame'])); head_parts.append(fr)
        # no lens geometry: the clip / app materials are opaque, a lens disc hid his eyes (spec: clear optics, never opaque glasses)
        side = 1 if eyes[i].x > 0 else -1
        a0 = ctr + Vector((side * G_['r'], 0, 0.004)); a1 = a0 + Vector((side * 0.012, 0.012, 0.002)); a2 = a1 + Vector((side * 0.004, 0.085, -0.008))
        head_parts.append(tube('Frame_temple%d' % i, [a0, a1, a2], 0.0009, G_['frame']))
    c0 = eyes[0] + Vector((0, -0.024, 0)); c1 = eyes[1] + Vector((0, -0.024, 0)); mid = (c0 + c1) / 2 + Vector((0, -0.003, 0.006))
    head_parts.append(tube('Frame_bridge', [c0 + (c1 - c0).normalized() * G_['r'], mid, c1 + (c0 - c1).normalized() * G_['r']], 0.0009, G_['frame']))
if 'light' in W:   # ivory light patch at the upper sternum, on the robe
    hit = BVHTree.FromObject(up, bpy.context.evaluated_depsgraph_get()).ray_cast(Vector((0.0, front_y - 0.5, zb - 0.06)), Vector((0, 1, 0)), 1.0)
    if hit[0] is not None:
        bpy.ops.mesh.primitive_cylinder_add(radius=W['light']['r'], depth=0.002, vertices=32, location=hit[0] + Vector((0, -0.002, 0)), rotation=(math.pi / 2, 0, 0))
        lp = bpy.context.active_object; lp.name = 'Light_patch'; lp.data.materials.append(mat(W['light']['slot'])); parts.append(lp)

# ---- shoes / boots from mh_shoes.py into the same skeleton
for f in ('%s_boots.fbx' % MID, '%s_shoes.fbx' % MID):
    if not os.path.exists(OUT + f): continue
    before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=OUT + f); new = list(set(bpy.data.objects) - before)
    for o in [o for o in new if o.type == 'MESH']:
        mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw
        for m in list(o.modifiers): o.modifiers.remove(m)
        parts.append(o)
    for o in [o for o in new if o.type == 'ARMATURE']: bpy.data.objects.remove(o)
    log('merged', f)

for o in parts:
    if o.type == 'MESH' and o.name.split('.')[0] in ('Shirt', 'Upper', 'Trousers'): drop_strays(o)
# skin source: body + head mesh (head groups of the body skeleton's bones only): garment parts on the neck / shoulder tops take the head
# skirt's neck weights (from the body alone, which has no neck, they took spine / clavicle weights and the throat came through the
# collar when the head moved in speech)
def make_skin_src():
    objs = []
    for so_ in (body, face):
        c_ = so_.copy(); c_.data = so_.data.copy(); mw_ = so_.matrix_world.copy(); c_.parent = None; c_.matrix_world = mw_
        for m_ in list(c_.modifiers): c_.modifiers.remove(m_)
        sc.collection.objects.link(c_); objs.append(c_)
    bones = {b.name for b in arm.data.bones}; fc = objs[1]
    # the head mesh's neck rides on facial neck joints: fold each facial group into its nearest body-skeleton ancestor (neck_01 / neck_02
    # / head) instead of dropping it (dropped, the leftover spine weights took over the neck)
    tgt = {g_.index: FACE_UP.get(g_.name, 'head') for g_ in fc.vertex_groups if g_.name not in bones}
    for t_ in set(tgt.values()):
        if fc.vertex_groups.get(t_) is None: fc.vertex_groups.new(name=t_)
    for v_ in fc.data.vertices:
        add_ = {}
        for ge in v_.groups:
            if ge.group in tgt: add_[tgt[ge.group]] = add_.get(tgt[ge.group], 0.0) + ge.weight
        for n_, w_ in add_.items(): fc.vertex_groups[n_].add([v_.index], w_, 'ADD')
    for g_ in list(fc.vertex_groups):
        if g_.name not in bones: fc.vertex_groups.remove(g_)
    for o_ in bpy.data.objects: o_.select_set(False)
    for o_ in objs: o_.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]; bpy.ops.object.join(); objs[0].name = 'SkinSrc'
    return objs[0]
skin_src = make_skin_src()
# ---- skinning: nearest skin; skirt pelvis -> thigh blend; head pieces rigid on the head bone
for o in parts + head_parts:
    if o.vertex_groups: [o.vertex_groups.remove(g) for g in list(o.vertex_groups)]
    for g in body.vertex_groups: o.vertex_groups.new(name=g.name)
    if o in head_parts:
        g = o.vertex_groups.get('head') or o.vertex_groups.new(name='head'); g.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
    elif o.name.startswith('RobeSkirt'):
        gp, gl, gr = [o.vertex_groups.get(n) or o.vertex_groups.new(name=n) for n in ('pelvis', 'thigh_l', 'thigh_r')]
        z_hem = W.get('_z_hem', z_knee)
        for v in o.data.vertices:
            p = o.matrix_world @ v.co; k = 0.75 * max(0.0, min(1.0, (z_hip + 0.02 - p.z) / max(0.05, z_hip + 0.02 - z_hem)))
            sx = max(0.0, min(1.0, 0.5 + p.x / 0.12))
            gp.add([v.index], 1.0 - k, 'REPLACE')
            if k * sx > 0: gl.add([v.index], k * sx, 'REPLACE')
            if k * (1 - sx) > 0: gr.add([v.index], k * (1 - sx), 'REPLACE')
    else:
        dt = o.modifiers.new('w', 'DATA_TRANSFER'); dt.object = skin_src; dt.use_vert_data = True; dt.data_types_verts = {'VGROUP_WEIGHTS'}
        dt.vert_mapping = 'POLYINTERP_NEAREST'; bpy.context.view_layer.objects.active = o; bpy.ops.object.modifier_apply(modifier='w')
        for o_ in bpy.data.objects: o_.select_set(False)
        o.select_set(True); bpy.ops.object.vertex_group_normalize_all(lock_active=False)   # the head's dropped facial groups
    mw = o.matrix_world.copy(); o.parent = arm; o.matrix_world = mw
    if not any(m.type == 'ARMATURE' for m in o.modifiers): o.modifiers.new('Armature', 'ARMATURE').object = arm
bpy.data.objects.remove(skin_src)
bpy.ops.wm.save_as_mainfile(filepath=OUT + '%s_wear.blend' % MID)
# head pieces go out on their own (<id>_headwear.fbx, same skeleton): in the clips the face animation turns the head mesh away from the
# body's head bone, so Unreal leader-poses them to the face component (cmd/headwear.py); mh_glb.py merges both files
def export(objs, f):
    for o in bpy.data.objects: o.select_set(False)
    for o in objs: o.select_set(True)
    arm.select_set(True); bpy.context.view_layer.objects.active = arm
    bpy.ops.export_scene.fbx(filepath=OUT + f, use_selection=True, object_types={'ARMATURE', 'MESH'}, add_leaf_bones=False,
                             use_armature_deform_only=False, bake_anim=False, mesh_smooth_type='FACE', axis_forward='-Y', axis_up='Z', global_scale=1.0,
                             apply_unit_scale=True)
export(parts, '%s_sportswear.fbx' % MID)
if head_parts: export(head_parts, '%s_headwear.fbx' % MID)
elif os.path.exists(OUT + '%s_headwear.fbx' % MID): os.remove(OUT + '%s_headwear.fbx' % MID)
log('exported', len(parts), 'parts +', len(head_parts), 'head pieces ->', OUT)
import json as _json
_cf = OUT + '%s_slot_colors.json' % MID; _cur = _json.load(open(_cf)) if os.path.exists(_cf) else {}
_cur.update({k: list(v) for k, v in COL.items()}); _json.dump(_cur, open(_cf, 'w'), indent=1)   # read by mh_outfit_mats.py / mh_glb.py

# ---- preview (Eevee): front / side / back / 3-4 + a head close-up
sk = bpy.data.materials.new('Skin'); sk.use_nodes = True; sk.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.55, 0.36, 0.25, 1)
body.data.materials.clear(); body.data.materials.append(sk); face.data.materials.clear(); face.data.materials.append(sk)
sc.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
sc.render.resolution_x, sc.render.resolution_y = 640, 1000
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (0.16, 0.17, 0.19, 1)
for nm, rot, e in (('key', (0.9, 0.2, 0.6), 4.0), ('fill', (1.1, 0, -2.2), 1.5), ('rim', (0.6, 0, 3.0), 2.5)):
    l = bpy.data.lights.new(nm, 'SUN'); l.energy = e; lo = bpy.data.objects.new(nm, l); lo.rotation_euler = rot; sc.collection.objects.link(lo)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam; cam.data.lens = 50
for nm, az, tgt, dist in (('front', -90, Vector((0, 0, 0.95)), 4.2), ('side', 0, Vector((0, 0, 0.95)), 4.2), ('back', 90, Vector((0, 0, 0.95)), 4.2),
                          ('q34', -45, Vector((0, 0, 0.95)), 4.2), ('head', -70, Vector((0, front_y, zb + 0.12)), 1.1)):
    a = math.radians(az); cam.location = tgt + Vector((math.cos(a), math.sin(a), 0.05)) * dist
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = OUT + 'wear_%s.png' % nm; bpy.ops.render.render(write_still=True)
log('preview rendered')
