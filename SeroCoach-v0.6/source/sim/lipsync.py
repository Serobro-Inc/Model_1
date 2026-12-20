"""Sero Coach simulator - live lip-sync for the pre-rendered mentor clips (2026-12-04).

The Unreal talk clip has a generic mouth loop. For each spoken sentence, the local MuseTalk 1.5 worker (MIT,
C:/Tools/musetalk/worker.py, RTX GPU) redraws only the mouth area of the clip frames from the sentence's audio.
- server.prewarm_tts prepares every sentence of a reply in order (voice, then mouth) as soon as the reply is known, so the
  mentor's lines are organised before they are played;
- /api/tts attaches the patches when the page asks ({"lips": {"mentor": "nova", "clip": "close_talk"}}), waiting a bounded
  time for one still being made; past that the sentence plays without them (the page retimes the talk loop, cinema.js lipBegin).
Without the worker nothing changes.
Start the worker:  C:/Tools/musetalk/venv/Scripts/python.exe C:/Tools/musetalk/worker.py   (SERO_LIPS_URL overrides the address)
"""
import hashlib, json, os, threading, time, urllib.request
from collections import OrderedDict

URL = os.environ.get('SERO_LIPS_URL', 'http://127.0.0.1:8797')
_CACHE, _LOCK = OrderedDict(), threading.Lock()
_BUSY = {}                      # key -> Event while a request for it is running (a second caller waits instead of re-making it)
_UP = {'ok': None, 'at': 0.0}


def available():
    """worker reachable (re-checked every 20 s)"""
    if time.time() - _UP['at'] > 20:
        try:
            with urllib.request.urlopen(URL + '/health', timeout=1.5) as r:
                _UP['ok'] = bool(json.loads(r.read()).get('ok'))
        except Exception:
            _UP['ok'] = False
        _UP['at'] = time.time()
    return bool(_UP['ok'])


def audio_seconds(audio_b64):
    return len(audio_b64) * 3 / 4 * 8 / 96000.0          # 96 kb/s mp3 (tts_kokoro._mp3)


def _key(audio_b64, mentor, clip):
    return hashlib.sha256(('%s|%s|%d|' % (mentor, clip, len(audio_b64))).encode() + audio_b64[:8192].encode()
                          + audio_b64[-4096:].encode()).hexdigest()


def patches(audio_b64, mentor, clip, wait=None, bg=False):
    """mouth patches for one sentence, or None (worker down, clip not prepared, error, or not ready within `wait` s).
    The request keeps running past `wait`; its result is cached for the next ask. bg=True: background preparation (reply
    prewarm, the "let me think" lines) - always after the sentences a page is waiting for."""
    mentor = str(mentor or '').lower().replace('mh_', '')[:24]; clip = str(clip or 'close_talk')[:32]
    if not mentor or not audio_b64 or not available():
        return None
    key = _key(audio_b64, mentor, clip); sec = audio_seconds(audio_b64)
    with _LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key); return _CACHE[key]
        ev = _BUSY.get(key); new = ev is None
        if new:
            ev = _BUSY[key] = threading.Event()
    prio = 1 if bg else 0
    with _QLOCK:
        ahead = _QSEC[0]                      # live sentences already waiting: they are spoken before this one
        queued = _PRIO.get(key)
        if new or (queued is not None and prio < queued):   # new job, or a background job the page now waits for: (re)queue it live
            _PRIO[key] = prio; _SEQ[0] += 1
            if prio == 0:
                _QSEC[0] += sec
            _Q.put((prio, _SEQ[0], key, audio_b64, mentor, clip, ev))
    _start_dispatcher(); t0 = time.time()
    # sentences ahead in the queue are spoken before this one, so waiting for them costs no extra silence (2026-12-05)
    ev.wait((wait + (0 if bg else ahead)) if wait is not None else 120)
    with _LOCK:
        res = _CACHE.get(key)
    _log('%s %s %s %.1fs audio, ahead %.1fs, budget %s -> %s after %.1fs' % ('bg' if bg else 'LIVE', key[:6], clip, sec, ahead,
         '%.1f' % wait if wait is not None else '-', 'ok' if res else 'none', time.time() - t0))
    return res


def _log(msg):
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'lipsync.log'), 'a', encoding='utf-8') as f:
            f.write(time.strftime('%H:%M:%S ') + msg + chr(10))
    except OSError:
        pass


import queue as _queue
_Q = _queue.PriorityQueue(); _QLOCK = threading.Lock(); _QSEC = [0.0]; _DISP = {'t': None}; _PRIO = {}; _SEQ = [0]


