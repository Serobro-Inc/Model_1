"""Sero Coach simulator - expressive live voice: StyleTTS2 (LibriTTS model, MIT) in its own GPU worker process (2026-12-07).

Beside the live Unreal mentor Chatterbox was too slow (9-31 s per sentence) and Kokoro too flat (the user: "no change on tone").
StyleTTS2 takes each emotion's delivery from an acted reference clip (C:/Tools/styletts2/refs/<emotion>.wav) while the voice itself
always comes from the same clip, so NOVA keeps one voice: ~1-2 s per sentence with Unreal running, ~1.6 GB of GPU memory.
Worker: C:/Tools/styletts2/venv/Scripts/python.exe C:/Tools/styletts2/worker.py (port 8807, model load 60-100 s).
Only NOVA's voices use it (the clone is a young woman's voice); other mentors keep Kokoro.
"""
import base64, io, json, os, subprocess, threading, time, urllib.request, wave

WORKER = os.environ.get('SERO_STYLE_WORKER', r'C:\Tools\styletts2\worker.py')
PYEXE = os.path.join(os.path.dirname(WORKER), 'venv', 'Scripts', 'python.exe')
URL = os.environ.get('SERO_STYLE_URL', 'http://127.0.0.1:8807')
VOICES = ('en-US-AvaMultilingualNeural', 'en-US-EmmaMultilingualNeural')   # NOVA: the main companion + the NOVA coach
EMOTIONS = ('happy', 'excited', 'concerned', 'calm', 'warm', 'surprised', 'neutral')
_UP = {'ok': False, 'at': 0.0, 'started': 0.0}
_LOCK = threading.Lock()


def installed():
    return os.path.isfile(WORKER) and os.path.isfile(PYEXE)


def for_voice(edge_voice):
    return edge_voice in VOICES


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
    """start the worker once (it loads for 60-100 s; /health answers 503 meanwhile, so never start a second copy)"""
    if not installed():
        return False
    with _LOCK:
        if time.time() - _UP['started'] < 300:
            return True
        try:   # already running (or loading)?
            urllib.request.urlopen(URL + '/health', timeout=1.5)
            return True
        except urllib.error.HTTPError:
            return True          # 503 = loading
        except Exception:
            pass
        d = os.path.dirname(WORKER)
        try:
            subprocess.Popen([PYEXE, WORKER], cwd=d, stdout=open(os.path.join(d, 'worker_sim.log'), 'ab'),
                             stderr=open(os.path.join(d, 'worker_sim.err'), 'ab'),
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0))
            _UP['started'] = time.time(); print('expressive voice worker starting (StyleTTS2)', flush=True)
            return True
        except Exception as e:
            print('expressive voice worker not started:', str(e)[:120], flush=True)
            return False


def synth(say, emo='neutral'):
    """-> (mp3 bytes, words [{text, offset_ms, duration_ms}])"""
    import numpy as np
    import tts_kokoro, tts_chatterbox
    body = json.dumps({'text': say, 'emotion': emo if emo in EMOTIONS else 'neutral'}).encode()
    req = urllib.request.Request(URL + '/tts', body, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.loads(r.read())
    if 'wav' not in res:
        raise RuntimeError('styletts2 worker: ' + str(res.get('error'))[:200])
    with wave.open(io.BytesIO(base64.b64decode(res['wav']))) as w:
        sr = w.getframerate(); pcm = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32767
    if sr != tts_kokoro.SR:
        x = np.linspace(0, len(pcm) - 1, int(len(pcm) * tts_kokoro.SR / sr)); pcm = np.interp(x, np.arange(len(pcm)), pcm).astype(np.float32)
        sr = tts_kokoro.SR
    pcm = np.concatenate([pcm, np.zeros(int(sr * 0.08), np.float32)])
    return tts_kokoro._mp3(pcm), tts_chatterbox._timings(say, pcm, sr)
