# mh_server command: reopens the saved look stage (LOOK_LEVEL: L_NovaLook2 for nova) and binds BP / WEAR / LOOK / eye() for photos and MRQ renders
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
ROOT = EXPORT
LOOK = ROOT + 'look/'; os.makedirs(LOOK, exist_ok=True)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem); les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
les.load_level(LOOK_LEVEL)
BP = WEAR = None
_stray = 0
for a in eas.get_all_level_actors():   # another mentor's BP / outfit on this stage (HALE stood in A-pose in VESSA's renders): remove
    cn, lb = a.get_class().get_name(), a.get_actor_label()
    if (cn.startswith('BP_MH_') and not cn.startswith('BP_' + NAME + '_')) or (isinstance(a, unreal.SkeletalMeshActor) and not lb.startswith(UP + '_')):
        print('stray removed', lb, cn); eas.destroy_actor(a); _stray += 1
if _stray: les.save_current_level()
for a in eas.get_all_level_actors():
    if a.get_actor_label().startswith('MRQCam_'): eas.destroy_actor(a); continue
    if a.get_class().get_name().startswith('BP_' + NAME): BP = a
    if a.get_actor_label() == UP + '_Sportswear': WEAR = a
if not any(isinstance(a, unreal.RectLight) for a in eas.get_all_level_actors()):   # the stage lost its lights (renders came out black): dress2's rig
    for loc, inten, w, col in (((-110, 200, 190), 30.0, 120.0, (255, 244, 232)), ((150, 180, 120), 10.0, 160.0, (235, 242, 255)), ((60, -160, 200), 22.0, 80.0, (255, 255, 255)),
                               ((-120, 200, 90), 30.0, 150.0, (255, 246, 236))):
        l = eas.spawn_actor_from_class(unreal.RectLight, unreal.Vector(*loc), unreal.MathLibrary.find_look_at_rotation(unreal.Vector(*loc), unreal.Vector(0, 0, 110)))
        rc = l.get_component_by_class(unreal.RectLightComponent); rc.set_editor_property('intensity', inten); rc.set_editor_property('source_width', w)
        rc.set_editor_property('source_height', w); rc.set_editor_property('light_color', unreal.Color(col[0], col[1], col[2], 255)); rc.set_editor_property('attenuation_radius', 800.0)
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0)); sky.get_component_by_class(unreal.SkyLightComponent).set_editor_property('intensity', 0.6)
    pp = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0)); pp.set_editor_property('unbound', True)
    s_ = pp.get_editor_property('settings')
    for kk, v in (('auto_exposure_min_brightness', 5.0), ('auto_exposure_max_brightness', 5.0)): s_.set_editor_property('override_' + kk, True); s_.set_editor_property(kk, v)
    pp.set_editor_property('settings', s_); les.save_current_level(); print('restored the light rig')
if BP is None:   # the stage lost its character (an interrupted render / level re-creation): put it back and save
    BP = eas.spawn_actor_from_class(unreal.EditorAssetLibrary.load_blueprint_class(UNP + '/BP_' + NAME), unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    print('respawned', BP)
sk_wear = unreal.load_asset(UNP + '/Clothing/SKM_%s_Sportswear' % NAME)
if os.path.exists(EXPORT + 'creator_outfit.json'):   # Epic wardrobe outfit is part of the built blueprint: no Blender wear on stage
    if WEAR: eas.destroy_actor(WEAR); les.save_current_level(); print('removed Blender wear')
    WEAR = sk_wear = None
if WEAR is None and sk_wear:
    WEAR = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    WEAR.skeletal_mesh_component.set_skeletal_mesh_asset(sk_wear); WEAR.set_actor_label(UP + '_Sportswear'); print('respawned outfit')
if WEAR and WEAR.get_attach_parent_actor() is not BP:
    WEAR.attach_to_actor(BP, '', unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, False)
    if sk_wear:
        for i, m in enumerate(sk_wear.materials): WEAR.skeletal_mesh_component.set_material(i, m.material_interface)
    les.save_current_level()
body = next((c for c in BP.get_components_by_class(unreal.SkeletalMeshComponent) if c.get_name().lower().startswith('body')), None)
if WEAR and body: WEAR.skeletal_mesh_component.set_leader_pose_component(body)
# headband / spectacles (cmd/headwear.py) follow the face component: the face animation turns the head away from the body's head bone
HW = next((a for a in eas.get_all_level_actors() if a.get_actor_label() == UP + '_Headwear'), None)
_fc = next((c for c in BP.get_components_by_class(unreal.SkeletalMeshComponent) if c.does_socket_exist('FACIAL_C_FacialRoot')), None)
if HW and _fc:
    _smc = HW.skeletal_mesh_component
    _par = _smc.get_attach_parent()
    print('headwear parent', _par.get_name() if _par else None, 'socket', _smc.get_attach_socket_name())
    if _par is not None and _par.get_name() == _fc.get_name() and str(_smc.get_attach_socket_name()) == 'head':
        _smc.set_leader_pose_component(None)
        # re-apply the rest-pose offset: the reopened level came back with the band 1.6 m beside the head (scrambled relative transform)
        _smc.set_relative_transform(_smc.get_socket_transform('head', unreal.RelativeTransformSpace.RTS_COMPONENT).inverse(), False, True)
        _err = (_smc.get_socket_location('head') - _fc.get_socket_location('head')).length()
        print('headwear re-seated on the face head socket, error %.2f cm' % _err)
        les.save_current_level()
        pass   # rigidly on the face's head socket (cmd/headwear.py): a leader pose on top would move it a second time (HALE's band vanished)
    else:
        if HW.get_attach_parent_actor() is not BP:
            HW.attach_to_actor(BP, '', unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, False)
        _smc.set_leader_pose_component(_fc)


def eye():
    for c in BP.get_components_by_class(unreal.SkeletalMeshComponent):
        if c.does_socket_exist('FACIAL_C_FacialRoot'): p = c.get_socket_location('FACIAL_C_FacialRoot'); return unreal.Vector(p.x, p.y + 4, p.z + 5)
    return unreal.Vector(0, 4, 152)


print('look stage', BP, WEAR, eye())
DEFER = 30
# between clip renders the editor redrew this stage uncapped (~8 cores) and starved the clip encoder (15-28 min per clip): cap it
unreal.SystemLibrary.execute_console_command(None, 't.MaxFPS 30')
