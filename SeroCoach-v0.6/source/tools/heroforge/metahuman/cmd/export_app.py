# mh_server command: what mh_glb.py (the app GLB) needs from a built mentor, into export/<mid>/assembled: the DCC export (baked face /
# body / eye / teeth maps, bake_make_up) and the build's groom card meshes (LOD0..) + card atlases (mh_export_built.run()). The body /
# face meshes come from expmesh.py (built/*.fbx), the ARKit face from arkit_v2.py.
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
OUTA = EXPORT + 'assembled'; os.makedirs(OUTA, exist_ok=True)
c = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME))
d = unreal.MetaHumanDCCExportParams(); d.external_path = OUTA; d.bake_make_up = True; d.compress_in_zip_file = False; d.archive_name = MID
print('dcc', unreal.MetaHumanCharacterExportBlueprintLibrary.export_dcc(c, d))
os.environ['SERO_MENTOR'] = MID
_src = open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/mh_export_built.py', encoding='utf-8').read()
G = {'__name__': 'export_built'}; exec(_src.split('t0 = time.time(); state')[0], G); G['run']()
files = [os.path.join(r, f).replace(os.sep, '/') for r, _, fs in os.walk(OUTA) for f in fs]
print(len(files), 'files'); print(sorted(set(os.path.dirname(f).replace(OUTA, '') for f in files)))
