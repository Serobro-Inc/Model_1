"""UI test: webcam eye tracking (sim/web/eyetrack.js) + fNIRS panel (sim/web/fnirs_panel.js).

Uses a REAL face (public-domain NASA portrait, tests/assets/face_conrad.jpg) with the irises moved left/right/up/down
and a closed-eye frame (tests/make_eye_frames.py):
  1. Chrome fake webcam = eyes.y4m (--use-file-for-fake-video-capture): face + iris landmarks found, the iris
     coordinate changes direction between the left/right segments, and a blink is detected on the closed-eye frames.
  2. A canvas stream that shows the gaze frame matching each calibration dot (synthetic user): the 9-point
     calibration completes, the validation error is reported, gaze x/y follow the eyes, and the turn sensors use the eye gaze.
  3. fNIRS panel: switch the source to Tufts replay, the plot draws, and the turn's sensors.fnirs comes from the replay.
ONE headless Chrome (channel='chrome'), closed at the end. Own mock server on port 8798.

  python sim/tests/uitest_eyetrack.py
"""
import json, os, shutil, subprocess, sys, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
PORT = int(os.environ.get('SERO_EYE_TEST_PORT', '8798'))
BASE = 'http://127.0.0.1:%d/' % PORT
SHOTS = os.path.join(HERE, 'shots')
os.makedirs(SHOTS, exist_ok=True)
RESULTS = []
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass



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
    RESULTS.append((name, bool(ok)))
    print(('PASS ' if ok else 'FAIL ') + name + (('  - ' + str(detail)) if detail != '' else ''), flush=True)


