# mh_server command: MetaHuman's stock base bodies (MHC_Base_Male / MHC_Base_Female) in conform order + joints ->
# C:/Tools/bodyref/work/base_{male,female}_v.json / _j.json (targets for body_default.py)
import json
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for g in ('Male', 'Female'):
    B = unreal.load_asset('/Game/EditableCharacters/Base_%s/MHC_Base_%s' % (g, g)); print(g, 'edit', mh.is_object_added_for_editing(B) or mh.try_add_object_to_edit(B))
    a = mh.spawn_meta_human_actor(B, True)
    body = [c for c in a.get_components_by_class(unreal.SkeletalMeshComponent) if c.get_name() == 'Body'][0].get_skeletal_mesh_asset()
    r = mh.get_mesh_for_body_conforming_from_template(B, body, None, False); print(g, 'verts', r[0], len(r[1]))
    json.dump([[p.x, p.y, p.z] for p in r[1]], open('C:/Tools/bodyref/work/base_%s_v.json' % g.lower(), 'w'))
    j = mh.get_joints_for_body_conforming_from_template(body); print(g, 'joints', j[0])
    json.dump({'t': [[p.x, p.y, p.z] for p in j[1]], 'r': [[p.x, p.y, p.z] for p in j[2]]}, open('C:/Tools/bodyref/work/base_%s_j.json' % g.lower(), 'w'))
    eas.destroy_actor(a)
print('BASE BODIES DONE')
