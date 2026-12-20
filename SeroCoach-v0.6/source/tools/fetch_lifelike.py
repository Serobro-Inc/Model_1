# Fetch three.js (the version TalkingHead targets) + the add-ons it imports, for the lifelike avatar renderer.
import os, re, shutil, urllib.request, json, ssl
try:
    import truststore; truststore.inject_into_ssl()          # corporate TLS inspection: use the Windows trust store
except Exception: pass
W = r'C:\Temp\serocoach_deps\web'
def get(url, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'serocoach'}), timeout=120) as r, open(dst, 'wb') as f: shutil.copyfileobj(r, f)
meta = json.loads(urllib.request.urlopen('https://registry.npmjs.org/three', timeout=60).read())
want = '0.186'
ver = sorted([v for v in meta['versions'] if v.startswith(want + '.')], key=lambda v: [int(x) for x in v.split('.')])[-1]
print('three', ver)
base = 'https://cdn.jsdelivr.net/npm/three@%s/' % ver
D = os.path.join(W, 'three-%s' % ver)
for f in ['build/three.module.min.js', 'build/three.core.min.js', 'build/three.module.js', 'build/three.core.js']:
    try: get(base + f, os.path.join(D, *f.split('/'))); print('ok', f)
    except Exception as e: print('skip', f, e)
todo = ['controls/OrbitControls.js', 'environments/RoomEnvironment.js', 'libs/meshopt_decoder.module.js', 'libs/stats.module.js',
        'loaders/DRACOLoader.js', 'loaders/FBXLoader.js', 'loaders/GLTFLoader.js']
done = set()
while todo:                                                    # follow relative imports inside the add-ons
    f = todo.pop();
    if f in done: continue
    done.add(f); dst = os.path.join(D, 'addons', *f.split('/'))
    get(base + 'examples/jsm/' + f, dst)
    for m in re.findall(r"from\s+['\"](\.[^'\"]+)['\"]", open(dst, encoding='utf-8').read()):
        todo.append(os.path.normpath(os.path.join(os.path.dirname(f), m)).replace('\\', '/'))
print('addons', len(done), sorted(done))
