"""Motion library quality pass: plays every library motion on a mentor (3D body, film clips off), samples the joints in the
mentor's body frame ~10x per second and takes 4 frames per clip, then flags clips that look broken.

    python sim/tests/motion_qa.py [mentor=NOVA] [id ...]   -> sim/tests/shots/motion_qa/<id>.png, report.json, sheet_NN.png

Checks (body frame: +x the mentor's left, +y up, +z forward; metres):
  floor     a foot sinks > 6 cm below its standing height
  collapse  hips below 45 cm for > 30% of the clip (fine for sitting / lying / floor exercises: FLOOR_OK)
  crossed   the left foot is right of the right foot by > 6 cm for > 25% of the clip (legs crossed / twisted)
  knee_back a bent knee points backwards (behind the hip-ankle line by > 4 cm) in > 10% of samples
  pop       a joint moves faster than 6 m/s between two samples (a snap / glitch)
  still     hands and feet move < 8 cm in total (the clip does nothing visible)
"""
import json, os, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); SIM = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'shots', 'motion_qa'); os.makedirs(OUT, exist_ok=True)
PORT = int(os.environ.get('SERO_QA_PORT', '8805')); BASE = 'http://127.0.0.1:%d/' % PORT
DATA = os.path.join(HERE, '_motion_qa_data'); os.makedirs(DATA, exist_ok=True)
args = sys.argv[1:]
MENTOR = args[0] if args and not args[0].islower() else 'NOVA'
ONLY = [a for a in args if a.islower()]
FLOOR_OK = {'sit_down', 'sit_idle', 'lie_down', 'get_up', 'crawl', 'plank', 'pushups', 'situps', 'kneel', 'burpees', 'meditate',
            'stand_up', 'squats', 'pick_up', 'put_down', 'garden_dig', 'thinker_pose', 'row_boat', 'handstand', 'cartwheel', 'stretch_legs',
            'deadlift', 'lunges', 'swim'}
JOINTS = ['Hips', 'LeftUpLeg', 'LeftLeg', 'LeftFoot', 'RightUpLeg', 'RightLeg', 'RightFoot', 'LeftHand', 'RightHand', 'Head']

SAMPLE_JS = """async ([id, joints]) => {
  const st = SeroCompanion.stage, m = st.main, A = m.armature, V = m.pos.constructor;
  const frame = () => { const out = {}, c = Math.cos(-m.yaw), s = Math.sin(-m.yaw);
    for (const n of joints) { const b = A.getObjectByName(n); if (!b) continue; const w = b.getWorldPosition(new V()).sub(m.pos);
      out[n] = [+(w.x * c + w.z * s).toFixed(3), +w.y.toFixed(3), +(-w.x * s + w.z * c).toFixed(3)]; }   // into the body frame
    return out; };
  const rest = frame();
  if (st.coach) { st.dismissCoach(); await new Promise(r => setTimeout(r, 4000)); }
  const r = await SeroCompanion.playMotion(id, 'main'); if (!r) return { error: 'did not start' };
  const S = []; const t0 = performance.now();
  await new Promise(res => { const iv = setInterval(() => { S.push(Object.assign(frame(), { t: performance.now() })); if (performance.now() - t0 > r.dur * 1000 + 300) { clearInterval(iv); res(); } }, 100); });
  return { rest, samples: S, dur: r.dur };
}"""


def metrics(mid, d):
    rest, S = d['rest'], d['samples']
    if not S: return {'error': 'no samples'}
    n = len(S); f = {}
    fy0 = min(rest['LeftFoot'][1], rest['RightFoot'][1])
    fmin = min(min(s['LeftFoot'][1], s['RightFoot'][1]) for s in S)
    if fmin < fy0 - 0.06: f['floor'] = round(fy0 - fmin, 3)
    low = sum(1 for s in S if s['Hips'][1] < 0.45) / n
    if low > 0.3 and mid not in FLOOR_OK: f['collapse'] = round(low, 2)
    cross = sum(1 for s in S if s['LeftFoot'][0] < s['RightFoot'][0] - 0.06) / n
    if cross > 0.25: f['crossed'] = round(cross, 2)
    kb = 0
    for s in S:
        for side in ('Left', 'Right'):
            h, k, a = s[side + 'UpLeg'], s[side + 'Leg'], s[side + 'Foot']
            mz = h[2] + (a[2] - h[2]) * ((h[1] - k[1]) / max(1e-3, h[1] - a[1]))   # hip-ankle line at the knee's height
            bend = ((h[0] - k[0]) ** 2 + (h[1] - k[1]) ** 2 + (h[2] - k[2]) ** 2) ** .5 + ((k[0] - a[0]) ** 2 + (k[1] - a[1]) ** 2 + (k[2] - a[2]) ** 2) ** .5 - \
                   ((h[0] - a[0]) ** 2 + (h[1] - a[1]) ** 2 + (h[2] - a[2]) ** 2) ** .5
            if bend > 0.03 and k[2] < mz - 0.04: kb += 1
    if kb / (2 * n) > 0.1: f['knee_back'] = round(kb / (2 * n), 2)
    jump = 0   # speed, not distance: screenshots stall the page, so samples are not evenly spaced
    for a, b in zip(S, S[1:]):
        dt = max(0.05, (b['t'] - a['t']) / 1000.0)
        for j in JOINTS:
            if j in a and j in b: jump = max(jump, sum((a[j][i] - b[j][i]) ** 2 for i in range(3)) ** .5 / dt)
    if jump > 6.0: f['pop'] = round(jump, 1)   # m/s: faster than any human limb outside a kick or punch
    mv = 0
    for j in ('LeftHand', 'RightHand', 'LeftFoot', 'RightFoot'):
        xs = [s[j] for s in S if j in s]
        if not xs: continue
        mv = max(mv, max(max(p[i] for p in xs) - min(p[i] for p in xs) for i in range(3)))
    if mv < 0.08: f['still'] = round(mv, 3)
    return f


