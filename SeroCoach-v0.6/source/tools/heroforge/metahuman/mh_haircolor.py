# Look tweaks for a mentor in the open MetaHuman Creator editor, then save: hair groom (Saved/next_hair.txt), hair + brow colour
# through the PREVIEW collection's groom parameters (Melanin = darkness, Redness = warmth, highlights), and whiter teeth (head model).
# env/defaults: SERO_MENTOR=nova, SERO_MELANIN=0.12, SERO_REDNESS=0.28 (golden blonde); log Saved/mh_haircolor_<id>.log (lists every
# parameter it sees, so names can be checked).
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
MEL = float(os.environ.get('SERO_MELANIN', '0.30')); RED = float(os.environ.get('SERO_REDNESS', '0.42'))
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_haircolor_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def pval(p):
    for g in ('get_float', 'get_bool', 'get_color', 'get_int'):
        try: return getattr(p, g)()
        except Exception: pass
    return '?'


try:
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.is_object_added_for_editing(c): log('edit %s' % mh.try_add_object_to_edit(c))
    coll = mh.get_preview_collection(c); inst = coll.default_instance
    hp = os.path.join(unreal.Paths.project_saved_dir(), 'next_hair.txt')
    HAIR = os.environ.get('SERO_HAIR') or (open(hp).read().strip() if os.path.exists(hp) else '')
    if HAIR:
        item = unreal.load_asset('/MetaHumanCharacter/Optional/Grooms/Bindings/Hair/%s.%s' % (HAIR, HAIR))
        key = coll.try_add_item_from_wardrobe_item('Hair', item)
        inst.set_single_slot_selection('Hair', key); log('hair -> %s' % HAIR)
    mh.on_edit_preview_collection(c)
    mh.assemble_for_preview(character=c)
    for d in inst.get_slot_selection_data():
        sel = d.selection; slot = str(sel.slot_name)
        if slot not in ('Hair', 'Eyebrows', 'Eyelashes', 'Beard', 'Mustache'): continue
        ps = inst.get_instance_parameters(item_path=unreal.MetaHumanPaletteItemPath(item_key=sel.selected_item))
        log('%s params: %s' % (slot, [(str(p.name), pval(p)) for p in ps]))
        for p in ps:
            n = str(p.name).lower()
            try:
                if n == 'melanin': p.set_float(value=MEL if slot == 'Hair' else MEL + 0.15)
                elif n == 'redness': p.set_float(value=RED)
                elif slot == 'Hair' and n == 'buseHighlights'.lower(): p.set_bool(value=True)
                elif slot == 'Hair' and n == 'highlightsu': p.set_float(value=0.2)     # highlight tone: light honey blonde
                elif slot == 'Hair' and n == 'highlightsv': p.set_float(value=0.35)
                elif slot == 'Hair' and n == 'highlightsintensity': p.set_float(value=0.5)
                elif slot == 'Hair' and n == 'highlightsvariation': p.set_float(value=0.5)
                elif slot == 'Hair' and n == 'highlightsblending': p.set_float(value=0.45)
            except Exception as e: log('  %s: %s' % (p.name, e))
        log('%s after: %s' % (slot, [(str(p.name), pval(p)) for p in ps]))
    # whiter teeth: head model settings (teeth colour / variation / plaque fields, whatever this version exposes)
    try:
        hm = c.get_editor_property('head_model_settings'); t = hm.teeth
        log('teeth before: %s' % {k: getattr(t, k) for k in dir(t) if not k.startswith('_') and not callable(getattr(t, k))})
        t.variation = 0.0; t.plaque_amount = 0.0                       # no yellow variation or plaque
        t.teeth_color = unreal.LinearColor(1.35, 1.35, 1.33, 1.0)      # brighter than neutral white tint
        hm.teeth = t; mh.commit_head_model_settings(c, hm)
        log('teeth after: %s' % {k: getattr(t, k) for k in dir(t) if not k.startswith('_') and not callable(getattr(t, k))})
    except Exception: log('teeth: ' + traceback.format_exc())
    mh.on_edit_preview_collection(c)
    log('save %s' % unreal.EditorAssetLibrary.save_loaded_asset(c))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
