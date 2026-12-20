# Run in the open editor (py console) after mh_outfit_mats.py: assigns the MI_<slot> instances to the sportswear asset slot by slot
# (rebuilding the SkeletalMaterial list) and to the NOVA_Sportswear component, then saves both. Log Saved/mh_outfit_assign_<id>.log.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
DST = '/Game/Mentors/Unpacked/%s/Clothing/Materials' % name
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_outfit_assign_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    eal = unreal.EditorAssetLibrary
    sk = unreal.load_asset('/Game/Mentors/Unpacked/%s/Clothing/SKM_%s_Sportswear' % (name, name))
    old = sk.get_editor_property('materials'); new = []
    for m in old:
        slot = __import__('re').sub(r'_\d{3}$', '', str(m.get_editor_property('material_slot_name'))); mi = unreal.load_asset('%s/MI_%s' % (DST, slot))
        m.set_editor_property('material_interface', mi); new.append(m)   # edit the existing struct: its import name is read-only
    new = [m for m in new]
    sk.modify(); sk.set_editor_property('materials', new); log('asset save %s' % eal.save_loaded_asset(sk, False))
    log('asset now %s' % [m.get_editor_property('material_interface').get_name() if m.get_editor_property('material_interface') else None for m in sk.get_editor_property('materials')])
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if a.get_actor_label() == MID.upper() + '_Sportswear':
            c = a.skeletal_mesh_component
            for i, sm in enumerate(new): c.set_material(i, sm.get_editor_property('material_interface'))
            log('component %s' % [m.get_name() if m else None for m in c.get_materials()])
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
