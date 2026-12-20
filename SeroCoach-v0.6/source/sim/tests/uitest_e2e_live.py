"""HUMAN-LIKE end-to-end QA of the Sero Coach simulator against the REAL brain (Anthropic API + web search + neural TTS).

A person types varied real questions into the glasses HUD (facts, weather, news, maths, recipe, translation, reminder,
shopping list, "what am I looking at?", stress, a spiritual question, a how-to). For every turn it checks:
  * the answer appears as a caption and (when the model sent HUD items) as HUD cards / labels
  * the neural voice plays THROUGH the avatar: lifelike speakTTS called, clip ended, lip-sync visemes moved
  * web answers show the source chip; the mentor emotes / gestures with a valid value
  * no repetition across turns (token Jaccard < 0.6), no page errors; latency to first caption + first audio is logged
Then it opens every panel (More sheet, Companion designer, Forge, Inner Gym, Memory, Settings, Sensors with the real fNIRS
replay plot, Eyes panel + calibration overlay, Captions) and the waveguide view + INMO Air3 1920x1080 lens layout, and
checks the toolbar fits with 30 px corner insets at 1100 / 1400 / 1920 px.

Uses a running server on SERO_E2E_PORT (default 8800) or starts one (SERO_DATA_DIR = sim/tests/_qa_data). The live Q&A part
is SKIPPED when the server runs without an API key (mock brain); the panel / layout checks still run.
ONE headless Chrome (channel='chrome', SwiftShader WebGL, fake camera = street scene clip), closed at the end.
Never touches the user's Chrome or port 9223.

  python sim/tests/uitest_e2e_live.py            -> screenshots sim/tests/shots/e2e_*.png, transcript shots/e2e_transcript.json
  python sim/tests/uitest_e2e_live.py --quick    -> only 4 questions
  python sim/tests/uitest_e2e_live.py --panels   -> panels + layout only (no Q&A)
"""
import json, os, re, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
SHOTS = os.path.join(HERE, 'shots')
DATA = os.environ.get('SERO_DATA_DIR') or os.path.join(HERE, '_qa_data')
PORT = int(os.environ.get('SERO_E2E_PORT', '8800'))
BASE = 'http://127.0.0.1:%d/' % PORT
os.makedirs(SHOTS, exist_ok=True); os.makedirs(DATA, exist_ok=True)
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
RESULTS = []

QUESTIONS = [
    ('fact', "What's the tallest mountain in Africa, and how high is it?"),
    ('weather', "What's the weather like in Singapore today?"),
    ('news', "Any big technology news this week?"),
    ('maths', "Quick one: what's 17 percent of 2,340?"),
    ('recipe', "Give me an easy vegetarian dinner idea with chickpeas, just the main steps."),
    ('translation', "How do I say 'where is the train station?' in Japanese?"),
    ('reminder', "Remind me to call my mum in 20 minutes."),
    ('shopping', "Add oat milk, bananas and coffee beans to my shopping list."),
    ('vision', "What am I looking at right now?"),
    ('stress', "I'm really stressed about my presentation tomorrow, my chest feels tight with nerves."),
    ('spiritual', "Honestly, what do you think gives a life meaning?"),
    ('howto', "How do I fix a flat bike tyre?"),
    ('recall', "Thanks. What's on my shopping list again?"),
]
WEB_KINDS = {'weather', 'news'}          # these must come with a source chip (the model searches the web)


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + (('  - ' + str(detail)) if detail not in ('', None) else ''), flush=True)


def info():
    try:
        return json.loads(urllib.request.urlopen(BASE + 'api/info', timeout=3).read())
    except Exception:
        return None


def toks(s):
    return set(re.findall(r"[a-z0-9']+", (s or '').lower()))


def jaccard(a, b):
    A, B = toks(a), toks(b)
    return len(A & B) / max(1, len(A | B))


def shot(pg, path, **kw):
    """Screenshot that tolerates very slow software-GL frames (SwiftShader can take seconds per frame while speaking)."""
    try:
        pg.screenshot(path=path, timeout=120000, **kw); return path
    except Exception as e:
        print('  (screenshot skipped: %s)' % str(e).splitlines()[0][:80]); return None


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


