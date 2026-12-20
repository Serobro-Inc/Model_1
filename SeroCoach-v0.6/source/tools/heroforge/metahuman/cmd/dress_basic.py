# mh_server command: dress2.py for a mentor without NOVA's painted make-up / body maps / collar tuck (KADE...): imports the mentor's own
# outfit FBX (<id>_sportswear.fbx: mh_robe.py / mh_shoes.py) with its fabric materials (creating instances for new slots), then builds the
# same lit stage level (LOOK_LEVEL) with the assembled blueprint + outfit and defines snap() / eye() / wear() like dress2
import os
os.environ['SERO_SKIP_TEX'] = '1'
# a fresh build leaves BP_MH_<Cap> unsaved: a level saved with an instance of an unsaved class loses that actor (lookinit then finds no BP)
print('saved dirty', unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True))
# dress2 deletes + recreates LOOK_LEVEL: with that level open the delete fails and the new blueprint actor never reaches the saved
# file (lookinit then finds no BP). Leave it first.
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).new_level('/Temp/L_DressTmp')
_H = 'C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/'
_src = open(_H + 'cmd/dress2.py', encoding='utf-8').read().replace('\r', '')
_a = _src.index("for a in ('T_Head_BC', 'T_Head_LOD2_BC')"); _b = _src.index("les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)")
_head = ("if os.path.exists(ROOT + 'makeup/head_bc.png'):   # the build bakes LOD0 T_Head_BC as a grey placeholder: the coloured head map (LOD2 BC / mh_skin_paint)\n"
         "    for a in ('T_Head_BC', 'T_Head_LOD2_BC'): G2['import_keep'](ROOT + 'makeup/head_bc.png', UNP + '/Face/Baked', a)\n")
_src = _src[:_a] + _head + "if not CREATOR_OUTFIT:\n    exec(open(HERE + 'mh_outfit_mats.py', encoding='utf-8').read(), {'__name__': 'mats'})   # instances for the new slots + assign\n" \
       "    print(open(os.path.join(unreal.Paths.project_saved_dir(), 'mh_outfit_mats_%s.log' % MID)).read()[-600:])\n\n" + _src[_b:]
exec(_src, globals())
