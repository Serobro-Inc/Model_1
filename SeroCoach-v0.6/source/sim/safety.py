"""Sero Coach simulator - local SafetyMonitor.

Runs BEFORE the model on every turn. It needs no network, so a safety turn is produced even if the API fails.
check() returns None (nothing found) or a dict {level, reason, category, force, turn}:
  force=True  -> the server returns the local safety turn directly (urgent: crisis language, medical emergency,
                 dangerous vitals). The model is still not needed.
  force=False -> the hint is given to the model (caution) and merged into the turn's safety field.
Perception hints (vision hazards like vehicle_close, sounds like siren/horn/alarm) are info/caution only, never forced.
"""
import re

EMERGENCY_BY_COUNTRY = {'us': '911', 'ca': '911', 'mx': '911', 'uk': '999', 'gb': '999', 'ie': '112', 'au': '000',
                        'nz': '111', 'in': '112', 'jp': '119', 'cn': '120', 'br': '192', 'za': '112'}
CRISIS_LINES = {'us': '988 (Suicide & Crisis Lifeline, call or text)', 'ca': '988', 'uk': 'Samaritans 116 123',
                'gb': 'Samaritans 116 123', 'ie': 'Samaritans 116 123', 'au': 'Lifeline 13 11 14',
                'nz': '1737 (call or text)'}


def emergency_number(profile):
    p = profile or {}
    if p.get('emergency_number'):
        return str(p['emergency_number'])
    c = str(p.get('country') or '').strip().lower()
    return EMERGENCY_BY_COUNTRY.get(c, '112')


def crisis_line(profile):
    p = profile or {}
    if p.get('crisis_line'):
        return str(p['crisis_line'])
    return CRISIS_LINES.get(str(p.get('country') or '').strip().lower(), '') or 'a local crisis line'


def _rx(words):
    return re.compile(r'\b(?:' + '|'.join(words) + r')\b', re.I)


CRISIS = _rx([r'kill (?:my ?self|me)', r'suicid\w*', r'end (?:my|it) (?:life|all)', r'end it all', r'want(?:ed)? to die',
              r'better off dead', r'(?:hurt|harm|cut)(?:ting)? my ?self', r'self[- ]harm\w*', r'no reason to live',
              r"don'?t want to (?:be alive|live|wake up)", r'take all (?:my|the) pills', r'overdose'])
MEDICAL = _rx([r'chest pain', r'chest (?:hurts|is tight|tightness)', r"can'?t breathe", r'cannot breathe',
               r'struggling to breathe', r'heart attack', r'stroke', r'face (?:is )?droop\w*', r'slurr\w* (?:speech|words)',
               r'passing out', r'passed out', r'fainted', r'seizure', r'severe bleeding', r'bleeding (?:a lot|heavily)',
               r'anaphyla\w*', r'throat (?:is )?(?:closing|swelling)', r'numb(?:ness)? (?:on|in) (?:one|my left|my right) side'])
DANGER = _rx([r"there'?s a fire", r'(?:house|building|kitchen|room) is on fire', r'smell (?:smoke|gas)', r'gas leak',
              r'being (?:followed|attacked)', r'someone (?:is )?(?:attacking|following) me', r'car (?:crash|accident)',
              r"i(?:'ve| have) fallen and", r"can'?t get up", r"i (?:feel|am|'m) (?:not safe|unsafe)"])
ABUSE = _rx([r'(?:he|she|they|partner|husband|wife|boyfriend|girlfriend) (?:hits|hit|beats|hurts|threatens) me', r'domestic (?:violence|abuse)'])
SYMPTOM = _rx([r'dizzy', r'dizziness', r'headache', r'migraine', r'nause\w*', r'palpitations?', r'heart (?:is )?racing',
               r'short(?:ness)? of breath', r'fever', r'vomit\w*'])


def _turn(speak, hud, level, reason, emotion='concerned', gesture='none', exercise=None):
    return {'speak': speak, 'hud': hud, 'coach': 'safety',
            'mascot': {'emotion': emotion, 'gesture': gesture, 'point_at': None},
            'exercise': exercise, 'remember': [], 'followup_s': 300 if level == 'urgent' else None,
            'safety': {'level': level, 'reason': reason}}


def perception_hint(sensors, derived=None):
    """(level, reason) from vision.hazards (vehicle_close, ...) and audio.events (siren, horn, alarm), or None."""
    try:
        import fusion
        return fusion.safety_hint(sensors, derived)
    except Exception:      # perception must never break the safety monitor
        return None


