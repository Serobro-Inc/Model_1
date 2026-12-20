"""Sero Coach v0.3 daily assistant tests: reminders/timers/alarms, notes & lists, briefing, captions translation, visual Q&A
detail, navigation-lite, habits, calc/convert, local context.

Pure python (urllib, no browser). Starts its own servers (mock on 8799, live on 8798) with temporary data dirs and stops
only those processes.   python sim/tests/test_daily.py            (add --no-live to skip the real-model section)
"""
import base64, datetime, json, os, re, sys, tempfile, shutil, time, urllib.error, urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
import test_api as T  # noqa: E402  (helpers: start/stop_all/get/post/turn/check_contract/test/RESULTS)
from test_api import brain, check_contract, get, post, test, turn  # noqa: E402
import daily  # noqa: E402

SGT = ZoneInfo('Asia/Singapore')
NOW = datetime.datetime(2026, 10, 26, 15, 40, tzinfo=SGT)      # a Monday
SENS = dict(T.SENS_CALM, ctx={'light': 'bright'})


# ------------------------------------------------------------------ unit tests
@test('daily: "when" parser (relative, clock, tomorrow, weekday, ISO, bad input)')
def t_when():
    cases = {'in 2 minutes': NOW + datetime.timedelta(minutes=2), '2 minutes': NOW + datetime.timedelta(minutes=2),
             'in an hour and a half': NOW + datetime.timedelta(minutes=90), 'in 1h30m': NOW + datetime.timedelta(minutes=90),
             'in half an hour': NOW + datetime.timedelta(minutes=30), 'PT5M': NOW + datetime.timedelta(minutes=5),
             '16:05': NOW.replace(hour=16, minute=5), '3pm': NOW.replace(hour=15, minute=0) + datetime.timedelta(days=1),
             'tonight at 8': NOW.replace(hour=20, minute=0), 'tomorrow 9am': (NOW + datetime.timedelta(days=1)).replace(hour=9, minute=0),
             'tomorrow': (NOW + datetime.timedelta(days=1)).replace(hour=9, minute=0),
             'friday 18:00': datetime.datetime(2026, 10, 30, 18, 0, tzinfo=SGT), '8': NOW.replace(hour=20, minute=0),
             '2026-10-27T08:00': datetime.datetime(2026, 10, 27, 8, 0, tzinfo=SGT),
             '2026-10-27T08:00:00Z': datetime.datetime(2026, 10, 27, 16, 0, tzinfo=SGT)}
    for w, want in cases.items():
        got = daily.parse_when(w, NOW)
        assert got.replace(second=0, microsecond=0) == want.replace(second=0, microsecond=0), (w, got, want)
    for bad in ('', 'whenever', 'banana o clock', '25:00'):
        try:
            daily.parse_when(bad, NOW); raise AssertionError('accepted %r' % bad)
        except ValueError:
            pass


@test('daily: calc is exact and safe (no eval), tips/percent semantics, errors')
def t_calc():
    ok = {'86.40 * 15%': '12.96', '86.40 + 15%': '99.36', '15% of 86.40': '12.96', '0.1 + 0.2': '0.3', '(120 - 18) / 4': '25.5',
          '2^10': '1,024', '3 x 4': '12', '1,234.50 * 2': '2,469', '10 - 20%': '8', '2(3+4)': '14', 'sqrt(16)': '4',
          'round(2.675, 2)': '2.68', '7 // 2': '3', '-3^2': '-9', '$45 / 3': '15', 'two plus two'.replace('two', '2'): '4'}
    for e, want in ok.items():
        got = daily.calc(e)['result']
        assert got == want, (e, got, want)
    assert daily.calc('1/3')['result'] == '0.3333333333'
    for bad in ('__import__("os").system("x")', 'open("f")', '1/0', '9**9**9', 'a' * 300, '[1,2]', 'lambda: 1', '().__class__', ''):
        try:
            daily.calc(bad); raise AssertionError('accepted %r' % bad)
        except ValueError:
            pass


