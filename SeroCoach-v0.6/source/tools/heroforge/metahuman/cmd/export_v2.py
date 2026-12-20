# mh_server command: the app-GLB inputs of a Cinematic build into export/<mid>/assembled_v2 (mh_glb.py SERO_ASM=assembled_v2):
#   Grooms/<groom>_CardsMesh_GroupN_LOD0.fbx   card meshes of the mentor's grooms (the Cinematic build has strands only: Epic's card
#                                              meshes from the groom assets; mh_glb.py moves them with the head)
#   Grooms/Textures/<groom>_CardsAtlas_Attribute.tga
#   Face/Baked/*.tga, Body/Baked/*.tga         every baked map of the build (T_Head_LOD2_* also written as the LOD1 names mh_glb.py reads)
# Body / face meshes: built/*.fbx (expmesh.py), copied by the caller; the ARKit face: arkit_v2.py.
import os, json
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
OUT = EXPORT + 'assembled_v2/'
GA = '/MetaHumanCharacter/Optional/Grooms/GroomAssets/'
DIRS = {'Hair': 'Hair', 'Beard': 'Beards', 'Mustache': 'Mustaches', 'Eyebrows': 'Eyebrows'}   # slot -> GroomAssets folder
def exp(o, path, opt=None, exporter=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    t = unreal.AssetExportTask(); t.object = o; t.filename = path; t.automated = True; t.prompt = False; t.replace_identical = True
    if opt: t.options = opt
    if exporter: t.exporter = exporter
    return unreal.Exporter.run_asset_export_task(t)
# groom names: the slot keys do not expose them; the build's card atlases (export_app.py -> assembled/Grooms/Textures) are named after them
_tx = EXPORT + 'assembled/Grooms/Textures/'
PRE = (('Hair_', 'Hair'), ('Beard_', 'Beard'), ('Goatee_', 'Beard'), ('Mustache_', 'Mustache'), ('Eyebrows_', 'Eyebrows'))
names = [(next(sl for pre, sl in PRE if f.startswith(pre)), f.split('_CardsAtlas')[0]) for f in (sorted(os.listdir(_tx)) if os.path.isdir(_tx) else [])
         if f.endswith('_CardsAtlas_Attribute.tga') and any(f.startswith(pre) for pre, _ in PRE)]
print('grooms', names)
for slot, g in names:
    base = GA + DIRS[slot] + '/' + g + '/'
    for a in unreal.EditorAssetLibrary.list_assets(base, recursive=False):
        n = a.rsplit('/', 1)[1].split('.')[0]
        if n.endswith('_LOD0') and 'CardsMesh' in n:
            o = unreal.FbxExportOption(); o.collision = False; o.level_of_detail = False
            print(n, exp(unreal.load_asset(a), OUT + 'Grooms/' + n + '.fbx', o, unreal.StaticMeshExporterFBX()))
        elif n.endswith('_CardsAtlas_Attribute'): print(n, exp(unreal.load_asset(a), OUT + 'Grooms/Textures/' + n + '.tga'))
for sub in ('Face/Baked', 'Body/Baked'):
    for a in unreal.EditorAssetLibrary.list_assets(UNP + '/' + sub, recursive=False):
        o = unreal.load_asset(a)
        if not isinstance(o, unreal.Texture2D): continue
        n = a.rsplit('/', 1)[1].split('.')[0]; exp(o, OUT + sub + '/' + n + '.tga')
        if '_LOD2_' in n: exp(o, OUT + sub + '/' + n.replace('_LOD2_', '_LOD1_') + '.tga')
print('files', sum(len(f) for _, _, f in os.walk(OUT)))
