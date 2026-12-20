# Assembles a mentor with the "UE Optimized" MetaHuman pipeline (real texture + mesh assets in the project, hair as cards) and
# exports everything it made: textures -> PNG/TGA, skeletal + static meshes -> FBX, into models/unreal/export/<id>/assembled.
# Used instead of the DCC export, whose face bake comes out as the grey placeholder. Runs from the editor start-up hook
# (mh_run.ps1 -Script mh_assemble.py <id>) and waits on editor ticks so the character is fully loaded first.
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'titan')
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/assembled' % MID
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_assemble_%s.log' % MID)
BUILD = '/Game/Mentors/Unpacked'   # where the Optimized build puts each character (Epic's default; a custom Common path breaks the face Control Rig copy)
WAIT = float(os.environ.get('SERO_WAIT', '120'))
name = 'MH_' + MID.capitalize()


def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + msg + '\n')
    unreal.log('[mh_assemble] ' + msg)


def assemble(character):
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.is_object_added_for_editing(character): log('open for edit: %s' % mh.try_add_object_to_edit(character))
    p = unreal.MetaHumanCharacterEditorBuildParameters()
    p.pipeline_type = getattr(unreal.MetaHumanDefaultPipelineType, os.environ.get('SERO_PIPELINE', 'OPTIMIZED'))   # CINEMATIC = strand hair, full shaders
    for q in ('HIGH', 'MEDIUM'):
        if hasattr(unreal.MetaHumanQualityLevel, q): p.pipeline_quality = getattr(unreal.MetaHumanQualityLevel, q); log('quality ' + q); break
    p.enable_wardrobe_item_validation = False
    try: mh.build_meta_human(character=character, params=p)
    except Exception as e: log('build raised (often just Control Rig copy warnings): %s' % str(e)[:300])
    unreal.EditorAssetLibrary.save_directory(BUILD, only_if_is_dirty=False, recursive=True)
    log('built + saved under ' + BUILD)


def export_all():
    os.makedirs(OUT, exist_ok=True); n = {}
    for a in unreal.EditorAssetLibrary.list_assets(BUILD, recursive=True):
        if '/Common/' in a or '/' + name + '/' not in a: continue   # only this character's own assets
        obj = unreal.load_asset(a)
        if isinstance(obj, unreal.Texture2D): ext, opt = 'tga', None
        elif isinstance(obj, (unreal.SkeletalMesh, unreal.StaticMesh)):
            ext = 'fbx'; opt = unreal.FbxExportOption(); opt.export_morph_targets = True; opt.level_of_detail = True
        else: continue
        rel = a.split('/' + name + '/', 1)[1].rsplit('.', 1)[0]
        t = unreal.AssetExportTask(); t.object = obj; t.filename = '%s/%s.%s' % (OUT, rel, ext)
        t.automated = True; t.prompt = False; t.replace_identical = True
        if opt: t.options = opt
        ok = unreal.Exporter.run_asset_export_task(t)
        n[ext] = n.get(ext, 0) + (1 if ok else 0)
        if not ok: log('export failed: ' + a)
    log('exported %s' % n)


t0 = time.time(); state = {'opened': False, 'busy': False, 'char': None}; handle = None


def tick(dt):   # re-entrant (loading pumps Slate ticks), hence 'busy'
    global handle
    if state['busy']: return
    if not state['opened']:
        if time.time() - t0 < 20: return
        state['opened'] = state['busy'] = True
        try:
            c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name)); state['char'] = c
            unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).open_editor_for_assets([c])
            log('==== assemble %s: opened %s' % (MID, c))
        except Exception: log('open FAILED: ' + traceback.format_exc())
        state['t1'] = time.time(); state['busy'] = False; return
    if time.time() - state['t1'] < WAIT: return
    state['busy'] = True
    unreal.unregister_slate_post_tick_callback(handle)
    try:
        assemble(state['char']); export_all()
    except Exception:
        log('FAILED: ' + traceback.format_exc())
    log('==== done')
    if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
