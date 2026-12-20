# Converts an assembled MetaHuman mentor (models/unreal/export/<id>/assembled, from mh_mentor.py) into the app's avatar format:
# deps/avatars/mh_<id>.glb with the template skeleton (deps/avatars/mpfb.glb: Mixamo bone names AND rest orientations, so the motion
# library plays unchanged), the face mesh with ARKit + viseme + tongueOut shape keys, hair/brow/beard cards, outfit and web textures.
#   blender -b -P mh_glb.py -- <id> [hair hex] [outfit_top hex] [outfit_bottom hex]
# Steps: repose the MetaHuman limbs onto the template's A-pose -> build the template skeleton at the MetaHuman joint positions ->
# fold the ~1200 MetaHuman bones' skin weights onto their nearest template bone -> ARKit shapes from the baked rig-logic animation
# (<name>_ARKit.fbx + arkit_frames.txt, mh_arkit.py) -> visemes as ARKit mixes -> cards follow the face shapes -> textures -> GLB.
import bpy, bmesh, sys, os, math
import numpy as np
from mathutils import Vector, Matrix, kdtree

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
MID = args[0] if args else 'nova'
LOOK = {'nova': ('C49A4E', 'E9C987', '6E5034'), 'kade': ('17130F', None, '17130F'), 'sage': ('A8A6A2', None, '8E8B86'),
        'vessa': ('A09A92', None, '8A847D'), 'hale': ('1A1614', None, '1A1614')}   # as in the Unreal clips   # hot golden blonde, honey highlights, light-brown carved brows (UE groom settings)
HAIR = args[1] if len(args) > 1 else LOOK.get(MID, ('654532',))[0]
HAIR_HI = LOOK[MID][1] if MID in LOOK and len(args) <= 1 else None
BROW = LOOK[MID][2] if MID in LOOK else HAIR
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/'
A = ROOT + 'models/unreal/export/%s/%s/' % (MID, os.environ.get('SERO_ASM', 'assembled'))   # assembled_v2: the Cinematic build's meshes
TEX = ROOT + 'models/unreal/export/%s/web/' % MID
OUTGLB = ROOT + 'deps/avatars/%s.glb' % ('mh_' + MID if MID in ('nova', 'kade', 'hale', 'sage', 'vessa') else 'test_mh_' + MID)
TEMPLATE = ROOT + 'deps/avatars/mpfb.glb'
name = 'MH_' + MID.capitalize()
os.makedirs(TEX, exist_ok=True)

# template (Mixamo) bone -> MetaHuman bone whose joint gives its head position
HEAD_AT = {'Hips': 'pelvis', 'Spine': 'spine_01', 'Spine1': 'spine_03', 'Spine2': 'spine_04', 'Neck': 'neck_01', 'Head': 'head'}
for s, u in (('Left', 'l'), ('Right', 'r')):
    HEAD_AT.update({s + 'Shoulder': 'clavicle_' + u, s + 'Arm': 'upperarm_' + u, s + 'ForeArm': 'lowerarm_' + u, s + 'Hand': 'hand_' + u,
                    s + 'UpLeg': 'thigh_' + u, s + 'Leg': 'calf_' + u, s + 'Foot': 'foot_' + u, s + 'ToeBase': 'ball_' + u})
    for f, g in (('Index', 'index'), ('Middle', 'middle'), ('Ring', 'ring'), ('Pinky', 'pinky'), ('Thumb', 'thumb')):
        for i in (1, 2, 3): HEAD_AT['%sHand%s%d' % (s, f, i)] = '%s_0%d_%s' % (g, i, u)
# MetaHuman bone -> template bone for skin weights (anything unlisted walks up its parents until it reaches one of these)
WEIGHT_TO = {v: k for k, v in HEAD_AT.items()}
WEIGHT_TO.update({'spine_02': 'Spine', 'spine_05': 'Spine2', 'neck_02': 'Neck', 'FACIAL_L_Eye': 'LeftEye', 'FACIAL_R_Eye': 'RightEye'})
# limbs reposed to the template's directions (bone, MetaHuman child joint that gives its direction)
REPOSE = []
for s, u in (('Left', 'l'), ('Right', 'r')):
    REPOSE += [(s + 'Arm', 'lowerarm_' + u), (s + 'ForeArm', 'hand_' + u), (s + 'UpLeg', 'calf_' + u), (s + 'Leg', 'foot_' + u), (s + 'Foot', 'ball_' + u)]
TCHILD = {'LeftArm': 'LeftForeArm', 'LeftForeArm': 'LeftHand', 'LeftUpLeg': 'LeftLeg', 'LeftLeg': 'LeftFoot', 'LeftFoot': 'LeftToeBase'}
TCHILD.update({k.replace('Left', 'Right'): v.replace('Left', 'Right') for k, v in TCHILD.items()})

# Oculus visemes (TalkingHead's names) as ARKit mixes
VISEMES = {
    'viseme_sil': {}, 'viseme_PP': {'mouthPressLeft': .5, 'mouthPressRight': .5, 'mouthRollLower': .3, 'mouthRollUpper': .2},
    'viseme_FF': {'mouthRollLower': .55, 'mouthUpperUpLeft': .25, 'mouthUpperUpRight': .25, 'jawOpen': .08},
    'viseme_TH': {'jawOpen': .15, 'tongueOut': .35, 'mouthStretchLeft': .1, 'mouthStretchRight': .1},
    'viseme_DD': {'jawOpen': .22, 'mouthStretchLeft': .2, 'mouthStretchRight': .2, 'mouthUpperUpLeft': .1, 'mouthUpperUpRight': .1},
    'viseme_kk': {'jawOpen': .25, 'mouthStretchLeft': .3, 'mouthStretchRight': .3},
    'viseme_CH': {'mouthFunnel': .45, 'mouthPucker': .2, 'jawOpen': .18, 'mouthUpperUpLeft': .15, 'mouthUpperUpRight': .15},
    'viseme_SS': {'mouthStretchLeft': .35, 'mouthStretchRight': .35, 'mouthSmileLeft': .15, 'mouthSmileRight': .15, 'jawOpen': .08},
    'viseme_nn': {'jawOpen': .15, 'mouthStretchLeft': .15, 'mouthStretchRight': .15, 'mouthClose': .1},
    'viseme_RR': {'mouthPucker': .35, 'mouthFunnel': .3, 'jawOpen': .15},
    'viseme_aa': {'jawOpen': .55, 'mouthLowerDownLeft': .25, 'mouthLowerDownRight': .25, 'mouthUpperUpLeft': .1, 'mouthUpperUpRight': .1},
    'viseme_E': {'jawOpen': .3, 'mouthStretchLeft': .35, 'mouthStretchRight': .35, 'mouthSmileLeft': .15, 'mouthSmileRight': .15},
    'viseme_I': {'jawOpen': .18, 'mouthSmileLeft': .35, 'mouthSmileRight': .35, 'mouthStretchLeft': .25, 'mouthStretchRight': .25},
    'viseme_O': {'jawOpen': .35, 'mouthFunnel': .6, 'mouthPucker': .15},
    'viseme_U': {'mouthPucker': .75, 'mouthFunnel': .2, 'jawOpen': .12},
}
ARKIT = ['browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight', 'cheekPuff', 'cheekSquintLeft',
         'cheekSquintRight', 'eyeBlinkLeft', 'eyeBlinkRight', 'eyeLookDownLeft', 'eyeLookDownRight', 'eyeLookInLeft', 'eyeLookInRight',
         'eyeLookOutLeft', 'eyeLookOutRight', 'eyeLookUpLeft', 'eyeLookUpRight', 'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft',
         'eyeWideRight', 'jawForward', 'jawLeft', 'jawOpen', 'jawRight', 'mouthClose', 'mouthDimpleLeft', 'mouthDimpleRight',
         'mouthFrownLeft', 'mouthFrownRight', 'mouthFunnel', 'mouthLeft', 'mouthLowerDownLeft', 'mouthLowerDownRight', 'mouthPressLeft',
         'mouthPressRight', 'mouthPucker', 'mouthRight', 'mouthRollLower', 'mouthRollUpper', 'mouthShrugLower', 'mouthShrugUpper',
         'mouthSmileLeft', 'mouthSmileRight', 'mouthStretchLeft', 'mouthStretchRight', 'mouthUpperUpLeft', 'mouthUpperUpRight',
         'noseSneerLeft', 'noseSneerRight', 'tongueOut']


