"""UI test for the LIFELIKE companion (sim/web/lifelike.js, DESIGN.md 3 + 10.4): TalkingHead 3D mentors in the glasses view.

Starts its own server (SERO_MOCK=1, port 8796) and stops it afterwards. ONE headless Chrome (channel='chrome', SwiftShader WebGL),
fake camera = a slow pan over a street photo (sim/tests/assets/car.jpg, written as a .y4m clip) so the light estimate and the
screenshots see a real scene.  Never touches the user's Chrome or port 9223.

Checks: avatar loads without page errors; standing on the ground in the lower periphery; lip-sync visemes move with speakTTS
(edge-tts mp3 when available, else a generated WAV); app speak() uses /api/tts sentence by sentence + dedupes repeats; walking
plays the walk cycle synced to cadence; head yaw slides the mentor out of view + edge arrow; emotions / gestures; specialist
pop-in = 2 avatars; light estimated from the camera; search indicator + source chip.

  python sim/tests/uitest_lifelike.py          -> screenshots sim/tests/shots/lifelike_*.png
"""
import base64, io, json, math, os, struct, subprocess, sys, time, urllib.request, wave
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
SHOTS = os.path.join(HERE, 'shots')
DATA = os.path.join(HERE, '_uitest_data')
PORT = int(os.environ.get('SERO_LIFELIKE_PORT', '8796'))
BASE = 'http://127.0.0.1:%d/' % PORT
os.makedirs(SHOTS, exist_ok=True); os.makedirs(DATA, exist_ok=True)
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
RESULTS = []
SENT = 'Hello, I am right here with you. Let us take this one step at a time.'



def menu_click(pg, sel):
    """Secondary controls live in the toolbar's More sheet: open it (More button), click the item, close it again."""
    inside = pg.evaluate('s => !!document.querySelector("#more " + s)', sel)
    if inside and not pg.evaluate('() => document.getElementById("more").classList.contains("on")'):
        pg.evaluate("() => setTimeout(() => document.getElementById('moreBtn').click(), 0)")   # same handler as a tap; never blocks on slow frames
        try: pg.wait_for_selector('#more.on', timeout=8000)
        except Exception: pg.evaluate('() => SeroSim.openMore()')
        pg.wait_for_timeout(250)
    # DOM click from a timer: opening a panel can build a WebGL preview that blocks SwiftShader's main thread for seconds
    pg.evaluate("s => setTimeout(() => document.querySelector(s).click(), 0)", sel); pg.wait_for_timeout(400)
    pg.evaluate("() => window.SeroSim && SeroSim.closeMore && SeroSim.closeMore()"); pg.wait_for_timeout(200)

def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + (('  - ' + str(detail)) if detail else ''), flush=True)


def server_up():
    try:
        urllib.request.urlopen(BASE + 'api/info', timeout=2).read(); return True
    except Exception:
        return False


