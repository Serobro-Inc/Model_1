"""Sero Coach simulator - sensor fusion and derived states (DESIGN.md section 4).

Derived states are computed here (on "device"), never by the model:
  stressed    HR > baseline_bpm + 15 AND RMSSD < 70% of baseline_rmssd, OR fnirs.stress > 0.7 sustained 60 s
  overloaded  fnirs.load > 0.8 sustained 90 s
  fatigued    pupil < 85% of baseline pupil with low load (< 0.35) sustained 60 s, OR late night (23:00-05:00) and still
  focused     long fixations (fix_ms >= 800) + stable mid load (0.35..0.85, spread < 0.15 over 60 s) + not moving fast
  active      walking / running (or cadence > 60)
  idle        still, low load (< 0.3), short fixations, nothing else true
Flags (not states): driving (motion.state == driving or speed_kmh > 20), conversation (ctx.conversation / sensors.conversation,
  or perception: audio.speaking == other + a face in view near the gaze).
Perception (section 9): derived.mood fuses the USER's voice prosody + HR/HRV + fNIRS; derived.perception lists visual hazards
and safety sounds; sanitize_perception() enforces the emotion-recognition guardrails server-side.
Baselines are per user, rolling medians over the most recent resting samples, persisted to sim/data/baselines.json.
"""
import json, os, statistics, threading, time
from collections import deque

DEFAULT_BASE = {'bpm': 70.0, 'rmssd_ms': 40.0, 'pupil_mm': 3.6}
MIN_SAMPLES = 20          # resting samples needed before a learned baseline replaces the default
MAX_BASE_SAMPLES = 400    # rolling window for the median
WINDOW_S = 180            # recent samples kept for the sustained-condition checks


def _num(v, default=None):
    try:
        f = float(v)
        return f if f == f else default   # NaN guard
    except (TypeError, ValueError):
        return default


def _hhmm_hour(s):
    try:
        return int(str(s).split(':')[0])
    except (ValueError, IndexError):
        return None


