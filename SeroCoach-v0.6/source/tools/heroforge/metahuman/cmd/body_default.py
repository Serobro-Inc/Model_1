# mh_server command: the current mentor gets MetaHuman's stock base body (user: plain MetaHuman bodies, no proportion changes):
# conform to the base character's own body (base_bodies.py) - replaces any earlier fitted body. Face landmarks compared before/after.
import json
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
CH = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); print('edit', mh.is_object_added_for_editing(CH) or mh.try_add_object_to_edit(CH))
g = 'female' if MID in ('nova', 'hale') else 'male'
V = json.load(open('C:/Tools/bodyref/work/base_%s_v.json' % g)); J = json.load(open('C:/Tools/bodyref/work/base_%s_j.json' % g))
L0 = [(p.x, p.y, p.z) for p in mh.get_face_landmarks(CH)]
print('conform to base', g, mh.conform_body_to_target(CH, [unreal.Vector3f(*p) for p in V], [unreal.Vector3f(*p) for p in J['r']], True, True))
mh.commit_body_state(CH)
L1 = [(p.x, p.y, p.z) for p in mh.get_face_landmarks(CH)]
d = [sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5 for a, b in zip(L0, L1)]; print('face landmarks moved: max %.2f mean %.2f cm' % (max(d), sum(d) / len(d)))
print('save', unreal.EditorAssetLibrary.save_loaded_asset(CH)); print('BODY DEFAULT DONE')
