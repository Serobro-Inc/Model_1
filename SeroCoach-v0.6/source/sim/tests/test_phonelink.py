"""Tests for the v0.6 phone link backend (sim/pc_agent.py PhoneLinkDevice) against a FAKE Sero Phone Link companion:
a local TLS server with a throwaway self-signed certificate (openssl CLI), the same endpoints as android/phonelink
(LinkServer.kt). No phone, no model calls: the agent is a script of computer-tool calls.
    python sim/tests/test_phonelink.py
"""
import io, json, os, ssl, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import pc_agent as P  # noqa: E402
from PIL import Image  # noqa: E402

RESULTS = []
TOKEN = 'ABCDEFGH'


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok))); print(('PASS ' if ok else 'FAIL ') + name + ('  - %s' % (detail,) if detail and not ok else ''), flush=True)


class Fake:
    acts = []; sessions = []; a11y = True


def jpeg(w, h, color=(30, 90, 160)):
    b = io.BytesIO(); Image.new('RGB', (w, h), color).save(b, 'JPEG'); return b.getvalue()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype='application/json', extra=None):
        b = json.dumps(body).encode() if ctype == 'application/json' else body
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(b)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)

    def _auth(self):
        if self.headers.get('X-Sero-Token') != TOKEN:
            self._send(401, {'error': 'wrong pairing code'}); return False
        return True

    def do_GET(self):
        if not self._auth():
            return
        if self.path == '/info':
            return self._send(200, {'app': 'Sero Phone Link', 'screen': {'w': 1080, 'h': 2400}, 'mirroring': True, 'accessibility': Fake.a11y})
        if self.path.startswith('/shot.jpg'):
            return self._send(200, jpeg(576, 1280), 'image/jpeg', {'X-Image-W': '576', 'X-Image-H': '1280', 'X-Screen-W': '1080', 'X-Screen-H': '2400'})
        if self.path == '/ui':
            return self._send(200, {'text': 'app: Test\n[0] Button "Send" {click} @1000,2200\n'})
        if self.path.startswith('/stream.mjpg'):
            self.send_response(200); self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=serolinkframe'); self.end_headers()
            for _ in range(3):
                j = jpeg(100, 200)
                self.wfile.write(b'--serolinkframe\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n' % len(j) + j + b'\r\n')
                self.wfile.flush(); time.sleep(0.05)
            return
        self._send(404, {'error': 'not found'})

    def do_POST(self):
        if not self._auth():
            return
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        if self.path == '/act':
            Fake.acts.append(body)
            if body.get('action') == 'key' and body.get('key') not in ('back', 'home', 'recents', 'notifications'):
                return self._send(200, {'ok': False, 'error': 'bad key'})
            return self._send(200, {'ok': True, 'result': 'OK'})
        if self.path == '/session':
            Fake.sessions.append(body.get('active')); return self._send(200, {'ok': True})
        self._send(404, {'error': 'not found'})


def make_cert(d):
    key, crt = os.path.join(d, 'k.pem'), os.path.join(d, 'c.pem')
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes', '-days', '2',
                    '-subj', '/CN=Sero Phone Link', '-keyout', key, '-out', crt], check=True, capture_output=True)
    return key, crt