class Fusion:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.base = {}        # user -> {'bpm': [..], 'rmssd_ms': [..], 'pupil_mm': [..]}
        self.recent = {}      # user -> deque of (t, sample dict)
        self._dirty = 0
        self._last_save = 0.0
        try:
            with open(path, encoding='utf-8') as fh:
                raw = json.load(fh)
            for u, d in (raw or {}).items():
                self.base[u] = {k: list(d.get('samples', {}).get(k, []))[-MAX_BASE_SAMPLES:] for k in DEFAULT_BASE}
        except (OSError, ValueError, AttributeError):
            pass

    # ------------------------------------------------------------ baselines
    def baseline(self, user):
        b = self.base.get(user) or {}
        out = {}
        for k, dv in DEFAULT_BASE.items():
            s = b.get(k) or []
            out[k] = round(statistics.median(s), 1) if len(s) >= MIN_SAMPLES else dv
            out[k + '_n'] = len(s)
        out['learned'] = all(len(b.get(k) or []) >= MIN_SAMPLES for k in DEFAULT_BASE)
        return out

    def save(self, force=False):
        with self.lock:
            if not force and (not self._dirty or time.time() - self._last_save < 20):
                return
            data = {}
            for u, b in self.base.items():
                data[u] = {'samples': {k: v[-MAX_BASE_SAMPLES:] for k, v in b.items()},
                           'median': {k: (round(statistics.median(v), 2) if v else None) for k, v in b.items()},
                           'updated': time.strftime('%Y-%m-%dT%H:%M:%S')}
            self._dirty = 0
            self._last_save = time.time()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + '.part'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh)
        os.replace(tmp, self.path)

    def reset(self, user=None):
        with self.lock:
            if user:
                self.base.pop(user, None); self.recent.pop(user, None)
            else:
                self.base.clear(); self.recent.clear()
            self._dirty += 1
        self.save(force=True)

    # ------------------------------------------------------------ ingest + derive
    def update(self, user, sensors):
        """Add one sensor snapshot for `user` and return the derived state dict."""
        sensors = _dict_sections(sensors)
        user = str(user or 'default')[:64]
        t = _num(sensors.get('t'), None) or time.time()
        heart, fn, mo = sensors.get('heart') or {}, sensors.get('fnirs') or {}, sensors.get('motion') or {}
        gz, ctx = sensors.get('gaze') or {}, sensors.get('ctx') or {}
        s = {'bpm': _num(heart.get('bpm')), 'rmssd': _num(heart.get('rmssd_ms')),
             'load': _num(fn.get('load')), 'stress': _num(fn.get('stress')),
             'fq': str(fn.get('quality') or 'good').lower(),
             'pupil': _num(gz.get('pupil_mm')), 'fix': _num(gz.get('fix_ms')),
             'state': str(mo.get('state') or '').lower(), 'cadence': _num(mo.get('cadence')),
             'speed': _num(mo.get('speed_kmh'))}
        with self.lock:
            dq = self.recent.setdefault(user, deque())
            if dq and t < dq[-1][0]:      # clock went backwards (new synthetic run) -> start a fresh window
                dq.clear()
            dq.append((t, s))
            while dq and t - dq[0][0] > WINDOW_S:
                dq.popleft()
            resting = s['state'] in ('still', 'idle', 'sitting', 'standing', '') and (s['cadence'] or 0) < 30
            if resting:
                b = self.base.setdefault(user, {k: [] for k in DEFAULT_BASE})
                for key, val in (('bpm', s['bpm']), ('rmssd_ms', s['rmssd']), ('pupil_mm', s['pupil'])):
                    if val is not None and val > 0:
                        lst = b.setdefault(key, []); lst.append(round(val, 2))
                        if len(lst) > MAX_BASE_SAMPLES:
                            del lst[:len(lst) - MAX_BASE_SAMPLES]
                self._dirty += 1
            window = list(dq)
        base = self.baseline(user)
        out = self._derive(window, s, t, base, sensors, ctx)
        try:
            self.save()
        except OSError:
            pass
        return out

    @staticmethod
    def _sustained(window, t, secs, pred):
        """True when pred(sample) held for every sample of the last `secs` seconds and the data spans >= secs."""
        if not window or t - window[0][0] < secs - 1:     # not enough history to prove "sustained"
            return False
        span = [x for x in window if t - x[0] <= secs + 0.5]
        return bool(span) and all(pred(x[1]) for x in span)

    def _derive(self, window, s, t, base, sensors, ctx):
        states, why = [], {}
        good_fn = s['fq'] not in ('bad', 'poor', 'none', 'off')
        # stressed
        hr_stress = (s['bpm'] is not None and s['rmssd'] is not None and
                     s['bpm'] > base['bpm'] + 15 and s['rmssd'] < 0.7 * base['rmssd_ms'])
        fn_stress = good_fn and self._sustained(window, t, 60, lambda x: (x['stress'] or 0) > 0.7)
        moving_hard = s['state'] in ('running',) or (s['cadence'] or 0) > 140
        if hr_stress and moving_hard:
            hr_stress = False      # exercise raises HR / lowers HRV - that's not stress
        if hr_stress or fn_stress:
            states.append('stressed')
            why['stressed'] = 'heart rate up and HRV down vs your baseline' if hr_stress else 'fNIRS stress index high for 60 s'
        # overloaded
        if good_fn and self._sustained(window, t, 90, lambda x: (x['load'] or 0) > 0.8):
            states.append('overloaded'); why['overloaded'] = 'cognitive load > 0.8 for 90 s'
        # fatigued
        hour = _hhmm_hour(ctx.get('local_time'))
        low_pupil = self._sustained(window, t, 60, lambda x: x['pupil'] is not None and x['pupil'] < 0.85 * base['pupil_mm']
                                    and (x['load'] if x['load'] is not None else 0) < 0.35)
        late = hour is not None and (hour >= 23 or hour < 5) and s['state'] in ('still', '')
        if low_pupil or late:
            states.append('fatigued'); why['fatigued'] = 'small pupils with low load for 60 s' if low_pupil else 'late at night'
        # focused
        loads = [x[1]['load'] for x in window if t - x[0] <= 60 and x[1]['load'] is not None]
        stable = len(loads) >= 2 and (max(loads) - min(loads)) < 0.15
        if ((s['fix'] or 0) >= 800 and s['load'] is not None and 0.35 <= s['load'] <= 0.85
                and (stable or len(loads) == 1) and s['state'] not in ('running', 'driving')):
            states.append('focused'); why['focused'] = 'long fixations with stable load'
        # active
        if s['state'] in ('walking', 'running', 'cycling') or (s['cadence'] or 0) > 60:
            states.append('active')
        # idle
        if not states and s['state'] in ('still', '') and (s['load'] if s['load'] is not None else 0) < 0.3 and (s['fix'] or 0) < 600:
            states.append('idle')
        driving = s['state'] == 'driving' or (s['speed'] or 0) > 20
        vis, aud = sensors.get('vision') or {}, sensors.get('audio') or {}
        faces = vis.get('faces') if isinstance(vis.get('faces'), dict) else {}
        # section 6: speech from another voice + face in view + gaze on face -> the user is talking to someone
        perceived_conv = (str(aud.get('speaking') or '') == 'other' and (_num(faces.get('count'), 0) or 0) > 0
                          and bool(faces.get('near_gaze')))
        conv = bool(ctx.get('conversation') or sensors.get('conversation') or perceived_conv or
                    str((sensors.get('gaze') or {}).get('target') or '').lower() == 'face' and ctx.get('other_voice'))
        primary = next((p for p in ('stressed', 'overloaded', 'fatigued', 'focused', 'active', 'idle') if p in states), 'neutral')
        return {'states': states, 'primary': primary, 'why': why,
                'mood': mood(sensors, base, states),
                'perception': perception_summary(sensors),
                'flags': {'driving': driving, 'conversation': conv},
                'baseline': base,
                'vitals': {'bpm': s['bpm'], 'rmssd_ms': s['rmssd'], 'load': s['load'], 'stress': s['stress'],
                           'motion': s['state'] or None, 'speed_kmh': s['speed']},
                'window_s': round(t - window[0][0], 1) if window else 0}


