# mh_server command: skin tone / face texture / iris tint of the current mentor from Saved/look_<mid>.json:
#   {"u": .32, "v": .45, "face_tex": 99, "iris_tint": [r, g, b], "iris_sat": 1.1, "freckles": [density, strength]}
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
L = json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'look_%s.json' % MID)))
c = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); mh.is_object_added_for_editing(c) or mh.try_add_object_to_edit(c)
sk = c.get_editor_property('skin_settings'); s = sk.skin
for k, a in (('u', 'u'), ('v', 'v'), ('face_tex', 'face_texture_index')):
    if k in L: setattr(s, a, L[k])
sk.skin = s
if 'freckles' in L: fr = sk.freckles; fr.density, fr.strength = L['freckles']; sk.freckles = fr
mh.commit_skin_settings(c, sk)
if 'iris_tint' in L:
    e = c.get_editor_property('eyes_settings')
    for side in ('eye_left', 'eye_right'):
        eye = getattr(e, side); iris = eye.iris; iris.global_tint = unreal.LinearColor(*L['iris_tint'], 1.0); iris.global_saturation = L.get('iris_sat', 1.0)
        eye.iris = iris; setattr(e, side, eye)
    mh.commit_eyes_settings(c, e)
print('look', L, 'save', unreal.EditorAssetLibrary.save_loaded_asset(c))
