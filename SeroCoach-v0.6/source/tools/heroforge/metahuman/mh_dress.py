# After an assembly: re-apply the painted make-up maps (mh_import_makeup.imp), import the Blender sportswear FBX as a skeletal mesh on
# the assembled body's skeleton, and build the stage level with the mentor blueprint wearing it (outfit component follows the body via
# leader pose; the MetaHuman default T-shirt / shorts are hidden). Viewport ends on her full body. Start-up hook script; log
# Saved/mh_dress_<id>.log.
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
UNP = '/Game/Mentors/Unpacked/%s' % name
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_dress_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def import_tex(file, dest, asset, srgb):
    t = unreal.AssetImportTask(); t.filename = file; t.destination_path = dest; t.destination_name = asset
    t.replace_existing = True; t.automated = True; t.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    tex = unreal.load_asset('%s/%s' % (dest, asset)); tex.set_editor_property('srgb', srgb)
    if not srgb: tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_MASKS)
    unreal.EditorAssetLibrary.save_loaded_asset(tex)


def import_outfit():
    # Interchange (UE 5.8's default FBX path) never finishes when called from a Slate tick: use the classic FBX importer
    for cv in ('Interchange.FeatureFlags.Import.FBX 0', 'Interchange.FeatureFlags.Import.FBX.ToLevel 0'):
        unreal.SystemLibrary.execute_console_command(None, cv)
    body = unreal.load_asset('%s/Body/SKM_%s_BodyMesh' % (UNP, name)); skel = body.skeleton
    t = unreal.AssetImportTask(); t.filename = ROOT + 'clothes/%s_sportswear.fbx' % MID
    t.destination_path = UNP + '/Clothing'; t.destination_name = 'SKM_%s_Sportswear' % name
    t.replace_existing = True; t.automated = True; t.save = True
    o = unreal.FbxImportUI(); o.import_mesh = True; o.import_as_skeletal = True; o.import_animations = False; o.import_materials = True
    o.import_textures = False; o.skeleton = skel; o.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH
    o.skeletal_mesh_import_data.set_editor_property('import_morph_targets', False)
    o.skeletal_mesh_import_data.set_editor_property('update_skeleton_reference_pose', False)
    t.options = o
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    sk = unreal.load_asset('%s/Clothing/SKM_%s_Sportswear' % (UNP, name)); log('outfit %s on %s' % (sk, skel)); return sk


def stage(outfit):
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem); eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    lvl = '/Game/Mentors/Stage/L_%sLook' % MID.capitalize()
    if unreal.EditorAssetLibrary.does_asset_exist(lvl): unreal.EditorAssetLibrary.delete_asset(lvl)
    les.new_level(lvl)
    cls = unreal.EditorAssetLibrary.load_blueprint_class('%s/BP_%s' % (UNP, name))
    actor = eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    st['actor'] = actor; st['outfit'] = outfit
    def rect(loc, look, inten, w, col):
        l = eas.spawn_actor_from_class(unreal.RectLight, loc, unreal.MathLibrary.find_look_at_rotation(loc, look))
        rc = l.get_component_by_class(unreal.RectLightComponent); rc.set_editor_property('intensity', inten)
        rc.set_editor_property('source_width', w); rc.set_editor_property('source_height', w); rc.set_editor_property('light_color', col)
        rc.set_editor_property('attenuation_radius', 1500.0)
    c = unreal.Vector(0, 0, 100)
    rect(c + unreal.Vector(-150, 260, 120), c, 650.0, 200.0, unreal.Color(255, 244, 232, 255))
    rect(c + unreal.Vector(200, 240, 20), c, 250.0, 220.0, unreal.Color(235, 242, 255, 255))
    rect(c + unreal.Vector(80, -220, 120), c, 350.0, 120.0, unreal.Color(255, 255, 255, 255))
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0)); sky.get_component_by_class(unreal.SkyLightComponent).set_editor_property('intensity', 1.5)
    les.save_current_level(); log('stage %s' % lvl)


def dress():   # a few ticks after spawning: the blueprint's final components exist
    actor, outfit = st['actor'], st['outfit']
    comps = {c.get_name(): c for c in actor.get_components_by_class(unreal.SkeletalMeshComponent)}
    log('components %s' % list(comps))
    body = next((c for n, c in comps.items() if n.lower().startswith('body')), None)
    for n, c in comps.items():   # hide the MetaHuman default garment (any skeletal mesh that is not the body or the face)
        if not n.lower().startswith(('body', 'face')): c.set_visibility(False); c.set_hidden_in_game(True); log('hid %s (%s)' % (n, c.get_skeletal_mesh_asset() if hasattr(c, 'get_skeletal_mesh_asset') else ''))
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    wear = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    wc = wear.skeletal_mesh_component; wc.set_skeletal_mesh_asset(outfit) if hasattr(wc, 'set_skeletal_mesh_asset') else wc.set_editor_property('skeletal_mesh', outfit)
    wear.attach_to_actor(actor, '', unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, False)
    if body:
        try: wc.set_leader_pose_component(body)
        except Exception as e: log('leader pose: %s' % e)
    wear.set_actor_label('NOVA_Sportswear')
    cam = unreal.Vector(-40, 330, 105)
    unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(cam, unreal.MathLibrary.find_look_at_rotation(cam, unreal.Vector(0, 0, 95)))
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level(); log('dressed')


st = {'t': time.time(), 'stage': 0, 'busy': False}; handle = None


def tick(dt):
    global handle
    if st['busy']: return
    try:
        if st['stage'] == 0 and time.time() - st['t'] > 25:
            st['busy'] = True
            if os.environ.get('SERO_SKIP_TEX') != '1':
              for a in ('T_Head_BC', 'T_Head_LOD1_BC'): import_tex(ROOT + 'makeup/head_bc.png', UNP + '/Face/Baked', a, True)
              for a in ('T_Head_SRMF', 'T_Head_LOD1_SRMF'): import_tex(ROOT + 'makeup/head_srmf.png', UNP + '/Face/Baked', a, False)
            log('make-up re-applied'); st['stage'] = 1; st['t'] = time.time(); st['busy'] = False
        elif st['stage'] == 1 and time.time() - st['t'] > (60 if os.environ.get('SERO_SKIP_TEX') == '1' else 120):   # let the body mesh finish compiling first (import would deadlock on it)
            st['busy'] = True; stage(import_outfit()); st['stage'] = 2; st['t'] = time.time(); st['busy'] = False
        elif st['stage'] == 2 and time.time() - st['t'] > 8:
            st['busy'] = True; unreal.unregister_slate_post_tick_callback(handle); dress(); log('==== done')
    except Exception:
        unreal.unregister_slate_post_tick_callback(handle); log('FAILED ' + traceback.format_exc()); log('==== done')


handle = unreal.register_slate_post_tick_callback(tick)
