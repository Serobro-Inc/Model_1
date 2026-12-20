# mh_server command: deletes NOVA's built assets (/Game/Mentors/Unpacked/MH_<Cap>): the build reuses existing texture assets, so
# imported (painted) textures survived rebuilds and every repaint started from the previous paint. Run in a fresh session (no
# actors using them), then build.py regenerates everything from the character.
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
d = UNP
print('exists', unreal.EditorAssetLibrary.does_directory_exist(d))
print('deleted', unreal.EditorAssetLibrary.delete_directory(d))
print('exists after', unreal.EditorAssetLibrary.does_directory_exist(d))
