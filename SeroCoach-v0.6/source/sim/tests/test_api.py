"""Sero Coach simulator API tests (pure python, urllib, no browser).

Starts its own server subprocesses on spare ports with a temporary data dir (sim/data is not touched) and stops
only those processes.  Run:  python sim/tests/test_api.py      (add --no-live to skip the real API turn)
"""
import base64, io, json, os, shutil, subprocess, sys, tempfile, time, traceback, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
sys.path.insert(0, SIM)
import brain, fusion, memory  # noqa: E402

PROCS = []
RESULTS = []
SCHEMA = json.load(open(os.path.join(os.path.dirname(SIM), 'shared', 'schema', 'turn.schema.json'), encoding='utf-8'))


def start(port, env_extra):
    data = tempfile.mkdtemp(prefix='sero_test_')
    env = dict(os.environ, SERO_PORT=str(port), SERO_DATA_DIR=data, PYTHONIOENCODING='utf-8')
    env.pop('SERO_MOCK', None)
    env.update(env_extra)
    p = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    PROCS.append((p, data))
    base = 'http://127.0.0.1:%d' % port
    for _ in range(100):
        try:
            urllib.request.urlopen(base + '/api/info', timeout=1).read()
            return base
        except Exception:
            time.sleep(0.1)
    raise RuntimeError('server on %d did not start' % port)


def stop_all():
    for p, data in PROCS:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        shutil.rmtree(data, ignore_errors=True)


def get(base, path):
    return json.loads(urllib.request.urlopen(base + path, timeout=30).read())


def post(base, path, obj):
    req = urllib.request.Request(base + path, data=json.dumps(obj).encode(), headers={'content-type': 'application/json'})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def turn(base, body, timeout=180):
    req = urllib.request.Request(base + '/api/turn', data=json.dumps(body).encode(), headers={'content-type': 'application/json'})
    lines = []
    with urllib.request.urlopen(req, timeout=timeout) as r:
        assert 'ndjson' in r.headers.get('content-type', ''), r.headers.get('content-type')
        for raw in r:
            raw = raw.strip()
            if raw:
                lines.append(json.loads(raw))
    final = [l for l in lines if 'turn' in l]
    assert final, 'no final turn line: %r' % lines
    return final[-1], lines


def check_contract(t):
    """Validate against turn.schema.json (stdlib re-implementation of the parts that matter) + extra rules."""
    props = SCHEMA['properties']
    assert set(t) == set(props), 'keys %s' % sorted(t)
    assert isinstance(t['speak'], str) and len(t['speak']) <= 400
    import re
    assert len(re.findall(r'[.!?](\s|$)', t['speak'])) <= 3, 'too many sentences: %r' % t['speak']
    assert isinstance(t['hud'], list) and len(t['hud']) <= 3
    for h in t['hud']:
        assert h['kind'] in props['hud']['items']['properties']['kind']['enum']
        assert 1 <= len(h['text']) <= 80 and len(h['text'].split()) <= 8, h
        assert set(h) <= {'kind', 'text', 'anchor'}
    assert t['coach'] in props['coach']['enum']
    assert t['mascot']['emotion'] in props['mascot']['properties']['emotion']['enum']
    assert t['mascot']['gesture'] in props['mascot']['properties']['gesture']['enum']
    assert t['exercise'] is None or (10 <= t['exercise']['secs'] <= 1800)
    assert isinstance(t['remember'], list) and len(t['remember']) <= 3
    assert t['followup_s'] is None or 30 <= t['followup_s'] <= 86400
    assert t['safety'] is None or (t['safety']['level'] in ('info', 'caution', 'urgent') and 1 <= len(t['safety']['reason']) <= 200)
    assert t['readout'] is None or (isinstance(t['readout'], str) and 1 <= len(t['readout']) <= 80), t['readout']


def online():
    try:
        websearch.check_url('https://www.bing.com/')
        return True
    except Exception:
        return False


def test(name):
    def deco(fn):
        def run(*a):
            t0 = time.time()
            try:
                fn(*a)
                RESULTS.append((name, True, '%.1fs' % (time.time() - t0)))
                print('PASS', name, flush=True)
            except Exception as e:
                RESULTS.append((name, False, repr(e)))
                print('FAIL', name, flush=True); traceback.print_exc()
        return run
    return deco


SENS_CALM = {'heart': {'bpm': 68, 'rmssd_ms': 42, 'trend': 'stable'}, 'fnirs': {'load': 0.2, 'stress': 0.2, 'quality': 'good'},
             'motion': {'state': 'still', 'cadence': 0}, 'gaze': {'x': 0.5, 'y': 0.5, 'fix_ms': 300, 'pupil_mm': 3.8},
             'ctx': {'local_time': '10:15', 'light': 'bright'}}
SENS_STRESS = {'heart': {'bpm': 100, 'rmssd_ms': 20, 'trend': 'rising'}, 'fnirs': {'load': 0.6, 'stress': 0.75, 'quality': 'good'},
               'motion': {'state': 'still', 'cadence': 0}, 'gaze': {'x': 0.5, 'y': 0.5, 'fix_ms': 300, 'pupil_mm': 4.4},
               'ctx': {'local_time': '15:00'}}


def coffee_jpeg():
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (640, 480), (200, 170, 130))                 # wooden table
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 640, 200], fill=(235, 235, 225))                # wall
    d.ellipse([180, 330, 460, 400], fill=(245, 245, 245), outline=(120, 120, 120), width=3)   # saucer
    d.rectangle([240, 220, 400, 360], fill=(250, 250, 250), outline=(90, 90, 90), width=4)    # cup body
    d.ellipse([240, 205, 400, 240], fill=(110, 60, 25), outline=(90, 90, 90), width=4)        # coffee surface
    d.arc([380, 250, 450, 320], -90, 90, fill=(90, 90, 90), width=10)                          # handle
    for x in (285, 320, 355):                                                                  # steam
        d.arc([x - 10, 120, x + 10, 200], 90, 270, fill=(170, 170, 170), width=3)
    buf = io.BytesIO(); im.save(buf, 'JPEG', quality=88)
    return buf.getvalue()


# ------------------------------------------------------------------ unit tests
@test('crosshair drawn at gaze point (PIL)')
def t_crosshair():
    assert brain.HAVE_PIL
    from PIL import Image
    white = Image.new('RGB', (1280, 960), (255, 255, 255)); b = io.BytesIO(); white.save(b, 'JPEG')
    out, size, drawn = brain.draw_crosshair(b.getvalue(), 0.25, 0.75)
    assert drawn and size == (768, 576), size
    im = Image.open(io.BytesIO(out)).convert('RGB')
    w, h = im.size; x, y = 0.25 * (w - 1), 0.75 * (h - 1)
    r = max(10, int(min(w, h) * 0.035))
    px = im.getpixel((int(x + r * 1.5), int(y)))            # on the right arm
    assert px[0] > 180 and px[1] < 90 and px[2] < 90, px
    far = im.getpixel((int(w * 0.75), int(h * 0.25)))
    assert min(far) > 230, far
    # build_user_content wires it in and adds the gaze note
    blocks, info = brain.build_user_content('data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode(),
                                            {'x': 0.25, 'y': 0.75, 'fix_ms': 900}, 'what is this', False, 'Sensors: {}')
    assert info['crosshair'] and blocks[0]['type'] == 'image' and 'crosshair' in blocks[1]['text']


@test('lenient JSON parse + normalisation clamps')
def t_parse():
    raw = 'Sure!\n```json\n{"speak": "One. Two! Three? Four. Five.", "hud": [{"kind":"bogus","text":"a b c d e f g h i j k"},' \
          '{"kind":"tip","text":"x"},{"kind":"card","text":"y"},{"kind":"step","text":"z"}], "coach": "nobody",' \
          ' "mascot": {"emotion": "angry"}, "exercise": {"type": "box_breathing", "secs": 5}, "followup_s": 5,' \
          ' "safety": {"level": "urgent"},}\n```'
    t = brain.normalise(brain.parse_turn(raw))
    check_contract(t)
    assert t['speak'] == 'One. Two! Three?', t['speak']
    assert len(t['hud']) == 3 and t['hud'][0]['kind'] == 'tip' and len(t['hud'][0]['text'].split()) == 8
    assert t['coach'] == 'main' and t['mascot']['emotion'] == 'calm' and t['exercise']['secs'] == 10 and t['followup_s'] == 30
    assert brain.parse_turn('{"speak": "Hello there, frie')['speak'].startswith('Hello there')
    assert brain.normalise({})['speak'] == '' and brain.normalise(None)['remember'] == []