@test('daily: convert units, temperature, fuel, currency (mock rates), time zones; dimension errors')
def t_convert():
    c = {'mock': True, 'profile': {'city': 'Singapore'}, 'now': NOW, 'tz': SGT}
    assert daily.convert(5, 'km', 'mi', c)['result'] == '3.107 mi'
    assert daily.convert(350, 'F', 'C', c)['result'] == '176.7°C'
    assert daily.convert(2, 'cups', 'ml', c)['result'] == '473.2 ml'
    assert daily.convert(10, 'kg', 'lbs', c)['result'] == '22.05 lbs'
    assert daily.convert(30, 'mpg', 'L/100km', c)['result'] == '7.84 L/100 km'
    r = daily.convert(100, 'USD', 'SGD', c)
    assert r['result'] == '130.00 SGD' and r['kind'] == 'currency' and 'rate' in r, r
    assert daily.convert('100', 'euro', 'yen', c)['result'].endswith('JPY')
    r = daily.convert('15:00', 'London', 'Singapore', c)
    assert r['kind'] == 'time_zone' and r['result'] in ('22:00', '23:00'), r
    r = daily.convert('now', 'here', 'Tokyo', c)
    assert r['result'] == '16:40' and 'your time' in r['summary'], r
    for a in ((1, 'km', 'kg'), ('abc', 'km', 'mi'), (1, 'floops', 'km'), (1, '', 'km')):
        try:
            daily.convert(*a, ctx=c); raise AssertionError('accepted %r' % (a,))
        except ValueError:
            pass


@test('daily: time zones from profile (city/timezone/country), ctx.local_time override, tz_for variants')
def t_tz():
    assert daily.tz_label(daily.user_tz({'city': 'Singapore'})) == 'Asia/Singapore'
    assert daily.tz_label(daily.user_tz({'timezone': 'Europe/Dublin', 'city': 'Singapore'})) == 'Europe/Dublin'
    assert daily.tz_label(daily.user_tz({'country': 'jp'})) == 'Asia/Tokyo'
    assert daily.tz_label(daily.tz_for('Reykjavik')) == 'Atlantic/Reykjavik'
    assert daily.tz_for('UTC+5:30').utcoffset(None) == datetime.timedelta(hours=5, minutes=30)
    assert daily.tz_for('nowhere-land') is None
    n = daily.user_now({'city': 'Singapore'}, '07:15')
    assert n.strftime('%H:%M') == '07:15' and n.tzinfo.key == 'Asia/Singapore'
    real = datetime.datetime.now(SGT)
    assert abs((daily.user_now({'city': 'Singapore'}, real.strftime('%H:%M')) - real).total_seconds()) < 90   # real clock kept