# ------------------------------------------------------------------ on-device perception (DESIGN.md section 9)
VEHICLE_SOUNDS = ('vehicle horn', 'car horn', 'honking', 'toot', 'air horn', 'truck horn')
SIREN_SOUNDS = ('siren', 'civil defense siren', 'police car', 'ambulance', 'fire engine', 'fire truck', 'emergency vehicle')
ALARM_SOUNDS = ('smoke detector', 'smoke alarm', 'fire alarm', 'car alarm', 'alarm', 'buzzer')
OTHER_SAFETY_SOUNDS = ('shatter', 'screaming', 'explosion', 'gunshot', 'baby cry', 'crying, sobbing')
SOUND_MIN_SCORE = 0.3
SOCIAL_BLOCKED_PLACES = ('work', 'office', 'workplace', 'school', 'classroom', 'college', 'university', 'campus')


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def mood(sensors, base=None, states=()):
    """Fuse the USER's own voice prosody + heart (HR/HRV vs baseline) + fNIRS into derived mood
    {label, arousal 0..1, valence -1..1, confidence 0..0.9, sources}. None when no source is present.
    Never uses other people's faces or voices."""
    sensors = sensors or {}
    base = base or DEFAULT_BASE
    ar_parts, va_parts, srcs = [], [], []
    uv = (sensors.get('audio') or {}).get('user_voice')
    uv = uv if isinstance(uv, dict) else None
    if uv and _num(uv.get('arousal')) is not None:
        vconf = _clamp(_num(uv.get('confidence'), 0.6), 0.1, 1.0)
        ar_parts.append((_clamp(_num(uv['arousal']), 0.0, 1.0), 0.45 * vconf))
        if _num(uv.get('valence')) is not None:
            va_parts.append((_clamp(_num(uv['valence']), -1.0, 1.0), 0.65 * vconf))
        srcs.append('voice')
    h = sensors.get('heart') or {}
    bpm, rmssd = _num(h.get('bpm')), _num(h.get('rmssd_ms'))
    moving_hard = str((sensors.get('motion') or {}).get('state') or '').lower() in ('running', 'cycling')
    if bpm and bpm > 0:
        hw = 0.12 if moving_hard else 0.3          # exercise raises HR without meaning arousal/stress
        ar_parts.append((_clamp(0.5 + (bpm - (base.get('bpm') or 70.0)) / 40.0, 0.0, 1.0), hw))
        if rmssd and rmssd > 0:
            ratio = rmssd / max(base.get('rmssd_ms') or 40.0, 1.0)
            ar_parts.append((_clamp(0.5 + (1.0 - ratio) * 0.8, 0.0, 1.0), hw * 0.7))
        srcs.append('heart')
    fn = sensors.get('fnirs') or {}
    if fn and str(fn.get('quality') or 'good').lower() not in ('bad', 'poor', 'none', 'off'):
        st, asym = _num(fn.get('stress')), _num(fn.get('asym'))
        if st is not None:
            ar_parts.append((_clamp(st, 0.0, 1.0), 0.35))
        if asym is not None:
            va_parts.append((_clamp(asym, -1.0, 1.0), 0.3))
        if st is not None or asym is not None:
            srcs.append('fnirs')
    if not ar_parts and not va_parts:
        return None
    arousal = sum(v * w for v, w in ar_parts) / sum(w for _, w in ar_parts) if ar_parts else 0.5
    valence = sum(v * w for v, w in va_parts) / sum(w for _, w in va_parts) if va_parts else 0.0
    vlabel = str((uv or {}).get('label') or '')
    if arousal >= 0.62:
        label = 'angry' if (valence < -0.45 and vlabel == 'angry') else 'tense' if valence < 0.15 else 'happy'
    elif arousal <= 0.32:
        label = 'sad' if valence < -0.25 else 'tired' if (vlabel == 'tired' or 'fatigued' in (states or ())) else 'calm'
    else:
        label = 'happy' if valence > 0.3 else 'sad' if valence < -0.35 else 'calm'
    conf = 0.1 + 0.3 * ('voice' in srcs) + 0.25 * ('heart' in srcs) + 0.25 * ('fnirs' in srcs)
    if len(srcs) == 1:
        conf *= 0.8
    return {'label': label, 'arousal': round(arousal, 2), 'valence': round(valence, 2),
            'confidence': round(_clamp(conf, 0.0, 0.9), 2), 'sources': srcs}


