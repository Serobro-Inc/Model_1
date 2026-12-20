# mh_server command: cloud texture sources for the current mentor (blocking, ~2 min; the Cinematic build needs them), with every
# MetaHuman preview actor removed first (a live preview actor crashes / blocks the build); saves the character
import time
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
for a in eas.get_all_level_actors():
    if 'MetaHuman' in a.get_class().get_name(): eas.destroy_actor(a)
ACTOR = None
c = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); mh.is_object_added_for_editing(c) or mh.try_add_object_to_edit(c)
t = unreal.MetaHumanCharacterTextureRequestParams(); t.blocking = True; t.report_progress = False
t0 = time.time(); mh.request_texture_sources(c, t); print('textures %.0fs' % (time.time() - t0))
print('save', unreal.EditorAssetLibrary.save_loaded_asset(c), 'can build', mh.can_build_meta_human(c, True))
