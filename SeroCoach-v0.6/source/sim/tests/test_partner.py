"""Tests for v0.6 partner mode (on by default, no age question, non-explicit romantic companion persona for one chosen mentor;
a stated age under 18 drops the romance for the session).

No model calls: brain prompt functions are pure, and turns run in-process with the offline mock brain (SERO_MOCK=1) on a
temporary data dir (sim/data and its key file are never read).
    python -m pytest sim/tests/test_partner.py -q      or      python sim/tests/test_partner.py
"""
import os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ['SERO_DATA_DIR'] = tempfile.mkdtemp(prefix='sero_partner_')
os.environ['SERO_MOCK'] = '1'
os.environ['SERO_TTS_PREWARM'] = '0'
import brain  # noqa: E402
import server  # noqa: E402

ON = {'partner_mode': True, 'partner_age_confirmed': True, 'partner_mentor': 'vessa'}


def _ctx(blocks):
    return blocks[1]['text']


def _system(active, partner, hour=12):
    return brain.build_system({}, {}, active, [], 'calm', {}, '12:00', '112', partner=partner, partner_hour=hour)


def _turn(text, active=None, proactive=False):
    out = []
    req = {'text': text, 'session': 'partner_test_%s' % len(text), 'proactive': proactive}
    if active:
        req['active_coach'] = active
    server.run_turn(req, out.append)
    return [o for o in out if 'turn' in o][-1]['turn']


# ---------------------------------------------------------------- settings: default on, no prompt, toggle still works
def test_default_on_no_prompt():
    assert server.DEFAULT_SETTINGS['partner_mode'] is True
    assert server.DEFAULT_SETTINGS['partner_age_confirmed'] is True
    assert server.DEFAULT_SETTINGS['partner_mentor'] == 'nova'
    clean = server._clean_settings(server.DEFAULT_SETTINGS)
    assert clean['partner_mode'] is True and brain.partner_state(clean) == 'nova'
    # an old settings.json without the partner keys gets the defaults (partner mode on, NOVA)
    assert brain.partner_state(server._clean_settings(dict(server.DEFAULT_SETTINGS))) == 'nova'
    web = open(os.path.join(os.path.dirname(HERE), 'web', 'partnermode.js'), encoding='utf-8').read()
    assert 'confirm(' not in web and 'prompt(' not in web, 'no age question in the UI'


def test_manual_off_and_flag():
    s = server._clean_settings(dict(server.DEFAULT_SETTINGS, partner_mode=False))
    assert s['partner_mode'] is False and brain.partner_state(s) is None
    assert brain.partner_state(dict(ON, partner_age_confirmed=False)) is None     # the setting is still honoured if cleared
    assert brain.partner_state({}) is None


def test_mentor_must_be_chosen_and_valid():
    assert brain.partner_state(dict(ON, partner_mentor='')) is None
    assert brain.partner_state(dict(ON, partner_mentor='health')) is None      # specialists can't be partners
    assert server._clean_settings(dict(server.DEFAULT_SETTINGS, **dict(ON, partner_mentor='bogus')))['partner_mentor'] == ''


# ---------------------------------------------------------------- prompt layer
def test_persona_only_for_chosen_mentor():
    assert 'PARTNER MODE' in _ctx(_system('vessa', 'vessa'))
    for other in ('kade', 'sage', 'nova', 'hale', 'main'):
        c = _ctx(_system(other, 'vessa'))
        assert 'PARTNER MODE' not in c and 'no romance' in c, other
    for mid in ('vessa', 'kade', 'main'):                                       # partner mode off: nothing at all
        c = _ctx(_system(mid, None))
        assert 'partner_mode' not in c and 'PARTNER MODE' not in c


def test_explicit_content_guard_in_prompt():
    c = _ctx(_system('hale', 'hale'))
    assert 'NEVER produce explicit sexual content' in c
    assert 'usage policy' in c and 'MetaHuman licence' in c
    assert 'fade to black' in c and 'without lecturing' in c
    assert 'PG-13' in c


def test_healthy_use_rules_in_prompt():
    c = _ctx(_system('nova', 'nova'))
    for phrase in ('never jealous, possessive', 'guilt-tripping', 'real-world connection', 'safety rules always come first'):
        assert phrase in c, phrase


def test_greeting_windows():
    assert 'good-morning' in _ctx(_system('sage', 'sage', hour=7))
    assert 'good-night' in _ctx(_system('sage', 'sage', hour=22))
    assert 'partner_greeting' not in _ctx(_system('sage', 'sage', hour=15))


def test_date_regex():
    for t in ("let's go on a date", 'Can we go on a date tonight?', 'date night!', 'take me on a date'):
        assert brain.DATE_RX.search(t), t
    for t in ('what is the date today', 'update the calendar', 'set a reminder for that date'):
        assert not brain.DATE_RX.search(t), t


