# mh_server command: re-fits NOVA's head (face state) to the current body so the head mesh's lower neck / collarbone skirt matches
# the slimmer torso (after body changes it stayed at the old chest and poked through the shirt as a skin "ribbon"), then puts the
# sculpted face back: the 81 face landmarks are recorded first and translated back to where they were (2 passes). Saves NOVA.
import json, os
SV = unreal.Paths.project_saved_dir()
def lmk(): return [(p.x, p.y, p.z) for p in mh.get_face_landmarks(NOVA)]
json.dump(list(mh.get_face_model_coefficients(NOVA)), open(os.path.join(SV, 'coefficients_before_fitneck.json'), 'w'))
L0 = lmk(); print('landmarks', len(L0))
try: mh.remove_face_rig(NOVA)
except Exception as e: print('rig', e)
ok = mh.fit_face_state_from_body_with_eyes_teeth_template(NOVA, None, None, None, False); print('fit to body', ok)
for it in range(3):
    L1 = lmk(); d = [(a[0] - b[0], a[1] - b[1], a[2] - b[2]) for a, b in zip(L0, L1)]
    err = max((x * x + y * y + z * z) ** 0.5 for x, y, z in d); print('pass', it, 'max landmark offset %.3f' % err)
    if err < 0.05: break
    mh.translate_face_landmarks(NOVA, list(range(len(d))), [unreal.Vector(*v) for v in d])
mh.commit_face_state(NOVA)
L1 = lmk(); print('final max offset %.3f' % max(sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5 for a, b in zip(L0, L1)))
print('save', unreal.EditorAssetLibrary.save_loaded_asset(NOVA))