def main():
    env = dict(os.environ, SERO_MOCK='1', SERO_PORT=str(PORT), SERO_DATA_DIR=DATA)
    srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    report = {}
    rp = os.path.join(OUT, 'report.json')
    if os.path.exists(rp) and ONLY: report = json.load(open(rp))
    try:
        for _ in range(120):
            try: urllib.request.urlopen(BASE + 'api/info', timeout=2); break
            except Exception: time.sleep(0.5)
        time.sleep(2)
        idx = json.loads(urllib.request.urlopen(BASE + 'deps/avatars/motions/index.json').read())
        ids = ONLY or sorted(idx)
        with sync_playwright() as p:
            b = p.chromium.launch(channel='chrome', headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            pg = b.new_page(viewport={'width': 800, 'height': 800}); pg.set_default_timeout(300000)
            pg.goto(BASE + 'index.html?noonboard', wait_until='domcontentloaded')
            pg.wait_for_function('window.SeroCompanion && SeroCompanion.info && SeroCompanion.info().loaded', timeout=240000)
            pg.evaluate("() => { SeroLifelike.setCinema(false); SeroLifelike.setPlacement({mode: 'framed'}); SeroLifelike.stage.opts.closeup = false; }")
            # no specialist pop-ins / proactive turns during the pass: a coach on stage took the motions instead of the mentor
            pg.evaluate("() => { const e = document.getElementById('proOn'); if (e) e.checked = false; if (window.SeroSim) SeroSim.busy = true; }")
            if MENTOR.lower() != 'main':
                pg.evaluate("n => SeroCompanion.setLook({name: n})", MENTOR)
                pg.wait_for_function("n => SeroCompanion.info().loaded && SeroCompanion.info().cast === n.toLowerCase()", arg=MENTOR, timeout=300000)
            pg.wait_for_timeout(4000)
            for k, mid in enumerate(ids):
                t0 = time.time()
                job = pg.evaluate_handle("a => { window.__qa = null; (async () => { const f = " + SAMPLE_JS + "; window.__qa = await f(a); })(); return 1; }", [mid, JOINTS])
                dur = float(idx[mid].get('dur') or 8); shots = []
                for frac in (0.2, 0.45, 0.7, 0.95):
                    wait = max(0.0, frac * max(dur, 1.0) - (time.time() - t0))
                    pg.wait_for_timeout(int(wait * 1000)); f = os.path.join(OUT, '_%s_%d.png' % (mid, len(shots))); pg.screenshot(path=f); shots.append(f)
                pg.wait_for_function('() => window.__qa', timeout=120000)
                d = pg.evaluate('() => window.__qa')
                if d.get('error'):
                    report[mid] = {'error': d['error']}
                else:
                    report[mid] = {'flags': metrics(mid, d), 'dur': d['dur'], 'source': idx[mid].get('source'), 'text': idx[mid].get('text')}
                box = pg.evaluate("() => { const i = SeroCompanion.info(); return [i.box.x, i.box.top, i.box.feet]; }")
                x = int(box[0]); crop = (max(0, x - 200), 140, min(800, x + 200), 800)
                strip = Image.new('RGB', (4 * 250, 412))
                for i, s in enumerate(shots):
                    strip.paste(Image.open(s).convert('RGB').crop(crop).resize((250, 412)), (i * 250, 0)); os.remove(s)
                strip.save(os.path.join(OUT, mid + '.png'))
                print('%3d/%d %-18s %-6s %s  %.0fs' % (k + 1, len(ids), mid, idx[mid].get('source'), report[mid].get('flags', report[mid]), time.time() - t0), flush=True)
                json.dump(report, open(rp, 'w'), indent=1)
                pg.evaluate("() => SeroCompanion.stopStunt()"); pg.wait_for_timeout(1500)
            b.close()
    finally:
        srv.terminate()
    # contact sheets, flagged first, 6 strips each, captioned
    from PIL import ImageDraw
    order = sorted(report, key=lambda m: (not report[m].get('flags'), m))
    for si in range(0, len(order), 6):
        sheet = Image.new('RGB', (1000, 6 * 440), (20, 20, 20)); dr = ImageDraw.Draw(sheet)
        for r, mid in enumerate(order[si:si + 6]):
            fp = os.path.join(OUT, mid + '.png')
            if os.path.exists(fp): sheet.paste(Image.open(fp), (0, r * 440 + 26))
            dr.text((6, r * 440 + 6), '%s [%s] %s  %s' % (mid, report[mid].get('source'), (report[mid].get('text') or '')[:50], report[mid].get('flags', report[mid])), fill=(255, 220, 120))
        sheet.save(os.path.join(OUT, 'sheet_%02d.png' % (si // 6)))
    bad = {m: v for m, v in report.items() if v.get('flags') or v.get('error')}
    print('\nflagged %d / %d' % (len(bad), len(report)))


if __name__ == '__main__':
    main()