def main():
    check('base32 matches the Kotlin companion (RFC 4648 vector)', P._b32(b'foobar') == 'MZXW6YTBOI', P._b32(b'foobar'))
    check('pairing code parses', P.parse_pairing('abcd-efgh ijkl-mnop') == ('ABCDEFGH', 'IJKLMNOP'))
    check('bad pairing code rejected', P.parse_pairing('ABCD') is None)

    d = tempfile.mkdtemp(prefix='serolink_')
    key, crt = make_cert(d)
    der = ssl.PEM_cert_to_DER_cert(open(crt).read())
    pin = P.cert_pin(der)
    code = '-'.join((TOKEN + pin)[i:i + 4] for i in range(0, 16, 4))
    srv = ThreadingHTTPServer(('127.0.0.1', 0), H); srv.daemon_threads = True
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(crt, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'https://127.0.0.1:%d' % port

    dev = P.PhoneLinkDevice(url, code)
    check('connects with pinned cert + token, reads screen size', dev.size() == (1080, 2400), dev.size())
    try:
        P.PhoneLinkDevice(url, TOKEN + ('A' * 8 if pin != 'A' * 8 else 'B' * 8)); check('wrong pin rejected', False)
    except P.DesktopError as e:
        check('wrong pin rejected (certificate mismatch)', 'certificate mismatch' in str(e), e)
    try:
        P.PhoneLinkDevice(url, 'ZZZZZZZZ' + pin); check('wrong token rejected', False)
    except P.DesktopError as e:
        check('wrong token rejected', 'pairing code' in str(e), e)
    try:
        P.PhoneLinkDevice(url.replace('https', 'http'), code); check('plain http refused', False)
    except P.DesktopError as e:
        check('plain http refused', 'https' in str(e), e)

    im = dev.grab()
    check('screenshot decoded', im.size == (576, 1280), im.size)
    Fake.acts.clear()
    dev.do('left_click', x=500, y=900); dev.do('right_click', x=10, y=20); dev.do('type', text='héllo wörld\n')
    dev.do('key', keys=['Back']); dev.do('drag', x0=1, y0=2, x1=3, y1=4); dev.do('scroll', x=540, y=1200, direction='down', amount=2)
    a = Fake.acts
    check('tap -> /act tap x,y', a[0] == {'action': 'tap', 'x': 500, 'y': 900}, a[0])
    check('right_click -> long press', a[1].get('long') is True, a[1])
    check('unicode typing + enter', a[2] == {'action': 'type', 'text': 'héllo wörld', 'submit': True}, a[2])
    check('Back key', a[3] == {'action': 'key', 'key': 'back'}, a[3])
    check('drag -> swipe', a[4]['action'] == 'swipe' and a[4]['x1'] == 3, a[4])
    check('scroll at a point', a[5]['action'] == 'scroll' and a[5]['direction'] == 'down', a[5])
    try:
        dev.do('key', keys=['Power']); check('power key refused', False)
    except P.DesktopError:
        check('power key refused', True)

    chunks = []
    dev.stream(lambda c, t: chunks.append(c if c else t), fps=5)
    blob = b''.join(c for c in chunks[1:])
    check('mirror stream passes through', chunks[0].startswith('multipart/x-mixed-replace') and blob.count(b'--serolinkframe') == 3, chunks[:1])

    Fake.a11y = False
    try:
        P.PhoneLinkDevice(url, code); check('accessibility off -> clear error', False)
    except P.DesktopError as e:
        check('accessibility off -> clear error for tasks', 'accessibility' in str(e), e)
    check('mirror works without accessibility', P.PhoneLinkDevice(url, code, require_a11y=False).size() == (1080, 2400))
    Fake.a11y = True

    # a whole task through the Manager: pc_control OFF still allows the phone link (its consent is on the phone)
    seen = []
    turns = iter([[{'type': 'tool_use', 'id': 'toolu_1', 'name': 'screenshot', 'toolset_name': 'computer', 'input': {}}],
                  [{'type': 'tool_use', 'id': 'toolu_2', 'name': 'left_click', 'toolset_name': 'computer', 'input': {'coordinate': [400, 640]}}],
                  [{'type': 'tool_use', 'id': 'toolu_3', 'name': 'confirm_with_user', 'input': {'question': 'Send it?'}}],
                  [{'type': 'text', 'text': 'Done on the phone.'}]])

    def model_fn(system, messages, tools):
        seen.append(system)
        c = next(turns); return c, 'tool_use' if c[0]['type'] == 'tool_use' else 'end_turn', {}
    M = P.Manager(enabled_fn=lambda: False, settings_fn=lambda: {}, model_fn_factory=lambda: model_fn)
    Fake.acts.clear(); Fake.sessions.clear()
    t, err = M.start('send hi to Sam', device='phonelink', link={'url': url, 'code': code})
    check('phonelink task starts although PC control is off', t is not None, err)
    t0 = time.time()
    while t.state != 'waiting' and time.time() - t0 < 10:
        time.sleep(0.05)
    check('task asks before sending', t.state == 'waiting' and t.question == 'Send it?', t.state)
    M.answer('yes')
    while t.state not in ('done', 'failed') and time.time() - t0 < 10:
        time.sleep(0.05)
    check('task done', t.state == 'done' and t.summary == 'Done on the phone.', (t.state, t.summary, t.log[-3:]))
    w, h = P._scaled(1080, 2400, (800, 1280))
    tap = Fake.acts[0] if Fake.acts else {}
    check('model coordinates scaled to the phone screen', tap.get('action') == 'tap' and abs(tap['x'] - round(400 * 1080 / w)) <= 1, (tap, w, h))
    check('phone banner on during the task, off after', Fake.sessions == [True, False], Fake.sessions)
    check('phone system prompt used', 'phone' in seen[0] and 'touch screen' in seen[0])

    # dry-run demo phone (SERO_PC_DRYRUN): frames for the simulator mirror
    ph = P.DryRunPhone(); out = []; n = {'i': 0}

    def stop():
        n['i'] += 1; return n['i'] > 2
    P.demo_frames(ph, lambda c, t: out.append(c or t), fps=50, stop=stop)
    check('demo phone mirror frames', out[0].startswith('multipart') and all(isinstance(x, bytes) and b'image/jpeg' in x for x in out[1:]) and len(out) == 3, len(out))
    srv.shutdown()
    bad = [n for n, ok in RESULTS if not ok]
    print('%d/%d passed' % (len(RESULTS) - len(bad), len(RESULTS)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
