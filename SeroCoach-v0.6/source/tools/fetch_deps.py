# Download a portable, offline Android toolchain for Sero Coach into C:\Temp\serocoach_deps (nothing is installed system-wide).
#   jdk17\  (Temurin, zip)   cmdline-tools\  gradle\   android-sdk\ (platform 35, build-tools 35.0.0, platform-tools)
#   web\three.module.min.js (+ GLTFLoader etc.) for the simulator and the Android WebView mascot
import os, sys, json, re, zipfile, shutil, subprocess, urllib.request
D = r'C:\Temp\serocoach_deps'; os.makedirs(D, exist_ok=True)
def get(url, dst):
    if os.path.exists(dst) and os.path.getsize(dst) > 1000: print('have', os.path.basename(dst)); return dst
    print('download', url, flush=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'serocoach-fetch'})
    with urllib.request.urlopen(req, timeout=120) as r, open(dst + '.part', 'wb') as f: shutil.copyfileobj(r, f, 1 << 20)
    os.replace(dst + '.part', dst); print('  ok', round(os.path.getsize(dst) / 1e6), 'MB', flush=True); return dst
def unzip(z, to):
    if os.path.isdir(to) and os.listdir(to): return
    with zipfile.ZipFile(z) as zf: zf.extractall(to)
dl = os.path.join(D, '_downloads'); os.makedirs(dl, exist_ok=True)
# 1. JDK 17
z = get('https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse', os.path.join(dl, 'jdk17.zip'))
unzip(z, os.path.join(D, 'jdk17_x'))
JH = [os.path.join(D, 'jdk17_x', d) for d in os.listdir(os.path.join(D, 'jdk17_x'))][0]
# 2. Android command-line tools
x = urllib.request.urlopen('https://dl.google.com/android/repository/repository2-3.xml', timeout=60).read().decode()
f = sorted(set(re.findall(r'commandlinetools-win-\d+_latest\.zip', x)))[-1]
z = get('https://dl.google.com/android/repository/' + f, os.path.join(dl, f))
SDK = os.path.join(D, 'android-sdk'); ct = os.path.join(SDK, 'cmdline-tools', 'latest')
if not os.path.isdir(ct):
    unzip(z, os.path.join(D, '_ct')); os.makedirs(os.path.dirname(ct), exist_ok=True)
    shutil.move(os.path.join(D, '_ct', 'cmdline-tools'), ct)
# 3. Gradle (current release, bin)
g = json.loads(urllib.request.urlopen('https://services.gradle.org/versions/current', timeout=60).read())
z = get(g['downloadUrl'], os.path.join(dl, 'gradle-%s-bin.zip' % g['version']))
unzip(z, os.path.join(D, 'gradle'))
# 4. SDK packages (the user asked for the packages; licences are accepted for this offline download)
env = dict(os.environ, JAVA_HOME=JH, ANDROID_HOME=SDK, ANDROID_SDK_ROOT=SDK, SDKMANAGER_OPTS='-Djavax.net.ssl.trustStoreType=Windows-ROOT')
sm = os.path.join(ct, 'bin', 'sdkmanager.bat')
pk = ['platform-tools', 'platforms;android-35', 'build-tools;35.0.0']
subprocess.run([sm, '--sdk_root=' + SDK, '--licenses'], input='y\n' * 30, text=True, env=env, capture_output=True)
r = subprocess.run([sm, '--sdk_root=' + SDK] + pk, input='y\n' * 30, text=True, env=env, capture_output=True)
print((r.stdout + r.stderr)[-800:])
# 5. three.js for the simulator / WebView mascot
W = os.path.join(D, 'web'); os.makedirs(W, exist_ok=True)
for name, url in [('three.module.min.js', 'https://unpkg.com/three@0.160.0/build/three.module.min.js'),
                  ('GLTFLoader.js', 'https://unpkg.com/three@0.160.0/examples/jsm/loaders/GLTFLoader.js'),
                  ('BufferGeometryUtils.js', 'https://unpkg.com/three@0.160.0/examples/jsm/utils/BufferGeometryUtils.js')]:
    get(url, os.path.join(W, name))
open(os.path.join(D, 'ENV.txt'), 'w').write('JAVA_HOME=%s\nANDROID_HOME=%s\nGRADLE=%s\n' % (JH, SDK, os.path.join(D, 'gradle', 'gradle-' + g['version'], 'bin', 'gradle.bat')))
print('DONE', open(os.path.join(D, 'ENV.txt')).read())
