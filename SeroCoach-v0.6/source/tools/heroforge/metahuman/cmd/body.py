# mh_server command: body measurements from Saved/next_body.json (next_body_<mid>.json for other mentors; same keys as mh_body.py: cm targets, "fat_frac" 0 = leanest,
# "muscularity", "pin": [...]) applied to NOVA without re-rigging (rigging comes once, after the look is final), then full-body
# portraits export/<mid>/sculpt/<tag>_body{f,s,b}.png. Tag from Saved/sculpt.json.
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
SV = unreal.Paths.project_saved_dir()
want = json.load(open(os.path.join(SV, 'next_body.json' if MID == 'nova' else 'next_body_%s.json' % MID))); tag = json.load(open(os.path.join(SV, 'sculpt.json'))).get('tag', 'body')
try: mh.remove_face_rig(NOVA)
except Exception as e: print('rig', e)
cons = {str(x.name).lower().replace(' ', '_'): x for x in mh.get_body_constraints(NOVA)}
print('before', {k: round(cons[k].target_measurement, 1) for k in ('neck', 'neck_base', 'chest', 'underbust', 'waist', 'hip', 'thigh', 'bicep', 'forearm', 'calf', 'across_shoulder', 'fat', 'muscularity') if k in cons})
if want.get('reset'):   # from scratch: every measurement released, only the ones listed below drive the parametric body
    for c in cons.values(): c.is_active = False
for k in ('height', 'underbust'): cons[k].is_active = True
for k in want.get('pin', []): cons[k].is_active = True
for k in want.get('unpin', []):   # released: the Creator derives them (a forced thin neck left the head's neck skirt poking out)
    if k in cons: cons[k].is_active = False
for k, v in want.items():
    if k in cons and not isinstance(v, (list, dict, bool)): cons[k].is_active = True; cons[k].target_measurement = float(v)
if 'fat_frac' in want:
    f = cons['fat']; f.is_active = True; f.target_measurement = f.min_measurement + (f.max_measurement - f.min_measurement) * float(want['fat_frac'])
mh.set_body_constraints(NOVA, list(cons.values())); mh.commit_body_state(NOVA)
after = {str(x.name).lower().replace(' ', '_'): x for x in mh.get_body_constraints(NOVA)}
print('after', {k: round(after[k].target_measurement, 1) for k in ('chest', 'underbust', 'waist', 'hip', 'thigh', 'bicep', 'forearm', 'calf', 'across_shoulder', 'fat', 'muscularity') if k in after})
print('ranges', {k: (round(after[k].min_measurement, 1), round(after[k].max_measurement, 1)) for k in ('fat', 'muscularity', 'bicep', 'thigh', 'waist', 'chest', 'hip') if k in after})
globals().get('refresh', lambda: None)()   # stage.py's preview respawn (absent in a fresh session after init.py)


def shotb(tag):
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    for v, cam in (('bodyf', unreal.Vector(0, 300, 95)), ('bodys', unreal.Vector(-300, 0, 95)), ('bodyb', unreal.Vector(0, -300, 95))):
        rt = unreal.RenderingLibrary.create_render_target2d(world, 640, 1080, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
        cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, cam, unreal.MathLibrary.find_look_at_rotation(cam, unreal.Vector(0, 0, 90)))
        cc = cap.capture_component2d; cc.set_editor_property('texture_target', rt); cc.set_editor_property('fov_angle', 22.0)
        cc.set_editor_property('capture_source', unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
        bias = json.load(open(os.path.join(SV, 'sculpt.json'))).get('bias')
        if bias is not None:   # manual exposure, as stage.py shot()
            pp = cc.get_editor_property('post_process_settings'); pp.set_editor_property('override_auto_exposure_method', True)
            pp.set_editor_property('auto_exposure_method', unreal.AutoExposureMethod.AEM_MANUAL); pp.set_editor_property('override_auto_exposure_bias', True)
            pp.set_editor_property('auto_exposure_bias', float(bias)); cc.set_editor_property('post_process_settings', pp)
        cc.capture_scene()
        unreal.RenderingLibrary.export_render_target(world, rt, SCULPT, '%s_%s.png' % (tag, v)); eas.destroy_actor(cap)


DEFER = 15
