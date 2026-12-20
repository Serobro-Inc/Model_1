# Run in the open editor (py console): fixed exposure for the stage (auto exposure brightens her against the black sky) through an
# unbound post-process volume 'StageExposure', and a camera preset. Settings from Saved/expo.json {"ev": 8, "cam": "body"|"face"|"arm"}.
# Log Saved/mh_expo.log.
import os, time, json, traceback
import unreal
SAVED = unreal.Paths.project_saved_dir(); LOG = os.path.join(SAVED, 'mh_expo.log')


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    cfg = json.load(open(os.path.join(SAVED, 'expo.json')))
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem); eas.select_nothing()
    pp =next((a for a in eas.get_all_level_actors() if a.get_actor_label() == 'StageExposure'), None)
    if not pp:
        pp = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0)); pp.set_actor_label('StageExposure')
    pp.set_editor_property('unbound', True); s = pp.get_editor_property('settings')
    for k, v in (('auto_exposure_min_brightness', cfg['ev']), ('auto_exposure_max_brightness', cfg['ev']), ('auto_exposure_bias', cfg.get('bias', 0.0))):
        s.set_editor_property('override_' + k, True); s.set_editor_property(k, float(v))
    pp.set_editor_property('settings', s)
    cams = {'body': ((-30, 260, 110), (0, 0, 100)), 'face': ((-6, 62, 163), (0, 4, 160)), 'arm': ((-30, 75, 118), (-36, 0, 112)), 'arms': ((0, 150, 120), (0, 0, 115)), 'legs': ((0, 140, 45), (0, 0, 40))}
    c, t = cams[cfg.get('cam', 'body')]; c = unreal.Vector(*c)
    unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(c, unreal.MathLibrary.find_look_at_rotation(c, unreal.Vector(*t)))
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level(); log('ev %s cam %s' % (cfg['ev'], cfg.get('cam')))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
