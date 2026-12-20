"""Sero Coach simulator - emotional voice: Chatterbox Turbo (Resemble AI, MIT) in its own worker process (2026-12-05).

The user picked it over Kokoro for real emotion: it performs [sigh] / [laugh] / [chuckle] cues. Each mentor keeps its voice: the
worker clones a reference recording made once with that mentor's Kokoro voice (data/voice_refs/<kokoro voice>.wav). Chatterbox gives
no word timings, so they are spread over the spoken part of the audio by word length (subtitles / beat gestures; the lip-sync works
from the audio). tts.py uses it first, then Kokoro, then Edge. SERO_TTS_ENGINE=kokoro (or edge) turns it off.
Worker: C:/Tools/chatterbox/venv/Scripts/python.exe C:/Tools/chatterbox/worker.py (started with the simulator, ~2.5 min to load).
"""
import base64, hashlib, io, json, os, re, subprocess, threading, time, urllib.request, wave

URL = os.environ.get('SERO_VOICE_URL', 'http://127.0.0.1:8806')
WORKER = os.environ.get('SERO_VOICE_WORKER', r'C:\Tools\chatterbox\worker.py')
PYEXE = os.environ.get('SERO_VOICE_PY', r'C:\Tools\chatterbox\venv\Scripts\python.exe')
_UP = {'ok': None, 'at': 0.0}
_REF_LOCK = threading.Lock()
REF_TEXT = ("Hi, it's me. I'll be right here with you every day, cheering you on, keeping you honest, and helping you build the "
            "habits that make you feel strong and calm. Let's take it one step at a time.")


def enabled():
    return os.environ.get('SERO_TTS_ENGINE', 'chatterbox').lower() == 'chatterbox' and os.path.isfile(WORKER)


def available():
    if time.time() - _UP['at'] > (5 if not _UP['ok'] else 30):
        try:
            with urllib.request.urlopen(URL + '/health', timeout=1.5) as r:
                _UP['ok'] = bool(json.loads(r.read()).get('ok'))
        except Exception:
            _UP['ok'] = False
        _UP['at'] = time.time()
    return bool(_UP['ok'])


def ensure_worker():
    if not enabled() or not os.path.isfile(PYEXE) or available():
        return
    d = os.path.dirname(WORKER)
    try:
        subprocess.Popen([PYEXE, WORKER], cwd=d, stdout=open(os.path.join(d, 'worker.log'), 'ab'), stderr=open(os.path.join(d, 'worker.err'), 'ab'),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0))
        print('voice worker starting (%s)' % WORKER, flush=True)
    except Exception as e:
        print('voice worker not started:', str(e)[:120], flush=True)


def ref_for(kvoice, data_dir):
    """reference wav of a Kokoro voice (made once): the mentor's identity for the clone"""
    import tts_kokoro
    d = os.path.join(data_dir, 'voice_refs'); os.makedirs(d, exist_ok=True)
    path = os.path.join(d, '%s.wav' % kvoice)
    with _REF_LOCK:
        if not os.path.exists(path):
            mp3, _ = tts_kokoro.synth(REF_TEXT, kvoice)
            try:
                import imageio_ffmpeg
                ff = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:
                ff = 'ffmpeg'
            tmp = path + '.part.wav'
            subprocess.run([ff, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'mp3', '-i', 'pipe:0', '-ac', '1', '-ar', '24000', tmp],
                           input=mp3, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            os.replace(tmp, path)
    return path


def cue(say, emo):
    """a performed cue for some emotional sentences; deterministic per sentence (the prewarm and the page's request must match)"""
    h = int(hashlib.sha1(say.encode('utf-8')).hexdigest()[:4], 16) % 100
    if emo == 'concerned' and h < 40:
        return '[sigh] '
    if emo == 'excited' and h < 50:
        return '[laugh] '
    if emo in ('happy', 'surprised') and h < 20:
        return '[chuckle] '
    return ''


# one sentence at a time, in the order asked (the page asks in speaking order)
_TICKET = threading.Condition(); _NEXT = [0]; _SERVING = [0]


def synth(say, kvoice, data_dir, emo='neutral'):
    """-> (mp3 bytes, words [{text, offset_ms, duration_ms}])"""
    import numpy as np
    import tts_kokoro
    ref = ref_for(kvoice, data_dir)
    text = cue(say, emo) + say
    with _TICKET:
        me = _NEXT[0]; _NEXT[0] += 1
        while _SERVING[0] != me:
            _TICKET.wait(60)
    try:
        body = json.dumps({'text': text, 'ref': ref}).encode()
        req = urllib.request.Request(URL + '/tts', body, {'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=120) as r:
            res = json.loads(r.read())
    finally:
        with _TICKET:
            _SERVING[0] += 1; _TICKET.notify_all()
    if 'wav' not in res:
        raise RuntimeError('voice worker: ' + str(res.get('error'))[:200])
    with wave.open(io.BytesIO(base64.b64decode(res['wav']))) as w:
        sr = w.getframerate(); pcm = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32767
    if sr != tts_kokoro.SR:   # the mp3 encoder is set up for Kokoro's 24 kHz
        x = np.linspace(0, len(pcm) - 1, int(len(pcm) * tts_kokoro.SR / sr)); pcm = np.interp(x, np.arange(len(pcm)), pcm).astype(np.float32)
        sr = tts_kokoro.SR
    pcm = np.concatenate([pcm, np.zeros(int(sr * 0.08), np.float32)])
    return tts_kokoro._mp3(pcm), _timings(say, pcm, sr)


def _timings(say, pcm, sr):
    """word timings spread over the voiced part by word length (Chatterbox gives none)"""
    import numpy as np
    hop = int(sr * 0.02); n = max(1, len(pcm) // hop)
    e = np.array([np.sqrt(np.mean(pcm[i * hop:(i + 1) * hop] ** 2) + 1e-12) for i in range(n)])
    thr = max(1e-4, e.max() * 0.06); on = np.nonzero(e > thr)[0]
    a, b = ((on[0], on[-1] + 1) if len(on) else (0, n))
    words = [w for w in re.findall(r"\S+", say) if re.search(r'\w', w)]
    if not words:
        return []
    wts = [len(re.sub(r'\W', '', w)) + 2 for w in words]; tot = float(sum(wts))
    t0, span = a * hop / sr, (b - a) * hop / sr
    out, acc = [], 0.0
    for w, k in zip(words, wts):
        st = t0 + span * acc / tot; acc += k; en = t0 + span * acc / tot
        out.append({'text': re.sub(r'^\W+|\W+$', '', w), 'offset_ms': int(st * 1000), 'duration_ms': max(40, int((en - st) * 1000))})
    return out
