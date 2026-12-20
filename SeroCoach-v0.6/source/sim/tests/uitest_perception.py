"""Sero Coach - on-device perception browser test (Playwright, channel='chrome', headless, ONE browser).

Starts its own mock server (SERO_MOCK=1) on port 8794 with a temp data dir, opens sim/web/_perception_test.html, feeds
test photos (sim/tests/assets, Wikimedia Commons, see CREDITS.txt) through canvas.captureStream into a <video>, and checks:
  models load, object detector finds the cup, gesture recognizer finds Thumb_Up (+ 'yes' command), face expression ONLY when
  opted in, OCR reads 'EXIT 12', embedder teach/find, hazards on the street photo, YAMNet on a synthesized siren, prosody.
Stops only the server it started and closes the browser.   Run:  python sim/tests/uitest_perception.py
"""
import json, os, shutil, subprocess, sys, tempfile, time, traceback, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
PORT = int(os.environ.get('SERO_UITEST_PORT', '8794'))
BASE = 'http://127.0.0.1:%d' % PORT
RESULTS = []


def start_server():
    data = tempfile.mkdtemp(prefix='sero_ui_')
    env = dict(os.environ, SERO_PORT=str(PORT), SERO_DATA_DIR=data, SERO_MOCK='1', PYTHONIOENCODING='utf-8')
    p = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            urllib.request.urlopen(BASE + '/api/info', timeout=1).read()
            return p, data
        except Exception:
            if p.poll() is not None:
                raise RuntimeError('server exited (port %d busy?)' % PORT)
            time.sleep(0.1)
    p.terminate()
    raise RuntimeError('server did not start')


def check(name, fn):
    t0 = time.time()
    try:
        info = fn()
        RESULTS.append((name, True, '%.1fs %s' % (time.time() - t0, info or '')))
        print('PASS', name, info or '', flush=True)
    except Exception as e:
        RESULTS.append((name, False, repr(e)[:300]))
        print('FAIL', name, flush=True); traceback.print_exc()