def _start_dispatcher():
    """one job at a time: live sentences first, in the order asked (the page asks in speaking order), then background work.
    Parallel requests used to finish in random order, so the first sentence often lost its mouth to a later one (2026-12-05)."""
    with _QLOCK:
        if _DISP['t'] and _DISP['t'].is_alive():
            return
        def run():
            while True:
                prio, _, key, a, m, c, ev = _Q.get()
                with _QLOCK:
                    stale = _PRIO.get(key) != prio          # re-queued with a higher priority (or already made)
                if not stale:
                    try:
                        _make(key, a, m, c, ev)
                    finally:
                        with _QLOCK:
                            _PRIO.pop(key, None)
                if prio == 0:
                    with _QLOCK:
                        _QSEC[0] = max(0.0, _QSEC[0] - audio_seconds(a))
        _DISP['t'] = threading.Thread(target=run, daemon=True); _DISP['t'].start()


def _make(key, audio_b64, mentor, clip, ev):
    res = None
    t0 = time.time()
    try:
        body = json.dumps({'mentor': mentor, 'clip': clip, 'audio': audio_b64}).encode()
        req = urllib.request.Request(URL + '/lipsync', body, {'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=180) as r:
            res = json.loads(r.read())
        res.update(mentor=mentor, clip=clip)
        _log('made %s %s in %.1fs (worker %s)' % (key[:6], clip, time.time() - t0, res.get('ms')))
    except Exception as e:
        print('lipsync:', str(e)[:120], flush=True)
    with _LOCK:
        if res:
            _CACHE[key] = res
            while len(_CACHE) > 40:
                _CACHE.popitem(last=False)
        _BUSY.pop(key, None)
    ev.set()


def wait_budget(audio_b64):
    """how long /api/tts waits for a sentence's mouth: the voice is ready, a short pause to organise is fine (2026-12-04)"""
    # 2026-12-05: on the 20 W-capped GPU a long wait delayed the whole answer; the voice never waits more than ~2.5 s for a mouth
    # (later sentences also get the play time of the ones ahead of them, see patches)
    return min(2.5, 1.0 + 0.4 * audio_seconds(audio_b64))


WORKER = os.environ.get('SERO_LIPS_WORKER', r'C:\Tools\musetalk\worker.py')
PYEXE = os.environ.get('SERO_LIPS_PY', r'C:\Tools\musetalk\venv\Scripts\python.exe')


def ensure_worker():
    """start the local lip-sync worker with the simulator (if installed and not already running); it loads in ~20 s"""
    if os.environ.get('SERO_LIPS', '1') == '0' or not (os.path.isfile(WORKER) and os.path.isfile(PYEXE)):
        return False
    _UP['at'] = 0
    if available():
        return True
    import subprocess
    d = os.path.dirname(WORKER)
    try:
        subprocess.Popen([PYEXE, WORKER], cwd=d, stdout=open(os.path.join(d, 'worker.log'), 'ab'), stderr=open(os.path.join(d, 'worker.err'), 'ab'),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0))
        print('lip-sync worker starting (%s)' % WORKER, flush=True)
    except Exception as e:
        print('lip-sync worker not started:', str(e)[:120], flush=True)
    _UP['at'] = 0
    return True


# ---- emotional faces (2026-12-04): a sentence's tone (tts_kokoro.emotion_of, the same one that shapes the voice) picks the
# close-up clip its mouth is drawn on, when that mentor has it prepared; calm / neutral sentences keep the plain talk clip.
EMO_CLIP = {'excited': 'close_happy', 'happy': 'close_happy', 'concerned': 'close_sad', 'surprised': 'close_surprise'}   # warm: plain face (the happy one grins)
_AV = {'list': [], 'at': 0.0}


def prepared(mentor, clip):
    if time.time() - _AV['at'] > 20:
        try:
            with urllib.request.urlopen(URL + '/health', timeout=1.5) as r:
                _AV['list'] = json.loads(r.read()).get('avatars') or []
        except Exception:
            _AV['list'] = []
        _AV['at'] = time.time()
    return ('%s_%s' % (str(mentor).lower().replace('mh_', ''), clip)) in _AV['list']


def choose_clip(text, mentor, clip, mood=None):
    """the face for one sentence: its own tone first; a plain sentence inside a sad / happy conversation (mood, from the user's
    message: app.js moodOf) keeps that conversation's face, so the mentor stays sympathetic / glad for the whole answer"""
    if clip != 'close_talk':
        return clip
    try:
        import tts_kokoro
        emo = tts_kokoro.emotion_of(text)
    except Exception:
        emo = 'neutral'
    want = EMO_CLIP.get(emo)
    if not want and mood in ('sad', 'happy') and emo in ('neutral', 'warm', 'calm'):
        want = 'close_' + mood
    return want if want and prepared(mentor, want) else clip
