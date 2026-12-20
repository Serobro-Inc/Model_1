# NOVA revealing outfit (2026-11-26): the bandeau bra + straps + denim hot pants from mh_clothes.py (SERO_CUT=crop ->
# clothes_crop/<id>_clothes.blend) merged with the socks + trainers of the current outfit FBX (mh_shoes.py -> clothes/<id>_sportswear.fbx)
# into one skinned FBX on the body skeleton -> clothes/<id>_sportswear.fbx (old file kept as <id>_sportswear_tee.fbx).
#   blender -b -P mh_outfit_merge.py -- <id>
import bpy, sys, os, shutil
MID = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else 'nova'
E = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
SRC_FBX = E + 'clothes/%s_sportswear_tee.fbx' % MID
if not os.path.exists(SRC_FBX): shutil.copy2(E + 'clothes/%s_sportswear.fbx' % MID, SRC_FBX)
bpy.ops.wm.open_mainfile(filepath=E + 'clothes_crop/%s_clothes.blend' % MID)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
GARM = ('SportsTop', 'Shorts')
# the armature may be parented to the body mesh (built FBX); keep its world transform before that mesh is deleted
_mw = arm.matrix_world.copy(); arm.parent = None; arm.matrix_world = _mw
for o in list(bpy.data.objects):
    if o is arm: continue
    if not (o.type == 'MESH' and o.name.startswith(GARM)): bpy.data.objects.remove(o)
keep = [o for o in bpy.data.objects if o.type == 'MESH']
for o in keep:
    bpy.context.view_layer.objects.active = o
    for m in list(o.modifiers):
        if m.type != 'ARMATURE': bpy.ops.object.modifier_apply(modifier=m.name)
before = set(bpy.data.objects)
bpy.ops.import_scene.fbx(filepath=SRC_FBX)
new = [o for o in bpy.data.objects if o not in before]
arm2 = next(o for o in new if o.type == 'ARMATURE')
# both skeletons are the MetaHuman body rig: check they agree in world space before moving the shoes over
err = max((arm.matrix_world @ arm.data.bones[b.name].head_local - arm2.matrix_world @ b.head_local).length
          for b in arm2.data.bones if b.name in ('pelvis', 'spine_03', 'thigh_l', 'calf_r', 'foot_l', 'foot_r', 'ball_l', 'head', 'upperarm_l'))
print('skeleton mismatch %.4f m' % err)
if err > 0.01: raise SystemExit('skeletons differ: %.3f m' % err)
for o in new:
    if o.type != 'MESH': continue
    if o.name.startswith(('SportsTop', 'Shorts')): bpy.data.objects.remove(o); continue   # (the tee FBX has none; safety)
    mw = o.matrix_world.copy(); o.parent = arm; o.matrix_world = mw
    for m in o.modifiers:
        if m.type == 'ARMATURE': m.object = arm
    keep.append(o)
bpy.data.objects.remove(arm2)
# Blender suffixes clashing names ("Lace.001"); Unreal slots must be the plain names (MI_<slot>, mh_outfit_mats.py SLOTS)
import re
for o in keep:
    for s in o.material_slots:
        m = s.material
        if m and re.search(r'\.\d{3}$', m.name):
            base = re.sub(r'\.\d{3}$', '', m.name)
            if base in bpy.data.materials: s.material = bpy.data.materials[base]
            else: m.name = base
for o in bpy.data.objects: o.select_set(False)
for o in keep: o.select_set(True)
arm.select_set(True); bpy.context.view_layer.objects.active = arm
out = E + 'clothes/%s_sportswear.fbx' % MID
bpy.ops.export_scene.fbx(filepath=out, use_selection=True, object_types={'ARMATURE', 'MESH'}, add_leaf_bones=False,
                         use_armature_deform_only=False, bake_anim=False, mesh_smooth_type='FACE', axis_forward='-Y', axis_up='Z', global_scale=1.0,
                         apply_unit_scale=True)
bpy.ops.wm.save_as_mainfile(filepath=E + 'clothes_crop/%s_outfit_merged.blend' % MID)
print('exported', out, sorted(o.name for o in keep))
print('materials', sorted({s.material.name for o in keep for s in o.material_slots if s.material}))