def wait_for(pg, js, timeout=30, arg=None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            v = pg.evaluate(js, arg) if arg is not None else pg.evaluate(js)
            if v:
                return v
        except Exception:
            pass
        time.sleep(0.25)
    return None


# Page-side synthetic user: a canvas shows the gaze frame that matches the calibration dot / a requested gaze.
SYNTH_JS = r"""
async (frames) => {
  const imgs = {};
  await Promise.all(Object.entries(frames).map(([k, f]) => new Promise(res => { const i = new Image(); i.onload = () => { imgs[k] = i; res(); }; i.onerror = res; i.src = '/__eyeframes/' + f; })));
  const c = document.createElement('canvas'); c.width = 640; c.height = 480; const g = c.getContext('2d');
  const W = { cur: '0,0', mode: 'dot' };
  window.__synth = W;
  // screen target -> iris shift: the camera faces the user (not mirrored), so looking at screen-right moves the irises to image-left
  const DX = [-6, -3, 0, 3, 6], DY = [-3, -1.5, 0, 1.5, 3];
  const near = (v, arr) => arr.reduce((a, b) => Math.abs(b - v) < Math.abs(a - v) ? b : a);
  const keyFor = (fx, fy) => near(-(fx - 0.5) / 0.4 * 6, DX) + ',' + near((fy - 0.5) / 0.4 * 3, DY);
  W.keyFor = keyFor;
  const tick = () => {
    if (W.mode === 'dot') {
      const o = document.getElementById('eyeCal'), d = o && o.classList.contains('on') && o.querySelector('.dot');
      if (d && d.style.left) W.cur = keyFor(parseFloat(d.style.left) / innerWidth, parseFloat(d.style.top) / innerHeight);
    }
    const im = imgs[W.cur] || imgs['0,0']; if (im) g.drawImage(im, 0, 0, 640, 480);
    requestAnimationFrame(tick);
  };
  tick();
  W.stream = c.captureStream(30);
  return Object.keys(imgs).length;
}
"""


def main():
    tmp = tempfile.mkdtemp(prefix='sero_eye_')
    frames_dir = os.path.join(tmp, 'frames')
    subprocess.check_call([sys.executable, os.path.join(HERE, 'make_eye_frames.py'), frames_dir], stdout=subprocess.DEVNULL)
    meta = json.load(open(os.path.join(frames_dir, 'frames.json')))
    data = os.path.join(tmp, 'data')
    os.makedirs(data)
    env = dict(os.environ, SERO_PORT=str(PORT), SERO_DATA_DIR=data, SERO_MOCK='1', PYTHONIOENCODING='utf-8')
    srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = None
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(BASE + 'api/info', timeout=1).read(); break
            except Exception:
                time.sleep(0.1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=True, args=[
                '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required',
                '--use-file-for-fake-video-capture=' + meta['y4m']])
            ctx = browser.new_context(viewport={'width': 1280, 'height': 720})
            pg = ctx.new_page()
            logs = []
            pg.on('console', lambda m: logs.append(m.type + ': ' + m.text) if m.type in ('error', 'warning') else None)
            pg.on('pageerror', lambda e: logs.append('pageerror: ' + str(e)))

            def frames_route(route):
                name = os.path.basename(urllib.request.url2pathname(route.request.url.split('/__eyeframes/')[1]))
                p = os.path.join(frames_dir, name)
                if os.path.isfile(p):
                    route.fulfill(status=200, body=open(p, 'rb').read(), headers={'Content-Type': 'image/png'})
                else:
                    route.fulfill(status=404, body='')
            pg.route('**/__eyeframes/**', frames_route)
            turns = []

            def turn_route(route):
                try:
                    turns.append(json.loads(route.request.post_data or '{}'))
                except Exception:
                    turns.append({})
                t = {'speak': 'ok', 'hud': [], 'coach': 'main', 'mascot': {'emotion': 'calm', 'gesture': 'none', 'point_at': None},
                     'exercise': None, 'remember': [], 'followup_s': None, 'safety': None}
                route.fulfill(status=200, body=json.dumps({'turn': t, 'derived': {'states': []}, 'meta': {'mode': 'mock'}}) + '\n',
                              headers={'Content-Type': 'application/x-ndjson'})
            pg.route('**/api/turn', turn_route)
            pg.goto(BASE + '?noonboard', wait_until='domcontentloaded')
            ok = wait_for(pg, '() => !!(window.SeroEyeTrack && window.SeroFnirs && window.SeroSim)', 20)
            check('modules loaded (SeroEyeTrack, SeroFnirs)', ok)
            check('Eyes (eye tracking) button + EYE chip in the HUD', pg.evaluate("() => !!document.getElementById('eyeBtn') && document.getElementById('eyeChip').textContent.includes('EYE')"),
                  pg.evaluate("() => (document.getElementById('eyeChip')||{}).textContent"))

            # ---------------- 1) fake webcam (y4m): landmarks, iris direction, blink
            t0 = time.time()
            st = pg.evaluate("async () => { try { await SeroEyeTrack.start(); return SeroEyeTrack.state(); } catch (e) { return {error: String(e)}; } }")
            check('eye tracking starts on the fake webcam', st.get('running'), st.get('error') or ('model+camera in %.1f s' % (time.time() - t0)))
            face = wait_for(pg, '() => SeroEyeTrack.state().face && SeroEyeTrack.state().raw', 30)
            check('face landmarks + iris found on the real face video', bool(face), face)
            pg.evaluate("""() => { window.__raw = []; window.__blinks = [];
                SeroEyeTrack.on('raw', r => __raw.push([performance.now(), r.u, r.ear, r.blink]));
                SeroEyeTrack.on('blink', b => __blinks.push(b)); }""")
            time.sleep(15.5)     # > 2 loops of the 6.6 s clip
            raw = pg.evaluate('() => __raw')
            blinks = pg.evaluate('() => __blinks')
            us = sorted(r[1] for r in raw if r[3] is None or r[3] < 0.4)
            lo, hi = (us[len(us) // 10], us[-len(us) // 10 - 1]) if len(us) > 20 else (0, 0)
            # the fake camera is 10 fps; headless Chrome's CPU landmarker on a busy laptop does ~2-8 fps
            check('iris tracked at video rate', len(raw) > 30, '%d frames in 15 s, %s fps' % (len(raw), pg.evaluate('() => SeroEyeTrack.state().fps')))
            # the clip alternates iris at image-left (-6 px) and image-right (+6 px): u must form two separated groups
            check('gaze x changes direction between the left/right frames (iris u spread)', hi - lo > 0.06, 'u p10 %.3f  p90 %.3f  (spread %.3f, eye-width units)' % (lo, hi, hi - lo))
            blinkmax = max([r[3] or 0 for r in raw] or [0])
            earmin = min([r[2] for r in raw] or [1])
            check('blink detected on the closed-eye frames', len(blinks) >= 1, '%d blinks, max eyeBlink %.2f, min EAR %.3f' % (len(blinks), blinkmax, earmin))
            pp = pg.evaluate('() => SeroEyeTrack.state()')
            check('pupil / iris estimate reported (mm or an honest note)', (pp['pupil_mm'] and 1.5 <= pp['pupil_mm'] <= 8.5) or bool(pp['pupil_note']),
                  '%s mm, conf %s, note: %s, distance %s mm' % (pp['pupil_mm'], pp['pupil_conf'], pp['pupil_note'], pp['dist_mm']))

            # ---------------- 2) synthetic user via canvas stream: deterministic left/right + calibration
            n = pg.evaluate(SYNTH_JS, meta['frames'])
            check('synthetic gaze frames loaded', n >= 25, n)
            pg.evaluate("async () => { SeroEyeTrack.stop(); await SeroEyeTrack.start(window.__synth.stream); }")
            wait_for(pg, '() => SeroEyeTrack.state().face', 20)

            def mean_u(key, secs=1.2):
                pg.evaluate("k => { __synth.mode = 'fixed'; __synth.cur = k; __raw = []; }", key)
                time.sleep(0.5)
                pg.evaluate("() => { __raw = []; }")
                time.sleep(secs)
                r = pg.evaluate('() => __raw')
                return (sum(x[1] for x in r) / len(r)) if r else None, len(r)
            uL, nL = mean_u('-6,0')
            uC, _ = mean_u('0,0')
            uR, nR = mean_u('6,0')
            check('iris u: image-left < centre < image-right (monotonic)', uL is not None and uR is not None and uL < uC < uR,
                  'u(-6px)=%.4f u(0)=%.4f u(+6px)=%.4f (%d/%d frames)' % (uL or 0, uC or 0, uR or 0, nL, nR))
            pg.evaluate("() => { __synth.mode = 'closed-test'; __synth.cur = 'closed'; __blinks = []; }")
            time.sleep(0.8)
            pg.evaluate("() => { __synth.cur = '0,0'; }")
            time.sleep(0.8)
            cb = pg.evaluate('() => __blinks')
            check('blink event on the closed-eye still frame', len(cb) >= 1, cb)

            pg.evaluate("() => { __synth.mode = 'dot'; }")
            t0 = time.time()
            cal_pts = int(os.environ.get('SERO_EYE_CAL_POINTS', '13'))
            res = pg.evaluate("n => SeroEyeTrack.calibrate({points: n, frames: 14, settle_ms: 450, timeout_ms: 3000})", cal_pts)
            acc = res.get('accuracy') or {}
            check('%d-point calibration completes with synthetic targets' % cal_pts, res.get('ok') and len(res.get('points', [])) == cal_pts,
                  '%s samples, fit err %s px, %.1f s%s' % (res.get('samples'), res.get('fit_err_px'), time.time() - t0, '' if res.get('ok') else ' ' + str(res.get('error'))))
            check('validation reports mean error in px and degrees', 'mean_err_px' in acc and 'mean_err_deg' in acc,
                  'mean error %s px = %s deg on %d check points (%s)' % (acc.get('mean_err_px'), acc.get('mean_err_deg'), len(acc.get('points', [])), acc.get('note')))
            pg.screenshot(path=os.path.join(SHOTS, 'eyetrack_after_cal.png'))

            # accuracy + jitter of the live (filtered) gaze on held synthetic gazes: 9 grid frames incl. off-calibration points.
            # A synthetic frame (dx, dy) stands for the screen point fx = 0.5 - dx/6*0.4, fy = 0.5 + dy/3*0.4.
            # held-out gazes: none of them is a calibration dot of the 9-point or the 13-point layout
            ACC_KEYS = ['3,0', '-3,0', '0,-1.5', '0,1.5', '-6,-1.5', '6,1.5', '3,-3', '-3,3', '-6,1.5']
            acc_rows = []
            for k in ACC_KEYS:
                dx, dy = (float(x) for x in k.split(','))
                tx, ty = (0.5 - dx / 6 * 0.4) * 1280, (0.5 + dy / 3 * 0.4) * 720
                pg.evaluate("k => { __synth.mode = 'fixed'; __synth.cur = k; window.__gz = []; if (!window.__gzOn) { window.__gzOn = 1; SeroEyeTrack.on('gaze', g => (window.__gz || []).push([g.x, g.y])); } }", k)
                time.sleep(1.2)
                pg.evaluate("() => { window.__gz = []; }")
                time.sleep(1.5)
                gz = pg.evaluate('() => window.__gz')
                if len(gz) < 3:
                    acc_rows.append((k, None, None)); continue
                mx, my = sum(g[0] for g in gz) / len(gz), sum(g[1] for g in gz) / len(gz)
                jit = (sum((g[0] - mx) ** 2 + (g[1] - my) ** 2 for g in gz) / len(gz)) ** 0.5
                acc_rows.append((k, ((mx - tx) ** 2 + (my - ty) ** 2) ** 0.5, jit))
            good = [r for r in acc_rows if r[1] is not None]
            mean_err = sum(r[1] for r in good) / max(1, len(good)); mean_jit = sum(r[2] for r in good) / max(1, len(good))
            max_err = max([r[1] for r in good] or [0])
            print('ACCURACY ' + json.dumps({'mean_err_px': round(mean_err, 1), 'max_err_px': round(max_err, 1), 'jitter_px': round(mean_jit, 2),
                                            'per_point': {r[0]: (round(r[1], 1) if r[1] is not None else None) for r in acc_rows}}), flush=True)
            check('live gaze accuracy on 9 held-out gazes (mean error < 45 px, jitter < 6 px)', len(good) == len(ACC_KEYS) and mean_err < 45 and mean_jit < 6,
                  'mean %.1f px, max %.1f px, jitter %.2f px' % (mean_err, max_err, mean_jit))

            def gaze_for(key):
                pg.evaluate("k => { __synth.mode = 'fixed'; __synth.cur = k; }", key)
                time.sleep(1.3)
                return pg.evaluate('() => ({s: SeroEyeTrack.state(), g: Object.assign({}, SeroSim.gaze), ring: [parseFloat(gaze.style.left), parseFloat(gaze.style.top)]})')
            gl = gaze_for('6,0')      # irises image-right -> user looks to screen-LEFT
            gr = gaze_for('-6,0')     # -> screen-right
            gu = gaze_for('0,-3')     # irises up -> screen top
            gd = gaze_for('0,3')
            check('EYE chip LOCKED after calibration', (gr['s']['locked'] or gu['s']['locked']) and pg.evaluate("() => document.getElementById('eyeChip').textContent") == 'EYE · LOCKED',
                  pg.evaluate("() => document.getElementById('eyeChip').textContent"))
            check('gaze x follows the eyes (left frame < right frame) in S.gaze', gl['g']['x'] < 0.4 < 0.6 < gr['g']['x'], 'S.gaze.x left %.2f right %.2f' % (gl['g']['x'], gr['g']['x']))
            check('gaze y follows the eyes (up < down)', gu['g']['y'] < gd['g']['y'], 'S.gaze.y up %.2f down %.2f (locked %s/%s, conf %s/%s, fps %s)' % (
                gu['g']['y'], gd['g']['y'], gu['s']['locked'], gd['s']['locked'], gu['s']['conf'], gd['s']['conf'], gd['s']['fps']))
            check('gaze ring follows the eye gaze', gl['ring'][0] < 640 < gr['ring'][0], 'ring x %.0f -> %.0f' % (gl['ring'][0], gr['ring'][0]))
            pg.mouse.move(1200, 650)
            time.sleep(0.3)
            gm = pg.evaluate('() => Object.assign({}, SeroSim.gaze)')
            check('mouse ignored while the eyes are LOCKED', gm['y'] > 0.6, gm)
            time.sleep(0.6)
            fx = pg.evaluate('() => SeroEyeTrack.state()')
            check('fixation detected on a steady gaze (I-VT)', fx['fixations'] >= 1 and fx['fix_ms'] > 300, 'fixations %d, current fix %d ms, saccades %d' % (fx['fixations'], fx['fix_ms'], fx['saccades']))

            # ---------------- 2b) double blink = click at the gaze point (in-page only)
            # timing logic, frame-rate independent: closures as (start, end) ms
            logic = pg.evaluate("""() => { const D = SeroEyeTrack._DoubleBlink, run = (cl, sens) => { const d = new D(); return cl.map(([a, b]) => !!d.closure(a, b, sens || 'normal')); };
                return { dbl: run([[0, 200], [450, 650]]), single: run([[0, 200]]), long: run([[0, 1300], [1500, 1700]]), slow: run([[0, 200], [1400, 1600]]),
                         flick: run([[0, 20], [200, 400]]), cool: run([[0, 200], [450, 650], [900, 1100], [1300, 1500]]),
                         after: run([[0, 200], [450, 650], [2100, 2300], [2500, 2700]]), highSlow: run([[0, 200], [950, 1150]], 'high') }; }""")
            check('double-blink timing: two blinks 250 ms apart -> click on the 2nd', logic['dbl'] == [False, True], logic['dbl'])
            check('double-blink timing: single / long closure / too slow / flicker -> no click',
                  not any(logic['single'] + logic['long'] + logic['slow'] + logic['flick']), {k: logic[k] for k in ('single', 'long', 'slow', 'flick')})
            check('double-blink timing: cooldown blocks an immediate repeat, allows one later', logic['cool'] == [False, True, False, False] and logic['after'] == [False, True, False, True],
                  {k: logic[k] for k in ('cool', 'after')})
            fps_now = pg.evaluate('() => SeroEyeTrack.state().fps')
            if fps_now < 4:
                print('SKIP end-to-end blink-click cases: landmarker at %s fps on this machine right now (needs >= 4 to resolve 350 ms closures)' % fps_now, flush=True)
            if os.environ.get('SERO_EYE_SKIP_BLINK') != '1' and fps_now >= 4:
                pg.evaluate("""() => { const b = document.createElement('button'); b.id = '__eyeBtnT'; b.textContent = 'TARGET';
                    Object.assign(b.style, {position: 'fixed', left: '540px', top: '290px', width: '200px', height: '140px', zIndex: 120});
                    window.__tclicks = []; b.addEventListener('click', e => __tclicks.push([e.clientX, e.clientY, performance.now()])); document.body.appendChild(b);
                    window.__dbl = []; SeroEyeTrack.on('doubleblink', d => __dbl.push(d)); window.__clk = []; SeroEyeTrack.on('click', d => __clk.push(d));
                    SeroEyeTrack.blinkClick(true, 'high'); }""")
                # headless Chrome runs the landmarker at ~6-8 fps (+-150 ms per closure); 'high' = the widest timing window
                # blink pattern player: [['closed', ms], ['0,0', ms], ...] on the synthetic camera
                PLAY = """async seq => { __synth.mode = 'fixed'; for (const [k, ms] of seq) { __synth.cur = k; await new Promise(r => setTimeout(r, ms)); } __synth.cur = '0,0'; }"""

                def blink_case(seq, settle=1.6):
                    pg.evaluate("() => { __synth.mode = 'fixed'; __synth.cur = '0,0'; }")
                    time.sleep(1.4)                                   # steady centre gaze before the blinks
                    n0 = pg.evaluate('() => __tclicks.length')
                    pg.evaluate(PLAY, seq)
                    time.sleep(settle)
                    return pg.evaluate('() => __tclicks.length') - n0

                st0 = pg.evaluate('() => SeroEyeTrack.state()')
                check('double-blink click is ON after calibration (default)', st0.get('blink_click') is True, {k: st0.get(k) for k in ('blink_click', 'blink_sens', 'blink_thr')})
                ui = pg.evaluate("() => { SeroEyeTrack.openPanel(); return {ck: !!document.getElementById('eyeBlinkClick') && document.getElementById('eyeBlinkClick').checked, sens: (document.getElementById('eyeBlinkSens')||{}).value}; }")
                pg.evaluate("() => document.getElementById('eyePanel').classList.remove('on')")
                check('Eyes panel: "Double-blink to click" toggle + sensitivity', ui.get('ck') is True and ui.get('sens') == 'high', ui)
                n_single = blink_case([['closed', 250]])
                check('single blink does NOT click', n_single == 0, '%d clicks' % n_single)
                n_long = blink_case([['closed', 1300]])
                check('long eye closure (1.3 s) does NOT click', n_long == 0, '%d clicks' % n_long)
                n_dbl = blink_case([['closed', 350], ['0,0', 330], ['closed', 350]])
                clk = pg.evaluate('() => __clk.slice(-1)[0] || null')
                tc = pg.evaluate('() => __tclicks.slice(-1)[0] || null')
                check('double blink clicks the button under the gaze', n_dbl == 1 and clk and (clk.get('target') or {}).get('id') == '__eyeBtnT',
                      'clicks %d, event %s, at %s' % (n_dbl, clk, tc[:2] if tc else None))
                pulse = pg.evaluate("() => !!document.querySelector('.eyePulse') || __clk.length > 0")
                check('gaze cursor ring + click pulse shown', pg.evaluate("() => !!document.getElementById('eyeCursor')") and pulse)
                # cooldown: a second double blink right after the first must not click again
                pg.evaluate(PLAY, [['closed', 350], ['0,0', 330], ['closed', 350]])
                pg.evaluate(PLAY, [['0,0', 150], ['closed', 250], ['0,0', 280], ['closed', 250]])
                time.sleep(1.2)
                n_cd = pg.evaluate('() => __clk.length')
                check('cooldown: back-to-back double blinks give ONE click', n_cd == 2, '%d click events total (1 from the previous case + 1 now)' % n_cd)
                time.sleep(1.0)
                n_after = blink_case([['closed', 350], ['0,0', 330], ['closed', 350]])
                check('after the cooldown a double blink clicks again', n_after == 1, '%d clicks' % n_after)
                pg.evaluate("() => SeroEyeTrack.blinkClick(false)")
                n_off = blink_case([['closed', 350], ['0,0', 330], ['closed', 350]])
                check('toggle OFF: double blink does not click', n_off == 0, '%d clicks' % n_off)
                pg.evaluate("() => { SeroEyeTrack.blinkClick(true); document.getElementById('__eyeBtnT').remove(); }")
                pg.screenshot(path=os.path.join(SHOTS, 'eyetrack_blinkclick.png'))

            # ---------------- 3) fNIRS panel: switch source, plot, turn payload
            menu_click(pg, '#sensBtn')
            pg.wait_for_selector('#fnSrc', state='visible', timeout=10000)
            pg.select_option('#fnSrc', 'tufts')
            pg.select_option('#fnSpeed', '16')
            got = wait_for(pg, '() => SeroFnirs.state().n_samples > 40 && SeroFnirs.block()', 20)
            check('fNIRS panel: Tufts replay streams', bool(got), json.dumps(got)[:200] if got else pg.evaluate('() => SeroFnirs.state()'))
            painted = pg.evaluate("""() => { const c = document.getElementById('fnPlot'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
                let blue = 0, orange = 0; for (let i = 0; i < d.length; i += 4) { if (d[i+2] > 180 && d[i] < 90) blue++; if (d[i] > 180 && d[i+2] < 70 && d[i+1] < 120) orange++; } return {blue, orange}; }""")
            check('fNIRS plot draws left (blue) + right (orange) traces', painted['blue'] > 50 and painted['orange'] > 50, painted)
            check('fNIRS panel shows load/stress bars, n-back ground truth and the citation',
                  pg.inner_text('#fnLoad') != '-' and 'n-back level' in pg.inner_text('#fnTruth').lower() and 'Huang' in pg.inner_text('#fnCredit'),
                  pg.inner_text('#fnTruth') + ' | load ' + pg.inner_text('#fnLoad'))
            check('auto generator paused while the replay drives the sliders', pg.evaluate("() => document.getElementById('autoFnirs').disabled && !document.getElementById('autoFnirs').checked"))
            pg.screenshot(path=os.path.join(SHOTS, 'fnirs_panel.png'))
            turns.clear()
            pg.evaluate("() => { SeroSim.turn({text: 'how am I doing?'}); }")
            t_end = time.time() + 8
            while not turns and time.time() < t_end:
                time.sleep(0.2)
            sens = (turns[0] if turns else {}).get('sensors') or {}
            check('turn sensors.fnirs comes from the real replay', str((sens.get('fnirs') or {}).get('source', '')).startswith('replay:tufts'), json.dumps(sens.get('fnirs'))[:220])
            check('turn sensors.gaze comes from the eye tracker (camera-frame fractions)', (sens.get('gaze') or {}).get('source') == 'eyetrack'
                  and 0 <= sens['gaze']['x'] <= 1, sens.get('gaze'))
            pg.select_option('#fnSrc', 'hot2000')
            got = wait_for(pg, "() => { const b = SeroFnirs.block(); return b && b.source.startsWith('replay:hot2000') && SeroFnirs.state().n_samples > 20 && b; }", 20)
            check('fNIRS panel: switch to HOT-2000 headset replay', bool(got), json.dumps(got)[:200] if got else '')
            pg.select_option('#fnSrc', 'off')
            off = wait_for(pg, "() => !SeroFnirs.active() && !document.getElementById('autoFnirs').disabled", 10)
            check('fNIRS panel: back to sliders restores the generator', bool(off))
            pg.evaluate('() => SeroEyeTrack.stop()')
            check('stop releases the eye camera (chip OFF, mouse gaze again)', wait_for(pg, "() => document.getElementById('eyeChip').textContent === 'EYE · OFF' && !SeroEyeTrack.locked()", 5))
            errs = [l for l in logs if 'pageerror' in l]
            check('no page errors', not errs, errs[:5])
            ctx.close()
            browser.close()
            browser = None
    finally:
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        srv.terminate()
        try:
            srv.wait(5)
        except Exception:
            srv.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d/%d passed' % (len(RESULTS) - len(bad), len(RESULTS)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