def log(*a): print('[mh_glb]', *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def imp(path):
    before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:   # keep LOD0 only
        if o.type == 'MESH' and '_LOD' in o.name and not o.name.split('_LOD')[-1].startswith('0'): bpy.data.objects.remove(o)
    return [o for o in bpy.data.objects if o not in before]


def arm_of(objs): return next(o for o in objs if o.type == 'ARMATURE')
def meshes(objs): return [o for o in objs if o.type == 'MESH']


body_objs = imp(A + 'Body/SKM_%s_BodyMesh.fbx' % name); body_arm = arm_of(body_objs); body = meshes(body_objs)[0]
face_objs = imp(A + 'Face/SKM_%s_FaceMesh.fbx' % name); face_arm = arm_of(face_objs); face = meshes(face_objs)[0]
if face.data.shape_keys:   # a joints + blend-shapes rig exports ~850 MetaHuman correctives: the app drives only the ARKit / viseme set below
    log('dropping', len(face.data.shape_keys.key_blocks), 'imported face shape keys'); face.shape_key_clear()
# the head mesh's collarbone "skirt" can poke through a crew neck: tuck it SERO_TUCK_CM inward (as cmd/neckmask_mat.py does in Unreal).
# 0 by default since NOVA's 2026-11-17 body (no upper-back hump): the collar sits clean; the old body needed 2.5
TUCK = float(os.environ.get('SERO_TUCK_CM', '0')) / 100.0
NP = ROOT + 'models/unreal/export/%s/built/neck_push.png' % MID
if TUCK and os.path.exists(NP):
    im = bpy.data.images.load(NP); W_, H_ = im.size; px = np.array(im.pixels[:], np.float32).reshape(H_, W_, im.channels)[..., 0]
    uvl = face.data.uv_layers[0].data; w = np.zeros(len(face.data.vertices), np.float32)
    other = set(v for poly in face.data.polygons if poly.material_index != 0 for v in poly.vertices)   # eyes / teeth / lashes share UV space
    for poly in face.data.polygons:
        if poly.material_index != 0: continue   # skin only
        for li, vi in zip(poly.loop_indices, poly.vertices):
            if vi in other: continue
            u, v = uvl[li].uv; w[vi] = max(w[vi], px[min(H_ - 1, max(0, int(v * H_))), min(W_ - 1, max(0, int(u * W_)))])
    mw = face.matrix_world; inv = mw.inverted(); idx = np.flatnonzero(w > 0.01)
    P = [mw @ face.data.vertices[i].co for i in idx]
    cx = sum(p.x for p in P) / max(1, len(P)); cy = sum(p.y for p in P) / max(1, len(P))   # neck axis (the skirt rings it)
    for i, p in zip(idx, P):   # inward, horizontally toward the neck axis (vertex normals tear along UV seams)
        d = Vector((cx - p.x, cy - p.y, 0.0))
        if d.length > 1e-6: face.data.vertices[i].co = inv @ (p + d.normalized() * (TUCK * float(w[i])))
    log('collar tuck: %d face verts' % int((w > 0.01).sum()))
outfit = []
for f in sorted(os.listdir(A + 'Clothing')) if os.path.isdir(A + 'Clothing') else []:
    if f.endswith('.fbx'):
        o = imp(A + 'Clothing/' + f); outfit += meshes(o)
        for x in o:
            if x.type == 'ARMATURE' and x is not body_arm: x['tmp'] = 1
# Blender sportswear (mh_clothes.py / mh_wear.py) + its head pieces (headband / spectacles, rigid on 'head'), on the body skeleton
_creator = os.path.exists('%smodels/unreal/export/%s/creator_outfit.json' % (ROOT, MID))   # Epic wardrobe outfit: it comes with the assembly's Clothing
for SW in ['%smodels/unreal/export/%s/clothes/%s_%s.fbx' % (ROOT, MID, MID, k) for k in (('headwear',) if _creator else ('sportswear', 'headwear'))]:
    if not os.path.exists(SW): continue
    o = imp(SW); outfit += meshes(o)
    for x in o:
        if x.type == 'ARMATURE' and x is not body_arm: x['tmp'] = 1
    _ga = next((x for x in o if x.type == 'ARMATURE'), None)
    if _ga is not None:   # made on an earlier body: pose its bones onto THIS body's rest joints and bake (Unreal does this via the shared skeleton)
        bpy.context.view_layer.objects.active = _ga; bpy.ops.object.mode_set(mode='POSE'); nb = 0
        def _depth(b): return 0 if b.parent is None else 1 + _depth(b.parent)
        for pb in sorted(_ga.pose.bones, key=lambda b: _depth(b.bone)):
            bb = body_arm.data.bones.get(pb.name)
            if bb is None: continue
            pb.matrix = _ga.matrix_world.inverted() @ body_arm.matrix_world @ bb.matrix_local; bpy.context.view_layer.update(); nb += 1
        bpy.ops.object.mode_set(mode='OBJECT')
        for m_ in meshes(o):
            mod = next((md for md in m_.modifiers if md.type == 'ARMATURE'), None)
            if mod:
                bpy.context.view_layer.objects.active = m_; dg = m_.evaluated_get(bpy.context.evaluated_depsgraph_get())
                me = bpy.data.meshes.new_from_object(dg); old_me = m_.data; m_.data = me
                for sk in ([] if not old_me.shape_keys else []): pass
        bpy.context.view_layer.objects.active = _ga; bpy.ops.object.mode_set(mode='POSE'); bpy.ops.pose.armature_apply(selected=False); bpy.ops.object.mode_set(mode='OBJECT')
        log('sportswear conformed to this body:', nb, 'bones')
# the assembly folder also keeps earlier grooms and every card LOD: take LOD0 of the mentor's current grooms only. Keys are per
# card group (an updo has two); the atlas is per groom (the key up to '_CardsMesh').
GROOMS = {'nova': ('Hair_S_Updo', 'Eyebrows_M_Full')}
cards = {}
for f in sorted(os.listdir(A + 'Grooms')):
    if not f.endswith('_LOD0.fbx') or (MID in GROOMS and not f.startswith(GROOMS[MID])): continue
    objs = imp(A + 'Grooms/' + f); ucx = [o for o in objs if o.type == 'MESH' and o.name.startswith('UCX_')]   # FBX collision hull
    objs = [o for o in objs if o not in ucx]
    for o in ucx: bpy.data.objects.remove(o)
    cards[f.split('_LOD0')[0]] = meshes(objs)
# cards from an older assembly (assembled_v2 reuses them): move them with the head (old assembly's head joint -> this face's)
if os.environ.get('SERO_ASM', 'assembled') != 'assembled' and os.path.exists(ROOT + 'models/unreal/export/%s/assembled/Face/SKM_%s_FaceMesh.fbx' % (MID, name)):
    old = imp(ROOT + 'models/unreal/export/%s/assembled/Face/SKM_%s_FaceMesh.fbx' % (MID, name)); oa = arm_of(old)
    dh = (face_arm.matrix_world @ face_arm.data.bones['head'].head_local) - (oa.matrix_world @ oa.data.bones['head'].head_local)
    for o in old: bpy.data.objects.remove(o)
    for objs in cards.values():
        for o in objs: o.matrix_world = Matrix.Translation(dh) @ o.matrix_world
    log('cards moved with the head by', tuple(round(x, 4) for x in dh))
# hair cards come from Epic's groom library in the template head's space (in Unreal the groom binding fits them to the face):
# translate each hairstyle so its inner layer sits ~6 mm off this face's scalp (ICP on translation, scalp = above the brows)
def _fit_hair():
    """library hair (template space) -> this head, as Unreal's groom binding does: (1) translate the hairstyle onto MetaHuman's
    stock head (ICP on the scalp, inner layer ~6 mm off the skin), (2) carry it along the stock-head -> this-head surface offsets"""
    stock = ROOT + 'models/unreal/export/%s/built/face.fbx' % ('stockfemale' if MID in ('nova', 'hale') else 'stockmale')
    if not os.path.exists(stock): log('hair fit: no stock head', stock); return
    so = imp(stock); sm = max(meshes(so), key=lambda o: len(o.data.vertices)); SV = np.array([sm.matrix_world @ v.co for v in sm.data.vertices])
    for o in so: bpy.data.objects.remove(o)
    FW = face.matrix_world; FV = np.array([FW @ v.co for v in face.data.vertices])
    kf = kdtree.KDTree(len(FV)); [kf.insert(Vector(p), i) for i, p in enumerate(FV)]; kf.balance()
    D = np.array([np.array(kf.find(Vector(p))[0]) - p for p in SV])   # stock surface point -> nearest point of this head
    ks = kdtree.KDTree(len(SV)); [ks.insert(Vector(p), i) for i, p in enumerate(SV)]; ks.balance()
    top = SV[:, 2].max(); sc = SV[SV[:, 2] > top - 0.09]; cen = sc.mean(0); cen[2] = top - 0.12
    groups = {}
    for key, objs in cards.items():   # every card group of one hairstyle moves together (an updo has two)
        if key.startswith('Hair'): groups.setdefault(key.split('_CardsMesh')[0], []).extend(objs)
    for key, objs in groups.items():
        H = np.concatenate([np.array([o.matrix_world @ v.co for v in o.data.vertices]) for o in objs]); t = np.zeros(3)
        for it in range(30):
            kd = kdtree.KDTree(len(H)); [kd.insert(Vector(h + t), i) for i, h in enumerate(H)]; kd.balance()
            r = [np.array(kd.find(Vector(p))[0]) - (p + np.array(Vector(p - cen).normalized()) * 0.006) for p in sc[:: max(1, len(sc) // 1500)]]
            step = -np.median(np.array(r), 0); t += step
            if np.linalg.norm(step) < 1e-4: break
        n_moved = 0
        for o in objs:
            W = o.matrix_world; Wi = W.inverted()
            for v in o.data.vertices:
                p = np.array(W @ v.co) + t; near = ks.find_n(Vector(p), 6)
                w = np.array([1.0 / max(1e-4, d) for _, _, d in near]); dl = (np.array([D[i] for _, i, _ in near]) * w[:, None]).sum(0) / w.sum()
                v.co = Wi @ Vector(p + dl); n_moved += 1
        log('hair fit', key, 'stock offset', tuple(round(x, 4) for x in t), 'verts carried', n_moved)
_fit_hair()
def _hair_under_hat():
    """hair under a hard hat / cap would poke through the shell: drop the card faces above the hat's brim inside its footprint"""
    hats = [o for o in outfit if o.name.lower().startswith(('helmet', 'hat', 'cap'))]
    if not hats: return
    HV = np.concatenate([np.array([o.matrix_world @ v.co for v in o.data.vertices]) for o in hats]); zb = HV[:, 2].min() + 0.005
    lo, hi = HV.min(0), HV.max(0)
    for key, objs in cards.items():
        if not key.startswith('Hair'): continue
        for o in objs:
            W = o.matrix_world; bm = bmesh.new(); bm.from_mesh(o.data)
            def inside(v):
                p = W @ v.co; return p.z > zb and lo[0] <= p.x <= hi[0] and lo[1] <= p.y <= hi[1]
            gone = [f for f in bm.faces if all(inside(v) for v in f.verts)]
            bmesh.ops.delete(bm, geom=gone, context='FACES'); bm.to_mesh(o.data); bm.free(); log('hair under hat removed', o.name, len(gone))
_hair_under_hat()
log('body', len(body.data.vertices), 'face', len(face.data.vertices), 'outfit', [o.name for o in outfit], 'cards', list(cards))

tmpl_objs = []
before = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=TEMPLATE); tmpl_objs = [o for o in bpy.data.objects if o not in before]
T = arm_of(tmpl_objs); T.name = 'Template'; T.data.name = 'Template'
for o in tmpl_objs:
    if o.type == 'MESH': bpy.data.objects.remove(o)
Tw = T.matrix_world
TB = {b.name: (Tw @ b.head_local, Tw @ b.tail_local) for b in T.data.bones}


def joint(arm, bone): return arm.matrix_world @ arm.data.bones[bone].head_local


# ---- 1. repose MetaHuman limbs to the template's directions
bpy.context.view_layer.objects.active = body_arm
bpy.ops.object.mode_set(mode='POSE')
for tb, uchild in REPOSE:
    ub = HEAD_AT[tb]; pb = body_arm.pose.bones[ub]
    bpy.context.view_layer.update()
    cur = (body_arm.matrix_world @ body_arm.pose.bones[uchild].head) - (body_arm.matrix_world @ pb.head)
    want = TB[TCHILD[tb]][0] - TB[tb][0]
    q = cur.normalized().rotation_difference(want.normalized())
    Mw = body_arm.matrix_world @ pb.matrix
    piv = Mw.to_translation()
    Mw2 = Matrix.Translation(piv) @ q.to_matrix().to_4x4() @ Matrix.Translation(-piv) @ Mw
    pb.matrix = body_arm.matrix_world.inverted() @ Mw2
    log('repose %s %.1f deg' % (tb, math.degrees(q.angle)))
bpy.context.view_layer.update()
bpy.ops.object.mode_set(mode='OBJECT')
for o in [body] + outfit:   # bake the new pose into the geometry
    mod = next((m for m in o.modifiers if m.type == 'ARMATURE'), None)
    if mod:
        mod.object = body_arm; bpy.context.view_layer.objects.active = o; bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.context.view_layer.objects.active = body_arm
bpy.ops.object.mode_set(mode='POSE'); bpy.ops.pose.armature_apply(selected=False); bpy.ops.object.mode_set(mode='OBJECT')

# ---- 2. template skeleton at the MetaHuman joints (template orientations kept: direction + roll)
N = T.copy(); N.data = T.data.copy(); N.name = 'Armature'; N.data.name = 'Armature'; sc.collection.objects.link(N)
bpy.context.view_layer.objects.active = N; bpy.ops.object.mode_set(mode='EDIT')
eb = N.data.edit_bones; NwI = N.matrix_world.inverted()
for b in eb: b.use_connect = False
eye = {'LeftEye': joint(face_arm, 'FACIAL_L_Eye'), 'RightEye': joint(face_arm, 'FACIAL_R_Eye')}
if 'HeadTop_End' not in eb:   # TalkingHead expects it (Mixamo leaf above the head)
    ht = eb.new('HeadTop_End'); ht.parent = eb['Head']; ht.head = eb['Head'].head + Vector((0, 0, 0.18)); ht.tail = ht.head + Vector((0, 0, 0.05))
old = {b.name: b.head.copy() for b in eb}


def place(b):   # parent first; bones without a MetaHuman joint (jaw, breast, ponytail...) move with their parent
    if b.name in HEAD_AT and HEAD_AT[b.name] in body_arm.data.bones: p = NwI @ joint(body_arm, HEAD_AT[b.name])
    elif b.name in eye: p = NwI @ eye[b.name]
    elif b.name == 'HeadTop_End': p = NwI @ (joint(body_arm, 'head') + Vector((0, 0, 0.19)))
    elif b.parent is not None: p = old[b.name] + (b.parent.head - old[b.parent.name])
    else: p = b.head.copy()
    d = (b.tail - b.head); L = d.length
    b.head = p; b.tail = p + d.normalized() * L
    for c in b.children: place(c)


for b in [b for b in eb if b.parent is None]: place(b)
# lengths: reach the child joint where there is one
for b in eb:
    kids = [c for c in b.children if c.name in HEAD_AT or c.name in eye]
    if len(kids) == 1 and (kids[0].head - b.head).length > 1e-3:
        b.tail = b.head + (b.tail - b.head).normalized() * (kids[0].head - b.head).length
bpy.ops.object.mode_set(mode='OBJECT')


# ---- 3. skin weights folded onto template bones
def target(arm, bname):
    b = arm.data.bones.get(bname)
    while b is not None:
        if b.name in WEIGHT_TO: return WEIGHT_TO[b.name]
        if b.name.startswith('FACIAL_L_Eye') : return 'LeftEye'
        if b.name.startswith('FACIAL_R_Eye'): return 'RightEye'
        b = b.parent
    return 'Head' if bname.startswith('FACIAL') else 'Hips'


def rebind(o, arm, fixed=None):
    groups = {g.index: (target(arm, g.name) if fixed is None else fixed) for g in o.vertex_groups}
    acc = [dict() for _ in o.data.vertices]
    for v in o.data.vertices:
        for ge in v.groups:
            t = groups.get(ge.group)
            if t and ge.weight > 0: acc[v.index][t] = acc[v.index].get(t, 0) + ge.weight
    o.vertex_groups.clear()
    vg = {}
    for i, d in enumerate(acc):
        if not d: d = {fixed or 'Head': 1.0}
        s = sum(d.values())
        for t, w in d.items():
            if t not in vg: vg[t] = o.vertex_groups.new(name=t)
            vg[t].add([i], w / s, 'REPLACE')
    for m in list(o.modifiers):
        if m.type == 'ARMATURE': o.modifiers.remove(m)
    mw = o.matrix_world.copy(); o.parent = N; o.matrix_world = mw
    o.modifiers.new('Armature', 'ARMATURE').object = N


# ---- 4. ARKit shape keys from the baked rig-logic animation
def arkit_keys():
    fbx = A + 'Face/%s_ARKit.fbx' % name; frames_txt = A + 'Face/arkit_frames.txt'
    if not (os.path.exists(fbx) and os.path.exists(frames_txt)): log('no ARKit bake yet'); return {}
    names = [l.strip() for l in open(frames_txt) if l.strip()]
    names = [n[0].lower() + n[1:] for n in names]   # mapping poses are 'EyeBlinkLeft'; ARKit / TalkingHead use 'eyeBlinkLeft'
    objs = imp(fbx); src = arm_of(objs)
    act = src.animation_data.action if src.animation_data else None
    for o in objs:
        if o.type == 'MESH': bpy.data.objects.remove(o)   # Epic's archetype face mesh; the joint motion is NOVA's (baked from her DNA rig)
    if act is None: log('ARKit bake has no action'); return {}
    f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
    log('ARKit bake frames %d..%d, poses %d' % (f0, f1, len(names)))
    # copy every face joint's world transform per frame onto the mentor's face armature (rest poses differ, world poses are hers)
    bones = [b for b in face_arm.data.bones if b.name in src.pose.bones]
    rel = {b.name: ((b.parent.matrix_local.inverted() @ b.matrix_local) if b.parent else b.matrix_local) for b in bones}
    FwI = face_arm.matrix_world.inverted()
    dg = bpy.context.evaluated_depsgraph_get()

    def pose_frame(fr):
        sc.frame_set(fr); dg.update()
        M = {b.name: FwI @ src.matrix_world @ src.pose.bones[b.name].matrix for b in bones}
        for b in bones:   # matrix_basis = rel^-1 @ parent_pose^-1 @ pose
            pm = M.get(b.parent.name) if b.parent else None
            if b.parent and pm is None: continue
            face_arm.pose.bones[b.name].matrix_basis = rel[b.name].inverted() @ (pm.inverted() if pm is not None else Matrix()) @ M[b.name]
        dg.update(); ev = face.evaluated_get(dg)
        return np.array([ev.matrix_world @ v.co for v in ev.data.vertices])
    base = pose_frame(f0); deltas = {}
    rt = A + 'Face/arkit_rate.txt'   # mapping anim fps vs recording fps (24 vs 30): pose i sits at frame f0 + i * rec/anim
    ratio = (lambda a: a[1] / a[0])([float(x) for x in open(rt).read().split()]) if os.path.exists(rt) else 1.0
    log('ARKit pose->frame ratio', ratio)
    for i, n in enumerate(names):   # pose i ('default' = neutral)
        fr = f0 + int(round(i * ratio))
        if fr > f1: log('ARKit bake too short for', n); break
        deltas[n] = pose_frame(fr) - base
    for pb in face_arm.pose.bones: pb.matrix_basis = Matrix()
    bpy.data.objects.remove(src); sc.frame_set(f0)
    log('ARKit deltas', len(deltas), 'max', max((float(np.abs(d).max()) for d in deltas.values()), default=0))
    return deltas


deltas = arkit_keys()
if deltas:
    nv = len(face.data.vertices)
    face.shape_key_add(name='Basis')
    full = {}
    for n in ARKIT:
        d = deltas.get(n)
        if d is None or len(d) != nv: d = np.zeros((nv, 3)); log('missing ARKit', n)
        full[n] = d
    for vn, mix in VISEMES.items():
        full[vn] = sum((full[k] * w for k, w in mix.items()), np.zeros((nv, 3)))
    co = np.array([v.co for v in face.data.vertices]); Minv = face.matrix_world.inverted().to_3x3()
    Mi = np.array(Minv)
    for n in list(VISEMES) + ARKIT:
        kb = face.shape_key_add(name=n, from_mix=False); d = full[n] @ Mi.T
        kb.data.foreach_set('co', (co + d).ravel())
    # cards follow the nearest face vertex
    kd = kdtree.KDTree(nv)
    for i, v in enumerate(face.data.vertices): kd.insert(face.matrix_world @ v.co, i)
    kd.balance()
    for g, objs in cards.items():
        if g.startswith('Hair'): continue   # scalp hair rides the head bone: dense morphs on ~40k card verts cost ~40 MB for no visible gain
        for o in objs:
            idx = np.array([kd.find(o.matrix_world @ v.co)[1] for v in o.data.vertices])
            oc = np.array([v.co for v in o.data.vertices]); Mo = np.array(o.matrix_world.inverted().to_3x3())
            o.shape_key_add(name='Basis')
            for n in list(VISEMES) + ARKIT:
                d = full[n][idx] @ Mo.T
                if np.abs(d).max() < 1e-5: continue
                o.shape_key_add(name=n, from_mix=False).data.foreach_set('co', (oc + d).ravel())

# Unreal's FBX export splits the body at every UV seam / hard edge; the weight smoothing below then gave the two copies different
# weights and the seams cracked open (see-through lines over chest and shoulders) in poses. Weld them first (UVs are per-loop, kept).
_bm = bmesh.new(); _bm.from_mesh(body.data); _n0 = len(_bm.verts)
bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=1e-5); _bm.to_mesh(body.data); _bm.free(); body.data.update()
log('welded body seams: %d -> %d verts' % (_n0, len(body.data.vertices)))
rebind(body, body_arm); rebind(face, face_arm)
for o in outfit: rebind(o, body_arm)


def smooth_limb_weights(o, groups=('Hips', 'Spine', 'LeftUpLeg', 'RightUpLeg', 'LeftLeg', 'RightLeg', 'LeftShoulder', 'RightShoulder',
                                     'LeftArm', 'RightArm', 'LeftForeArm', 'RightForeArm'), factor=0.5, repeat=4):
    """MetaHuman bodies deform through dozens of twist / corrective joints; folded onto the template's single limb bones the
    weights change abruptly at hips, knees, shoulders and elbows, and deep poses (squats, lunges, kicks) collapsed the thighs into a
    cross-legged heap. Smoothing those groups over the mesh spreads each bend across the joint like a hand-skinned game character."""
    names = [g for g in groups if g in o.vertex_groups]
    if not names: return
    bpy.context.view_layer.objects.active = o; o.select_set(True)
    bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
    for g in names:
        o.vertex_groups.active_index = o.vertex_groups[g].index
        bpy.ops.object.vertex_group_smooth(group_select_mode='ACTIVE', factor=factor, repeat=repeat, expand=0.0)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode='ALL', lock_active=False)
    bpy.ops.object.mode_set(mode='OBJECT'); o.select_set(False)
    log('smoothed limb weights on', o.name, len(names), 'groups')


for o in [body] + outfit:
    try: smooth_limb_weights(o)
    except Exception as ex: log('weight smoothing skipped on', o.name, ex)


def _weights(o):
    names = [g.name for g in o.vertex_groups]; Wt = np.zeros((len(o.data.vertices), len(names)), np.float32)
    for v in o.data.vertices:
        for ge in v.groups: Wt[v.index, ge.group] = ge.weight
    return names, Wt


def _set_weights(o, names, Wt):
    o.vertex_groups.clear(); s = Wt.sum(1, keepdims=True); s[s == 0] = 1; Wt = Wt / s
    vg = [o.vertex_groups.new(name=n) for n in names]
    for j, g in enumerate(vg):
        idx = np.nonzero(Wt[:, j] > 1e-4)[0]
        for i in idx: g.add([int(i)], float(Wt[i, j]), 'REPLACE')


def skin_garments_to_body():
    """garments keep their own (Epic / Blender-shell) skinning, which differs from the body's smoothed weights, so in deep poses
    the fabric slid off the skin: tops lifted, shorts flared open, skin showed through. Each garment vertex now takes the body's
    weights at the nearest skin point (barycentric), fading back to its own weights 4-10 cm off the skin (loose hems); hats and
    anything above the neck joint keep their own weights."""
    from mathutils.bvhtree import BVHTree
    from mathutils.interpolate import poly_3d_calc
    bn, Bw = _weights(body); W = body.matrix_world
    BP = [W @ v.co for v in body.data.vertices]; polys = [list(p.vertices) for p in body.data.polygons]
    tree = BVHTree.FromPolygons(BP, polys)
    nk = body_arm.data.bones.get('Neck'); neck_z = (body_arm.matrix_world @ nk.head_local).z if nk else 1e9
    for o in outfit:
        if o.name.lower().startswith(('helmet', 'hat', 'cap', 'glasses', 'spectacle')): continue
        gn, Gw = _weights(o); names = list(dict.fromkeys(bn + gn))
        G = np.zeros((len(Gw), len(names)), np.float32); G[:, [names.index(n) for n in gn]] = Gw
        Bm = np.zeros((len(Bw), len(names)), np.float32); Bm[:, [names.index(n) for n in bn]] = Bw
        M = o.matrix_world; done = 0
        for v in o.data.vertices:
            p = M @ v.co
            if p.z > neck_z: continue
            loc, _n, fi, d = tree.find_nearest(p)
            if loc is None or d > 0.10: continue
            vi = polys[fi]; bw = poly_3d_calc([BP[k] for k in vi], loc)
            t = Bm[vi].T @ np.array(bw, np.float32); a = 1.0 if d < 0.04 else (0.10 - d) / 0.06
            G[v.index] = a * t + (1 - a) * G[v.index]; done += 1
        _set_weights(o, names, G); log('garment %s: body skinning on %d of %d verts' % (o.name, done, len(G)))



def seal_neck_seam():
    """the face mesh's neck ring sits on the body's neckline; with the face weighted from its own rig the two pulled apart in
    poses (a see-through line around the chest / upper back). Face verts on or near the body take the body's weights there,
    fading to their own over 4 cm up the neck."""
    from mathutils.bvhtree import BVHTree
    from mathutils.interpolate import poly_3d_calc
    bn, Bw = _weights(body); W = body.matrix_world
    BP = [W @ v.co for v in body.data.vertices]; polys = [list(p.vertices) for p in body.data.polygons]
    tree = BVHTree.FromPolygons(BP, polys); fn_, Fw_ = _weights(face); names = list(dict.fromkeys(fn_ + bn))
    G = np.zeros((len(Fw_), len(names)), np.float32); G[:, [names.index(n) for n in fn_]] = Fw_
    Bm = np.zeros((len(Bw), len(names)), np.float32); Bm[:, [names.index(n) for n in bn]] = Bw
    M = face.matrix_world; zmin = min((M @ v.co).z for v in face.data.vertices); n = 0
    for v in face.data.vertices:
        p = M @ v.co; up = p.z - zmin
        if up > 0.06: continue
        loc, _n, fi, d = tree.find_nearest(p)
        if loc is None or d > 0.02: continue
        a = 1.0 if up < 0.02 else (0.06 - up) / 0.04
        vi = polys[fi]; t = Bm[vi].T @ np.array(poly_3d_calc([BP[k] for k in vi], loc), np.float32)
        G[v.index] = a * t + (1 - a) * G[v.index]; n += 1
    used = [j for j in range(len(names)) if G[:, j].any()]
    _set_weights(face, [names[j] for j in used], G[:, used]); log('neck seam: %d face verts take body weights' % n)


skin_garments_to_body()
seal_neck_seam()
fn, Fw = _weights(face); FP = np.array([face.matrix_world @ v.co for v in face.data.vertices])
from mathutils.kdtree import KDTree
_fkd = KDTree(len(FP))
for i, p in enumerate(FP): _fkd.insert(p, i)
_fkd.balance()
_keep = [n for n in ('Head', 'Neck', 'Spine2') if n in fn]
for g, objs in cards.items():
    for o in objs:
        rebind(o, face_arm, fixed='Head')
        if not g.startswith('Hair') or not _keep: continue
        # nape / long hair: the Head-only binding left it rigid while the neck skin bent, so it split off the neck in bends;
        # it now takes the head/neck blend of the nearest scalp/neck skin
        Wt = np.zeros((len(o.data.vertices), len(_keep)), np.float32); hk = _keep.index('Head')
        for v in o.data.vertices:
            _c, fi, _d = _fkd.find(o.matrix_world @ v.co)
            w = np.array([Fw[fi, fn.index(n)] for n in _keep], np.float32)
            Wt[v.index] = w if w.sum() > 0.05 else np.eye(len(_keep), dtype=np.float32)[hk]
        _set_weights(o, _keep, Wt); log('hair %s: head/neck blend, %d verts off pure Head' % (o.name, int((Wt[:, hk] < 0.99).sum())))


def hide_under_clothes():
    """delete the body skin the garments cover (a ray along the skin normal meets fabric within ~3.5 cm at every corner of the
    face): stops skin poking through the 2-5 mm fabric shell when she moves, and the feet inside the trainers"""
    from mathutils.bvhtree import BVHTree
    garm = [o for o in outfit if not o.name.startswith(('Lace', 'Sole', 'Eyelet', 'Collar', 'Tongue', 'Brass', 'Belt', 'RobeSkirt'))]
    if not garm: return
    vs, ps = [], []
    for o in garm:
        base = len(vs); W = o.matrix_world
        vs += [W @ v.co for v in o.data.vertices]; ps += [[base + i for i in p.vertices] for p in o.data.polygons]
    tree = BVHTree.FromPolygons(vs, ps)
    W = body.matrix_world; R3 = W.to_3x3()
    P = [W @ v.co for v in body.data.vertices]; Nn = [(R3 @ v.normal).normalized() for v in body.data.vertices]
    lo = Vector(np.min(np.array(P), 0)); hi = Vector(np.max(np.array(P), 0)); Hh = max(hi - lo)
    c = (lo + hi) / 2; sgn = 1.0 if sum((p - c).dot(n) for p, n in zip(P, Nn)) > 0 else -1.0   # outward normals?
    reach = 0.035 * Hh / 1.7
    out = reach * 0.6   # skin poking up to ~2 cm OUTSIDE a garment fitted to another body counts as covered too (back-cast)
    cov = [tree.ray_cast(p - n * sgn * reach * 0.05, n * sgn, reach)[0] is not None
           or tree.ray_cast(p + n * sgn * out, -n * sgn, out + reach * 0.05)[0] is not None
           or (os.environ.get('SERO_HIDE_NEAR') == '1' and tree.find_nearest(p, reach)[0] is not None) for p, n in zip(P, Nn)]   # garments from another body
    # Covered skin is SUNK under the fabric, not deleted: deleted skin left see-through holes whenever the garment slid off it in a
    # trick (waist, under the top, shorts hems). Only the feet inside the rigid trainers are still removed.
    feet = lo.z + 0.09 * Hh
    # covered skin is pushed to sit `gap` under the actual fabric surface (measured to the garment, not a fixed depth: the
    # sportswear is fitted to another body and in places sits ON or inside the skin), faded over 2 rings at the garment edge;
    # split seam vertices (same position) move together so no cracks open
    w = np.array(cov, np.float32); E = np.array([e.vertices[:] for e in body.data.edges])
    for _ in range(1):
        acc = np.zeros_like(w); cnt = np.zeros_like(w)
        np.add.at(acc, E[:, 0], w[E[:, 1]]); np.add.at(acc, E[:, 1], w[E[:, 0]]); np.add.at(cnt, E[:, 0], 1); np.add.at(cnt, E[:, 1], 1)
        w = np.minimum(w, acc / np.maximum(cnt, 1))
    gap = 0.010 * Hh / 1.7; D = np.zeros((len(P), 3), np.float32)
    for i in np.nonzero(w > 0.01)[0]:
        if P[i].z <= feet: continue
        loc, _gn, _fi, d = tree.find_nearest(P[i], reach * 1.5)
        if loc is None: continue
        n = Nn[i] * sgn; above = (P[i] - loc).dot(n)          # >0: skin outside the fabric
        push = min(max(0.0, above + gap), reach) * float(w[i])
        if push > 0: D[i] = -np.array(n) * push
    keys = {}
    for i, p in enumerate(P): keys.setdefault((round(p.x, 4), round(p.y, 4), round(p.z, 4)), []).append(i)
    for ids in keys.values():
        if len(ids) > 1: D[ids] = D[ids].mean(0) if np.abs(D[ids]).sum() else 0
    Winv = W.inverted(); moved = 0
    for i, v in enumerate(body.data.vertices):
        if D[i].any(): v.co = Winv @ (P[i] + Vector(D[i].tolist())); moved += 1
    sink = float(np.linalg.norm(D, axis=1).max()) if moved else 0.0
    body.data.update()
    bm = bmesh.new(); bm.from_mesh(body.data); bm.verts.ensure_lookup_table()
    gone = [f for f in bm.faces if all(cov[v.index] and P[v.index].z <= feet for v in f.verts)]
    bmesh.ops.delete(bm, geom=gone, context='FACES'); bm.to_mesh(body.data); bm.free()
    log('hid %d of %d body faces under the clothes (normals %s)' % (len(gone), len(body.data.polygons) + len(gone), 'out' if sgn > 0 else 'in'))
    log('sank %d covered skin verts (max %.1f mm) under the fabric' % (moved, sink * 1000))


hide_under_clothes()

# drop helper face sections (saliva, eye shell, eye edge, cartilage): MetaHuman LOD0 material order
FACE_SLOTS = ['skin', 'teeth', 'hide', 'eyeL', 'eyeR', 'hide', 'lashes', 'hide', 'hide']
bm = bmesh.new(); bm.from_mesh(face.data)
bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index < len(FACE_SLOTS) and FACE_SLOTS[f.material_index] == 'hide'], context='FACES')
bm.to_mesh(face.data); bm.free()

