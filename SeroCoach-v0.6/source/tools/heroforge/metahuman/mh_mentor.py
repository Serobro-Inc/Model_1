# Builds one SEROBRO spec mentor (SEROBRO_Mentor_Appearance_Analysis rev 4) end to end in one editor session:
# preset -> body measurements -> hair -> eyes/skin -> outfit colours -> cloud rig + textures -> Optimized assembly -> export
# (FBX meshes incl. face blend shapes, baked textures, groom cards + atlases) to models/unreal/export/<id>/assembled.
# Runs from the project start-up hook (mh_run.ps1 -Script mh_mentor.py <id>); progress in Saved/mh_mentor_<id>.log.
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova')
SPECS = {
    'nova': dict(preset='Vivian', height=172, chest=96, waist=74, hip=100, shoulder=None, muscular=0.75,
                 hair='WI_Hair_S_UpdoBuns', iris=(0.36, 0.42, 0.22), top=(0.384, 0.435, 0.404), bottom=(0.286, 0.788, 0.773)),
}
S = SPECS[MID]
name = 'MH_' + MID.capitalize()
PATH = '/Game/Mentors/' + name
BUILD = '/Game/Mentors/Unpacked/' + name
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/assembled' % MID
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_mentor_%s.log' % MID)
GROOMS = '/MetaHumanCharacter/Optional/Grooms'


def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(msg) + '\n')


def step(label, fn):
    t0 = time.time()
    try:
        r = fn(); log('%s ok (%.0fs)' % (label, time.time() - t0)); return r
    except Exception:
        log('%s FAILED (%.0fs): %s' % (label, time.time() - t0, traceback.format_exc())); return None


def props(obj):
    return [n for n in dir(obj) if not n.startswith('_') and not callable(getattr(obj, n, None))]


st = {'stage': 0, 't': time.time(), 'busy': False, 'c': None, 'mh': None}


def s_open():
    c = unreal.load_asset('%s.%s' % (PATH, name))
    if c is None:
        c = unreal.EditorAssetLibrary.duplicate_asset('/MetaHumanCharacter/Optional/Presets/' + S['preset'], PATH)
        log('duplicated preset %s' % S['preset'])
    st['c'] = c
    unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).open_editor_for_assets([c])
    st['mh'] = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    log('opened %s, editing=%s' % (c, st['mh'].is_object_added_for_editing(c)))


def s_body():
    c, mh = st['c'], st['mh']
    cons = {str(x.name).lower().replace(' ', '_'): x for x in mh.get_body_constraints(c)}
    for k in ('height', 'chest', 'waist', 'hip', 'muscularity', 'across_shoulder'):
        x = cons.get(k)
        if x: log('  %s: %s' % (k, {p: getattr(x, p) for p in props(x)}))
    for k, v in (('height', S['height']), ('chest', S['chest']), ('waist', S['waist']), ('hip', S['hip'])):
        if k in cons: cons[k].is_active = True; cons[k].target_measurement = float(v)
    m = cons.get('muscularity')
    if m and S.get('muscular') is not None:
        lo, hi = getattr(m, 'min_measurement', 0.0), getattr(m, 'max_measurement', 1.0)
        m.is_active = True; m.target_measurement = float(lo + (hi - lo) * S['muscular'])
    mh.set_body_constraints(c, list(cons.values())); mh.commit_body_state(c)
    after = {str(x.name).lower(): round(x.current_measurement, 1) for x in mh.get_body_constraints(c) if hasattr(x, 'current_measurement')}
    log('  measured after: %s' % {k: after.get(k) for k in ('height', 'chest', 'waist', 'hip', 'muscularity')})


