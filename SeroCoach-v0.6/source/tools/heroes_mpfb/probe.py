"""Runs inside Blender: create a default MPFB human with the mixamo rig, print the names the build needs."""
import bpy
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.assetservice import AssetService
from bl_ext.user_default.mpfb.services.faceservice import FaceService

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
AssetService.update_all_asset_lists()
print('PACKS', AssetService.get_pack_names())
for sub, kind in (('skins', 'mhmat'), ('hair', 'mhclo'), ('clothes', 'mhclo'), ('eyebrows', 'mhclo'), ('eyelashes', 'mhclo'), ('eyes', 'mhclo'), ('teeth', 'mhclo'), ('tongue', 'mhclo')):
    try:
        lst = AssetService.get_asset_list(sub, kind); print('ASSETS', sub, len(lst), sorted(lst.keys())[:60])
    except Exception as e:
        print('ASSETS', sub, 'ERR', e)
bm = HumanService.create_human()
print('BASEMESH', bm.name, len(bm.data.vertices), 'mods', [(m.name, m.type) for m in bm.modifiers])
print('VGROUPS helpers', [g.name for g in bm.vertex_groups if 'helper' in g.name.lower()][:20])
print('FACEUNITS installed', FaceService.is_faceunits01_installed())
rig = HumanService.add_builtin_rig(bm, 'mixamo')
print('RIG', rig.name, len(rig.data.bones), [b.name for b in rig.data.bones][:80])
