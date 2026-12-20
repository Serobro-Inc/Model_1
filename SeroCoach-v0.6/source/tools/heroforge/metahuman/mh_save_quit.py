# Run in the open editor (py console): saves every dirty package and map, then quits the editor. Log Saved/mh_save_quit.log.
import os, time, traceback
import unreal
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_save_quit.log')
try:
    ok = unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + 'saved %s\n' % ok)
except Exception:
    with open(LOG, 'a', encoding='utf-8') as f: f.write('FAILED ' + traceback.format_exc())
unreal.SystemLibrary.quit_editor()
