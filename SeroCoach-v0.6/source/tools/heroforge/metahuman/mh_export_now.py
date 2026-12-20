# Export for a mentor that is already open (and showing textured) in the MetaHuman Creator editor. Run from the editor console:
#   py "C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/mh_export_now.py"
import os, time, traceback, unreal
MID = os.environ.get('SERO_MENTOR', 'titan')
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/' + MID
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_export_now_%s.log' % MID)
log = lambda m: open(LOG, 'a', encoding='utf-8').write(time.strftime('%H:%M:%S ') + m + '\n')
name = 'MH_' + MID.capitalize()
c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
try:
    d = unreal.MetaHumanDCCExportParams(); d.external_path = OUT + '_v2'; d.bake_make_up = True; d.compress_in_zip_file = False; d.archive_name = MID
    unreal.MetaHumanCharacterExportBlueprintLibrary.export_dcc(c, d)
    log('dcc exported to ' + OUT + '_v2')
except Exception:
    log('FAILED ' + traceback.format_exc())