# in-page instrumentation: tee /api/turn streams (timings + final turn), wrap speakTTS (calls, results, mouth movement)
INIT = r"""
(() => {
  window.__turns = []; window.__tts = []; window.__mouth = 0;
  const of = window.fetch;
  window.fetch = async function (u, o) {
    const r = await of.apply(this, arguments);
    try {
      if (String(u).includes('api/turn')) {
        const rec = { t0: performance.now(), first: null, done: null, turn: null, meta: null, statuses: [] }; window.__turns.push(rec);
        const rd = r.clone().body.getReader(), dec = new TextDecoder(); let buf = '';
        (async () => { for (;;) { const { value, done } = await rd.read(); if (done) break; buf += dec.decode(value, { stream: true }); let i;
          while ((i = buf.indexOf('\n')) >= 0) { const ln = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (!ln) continue; let m; try { m = JSON.parse(ln); } catch (e) { continue; }
            if (m.status) rec.statuses.push(m.status); if (m.partial_speak && rec.first == null) rec.first = performance.now(); if (m.turn) { rec.turn = m.turn; rec.meta = m.meta; } } }
          if (buf.trim()) { try { const m = JSON.parse(buf); if (m.turn) { rec.turn = m.turn; rec.meta = m.meta; } } catch (e) {} }
          rec.done = performance.now(); })();
      }
    } catch (e) { /* never break the app */ }
    return r;
  };
  const hook = () => {
    const c = window.SeroCompanion; if (!c || !c.speakTTS || c.__hooked) return; c.__hooked = true; const orig = c.speakTTS;
    c.speakTTS = async (o, who) => { const e = { t: performance.now(), who: who || 'main', end: null, res: null, mouth: 0, n: (o.words || []).length }; window.__tts.push(e); window.__curTTS = e;
      try { e.res = await orig(o, who); } catch (err) { e.res = 'error: ' + err.message; throw err; } finally { e.end = performance.now(); } return e.res; };
  };
  setInterval(hook, 200);
  const tick = () => { try { const st = window.SeroCompanion && SeroCompanion.stage, p = st && st.speakerP, e = window.__curTTS;
      if (p && e && e.end == null) e.mouth = Math.max(e.mouth, p.visemePeak || 0); } catch (err) {} requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
})();
"""


def wait_quiet(pg, secs=150):
    """A person waits until the mentor has finished talking before asking the next thing."""
    t_end = time.time() + secs
    while time.time() < t_end:
        if pg.evaluate("() => !SeroSim.busy && window.__tts.every(e => e.end != null) && !document.getElementById('caption').classList.contains('on')"):
            return True
        time.sleep(0.5)
    return False