def _sound_events(sensors):
    out = []
    for e in ((sensors or {}).get('audio') or {}).get('events') or []:
        if isinstance(e, dict):
            lab, sc = str(e.get('label') or '').strip(), _num(e.get('score'), 0) or 0
            if lab and sc >= SOUND_MIN_SCORE:
                out.append((lab, sc))
    return out


def perception_summary(sensors):
    """Safety-relevant perception facts: visual hazards + safety sound events (kind = siren|horn|alarm|other)."""
    vis = (sensors or {}).get('vision') or {}
    hazards = [str(h) for h in (vis.get('hazards') or []) if isinstance(h, str)][:6]
    sounds = []
    for lab, sc in _sound_events(sensors):
        low = lab.lower()
        kind = ('siren' if any(k in low for k in SIREN_SOUNDS) else 'horn' if any(k in low for k in VEHICLE_SOUNDS)
                else 'alarm' if any(k in low for k in ALARM_SOUNDS) else 'other' if any(k in low for k in OTHER_SAFETY_SOUNDS)
                else None)
        if kind:
            sounds.append({'kind': kind, 'label': lab, 'score': round(sc, 2)})
    return {'hazards': hazards, 'safety_sounds': sounds}


def safety_hint(sensors, derived=None):
    """Perception -> SafetyMonitor hint: None or (level, reason). Never 'urgent' on its own (cues can be wrong)."""
    p = (derived or {}).get('perception') or perception_summary(sensors)
    mo = str(((sensors or {}).get('motion') or {}).get('state') or '').lower()
    moving = mo in ('walking', 'running', 'cycling')
    hz = set(p.get('hazards') or [])
    kinds = {}
    for x in p.get('safety_sounds') or []:
        kinds.setdefault(x['kind'], x)
    if 'vehicle_close' in hz:
        return 'caution', 'vehicle very close in view%s - check before moving' % (' while walking' if moving else '')
    if 'horn' in kinds:
        return 'caution', 'car horn heard (%s) - look around for traffic' % kinds['horn']['label']
    if 'alarm' in kinds:
        return 'caution', 'alarm sound heard (%s) - check for smoke or fire' % kinds['alarm']['label']
    if 'siren' in kinds:
        return ('caution' if moving or mo == 'driving' else 'info'), 'siren heard - emergency vehicle nearby, keep clear'
    if 'other' in kinds:
        return 'info', 'notable sound heard (%s)' % kinds['other']['label']
    if hz:
        return 'info', 'perception hazard: %s' % ', '.join(sorted(hz))
    return None