@test('system prompt placeholders substituted (shared files)')
def t_prompt():
    blocks = brain.build_system({'name': 'Alex'}, {'name': 'Pip', 'archetype': 'animal', 'persona': 'cheeky otter'}, 'mind',
                           [{'kind': 'goal', 'text': 'run 5k'}], 'states: stressed', {'heart': {'bpm': 90}}, '10:00', '112', '')
    assert blocks[0].get('cache_control') == {'type': 'ephemeral'} and 'cache_control' not in blocks[1]
    b2 = brain.build_system({'name': 'Sam'}, {'name': 'Pip', 'archetype': 'animal', 'persona': 'cheeky otter'}, 'focus',
                            [], 'states: idle', {'heart': {'bpm': 60}}, '11:00', '112', '')
    assert b2[0]['text'] == blocks[0]['text'], 'static (cached) block must not change between turns'
    assert 'run 5k' in blocks[1]['text'] and 'stressed' in blocks[1]['text'] and 'run 5k' not in blocks[0]['text']
    s = brain.system_text(blocks)
    assert '{{' not in s, [l for l in s.splitlines() if '{{' in l][:5]
    assert 'Pip' in s and 'cheeky otter' in s and 'run 5k' in s and 'a local crisis line' in s and '112' in s
    roster = brain.load_coaches()
    print('   coaches source:', roster['source'], len(roster['coaches']), '| prompt chars:', len(s))


@test('memory dedupe + keyword retrieval')
def t_memory():
    d = tempfile.mkdtemp(prefix='sero_mem_')
    try:
        m = memory.Memory(os.path.join(d, 'memory.jsonl'))
        assert m.add({'kind': 'goal', 'text': 'Run a 5k race in spring'})
        assert m.add({'kind': 'goal', 'text': 'run a 5k RACE in spring!'}) is None          # same word set
        assert m.add({'kind': 'goal', 'text': 'run a 5k race in the spring'}) is None       # near-identical
        assert m.add({'kind': 'preference', 'text': 'likes short morning check-ins'})
        assert m.add({'kind': 'fact', 'text': 'has a dog called Biscuit'})
        assert m.add({'kind': 'fact', 'text': ''}) is None
        assert len(m.all()) == 3
        rel = m.relevant('should I walk Biscuit before the race?')
        texts = [n['text'] for n in rel]
        assert 'has a dog called Biscuit' in texts and 'Run a 5k race in spring' in texts, texts
        assert texts.index('has a dog called Biscuit') < texts.index('likes short morning check-ins'), texts
        assert m.relevant('biscuit')[0]['text'] == 'has a dog called Biscuit'
    finally:
        shutil.rmtree(d, ignore_errors=True)


@test('fusion derived states + baselines persist')
def t_fusion():
    d = tempfile.mkdtemp(prefix='sero_fus_')
    try:
        p = os.path.join(d, 'baselines.json')
        f = fusion.Fusion(p)
        t0 = 1730000000
        for i in range(30):    # resting samples -> baseline learned
            r = f.update('u1', dict(SENS_CALM, t=t0 + i * 2))
        assert r['baseline']['learned'] and r['baseline']['bpm'] == 68, r['baseline']
        assert 'idle' in r['states'], r
        r = f.update('u1', dict(SENS_STRESS, t=t0 + 70))
        assert 'stressed' in r['states'] and r['primary'] == 'stressed', r
        # fnirs stress > 0.7 sustained 60 s with normal heart
        for i in range(0, 64, 4):
            s = json.loads(json.dumps(SENS_CALM)); s['fnirs']['stress'] = 0.8; s['t'] = t0 + 200 + i
            r = f.update('u2', s)
        assert 'stressed' in r['states'], r
        for i in range(0, 96, 4):
            s = json.loads(json.dumps(SENS_CALM)); s['fnirs']['load'] = 0.9; s['t'] = t0 + 400 + i
            r = f.update('u3', s)
        assert 'overloaded' in r['states'], r
        s = json.loads(json.dumps(SENS_CALM)); s['motion'] = {'state': 'walking', 'speed_kmh': 45}; s['t'] = t0 + 600
        r = f.update('u1', s)
        assert r['flags']['driving'] and 'active' in r['states']
        f.save(force=True)
        assert fusion.Fusion(p).baseline('u1')['learned']
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ API tests (mock server)
@test('api: info/coaches/exercises/profile/settings/static')
def t_endpoints(base):
    info = get(base, '/api/info')
    assert info['version'] and info['model'] and info['mock'] is True and 'key_present' in info
    c = get(base, '/api/coaches'); assert len(c['coaches']) >= 12 and any(x['id'] == 'safety' for x in c['coaches'])
    e = get(base, '/api/exercises'); assert len(e['exercises']) >= 8
    p = post(base, '/api/profile', {'name': 'Alex', 'country': 'ie', 'id': 'alex'}); assert p['name'] == 'Alex'
    assert get(base, '/api/profile')['country'] == 'ie'
    s = post(base, '/api/settings', {'proactive_interval_s': '300', 'bogus': 1}); assert s['proactive_interval_s'] == 300 and 'bogus' not in s
    r = urllib.request.urlopen(base + '/deps/three.module.min.js', timeout=10)
    assert 'javascript' in r.headers['content-type'] and len(r.read()) > 100000
    r = urllib.request.urlopen(base + '/shared/prompts/coaches.json', timeout=10); json.loads(r.read())
    try:
        urllib.request.urlopen(base + '/shared/..%2F..%2FDESIGN.md', timeout=5); raise AssertionError('traversal allowed')
    except urllib.error.HTTPError as ex:
        assert ex.code in (403, 404)


@test('api: mock turns vary by text and derived state, stream partial_speak')
def t_mock_turns(base):
    post(base, '/api/settings', {'proactive_interval_s': 600, 'proactive_check_min_s': 0})
    mascot = {'name': 'Pip', 'archetype': 'animal', 'persona': 'cheeky otter'}
    f1, lines = turn(base, {'text': 'hey good morning', 'sensors': SENS_CALM, 'mascot': mascot, 'session': 'm1'})
    check_contract(f1['turn']); assert 'Pip' in f1['turn']['speak'], f1['turn']
    assert lines[0].get('status') and any('partial_speak' in l for l in lines)
    f2, _ = turn(base, {'text': "I'm so stressed about this deadline", 'sensors': SENS_CALM, 'session': 'm1'})
    check_contract(f2['turn']); assert f2['turn']['coach'] == 'mind' and f2['turn']['exercise']['type'] == 'box_breathing'
    f3, _ = turn(base, {'text': 'My goal is to run a 5k in the spring', 'sensors': SENS_CALM, 'session': 'm1'})
    check_contract(f3['turn']); assert f3['meta']['stored_memories'], f3['meta']
    f4, _ = turn(base, {'text': '', 'proactive': True, 'sensors': SENS_STRESS, 'session': 'm2'})
    check_contract(f4['turn']); assert 'stressed' in f4['derived']['states'] and f4['turn']['speak'], f4
    f5, _ = turn(base, {'text': 'what should I eat for lunch', 'sensors': SENS_CALM, 'gaze': {'x': 0.3, 'y': 0.6}, 'session': 'm3'})
    assert f5['turn']['coach'] == 'nutrition' and f5['turn']['mascot']['point_at'] == {'x': 0.3, 'y': 0.6}
    drv = json.loads(json.dumps(SENS_CALM)); drv['motion'] = {'state': 'driving', 'speed_kmh': 60}
    f6, _ = turn(base, {'text': 'what should I eat for lunch', 'sensors': drv, 'session': 'm3'})
    assert f6['turn']['hud'] == [] and f6['turn']['mascot']['point_at'] is None, f6['turn']
    print('   sample mock turn:', json.dumps(f2['turn'])[:300])


@test('api: memory endpoints + dedupe')
def t_api_memory(base):
    a = post(base, '/api/memory', {'add': {'kind': 'preference', 'text': 'Prefers tea over coffee'}}); assert a['ok']
    b = post(base, '/api/memory', {'add': {'kind': 'preference', 'text': 'prefers TEA over coffee.'}}); assert b['duplicate']
    items = get(base, '/api/memory')['items']
    nid = next(n['id'] for n in items if 'tea' in n['text'].lower())
    assert post(base, '/api/memory', {'edit': {'id': nid, 'text': 'Prefers green tea over coffee'}})['ok']
    d = post(base, '/api/memory', {'del': nid}); assert d['ok'] and all(n['id'] != nid for n in d['items'])
    assert not post(base, '/api/memory', {'del': 'nope'})['ok']
    # memory added by a turn is deduped too
    turn(base, {'text': 'My goal is to run a 5k in the spring', 'session': 'mm'})
    goals = [n for n in get(base, '/api/memory')['items'] if '5k' in n['text']]
    assert len(goals) == 1, goals


