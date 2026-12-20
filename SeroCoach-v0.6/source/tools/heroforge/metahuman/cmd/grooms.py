# mh_server command: the current mentor's grooms + groom colours from Saved/grooms_<mid>.json:
#   {"Hair": "WI_Hair_S_Updo", "Beard": "WI_Goatee_M_Pointed", "Mustache": "WI_Mustache_S_Full", "params": {"Hair": {"melanin": 0.6, ...}, "*": {...}}}
# A groom name of "" clears that slot. Prints every slot's parameters (before / after), then saves the character.
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
W = json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'grooms_%s.json' % MID)))
c = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); mh.is_object_added_for_editing(c) or mh.try_add_object_to_edit(c)
coll = mh.get_preview_collection(c); inst = coll.default_instance
DIRS = {'Hair': 'Hair', 'Beard': 'Beards', 'Mustache': 'Mustaches', 'Eyebrows': 'Eyebrows'}


def pval(p):
    for g in ('get_float', 'get_bool', 'get_color', 'get_int'):
        try: return round(getattr(p, g)(), 3) if g == 'get_float' else getattr(p, g)()
        except Exception: pass
    return '?'


for slot, d in DIRS.items():
    if slot not in W: continue
    if not W[slot]:
        try: inst.set_single_slot_selection(slot, unreal.MetaHumanPaletteItemKey()); print(slot, 'cleared')
        except Exception as e: print(slot, 'clear failed', e)
        continue
    item = unreal.load_asset('/MetaHumanCharacter/Optional/Grooms/Bindings/%s/%s.%s' % (d, W[slot], W[slot]))
    key = coll.try_add_item_from_wardrobe_item(slot, item); inst.set_single_slot_selection(slot, key); print(slot, '->', W[slot])
mh.on_edit_preview_collection(c); mh.assemble_for_preview(character=c)
P = W.get('params', {})
for dsel in inst.get_slot_selection_data():
    sel = dsel.selection; slot = str(sel.slot_name)
    if slot not in ('Hair', 'Eyebrows', 'Eyelashes', 'Beard', 'Mustache'): continue
    ps = inst.get_instance_parameters(item_path=unreal.MetaHumanPaletteItemPath(item_key=sel.selected_item))
    want = dict(P.get('*', {})); want.update(P.get(slot, {}))
    for p in ps:
        n = str(p.name).lower()
        if n in want:
            v = want[n]
            try: p.set_bool(value=v) if isinstance(v, bool) else p.set_float(value=float(v))
            except Exception as e: print('  ', slot, n, e)
    print(slot, [(str(p.name), pval(p)) for p in ps])
mh.on_edit_preview_collection(c); print('save', unreal.EditorAssetLibrary.save_loaded_asset(c)); refresh()
