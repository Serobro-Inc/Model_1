# Exports an already-assembled mentor (/Game/Mentors/Unpacked/MH_<Id>, made by mh_assemble.py) without rebuilding: hair/beard/
# eyebrow card meshes (LOD0) and the outfit meshes as FBX, plus the card atlases, into models/unreal/export/<id>/assembled.
# Logs every asset's class to Saved/mh_export_built_<id>.log. Runs from the editor start-up hook (mh_run.ps1 -Script ...).
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'titan')
name = 'MH_' + MID.capitalize()
ROOT = '/Game/Mentors/Unpacked/' + name
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/assembled' % MID
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_export_built_%s.log' % MID)


def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + msg + '\n')


def fbx(obj, path, exporter):
    t = unreal.AssetExportTask(); t.object = obj; t.filename = path; t.exporter = exporter
    t.automated = True; t.prompt = False; t.replace_identical = True
    o = unreal.FbxExportOption(); o.export_morph_targets = True; o.level_of_detail = False; o.collision = False; t.options = o
    ok = unreal.Exporter.run_asset_export_task(t)
    log('  -> %s %s (exists=%s)' % (path, ok, os.path.exists(path)))


def run():
    log('==== %s' % ROOT)
    grooms = set()
    for a in unreal.EditorAssetLibrary.list_assets(ROOT, recursive=True):
        obj = unreal.load_asset(a); cls = obj.get_class().get_name(); rel = a.split(name + '/', 1)[1].rsplit('.', 1)[0]
        log('%s  %s' % (cls, rel))
        if isinstance(obj, unreal.StaticMesh) and ('LOD0' in rel):
            fbx(obj, '%s/%s.fbx' % (OUT, rel), unreal.StaticMeshExporterFBX())
            grooms.add(rel.split('/')[-1].split('_Card')[0])
        elif isinstance(obj, unreal.SkeletalMesh) and 'Clothing' in rel:
            fbx(obj, '%s/%s.fbx' % (OUT, rel), unreal.SkeletalMeshExporterFBX())
        elif 'Clothing' in rel or 'Outfit' in cls:   # Chaos cloth/outfit assets: log their properties to find the render mesh
            for prop in ('skeletal_mesh', 'mesh', 'render_mesh', 'skeletal_meshes'):
                try: log('  %s = %s' % (prop, obj.get_editor_property(prop)))
                except Exception: pass
    # card atlases (coverage etc.) live in Epic's shared groom content, not in the build folder
    for a in unreal.EditorAssetLibrary.list_assets('/MetaHumanCharacter/Optional/Grooms/GroomAssets', recursive=True):
        base = a.rsplit('/', 1)[1].split('.')[0]
        if not base.endswith('_CardsAtlas_Attribute') or base.replace('_CardsAtlas_Attribute', '') not in grooms: continue
        t = unreal.AssetExportTask(); t.object = unreal.load_asset(a); t.filename = '%s/Grooms/Textures/%s.tga' % (OUT, base)
        t.automated = True; t.prompt = False; t.replace_identical = True
        log('atlas %s: %s' % (base, unreal.Exporter.run_asset_export_task(t)))


t0 = time.time(); state = {'done': False}; handle = None


def tick(dt):
    global handle
    if state['done'] or time.time() - t0 < 20: return
    state['done'] = True; unreal.unregister_slate_post_tick_callback(handle)
    try: run()
    except Exception: log('FAILED ' + traceback.format_exc())
    log('==== done')
    if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