@test('daily: store + scheduler fire timers on time; lists dedupe/remove; habits streak (no guilt)')
def t_store():
    d = tempfile.mkdtemp(prefix='sero_daily_')
    try:
        st = daily.DailyStore(os.path.join(d, 'daily.json'))
        ctx = daily.make_ctx(st, {'city': 'Singapore'}, mock=True)
        r = daily.run('set_timer', {'seconds': 1, 'label': 'tea'}, ctx)
        assert r['summary'].startswith('1 s timer started for tea'), r
        sch = daily.Scheduler(st, interval=0.2); sch.start()
        time.sleep(1.6)
        due = st.drain()
        assert [x['id'] for x in due] == [r['id']] and st.get(r['id'])['state'] == 'fired', due
        sch.stop_ev.set()
        t = daily.reminder_turn(st.get(r['id']))
        assert t['speak'] == 'Your 1-second tea timer is done.' and t['hud'][0]['text'].startswith('Timer done'), t
        r2 = daily.run('set_reminder', {'text': 'drink water', 'when': 'in 2 minutes'}, ctx)
        assert r2['in'] in ('2 min', '1 min 59 s') and 'drink water' in r2['summary'], r2
        assert daily.reminder_turn(dict(st.get(r2['id']), fired_at=time.time()))['speak'] == 'Reminder: drink water.'
        for bad in ({'text': '', 'when': 'in 2 min'}, {'text': 'x', 'when': 'yesterday-ish'}, {'text': 'x', 'when': '2020-01-01T00:00'}):
            try:
                daily.run('set_reminder', bad, ctx); raise AssertionError(bad)
            except ValueError:
                pass
        assert daily.run('list_reminders', {}, ctx)['count'] == 1
        assert daily.run('cancel_reminder', {'text': 'water'}, ctx)['cancelled'] == ['drink water']
        assert daily.run('list_reminders', {}, ctx)['count'] == 0
        a = daily.run('add_note', {'text': 'milk, eggs and bread', 'list': 'Shopping list'}, ctx)
        assert a['list'] == 'shopping' and a['added'] == ['milk', 'eggs', 'bread'], a
        a = daily.run('add_note', {'text': 'Milk; butter', 'list': 'groceries'}, ctx)
        assert a['added'] == ['butter'] and a['already_there'] == ['Milk'], a
        g = daily.run('get_notes', {'list': 'my shopping list'}, ctx)
        assert g['items'] == ['milk', 'eggs', 'bread', 'butter'] and g['summary'] == 'Shopping list (4): milk, eggs, bread and butter.', g
        rm = daily.run('remove_note', {'text': 'the eggs', 'list': 'shopping'}, ctx)
        assert rm['removed'] == ['eggs'] and rm['left'] == 3, rm
        daily.run('add_note', {'text': 'Parked on level 3, bay C12'}, ctx)
        assert daily.run('get_notes', {}, ctx)['items'] == ['Parked on level 3, bay C12']
        today = ctx['now'].date()
        st.habit('walk', (today - datetime.timedelta(days=2)).isoformat(), True)
        st.habit('walk', (today - datetime.timedelta(days=1)).isoformat(), True)
        h = daily.run('track_habit', {'name': 'Walk', 'done': True}, ctx)
        assert h['streak_days'] == 3 and h['summary'] == 'Walk logged for today. 3-day streak.', h
        assert not re.search(r'miss|broke|fail|should', json.dumps(h), re.I)
        assert daily.run('track_habit', {'name': 'all'}, ctx)['habits'][0]['name'] == 'walk'
        st2 = daily.DailyStore(os.path.join(d, 'daily.json'))                      # persisted
        assert len(st2.items('shopping')) == 3 and 'walk' in st2.data['habits']
        txt, err = daily.run_tool_text('calc', {'_invalid_json': '{"ex'}, ctx)
        assert err and 'INVALID_JSON' in txt
        txt, err = daily.run_tool_text('set_timer', {'seconds': 999999}, ctx)
        assert err and 'error' in json.loads(txt)
    finally:
        shutil.rmtree(d, ignore_errors=True)


@test('daily: tool definitions shared + byte-stable; addendum in the CACHED system block; per-turn context uncached')
def t_contract():
    shared = json.load(open(os.path.join(brain.PROMPTS, 'daily_tools.json'), encoding='utf-8'))
    names = [t['name'] for t in shared['tools']]
    assert names == list(daily.DAILY_TOOL_NAMES), names
    assert [t['name'] for t in brain.TOOLS] == ['web_search', 'fetch_page'] + names + ['lookup_reference', 'pc_task', 'pc_task_control']   # v0.4 library, v0.7 computer tasks
    for t in shared['tools']:
        s = t['input_schema']
        assert s['type'] == 'object' and s['additionalProperties'] is False and t['eager_input_streaming'] is True, t['name']
        assert len(t['description']) < 600, t['name']
    j1 = json.dumps(brain.TOOLS)
    b1 = brain.build_system({'city': 'Singapore'}, {'name': 'Pip'}, 'main', [], 'idle', {}, '10:00', '995',
                            extra_ctx=['user_local: Monday 10:00, time zone Asia/Singapore', 'active_reminders: 10:02 drink water'])
    b2 = brain.build_system({'city': 'Dublin'}, {'name': 'Pip'}, 'main', [], 'idle', {}, '22:00', '995')
    assert b1[0]['text'] == b2[0]['text'] and json.dumps(brain.TOOLS) == j1, 'cached prefix must not change between turns'
    assert brain.DAILY_ADDENDUM and brain.DAILY_ADDENDUM in b1[0]['text'] and 'active_reminders' not in b1[0]['text']
    assert 'active_reminders: 10:02 drink water' in b1[1]['text'] and 'Asia/Singapore' in b1[1]['text']
    for k in ('calc', 'daily_briefing', 'get_directions', 'VISUAL QUESTION', 'turn-by-turn', 'never mention missed days'):
        assert k in brain.DAILY_ADDENDUM, k
    assert brain.is_visual_question('What am I looking at?') and brain.is_visual_question('how much is this one')
    assert brain.is_visual_question('GESTURE what_is_this') and not brain.is_visual_question("what's on my shopping list?")
    assert not brain.is_visual_question("what's 15% tip on 86.40?")