def ask(pg, kind, q, prev, errors, live_log):
    wait_quiet(pg)
    n0 = pg.evaluate('window.__turns.length'); k0 = pg.evaluate('window.__tts.length')
    pg.focus('#say'); pg.keyboard.type(q, delay=12); t_sent = pg.evaluate('performance.now()'); pg.keyboard.press('Enter')
    shot_mid = None; t_end = time.time() + 240
    # 1) wait for the turn to finish streaming
    while time.time() < t_end:
        r = pg.evaluate('n => window.__turns[n] && window.__turns[n].done != null', n0)
        if r: break
        time.sleep(0.4)
    rec = pg.evaluate('n => window.__turns[n] || null', n0) or {}
    turn = rec.get('turn') or {}
    speak = (turn.get('speak') or '').strip()
    # 2) while speaking: caption + HUD + sources state, one mid-speech screenshot
    cap_ok = None; hud_n = 0; src = []
    t2 = time.time() + 180          # SwiftShader frames are slow: long answers take a while to finish playing
    while time.time() < t2:
        st = pg.evaluate("""k => ({ tts: window.__tts.slice(k), cap: document.getElementById('caption').classList.contains('on') ? document.getElementById('caption').textContent : '',
            cards: document.querySelectorAll('#cards .card.on, #labels .label.on').length,
            src: [...document.querySelectorAll('#sources.on a')].map(a => a.textContent) })""", k0)
        if st['cap'] and cap_ok is None: cap_ok = st['cap']
        hud_n = max(hud_n, st['cards']); src = src or st['src']
        if st['tts'] and shot_mid is None and time.time() > 0:
            pg.wait_for_timeout(1200)
            shot_mid = os.path.join(SHOTS, 'e2e_q%02d_%s.png' % (len(prev) + 1, kind)); shot(pg, shot_mid)
            st2 = pg.evaluate("() => ({cards: document.querySelectorAll('#cards .card.on, #labels .label.on').length, src: [...document.querySelectorAll('#sources.on a')].map(a => a.textContent), cap: document.getElementById('caption').textContent})")
            hud_n = max(hud_n, st2['cards']); src = src or st2['src']; cap_ok = cap_ok or st2['cap']
        if not speak: break
        if st['tts'] and all(e['end'] is not None for e in st['tts']) and not pg.evaluate("() => document.getElementById('caption').classList.contains('on')"):
            break
        time.sleep(0.25)
    tts = pg.evaluate('k => window.__tts.slice(k)', k0)
    if shot_mid is None:
        shot_mid = os.path.join(SHOTS, 'e2e_q%02d_%s.png' % (len(prev) + 1, kind)); shot(pg, shot_mid)
    first_cap = (rec.get('first') - t_sent) / 1000 if rec.get('first') else None
    t_turn = (rec.get('done') - t_sent) / 1000 if rec.get('done') else None
    first_audio = (tts[0]['t'] - t_sent) / 1000 if tts else None
    mouth = max([e['mouth'] for e in tts] or [0])
    m = turn.get('mascot') or {}
    srcs = turn.get('sources') or []
    sim = max([jaccard(speak, p) for p in prev] or [0])
    row = {'kind': kind, 'q': q, 'speak': speak, 'hud': [h.get('text') for h in (turn.get('hud') or [])], 'coach': turn.get('coach'),
           'emotion': m.get('emotion'), 'gesture': m.get('gesture'), 'exercise': (turn.get('exercise') or {}).get('type') if turn.get('exercise') else None,
           'sources': [s.get('url') for s in srcs][:3], 'source_chip': src, 'statuses': rec.get('statuses', [])[:6],
           'first_caption_s': first_cap and round(first_cap, 2), 'turn_s': t_turn and round(t_turn, 2), 'first_audio_s': first_audio and round(first_audio, 2),
           'tts_clips': len(tts), 'tts_results': [e['res'] for e in tts], 'mouth_peak': round(mouth, 2), 'max_similarity_prev': round(sim, 2),
           'mode': (rec.get('meta') or {}).get('mode'), 'tools': (rec.get('meta') or {}).get('tools'), 'shot': shot_mid}
    live_log.append(row)
    tag = '[%s] ' % kind
    print('\n  Q: %s\n  A: %s\n  HUD: %s | coach=%s emo=%s gest=%s | src=%s | caption %.1fs, turn %.1fs, audio %s s' % (
        q, speak, row['hud'], row['coach'], row['emotion'], row['gesture'], src, first_cap or -1, t_turn or -1, row['first_audio_s']), flush=True)
    check(tag + 'answer arrived (spoken line)', bool(speak), rec.get('statuses'))
    check(tag + 'caption shows the answer', bool(cap_ok) and (cap_ok.strip()[:20] in speak or speak[:20] in cap_ok), (cap_ok or '')[:60])
    if turn.get('hud'):
        check(tag + 'HUD items rendered (%d sent)' % len(turn['hud']), hud_n >= 1, hud_n)
    check(tag + 'neural voice played through the avatar (speakTTS ended)', tts and all(e['res'] == 'ended' for e in tts), row['tts_results'])
    check(tag + 'lip-sync visemes moved', mouth > 0.2, row['mouth_peak'])
    if kind in WEB_KINDS or srcs:
        check(tag + 'web sources chip shown', len(src) >= 1, (srcs[:2], src))
    check(tag + 'mentor emotion/gesture valid', m.get('emotion') in ('happy', 'calm', 'concerned', 'excited', 'thinking', 'proud', 'playful')
          and (m.get('gesture') or 'none') in ('wave', 'point', 'thumbs', 'nod', 'breathe', 'cheer', 'none'), (m.get('emotion'), m.get('gesture')))
    check(tag + 'no repetition of earlier answers (Jaccard < 0.6)', sim < 0.6, round(sim, 2))
    check(tag + 'no page errors', not errors, errors[-3:])
    if pg.evaluate("() => document.getElementById('exercise').classList.contains('on')"):
        pg.wait_for_timeout(2500); shot(pg, os.path.join(SHOTS, 'e2e_exercise.png')); pg.evaluate("() => document.getElementById('exStop').click()")
    if pg.evaluate("() => document.getElementById('safety').classList.contains('on')"):
        shot(pg, os.path.join(SHOTS, 'e2e_safety.png')); pg.evaluate("() => document.getElementById('safetyX').click()")
    return speak