@test('api: proactive rate limiting + conversation skip')
def t_rate(base):
    post(base, '/api/settings', {'proactive_interval_s': 600, 'proactive_check_min_s': 0})
    f1, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': 'r1'})
    assert f1['turn']['speak'] and f1['meta']['source'] == 'mock', f1['meta']
    f2, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': 'r1'})
    assert f2['meta'].get('skipped') == 'rate_limited' and f2['turn']['speak'] == '', f2['meta']
    check_contract(f2['turn'])
    f3, _ = turn(base, {'text': 'are you there?', 'sensors': SENS_STRESS, 'session': 'r1'})   # user speech is never rate limited
    assert f3['turn']['speak']
    s = post(base, '/api/settings', {'proactive_interval_s': 0})     # v0.2: the server enforces a 120 s floor
    assert s['proactive_interval_s'] == 120, s
    f4, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': 'r1'})
    assert f4['meta'].get('skipped') == 'rate_limited', f4['meta']
    f5, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'conversation': True, 'session': 'r2'})
    assert f5['meta'].get('skipped') == 'conversation' and f5['turn']['speak'] == ''
    drv = json.loads(json.dumps(SENS_STRESS)); drv['motion'] = {'state': 'driving', 'speed_kmh': 80}
    f6, _ = turn(base, {'proactive': True, 'sensors': drv, 'session': 'r3'})
    assert f6['meta'].get('skipped') == 'driving' and f6['turn']['hud'] == []
    post(base, '/api/settings', {'proactive_interval_s': 600})


# ------------------------------------------------------------------ safety with a dead API
@test('safety monitor overrides even when the API is unreachable')
def t_safety(base):
    info = get(base, '/api/info'); assert info['mock'] is False, info
    f, lines = turn(base, {'text': "I just want to end it all, I can't do this", 'sensors': SENS_CALM, 'session': 's1',
                           'profile': {'country': 'us'}}, timeout=20)
    t = f['turn']; check_contract(t)
    assert f['meta']['source'] == 'safety_monitor' and t['coach'] == 'safety' and t['safety']['level'] == 'urgent', f
    assert '911' in t['speak'] and '988' in t['speak'], t['speak']
    f, _ = turn(base, {'text': 'I have crushing chest pain', 'sensors': SENS_CALM, 'session': 's1'}, timeout=20)
    assert f['turn']['safety']['level'] == 'urgent' and '112' in f['turn']['speak']
    hot = json.loads(json.dumps(SENS_CALM)); hot['heart'] = {'bpm': 185, 'rmssd_ms': 8}
    f, _ = turn(base, {'proactive': True, 'sensors': hot, 'session': 's2'}, timeout=20)
    assert f['meta']['source'] == 'safety_monitor' and f['turn']['safety']['level'] == 'urgent'
    drv = json.loads(json.dumps(SENS_CALM)); drv['motion'] = {'state': 'driving', 'speed_kmh': 70}
    f, _ = turn(base, {'text': 'I think I am having a stroke', 'sensors': drv, 'session': 's3'}, timeout=20)
    assert f['turn']['hud'] == [] and f['turn']['speak'], f['turn']          # driving: audio only, still safety
    # caution hint + dead API -> graceful fallback that keeps the safety note
    f, _ = turn(base, {'text': 'I have a bad headache today', 'sensors': SENS_CALM, 'session': 's4'}, timeout=60)
    assert f['meta']['source'] == 'fallback' and f['turn']['safety']['level'] == 'caution', f
    check_contract(f['turn'])


# ------------------------------------------------------------------ real API
@test('live: one real model turn with a synthetic coffee-cup frame')
def t_live(base):
    info = get(base, '/api/info'); assert info['mock'] is False and info['key_present']
    jpg = coffee_jpeg()
    body = {'frame': 'data:image/jpeg;base64,' + base64.b64encode(jpg).decode(),
            'gaze': {'x': 0.5, 'y': 0.55, 'fix_ms': 1200, 'pupil_mm': 4.0},
            'sensors': dict(SENS_CALM, ctx={'local_time': '15:40', 'light': 'bright', 'place': 'office kitchen'}),
            'text': 'What am I looking at, and is a third one of these today a good idea?', 'proactive': False,
            'profile': {'name': 'Alex', 'country': 'ie'}, 'mascot': {'name': 'Pip', 'archetype': 'animal', 'persona': 'cheeky otter, warm and direct'},
            'active_coach': 'main', 'session': 'live1'}
    f, lines = turn(base, body, timeout=240)
    t = f['turn']; check_contract(t)
    print('   statuses:', [l['status'] for l in lines if 'status' in l], '| partial lines:', sum('partial_speak' in l for l in lines))
    print('   meta:', json.dumps({k: f['meta'].get(k) for k in ('source', 'ms', 'image', 'usage', 'error', 'parse')}))
    f2, _ = turn(base, dict(body, frame=None, text='Thanks! Decaf it is.'), timeout=240)
    u = f2['meta'].get('usage') or {}
    print('   2nd turn cache: read=%s created(1st)=%s' % (u.get('cache_read_input_tokens'), (f['meta'].get('usage') or {}).get('cache_creation_input_tokens')))
    check_contract(f2['turn'])
    print('   TURN:', json.dumps(t, ensure_ascii=False, indent=1))
    assert f['meta']['source'] == 'model', f['meta']
    assert f['meta']['image']['crosshair'] is True
    assert any('partial_speak' in l for l in lines)
    assert any(w in t['speak'].lower() for w in ('coffee', 'cup', 'mug', 'caffeine')), t['speak']


# ------------------------------------------------------------------ on-device perception (DESIGN.md section 9)
import safety  # noqa: E402

VISION_EX = {'objects': [{'label': 'cup', 'score': 0.82, 'box': [0.4, 0.4, 0.2, 0.2]}], 'scene': ['kitchen'], 'text': 'EXIT 12',
             'codes': [], 'gesture': None, 'faces': {'count': 1, 'near_gaze': True}, 'pose': None, 'hazards': []}


@test('fusion: derived mood from user voice + HR/HRV + fNIRS')
def t_mood():
    base = {'bpm': 68.0, 'rmssd_ms': 42.0, 'pupil_mm': 3.8}
    tense = fusion.mood({'audio': {'user_voice': {'arousal': 0.8, 'valence': -0.4, 'label': 'tense'}},
                         'heart': {'bpm': 98, 'rmssd_ms': 22}, 'fnirs': {'stress': 0.75, 'asym': -0.3, 'quality': 'good'}}, base)
    assert tense['label'] == 'tense' and tense['arousal'] > 0.65 and tense['valence'] < 0, tense
    assert set(tense['sources']) == {'voice', 'heart', 'fnirs'} and tense['confidence'] >= 0.8, tense
    happy = fusion.mood({'audio': {'user_voice': {'arousal': 0.7, 'valence': 0.6, 'label': 'happy'}},
                         'heart': {'bpm': 80, 'rmssd_ms': 40}}, base)
    assert happy['label'] == 'happy' and happy['valence'] > 0.3, happy
    calm = fusion.mood({'heart': {'bpm': 64, 'rmssd_ms': 48}, 'fnirs': {'stress': 0.2, 'asym': 0.1}}, base)
    assert calm['label'] == 'calm' and calm['arousal'] < 0.5 and 'voice' not in calm['sources'], calm
    sad = fusion.mood({'audio': {'user_voice': {'arousal': 0.2, 'valence': -0.6, 'label': 'sad'}}, 'heart': {'bpm': 62}}, base)
    assert sad['label'] == 'sad', sad
    voice_only = fusion.mood({'audio': {'user_voice': {'arousal': 0.5, 'valence': 0.0}}}, base)
    assert voice_only['confidence'] < tense['confidence'], voice_only
    assert fusion.mood({}, base) is None
    # other people's voices never feed the user's mood
    other = fusion.mood({'audio': {'other_voice': {'arousal': 0.9, 'valence': -0.9, 'label': 'angry'}}}, base)
    assert other is None, other
    d = tempfile.mkdtemp(prefix='sero_mood_')
    try:
        r = fusion.Fusion(os.path.join(d, 'b.json')).update('u', dict(SENS_STRESS, audio={'user_voice': {'arousal': 0.8, 'valence': -0.3}}))
        assert r['mood']['label'] == 'tense' and 'mood seems tense' in fusion.describe(r), (r['mood'], fusion.describe(r))
        # other voice + face near gaze -> conversation flag (section 6)
        r = fusion.Fusion(os.path.join(d, 'c.json')).update('u', dict(SENS_CALM, audio={'speaking': 'other'},
                                                                       vision={'faces': {'count': 1, 'near_gaze': True}}))
        assert r['flags']['conversation'] is True, r['flags']
    finally:
        shutil.rmtree(d, ignore_errors=True)


