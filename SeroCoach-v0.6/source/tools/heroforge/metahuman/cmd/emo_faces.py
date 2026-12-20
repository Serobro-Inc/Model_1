# mh_server command (2026-12-04): soft emotional faces for the talking close-ups (mh_clips.py close_happy / close_sad /
# close_surprise). Copies of Epic's expression loops at 30 fps, cropped to SECS, with every ctrl_expressions curve scaled to
# STRENGTH (Epic's loops are acted at full strength: a wide grin, laughing squint), the eye-look curves to GAZE (eye contact, as
# gaze_lock.py) and blinks kept as they are. -> /Game/Mentors/Speech/<Cap>/AS_face_<emo>_soft, then face_combine.py adds the calm
# body motion (_B). Female loops for NOVA / VESSA, male loops for KADE / SAGE / HALE.
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
AL = unreal.AnimationLibrary; eal = unreal.EditorAssetLibrary; FLOAT = unreal.RawCurveTrackTypes.RCT_FLOAT
A = '/MetaHumanCharacter/Optional/Animation/TemplateAnimations/Expression_Loops/'
# 0.4 read as barely any emotion (user, 2026-12-04); full strength laughed / squinted. Per emotion, SERO_EMO_STRENGTH overrides all.
STRENGTHS = {'happy': 0.85, 'sad': 0.8, 'surprise': 0.9}; GAZE = 0.15; SECS = 10.0
if os.environ.get('SERO_EMO_STRENGTH'): STRENGTHS = {k: float(os.environ['SERO_EMO_STRENGTH']) for k in STRENGTHS}
FEMALE = MID in ('nova', 'vessa')
SRC = {
    'happy': A + ('HappyA/mhc_mh002_fmn_f_facialloop_happy_f_s001' if FEMALE else 'HappyB/ue_mh002_fmn_f_facialloop_happy_m_s001'),
    'sad': A + ('SadA/mhc_mh002_fmn_f_facialloop_sad_f_s001' if FEMALE else 'SadB/mhc_mh002_fmn_f_facialloop_sad_m_s001'),
    'surprise': A + ('SurpriseA/mhc_mh002_fmn_f_facialloop_surprise_f_s001' if FEMALE else 'SurpriseB/mhc_mh002_fmn_f_facialloop_surprise_m_s001'),
}
for emo, src in SRC.items():
    dst = SPEECH + '/AS_face_%s_soft' % emo
    for old in (dst, dst + '_B'):                 # always rebuilt from Epic's original (the scaling is not idempotent); the _B copy
        if eal.does_asset_exist(old):             # too: face_combine.py reuses an existing _B and only rewrites its body bones
            eal.delete_asset(old)
    a = eal.duplicate_asset(src, dst); L = a.get_play_length()
    c = a.controller
    c.open_bracket(unreal.Text('soft emotion'), True)
    try:
        c.set_frame_rate(unreal.FrameRate(30, 1), True)
        c.set_number_of_frames(unreal.FrameNumber(int(min(SECS, L) * 30)), True)
        n = 0
        for cn in [str(x) for x in AL.get_animation_curve_names(a, FLOAT)]:
            low = cn.lower()
            if 'ctrl_expressions' not in low or 'blink' in low:
                continue
            k = GAZE if 'eyelook' in low else STRENGTHS[emo]
            t, v = AL.get_float_keys(a, cn)
            if not v:
                continue
            AL.remove_curve(a, cn, False); AL.add_curve(a, cn, FLOAT, False)
            AL.add_float_curve_keys(a, cn, list(t), [x * k for x in v]); n += 1
    finally:
        c.close_bracket(True)
    eal.save_loaded_asset(a)
    print(MID, emo, 'soft face: %d curves x %.2f (eye-look x %.2f), %.1fs' % (n, STRENGTHS[emo], GAZE, a.get_play_length()))
