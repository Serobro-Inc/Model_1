# Builds one Sero Coach mentor as a MetaHuman (UE 5.8 MetaHuman Creator Python API) and exports it for Blender (DCC export:
# meshes, DNA, textures). One mentor per editor run: a scripted build leaks editor memory, so the driver (mh_run.ps1) restarts
# the editor between mentors. Mentor id comes from the env var SERO_MENTOR. Progress goes to <project>/Saved/mh_build_<id>.log.
#   UnrealEditor.exe SeroMentors.uproject -ExecutePythonScript=<this file>
import os, time, traceback
import unreal

MENTORS = {   # Epic preset to start from (realistic sculpted face + skin), body measurements in cm, hair + outfit name hints, outfit colour
    'titan':   dict(preset='Bruce',   height=192, chest=118, waist=88, hair=['S_BuzzCut', 'S_BrushCut'], outfit=['DefaultGarment'], color=(0.23, 0.29, 0.20)),
    'granite': dict(preset='Victor',  height=188, chest=112, waist=86, hair=['S_SideSweptFringe', 'S_Casual'], outfit=['DefaultGarment'], color=(0.14, 0.34, 0.68)),
    'vex':     dict(preset='Aoi',     height=172, chest=90, waist=66, hair=['M_BobSlick', 'M_BobStraight'], outfit=['DefaultGarment'], color=(0.06, 0.07, 0.09)),
    'ember':   dict(preset='Celeste', height=170, chest=92, waist=68, hair=['L_MessyClumps', 'M_Layered'], outfit=['DefaultGarment'], color=(0.35, 0.10, 0.10)),
    'rime':    dict(preset='Etta',    height=176, chest=88, waist=64, hair=['L_Straight', 'S_LowPonytail'], outfit=['DefaultGarment'], color=(0.83, 0.89, 0.94)),
}
PRESETS = '/MetaHumanCharacter/Optional/Presets/'

MID = os.environ.get('SERO_MENTOR', 'titan')
SPEC = MENTORS[MID]
OUT = os.path.join(os.environ.get('SERO_EXPORT', 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export'), MID)
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_build_%s.log' % MID)


def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + msg + '\n')
    unreal.log('[mh_build] ' + msg)


def step(name, fn):
    t0 = time.time()
    try:
        r = fn(); log('%s ok (%.0fs)' % (name, time.time() - t0)); return r
    except Exception:
        log('%s FAILED (%.0fs): %s' % (name, time.time() - t0, traceback.format_exc())); return None


def find_item(folder, hints):
    """first wardrobe item (WI_*) under folder whose name contains one of the hints, in hint order"""
    items = [a for a in unreal.EditorAssetLibrary.list_assets(folder, recursive=True) if '/WI_' in a]
    log('%d wardrobe items under %s' % (len(items), folder))
    for h in hints:
        for a in items:
            if h.lower() in a.split('/')[-1].lower(): return unreal.load_asset(a)
    return unreal.load_asset(items[0]) if items else None


def wear(character, slot, item):
    key = character.internal_collection.try_add_item_from_wardrobe_item(slot, item)
    character.internal_collection.default_instance.try_add_slot_selection(unreal.MetaHumanPipelineSlotSelection(slot_name=slot, selected_item=key))
    log('%s: %s' % (slot, item.get_name()))
    return key


log('==== build %s %s' % (MID, SPEC))
path, name = '/Game/Mentors', 'MH_' + MID.capitalize()
character = unreal.load_asset('%s/%s.%s' % (path, name, name))
if character is None:   # start from Epic's preset so the face and skin are their realistic scan-based ones
    character = unreal.EditorAssetLibrary.duplicate_asset(PRESETS + SPEC['preset'], '%s/%s' % (path, name))
    log('duplicated preset %s -> %s' % (SPEC['preset'], character))

hair_item = step('find hair', lambda: find_item('/MetaHumanCharacter/Optional/Grooms/Bindings/Hair', SPEC['hair']))
outfit_item = step('find outfit', lambda: find_item('/MetaHumanCharacter/Optional/Clothing', SPEC['outfit']))
# hair: the preset's own groom is kept (adding a second Hair item doesn't replace the preset's selection)
if outfit_item: outfit_key = step('outfit', lambda: wear(character, 'Outfits', outfit_item))

mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
if not mh.try_add_object_to_edit(character): log('could not open for edit')
try:
    def body():
        cons = {str(c.name).lower().replace(' ', '_'): c for c in mh.get_body_constraints(character)}
        log('body constraints: ' + ', '.join(sorted(cons)))
        for k, v in (('height', SPEC['height']), ('chest', SPEC['chest']), ('waist', SPEC['waist'])):
            if k in cons: cons[k].is_active = True; cons[k].target_measurement = float(v)
        mh.set_body_constraints(character, list(cons.values())); mh.commit_body_state(character)
    step('body', body)

    def outfit_color():
        mh.assemble_for_preview(character=character)
        params = character.internal_collection.default_instance.get_instance_parameters(item_path=unreal.MetaHumanPaletteItemPath(item_key=outfit_key))
        log('outfit params: ' + ', '.join(str(p.name) for p in params))
        for p in params:
            if 'primarycolor' in str(p.name).lower(): p.set_color(value=unreal.LinearColor(*SPEC['color'], 1.0))
    if outfit_item: step('outfit colour', outfit_color)

    def rig():
        p = unreal.MetaHumanCharacterAutoRiggingRequestParams(); p.blocking = True; p.report_progress = False
        p.rig_type = unreal.MetaHumanRigType.JOINTS_AND_BLEND_SHAPES
        mh.request_auto_rigging(character, p)
    step('auto-rig (cloud)', rig)

    def textures():
        p = unreal.MetaHumanCharacterTextureRequestParams(); p.blocking = True; p.report_progress = False
        mh.request_texture_sources(character, p)
    step('textures (cloud)', textures)
    step('save', lambda: unreal.EditorAssetLibrary.save_loaded_asset(character))

    def export():
        os.makedirs(OUT, exist_ok=True)
        d = unreal.MetaHumanDCCExportParams(); d.external_path = OUT; d.bake_make_up = True; d.compress_in_zip_file = False; d.archive_name = MID
        unreal.MetaHumanCharacterExportBlueprintLibrary.export_dcc(character, d)
        n = unreal.MetaHumanDNAExportParams(); n.external_path = OUT + '/dna'; n.dna_head = True; n.dna_body = True
        unreal.MetaHumanCharacterExportBlueprintLibrary.export_dna(character, n)
        files = [os.path.join(r, f) for r, _, fs in os.walk(OUT) for f in fs]
        log('exported %d files, %.0f MB' % (len(files), sum(os.path.getsize(f) for f in files) / 1e6))
    step('export', export)

    def fbx():   # head (with the face blend shapes) + body as skeletal meshes, then FBX for Blender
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
            o = unreal.FbxExportOption(); o.export_morph_targets = True; o.ascii = False; o.level_of_detail = False; t.options = o
            ok = unreal.Exporter.run_asset_export_task(t)
            log('fbx %s: %s, %d morphs' % (obj.get_name(), ok, len(obj.get_editor_property('morph_targets') or [])))
    step('fbx', fbx)
finally:
    if mh.is_object_added_for_editing(character): mh.remove_object_to_edit(character)
log('==== done %s' % MID)
if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()