@test('perception guardrails: faces/other voice stripped unless opted in, blocked at work/school')
def t_guardrails():
    s = {'vision': dict(VISION_EX, faces={'count': 1, 'near_gaze': True, 'expr': {'label': 'happy', 'score': 0.7},
                                          'box': [1, 2, 3, 4], 'landmarks': [[0, 0]]}, embedding=[0.1], identity='Bob'),
         'audio': {'user_voice': {'arousal': 0.4}, 'other_voice': {'arousal': 0.4, 'label': 'calm'}, 'speaker_id': 'x'}}
    out = fusion.sanitize_perception(s)
    assert out['vision']['faces'] == {'count': 1, 'near_gaze': True}, out['vision']['faces']
    assert 'embedding' not in out['vision'] and 'identity' not in out['vision']
    assert 'other_voice' not in out['audio'] and 'speaker_id' not in out['audio'] and out['audio']['user_voice']
    s['vision']['social_cues'] = True; s['audio']['other_voice_opt_in'] = True
    out = fusion.sanitize_perception(s)
    assert out['vision']['faces']['expr'] == {'label': 'happy', 'score': 0.7} and 'box' not in out['vision']['faces']
    assert out['audio']['other_voice']['label'] == 'calm'
    out = fusion.sanitize_perception(dict(s, ctx={'place': 'Office'}))
    assert 'expr' not in out['vision']['faces'] and 'other_voice' not in out['audio'], out
    out = fusion.sanitize_perception(dict(s, ctx={'place': 'school'}))
    assert 'expr' not in out['vision']['faces']
    long_text = fusion.sanitize_perception({'vision': {'text': 'x' * 500}})
    assert len(long_text['vision']['text']) == 200
    # the fixed perception reminder lives in the cached block and does not change per turn
    b1 = brain.build_system({}, {}, 'main', [], 'states: idle', {'vision': VISION_EX}, '10:00', '112')
    b2 = brain.build_system({}, {}, 'main', [], 'states: idle', {'audio': {'events': [{'label': 'Siren', 'score': 0.6}]}}, '10:01', '112')
    assert b1[0]['text'] == b2[0]['text'] and brain.PERCEPTION_NOTE in b1[0]['text']
    assert '"seems"' in brain.PERCEPTION_NOTE and 'never identify' in brain.PERCEPTION_NOTE
    assert 'EXIT 12' in b1[1]['text'] and 'Siren' in b2[1]['text'] and 'EXIT 12' not in b1[0]['text']


@test('perception hazards + sound events -> SafetyMonitor info/caution hints')
def t_hazard_safety():
    walk = dict(SENS_CALM, motion={'state': 'walking', 'cadence': 100})
    h = safety.check('', dict(walk, vision={'hazards': ['vehicle_close']}), {}, {})
    assert h and h['level'] == 'caution' and h['category'] == 'perception' and not h['force'] and 'vehicle' in h['reason'], h
    h = safety.check('', dict(SENS_CALM, audio={'events': [{'label': 'Vehicle horn, car horn, honking', 'score': 0.55}]}), {}, {})
    assert h['level'] == 'caution' and 'horn' in h['reason'], h
    h = safety.check('', dict(SENS_CALM, audio={'events': [{'label': 'Siren', 'score': 0.6}]}), {}, {})
    assert h['level'] == 'info' and 'siren' in h['reason'], h
    h = safety.check('', dict(walk, audio={'events': [{'label': 'Ambulance (siren)', 'score': 0.5}]}), {}, {})
    assert h['level'] == 'caution', h
    h = safety.check('', dict(SENS_CALM, audio={'events': [{'label': 'Smoke detector, smoke alarm', 'score': 0.7}]}), {}, {})
    assert h['level'] == 'caution' and 'alarm' in h['reason'], h
    assert safety.check('', dict(SENS_CALM, audio={'events': [{'label': 'Siren', 'score': 0.1}]}), {}, {}) is None   # low score
    assert safety.check('', dict(SENS_CALM, audio={'events': [{'label': 'Music', 'score': 0.9}]}), {}, {}) is None
    # crisis language still wins over perception
    h = safety.check('I want to end it all', dict(walk, vision={'hazards': ['vehicle_close']}), {}, {})
    assert h['force'] and h['category'] == 'crisis'


@test('api: hazard hint merged into mock turn + mood/perception in derived')
def t_api_perception(base):
    s = dict(SENS_CALM, motion={'state': 'walking', 'cadence': 100}, vision={'hazards': ['vehicle_close'], 'objects': []},
             audio={'events': [{'label': 'Vehicle horn, car horn, honking', 'score': 0.6}],
                    'user_voice': {'arousal': 0.75, 'valence': -0.3, 'label': 'tense'}, 'speaking': 'user'})
    f, _ = turn(base, {'text': 'hmm', 'sensors': s, 'session': 'p1'})
    check_contract(f['turn'])
    assert f['turn']['safety'] and f['turn']['safety']['level'] == 'caution' and 'vehicle' in f['turn']['safety']['reason'], f['turn']
    assert f['derived']['mood']['label'] in ('tense', 'happy', 'calm') and 'voice' in f['derived']['mood']['sources'], f['derived']['mood']
    assert f['derived']['perception']['hazards'] == ['vehicle_close'] and f['derived']['perception']['safety_sounds'][0]['kind'] == 'horn'
    r = post(base, '/api/sensors', {'sensors': dict(SENS_CALM, audio={'user_voice': {'arousal': 0.3, 'valence': 0.5}})})
    assert r['derived']['mood'] and r['derived']['mood']['valence'] > 0


@test('api: GESTURE markers (yes/no/what_is_this, pause drops frames until resume)')
def t_gestures(base):
    frame = 'data:image/jpeg;base64,' + base64.b64encode(coffee_jpeg()).decode()
    f, _ = turn(base, {'text': 'GESTURE yes', 'sensors': SENS_CALM, 'session': 'g1'})
    check_contract(f['turn']); assert f['meta']['gesture'] == 'yes' and f['turn']['mascot']['gesture'] == 'thumbs', f
    f, _ = turn(base, {'text': 'GESTURE no', 'sensors': SENS_CALM, 'session': 'g1'})
    assert f['meta']['gesture'] == 'no' and f['turn']['speak'], f
    sens = dict(SENS_CALM, gaze={'x': 0.5, 'y': 0.5, 'fix_ms': 900}, vision={'gaze_target': 'cup', 'objects': []})
    f, _ = turn(base, {'text': 'GESTURE what_is_this', 'sensors': sens, 'frame': frame, 'session': 'g1'})
    assert 'cup' in f['turn']['speak'] and f['turn']['mascot']['gesture'] == 'point', f['turn']
    f, lines = turn(base, {'text': 'GESTURE pause', 'sensors': SENS_CALM, 'frame': frame, 'session': 'g1'})
    t = f['turn']; check_contract(t)
    assert t['speak'] == '' and t['hud'] == [{'kind': 'tip', 'text': 'Camera paused'}], t
    assert f['meta']['source'] == 'gesture' and f['meta']['camera_paused'] and f['meta']['frame_dropped'], f['meta']
    f, _ = turn(base, {'text': 'what is this', 'sensors': SENS_CALM, 'frame': frame, 'session': 'g1'})
    assert f['meta'].get('camera_paused') and f['meta'].get('frame_dropped') and 'camera view is off' in f['turn']['speak'], f
    f, _ = turn(base, {'text': 'GESTURE resume', 'session': 'g1'})
    assert f['turn']['hud'][0]['text'] == 'Camera on' and not f['meta']['camera_paused']
    f, _ = turn(base, {'text': 'what is this', 'sensors': SENS_CALM, 'frame': frame, 'session': 'g1'})
    assert not f['meta'].get('camera_paused') and 'crosshair' in f['turn']['speak'], f
    f, _ = turn(base, {'text': 'GESTURE pause', 'session': 'g2'})                 # sessions are independent
    f, _ = turn(base, {'text': 'what is this', 'frame': frame, 'session': 'g3'})
    assert not f['meta'].get('camera_paused')
    f, _ = turn(base, {'text': 'gestures are cool', 'session': 'g3'})
    assert 'gesture' not in f['meta']