def scene_y4m(path, w=640, h=360, frames=40):
    """A slow horizontal pan over a street photo as a 4:2:0 y4m clip (Chrome --use-file-for-fake-video-capture)."""
    if os.path.isfile(path) and os.path.getsize(path) > 1000:
        return path
    from PIL import Image
    im = Image.open(os.path.join(HERE, 'assets', 'car.jpg')).convert('RGB')
    sc = h / (im.height * 0.78); big = im.resize((int(im.width * sc), int(im.height * sc)), Image.LANCZOS)
    span = max(1, big.width - w)
    with open(path, 'wb') as fh:
        fh.write(b'YUV4MPEG2 W%d H%d F10:1 Ip A1:1 C420jpeg\n' % (w, h))
        for i in range(frames):
            u = 0.5 - 0.5 * math.cos(2 * math.pi * i / frames)     # ping-pong pan, loops seamlessly
            x0 = int(span * (0.25 + 0.5 * u)); y0 = int((big.height - h) * 0.55)
            fr = big.crop((x0, y0, x0 + w, y0 + h)).convert('YCbCr')
            Y, Cb, Cr = fr.split()
            fh.write(b'FRAME\n'); fh.write(Y.tobytes())
            fh.write(Cb.resize((w // 2, h // 2)).tobytes()); fh.write(Cr.resize((w // 2, h // 2)).tobytes())
    return path


def make_speech():
    """mp3 + word timings from edge-tts (through the Windows trust store), else a vowel-like WAV with synthetic word timings."""
    try:
        import asyncio, truststore, edge_tts
        truststore.inject_into_ssl()

        async def go():
            c = edge_tts.Communicate(SENT, 'en-US-AndrewMultilingualNeural', boundary='WordBoundary')
            audio, words = b'', []
            async for ch in c.stream():
                if ch['type'] == 'audio':
                    audio += ch['data']
                elif ch['type'] == 'WordBoundary':
                    words.append({'text': ch['text'], 'offset_ms': ch['offset'] / 1e4, 'duration_ms': ch['duration'] / 1e4})
            return audio, words
        audio, words = asyncio.run(asyncio.wait_for(go(), 25))
        if len(audio) > 2000 and words:
            return {'audio_b64': base64.b64encode(audio).decode(), 'mime': 'audio/mpeg', 'words': words, 'src': 'edge-tts mp3'}
    except Exception as e:
        print('  (edge-tts unavailable: %s - using a generated WAV)' % (str(e) or type(e).__name__)[:80])
    sr, dur = 22050, 3.2
    toks = SENT.replace(',', '').replace('.', '').split()
    words, t = [], 120.0
    for tk in toks:
        d = 120 + 45 * len(tk); words.append({'text': tk, 'offset_ms': t, 'duration_ms': d}); t += d + 40
    dur = t / 1000 + 0.3
    buf = io.BytesIO(); wv = wave.open(buf, 'wb'); wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(sr)
    fr = bytearray()
    for i in range(int(sr * dur)):
        tt = i / sr * 1000; on = any(w['offset_ms'] <= tt <= w['offset_ms'] + w['duration_ms'] for w in words)
        v = (0.5 * math.sin(2 * math.pi * 140 * i / sr) + 0.3 * math.sin(2 * math.pi * 700 * i / sr)) * (0.6 if on else 0.0)
        fr += struct.pack('<h', int(v * 32767 * 0.5))
    wv.writeframes(bytes(fr)); wv.close()
    return {'audio_b64': base64.b64encode(buf.getvalue()).decode(), 'mime': 'audio/wav', 'words': words, 'src': 'generated wav'}


def ndjson(*objs):
    return '\n'.join(json.dumps(o) for o in objs) + '\n'


def turn(**kw):
    t = {'speak': '', 'hud': [], 'coach': 'main', 'mascot': {'emotion': 'calm', 'gesture': 'none', 'point_at': None},
         'exercise': None, 'remember': [], 'followup_s': None, 'safety': None}
    t.update(kw)
    return t


def main():
    scene = scene_y4m(os.path.join(DATA, 'scene_street.y4m'))
    speech = make_speech()
    print('speech clip:', speech['src'], len(speech['words']), 'words')
    env = dict(os.environ, SERO_MOCK='1', SERO_PORT=str(PORT), SERO_DATA_DIR=DATA)
    srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    errors = []
    try:
        for _ in range(80):
            if server_up(): break
            time.sleep(0.25)
        check('server reachable on :%d' % PORT, server_up())
        r = urllib.request.urlopen(BASE + 'deps/avatars/mpfb.glb', timeout=10)
        check('/deps/avatars/ serves GLB as model/gltf-binary', r.headers.get('Content-Type') == 'model/gltf-binary', r.headers.get('Content-Type')); r.close()
        r = urllib.request.urlopen(BASE + 'deps/avatars/walking.fbx', timeout=10)
        check('/deps/avatars/ serves FBX as application/octet-stream', r.headers.get('Content-Type') == 'application/octet-stream', r.headers.get('Content-Type')); r.close()
        with sync_playwright() as p:
            b = p.chromium.launch(channel='chrome', headless=True, args=[
                '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--use-file-for-fake-video-capture=' + scene,
                '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required'])
            try:
                ctx = b.new_context(viewport={'width': 1400, 'height': 820}, permissions=['camera', 'microphone'])
                # the framing checks below are for the fitted view; life-size (the default) has its own section at the end
                ctx.add_init_script("try { if (!sessionStorage.getItem('lifeTest')) localStorage.setItem('sero.lifelike.placement', JSON.stringify('framed')); } catch (e) {}")
                pg = ctx.new_page(); pg.set_default_timeout(120000)   # software-GL CI renders at < 1 fps: screenshots can take > 30 s
                pg.on('pageerror', lambda e: errors.append(str(e)))
                pg.on('console', lambda m: m.type == 'error' and '404' not in m.text and 'XNNPACK' not in m.text and errors.append('console: ' + m.text[:200]))
                pg.on('requestfailed', lambda r: print('  request failed:', r.url[:160], r.failure))   # names the URL behind a console ERR_* line
                tts_calls = []

                def on_tts(route):
                    try:
                        body = json.loads(route.request.post_data or '{}')
                    except ValueError:
                        body = {}
                    tts_calls.append(body)
                    sents = ['Hello, I am right here with you.', 'Let us take this one step at a time.']
                    route.fulfill(status=200, content_type='application/json', body=json.dumps(
                        {'audio_b64': speech['audio_b64'], 'mime': speech['mime'], 'words': speech['words'][:8] if body.get('sentence', 0) == 0 else speech['words'][8:],
                         'sentences': sents, 'count': 2, 'sentence': body.get('sentence', 0)}))
                pg.route('**/api/tts', on_tts)   # deterministic + offline; the real endpoint is covered by test_api.py
                t0 = time.time()
                pg.goto(BASE + 'index.html?noonboard')
                pg.wait_for_function('window.SeroCompanion && window.SeroSim && SeroSim.coaches.length > 0', timeout=20000)
                pg.evaluate("() => { document.getElementById('proOn').checked = false; }")
                check('Lifelike is the look (the cartoon mascot and its toggle are retired)', pg.evaluate("() => SeroSim.look") == 'lifelike')
                check('proactive default is 600 s', pg.evaluate("() => document.getElementById('proN').value") == '600')
                pg.wait_for_function('SeroCompanion.info && SeroCompanion.info().loaded', timeout=120000)
                pg.wait_for_timeout(3500)
                info = pg.evaluate('SeroCompanion.info()')
                check('lifelike avatar loaded (mpfb CC0 default) in %.0f s' % (time.time() - t0), info['loaded'] and info['avatar'] == 'mpfb' and window_alias(pg), info['avatar'])
                api = pg.evaluate("() => ['setLook','update','emote','gesture','pointAt','speak','say','breath','callCoach','dismissCoach','setVisible','info','speakTTS'].filter(k => typeof SeroLifelike[k] === 'function')")
                check('SeroLifelike API complete (SeroCompanion surface + speakTTS)', len(api) == 13, api)
                ui = pg.evaluate("() => ['sRealism', 'sStyle', 'sGlamour'].map(id => { const e = document.getElementById(id); return e ? [...e.options].map(o => o.value).join('/') + '=' + e.value : null; })")
                check('Settings: Realism / Mentor style / Glamour switches (defaults auto, Natural, off: the MetaHuman mentors are lifelike)',
                      ui == ['auto/max/balanced/battery=auto', 'classic/heroic/cartoon=classic', 'on/off=off'], ui)
                check('no page errors after load', not errors, errors[:3])
                shoes = pg.evaluate("""() => { const st = SeroCompanion.stage, m = st.main, out = [];
                    (m.shoes || []).forEach(sh => { const foot = m.armature.getObjectByName(sh.name.endsWith('Left') ? 'LeftFoot' : 'RightFoot'), fp = foot.getWorldPosition(new st.main.pos.constructor());
                      sh.geometry.computeBoundingBox(); out.push({ skinned: !!(sh.isSkinnedMesh && sh.skeleton && sh.skeleton.bones.includes(foot)), n: sh.geometry.attributes.position.count, footY: +fp.y.toFixed(3) }); });
                    return { count: out.length, list: out }; }""")
                check('mpfb mentor wears procedural sneakers skinned to both feet', shoes['count'] == 2 and all(x['skinned'] and x['n'] > 500 for x in shoes['list']), shoes)
                box = info['box']
                check('standing on the ground in the lower periphery (head below 55%, feet above the toolbar)',
                      box['top'] > 820 * 0.5 and 820 * 0.8 < box['feet'] < 750 and 0.4 < info['main']['nx'] < 0.8, box)
                check('light estimated from the camera frame', info['light']['src'] == 'camera' and 0.01 < info['light']['lum'] < 1, info['light'])
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_01_standing.png'))
                zoom(pg, info, 'lifelike_01_standing_zoom.png')

                # realism modes: explicit Max = physical skin + wet eyes + hair, AgX; Battery = original materials, no film pass
                pg.evaluate("() => SeroLifelike.setRealism('max')"); pg.wait_for_timeout(1500)
                rz = pg.evaluate('SeroCompanion.info().realism')
                mt = rz['materials'] or {}
                check('realism Max: skin/eye/hair materials upgraded (physical skin, AgX)', rz['mode'] == 'max' and mt.get('physical') and mt.get('skins', 0) >= 1
                      and mt.get('eyes', 0) >= 1 and mt.get('hair', 0) >= 1 and rz['toneMapping'] == 'agx' and not errors, (rz, errors[:2]))
                modes = []
                for m in ['balanced', 'battery']:
                    pg.evaluate("m => SeroLifelike.setRealism(m)", m); pg.wait_for_timeout(1200)
                    r2 = pg.evaluate('SeroCompanion.info().realism'); modes.append((r2['mode'], (r2['materials'] or {}).get('physical'), r2['post'], r2['shadow']))
                stored = pg.evaluate("() => localStorage.getItem('sero.lifelike.realism')")
                check('Realism toggle switches modes (Balanced physical, Battery = original materials, 512 shadows), stored',
                      modes[0][0] == 'balanced' and modes[0][1] and modes[1] == ('battery', False, False, 512) and stored == '"battery"' and not errors, (modes, stored, errors[:2]))
                pg.evaluate("() => SeroLifelike.setRealism('max')"); pg.wait_for_timeout(1200)
                # eyes stay open while speaking (blinks only), real eye contact; the close-up stays head-and-shoulders
                pg.evaluate("() => SeroCompanion.speak(0.8)")
                ev, cfs = [], []
                for _ in range(40):
                    e = pg.evaluate('SeroCompanion.info()'); cfs.append(e.get('closeFrame') if e['closeup'] > 0.99 else None); ev.append((e['eyes']['blink'], e['eyes']['blinkCmd'], e['closeup'], e.get('frameBottomY'), e.get('shoulderY'), e['eyes']['contactErr'])); pg.wait_for_timeout(120)
                open_ = sorted(x[0] for x in ev if x[1] < 0.02)
                check('eyes open while speaking (eyeBlink low between blinks)', bool(open_) and open_[len(open_) // 2] < 0.12 and max(open_) < 0.3,
                      'median=%.3f max=%.3f n=%d' % (open_[len(open_) // 2] if open_ else -1, max(open_) if open_ else -1, len(open_)))
                eyes = pg.evaluate('SeroCompanion.info().eyes')
                check('blinks happen and gaze holds eye contact', eyes['blinks'] >= 1 and min([x[5] for x in ev if x[5] is not None] or [9]) < 0.08, eyes)
                settled = [x for x in ev if x[2] > 0.9 and x[3] is not None]
                cf = [e2 for e2 in cfs if e2]
                check('close-up framing: eye-level camera, eyes in the upper-middle third, head top in frame with headroom',
                      bool(cf) and all(0.12 <= c['eyeNdc'] <= 0.42 and c['topNdc'] <= 0.95 and abs(c['camY'] - c['eyeY']) < 0.06 for c in cf[-5:]), cf[-5:] if cf else None)
                check('speaking close-up eases in and never frames below the shoulders', bool(settled) and all(x[3] >= x[4] - 0.03 for x in settled),
                      'close max=%.2f settled=%d worst=%s' % (max(x[2] for x in ev), len(settled), min((round(x[3] - x[4], 3) for x in settled), default=None)))
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_03_closeup.png'))
                pg.evaluate("() => SeroCompanion.speak(0)")
                pg.evaluate("() => SeroLifelike.setRealism('auto')"); pg.wait_for_timeout(1500)   # back to the default (auto -> Battery on this software GPU)

                # lip-sync: visemes move while a neural clip plays through the avatar
                quiet = sample(pg, 'mouth', 8, 60)
                pg.evaluate("o => { window._sp = SeroLifelike.speakTTS(o).then(r => window._spDone = r); }", {'audio_b64': speech['audio_b64'], 'words': speech['words']})
                talk = sample(pg, 'mouth', 30, 80)
                t_end = time.time() + 15      # slow software-GL frames: keep sampling until the clip has finished
                while time.time() < t_end and not pg.evaluate('() => !!window._spDone') and len(set(round(x, 1) for x in talk)) < 3:
                    talk += sample(pg, 'mouthNow', 5, 80)    # instantaneous value: frame peaks saturate on very slow frames
                check('lip-sync visemes move during speakTTS (%s)' % speech['src'], max(talk) > 0.25 and max(quiet) < 0.15 and len(set(round(x, 1) for x in talk)) >= 3,
                      'quiet=%.2f talk max=%.2f distinct=%d' % (max(quiet), max(talk), len(set(round(x, 1) for x in talk))))
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_02_speaking.png'))
                zoom(pg, pg.evaluate('SeroCompanion.info()'), 'lifelike_02_speaking_zoom.png', face=True)
                pg.wait_for_function('window._spDone', timeout=20000)
                check('speakTTS resolves when the clip ends', pg.evaluate('window._spDone') == 'ended', pg.evaluate('window._spDone'))

                # app speak(): /api/tts sentence by sentence through the avatar, then dedupe of an identical caption
                n0 = len(tts_calls)
                pg.evaluate("t => SeroSim.renderTurn(t)", turn(speak='Hello, I am right here with you. Let us take this one step at a time.'))
                pg.wait_for_function("() => document.getElementById('caption').classList.contains('on')", timeout=20000)
                mo = sample(pg, 'mouth', 24, 120)
                try: pg.wait_for_function("() => !document.getElementById('caption').classList.contains('on')", timeout=25000)
                except Exception: pass
                calls = tts_calls[n0:]
                check('app speak() -> /api/tts per sentence (0 then 1), lip-synced', [c.get('sentence') for c in calls] == [0, 1] and calls[0].get('coach') == 'main' and max(mo) > 0.2,
                      [(c.get('sentence'), c.get('coach')) for c in calls])
                n1 = len(tts_calls)
                pg.evaluate("t => SeroSim.renderTurn(t)", turn(speak='Hello, I am right here with you. Let us take this one step at a time.'))
                pg.wait_for_timeout(900)
                check('identical consecutive caption is not spoken again', len(tts_calls) == n1, len(tts_calls) - n1)

                # emotions + gestures
                pg.evaluate("() => { SeroCompanion.emote('happy'); SeroCompanion.gesture('wave', 2.4); }")
                pg.wait_for_timeout(1200)
                info = pg.evaluate('SeroCompanion.info()')
                smile = pg.evaluate("() => SeroCompanion.stage.main.head.mtAvatar.mouthSmile.applied")
                check('emotion -> blendshape mood (happy smile) + wave gesture', info['mood'] == 'happy' and smile > 0.1 and info['gesture'] == 'wave', 'mood=%s smile=%.2f g=%s' % (info['mood'], smile, info['gesture']))
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_03_wave.png'))
                zoom(pg, info, 'lifelike_03_wave_zoom.png')
                pg.wait_for_timeout(2200)
                for g in ['thumbs', 'nod', 'handup', 'point']:
                    pg.evaluate("g => SeroCompanion.gesture(g, 1.5)", g); pg.wait_for_timeout(500)
                check('gestures thumbs/nod/handup/point accepted', pg.evaluate('SeroCompanion.info().gesture') == 'point' and not errors, errors[:2])
                pg.evaluate("() => SeroCompanion.pointAt(0.3, 0.4, 8)")
                try: pg.wait_for_function("() => document.querySelector('.sero-life .sero-ping').classList.contains('on')", timeout=15000)
                except Exception: pass
                pt = pg.evaluate("() => [SeroCompanion.info().gesture, document.querySelector('.sero-life .sero-ping').classList.contains('on')]")
                check('pointAt -> point gesture + ping', pt[0] == 'point' and pt[1], pt)
                pg.wait_for_timeout(900); pg.screenshot(path=os.path.join(SHOTS, 'lifelike_04_point_at.png'))
                pg.wait_for_timeout(6000)

                # walking: walk cycle from walking.fbx, synced to cadence
                # knee forward/back of the hips in the avatar's own frame (metres): swings with the gait
                legs = "() => { const a = SeroCompanion.stage.main.head.armature, k = a.getObjectByName('LeftLeg').getWorldPosition(new SeroCompanion.stage.camera.position.constructor()), h = a.getObjectByName('Hips').getWorldPosition(k.clone()); return a.worldToLocal(k).z - a.worldToLocal(h).z; }"
                pg.wait_for_timeout(2500); still = sample(pg, legs, 12, 70, raw=True)
                menu_click(pg, '#walkBtn'); pg.wait_for_timeout(2200)
                walk = sample(pg, legs, 14, 70, raw=True)
                info = pg.evaluate('SeroCompanion.info()')
                check('walking plays the walk cycle (leg swing)', info['walking'] and (max(walk) - min(walk)) > 0.12 and (max(walk) - min(walk)) > 1.8 * (max(still) - min(still)),
                      'still=%.3f walk=%.3f' % (max(still) - min(still), max(walk) - min(walk)))
                ts1 = info['walkTimeScale']
                pg.evaluate("() => { const c = document.getElementById('cadence'); c.value = 150; c.dispatchEvent(new Event('input')); }"); pg.wait_for_timeout(400)
                ts2 = pg.evaluate('SeroCompanion.info().walkTimeScale')
                check('walk speed follows step cadence', ts2 > ts1 * 1.3, '104 spm -> %.2f, 150 spm -> %.2f' % (ts1, ts2))
                pg.evaluate("() => { const c = document.getElementById('cadence'); c.value = 104; c.dispatchEvent(new Event('input')); }")
                pg.wait_for_timeout(900)
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_05_walking.png'))
                zoom(pg, pg.evaluate('SeroCompanion.info()'), 'lifelike_05_walking_zoom.png')
                menu_click(pg, '#walkBtn'); pg.wait_for_timeout(2000)
                check('stops walking when the user stops', not pg.evaluate('SeroCompanion.info().walking'))

                # head yaw: world-locked -> slides out of view, edge arrow
                set_yaw(pg, 100); pg.wait_for_timeout(2000)
                info = pg.evaluate('SeroCompanion.info()')
                check('head yaw moves the mentor off-screen + edge arrow', info['offscreen'] and info['edge'], 'nx=%.2f edge=%s' % (info['main']['nx'], info['edge']))
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_06_head_turned.png'))
                set_yaw(pg, 0); pg.wait_for_timeout(1500)
                info = pg.evaluate('SeroCompanion.info()')
                check('back in view when the head returns', not info['offscreen'] and not info['edge'])

                # specialist pop-in: a second avatar walks in from the left (2 avatars max)
                pg.evaluate("() => { SeroSim.busy = true; SeroSim.handoff('kade'); }")   # busy: the app's 45 s auto-dismiss waits (slow SwiftShader loads)
                pg.wait_for_function("() => { const i = SeroCompanion.info(); return i.coachLoaded; }", timeout=180000)
                walking_in = pg.evaluate('SeroCompanion.info().coachWalking')
                pg.wait_for_timeout(1200)
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_07_coach_walking_in.png'))
                try: pg.wait_for_function("() => { const c = SeroCompanion.stage.coach; return c && !c.nav; }", timeout=60000)
                except Exception: print('  coach state:', pg.evaluate("() => { const c = SeroCompanion.stage.coach; return c && [c.loaded, !!c.nav, c.pos, c.nav && c.nav.to]; }"))
                pg.wait_for_timeout(1500)
                info = pg.evaluate('SeroCompanion.info()')
                persons = pg.evaluate("() => SeroCompanion.stage.world.children.filter(o => /^person:/.test(o.name)).length")
                check('coach pop-in shows 2 avatars (KADE = MetaHuman mh_kade, walked in from the left)', info['avatars'] == 2 and persons == 2 and info['coachName'] == 'KADE'
                      and info['coachAvatar'] == 'mh_kade' and walking_in, info)
                check('both avatars on screen, coach left of main', info['coach'] and 0 < info['coach']['x'] < info['main']['x'] < 1400, (info['coach'] and round(info['coach']['x']), round(info['main']['x'])))
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_08_coach_popin.png'))
                pg.evaluate("() => SeroSim.handoff('mind')")      # another specialist replaces KADE: still max 2
                pg.wait_for_function("() => SeroCompanion.info().coachLoaded && SeroCompanion.info().coachName === 'Aiyana'", timeout=180000)
                persons = pg.evaluate("() => SeroCompanion.stage.world.children.filter(o => /^person:/.test(o.name)).length")
                check('replacing the specialist keeps at most 2 avatars', persons == 2, persons)
                pg.evaluate("() => { SeroSim.busy = false; SeroSim.handoff('main'); }")
                pg.wait_for_function("() => !SeroCompanion.info().coach", timeout=60000)
                check('coach walks off and is disposed', pg.evaluate('SeroCompanion.info().avatars') == 1)

                # web search: indicator + thinking pose, then a source chip with the turn
                pg.evaluate("() => SeroSim.webStatus('searching: weather in Dublin tomorrow')")
                pg.wait_for_timeout(500)
                check('"searching the web" indicator + thinking mood', pg.evaluate("() => document.getElementById('webInd').classList.contains('on')")
                      and pg.evaluate('SeroCompanion.info().emotion') == 'thinking', pg.inner_text('#webInd'))
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_09_searching.png'))
                pg.evaluate("() => SeroSim.webStatus(null)")
                pg.evaluate("t => SeroSim.renderTurn(t)", turn(speak='Tomorrow looks dry, around 14 degrees.', sources=[{'title': 'Met Eireann forecast', 'url': 'https://www.met.ie/forecasts/dublin'}, {'title': 'x', 'url': 'javascript:alert(1)'}]))
                pg.wait_for_timeout(600)
                chip = pg.evaluate("() => [document.getElementById('sources').classList.contains('on'), [...document.querySelectorAll('#sources a')].map(a => a.textContent)]")
                check('source chip shows http(s) sources only', chip[0] and chip[1] == ['met.ie'], chip)
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_10_sources.png'))
                check('indicator hidden after the search', not pg.evaluate("() => document.getElementById('webInd').classList.contains('on')"))

                # the five spec mentors are MetaHuman GLBs (mh_<id>.glb, 43-69 MB: SwiftShader takes minutes to load each); the cartoon-hero
                # props / bone sculpting / glamour of the retired roster do not apply to them
                tiles, sty, gend = [], {}, {}
                for mid in ['nova', 'kade', 'hale', 'sage', 'vessa']:
                    pg.evaluate("m => SeroCompanion.setLook({ name: m.toUpperCase(), preset: 'mentor-' + m })", mid)
                    pg.wait_for_function("m => { const i = SeroCompanion.info(); return i.cast === m && i.loaded; }", arg=mid, timeout=420000)
                    pg.wait_for_timeout(2500)
                    zoom(pg, pg.evaluate('SeroCompanion.info()'), 'lifelike_mentor_%s.png' % mid)
                    tiles.append((mid, pg.evaluate('SeroCompanion.info().avatar')))
                    sty[mid] = pg.evaluate('SeroCompanion.info().style'); gend[mid] = pg.evaluate('SeroCompanion.info().gender')
                check('5 spec mentors cast on their own MetaHuman avatars', all(a == 'mh_' + m for m, a in tiles), tiles)
                check('body gender reported for the voice (NOVA, HALE F; KADE, SAGE, VESSA M)',
                      gend == {'nova': 'F', 'kade': 'M', 'hale': 'F', 'sage': 'M', 'vessa': 'M'}, gend)
                check('no cartoon props / glamour on the MetaHuman mentors, no page errors',
                      all(not sty[m]['props'] and sty[m]['kg'] == 0 for m in sty) and not errors, ({m: (sty[m]['props'], sty[m]['kg']) for m in sty}, errors[:2]))
                try:
                    from PIL import Image
                    ims = [Image.open(os.path.join(SHOTS, 'lifelike_mentor_%s.png' % m)) for m, _ in tiles]
                    sheet = Image.new('RGB', (sum(i.width for i in ims), max(i.height for i in ims)))
                    x = 0
                    for im in ims: sheet.paste(im, (x, 0)); x += im.width
                    sheet.save(os.path.join(SHOTS, 'lifelike_mentors.png'))
                except Exception as e:
                    print('  (no contact sheet: %s)' % e)
                pg.evaluate("() => SeroCompanion.setLook(SeroSim.mascot)")
                pg.wait_for_function("() => SeroCompanion.info().cast === 'main' && SeroCompanion.info().loaded", timeout=420000)

                # life-size placement (default, user's choice 2026-11: 2 m away, to the left): a real-size mentor, camera at the wearer's eye height, the glasses' 36 deg optics
                pl = pg.evaluate("() => SeroLifelike.setPlacement({ mode: 'life', dist: 2, eyeHeight: 1.62 })"); pg.wait_for_timeout(2500)
                lf = pg.evaluate("""() => { const st = SeroCompanion.stage, m = st.main, c = st.camera, i = SeroCompanion.info(), a = c.aspect;
                    const vf = 2 * Math.atan(Math.tan(18 * Math.PI / 180) / Math.hypot(a, 1)) * 180 / Math.PI;
                    return { fov: c.fov, want: vf, z: m.pos.z, x: m.pos.x, camY: c.position.y, close: i.closeup, offscreen: i.offscreen, edge: i.edge,
                      head: st.project(m.pos.clone().setY(m.height * 0.93)).ny }; }""")
                check('life-size: mentor 2 m away at real scale, camera at eye height, FOV = 36 deg diagonal, no zoom, in view',
                      pl['mode'] == 'life' and abs(lf['fov'] - lf['want']) < 0.05 and abs(lf['z'] + 2) < 0.02 and abs(lf['camY'] - 1.62) < 1e-3
                      and lf['close'] == 0 and -1 < lf['head'] < 1 and not lf['offscreen'] and not lf['edge'], lf)
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_12_lifesize_ahead.png'))
                pg.evaluate("() => SeroCompanion.update({ headPitch: -22 })"); pg.wait_for_timeout(2500)
                dn = pg.evaluate("() => { const st = SeroCompanion.stage, m = st.main; return { hips: st.project(m.pos.clone().setY(m.height * 0.5)).ny, offscreen: SeroCompanion.info().offscreen }; }")
                check('life-size: looking down shows the body (head-tracked, world-locked)', -1 < dn['hips'] < 1 and not dn['offscreen'], dn)
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_13_lifesize_down.png'))
                pg.evaluate("() => SeroCompanion.update({ headPitch: 0 })")
                stored = pg.evaluate("() => [localStorage.getItem('sero.lifelike.placement'), localStorage.getItem('sero.lifelike.dist')]")
                check('life-size placement stored', stored == ['"life"', '2'], stored)
                pg.evaluate("() => SeroLifelike.setPlacement({ mode: 'framed' })"); pg.wait_for_timeout(1500)

                # waveguide view: only the lit mentor + HUD
                menu_click(pg, '#wgBtn'); pg.wait_for_timeout(1200)
                pg.screenshot(path=os.path.join(SHOTS, 'lifelike_11_waveguide.png'))
                menu_click(pg, '#wgBtn')

                check('no page errors overall', not errors, errors[:4])
            finally:
                b.close()
    finally:
        srv.terminate()
        try: srv.wait(8)
        except Exception: srv.kill()
    bad = [r for r in RESULTS if not r[1]]
    print('\n%d/%d passed' % (len(RESULTS) - len(bad), len(RESULTS)))
    return 1 if bad else 0


def window_alias(pg):
    return pg.evaluate('window.SeroCompanion === window.SeroLifelike')


def sample(pg, what, n, ms, raw=False):
    js = what if raw else "() => SeroCompanion.info().%s" % what
    out = []
    for _ in range(n):
        out.append(float(pg.evaluate(js) or 0)); pg.wait_for_timeout(ms)
    return out


def set_yaw(pg, v):
    pg.evaluate("v => { const y = document.getElementById('yaw'); y.value = v; y.dispatchEvent(new Event('input')); }", v)


def zoom(pg, info, name, face=False):
    """Inspection close-up: the same live scene with the mentor framed large (portrait view), so face/material quality can be judged."""
    pg.evaluate("f => { const o = SeroCompanion.stage.opts; window._lay = [o.topNdc, o.feetNdc, o.xNdc]; Object.assign(o, f ? { topNdc: 0.75, feetNdc: -3.9, xNdc: 0 } : { topNdc: 0.85, feetNdc: -0.85, xNdc: 0 }); }", face)
    pg.wait_for_timeout(1800)
    pg.screenshot(path=os.path.join(SHOTS, name), clip={'x': 450, 'y': 0, 'width': 500, 'height': 760})
    pg.evaluate("() => { const o = SeroCompanion.stage.opts; [o.topNdc, o.feetNdc, o.xNdc] = window._lay; }")
    pg.wait_for_timeout(600)


if __name__ == '__main__':
    sys.exit(main())