# ---- 5. web textures


def tga(rel): return rel if os.path.isabs(rel) else A + rel


# painted maps override the assembly's: glam make-up (mh_paint_makeup.py) and the body detail pass (mh_body_tex.py: no baked
# underwear, definition, veins), when present
MK = ROOT + 'models/unreal/export/%s/makeup/' % MID; BT = ROOT + 'models/unreal/export/%s/bodytex/' % MID
pick = lambda own, rel: own if os.path.exists(own) else rel


def save_img(arr, path):
    h, w = arr.shape[:2]; im = bpy.data.images.new(os.path.basename(path), w, h, alpha=arr.shape[2] == 4)
    px = np.ones((h, w, 4), np.float32); px[..., :arr.shape[2]] = arr
    im.pixels.foreach_set(px[::-1].ravel()); im.filepath_raw = path; im.file_format = 'PNG'; im.save(); return im


def load(rel, size=2048):
    p = tga(rel)
    if not os.path.exists(p): log('missing', rel); return None
    im = bpy.data.images.load(p); im.scale(size, size) if im.size[0] > size else None
    a = np.array(im.pixels[:], np.float32).reshape(im.size[1], im.size[0], 4)[::-1]
    bpy.data.images.remove(im); return a


OUTFIT = {'nova': ('626F67', '49C9C5')}   # spec rev 4: grey-green sports top, turquoise training shorts


