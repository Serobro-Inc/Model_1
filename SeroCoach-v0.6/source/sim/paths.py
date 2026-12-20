"""Where the offline dependencies live (three.js, MediaPipe models, avatars, fNIRS datasets).

Search order: env SERO_DEPS_ROOT, then a `deps` folder next to the project (packaged layout:
  <pkg>/source/sim/paths.py and <pkg>/deps/...), then `../deps`, then the dev default C:\\Temp\\serocoach_deps.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def deps_root():
    env = os.environ.get('SERO_DEPS_ROOT')
    cands = ([env] if env else []) + [
        os.path.normpath(os.path.join(HERE, '..', '..', 'deps')),   # packaged: <pkg>/source/sim -> <pkg>/deps
        os.path.normpath(os.path.join(HERE, '..', 'deps')),         # project-local deps
        r'C:\Temp\serocoach_deps',                                   # dev machine
    ]
    for c in cands:
        if c and os.path.isdir(os.path.join(c, 'web')):
            return c
    return cands[-1]


ROOT = deps_root()


def dep(*parts):
    return os.path.join(ROOT, *parts)
