# mh_server command: puts MetaHuman's own default garment (WI_DefaultGarment: T-shirt + shorts, resized to the body by the outfit
# pipeline) in NOVA's Outfits slot, in both the preview and the internal collection, logs its parameters, saves NOVA
item = unreal.load_asset('/MetaHumanCharacter/Optional/Clothing/WI_DefaultGarment.WI_DefaultGarment')
print('item', item)
for coll in (mh.get_preview_collection(NOVA), NOVA.internal_collection):
    inst = coll.default_instance
    try:
        key = coll.try_add_item_from_wardrobe_item('Outfits', item)
        inst.set_single_slot_selection('Outfits', key); print('outfit key', key)
    except Exception as ex: print('add', ex)
    for d in inst.get_slot_selection_data():
        sel = d.selection
        if str(sel.slot_name) != 'Outfits': continue
        try:
            ps = inst.get_instance_parameters(item_path=unreal.MetaHumanPaletteItemPath(item_key=sel.selected_item))
            print('params', [(str(p.name), str(p.type) if hasattr(p, 'type') else '') for p in ps])
        except Exception as ex: print('params', ex)
    print('slots', [str(d.selection.slot_name) for d in inst.get_slot_selection_data()])
mh.on_edit_preview_collection(NOVA)
print('save', unreal.EditorAssetLibrary.save_loaded_asset(NOVA))