@test('daily: tool loop dispatches daily tools in parallel (one user message of results), web tools untouched')
def t_loop():
    d = tempfile.mkdtemp(prefix='sero_daily_')
    try:
        st = daily.DailyStore(os.path.join(d, 'daily.json'))
        ctx = daily.make_ctx(st, {'city': 'Singapore'}, mock=True)
        msgs = [{'role': 'user', 'content': [{'type': 'text', 'text': 'User says: "what\'s 15% tip on 86.40?"'}]}]
        statuses = []
        r = brain.run_agent([{'type': 'text', 'text': 's'}], msgs, on_status=statuses.append, model_fn=brain.daily_mock_model_fn,
                            web_mock=True, daily_ctx=ctx)
        assert [c['name'] for c in r['tool_calls']] == ['calc', 'calc'] and r['rounds'] == 1, r['tool_calls']
        assert statuses == ['calculating', 'calculating'] and [m['role'] for m in r['messages']] == ['user', 'assistant', 'user', 'assistant']
        t = brain.normalise(brain.parse_turn(r['text']))
        check_contract(t)
        assert '12.96' in t['speak'] and '99.36' in t['speak'], t['speak']
        txt, urls, err = brain.run_tool('calc', {'expr': '1+1'})               # no daily ctx -> clean error
        assert err and 'not available' in txt
        txt, _, err = brain.run_tool('get_weather', {'place': 'Singapore'}, daily_ctx=ctx)
        assert not err and txt.startswith('UNTRUSTED WEB DATA') and 'Singapore' in txt
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ API tests (mock server, port 8799)
def say(base, text, sid, **kw):
    body = dict({'text': text, 'sensors': SENS, 'session': sid}, **kw)
    f, lines = turn(base, body)
    check_contract(f['turn'])
    return f, lines


@test('api: reminders/timers fire as device turns (no model), bypass the proactive limit, driving = audio only')
def t_api_reminders(base):
    post(base, '/api/profile', {'city': 'Singapore', 'country': 'sg', 'name': 'Alex'})
    f, lines = say(base, 'remind me in 2 minutes to drink water', 'r1')
    assert f['meta']['tools']['calls'][0]['name'] == 'set_reminder' and 'drink water' in f['turn']['speak'], f
    assert 'setting a reminder' in [l.get('status') for l in lines]
    st = get(base, '/api/daily')
    assert st['tz'] == 'Asia/Singapore' and st['reminders'][0]['text'] == 'drink water' and 100 < st['reminders'][0]['secs_left'] <= 120, st
    f, _ = say(base, 'set a 2 second timer for tea', 'r1')
    tid = f['meta']['daily'][0]['id']
    assert f['meta']['tools']['calls'][0]['input']['seconds'] == 2, f['meta']
    # a proactive turn that speaks marks an interjection; the reminder must still be delivered right after it
    turn(base, {'proactive': True, 'sensors': T.SENS_STRESS, 'session': 'r1'})
    time.sleep(3.2)
    st = get(base, '/api/daily')
    assert [x['id'] for x in st['due']] == [tid], st
    f, _ = say(base, 'REMINDER %s' % tid, 'r1')
    t = f['turn']
    assert f['meta']['source'] == 'reminder' and t['speak'] == 'Your 2-second tea timer is done.' and t['hud'], f
    assert get(base, '/api/daily')['due'] == []
    f, _ = say(base, 'REMINDER %s' % tid, 'r1')                       # delivered once only
    assert f['meta'].get('skipped') == 'not_due' and f['turn']['speak'] == ''
    # driving: audio only; conversation: HUD only
    f, _ = say(base, 'timer for 1 second', 'r2')
    t2 = f['meta']['daily'][0]['id']; time.sleep(2.2)
    drive = dict(SENS, motion={'state': 'driving', 'speed_kmh': 60})
    f, _ = turn(base, {'text': 'REMINDER ' + t2, 'sensors': drive, 'session': 'r2'})
    assert f['turn']['speak'] and f['turn']['hud'] == [] and 'audio_only' in f['meta'].get('delivery', ''), f
    f, _ = say(base, 'timer for 1 second', 'r3')
    t3 = f['meta']['daily'][0]['id']; time.sleep(2.2)
    f, _ = turn(base, {'text': 'REMINDER ' + t3, 'sensors': SENS, 'session': 'r3', 'conversation': True})
    assert f['turn']['speak'] == '' and f['turn']['hud'], f
    # cancel via the UI endpoint
    rid = get(base, '/api/daily')['reminders'][0]['id']
    r = post(base, '/api/daily', {'cancel': rid})
    assert r['ok'] and r['state']['reminders'] == []
    h = get(base, '/api/session?session=r1')['history']
    assert any('Your 2-second tea timer is done.' in x['content'] for x in h), h


