# App library motion (deps/avatars/motions/<id>.json, already retargeted onto the mentors' template rig and checked in the app) ->
# an FBX animation on the mentor's own MetaHuman body skeleton, for film-quality Unreal clips. Replaces Unreal's IK retargeter for
# this job (its auto-aligned retarget pose tilted the whole body and pushed arms through the head / chest).
# Method: world-space rotation deltas. For every tracked template bone the frame's world rotation relative to its rest world rotation
# is applied to the matching MetaHuman bone's rest world rotation; MetaHuman bones without a template partner (twists, spine_02/05,
# neck_02, fingers) keep their rest pose relative to their parent. Hips translation as in the app (relative to the first frame,
# scaled by hip height; travelling clips play in place).
#   blender -b -P mh_motion_fbx.py -- <mid> <motion id> [<motion id> ...]   -> <export>/<mid>/motion/<id>.fbx
import bpy, sys, os, json, struct, math
from mathutils import Matrix, Quaternion, Vector

args = sys.argv[sys.argv.index('--') + 1:]
MID, IDS = args[0], args[1:]
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/'
E = ROOT + 'models/unreal/export/%s/' % MID; OUT = E + 'motion/'; os.makedirs(OUT, exist_ok=True)
MOT = ROOT + 'deps/avatars/motions/'


def log(*a): print('[motion]', *a, flush=True)


# template -> MetaHuman joint names (as mh_glb.py)
HEAD_AT = {'Hips': 'pelvis', 'Spine': 'spine_01', 'Spine1': 'spine_03', 'Spine2': 'spine_04', 'Neck': 'neck_01', 'Head': 'head'}
for s, u in (('Left', 'l'), ('Right', 'r')):
    HEAD_AT.update({s + 'Shoulder': 'clavicle_' + u, s + 'Arm': 'upperarm_' + u, s + 'ForeArm': 'lowerarm_' + u, s + 'Hand': 'hand_' + u,
                    s + 'UpLeg': 'thigh_' + u, s + 'Leg': 'calf_' + u, s + 'Foot': 'foot_' + u, s + 'ToeBase': 'ball_' + u})

# ---- template rest (local rotations + hierarchy) from the mentor's app GLB (Y up, facing +Z)
gb = open(ROOT + 'deps/avatars/mh_%s.glb' % MID, 'rb').read(); n = struct.unpack('<I', gb[12:16])[0]; G = json.loads(gb[20:20 + n])
nodes = G['nodes']; parent = {}
for i, nd in enumerate(nodes):
    for c in nd.get('children', []): parent[c] = i
idx = {nd.get('name'): i for i, nd in enumerate(nodes)}
def qn(nd): r = nd.get('rotation', [0, 0, 0, 1]); return Quaternion((r[3], r[0], r[1], r[2]))
def chain(name):
    out = []; i = idx[name]
    while i is not None: out.append(i); i = parent.get(i)
    return out[::-1]
def world_rest(name):
    q = Quaternion()
    for i in chain(name): q = q @ qn(nodes[i])
    return q
C = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))   # glTF (Y up) -> Blender (Z up): (x, y, z) -> (x, -z, y)
Cq = C.to_quaternion()

# ---- the mentor's MetaHuman body skeleton
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=E + 'built/body.fbx', automatic_bone_orientation=False)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
PREVIEW = os.environ.get('SERO_MOTION_PREVIEW') == '1'
if not PREVIEW:
    for o in [o for o in bpy.data.objects if o.type == 'MESH']: bpy.data.objects.remove(o)
A = arm.matrix_world.to_3x3().normalized().to_quaternion(); Ai = A.inverted()
ascale = arm.matrix_world.to_scale()[0]
bones = arm.data.bones
order = []
def walk(b):
    order.append(b.name)
    for c in b.children: walk(c)
for b in bones:
    if b.parent is None: walk(b)
REL = {b.name: (b.parent.matrix_local.inverted() @ b.matrix_local if b.parent else b.matrix_local.copy()) for b in bones}
REST_ARM = {b.name: b.matrix_local.to_quaternion() for b in bones}
pelvis_h = (arm.matrix_world @ bones['pelvis'].head_local).z
log('MetaHuman skeleton: %d bones, pelvis height %.3f m, armature scale %.3f' % (len(bones), pelvis_h, ascale))

