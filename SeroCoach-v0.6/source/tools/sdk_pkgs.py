# Install Android SDK packages into the portable SDK (Windows trust store so the corporate TLS chain is accepted).
import os, subprocess, sys
D = r'C:\Temp\serocoach_deps'; SDK = D + r'\android-sdk'
JH = [os.path.join(D, 'jdk17_x', d) for d in os.listdir(D + r'\jdk17_x')][0]
env = dict(os.environ, JAVA_HOME=JH, ANDROID_HOME=SDK, SDKMANAGER_OPTS='-Djavax.net.ssl.trustStoreType=Windows-ROOT')
sm = SDK + r'\cmdline-tools\latest\bin\sdkmanager.bat'
pk = sys.argv[1:] or ['platform-tools', 'platforms;android-35', 'build-tools;35.0.0']
r = subprocess.run([sm, '--sdk_root=' + SDK, '--licenses'], input='y\n' * 40, text=True, env=env, capture_output=True); print('licenses rc', r.returncode)
r = subprocess.run([sm, '--sdk_root=' + SDK] + pk, input='y\n' * 40, text=True, env=env, capture_output=True)
out = (r.stdout + r.stderr).replace('\r', '\n')
print('\n'.join(l for l in out.splitlines() if l.strip() and not l.startswith('['))[-1500:])
print(sorted(os.listdir(SDK)))