def social_allowed(sensors):
    """Social cue assistant context gate: auto-off in work/school contexts (EU AI Act Art. 5(1)(f))."""
    place = str(((sensors or {}).get('ctx') or {}).get('place') or '').lower()
    return not any(w in place for w in SOCIAL_BLOCKED_PLACES)


SENSOR_SECTIONS = ('heart', 'fnirs', 'motion', 'gaze', 'ctx', 'vision', 'audio')


def _dict_sections(sensors):
    """Sensors with every known section a dict: a malformed snapshot ({"heart": 72}, {"ctx": "x"}) drops that section
    instead of raising AttributeError in fusion / safety / the prompt and killing the whole turn."""
    if not isinstance(sensors, dict):
        return {}
    return {k: v for k, v in sensors.items() if k not in SENSOR_SECTIONS or isinstance(v, dict)}


def sanitize_perception(sensors):
    """Defence in depth on the server (section 9 guardrails) before anything reaches the model:
    - vision.faces keeps only count / near_gaze, plus expr when vision.social_cues is true and the context allows it.
    - audio.other_voice only when audio.other_voice_opt_in is true and the context allows it.
    - face boxes, landmarks, embeddings, identities are never forwarded; OCR text max 200 chars."""
    if not isinstance(sensors, dict):
        return sensors
    out = _dict_sections(sensors)
    allowed = social_allowed(out)
    vis = out.get('vision')
    if isinstance(vis, dict):
        vis = dict(vis)
        f = vis.get('faces')
        if isinstance(f, dict):
            keep = {k: f[k] for k in ('count', 'near_gaze') if k in f}
            e = f.get('expr')
            if vis.get('social_cues') is True and allowed and isinstance(e, dict):
                keep['expr'] = {k: e[k] for k in ('label', 'score', 'text') if k in e}
            vis['faces'] = keep
        elif 'faces' in vis:
            vis.pop('faces')
        for k in ('face_boxes', 'landmarks', 'embedding', 'embeddings', 'identity', 'identities', 'names'):
            vis.pop(k, None)
        if isinstance(vis.get('text'), str):
            vis['text'] = vis['text'][:200]
        out['vision'] = vis
    aud = out.get('audio')
    if isinstance(aud, dict):
        aud = dict(aud)
        if not (aud.get('other_voice_opt_in') is True and allowed):
            aud.pop('other_voice', None)
        for k in ('speaker_id', 'identity', 'embedding', 'raw', 'samples'):
            aud.pop(k, None)
        out['audio'] = aud
    return out


def describe(derived):
    """One-line human/model readable summary of the derived state."""
    if not derived:
        return 'unknown (no sensor data)'
    st = derived.get('states') or []
    parts = ['states: ' + (', '.join(st) if st else 'neutral')]
    for k, v in (derived.get('why') or {}).items():
        parts.append('%s because %s' % (k, v))
    f = derived.get('flags') or {}
    if f.get('driving'):
        parts.append('DRIVING: audio safety-only, no visuals')
    if f.get('conversation'):
        parts.append('user is in a conversation with someone')
    m = derived.get('mood')
    if m:
        parts.append('mood seems %s (arousal %s, valence %s, confidence %s, from %s)' % (
            m['label'], m['arousal'], m['valence'], m['confidence'], '+'.join(m.get('sources') or [])))
    p = derived.get('perception') or {}
    if p.get('hazards'):
        parts.append('visual hazards: ' + ', '.join(p['hazards']))
    if p.get('safety_sounds'):
        parts.append('safety sounds: ' + ', '.join(x['label'] for x in p['safety_sounds']))
    b = derived.get('baseline') or {}
    parts.append('baseline bpm %s, rmssd %s ms, pupil %s mm (%s)' % (
        b.get('bpm'), b.get('rmssd_ms'), b.get('pupil_mm'), 'learned' if b.get('learned') else 'default, still learning'))
    return '; '.join(parts)