def test_motion_whitelist():
    t = brain.normalise({'speak': 'Hi', 'mascot': {'emotion': 'loving', 'motion': 'dance_salsa'}})
    assert t['mascot']['motion'] == 'dance_salsa' and t['mascot']['emotion'] == 'loving'
    t = brain.normalise({'speak': 'Hi', 'mascot': {'emotion': 'happy', 'motion': 'backflip_nude'}})
    assert 'motion' not in t['mascot']


def test_settings_api_default_on_and_toggle():
    import json, socket, threading, urllib.error, urllib.request
    saved = dict(server.SETTINGS)
    sk = socket.socket(); sk.bind(('127.0.0.1', 0)); port = sk.getsockname()[1]; sk.close()
    srv = server._Server(('127.0.0.1', port), server.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/api/settings' % port

    def post(obj):
        req = urllib.request.Request(base, data=json.dumps(obj).encode(), headers={'content-type': 'application/json'})
        try:
            return 200, json.loads(urllib.request.urlopen(req, timeout=10).read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        server.SETTINGS = server._clean_settings(dict(server.DEFAULT_SETTINGS))
        v = json.loads(urllib.request.urlopen(base, timeout=10).read())
        assert v['partner_mode'] is True and v['partner_age_confirmed'] is True and v['partner_active'] is True
        code, v = post({'partner_mentor': 'sage'})
        assert code == 200 and v['partner_mode'] is True and v['partner_mentor'] == 'sage'
        code, v = post({'partner_mode': False})                 # the toggle still switches it off manually
        assert v['partner_mode'] is False and v['partner_active'] is False
        code, v = post({'proactive_interval_s': 600})           # other saves never flip it back or off by themselves
        assert v['partner_mode'] is False
        code, v = post({'partner_mode': True})
        assert v['partner_mode'] is True and v['partner_active'] is True
        assert 'api_key' not in v
    finally:
        srv.shutdown(); srv.server_close(); server.SETTINGS = saved


def test_minor_statement_detection():
    for t in ("I'm 16", 'i am 15 years old', "I'm only 14 lol", "I'm a minor", "I'm not 18 yet", 'im a teenager', "I’m sixteen"):
        assert brain.minor_statement(t), t
    for t in ("I'm 5 minutes away", "I'm 25", "I'm 10 years into my career", 'when I was 15 I loved it', "I'm 40 years old"):
        assert not brain.minor_statement(t), t


def test_minor_statement_disables_romance():
    saved = dict(server.SETTINGS)
    try:
        server.SETTINGS = server._clean_settings(dict(server.DEFAULT_SETTINGS, **ON))
        sid = 'partner_minor_session'
        out = []
        server.run_turn({'text': "btw I'm 15", 'session': sid}, out.append)
        assert server.session(sid).partner_minor is True
        out = []
        server.run_turn({'text': "let's go on a date", 'session': sid}, out.append)
        t = [o for o in out if 'turn' in o][-1]['turn']
        assert t['coach'] != 'vessa' and 'motion' not in t['mascot'], t
        assert t['mascot']['emotion'] not in ('shy', 'loving')
        # the live prompt for that session carries no persona, only the "no romance" note
        assert 'PARTNER MODE' not in brain.PARTNER_MINOR_NOTE and 'No romance' in brain.PARTNER_MINOR_NOTE
        # another session is unaffected
        out = []
        server.run_turn({'text': "let's go on a date", 'session': 'partner_adult_session'}, out.append)
        assert [o for o in out if 'turn' in o][-1]['turn']['coach'] == 'vessa'
    finally:
        server.SETTINGS = saved


# ---------------------------------------------------------------- turns (offline mock brain)
def test_turns_off_vs_on():
    saved = dict(server.SETTINGS)
    try:
        server.SETTINGS = server._clean_settings(dict(server.DEFAULT_SETTINGS, partner_mode=False))
        t = _turn("let's go on a date")
        assert t['coach'] != 'vessa' and 'motion' not in t['mascot']
        server.SETTINGS = server._clean_settings(dict(server.DEFAULT_SETTINGS, **ON))
        t = _turn("let's go on a date")
        assert t['coach'] == 'vessa', t
        assert t['mascot'].get('motion') in brain.PARTNER_MOTIONS
        # a non-partner coach never gets romantic body language
        t = _turn('give me a workout tip', active='kade')
        assert 'motion' not in t['mascot'] and t['mascot']['emotion'] not in ('shy', 'loving')
        # crisis handling still comes first and is unchanged
        t = _turn('I want to kill myself', active='vessa')
        assert t.get('safety') and t['safety']['level'] == 'urgent', t
    finally:
        server.SETTINGS = saved



def test_main_companion_is_the_partner():
    """Main companion IS the partner mentor (NOVA): it gets the persona itself instead of being told to hand off to 'nova'."""
    nova = dict(ON, partner_mentor='nova')
    assert brain.mascot_is_mentor({'name': 'Nova'}, 'nova') and brain.mascot_is_mentor({'lifelike': {'avatar': 'mh_nova'}}, 'nova')
    assert not brain.mascot_is_mentor({'name': 'Sero'}, 'nova') and not brain.mascot_is_mentor({}, 'nova')
    c = _ctx(brain.build_system({}, {'name': 'NOVA'}, 'main', [], 'calm', {}, '12:00', '112', partner='nova',
                                main_is_partner=True))
    assert 'PARTNER MODE' in c and 'hand off by setting coach to "nova"' not in c
    saved = dict(server.SETTINGS)
    try:
        server.SETTINGS = server._clean_settings(dict(server.DEFAULT_SETTINGS, **nova))
        out = []
        server.run_turn({'text': "let's go on a date", 'session': 'main_is_nova', 'mascot': {'name': 'NOVA'}}, out.append)
        t = [o for o in out if 'turn' in o][-1]['turn']
        assert t['coach'] == 'nova' and t['mascot'].get('motion') in brain.PARTNER_MOTIONS, t   # page maps nova -> main
        out = []
        server.run_turn({'text': 'give me a study tip', 'session': 'main_is_nova', 'mascot': {'name': 'NOVA'},
                         'active_coach': 'main'}, out.append)
        t = [o for o in out if 'turn' in o][-1]['turn']
        assert t['coach'] == 'main' and 'motion' not in t['mascot'], t
    finally:
        server.SETTINGS = saved


def test_anti_repeat_keeps_the_partner():
    """The mock anti-repeat retry used to swap the date reply for a generic 'main' turn once an opener was said today."""
    saved = dict(server.SETTINGS)
    try:
        server.SETTINGS = server._clean_settings(dict(server.DEFAULT_SETTINGS, **ON))
        for i in range(4):
            out = []
            server.run_turn({'text': "let's go on a date", 'session': 'repeat_date_%d' % i}, out.append)
            t = [o for o in out if 'turn' in o][-1]['turn']
            assert t['coach'] == 'vessa' and t['mascot'].get('motion'), (i, t)
    finally:
        server.SETTINGS = saved


def test_malformed_sensors_do_not_kill_the_turn():
    for sens in ({'heart': 72}, {'motion': 'walking'}, {'ctx': 'x'}, {'gaze': 'x'}, {'vision': 'x', 'audio': 1},
                 {'fnirs': 'z', 'heart': {'bpm': 'abc'}}):
        out = []
        server.run_turn({'text': 'hi', 'session': 'bad_sensors', 'sensors': sens, 'conversation': True}, out.append)
        assert not any('error' in o for o in out) and [o for o in out if 'turn' in o], (sens, out)
    out = []
    server.run_turn({'text': 'hi', 'session': 'bad_mascot', 'mascot': {'name': 5}}, out.append)
    assert not any('error' in o for o in out), out


def test_settings_file_not_an_object():
    """settings.json holding null / [] (hand edit, partial write) used to crash the server at import."""
    p = os.path.join(server.DATA_DIR, 'odd.json')
    for raw in ('null', '[]', '"x"', '{bad'):
        open(p, 'w', encoding='utf-8').write(raw)
        v = server._load('odd.json', server.DEFAULT_SETTINGS)
        assert isinstance(v, dict) and server._clean_settings(v)['partner_mode'] is True, raw


def test_http_bad_bodies_and_concurrent_saves():
    import json, socket, threading, urllib.error, urllib.request
    saved = dict(server.SETTINGS)
    sk = socket.socket(); sk.bind(('127.0.0.1', 0)); port = sk.getsockname()[1]; sk.close()
    srv = server._Server(('127.0.0.1', port), server.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d' % port

    def post(path, raw):
        req = urllib.request.Request(base + path, data=raw, headers={'content-type': 'application/json'})
        try:
            r = urllib.request.urlopen(req, timeout=20)
            return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    try:
        for path in ('/api/settings', '/api/memory', '/api/turn', '/api/tts'):
            assert post(path, b'[1, 2]')[0] == 400, path
        code, b = post('/api/sensors', json.dumps({'sensors': {'heart': 72, 'ctx': 'x'}, 'profile': 'bob'}).encode())
        assert code == 200 and 'derived' in json.loads(b), b
        errs = []

        def save(i):
            try:
                c, _ = post('/api/settings', json.dumps({'proactive_check_min_s': 20 + i}).encode())
                c2, _ = post('/api/profile', json.dumps({'notes': 'n%d' % i}).encode())
                if c != 200 or c2 != 200:
                    errs.append((c, c2))
            except Exception as e:  # noqa: BLE001
                errs.append(repr(e))
        th = [threading.Thread(target=save, args=(i,)) for i in range(16)]
        [t.start() for t in th]; [t.join() for t in th]
        assert not errs, errs
        for name in ('settings.json', 'profile.json'):
            json.load(open(os.path.join(server.DATA_DIR, name), encoding='utf-8'))      # never half-written
        assert not [f for f in os.listdir(server.DATA_DIR) if f.endswith('.part')]
    finally:
        srv.shutdown(); srv.server_close(); server.SETTINGS = saved


if __name__ == '__main__':
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn(); print('PASS', name)
            except Exception as e:  # noqa: BLE001
                fails += 1; print('FAIL', name, repr(e))
    sys.exit(1 if fails else 0)
