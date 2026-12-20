# mh_server command (also run by dress2.py): colours NOVA's MetaHuman default garment, whose built material instances come out
# grey on every build: sage T-shirt, deep teal shorts (the app's NOVA palette)
mel = unreal.MaterialEditingLibrary
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
CLO = UNP + '/Clothing/MI_WI_DefaultGarment_None_1_M_DG_bodyShapeB_'
SRGB = {'Shirt': (0x9C, 0xB5, 0xA4), 'Short': (0x23, 0x5E, 0x66)}
for part, rgb in SRGB.items():
    mi = unreal.load_asset(CLO + part)
    if not mi: print('missing', part); continue
    lin = unreal.LinearColor(*[((c / 255.0 + 0.055) / 1.055) ** 2.4 for c in rgb], 1.0)
    for p in ('diffuse_color_1', 'diffuse_color_2'): mel.set_material_instance_vector_parameter_value(mi, p, lin)
    mel.update_material_instance(mi); print(part, 'colour', rgb, unreal.EditorAssetLibrary.save_loaded_asset(mi))
