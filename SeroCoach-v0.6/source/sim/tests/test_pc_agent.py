"""Tests for sim/pc_agent.py (background computer / phone tasks). Never touches the real mouse, keyboard or a phone:
DryRunDesktop, a fake adb runner and a fake WebDriverAgent; the model is a script of tool calls.
    python sim/tests/test_pc_agent.py
"""
import io, json, os, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import pc_agent as P  # noqa: E402
import brain  # noqa: E402
from PIL import Image  # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok))); print(('PASS ' if ok else 'FAIL ') + name + ('  - %s' % (detail,) if detail and not ok else ''), flush=True)


def tu(i, name, inp=None, toolset=True):
    b = {'type': 'tool_use', 'id': 'toolu_%02d' % i, 'name': name, 'input': inp or {}}
    if toolset:
        b['toolset_name'] = 'computer'
    return b


def script(turns, seen):
    """model_fn that replays `turns` (lists of content blocks) and records every request's messages."""
    it = iter(turns)

    def fn(system, messages, tools):
        seen.append({'system': system, 'messages': json.loads(json.dumps(messages)), 'tools': tools})
        content = next(it, [{'type': 'text', 'text': 'Done.'}])
        return content, ('tool_use' if any(b['type'] == 'tool_use' for b in content) else 'end_turn'), {'output_tokens': 10}
    return fn


def wait_state(t, states, timeout=10):
    t0 = time.time()
    while t.state not in states and time.time() - t0 < timeout:
        time.sleep(0.02)
    return t.state


