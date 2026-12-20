"""FREE, OFFLINE brain for the PC simulator: the same .litertlm models the glasses use (Gemma 3n E2B, Qwen 2.5 1.5B), run on
this PC's CPU with Google's LiteRT-LM (pip install litert-lm). Port of android/.../brain/LocalCoachBrain.kt + LocalPrompt.

Used by server.py when there is no AI key (instead of the canned mock turns). Short plain-text prompt (no JSON contract, no
tools); the reply becomes a simple turn. Several models form a chain (best first): when the first declines a question
("I can't help with that") or fails to load, the next is asked. Only one model is in memory at a time.

Models: env SERO_LOCAL_MODELS (folder), else <pkg>/models (packaged layout), else ../models. SERO_LOCAL=0 turns it off.
"""
import glob, os, re, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))

TIMEOUT_S = 90
MAX_TOKENS = 2048
MAX_OUTPUT_TOKENS = 220
CPU_THREADS = max(2, min(8, (os.cpu_count() or 4) // 2))
REF_MIN_SCORE = 6.0

STOPS = ['<|im_end|>', '<|im_start|>', '<end_of_turn>', '<start_of_turn>', '<|end|>', '<|user|>', '<|eot_id|>']
_MARKER = re.compile(r'^\s*(PROACTIVE|CONVERSATION|RITUAL[^:]*):?\s*', re.I)
# speaker labels: "User:", "Coach (Sunny):", "Sunny:", "Assistant:" (repeated ones too)
_LABEL = re.compile(r'^\s*(?:(?:User|You|Assistant|Sero|Coach(?: \([^)]{1,30}\))?|[A-Z][a-z]{1,20})\s*:\s*)+')
_REFUSAL = re.compile(
    r"^((i'?m )?(really |very )?sorry,? (but )?)?(i ?(can(no|')?t|cannot|am not able to|'?m not able to|won'?t|am unable to|"
    r"'?m unable to) (help|assist|provide|answer|discuss|give|share|talk about|do that|comply|support)|"
    r"(as an ai|i'?m (just )?an ai)[^.]{0,60}(can(no|')?t|cannot|not able)|i must decline|i('m| am) not comfortable|"
    r"that'?s not something i can|i('d| would) rather not|i('m| am) not (allowed|permitted) to)", re.I)

_lock = threading.Lock()
_engine = None
_engine_path = None
_load_error = None
_recent_first_s = {}                             # model file -> seconds until the first spoken words, last few answers (ETA)
_loads = []                                      # model load durations (seconds), newest last
FIRST_S_DEFAULT = 6.0
LOAD_S = 8.0


def models_dir():
    env = os.environ.get('SERO_LOCAL_MODELS')
    for d in ([env] if env else []) + [os.path.normpath(os.path.join(HERE, '..', '..', 'models')),
                                       os.path.normpath(os.path.join(HERE, '..', 'models'))]:
        if d and os.path.isdir(d):
            return d
    return None


def model_files(prefer=None):
    """Best first: the preferred family ('qwen' / 'gemma', a companion's chosen brain), else Gemma (fuller answers), then the
    rest by size, largest first. The others stay in the chain as the fallback when the first declines or fails."""
    d = models_dir()
    if not d:
        return []
    first = prefer if prefer in ('qwen', 'gemma') else 'gemma'
    fs = sorted(glob.glob(os.path.join(d, '*.litertlm')), key=lambda f: (0 if first in os.path.basename(f).lower() else 1,
                                                                        -os.path.getsize(f)))
    return fs


def has_family(name):
    return any(name in os.path.basename(f).lower() for f in model_files())


def available():
    if os.environ.get('SERO_LOCAL') == '0' or not model_files():
        return False
    try:
        import litert_lm  # noqa: F401
        return True
    except Exception:
        return False


def eta_s(prefer=None):
    """Expected seconds until the first words: recent average for that model, plus the load when it isn't in memory yet."""
    fs = model_files(prefer)
    recent = _recent_first_s.get(fs[0], []) if fs else []
    base = sum(recent) / len(recent) if recent else FIRST_S_DEFAULT
    if not fs or _engine_path != fs[0]:
        base += sum(_loads[-3:]) / len(_loads[-3:]) if _loads else LOAD_S
    if _lock.locked():                           # another answer is still being written
        base += base
    return max(2, int(round(base)))


def model_label():
    fs = model_files()
    return os.path.basename(fs[0]) if fs else None


def _engine_for(path, cache_dir):
    global _engine, _engine_path, _load_error
    if _engine is not None and _engine_path == path:
        return _engine
    release()
    import litert_lm as L
    try:
        L.set_min_log_severity(L.LogSeverity.ERROR)
    except Exception:
        pass
    os.makedirs(cache_dir, exist_ok=True)
    t0 = time.time()
    e = L.Engine(path, backend=L.Backend.CPU(thread_count=CPU_THREADS), max_num_tokens=MAX_TOKENS, cache_dir=cache_dir)
    _engine, _engine_path, _load_error = e, path, None
    _loads.append(time.time() - t0)                  # kept out of the answer-time average (eta_s adds LOAD_S itself)
    print('[local_llm] loaded %s in %.1fs (CPU, %d threads)' % (os.path.basename(path), time.time() - t0, CPU_THREADS), flush=True)
    return e


def release():
    global _engine, _engine_path
    if _engine is not None:
        try:
            _engine.close()
        except Exception:
            pass
    _engine, _engine_path = None, None


def prewarm(cache_dir):
    """Load the first model in the background so the first question doesn't wait for it."""
    def run():
        global _load_error
        fs = model_files()
        if not fs:
            return
        with _lock:
            try:
                _engine_for(fs[0], cache_dir)
            except Exception as ex:
                _load_error = str(ex)
                print('[local_llm] prewarm failed: %s' % ex, flush=True)
    threading.Thread(target=run, daemon=True, name='sero-local-prewarm').start()


# ---- prompt + output shaping (LocalPrompt) ----

def fmt(file_name, system, user):
    n = file_name.lower()
    if 'gemma' in n:
        return '<start_of_turn>user\n%s\n\n%s<end_of_turn>\n<start_of_turn>model\n' % (system, user)
    if 'phi' in n:
        return '<|system|>\n%s<|end|>\n<|user|>\n%s<|end|>\n<|assistant|>\n' % (system, user)
    return '<|im_start|>system\n%s<|im_end|>\n<|im_start|>user\n%s<|im_end|>\n<|im_start|>assistant\n' % (system, user)


def question(text):
    return _MARKER.sub('', text.split('\n(already said today')[0].split('\n(VISUAL QUESTION')[0]).strip()[:600]


def system_prompt(name, refs_text=None, facts=None):
    s = ('You are %s, a warm, practical life coach speaking through smart glasses. '
         'Answer the user\'s question directly in 1 to 3 short spoken sentences (under 60 words). '
         'Start with the answer itself. No lists, no markdown, no emojis. If you are not sure, say so briefly. '
         'Like a mentor in a live conversation, end with one short, friendly question about their situation or next step '
         '(skip it if they are saying goodbye). '
         'For health or mental-health topics explain in plain words, never diagnose, and suggest a doctor when it matters. '
         'If someone may be in danger, tell them to call local emergency services now.') % (name or 'Sero')
    if facts:
        s += ('\n\nExact result from the calculator (say this number as the answer, do not recompute it; '
              'one short sentence is enough):\n' + facts)
    if refs_text:
        s += ('\n\nReference passages from the user\'s book (use them if they answer the question; do not read page numbers '
              'aloud):\n' + refs_text)
    return s


def user_prompt(q, history):
    """The last few turns as plain context (the small model has a short memory)."""
    lines = []
    for h in list(history or [])[-4:]:             # the server's session history is a deque (no slicing)
        c = h.get('content')
        if not isinstance(c, str):
            continue
        who = 'User' if h.get('role') == 'user' else 'You'
        c = re.sub(r'\s*\[(HUD|exercise|sources|safety):.*$', '', _LABEL.sub('', c))   # brain.history_line decorations
        lines.append('%s: %s' % (who, c[:200]))
    recent = '\n'.join(lines)
    return q if not recent.strip() else 'Earlier:\n%s\n\nNow the user asks: %s' % (recent, q)


def is_refusal(speak):
    return bool(_REFUSAL.search(speak.strip()[:160]))


_PREAMBLE = re.compile(r"^(?:(?:okay|ok|sure|alright|great|certainly)[,!.]?\s*)?(?:here(?:'s| is) (?:the |my |a )?(?:answer|response|reply)|(?:my |the )?answer(?: is)?)\s*[:\-—]\s*", re.I)


def clean(s):
    for st in STOPS:
        s = s.split(st)[0]
    s = re.sub(r'<\|?[a-z_]+\|?>', '', s)
    s = re.sub(r'[*#`_]+', '', s)
    s = _LABEL.sub('', s)
    s = re.sub(r'\s*\[(HUD|exercise|sources|safety):[^\]]*\]?', '', s)
    s = _PREAMBLE.sub('', s.lstrip())   # "Okay, here's the answer:" sounds robotic when spoken
    return re.sub(r'\s+', ' ', s).lstrip()


def finish(s):
    t = clean(s).strip()
    if not t:
        return "Sorry, I didn't catch that. Could you ask again?"
    allp = [p for p in re.split(r'(?<=[.!?])\s+', t) if p.strip()]
    parts = allp[:3]
    q = next((p for p in allp[3:] if p.rstrip().endswith('?')), None)   # keep the follow-up question that carries the conversation on
    if q and not any(p.rstrip().endswith('?') for p in parts):
        parts = parts[:2] + [q] if len(' '.join(parts + [q])) > 400 else parts + [q]
    while len(parts) > 1 and len(' '.join(parts)) > 400:
        parts.pop(-2 if parts[-1].rstrip().endswith('?') and len(parts) > 2 else -1)
    out = ' '.join(parts)
    if len(out) > 400:
        out = out[:400].rsplit(' ', 1)[0].rstrip(',;:') + '...'
    return out


def _done_early(raw):
    """Stop once the model has finished its turn, rambles into blank lines, or has written more than we will keep."""
    if any(st in raw for st in STOPS):
        return True
    body = raw.strip()
    if body and re.search(r'\S\s*\n\s*\n\s*\n', raw):
        return True
    return len([p for p in re.split(r'(?<=[.!?])\s+', clean(raw)) if p.strip()]) > 3


def _generate(path, prompt, cache_dir, on_partial=None):
    import litert_lm as L
    e = _engine_for(path, cache_dir)
    sess = e.create_session(apply_prompt_template=False, max_output_tokens=MAX_OUTPUT_TOKENS,
                            sampler_config=L.SamplerConfig(top_k=40, top_p=0.9, temperature=0.6))
    try:
        sess.run_prefill([prompt])
        out, t0 = '', time.time()
        for r in sess.run_decode_async():
            if r.texts and r.texts[0]:
                out += r.texts[0]
                if _done_early(out) or time.time() - t0 > TIMEOUT_S:
                    try:
                        sess.cancel_process()
                    except Exception:
                        pass
                    break
                if on_partial:
                    on_partial(out)
        return out
    finally:
        try:
            sess.close()
        except Exception:
            pass


def answer(text, name, history, cache_dir, refs_text=None, on_status=None, on_partial=None, facts=None, prefer=None):
    """One spoken answer from the model chain (prefer: 'qwen' / 'gemma' first). Returns (speak, model_file_name).
    Raises when every model failed to load."""
    q = question(text)
    sysp = system_prompt(name, refs_text, facts)
    usr = user_prompt(q, history)
    files = model_files(prefer)
    last_err, refusal = None, None
    t_ask = time.time()
    first = [None]
    loads_before = len(_loads)

    def note_first():
        if first[0] is None:
            first[0] = time.time() - t_ask - sum(_loads[loads_before:])
            r = _recent_first_s.setdefault(files[0], [])
            r.append(first[0])
            del r[:-5]
    with _lock:                                      # one generation at a time (the CPU is the bottleneck anyway)
        t_ask = time.time()                          # the wait for a busy CPU isn't part of this answer's own time
        for i, f in enumerate(files):
            base = os.path.basename(f)
            is_last = i == len(files) - 1
            if on_status:
                on_status('waking the on-device brain' if _engine_path != f else 'thinking (on device)')
            # a model that may still hand over to the next one only streams once its opening clearly isn't a refusal
            def partial(raw, _last=is_last):
                c = clean(raw)
                if on_partial and (_last or (len(c) > 60 and not is_refusal(c))):
                    note_first()
                    on_partial(c)
            try:
                raw = _generate(f, fmt(base, sysp, usr), cache_dir, partial)
            except Exception as ex:
                print('[local_llm] %s failed: %s' % (base, ex), flush=True)
                last_err = ex
                continue
            speak = finish(raw)
            if not is_last and is_refusal(speak):
                print('[local_llm] %s declined, asking %s' % (base, os.path.basename(files[i + 1])), flush=True)
                refusal = refusal or speak
                if on_status:
                    on_status('asking the second on-device brain')
                continue
            note_first()                             # a short answer that never streamed: the first words are now
            return speak, base
    if refusal:
        return refusal, None
    raise RuntimeError('on-device brain: %s' % (last_err or 'no model found'))
