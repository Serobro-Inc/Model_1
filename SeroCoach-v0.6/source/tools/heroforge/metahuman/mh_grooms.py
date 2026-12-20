# Brow + lash grooms for the make-up look: full / dense filled brows in a defined taupe-brown, thick curled 3D lashes. Saves.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_grooms_%s.log' % MID)
PICK = {'Eyebrows': os.environ.get('SERO_BROWS', 'WI_Eyebrows_M_Full'), 'Eyelashes': os.environ.get('SERO_LASHES', 'WI_Eyelashes_L_ThickCurl')}
COLOR = {'Eyebrows': (0.58, 0.32), 'Eyelashes': (0.95, 0.1)}   # melanin, redness


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.is_object_added_for_editing(c): log('edit %s' % mh.try_add_object_to_edit(c))
    coll = mh.get_preview_collection(c); inst = coll.default_instance
    for slot, wi in PICK.items():
        item = unreal.load_asset('/MetaHumanCharacter/Optional/Grooms/Bindings/%s/%s.%s' % (slot, wi, wi))
        key = coll.try_add_item_from_wardrobe_item(slot, item); inst.set_single_slot_selection(slot, key); log('%s -> %s' % (slot, wi))
    mh.on_edit_preview_collection(c); mh.assemble_for_preview(character=c)
    for d in inst.get_slot_selection_data():
        slot = str(d.selection.slot_name)
        if slot not in COLOR: continue
        for p in inst.get_instance_parameters(item_path=unreal.MetaHumanPaletteItemPath(item_key=d.selection.selected_item)):
            n = str(p.name).lower()
            if n == 'melanin': p.set_float(value=COLOR[slot][0])
            elif n == 'redness': p.set_float(value=COLOR[slot][1])
        log('%s coloured' % slot)
    mh.on_edit_preview_collection(c)
    log('save %s' % unreal.EditorAssetLibrary.save_loaded_asset(c))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
