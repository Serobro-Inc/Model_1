# mh_server command: project copies of Epic's face loops for the clip library, at 30 fps and cropped to 20 s
# (/Game/Mentors/Speech/<Cap>/AS_face_<name>): the 60 fps 45 s originals, once combined with the body motion
# (face_combine.py), stalled the editor's animation compression for over half an hour.
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
eal = unreal.EditorAssetLibrary; A = '/MetaHumanCharacter/Optional/Animation/TemplateAnimations/'
for src, nm in ((A + 'Technical_Loops/Idle/mhc_mh001_fmn_f_idle', 'idle'), (A + 'Expression_Loops/HappyA/mhc_mh002_fmn_f_facialloop_happy_f_s001', 'happy')):
    dst = SPEECH + '/AS_face_' + nm
    a = unreal.load_asset(dst) if eal.does_asset_exist(dst) else eal.duplicate_asset(src, dst)   # resample / crop are idempotent
    c = a.controller; L = a.get_play_length()
    c.open_bracket(unreal.Text('30 fps, 20 s'), True)
    try:
        c.set_frame_rate(unreal.FrameRate(30, 1), True)
        c.set_number_of_frames(unreal.FrameNumber(int(min(20.0, L) * 30)), True)
    finally: c.close_bracket(True)
    eal.save_loaded_asset(a); print(nm, 'from %.1fs ->' % L, '%.1fs' % a.get_play_length(), unreal.AnimationLibrary.get_num_frames(a), 'frames')
