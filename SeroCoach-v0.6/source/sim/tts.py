"""Sero Coach simulator - human voice: neural TTS with word timings (DESIGN.md section 10.3).

  synth(text, coach, voice=None, rate=None, pitch=None, sentence=None) ->
      {audio_b64 (mp3), mime, words:[{text, offset_ms, duration_ms}], voice, rate, pitch, sentences:[...], sentence, cached, ms}
  list_voices()  -> English edge-tts voices (cached in RAM + data dir for a day)
  split_sentences(text) -> sentences, so the UI can request sentence 0 first and the rest while it plays.

edge-tts (Microsoft Edge read-aloud neural voices) is imported lazily: without it, /api/tts answers 503 and the UI falls
back to the browser's speechSynthesis.  Results are cached by hash under <data>/tts_cache (sim/data is gitignored).
"""
import asyncio, base64, hashlib, json, os, re, threading, time

try:
    import truststore
    truststore.inject_into_ssl()
except Exception:      # pragma: no cover
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.environ.get('SERO_SHARED_DIR') or os.path.join(os.path.dirname(HERE), 'shared')
VOICES_JSON = os.path.join(SHARED, 'prompts', 'voices.json')
DEFAULT_VOICE = 'en-US-AvaMultilingualNeural'
# Voice gender (edge-tts 'Gender'), so a mentor drawn on a female body never speaks with a male voice and vice versa.
# Unknown names fall back to the cached /api/voices list; still unknown = no swap.
VOICE_GENDER = {n: 'F' for n in (
    'en-US-AvaMultilingualNeural', 'en-US-AvaNeural', 'en-US-EmmaMultilingualNeural', 'en-US-EmmaNeural', 'en-US-AriaNeural',
    'en-US-JennyNeural', 'en-US-MichelleNeural', 'en-US-AnaNeural', 'en-GB-SoniaNeural', 'en-GB-LibbyNeural', 'en-GB-MaisieNeural',
    'en-AU-NatashaNeural', 'en-CA-ClaraNeural', 'en-IE-EmilyNeural', 'en-IN-NeerjaExpressiveNeural', 'en-IN-NeerjaNeural',
    'en-NZ-MollyNeural', 'en-ZA-LeahNeural', 'en-SG-LunaNeural', 'en-PH-RosaNeural', 'en-KE-AsiliaNeural', 'en-NG-EzinneNeural',
    'en-HK-YanNeural', 'en-TZ-ImaniNeural')}
VOICE_GENDER.update({n: 'M' for n in (
    'en-US-AndrewMultilingualNeural', 'en-US-AndrewNeural', 'en-US-BrianMultilingualNeural', 'en-US-BrianNeural', 'en-US-ChristopherNeural',
    'en-US-EricNeural', 'en-US-GuyNeural', 'en-US-RogerNeural', 'en-US-SteffanNeural', 'en-GB-RyanNeural', 'en-GB-ThomasNeural',
    'en-AU-WilliamNeural', 'en-AU-WilliamMultilingualNeural', 'en-CA-LiamNeural', 'en-IE-ConnorNeural', 'en-IN-PrabhatNeural',
    'en-NZ-MitchellNeural', 'en-ZA-LukeNeural', 'en-SG-WayneNeural', 'en-PH-JamesNeural', 'en-KE-ChilembaNeural',
    'en-NG-AbeoNeural', 'en-HK-SamNeural', 'en-TZ-ElimuNeural')})
GENDER_FALLBACK = {'F': 'en-US-AvaMultilingualNeural', 'M': 'en-US-AndrewMultilingualNeural'}
MAX_TEXT = 1200
_VOICE_RX = re.compile(r'^[a-z]{2,3}-[A-Z]{2}(-[A-Za-z]+)?-[A-Za-z]+Neural$')
_LOCK = threading.Lock()
_VOICES = {'at': 0.0, 'list': None}


class TTSError(RuntimeError):
    pass