def s_hair():
    c = st['c']; inst = c.internal_collection.default_instance
    log('  instance methods: %s' % [n for n in dir(inst) if 'slot' in n.lower() or 'select' in n.lower()])
    sels = list(inst.get_editor_property('slot_selections')) if 'slot_selections' in props(inst) else []
    log('  selections before: %s' % [(str(s.slot_name), str(s.selected_item)) for s in sels])
    item = unreal.load_asset('%s/Bindings/Hair/%s.%s' % (GROOMS, S['hair'], S['hair']))
    key = c.internal_collection.try_add_item_from_wardrobe_item('Hair', item)
    new_sel = unreal.MetaHumanPipelineSlotSelection(slot_name='Hair', selected_item=key)
    if sels:   # replace the preset's own Hair selection
        keep = [s for s in sels if str(s.slot_name) != 'Hair'] + [new_sel]
        inst.set_editor_property('slot_selections', keep)
    else:
        for n in ('try_remove_slot_selection', 'remove_slot_selection'):
            if hasattr(inst, n):
                try: getattr(inst, n)(unreal.MetaHumanPipelineSlotSelection(slot_name='Hair'))
                except Exception as e: log('  %s: %s' % (n, e))
        inst.try_add_slot_selection(new_sel)
    sels = list(inst.get_editor_property('slot_selections')) if 'slot_selections' in props(inst) else []
    log('  selections after: %s' % [(str(s.slot_name), str(s.selected_item)) for s in sels])
    st['mh'].on_edit_preview_collection(c)


def s_eyes_skin():
    c, mh = st['c'], st['mh']
    log('  character props: %s' % [p for p in props(c) if any(k in p for k in ('eye', 'skin', 'makeup'))])
    try:
        e = c.get_editor_property('eyes_settings'); log('  eyes: %s' % props(e))
        for side in ('eye_left', 'eye_right'):
            if side in props(e):
                eye = getattr(e, side); log('  %s: %s' % (side, props(eye)))
                iris = getattr(eye, 'iris', None)
                if iris is not None:
                    log('  iris: %s' % {p: getattr(iris, p) for p in props(iris)})
                    for p in ('primary_color_u', 'iris_color'): pass
        # hazel-green: try colour fields on the iris struct
        for side in ('eye_left', 'eye_right'):
            iris = getattr(getattr(e, side), 'iris', None) if side in props(e) else None
            if iris is None: continue
            for p in props(iris):
                v = getattr(iris, p)
                if isinstance(v, unreal.LinearColor) and 'primary' in p: setattr(iris, p, unreal.LinearColor(*S['iris'], 1))
        mh.commit_eyes_settings(c, e)
    except Exception: log('  eyes failed: ' + traceback.format_exc())
    try:
        sk = c.get_editor_property('skin_settings')
        fr = sk.freckles; fr.density = 0.12; fr.strength = 0.25; sk.freckles = fr   # "a few very light freckles"
        mh.commit_skin_settings(c, sk); log('  skin: u=%.2f v=%.2f' % (sk.skin.u, sk.skin.v))
    except Exception: log('  skin failed: ' + traceback.format_exc())


def s_outfit():
    c, mh = st['c'], st['mh']
    mh.assemble_for_preview(character=c)
    inst = c.internal_collection.default_instance
    for s in (list(inst.get_editor_property('slot_selections')) if 'slot_selections' in props(inst) else []):
        if str(s.slot_name) != 'Outfits': continue
        ps = inst.get_instance_parameters(item_path=unreal.MetaHumanPaletteItemPath(item_key=s.selected_item))
        log('  outfit params: %s' % [str(p.name) for p in ps])
        for p in ps:
            n = str(p.name).lower()
            if 'primarycolor' in n and 'shirt' in n: p.set_color(value=unreal.LinearColor(*S['top'], 1))
            elif 'primarycolor' in n and ('short' in n or 'pant' in n): p.set_color(value=unreal.LinearColor(*S['bottom'], 1))


def s_cloud():
    c, mh = st['c'], st['mh']
    p = unreal.MetaHumanCharacterAutoRiggingRequestParams(); p.blocking = True; p.report_progress = False
    p.rig_type = unreal.MetaHumanRigType.JOINTS_AND_BLEND_SHAPES
    step('auto-rig (cloud)', lambda: mh.request_auto_rigging(c, p))
    t = unreal.MetaHumanCharacterTextureRequestParams(); t.blocking = True; t.report_progress = False
    step('textures (cloud)', lambda: mh.request_texture_sources(c, t))
    unreal.EditorAssetLibrary.save_loaded_asset(c)


