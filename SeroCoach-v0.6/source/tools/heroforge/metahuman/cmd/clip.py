# mh_server command: renders one clip of NOVA with Movie Render Queue (full renderer: hair strands, cloth) from Saved/clip.json:
#   {"name": "idle_a", "body": "<anim asset path>", "face": "<anim asset path or ''>", "seconds": 0 (= anim length), "fps": 30,
#    "shot": "full" | "mid" | "close", "res": [1080, 1920]}
# into export/<mid>/clips/<name>/<name>.####.png (encode with mh_clip_encode.py). Needs lookinit.py (BP, eye) in this session.
import json, math, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
SV = unreal.Paths.project_saved_dir(); C = json.load(open(os.path.join(SV, 'clip.json')))
NAME = C['name']; FPS = int(C.get('fps', 30)); RES = C.get('res', [1080, 1920])   # NAME: the clip's (replaces _mentor's MH_<Cap>)
OUTD = EXPORT + 'clips/' + NAME; os.makedirs(OUTD, exist_ok=True)
SEQ_DIR = '/Game/Mentors/Stage/Clips'; SEQ_NAME = 'LS_' + NAME + '_' + __import__('time').strftime('%m%d%H%M%S')
body_anim = unreal.load_asset(C['body']) if C.get('body') else None
face_anim = unreal.load_asset(C['face']) if C.get('face') else None
secs = float(C.get('seconds') or 0) or (body_anim.get_play_length() if C.get('body_len') and body_anim else max(a.get_play_length() for a in (body_anim, face_anim) if a))
N = int(secs * FPS) - (1 if C.get('body_len') else 0)   # body-length clips stop on the last real frame (past it = rest pose)
seq = unreal.AssetToolsHelpers.get_asset_tools().create_asset(SEQ_NAME, SEQ_DIR, unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
seq.set_display_rate(unreal.FrameRate(FPS, 1)); seq.set_playback_start(0); seq.set_playback_end(N)
ab = seq.add_possessable(BP)
comps = {c.get_name().lower(): c for c in BP.get_components_by_class(unreal.SkeletalMeshComponent)}
print('components', list(comps))


def anim_on(comp_key, anim):
    comp = next((c for n, c in comps.items() if n.startswith(comp_key)), None)
    if not comp or not anim: print('skip', comp_key, anim); return
    cb = seq.add_possessable(comp); cb.set_parent(ab)
    tr = cb.add_track(unreal.MovieSceneSkeletalAnimationTrack); s = tr.add_section(); s.set_range(-2, N)   # from -2: MRQ sub-samples just before frame 0
    p = s.get_editor_property('params'); p.set_editor_property('animation', anim); s.set_editor_property('params', p)
    print('anim', comp.get_name(), anim.get_name(), '%.2fs' % anim.get_play_length())


# the face plays its combined animation (speech / expression curves + the body's spine-neck-head motion, cmd/face_combine.py) as
# a plain animation asset: its ABP_Face does not take Sequencer tracks
fc = next((c for n, c in comps.items() if n.startswith('face')), None)
if fc and face_anim: fc.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE); fc.set_animation(face_anim)
anim_on('body', body_anim); anim_on('face', face_anim)
# mocap performers face anywhere: turn NOVA so the clip's first frame faces the camera (+Y), optionally a 3/4 turn (yaw_extra)
yaw = 0.0
if C.get('face_cam') and body_anim:
    APE = unreal.AnimPoseExtensions; p0 = APE.get_anim_pose_at_time(body_anim, 0.0, unreal.AnimPoseEvaluationOptions())
    tl = APE.get_bone_pose(p0, 'thigh_l', unreal.AnimPoseSpaces.WORLD).translation; tr = APE.get_bone_pose(p0, 'thigh_r', unreal.AnimPoseSpaces.WORLD).translation
    lx, ly = tl.x - tr.x, tl.y - tr.y; fwd = math.degrees(math.atan2(lx, -ly))   # forward = lateral (left - right) turned +90 deg
    bc = next((c for n, c in comps.items() if n.startswith('body')), None)   # pose space is the body component's (yawed in the BP)
    cy = bc.get_editor_property('relative_rotation').yaw if bc else 0.0
    ref = APE.get_reference_pose(body_anim.get_editor_property('skeleton'))
    rl = APE.get_bone_pose(ref, 'thigh_l', unreal.AnimPoseSpaces.WORLD).translation; rr = APE.get_bone_pose(ref, 'thigh_r', unreal.AnimPoseSpaces.WORLD).translation
    rest = math.degrees(math.atan2(rl.x - rr.x, -(rl.y - rr.y)))   # the rest pose faces the camera in every clip: turn the clip's first frame onto it
    yaw = rest - fwd + float(C.get('yaw_extra', 0.0)); print('facing: clip %.1f rest %.1f component yaw %.1f' % (fwd, rest, cy))
