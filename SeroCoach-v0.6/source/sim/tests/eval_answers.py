# Live answer-quality eval: asks the real coach a spread of everyday questions and prints speak / sources / timing.
# Starts its own server on port 8798 (real API), stops it after. Usage: python eval_answers.py [question ...]
import json, os, subprocess, sys, time, urllib.request
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
HERE = os.path.dirname(os.path.abspath(__file__)); SIM = os.path.dirname(HERE)
PORT = 8798; BASE = 'http://127.0.0.1:%d' % PORT
Q = sys.argv[1:] or [
    'What is 17 percent of 2,340?',
    'How many tablespoons are in a cup?',
    'What is the capital of Australia?',
    'What is the weather in London right now?',
    'What is the latest iPhone model?',
    'How do I unclog a kitchen sink without chemicals?',
    'Translate "where is the train station" into Japanese.',
    'Is it bad to drink coffee on an empty stomach?',
    'Give me a quick 15 minute dinner idea with eggs and spinach.',
    'What does a P/E ratio mean in stocks?',
    'Who is the current UN Secretary-General?',
    'Write me a Python one-liner to reverse a string.',
    'I feel nervous about my presentation in an hour.',
    'What time is sunset in Singapore today?',
]
env = dict(os.environ, SERO_PORT=str(PORT), SERO_DATA_DIR=os.path.join(HERE, '_eval_data'))
env.pop('SERO_MOCK', None)
srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], cwd=SIM, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try: urllib.request.urlopen(BASE + '/api/info', timeout=2); break
        except Exception: time.sleep(0.5)
    sess = 'eval-%d' % int(time.time())
    for i, q in enumerate(Q):
        body = {'text': q, 'session': sess + str(i), 'sensors': {'t': int(time.time()), 'motion': {'state': 'still'}, 'ctx': {'local_time': time.strftime('%H:%M')}},
                'profile': {'name': 'Alex', 'country': 'SG'}, 'mascot': {'name': 'Sero'}, 'active_coach': 'main'}
        t0 = time.time(); turn = None; stat = []
        r = urllib.request.urlopen(urllib.request.Request(BASE + '/api/turn', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'}), timeout=180)
        for line in r:
            try: m = json.loads(line)
            except Exception: continue
            if m.get('status'): stat.append(m['status'])
            if m.get('turn'): turn = m['turn']
        dt = time.time() - t0
        print('\nQ%02d %s  (%.1fs)' % (i + 1, q, dt))
        if not turn: print('   NO TURN', stat[-3:]); continue
        print('   SPEAK:', turn.get('speak'))
        if turn.get('hud'): print('   HUD  :', [h.get('text') for h in turn['hud']])
        if turn.get('sources'): print('   SRC  :', [s.get('url', '')[:60] for s in turn['sources']])
        srch = [s for s in stat if s.startswith(('searching', 'reading'))]
        if srch: print('   WEB  :', srch[:4])
        print('   COACH:', turn.get('coach'))
finally:
    srv.terminate()
