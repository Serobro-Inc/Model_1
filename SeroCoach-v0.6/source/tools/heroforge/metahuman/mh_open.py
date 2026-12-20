# Opens a mentor in the MetaHuman Creator editor (for looking at it); stays open. Run via the SERO_SCRIPT start-up hook.
# SERO_MENTOR=scratch creates/opens an empty unrigged character, whose Presets panel can browse Epic's preset faces.
import os, time, unreal
MID = os.environ.get('SERO_MENTOR', 'titan'); name = 'MH_' + MID.capitalize()
t0 = time.time(); done = False


def tick(dt):
    global done
    if done or time.time() - t0 < 20: return
    done = True
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    if c is None:
        c = unreal.AssetToolsHelpers.get_asset_tools().create_asset(asset_name=name, package_path='/Game/Mentors',
            asset_class=unreal.MetaHumanCharacter, factory=unreal.new_object(type=unreal.MetaHumanCharacterFactoryNew))
    unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).open_editor_for_assets([c])


h = unreal.register_slate_post_tick_callback(tick)