def tint_garments(a):
    # the baked body texture carries MetaHuman's grey sports underwear: recolour it (top = upper middle of the UV layout, rest = shorts)
    if MID not in OUTFIT: return a
    rgb = a[..., :3]; mx = rgb.max(-1); mn = rgb.min(-1); sat = (mx - mn) / np.maximum(mx, 1e-4)
    g = (sat < 0.12) & (mx > 0.25) & (mx < 0.9)
    h, w = g.shape; yy, xx = np.mgrid[0:h, 0:w]
    top = g & (yy < 0.42 * h) & (xx > 0.3 * w) & (xx < 0.7 * w)
    for m, hexc in ((top, OUTFIT[MID][0]), (g & ~top, OUTFIT[MID][1])):
        if not m.any(): continue
        c = np.array([int(hexc[k:k + 2], 16) / 255 for k in (0, 2, 4)], np.float32)
        v = mx[m]; rgb[m] = np.clip(c[None, :] * (v / np.median(v))[:, None], 0, 1)
    log('tinted garments: top %d px, shorts %d px' % (top.sum(), (g & ~top).sum()))
    return a


def web_set(prefix, bc, n, srmf, size=2048):
    out = {}
    a = load(bc, size)
    if a is not None and prefix == 'body' and not bc.startswith(BT): a = tint_garments(a)
    if a is not None: out['bc'] = save_img(a[..., :3], TEX + prefix + '_bc.png')
    a = load(n, size)
    if a is not None: a = a[..., :3].copy(); a[..., 1] = 1 - a[..., 1]; out['n'] = save_img(a, TEX + prefix + '_n.png')   # DirectX -> OpenGL
    a = load(srmf, size) if srmf else None
    if a is not None:
        orm = np.zeros(a.shape[:2] + (3,), np.float32); orm[..., 0] = 1; orm[..., 1] = a[..., 1]; orm[..., 2] = 0
        out['orm'] = save_img(orm, TEX + prefix + '_orm.png')
    return out


