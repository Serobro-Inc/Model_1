"""UI test: the mentor listens (sim/web/app.js "listening" + the live face queue).

The page runs as it starts (lifelike mentor) with a scripted SpeechRecognition; /api/turn, /api/tts and /api/live/* are intercepted, so no
microphone, voice engine or Unreal is needed.   python sim/tests/uitest_listening.py
"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright

SIM = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.environ.get('SERO_PORT', '8797')
BASE = 'http://127.0.0.1:%s/' % PORT
RESULTS = []

INIT = r"""
window.webkitSpeechRecognition = window.SpeechRecognition = class { constructor() { window.__rec = this; } start() {} stop() {} };
// hear(['finished phrase', ...], 'still being said')
window.hear = (fin, tmp) => { const r = fin.map(t => Object.assign([{ transcript: t }], { isFinal: true }));
  if (tmp) r.push(Object.assign([{ transcript: tmp }], { isFinal: false })); __rec.onresult({ results: r }); };
window.__turns = []; window.__live = []; window.__tts = []; window.__liveWait = {};
const real = window.fetch.bind(window), json = o => new Response(JSON.stringify(o), { headers: { 'Content-Type': 'application/json' } });
window.fetch = async (u, o) => {
  const url = String(u && u.url || u), body = o && o.body ? JSON.parse(o.body) : {};
  if (url.includes('/api/turn')) return new Promise(res => __turns.push({ body, reply: t => res(new Response(JSON.stringify({ turn: t, meta: {} }) + '\n')) }));
  if (url.includes('/api/live/status')) return json({ active: false });
  if (url.includes('/api/live/')) { const k = url.split('/').pop(); await new Promise(r => setTimeout(r, __liveWait[k] || 0)); __live.push(k + (body.emotion ? ':' + body.emotion : '')); return json({ ok: true }); }
  if (url.endsWith('/api/tts')) { __tts.push(body.text); return new Response('{}', { status: 404 }); }   // no neural voice: the browser voice at once
  return real(u, o);
};
window.__spoken = [];
speechSynthesis.speak = u => { __spoken.push(u.text); setTimeout(() => u.onend && u.onend(), 300); };
"""
REPLY = "{ speak: 'Here is the answer.', hud: [], coach: 'main', mascot: { emotion: 'calm', gesture: 'none' } }"


def check(name, ok, detail=''):
    RESULTS.append(bool(ok))
    print(('PASS ' if ok else 'FAIL ') + name + ('  - %s' % (detail,) if detail != '' else ''), flush=True)


def up():
    try:
        urllib.request.urlopen(BASE + 'api/info', timeout=2).read(); return True
    except Exception:
        return False


def run(pg):
    ev, mic = pg.evaluate, lambda: pg.evaluate("document.getElementById('mic').onclick()")
    turns = lambda: ev('__turns.length')

    def ask(text):
        n = turns(); ev('t => { SeroSim.turn({ text: t }); }', text)
        pg.wait_for_function('n => __turns.length > n', arg=n, timeout=5000)

    # 1. a reply that arrives while the user speaks is not spoken; what the user said is sent
    ask('how do I sleep better'); pg.wait_for_timeout(500); mic(); ev('__spoken.length = 0')
    ev("hear([], 'actually I meant')"); ev('__turns[0].reply(%s)' % REPLY); pg.wait_for_timeout(1500)
    check('a late reply does not talk over the user', ev('__spoken') == [], ev('__spoken'))
    ev("hear(['actually I meant naps'])"); t0 = time.time(); mic()
    try: pg.wait_for_function('__turns.length === 2', timeout=5000)
    except Exception: pass
    sent = ev('__turns.map(t => t.body.text)')
    check('what the user said is sent', sent == ['how do I sleep better', 'actually I meant naps'], '%s, %.1f s' % (sent, time.time() - t0))
    pg.wait_for_timeout(7000); ev('__turns[1].reply(%s)' % REPLY)   # (the page does not repeat the same words within 8 s); pg.wait_for_timeout(1500)
    check('and its answer is spoken', 'Here is the answer.' in ' '.join(ev('__spoken')), ev('__spoken'))

    # 2. mic tapped by mistake, nothing said: the reply is not lost (arrived before / after the mic is off)
    for when in ('before', 'after'):
        pg.wait_for_timeout(8200)   # the page does not repeat the same words within 8 s
        ask('question ' + when); mic(); ev('__spoken.length = 0'); n = turns() - 1
        if when == 'before': ev('__turns[%d].reply(%s)' % (n, REPLY)); pg.wait_for_timeout(500)
        mic(); pg.wait_for_timeout(200)
        if when == 'after': ev('__turns[%d].reply(%s)' % (n, REPLY))
        pg.wait_for_timeout(1500)
        check('nothing said: the held reply is spoken (%s)' % when, ev('__spoken').count('Here is the answer.') == 1, ev('__spoken'))

    # 3. an emergency card never waits for the mic
    ask('my chest hurts badly'); mic()
    ev("__turns[__turns.length - 1].reply({ speak: 'Call now.', hud: [], coach: 'safety', mascot: { emotion: 'concerned' }, safety: { level: 'urgent', reason: 'x' } })")
    pg.wait_for_timeout(600)
    check('an emergency card shows while the user is speaking', ev("document.getElementById('safety').classList.contains('urgent')"))
    ev("hear(['ok'])"); mic(); pg.wait_for_timeout(500); ev('__turns[__turns.length - 1].reply(%s)' % REPLY); pg.wait_for_timeout(1500)
    ev("document.getElementById('safety').className = ''")

    # 4. the face reacts while the user is still talking, and nods once a phrase is finished
    ev("() => { window.__em = []; window.__ge = []; const c = SeroCompanion, e = c.emote, g = c.gesture; c.emote = (...a) => { __em.push(a[0]); return e.apply(c, a); }; c.gesture = (...a) => { __ge.push(a[0]); return g.apply(c, a); }; }")
    n = turns(); mic(); ev("hear([], 'my dog died')"); pg.wait_for_timeout(200)
    check('sad news: concerned before the message is sent', 'concerned' in ev('__em') and turns() == n, ev('__em'))
    pg.wait_for_timeout(1500); ev("hear(['my dog died'], 'last night')"); pg.wait_for_timeout(1000); early = ev("__ge.filter(x => x === 'nod').length")
    ev("hear(['my dog died'], 'last night and')"); pg.wait_for_timeout(2100); ev("hear(['my dog died', 'last night and'], 'I')"); pg.wait_for_timeout(200)
    check('a nod at a finished phrase, not at every word', early == 0 and ev("__ge.filter(x => x === 'nod').length") == 1, (early, ev('__ge')))

    # 5. check-ins wait while the user is speaking
    ev("() => { document.getElementById('proN').value = 5; document.getElementById('proOn').checked = true; SeroSim.lastProactive = 0; }"); pg.wait_for_timeout(700)
    check('no check-in while the user is speaking', turns() == n, turns() - n)
    ev("() => { document.getElementById('proOn').checked = false; hear([]); }"); mic(); pg.wait_for_timeout(300)

    # 6. live Unreal face: commands arrive in order, and the emotion ends
    ev("() => { SeroSim.live.on = true; __live.length = 0; __liveWait = { mood: 250, stop: 0 }; SeroSim.setMood('happy'); SeroSim.stopSpeech(); }"); pg.wait_for_timeout(900)
    check('live commands arrive in the order they were sent', ev('__live') == ['mood:happy', 'stop'], ev('__live'))
    ev("() => { __live.length = 0; SeroSim.setMood(null); }"); pg.wait_for_timeout(600)
    check('the live face relaxes when the mood ends', ev('__live') == ['mood:calm'], ev('__live'))
    ev('() => { SeroSim.live.on = false; }')


def main():
    srv = None
    if not up():
        env = dict(os.environ, SERO_MOCK='1', SERO_PORT=PORT, SERO_TTS_PREWARM='0', SERO_DATA_DIR=tempfile.mkdtemp(prefix='sero_listen_'))
        srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(75):
            if up(): break
            time.sleep(0.2)
    errors = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel='chrome', headless=True, args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--use-gl=angle', '--enable-unsafe-swiftshader'])
            try:
                pg = b.new_page(viewport={'width': 640, 'height': 400}); pg.add_init_script(INIT)
                pg.on('pageerror', lambda e: errors.append(str(e)))
                pg.goto(BASE + 'index.html?noonboard')
                pg.wait_for_function("window.SeroCompanion && window.SeroSim && SeroSim.live && SeroSim.coaches.length > 0 && SeroCompanion.stage && SeroCompanion.stage.main", timeout=30000)
                pg.evaluate("() => { document.getElementById('proOn').checked = false; }"); pg.wait_for_timeout(800)
                run(pg)
                check('no page errors', not errors, errors[:3] if errors else '')
            finally:
                b.close()
    finally:
        if srv: srv.terminate()
    print('%d/%d passed' % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
