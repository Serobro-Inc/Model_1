# mh_server command (after neckmask_mat): NeckPushCm (Saved/push.json {"cm": -2.0}) on the current mentor's face skin instances that use the
# neck-mask skin material: a MIC parameter, no material recompile
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
v = json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'push.json')))['cm']
mel = unreal.MaterialEditingLibrary; n = 0
for p in unreal.EditorAssetLibrary.list_assets(UNP + '/Face', recursive=True):
    a = unreal.load_asset(p)
    if isinstance(a, unreal.MaterialInstanceConstant) and a.get_base_material().get_name().startswith('M_skin_unified_baked_neckmask'):
        mel.set_material_instance_scalar_parameter_value(a, 'NeckPushCm', v); mel.update_material_instance(a); unreal.EditorAssetLibrary.save_loaded_asset(a); n += 1
print('NeckPushCm', MID, v, 'on', n, 'instances')
DEFER = 20
