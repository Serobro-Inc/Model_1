# LAN hub mode: token required for non-loopback clients, loopback stays open. Starts its own server on port 8801.
import json, os, socket, subprocess, sys, time, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__)); SIM = os.path.dirname(HERE)
PORT = 8801; DATA = os.path.join(HERE, '_lan_data')
env = dict(os.environ, SERO_PORT=str(PORT), SERO_DATA_DIR=DATA, SERO_MOCK='1', SERO_LAN='1')
srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], cwd=SIM, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
ok = fail = 0
def check(c, m):
    global ok, fail
    print(('PASS ' if c else 'FAIL ') + m); ok += c; fail += (not c)
def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('10.255.255.255', 1)); ip = s.getsockname()[0]; s.close(); return ip
def get(url, token=None):
    req = urllib.request.Request(url, headers={'X-Sero-Token': token} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
try:
    for _ in range(60):
        try: urllib.request.urlopen('http://127.0.0.1:%d/api/info' % PORT, timeout=1); break
        except Exception: time.sleep(0.3)
    token = open(os.path.join(DATA, 'hub_token.txt'), encoding='utf-8').read().strip()
    check(len(token) >= 16, 'pairing token generated (%d chars)' % len(token))
    check(get('http://127.0.0.1:%d/api/info' % PORT) == 200, 'loopback works without a token')
    ip = lan_ip()
    if ip.startswith('127.'):
        print('SKIP no LAN interface')
    else:
        base = 'http://%s:%d' % (ip, PORT)
        check(get(base + '/api/info') == 401, 'LAN request without token -> 401')
        check(get(base + '/api/info', 'wrong-token-xxxxxxxxxx') == 401, 'LAN request with wrong token -> 401')
        check(get(base + '/api/info', token) == 200, 'LAN request with token -> 200')
        check(get(base + '/api/info?token=' + token) == 200, 'LAN pairing via ?token= -> 200')
finally:
    srv.terminate()
    try: out = srv.communicate(timeout=5)[0]
    except Exception: out = ''
    check('pairing token' in (out or ''), 'startup banner shows hub URL + token')
print('%d/%d passed' % (ok, ok + fail)); sys.exit(1 if fail else 0)
