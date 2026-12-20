# mh_server command: the current mentor's body = the full M1/F2 shape (C:/Tools/bodyref/work/<mid>_full.json from nricp.py:
# lengths, shoulders, hands, feet, only uniformly scaled). conform (joints estimated from the mesh) then set_body_mesh with the
# exact vertices (no parametric approximation). Face landmarks are compared before/after (the face must not move).
import json
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
CH = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); print('edit', mh.is_object_added_for_editing(CH) or mh.try_add_object_to_edit(CH))
V = json.load(open('C:/Tools/bodyref/work/%s_full.json' % MID)); J = json.load(open('C:/Tools/bodyref/work/%s_j.json' % MID))
L0 = [(p.x, p.y, p.z) for p in mh.get_face_landmarks(CH)]
v3 = [unreal.Vector3f(*p) for p in V]; r3 = [unreal.Vector3f(*p) for p in J['r']]
print('conform', mh.conform_body_to_target(CH, v3, r3, True, True))
# set_body_mesh expects another vertex order (scrambled the body): conform only
mh.commit_body_state(CH)
L1 = [(p.x, p.y, p.z) for p in mh.get_face_landmarks(CH)]
d = [sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5 for a, b in zip(L0, L1)]; print('face landmarks moved: max %.2f mean %.2f cm' % (max(d), sum(d) / len(d)))
print('save', unreal.EditorAssetLibrary.save_loaded_asset(CH)); print('BODY FULL DONE')