def eye_tex(side):
    s = load('Face/Baked/T_EyeSclera%s_BC.tga' % side, 1024); i = load('Face/Baked/T_EyeIris%s_BC.tga' % side, 1024)
    if s is None or i is None: return None
    h, w = s.shape[:2]; yy, xx = np.mgrid[0:h, 0:w]; u = (xx + .5) / w - .5; v = (yy + .5) / h - .5
    r = np.sqrt(u * u + v * v); f = np.clip((0.205 - r) / 0.02, 0, 1)[..., None]
    su = np.clip(((u * 2.4) + .5) * w, 0, w - 1).astype(int); sv = np.clip(((v * 2.4) + .5) * h, 0, h - 1).astype(int)
    out = s[..., :3] * (1 - f) + i[sv, su, :3] * f
    return save_img(out, TEX + 'eye%s_bc.png' % side)


def hair_tex(groom, hexc, hi=None):
    a = load('Grooms/Textures/%s_CardsAtlas_Attribute.tga' % groom, 2048)
    if a is None: return None
    lin = lambda h: np.array([int(h[k:k + 2], 16) / 255 for k in (0, 2, 4)], np.float32) ** 2.2
    c = lin(hexc)
    if hi:   # highlights: the atlas B channel varies per strand -> the upper part of its range takes the highlight colour
        w = np.clip((a[..., 2:3] - 0.55) / 0.25, 0, 1); c = c * (1 - w) + lin(hi) * w
    depth = a[..., 1:2]   # G: depth -> darker roots between strands
    rgba = np.concatenate([np.clip(c * (0.55 + 0.45 * depth), 0, 1) ** (1 / 2.2), a[..., 0:1]], -1)
    return save_img(rgba, TEX + groom + '_rgba.png')