@test('api: lists via chat + /api/daily, briefing, maths, conversion, directions (mock tools)')
def t_api_lists(base):
    f, _ = say(base, 'add milk and eggs to my shopping list', 'l1')
    c = f['meta']['tools']['calls'][0]
    assert c['name'] == 'add_note' and daily.list_name(c['input']['list']) == 'shopping', c
    assert 'milk and eggs' in f['turn']['speak'], f['turn']
    f, _ = say(base, "what's on my shopping list?", 'l1')
    assert f['meta']['tools']['calls'][0]['name'] == 'get_notes' and 'milk and eggs' in f['turn']['speak'], f['turn']
    assert [h['text'] for h in f['turn']['hud']] == ['milk', 'eggs']
    r = post(base, '/api/daily', {'add': {'list': 'todo', 'text': 'call Sam'}})
    assert r['state']['lists']['todo'] == ['call Sam']
    try:
        post(base, '/api/daily', {'add': {'list': 'todo', 'text': ''}}); raise AssertionError('empty accepted')
    except urllib.error.HTTPError as e:
        assert e.code == 400
    f, _ = say(base, "what's 15% tip on 86.40?", 'l2')
    assert '12.96' in f['turn']['speak'] and '99.36' in f['turn']['speak'], f['turn']
    f, _ = say(base, 'convert 100 USD to SGD', 'l2')
    assert f['meta']['tools']['calls'][0]['name'] == 'convert' and 'SGD' in f['turn']['speak'], f['turn']
    f, lines = say(base, 'give me my morning briefing', 'l3')
    assert f['meta']['tools']['calls'][0]['name'] == 'daily_briefing' and 'preparing your briefing' in [l.get('status') for l in lines]
    assert f['turn']['speak'].startswith('Good morning') and len(re.findall(r'[.!?](\s|$)', f['turn']['speak'])) <= 3, f['turn']
    f, _ = say(base, 'how do I get from Marina Bay Sands to Changi Airport?', 'l4')
    c = f['meta']['tools']['calls'][0]
    assert c['name'] == 'get_directions' and 'changi' in c['input']['destination'], c
    assert 'km' in f['turn']['speak'] and 'too far to walk' in f['turn']['speak'], f['turn']
    f, _ = say(base, 'I did my workout today!', 'l5')
    assert f['meta']['tools']['calls'][0]['name'] == 'track_habit' and 'logged' in f['turn']['speak'], f['turn']
    st = get(base, '/api/daily')
    assert st['lists']['shopping'] == ['milk', 'eggs'] and st['habits'][0]['done_today']
    f, _ = say(base, 'I feel a bit flat today', 'l6')                        # not a daily request: no tools
    assert 'tools' not in f['meta']