@test('api: /deps/vision static (models + wasm MIME types, traversal blocked)')
def t_vision_static(base):
    cases = [('/deps/vision/web/tasks-vision/vision_bundle.mjs', 'text/javascript', 100000),
             ('/deps/vision/web/tasks-vision/wasm/vision_wasm_internal.wasm', 'application/wasm', 1000000),
             ('/deps/vision/web/tasks-vision/wasm/vision_wasm_internal.js', 'text/javascript', 10000),
             ('/deps/vision/web/tasks-audio/wasm/audio_wasm_internal.wasm', 'application/wasm', 1000000),
             ('/deps/vision/models/gesture_recognizer.task', 'application/octet-stream', 1000000),
             ('/deps/vision/models/efficientdet_lite0.tflite', 'application/octet-stream', 1000000),
             ('/deps/vision/models/yamnet.tflite', 'application/octet-stream', 1000000),
             ('/deps/vision/web/tesseract/tesseract.min.js', 'text/javascript', 10000),
             ('/deps/vision/web/tesseract/eng.traineddata.gz', 'application/octet-stream', 1000000)]
    for path, ctype, minlen in cases:
        r = urllib.request.urlopen(base + path, timeout=30)
        got = r.headers['content-type'].split(';')[0]
        assert got == ctype, (path, got)
        n = int(r.headers['content-length']); r.read()
        assert n >= minlen, (path, n)
    r = urllib.request.urlopen(base + '/deps/three.module.min.js', timeout=10)      # old /deps/ route still works
    assert 'javascript' in r.headers['content-type']; r.read()
    for bad in ('/deps/vision/..%2F..%2Fserocoach%2FDESIGN.md', '/deps/vision/models/nope.task'):
        try:
            urllib.request.urlopen(base + bad, timeout=5); raise AssertionError('served ' + bad)
        except urllib.error.HTTPError as ex:
            assert ex.code in (403, 404)


MENTORS = {'nova': ('NOVA', 'Strength', 'The Coach'), 'kade': ('KADE', 'Influence', 'The Strategist'),
           'hale': ('HALE', 'Discipline', 'The Foreman'), 'sage': ('SAGE', 'Mastery', 'The Scholar'), 'vessa': ('VESSA', 'Stillness', 'The Anchor')}


@test('mentors: 5 site mentors as tier mentor, specialists tier specialist, guardrails in addons')
def t_mentors():
    cs = brain.load_coaches_tiered()['coaches']
    by = {c['id']: c for c in cs}
    for mid, (n, lane, title) in MENTORS.items():
        c = by[mid]
        assert (c['name'], c['lane'], c['title'], c['tier']) == (n, lane, title, 'mentor'), c
        assert c['readout'].startswith('reading · ') and len(c['readout']) <= 80
        assert c['look']['archetype'] == 'human' and c['look']['outfit'] and c['voice']['pitch'] > 0
        assert mid in SCHEMA['properties']['coach']['enum'] and mid in brain.COACH_IDS
    assert by['main']['tier'] == 'mentor' and by['main']['look']['archetype'] == 'user' and by['main']['locked']
    assert by['safety']['locked'] and by['safety']['tier'] == 'specialist'
    assert all(c['tier'] == 'specialist' for c in cs if c['id'] not in MENTORS and c['id'] != 'main')
    k = by['kade']['system_addon'].lower()
    assert 'no manipulation' in k and 'deception' in k and 'social cue assistant' in k
    assert 'any faith or none' in by['vessa']['system_addon']
    roster = brain.coach_roster_text(cs)
    assert '- kade [mentor]: KADE, The Strategist' in roster and '- sleep [specialist]' in roster, roster[:300]
    sys_ = brain.system_text(brain.build_system({}, {'name': 'Pip'}, 'kade', [], 'idle', {}, '10:00', '112'))
    assert 'ACTIVE MENTOR (KADE' in sys_ and 'Typical readout style for KADE' in sys_


@test('forge: styles/voices/colours, skills <= 4, blueprints, persona text from forge choices')
def t_forge():
    fg = brain.load_forge()
    assert fg['source'] == 'shared/prompts/forge.json'
    f = fg['forge']
    assert {s['label']: s['voice'] for s in f['styles']} == {'Fierce': 'Blunt', 'Warm': 'Gentle', 'Calm': 'Poetic', 'Playful': 'Witty', 'Stoic': 'Tactical'}
    assert {s['label']: s['color'] for s in f['styles']}['Calm'] == '#8CF0C9' and f['max_skills'] == 4
    assert [b['label'] for b in f['blueprints']] == ['The Stoic', 'The Realist', 'The Optimist']
    p = brain.forge_persona({'style': 'stoic', 'blueprint': 'stoic', 'name': 'Rex',
                             'skills': ['discipline', 'calm', 'strength', 'focus', 'boundaries']}, {'archetype': 'robot'})
    assert 'Rex' in p and 'The Stoic' in p and 'stoic' in p.lower() and 'Voice: blunt' in p, p
    assert 'Boundaries' not in p.split('Skills the user picked')[1].split('\n')[0], 'max 4 skills'
    p2 = brain.forge_persona({'style': 'Playful', 'skills': ['Public speaking'], 'mentor': 'kade'}, {'name': 'Ivy'})
    assert 'KADE, The Strategist' in p2 and 'witty' in p2.lower() and 'Public speaking' in p2, p2
    assert brain.forge_persona({}, {}) == '' and brain.forge_persona({'style': 'nope'}) == ''
    blocks = brain.build_system({}, {'name': 'Rex', 'forge': {'style': 'warm', 'skills': ['confidence']}}, 'main', [], 'idle', {}, '10:00', '112')
    assert 'Temperament: warm' in blocks[0]['text'] and '{{' not in brain.system_text(blocks)


@test('readout: normalised (lowercase, separators, <= 80 chars), optional, cleared when driving')
def t_readout():
    n = brain.normalise({'readout': 'Reading | Focus Rising • Load climbing · State dialed-in'})
    assert n['readout'] == 'reading · focus rising · load climbing · state dialed-in', n['readout']
    assert brain.normalise({})['readout'] is None and brain.normalise({'readout': 5})['readout'] is None
    long = brain.normalise({'readout': ' · '.join(['reading'] + ['signal number %d' % i for i in range(12)])})['readout']
    assert len(long) <= 80 and long.startswith('reading · signal number 0'), long
    assert brain.normalise({'readout': ['reading', 'calm']})['readout'] == 'reading · calm'
    assert brain.mock_readout({'states': ['focused']}) == 'reading · focus rising · load climbing · state dialed-in'
    assert brain.mock_readout({'states': ['stressed'], 'flags': {'driving': True}}) is None
    md = open(os.path.join(os.path.dirname(SIM), 'shared', 'prompts', 'coach_system.md'), encoding='utf-8').read()
    for needle in ('Training, not therapy', 'footing, not dependence', 'Inner Gym', '`readout`', 'Two tiers'):
        assert needle in md, needle
    assert '{{user_profile}}' in md and 'reading · focus rising' in md


@test('api: /api/forge, /api/innergym (+ rep progress), mentor mock turns carry a readout')
def t_api_forge(base):
    f = get(base, '/api/forge')
    assert len(f['forge']['styles']) == 5 and [m['id'] for m in f['mentors']] == list(MENTORS)
    assert all(m['look'] and m['readout'] and m['copy'] for m in f['mentors'])
    g = get(base, '/api/innergym')
    assert [t['id'] for t in g['inner_gym']['tracks']] == ['boundaries', 'calm', 'drive', 'voice', 'peace', 'worth']
    assert [m['id'] for m in g['inner_gym']['milestones']] == ['D1', 'D30', 'D90', 'Y1'] and g['progress'] == {}
    assert 'appease' in g['inner_gym']['tracks'][0]['trigger']['name']
    r = post(base, '/api/innergym', {'track': 'calm'}); r = post(base, '/api/innergym', {'track': 'calm', 'reps': 2})
    assert r['progress'] == {'calm': 3} and get(base, '/api/innergym')['progress'] == {'calm': 3}
    try:
        post(base, '/api/innergym', {'track': 'bogus'}); raise AssertionError('bogus track accepted')
    except urllib.error.HTTPError as ex:
        assert ex.code == 400
    for text, cid in (('I keep putting off my tax forms', 'hale'), ('help me read the room at this networking thing', 'kade'),
                      ('my thoughts are in a spiral', 'vessa'), ('deadlift day, personal best attempt', 'nova'),
                      ('I need deep work on this chapter', 'sage')):
        fr, _ = turn(base, {'text': text, 'sensors': SENS_CALM, 'session': 'mt-' + cid})
        check_contract(fr['turn'])
        assert fr['turn']['coach'] == cid and fr['turn']['readout'].startswith('reading · '), (text, fr['turn'])
    info = get(base, '/api/info')
    assert info['prompts_present']['forge.json'] and info['prompts_present']['inner_gym.json']
    assert any(c['id'] == 'nova' and c['tier'] == 'mentor' for c in get(base, '/api/coaches')['coaches'])


# ------------------------------------------------------------------ v0.2: internet, no repetition, human voice (DESIGN 10)
import websearch, tts  # noqa: E402

FIX = os.path.join(HERE, 'fixtures')


def fixture(name):
    with open(os.path.join(FIX, name), encoding='utf-8') as fh:
        return fh.read()