def mat(nm, t=None, color=None, rough=0.5, alpha=None, metal=0.0):
    m = bpy.data.materials.new(nm); m.use_nodes = True; nt = m.node_tree; b = nt.nodes['Principled BSDF']
    b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if color: b.inputs['Base Color'].default_value = color
    if t and 'bc' in t:
        x = nt.nodes.new('ShaderNodeTexImage'); x.image = t['bc']; nt.links.new(x.outputs[0], b.inputs['Base Color'])
        if alpha: nt.links.new(x.outputs[1], b.inputs['Alpha']); m.blend_method = alpha
    if t and 'n' in t:
        x = nt.nodes.new('ShaderNodeTexImage'); x.image = t['n']; x.image.colorspace_settings.name = 'Non-Color'
        nm_ = nt.nodes.new('ShaderNodeNormalMap'); nt.links.new(x.outputs[0], nm_.inputs['Color']); nt.links.new(nm_.outputs[0], b.inputs['Normal'])
    if t and 'orm' in t:
        x = nt.nodes.new('ShaderNodeTexImage'); x.image = t['orm']; x.image.colorspace_settings.name = 'Non-Color'
        sp = nt.nodes.new('ShaderNodeSeparateColor'); nt.links.new(x.outputs[0], sp.inputs[0])
        nt.links.new(sp.outputs[1], b.inputs['Roughness']); nt.links.new(sp.outputs[2], b.inputs['Metallic'])
    return m


