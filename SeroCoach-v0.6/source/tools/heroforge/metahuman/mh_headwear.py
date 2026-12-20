# Head pieces fitted to the mentor's own head mesh (<export>/built/face.fbx + body.fbx skeleton) -> <export>/clothes/<id>_headwear.fbx
# (rigid on 'head'; cmd/headwear.py attaches it to the face's head socket in Unreal, mh_glb.py merges it into the app GLB) and
# close-up previews <export>/clothes/headwear_<view>.png. Replaces the head-piece part of mh_wear.py, whose spectacles used guessed eye
# positions when the body skeleton had no facial joints (they hung low and the temples floated) and whose headband sat 1.5 mm into
# the hair (strands poked through, the band read as a rigid ring).
#   SAGE   round brass spectacles: rims 11 mm in front of the eye surface (pushed forward if brow / cheek would touch), a bridge resting
#          on the nose, nose pads on its sides, temples tracing the side of the head 2.5 mm off the skin to the ear root, then down
#          behind the ear
#   HALE   18 mm yellow sweatband: inner face on the skull + hair allowance (smoothed around the head), 2.5 mm thick outward,
#          20 mm higher at the back
#   blender -b -P mh_headwear.py -- <id>
import bpy, bmesh, sys, os, math, json
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
MID = args[0] if args else 'sage'
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
OUT = ROOT + 'clothes/'; os.makedirs(OUT, exist_ok=True)
PIECES = {'hale': {'helmet': dict(slot='Helmet', gap=0.012)},   # user: HALE wears a safety helmet, not a headband
          'sage': {'glasses': dict(frame='Frame', lens='Lens', r=0.0215, wire=0.00125)}}.get(MID, {})
_cf = OUT + '%s_slot_colors.json' % MID
COL = {k: tuple(v) for k, v in (json.load(open(_cf)).items() if os.path.exists(_cf) else [])}
COL.setdefault('Band', ('E5BC39', 0.45)); COL.setdefault('Frame', ('B8975A', 0.22)); COL['Lens'] = ('F4F6F7', 0.05); COL.setdefault('Helmet', ('F2C200', 0.35))


