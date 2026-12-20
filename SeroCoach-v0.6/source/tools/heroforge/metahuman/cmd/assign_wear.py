# mh_server command: slot-by-slot material assignment of the current mentor's outfit asset (mh_outfit_assign.py) + the stage's
# outfit actor (WEAR, from lookinit.py / dress_basic.py); the bulk set in mh_outfit_mats.py does not stick on a fresh import
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
os.environ['SERO_MENTOR'] = MID
if os.path.exists(EXPORT + 'creator_outfit.json'): print('creator outfit: no Blender wear')
else:
    exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/mh_outfit_assign.py', encoding='utf-8').read(), {'__name__': 'assign'})
    sk = unreal.load_asset(UNP + '/Clothing/SKM_%s_Sportswear' % NAME)
    if globals().get('WEAR'):
        for i, m in enumerate(sk.materials): WEAR.skeletal_mesh_component.set_material(i, m.material_interface)
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    print('wear', [(str(m.material_slot_name), m.material_interface.get_name() if m.material_interface else None) for m in sk.materials])
