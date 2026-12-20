# KADE's wardrobe (SEROBRO spec rev 4, garment sheet p.15) built on his own body (<export>/built/body.fbx, cmd/expmesh.py):
#   trousers  tapered charcoal #303735, from the waist to just above the ankle (into the boots)
#   robe      olive-grey #62695F cross-front robe: fitted torso shell, sleeves loose at the upper arm narrowing to the wrist, an A-line
#             skirt from the waist to ~8 cm below the knee with side slits from 15 cm below the hip; 5 cm charcoal diagonal facing
#             from the character's left shoulder to the right waist (left front over right) with 3 mm brass trim #A88C52 on its edges
#   collar    3 cm charcoal stand collar of the inner tunic
#   belt      8 cm fabric belt over the robe, low-profile brass closure right of centre
# The boots come from mh_shoes.py (SERO_SHOE_STYLE=boot) and are merged into the same FBX here when present.
# Skinned to the body skeleton: torso / sleeves / trousers by the nearest skin; the skirt by a pelvis -> thigh blend (no tearing
# between the legs). Writes <export>/clothes/<id>_robe.blend, <id>_sportswear.fbx (the file the Unreal import / mh_glb.py use)
# and a Blender preview sheet clothes/robe_<view>.png.
#   blender -b -P mh_robe.py -- <id>
import bpy, bmesh, sys, os, math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
MID = args[0] if args else 'kade'
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
OUT = ROOT + 'clothes/'; os.makedirs(OUT, exist_ok=True)
COL = {'Robe': ('62695F', 0.85), 'RobeFacing': ('303735', 0.8), 'Tunic': ('303735', 0.8), 'Trousers': ('303735', 0.85),
       'Belt': ('3A3F3A', 0.8), 'Brass': ('A88C52', 0.45)}


def log(*a): print('[robe]', *a, flush=True)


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
    if slot == 'Brass': b.inputs['Metallic'].default_value = 0.85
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


