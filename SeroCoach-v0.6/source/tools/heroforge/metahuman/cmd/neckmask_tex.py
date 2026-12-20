# mh_server command: refreshes only the collar tuck mask texture (T_<Cap>_NeckPush) from built/neck_push.png. Use this after a body
# change instead of cmd/neckmask_mat.py: rebuilding the material while the MetaHuman editor's face instances render asserts.
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
MASK = EXPORT + 'built/neck_push.png'
t = unreal.AssetImportTask(); t.filename = MASK; t.destination_path = '/Game/Mentors/Materials'; t.destination_name = 'T_%s_NeckPush' % CAP
t.replace_existing = True; t.automated = True; t.save = True; unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
tex = unreal.load_asset('/Game/Mentors/Materials/T_%s_NeckPush' % CAP); tex.set_editor_property('srgb', False)
tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_GRAYSCALE)
print('neck push texture', unreal.EditorAssetLibrary.save_loaded_asset(tex))
