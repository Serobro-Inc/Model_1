# mh_server command: applies creator_outfit.json "colors" to the current mentor's built Epic wardrobe materials
# (UNP/Clothing/<NAME>_Outfits[_n] material instances). Without it the renders keep the wardrobe defaults (bright blue).
#   colors: {"*": {param: "#RRGGBB"}, "<Item>": {...}}  "*" applies to every garment, "<Item>" to MIs whose name contains it.
import json, os
mel = unreal.MaterialEditingLibrary
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
cf = EXPORT + 'creator_outfit.json'
cols = json.load(open(cf)).get('colors', {}) if os.path.exists(cf) else {}
if not cols:
    print('creator_colors: none for', MID)
else:
    def lin(h):
        h = h.lstrip('#'); c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        return unreal.LinearColor(*[(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c], 1.0)
    names = [n for n in ['%s_Outfits' % NAME] + ['%s_Outfits_%d' % (NAME, k) for k in range(2, 9)]
             if unreal.EditorAssetLibrary.does_asset_exist(UNP + '/Clothing/' + n)]
    done = set()
    for nm in names:
        for sm in unreal.load_asset(UNP + '/Clothing/' + nm).materials:
            mi = sm.material_interface
            if not isinstance(mi, unreal.MaterialInstanceConstant) or mi.get_path_name() in done: continue
            done.add(mi.get_path_name()); key = (mi.get_name() + ' ' + str(sm.material_slot_name)).lower()
            want = dict(cols.get('*', {}))
            for k, v in cols.items():
                if k != '*' and k.lower() in key: want.update(v)
            for p, h in want.items():
                try: mel.set_material_instance_vector_parameter_value(mi, p, lin(h))
                except Exception as ex: print('  param fail', mi.get_name(), p, ex)
            mel.update_material_instance(mi)
            print('creator_colors', mi.get_name(), want, unreal.EditorAssetLibrary.save_loaded_asset(mi))
