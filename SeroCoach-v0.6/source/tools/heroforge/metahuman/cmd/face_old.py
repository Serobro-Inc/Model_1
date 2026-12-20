# mh_server command: the current mentor's face from its previous version (export/<mid>/built/face_old.fbx: KADE/SAGE/VESSA/HALE
# 2026-11-18, NOVA 2026-11-28, chosen by the user) via import_from_template (vertices matched by UVs, eyes + teeth too, neck
# stays adaptive to the current body). Face coefficients before -> built/face_coeffs_before_old.json (undo).
import json
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); eal = unreal.EditorAssetLibrary
CH = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); print('edit', mh.is_object_added_for_editing(CH) or mh.try_add_object_to_edit(CH))
D = '/Game/Mentors/Restore'; nm = 'SKM_%s_FaceOld' % CAP
ui = unreal.FbxImportUI(); ui.import_mesh = True; ui.import_as_skeletal = True; ui.import_materials = False; ui.import_textures = False; ui.import_animations = False
ui.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH; ui.skeletal_mesh_import_data.set_editor_property('import_morph_targets', False)
if not eal.does_asset_exist(D + '/' + nm):
    t = unreal.AssetImportTask(); t.filename = EXPORT + 'built/face_old.fbx'; t.destination_path = D; t.destination_name = nm; t.automated = True; t.replace_existing = True; t.save = True; t.options = ui
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t]); print('imported', t.imported_object_paths)
sk = unreal.load_asset(D + '/' + nm); print('template', sk)
json.dump(list(mh.get_face_model_coefficients(CH)), open(EXPORT + 'built/face_coeffs_before_old.json', 'w'))
L0 = [(p.x, p.y, p.z) for p in mh.get_face_landmarks(CH)]
p = unreal.ImportFromTemplateParams(); p.set_editor_property('match_vertices_by_u_vs', True); p.set_editor_property('use_eye_meshes', True); p.set_editor_property('use_teeth_mesh', True)
r = mh.import_from_template(CH, sk, None, None, None, p); print('import', r)
L1 = [(q.x, q.y, q.z) for q in mh.get_face_landmarks(CH)]
d = [sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5 for a, b in zip(L0, L1)]; print('landmarks moved: max %.2f mean %.2f cm' % (max(d), sum(d) / len(d)))
mh.commit_face_state(CH); print('save', eal.save_loaded_asset(CH)); print('FACE OLD DONE')
