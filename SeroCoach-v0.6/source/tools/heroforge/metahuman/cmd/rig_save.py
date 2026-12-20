# mh_server command: final rig for the current face + body (cloud auto-rig, joints + blend shapes, blocking ~5 min) and save NOVA
import time
p = unreal.MetaHumanCharacterAutoRiggingRequestParams(); p.blocking = True; p.report_progress = False
p.rig_type = unreal.MetaHumanRigType.JOINTS_AND_BLEND_SHAPES
t0 = time.time(); mh.request_auto_rigging(NOVA, p); print('re-rig done %.0fs' % (time.time() - t0))
print('save', unreal.EditorAssetLibrary.save_loaded_asset(NOVA))
