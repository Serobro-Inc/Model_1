# Run in the open editor (py console) after mh_body_tex.py / mh_clothes_fbx.py: imports the painted body maps (underwear removed,
# definition, veins) over T_Body_BC / _N / _SRMF keeping each asset's compression / sRGB / virtual-texture settings, re-imports the
# sportswear FBX (classic importer) and re-applies its fabric materials (mh_outfit_assign.py). Log Saved/mh_update_look_<id>.log.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
UNP = '/Game/Mentors/Unpacked/%s' % name; HERE = 'C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/'
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_update_look_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


KEEP = ('srgb', 'compression_settings', 'virtual_texture_streaming', 'lod_group', 'flip_green_channel')


def import_keep(file, dest, asset):
    path = '%s/%s' % (dest, asset); old = unreal.load_asset(path)
    keep = {k: old.get_editor_property(k) for k in KEEP} if old else {}
    t = unreal.AssetImportTask(); t.filename = file; t.destination_path = dest; t.destination_name = asset
    t.replace_existing = True; t.automated = True; t.save = False
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    tex = unreal.load_asset(path)
    for k, v in keep.items(): tex.set_editor_property(k, v)
    unreal.EditorAssetLibrary.save_loaded_asset(tex); log('%s <- %s %s' % (asset, os.path.basename(file), keep))


try:
    for f, a in (() if os.environ.get('SERO_SKIP_TEX') == '1' or os.path.exists(os.path.join(unreal.Paths.project_saved_dir(), 'skip_tex')) else (('body_bc.png', 'T_Body_BC'), ('body_n.png', 'T_Body_N'), ('body_srmf.png', 'T_Body_SRMF'))):
        import_keep(ROOT + 'bodytex/' + f, UNP + '/Body/Baked', a)
    if os.environ.get('SERO_NO_SPORTSWEAR') == '1': raise SystemExit   # wears MetaHuman's own outfit (WI_DefaultGarment) instead
    for cv in ('Interchange.FeatureFlags.Import.FBX 0', 'Interchange.FeatureFlags.Import.FBX.ToLevel 0'):
        unreal.SystemLibrary.execute_console_command(None, cv)
    body = unreal.load_asset('%s/Body/SKM_%s_BodyMesh' % (UNP, name))
    t = unreal.AssetImportTask(); t.filename = ROOT + 'clothes/%s_sportswear.fbx' % MID
    t.destination_path = UNP + '/Clothing'; t.destination_name = 'SKM_%s_Sportswear' % name
    t.replace_existing = True; t.automated = True; t.save = True
    o = unreal.FbxImportUI(); o.import_mesh = True; o.import_as_skeletal = True; o.import_animations = False; o.import_materials = False
    o.import_textures = False; o.skeleton = body.skeleton; o.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH
    o.skeletal_mesh_import_data.set_editor_property('import_morph_targets', False)
    o.skeletal_mesh_import_data.set_editor_property('update_skeleton_reference_pose', False)
    t.options = o
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t]); log('outfit re-imported')
    exec(open(HERE + 'mh_outfit_assign.py', encoding='utf-8').read(), {'__name__': 'assign'})
except SystemExit:
    log('sportswear skipped (default garment)')
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