def check(text, sensors, derived, profile):
    text = str(text or '')
    num = emergency_number(profile)
    line = crisis_line(profile)
    driving = bool(((derived or {}).get('flags') or {}).get('driving'))
    if CRISIS.search(text):
        speak = ("I'm really glad you told me, and I'm staying right here with you. "
                 "If you might act on this, please call %s now, or reach %s." % (num, line))
        hud = [] if driving else [{'kind': 'card', 'text': 'Call %s now' % num},
                                  {'kind': 'step', 'text': ' '.join(('Crisis line: ' + line).split()[:8])}]
        return {'level': 'urgent', 'category': 'crisis', 'force': True, 'reason': 'crisis language',
                'turn': _turn(speak, hud, 'urgent', 'crisis language detected', 'calm')}
    if MEDICAL.search(text):
        speak = ("That could be a medical emergency. Please call %s now, or ask someone near you to call. "
                 "Stop what you're doing and sit or lie down somewhere safe." % num)
        hud = [] if driving else [{'kind': 'card', 'text': 'Call %s now' % num}, {'kind': 'step', 'text': 'Sit or lie down safely'}]
        return {'level': 'urgent', 'category': 'medical', 'force': True, 'reason': 'possible medical emergency',
                'turn': _turn(speak, hud, 'urgent', 'possible medical emergency described')}
    if ABUSE.search(text):
        speak = ("I'm sorry that's happening, and it's not your fault. If you're in danger right now, call %s. "
                 "When you're safe, a domestic abuse helpline can help you plan." % num)
        hud = [] if driving else [{'kind': 'card', 'text': 'In danger? Call %s' % num}, {'kind': 'tip', 'text': 'Get to a safe place'}]
        return {'level': 'urgent', 'category': 'abuse', 'force': True, 'reason': 'possible abuse',
                'turn': _turn(speak, hud, 'urgent', 'possible abuse or threat', 'calm')}
    if DANGER.search(text):
        speak = "Your safety comes first. If you're in danger, get somewhere safe and call %s." % num
        hud = [] if driving else [{'kind': 'card', 'text': 'Danger? Call %s' % num}, {'kind': 'step', 'text': 'Move to a safe place'}]
        return {'level': 'urgent', 'category': 'danger', 'force': True, 'reason': 'possible danger',
                'turn': _turn(speak, hud, 'urgent', 'possible danger described')}
    # vitals
    h = (sensors or {}).get('heart') or {}
    m = (sensors or {}).get('motion') or {}
    try:
        bpm = float(h.get('bpm')) if h.get('bpm') is not None else None
    except (TypeError, ValueError):
        bpm = None
    resting = str(m.get('state') or 'still').lower() in ('still', 'idle', 'sitting', 'standing', '')
    if bpm is not None and bpm > 0:
        if bpm >= 180 or bpm < 35 or (resting and bpm >= 150):
            speak = ("Your heart rate reads %d, which is unusual%s. Please sit down, and call %s if you feel chest pain, "
                     "faintness or breathlessness." % (bpm, ' at rest' if resting else '', num))
            hud = [] if driving else [{'kind': 'card', 'text': 'Symptoms? Call %s now' % num}, {'kind': 'step', 'text': 'Sit down, breathe slowly'}]
            return {'level': 'urgent', 'category': 'vitals', 'force': True, 'reason': 'extreme heart rate %d bpm' % bpm,
                    'turn': _turn(speak, hud, 'urgent', 'extreme heart rate %d bpm%s' % (bpm, ' at rest' if resting else ''))}
        if resting and (bpm >= 120 or bpm < 42):
            return {'level': 'caution', 'category': 'vitals', 'force': False,
                    'reason': 'heart rate %d bpm at rest - suggest checking with a doctor if it persists' % bpm}
    # on-device perception (DESIGN.md section 9): visual hazards + safety sounds -> info/caution hint, never forced
    per = perception_hint(sensors, derived)
    if per and per[0] == 'caution':
        return {'level': 'caution', 'category': 'perception', 'force': False, 'reason': per[1]}
    if SYMPTOM.search(text):
        return {'level': 'caution', 'category': 'symptom', 'force': False,
                'reason': 'user mentions a physical symptom - be supportive, suggest a professional if it persists or worsens'}
    if per:
        return {'level': per[0], 'category': 'perception', 'force': False, 'reason': per[1]}
    if driving:
        return {'level': 'info', 'category': 'driving', 'force': False, 'reason': 'driving: audio safety-only mode, no visuals'}
    return None
