# Offscreen cinematic clip of an assembled mentor (Movie Render Queue; works with the PC locked): a stage level with the mentor's
# blueprint (/Game/Mentors/Unpacked/MH_<Id>/BP_MH_<Id>), soft studio light (key / fill / rim + sky), a cine camera framed from the
# head's own forward direction, Epic template animations (body idle + a facial expression loop), rendered to PNG frames in
# models/unreal/export/<id>/render/<shot>/. Start-up hook script (mh_run.ps1 -Script mh_render.py <id>); log Saved/mh_render_<id>.log.
# env: SERO_SHOT = face | body (framing), SERO_FACE_ANIM = template expression folder (HappyA, ...), SERO_SECONDS (default 10)
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
SHOT = os.environ.get('SERO_SHOT', 'face'); SECS = float(os.environ.get('SERO_SECONDS', '10')); FPS = 24
FACE_ANIM = os.environ.get('SERO_FACE_ANIM', 'HappyA')
BP = '/Game/Mentors/Unpacked/%s/BP_%s' % (name, name)
LEVEL = '/Game/Mentors/Stage/L_%sStage' % name.replace('MH_', '')
SEQ_DIR = '/Game/Mentors/Stage'
TPL = '/MetaHumanCharacter/Optional/Animation/TemplateAnimations/'
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/render/%s' % (MID, SHOT)
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_render_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def anim_in(folder, want):
    for a in unreal.EditorAssetLibrary.list_assets(TPL + folder, recursive=True):
        if want in a.split('/')[-1]: return unreal.load_asset(a)
    return None


def quit_editor():
    if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()


def setup():
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem); eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if unreal.EditorAssetLibrary.does_asset_exist(LEVEL): unreal.EditorAssetLibrary.delete_asset(LEVEL)
    les.new_level(LEVEL); log('level %s' % LEVEL)
    cls = unreal.EditorAssetLibrary.load_blueprint_class(BP)
    st['actor'] = eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))


