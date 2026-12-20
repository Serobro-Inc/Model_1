# mh_server command: minimal globals (mh, eas, NOVA) without the portrait stage (a live preview actor crashes the build)
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
NOVA = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); CHAR = NOVA   # NOVA = the current mentor's character (name kept: other commands use it)
print('edit', mh.is_object_added_for_editing(NOVA) or mh.try_add_object_to_edit(NOVA))
if 'refresh' not in globals():
    def refresh(): pass
