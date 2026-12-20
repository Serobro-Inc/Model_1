# Build the Sero Coach hand-off package: <out>\Sero Coach v<ver>\ (folder) + Sero_Coach_v<ver>_FULL.zip
#   source\   git-tracked project files (no personal sim/data, no build dirs, no API key)
#   apk\      the debug APK for a test install on a phone/glasses
#   deps\     the portable offline toolchain + models (JDK 17, Android SDK 35, Gradle 8.10.2, three.js, MediaPipe/tesseract + models)
#   START HERE.txt
# Usage: python make_package.py <version> <out_dir> [--zip-only] [--models DIR ...] [--books DIR]
#   --models: add these .litertlm on-device AI models as models\*.litertlm (personal copy: Gemma terms / Qwen licence)
#   --books:  add an imported reference library (sim/data/knowledge) as source\sim\data\knowledge (personal copy only)
import os, re, sys, shutil, subprocess, zipfile
ver, out = sys.argv[1], sys.argv[2]
ZIP_ONLY = '--zip-only' in sys.argv           # low disk: build only the zip, no unpacked folder next to it
KEY = re.compile(rb'sk-ant-[A-Za-z0-9_\-]{20,}')   # a real key, not just the prefix
ROOT = r'C:\Temp\serocoach'; DEPS = r'C:\Temp\serocoach_deps'
PKG = os.path.join(out, 'Sero Coach v' + ver); L = lambda p: '\\\\?\\' + os.path.abspath(p)
os.makedirs(L(out), exist_ok=True)
if not ZIP_ONLY: os.makedirs(L(PKG), exist_ok=True)
items = []                                                      # (zip name, disk path)
for f in subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines():
    assert not f.startswith('sim/data/'), f
    items.append(('source/' + f, os.path.join(ROOT, *f.split('/'))))
for flav, name in (('air3', 'INMO-Air3'), ('phone', 'Phone')):
    apk = os.path.join(ROOT, 'android', 'app', 'build', 'outputs', 'apk', flav, 'debug', 'app-%s-debug.apk' % flav)
    if os.path.isfile(apk):
        items.append(('apk/SeroCoach-v%s-%s.apk' % (ver, name), apk))
assert any(a.startswith('apk/') for a, _ in items), 'no APK built'
SKIP_DIRS = {'_downloads', '_ct', 'gradle-home', 'gradle-9.8.2', '.temp', '_uitest_data', '_qa_data', '_lan_data', '_eval_data'}   # caches + the unused Gradle 9
for dp, dn, fn in os.walk(DEPS):
    dn[:] = [d for d in dn if d not in SKIP_DIRS]
    for f in fn:
        if f.endswith(('.part', '.log', '.tgz')): continue
        p = os.path.join(dp, f); items.append(('deps/' + os.path.relpath(p, DEPS).replace('\\', '/'), p))
items.append(('START HERE.txt', os.path.join(ROOT, 'START_HERE.txt')))
def _arg_list(flag):
    out_, i = [], 0
    while i < len(sys.argv):
        if sys.argv[i] == flag and i + 1 < len(sys.argv): out_.append(sys.argv[i + 1]); i += 2
        else: i += 1
    return out_
MODELS = []
for d in _arg_list('--models'):                                 # files or folders; same file name only once
    cands = [d] if os.path.isfile(d) else [os.path.join(d, f) for f in os.listdir(d)]
    for m in cands:
        if m.endswith('.litertlm') and os.path.basename(m) not in [os.path.basename(x) for x in MODELS]:
            with open(m, 'rb') as fh: assert fh.read(8) == b'LITERTLM', m
            MODELS.append(m); items.append(('models/' + os.path.basename(m), m))
BOOKS = _arg_list('--books')
for kd in BOOKS:
    for dp, dn, fn in os.walk(kd):
        for f in fn:
            if f in ('meta.json', 'chunks.jsonl'):
                p = os.path.join(dp, f); items.append(('source/sim/data/knowledge/' + os.path.relpath(p, kd).replace(os.sep, '/'), p))
for bat in ('Start Sero Coach.bat', 'Start Sero Hub for Glasses.bat', 'Add a Book.bat', 'Install on Glasses (free offline AI).bat'):   # one-click launchers at the top level
    items.append((bat, os.path.join(ROOT, bat)))
print('files', len(items), '| MB %.0f' % (sum(os.path.getsize(L(p)) for _, p in items) / 1e6), flush=True)
z = os.path.join(out, 'Sero_Coach_v%s_FULL.zip' % ver)
STORE = ('.apk', '.jar', '.zip', '.tflite', '.task', '.wasm', '.png', '.jpg', '.gz', '.so', '.dll', '.exe', '.litertlm')   # already compressed
with zipfile.ZipFile(L(z + '.tmp'), 'w', zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=6) as zf:
    for i, (a, p) in enumerate(items):
        zf.write(L(p), 'Sero Coach v%s/%s' % (ver, a), compress_type=zipfile.ZIP_STORED if p.lower().endswith(STORE) else zipfile.ZIP_DEFLATED)
        if i % 2000 == 0: print('  zip', i, '/', len(items), flush=True)
with zipfile.ZipFile(L(z + '.tmp')) as zf:
    bad = zf.testzip(); names = zf.namelist()
assert bad is None, bad
assert not any('/sim/data/' in n and '/sim/data/knowledge/' not in n for n in names)   # no personal data except books asked for
assert BOOKS or not any('/sim/data/knowledge/' in n for n in names)
with zipfile.ZipFile(L(z + '.tmp')) as zf:            # no API key anywhere in the text files
    for n in names:
        if n.endswith(('.py', '.js', '.json', '.md', '.txt', '.kts', '.properties', '.xml', '.kt', '.html', '.sh', '.ini')) and '/deps/' not in n:
            assert not KEY.search(zf.read(n)), 'API key in ' + n
with zipfile.ZipFile(L(z + '.tmp')) as zf:            # every model complete (byte size matches the source file)
    for m in MODELS:
        assert zf.getinfo('Sero Coach v%s/models/%s' % (ver, os.path.basename(m))).file_size == os.path.getsize(L(m)), m
os.replace(L(z + '.tmp'), L(z)); print('ZIP OK', z, '%.0f MB' % (os.path.getsize(L(z)) / 1e6), '| entries', len(names), flush=True)
if ZIP_ONLY: sys.exit(0)
for a, p in items:                                               # the unpacked folder next to the zip
    t = os.path.join(PKG, *a.split('/')); os.makedirs(L(os.path.dirname(t)), exist_ok=True); shutil.copy2(L(p), L(t))
print('FOLDER OK', PKG)
