# mh_server command: puts the current look on the assembled NOVA (current mentor, _mentor.py) and photographs it offscreen.
#   1. painted make-up -> T_Head_BC / _LOD1_BC / _SRMF / _LOD1_SRMF; body detail maps; sportswear FBX + fabric materials (mh_update_look.py)
#   2. stage level: assembled blueprint + sportswear (leader pose on the body), portrait lights, fixed exposure
#   3. defines snap(tag, views) -> export/<mid>/look/<tag>_<view>.png; takes the first set
import os, time
HERE = 'C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/'
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
os.environ['SERO_MENTOR'] = MID   # mh_update_look.py / mh_outfit_*.py pick the mentor from it
ROOT = EXPORT
LOOK = ROOT + 'look/'; os.makedirs(LOOK, exist_ok=True)
skip = os.path.join(unreal.Paths.project_saved_dir(), 'skip_tex')
if os.path.exists(skip): os.remove(skip)
os.environ.pop('SERO_SKIP_TEX', None)   # dress_basic / shoes_import set it in the shared mh_server process; it must not leak into a full dress
os.environ.pop('SERO_NO_SPORTSWEAR', None)   # the sportswear FBX now holds only socks + shoes (SERO_PARTS=shoes); the garment is MetaHuman's
CREATOR_OUTFIT = os.path.exists(EXPORT + 'creator_outfit.json')   # Epic wardrobe items (Fab) in the Outfits slot, built with the body: no Blender wear
if CREATOR_OUTFIT: os.environ['SERO_NO_SPORTSWEAR'] = '1'
G2 = {'__name__': 'look'}
exec(open(HERE + 'mh_update_look.py', encoding='utf-8').read(), G2)   # body maps + outfit + materials
for a in ('T_Head_BC', 'T_Head_LOD2_BC'): G2['import_keep'](ROOT + 'makeup/head_bc.png', UNP + '/Face/Baked', a)   # LOD0 + LOD2 (Cinematic build has no LOD1 maps)
for a in ('T_Head_SRMF', 'T_Head_LOD2_SRMF'): G2['import_keep'](ROOT + 'makeup/head_srmf.png', UNP + '/Face/Baked', a)
print(open(os.path.join(unreal.Paths.project_saved_dir(), 'mh_update_look_%s.log' % MID)).read()[-900:])
try: exec(open(HERE + 'cmd/outfit_colors.py', encoding='utf-8').read(), globals())   # default garment colours
except Exception as e: print('outfit_colors skipped (no MetaHuman garment):', e)
if not os.path.exists(os.path.join(unreal.Paths.project_saved_dir(), 'skip_neckmask')): exec(open(HERE + 'cmd/neckmask_mat.py', encoding='utf-8').read(), globals())   # tuck the head skirt under the collar (mh_neckmask.py + mh_neckpush.py)

les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
lvl = LOOK_LEVEL
if unreal.EditorAssetLibrary.does_asset_exist(lvl): unreal.EditorAssetLibrary.delete_asset(lvl)
les.new_level(lvl)
for a in eas.get_all_level_actors():
    if isinstance(a, (unreal.DirectionalLight, unreal.ExponentialHeightFog, unreal.VolumetricCloud, unreal.SkyAtmosphere)): eas.destroy_actor(a)
BP = eas.spawn_actor_from_class(unreal.EditorAssetLibrary.load_blueprint_class(UNP + '/BP_' + NAME), unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
for loc, inten, w, col in (((-110, 200, 190), 30.0, 120.0, (255, 244, 232)), ((150, 180, 120), 10.0, 160.0, (235, 242, 255)), ((60, -160, 200), 22.0, 80.0, (255, 255, 255)),
                           ((-120, 200, 90), 30.0, 150.0, (255, 246, 236))):
    l = eas.spawn_actor_from_class(unreal.RectLight, unreal.Vector(*loc), unreal.MathLibrary.find_look_at_rotation(unreal.Vector(*loc), unreal.Vector(0, 0, 110)))
    rc = l.get_component_by_class(unreal.RectLightComponent); rc.set_editor_property('intensity', inten); rc.set_editor_property('source_width', w)
    rc.set_editor_property('source_height', w); rc.set_editor_property('light_color', unreal.Color(col[0], col[1], col[2], 255)); rc.set_editor_property('attenuation_radius', 800.0)
sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0)); sky.get_component_by_class(unreal.SkyLightComponent).set_editor_property('intensity', 0.6)
pp = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0)); pp.set_editor_property('unbound', True)
s = pp.get_editor_property('settings')
for kk, v in (('auto_exposure_min_brightness', 5.0), ('auto_exposure_max_brightness', 5.0)): s.set_editor_property('override_' + kk, True); s.set_editor_property(kk, v)
pp.set_editor_property('settings', s)
WEAR = None