def s_assemble():
    c, mh = st['c'], st['mh']
    b = unreal.MetaHumanCharacterEditorBuildParameters()
    b.pipeline_type = unreal.MetaHumanDefaultPipelineType.OPTIMIZED; b.pipeline_quality = unreal.MetaHumanQualityLevel.HIGH
    b.enable_wardrobe_item_validation = False
    try: mh.build_meta_human(character=c, params=b)
    except Exception as e: log('  build raised (Control Rig copy warnings are harmless): %s' % str(e)[:200])
    unreal.EditorAssetLibrary.save_directory(BUILD, only_if_is_dirty=False, recursive=True)


def export_task(obj, path, exporter=None, fbx=False):
    t = unreal.AssetExportTask(); t.object = obj; t.filename = path; t.automated = True; t.prompt = False; t.replace_identical = True
    if exporter: t.exporter = exporter
    if fbx:
        o = unreal.FbxExportOption(); o.export_morph_targets = True; o.level_of_detail = False; o.collision = False; t.options = o
    return unreal.Exporter.run_asset_export_task(t)


def s_export():
    os.makedirs(OUT, exist_ok=True); n = {}; grooms = set()
    for a in unreal.EditorAssetLibrary.list_assets(BUILD, recursive=True):
        obj = unreal.load_asset(a); rel = a.split(name + '/', 1)[1].rsplit('.', 1)[0]
        if isinstance(obj, unreal.Texture2D): ok = export_task(obj, '%s/%s.tga' % (OUT, rel)); k = 'tga'
        elif isinstance(obj, unreal.SkeletalMesh): ok = export_task(obj, '%s/%s.fbx' % (OUT, rel), unreal.SkeletalMeshExporterFBX(), True); k = 'skm'
        elif isinstance(obj, unreal.StaticMesh) and 'LOD0' in rel:
            ok = export_task(obj, '%s/%s.fbx' % (OUT, rel), unreal.StaticMeshExporterFBX(), True); k = 'cards'
            grooms.add(rel.split('/')[-1].split('_Card')[0])
        else: continue
        n[k] = n.get(k, 0) + bool(ok)
    for a in unreal.EditorAssetLibrary.list_assets(GROOMS + '/GroomAssets', recursive=True):
        base = a.rsplit('/', 1)[1].split('.')[0]
        if base.endswith('_CardsAtlas_Attribute') and base.replace('_CardsAtlas_Attribute', '') in grooms:
            export_task(unreal.load_asset(a), '%s/Grooms/Textures/%s.tga' % (OUT, base)); n['atlas'] = n.get('atlas', 0) + 1
    log('  exported %s, grooms %s' % (n, sorted(grooms)))


STAGES = [(20, 'open', s_open), (40, 'body', s_body), (5, 'hair', s_hair), (5, 'eyes+skin', s_eyes_skin), (10, 'outfit', s_outfit),
          (5, 'save', lambda: unreal.EditorAssetLibrary.save_loaded_asset(st['c'])), (5, 'cloud', s_cloud),
          (150, 'assemble', s_assemble), (5, 'export', s_export)]
handle = None


def tick(dt):   # re-entrant (editor work pumps Slate ticks): 'busy' keeps nested calls out
    global handle
    if st['busy']: return
    i = st['stage']
    if i >= len(STAGES):
        unreal.unregister_slate_post_tick_callback(handle); log('==== done')
        if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()
        return
    wait, label, fn = STAGES[i]
    if time.time() - st['t'] < wait: return
    st['busy'] = True
    if i == 0: log('==== %s %s' % (MID, S))
    step(label, fn)
    st['stage'] += 1; st['t'] = time.time(); st['busy'] = False


handle = unreal.register_slate_post_tick_callback(tick)