BP.set_actor_rotation(unreal.Rotator(0.0, 0.0, yaw), False); print('actor yaw %.1f' % yaw)
e = eye(); shot = C.get('shot', 'full'); SW = 24.0; SH = SW * RES[1] / RES[0]
if shot == 'full': tgt = unreal.Vector(0, 0, e.z * 0.52); cam = tgt + unreal.Vector(0, 420, 0); vfov = 26.0
elif shot == 'wide': tgt = unreal.Vector(0, 0, e.z * 0.62); cam = tgt + unreal.Vector(0, 560, 0); vfov = 27.0   # motions: room for raised arms / jumps
elif shot == 'mid': tgt = unreal.Vector(0, 0, e.z - 32); cam = tgt + unreal.Vector(0, 210, 4); vfov = 30.0
else: tgt = e - unreal.Vector(0, 0, 6); cam = tgt + unreal.Vector(0, 95, 2); vfov = 30.0
half = abs(cam.y - tgt.y) * math.tan(math.radians(vfov / 2))   # frame's world extent at the body plane (cm) for the app overlay
json.dump({'topZ': tgt.z + half, 'bottomZ': tgt.z - half, 'eyeZ': e.z, 'res': RES, 'fps': FPS, 'frames': N}, open(OUTD + '/../' + NAME + '.frame.json', 'w'))
c = eas.spawn_actor_from_class(unreal.CineCameraActor, cam, unreal.MathLibrary.find_look_at_rotation(cam, tgt)); c.set_actor_label('ClipCam_' + NAME)
cc = c.get_cine_camera_component()
fb = cc.get_editor_property('filmback'); fb.set_editor_property('sensor_width', SW); fb.set_editor_property('sensor_height', SH); cc.set_editor_property('filmback', fb)
cc.set_editor_property('current_focal_length', (SH / 2) / math.tan(math.radians(vfov / 2)))
fs = cc.get_editor_property('focus_settings'); fs.set_editor_property('focus_method', unreal.CameraFocusMethod.DISABLE); cc.set_editor_property('focus_settings', fs)
cb = seq.add_possessable(c)
track = seq.add_track(unreal.MovieSceneCameraCutTrack); s = track.add_section(); s.set_range(-2, N)
try: bid = seq.get_binding_id(cb)
except Exception: bid = unreal.MovieSceneSequenceExtensions.get_portable_binding_id(seq, seq, cb)
s.set_camera_binding_id(bid)
unreal.EditorAssetLibrary.save_loaded_asset(seq); les.save_current_level()
qs = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem); q = qs.get_queue(); q.delete_all_jobs()
job = q.allocate_new_job(unreal.MoviePipelineExecutorJob)
job.sequence = unreal.SoftObjectPath('%s/%s.%s' % (SEQ_DIR, SEQ_NAME, SEQ_NAME))
job.map = unreal.SoftObjectPath(unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world().get_path_name().split(':')[0])
cfg = job.get_configuration()
out = cfg.find_or_add_setting_by_class(unreal.MoviePipelineOutputSetting)
out.output_directory = unreal.DirectoryPath(OUTD); out.file_name_format = NAME + '.{frame_number}'
out.output_resolution = unreal.IntPoint(RES[0], RES[1]); out.override_existing_output = True
out.use_custom_frame_rate = True; out.output_frame_rate = unreal.FrameRate(FPS, 1)
dp = cfg.find_or_add_setting_by_class(unreal.MoviePipelineDeferredPassBase)
dp.set_editor_property('accumulator_includes_alpha', True)   # transparent background: AR overlay in the app (r.PostProcessing.PropagateAlpha)
cfg.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_PNG)
cam_s = cfg.find_or_add_setting_by_class(unreal.MoviePipelineCameraSetting)   # shutter opens on the frame: no ghost of the pre-roll pose
cam_s.set_editor_property('shutter_timing', unreal.MoviePipelineShutterTiming.FRAME_OPEN)
pps = cc.get_editor_property('post_process_settings')   # gentle motion blur (0.5 = a 180 degree shutter smeared fast reps)
pps.set_editor_property('override_motion_blur_amount', True); pps.set_editor_property('motion_blur_amount', 0.2); cc.set_editor_property('post_process_settings', pps)
aa = cfg.find_or_add_setting_by_class(unreal.MoviePipelineAntiAliasingSetting)
aa.override_anti_aliasing = True; aa.anti_aliasing_method = unreal.AntiAliasingMethod.AAM_NONE
aa.temporal_sample_count = int(C.get('samples', 6)); aa.spatial_sample_count = 1
aa.engine_warm_up_count = 32; aa.render_warm_up_count = 32; aa.use_camera_cut_for_warm_up = False
cv = cfg.find_or_add_setting_by_class(unreal.MoviePipelineConsoleVariableSetting)
for k, v in (('r.HairStrands.Simulation', 0), ('r.MipMapLODBias', -1)):   # sim on spiked the bun's strands on quick head moves
    try: cv.add_or_update_console_variable(k, v)
    except Exception as ex: print('cvar', k, ex)
CLIP_EXEC = qs.render_queue_with_executor(unreal.MoviePipelinePIEExecutor)
print('clip render started', NAME, N, 'frames ->', OUTD)