def log(*a): print('[headwear]', *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.fbx(filepath=ROOT + 'built/body.fbx')
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
body = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
for o in [o for o in bpy.data.objects if o.type == 'MESH' and o is not body]: bpy.data.objects.remove(o)
J = lambda b: arm.matrix_world @ arm.data.bones[b].head_local
before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=ROOT + 'built/face.fbx')
_fo = list(set(bpy.data.objects) - before)
fa = next((o for o in _fo if o.type == 'ARMATURE'), None)
face = max((o for o in _fo if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
_mw = face.matrix_world.copy(); face.parent = None; face.matrix_world = _mw
for m in list(face.modifiers): face.modifiers.remove(m)
JF = lambda b: fa.matrix_world @ fa.data.bones[b].head_local
FV = np.array([face.matrix_world @ v.co for v in face.data.vertices])
# skin only (eyes, teeth, lashes and hidden parts are other material slots): material 0 = the head skin on MetaHuman face meshes
log('face materials', [m.name if m else None for m in face.data.materials])
skin_ix = sorted({k for p in face.data.polygons if p.material_index == 0 for k in p.vertices})
SK = FV[skin_ix]
log('skin verts %d of %d' % (len(SK), len(FV)))

COLM = {}


def mat(slot):
    if slot in COLM: return COLM[slot]
    m = bpy.data.materials.new(slot); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
    hx, r = COL[slot]; b.inputs['Base Color'].default_value = tuple((int(hx[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)) + (1,)
    b.inputs['Roughness'].default_value = r
    if slot == 'Frame': b.inputs['Metallic'].default_value = 0.85
    COLM[slot] = m; return m


def tube(nm, pts, r, slot, closed=False):
    cu = bpy.data.curves.new(nm, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = r; cu.bevel_resolution = 6; cu.use_fill_caps = True
    sp = cu.splines.new('NURBS' if len(pts) > 3 and not closed else 'POLY'); sp.points.add(len(pts) - 1); sp.use_cyclic_u = closed
    if sp.type == 'NURBS': sp.use_endpoint_u = True; sp.order_u = 3
    for i, p in enumerate(pts): sp.points[i].co = (p[0], p[1], p[2], 1)
    o = bpy.data.objects.new(nm, cu); sc.collection.objects.link(o); cu.materials.append(mat(slot))
    for x in bpy.context.selected_objects: x.select_set(False)
    o.select_set(True); bpy.context.view_layer.objects.active = o; bpy.ops.object.convert(target='MESH'); o.select_set(False)
    for p in o.data.polygons: p.use_smooth = True
    return o


def support(side, y, z, dy=0.004, dz=0.006):
    """outermost skin x on one side (side * x max) in a small y / z window, or None"""
    m = (np.abs(SK[:, 1] - y) < dy) & (np.abs(SK[:, 2] - z) < dz) & (SK[:, 0] * side > 0)
    return float((SK[m, 0] * side).max()) if m.any() else None


head_parts = []
# ---------------------------------------------------------------------------------------------------------------- spectacles
if 'glasses' in PIECES:
    G = PIECES['glasses']; R = G['r']; WIRE = G['wire']
    eyes = []
    for s in ('L', 'R'):
        b = next((n for n in ('FACIAL_%s_Eye' % s, 'FACIAL_%s_EyeParallel' % s) if fa and n in fa.data.bones), None)
        if not b: raise SystemExit('no eye joint in face.fbx')
        eyes.append(JF(b))
    log('eyes', [tuple(round(c, 4) for c in e) for e in eyes])
    rims = []
    for e in eyes:
        near = SK[(np.abs(SK[:, 0] - e.x) < 0.010) & (np.abs(SK[:, 2] - e.z) < 0.010)]
        lid_y = float(near[:, 1].min())                       # most forward skin around the eye (lids); MetaHuman faces -Y
        y = lid_y - 0.011
        ring = SK[((SK[:, 0] - e.x) ** 2 + (SK[:, 2] - (e.z - 0.001)) ** 2) < (R + 0.004) ** 2]
        if len(ring): y = min(y, float(ring[:, 1].min()) - 0.0025)   # brow / cheek inside the rim's reach: move the rim forward
        rims.append(Vector((e.x, y, e.z - 0.001)))
    yr = min(r.y for r in rims); rims = [Vector((r.x, yr, r.z)) for r in rims]   # one frame plane
    for i, c in enumerate(rims):
        pts = [c + Vector((R * math.cos(2 * math.pi * k / 96), 0, R * math.sin(2 * math.pi * k / 96))) for k in range(96)]
        head_parts.append(tube('Frame_rim%d' % i, pts, WIRE, G['frame'], closed=True))
        # clear lens in the rim (a gently curved disc, 1 mm thick; a glass material in Unreal: cmd/headwear.py) - no longer opaque
        bm = bmesh.new(); ring = []
        for k in range(96):
            a = 2 * math.pi * k / 96; ring.append(bm.verts.new(c + Vector(((R - WIRE * 0.4) * math.cos(a), 0, (R - WIRE * 0.4) * math.sin(a)))))
        ctr_v = bm.verts.new(c + Vector((0, -0.0012, 0)))            # slight outward bulge
        for k in range(96): bm.faces.new((ctr_v, ring[k], ring[(k + 1) % 96]))
        me = bpy.data.meshes.new('Lens%d' % i); bm.to_mesh(me); bm.free()
        ln = bpy.data.objects.new('Lens%d' % i, me); sc.collection.objects.link(ln); me.materials.append(mat(G['lens']))
        for pp in me.polygons: pp.use_smooth = True
        sol = ln.modifiers.new('t', 'SOLIDIFY'); sol.thickness = 0.001; sol.offset = 0
        bpy.context.view_layer.objects.active = ln; bpy.ops.object.modifier_apply(modifier='t'); head_parts.append(ln)
    zc = rims[0].z; inner = [c + Vector(((0 - c.x) / abs(c.x) * R, 0, 0.002)) for c in rims]
    nose = SK[(np.abs(SK[:, 0]) < 0.004) & (np.abs(SK[:, 2] - (zc + 0.004)) < 0.005)]
    nose_y = float(nose[:, 1].min()) if len(nose) else yr
    mid = Vector((0, min(yr, nose_y - 0.0015), zc + 0.007))      # rests on the nose bridge, never behind the skin
    head_parts.append(tube('Frame_bridge', [inner[0], (inner[0] + mid) / 2 + Vector((0, 0, 0.002)), mid, (inner[1] + mid) / 2 + Vector((0, 0, 0.002)), inner[1]],
                           WIRE * 1.1, G['frame']))
    for i, c in enumerate(rims):   # nose pads: on the nose sides, held by a short arm from the rim's inner lower edge
        side = 1 if c.x > 0 else -1
        zp = zc - 0.007; xs = [0.006, 0.008, 0.010]
        best = None
        for x in xs:
            m = (np.abs(SK[:, 0] - side * x) < 0.0025) & (np.abs(SK[:, 2] - zp) < 0.003)
            if m.any(): best = Vector((side * x, float(SK[m, 1].min()), zp)); break
        if best is None: continue
        pad = best + Vector((side * 0.0012, -0.0012, 0))
        root = c + Vector((-side * R * 0.75, 0, -R * 0.55))
        head_parts.append(tube('Frame_padarm%d' % i, [root, (root + pad) / 2 + Vector((0, 0.002, 0)), pad], WIRE * 0.8, G['frame']))
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.0032, segments=16, ring_count=8, location=pad)
        pd = bpy.context.active_object; pd.name = 'Frame_pad%d' % i; pd.scale = (0.45, 1.0, 1.35); pd.data.materials.append(mat(G['frame']))
        bpy.ops.object.transform_apply(scale=True); head_parts.append(pd)
    for i, c in enumerate(rims):   # temples: hinge at the outer rim, along the skull 2.5 mm off the skin, over the ear root, down behind it
        side = 1 if c.x > 0 else -1; S_ = 'L' if side > 0 else 'R'
        root = JF('FACIAL_%s_Ear' % S_) if fa and 'FACIAL_%s_Ear' % S_ in fa.data.bones else Vector((side * 0.075, eyes[i].y + 0.088, eyes[i].z - 0.03))
        hinge = c + Vector((side * R, 0, 0.004))
        z_end = root.z + 0.016                                   # the top of the ear's root, where a temple rests
        pts = [hinge, hinge + Vector((side * 0.005, 0.006, 0.0005))]
        y0, y1 = hinge.y + 0.012, root.y - 0.016                 # skull only: stop before the ear's front edge
        nseg = max(2, int((y1 - y0) / 0.010)); last = None
        for k in range(nseg + 1):
            t = k / nseg; y = y0 + (y1 - y0) * t; z = hinge.z + (z_end - hinge.z) * t
            sx = support(side, y, z)
            if sx is None: continue
            last = max(sx, last or 0.0) if t > 0.5 else sx        # never sink inwards behind the temple bone
            pts.append(Vector((side * (last + 0.0025), y, z)))
        for _ in range(3):   # a wire bends smoothly: average out the skin's small bumps (never closer to the skin than measured)
            for k in range(2, len(pts) - 1):
                xa = (pts[k - 1].x + pts[k].x + pts[k + 1].x) / 3
                pts[k] = Vector((side * max(abs(xa), abs(pts[k].x)), pts[k].y, pts[k].z))
        xe = max(last or abs(root.x), abs(root.x)) + 0.0025
        over = Vector((side * xe, root.y + 0.002, z_end))
        pts += [over, over + Vector((-side * 0.002, 0.011, -0.009)), over + Vector((-side * 0.004, 0.016, -0.024)), over + Vector((-side * 0.005, 0.012, -0.036))]
        head_parts.append(tube('Frame_temple%d' % i, pts, WIRE, G['frame']))
        log('temple %d: %d points, over the ear root at (%.3f, %.3f, %.3f)' % (i, len(pts), over.x, over.y, over.z))
    log('rims at y %.4f (lids %.4f), nose %.4f' % (yr, min(float(SK[(np.abs(SK[:, 0] - e.x) < 0.010) & (np.abs(SK[:, 2] - e.z) < 0.010)][:, 1].min()) for e in eyes), nose_y))

# ---------------------------------------------------------------------------------------------------------------- headband
if 'headband' in PIECES:
    B = PIECES['headband']
    zH = J('head').z + 0.105
    sl = SK[np.abs(SK[:, 2] - zH) < 0.004]
    c = (sl[:, :2].min(0) + sl[:, :2].max(0)) / 2   # bbox centre: the face is far denser than the back of the head (a vertex mean sat 5 cm forward)
    # the band rests ON the hair: the groom's card mesh (assembled_v2/Grooms/Hair_*_LOD0.fbx) is the hair's outer surface; where it
    # reaches further out than the skull + allowance, the band follows it (+2 mm). A fixed allowance buried the band inside the
    # strands in the Unreal renders (it never showed).
    import glob
    hf = sorted(glob.glob(ROOT + 'assembled_v2/Grooms/Hair_*_LOD0.fbx'))
    if hf:
        before_h = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=hf[0])
        HV = np.concatenate([np.array([o.matrix_world @ v.co for v in o.data.vertices]) for o in set(bpy.data.objects) - before_h if o.type == 'MESH'])
        for o in list(set(bpy.data.objects) - before_h): bpy.data.objects.remove(o)
        SK = np.concatenate([SK, HV - np.r_[0, 0, 0] * 0]) if len(HV) else SK
        log('hair cards %d verts from %s' % (len(HV), os.path.basename(hf[0])))
        B = dict(B, hair=0.002)
    n = 72; rings = []
    for dz in (-B['w'] / 2, B['w'] / 2):
        rr, zz = [], []
        for k in range(n):
            a = 2 * math.pi * k / n; d = np.array([math.cos(a), math.sin(a)]); z = zH + dz + 0.010 * math.sin(a)   # +y = back: tilted up
            s2 = SK[np.abs(SK[:, 2] - z) < 0.0025]
            rr.append(float(((s2[:, :2] - c) @ d).max()) if len(s2) else np.nan); zz.append(z)
        rr = np.array(rr); rr[np.isnan(rr)] = np.nanmean(rr)
        sm = np.convolve(np.r_[rr[-3:], rr, rr[:3]], np.ones(7) / 7, mode='same')[3:-3]   # smooth around the head (no bumps)
        rings.append([(c[0] + math.cos(2 * math.pi * k / n) * (sm[k] + B['hair']), c[1] + math.sin(2 * math.pi * k / n) * (sm[k] + B['hair']), zz[k]) for k in range(n)])
    bm = bmesh.new(); vs = [[bm.verts.new(p) for p in r] for r in rings]
    for k in range(n): bm.faces.new((vs[0][k], vs[0][(k + 1) % n], vs[1][(k + 1) % n], vs[1][k]))
    me = bpy.data.meshes.new('Headband'); bm.normal_update(); bm.to_mesh(me); bm.free()
    hb = bpy.data.objects.new('Headband', me); sc.collection.objects.link(hb); me.materials.append(mat(B['slot']))
    for p in me.polygons: p.use_smooth = True
    # normals outward, then thickness outward only (the inner face stays on the hair)
    bpy.context.view_layer.objects.active = hb; hb.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.mesh.normals_make_consistent(inside=False); bpy.ops.object.mode_set(mode='OBJECT')
    so = hb.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.0025; so.offset = 1.0; so.use_rim = True
    bv = hb.modifiers.new('b', 'BEVEL'); bv.width = 0.0010; bv.segments = 2
    for m in list(hb.modifiers): bpy.ops.object.modifier_apply(modifier=m.name)
    hb.select_set(False); head_parts.append(hb)
    log('headband at z %.3f, skull radius %.3f..%.3f + hair %.3f' % (zH, float(np.min(rr)), float(np.max(rr)), B['hair']))

if 'helmet' in PIECES:
    # safety helmet (hard hat): a convex shell over skull + hair (support function of the head and hair-card points, +12 mm for the
    # suspension), from a base line just above the brows / over the ears, 3 mm thick, a 45 mm peak at the front, a 10 mm rim
    # around, and a raised centre ridge
    Hm = PIECES['helmet']; import glob
    hf = sorted(glob.glob(ROOT + 'assembled_v2/Grooms/Hair_*_LOD0.fbx')); PTS = SK
    if hf:
        before_h = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=hf[0])
        HV = np.concatenate([np.array([o.matrix_world @ v.co for v in o.data.vertices]) for o in set(bpy.data.objects) - before_h if o.type == 'MESH'])
        for o in list(set(bpy.data.objects) - before_h): bpy.data.objects.remove(o)
        PTS = np.concatenate([SK, HV])
    eyes = [JF(b) for b in ('FACIAL_L_Eye', 'FACIAL_R_Eye') if fa and b in fa.data.bones]
    z_eye = sum(e.z for e in eyes) / len(eyes) if eyes else J('head').z + 0.06
    z_ear = (JF('FACIAL_L_Ear').z + 0.035) if fa and 'FACIAL_L_Ear' in fa.data.bones else z_eye + 0.0
    top = PTS[PTS[:, 2] > z_eye + 0.02]
    c = np.array([(top[:, 0].min() + top[:, 0].max()) / 2, (top[:, 1].min() + top[:, 1].max()) / 2, z_eye + 0.035])
    sup = lambda d: float(((PTS[PTS[:, 2] > z_eye - 0.01] - c) @ d).max()) + Hm['gap']
    z_brow = z_eye + 0.032
    def z_base(az):   # front (-y) just above the brows, sides / back over the ears
        fy = max(0.0, -math.sin(az)); return z_ear + (z_brow - z_ear) * fy ** 2
    NA, NE = 96, 28; grid = []
    for i in range(NA):
        az = 2 * math.pi * i / NA; row = []
        # lowest elevation whose shell point reaches the base line, then up to the crown
        lo = -0.6
        for _ in range(30):
            d = np.array([math.cos(lo) * math.cos(az), math.cos(lo) * math.sin(az), math.sin(lo)])
            if c[2] + d[2] * sup(d) >= z_base(az): break
            lo += 0.03
        for j in range(NE + 1):
            el = lo + (math.pi / 2 - 0.02 - lo) * (j / NE) ** 0.85
            d = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
            row.append(c + d * sup(d))
        grid.append(row)
    G_ = np.array(grid)   # NA x (NE+1) x 3
    for _ in range(4):   # smooth the shell (hair cards are lumpy): average over neighbours, never inward
        avg = (np.roll(G_, 1, 0) + np.roll(G_, -1, 0) + G_) / 3
        avg[:, 1:-1] = (avg[:, :-2] + avg[:, 1:-1] + avg[:, 2:]) / 3
        rad_o = np.linalg.norm(G_ - c, axis=2); rad_a = np.linalg.norm(avg - c, axis=2)
        G_ = c + (avg - c) * (np.maximum(rad_o, rad_a) / np.maximum(rad_a, 1e-6))[..., None]
    bm = bmesh.new(); V_ = [[bm.verts.new(tuple(p)) for p in row] for row in G_]
    apex = bm.verts.new(tuple(c + np.array([0, 0, 1.0]) * sup(np.array([0, 0, 1.0]))))
    for i in range(NA):
        for j in range(NE): bm.faces.new((V_[i][j], V_[(i + 1) % NA][j], V_[(i + 1) % NA][j + 1], V_[i][j + 1]))
        bm.faces.new((V_[i][NE], V_[(i + 1) % NA][NE], apex))
    # brim: from the base ring outward (peak at the front), sloping slightly down
    B_ = []
    for i in range(NA):
        az = 2 * math.pi * i / NA; fy = max(0.0, -math.sin(az)); p = G_[i][0]
        out = np.array([p[0] - c[0], p[1] - c[1], 0]); out /= max(1e-6, np.linalg.norm(out))
        w = 0.010 + 0.035 * fy ** 1.6
        B_.append(bm.verts.new(tuple(p + out * w + np.array([0, 0, -0.006 - 0.006 * fy]))))
    for i in range(NA): bm.faces.new((B_[i], B_[(i + 1) % NA], V_[(i + 1) % NA][0], V_[i][0]))
    me = bpy.data.meshes.new('Helmet'); bm.normal_update(); bm.to_mesh(me); bm.free()
    hm = bpy.data.objects.new('Helmet', me); sc.collection.objects.link(hm); me.materials.append(mat(Hm['slot']))
    for p in me.polygons: p.use_smooth = True
    bpy.context.view_layer.objects.active = hm; hm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.mesh.normals_make_consistent(inside=False); bpy.ops.object.mode_set(mode='OBJECT')
    so = hm.modifiers.new('t', 'SOLIDIFY'); so.thickness = 0.003; so.offset = 1.0; so.use_rim = True
    bv = hm.modifiers.new('b', 'BEVEL'); bv.width = 0.0012; bv.segments = 2; bv.limit_method = 'ANGLE'
    for m in list(hm.modifiers): bpy.ops.object.modifier_apply(modifier=m.name)
    hm.select_set(False); head_parts.append(hm)
    ridge = [G_[NA * 3 // 4][j] for j in range(2, NE + 1)] + [np.asarray(apex.co) if False else c + np.array([0, 0, 1.0]) * sup(np.array([0, 0, 1.0]))] + [G_[NA // 4][j] for j in range(NE, 1, -1)]
    ridge = [Vector(tuple(p + (p - c) / np.linalg.norm(p - c) * 0.0035)) for p in ridge]
    head_parts.append(tube('Helmet_ridge', ridge, 0.004, Hm['slot']))
    log('helmet: base front %.3f sides %.3f, crown %.3f, gap %.3f' % (z_brow, z_ear, c[2] + sup(np.array([0, 0, 1.0])), Hm['gap']))

if not head_parts:
    raise SystemExit('no head pieces for ' + MID)
# ---- rigid on the body skeleton's head bone, exported like mh_wear.py
for o in head_parts:
    g = o.vertex_groups.new(name='head'); g.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
    mw = o.matrix_world.copy(); o.parent = arm; o.matrix_world = mw
    o.modifiers.new('Armature', 'ARMATURE').object = arm
for o in bpy.data.objects: o.select_set(False)
for o in head_parts: o.select_set(True)
arm.select_set(True); bpy.context.view_layer.objects.active = arm
if os.path.exists(OUT + '%s_headwear.fbx' % MID):
    import shutil; shutil.copy2(OUT + '%s_headwear.fbx' % MID, OUT + '%s_headwear_prev.fbx' % MID)
bpy.ops.export_scene.fbx(filepath=OUT + '%s_headwear.fbx' % MID, use_selection=True, object_types={'ARMATURE', 'MESH'}, add_leaf_bones=False,
                         use_armature_deform_only=False, bake_anim=False, mesh_smooth_type='FACE', axis_forward='-Y', axis_up='Z', global_scale=1.0,
                         apply_unit_scale=True)
log('exported', len(head_parts), 'head pieces ->', OUT + '%s_headwear.fbx' % MID)

# ---- close-up previews (Eevee): front, side, 3/4
sk = bpy.data.materials.new('Skin'); sk.use_nodes = True; sk.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.55, 0.36, 0.25, 1)
face.data.materials.clear(); face.data.materials.append(sk)
body.hide_render = True
sc.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
sc.render.resolution_x, sc.render.resolution_y = 700, 700
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (0.16, 0.17, 0.19, 1)
for nm, rot, e in (('key', (0.9, 0.2, 0.6), 4.0), ('fill', (1.1, 0, -2.2), 1.5), ('rim', (0.6, 0, 3.0), 2.5)):
    l = bpy.data.lights.new(nm, 'SUN'); l.energy = e; lo = bpy.data.objects.new(nm, l); lo.rotation_euler = rot; sc.collection.objects.link(lo)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam; cam.data.lens = 85
tgt = J('head') + Vector((0, -0.04, 0.08 if ('headband' in PIECES or 'helmet' in PIECES) else 0.06))
for nm, az in (('front', -90), ('side', 0), ('q34', -45), ('top', -60)):
    a = math.radians(az); el = 0.55 if nm == 'top' else 0.04
    cam.location = tgt + Vector((math.cos(a), math.sin(a), el)) * (0.7 if 'helmet' in PIECES else 0.55)
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = OUT + 'headwear_%s.png' % nm; bpy.ops.render.render(write_still=True)
log('previews', OUT + 'headwear_*.png')
