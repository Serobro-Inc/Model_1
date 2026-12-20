# Exports the sportswear from <export>/clothes/<id>_clothes.blend as one skinned FBX on the MetaHuman body skeleton
# (garments + soles + laces, modifiers applied, armature deform only) -> <export>/clothes/<id>_sportswear.fbx, for Unreal.
#   blender -b -P mh_clothes_fbx.py -- <id>
import bpy, sys, os
MID = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else 'nova'
D = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/clothes/' % MID
bpy.ops.wm.open_mainfile(filepath=D + '%s_clothes.blend' % MID)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
PARTS = ('Socks', 'ShoeUpper', 'Sole_', 'Lace_') if os.environ.get('SERO_PARTS') == 'shoes' else ('SportsTop', 'Shorts', 'Socks', 'ShoeUpper', 'Sole_', 'Lace_')
keep = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith(PARTS)]   # 'shoes': worn with the MetaHuman default garment
for o in bpy.data.objects: o.select_set(False)
for o in keep:
    bpy.context.view_layer.objects.active = o
    for m in list(o.modifiers):   # bake solidify / subsurf into the mesh; keep the armature deform for the FBX skin
        if m.type != 'ARMATURE': bpy.ops.object.modifier_apply(modifier=m.name)
    if o.parent_type == 'BONE':   # soles / laces ride a foot bone: turn that into a full-weight skin
        b = o.parent_bone; mw = o.matrix_world.copy(); o.parent = arm; o.parent_type = 'OBJECT'; o.matrix_world = mw
        g = o.vertex_groups.new(name=b); g.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
        if not any(m.type == 'ARMATURE' for m in o.modifiers): o.modifiers.new('Armature', 'ARMATURE').object = arm
    o.select_set(True)
arm.select_set(True); bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.fbx(filepath=D + '%s_sportswear.fbx' % MID, use_selection=True, object_types={'ARMATURE', 'MESH'}, add_leaf_bones=False,
                         use_armature_deform_only=False, bake_anim=False, mesh_smooth_type='FACE', axis_forward='-Y', axis_up='Z', global_scale=1.0,
                         apply_unit_scale=True)
print('exported', [o.name for o in keep])