def main():
    # 1. off by default
    M = P.Manager(enabled_fn=lambda: False, desk_factory=lambda d: P.DryRunDesktop(), model_fn_factory=lambda: script([], []))
    t, err = M.start('open notepad')
    check('disabled -> no task, says how to enable', t is None and 'Settings' in err, err)
    txt, is_err = M.tool_text('pc_task', {'goal': 'x'})
    check('pc_task tool while disabled is an error result', is_err and 'off' in txt, txt)

    # 2. a full task: screenshot, click (scaled 1280x720 -> 1920x1080), type, key, done
    desk = P.DryRunDesktop(); seen = []
    turns = [[{'type': 'text', 'text': 'Looking.'}, tu(1, 'screenshot')],
             [tu(2, 'left_click', {'coordinate': [640, 360]}), tu(3, 'type', {'text': 'hello world'}), tu(4, 'key', {'text': 'ctrl+s'})],
             [tu(5, 'scroll', {'coordinate': [100, 100], 'scroll_direction': 'down', 'scroll_amount': 2})],
             [{'type': 'text', 'text': 'I typed hello world and saved it.'}]]
    M = P.Manager(enabled_fn=lambda: True, desk_factory=lambda d: desk, model_fn_factory=lambda: script(turns, seen))
    t, err = M.start('type hello world in notepad and save')
    check('task starts', t is not None and err is None, err)
    st = wait_state(t, ('done', 'failed'))
    acts = [a[0] for a in desk.actions]
    check('task finishes with the model summary', st == 'done' and 'hello world' in t.summary, (st, t.summary, t.log[-3:]))
    check('actions run in order', acts == ['left_click', 'type', 'key', 'scroll'], acts)
    check('click coordinates scaled from 1280x720 to 1920x1080', desk.actions[0][1].get('x') == 960 and desk.actions[0][1].get('y') == 540, desk.actions[0])
    check('key combo split', desk.actions[2][1].get('keys') == ['ctrl', 's'], desk.actions[2])
    r1 = seen[1]['messages'][-1]['content'][0]
    check('tool results echo toolset_name + an image for screenshot', r1.get('toolset_name') == 'computer' and r1['content'][0]['type'] == 'image', r1.get('toolset_name'))
    check('first request: goal + screen size, computer toolset declared', 'type hello world' in seen[0]['messages'][0]['content'][0]['text']
          and '1280x720' in seen[0]['messages'][0]['content'][0]['text'] and seen[0]['tools'][0] == {'type': 'computer_toolset_20260801'})
    check('assistant content replayed unchanged', seen[1]['messages'][1]['content'] == turns[0])
    check('state view has a thumbnail + log', M.state()['tasks'][0].get('thumb', '').startswith('data:image/jpeg') and t.log, M.state()['tasks'][0].keys())

    # 3. screenshot pruning: at most 3 images in any request
    desk = P.DryRunDesktop(); seen = []
    turns = [[tu(i, 'screenshot')] for i in range(8)] + [[{'type': 'text', 'text': 'ok'}]]
    M = P.Manager(enabled_fn=lambda: True, desk_factory=lambda d: desk, model_fn_factory=lambda: script(turns, seen))
    t, _ = M.start('look around'); wait_state(t, ('done', 'failed'))
    nimg = max(json.dumps(s['messages']).count('"type": "image"') for s in seen)
    check('at most 3 screenshots kept as images', nimg <= 3 and t.state == 'done', nimg)

    # 4. confirm_with_user pauses, the answer resumes
    desk = P.DryRunDesktop(); seen = []
    turns = [[tu(1, 'confirm_with_user', {'question': 'Send the email to Sam?'}, toolset=False)],
             [tu(2, 'left_click', {'coordinate': [10, 10]})], [{'type': 'text', 'text': 'Sent.'}]]
    M = P.Manager(enabled_fn=lambda: True, desk_factory=lambda d: desk, model_fn_factory=lambda: script(turns, seen))
    t, _ = M.start('email Sam'); st = wait_state(t, ('waiting',))
    check('asks before an outward action (state waiting + question)', st == 'waiting' and 'Sam' in (t.question or ''), (st, t.question))
    txt, _ = M.tool_text('pc_task_control', {'action': 'answer', 'text': 'yes, send it'})
    wait_state(t, ('done', 'failed'))
    ans = [r for r in seen[1]['messages'][-1]['content'] if r['tool_use_id'] == 'toolu_01'][0]
    check('answer reaches the agent, task completes', t.state == 'done' and 'yes, send it' in ans['content'] and 'toolset_name' not in ans, ans)

    # 5. the user moves the mouse -> paused with a question; stop -> stopped
    desk = P.DryRunDesktop(); seen = []
    turns = [[tu(1, 'left_click', {'coordinate': [100, 100]})], [tu(2, 'left_click', {'coordinate': [200, 200]})], [tu(3, 'screenshot')]]
    base = script(turns, seen)

    def moving(system, messages, tools):   # the user grabs the mouse while the model thinks about the second click
        if len(seen) == 1:
            desk.user_moves.append((1500, 900))
        return base(system, messages, tools)
    M = P.Manager(enabled_fn=lambda: True, desk_factory=lambda d: desk, model_fn_factory=lambda: moving)
    t, _ = M.start('click things')
    st = wait_state(t, ('waiting', 'done', 'failed'))
    check('user mouse movement pauses the task and asks', st == 'waiting' and 'moved the mouse' in (t.question or ''), (st, t.question, t.log))
    M.stop(); st = wait_state(t, ('stopped', 'failed', 'done'))
    check('stop ends the task', st == 'stopped', (st, t.log[-3:]))
    check('only one action ran (second click blocked)', len(desk.actions) == 1, desk.actions)

    # 6. corner stop + bad coordinates are errors back to the model, not crashes
    desk = P.DryRunDesktop(); seen = []
    turns = [[tu(1, 'left_click', {'coordinate': [5000, 10]})], [{'type': 'text', 'text': 'gave up'}]]
    M = P.Manager(enabled_fn=lambda: True, desk_factory=lambda d: desk, model_fn_factory=lambda: script(turns, seen))
    t, _ = M.start('x'); wait_state(t, ('done', 'failed'))
    err = seen[1]['messages'][-1]['content'][0]
    check('out-of-screen coordinate -> is_error result', err.get('is_error') and 'outside' in err['content'], err)
    t2, e2 = M.start('y'); check('one task at a time is enforced only while running', t2 is not None, e2)
    wait_state(t2, ('done', 'failed'))

    # 7. Android over a fake adb
    calls = []
    png = io.BytesIO(); Image.new('RGB', (1080, 2400), (9, 9, 9)).save(png, 'PNG'); png = png.getvalue()

    def fake_adb(args, timeout=30):
        calls.append(args)
        if args == ['devices']:
            return b'List of devices attached\nR58N123 device\n'
        if 'screencap' in args:
            return png
        if args[-1] == 'wm size':
            return b'Physical size: 1080x2400\n'
        return b''
    ad = P.AndroidDevice('', run=fake_adb)
    check('android: device + size from adb', ad.serial == 'R58N123' and ad.size() == (1080, 2400), (ad.serial, ad.size()))
    seen = []
    turns = [[tu(1, 'screenshot')], [tu(2, 'left_click', {'coordinate': [400, 640]}), tu(3, 'type', {'text': "it's 5 pm"}), tu(4, 'key', {'text': 'Back'}),
             tu(5, 'left_click_drag', {'start_coordinate': [288, 1000], 'coordinate': [288, 300]})], [{'type': 'text', 'text': 'Opened it.'}]]
    M = P.Manager(enabled_fn=lambda: True, desk_factory=lambda d: ad, model_fn_factory=lambda: script(turns, seen))
    t, _ = M.start('open the clock app', device='android'); wait_state(t, ('done', 'failed'))
    sh = [c[-1] for c in calls if c[:3] == ['-s', 'R58N123', 'shell'] and c[-1] != 'wm size']
    check('android task: phone prompt + portrait 576x1280 coordinates', 'phone' in seen[0]['system'] and '576x1280' in seen[0]['messages'][0]['content'][0]['text'], seen[0]['messages'][0]['content'][0]['text'])
    check('android: tap scaled to 1080x2400', 'input tap 750 1200' in sh, sh)
    check('android: text escaped for the shell', any(s.startswith('input text') and "it\\'s%s5%spm" in s for s in sh), sh)
    check('android: Back key + swipe', 'input keyevent 4' in sh and any(s.startswith('input swipe 540 1875 540 562') for s in sh), sh)
    check('android task done', t.state == 'done', (t.state, t.log[-3:]))

    # 8. iPhone over a fake WebDriverAgent
    posted = []
    jpg = io.BytesIO(); Image.new('RGB', (1170, 2532), (5, 5, 5)).save(jpg, 'PNG')
    import base64
    shot = base64.b64encode(jpg.getvalue()).decode()

    def fake_wda(method, path, body=None):
        posted.append((method, path, body))
        if path == '/status':
            return {'value': {'ready': True}}
        if path == '/session':
            return {'sessionId': 'S1'}
        if path.endswith('/window/size'):
            return {'value': {'width': 390, 'height': 844}}
        if path == '/screenshot':
            return {'value': shot}
        return {}
    ios = P.IOSDevice('http://127.0.0.1:8100', http=fake_wda)
    im = ios.grab()
    check('ios: points-sized screenshot (390x844)', ios.size() == (390, 844) and im.size == (390, 844), (ios.size(), im.size))
    ios.do('left_click', x=100, y=200); ios.do('type', text='hi'); ios.do('key', keys=['home'])
    acts = [p for p in posted if p[1] == '/session/S1/actions']
    check('ios: tap as a W3C touch pointer action', acts and acts[0][2]['actions'][0]['parameters']['pointerType'] == 'touch'
          and acts[0][2]['actions'][0]['actions'][0] == {'type': 'pointerMove', 'duration': 0, 'x': 100, 'y': 200}, acts[:1])
    check('ios: typing + home button', ('POST', '/session/S1/wda/keys', {'value': ['h', 'i']}) in posted and any(p[1] == '/wda/homescreen' for p in posted))
    try:
        ios.do('key', keys=['ctrl', 'c']); ok = False
    except P.DesktopError:
        ok = True
    check('ios: unsupported keys are refused', ok)
    try:
        P.IOSDevice(''); ok = False
    except P.DesktopError as e:
        ok = 'WebDriverAgent' in str(e)
    check('ios: not linked -> explains WebDriverAgent', ok)

    # 9. brain wiring: tools declared, run_tool dispatches to the manager
    names = [t['name'] for t in brain.TOOLS]
    check('brain declares pc_task + pc_task_control', 'pc_task' in names and 'pc_task_control' in names)
    desk = P.DryRunDesktop()
    P.MANAGER = P.Manager(enabled_fn=lambda: True, desk_factory=lambda d: desk, model_fn_factory=lambda: script([[{'type': 'text', 'text': 'ok'}]], []))
    txt, urls, err = brain.run_tool('pc_task', {'goal': 'open the calculator'})
    check('brain.run_tool pc_task starts a background task', not err and 'Started' in txt, txt)
    time.sleep(0.3)
    txt, _, err = brain.run_tool('pc_task_control', {'action': 'status'})
    check('pc_task_control status reports the task', '"goal": "open the calculator"' in txt, txt)
    check('system prompt mentions computer tasks', 'COMPUTER TASKS' in brain.PC_ADDENDUM)

    bad = [r for r in RESULTS if not r[1]]
    print('\n%d/%d passed' % (len(RESULTS) - len(bad), len(RESULTS)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
