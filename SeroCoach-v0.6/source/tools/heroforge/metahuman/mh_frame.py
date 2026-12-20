# Run in the open editor (py console): tones the stage rect lights down (factor in Saved/frame.txt, default 0.3), reports the
# sportswear component's materials, and frames her full body in the active viewport. Log Saved/mh_frame.log.
import os, time, traceback
import unreal
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_frame.log')


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    fp = os.path.join(unreal.Paths.project_saved_dir(), 'frame.txt')
    k = float(open(fp).read()) if os.path.exists(fp) else 0.3
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        rc = a.get_component_by_class(unreal.RectLightComponent)
        if rc: rc.set_editor_property('intensity', rc.get_editor_property('intensity') * k); log('light %s -> %.0f' % (a.get_actor_label(), rc.get_editor_property('intensity')))
        if a.get_actor_label() == 'NOVA_Sportswear':
            c = a.skeletal_mesh_component; log('wear mats %s' % [m.get_name() if m else None for m in c.get_materials()])
    cam = unreal.Vector(-30, 260, 110)
    unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(cam, unreal.MathLibrary.find_look_at_rotation(cam, unreal.Vector(0, 0, 100)))
    log('camera %s' % (unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_level_viewport_camera_info(),))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
