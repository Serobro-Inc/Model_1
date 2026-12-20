# mh_server command: calm copies of Epic's standing body loops for the listening / talking clips. The template idle turns the
# neck and head up to ~25 deg aside every few seconds, so in the app the mentor kept looking away from the user (2026-11-25).
# neck_01 / neck_02 / head rotations are pulled towards their average (KEEP of the motion stays, so the head still lives):
#   /Game/Mentors/Motion/AS_idle_calm  (mhc_mh001_fmn_b_idle)      /Game/Mentors/Motion/AS_happy_calm (HappyA body)
# Shared by every mentor (one MetaHuman body skeleton). Idempotent: always rebuilt from the template.
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
AL = unreal.AnimationLibrary; APE = unreal.AnimPoseExtensions; eal = unreal.EditorAssetLibrary; o = unreal.AnimPoseEvaluationOptions()
A = '/MetaHumanCharacter/Optional/Animation/TemplateAnimations/'
KEEP = float(os.environ.get('SERO_CALM_KEEP', '0.35'))
BONES = ('neck_01', 'neck_02', 'head')
for src, dst in ((A + 'Technical_Loops/Idle/mhc_mh001_fmn_b_idle', '/Game/Mentors/Motion/AS_idle_calm'),
                 (A + 'Expression_Loops/HappyA/mhc_mh002_fmn_b_facialloop_happy_f_s001', '/Game/Mentors/Motion/AS_happy_calm')):
    if eal.does_asset_exist(dst): eal.delete_asset(dst)
    a = eal.duplicate_asset(src, dst); n = AL.get_num_frames(a)
    keys = {b: ([], [], []) for b in BONES}
    for i in range(n + 1):
        p = APE.get_anim_pose_at_time(a, AL.get_time_at_frame(a, i), o)
        for b in BONES:
            t = APE.get_bone_pose(p, b, unreal.AnimPoseSpaces.LOCAL)
            keys[b][0].append(t.translation); keys[b][1].append(t.rotation); keys[b][2].append(t.scale3d)
    a.controller.open_bracket(unreal.Text('calm neck'), True)
    try:
        for b in BONES:
            qs = keys[b][1]; q0 = qs[0]; sx = sy = sz = sw = 0.0
            for q in qs:   # average orientation (sign-aligned quaternion mean)
                s = 1.0 if (q.x * q0.x + q.y * q0.y + q.z * q0.z + q.w * q0.w) >= 0 else -1.0
                sx += s * q.x; sy += s * q.y; sz += s * q.z; sw += s * q.w
            ln = (sx * sx + sy * sy + sz * sz + sw * sw) ** 0.5; mean = unreal.Quat(sx / ln, sy / ln, sz / ln, sw / ln)
            calm = [unreal.MathLibrary.quat_slerp(mean, q, KEEP) for q in qs]
            a.controller.set_bone_track_keys(b, keys[b][0], calm, keys[b][2], True)
    finally: a.controller.close_bracket(True)
    eal.save_loaded_asset(a); print(dst, n, 'frames; neck / head motion x', KEEP)