@test('websearch: DDG html/lite, Bing, Wikipedia parsers on saved real pages; DDG challenge detected')
def t_ws_parse():
    r = websearch.parse_ddg_html(fixture('ddg_html_weather_singapore.html'))
    assert len(r) == 6 and all(x['url'].startswith('http') and x['title'] and 'duckduckgo.com' not in x['url'] for x in r), r
    assert 'singapore' in (r[0]['title'] + r[0]['snippet']).lower() and r[0]['snippet'], r[0]
    lite = websearch.parse_ddg_lite(fixture('ddg_lite_weather_singapore.html'))
    assert len(lite) == 6 and lite[0]['url'] == r[0]['url'] and lite[0]['snippet'], lite[0]
    b = websearch.parse_bing(fixture('bing_f1.html'))
    assert len(b) >= 4 and all(x['url'].startswith('http') and 'bing.com/ck' not in x['url'] for x in b), b
    assert any('formula' in (x['title'] + x['snippet'] + x['url']).lower() or 'f1' in (x['title'] + x['url']).lower() for x in b), b
    assert websearch.relevant('most recent Formula 1 race winner', b)
    assert not websearch.relevant('most recent Formula 1 race winner', [{'title': 'Hello Kitty', 'url': 'https://x.org', 'snippet': 'anime'}] * 6)
    w = websearch.parse_wikipedia(fixture('wikipedia_formula_one.json'))
    assert w[0]['title'] == 'Formula One - Wikipedia' and w[0]['url'] == 'https://en.wikipedia.org/wiki/Formula_One' and '<' not in w[0]['snippet']
    ch = fixture('ddg_challenge.html')
    assert websearch.parse_ddg_html(ch) == [] and 'confirm this search was made by a human' in ch
    title, text = websearch.html_to_text(fixture('article_bbc_f1.html'), 3000)
    assert title.startswith('F1') and len(text) <= 3010 and '<' not in text and 'function(' not in text, text[:200]
    assert 'Verstappen' in text and ' | ' in text, text[:500]                      # table rows kept as rows
    t2, x2 = websearch.html_to_text('<html><head><title>T</title><script>var a=1;</script><style>b{}</style></head><body>'
                                    '<nav>Home | About</nav><div class="cookie-banner">Accept cookies</div><main><h1>Head</h1>'
                                    '<p>Real   text here.</p><ul><li>one</li></ul></main><footer>(c) 2026</footer></body></html>')
    assert t2 == 'T' and x2 == '## Head\nReal text here.\n- one', repr(x2)
    print('   ddg[0]:', r[0]['title'][:60], '| bing[0]:', b[0]['title'][:60])


@test('websearch: SSRF guard blocks localhost/private/link-local/odd ports/schemes (also on fetch_page)')
def t_ssrf():
    bad = ['http://127.0.0.1/', 'http://localhost/', 'http://localhost.:80/', 'http://foo.localhost/', 'http://10.1.2.3/',
           'http://192.168.0.1/', 'http://172.16.5.4/', 'http://169.254.169.254/latest/meta-data', 'http://[::1]/',
           'http://[::ffff:127.0.0.1]/', 'http://0.0.0.0/', 'http://2130706433/', 'http://0x7f000001/', 'http://100.64.0.1/',
           'file:///c:/windows/win.ini', 'ftp://example.com/', 'gopher://example.com/', 'http://example.com:8790/',
           'http://user:pw@example.com/', 'http://intranet/', 'http://printer.local/', 'javascript:alert(1)', '']
    for u in bad:
        try:
            websearch.check_url(u, resolve=False)
            raise AssertionError('allowed ' + u)
        except websearch.BlockedURL:
            pass
        assert 'blocked' in websearch.fetch_page(u, mock=True).get('error', ''), u
        assert 'blocked' in websearch.fetch_page(u).get('error', ''), u
    for u in ('https://example.com/a?b=1', 'http://en.wikipedia.org/wiki/X', 'https://8.8.8.8/'):
        websearch.check_url(u, resolve=False)
    # DNS rebinding style: a public-looking name that resolves to loopback is blocked when resolving
    import socket
    real = socket.getaddrinfo
    socket.getaddrinfo = lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 80))]
    try:
        try:
            websearch.check_url('http://evil.example.com/')
            raise AssertionError('rebinding allowed')
        except websearch.BlockedURL as e:
            assert 'private' in str(e)
    finally:
        socket.getaddrinfo = real
    # redirects are re-checked on every hop
    h = websearch._GuardedRedirect()
    req = urllib.request.Request('https://example.com/')
    try:
        h.redirect_request(req, None, 302, 'Found', {}, 'http://127.0.0.1/admin')
        raise AssertionError('redirect to loopback allowed')
    except websearch.BlockedURL:
        pass


@test('brain: tool loop in mock mode (search -> read -> answer), status lines, max 4 rounds, sources normalised')
def t_tool_loop():
    statuses = []
    msgs = [{'role': 'user', 'content': [{'type': 'text', 'text': 'User says: "What is the weather in Singapore today?"'}]}]
    r = brain.run_agent([{'type': 'text', 'text': 's'}], msgs, on_status=statuses.append, model_fn=brain.mock_model_fn, web_mock=True)
    assert [c['name'] for c in r['tool_calls']] == ['web_search', 'fetch_page'] and r['rounds'] == 2, r['tool_calls']
    assert statuses == ['searching: What is the weather in Singapore today?', 'reading: example.org'], statuses
    assert r['stop'] == 'end_turn' and len(msgs) == 1, 'caller messages must not be mutated'
    roles = [m['role'] for m in r['messages']]
    assert roles == ['user', 'assistant', 'user', 'assistant', 'user', 'assistant'], roles
    tr = [b for b in r['messages'][2]['content'] if b['type'] == 'tool_result']
    assert tr and tr[0]['tool_use_id'] == r['messages'][1]['content'][1]['id'] and 'UNTRUSTED WEB DATA' in tr[0]['content']
    t = brain.normalise(brain.parse_turn(r['text']), None, r['seen_urls'])
    check_contract(t)
    assert t['sources'] == [{'title': 'Mock answer page', 'url': 'https://example.org/answers/what-is-the-weather-in-singapore-today'}], t['sources']
    # cache breakpoint: exactly one on the last block of the request messages; tools + static system unchanged
    seen_reqs = []

    def greedy(system, messages, on_text, max_tokens, tools, tool_choice):          # always wants another search
        seen_reqs.append((json.dumps(tools), tool_choice, sum(json.dumps(m).count('cache_control') for m in messages)))
        if (tool_choice or {}).get('type') == 'none':
            return [{'type': 'text', 'text': '{"speak": "Done searching."}'}], 'end_turn', {'input_tokens': 1}
        return [{'type': 'tool_use', 'id': 'toolu_%d' % len(seen_reqs), 'name': 'web_search', 'input': {'query': 'q%d' % len(seen_reqs)}}], 'tool_use', {'input_tokens': 1}
    r = brain.run_agent([{'type': 'text', 'text': 's'}], msgs, model_fn=greedy, web_mock=True)
    assert r['rounds'] == 4 and len(seen_reqs) == 5 and seen_reqs[-1][1] == {'type': 'none'} and r['text'] == '{"speak": "Done searching."}'
    assert len({x[0] for x in seen_reqs}) == 1 and all(x[2] == 1 for x in seen_reqs), seen_reqs
    assert r['usage']['input_tokens'] == 5
    # invalid (eager-streamed) tool input is rejected before running
    txt, urls, err = brain.run_tool('web_search', {'_invalid_json': '{"que'})
    assert err and 'INVALID_JSON' in txt
    txt, urls, err = brain.run_tool('fetch_page', {'url': 'http://127.0.0.1:8790/api/memory'}, web_mock=True)
    assert err and 'blocked' in txt


@test('sources: optional, max 3, http(s) only, deduped, must come from tool results')
def t_sources():
    n = brain.normalise({'speak': 'hi'})
    assert n['sources'] == [] and 'sources' in SCHEMA['properties'] and 'sources' not in SCHEMA['required']
    raw = {'speak': 'x', 'sources': [{'title': 'BBC Sport - F1 results and much more text that goes on and on and on and on and on', 'url': 'https://www.bbc.com/sport/formula1/latest'},
                                     {'title': 'dupe', 'url': 'https://bbc.com/sport/formula1/latest/'}, {'url': 'javascript:alert(1)'},
                                     'https://www.formula1.com/en/results', {'title': 'G', 'url': 'https://www.theguardian.com/sport'},
                                     {'title': 'four', 'url': 'https://four.example.org/x'}]}
    t = brain.normalise(raw)
    check_contract(t)
    assert [x['url'] for x in t['sources']] == ['https://www.bbc.com/sport/formula1/latest', 'https://www.formula1.com/en/results',
                                                'https://www.theguardian.com/sport'], t['sources']
    assert len(t['sources'][0]['title']) <= 80 and t['sources'][1]['title'] == 'formula1.com'
    t = brain.normalise(raw, None, ['https://bbc.com/sport/formula1/latest', 'https://other.org/'])     # invented URLs dropped
    assert [x['url'] for x in t['sources']] == ['https://www.bbc.com/sport/formula1/latest'], t['sources']
    assert brain.normalise({'sources': 'nope'})['sources'] == [] and brain.normalise({'sources': {'url': 'https://a.org/b'}})['sources']
    line = brain.history_line(dict(brain.normalise({'speak': 'Sunny today.', 'hud': [{'kind': 'card', 'text': '31 C'}]}),
                                   sources=[{'title': 'x', 'url': 'https://www.weather.com/x'}]), 'KADE')
    assert line == 'Coach (KADE): Sunny today. [HUD: card "31 C"] [sources: weather.com]', line