def shell(nm, keep_v, off, thick, mats, mat_of=None, zcut=None, smooth=6, src=None):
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
    inner = [v for v in bm.verts if not v.is_boundary]
    for it in range(smooth):   # drape: cloth bridges the muscle relief; never closer to the skin than 70 % of its offset
        bmesh.ops.smooth_vert(bm, verts=inner, factor=0.8, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        if it % 4 == 3 or it == smooth - 1:
            for v in bm.verts:
                q, n_, i_, d = body_tree.find_nearest(v.co)
                if q is None or d > 0.08: continue   # far from the skin (sleeve ends, the gap between the legs): leave it
                want = 0.5 * off(v.co)
                if (v.co - q).dot(Vector(n_) * NSG) < want: v.co = q + Vector(n_) * NSG * want
    far = [v for v in bm.verts if (body_tree.find_nearest(v.co)[3] or 0) > 0.09]   # strays (a vertex snapped across a gap)
    if far: bmesh.ops.delete(bm, geom=far, context='VERTS'); log(nm, 'dropped', len(far), 'stray verts')
    o = new_obj(nm, bm, mats)
    if mat_of:
        for p in o.data.polygons: p.material_index = mat_of(p.center, p.normal)
    so = o.modifiers.new('t', 'SOLIDIFY'); so.thickness = thick; so.offset = -1.0; so.use_even_offset = True; so.use_rim = True
    apply_mods(o); return o


parts = []
front_y = J('spine_03').y   # MetaHuman faces -Y: front is y < front_y

# ---- trousers: waist to just above the ankle, tapering (12 mm ease at the thigh -> 6 mm at the calf)
tr_keep = (V[:, 2] < z_waist + 0.02) & (V[:, 2] > z_ank + 0.03) & ~HANDS & ~ARMS & (np.abs(V[:, 0]) < 0.30)
off_tr = lambda p: float(np.interp(p.z, [z_ank, z_knee, z_hip, z_waist], [0.007, 0.008, 0.013, 0.008]))
tro = shell('Trousers', tr_keep, off_tr, 0.0018, ['Trousers'], zcut=(z_ank + 0.06, z_waist - 0.005), smooth=20)
parts.append(tro)

# ---- robe upper: neck base to the waist + sleeves to the wrist
def wrist_side(p):   # True beyond the wrist (hand side) for either arm
    for s in ('l', 'r'):
        w, e = J('hand_' + s), J('lowerarm_' + s); ax = (w - e).normalized()
        if (p - w).dot(ax) > -0.015 and (p - e).length < (w - e).length + 0.08: return True
    return False
rb_keep = (V[:, 2] > z_waist - 0.04) & ~HANDS & ~LEGS
rb_keep &= np.array([not wrist_side(Vector(p)) for p in V])
def off_rb(p):
    up_arm = max(0.0, abs(p.x) - abs(J('upperarm_l').x) + 0.02)   # how far out along the arm
    sleeve = float(np.interp(up_arm, [0.0, 0.08, 0.20, 0.32, 0.45], [0.020, 0.034, 0.034, 0.022, 0.012]))
    torso = 0.020 + 0.010 * max(0.0, min(1.0, (z_sp3 - p.z) / max(0.05, z_sp3 - z_waist)))   # a little looser over the belly
    return sleeve if abs(p.x) > abs(J('upperarm_l').x) + 0.01 else torso   # over src_torso(): no lift to clear the head skirt
# cross-front facing: a 5 cm band on the front from the character's left shoulder (+x) to the right waist (-x)
A = Vector((J('clavicle_l').x * 0.55, front_y - 0.1, float(V[:, 2].max()) - 0.02)); B = Vector((-0.11, front_y - 0.1, z_waist + 0.02))
dvec = (B - A); dvec.y = 0; dvec.normalize(); nrm = Vector((-dvec.z, 0, dvec.x))   # in-plane normal of the diagonal (x-z)
def band_d(p): q = Vector((p.x - A.x, 0, p.z - A.z)); return q.dot(nrm)
def robe_mat(c, n):
    if c.y < front_y - 0.02 and abs(band_d(c)) < 0.03 and z_waist < c.z < A.z + 0.01: return 1   # not up the neck
    return 0
# the robe runs over the body + head skirt (src_torso) up to a clean edge on the neck, where the stand collar sits; the old yoke loft
# from the body's neck hole left skin windows on both shoulder tops
z_jaw = J('neck_01').z
# the neck edge: level at the neck base + 20 mm (tilted / dipped cuts tried 2026-11-19 cut the flaring neck base and opened a wide,
# ragged scoop); the stand collar on it dips 16 mm at the front instead, clearing the chin
NE_B = (0.0, z_jaw + 0.02); z_ne = lambda y: NE_B[1]; NE_PLANE = [((0.0, 0.0, NE_B[1]), (0.0, 0.0, 1.0))]
z_nedge = NE_B[1]   # its highest point (src_torso keeps the head skirt below it)

src, FX = src_torso(z_nedge + 0.015)
robe_up = shell('RobeUpper', np.concatenate([rb_keep, np.ones(len(FX), bool)]), off_rb, 0.003, ['Robe', 'RobeFacing'], robe_mat,
                zcut=(z_waist - 0.03, NE_PLANE), smooth=160, src=src)
parts.append(robe_up)
# brass trim along both edges of the facing: walk the robe surface along the band edges
up_tree = BVHTree.FromObject(robe_up, bpy.context.evaluated_depsgraph_get())
for sgn in (-1, 1):
    pts = []
    for t in np.linspace(0, 1, 40):
        q = A.lerp(B, t) + nrm * (0.03 * sgn); o = Vector((q.x, front_y - 0.4, q.z))
        hit = up_tree.ray_cast(o, Vector((0, 1, 0)), 0.6)
        if hit[0] is not None: pts.append(hit[0] + Vector((0, -0.0012, 0)))
    if len(pts) > 5: parts.append(tube('Brass_trim%d' % (sgn > 0), pts, 0.0015, 'Brass'))

# ---- skirt: lofted rings from the waist to ~8 cm below the knee, A-line, side slits from 15 cm below the hip
z_hem = z_knee - 0.08; z_slit = z_hip - 0.15; NR = 96
zs = np.linspace(z_waist - 0.02, z_hem, 28)
rings = []
for z in zs:
    sl = V[(np.abs(V[:, 2] - z) < 0.012) & ~HANDS & ~ARMS]
    if len(sl) < 8: sl = V[(np.abs(V[:, 2] - z) < 0.03) & ~HANDS & ~ARMS]
    if len(sl) < 8: log('skirt slice empty at z %.3f (all %d, hands %d, arms %d)' % (z, (np.abs(V[:, 2] - z) < 0.03).sum(), HANDS.sum(), ARMS.sum())); sl = V[np.abs(V[:, 2] - z) < 0.03]
    cxy = sl[:, :2].mean(0)
    ease = float(np.interp(z, [z_hem, z_hip - 0.05, z_waist], [0.075, 0.035, 0.018]))
    ring = []
    for k in range(NR):
        a = 2 * math.pi * k / NR - math.pi / 2         # k=0 at the front (-y)
        d = np.array([math.cos(a), math.sin(a)])
        r = (sl[:, :2] - cxy) @ d                       # support function of the slice in direction d
        ring.append(cxy + d * (r.max() + ease))
    rings.append(np.array(ring))
rings = np.array(rings)
for _ in range(12):   # smooth each ring around and the rings along z (the slice support jumps where the hands / legs separate)
    rings = (np.roll(rings, 1, 1) + 2 * rings + np.roll(rings, -1, 1)) / 4
    rings[1:-1] = (rings[:-2] + 2 * rings[1:-1] + rings[2:]) / 4
bm = bmesh.new(); grid = [[bm.verts.new((p[0], p[1], z)) for p in ring] for ring, z in zip(rings, zs)]
side_k = (NR // 4, 3 * NR // 4)   # k of the two sides (x extremes)
for i in range(len(zs) - 1):
    for k in range(NR):
        if zs[i + 1] < z_slit and any(k == s or k == s - 1 for s in side_k): continue   # slit: leave the side seam open
        bm.faces.new((grid[i][k], grid[i][(k + 1) % NR], grid[i + 1][(k + 1) % NR], grid[i + 1][k]))
skirt = new_obj('RobeSkirt', bm, ['Robe'])
# a little drape: a soft wave in the hem so it does not read as a rigid cone
for v in skirt.data.vertices:
    t = max(0.0, (z_hip - v.co.z) / max(0.05, z_hip - z_hem)); a = math.atan2(v.co.y, v.co.x)
    c = Vector((v.co.x, v.co.y, 0)); r = c.length
    if r > 1e-6: v.co += (c / r) * (0.006 * t * math.sin(11 * a))
so = skirt.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.003; so.offset = -1.0; so.use_rim = True
sd = skirt.modifiers.new('s', 'SUBSURF'); sd.levels = 1
apply_mods(skirt); parts.append(skirt)

# ---- stand collar (inner tunic): a 3 cm band around the neck base, 6 mm off the skin
# stand collar on the robe's neck edge: rows sized from the neck at z_top, just outside the robe's 20 mm neck ease, 16 mm front dip
z_top = NE_B[1]; nk = FV[np.abs(FV[:, 2] - z_top) < 0.008]; ncx = nk[:, :2].mean(0); nk = nk[np.linalg.norm(nk[:, :2] - ncx, axis=1) < 0.10]
bm = bmesh.new(); rows = []
for j, z in enumerate((z_top - 0.005, z_top + 0.028)):
    row = []
    for k in range(48):
        a = 2 * math.pi * k / 48; d = np.array([math.cos(a), math.sin(a)]); r = ((nk[:, :2] - ncx) @ d).max() + 0.024 - 0.002 * j
        row.append(bm.verts.new((ncx[0] + d[0] * r, ncx[1] + d[1] * r, z - j * 0.016 * max(0.0, -math.sin(a)) ** 2)))
    rows.append(row)
for k in range(48): bm.faces.new((rows[0][k], rows[0][(k + 1) % 48], rows[1][(k + 1) % 48], rows[1][k]))
col = new_obj('Collar_tunic', bm, ['Tunic'])
so = col.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.003; so.use_rim = True; apply_mods(col); parts.append(col)

# ---- belt: 8 cm band over the robe at the waist, brass closure right of centre (character's right = -x)
bm = bmesh.new(); rows = []
for z in (z_waist - 0.045, z_waist + 0.035):
    sl = V[(np.abs(V[:, 2] - z) < 0.01) & ~HANDS & ~ARMS]; cxy = sl[:, :2].mean(0); row = []
    for k in range(64):
        a = 2 * math.pi * k / 64; d = np.array([math.cos(a), math.sin(a)]); r = ((sl[:, :2] - cxy) @ d).max() + 0.042
        row.append(bm.verts.new((cxy[0] + d[0] * r, cxy[1] + d[1] * r, z)))
    rows.append(row)
for k in range(64): bm.faces.new((rows[0][k], rows[0][(k + 1) % 64], rows[1][(k + 1) % 64], rows[1][k]))
belt = new_obj('Belt', bm, ['Belt'])
so = belt.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.004; so.use_rim = True
bv = belt.modifiers.new('b', 'BEVEL'); bv.width = 0.002; bv.segments = 2
apply_mods(belt); parts.append(belt)
bt = BVHTree.FromObject(belt, bpy.context.evaluated_depsgraph_get())
hit = bt.ray_cast(Vector((-0.045, front_y - 0.5, z_waist - 0.005)), Vector((0, 1, 0)), 1.0)
if hit[0] is not None:
    bpy.ops.mesh.primitive_cube_add(size=1, location=hit[0] + Vector((0, -0.004, 0)))
    cl = bpy.context.active_object; cl.name = 'Brass_closure'; cl.scale = (0.042, 0.008, 0.030)
    b2 = cl.modifiers.new('b', 'BEVEL'); b2.width = 0.004; b2.segments = 3; apply_mods(cl)
    cl.data.materials.append(mat('Brass')); [setattr(p, 'use_smooth', True) for p in cl.data.polygons]; parts.append(cl)

# ---- boots from mh_shoes.py (SERO_SHOE_STYLE=boot) into the same skeleton
BOOTS = OUT + '%s_boots.fbx' % MID
if os.path.exists(BOOTS):
    before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=BOOTS)
    new = list(set(bpy.data.objects) - before)
    for o in [o for o in new if o.type == 'MESH']:
        mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw   # keep the world size (the FBX armature carries 0.01)
        for m in list(o.modifiers): o.modifiers.remove(m)
        parts.append(o)
    for o in [o for o in new if o.type == 'ARMATURE']: bpy.data.objects.remove(o)
    log('boots merged')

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
# ---- skinning: nearest skin for everything; the skirt by pelvis -> thighs with height (no tearing between the legs)
for o in parts:
    if o.vertex_groups: [o.vertex_groups.remove(g) for g in list(o.vertex_groups)]
    for g in body.vertex_groups: o.vertex_groups.new(name=g.name)
    if o.name.startswith('RobeSkirt'):
        gp, gl, gr = [o.vertex_groups.get(n) or o.vertex_groups.new(name=n) for n in ('pelvis', 'thigh_l', 'thigh_r')]   # the bones exist even when the skin weights sit on their twist bones
        for v in o.data.vertices:
            p = o.matrix_world @ v.co; k = 0.75 * max(0.0, min(1.0, (z_hip + 0.02 - p.z) / max(0.05, z_hip + 0.02 - z_hem)))
            sx = max(0.0, min(1.0, 0.5 + p.x / 0.12))   # 1 = left leg (+x)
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
bpy.ops.wm.save_as_mainfile(filepath=OUT + '%s_robe.blend' % MID)
for o in bpy.data.objects: o.select_set(False)
for o in parts: o.select_set(True)
arm.select_set(True); bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.fbx(filepath=OUT + '%s_sportswear.fbx' % MID, use_selection=True, object_types={'ARMATURE', 'MESH'}, add_leaf_bones=False,
                         use_armature_deform_only=False, bake_anim=False, mesh_smooth_type='FACE', axis_forward='-Y', axis_up='Z', global_scale=1.0,
                         apply_unit_scale=True)
log('exported', len(parts), 'parts ->', OUT + '%s_sportswear.fbx' % MID)

# ---- preview (Eevee): front / side / back / 3-4, plain skin
sk = bpy.data.materials.new('Skin'); sk.use_nodes = True; sk.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.55, 0.36, 0.25, 1)
body.data.materials.clear(); body.data.materials.append(sk); face.data.materials.clear(); face.data.materials.append(sk)
sc.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
sc.render.resolution_x, sc.render.resolution_y = 640, 1000
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (0.16, 0.17, 0.19, 1)
for nm, rot, e in (('key', (0.9, 0.2, 0.6), 4.0), ('fill', (1.1, 0, -2.2), 1.5), ('rim', (0.6, 0, 3.0), 2.5)):
    l = bpy.data.lights.new(nm, 'SUN'); l.energy = e; lo = bpy.data.objects.new(nm, l); lo.rotation_euler = rot; sc.collection.objects.link(lo)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam; cam.data.lens = 50
tgt = Vector((0, 0, 0.95))
for nm, az in (('front', -90), ('side', 0), ('back', 90), ('q34', -45)):
    a = math.radians(az); cam.location = tgt + Vector((math.cos(a), math.sin(a), 0.05)) * 4.2
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = OUT + 'robe_%s.png' % nm; bpy.ops.render.render(write_still=True)
log('preview rendered')
