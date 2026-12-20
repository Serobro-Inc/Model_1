# Sets a mentor's hair groom (the preset's own Hair selection is replaced via set_single_slot_selection) and saves the character.
# env SERO_MENTOR=<id>, SERO_HAIR=<wardrobe item, e.g. WI_Hair_S_UpdoBuns>. Runs from the start-up hook (mh_run.ps1 -Script mh_hair.py).
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); HAIR = os.environ.get('SERO_HAIR', 'WI_Hair_S_UpdoBuns')
name = 'MH_' + MID.capitalize()
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_hair_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def run():
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    coll = c.internal_collection; inst = coll.default_instance
    log('slot data before: %s' % inst.get_slot_selection_data())
    item = unreal.load_asset('/MetaHumanCharacter/Optional/Grooms/Bindings/Hair/%s.%s' % (HAIR, HAIR))
    key = coll.try_add_item_from_wardrobe_item('Hair', item)
    log('key %s, set: %s' % (key, inst.set_single_slot_selection('Hair', key)))
    log('slot data after: %s' % inst.get_slot_selection_data())
    log('save %s' % unreal.EditorAssetLibrary.save_loaded_asset(c))


t0 = time.time(); st = {'done': False}; handle = None


def tick(dt):
    global handle
    if st['done'] or time.time() - t0 < 20: return
    st['done'] = True; unreal.unregister_slate_post_tick_callback(handle)
    try: run()
    except Exception: log('FAILED ' + traceback.format_exc())
    log('==== done')
    if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