def layout_checks(b, scene):
    """Toolbar fits inside the 30 px corner insets at several widths and on the INMO Air3 lens (1920x1080)."""
    for W, H in [(1100, 700), (1400, 820), (1920, 1080)]:
        ctx = b.new_context(viewport={'width': W, 'height': H}, permissions=['camera', 'microphone'])
        pg = ctx.new_page(); pg.add_init_script("localStorage.setItem('sero.onboarded','true')")
        pg.goto(BASE + 'index.html?noonboard'); pg.wait_for_function('window.SeroSim && document.getElementById("capBtn") && document.getElementById("eyeBtn")', timeout=30000)
        r = pg.evaluate("""() => { const q = id => document.getElementById(id).getBoundingClientRect(), b = q('bar');
            const ids = ['mic', 'say', 'send', 'capBtn', 'eyeBtn', 'lookBtn', 'moreBtn'];
            return { l: b.left, r: b.right, bot: b.bottom, inside: ids.every(i => { const k = q(i); return k.left >= b.left && k.right <= b.right && k.height > 30 && k.height < 50; }),
                     oneRow: new Set(ids.map(i => Math.round(q(i).top / 8))).size <= 2 }; }""")
        check('toolbar fits at %dx%d with 30 px insets (one row, all 7 controls inside)' % (W, H),
              r['l'] >= 30 and r['r'] <= W - 30 and r['bot'] <= H - 29 and r['inside'] and r['oneRow'], r)
        if W == 1920:
            pg.wait_for_function('window.SeroCompanion && SeroCompanion.info && SeroCompanion.info().loaded', timeout=240000); pg.wait_for_timeout(2000)
            menu_click(pg, '#wgBtn'); pg.wait_for_timeout(1200)
            shot(pg, os.path.join(SHOTS, 'e2e_air3_waveguide_1920.png'))
            bg = pg.evaluate("() => getComputedStyle(document.getElementById('cam')).opacity")
            check('INMO Air3 1920x1080 waveguide view: camera hidden (black = see-through)', bg == '0', bg)
            menu_click(pg, '#wgBtn')
        ctx.close()


