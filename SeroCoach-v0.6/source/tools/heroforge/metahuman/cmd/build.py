# mh_server command: Cinematic build of NOVA in this session, with diagnostics: can_build, timing, and the built body's height
# (the body mesh bounding box) so a stale build is caught.
import time
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)   # never trust a shared global
B = UNP + '/Body/SKM_%s_BodyMesh' % NAME
def body_top():
    sk = unreal.load_asset(B); bb = sk.get_bounds() if sk else None
    return None if not bb else round(bb.origin.z + bb.box_extent.z, 1)
print('before: body top %s cm' % body_top())
print('can build', mh.can_build_meta_human(NOVA, True))
p = unreal.MetaHumanCharacterEditorBuildParameters(); p.pipeline_type = unreal.MetaHumanDefaultPipelineType.CINEMATIC
p.pipeline_quality = unreal.MetaHumanQualityLevel.HIGH; p.enable_wardrobe_item_validation = False
t0 = time.time()
try: mh.build_meta_human(character=NOVA, params=p)
except Exception as e: print('build raised', str(e)[:500])
unreal.EditorAssetLibrary.save_directory('/Game/Mentors/Unpacked', only_if_is_dirty=False, recursive=True)
print('built in %.0fs; after: body top %s cm' % (time.time() - t0, body_top()))

# wardrobe colours from creator_outfit.json (the build regenerates the material instances with Epic's defaults)
try: exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/creator_colors.py', encoding='utf-8').read(), globals())
except Exception as _e: print('creator_colors failed:', _e)
