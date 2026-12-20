# mh_server command: after a build, exports what the Blender / painting steps need from it: the face's LOD1 base colour + SRMF
# (make-up painting source) to export/<mid>/assembled/Face/Baked, the body maps to .../Body/Baked, and the full body + head meshes
# (MetaHuman geometry export) to export/<mid>/v3.
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
E = EXPORT
def exp(obj, path, opt=None):
    t = unreal.AssetExportTask(); t.object = obj; t.filename = path; t.automated = True; t.prompt = False; t.replace_identical = True
    if opt: t.options = opt
    return unreal.Exporter.run_asset_export_task(t)
for sub, names in (('Face/Baked', ('T_Head_LOD1_BC', 'T_Head_LOD1_SRMF', 'T_Head_LOD1_N', 'T_Head_BC', 'T_Head_N')), ('Body/Baked', ('T_Body_BC', 'T_Body_N', 'T_Body_SRMF'))):
    for n in names:
        o = unreal.load_asset('%s/%s/%s' % (UNP, sub, n))
        print(n, exp(o, '%sassembled/%s/%s.tga' % (E, sub, n)) if o else 'missing')
g = unreal.MetaHumanGeometryExportParams(); g.project_path = '/Game/MetaHumans/' + MID
g.head_skeletal_mesh = True; g.body_skeletal_mesh = True; g.full_body_skeletal_mesh = False; g.overwrite_existing_assets = True
unreal.MetaHumanCharacterExportBlueprintLibrary.export_geometry(NOVA, g)
os.makedirs(E + 'v3', exist_ok=True)
for a in unreal.EditorAssetLibrary.list_assets('/Game/MetaHumans/' + MID, recursive=True):
    obj = unreal.load_asset(a)
    if not isinstance(obj, unreal.SkeletalMesh): continue
    part = 'Face' if 'head' in a.lower() or 'face' in a.lower() else 'Body'
    o = unreal.FbxExportOption(); o.level_of_detail = False; o.collision = False
    print(part, exp(obj, '%sv3/SKM_%s_%sMesh.fbx' % (E, NAME, part), o))
