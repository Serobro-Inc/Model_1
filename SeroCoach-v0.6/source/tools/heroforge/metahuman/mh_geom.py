# Exports a mentor's FULL body mesh (no faces removed under the outfit, unlike the Optimized assembly) as FBX, replacing the assembled
# body in models/unreal/export/<id>/assembled/Body (same UVs, so the baked body textures still fit). Start-up hook script (mh_run.ps1).
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
OUT = os.environ.get('SERO_GEOM_OUT') or 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/assembled/Body' % MID
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_geom_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def run():
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.is_object_added_for_editing(c): log('edit %s' % mh.try_add_object_to_edit(c))
    proj = '/Game/MetaHumans/' + MID
    g = unreal.MetaHumanGeometryExportParams(); g.project_path = proj
    g.head_skeletal_mesh = True; g.body_skeletal_mesh = True; g.full_body_skeletal_mesh = False; g.overwrite_existing_assets = True
    unreal.MetaHumanCharacterExportBlueprintLibrary.export_geometry(c, g)
    for a in unreal.EditorAssetLibrary.list_assets(proj, recursive=True):
        obj = unreal.load_asset(a)
        if not isinstance(obj, unreal.SkeletalMesh): continue
        log('mesh %s' % a)
        part = 'Face' if 'head' in a.lower() or 'face' in a.lower() else 'Body'
        t = unreal.AssetExportTask(); t.object = obj; t.filename = '%s/SKM_%s_%sMesh.fbx' % (OUT, name, part)
        t.automated = True; t.prompt = False; t.replace_identical = True; t.exporter = unreal.SkeletalMeshExporterFBX()
        o = unreal.FbxExportOption(); o.level_of_detail = False; o.collision = False; t.options = o
        log('fbx %s %s' % (part, unreal.Exporter.run_asset_export_task(t)))


t0 = time.time(); st = {'done': False}; handle = None


def tick(dt):
    global handle
    if st['done'] or time.time() - t0 < 25: return
    st['done'] = True; unreal.unregister_slate_post_tick_callback(handle)
    try: run()
    except Exception: log('FAILED ' + traceback.format_exc())
    log('==== done')
    if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
