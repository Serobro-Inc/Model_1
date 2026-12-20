"""Sero Coach simulator - local neural voice: Kokoro-82M (Apache-2.0, runs on the PC's GPU or CPU).

Much more natural than the Edge read-aloud voices, and it returns per-word timestamps for the avatar lip-sync.
tts.py uses it first and falls back to edge-tts if it is missing or fails.  Installed in its own venv
(C:/Tools/kokoro/venv, pip install kokoro soundfile); that venv's site-packages is added to sys.path here, so the
simulator keeps running on the normal Python.  SERO_TTS_ENGINE=edge turns it off.
"""
import os, re, subprocess, sys, threading

SITE = os.environ.get('SERO_KOKORO_SITE', r'C:\Tools\kokoro\venv\Lib\site-packages')
SR = 24000
_LOCK = threading.Lock()
_PIPES = {}
_STATE = {'ok': None, 'err': ''}

# Edge voice configured for a coach (shared/prompts/voices.json) -> closest Kokoro voice
VOICE_MAP = {
    'en-US-AvaMultilingualNeural': 'af_heart', 'en-US-AvaNeural': 'af_heart',
    'en-US-EmmaMultilingualNeural': 'af_bella', 'en-US-EmmaNeural': 'af_bella',
    'en-IN-NeerjaExpressiveNeural': 'bf_emma', 'en-IN-NeerjaNeural': 'bf_emma',
    'en-US-AndrewMultilingualNeural': 'am_fenrir', 'en-US-AndrewNeural': 'am_fenrir',
    'en-US-BrianMultilingualNeural': 'bm_george', 'en-US-BrianNeural': 'bm_george',
    'en-US-ChristopherNeural': 'am_michael',
    'en-AU-WilliamMultilingualNeural': 'am_puck', 'en-AU-WilliamNeural': 'am_puck',
}
GENDER_DEFAULT = {'F': 'af_heart', 'M': 'am_michael'}

# ---- emotion in the voice (2026-12-04). Kokoro has no emotion control, so each sentence gets a prosody profile from what it
# says (2026-12-05: doubled, the first set was too subtle to hear): tempo (x), pitch (x, by resampling after a matching speed change, so the tempo stays as set) and loudness (dB).
PROSODY = {
    'excited':   (1.16, 1.090, 3.0),
    'happy':     (1.08, 1.050, 1.5),
    'warm':      (0.94, 1.000, -0.5),
    'concerned': (0.84, 0.935, -4.0),
    'calm':      (0.86, 0.970, -2.5),
    'surprised': (1.10, 1.110, 2.5),
    'neutral':   (1.00, 1.000, 0.0),
}
_POS = r"(great|awesome|amazing|fantastic|brilliant|wonderful|incredible|congrat\w*|proud|nailed|well done|love (it|that|this)|yay|woo+|let'?s go|you did it|perfect|excellent|nice work|good job|so happy|excited|thrilled|happ(y|ily)|huge|big deal|celebrat\w*|well deserved|earned it)"
_NEG = r"(sorry|tough|hard (time|day|week)|that'?s hard|hurt\w*|pain\w*|sad\w*|worr\w*|stress\w*|anxi\w*|difficult|lonely|alone|miss (him|her|them|you)|loss|lost (him|her|my|your)|sick|grief|griev\w*|scared|afraid|overwhelm\w*|exhaust\w*|heartbreak\w*|cry\w*|upset|i hear you|that sounds (hard|rough|painful|heavy)|heavy|rough|awful|terrible|horrible|unfair|ache\w*|poor (thing|baby|dog|cat|you)|losing|passed away|a lot to take in|tears|condolence\w*)"
_CALM = r"(breathe|breath|relax\w*|slow(ly)?|gently|calm\w*|rest\b|take your time|one step at a time|easy now|let it go|in for four|exhale|inhale|settle)"
_SURP = r"(^(whoa|wow)\b|^oh,? (wow|my god|my gosh|whoa|really)\b|no way|really\?|seriously\?|you did what)"
_WARM = r"(\b(love|dear|sweetheart|honey|darling)\b|i('?m| am) (here|with you)|you'?re not alone|you don'?t have to|by yourself|on your own|i'?ve got you|lean on|glad you|thank you|thanks for|take care of yourself)"


def emotion_of(text):
    t = str(text or '').strip(); low = t.lower()
    if re.search(_NEG, low):          # before surprise: "Oh love, I'm so sorry" is sympathy, not surprise (2026-12-05)
        return 'concerned'
    if re.search(_SURP, low):
        return 'surprised'
    if re.search(_CALM, low):
        return 'calm'
    pos = re.search(_POS, low)
    if pos and t.endswith('!'):
        return 'excited'
    if pos or t.endswith('!'):
        return 'happy'
    if re.search(_WARM, low):
        return 'warm'
    return 'neutral'


def enabled():
    if os.environ.get('SERO_TTS_ENGINE', 'kokoro').lower() == 'edge':
        return False
    if _STATE['ok'] is None:
        try:
            if os.path.isdir(SITE) and SITE not in sys.path:
                sys.path.append(SITE)
            import importlib.util
            _STATE['ok'] = importlib.util.find_spec('kokoro') is not None
        except Exception as e:      # pragma: no cover
            _STATE['ok'], _STATE['err'] = False, str(e)
    return bool(_STATE['ok'])