def lash_tex():   # Epic's default eyelash strip texture (RGBA): dark lashes with real transparency between the hairs
    p = 'C:/Program Files/Epic Games/UE_5.8/Engine/Plugins/MetaHuman/MetaHumanCharacter/Content/Optional/DCC/Defaults/Maps/eyelashes_color.png'
    im = bpy.data.images.load(p); im.scale(1024, 1024)
    a = np.array(im.pixels[:], np.float32).reshape(1024, 1024, 4)[::-1].copy(); bpy.data.images.remove(im)
    a[..., :3] = np.minimum(a[..., :3], 0.08)
    return save_img(a, TEX + 'lashes_rgba.png')


skin_t = web_set('head', pick(MK + 'head_bc.png', 'Face/Baked/T_Head_LOD1_BC.tga'), 'Face/Baked/T_Head_LOD1_N.tga',
                 pick(MK + 'head_srmf.png', 'Face/Baked/T_Head_LOD1_SRMF.tga'))
body_t = web_set('body', pick(BT + 'web_bc.png', 'Body/Baked/T_Body_BC.tga'), pick(BT + 'web_n.png', 'Body/Baked/T_Body_N.tga'),
                 pick(BT + 'web_srmf.png', 'Body/Baked/T_Body_SRMF.tga'))
teeth_t = web_set('teeth', 'Face/Baked/T_Teeth_BC.tga', 'Face/Baked/T_Teeth_N.tga', None, 1024)
eyeL, eyeR = eye_tex('L'), eye_tex('R')
M = {'skin': mat('MH.skin', skin_t, rough=0.5), 'teeth': mat('MH.teeth', teeth_t, rough=0.3),
     'eyeL': mat('MH.eyes', {'bc': eyeL} if eyeL else None, rough=0.05), 'eyeR': mat('MH.eyes.R', {'bc': eyeR} if eyeR else None, rough=0.05),
     'lashes': mat('MH.lashes', {'bc': lash_tex()}, rough=0.6, alpha='BLEND')}
