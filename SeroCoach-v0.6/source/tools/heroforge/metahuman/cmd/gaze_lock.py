# mh_server command: eye contact for the listening / emotion loops. Epic's face idle (and HappyA) look around the room - eye-look
# curves up to 0.86 down / 0.72 sideways - so in the app the mentor seemed to avoid the user's eyes whenever they listened (2026-11-25).
# Scales every ctrl_expressions_eyelook* curve of the current mentor's idle / happy face animations (base and the combined _B copy)
# to GAZE (default 0.15: small saccade-like life, eyes stay on the lens). Idempotent: the untouched curves are kept in
# Saved/gaze_lock_<mid>.json and the scale is always applied to those.
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
AL = unreal.AnimationLibrary; eal = unreal.EditorAssetLibrary; FLOAT = unreal.RawCurveTrackTypes.RCT_FLOAT
GAZE = float(os.environ.get('SERO_GAZE', '0.15'))
SV = unreal.Paths.project_saved_dir(); ST = os.path.join(SV, 'gaze_lock_%s.json' % MID)
orig = json.load(open(ST)) if os.path.exists(ST) else {}
for nm in ('AS_face_idle20', 'AS_face_idle20_B', 'AS_face_happy', 'AS_face_happy_B'):
    p = SPEECH + '/' + nm
    if not eal.does_asset_exist(p): print(nm, 'missing'); continue
    a = unreal.load_asset(p); n = 0
    # one bracket = one compression rebuild (unbracketed, every added key rebuilt it: ~50 ms x 2700 keys x 8 curves per animation)
    a.controller.open_bracket(unreal.Text('gaze lock'), True)
    try:
        for c in [str(c) for c in AL.get_animation_curve_names(a, FLOAT)]:
            if 'eyelook' not in c.lower(): continue
            key = nm + '|' + c
            if key not in orig:   # first run: remember the untouched curve
                t, v = AL.get_float_keys(a, c)
                if not v: continue
                orig[key] = [list(t), list(v)]
            t0, v0 = orig[key]
            AL.remove_curve(a, c, False); AL.add_curve(a, c, FLOAT, False)
            AL.add_float_curve_keys(a, c, t0, [x * GAZE for x in v0]); n += 1
    finally: a.controller.close_bracket(True)
    eal.save_loaded_asset(a); print(nm, n, 'eye-look curves x', GAZE)
    json.dump(orig, open(ST, 'w'))
