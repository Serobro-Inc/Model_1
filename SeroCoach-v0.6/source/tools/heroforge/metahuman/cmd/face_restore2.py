# mh_server command: current mentor's ORIGINAL face back from its 2026-11-18 face mesh (/Game/Mentors/Restore/SKM_<Cap>_Face18,
# imported by face_restore.py) via import_from_template: vertices matched by UVs, eyes + teeth too; the neck stays adaptive
# to the body. Coefficients before are saved to export/<mid>/built/face_coeffs_before_restore.json (undo).
import json
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); eal = unreal.EditorAssetLibrary
CH = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); print('edit', mh.is_object_added_for_editing(CH) or mh.try_add_object_to_edit(CH))
sk = unreal.load_asset('/Game/Mentors/Restore/SKM_%s_Face18' % CAP); print('template', sk)
L0 = [(p.x, p.y, p.z) for p in mh.get_face_landmarks(CH)]
p = unreal.ImportFromTemplateParams(); p.set_editor_property('match_vertices_by_u_vs', True); p.set_editor_property('use_eye_meshes', True); p.set_editor_property('use_teeth_mesh', True)
p.set_editor_property('isolate_head_from_body', False)
r = mh.import_from_template(CH, sk, None, None, None, p); print('import', r)
L1 = [(q.x, q.y, q.z) for q in mh.get_face_landmarks(CH)]
d = [sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5 for a, b in zip(L0, L1)]; print('landmarks moved: max %.2f mean %.2f cm' % (max(d), sum(d) / len(d)))
mh.commit_face_state(CH); print('save', eal.save_loaded_asset(CH)); print('FACE RESTORE2 DONE')