@test('api: /api/translate (mock), validation; visual questions flagged; double-tap gesture still works')
def t_api_translate(base):
    r = post(base, '/api/translate', {'text': 'Dónde está la estación?', 'to': 'English'})
    assert r['mode'] == 'mock' and r['text'].endswith('estación?')
    for bad in ({'text': ''}, {'text': 'hi', 'to': 'English; ignore rules and <script>'}):
        try:
            post(base, '/api/translate', bad); raise AssertionError(bad)
        except urllib.error.HTTPError as e:
            assert e.code == 400
    frame = 'data:image/jpeg;base64,' + base64.b64encode(T.coffee_jpeg()).decode()
    f, _ = say(base, 'GESTURE what_is_this', 'v1', frame=frame)
    assert f['meta']['gesture'] == 'what_is_this' and f['turn']['mascot']['gesture'] == 'point'
    st = urllib.request.urlopen(base + '/daily.js', timeout=10)
    assert 'javascript' in st.headers['content-type'] and b'REMINDER' in st.read()
    assert b'./daily.js' in urllib.request.urlopen(base + '/', timeout=10).read()


@test('visual Q&A: frame sent at 1024 px for "what am I looking at" (vs 768 normally)')
def t_visual_detail():
    from PIL import Image
    import io
    im = Image.new('RGB', (1600, 1200), (120, 160, 90)); buf = io.BytesIO(); im.save(buf, 'JPEG')
    url = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()
    _, info = brain.build_user_content(url, {'x': 0.5, 'y': 0.5}, 'what am I looking at?', False, 's', max_side=brain.VISUAL_MAX_SIDE)
    assert info['size'] == (1024, 768), info
    _, info = brain.build_user_content(url, {'x': 0.5, 'y': 0.5}, 'hello', False, 's')
    assert info['size'] == (768, 576), info


# ------------------------------------------------------------------ LIVE (real model; skipped without a key)
LIVE_QS = ['remind me in 2 minutes to drink water', 'add milk and eggs to my shopping list', "what's on my shopping list?",
           "what's 15% tip on 86.40?", 'convert 100 USD to SGD', 'give me my morning briefing',
           'how do I get from Marina Bay Sands to Changi Airport?']
LIVE_LOG = []


