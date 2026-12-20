"""Live lip-sync on the film clip, demo clips that finish, and early speech (2026-11-25).

Runs against the running sim server (127.0.0.1:8790, real /api/tts). Headless Chrome, fake camera.
  python sim/tests/uitest_lipsync.py
"""
import json, os, sys, time
from playwright.sync_api import sync_playwright
BASE = 'http://127.0.0.1:%s/' % os.environ.get('SERO_PORT', '8790')
R = []


def check(name, ok, detail=''):
    R.append(bool(ok)); print(('PASS ' if ok else 'FAIL ') + name + (('  - ' + str(detail)) if detail else ''), flush=True)


with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', headless=True, args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
                                                                   '--autoplay-policy=no-user-gesture-required', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
    try:
        ctx = b.new_context(viewport={'width': 1280, 'height': 800}, permissions=['camera', 'microphone'])
        pg = ctx.new_page(); pg.set_default_timeout(180000); errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and '404' not in m.text and 'XNNPACK' not in m.text and errors.append('console: ' + m.text[:200]))
        pg.goto(BASE + 'index.html?noonboard')
        pg.wait_for_function('window.SeroCompanion && SeroCompanion.info && SeroCompanion.info().loaded', timeout=180000)
        pg.evaluate("() => { const e = document.getElementById('proOn'); if (e) e.checked = false; }")
        pg.wait_for_function('SeroCompanion.stage && SeroCompanion.stage.cinema && SeroCompanion.stage.cinema.active', timeout=120000)
        av = pg.evaluate('SeroCompanion.stage.cinema.avatar')
        check('film clips active', True, av)
        check('talk loop carries a mouth track', pg.evaluate('!!SeroCompanion.stage.cinema._track()'))
        # ---- lip-sync: plan a real TTS sentence, then follow it (on a light page: no 3D scene, timers on time)
        lp = ctx.new_page(); lp.on('pageerror', lambda e: errors.append(str(e)))
        lp.goto(BASE + '_lipsync_test.html?av=' + av); lp.wait_for_function('window.ready', timeout=30000); lp.evaluate('ready')
        res = lp.evaluate("""async () => {
          const r = await (await fetch('./api/tts', {method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({text: 'Okay, let us breathe in slowly, hold it, and now let it all go, nice and easy, feeling your shoulders drop as you breathe out.', coach: 'main', sentence: 0})})).json();
          const bin = atob(r.audio_b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
          const buf = await new OfflineAudioContext(1, 48000, 48000).decodeAudioData(u.buffer);
          cin.lipBegin(buf);                                  // warm-up (first call compiles)
          const t0 = performance.now(); cin.lipBegin(buf); const ms = performance.now() - t0;
          const clock = { get currentTime() { return performance.now() / 1000; } };
          await new Promise(r => setTimeout(r, 1500));       // the talk clip loads
          cin.lipGo(clock);
          const S = cin.lip.S, fps = cin.lip.fps, dur = cin.lip.dur, out = [];
          const corr = (a, b) => { const n = a.length, ma = a.reduce((x, y) => x + y, 0) / n, mb = b.reduce((x, y) => x + y, 0) / n; let s = 0, sa = 0, sb = 0;
            for (let i = 0; i < n; i++) { s += (a[i] - ma) * (b[i] - mb); sa += (a[i] - ma) ** 2; sb += (b[i] - mb) ** 2; } return s / Math.sqrt(sa * sb + 1e-9); };
          const { L, C, j0, path } = cin.lip, N = C.length, Ls = Array.from(L);
          let plain = 0; for (let k = 0; k < 12; k++) { const s0 = Math.floor(k * N / 12); plain += corr(Ls, Ls.map((_, i) => C[(s0 + i) % N])) / 12; }
          const synced = corr(Ls, Ls.map((_, i) => C[(j0 + path[i]) % N]));
          for (;;) {
            await new Promise(r => setTimeout(r, 100));
            const L = cin.lip; if (!L) break; const v = cin.vids[cin.front], i = (clock.currentTime - L.t0) * fps;
            if (i >= S.length - 1) break;
            let err = S[Math.floor(i)] % dur - v.currentTime; if (err > dur / 2) err -= dur; if (err < -dur / 2) err += dur;
            out.push({ err, rate: v.playbackRate, paused: v.paused });
          }
          cin.lipEnd();
          const holds = S.reduce((a, s, i) => a + (i && s - S[i - 1] < 1e-4 ? 1 : 0), 0);
          return { ms, frames: S.length, secs: buf.duration, holds, samples: out, plain, synced };
        }""")
        check('mouth follows the voice far better than the plain loop', res['synced'] > res['plain'] + 0.3, 'loudness~lips correlation %.2f (plain loop %.2f)' % (res['synced'], res['plain']))
        errs = sorted(abs(s['err']) for s in res['samples'])
        med = errs[len(errs) // 2] if errs else 9
        check('lip plan computed fast (%d live frames vs the talk loop)' % res['frames'], res['ms'] < 400, '%.0f ms' % res['ms'])
        check('plan pauses the lips on the voice pauses', res['holds'] > 3, '%d held frames' % res['holds'])
        check('video follows the plan (median error < 0.1 s)', med < 0.1 and len(errs) > 20, 'median %.3f s over %d samples, rates %s, paused %d%%' % (
            med, len(errs), sorted(set(round(s['rate'], 1) for s in res['samples'])), 100 * sum(s['paused'] for s in res['samples']) / max(1, len(errs))))
        # ---- while the lips are steered (pauses included) the film clip stays up: the 3D body must never show
        sv = pg.evaluate("""async () => {
          const st = SeroCompanion.stage, cin = st.cinema, m = st.main;
          const r = await (await fetch('./api/tts', {method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({text: 'Okay. Breathe in, slowly, and hold it... then let it all go, nice and easy, and rest.', coach: 'main', sentence: 0})})).json();
          const bin = atob(r.audio_b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
          const buf = await new OfflineAudioContext(1, 48000, 48000).decodeAudioData(u.buffer);
          cin.lipBegin(buf); await new Promise(r => setTimeout(r, 2500));
          const clock = { get currentTime() { return performance.now() / 1000; } }; cin.lipGo(clock);
          let shown3d = 0, n = 0, paused = 0; const end = performance.now() + buf.duration * 1000 + 1200;   // + the gap after the sentence
          let ended = false;
          while (performance.now() < end) {
            await new Promise(r => setTimeout(r, 33)); cin.tick(1 / 30);   // the overlay logic at 30 Hz (software GL draws ~1 fps here)
            if (!ended && cin.lip && (clock.currentTime - cin.lip.t0) > buf.duration) { cin.lipEnd(); ended = true; }
            n++; if (m.group && m.group.visible) shown3d++; if (cin.vids[cin.front].paused) paused++;
          }
          return { n, shown3d, paused };
        }""")
        check('3D body stays hidden through lip-sync pauses and the gap after a sentence', sv['n'] > 5 and sv['shown3d'] == 0 and sv['paused'] > 0, sv)
        # ---- a demo clip is not cut off by the speech that follows it
        dm = pg.evaluate("""async () => {
          const cin = SeroCompanion.stage.cinema, ex = Object.keys(cin.idx).find(k => k.startsWith('ex_') && cin.idx[k].loop);
          if (!ex) return { ex: null };
          cin.playFor(ex, 3); await new Promise(r => setTimeout(r, 300));
          cin.playLoop('talk'); cin.stop();                   // what "On it!" did: speech start + stopSpeech
          const during = cin.loop; await new Promise(r => setTimeout(r, 3600));
          return { ex, during, after: cin.loop };
        }""")
        check('demo keeps playing while the mentor speaks', dm['ex'] and dm['during'] == dm['ex'], dm)
        check('after the demo the waiting loop takes over', dm['ex'] and dm['after'] == 'talk', dm)
        # ---- early speech: the first sentence is voiced before the turn is done
        calls = []

        def on_turn(route):
            parts = ['Great question.', 'Great question. Start with five minutes of easy walking.',
                     'Great question. Start with five minutes of easy walking. Then add some leg swings']
            lines = [{'status': 'thinking'}] + [{'partial_speak': x} for x in parts] + [{'turn': {
                'speak': 'Great question. Start with five minutes of easy walking. Then add some leg swings and ankle circles.',
                'coach': 'main', 'hud': [], 'mascot': {'emotion': 'calm', 'gesture': 'nod'}}, 'meta': {'mode': 'test'}}]
            route.fulfill(status=200, content_type='application/x-ndjson', body=''.join(json.dumps(x) + '\n' for x in lines))

        pg.route('**/api/turn', on_turn)
        pg.on('request', lambda r: r.url.endswith('/api/tts') and calls.append(json.loads(r.post_data or '{}').get('text')))
        pg.evaluate("() => { SeroSim.voiceOn = true; SeroSim.activeCoach = 'main'; SeroSim.turn({ text: 'How should I warm up before a run?' }); }")
        pg.wait_for_timeout(9000)
        acks = {'Hmm, let me think about that.', 'Good question, give me a second.', 'Okay, let me gather my thoughts.', 'Okay, one moment.',
                'Mm, let me think.', 'Got it, let me put this together.', 'Alright, give me a moment to think.'}   # app.js ACKS (2026-12-05)
        said = [c for c in calls if c and c not in acks]
        check('early speech: each sentence synthesised once, in order', said[:3] == ['Great question.', 'Start with five minutes of easy walking.',
                                                                                   'Then add some leg swings and ankle circles.'], said)
        check('no page errors', not errors, errors[:3])
    finally:
        b.close()
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