def wear():
    global WEAR
    comps = {c.get_name(): c for c in BP.get_components_by_class(unreal.SkeletalMeshComponent)}
    body = next((c for n, c in comps.items() if n.lower().startswith('body')), None)
    WEAR = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    WEAR.skeletal_mesh_component.set_skeletal_mesh_asset(unreal.load_asset(UNP + '/Clothing/SKM_%s_Sportswear' % NAME))
    WEAR.attach_to_actor(BP, '', unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, False)
    if body: WEAR.skeletal_mesh_component.set_leader_pose_component(body)
    WEAR.set_actor_label(UP + '_Sportswear'); print('components', list(comps))


def eye():
    for c in BP.get_components_by_class(unreal.SkeletalMeshComponent):
        if c.does_socket_exist('FACIAL_C_FacialRoot'): p = c.get_socket_location('FACIAL_C_FacialRoot'); return unreal.Vector(p.x, p.y + 4, p.z + 5)
    return unreal.Vector(0, 4, 152)


def full_detail():
    """offscreen captures pick LODs from their own view and the editor streams textures lazily: force LOD 0 everywhere (meshes,
    grooms -> strands, not the low-LOD 'helmet' cards) and fully load the used textures"""
    for cv in ('r.Streaming.FullyLoadUsedTextures 1', 'r.Streaming.PoolSize 8000',
               'r.HairStrands.Enable 1', 'r.MipMapLODBias -1'):
        unreal.SystemLibrary.execute_console_command(None, cv)
    for a in (BP, WEAR):
        if not a: continue
        for c in a.get_components_by_class(unreal.SkeletalMeshComponent):
            try: c.set_forced_lod(1)
            except Exception: pass
        for c in a.get_components_by_class(unreal.GroomComponent):
            for m in ('set_forced_lod', 'set_hair_length_scale'):
                pass
            try: c.set_editor_property('lod_bias', -10.0)
            except Exception: pass
            pass   # grooms keep automatic LOD (forcing hid the strands in captures)


def snap(tag, views=('face', 'q34', 'bodyf', 'bodys', 'bodyb', 'torso')):
    full_detail()
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); e = eye()
    for v in views:
        tgt, fov, wh = e - unreal.Vector(0, 0, 3), 30.0, (768, 960)
        if v == 'face': cam = e + unreal.Vector(0, 62, 0)
        elif v == 'q34': cam = e + unreal.Vector(-40, 48, 0)
        elif v == 'torso': tgt = unreal.Vector(0, 0, e.z - 35); cam = tgt + unreal.Vector(-25, 120, 5); fov = 32.0
        else:
            tgt = unreal.Vector(0, 0, e.z * 0.53); fov = 22.0; wh = (640, 1080)
            cam = tgt + {'bodyf': unreal.Vector(0, 300, 0), 'bodys': unreal.Vector(-300, 0, 0), 'bodyb': unreal.Vector(0, -300, 0)}[v]
        rt = unreal.RenderingLibrary.create_render_target2d(world, wh[0], wh[1], unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
        cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, cam, unreal.MathLibrary.find_look_at_rotation(cam, tgt))
        cc = cap.capture_component2d; cc.set_editor_property('texture_target', rt); cc.set_editor_property('fov_angle', fov)
        cc.set_editor_property('capture_source', unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
        try: cc.set_editor_property('lod_distance_factor', 0.01)   # LODs as if the camera were very close
        except Exception: pass
        cc.capture_scene()
        unreal.RenderingLibrary.export_render_target(world, rt, LOOK, '%s_%s.png' % (tag, v)); eas.destroy_actor(cap)
    print('snap', tag)


if os.environ.get('SERO_NO_SPORTSWEAR') != '1': wear()
les.save_current_level()
DEFER = 90   # textures stream + shaders compile before the first photos