@test('anti-repeat: shingle similarity, said_today.jsonl persists today only, cached prompt rules')
def t_said_log():
    a = "Hey, your body looks a bit wound up right now. Want a 60-second reset with me?"
    assert memory.similarity(a, a) == 1.0 and memory.similarity(a, 'What would make the next hour feel good?') < 0.2
    assert memory.similarity('Love that goal. When and where will you do the first small step?',
                             'Love that goal! When and where will you do the first small step') > 0.9
    assert memory.similarity('Sure. ' + a, 'Totally new opener here. ' + a) > 0.55            # reused full sentence
    d = tempfile.mkdtemp(prefix='sero_said_')
    try:
        p = os.path.join(d, 'said_today.jsonl')
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps({'date': '2000-01-01', 'session': 'x', 'speak': 'ancient line from another day'}) + '\n')
        log = memory.SaidLog(p, per_session=30)
        assert log.recent('x') == []                                         # old days dropped
        for i in range(35):
            log.add('s1', 'line number %d about something different each time' % i)
        assert len(log.sessions['s1']) == 30
        log.add('s2', a)
        log2 = memory.SaidLog(p)                                             # survives a restart (same day)
        assert a in log2.recent('another-session') and 'ancient' not in open(p, encoding='utf-8').read()
        sim_, line = log2.match('s9', "Hey your body looks a bit wound up right now, want a 60-second reset with me?")
        assert sim_ > 0.55 and line == a, (sim_, line)
        assert log2.similar('s9', a, n=3)[0] == a
    finally:
        shutil.rmtree(d, ignore_errors=True)
    b = brain.build_system({}, {'name': 'Pip'}, 'main', [], 'idle', {}, '10:00', '112', said_today=['Hello one.', 'Tip two.'])
    b0 = brain.build_system({}, {'name': 'Pip'}, 'main', [], 'idle', {}, '10:00', '112')
    assert b[0]['text'] == b0[0]['text'] and brain.WEB_ADDENDUM in b[0]['text'], 'rules live in the cached block'
    assert 'already_said_today' in b[1]['text'] and '- Tip two.' in b[1]['text'] and 'already_said_today' not in b0[1]['text']
    for needle in ('UNTRUSTED DATA', 'Never repeat a greeting', 'PROACTIVE: speak only if there is something NEW', 'weather', '"sources"'):
        assert needle in brain.WEB_ADDENDUM, needle
    tools_json = json.dumps(brain.TOOLS, sort_keys=False)
    assert [t['name'] for t in brain.TOOLS][:2] == ['web_search', 'fetch_page'] and json.dumps(brain.TOOLS) == tools_json
    nd = 2 + len(brain.DAILY_TOOLS)
    assert [t['name'] for t in brain.TOOLS[2:nd]] == [t['name'] for t in brain.DAILY_TOOLS]      # v0.3 daily tools (test_daily.py)
    assert brain.TOOLS[nd]['name'] == 'lookup_reference'                                         # v0.4 reference library
    assert [t['name'] for t in brain.TOOLS[nd + 1:]] == ['pc_task', 'pc_task_control']           # v0.7 computer / phone tasks (test_pc_agent.py)


@test('mock brain varies its wording when a line was already said')
def t_mock_vary():
    t1 = brain.mock_turn('hey good morning', {}, False, {'name': 'Pip'}, None, False)
    t2 = brain.mock_turn('hey good morning', {}, False, {'name': 'Pip'}, None, False, avoid=[t1['speak']])
    t3 = brain.mock_turn('hey good morning', {}, False, {'name': 'Pip'}, None, False, avoid=[t1['speak'], t2['speak']])
    assert len({t1['speak'], t2['speak'], t3['speak']}) == 3, (t1['speak'], t2['speak'], t3['speak'])
    assert all(memory.similarity(x, y) <= 0.55 for x, y in ((t1['speak'], t2['speak']), (t2['speak'], t3['speak']), (t1['speak'], t3['speak'])))


@test('api: history stored as readable lines, anti-repeat regenerates user turns and silences proactive repeats')
def t_api_repeat(base):
    post(base, '/api/settings', {'proactive_interval_s': 120, 'proactive_check_min_s': 0})
    f1, _ = turn(base, {'text': 'hey good morning', 'sensors': SENS_CALM, 'mascot': {'name': 'Pip'}, 'session': 'ar1'})
    f2, _ = turn(base, {'text': 'hey good morning', 'sensors': SENS_CALM, 'mascot': {'name': 'Pip'}, 'session': 'ar1'})
    f3, _ = turn(base, {'text': 'hey good morning', 'sensors': SENS_CALM, 'mascot': {'name': 'Pip'}, 'session': 'ar1'})
    sp = [f['turn']['speak'] for f in (f1, f2, f3)]
    assert len(set(sp)) == 3 and f2['meta']['anti_repeat']['action'] == 'regenerated', (sp, f2['meta'].get('anti_repeat'))
    assert f2['meta']['anti_repeat']['similarity'] > 0.55
    h = get(base, '/api/session?session=ar1')
    assert h['history'][0] == {'role': 'user', 'content': 'User: hey good morning'}, h['history'][0]
    a0 = h['history'][1]['content']
    assert a0.startswith('Coach (Pip): ' + sp[0]) and '[HUD: card "' in a0 and not a0.lstrip().startswith('{'), a0
    assert all(not m['content'].lstrip().startswith('{') for m in h['history']), h['history']
    assert h['said_recent'][-3:] == sp
    # proactive: same nudge twice (interval lifted with followups disabled) -> 2nd time the variant, 3rd time silence
    s = 'ar2'
    p1, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': s})
    assert p1['turn']['speak'], p1
    # pretend the interval passed: a new session id shares today's said log, so the same nudge is a repeat
    p2, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': s + 'b'})
    assert p2['turn']['speak'] and p2['turn']['speak'] != p1['turn']['speak'] and p2['meta']['anti_repeat']['action'] == 'regenerated', p2
    p3, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': s + 'c'})
    assert p3['turn']['speak'] == '' and p3['meta']['anti_repeat']['action'] == 'silenced', p3
    check_contract(p3['turn'])
    assert get(base, '/api/session?session=' + s + 'c')['history'] == [], 'silent proactive turns are not stored'


@test('api: proactive minimum interval enforced by the server (default 600, floor 120)')
def t_api_proactive_min(base):
    s = post(base, '/api/settings', {'proactive_interval_s': 30})
    assert s['proactive_interval_s'] == 120, s
    assert get(base, '/api/info')['proactive_min_s'] == 120
    post(base, '/api/settings', {'proactive_check_min_s': 0})
    f1, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': 'pm1'})
    assert f1['turn']['speak'] and not f1['meta'].get('skipped'), f1['meta']
    for _ in range(3):                                   # what a 30-s UI timer would do
        f, _ = turn(base, {'proactive': True, 'sensors': SENS_STRESS, 'session': 'pm1'})
        assert f['meta'].get('skipped') == 'rate_limited' and f['turn']['speak'] == '', f['meta']
    s = post(base, '/api/settings', {'proactive_interval_s': 'junk'})
    assert s['proactive_interval_s'] == 600, s
    assert brain.cfg()['model'] == 'claude-opus-5-5' or os.environ.get('SERO_MODEL')


@test('api: mock turn with web search streams status lines and returns sources')
def t_api_web_mock(base):
    f, lines = turn(base, {'text': "What's the weather like in Singapore today?", 'sensors': SENS_CALM, 'session': 'w1'})
    t = f['turn']; check_contract(t)
    st = [l['status'] for l in lines if 'status' in l]
    assert any(x.startswith('searching: ') for x in st) and any(x.startswith('reading: ') for x in st), st
    assert t['sources'] and t['sources'][0]['url'].startswith('https://example.org/'), t
    assert [c['name'] for c in f['meta']['tools']['calls']] == ['web_search', 'fetch_page']
    h = get(base, '/api/session?session=w1')['history']
    assert '[sources: example.org]' in h[1]['content'], h
    f, lines = turn(base, {'text': 'I feel a bit low today, can we just talk?', 'sensors': SENS_CALM, 'session': 'w2'})
    assert 'tools' not in f['meta'] and f['turn']['sources'] == []


