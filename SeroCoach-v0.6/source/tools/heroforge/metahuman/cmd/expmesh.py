# mh_server command: exports the current mentor's built face / outfit / body skeletal meshes (LOD0, no morphs) to export/<mid>/built/*.fbx
# for the Blender garment builders (mh_shoes.py, mh_robe.py, mh_neckmask.py)
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
E = EXPORT + 'built/'; os.makedirs(E, exist_ok=True)
for n, p in (('face', UNP + '/Face/SKM_%s_FaceMesh' % NAME), ('outfit', UNP + '/Clothing/%s_Outfits' % NAME), ('body', UNP + '/Body/SKM_%s_BodyMesh' % NAME)):
    o = unreal.load_asset(p)
    if not o: print(n, 'missing', p); continue
    t = unreal.AssetExportTask(); t.object = o; t.filename = E + n + '.fbx'; t.automated = True; t.prompt = False; t.replace_identical = True
    t.exporter = unreal.SkeletalMeshExporterFBX()
    opt = unreal.FbxExportOption(); opt.level_of_detail = False; opt.export_morph_targets = False; opt.collision = False; t.options = opt
    print(n, unreal.Exporter.run_asset_export_task(t), o.get_class().get_name())
