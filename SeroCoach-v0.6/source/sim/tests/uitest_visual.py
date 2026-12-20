"""Explainer animations (web/visual.js): every built-in scene renders and steps without page errors, objects get a real
picture (drawn or emoji, not a blank box), step 'set' changes state / moves objects, hostile input is dropped (no markup
runs, numbers clamped), a turn's "visual" appears with the answer and is cleared by the next one.
One headless Chrome, mock brain, port 8819.   python sim/tests/uitest_visual.py
"""
import os, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); SIM = os.path.dirname(HERE)
PORT = 8819; BASE = 'http://127.0.0.1:%d/' % PORT
SHOTS = os.path.join(HERE, 'shots'); os.makedirs(SHOTS, exist_ok=True)
R = []


def check(name, ok, detail=''):
    R.append(bool(ok)); print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '  - %s' % (detail,)), flush=True)


env = dict(os.environ, SERO_MOCK='1', SERO_PORT=str(PORT), SERO_DATA_DIR=os.path.join(HERE, '_visual_data'))
srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
errs = []
try:
    for _ in range(80):
        try: urllib.request.urlopen(BASE + 'api/info', timeout=2); break
        except Exception: time.sleep(0.25)
    with sync_playwright() as p:
        b = p.chromium.launch(channel='chrome', headless=True)
        pg = b.new_context(viewport={'width': 1400, 'height': 820}).new_page()
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.add_init_script('window.__pwned = 0;')
        pg.goto(BASE + 'index.html?noonboard')
        pg.wait_for_function('window.SeroVisual && window.SeroSim', timeout=60000)
        demos = pg.evaluate('() => Object.keys(SeroVisual.DEMOS)')
        for d in demos:
            shown = pg.evaluate('(d) => SeroVisual.show(SeroVisual.DEMOS[d])', d)
            n = pg.evaluate('() => SeroVisual.current().steps')
            for s in range(n):
                pg.evaluate('(s) => SeroVisual.stepTo(s)', s); pg.wait_for_timeout(700)
            pics = pg.evaluate('() => SeroVisual.current().objects.map(o => o.pic)')
            check('demo %s: shown, %d steps, every object has a picture' % (d, n), shown and n >= 2 and 'box' not in pics, pics)
        pg.locator('#seroVisual').screenshot(path=os.path.join(SHOTS, 'visual_demo.png'))
        # state changes + moves (kettle switches on, traffic car drives)
        pg.evaluate('() => SeroVisual.show(SeroVisual.DEMOS.traffic)')
        x0 = pg.evaluate('() => SeroVisual.current().objects.find(o => o.id === "car").st.x')
        pg.evaluate('() => SeroVisual.stepTo(2)'); pg.wait_for_timeout(300)
        st = pg.evaluate('() => SeroVisual.current().objects.find(o => o.id === "car").st')
        light = pg.evaluate('() => SeroVisual.current().objects.find(o => o.id === "light").st.state')
        check('steps change state and move objects (car on, moves; light green)', st.get('on') and st.get('x', 0) > (x0 or 0.2) and light == 'green', (x0, st, light))
        # hostile scene: markup in labels, huge numbers, unknown keys, too many objects
        bad = {'title': '<img src=x onerror="window.__pwned=1">', 'objects': [{'obj': 'kettle', 'label': '<script>window.__pwned=2</script>', 'x': 99, 'size': 1e9,
               'state': {'on': True, 'onclick': 'x', 'value': 1e99}}] + [{'obj': 'cup'}] * 30,
               'charts': [{'type': 'bars', 'values': [1e300, -1e300, 'x']}, {'type': 'eval', 'code': 'alert(1)'}], 'steps': [{'set': {'kettle': {'x': -5}}}] * 50}
        ok = pg.evaluate('(v) => SeroVisual.show(v)', bad); pg.wait_for_timeout(600)
        cur = pg.evaluate('() => { const c = SeroVisual.current(); return {n: c.objects.length, steps: c.steps, st: c.objects[0].st}; }')
        pwned = pg.evaluate('() => window.__pwned'); html = pg.evaluate('() => document.getElementById("seroVisual").innerHTML')
        check('hostile scene: drawn safely (no markup runs, <=10 objects, <=8 steps, numbers clamped)', ok and pwned == 0 and '<img' not in html and '<script' not in html
              and cur['n'] <= 10 and cur['steps'] <= 8 and cur['st'].get('value', 0) <= 1e6 and 'onclick' not in cur['st'], (pwned, cur))
        check('garbage is rejected (no objects, no charts -> not shown)', pg.evaluate('() => SeroVisual.show({objects: "x", charts: [{type: "nope"}]})') is False)
        # through a turn: mock brain turn carrying a visual (renderTurn path), then a plain turn clears it
        pg.evaluate('() => SeroVisual.clear()')
        pg.evaluate('() => window.SeroSim.renderTurnForTest && 0')
        pg.route('**/api/turn', lambda r: r.fulfill(status=200, content_type='application/x-ndjson', body='{"turn": {"speak": "A coil heats the water. It boils at 100 degrees.", "hud": [], "coach": "main", "mascot": {"emotion": "happy", "gesture": "nod"}, "visual": {"title": "Kettle", "objects": [{"id": "k", "obj": "kettle"}, {"id": "c", "obj": "cup", "hidden": true}], "steps": [{"focus": "k", "set": {"k": {"on": true}}}, {"show": ["c"]}]}}, "meta": {"mode": "mock"}}\n'))
        pg.evaluate('() => SeroSim.turn({text: "how does a kettle work"})'); pg.wait_for_timeout(2500)
        on = pg.evaluate('() => SeroVisual.active() && document.getElementById("seroVisual").classList.contains("on")')
        check('a turn with "visual" shows the scene beside the answer', on)
        pg.unroute('**/api/turn')
        pg.route('**/api/turn', lambda r: r.fulfill(status=200, content_type='application/x-ndjson', body='{"turn": {"speak": "Paris.", "hud": [], "coach": "main", "mascot": {"emotion": "happy", "gesture": "none"}}, "meta": {"mode": "mock"}}\n'))
        pg.evaluate('() => SeroSim.turn({text: "capital of france"})'); pg.wait_for_timeout(2000)
        check('the next answer without a visual clears it', not pg.evaluate('() => SeroVisual.active()'))
        b.close()
finally:
    srv.terminate()
check('no page errors', not errs, errs[:3])
print('%d/%d checks passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
