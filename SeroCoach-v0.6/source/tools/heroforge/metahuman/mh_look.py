# Run inside an open editor after mh_dress.py (py console): saves the current dressed scene as the stage level, reports the
# sportswear materials, swaps the template sun / sky for the stage lights only, fixes exposure, and frames her full body.
# Log Saved/mh_look_<id>.log.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_look_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actors = eas.get_all_level_actors()
    for a in actors:   # the open-world template's sun / sky / fog wash her out: keep only the stage rect lights + one sky light
        if isinstance(a, (unreal.DirectionalLight, unreal.ExponentialHeightFog, unreal.SkyAtmosphere, unreal.VolumetricCloud)):
            log('removed %s' % a.get_actor_label()); eas.destroy_actor(a)
    wear = next((a for a in eas.get_all_level_actors() if a.get_actor_label() == 'NOVA_Sportswear'), None)
    if wear:
        sk = wear.skeletal_mesh_component.get_skeletal_mesh_asset()
        for i, m in enumerate(sk.materials):
            mi = m.material_interface; info = ''
            try:
                for p in unreal.MaterialEditingLibrary.get_vector_parameter_names(mi): info += ' %s=%s' % (p, unreal.MaterialEditingLibrary.get_material_instance_vector_parameter_value(mi, p))
            except Exception as e: info = ' (%s)' % e
            log('mat %d %s %s%s' % (i, m.material_slot_name, mi.get_path_name() if mi else None, info))
    cam = unreal.Vector(-40, 330, 105)
    unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(cam, unreal.MathLibrary.find_look_at_rotation(cam, unreal.Vector(0, 0, 95)))
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    log('saved %s' % unreal.EditorLoadingAndSavingUtils.save_map(world, '/Game/Mentors/Stage/L_%sDressed' % MID.capitalize()))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
