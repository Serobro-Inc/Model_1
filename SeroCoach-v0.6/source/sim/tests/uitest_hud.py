import time
"""UI test for the Sero Coach glasses simulator (sim/web): HUD, companion, coach pop-in, exercises, designer.

Runs against sim/server.py on 127.0.0.1:8790 (started here with SERO_MOCK=1 if it is not already running).
/api/turn is intercepted with Playwright for deterministic turns (one real mock-brain turn is also checked).
ONE headless Chrome (channel='chrome'), fake camera, always closed at the end.

  python sim/tests/uitest_hud.py          -> screenshots in sim/tests/shots/
"""
import json, os, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
SHOTS = os.path.join(HERE, 'shots')
BASE = 'http://127.0.0.1:%s/' % os.environ.get('SERO_PORT', '8790')
os.makedirs(SHOTS, exist_ok=True)
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
RESULTS = []
_SERVERS = []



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
    RESULTS.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + (('  - ' + str(detail)) if detail else ''), flush=True)


def server_up():
    try:
        urllib.request.urlopen(BASE + 'api/info', timeout=2).read(); return True
    except Exception:
        return False


def ndjson(*objs):
    return '\n'.join(json.dumps(o) for o in objs) + '\n'


def turn(**kw):
    t = {'speak': '', 'hud': [], 'coach': 'main', 'mascot': {'emotion': 'calm', 'gesture': 'none', 'point_at': None},
         'exercise': None, 'remember': [], 'followup_s': None, 'safety': None}
    t.update(kw)
    return ndjson({'status': 'thinking'}, {'partial_speak': (t['speak'] or '')[:20]}, {'turn': t, 'derived': {'states': []}, 'meta': {'mode': 'mock', 'source': 'uitest'}})


TURN_MIND = turn(speak="That sounds like a lot. Let me bring in Aiyana, she's really good with heavy feelings.",
                 hud=[{'kind': 'breath', 'text': 'In 4, hold 4, out 4'}, {'kind': 'tip', 'text': 'Shoulders down'},
                      {'kind': 'label', 'text': 'Your water bottle', 'anchor': {'x': 0.35, 'y': 0.4}}],
                 coach='mind', mascot={'emotion': 'calm', 'gesture': 'breathe', 'point_at': None},
                 exercise={'type': 'box_breathing', 'secs': 64})
TURN_POINT = turn(speak='Look, the stairs are right there.', hud=[{'kind': 'card', 'text': 'Take the stairs?'}], coach='main',
                  mascot={'emotion': 'excited', 'gesture': 'point', 'point_at': {'x': 0.3, 'y': 0.35}})
TURN_GROUND = turn(speak="Let's come back to right here.", coach='mind', mascot={'emotion': 'calm', 'gesture': 'nod'},
                   exercise={'type': 'grounding_54321', 'secs': 90})
TURN_KADE = turn(speak="This is a KADE moment. Walk in slow, say less, listen first.", hud=[{'kind': 'step', 'text': 'Slow walk, open posture'}],
                 coach='kade', mascot={'emotion': 'calm', 'gesture': 'nod', 'point_at': None},
                 readout='reading · arousal elevated · attention on the room · state sharpening')
TURN_URGENT = turn(speak='Please call 112 now. I will stay with you.', hud=[{'kind': 'card', 'text': 'Call 112 now'}], coach='safety',
                   mascot={'emotion': 'concerned', 'gesture': 'none'}, safety={'level': 'urgent', 'reason': 'chest pain at rest'})


