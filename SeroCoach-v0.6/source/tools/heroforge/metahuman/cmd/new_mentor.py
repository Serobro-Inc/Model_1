# mh_server command: (re)creates the current mentor's character from a Creator preset (Saved/preset.txt, e.g. Bo): duplicates
# /MetaHumanCharacter/Optional/Presets/<preset> to /Game/Mentors/MH_<Cap> (an existing one is deleted first) and opens it for editing.
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); eal = unreal.EditorAssetLibrary
pre = open('C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/SeroMentors/Saved/preset.txt', encoding='utf-8-sig').read().split()[0]
old = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME))
if old:
    if mh.is_object_added_for_editing(old): mh.remove_object_to_edit(old)
    unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).close_all_editors_for_asset(old); del old
    print('deleted old', eal.delete_asset(CHAR_PATH))
c = eal.duplicate_asset('/MetaHumanCharacter/Optional/Presets/' + pre, CHAR_PATH); eal.save_loaded_asset(c)
print('created', NAME, 'from', pre, 'edit', mh.try_add_object_to_edit(c))