def available():
    """Cheap check (no import: edge_tts pulls in aiohttp, which is slow to import and would delay /api/info)."""
    import importlib.util
    try:
        import tts_kokoro
        if tts_kokoro.enabled():
            return True
    except Exception:
        pass
    try:
        return importlib.util.find_spec('edge_tts') is not None
    except (ImportError, ValueError):
        return False


def voice_map():
    try:
        with open(VOICES_JSON, encoding='utf-8') as fh:
            d = json.load(fh)
        if isinstance(d.get('coaches'), dict):
            return d
    except (OSError, ValueError):
        pass
    return {'default': {'voice': DEFAULT_VOICE, 'rate': '+0%', 'pitch': '+0Hz'}, 'coaches': {}}


def _rate(v, default='+0%'):
    """'+10%' / '-5%' strings, or a multiplier like 1.1 (coaches.json style) -> '+10%'. Clamped to +-50%."""
    if v is None or v == '':
        return default
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        pct = round((float(v) - 1.0) * 100) if 0.3 <= float(v) <= 3 else round(float(v))
    else:
        m = re.fullmatch(r'\s*([+-]?\d{1,3})\s*%?\s*', str(v))
        if not m:
            return default
        pct = int(m.group(1))
    pct = max(-50, min(50, pct))
    return '%+d%%' % pct


def _pitch(v, default='+0Hz'):
    """'+5Hz' / '-8Hz', or a multiplier like 0.9 -> '-10Hz'. Clamped to +-40Hz."""
    if v is None or v == '':
        return default
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        hz = round((float(v) - 1.0) * 100) if 0.3 <= float(v) <= 3 else round(float(v))
    else:
        m = re.fullmatch(r'\s*([+-]?\d{1,3})\s*(hz)?\s*', str(v), re.I)
        if not m:
            return default
        hz = int(m.group(1))
    hz = max(-40, min(40, hz))
    return '%+dHz' % hz


def norm_gender(g):
    """'F' / 'M' from 'F', 'female', 'Female', 'woman', 'M', 'male', ...; anything else -> None."""
    g = str(g or '').strip().lower()
    if g in ('f', 'female', 'woman', 'w'):
        return 'F'
    if g in ('m', 'male', 'man'):
        return 'M'
    return None


def voice_gender(name):
    """'F' / 'M' for a known edge-tts voice name, else None."""
    if name in VOICE_GENDER:
        return VOICE_GENDER[name]
    with _LOCK:
        lst = _VOICES['list'] or []
    for v in lst:
        if v.get('name') == name:
            return norm_gender(v.get('gender'))
    return None


def resolve_voice(coach='main', voice=None, rate=None, pitch=None, overrides=None, gender=None):
    """Pick voice/rate/pitch: explicit request > user override (settings.voice_overrides[coach]) > voices.json coach > default.
    gender: 'F' / 'M' of the body the mentor is drawn with (the client reports it; else voices.json coaches[coach].gender).
    A configured / override voice of the other gender is swapped for the same-gender fallback, so the voice always matches
    the face. An explicit `voice` in the request is the caller's deliberate choice and is kept."""
    vm = voice_map()
    base = dict(vm.get('default') or {})
    base.update(vm.get('coaches', {}).get(str(coach or 'main')) or {})
    ov = (overrides or {}).get(str(coach or 'main')) if isinstance(overrides, dict) else None
    if isinstance(ov, str):
        ov = {'voice': ov}
    if isinstance(ov, dict):
        base.update({k: v for k, v in ov.items() if v not in (None, '')})
    v = str(voice or base.get('voice') or DEFAULT_VOICE).strip()
    if not _VOICE_RX.match(v):
        v = base.get('voice') if _VOICE_RX.match(str(base.get('voice') or '')) else DEFAULT_VOICE
    g = norm_gender(gender) or norm_gender(base.get('gender'))
    if g and not voice and voice_gender(v) not in (None, g):
        v = str((vm.get('fallback_by_gender') or {}).get(g) or GENDER_FALLBACK[g])
    return v, _rate(rate if rate not in (None, '') else base.get('rate')), _pitch(pitch if pitch not in (None, '') else base.get('pitch'))