order = ['skin', 'teeth', 'hide', 'eyeL', 'eyeR', 'hide', 'lashes', 'hide', 'hide']
for i, k in enumerate(order):   # assign in place: materials.clear() would reset every face to slot 0
    if i < len(face.data.materials): face.data.materials[i] = M.get(k, M['skin'])
    else: face.data.materials.append(M.get(k, M['skin']))
body.data.materials.clear(); body.data.materials.append(mat('MH.body', body_t, rough=0.5))
# sportswear: fabric colours / roughness per slot (mh_clothes.py C), named MH.cloth.<slot>
FABRIC = {'Shirt': ('9CB5A4', 0.85), 'Short': ('235E66', 0.8),   # MetaHuman default garment (sage T-shirt, deep teal shorts)
          'Top': ('626F67', 0.8), 'TopBand': ('4F5A53', 0.8), 'Accent': ('49C9C5', 0.3), 'Shorts': ('49C9C5', 0.75), 'ShortsPanel': ('287E80', 0.75),
          'Waistband': ('3FB3AF', 0.75), 'Sock': ('C9CCCC', 0.85), 'ShoeUpper': ('E4E6DE', 0.7), 'ShoeRubber': ('D9DBD2', 0.55),
          'HeelTab': ('287E80', 0.45), 'Sole': ('F2F2EE', 0.6), 'Lace': ('F4F4F0', 0.7),
          'Eyestay': ('B9BEB9', 0.6), 'Collar': ('287E80', 0.8), 'Tongue': ('E8E9E3', 0.8), 'Outsole': ('5E6361', 0.85), 'Eyelet': ('8E9494', 0.35),   # mh_shoes.py
          'Robe': ('62695F', 0.85), 'RobeFacing': ('303735', 0.8), 'Tunic': ('303735', 0.8), 'Trousers': ('303735', 0.85), 'Belt': ('3A3F3A', 0.8),
          'Brass': ('A88C52', 0.45), 'Boot': ('2B2522', 0.55), 'BootSole': ('1C1A19', 0.8)}   # mh_robe.py (KADE)
_cf = ROOT + 'models/unreal/export/%s/clothes/%s_slot_colors.json' % (MID, MID)   # mh_shoes.py / mh_wear.py palette
if os.path.exists(_cf): FABRIC.update({k: tuple(v) for k, v in __import__("json").load(open(_cf)).items()})
fab = {}
for o in outfit:
    for i, sl in enumerate(o.data.materials):
        key = next((k for k in sorted(FABRIC, key=len, reverse=True) if sl and sl.name.split('.')[0] == k), None)
        if not key and sl: key = 'Shirt' if 'Shirt' in sl.name else 'Short' if 'short' in sl.name.lower() else None
        if not key: continue
        if key not in fab:
            hx, r = FABRIC[key]; fab[key] = mat('MH.cloth.' + key, color=tuple((int(hx[k:k + 2], 16) / 255) ** 2.2 for k in (0, 2, 4)) + (1,), rough=r)
            fab[key].use_backface_culling = key not in ('Shirt', 'Short')   # Blender shells: single-sided (inner layer z-fights); MetaHuman garment: two-sided (mixed winding)
        o.data.materials[i] = fab[key]
log('sportswear materials', sorted(fab))
# Epic wardrobe outfit (creator_outfit.json; cmd/export_outfit.py): Epic's garment materials are procedural (colour zones from a
# mask texture), which glTF cannot carry, so the base colour is composed here: zone colours by the Masks R/G/B channels, times AO;
# the fold normal map is DirectX (green flipped for glTF). 1024 px maps keep the GLB small for the glasses.
_om = A + 'Clothing/outfit_mats.json'
if _creator and os.path.exists(_om):
    OM = __import__('json').load(open(_om))
    def _rgb(h): return np.array([int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5)], np.float32)
    outfit_mats = {}
    for slot, d in OM.items():
        c = d.get('colors', {}); tx = d.get('tex', {})
        c1 = _rgb(c.get('diffuse_color_1', '#808080'))
        mk = load('Clothing/' + tx['Masks'], 1024) if 'Masks' in tx else None
        ao = load('Clothing/' + tx['AO'], 1024) if 'AO' in tx else None
        size = (mk if mk is not None else ao).shape[:2] if (mk is not None or ao is not None) else (16, 16)
        bc = np.ones(size + (3,), np.float32) * c1
        if mk is not None:
            if mk.shape[:2] != size: mk = None
            else:
                for ch, key in ((0, 'C_color'), (2, 'B_diffuse_color_1'), (1, 'diffuse_color_2')):   # Masks: R main panels, B trims, G accent (checked against the Unreal renders)
                    if key in c:
                        w = mk[..., ch:ch + 1]; bc = bc * (1 - w) + _rgb(c[key]) * w
        if ao is not None and ao.shape[:2] == size:
            bc *= 0.35 + 0.65 * ao[..., :1]
        t = {'bc': save_img(bc, TEX + 'outfit_%s_bc.png' % slot)}
        if 'normalmap' in tx:
            nrm = load('Clothing/' + tx['normalmap'], 1024)
            if nrm is not None:
                nrm = nrm[..., :3].copy(); nrm[..., 1] = 1.0 - nrm[..., 1]
                t['n'] = save_img(nrm, TEX + 'outfit_%s_n.png' % slot)
        m = mat('MH.outfit.' + slot, t, rough=0.85); m.use_backface_culling = False
        outfit_mats[slot] = m; outfit_mats[d.get('mi', slot)] = m
    hit = 0
    for o in outfit:
        for i, sl in enumerate(o.data.materials):
            nm = sl.name.split('.')[0] if sl else ''
            m = outfit_mats.get(nm) or next((v for k, v in outfit_mats.items() if k and (k in nm or nm in k) and nm), None)
            if m: o.data.materials[i] = m; hit += 1
    log('epic outfit materials', sorted(OM), 'assigned', hit)
for g, objs in cards.items():
    gb = g.split('_Card')[0]
    if g.startswith('Eyelash'): t = hair_tex(gb, '1a1410')
    elif g.startswith('Eyebrow'): t = hair_tex(gb, BROW)
    else: t = hair_tex(gb, HAIR, HAIR_HI)
    m = mat('MH.hair.' + g, {'bc': t} if t else None, color=(0.1, 0.07, 0.05, 1), rough=0.45, alpha='HASHED')
    for o in objs: o.data.materials.clear(); o.data.materials.append(m)

# ---- 6. clean up and export
for o in list(bpy.data.objects):
    if o.type == 'MESH' and o.parent is not N:
        mw = o.matrix_world.copy(); o.parent = N; o.matrix_world = mw
for o in list(bpy.data.objects):
    if (o.type == 'ARMATURE' and o is not N) or o.type == 'EMPTY': bpy.data.objects.remove(o)
# (the template armature T was removed with the other armatures above)
for o in bpy.data.objects:
    if o.type == 'MESH': o.name = o.name.replace('SKM_' + name + '_', '').replace('_LOD0', ''); o.data.name = o.name
bpy.ops.object.select_all(action='SELECT')
bpy.ops.export_scene.gltf(filepath=OUTGLB, export_format='GLB', use_selection=True, export_skins=True, export_morph=True,
                          export_morph_normal=False, export_animations=False, export_yup=True, export_apply=False,
                          export_image_format='JPEG', export_jpeg_quality=90)
bpy.ops.wm.save_as_mainfile(filepath=TEX + 'mh_%s.blend' % MID)
log('wrote', OUTGLB, '%.1f MB' % (os.path.getsize(OUTGLB) / 1e6))
