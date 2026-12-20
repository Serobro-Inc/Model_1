# mh_server command: switch to an empty transient level. Run before re-parenting skin materials (cmd/neckmask_mat.py): with a mentor's
# BP on screen its dynamic face material instances still render and the swap asserted (UniformExpressionCache) and crashed the editor
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).new_level('/Temp/L_Empty'); print('empty level')
