# mh_server command: makes face animations that carry the body motion too. The face component normally copies the body pose in
# ABP_Face, but Sequencer / Movie Render Queue can only drive it as a plain animation asset, which drops that copy: the head would
# stay in its rest pose while the body sways. So every bone the face skeleton shares with the body (root .. spine, clavicles, neck,
# head) is sampled from the body animation (local space) and keyed into a copy of the face animation: <face anim>_B (same path).
# Saved/face_combine.json: [[face anim path, body anim path(, output path)], ...]
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
SV = unreal.Paths.project_saved_dir(); jobs = json.load(open(os.path.join(SV, 'face_combine.json')))
eal = unreal.EditorAssetLibrary; APE = unreal.AnimPoseExtensions
face_sk = unreal.load_asset(UNP + '/Face/SKM_%s_FaceMesh' % NAME).skeleton
body_sk = unreal.load_asset(UNP + '/Body/SKM_%s_BodyMesh' % NAME).skeleton
ref_f = APE.get_reference_pose(face_sk); ref_b = APE.get_reference_pose(body_sk)
shared = [b for b in APE.get_bone_names(ref_f) if b in set(APE.get_bone_names(ref_b))]
print('shared bones', len(shared))
for job in jobs:
    fpath, bpath = job[:2]; out = job[2] if len(job) > 2 else fpath + '_B'
    fa = unreal.load_asset(out) if eal.does_asset_exist(out) else eal.duplicate_asset(fpath, out)   # tracks are overwritten below
    ba = unreal.load_asset(bpath)
    n = unreal.AnimationLibrary.get_num_frames(fa); blen = ba.get_play_length()
    fps = n / fa.get_play_length()
    opt = unreal.AnimPoseEvaluationOptions()
    keys = {b: ([], [], []) for b in shared}
    for i in range(n + 1):
        pose = APE.get_anim_pose_at_time(ba, min(unreal.AnimationLibrary.get_time_at_frame(fa, i), blen), opt)
        for b in shared:
            t = APE.get_bone_pose(pose, b, unreal.AnimPoseSpaces.LOCAL)
            keys[b][0].append(t.translation); keys[b][1].append(t.rotation); keys[b][2].append(t.scale3d)
    ctl = fa.controller
    ctl.open_bracket(unreal.Text('add body motion'), True)
    try:
        for b in shared:
            try: ctl.add_bone_curve(b, True)
            except Exception: pass
            ctl.set_bone_track_keys(b, keys[b][0], keys[b][1], keys[b][2], True)
    finally: ctl.close_bracket(True)
    eal.save_loaded_asset(fa); print(out, n, 'frames @', fps, 'body', ba.get_name(), '%.1fs' % blen)
# speech animations: the face idle's neck corrective joints (the head skirt pushed through fitted shirts without them)
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/neck_from_idle.py', encoding='utf-8').read(), globals())
