# Start-up hook: keeps the editor open as a script server. Every 2 s it looks for Saved/cmd/*.py; each file is executed once (in
# name order, on the editor tick, globals shared between commands so state can persist) and renamed to .ran; whatever it prints and
# any traceback go to <name>.out, then <name>.done is written. A command may set DEFER = seconds to wait before the next command
# runs (shader compiles, cloud jobs). quit.py (or a command calling unreal.SystemLibrary.quit_editor()) ends the session.
import os, io, sys, time, glob, traceback, contextlib
import unreal
CMD = os.path.join(unreal.Paths.project_saved_dir(), 'cmd'); os.makedirs(CMD, exist_ok=True)
G = {'__name__': 'mh_cmd', 'unreal': unreal}
st = {'t': 0.0, 'busy': False, 'wait_until': 0.0}


def tick(dt):
    now = time.time()
    if st['busy'] or now - st['t'] < 2.0 or now < st['wait_until']: return
    st['t'] = now
    files = sorted(glob.glob(os.path.join(CMD, '*.py')))
    if not files: return
    f = files[0]; base = f[:-3]; st['busy'] = True
    buf = io.StringIO(); G['DEFER'] = 0
    try:
        src = open(f, encoding='utf-8').read(); os.replace(f, base + '.ran')
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            exec(compile(src, f, 'exec'), G)
    except Exception:
        buf.write('FAILED ' + traceback.format_exc())
    with open(base + '.out', 'w', encoding='utf-8') as o: o.write(buf.getvalue())
    open(base + '.done', 'w').close()
    st['wait_until'] = time.time() + float(G.get('DEFER') or 0); st['busy'] = False


unreal.register_slate_post_tick_callback(tick)