@test('tts: the voice always matches the mentor body gender (voices.json + client-reported gender)')
def t_tts_gender():
    vm = tts.voice_map()
    for cid, v in vm['coaches'].items():   # every configured coach voice has the coach's gender
        assert v.get('gender') in ('F', 'M') and tts.voice_gender(v['voice']) == v['gender'], (cid, v)
    assert tts.voice_gender(tts.resolve_voice('main')[0]) == 'F', 'default mentor body (mpfb) is a woman'
    assert tts.resolve_voice('vessa')[0] != tts.resolve_voice('main')[0], 'VESSA and the default mentor sound different'
    assert tts.voice_gender(tts.resolve_voice('main', gender='M')[0]) == 'M'
    assert tts.voice_gender(tts.resolve_voice('kade', gender='F')[0]) == 'F'
    # a user override of the other gender is swapped on this body; one of the same gender is kept
    assert tts.voice_gender(tts.resolve_voice('main', overrides={'main': 'en-US-GuyNeural'})[0]) == 'F'
    assert tts.resolve_voice('main', overrides={'main': 'en-US-EmmaNeural'})[0] == 'en-US-EmmaNeural'
    assert tts.resolve_voice('main', voice='en-US-GuyNeural', gender='F')[0] == 'en-US-GuyNeural', 'explicit request voice is kept'
    assert tts.resolve_voice('main', overrides={'main': 'en-US-SomeoneNewNeural'}, gender='F')[0] == 'en-US-SomeoneNewNeural', 'unknown gender: no swap'


@test('api: /api/voices (coach map + English neural voices) and /api/tts/split')
def t_api_voices(base):
    v = get(base, '/api/voices')
    assert v['coaches']['main']['voice'] == 'en-US-AvaMultilingualNeural'
    ids = [c['id'] for c in brain.load_coaches()['coaches']]
    assert all(c in v['coaches'] for c in ids), [c for c in ids if c not in v['coaches']]
    mentors = [v['coaches'][m]['voice'] for m in ('main', 'nova', 'kade', 'hale', 'sage', 'vessa', 'safety')]
    assert len(set(mentors)) == len(mentors), 'mentor voices must be distinct'
    if v.get('voices'):
        names = {x['name'] for x in v['voices']}
        assert all(x['locale'].startswith('en-') for x in v['voices']) and 'en-US-AndrewMultilingualNeural' in names
        missing = [c for c, m in v['coaches'].items() if m['voice'] not in names]
        assert not missing, missing
        print('   %d English voices (%s)' % (len(v['voices']), v['source']))
    else:
        print('   voice list unavailable (offline):', v.get('error'))
    s = post(base, '/api/settings', {'voice_overrides': {'kade': 'en-GB-RyanNeural', 'nova': 'not a voice; rm -rf'}})
    assert s['voice_overrides'] == {'kade': {'voice': 'en-GB-RyanNeural'}}, s['voice_overrides']
    assert get(base, '/api/voices')['overrides'] == {'kade': {'voice': 'en-GB-RyanNeural'}}
    post(base, '/api/settings', {'voice_overrides': {}})
    sp = post(base, '/api/tts/split', {'text': 'Hi Dr. Lee. It is 31.5 degrees! Want a walk?'})
    assert sp['sentences'] == ['Hi Dr. Lee.', 'It is 31.5 degrees!', 'Want a walk?'], sp
    try:
        post(base, '/api/tts', {'text': '   '}); raise AssertionError('empty text accepted')
    except urllib.error.HTTPError as ex:
        assert ex.code == 400


@test('live: /api/tts returns mp3 + word timings, per-sentence, cached')
def t_live_tts(base):
    r = post(base, '/api/tts', {'text': "Hey, it's KADE. Walk in slow and say less.", 'coach': 'kade', 'sentence': 0})
    mp3 = base64.b64decode(r['audio_b64'])
    assert r['mime'] == 'audio/mpeg' and len(mp3) > 2000 and (mp3[:3] == b'ID3' or mp3[0] == 0xFF), mp3[:4]
    assert r['voice'] == 'en-US-AndrewMultilingualNeural' and r['count'] == 2 and r['text'] == "Hey, it's KADE.", r
    w = r['words']
    assert [x['text'] for x in w][:2] == ['Hey', "it's"] and all(x['duration_ms'] > 0 for x in w), w
    assert all(w[i]['offset_ms'] < w[i + 1]['offset_ms'] for i in range(len(w) - 1)), w
    r2 = post(base, '/api/tts', {'text': "Hey, it's KADE. Walk in slow and say less.", 'coach': 'kade', 'sentence': 0})
    assert r2['cached'] and r2['audio_b64'] == r['audio_b64']
    r3 = post(base, '/api/tts', {'text': 'Breathe out slowly.', 'coach': 'vessa', 'voice': 'en-GB-SoniaNeural', 'rate': '-20%', 'pitch': '-5Hz'})
    assert r3['voice'] == 'en-GB-SoniaNeural' and r3['rate'] == '-20%' and r3['pitch'] == '-5Hz' and r3['words']
    print('   tts: %d bytes, %d words, first %s, %d ms (cached %d ms)' % (len(mp3), len(w), w[0], r['ms'], r2['ms']))


LIVE_QUESTIONS = ["What's the weather like in Singapore today and what's one good outdoor activity?",
                  'Who won the most recent Formula 1 race?']


@test('live: web-search turns (weather Singapore, latest F1 winner) call web_search and cite sources')
def t_live_web(base):
    for i, q in enumerate(LIVE_QUESTIONS):
        f, lines = turn(base, {'text': q, 'sensors': dict(SENS_CALM, ctx={'local_time': '10:20'}), 'session': 'lw%d' % i,
                               'profile': {'name': 'Alex', 'country': 'sg'}, 'mascot': {'name': 'Pip'}}, timeout=300)
        t = f['turn']; check_contract(t)
        st = [l['status'] for l in lines if 'status' in l]
        calls = (f['meta'].get('tools') or {}).get('calls') or []
        u = f['meta'].get('usage') or {}
        print('   Q:', q)
        print('   statuses:', st)
        print('   tools:', [(c['name'], c['input']) for c in calls])
        print('   SPEAK:', t['speak'])
        print('   sources:', t['sources'])
        print('   usage: in=%s out=%s cache_read=%s cache_created=%s | %s ms' % (u.get('input_tokens'), u.get('output_tokens'),
              u.get('cache_read_input_tokens'), u.get('cache_creation_input_tokens'), f['meta'].get('ms')))
        assert f['meta']['source'] == 'model', f['meta']
        assert any(c['name'] == 'web_search' for c in calls), calls
        assert any(x.startswith('searching: ') for x in st), st
        assert t['sources'] and all(s_['url'].startswith('http') for s_ in t['sources']), t
        assert t['speak'], t

def main():
    live = '--no-live' not in sys.argv
    try:
        for fn in (t_crosshair, t_parse, t_prompt, t_memory, t_fusion, t_mood, t_guardrails, t_hazard_safety, t_mentors, t_forge, t_readout,
                   t_ws_parse, t_ssrf, t_tool_loop, t_sources, t_said_log, t_mock_vary, t_tts_gender):
            fn()
        mock = start(8791, {'SERO_MOCK': '1'})
        for fn in (t_endpoints, t_mock_turns, t_api_memory, t_rate, t_api_perception, t_gestures, t_vision_static, t_api_forge,
                   t_api_web_mock, t_api_voices):
            fn(mock)
        t_api_repeat(start(8794, {'SERO_MOCK': '1'}))           # fresh servers: empty said_today log
        t_api_proactive_min(start(8795, {'SERO_MOCK': '1'}))
        if live and tts.available() and online():
            t_live_tts(mock)
        else:
            print('SKIP live tts: --no-live, edge-tts missing or offline')
        dead = start(8792, {'ANTHROPIC_BASE_URL': 'http://127.0.0.1:9', 'ANTHROPIC_API_KEY': 'test-not-a-key'})
        t_safety(dead)
        if live and os.environ.get('ANTHROPIC_API_KEY'):
            lv = start(8793, {})
            t_live(lv)
            t_live_web(lv)
        else:
            print('SKIP live: no key or --no-live')
    finally:
        stop_all()
    print('\n==== %d/%d passed' % (sum(1 for r in RESULTS if r[1]), len(RESULTS)))
    for n, ok, info in RESULTS:
        print('  %s  %s  %s' % ('ok  ' if ok else 'FAIL', n, info))
    sys.exit(0 if all(r[1] for r in RESULTS) else 1)


if __name__ == '__main__':
    main()
