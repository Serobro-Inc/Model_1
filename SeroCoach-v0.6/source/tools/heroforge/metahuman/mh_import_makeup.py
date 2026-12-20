# Imports the painted make-up maps (models/unreal/export/<id>/makeup/head_bc.png + head_srmf.png, from mh_paint_makeup.py) over the
# assembled mentor's baked head textures (LOD0 + LOD1 base colour and SRMF), then puts the assembled blueprint in a lit stage level
# and points the editor viewport at her face, so the result can be looked at / recorded in the editor. Start-up hook script.
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
SRC = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/makeup/' % MID
DST = '/Game/Mentors/Unpacked/%s/Face/Baked' % name
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_import_makeup_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def imp(file, asset, srgb):
    t = unreal.AssetImportTask(); t.filename = SRC + file; t.destination_path = DST; t.destination_name = asset
    t.replace_existing = True; t.automated = True; t.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    tex = unreal.load_asset('%s/%s' % (DST, asset))
    tex.set_editor_property('srgb', srgb)
    if not srgb: tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_MASKS)
    unreal.EditorAssetLibrary.save_loaded_asset(tex); log('imported %s -> %s (%s)' % (file, asset, tex.blueprint_get_size_x() if hasattr(tex, 'blueprint_get_size_x') else ''))


def stage():
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem); eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    lvl = '/Game/Mentors/Stage/L_%sLook' % MID.capitalize()
    if unreal.EditorAssetLibrary.does_asset_exist(lvl): unreal.EditorAssetLibrary.delete_asset(lvl)
    les.new_level_from_template(lvl, '/Engine/Maps/Templates/OpenWorld') if False else les.new_level(lvl)
    cls = unreal.EditorAssetLibrary.load_blueprint_class('/Game/Mentors/Unpacked/%s/BP_%s' % (name, name))
    eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    def rect(loc, look, inten, w, col):
        l = eas.spawn_actor_from_class(unreal.RectLight, loc, unreal.MathLibrary.find_look_at_rotation(loc, look))
        rc = l.get_component_by_class(unreal.RectLightComponent); rc.set_editor_property('intensity', inten)
        rc.set_editor_property('source_width', w); rc.set_editor_property('source_height', w); rc.set_editor_property('light_color', col)
        rc.set_editor_property('attenuation_radius', 1000.0)
    eye = unreal.Vector(0, 9, 162)    # MetaHumans face +Y at the origin
    rect(eye + unreal.Vector(-110, 140, 60), eye, 160.0, 120.0, unreal.Color(255, 244, 232, 255))
    rect(eye + unreal.Vector(140, 150, 0), eye, 55.0, 160.0, unreal.Color(235, 242, 255, 255))
    rect(eye + unreal.Vector(60, -120, 60), eye, 70.0, 80.0, unreal.Color(255, 255, 255, 255))
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0)); sky.get_component_by_class(unreal.SkyLightComponent).set_editor_property('intensity', 0.5)
    cam = eye + unreal.Vector(-8, 70, 1)
    unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(cam, unreal.MathLibrary.find_look_at_rotation(cam, eye + unreal.Vector(0, 0, -3)))
    les.save_current_level(); log('stage level %s' % lvl)


st = {'t': time.time(), 'done': False}; handle = None


def tick(dt):
    global handle
    if st['done'] or time.time() - st['t'] < 25: return
    st['done'] = True; unreal.unregister_slate_post_tick_callback(handle)
    try:
        for a in ('T_Head_BC', 'T_Head_LOD1_BC'): imp('head_bc.png', a, True)
        for a in ('T_Head_SRMF', 'T_Head_LOD1_SRMF'): imp('head_srmf.png', a, False)
        stage()
    except Exception: log('FAILED ' + traceback.format_exc())
    log('==== done')


handle = unreal.register_slate_post_tick_callback(tick)
