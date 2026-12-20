# Mocap BVH -> FBX for Unreal's IK retargeter (exercise / gesture clips on the MetaHuman): imports each pick from
# source/tools/motion/mocap_picks.json (start / len trims honoured), adds a one-triangle proxy mesh skinned to the hips (Unreal will
# not import a skeleton without a mesh) and exports <export>/<id>/mocap/<pick>.fbx (cm, Z up, baked animation).
#   blender -b -P mh_bvh_fbx.py -- <pick> [<pick> ...]
import bpy, sys, os, json
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/'
picks = json.load(open(ROOT + 'source/tools/motion/mocap_picks.json'))
names = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
OUT = ROOT + 'models/unreal/export/%s/mocap/' % os.environ.get('SERO_MENTOR', 'nova'); os.makedirs(OUT, exist_ok=True)
SRC = {'cmu': ROOT + 'models/motion/cmu/', 'bandai': ROOT + 'models/motion/bandai/', '100style': ROOT + 'models/motion/100style/', 'lafan1': ROOT + 'models/motion/lafan1/'}


def find(src, f):
    base = SRC.get(src, ROOT + 'models/motion/' + src + '/')
    if os.path.exists(base + f): return base + f
    for d, _, fs in os.walk(base):
        if os.path.basename(f) in fs: return os.path.join(d, os.path.basename(f))
    return None


for nm in names:
    p = picks[nm]; path = find(p['src'], p['file'])
    if not path: print('missing', nm, p['file']); continue
    bpy.ops.wm.read_factory_settings(use_empty=True)
    # to metres (CMU BVH is in inches-ish, Bandai in cm): measure, then re-import with global_scale, which scales the root
    # translation keys too (an object scale would not, and the retargeted pelvis flew off)
    imp = lambda gs: bpy.ops.import_anim.bvh(filepath=path, global_scale=gs, rotate_mode='NATIVE', axis_forward='-Z', axis_up='Y',
                                             update_scene_fps=True, update_scene_duration=True)
    imp(1.0); arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    h = max((arm.matrix_world @ b.head_local).z for b in arm.data.bones) - min((arm.matrix_world @ b.head_local).z for b in arm.data.bones)
    s = 1.6 / h if h > 0 else 1.0
    bpy.ops.wm.read_factory_settings(use_empty=True); imp(s)
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE'); sc = bpy.context.scene
    # BVH rest poses keep the hips at the origin and the feet below the floor; Unreal's retargeter scales pelvis motion by the
    # rest pelvis height, so stand the rest skeleton on the floor and take the same lift back out of the root's translation keys
    from mathutils import Vector
    bpy.context.view_layer.update()
    dz = -min((arm.matrix_world @ b.head_local).z for b in arm.data.bones)
    root = arm.data.bones[0]; loc_dz = (arm.matrix_world.to_3x3() @ root.matrix_local.to_3x3()).inverted() @ Vector((0, 0, -dz))
    arm.location.z += dz; bpy.context.view_layer.objects.active = arm; arm.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)
    act = arm.animation_data.action
    for fc in act.fcurves:
        if fc.data_path == 'pose.bones["%s"].location' % root.name:
            for kp in fc.keyframe_points: kp.co[1] += loc_dz[fc.array_index]; kp.handle_left[1] += loc_dz[fc.array_index]; kp.handle_right[1] += loc_dz[fc.array_index]
    # centre the performer: the first frame's hips over the origin (the clip camera frames the mentor at the origin)
    sc.frame_set(sc.frame_start + (int(p.get('start', 0) * sc.render.fps) if 'start' in p else 0)); bpy.context.view_layer.update()
    hp = arm.matrix_world @ arm.pose.bones[root.name].head
    loc_c = (arm.matrix_world.to_3x3() @ root.matrix_local.to_3x3()).inverted() @ Vector((-hp.x, -hp.y, 0))
    for fc in act.fcurves:
        if fc.data_path == 'pose.bones["%s"].location' % root.name:
            for kp in fc.keyframe_points: kp.co[1] += loc_c[fc.array_index]; kp.handle_left[1] += loc_c[fc.array_index]; kp.handle_right[1] += loc_c[fc.array_index]
    fps = sc.render.fps
    if 'start' in p: sc.frame_start = int(p['start'] * fps) + 1
    if 'len' in p: sc.frame_end = min(sc.frame_end, sc.frame_start + int(p['len'] * fps))
    hips = arm.data.bones[0].name
    me = bpy.data.meshes.new('proxy'); me.from_pydata([(0, 0, 0), (0.01, 0, 0), (0, 0.01, 0)], [], [(0, 1, 2)])
    ob = bpy.data.objects.new('proxy', me); sc.collection.objects.link(ob); ob.parent = arm
    g = ob.vertex_groups.new(name=hips); g.add([0, 1, 2], 1.0, 'REPLACE'); ob.modifiers.new('Armature', 'ARMATURE').object = arm
    bpy.ops.object.select_all(action='DESELECT'); arm.select_set(True); ob.select_set(True); bpy.context.view_layer.objects.active = arm
    bpy.ops.export_scene.fbx(filepath=OUT + nm + '.fbx', use_selection=True, object_types={'ARMATURE', 'MESH'}, add_leaf_bones=False, bake_anim=True,
                             bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False, bake_anim_simplify_factor=0.0, apply_unit_scale=True, apply_scale_options='FBX_SCALE_ALL',   # root bone at scale 1 (x100 broke pelvis motion)
                             global_scale=1.0, axis_forward='-Y', axis_up='Z')
    print('fbx', nm, os.path.basename(path), 'frames', sc.frame_start, sc.frame_end, '@', fps, 'scale %.3f' % s, 'root', hips)