def panels(pg, errors):
    pg.evaluate("() => SeroSim.openMore()"); pg.wait_for_timeout(600)
    shot(pg, os.path.join(SHOTS, 'e2e_more_menu.png'))
    ids = pg.evaluate("() => [...document.querySelectorAll('#more .mi')].map(b => b.id)")
    check('More sheet holds Walk, Waveguide, Voice, Sensors, Companion, Forge, Inner Gym, Memory, Settings',
          ids == ['walkBtn', 'wgBtn', 'voiceBtn', 'sensBtn', 'designBtn', 'forgeBtn', 'gymBtn', 'memBtn', 'setBtn'], ids)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    check('Esc closes the More sheet', not pg.evaluate("() => document.getElementById('more').classList.contains('on')"))
    for sel, pane, fname in [('#designBtn', 'pDesign', 'e2e_panel_designer.png'), ('#forgeBtn', 'pForge', 'e2e_panel_forge.png'), ('#gymBtn', 'pGym', 'e2e_panel_innergym.png'),
                            ('#memBtn', 'pMemory', 'e2e_panel_memory.png'), ('#setBtn', 'pSettings', 'e2e_panel_settings.png')]:
        menu_click(pg, sel); pg.wait_for_timeout(2500 if pane in ('pDesign', 'pForge') else 1200)
        ok = pg.evaluate("p => document.getElementById('modal').classList.contains('on') && document.getElementById(p).classList.contains('on')", pane)
        extra = ''
        if pane == 'pMemory':
            extra = pg.evaluate("() => document.querySelectorAll('#memList .mem').length")
        if pane == 'pGym':
            extra = pg.evaluate("() => document.querySelectorAll('#gTracks .track').length")
        if pane == 'pForge':
            extra = pg.evaluate("() => document.querySelectorAll('#fMentors .mcard').length")
        shot(pg, os.path.join(SHOTS, fname))
        check('panel %s opens from the More sheet' % pane, ok, extra)
        pg.evaluate("() => document.getElementById('modalX').click()"); pg.wait_for_timeout(400)
    # Sensors drawer with the real fNIRS replay plot
    menu_click(pg, '#sensBtn'); pg.wait_for_selector('#fnSrc', state='visible', timeout=60000)
    pg.select_option('#fnSrc', 'tufts'); pg.select_option('#fnSpeed', '16')
    t_end = time.time() + 25
    while time.time() < t_end and not pg.evaluate("() => window.SeroFnirs && SeroFnirs.state().n_samples > 60"):
        time.sleep(0.5)
    pg.wait_for_timeout(1500)
    shot(pg, os.path.join(SHOTS, 'e2e_panel_sensors_fnirs.png'))
    check('Sensors drawer: real fNIRS replay plot streaming', pg.evaluate("() => SeroFnirs.state().n_samples") > 60 and pg.inner_text('#fnLoad') != '-', pg.inner_text('#fnLoad'))
    pg.select_option('#fnSrc', 'off'); pg.evaluate("() => document.getElementById('drawerX').click()"); pg.wait_for_timeout(400)
    # Eyes: panel + calibration overlay (fake camera has no face: the overlay is shown, then cancelled)
    pg.evaluate("() => setTimeout(() => document.getElementById('eyeBtn').click(), 0)"); pg.wait_for_timeout(1500)
    shot(pg, os.path.join(SHOTS, 'e2e_panel_eyes.png'))
    check('Eyes panel opens from the HUD pill', pg.evaluate("() => document.getElementById('eyePanel').classList.contains('on')"))
    try:
        pg.evaluate("() => { window.__cal = SeroEyeTrack.start().then(() => SeroEyeTrack.calibrate({points: 9, timeout_ms: 2500})).catch(e => 'err ' + e.message); }")
        t_end = time.time() + 30
        while time.time() < t_end and not pg.evaluate("() => { const o = document.getElementById('eyeCal'); return !!o && o.classList.contains('on'); }"):
            time.sleep(0.3)
        pg.wait_for_timeout(1500)
        shot(pg, os.path.join(SHOTS, 'e2e_eyes_calibration.png'))
        check('Eyes calibration overlay shows the target dot', pg.evaluate("() => { const o = document.getElementById('eyeCal'); return !!o && o.classList.contains('on'); }"))
    finally:
        pg.keyboard.press('Escape'); pg.wait_for_timeout(800)
        pg.evaluate("() => { try { SeroEyeTrack.stop(); } catch (e) {} const p = document.getElementById('eyePanel'); p && p.classList.remove('on'); const o = document.getElementById('eyeCal'); o && o.classList.remove('on'); }")
    # Captions
    pg.evaluate("() => document.getElementById('capBtn').click()"); pg.wait_for_timeout(1500)
    on = pg.evaluate("() => document.getElementById('dlyCaps').classList.contains('on')")
    shot(pg, os.path.join(SHOTS, 'e2e_captions.png'))
    check('Captions toggle from the HUD pill (or reports no speech recognition)', on or 'no speech' in (pg.get_attribute('#capBtn', 'data-tip') or ''), pg.get_attribute('#capBtn', 'data-tip'))
    if on:
        pg.evaluate("() => document.getElementById('capBtn').click()"); pg.wait_for_timeout(300)
    errs = [e for e in errors if 'speech' not in e.lower()]
    check('no page errors while using the panels', not errs, errs[-3:])


