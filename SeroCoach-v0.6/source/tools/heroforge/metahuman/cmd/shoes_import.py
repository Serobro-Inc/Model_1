# mh_shoes.py trainers into the open editor: re-import <export>/clothes/<id>_sportswear.fbx (socks + shoes) without touching the body
# textures, create / update the MI_<slot> fabric instances for the new slots (Eyestay, Collar, Tongue, Outsole, Eyelet) and assign them
# to the asset and the stage's sportswear component. No face material is recompiled (safe while the character is open for edit).
import os, unreal
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
os.environ['SERO_SKIP_TEX'] = '1'; os.environ['SERO_MENTOR'] = MID
H = 'C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/'
exec(open(H + 'mh_update_look.py', encoding='utf-8').read(), {'__name__': 'shoes'})
exec(open(H + 'mh_outfit_mats.py', encoding='utf-8').read(), {'__name__': 'shoes'})
sk = unreal.load_asset(UNP + '/Clothing/SKM_%s_Sportswear' % NAME)
print('shoes imported, slots', [(str(m.material_slot_name), m.material_interface.get_name() if m.material_interface else None) for m in sk.materials])
print('stage actors', [a.get_actor_label() for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors() if 'Sportswear' in a.get_actor_label()])
