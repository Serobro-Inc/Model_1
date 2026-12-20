"""Real fNIRS replay tests (pure python, no browser). DESIGN.md section 10 item 5.

  python sim/tests/test_fnirs.py            loads Tufts + HOT-2000, filter sanity, pipeline, model accuracy, HTTP endpoints
  python sim/tests/test_fnirs.py --retrain  also refits sim/fnirs_model.json (about 1 min)

The load-model numbers printed here are cross-SUBJECT: every test window comes from people the fold model never saw.
Starts its own mock server on port 8797 (SERO_MOCK=1, temp data dir) and stops only that process.
"""
import json, math, os, shutil, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
sys.path.insert(0, SIM)
import fnirs_replay as F  # noqa: E402

PORT = int(os.environ.get('SERO_FNIRS_TEST_PORT', '8797'))
RESULTS = []
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass


SKIPPED = []


def skip(name, why):
    SKIPPED.append(name)
    print('SKIP ' + name + '  - ' + why, flush=True)


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok)))
    print(('PASS ' if ok else 'FAIL ') + name + (('  - ' + str(detail)) if detail != '' else ''), flush=True)


def test_data():
    subs = F.tufts_subjects()
    if not subs:
        return skip('tufts data checks', 'tufts_whole_data.zip not found in ' + F.FNIRS_DIR)
    check('tufts: 68 subjects in the zip', len(subs) == 68, len(subs))
    t = F.load_tufts(subs[0])
    labs = set(t['labels'])
    check('tufts: 8 channels, n-back labels 0..3', len(t['rows'][0]) == 8 and labs == {0, 1, 2, 3}, (len(t['rows'][0]), sorted(labs)))
    dur = len(t['rows']) / F.TUFTS_FS
    check('tufts: session length plausible at 5.2 Hz (16 blocks)', 900 < dur < 2000, '%.0f s, %d rows' % (dur, len(t['rows'])))
    idx = F.hot_index()
    check('hot2000: main + prelim subjects indexed', any(k.startswith('main/') for k in idx) and any(k.startswith('prelim/') for k in idx), list(idx)[:4])
    h = F.load_hot('prelim/ID1', 'Day1')
    pul = [r[4] for r in h['rows'] if r[4] > 0]
    check('hot2000: 10 Hz, 20 trials x ~60 s, pulse present in prelim', 1100 < len(h['rows']) / F.HOT_FS < 1300 and len(pul) > 0.9 * len(h['rows']),
          '%.0f s, pulse median %.0f bpm' % (len(h['rows']) / F.HOT_FS, sorted(pul)[len(pul) // 2]))
    jumps = max(abs(h['rows'][i][0] - h['rows'][i - 1][0]) for i in range(1, len(h['rows'])) if h['trials'][i] != h['trials'][i - 1])
    check('hot2000: trials stitched without HbT jumps', jumps < 1e-9, jumps)
    m = F.load_hot('main/ID1', 'Day1')
    check('hot2000: main sessions load (pulse column is zero there)', len(m['rows']) > 1000 and max(r[4] for r in m['rows']) == 0.0)


def test_filters():
    fs = 10.0
    mk = lambda: F.BandPass(fs)   # noqa: E731
    g_pass = F.gain_at(mk, 0.05, fs)
    g_low = F.gain_at(mk, 0.001, fs, secs=6000)
    g_high = F.gain_at(mk, 1.0, fs)    # cardiac band
    check('band-pass 0.01-0.2 Hz: passes 0.05 Hz (gain > 0.7)', g_pass > 0.7, round(g_pass, 3))
    check('band-pass: rejects 0.001 Hz drift (gain < 0.05)', g_low < 0.05, round(g_low, 4))
    check('band-pass: rejects 1 Hz cardiac (gain < 0.06)', g_high < 0.06, round(g_high, 4))
    bp = F.BandPass(fs)
    y = [bp(5.0) for _ in range(int(400 * fs))]
    check('band-pass: DC offset removed', abs(y[-1]) < 1e-3, y[-1])
    lp = F.Biquad('lp', 0.2, fs)
    check('low-pass DC gain = 1', abs([lp(2.0) for _ in range(500)][-1] - 2.0) < 1e-6)


def test_short_separation():
    # synthetic: brain 0.03 Hz + skin 0.08 Hz (shared, scaled 1.5x in the long channel) -> regression should remove the skin part
    src = {'dataset': 'hot2000', 'subject': 'synthetic', 'session': 'x', 'fs': 10.0, 'names': F.HOT_NAMES, 'labels': [], 'rows': []}
    for i in range(int(600 * 10)):
        t = i / 10.0
        brain, skin = math.sin(2 * math.pi * 0.03 * t), math.sin(2 * math.pi * 0.08 * t + 0.4)
        src['rows'].append([brain + 1.5 * skin, skin, brain + 1.5 * skin, skin, 70.0, 0, 0, 0, 0.1, 0.1, 0.1])
        src['labels'].append(0)
    pl = F.Pipeline(src)
    out = [pl.push(r, 0) for r in src['rows']]
    beta = pl.cov[0][2]
    check('short-separation regression recovers skin coupling (beta ~1.5)', 1.3 < beta < 1.7, round(beta, 3))
    # residual correlation with skin in the last 2 minutes
    tail = out[-1200:]
    sk = [math.sin(2 * math.pi * 0.08 * ((len(out) - 1200 + k) / 10.0) + 0.4) for k in range(1200)]
    v = [o['hbt_l'] for o in tail]
    mv, ms = sum(v) / len(v), sum(sk) / len(sk)
    c = sum((a - mv) * (b - ms) for a, b in zip(v, sk)) / math.sqrt(sum((a - mv) ** 2 for a in v) * sum((b - ms) ** 2 for b in sk))
    check('short-separation: corrected HbT barely correlates with skin signal (|r| < 0.3)', abs(c) < 0.3, round(c, 3))


def test_pipeline_block():
    if not F.tufts_subjects():
        return skip('tufts pipeline checks', 'dataset not installed')
    r = F.Replay()
    st = r.select('tufts', F.tufts_subjects()[0], speed=1, mode='replay', start_s=90)
    check('replay select tufts', st['active'] and st['cfg']['dataset'] == 'tufts', st['cfg'])
    s = r.stream(max_n=50)
    b = s['fnirs']
    ok = b and 0 <= b['load'] <= 1 and 0 <= b['stress'] <= 1 and -1 <= b['asym'] <= 1 and b['quality'] in ('good', 'fair', 'poor', 'none')
    check('derived block has section-4 fields in range', ok, json.dumps(b)[:240])
    check('tufts block carries the n-back ground truth + held-out model note', b and b.get('nback_truth') in (0, 1, 2, 3) and 'unseen' in (b['notes'] or {}).get('load', ''), (b or {}).get('notes'))
    smp = s['samples'][-1]
    check('raw + filtered traces exposed (hbo/hbr left/right + 8 raw)', all(k in smp for k in ('hbo_l', 'hbr_l', 'hbo_r', 'hbr_r')) and len(smp['raw']) == 8, list(smp))
    r2 = F.Replay()
    st = r2.select('hot2000', 'prelim/ID1', 'Day1', speed=1, start_s=120)
    b = r2.stream()['fnirs']
    check('hot2000 block: pulse + motion + short-sep beta + task truth', b and b.get('pulse_bpm') and 'motion_dps' in b and 'ssr_beta' in b and b.get('task_truth') in ('rest', 'feedback'),
          json.dumps(b)[:260])
    # scenario order on real blocks
    src = F.load_tufts(F.tufts_subjects()[0])
    plan = F.scenario_plan(src)
    check('scenario plan: rest -> 1 -> 2 -> 3 -> 3 -> 1 -> 0 from real blocks', [p[2] for p in plan] == [0, 1, 2, 3, 3, 1, 0], [p[2] for p in plan])
    r3 = F.Replay()
    r3.select('tufts', F.tufts_subjects()[0], speed=60, mode='scenario')
    time.sleep(1.2)
    s3 = r3.stream()
    check('scenario streams in real time x speed (~60 s of signal per s)', 50 < s3['t'] < 120, s3['t'])


def test_model(retrain):
    if not F.tufts_subjects():
        return skip('load model accuracy', 'tufts dataset not installed')
    if retrain or not os.path.isfile(F.MODEL_PATH):
        print('training load model (cross-subject CV)...', flush=True)
        F._MODEL = None
        F.train(verbose=False)
        F._MODEL = None
    m = F.model_file()
    cv = m.get('cv') or {}
    print('  load model, HELD-OUT SUBJECTS: low(0-1) vs high(2-3)-back acc = %.1f %%, 0- vs 3-back acc = %.1f %%, Spearman rho = %.3f (chance 50 %%), %d windows'
          % (100 * cv.get('low_vs_high_acc', 0), 100 * cv.get('nback0_vs_3_acc', 0), cv.get('spearman_rho_level', 0), cv.get('n_windows', 0)), flush=True)
    w = cv.get('within_subject_lobo') or {}
    print('  within-subject leave-one-block-out: low/high %.1f %%, 0 vs 3 %.1f %%' % (100 * w.get('low_vs_high_acc', 0), 100 * w.get('nback0_vs_3_acc', 0)), flush=True)
    check('load model: cross-subject accuracy above chance (0 vs 3-back > 0.55)', cv.get('nback0_vs_3_acc', 0) > 0.55, cv.get('nback0_vs_3_acc'))
    check('load model: rank correlation with n-back level > 0', cv.get('spearman_rho_level', 0) > 0.05, cv.get('spearman_rho_level'))
    # independent re-check on 4 held-out subjects with their fold model, through the replay feature path
    subs = m['folds'][0]['test_subjects'][:4]
    hits = n = 0
    for s in subs:
        mod, _ = F.model_for(s)
        for feats, lab, _ in F.tufts_windows(s, hop_s=10):
            if lab in (0, 3):
                hits += (F.apply_model(mod, feats) >= 0.5) == (lab == 3); n += 1
    check('re-check on 4 unseen subjects (0 vs 3-back)', n > 50 and hits / n > 0.5, '%.1f %% of %d windows' % (100 * hits / max(1, n), n))


def http(base, path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json'} if body is not None else {})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def test_http():
    data = tempfile.mkdtemp(prefix='sero_fnirs_')
    env = dict(os.environ, SERO_PORT=str(PORT), SERO_DATA_DIR=data, SERO_MOCK='1', PYTHONIOENCODING='utf-8')
    p = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = 'http://127.0.0.1:%d' % PORT
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + '/api/info', timeout=1).read(); break
            except Exception:
                time.sleep(0.1)
        src = http(base, '/api/fnirs/sources')
        ids = [d['id'] for d in src['datasets']]
        check('GET /api/fnirs/sources lists tufts + hot2000 with credits', ids == ['tufts', 'hot2000'] and all(d['credit']['license'] == 'CC BY 4.0' for d in src['datasets']), ids)
        if not F.tufts_subjects():
            miss = None
            try:
                http(base, '/api/fnirs/select', {'dataset': 'tufts', 'subject': '1'})
            except urllib.error.HTTPError as e:
                miss = e.code
            check('missing dataset -> 400 (not 500)', miss == 400, miss)
            skip('HTTP replay streams', 'datasets not installed')
            return
        sel = http(base, '/api/fnirs/select', {'dataset': 'tufts', 'subject': '1', 'speed': 20, 'mode': 'scenario'})
        check('POST /api/fnirs/select tufts scenario', sel['active'] and sel['cfg']['mode'] == 'scenario', sel['cfg'])
        time.sleep(2.0)
        s1 = http(base, '/api/fnirs/stream?since=-1')
        check('GET /api/fnirs/stream returns samples + fnirs block', s1['active'] and len(s1['samples']) > 50 and s1['fnirs'] and 'load' in s1['fnirs'],
              '%d samples, t=%.1f, block=%s' % (len(s1['samples']), s1['t'], json.dumps(s1['fnirs'])[:160]))
        time.sleep(0.6)
        s2 = http(base, '/api/fnirs/stream?since=%s' % s1['t'])
        check('stream ?since=t returns only newer samples', s2['samples'] and all(x['t'] > s1['t'] for x in s2['samples']), len(s2['samples']))
        bad = None
        try:
            http(base, '/api/fnirs/select', {'dataset': 'nope'})
        except urllib.error.HTTPError as e:
            bad = e.code
        check('bad dataset -> 400', bad == 400, bad)
        off = http(base, '/api/fnirs/select', {'dataset': 'off'})
        check('select off -> inactive', not off['active'])
        h = http(base, '/api/fnirs/select', {'dataset': 'hot2000', 'subject': 'prelim/ID2', 'session': 'Day1', 'speed': 30})
        time.sleep(1.5)
        s3 = http(base, '/api/fnirs/stream')
        check('HOT-2000 replay via HTTP', h['active'] and s3['fnirs'] and 'hbt_l' in s3['samples'][-1], json.dumps(s3['fnirs'])[:200])
        info = http(base, '/api/info')
        check('server still answers /api/info', info.get('mock') is True)
    finally:
        p.terminate()
        try:
            p.wait(5)
        except Exception:
            p.kill()
        shutil.rmtree(data, ignore_errors=True)


if __name__ == '__main__':
    t0 = time.time()
    for fn in (test_data, test_filters, test_short_separation, test_pipeline_block, lambda: test_model('--retrain' in sys.argv), test_http):
        try:
            fn()
        except Exception as e:
            import traceback
            traceback.print_exc()
            check('exception in ' + getattr(fn, '__name__', 'test'), False, e)
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d/%d passed, %d skipped, in %.0f s' % (len(RESULTS) - len(bad), len(RESULTS), len(SKIPPED), time.time() - t0))
    sys.exit(1 if bad else 0)