sc = bpy.context.scene; sc.render.fps = 30; sc.render.fps_base = 1
for mid_ in IDS:
    M = json.load(open(MOT + mid_ + '.json')); nf = M['frames']; fps = M['fps']
    tracked = M['bones']; rot = {b: M['rot'][i] for i, b in enumerate(tracked)}; hp = M['hips']
    travel = max(math.hypot(hp[i * 3], hp[i * 3 + 2]) for i in range(nf))
    inplace = travel > 0.25
    k_h = pelvis_h / max(0.3, M['hipsY0'])
    names = [b for b in HEAD_AT if b in idx]
    restW = {b: world_rest(b) for b in names}
    NECK = {'Neck': (0.0, 0.0), 'Head': (0.0, 0.0)}   # worst turn from the chest (deg): old world-damped transfer, now
    act = bpy.data.actions.new(MID + '_' + mid_); arm.animation_data_create(); arm.animation_data.action = act
    for pb in arm.pose.bones: pb.rotation_mode = 'QUATERNION'
    step = fps / 30.0; out_n = max(2, int((nf - 1) / step) + 1)
    for fo in range(out_n):
        fi = min(nf - 1, int(round(fo * step)))
        # template world rotations this frame (tracked bones use the clip's local quaternion, others their rest local)
        W = {}
        def wq(name):
            if name in W: return W[name]
            i = idx[name]; p = parent.get(i)
            pw = wq(nodes[p]['name']) if p is not None and nodes[p].get('name') in idx else Quaternion()
            if name in rot:
                r = rot[name][fi * 4: fi * 4 + 4]; loc = Quaternion((r[3], r[0], r[1], r[2])).normalized()
            else: loc = qn(nodes[i])
            W[name] = pw @ loc; return W[name]
        desired = {}
        for t in names:
            if t not in rot and t not in ('Head', 'LeftHand', 'RightHand', 'LeftToeBase', 'RightToeBase'): continue
            d = wq(t) @ restW[t].inverted()                       # world delta (glTF frame)
            if t in ('Neck', 'Head'):
                # mocap actors tip their heads a lot (looked up at the ceiling): damp the head's own motion, but RELATIVE TO THE CHEST.
                # It used to be damped in world space, so in a spin the body turned while the head stayed facing the start: the neck
                # twisted past 90 deg in the dances (2026-11-25). Now the head rides on the chest, its own turn damped and capped at
                # a human range (neck 35 deg, head 60 deg from the chest).
                dc = wq('Spine2') @ restW['Spine2'].inverted() if 'Spine2' in restW else Quaternion()
                rel = dc.inverted() @ d
                old_rel = dc.inverted() @ Quaternion().slerp(d, 0.45 if t == 'Neck' else 0.3)
                rel = Quaternion().slerp(rel, 0.45 if t == 'Neck' else 0.3)
                lim = math.radians(35 if t == 'Neck' else 60)
                ang = 2 * math.acos(min(1.0, abs(rel.w)))
                if ang > lim: rel = Quaternion().slerp(rel, lim / ang)
                NECK[t] = (max(NECK[t][0], math.degrees(2 * math.acos(min(1.0, abs(old_rel.w))))), max(NECK[t][1], math.degrees(min(ang, lim))))
                d = dc @ rel
            d_arm = Ai @ (Cq @ d @ Cq.inverted()) @ A             # -> armature space
            desired[HEAD_AT[t]] = d_arm @ REST_ARM[HEAD_AT[t]]
        Mp = {}
        for bn in order:
            b = bones[bn]; base = (Mp[b.parent.name] @ REL[bn]) if b.parent else REL[bn].copy()
            if bn in desired:
                R = desired[bn].to_matrix().to_4x4(); R.translation = base.translation
                if bn == 'pelvis':
                    v = hp[fi * 3: fi * 3 + 3]
                    off = Vector((0.0 if inplace else v[0], v[1] - M['hipsY0'], 0.0 if inplace else v[2])) * k_h
                    off_b = C @ off                                   # glTF -> Blender world (metres)
                    R.translation = base.translation + (Ai.to_matrix() @ off_b) / ascale
                basis = base.inverted() @ R
            else:
                basis = Matrix.Identity(4)
            Mp[bn] = base @ basis
            pb = arm.pose.bones[bn]
            if bn in desired:
                pb.rotation_quaternion = basis.to_quaternion(); pb.keyframe_insert('rotation_quaternion', frame=fo + 1)
                if bn == 'pelvis': pb.location = basis.to_translation(); pb.keyframe_insert('location', frame=fo + 1)
    sc.frame_start, sc.frame_end = 1, out_n
    if PREVIEW:   # 4 stills of the body with this action: <export>/<mid>/motion/<id>_<k>.png
        sc.render.engine = 'BLENDER_EEVEE_NEXT'; sc.render.resolution_x, sc.render.resolution_y = 300, 450
        if not sc.camera:
            w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (0.2, 0.2, 0.22, 1)
            l = bpy.data.lights.new('k', 'SUN'); l.energy = 3; lo = bpy.data.objects.new('k', l); lo.rotation_euler = (0.8, 0.2, 0.5); sc.collection.objects.link(lo)
            cam = bpy.data.objects.new('c', bpy.data.cameras.new('c')); sc.collection.objects.link(cam); sc.camera = cam; cam.data.lens = 40
            cam.location = Vector((1.5, -4.6, 1.0)); cam.rotation_euler = (Vector((0, 0, 0.9)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        for k, fr in enumerate([1 + (out_n - 1) * t // 4 for t in (0, 1, 2, 3)]):
            sc.frame_set(fr); sc.render.filepath = OUT + '%s_%d.png' % (mid_, k); bpy.ops.render.render(write_still=True)
    for o in bpy.data.objects: o.select_set(False)
    arm.select_set(True); bpy.context.view_layer.objects.active = arm
    f = OUT + mid_ + '.fbx'
    bpy.ops.export_scene.fbx(filepath=f, use_selection=True, object_types={'ARMATURE'}, add_leaf_bones=False, bake_anim=True,
                             bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False, bake_anim_simplify_factor=0.0,
                             axis_forward='-Y', axis_up='Z', apply_unit_scale=True, global_scale=1.0, primary_bone_axis='Y', secondary_bone_axis='X')
    log(mid_, '%d frames @30, in place %s, -> %s' % (out_n, inplace, f))
    log(mid_, 'neck vs chest max: was %.0f deg, now %.0f; head vs chest: was %.0f, now %.0f' % (NECK['Neck'] + NECK['Head']))
    arm.animation_data.action = None
