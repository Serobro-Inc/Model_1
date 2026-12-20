# mh_server command (after face_combine): the speech animations (<Speech>/AS_<phrase>_B, AS_talkloop_B) carry curves only, so the face
# rig's ~55 neck corrective joints (FACIAL_*Neck*) stay in the reference pose while the head moves, and the head mesh's skirt pushes
# through a fitted shirt at the shoulders (NOVA's close_talk). The face idle (AS_face_idle20_B, combined with the same body idle on the
# same timeline) has them baked: copy those joint tracks (local space, time modulo the idle's length) into every speech animation.
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
APE = unreal.AnimPoseExtensions; _o = unreal.AnimPoseEvaluationOptions(); eal = unreal.EditorAssetLibrary
_idle = next((unreal.load_asset(SPEECH + n) for n in ('/AS_face_idle20_B', '/AS_face_idle_B') if eal.does_asset_exist(SPEECH + n)), None)
if _idle is None:
    print('neck_from_idle: no face idle in', SPEECH)
else:
    _ref = APE.get_reference_pose(_idle.get_editor_property('skeleton'))
    _bones = [str(b) for b in APE.get_bone_names(_ref) if str(b).startswith('FACIAL') and 'Neck' in str(b)]
    _ilen = _idle.get_play_length(); _done = []
    for _p in eal.list_assets(SPEECH, recursive=False):
        _nm = _p.split('/')[-1].split('.')[0]
        if not _nm.endswith('_B') or _nm.startswith('AS_face_'): continue
        _fa = unreal.load_asset(_p); _n = unreal.AnimationLibrary.get_num_frames(_fa); _keys = {b: ([], [], []) for b in _bones}
        for _i in range(_n + 1):
            _pose = APE.get_anim_pose_at_time(_idle, unreal.AnimationLibrary.get_time_at_frame(_fa, _i) % _ilen, _o)
            for b in _bones:
                _t = APE.get_bone_pose(_pose, b, unreal.AnimPoseSpaces.LOCAL)
                _keys[b][0].append(_t.translation); _keys[b][1].append(_t.rotation); _keys[b][2].append(_t.scale3d)
        _ctl = _fa.controller; _ctl.open_bracket(unreal.Text('neck correctives from idle'), True)
        try:
            for b in _bones:
                try: _ctl.add_bone_curve(b, True)
                except Exception: pass
                _ctl.set_bone_track_keys(b, _keys[b][0], _keys[b][1], _keys[b][2], True)
        finally: _ctl.close_bracket(True)
        eal.save_loaded_asset(_fa); _done.append(_nm)
    print('neck_from_idle', MID, len(_bones), 'joints ->', len(_done), 'anims', _done[:4], '...')