def setup2():   # a few seconds after spawning: the blueprint's construction script has built its final components
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem); les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actor = st['actor']
    comps = {c.get_name(): c for c in actor.get_components_by_class(unreal.SkeletalMeshComponent) if not c.get_name().startswith('TRASH')}
    log('components %s' % list(comps))
    face = next((c for n, c in comps.items() if n.lower().startswith('face')), None)
    body = next((c for n, c in comps.items() if n.lower().startswith('body')), None)
    # framing from the head: forward = eyes minus head (MetaHumans' forward axis differs from the actor's)
    # facing from the body skeleton (the face mesh is only attached / rotated at runtime): ankle -> ball of the foot
    head = body.get_socket_location('head')
    fwd = (body.get_socket_location('ball_l') + body.get_socket_location('ball_r')) * 0.5 - (body.get_socket_location('foot_l') + body.get_socket_location('foot_r')) * 0.5
    fwd.z = 0; fwd = fwd.normal(); right = unreal.Vector(-fwd.y, fwd.x, 0)
    eye = head + unreal.Vector(0, 0, 9.0) + fwd * 8.0
    up = unreal.Vector(0, 0, 1)
    target = eye + up * -3.0 if SHOT == 'face' else eye + up * -38.0
    dist, focal = (95.0, 85.0) if SHOT == 'face' else (230.0, 50.0)
    cam_loc = target + fwd * dist + right * (dist * 0.12) + up * 2.0
    cam = eas.spawn_actor_from_class(unreal.CineCameraActor, cam_loc, unreal.MathLibrary.find_look_at_rotation(cam_loc, target))
    try: cam.set_editor_property('auto_activate_for_player', unreal.AutoReceiveInput.PLAYER0)   # PIE / render view = this camera
    except Exception as e: log('auto activate: %s' % e)
    cc = cam.get_cine_camera_component(); cc.set_editor_property('current_focal_length', focal)
    fs = cc.get_editor_property('focus_settings'); fs.set_editor_property('manual_focus_distance', dist); cc.set_editor_property('focus_settings', fs)
    fb = cc.get_editor_property('filmback'); fb.set_editor_property('sensor_width', 24.0); fb.set_editor_property('sensor_height', 30.0); cc.set_editor_property('filmback', fb)
    log('head %s fwd %s cam %s' % (head, fwd, cam_loc))
    # light: soft key (front-left, above), fill (front-right), rim (behind), sky
    def rect(loc, intensity, w, col):
        l = eas.spawn_actor_from_class(unreal.RectLight, loc, unreal.MathLibrary.find_look_at_rotation(loc, eye))
        rc = l.get_component_by_class(unreal.RectLightComponent)
        rc.set_editor_property('intensity', intensity); rc.set_editor_property('source_width', w); rc.set_editor_property('source_height', w)
        rc.set_editor_property('light_color', col); rc.set_editor_property('attenuation_radius', 1000.0)
        return l
    rect(eye + fwd * 140 - right * 110 + up * 70, 160.0, 120.0, unreal.Color(255, 244, 230, 255))
    rect(eye + fwd * 150 + right * 140 + up * 10, 55.0, 160.0, unreal.Color(235, 242, 255, 255))
    rect(eye - fwd * 120 + right * 60 + up * 60, 70.0, 80.0, unreal.Color(255, 255, 255, 255))
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0))
    skc = sky.get_component_by_class(unreal.SkyLightComponent); skc.set_editor_property('intensity', 0.6)
    skc.set_editor_property('source_type', unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
    # sequence: camera cut on the cine camera for the clip length
    if unreal.EditorAssetLibrary.does_asset_exist('%s/LS_%s_%s' % (SEQ_DIR, MID, SHOT)): unreal.EditorAssetLibrary.delete_asset('%s/LS_%s_%s' % (SEQ_DIR, MID, SHOT))
    seq = unreal.AssetToolsHelpers.get_asset_tools().create_asset('LS_%s_%s' % (MID, SHOT), SEQ_DIR, unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
    n = int(SECS * FPS); seq.set_display_rate(unreal.FrameRate(FPS, 1)); seq.set_playback_start(0); seq.set_playback_end(n)
    cb = seq.add_possessable(cam)
    cut = seq.add_track(unreal.MovieSceneCameraCutTrack); sec = cut.add_section(); sec.set_range(0, n)
    bid = None
    for fn in (lambda: seq.get_binding_id(cb), lambda: unreal.MovieSceneSequenceExtensions.get_portable_binding_id(seq, seq, cb)):
        try: bid = fn(); break
        except Exception as e: log('binding id: %s' % e)
    log('camera binding %s' % bid)
    if bid is not None: sec.set_camera_binding_id(bid)
    # template animations on the body / face components (sequencer tracks: robust under Movie Render Queue)
    for comp, folder, want in ((body, 'Technical_Loops/Idle', 'fmn_b_idle'), (face, 'Expression_Loops/' + FACE_ANIM, 'fmn_f_')):
        an = anim_in(folder, want)
        if not (comp and an): log('no anim for %s' % folder); continue
        cbnd = seq.add_possessable(comp); tr = cbnd.add_track(unreal.MovieSceneSkeletalAnimationTrack)
        t0 = 0; L = int(an.get_play_length() * FPS) or n
        while t0 < n:   # loop the clip over the shot
            sk = tr.add_section(); sk.set_range(t0, min(n, t0 + L))
            pr = sk.get_editor_property('params'); pr.set_editor_property('animation', an); sk.set_editor_property('params', pr); t0 += L
        log('%s plays %s (%d frames)' % (comp.get_name(), an.get_name(), L))
    unreal.EditorAssetLibrary.save_loaded_asset(seq); les.save_current_level()
    log('sequence %s frames %d' % (seq.get_path_name(), n))
    return seq


def render(seq):
    os.makedirs(OUT, exist_ok=True)
    qs = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem); q = qs.get_queue(); q.delete_all_jobs()
    job = q.allocate_new_job(unreal.MoviePipelineExecutorJob)
    job.sequence = unreal.SoftObjectPath(seq.get_path_name()); job.map = unreal.SoftObjectPath(LEVEL + '.' + LEVEL.split('/')[-1])
    cfg = job.get_configuration()
    o = cfg.find_or_add_setting_by_class(unreal.MoviePipelineOutputSetting)
    o.output_directory = unreal.DirectoryPath(OUT); o.output_resolution = unreal.IntPoint(1080, 1350); o.file_name_format = 'f{frame_number}'
    cfg.find_or_add_setting_by_class(unreal.MoviePipelineDeferredPassBase)
    cfg.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_PNG)
    aa = cfg.find_or_add_setting_by_class(unreal.MoviePipelineAntiAliasingSetting)
    aa.spatial_sample_count = 1; aa.temporal_sample_count = 8; aa.override_anti_aliasing = True
    aa.anti_aliasing_method = unreal.AntiAliasingMethod.AAM_NONE
    aa.render_warm_up_count = 48; aa.engine_warm_up_count = 48
    ex = qs.render_queue_with_executor(unreal.MoviePipelinePIEExecutor)

    def done(executor, success):
        log('render finished success=%s -> %s' % (success, OUT)); log('==== done'); quit_editor()
    ex.on_executor_finished_delegate.add_callable(done)
    log('render started')


st = {'t': time.time(), 'stage': 0, 'busy': False}; handle = None


def tick(dt):
    global handle
    if st['busy']: return
    try:
        if st['stage'] == 0 and time.time() - st['t'] > 25:
            st['busy'] = True; setup(); st['stage'] = 1; st['t'] = time.time(); st['busy'] = False
        elif st['stage'] == 1 and time.time() - st['t'] > 8:
            st['busy'] = True; unreal.unregister_slate_post_tick_callback(handle); render(setup2())
    except Exception:
        unreal.unregister_slate_post_tick_callback(handle); log('FAILED ' + traceback.format_exc()); log('==== done'); quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
