# Start-up hook: portrait gallery of MetaHuman characters rendered offscreen (scene capture -> PNG, no screen use): NOVA plus the
# female Creator presets (or the names in env SERO_GALLERY, comma separated; a name may be a /Game path). Each is spawned as an
# editor preview actor in a temporary lit level, captured front + 3/4, written to models/unreal/export/<id>/faces/<name>_<view>.png.
# Quits when done. Log Saved/mh_face_gallery.log.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova')
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/faces/' % MID
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_face_gallery.log')
NAMES = [n for n in os.environ.get('SERO_GALLERY', '').split(',') if n] or \
    ['/Game/Mentors/MH_Nova', 'Ada', 'Aera', 'Aoi', 'Asha', 'Celeste', 'Etta', 'Grace', 'Jelena', 'Lani', 'Sunita', 'Tuya', 'Vivian']
os.makedirs(OUT, exist_ok=True)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def path(n): return n if n.startswith('/') else '/MetaHumanCharacter/Optional/Presets/' + n


st = {'t': time.time(), 'stage': 0, 'busy': False, 'actors': [], 'k': 0}; handle = None
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
SP = 120.0   # spacing between characters (cm)


def setup():
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem); les.new_level('/Temp/L_FaceGallery')
    for i, n in enumerate(NAMES):
        try:
            c = unreal.load_asset(path(n))
            if not mh.is_object_added_for_editing(c): mh.try_add_object_to_edit(c)
            a = mh.spawn_meta_human_actor(c, True); a.set_actor_location(unreal.Vector(i * SP, 0, 0), False, False)
            st['actors'].append((n.split('/')[-1], a)); log('spawned %s' % n)
        except Exception as e: log('skip %s: %s' % (n, e))
    for i in range(len(NAMES)):   # identical portrait lighting per character: key, fill, rim
        x = i * SP
        for loc, inten, w, col in (((x - 60, 90, 185), 30.0, 60.0, (255, 244, 232)), ((x + 70, 80, 165), 10.0, 80.0, (235, 242, 255)), ((x + 30, -70, 190), 18.0, 40.0, (255, 255, 255))):
            l = eas.spawn_actor_from_class(unreal.RectLight, unreal.Vector(*loc), unreal.MathLibrary.find_look_at_rotation(unreal.Vector(*loc), unreal.Vector(x, 5, 163)))
            rc = l.get_component_by_class(unreal.RectLightComponent); rc.set_editor_property('intensity', inten * float(os.environ.get('SERO_LK', '1'))); rc.set_editor_property('source_width', w)
            rc.set_editor_property('source_height', w); rc.set_editor_property('light_color', unreal.Color(col[0], col[1], col[2], 255)); rc.set_editor_property('attenuation_radius', 300.0)
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0)); sky.get_component_by_class(unreal.SkyLightComponent).set_editor_property('intensity', 0.6)
    pp = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0)); pp.set_editor_property('unbound', True)
    s = pp.get_editor_property('settings')
    ev = float(os.environ.get('SERO_EV', '5.5'))
    for k, v in (('auto_exposure_min_brightness', ev), ('auto_exposure_max_brightness', ev)): s.set_editor_property('override_' + k, True); s.set_editor_property(k, v)
    pp.set_editor_property('settings', s)


def head_of(a):
    """eye-level point of a spawned character: the head joint of its body or face skeletal mesh (characters differ in height)"""
    for c in a.get_components_by_class(unreal.SkeletalMeshComponent):
        for b in ('FACIAL_C_FacialRoot', 'head'):
            if c.does_socket_exist(b): p = c.get_socket_location(b); return unreal.Vector(p.x, p.y + 4, p.z + (2 if b == 'head' else -1) + 6)
    return unreal.Vector(a.get_actor_location().x, 4, 162)


def capture(name, a, view):
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    rt = unreal.RenderingLibrary.create_render_target2d(world, 768, 960, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
    eye = head_of(a)
    cam = eye + (unreal.Vector(0, 62, 0) if view == 'front' else unreal.Vector(-40, 48, 0))
    cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, cam, unreal.MathLibrary.find_look_at_rotation(cam, eye - unreal.Vector(0, 0, 3)))
    cc = cap.capture_component2d; cc.set_editor_property('texture_target', rt); cc.set_editor_property('fov_angle', 30.0)
    cc.set_editor_property('capture_source', unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR); cc.set_editor_property('capture_every_frame', False)
    cc.capture_scene()
    unreal.RenderingLibrary.export_render_target(world, rt, OUT, '%s_%s' % (name, view)); eas.destroy_actor(cap)


def tick(dt):
    global handle
    if st['busy']: return
    try:
        st['busy'] = True
        if st['stage'] == 0 and time.time() - st['t'] > 20: setup(); st['stage'] = 1; st['t'] = time.time()
        elif st['stage'] == 1 and time.time() - st['t'] > 90: st['stage'] = 2   # textures stream / shaders compile
        elif st['stage'] == 2:
            if st['k'] < len(st['actors']):
                n, a = st['actors'][st['k']]
                for v in ('front', 'q34'): capture(n, a, v)
                log('  head %s' % head_of(a))
                log('captured %s' % n); st['k'] += 1
            else:
                unreal.unregister_slate_post_tick_callback(handle); log('==== done'); unreal.SystemLibrary.quit_editor()
        st['busy'] = False
    except Exception:
        unreal.unregister_slate_post_tick_callback(handle); log('FAILED ' + traceback.format_exc()); log('==== done'); unreal.SystemLibrary.quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
