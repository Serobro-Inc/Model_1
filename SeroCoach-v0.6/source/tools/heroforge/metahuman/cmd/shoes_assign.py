import unreal, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
os.environ['SERO_MENTOR'] = MID
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/mh_outfit_assign.py', encoding='utf-8').read(), {'__name__': 'assign'})
sk = unreal.load_asset(UNP + '/Clothing/SKM_%s_Sportswear' % NAME)
print('slots', [(str(m.material_slot_name), m.material_interface.get_name() if m.material_interface else None) for m in sk.materials])
