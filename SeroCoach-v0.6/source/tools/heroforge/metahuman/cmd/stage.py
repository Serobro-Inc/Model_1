# mh_server command: portrait stage for live face work on NOVA. Defines in the shared globals:
#   NOVA (character), ACTOR (preview actor), shot(tag) -> front / 3-4 / body PNGs in export/<mid>/sculpt/<tag>_*.png (offscreen),
#   lm() -> face landmarks, refresh() -> respawn the preview actor after a face change.
import os, json
import unreal
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
SCULPT = EXPORT + 'sculpt/'; os.makedirs(SCULPT, exist_ok=True)
NOVA = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); CHAR = NOVA   # NOVA = the current mentor (name kept: other commands use it)
print('edit', mh.is_object_added_for_editing(NOVA) or mh.try_add_object_to_edit(NOVA))
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).new_level('/Temp/L_Sculpt')
for a in eas.get_all_level_actors():
    if isinstance(a, (unreal.DirectionalLight, unreal.ExponentialHeightFog, unreal.VolumetricCloud, unreal.SkyAtmosphere)): eas.destroy_actor(a)
for loc, inten, w, col in (((-60, 90, 185), 4.5, 60.0, (255, 244, 232)), ((70, 80, 165), 1.5, 80.0, (235, 242, 255)), ((30, -70, 190), 2.7, 40.0, (255, 255, 255)),
                           ((-120, 200, 110), 40.0, 150.0, (255, 246, 236)), ((140, 180, 60), 14.0, 150.0, (235, 242, 255))):
    l = eas.spawn_actor_from_class(unreal.RectLight, unreal.Vector(*loc), unreal.MathLibrary.find_look_at_rotation(unreal.Vector(*loc), unreal.Vector(0, 5, 150 if loc[2] > 150 else 100)))
    rc = l.get_component_by_class(unreal.RectLightComponent); rc.set_editor_property('intensity', inten); rc.set_editor_property('source_width', w)
    rc.set_editor_property('source_height', w); rc.set_editor_property('light_color', unreal.Color(col[0], col[1], col[2], 255)); rc.set_editor_property('attenuation_radius', 600.0)
sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0)); sky.get_component_by_class(unreal.SkyLightComponent).set_editor_property('intensity', 0.5)
pp = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0)); pp.set_editor_property('unbound', True)
s = pp.get_editor_property('settings')
for k, v in (('auto_exposure_min_brightness', 4.0), ('auto_exposure_max_brightness', 4.0)): s.set_editor_property('override_' + k, True); s.set_editor_property(k, v)
pp.set_editor_property('settings', s)
ACTOR = None


def refresh():
    global ACTOR
    if ACTOR: eas.destroy_actor(ACTOR)
    for a in eas.get_all_level_actors():   # stray preview actors of other characters (they show up in the shots)
        if 'MetaHuman' in a.get_class().get_name() or a.get_class().get_name().startswith('BP_MH'): eas.destroy_actor(a)
    ACTOR = mh.spawn_meta_human_actor(NOVA, True); ACTOR.set_actor_location(unreal.Vector(0, 0, 0), False, False)


def head():
    for c in ACTOR.get_components_by_class(unreal.SkeletalMeshComponent):
        if c.does_socket_exist('FACIAL_C_FacialRoot'): p = c.get_socket_location('FACIAL_C_FacialRoot'); return unreal.Vector(p.x, p.y + 4, p.z + 5)
    return unreal.Vector(0, 4, 162)


def shot(tag, views=('front', 'q34', 'body')):
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); eye = head(); out = []
    for v in views:
        rt = unreal.RenderingLibrary.create_render_target2d(world, 768 if v != 'body' else 640, 960, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
        tgt = eye - unreal.Vector(0, 0, 3)
        cam = {'front': eye + unreal.Vector(0, 62, 0), 'q34': eye + unreal.Vector(-40, 48, 0), 'side': eye + unreal.Vector(-62, 4, 0)}.get(v)
        fov = 30.0
        if v == 'body': tgt = unreal.Vector(0, 0, eye.z * 0.55); cam = tgt + unreal.Vector(-60, 330, 10); fov = 32.0
        cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, cam, unreal.MathLibrary.find_look_at_rotation(cam, tgt))
        cc = cap.capture_component2d; cc.set_editor_property('texture_target', rt); cc.set_editor_property('fov_angle', fov)
        cc.set_editor_property('capture_source', unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR); cc.set_editor_property('capture_every_frame', False)
        bias = json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'sculpt.json'))).get('bias')
        if bias is not None:   # manual exposure (+bias EV over ISO 100 f/4): the capture ignores the stage volume; a fresh preset's preview blows out on auto
            pp = cc.get_editor_property('post_process_settings'); pp.set_editor_property('override_auto_exposure_method', True)
            pp.set_editor_property('auto_exposure_method', unreal.AutoExposureMethod.AEM_MANUAL); pp.set_editor_property('override_auto_exposure_bias', True)
            pp.set_editor_property('auto_exposure_bias', float(bias)); cc.set_editor_property('post_process_settings', pp); cc.set_editor_property('post_process_blend_weight', 1.0); cc.set_editor_property('capture_every_frame', True)   # with False the manual exposure is ignored (measured: 2.5x brighter)
        cc.capture_scene(); unreal.RenderingLibrary.export_render_target(world, rt, SCULPT, '%s_%s.png' % (tag, v)); eas.destroy_actor(cap); out.append(v)
    return {'eye': [eye.x, eye.y, eye.z], 'views': out}


def lm():
    return [[p.x, p.y, p.z] for p in mh.get_face_landmarks(NOVA)]


refresh()
L = lm(); json.dump({'landmarks': L, 'eye': None}, open(SCULPT + 'landmarks0.json', 'w'))
print('landmarks', len(L), L[:3])
coef = list(mh.get_face_model_coefficients(NOVA)); json.dump(coef, open(SCULPT + 'coefficients_orig.json', 'w')) if not os.path.exists(SCULPT + 'coefficients_orig.json') else None
print('coefficients', len(coef))
DEFER = 60   # let the preview actor's textures stream before the first shot
