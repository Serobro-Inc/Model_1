# mh_server command: stage exposure (EV100 from Saved/sculpt.json "ev", default 5.5)
import json, os
ev = float(json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'sculpt.json'))).get('ev', 5.5))
for a in eas.get_all_level_actors():
    if isinstance(a, unreal.PostProcessVolume):
        s = a.get_editor_property('settings')
        for kk in ('auto_exposure_min_brightness', 'auto_exposure_max_brightness'): s.set_editor_property('override_' + kk, True); s.set_editor_property(kk, ev)
        a.set_editor_property('settings', s)
print('ev', ev)