def nonblack(png_path, box=None, thr=40):
    from PIL import Image
    im = Image.open(png_path).convert('RGB')
    if box:
        im = im.crop(box)
    b = im.tobytes()
    n = sum(1 for i in range(0, len(b), 3) if max(b[i], b[i + 1], b[i + 2]) > thr)
    return n / max(1, len(b) // 3)


def main():
    srv = None
    if not server_up():
        env = dict(os.environ, SERO_MOCK='1', SERO_DATA_DIR=os.path.join(HERE, '_uitest_data'))
        srv = subprocess.Popen([sys.executable, os.path.join(SIM, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _SERVERS.append(srv)
        for _ in range(50):
            if server_up(): break
            time.sleep(0.2)
    check('server reachable', server_up())
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel='chrome', headless=True, args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
                                                                     '--use-gl=angle', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required'])
        try:
            ctx = b.new_context(viewport={'width': 1400, 'height': 820}, permissions=['camera', 'microphone'])
            # this test covers the stylised (Cartoon) renderer, mascot.js; the Lifelike default is covered by uitest_lifelike.py
            ctx.add_init_script("try { if (!localStorage.getItem('sero.look')) localStorage.setItem('sero.look', JSON.stringify('cartoon')); } catch (e) {}")
            pg = ctx.new_page()
            pg.on('pageerror', lambda e: errors.append(str(e)))
            pg.on('console', lambda m: m.type == 'error' and '404' not in m.text and 'XNNPACK delegate' not in m.text and errors.append('console: ' + m.text))
            pg.goto(BASE + 'index.html?noonboard')
            pg.wait_for_function("window.SeroCompanion && window.SeroSim && window.SeroSim.coaches.length > 0 && SeroSim.look === 'cartoon' && SeroCompanion.stage && SeroCompanion.stage.main", timeout=15000)
            pg.evaluate("() => { document.getElementById('proOn').checked = false; document.getElementById('voiceBtn').click(); }")   # deterministic: no proactive, silent TTS
            pg.wait_for_timeout(2500)
            check('webcam (fake) streaming', pg.evaluate("() => document.getElementById('cam').videoWidth > 0"))
            api = [k for k in ['setLook', 'update', 'emote', 'gesture', 'pointAt', 'speak', 'callCoach', 'dismissCoach'] if pg.evaluate("k => typeof window.SeroCompanion[k] === 'function'", k)]
            check('SeroCompanion API complete', len(api) == 8, api)
            pg.screenshot(path=os.path.join(SHOTS, '01_glasses_view.png'))
            chrome = pg.evaluate("() => [document.getElementById('chromeL').innerText, document.getElementById('chromeR').innerText, getComputedStyle(document.getElementById('chromeL')).fontFamily, getComputedStyle(document.documentElement).getPropertyValue('--brass').trim(), getComputedStyle(document.documentElement).getPropertyValue('--mint').trim()]")
            check('lens chrome: LIVE · FIELD OF VIEW + FNIRS · LOCKED, mono, brass/mint', 'LIVE · FIELD OF VIEW' in chrome[0] and chrome[1] == 'FNIRS · LOCKED' and 'mono' in chrome[2].lower() and chrome[3].upper() == '#C6A35C' and chrome[4].upper() == '#8CF0C9', chrome)

            # companion renders: waveguide mode (black) -> lit pixels only from the HUD + companion
            menu_click(pg, '#wgBtn'); pg.mouse.move(700, 300); pg.wait_for_timeout(700)
            pg.screenshot(path=os.path.join(SHOTS, '02_waveguide.png'))
            frac = nonblack(os.path.join(SHOTS, '02_waveguide.png'), box=(850, 420, 1400, 720))
            check('companion renders (lit pixels in lower-right periphery)', frac > 0.04, '%.3f' % frac)
            info = pg.evaluate('SeroCompanion.info()')
            check('companion in bottom 35% of display', info['main'] and info['main']['y'] > 820 * 0.65 - 40, info['main'] and round(info['main']['y']))
            menu_click(pg, '#wgBtn')

            # head turn -> companion slides out of view + edge arrow
            pg.mouse.move(700, 300)
            pg.keyboard.down('ArrowRight')
            try: pg.wait_for_function('SeroSim.yaw > 100', timeout=15000)   # rate is per frame; slower under model load
            except Exception: pass
            pg.keyboard.up('ArrowRight'); pg.wait_for_timeout(600)
            info = pg.evaluate('SeroCompanion.info()')
            yaw = pg.evaluate('SeroSim.yaw')
            edge = pg.evaluate("() => document.querySelector('.sero-edge').classList.contains('on')")
            pg.screenshot(path=os.path.join(SHOTS, '03_head_turned.png'))
            check('head turn moves companion off-screen', info['offscreen'], 'yaw=%.0f' % yaw)
            check('edge arrow shown when off-screen', edge)
            pg.keyboard.down('ArrowLeft')
            try: pg.wait_for_function('SeroSim.yaw < 5', timeout=15000)
            except Exception: pass
            pg.keyboard.up('ArrowLeft')
            pg.evaluate("() => { const y = document.getElementById('yaw'); y.value = 0; y.dispatchEvent(new Event('input')); }")
            pg.wait_for_timeout(900)
            info = pg.evaluate('SeroCompanion.info()')
            check('companion back in view after head returns', not info['offscreen'] and not pg.evaluate("() => document.querySelector('.sero-edge').classList.contains('on')"))

            # walking toggles gait
            def leg_samples():
                return pg.evaluate("""async () => { const s = []; for (let i = 0; i < 12; i++) { s.push(SeroCompanion.stage.main.legs[0].hip.rotation.x); await new Promise(r => setTimeout(r, 60)); } return s; }""")
            still = leg_samples()
            pg.keyboard.press('w'); pg.wait_for_timeout(1200)
            walk = leg_samples()
            info = pg.evaluate('SeroCompanion.info()')
            pg.screenshot(path=os.path.join(SHOTS, '04_walking.png'))
            amp_s, amp_w = max(still) - min(still), max(walk) - min(walk)
            check('walking toggles gait (leg swing)', info['walkAmt'] > 0.9 and amp_w > 0.25 and amp_s < 0.1, 'still=%.2f walk=%.2f' % (amp_s, amp_w))
            facing_walk = pg.evaluate('SeroCompanion.stage.main.root.rotation.y')
            pg.keyboard.press('w'); pg.wait_for_timeout(1600)
            info = pg.evaluate('SeroCompanion.info()')
            facing_still = pg.evaluate('SeroCompanion.stage.main.root.rotation.y')
            check('stops and turns to face the user', info['walkAmt'] < 0.1 and abs(facing_still - facing_walk) > 0.3, 'rotY walk=%.2f still=%.2f' % (facing_walk, facing_still))

            # one real turn through the server's mock brain
            pg.fill('#say', 'hello there'); pg.press('#say', 'Enter')
            pg.wait_for_function("() => document.querySelectorAll('#cards .card.on').length > 0", timeout=15000)
            check('real /api/turn (mock brain) renders a HUD card', True, pg.inner_text('#cards')[:60])
            pg.wait_for_timeout(1500)

            # mocked turn: HUD + coach pop-in + breathing exercise
            pg.route('**/api/turn', lambda r: r.fulfill(status=200, content_type='application/x-ndjson', body=TURN_MIND))
            pg.fill('#say', "I'm so stressed about tomorrow"); pg.press('#say', 'Enter')
            pg.wait_for_function("() => document.querySelectorAll('#cards .card.on').length >= 2", timeout=10000)
            pg.wait_for_timeout(1800)
            info = pg.evaluate('SeroCompanion.info()')
            cards = pg.evaluate("() => [...document.querySelectorAll('#cards .card.on')].map(c => c.innerText)")
            label = pg.evaluate("() => { const l = document.querySelector('#labels .label.on'); return l ? [l.innerText, l.style.left, l.style.top] : null; }")
            check('HUD cards shown (<=3)', 2 <= len(cards) <= 3, cards)
            check('anchored HUD label placed at frame fraction', label is not None, label)
            check('specialist coach pops in', info['coachName'] == 'Aiyana', info['coachName'])
            pg.screenshot(path=os.path.join(SHOTS, '05_coach_popin.png'))
            pg.wait_for_function("() => document.getElementById('exercise').classList.contains('on')", timeout=8000)
            pg.wait_for_timeout(2200)
            ph1 = pg.inner_text('#phase'); pg.screenshot(path=os.path.join(SHOTS, '06_breathing.png'))
            seen = {ph1}
            t_end = time.time() + 18   # one full box cycle is 16 s (in/hold/out/hold), sample through it
            while time.time() < t_end and len(seen) < 3:
                pg.wait_for_timeout(700); seen.add(pg.inner_text('#phase'))
            check('breathing ring runs inhale/hold/exhale', {'Breathe in', 'Hold', 'Breathe out'} <= seen, sorted(seen))
            figs = pg.evaluate('SeroCompanion.stage.world.children.length')
            check('at most 2 figures visible', figs <= 2, figs)
            pg.click('#exStop')

            # point_at
            pg.unroute('**/api/turn')
            pg.route('**/api/turn', lambda r: r.fulfill(status=200, content_type='application/x-ndjson', body=TURN_POINT))
            pg.fill('#say', 'where can I go up'); pg.press('#say', 'Enter')
            pg.wait_for_timeout(1500)
            info = pg.evaluate('SeroCompanion.info()')
            check('point_at -> mascot points', info['gesture'] == 'point', info['gesture'])
            pg.screenshot(path=os.path.join(SHOTS, '07_point_at.png'))
            pg.wait_for_timeout(1500)

            # grounding exercise
            pg.unroute('**/api/turn')
            pg.route('**/api/turn', lambda r: r.fulfill(status=200, content_type='application/x-ndjson', body=TURN_GROUND))
            pg.fill('#say', 'I feel panicky'); pg.press('#say', 'Enter')
            pg.wait_for_function("() => document.querySelector('#exSteps .s')", timeout=8000)
            pg.evaluate("() => { SeroSim.exercise.t0 -= 7000; }")   # jump to the '5 things you see' step
            pg.wait_for_timeout(600)
            on = pg.evaluate("() => { const s = document.querySelector('#exSteps .s.on'); return s ? s.dataset.n : null; }")
            check('grounding 5-4-3-2-1 steps', on == '5', 'active=%s step=%s' % (on, pg.inner_text('#exStep')))
            pg.screenshot(path=os.path.join(SHOTS, '08_grounding.png'))
            pg.click('#exStop')

            # mentor pop-in with a HUD state readout under the mentor
            pg.unroute('**/api/turn')
            pg.route('**/api/turn', lambda r: r.fulfill(status=200, content_type='application/x-ndjson', body=TURN_KADE))
            pg.fill('#say', 'help me walk into this room'); pg.press('#say', 'Enter')
            try: pg.wait_for_function("() => document.getElementById('readout').classList.contains('on')", timeout=8000)
            except Exception: pass
            pg.wait_for_timeout(1600)
            ro = pg.evaluate("() => { const r = document.getElementById('readout'); const b = r.getBoundingClientRect(); return {on: r.classList.contains('on'), txt: document.getElementById('readoutTxt').innerText, who: document.getElementById('readoutWho').innerText, top: b.top, cx: b.left + b.width / 2}; }")
            info = pg.evaluate('SeroCompanion.info()')
            check('mentor KADE pops in', info['coachName'] == 'KADE', info['coachName'])
            check('readout line shown under the mentor', ro['on'] and ro['txt'].startswith('reading · arousal elevated') and 'KADE' in ro['who'] and info['coach'] and ro['top'] > info['coach']['y'], ro)
            pg.screenshot(path=os.path.join(SHOTS, '14_readout_kade.png'))
            pg.select_option('#quality', 'none'); pg.wait_for_timeout(200)
            check('FNIRS chrome follows signal quality', pg.inner_text('#chromeR') == 'FNIRS · OFF')
            pg.select_option('#quality', 'good')

            # urgent safety
            pg.unroute('**/api/turn')
            pg.route('**/api/turn', lambda r: r.fulfill(status=200, content_type='application/x-ndjson', body=TURN_URGENT))
            pg.fill('#say', 'my chest hurts a lot'); pg.press('#say', 'Enter')
            pg.wait_for_timeout(2200)
            cls = pg.evaluate("() => document.getElementById('safety').className")
            check('urgent safety banner is red + frame', 'urgent' in cls and pg.evaluate("() => document.getElementById('redframe').classList.contains('on')"), cls)
            info = pg.evaluate('SeroCompanion.info()')
            check('safety coach pops in (replaces previous specialist)', info['coachName'] == 'Sentinel', info['coachName'])
            pg.screenshot(path=os.path.join(SHOTS, '09_safety_urgent.png'))
            pg.click('#safetyX')
            pg.evaluate('SeroCompanion.dismissCoach()')
            try: pg.wait_for_function('SeroCompanion.info().coachName == null', timeout=15000)
            except Exception: pass
            check('coach leaves after dismiss', pg.evaluate('SeroCompanion.info().coachName') is None)
            pg.unroute('**/api/turn')

            # bridge shim
            pg.evaluate("""() => window.onSeroBridge(JSON.stringify({fn: 'emote', args: ['playful']}))""")
            check('SeroBridge shim dispatches', pg.evaluate('SeroCompanion.info().emotion') == 'playful')

            # driving -> no visuals
            pg.select_option('#motion', 'driving')
            try: pg.wait_for_function('SeroCompanion.stage.world.visible === false', timeout=10000)
            except Exception: pass
            check('driving hides companion', pg.evaluate('SeroCompanion.stage.world.visible') is False)
            pg.select_option('#motion', 'still'); pg.wait_for_timeout(600)

            # designer presets change the look
            menu_click(pg, '#designBtn'); pg.wait_for_function('window.SeroPreview && SeroPreview.main', timeout=8000); pg.wait_for_timeout(1200)
            pg.screenshot(path=os.path.join(SHOTS, '10_designer.png'))
            looks = {}
            for label in ['Wise owl', 'Retro robot', 'Movie-hero inspired', 'Forest spirit', 'Sunny cartoon pal']:
                pg.click('#presets button:has-text("%s")' % label); pg.wait_for_timeout(900)
                lk = pg.evaluate('({a: SeroPreview.main.look.archetype, s: SeroPreview.main.look.species, n: SeroPreview.main.look.name, p: SeroPreview.main.look.primary})')
                looks[label] = lk
                if label in ('Wise owl', 'Movie-hero inspired'):
                    pg.screenshot(path=os.path.join(SHOTS, '11_designer_%s.png' % ('owl' if 'owl' in label else 'hero')))
            check('presets change look', looks['Wise owl']['s'] == 'owl' and looks['Retro robot']['a'] == 'robot' and looks['Movie-hero inspired']['a'] == 'human' and looks['Forest spirit']['a'] == 'fantasy', {k: v['a'] for k, v in looks.items()})
            pg.click('#presets button:has-text("Movie-hero inspired")'); pg.wait_for_timeout(500)
            check('human lookalike notice shown', pg.is_visible('#humanNotice') and 'not a real person' in pg.inner_text('#humanNotice'))
            pg.click('#presets button:has-text("Wise owl")'); pg.fill('#dName', 'Professor Hoot'); pg.wait_for_timeout(300)
            pg.click('#dSave'); pg.wait_for_timeout(1200)
            saved = pg.evaluate("() => JSON.parse(localStorage.getItem('sero.mascot'))")
            prof = json.loads(urllib.request.urlopen(BASE + 'api/profile', timeout=3).read())
            check('designer saves (localStorage + /api/profile)', saved['name'] == 'Professor Hoot' and (prof.get('mascot') or {}).get('name') == 'Professor Hoot')
            check('main companion adopts saved look', pg.evaluate('SeroCompanion.getLook().species') == 'owl')

            # memory panel
            pg.click('.tabs button[data-p=pMemory]')
            pg.fill('#mText', 'uitest: likes morning walks'); pg.click('#mAdd'); pg.wait_for_timeout(800)
            has = pg.evaluate("() => [...document.querySelectorAll('#memList input')].some(i => i.value.includes('uitest: likes morning walks'))")
            check('memory panel add', has)
            pg.screenshot(path=os.path.join(SHOTS, '12_memory.png'))
            pg.evaluate("""() => { const row = [...document.querySelectorAll('#memList .mem')].find(r => r.querySelector('input').value.includes('uitest:')); row && row.querySelector('button').click(); }""")
            pg.wait_for_timeout(800)
            gone = not pg.evaluate("() => [...document.querySelectorAll('#memList input')].some(i => i.value.includes('uitest:'))")
            check('memory panel delete', gone)
            # settings: safety locked
            pg.click('.tabs button[data-p=pSettings]'); pg.wait_for_timeout(400)
            locked = pg.evaluate("() => { const c = document.querySelector('#specList input[data-id=safety]'); return c && c.checked && c.disabled; }")
            check('safety coach locked on in settings', locked)
            check('perception settings slot present', pg.evaluate("() => !!document.getElementById('perceptionSettings')"))
            tiers = pg.evaluate("() => ({m: [...document.querySelectorAll('#specList label[data-tier=mentor] b')].map(b => b.innerText), s: document.querySelectorAll('#specList label[data-tier=specialist]').length})")
            check('settings lists the 5 mentors + specialists', tiers['m'] == ['NOVA', 'KADE', 'HALE', 'SAGE', 'VESSA'] and tiers['s'] == 12, tiers)
            pg.screenshot(path=os.path.join(SHOTS, '13_settings.png'))
            pg.click('#modalX')
            # Mentor Forge tab
            menu_click(pg, '#forgeBtn')
            pg.wait_for_function("() => document.querySelectorAll('#fMentors .mcard').length === 5 && document.querySelectorAll('#fStyles .chip').length === 5", timeout=8000)
            check('forge: empty state reads like the site', 'Pick a temperament and a voice' in pg.inner_text('#fYText') and pg.inner_text('#fYState').upper() == 'UNSHAPED', pg.inner_text('#fYText'))
            pg.click('#fStyles .chip[data-id=playful]')
            check('forge: voice auto from style (Playful -> Witty)', 'Witty' in pg.inner_text('#fVoice'), pg.inner_text('#fVoice'))
            for k in ['discipline', 'confidence', 'focus', 'calm', 'boundaries']:
                if pg.is_enabled('#fSkills .chip[data-id=%s]' % k): pg.click('#fSkills .chip[data-id=%s]' % k)
            n_on = pg.evaluate("() => document.querySelectorAll('#fSkills .chip.on').length")
            check('forge: at most 4 skills', n_on == 4 and not pg.is_enabled('#fSkills .chip[data-id=boundaries]'), n_on)
            pg.click('#fBlueprints .bp[data-id=optimist]')
            bp = pg.evaluate("() => ({style: document.querySelector('#fStyles .chip.on').dataset.id, skills: [...document.querySelectorAll('#fSkills .chip.on')].map(c => c.dataset.id)})")
            check('forge: blueprint The Optimist = Warm/Gentle + confidence, motivation, creativity', bp['style'] == 'warm' and bp['skills'] == ['confidence', 'motivation', 'creativity'] and 'Gentle' in pg.inner_text('#fVoice'), bp)
            pg.click('#fMentors .mcard[data-id=sage]')
            try: pg.wait_for_function("() => [...document.querySelectorAll('#fMentors img')].every(i => i.src.startsWith('data:image/png'))", timeout=20000)
            except Exception: pass
            thumbs = pg.evaluate("() => [...document.querySelectorAll('#fMentors img')].filter(i => i.src.startsWith('data:image/png') && i.src.length > 3000).length")
            check('forge: 5 mentor looks rendered as thumbnails', thumbs == 5, thumbs)
            pg.fill('#fName', 'Ivy'); pg.wait_for_timeout(200)
            check('forge: "your mentor" card updates', pg.inner_text('#fYName') == 'Ivy' and 'SAGE' in pg.inner_text('#fYState') and 'Focus' in pg.inner_text('#fYSkills'), pg.inner_text('#fYState'))
            pg.screenshot(path=os.path.join(SHOTS, '15_forge.png'))
            pg.click('#fSave'); pg.wait_for_timeout(1200)
            saved = pg.evaluate("() => JSON.parse(localStorage.getItem('sero.mascot'))")
            prof = json.loads(urllib.request.urlopen(BASE + 'api/profile', timeout=3).read())
            check('forge saves choices + mentor look', saved['name'] == 'Ivy' and saved['forge']['mentor'] == 'sage' and saved['forge']['style'] == 'calm' and saved['outfit'] == 'scholar'
                  and (prof.get('mascot') or {}).get('forge', {}).get('mentor') == 'sage', saved.get('forge'))
            check('main companion adopts the forged look', pg.evaluate('SeroCompanion.getLook().outfit') == 'scholar')

            # Inner Gym
            before = (prof.get('inner_gym') or {}).copy()
            pg.click('.tabs button[data-p=pGym]')
            pg.wait_for_function("() => document.querySelectorAll('#gTracks .track').length === 6", timeout=8000)
            labels = pg.evaluate("() => [...document.querySelectorAll('#gTracks .track h4')].map(h => h.innerText)")
            check('inner gym: 6 tracks', labels == ['Boundaries', 'Calm', 'Drive', 'Voice', 'Peace', 'Worth'], labels)
            r0 = pg.inner_text('#gTracks .track[data-id=calm] .reps')
            pg.click('#gTracks button[data-id=calm]'); pg.wait_for_timeout(900)
            r1 = pg.inner_text('#gTracks .track[data-id=calm] .reps')
            check('inner gym: + rep updates progress', int(r1.split()[0]) == int(r0.split()[0]) + 1, (r0, r1))
            check('inner gym: D1/D30/D90/Y1 + reframe + training-not-therapy', pg.evaluate("() => document.querySelectorAll('#gMiles .mile').length") == 4
                  and 'creepy' in pg.inner_text('#gReframe') and 'Training, not therapy' in pg.inner_text('#gDisc'))
            pg.screenshot(path=os.path.join(SHOTS, '16_inner_gym.png'))
            urllib.request.urlopen(urllib.request.Request(BASE + 'api/profile', data=json.dumps({'inner_gym': before}).encode(), headers={'Content-Type': 'application/json'}), timeout=3).read()
            pg.click('#modalX')

            # restore the default companion so the user's sim is not left as the test owl
            pg.evaluate("() => { localStorage.removeItem('sero.mascot'); }")
            urllib.request.urlopen(urllib.request.Request(BASE + 'api/profile', data=json.dumps({'mascot': None}).encode(), headers={'Content-Type': 'application/json'}), timeout=3).read()
            check('no page errors', not errors, errors[:5])
        finally:
            b.close()
    if srv:
        srv.terminate()
    bad = [r for r in RESULTS if not r[1]]
    print('\n%d/%d checks passed. Screenshots: %s' % (len(RESULTS) - len(bad), len(RESULTS), SHOTS))
    return 1 if bad else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    finally:   # never leave the test's own mock server running, even after a crash
        for pr in list(_SERVERS):
            if pr.poll() is None:
                pr.terminate()
