# Removes the MetaHuman default garment (Outfits slot) from a mentor so assemblies carry no T-shirt / shorts (her own outfit is
# imported separately, mh_dress.py). Saves. Log Saved/mh_no_outfit_<id>.log.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_no_outfit_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.is_object_added_for_editing(c): log('edit %s' % mh.try_add_object_to_edit(c))
    for coll in (mh.get_preview_collection(c), c.internal_collection):
        inst = coll.default_instance
        log('before %s' % [str(d.selection.slot_name) for d in inst.get_slot_selection_data()])
        done = False
        for fn in (lambda: inst.set_single_slot_selection('Outfits', unreal.MetaHumanPaletteItemKey()),
                   lambda: inst.try_remove_slot_selection(unreal.MetaHumanPipelineSlotSelection(slot_name='Outfits'))):
            try: fn(); done = True; break
            except Exception as e: log('  try: %s' % e)
        log('after %s (%s)' % ([str(d.selection.slot_name) for d in inst.get_slot_selection_data()], done))
    mh.on_edit_preview_collection(c)
    log('save %s' % unreal.EditorAssetLibrary.save_loaded_asset(c))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