def main():
    from playwright.sync_api import sync_playwright
    srv, data = start_server()
    console = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=True, args=[
                '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required'])
            try:
                page = browser.new_page(viewport={'width': 900, 'height': 900})
                page.on('console', lambda m: console.append('%s: %s' % (m.type, m.text)))
                page.on('pageerror', lambda e: console.append('PAGEERROR: %s' % e))
                assets = os.path.join(HERE, 'assets')
                # test photos are served by Playwright, not by the app server
                page.route('**/tests_assets/*', lambda route: route.fulfill(
                    path=os.path.join(assets, os.path.basename(route.request.url.split('?')[0])), content_type='image/jpeg'))
                page.goto(BASE + '/_perception_test.html')
                page.wait_for_function('window.TEST_READY === true', timeout=30000)
                ev = lambda js: page.evaluate(js)   # noqa: E731

                def t_load():
                    st = page.evaluate('TEST.initVision()', )
                    bad = {k: v for k, v in st.items() if k != 'barcode' and v.get('state') != 'ready'}
                    assert not bad, bad
                    assert 'faceExpr' not in st or st['faceExpr']['state'] != 'ready', 'face expression loaded without opt-in'
                    return {k: v.get('ms') for k, v in st.items()}
                check('vision models load (objects, scene, gestures, faces, pose, segment)', t_load)

                def t_cup():
                    ev("TEST.show('/tests_assets/cup.jpg')")
                    ev('TEST.setGaze(0.5, 0.5, 300)')
                    snap = ev("TEST.until(() => { const s = SeroPerception.snapshot(); return s.objects.some(o => o.label === 'cup') && s; }, 15000)")
                    assert snap, ev('SeroPerception.snapshot()')
                    cup = next(o for o in snap['objects'] if o['label'] == 'cup')
                    tgt = ev("TEST.until(() => SeroPerception.snapshot().gaze_target, 5000)")
                    scene = ev("TEST.until(() => SeroPerception.snapshot().scene.length && SeroPerception.snapshot().scene, 6000)")
                    assert tgt in ('cup', 'dining table', 'bowl'), tgt
                    return 'cup %.2f box %s gaze_target=%s scene=%s' % (cup['score'], cup['box'], tgt, scene)
                check('object detector finds the cup (+ gaze target, scene)', t_cup)

                def t_gesture():
                    found = None
                    for img in ('thumbs_a.jpg', 'thumbs_c.jpg'):
                        ev("TEST.show('/tests_assets/%s')" % img)
                        g = ev("TEST.until(() => { const s = SeroPerception.snapshot(); return s.gesture && s.gesture.label === 'Thumb_Up' && s.gesture; }, 8000)")
                        if g:
                            found = (img, g); break
                    assert found, ev('SeroPerception.snapshot()')
                    cmd = ev("TEST.until(() => TEST.events.command.find(c => c.cmd === 'yes'), 4000)")
                    assert cmd and cmd['marker'] == 'GESTURE yes', ev('TEST.events.command')
                    return '%s %s, command %s' % (found[0], found[1], cmd['marker'])
                check('gesture recognizer finds Thumb_Up -> command yes', t_gesture)

                def t_face_optin():
                    ev("TEST.show('/tests_assets/thumbs_c.jpg')"); ev('TEST.setGaze(0.42, 0.28, 500)')
                    f0 = ev("TEST.until(() => SeroPerception.snapshot().faces.count > 0 && SeroPerception.snapshot().faces, 6000)")
                    assert f0 and f0['count'] >= 1, ev('SeroPerception.snapshot().faces')
                    ev('TEST.wait(1500)')
                    s = ev('SeroPerception.snapshot()')
                    assert 'expr' not in s['faces'] and s['social_cues'] is False, s['faces']
                    assert ev("SeroPerception.getStatus().faceExpr === undefined || SeroPerception.getStatus().faceExpr.state !== 'ready'")
                    ev("SeroPerception.setSetting('faceExpr', true)")          # faceExpr alone is not enough
                    ev('TEST.wait(1200)')
                    assert 'expr' not in ev('SeroPerception.snapshot()')['faces'], 'expr without socialCues'
                    ev("SeroPerception.setSetting('socialCues', true); SeroPerception.setSetting('faceExpr', true)")
                    e = ev("TEST.until(() => SeroPerception.snapshot().faces.expr, 20000)")
                    assert e and e['text'].startswith('seems ') and e['label'] in ('happy', 'sad', 'angry', 'surprised', 'fearful', 'disgusted', 'neutral'), e
                    whole = json.dumps(ev('SeroPerception.snapshot()'))
                    assert 'landmark' not in whole and 'embedding' not in whole
                    ev("TEST.ctx = {place: 'work office'}")                    # auto-off at work/school
                    ev('TEST.wait(800)')
                    assert 'expr' not in ev('SeroPerception.snapshot()')['faces'], 'expr shown at work'
                    ev("TEST.ctx = {}; SeroPerception.setSetting('socialCues', false)")
                    ev('TEST.wait(800)')
                    s2 = ev('SeroPerception.snapshot()')
                    assert 'expr' not in s2['faces'] and ev('SeroSocialSettings.faceExpr') is False, s2['faces']
                    return 'faces=%s, opted-in expr=%s' % (f0, e)
                check('face expression ONLY when opted in (and off at work)', t_face_optin)

                def t_ocr():
                    ev("TEST.sign('EXIT 12')"); ev('TEST.setGaze(0.5, 0.49, 0)')
                    txt = ev("SeroPerception.ocr('gaze')")
                    assert 'EXIT 12' in (txt or '').upper(), txt
                    ev("SeroPerception.state.text = ''; SeroPerception.state.textT = 0; SeroPerception._ocrLast = 0")
                    ev('TEST.setGaze(0.5, 0.49, 1500)')            # long fixation on a text-like region -> auto OCR
                    auto = ev("TEST.until(() => SeroPerception.snapshot().text, 20000)")
                    assert auto and 'EXIT 12' in auto.upper(), auto
                    return 'on demand %r, on fixation %r' % (txt, auto)
                check("OCR reads the rendered sign 'EXIT 12' (on demand + gaze fixation)", t_ocr)

                def t_embed():
                    ev("SeroPerception.forgetAllObjects()")
                    ev("TEST.show('/tests_assets/cup.jpg')"); ev('TEST.setGaze(0.5, 0.5, 300)')
                    ev("TEST.until(() => SeroPerception.snapshot().gaze_target, 8000)")
                    r = ev("SeroPerception.teachObject('favourite mug')")
                    assert r['ok'] and r['samples'] == 1, r
                    stored = ev("JSON.parse(localStorage.getItem('sero.objects.v1'))")
                    assert 'favourite mug' in stored and len(stored['favourite mug']['embs'][0]) > 100
                    ev("TEST.sign('EXIT 12')"); ev('TEST.wait(600)')
                    miss = ev("SeroPerception.findObject('favourite mug')")
                    ev("TEST.show('/tests_assets/cup.jpg', [100, 60, 820, 560])"); ev('TEST.wait(800)')   # zoomed / shifted view
                    hit = ev("SeroPerception.findObject('favourite mug')")
                    assert hit['known'] and hit['seen_now'], hit
                    assert not miss['seen_now'] and miss['last_seen_ago_s'] is not None, miss
                    unknown = ev("SeroPerception.findObject('keys')")
                    assert unknown['known'] is False
                    return 'match %.2f vs sign %.2f' % (hit['score'], miss['score'] or 0)
                check('embedder teach/find personal object (localStorage, cosine)', t_embed)

                def t_hazard():
                    ev("TEST.motion = {state: 'walking'}")
                    ev("TEST.show('/tests_assets/car.jpg', [380, 600, 300, 120], 'cover')")   # close-up: car fills the view
                    hz = ev("TEST.until(() => { const s = SeroPerception.snapshot(); return s.hazards.includes('vehicle_close') && s; }, 12000)")
                    assert hz, (ev('SeroPerception.snapshot()'), ev('SeroPerception.debug().seg'))
                    seg = ev("TEST.until(() => { const d = SeroPerception.debug().seg; return d && d.vehicle_bottom > 0.2 && d; }, 8000)")
                    assert seg, ('deeplab saw no vehicle', ev('SeroPerception.debug().seg'), ev('SeroPerception.getStatus().segment'))
                    ev("TEST.show('/tests_assets/cup.jpg')")
                    clear = ev("TEST.until(() => !SeroPerception.snapshot().hazards.includes('vehicle_close'), 8000)")
                    assert clear
                    ev("TEST.motion = {state: 'still'}")
                    return 'hazards=%s deeplab=%s objects=%s' % (hz['hazards'], seg, [o['label'] for o in hz['objects']])
                check('segmentation/detector hazard: vehicle_close on a car close-up', t_hazard)

                def t_pause():
                    ev("SeroPerception.pause('test')")
                    s = ev('SeroPerception.snapshot()'); assert s['paused'] and s['objects'] == []
                    ev('SeroPerception.resume()')
                    return 'ok'
                check('privacy pause stops vision output', t_pause)

                def t_audio():
                    st = ev('TEST.initAudio()')
                    assert st['yamnet']['state'] == 'ready', st
                    off = ev('TEST.offlineSirenBuffer()')
                    ev('TEST.siren(7)')
                    sir = ev("TEST.until(() => { const s = SeroVoice.snapshot(); return s.events.find(e => /siren|alarm|civil|ambulance|police|emergency/i.test(e.label)) && s; }, 9000, 200)")
                    allev = ev("TEST.events.sound.slice(-6)")
                    assert sir, ('no siren', allev, off)
                    runs = ev('SeroVoice.getStatus().yamnet.runs')
                    assert runs >= 1
                    ev('TEST.stopSound()')
                    return 'live: %s | offline buffer: %s | runs %d' % (sir['events'][:3], off[:3], runs)
                check('YAMNet runs on a synthesized siren (WebAudio sweep -> MediaStreamDestination)', t_audio)

                def t_prosody():
                    ev('TEST.voice({f0: 130, range: 1, rate: 3, level: 0.15, secs: 4})')
                    calm = ev("TEST.until(() => SeroVoice.snapshot().user_voice, 6000)")
                    ev('TEST.wait(4200)')
                    calm = ev('SeroVoice.snapshot().user_voice') or calm
                    sp = ev('SeroVoice.debug().features')
                    ev('TEST.voice({f0: 230, range: 5, rate: 6, level: 0.6, secs: 4})')
                    ev('TEST.wait(4200)')
                    hot = ev('SeroVoice.snapshot().user_voice')
                    hp = ev('SeroVoice.debug().features')
                    assert calm and hot, (calm, hot)
                    assert hot['arousal'] > calm['arousal'], (calm, hot)
                    assert abs(sp['f0'] - 130) < 25 and abs(hp['f0'] - 230) < 50, (sp['f0'], hp['f0'])
                    a = ev('SeroVoice.snapshot()')
                    assert 'other_voice' not in a and a['other_voice_opt_in'] is False, a
                    return 'calm %s (f0 %.0f) -> excited %s (f0 %.0f)' % (calm, sp['f0'], hot, hp['f0'])
                check('prosody analyser: user voice arousal rises with pitch/energy/rate; no other_voice without opt-in', t_prosody)

                def t_panel():
                    ev("SeroPerception.setSetting('socialCues', false)")
                    ev("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'p', bubbles: true}))")
                    assert ev("document.getElementById('spp-overlay').style.display") == 'block'
                    ev("document.getElementById('settings').click()")
                    txt = ev("document.getElementById('spp-guard').textContent")
                    assert 'Never identifies anyone, nothing is stored. Off at work/school.' in txt, txt
                    assert ev("document.getElementById('spp-socialCues').checked") is False
                    assert ev("document.getElementById('spp-faceExpr').disabled") is True
                    page.screenshot(path=os.path.join(tempfile.gettempdir(), 'sero_perception_panel.png'))
                    return 'overlay + settings card ok'
                check('debug overlay (key P) + settings card with guardrail text', t_panel)

                errs = [c for c in console if c.startswith('PAGEERROR') or (c.startswith('error') and 'favicon' not in c and 'XNNPACK' not in c)]
                print('console errors:', errs[:10])
            finally:
                browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(5)
        except subprocess.TimeoutExpired:
            srv.kill()
        shutil.rmtree(data, ignore_errors=True)
    print('\n==== %d/%d passed' % (sum(1 for r in RESULTS if r[1]), len(RESULTS)))
    for n, ok, info in RESULTS:
        print('  %s  %s  %s' % ('ok  ' if ok else 'FAIL', n, info))
    sys.exit(0 if RESULTS and all(r[1] for r in RESULTS) else 1)


if __name__ == '__main__':
    main()