def main():
    quick = '--quick' in sys.argv; panels_only = '--panels' in sys.argv
    from uitest_lifelike import scene_y4m
    scene = scene_y4m(os.path.join(HERE, '_uitest_data', 'scene_street.y4m'))
    srv = None
    if not info():
        env = dict(os.environ, SERO_PORT=str(PORT), SERO_DATA_DIR=DATA)
        srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(120):
            if info(): break
            time.sleep(0.25)
    inf = info()
    check('server reachable on :%d' % PORT, bool(inf))
    live = bool(inf and inf.get('key_present') and not inf.get('mock'))
    if not live:
        print('SKIP live Q&A: the server has no API key (mock brain). Panels and layout are still checked.')
    errors, transcript = [], []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel='chrome', headless=True, args=[
                '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--use-file-for-fake-video-capture=' + scene,
                '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required'])
            try:
                if not panels_only:
                    layout_checks(b, scene)
                ctx = b.new_context(viewport={'width': 1400, 'height': 820}, permissions=['camera', 'microphone'])
                pg = ctx.new_page()
                pg.add_init_script(INIT); pg.add_init_script("localStorage.setItem('sero.onboarded','true')")
                pg.on('pageerror', lambda e: errors.append(str(e)))
                pg.on('console', lambda m: m.type == 'error' and not any(x in m.text for x in ('404', 'XNNPACK', 'favicon')) and errors.append('console: ' + m.text[:200]))
                t0 = time.time()
                pg.goto(BASE + 'index.html?noonboard')
                pg.wait_for_function('window.SeroCompanion && window.SeroSim && SeroSim.coaches.length > 0', timeout=30000)
                pg.evaluate("() => { document.getElementById('proOn').checked = false; }")
                pg.wait_for_function('window.SeroCompanion && SeroCompanion.info && SeroCompanion.info().loaded', timeout=240000)
                pg.wait_for_timeout(2500)
                check('lifelike mentor loaded in %.0f s, sneakers on' % (time.time() - t0), pg.evaluate('SeroCompanion.info().shoes') == 2)
                pg.mouse.move(700, 330)
                shot(pg, os.path.join(SHOTS, 'e2e_00_start.png'))
                if live and not panels_only:
                    qs = QUESTIONS[:4] if quick else QUESTIONS
                    prev = []
                    for kind, q in qs:
                        prev.append(ask(pg, kind, q, prev, errors, transcript))
                        pg.wait_for_timeout(800)
                    lat = [r['first_audio_s'] for r in transcript if r['first_audio_s']]
                    if lat:
                        print('\nlatency to first audio: min %.1f s, median %.1f s, max %.1f s' % (min(lat), sorted(lat)[len(lat) // 2], max(lat)))
                    with open(os.path.join(SHOTS, 'e2e_transcript.json'), 'w', encoding='utf-8') as fh:
                        json.dump(transcript, fh, indent=1, ensure_ascii=False)
                panels(pg, errors)
                ctx.close()
            finally:
                b.close()
    finally:
        if srv:
            srv.terminate()
            try: srv.wait(10)
            except Exception: srv.kill()
    ok = sum(1 for r in RESULTS if r[1])
    print('\n%d/%d checks passed. Screenshots: %s' % (ok, len(RESULTS), SHOTS))
    for n, good, d in RESULTS:
        if not good: print('  FAILED:', n, '-', str(d)[:200])
    sys.exit(0 if ok == len(RESULTS) else 1)


if __name__ == '__main__':
    main()