_ABBR = re.compile(r'\b(?:Mr|Mrs|Ms|Dr|Prof|St|vs|etc|e\.g|i\.e|approx|No)\.$', re.I)


def split_sentences(text):
    """Split into speakable sentences (keeps abbreviations / decimals together; very long sentences split at a comma)."""
    t = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not t:
        return []
    parts, cur = [], ''
    for chunk in re.split(r'(?<=[.!?…])\s+(?=["\'(\[]?[A-Z0-9])', t):
        cur = (cur + ' ' + chunk).strip() if cur else chunk
        if _ABBR.search(cur):
            continue
        parts.append(cur)
        cur = ''
    if cur:
        parts.append(cur)
    out = []
    for p in parts:
        while len(p) > 220:
            k = p.find(', ', 60)                          # first comma after 60 chars
            if k < 0 or k > 200:
                break
            out.append(p[:k + 1])
            p = p[k + 2:]
        out.append(p)
    return out


def _cache_dir(data_dir):
    d = os.path.join(data_dir, 'tts_cache')
    os.makedirs(d, exist_ok=True)
    return d


async def _synth_async(text, voice, rate, pitch):
    import edge_tts
    kw = dict(rate=rate, pitch=pitch)
    try:
        com = edge_tts.Communicate(text, voice, boundary='WordBoundary', **kw)     # edge-tts >= 7 needs this for words
    except TypeError:
        com = edge_tts.Communicate(text, voice, **kw)
    audio, words = bytearray(), []
    async for ch in com.stream():
        t = ch.get('type')
        if t == 'audio':
            audio.extend(ch.get('data') or b'')
        elif t == 'WordBoundary':
            words.append({'text': ch.get('text', ''), 'offset_ms': int(ch.get('offset', 0)) // 10000,
                          'duration_ms': int(ch.get('duration', 0)) // 10000})
    return bytes(audio), words


_INFLIGHT = {}            # cache key -> threading.Event, so a device request waits for a synthesis already running


_KLOCKS = {}


def _synth_kokoro(say, v, r, data_dir, device=None, tone=None):
    """Local Kokoro voice (tts_kokoro.py) with its own disk cache; one synthesis per key at a time.
    tone: the reply's emotion as a prosody profile, used when the sentence itself has no tone cue (2026-12-07)."""
    import tts_kokoro
    kv = tts_kokoro.map_voice(v, voice_gender(v))
    emo = tts_kokoro.emotion_of(say)    # the sentence's tone -> tempo / pitch / loudness (tts_kokoro.PROSODY)
    if emo == 'neutral' and tone in tts_kokoro.PROSODY:
        emo = tone
    key = 'k_' + hashlib.sha256(json.dumps(['kokoro3', kv, r, emo, say], ensure_ascii=False).encode('utf-8')).hexdigest()[:30]
    cdir = _cache_dir(data_dir)
    mp3, meta = os.path.join(cdir, key + '.mp3'), os.path.join(cdir, key + '.json')
    with _LOCK:
        kl = _KLOCKS.setdefault(key, threading.Lock())
    with kl:
        try:
            with open(mp3, 'rb') as fh:
                a = fh.read()
            with open(meta, encoding='utf-8') as fh:
                w = json.load(fh)['words']
            if a:
                return a, w, True
        except (OSError, ValueError, KeyError):
            pass
        audio, words = tts_kokoro.synth(say, kv, r, emo, device)
        tmp = '%s.%d.part' % (mp3, threading.get_ident())
        with open(tmp, 'wb') as fh:
            fh.write(audio)
        os.replace(tmp, mp3)
        tmp = '%s.%d.part' % (meta, threading.get_ident())
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump({'engine': 'kokoro', 'voice': kv, 'rate': r, 'emotion': emo, 'text': say, 'words': words}, fh, ensure_ascii=False)
        os.replace(tmp, meta)
        return audio, words, False


def _synth_chatterbox(say, v, r, data_dir, tone=None):
    """Chatterbox Turbo (tts_chatterbox.py): the mentor's Kokoro voice cloned, with performed emotion cues; disk cache by hash.
    tone: the reply's emotion, used when the sentence itself has no tone cue (2026-12-07)."""
    import tts_kokoro, tts_chatterbox
    kv = tts_kokoro.map_voice(v, voice_gender(v)); emo = tts_kokoro.emotion_of(say)
    if emo == 'neutral' and tone in tts_kokoro.PROSODY:
        emo = tone
    key = 'c_' + hashlib.sha256(json.dumps(['cb1', kv, emo, say], ensure_ascii=False).encode('utf-8')).hexdigest()[:30]
    cdir = _cache_dir(data_dir)
    mp3, meta = os.path.join(cdir, key + '.mp3'), os.path.join(cdir, key + '.json')
    with _LOCK:
        kl = _KLOCKS.setdefault(key, threading.Lock())
    with kl:
        try:
            with open(mp3, 'rb') as fh:
                a = fh.read()
            with open(meta, encoding='utf-8') as fh:
                w = json.load(fh)['words']
            if a:
                return a, w, True
        except (OSError, ValueError, KeyError):
            pass
        audio, words = tts_chatterbox.synth(say, kv, data_dir, emo)
        for path, data, mode in ((mp3, audio, 'wb'), (meta, json.dumps({'engine': 'chatterbox', 'voice': kv, 'emotion': emo, 'text': say, 'words': words}, ensure_ascii=False), 'w')):
            tmp = '%s.%d.part' % (path, threading.get_ident())
            with open(tmp, mode, **({} if 'b' in mode else {'encoding': 'utf-8'})) as fh:
                fh.write(data)
            os.replace(tmp, path)
        return audio, words, False


def live_voice():
    """voice engine beside the live Unreal mentor: 'chatterbox' (emotional; needs its GPU worker) or 'kokoro' (fast, flat) -- default kokoro: Chatterbox took 12-21 s per sentence beside Unreal on 2026-12-07 (GPU capped at 20 W)"""
    return os.environ.get('SERO_LIVE_VOICE', 'styletts2').lower()


def _synth_style(say, v, data_dir, tone=None):
    """StyleTTS2 (tts_styletts2.py): NOVA's expressive live voice; emotion = the sentence's own cue, else the reply's; disk cache."""
    import tts_kokoro, tts_styletts2
    emo = tts_kokoro.emotion_of(say)
    if emo == 'neutral' and tone:
        emo = tone
    key = 's_' + hashlib.sha256(json.dumps(['st2a', v, emo, say], ensure_ascii=False).encode('utf-8')).hexdigest()[:30]
    cdir = _cache_dir(data_dir)
    mp3, meta = os.path.join(cdir, key + '.mp3'), os.path.join(cdir, key + '.json')
    with _LOCK:
        kl = _KLOCKS.setdefault(key, threading.Lock())
    with kl:
        try:
            with open(mp3, 'rb') as fh:
                a = fh.read()
            with open(meta, encoding='utf-8') as fh:
                w = json.load(fh)['words']
            if a:
                return a, w, True
        except (OSError, ValueError, KeyError):
            pass
        audio, words = tts_styletts2.synth(say, emo)
        for path, data, mode in ((mp3, audio, 'wb'), (meta, json.dumps({'engine': 'styletts2', 'voice': v, 'emotion': emo, 'text': say, 'words': words}, ensure_ascii=False), 'w')):
            tmp = '%s.%d.part' % (path, threading.get_ident())
            with open(tmp, mode, **({} if 'b' in mode else {'encoding': 'utf-8'})) as fh:
                fh.write(data)
            os.replace(tmp, path)
        return audio, words, False


def _synth_exact(say, v, r, p, data_dir):
    try:
        import live_mentor
        live = live_mentor.active()
    except Exception:
        live = False
    if live:   # live Unreal mentor. 2026-12-07: Chatterbox (emotional) when SERO_LIVE_VOICE=chatterbox and its worker is up, else Kokoro
        tone = live_mentor.reply_tone()
        if live_voice() == 'styletts2':   # 2026-12-07 default: NOVA's expressive voice (~1-2 s / sentence beside Unreal)
            try:
                import tts_styletts2
                if tts_styletts2.for_voice(v) and tts_styletts2.available():
                    return _synth_style(say, v, data_dir, tone=tone)
            except Exception as e:
                print('tts styletts2 (live) failed, using kokoro:', str(e)[:160], flush=True)
        if live_voice() == 'chatterbox':
            try:
                import tts_chatterbox
                if tts_chatterbox.available():
                    return _synth_chatterbox(say, v, r, data_dir, tone=tone)
            except Exception as e:
                print('tts chatterbox (live) failed, using kokoro:', str(e)[:160], flush=True)
        try:
            return _synth_kokoro(say, v, r, data_dir, device='cuda', tone=tone)
        except Exception as e:
            print('tts kokoro (live) failed:', str(e)[:160], flush=True)
    try:
        import tts_chatterbox
        if tts_chatterbox.enabled() and tts_chatterbox.available():
            return _synth_chatterbox(say, v, r, data_dir)
    except Exception as e:      # worker down / busy: Kokoro below
        print('tts chatterbox failed, using kokoro:', str(e)[:160], flush=True)
    try:
        import tts_kokoro
        if tts_kokoro.enabled():
            return _synth_kokoro(say, v, r, data_dir)
    except Exception as e:      # model / GPU / encoder trouble: the Edge voice below still answers
        print('tts kokoro failed, using edge:', str(e)[:160], flush=True)
    return _synth_exact_edge(say, v, r, p, data_dir)


def _synth_exact_edge(say, v, r, p, data_dir):
    """Synthesise exactly `say` with voice v/rate r/pitch p. Disk cache by hash; concurrent requests for the same key
    share ONE synthesis (the early-speech prewarm and the device's /api/tts call often ask for the same sentence)."""
    key = hashlib.sha256(json.dumps([v, r, p, say], ensure_ascii=False).encode('utf-8')).hexdigest()[:32]
    cdir = _cache_dir(data_dir)
    mp3, meta = os.path.join(cdir, key + '.mp3'), os.path.join(cdir, key + '.json')

    def from_disk():
        try:
            with open(mp3, 'rb') as fh:
                a = fh.read()
            with open(meta, encoding='utf-8') as fh:
                w = json.load(fh)['words']
            return (a, w) if a else None
        except (OSError, ValueError, KeyError):
            return None

    hit = from_disk() if os.path.isfile(mp3) and os.path.isfile(meta) else None
    if hit:
        return hit[0], hit[1], True
    with _LOCK:
        ev = _INFLIGHT.get(key)
        owner = ev is None
        if owner:
            ev = _INFLIGHT[key] = threading.Event()
    if not owner:                                   # someone is already making it: wait, then read the cache
        ev.wait(50)
        hit = from_disk()
        if hit:
            return hit[0], hit[1], True
    try:
        if not available():
            raise TTSError('edge-tts is not installed (pip install edge-tts)')
        t0, audio, words = time.time(), b'', []
        for attempt in range(3):    # the service sometimes drops a connection or returns no audio (NoAudioReceived): a retry
            try:                    # right away usually succeeds; fast failures make this cheap
                audio, words = asyncio.run(asyncio.wait_for(_synth_async(say, v, r, p), timeout=45))
                if audio:
                    break
            except Exception as e:  # network / service errors
                if attempt == 2 or time.time() - t0 > 20:
                    raise TTSError('TTS failed: %s' % (str(e) or type(e).__name__)[:200])
            time.sleep(0.3 * (attempt + 1))
        if not audio:
            raise TTSError('TTS returned no audio')
        with _LOCK:
            with open(mp3 + '.part', 'wb') as fh:
                fh.write(audio)
            os.replace(mp3 + '.part', mp3)
            with open(meta + '.part', 'w', encoding='utf-8') as fh:
                json.dump({'voice': v, 'rate': r, 'pitch': p, 'text': say, 'words': words}, fh, ensure_ascii=False)
            os.replace(meta + '.part', meta)
        return audio, words, False
    finally:
        if owner:
            with _LOCK:
                _INFLIGHT.pop(key, None)
            ev.set()


def prewarm_sentence(say, data_dir, coach='main', rate=None, pitch=None, overrides=None, gender=None):
    """Background: synthesise one exact sentence now (used while the model is still writing the rest of the reply)."""
    v, r, p = resolve_voice(coach, None, rate, pitch, overrides, gender)
    def work():
        try:
            _synth_exact(re.sub(r'\s+', ' ', say).strip(), v, r, p, data_dir)
        except Exception as e:
            print('tts early:', str(e)[:120], flush=True)
    threading.Thread(target=work, daemon=True).start()


def synth(text, data_dir, coach='main', voice=None, rate=None, pitch=None, sentence=None, overrides=None, gender=None):
    t0 = time.time()
    full = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not full:
        raise ValueError('text is empty')
    sentences = split_sentences(full[:MAX_TEXT])
    idx = None
    if sentence is not None and sentence != '':
        try:
            idx = int(sentence)
        except (TypeError, ValueError):
            raise ValueError('sentence must be an integer')
        if not 0 <= idx < len(sentences):
            raise ValueError('sentence out of range (0..%d)' % (len(sentences) - 1))
        say = sentences[idx]
    else:
        say = ' '.join(sentences)
    v, r, p = resolve_voice(coach, voice, rate, pitch, overrides, gender)
    audio, words, cached = _synth_exact(say, v, r, p, data_dir)
    return {'audio_b64': base64.b64encode(audio).decode('ascii'), 'mime': 'audio/mpeg', 'words': words,
            'text': say, 'voice': v, 'rate': r, 'pitch': p, 'coach': coach or 'main',
            'sentences': sentences, 'sentence': idx, 'count': len(sentences), 'cached': cached,
            'ms': int((time.time() - t0) * 1000)}


def list_voices(data_dir, max_age=86400):
    """English neural voices [{name, gender, locale, personalities}] + the coach map. RAM + disk cache (1 day)."""
    with _LOCK:
        if _VOICES['list'] and time.time() - _VOICES['at'] < max_age:
            return _VOICES['list'], 'memory'
    path = os.path.join(data_dir, 'voices_cache.json')
    try:
        if time.time() - os.path.getmtime(path) < max_age:
            with open(path, encoding='utf-8') as fh:
                lst = json.load(fh)
            if lst:
                with _LOCK:
                    _VOICES.update(at=time.time(), list=lst)
                return lst, 'disk'
    except (OSError, ValueError):
        pass
    if not available():
        raise TTSError('edge-tts is not installed')
    import edge_tts
    try:
        raw = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), timeout=20))
    except Exception as e:
        raise TTSError('voice list failed: %s' % (str(e) or type(e).__name__)[:200])
    lst = sorted(({'name': v.get('ShortName'), 'gender': v.get('Gender'), 'locale': v.get('Locale'),
                   'personalities': (v.get('VoiceTag') or {}).get('VoicePersonalities') or [],
                   'multilingual': 'Multilingual' in (v.get('ShortName') or '')}
                  for v in raw if str(v.get('Locale', '')).startswith('en-')),
                 key=lambda x: (x['locale'] != 'en-US', x['locale'], x['name']))
    os.makedirs(data_dir, exist_ok=True)
    with open(path + '.part', 'w', encoding='utf-8') as fh:
        json.dump(lst, fh, ensure_ascii=False)
    os.replace(path + '.part', path)
    with _LOCK:
        _VOICES.update(at=time.time(), list=lst)
    return lst, 'live'
