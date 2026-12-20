# mh_server command: exports the build's coloured T_Head_LOD2_BC (LOD0 T_Head_BC is a grey placeholder) to export/<mid>/makeup/head_bc.png
# source (assembled/Face/Baked/T_Head_LOD2_BC.tga), for cmd/dress_basic.py and mh_glb.py
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
os.makedirs(EXPORT + 'assembled/Face/Baked', exist_ok=True)
# some builds bake LOD2 maps, others only LOD5to7: take the first coloured one present (never raise SystemExit here: it ends mh_server's loop)
o = next((x for x in (unreal.load_asset(UNP + '/Face/Baked/' + n) for n in ('T_Head_LOD2_BC', 'T_Head_LOD1_BC', 'T_Head_LOD5to7_BC')) if x), None)
if o is None: print('no coloured head map: build first')   # a null export asserts and kills the editor
else:
    print('source', o.get_name(), o.blueprint_get_size_x())
    t = unreal.AssetExportTask(); t.object = o; t.filename = EXPORT + 'assembled/Face/Baked/T_Head_LOD2_BC.tga'; t.automated = True; t.prompt = False; t.replace_identical = True
    print('lod2', unreal.Exporter.run_asset_export_task(t))