def map_voice(edge_voice, gender=None):
    if edge_voice in VOICE_MAP:
        return VOICE_MAP[edge_voice]
    g = gender or ('M' if re.search(r'(Andrew|Brian|Christopher|Eric|Guy|Roger|Steffan|Ryan|Thomas|William|Liam|Connor|'
                                    r'Prabhat|Mitchell|Luke|Wayne|James|Chilemba|Abeo|Sam|Elimu)', edge_voice or '') else 'F')
    return GENDER_DEFAULT.get(g, 'af_heart')


def _speed(rate):
    m = re.match(r'^([+-]?\d+)%$', str(rate or '+0%'))
    return max(0.7, min(1.4, 1 + int(m.group(1)) / 100.0)) if m else 1.0


def _pipe(lang, device=None):
    if device:                         # live mentor (2026-12-06): Kokoro on the GPU, 0.9 s per 5 s sentence while Unreal renders
        key = (lang, device)
        if key not in _PIPES:
            from kokoro import KPipeline
            _PIPES[key] = KPipeline(lang_code=lang, repo_id='hexgrad/Kokoro-82M', device=device)
        return _PIPES[key]
    if lang not in _PIPES:
        from kokoro import KPipeline
        # 2026-12-05: Chatterbox (tts_chatterbox.py) is the voice now and Kokoro only its fallback / reference maker: on the CPU, so
        # the 8 GB GPU keeps room for Chatterbox + the lip-sync worker (spilling to shared memory made both ~4x slower)
        dev = os.environ.get('SERO_KOKORO_DEVICE') or ('cpu' if os.environ.get('SERO_TTS_ENGINE', 'chatterbox').lower() == 'chatterbox' else None)
        _PIPES[lang] = KPipeline(lang_code=lang, repo_id='hexgrad/Kokoro-82M', device=dev) if dev else KPipeline(lang_code=lang, repo_id='hexgrad/Kokoro-82M')
    return _PIPES[lang]


def _mp3(pcm, pitch=1.0, gain_db=0.0):
    """float32 mono 24 kHz -> mp3 bytes (the clients expect audio/mpeg); pitch > 1 plays it that much faster and higher."""
    import numpy as np
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ff = 'ffmpeg'
    raw = (np.clip(pcm, -1, 1) * 32767).astype('<i2').tobytes()
    af = []
    if abs(pitch - 1) > 1e-3:
        af += ['asetrate=%d' % round(SR * pitch), 'aresample=%d' % SR]
    if abs(gain_db) > 0.05:
        af += ['volume=%.1fdB' % gain_db]
    p = subprocess.run([ff, '-hide_banner', '-loglevel', 'error', '-f', 's16le', '-ar', str(SR), '-ac', '1', '-i', 'pipe:0']
                       + (['-af', ','.join(af)] if af else []) + ['-codec:a', 'libmp3lame', '-b:a', '96k', '-f', 'mp3', 'pipe:1'], input=raw, capture_output=True, timeout=60,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError('mp3 encode failed: ' + p.stderr.decode('utf-8', 'replace')[:200])
    return p.stdout


def synth(text, kvoice, rate='+0%', emotion=None, device=None):
    """-> (mp3 bytes, words [{text, offset_ms, duration_ms}])"""
    import numpy as np
    tempo, pitch, gain = PROSODY.get(emotion or 'neutral', PROSODY['neutral'])
    lang = 'b' if kvoice.startswith('b') else 'a'
    with _LOCK:                        # one GPU inference at a time
        pipe = _pipe(lang, device)
        chunks, words, off = [], [], 0.0
        for r in pipe(text, voice=kvoice, speed=max(0.6, min(1.6, _speed(rate) * tempo / pitch))):
            a = r.audio
            if a is None:
                continue
            a = a.detach().cpu().numpy() if hasattr(a, 'detach') else np.asarray(a)
            chunks.append(a.astype(np.float32))
            for tk in (getattr(r, 'tokens', None) or []):
                if tk.start_ts is None or tk.end_ts is None or not re.search(r'\w', tk.text or ''):
                    continue
                words.append({'text': tk.text, 'offset_ms': int((off + tk.start_ts) * 1000),
                              'duration_ms': max(40, int((tk.end_ts - tk.start_ts) * 1000))})
            off += len(a) / SR
    if not chunks:
        raise RuntimeError('kokoro returned no audio')
    pcm = np.concatenate(chunks)
    pcm = np.concatenate([pcm, np.zeros(int(SR * 0.08), np.float32)])   # short tail so the last word isn't clipped
    if abs(pitch - 1) > 1e-3:   # the resample plays everything `pitch` x faster: word timings follow
        words = [dict(w, offset_ms=int(w['offset_ms'] / pitch), duration_ms=max(40, int(w['duration_ms'] / pitch))) for w in words]
    return _mp3(pcm, pitch, gain), words