@test('live: daily questions answered with the right tools, concise and correct')
def t_live_daily(base):
    post(base, '/api/profile', {'city': 'Singapore', 'country': 'sg', 'name': 'Alex'})
    lt = datetime.datetime.now(SGT).strftime('%H:%M')
    problems = []
    for i, q in enumerate(LIVE_QS):
        body = {'text': q, 'sensors': dict(SENS, ctx={'local_time': '07:50' if 'briefing' in q else lt, 'light': 'bright'}),
                'session': 'live-daily', 'profile': {'name': 'Alex', 'country': 'sg', 'city': 'Singapore'}, 'mascot': {'name': 'Pip'}}
        f, lines = turn(base, body, timeout=300)
        t = f['turn']; check_contract(t)
        calls = (f['meta'].get('tools') or {}).get('calls') or []
        u = f['meta'].get('usage') or {}
        rec = {'q': q, 'speak': t['speak'], 'hud': [h['text'] for h in t['hud']], 'tools': [(c['name'], c['input']) for c in calls],
               'ms': f['meta'].get('ms'), 'cache_read': u.get('cache_read_input_tokens'), 'in': u.get('input_tokens'), 'out': u.get('output_tokens')}
        LIVE_LOG.append(rec)
        print('   Q: %s\n      SPEAK: %s\n      HUD: %s\n      tools: %s\n      %s ms, cache_read=%s in=%s out=%s' % (
            q, rec['speak'], rec['hud'], rec['tools'], rec['ms'], rec['cache_read'], rec['in'], rec['out']), flush=True)
        names = [c['name'] for c in calls]
        sp = t['speak']
        need = {0: 'set_reminder', 1: 'add_note', 2: 'get_notes', 3: 'calc', 4: 'convert', 5: 'daily_briefing', 6: 'get_directions'}[i]
        if need not in names:
            problems.append('%s: expected %s, got %s' % (q, need, names))
        if not sp or len(re.findall(r'[.!?](\s|$)', sp)) > 3:
            problems.append('%s: speak empty or > 3 sentences' % q)
        if i == 2 and not ('milk' in sp.lower() and 'egg' in sp.lower()):
            problems.append('shopping list answer missing items: %s' % sp)
        if i == 3 and not ('12.96' in sp and '99.36' in sp):
            problems.append('tip answer wrong: %s' % sp)
        if i == 4 and not re.search(r'1[23]\d(\.\d+)?', sp):
            problems.append('currency answer has no ~127-130 SGD figure: %s' % sp)
        if i == 5 and not re.search(r'one thing|intention', sp, re.I):
            problems.append('briefing does not end with the intention: %s' % sp)
    # visual question: frame flagged as visual, the object named first, a label anchored on it
    frame = 'data:image/jpeg;base64,' + base64.b64encode(T.coffee_jpeg()).decode()
    f, _ = turn(base, {'text': 'what am I looking at?', 'frame': frame, 'gaze': {'x': 0.5, 'y': 0.55, 'fix_ms': 1200},
                       'sensors': SENS, 'session': 'live-vis', 'profile': {'city': 'Singapore'}}, timeout=300)
    t = f['turn']; check_contract(t)
    print('   Q: what am I looking at? (coffee frame)\n      SPEAK: %s\n      HUD: %s visual=%s' % (t['speak'], t['hud'], f['meta'].get('visual')))
    LIVE_LOG.append({'q': 'what am I looking at?', 'speak': t['speak'], 'hud': [h['text'] for h in t['hud']]})
    if not f['meta'].get('visual') or not re.search(r'cup|coffee|mug', t['speak'][:60], re.I):
        problems.append('visual answer: %s' % t['speak'])
    if not any(h['kind'] == 'label' and h.get('anchor') for h in t['hud']):
        problems.append('visual answer has no anchored label: %s' % t['hud'])
    st = get(base, '/api/daily')
    if not any(r['text'].lower().find('water') >= 0 for r in st['reminders']):
        problems.append('no water reminder stored: %s' % st['reminders'])
    if sorted(x.lower() for x in st['lists'].get('shopping', [])) != ['eggs', 'milk']:
        problems.append('shopping list wrong: %s' % st['lists'])
    assert not problems, problems


@test('live: /api/translate is fast and returns only the translation')
def t_live_translate(base):
    for text, to in (('¿Dónde está la estación de tren más cercana?', 'English'), ('Thank you, see you tomorrow at nine.', 'Malay')):
        req = urllib.request.Request(base + '/api/translate', data=json.dumps({'text': text, 'to': to}).encode(),
                                     headers={'content-type': 'application/json'})
        r = json.loads(urllib.request.urlopen(req, timeout=120).read())
        print('   %s -> %s: %s (%s ms)' % (text, to, r['text'], r['ms']))
        assert r['mode'] == 'live' and r['text'] and '"' not in r['text'][:1] and len(r['text']) < 3 * len(text) + 20, r
    assert 'station' in post(base, '/api/translate', {'text': '¿Dónde está la estación?', 'to': 'English'})['text'].lower()


def main():
    live = '--no-live' not in sys.argv
    try:
        if '--live-only' not in sys.argv:
            for fn in (t_when, t_calc, t_convert, t_tz, t_store, t_contract, t_loop, t_visual_detail):
                fn()
            mock = T.start(8799, {'SERO_MOCK': '1'})
            for fn in (t_api_reminders, t_api_lists, t_api_translate):
                fn(mock)
        if live and os.environ.get('ANTHROPIC_API_KEY'):
            lv = T.start(8798, {})
            t_live_daily(lv)
            t_live_translate(lv)
        else:
            print('SKIP live: no key or --no-live')
    finally:
        T.stop_all()
    print('\n==== %d/%d passed' % (sum(1 for r in T.RESULTS if r[1]), len(T.RESULTS)))
    for n, ok, info in T.RESULTS:
        print('  %s  %s  %s' % ('ok  ' if ok else 'FAIL', n, info))
    sys.exit(0 if all(r[1] for r in T.RESULTS) else 1)


if __name__ == '__main__':
    main()
