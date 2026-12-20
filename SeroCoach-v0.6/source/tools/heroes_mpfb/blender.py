"""Run the project's portable Blender (models/blender/blender-4.5.9-windows-x64) headless.

    python blender.py setup                 # portable config + MPFB 2 extension + MakeHuman CC0 system assets
    python blender.py run script.py [args]  # blender --background --python script.py -- args"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
BDIR = os.path.join(PKG, 'models', 'blender')
BLENDER = os.path.join(BDIR, 'blender-4.5.9-windows-x64', 'blender.exe')


def blender(args, timeout=3600):
    p = subprocess.run([BLENDER] + args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)
    out = (p.stdout or '') + (p.stderr or '')
    print('\n'.join(l for l in out.splitlines() if l.strip() and not l.startswith(('Read prefs', 'Blender quit')))[-200000:])
    return p.returncode


def setup():
    os.makedirs(os.path.join(os.path.dirname(BLENDER), 'portable'), exist_ok=True)   # keep config / extensions inside the project
    rc = blender(['--command', 'extension', 'install-file', '-r', 'user_default', '-e', os.path.join(BDIR, 'mpfb-v2.0.18.zip')], 900)
    print('mpfb install rc', rc)
    rc = blender(['--background', '--python-expr',
                  'import bpy; bpy.ops.preferences.addon_enable(module="bl_ext.user_default.mpfb"); bpy.ops.wm.save_userpref(); '
                  'from bl_ext.user_default.mpfb.services.locationservice import LocationService as L; print("MPFB user data:", L.get_user_data())'], 900)
    print('enable rc', rc)


if __name__ == '__main__':
    if sys.argv[1] == 'setup':
        setup()
    elif sys.argv[1] == 'run':
        sys.exit(blender(['--background', '--python', sys.argv[2], '--'] + sys.argv[3:]))
