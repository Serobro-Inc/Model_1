# Prints a mentor character's texture-related properties to Saved/mh_inspect.log (debugging the face texture export).
import os, unreal
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_inspect.log')
out = open(LOG, 'w', encoding='utf-8')
c = unreal.load_asset('/Game/Mentors/MH_Titan.MH_Titan')
for n in sorted(dir(c)):
    if n.startswith('_'): continue
    if any(k in n.lower() for k in ('texture', 'skin', 'face', 'rig', 'synth', 'preview')):
        try: v = getattr(c, n); out.write('%s = %s\n' % (n, v if not callable(v) else '<fn>'))
        except Exception as e: out.write('%s: %s\n' % (n, e))
for prop in ('skin_settings', 'synthesized_face_textures', 'high_res_face_textures', 'face_textures', 'body_textures'):
    try: out.write('PROP %s = %s\n' % (prop, c.get_editor_property(prop)))
    except Exception as e: out.write('PROP %s: %s\n' % (prop, e))
out.close()
if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()
