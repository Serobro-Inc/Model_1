# mh_server command: app library motions converted onto the mentor's MetaHuman body (mh_motion_fbx.py -> <export>/motion/<id>.fbx)
# -> /Game/Mentors/Motion/<Cap>/AS_<Cap>_M_<id> (animation on the body skeleton), and Saved/face_combine.json jobs so the face
# animation carries the body's spine / neck / head motion (cmd/face_combine.py) -> /Game/Mentors/Speech/<Cap>/AS_face_m_<id>_B.
# Saved/motion_import.json: ["jumping_jacks", ...]
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
SV = unreal.Paths.project_saved_dir(); ids = json.load(open(os.path.join(SV, 'motion_import.json')))
eal = unreal.EditorAssetLibrary; at = unreal.AssetToolsHelpers.get_asset_tools()
for cv in ('Interchange.FeatureFlags.Import.FBX 0',): unreal.SystemLibrary.execute_console_command(None, cv)
body = unreal.load_asset(UNP + '/Body/SKM_%s_BodyMesh' % NAME)
jobs = []
for mid_ in ids:
    dst = MOTION; name = 'AS_%s_M_%s' % (CAP, mid_)
    if eal.does_asset_exist(dst + '/' + name): eal.delete_asset(dst + '/' + name)
    t = unreal.AssetImportTask(); t.filename = EXPORT + 'motion/%s.fbx' % mid_; t.destination_path = dst; t.destination_name = name
    t.replace_existing = True; t.automated = True; t.save = True
    o = unreal.FbxImportUI(); o.import_mesh = False; o.import_animations = True; o.import_materials = False; o.import_textures = False
    o.mesh_type_to_import = unreal.FBXImportType.FBXIT_ANIMATION; o.skeleton = body.skeleton
    o.anim_sequence_import_data.set_editor_property('animation_length', unreal.FBXAnimationLengthImportType.FBXALIT_EXPORTED_TIME)
    for k, v in (('snap_to_closest_frame_boundary', True), ('use_default_sample_rate', False), ('custom_sample_rate', 30), ('import_bone_tracks', True)):
        o.anim_sequence_import_data.set_editor_property(k, v)
    t.options = o; at.import_asset_tasks([t])
    got = [p for p in t.imported_object_paths if isinstance(unreal.load_asset(p), unreal.AnimSequence)]
    if not got: print(mid_, 'import FAILED', list(t.imported_object_paths)); continue
    an = unreal.load_asset(got[0]); print(mid_, '->', got[0], '%.2fs' % an.get_play_length())
    src = next((SPEECH + '/' + f for f in ('AS_face_idle20', 'AS_face_idle20_B', 'AS_face_idle_B', 'AS_face_idle') if eal.does_asset_exist(SPEECH + '/' + f)), None)
    if not src: print(mid_, 'no idle face animation in', SPEECH); continue
    jobs.append([src, got[0].split('.')[0], SPEECH + '/AS_face_m_' + mid_ + '_B'])
json.dump(jobs, open(os.path.join(SV, 'face_combine.json'), 'w'), indent=1)
print('face combine jobs', len(jobs))
