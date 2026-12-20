# Smoke test for the MetaHuman Creator Python API (UE 5.8): create a character, request the cloud textures and the
# auto-rig, and write what worked to Saved/mh_smoke.log. Run inside the editor:
#   UnrealEditor-Cmd.exe SeroMentors.uproject -ExecutePythonScript=<this file> -unattended -nosplash -stdout
import os, time, traceback
import unreal

LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_smoke.log')

def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + msg + '\n')
    unreal.log('[mh_smoke] ' + msg)

log('start')
path, name = '/Game/Mentors', 'SmokeTest'
character = unreal.load_asset(f'{path}/{name}.{name}')
if character is None:
    character = unreal.AssetToolsHelpers.get_asset_tools().create_asset(asset_name=name, package_path=path,
        asset_class=unreal.MetaHumanCharacter, factory=unreal.new_object(type=unreal.MetaHumanCharacterFactoryNew))
log('character: %s' % character)

mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
if not mh.try_add_object_to_edit(character): log('could not open for edit')
try:
    for step in ('textures', 'rig'):
        t0 = time.time()
        try:
            if step == 'textures':
                p = unreal.MetaHumanCharacterTextureRequestParams(); p.blocking = True; p.report_progress = False
                mh.request_texture_sources(character, p)
            else:
                p = unreal.MetaHumanCharacterAutoRiggingRequestParams(); p.blocking = True; p.report_progress = False
                p.rig_type = unreal.MetaHumanRigType.JOINTS_AND_BLEND_SHAPES
                mh.request_auto_rigging(character, p)
            log('%s: returned after %.0fs' % (step, time.time() - t0))
        except Exception:
            log('%s FAILED: %s' % (step, traceback.format_exc()))
    unreal.EditorAssetLibrary.save_loaded_asset(character)
    log('saved')
finally:
    if mh.is_object_added_for_editing(character): mh.remove_object_to_edit(character)
log('done')
