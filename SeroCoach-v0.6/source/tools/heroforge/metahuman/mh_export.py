# Exports an already-built mentor (DCC maps + DNA, FBX head/body). The DCC export bakes the face from the live material, so the
# editor must finish compiling/streaming the synthesized face textures first, or the bake picks up the engine's grey checker
# placeholder. The export therefore runs from a Slate tick callback after the editor has ticked a while and compilation is done.
#   env SERO_MENTOR=<id>; UnrealEditor.exe SeroMentors.uproject -ExecutePythonScript=<this file>
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'titan')
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/' + MID
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_export_%s.log' % MID)
WAIT = float(os.environ.get('SERO_WAIT', '240'))


def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + msg + '\n')
    unreal.log('[mh_export] ' + msg)


name = 'MH_' + MID.capitalize()
character = mh = None
t0 = time.time(); handle = None; opened = False


def open_character():   # first ticks: the editor is up; open the character so its face textures get built
    global character, mh
    character = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    # open it in the MetaHuman Creator window: only there do the synthesized face textures get built and rendered
    # (exported without it, the face bakes from the engine's grey checker placeholder)
    unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).open_editor_for_assets([character])
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    log('==== export %s: %s, open for edit=%s' % (MID, character, mh.is_object_added_for_editing(character)))


def finish_compiling():
    for fn in (lambda: unreal.SystemLibrary.execute_console_command(None, 'r.Streaming.FullyLoadUsedTextures'),):
        try: fn()
        except Exception as e: log('compile wait: %s' % e)


def export():
    os.makedirs(OUT, exist_ok=True)
    d = unreal.MetaHumanDCCExportParams(); d.external_path = OUT; d.bake_make_up = True; d.compress_in_zip_file = False; d.archive_name = MID
    unreal.MetaHumanCharacterExportBlueprintLibrary.export_dcc(character, d)
    log('dcc exported')
    proj = '/Game/MetaHumans/' + MID
    g = unreal.MetaHumanGeometryExportParams(); g.project_path = proj
    g.head_skeletal_mesh = True; g.body_skeletal_mesh = True; g.full_body_skeletal_mesh = True; g.overwrite_existing_assets = True
    unreal.MetaHumanCharacterExportBlueprintLibrary.export_geometry(character, g)
    os.makedirs(OUT + '/fbx', exist_ok=True)
    for a in unreal.EditorAssetLibrary.list_assets(proj, recursive=True):
        obj = unreal.load_asset(a)
        if not isinstance(obj, unreal.SkeletalMesh): continue
        t = unreal.AssetExportTask(); t.object = obj; t.filename = '%s/fbx/%s.fbx' % (OUT, obj.get_name())
        t.automated = True; t.prompt = False; t.replace_identical = True
        o = unreal.FbxExportOption(); o.export_morph_targets = True; o.level_of_detail = False; t.options = o
        log('fbx %s: %s' % (obj.get_name(), unreal.Exporter.run_asset_export_task(t)))


busy = False


def tick(dt):   # re-entrant: opening/assembling the character pumps Slate ticks, so 'busy' keeps those nested calls out
    global handle, opened, t0, busy
    if busy: return
    if not opened:
        if time.time() - t0 < 20: return
        opened = busy = True
        try: open_character()
        except Exception: log('open FAILED: ' + traceback.format_exc())
        t0 = time.time(); busy = False; return
    if time.time() - t0 < WAIT or character is None: return
    busy = True
    unreal.unregister_slate_post_tick_callback(handle)
    try:
        finish_compiling(); export()
    except Exception:
        log('FAILED: ' + traceback.format_exc())
    finally:
        log('==== done')
        if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
