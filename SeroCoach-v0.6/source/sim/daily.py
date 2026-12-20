"""Sero Coach simulator - everyday assistant tools (v0.3 "daily life" features).

Client tools the coach model can call (definitions + prompt addendum live in shared/prompts/daily_tools.json so Android
mirrors them byte-for-byte):
  set_reminder(text, when)  set_timer(seconds, label?)  list_reminders()  cancel_reminder(id? | text?)
  add_note(text, list?)  get_notes(list?)  remove_note(text, list?)          (lists: shopping, todo, notes, any name)
  track_habit(name, done?)                                                   (streaks, no guilt)
  calc(expr)                    safe arithmetic parser (ast whitelist + Fraction, never eval)
  convert(value, from, to)      units, currency (live rates, open.er-api.com -> frankfurter), time zones
  get_weather(place?, day?)     wttr.in
  daily_briefing()              weather + top 3 headlines (Google News RSS) + today's reminders + habits + intention
  get_directions(destination, origin?, mode?)   geocode (Nominatim -> Photon) + OSRM road distance; walk/drive estimates
Storage: <data>/daily.json (reminders, lists, habits) - local only. Every tool validates its input (eagerly streamed
inputs are not validated by the API), returns SHORT JSON with a "summary" line, and has a deterministic offline fake
(mock=True) for the tests. The Scheduler thread moves due reminders to an outbox; the UI drains it via
POST /api/daily/poll and replays each as a device turn ("REMINDER <id>").
"""
import ast, datetime, json, math, operator, os, re, threading, time, urllib.parse, uuid
from fractions import Fraction
from zoneinfo import ZoneInfo, available_timezones

import websearch

UA_APP = 'SeroCoachSim/0.3 (personal smartglasses assistant simulator; contact: local user)'
MAX_REMINDERS = 50
MAX_LIST_ITEMS = 200
LATE_S = 15 * 60                       # a reminder delivered later than this is announced as "missed"


# ------------------------------------------------------------------ small helpers
def _clean(s, n=120):
    return re.sub(r'\s+', ' ', str(s or '')).strip()[:n]


def fmt_dur(sec):
    sec = int(round(abs(sec)))
    if sec < 60:
        return '%d s' % sec
    m = sec // 60
    if m < 60:
        s = sec % 60
        return '%d min' % m if m >= 10 or not s else '%d min %d s' % (m, s)
    h, m = divmod(m, 60)
    if h < 48:
        return '%d h %d min' % (h, m) if m else '%d h' % h
    return '%d days' % (h // 24)


def _num(v):
    if isinstance(v, bool):
        raise ValueError('not a number')
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            raise ValueError('not finite')
        return float(v)
    s = str(v or '').strip().replace(',', '')
    if not re.fullmatch(r'[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?', s, re.I):
        raise ValueError('not a number: %s' % str(v)[:40])
    return float(s)


def fmt_num(x, sig=6):
    """Human number: no float noise, thousands separators, up to `sig` significant digits (min 2 decimals kept if any)."""
    if x == 0:
        return '0'
    if abs(x) >= 1e15 or abs(x) < 1e-6:
        return '%.*g' % (sig, x)
    digits = max(0, sig - 1 - int(math.floor(math.log10(abs(x)))))
    s = '{:,.{}f}'.format(round(x, digits), digits)
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return s


# ------------------------------------------------------------------ time zones / local context
CITY_TZ = {
    'singapore': 'Asia/Singapore', 'london': 'Europe/London', 'dublin': 'Europe/Dublin', 'paris': 'Europe/Paris',
    'berlin': 'Europe/Berlin', 'madrid': 'Europe/Madrid', 'rome': 'Europe/Rome', 'amsterdam': 'Europe/Amsterdam',
    'zurich': 'Europe/Zurich', 'new york': 'America/New_York', 'nyc': 'America/New_York', 'boston': 'America/New_York',
    'washington': 'America/New_York', 'miami': 'America/New_York', 'chicago': 'America/Chicago', 'dallas': 'America/Chicago',
    'houston': 'America/Chicago', 'denver': 'America/Denver', 'los angeles': 'America/Los_Angeles', 'la': 'America/Los_Angeles',
    'san francisco': 'America/Los_Angeles', 'seattle': 'America/Los_Angeles', 'toronto': 'America/Toronto',
    'vancouver': 'America/Vancouver', 'mexico city': 'America/Mexico_City', 'sao paulo': 'America/Sao_Paulo',
    'tokyo': 'Asia/Tokyo', 'osaka': 'Asia/Tokyo', 'seoul': 'Asia/Seoul', 'beijing': 'Asia/Shanghai', 'shanghai': 'Asia/Shanghai',
    'hong kong': 'Asia/Hong_Kong', 'taipei': 'Asia/Taipei', 'bangkok': 'Asia/Bangkok', 'kuala lumpur': 'Asia/Kuala_Lumpur',
    'jakarta': 'Asia/Jakarta', 'manila': 'Asia/Manila', 'mumbai': 'Asia/Kolkata', 'delhi': 'Asia/Kolkata', 'new delhi': 'Asia/Kolkata',
    'bangalore': 'Asia/Kolkata', 'bengaluru': 'Asia/Kolkata', 'chennai': 'Asia/Kolkata', 'dubai': 'Asia/Dubai',
    'sydney': 'Australia/Sydney', 'melbourne': 'Australia/Melbourne', 'brisbane': 'Australia/Brisbane', 'perth': 'Australia/Perth',
    'auckland': 'Pacific/Auckland', 'johannesburg': 'Africa/Johannesburg', 'cairo': 'Africa/Cairo', 'istanbul': 'Europe/Istanbul',
    'moscow': 'Europe/Moscow', 'honolulu': 'Pacific/Honolulu',
}
ABBR_TZ = {'utc': 'UTC', 'gmt': 'UTC', 'z': 'UTC', 'bst': 'Europe/London', 'cet': 'Europe/Paris', 'cest': 'Europe/Paris',
           'est': 'America/New_York', 'edt': 'America/New_York', 'et': 'America/New_York', 'cst': 'America/Chicago',
           'cdt': 'America/Chicago', 'mst': 'America/Denver', 'pst': 'America/Los_Angeles', 'pdt': 'America/Los_Angeles',
           'pt': 'America/Los_Angeles', 'ist': 'Asia/Kolkata', 'sgt': 'Asia/Singapore', 'jst': 'Asia/Tokyo', 'kst': 'Asia/Seoul',
           'hkt': 'Asia/Hong_Kong', 'aest': 'Australia/Sydney', 'aedt': 'Australia/Sydney', 'nzst': 'Pacific/Auckland'}
COUNTRY_TZ = {'sg': 'Asia/Singapore', 'ie': 'Europe/Dublin', 'gb': 'Europe/London', 'uk': 'Europe/London', 'us': 'America/New_York',
              'ca': 'America/Toronto', 'au': 'Australia/Sydney', 'nz': 'Pacific/Auckland', 'in': 'Asia/Kolkata', 'jp': 'Asia/Tokyo',
              'kr': 'Asia/Seoul', 'cn': 'Asia/Shanghai', 'hk': 'Asia/Hong_Kong', 'my': 'Asia/Kuala_Lumpur', 'id': 'Asia/Jakarta',
              'ph': 'Asia/Manila', 'th': 'Asia/Bangkok', 'de': 'Europe/Berlin', 'fr': 'Europe/Paris', 'es': 'Europe/Madrid',
              'it': 'Europe/Rome', 'nl': 'Europe/Amsterdam', 'ch': 'Europe/Zurich', 'ae': 'Asia/Dubai', 'za': 'Africa/Johannesburg',
              'br': 'America/Sao_Paulo', 'mx': 'America/Mexico_City'}
_TZ_BY_CITY = None


def tz_for(name):
    """IANA zone for a city / abbreviation / IANA name / 'UTC+8', or None."""
    global _TZ_BY_CITY
    n = _clean(name, 60).lower().strip(' .,')
    if not n:
        return None
    n = re.sub(r'\b(time|timezone|time zone)\b', '', n).strip(' ,')
    m = re.fullmatch(r'(?:utc|gmt)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?', n)
    if m:
        off = int(m.group(2)) * 60 + int(m.group(3) or 0)
        return datetime.timezone(datetime.timedelta(minutes=off if m.group(1) == '+' else -off))
    if n in ABBR_TZ:
        return ZoneInfo(ABBR_TZ[n])
    key = n.split(',')[0].strip()
    if key in CITY_TZ:
        return ZoneInfo(CITY_TZ[key])
    if n in COUNTRY_TZ:
        return ZoneInfo(COUNTRY_TZ[n])
    if _TZ_BY_CITY is None:
        _TZ_BY_CITY = {}
        for z in available_timezones():
            _TZ_BY_CITY.setdefault(z.split('/')[-1].replace('_', ' ').lower(), z)
            _TZ_BY_CITY.setdefault(z.lower(), z)
    z = _TZ_BY_CITY.get(key) or _TZ_BY_CITY.get(n)
    return ZoneInfo(z) if z else None


def user_tz(profile):
    p = profile or {}
    for v in (p.get('timezone'), p.get('city'), p.get('country')):
        if v:
            try:
                z = tz_for(v)
            except Exception:
                z = None
            if z:
                return z
    return datetime.datetime.now().astimezone().tzinfo


def tz_label(z):
    k = getattr(z, 'key', None)
    if k:
        return k
    off = datetime.datetime.now(z).utcoffset() or datetime.timedelta(0)
    m = int(off.total_seconds() // 60)
    return 'UTC%s%02d:%02d (device zone)' % ('+' if m >= 0 else '-', abs(m) // 60, abs(m) % 60)


def user_now(profile, ctx_local_time=None):
    """(aware now in the user's zone, honouring the simulator's ctx.local_time 'HH:MM' override)."""
    z = user_tz(profile)
    now = datetime.datetime.now(z)
    m = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', str(ctx_local_time or ''))
    if m and 0 <= int(m.group(1)) < 24 and 0 <= int(m.group(2)) < 60:
        hm = int(m.group(1)) * 60 + int(m.group(2))

        def near(d):
            return min(abs(hm - (d.hour * 60 + d.minute)), 1440 - abs(hm - (d.hour * 60 + d.minute))) <= 2
        # the device clock (machine zone) or the user's own zone -> real time in the user's zone; anything else is the
        # simulator's "Local time" override and wins
        if not near(now) and not near(datetime.datetime.now()):
            now = now.replace(hour=hm // 60, minute=hm % 60)
    return now


def make_ctx(store, profile, ctx_local_time=None, session='default', mock=False, memories=None, place=None):
    now_u = user_now(profile, ctx_local_time)
    p = profile or {}
    return {'store': store, 'profile': p, 'tz': now_u.tzinfo, 'now': now_u, 'real': time.time(), 'session': str(session)[:64],
            'mock': bool(mock), 'city': _clean(p.get('city'), 60), 'country': _clean(p.get('country'), 8).lower(),
            'memories': memories or [], 'events': [], 'place': _clean(place, 60)}


# ------------------------------------------------------------------ "when" parser
_UNITS = {'s': 1, 'sec': 1, 'secs': 1, 'second': 1, 'seconds': 1, 'm': 60, 'min': 60, 'mins': 60, 'minute': 60, 'minutes': 60,
          'h': 3600, 'hr': 3600, 'hrs': 3600, 'hour': 3600, 'hours': 3600, 'd': 86400, 'day': 86400, 'days': 86400,
          'w': 604800, 'week': 604800, 'weeks': 604800}
_WORDNUM = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9,
            'ten': 10, 'fifteen': 15, 'twenty': 20, 'thirty': 30, 'forty': 40, 'forty-five': 45, 'fifty': 50, 'sixty': 60,
            'ninety': 90, 'a few': 3, 'few': 3, 'a couple of': 2, 'couple of': 2, 'a couple': 2}
WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']


def parse_duration(s):
    """Seconds for '2 minutes', 'in 1h30m', '90s', 'half an hour', 'PT2M', '+5m', '1:30:00'; None if not a duration."""
    t = _clean(s, 80).lower().strip(' .')
    t = re.sub(r'^(in|after|for|\+)\s*', '', t)
    m = re.fullmatch(r'p(?:(\d+)d)?(?:t(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?)?', t)
    if m and any(m.groups()):
        d, h, mi, se = (float(x or 0) for x in m.groups())
        return d * 86400 + h * 3600 + mi * 60 + se
    if t in ('half an hour', 'half hour', 'a half hour'):
        return 1800
    if t in ('quarter of an hour', 'a quarter of an hour', 'quarter hour', 'a quarter hour'):
        return 900
    m = re.fullmatch(r'(\d+):(\d{2}):(\d{2})', t)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    t = re.sub(r'\b(an?|one)\s+(hour|minute|day|week)\s+and\s+a\s+half\b', r'1.5 \2s', t)      # an hour and a half
    t = re.sub(r'\band a half\b', '.5', t).replace(' .5', '.5')                                 # 2 and a half hours
    for w in sorted(_WORDNUM, key=len, reverse=True):
        t = re.sub(r'(?<![\w-])%s(?![\w-])' % re.escape(w), str(_WORDNUM[w]), t)
    parts = re.findall(r'(\d+(?:\.\d+)?)\s*([a-z]+)', t)
    rest = re.sub(r'(\d+(?:\.\d+)?)\s*([a-z]+)', '', t)
    rest = re.sub(r'\b(and|from now|later)\b|[,\s]', '', rest)
    if not parts or rest:
        return None
    tot = 0.0
    for n, u in parts:
        if u not in _UNITS:
            return None
        tot += float(n) * _UNITS[u]
    return tot


def _clock(t):
    """(hour, minute) from '15:00', '3pm', '3:30 pm', '9', 'noon', 'midnight', '0730' or None."""
    t = t.strip()
    if t in ('noon', 'midday'):
        return 12, 0
    if t == 'midnight':
        return 0, 0
    m = re.fullmatch(r'(\d{1,2})(?:[:.h](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?', t) or re.fullmatch(r'(\d{2})(\d{2})()', t)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or '').replace('.', '')
    if ap == 'pm' and h < 12:
        h += 12
    if ap == 'am' and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    return h, mi


def parse_when(when, now):
    """Aware datetime (in now's zone) for a reminder time; raises ValueError. `now` = the user's current local time."""
    raw = _clean(when, 80)
    t = raw.lower().strip(' .')
    if not t:
        raise ValueError('when is empty')
    d = parse_duration(t)
    if d is not None:
        return now + datetime.timedelta(seconds=d)
    try:                                           # ISO 8601 date-time (naive = user's local time)
        iso = datetime.datetime.fromisoformat(raw.replace(' ', 'T', 1) if re.match(r'\d{4}-\d\d-\d\d \d', raw) else raw)
        if iso.tzinfo is None:
            iso = iso.replace(tzinfo=now.tzinfo)
        return iso.astimezone(now.tzinfo)
    except ValueError:
        pass
    t = re.sub(r'^(at|on|by)\s+', '', t)
    day, explicit_day = now.date(), False
    default = None
    m = re.match(r'(today|tonight|this evening|this afternoon|this morning|tomorrow(?: morning| evening| afternoon| night)?|'
                 r'(?:next |this )?(?:%s))\b\s*(?:at\s+)?' % '|'.join(WEEKDAYS), t)
    if m:
        w = m.group(1); t = t[m.end():].strip()
        explicit_day = True
        if w.startswith('tomorrow'):
            day = day + datetime.timedelta(days=1)
            w = w.replace('tomorrow', '').strip() or 'morning'
        elif any(w.endswith(x) for x in WEEKDAYS):
            target = WEEKDAYS.index(w.split()[-1])
            ahead = (target - now.weekday()) % 7 or 7
            day = day + datetime.timedelta(days=ahead)
            w = 'morning'
        default = {'morning': (9, 0), 'this morning': (9, 0), 'afternoon': (15, 0), 'this afternoon': (15, 0),
                   'evening': (19, 0), 'this evening': (19, 0), 'tonight': (20, 0), 'night': (21, 0), 'today': None}.get(w)
    else:
        m2 = re.search(r'\s+(today|tonight|tomorrow)$', t)
        if m2:
            if m2.group(1) == 'tomorrow':
                day = day + datetime.timedelta(days=1)
            explicit_day = True
            t = t[:m2.start()].strip()
    t = re.sub(r'^(at|in the)\s+', '', t).strip()
    hm = _clock(t) if t else default
    if t and hm is None:
        hm = {'morning': (9, 0), 'afternoon': (15, 0), 'evening': (19, 0), 'night': (21, 0)}.get(t)
    if hm is None:
        raise ValueError('could not understand when "%s" (use e.g. "in 20 minutes", "15:30", "tomorrow 9am" or ISO)' % raw)
    if default and t and hm[0] < 12 and default[0] >= 15:      # "tonight at 8" -> 20:00
        hm = (hm[0] + 12, hm[1])
    dt = datetime.datetime.combine(day, datetime.time(hm[0], hm[1]), tzinfo=now.tzinfo)
    if dt <= now and not explicit_day:
        # bare "8" or "8:30" without am/pm: next occurrence within 12 h first, then tomorrow
        if not re.search(r'am|pm|:', t) and hm[0] < 12 and dt + datetime.timedelta(hours=12) > now:
            dt += datetime.timedelta(hours=12)
        else:
            dt += datetime.timedelta(days=1)
    return dt


# ------------------------------------------------------------------ store
class DailyStore:
    """Reminders, lists and habits in one small JSON file; thread-safe; atomic writes."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = {'reminders': [], 'lists': {}, 'habits': {}}
        self.outbox = []
        try:
            with open(path, encoding='utf-8') as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                for k in self.data:
                    if isinstance(d.get(k), type(self.data[k])):
                        self.data[k] = d[k]
        except (OSError, ValueError):
            pass

    def save(self):
        with self.lock:
            os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
            with open(self.path + '.part', 'w', encoding='utf-8') as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=1)
            os.replace(self.path + '.part', self.path)

    # reminders ------------------------------------------------------
    def active(self):
        with self.lock:
            return sorted([r for r in self.data['reminders'] if r.get('state') == 'active'], key=lambda r: r['due'])

    def get(self, rid):
        with self.lock:
            return next((r for r in self.data['reminders'] if r.get('id') == rid), None)

    def add_reminder(self, text, due, kind='reminder', label='', seconds=None):
        with self.lock:
            if len(self.active()) >= MAX_REMINDERS:
                raise ValueError('too many active reminders (max %d); cancel some first' % MAX_REMINDERS)
            r = {'id': ('t' if kind == 'timer' else 'r') + uuid.uuid4().hex[:6], 'kind': kind, 'text': text, 'label': label,
                 'due': round(due, 1), 'created': round(time.time(), 1), 'state': 'active'}
            if seconds:
                r['seconds'] = int(seconds)
            self.data['reminders'].append(r)
            done = [x for x in self.data['reminders'] if x.get('state') != 'active']
            if len(done) > 100:                                   # keep the file small
                drop = {x['id'] for x in sorted(done, key=lambda x: x['due'])[:len(done) - 100]}
                self.data['reminders'] = [x for x in self.data['reminders'] if x['id'] not in drop]
            self.save()
            return r

    def cancel(self, rid):
        with self.lock:
            r = self.get(rid)
            if r and r.get('state') == 'active':
                r['state'] = 'cancelled'; self.save()
                return r
            return None

    def fire_due(self, now=None):
        """Scheduler step: active reminders whose time has come -> state fired + outbox. Returns the fired items."""
        now = now or time.time()
        out = []
        with self.lock:
            for r in self.data['reminders']:
                if r.get('state') == 'active' and r['due'] <= now:
                    r['state'] = 'fired'; r['fired_at'] = round(now, 1)
                    self.outbox.append(r['id']); out.append(r)
            if out:
                self.outbox = self.outbox[-20:]
                self.save()
        return out

    def drain(self):
        with self.lock:
            ids, self.outbox = self.outbox, []
            return [self.get(i) for i in ids if self.get(i)]

    def mark_delivered(self, rid):
        with self.lock:
            r = self.get(rid)
            if r and r.get('state') == 'fired':
                r['state'] = 'done'; r['delivered_at'] = round(time.time(), 1); self.save()
            return r

    # lists ------------------------------------------------------------
    def items(self, name):
        with self.lock:
            return list(self.data['lists'].get(name) or [])

    def add_items(self, name, texts):
        with self.lock:
            lst = self.data['lists'].setdefault(name, [])
            have = {i['text'].lower() for i in lst}
            added, dup = [], []
            for t in texts:
                if t.lower() in have:
                    dup.append(t); continue
                if len(lst) >= MAX_LIST_ITEMS:
                    raise ValueError('list %s is full (%d items)' % (name, MAX_LIST_ITEMS))
                lst.append({'text': t, 'added': round(time.time())}); have.add(t.lower()); added.append(t)
            self.save()
            return added, dup

    def remove_items(self, name, texts):
        with self.lock:
            lst = self.data['lists'].get(name) or []
            if any(t.lower() in ('all', 'everything', '*') for t in texts):
                gone = [i['text'] for i in lst]; self.data['lists'][name] = []; self.save()
                return gone, []
            gone, missing = [], []
            for t in texts:
                tl = t.lower()
                hit = next((i for i in lst if i['text'].lower() == tl), None) or \
                    next((i for i in lst if tl in i['text'].lower() or i['text'].lower() in tl), None)
                if hit:
                    lst.remove(hit); gone.append(hit['text'])
                else:
                    missing.append(t)
            self.save()
            return gone, missing

    # habits -------------------------------------------------------------
    def habit(self, name, day_iso=None, done=None):
        with self.lock:
            h = self.data['habits'].setdefault(name, {'days': [], 'created': round(time.time())})
            if day_iso and done is not None:
                days = set(h['days'])
                (days.add if done else days.discard)(day_iso)
                h['days'] = sorted(days)[-400:]
                self.save()
            return dict(h, days=list(h['days']))


class Scheduler(threading.Thread):
    """Fires due reminders/timers every second (daemon)."""

    def __init__(self, store, interval=1.0, on_fire=None):
        super().__init__(daemon=True, name='sero-daily-scheduler')
        self.store, self.interval, self.on_fire = store, interval, on_fire
        self.stop_ev = threading.Event()

    def run(self):
        while not self.stop_ev.wait(self.interval):
            try:
                for r in self.store.fire_due():
                    if self.on_fire:
                        self.on_fire(r)
            except Exception as e:                    # never let the scheduler die
                print('daily scheduler error:', e, flush=True)


# ------------------------------------------------------------------ reminder presentation
def due_local(r, ctx):
    """Reminder due time as the user's local datetime (honours the simulator clock skew)."""
    return ctx['now'] + datetime.timedelta(seconds=r['due'] - ctx['real'])


def say_time(dt):
    """'1:16 am', '3 pm', 'noon' - how people say a clock time."""
    if dt.hour == 12 and dt.minute == 0:
        return 'noon'
    if dt.hour == 0 and dt.minute == 0:
        return 'midnight'
    h = dt.hour % 12 or 12
    return ('%d:%02d' % (h, dt.minute) if dt.minute else '%d' % h) + (' am' if dt.hour < 12 else ' pm')


def reminder_view(r, ctx):
    loc = due_local(r, ctx)
    v = {'id': r['id'], 'kind': r['kind'], 'text': r['text'], 'at': loc.strftime('%H:%M'), 'say_at': say_time(loc),
         'in': fmt_dur(r['due'] - ctx['real'])}
    if loc.date() != ctx['now'].date():
        v['day'] = loc.strftime('%a %d %b')
    if r.get('label'):
        v['label'] = r['label']
    return v


def reminder_turn(r, now_real=None, profile=None):
    """The device turn spoken when a reminder or timer fires (no model call: instant and on time)."""
    now_real = now_real or time.time()
    late = now_real - r.get('fired_at', r['due']) > LATE_S or now_real - r['due'] > LATE_S
    text = r['text'].rstrip('.!')
    if r['kind'] == 'timer':
        lab = r.get('label') or ''
        dur = fmt_dur(r.get('seconds') or 0).replace(' min', '-minute').replace(' s', '-second').replace(' h', '-hour')
        speak = ('Your %s %s timer is done.' % (dur, lab) if lab else 'Your %s timer is done.' % dur).replace('  ', ' ')
        hud = [{'kind': 'card', 'text': ('Timer done: ' + (lab or dur))}]
    elif text.lower() in ('alarm', 'wake up', 'wake-up alarm'):
        speak, hud = "It's time, your alarm is going off.", [{'kind': 'card', 'text': 'Alarm'}]
    else:
        phr = text[0].lower() + text[1:] if text[:2] != text[:2].upper() else text
        speak = 'Reminder: %s.' % phr if not re.match(r'(?i)(to |time to )', phr) else 'Reminder, %s.' % phr
        speak = re.sub(r'(?i)^reminder, to ', 'Time to ', speak)
        hud = [{'kind': 'card', 'text': 'Reminder: ' + text}]
    if late:
        speak = 'Missed earlier: ' + speak[0].lower() + speak[1:]
    return {'speak': speak, 'hud': hud, 'coach': 'main', 'mascot': {'emotion': 'happy', 'gesture': 'wave'},
            'exercise': None, 'remember': [], 'followup_s': None, 'safety': None, 'readout': None}


# ------------------------------------------------------------------ list names
LIST_ALIASES = {'shopping': 'shopping', 'shopping list': 'shopping', 'grocery': 'shopping', 'groceries': 'shopping',
                'grocery list': 'shopping', 'todo': 'todo', 'to do': 'todo', 'to-do': 'todo', 'todos': 'todo', 'tasks': 'todo',
                'task': 'todo', 'to-dos': 'todo', 'notes': 'notes', 'note': 'notes', 'general': 'notes'}


def list_name(v):
    n = _clean(v, 40).lower().strip(' .')
    n = re.sub(r'^(my|the)\s+', '', n)
    n = re.sub(r'\s+list$', '', n) if n not in LIST_ALIASES else n
    n = LIST_ALIASES.get(n, n)
    n = re.sub(r'[^a-z0-9 _-]', '', n).strip()[:30]
    return n or 'notes'


def split_items(text):
    raw = str(text or '')
    parts = [p.strip(' .;,') for p in re.split(r'[;\n]|,\s*(?:and\s+)?', raw)]
    if len(parts) > 1:
        # "milk, eggs and bread": split the trailing " and " of a comma list; a lone "mac and cheese" stays one item
        m = re.fullmatch(r'(.+?)\s+and\s+(.+)', parts[-1])
        if m and len(m.group(1).split()) <= 3 and len(m.group(2).split()) <= 3:
            parts = parts[:-1] + [m.group(1), m.group(2)]
    return [_clean(p, 120) for p in parts if p.strip(' .;,')][:20]


def say_list(items, n=6):
    if not items:
        return ''
    if len(items) == 1:
        return items[0]
    if len(items) <= n:
        return ', '.join(items[:-1]) + ' and ' + items[-1]
    return ', '.join(items[:n]) + ' and %d more' % (len(items) - n)


# ------------------------------------------------------------------ calc (safe parser, exact with Fraction)
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_FUNCS = {'sqrt': math.sqrt, 'abs': abs, 'round': round, 'floor': math.floor, 'ceil': math.ceil, 'min': min, 'max': max,
          'ln': math.log, 'log': math.log10, 'log10': math.log10, 'log2': math.log2, 'exp': math.exp,
          'sin': math.sin, 'cos': math.cos, 'tan': math.tan, 'mod': operator.mod}
_CONST = {'pi': Fraction(math.pi), 'e': Fraction(math.e)}


def _prep(expr):
    s = str(expr or '').strip().lower()
    if len(s) > 200:
        raise ValueError('expression too long')
    s = s.replace('×', '*').replace('÷', '/').replace('−', '-').replace('^', '**').replace('x', '*') \
        if re.fullmatch(r'[\d\s.,x()+\-*/^%]+', s) else s.replace('×', '*').replace('÷', '/').replace('−', '-').replace('^', '**')
    s = re.sub(r'(?<=\d),(?=\d{3}\b)', '', s)                     # 1,234.50 -> 1234.50
    s = re.sub(r'[$€£¥]', '', s)
    s = re.sub(r'\bpercent\b', '%', s)
    # X + Y%  /  X - Y%  -> X*(1 +/- Y/100) (calculator semantics)
    s = re.sub(r'(\d+(?:\.\d+)?|\))\s*([+-])\s*(\d+(?:\.\d+)?)\s*%(?!\s*of)', r'\1*(1\g<2>\3/100)', s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*%', r'(\1/100)', s)
    s = re.sub(r'\bof\b', '*', s)
    s = re.sub(r'\b(times|multiplied by)\b', '*', s)
    s = re.sub(r'\b(divided by|over)\b', '/', s)
    s = re.sub(r'\bplus\b', '+', s); s = re.sub(r'\bminus\b', '-', s)
    s = re.sub(r'\bsquared\b', '**2', s); s = re.sub(r'\bcubed\b', '**3', s)
    s = re.sub(r'\bsquare root of\b', 'sqrt', s)
    s = re.sub(r'(\d)\s*\(', r'\1*(', s)                           # 2(3+4) -> 2*(3+4)
    return s


def _ev(node, depth=0):
    if depth > 40:
        raise ValueError('too deeply nested')
    if isinstance(node, ast.Expression):
        return _ev(node.body, depth + 1)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return Fraction(str(node.value)) if isinstance(node.value, float) else Fraction(node.value)
    if isinstance(node, ast.Name) and node.id in _CONST:
        return _CONST[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _ev(node.operand, depth + 1)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        a, b = _ev(node.left, depth + 1), _ev(node.right, depth + 1)
        if isinstance(node.op, ast.Pow):
            if abs(b) > 1000 or (abs(a) > 1e6 and abs(b) > 50):
                raise ValueError('number too large')
            if isinstance(b, Fraction) and b.denominator == 1:
                return Fraction(a) ** int(b)
            if a < 0:
                raise ValueError('fractional power of a negative number')
            return Fraction(float(a) ** float(b))
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and b == 0:
            raise ValueError('division by zero')
        r = _BIN[type(node.op)](a, b)
        if abs(r) > Fraction(10) ** 30:
            raise ValueError('number too large')
        return r
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
        args = [_ev(a, depth + 1) for a in node.args]
        if not 1 <= len(args) <= 4:
            raise ValueError('bad arguments for %s' % node.func.id)
        f = node.func.id
        if f in ('abs', 'min', 'max', 'mod'):
            return Fraction(_FUNCS[f](*args))
        if f == 'round':
            return Fraction(round(args[0], int(args[1]) if len(args) > 1 else 0))
        if f in ('floor', 'ceil'):
            return Fraction(_FUNCS[f](args[0]))
        if f == 'sqrt' and args[0] < 0:
            raise ValueError('square root of a negative number')
        return Fraction(_FUNCS[f](*[float(a) for a in args]))
    raise ValueError('unsupported: %s' % type(node).__name__)


def fmt_exact(fr, max_dp=10):
    if fr.denominator == 1:
        return '{:,}'.format(fr.numerator)
    q = round(fr, max_dp)
    s = '{:,.{}f}'.format(float(q), max_dp) if abs(q) >= 1e15 else _dec(q, max_dp)
    return s


def _dec(q, dp):
    neg = q < 0
    q = abs(q)
    ip = q.numerator // q.denominator
    frac = q - ip
    digits = ''
    for _ in range(dp):
        frac *= 10
        d = frac.numerator // frac.denominator
        digits += str(d)
        frac -= d
        if frac == 0:
            break
    s = '{:,}'.format(ip) + ('.' + digits.rstrip('0') if digits.rstrip('0') else '')
    return ('-' if neg else '') + s


def calc(expr):
    """{'expr', 'result', 'value'} or raises ValueError. Never uses eval."""
    s = _prep(expr)
    if not s or not re.fullmatch(r'[0-9a-z_.\s+\-*/%(),]+', s):
        raise ValueError('only numbers, + - * / ** %, brackets and sqrt/round/abs/min/max/log/ln/sin/cos/tan are allowed')
    try:
        tree = ast.parse(s, mode='eval')
    except SyntaxError:
        raise ValueError('could not parse "%s"' % str(expr)[:80])
    if sum(1 for _ in ast.walk(tree)) > 120:
        raise ValueError('expression too long')
    v = _ev(tree)
    return {'expr': s, 'result': fmt_exact(v), 'value': float(v)}


# ------------------------------------------------------------------ convert: units, currency, time zones
_U = {}                    # unit -> (dimension, factor to base)


def _reg(dim, factor, *names):
    for n in names:
        _U[n] = (dim, factor)


_reg('length', 1e-3, 'mm', 'millimeter', 'millimetre'); _reg('length', 1e-2, 'cm', 'centimeter', 'centimetre')
_reg('length', 1.0, 'm', 'meter', 'metre'); _reg('length', 1e3, 'km', 'kilometer', 'kilometre', 'k')
_reg('length', 0.0254, 'in', 'inch', 'inches', '"'); _reg('length', 0.3048, 'ft', 'foot', 'feet', "'")
_reg('length', 0.9144, 'yd', 'yard'); _reg('length', 1609.344, 'mi', 'mile'); _reg('length', 1852.0, 'nmi', 'nautical mile')
_reg('mass', 1e-6, 'mg', 'milligram'); _reg('mass', 1e-3, 'g', 'gram', 'gramme'); _reg('mass', 1.0, 'kg', 'kilogram', 'kilo')
_reg('mass', 1000.0, 't', 'tonne', 'metric ton'); _reg('mass', 0.028349523125, 'oz', 'ounce')
_reg('mass', 0.45359237, 'lb', 'lbs', 'pound'); _reg('mass', 6.35029318, 'st', 'stone')
_reg('volume', 1e-3, 'ml', 'milliliter', 'millilitre'); _reg('volume', 1e-2, 'cl', 'centiliter', 'centilitre')
_reg('volume', 0.1, 'dl', 'deciliter'); _reg('volume', 1.0, 'l', 'liter', 'litre'); _reg('volume', 1000.0, 'm3', 'cubic meter', 'cubic metre')
_reg('volume', 0.00492892159375, 'tsp', 'teaspoon'); _reg('volume', 0.01478676478125, 'tbsp', 'tablespoon')
_reg('volume', 0.2365882365, 'cup'); _reg('volume', 0.0295735295625, 'floz', 'fl oz', 'fluid ounce')
_reg('volume', 0.473176473, 'pt', 'pint'); _reg('volume', 0.946352946, 'qt', 'quart')
_reg('volume', 3.785411784, 'gal', 'gallon', 'us gallon'); _reg('volume', 4.54609, 'imperial gallon', 'uk gallon')
_reg('volume', 0.56826125, 'uk pint', 'imperial pint')
_reg('area', 1.0, 'm2', 'sqm', 'square meter', 'square metre'); _reg('area', 1e6, 'km2', 'square kilometer', 'square kilometre')
_reg('area', 1e4, 'ha', 'hectare'); _reg('area', 4046.8564224, 'acre'); _reg('area', 0.09290304, 'ft2', 'sqft', 'square foot', 'square feet')
_reg('area', 2589988.110336, 'mi2', 'square mile')
_reg('speed', 1.0, 'm/s', 'mps', 'meters per second'); _reg('speed', 1 / 3.6, 'km/h', 'kmh', 'kph', 'kmph', 'kilometers per hour', 'kilometres per hour')
_reg('speed', 0.44704, 'mph', 'miles per hour'); _reg('speed', 0.514444, 'kn', 'knot', 'kt')
_reg('time', 1.0, 's', 'sec', 'second'); _reg('time', 60.0, 'min', 'minute'); _reg('time', 3600.0, 'h', 'hr', 'hour')
_reg('time', 86400.0, 'day'); _reg('time', 604800.0, 'week'); _reg('time', 31557600.0, 'year', 'yr')
_reg('data', 1.0, 'b', 'byte'); _reg('data', 1e3, 'kb', 'kilobyte'); _reg('data', 1e6, 'mb', 'megabyte'); _reg('data', 1e9, 'gb', 'gigabyte')
_reg('data', 1e12, 'tb', 'terabyte'); _reg('data', 1024.0, 'kib'); _reg('data', 1024.0 ** 2, 'mib'); _reg('data', 1024.0 ** 3, 'gib')
_reg('energy', 1.0, 'j', 'joule'); _reg('energy', 1e3, 'kj', 'kilojoule'); _reg('energy', 4.184, 'cal', 'calorie')
_reg('energy', 4184.0, 'kcal', 'kilocalorie', 'food calorie'); _reg('energy', 3.6e6, 'kwh', 'kilowatt hour')
_reg('pressure', 1.0, 'pa', 'pascal'); _reg('pressure', 1e3, 'kpa'); _reg('pressure', 1e5, 'bar'); _reg('pressure', 6894.757293168, 'psi')
_reg('pressure', 101325.0, 'atm', 'atmosphere'); _reg('pressure', 133.322387415, 'mmhg')
_reg('power', 1.0, 'w', 'watt'); _reg('power', 1e3, 'kw', 'kilowatt'); _reg('power', 745.699872, 'hp', 'horsepower')
TEMPS = {'c': 'C', 'celsius': 'C', 'centigrade': 'C', 'f': 'F', 'fahrenheit': 'F', 'k': 'K', 'kelvin': 'K'}
FUEL = {'mpg': 'mpg', 'us mpg': 'mpg', 'miles per gallon': 'mpg', 'l/100km': 'l100', 'l/100 km': 'l100', 'liters per 100 km': 'l100',
        'litres per 100 km': 'l100', 'km/l': 'kml', 'kmpl': 'kml'}
UNIT_LABEL = {'C': '°C', 'F': '°F', 'K': 'K', 'mpg': 'mpg', 'l100': 'L/100 km', 'kml': 'km/L'}

CURRENCY_NAMES = {
    'usd': 'USD', 'us dollar': 'USD', 'us dollars': 'USD', 'dollar': 'USD', 'dollars': 'USD', '$': 'USD', 'us$': 'USD', 'buck': 'USD', 'bucks': 'USD',
    'sgd': 'SGD', 'singapore dollar': 'SGD', 'singapore dollars': 'SGD', 's$': 'SGD', 'sing dollar': 'SGD',
    'eur': 'EUR', 'euro': 'EUR', 'euros': 'EUR', '€': 'EUR', 'gbp': 'GBP', 'pound sterling': 'GBP', 'pounds sterling': 'GBP',
    'british pound': 'GBP', 'british pounds': 'GBP', 'quid': 'GBP', '£': 'GBP', 'sterling': 'GBP',
    'jpy': 'JPY', 'yen': 'JPY', 'japanese yen': 'JPY', '¥': 'JPY', 'cny': 'CNY', 'yuan': 'CNY', 'rmb': 'CNY', 'renminbi': 'CNY',
    'myr': 'MYR', 'ringgit': 'MYR', 'rm': 'MYR', 'inr': 'INR', 'rupee': 'INR', 'rupees': 'INR', 'indian rupee': 'INR',
    'aud': 'AUD', 'australian dollar': 'AUD', 'australian dollars': 'AUD', 'a$': 'AUD', 'cad': 'CAD', 'canadian dollar': 'CAD',
    'canadian dollars': 'CAD', 'nzd': 'NZD', 'hkd': 'HKD', 'hong kong dollar': 'HKD', 'hong kong dollars': 'HKD',
    'chf': 'CHF', 'swiss franc': 'CHF', 'swiss francs': 'CHF', 'franc': 'CHF', 'francs': 'CHF', 'krw': 'KRW', 'won': 'KRW',
    'thb': 'THB', 'baht': 'THB', 'idr': 'IDR', 'rupiah': 'IDR', 'php': 'PHP', 'peso': 'PHP', 'philippine peso': 'PHP',
    'mxn': 'MXN', 'mexican peso': 'MXN', 'aed': 'AED', 'dirham': 'AED', 'dirhams': 'AED', 'sek': 'SEK', 'nok': 'NOK', 'dkk': 'DKK',
    'zar': 'ZAR', 'rand': 'ZAR', 'brl': 'BRL', 'real': 'BRL', 'reais': 'BRL', 'twd': 'TWD', 'vnd': 'VND', 'dong': 'VND',
    'try': 'TRY', 'lira': 'TRY', 'pln': 'PLN', 'zloty': 'PLN'}
MOCK_RATES = {'USD': 1.0, 'SGD': 1.30, 'EUR': 0.92, 'GBP': 0.79, 'JPY': 150.0, 'CNY': 7.2, 'MYR': 4.4, 'INR': 84.0, 'AUD': 1.5,
              'CAD': 1.37, 'HKD': 7.8, 'CHF': 0.88}
_RATES = {'at': 0.0, 'rates': None, 'source': None, 'date': None}
_RATES_LOCK = threading.Lock()


def _unit_key(u):
    u = _clean(u, 40).lower().strip(' .')
    u = u.replace('°', '').replace('degrees ', '').replace('degree ', '').replace('square ', 'square ').replace('²', '2').replace('³', '3')
    u = re.sub(r'^(sq|square)\s*(m|km|ft|mi)$', r'\g<2>2', u)
    u = re.sub(r'^cubic\s*m$', 'm3', u)
    if u in _U or u in TEMPS or u in FUEL:
        return u
    if u.endswith('es') and u[:-2] in _U:
        return u[:-2]
    if u.endswith('s') and u[:-1] in _U:
        return u[:-1]
    return u


def currency_code(v):
    t = _clean(v, 30).lower().strip(' .')
    if t in CURRENCY_NAMES:
        return CURRENCY_NAMES[t]
    if re.fullmatch(r'[a-z]{3}', t):
        return t.upper()
    return None


def fx_rates(mock=False):
    if mock:
        return MOCK_RATES, 'mock rates', 'mock'
    with _RATES_LOCK:
        if _RATES['rates'] and time.time() - _RATES['at'] < 3600:
            return _RATES['rates'], _RATES['source'], _RATES['date']
        for url, src in (('https://open.er-api.com/v6/latest/USD', 'open.er-api.com'),
                         ('https://api.frankfurter.app/latest?from=USD', 'frankfurter.app (ECB)')):
            try:
                st, _, body, _ = websearch._http(url, accept='application/json', ua=UA_APP)
                j = json.loads(body)
                rates = j.get('rates') or {}
                if rates:
                    rates = {k.upper(): float(v) for k, v in rates.items() if isinstance(v, (int, float))}
                    rates['USD'] = 1.0
                    date = j.get('time_last_update_utc') or j.get('date') or ''
                    _RATES.update(at=time.time(), rates=rates, source=src, date=str(date)[:32])
                    return rates, src, _RATES['date']
            except Exception:
                continue
    raise ValueError('currency rates unavailable right now')


def _convert_temp(v, a, b):
    c = v if a == 'C' else (v - 32) * 5 / 9 if a == 'F' else v - 273.15
    return c if b == 'C' else c * 9 / 5 + 32 if b == 'F' else c + 273.15


def _convert_fuel(v, a, b):
    if v <= 0:
        raise ValueError('fuel economy must be positive')
    l100 = v if a == 'l100' else 235.214583 / v if a == 'mpg' else 100.0 / v
    return l100 if b == 'l100' else 235.214583 / l100 if b == 'mpg' else 100.0 / l100


def convert(value, frm, to, ctx=None):
    ctx = ctx or {}
    fa, ta = _clean(frm, 40), _clean(to, 40)
    if not fa or not ta:
        raise ValueError('need from and to')
    # time zones: value is a clock time (or 'now'), from/to are places or zones
    vs = _clean(value, 40).lower()
    za = tz_for(fa) if fa.lower() not in ('here', 'local', 'my time') else (ctx.get('tz') or user_tz(ctx.get('profile')))
    zb = tz_for(ta) if ta.lower() not in ('here', 'local', 'my time') else (ctx.get('tz') or user_tz(ctx.get('profile')))
    clockish = vs in ('', 'now', 'current time') or _clock(vs) is not None
    if za and zb and clockish and not _unit_key(fa) in _U and not currency_code(fa):
        base_now = (ctx.get('now') or datetime.datetime.now(za)).astimezone(za)
        if vs in ('', 'now', 'current time'):
            src = base_now
        else:
            h, m = _clock(vs)
            src = base_now.replace(hour=h, minute=m, second=0, microsecond=0)
        dst = src.astimezone(zb)
        dd = (dst.date() - src.date()).days
        diff = (dst.utcoffset() - src.utcoffset()).total_seconds() / 3600
        fa = 'your time' if fa.lower() in ('here', 'local', 'my time') else fa
        ta = 'your time' if ta.lower() in ('here', 'local', 'my time') else ta
        res = {'kind': 'time_zone', 'from': '%s %s' % (src.strftime('%H:%M'), fa), 'to': '%s %s' % (dst.strftime('%H:%M'), ta),
               'result': dst.strftime('%H:%M') + (' (next day)' if dd > 0 else ' (previous day)' if dd < 0 else ''),
               'difference_h': fmt_num(diff, 3)}
        res['summary'] = '%s in %s is %s in %s (%s%s h).' % (src.strftime('%H:%M'), fa, res['result'], ta, '+' if diff >= 0 else '', res['difference_h'])
        return res
    v = _num(value)
    ka, kb = _unit_key(fa), _unit_key(ta)
    ca, cb = currency_code(fa), currency_code(ta)
    if ca and cb and not (ka in _U and kb in _U and _U[ka][0] == _U[kb][0]):
        rates, src, date = fx_rates(ctx.get('mock'))
        if ca not in rates or cb not in rates:
            raise ValueError('unknown currency %s' % (ca if ca not in rates else cb))
        r = v / rates[ca] * rates[cb]
        rate = rates[cb] / rates[ca]
        out = '{:,.0f}'.format(r) if cb in ('JPY', 'KRW', 'IDR', 'VND') else '{:,.2f}'.format(r)
        return {'kind': 'currency', 'from': '%s %s' % (fmt_num(v, 10), ca), 'result': '%s %s' % (out, cb),
                'rate': '1 %s = %s %s' % (ca, fmt_num(rate, 5), cb), 'rates_source': src, 'rates_date': date,
                'summary': '%s %s is about %s %s (rate %s, %s).' % (fmt_num(v, 10), ca, out, cb, fmt_num(rate, 5), src)}
    if ka in TEMPS and kb in TEMPS:
        a, b = TEMPS[ka], TEMPS[kb]
        r = _convert_temp(v, a, b)
        s = '%s%s' % (fmt_num(round(r, 1), 6), UNIT_LABEL[b])
        return {'kind': 'temperature', 'from': '%s%s' % (fmt_num(v), UNIT_LABEL[a]), 'result': s, 'summary': '%s%s is %s.' % (fmt_num(v), UNIT_LABEL[a], s)}
    if ka in FUEL and kb in FUEL:
        r = _convert_fuel(v, FUEL[ka], FUEL[kb])
        s = '%s %s' % (fmt_num(r, 3), UNIT_LABEL[FUEL[kb]])
        return {'kind': 'fuel', 'from': '%s %s' % (fmt_num(v), UNIT_LABEL[FUEL[ka]]), 'result': s, 'summary': '%s %s is %s.' % (fmt_num(v), UNIT_LABEL[FUEL[ka]], s)}
    if ka in _U and kb in _U:
        (da, fa_), (db, fb_) = _U[ka], _U[kb]
        if da != db:
            raise ValueError('cannot convert %s (%s) to %s (%s)' % (fa, da, ta, db))
        r = v * fa_ / fb_
        s = '%s %s' % (fmt_num(r, 4), ta)
        return {'kind': da, 'from': '%s %s' % (fmt_num(v, 10), fa), 'result': s, 'summary': '%s %s is %s.' % (fmt_num(v, 10), fa, s)}
    raise ValueError('unknown unit or currency: %s' % (fa if (ka not in _U and not ca and ka not in TEMPS) else ta))


# ------------------------------------------------------------------ weather / news / directions (network, with fakes)
def _place_ok(p):
    p = _clean(p, 60)
    if p and not re.fullmatch(r"[\w\s,.'()-]+", p, re.U):
        raise ValueError('bad place name')
    return p


def get_weather(place, day='today', mock=False):
    place = _place_ok(place)
    if not place:
        raise ValueError('no place: ask the user which city (or set it in the profile)')
    di = 1 if str(day or '').lower().startswith('tom') else 0
    if mock:
        return {'place': place, 'now': '29°C, light rain showers' if di == 0 else None, 'feels_like': '33°C', 'humidity': '84%',
                'day': 'tomorrow' if di else 'today', 'high': '31°C', 'low': '26°C', 'rain_chance': '70%',
                'summary': '%s %s: 29°C now with light showers, high 31, low 26, 70%% chance of rain.' % (place, 'tomorrow' if di else 'today'),
                'source': 'wttr.in (mock)'}
    url = 'https://wttr.in/%s?format=j1' % urllib.parse.quote(place)
    try:
        st, _, body, _ = websearch._http(url, accept='application/json', ua='curl/8.0')
        j = json.loads(body)
    except Exception as e:
        raise ValueError('weather service unreachable (%s)' % str(e)[:60])
    cur = (j.get('current_condition') or [{}])[0]
    days = j.get('weather') or []
    if not days:
        raise ValueError('no forecast for %s' % place)
    d = days[min(di, len(days) - 1)]
    hours = d.get('hourly') or []
    rain = max((int(h.get('chanceofrain') or 0) for h in hours), default=0)
    desc_day = None
    if hours:
        mid = [h for h in hours if str(h.get('time')) in ('900', '1200', '1500', '1800')] or hours
        from collections import Counter
        desc_day = Counter(((h.get('weatherDesc') or [{}])[0].get('value') or '').strip() for h in mid).most_common(1)[0][0]
    area = ((j.get('nearest_area') or [{}])[0].get('areaName') or [{}])[0].get('value') or place
    out = {'place': place, 'day': 'tomorrow' if di else 'today', 'high': '%s°C' % d.get('maxtempC'), 'low': '%s°C' % d.get('mintempC'),
           'rain_chance': '%d%%' % rain, 'conditions': desc_day, 'source': 'wttr.in', 'area_matched': area,
           'source_url': 'https://wttr.in/%s' % urllib.parse.quote(place)}     # citable page -> the HUD source chip
    if di == 0:
        out['now'] = '%s°C, %s' % (cur.get('temp_C'), ((cur.get('weatherDesc') or [{}])[0].get('value') or '').strip().lower())
        out['feels_like'] = '%s°C' % cur.get('FeelsLikeC')
        out['summary'] = '%s now: %s (feels %s); today %s to %s, %s chance of rain.' % (
            place, out['now'], out['feels_like'], out['low'], out['high'], out['rain_chance'])
    else:
        out['summary'] = '%s tomorrow: %s, %s to %s, %s chance of rain.' % (place, (desc_day or '').lower(), out['low'], out['high'], out['rain_chance'])
    return out


def headlines(country='', n=3, mock=False):
    if mock:
        return [{'title': 'Mock headline one: city opens new park', 'source': 'Example News'},
                {'title': 'Mock headline two: markets steady', 'source': 'Example Wire'},
                {'title': 'Mock headline three: local team wins final', 'source': 'Example Sport'}][:n]
    cc = country.upper() if re.fullmatch(r'[a-z]{2}', country or '') else 'US'
    cc = 'GB' if cc == 'UK' else cc
    urls = ['https://news.google.com/rss?hl=en-%s&gl=%s&ceid=%s:en' % (cc, cc, cc), 'https://feeds.bbci.co.uk/news/world/rss.xml']
    import html as _html
    for u in urls:
        try:
            _, _, body, _ = websearch._http(u, accept='application/rss+xml,application/xml,text/xml', ua=UA_APP)
        except Exception:
            continue
        out = []
        for item in re.findall(r'<item>(.*?)</item>', body, re.S)[:n * 3]:
            m = re.search(r'<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>', item, re.S)
            if not m:
                continue
            t = _html.unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip()
            src = ''
            ms = re.search(r'<source[^>]*>(.*?)</source>', item, re.S)
            if ms:
                src = _html.unescape(ms.group(1)).strip()
                t = re.sub(r'\s+-\s+%s$' % re.escape(src), '', t)
            elif 'bbc' in u:
                src = 'BBC'
            if t and all(t != o['title'] for o in out):
                out.append({'title': t[:140], 'source': src[:40]})
            if len(out) == n:
                break
        if out:
            return out
    return []


def _geocode(q, ctx, mock=False):
    q = _place_ok(q)
    if not q:
        raise ValueError('empty place')
    if mock:
        fake = {'marina bay sands': (1.2837, 103.8607, 'Marina Bay Sands, Singapore'), 'changi airport': (1.3644, 103.9915, 'Changi Airport, Singapore')}
        k = q.lower().split(',')[0].strip()
        lat, lon, name = fake.get(k, (1.30 + len(k) % 7 * 0.01, 103.80 + len(k) % 5 * 0.01, q))
        return {'lat': lat, 'lon': lon, 'name': name}
    city, cc = ctx.get('city') or '', ctx.get('country') or ''
    tries = []
    if city and city.lower() not in q.lower():
        tries.append(q + ', ' + city)
    tries.append(q)
    for qq in tries:
        params = {'q': qq, 'format': 'json', 'limit': 1}
        if re.fullmatch(r'[a-z]{2}', cc):
            params['countrycodes'] = 'gb' if cc == 'uk' else cc
        for url, kind in (('https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(params), 'nom'),
                          ('https://photon.komoot.io/api/?' + urllib.parse.urlencode({'q': qq, 'limit': 1}), 'photon')):
            try:
                _, _, body, _ = websearch._http(url, accept='application/json', ua=UA_APP)
                j = json.loads(body)
            except Exception:
                continue
            if kind == 'nom' and j:
                return {'lat': float(j[0]['lat']), 'lon': float(j[0]['lon']), 'name': ', '.join(j[0].get('display_name', qq).split(', ')[:3])}
            if kind == 'photon' and j.get('features'):
                f = j['features'][0]; pr = f.get('properties') or {}
                lon, lat = f['geometry']['coordinates']
                return {'lat': lat, 'lon': lon, 'name': ', '.join(x for x in (pr.get('name'), pr.get('city'), pr.get('country')) if x)}
    raise ValueError('could not find "%s"' % q)


def _haversine_km(a, b):
    r = 6371.0
    p1, p2 = math.radians(a['lat']), math.radians(b['lat'])
    dp, dl = p2 - p1, math.radians(b['lon'] - a['lon'])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def get_directions(destination, origin=None, mode='any', ctx=None):
    ctx = ctx or {}
    mock = ctx.get('mock')
    dest = _place_ok(destination)
    if not dest:
        raise ValueError('need a destination')
    org = _place_ok(origin) if origin else ''
    if not org:
        raise ValueError('need the starting point: ask the user where they are starting from')
    a, b = _geocode(org, ctx, mock), _geocode(dest, ctx, mock)
    line_km = _haversine_km(a, b)
    road_km, drive_min = None, None
    if mock:
        road_km, drive_min = round(line_km * 1.35, 1), round(line_km * 1.35 / 45 * 60 + 3)
    else:
        try:
            url = 'https://router.project-osrm.org/route/v1/driving/%.6f,%.6f;%.6f,%.6f?overview=false' % (a['lon'], a['lat'], b['lon'], b['lat'])
            _, _, body, _ = websearch._http(url, accept='application/json', ua=UA_APP)
            j = json.loads(body)
            if j.get('code') == 'Ok' and j.get('routes'):
                road_km = round(j['routes'][0]['distance'] / 1000, 1)
                drive_min = round(j['routes'][0]['duration'] / 60)
        except Exception:
            pass
    walk_km = road_km if road_km else line_km * 1.3
    walk_min = round(walk_km / 4.8 * 60)
    out = {'from': a['name'], 'to': b['name'], 'straight_line_km': round(line_km, 1), 'road_km': road_km,
           'drive_min_no_traffic': drive_min, 'walk_min': walk_min, 'walk_practical': walk_min <= 45,
           'note': 'Estimates only (OpenStreetMap). No live traffic, transit times or turn-by-turn.',
           'source': 'openstreetmap.org / project-osrm.org' + (' (mock)' if mock else '')}
    bits = ['%s km by road' % fmt_num(road_km, 3) if road_km else '%s km as the crow flies' % fmt_num(line_km, 3)]
    if drive_min:
        bits.append('about %s by car without traffic' % fmt_dur(drive_min * 60))
    bits.append(('about %s on foot' % fmt_dur(walk_min * 60)) + ('' if walk_min <= 45 else ' (too far to walk)'))
    out['summary'] = '%s to %s: %s.' % (a['name'].split(',')[0], b['name'].split(',')[0], ', '.join(bits))
    if mode in ('transit', 'any') and line_km > 1.5:
        out['next'] = 'For public transport, web_search the best MRT/bus/train option between the two places.'
    return out


# ------------------------------------------------------------------ habits
def habit_key(n):
    n = _clean(n, 40).lower().strip(' .')
    n = re.sub(r'^(my|the)\s+', '', n)
    return re.sub(r'[^\w \'-]', '', n).strip()[:40]


def habit_stats(h, today):
    days = set(h.get('days') or [])
    d = today if today.isoformat() in days else today - datetime.timedelta(days=1)
    streak = 0
    while d.isoformat() in days:
        streak += 1; d -= datetime.timedelta(days=1)
    week = sum(1 for i in range(7) if (today - datetime.timedelta(days=i)).isoformat() in days)
    best, run, prev = 0, 0, None
    for s in sorted(days):
        cur = datetime.date.fromisoformat(s)
        run = run + 1 if prev and (cur - prev).days == 1 else 1
        best, prev = max(best, run), cur
    return {'done_today': today.isoformat() in days, 'streak_days': streak, 'last_7_days': week, 'total_days': len(days), 'best_streak': best}


def habits_summary(store, ctx):
    today = ctx['now'].date()
    out = []
    for name, h in sorted((store.data.get('habits') or {}).items()):
        st = habit_stats(h, today)
        if st['total_days']:
            out.append(dict(name=name, **st))
    return out


# ------------------------------------------------------------------ the tool runner
DAILY_TOOL_NAMES = ('set_reminder', 'set_timer', 'list_reminders', 'cancel_reminder', 'add_note', 'get_notes', 'remove_note',
                    'track_habit', 'calc', 'convert', 'get_weather', 'daily_briefing', 'get_directions')
UNTRUSTED_TOOLS = ('get_weather', 'daily_briefing', 'get_directions')     # carry web data


def status_line(name, inp):
    inp = inp if isinstance(inp, dict) else {}
    return {'set_reminder': 'setting a reminder', 'set_timer': 'starting a timer', 'list_reminders': 'checking reminders',
            'cancel_reminder': 'cancelling a reminder', 'add_note': 'adding to %s' % list_name(inp.get('list') or 'notes'),
            'get_notes': 'reading %s' % list_name(inp.get('list') or 'notes'), 'remove_note': 'updating %s' % list_name(inp.get('list') or 'notes'),
            'track_habit': 'logging a habit', 'calc': 'calculating', 'convert': 'converting',
            'get_weather': 'checking the weather', 'daily_briefing': 'preparing your briefing',
            'get_directions': 'getting directions'}.get(name)


def _today_intention(mems):
    for m in mems or []:
        t = str(m.get('text') or '')
        if re.match(r'(?i)today:', t):
            return t.split(':', 1)[1].strip()[:120]
    return None


def run(name, inp, ctx):
    """Execute a daily tool -> (result_dict). Raises ValueError for bad input / failures (caller returns is_error)."""
    store = ctx['store']
    inp = inp if isinstance(inp, dict) else {}
    if name == 'set_reminder':
        text = _clean(inp.get('text'), 120).strip(' .')
        if not text:
            raise ValueError('text is required (what to remind about)')
        target = parse_when(inp.get('when'), ctx['now'])
        delta = (target - ctx['now']).total_seconds()
        if delta < 5:
            raise ValueError('that time is in the past (now is %s)' % ctx['now'].strftime('%H:%M'))
        if delta > 366 * 86400:
            raise ValueError('too far ahead (max one year)')
        r = store.add_reminder(text, ctx['real'] + delta)
        v = reminder_view(r, ctx)
        ctx['events'].append({'type': 'reminder_set', 'id': r['id']})
        v['summary'] = 'Reminder set for %s%s (in %s): %s.' % (v['say_at'], ' ' + v['day'] if v.get('day') else '', v['in'], text)
        return v
    if name == 'set_timer':
        try:
            secs = int(round(_num(inp.get('seconds'))))
        except ValueError:
            d = parse_duration(inp.get('seconds'))
            if d is None:
                raise ValueError('seconds must be a number of seconds (e.g. 300)')
            secs = int(d)
        if not 1 <= secs <= 86400:
            raise ValueError('timer must be 1 second to 24 hours')
        label = _clean(inp.get('label'), 40).strip(' .')
        r = store.add_reminder(label or 'Timer', ctx['real'] + secs, kind='timer', label=label, seconds=secs)
        v = reminder_view(r, ctx)
        ctx['events'].append({'type': 'timer_set', 'id': r['id']})
        v['summary'] = '%s timer started%s, done at %s.' % (fmt_dur(secs), (' for ' + label) if label else '', v['say_at'])
        return v
    if name == 'list_reminders':
        act = [reminder_view(r, ctx) for r in store.active()]
        return {'count': len(act), 'reminders': act[:10],
                'summary': 'No reminders or timers set.' if not act else '%d set: %s.' % (len(act), '; '.join(
                    '%s %s%s' % (x['at'], x['text'], ' (' + x['day'] + ')' if x.get('day') else '') for x in act[:5]))}
    if name == 'cancel_reminder':
        rid, text = _clean(inp.get('id'), 20), _clean(inp.get('text'), 120).lower()
        act = store.active()
        if text in ('all', 'everything'):
            hits = act
        elif rid:
            hits = [r for r in act if r['id'] == rid]
        elif text:
            hits = [r for r in act if text in r['text'].lower() or r['text'].lower() in text or (r.get('label') or '').lower() == text]
            if len(hits) > 1:
                hits = hits[:1] if 'timer' not in text else hits
        else:
            hits = act[:1] if len(act) == 1 else []
            if not hits and act:
                raise ValueError('several are set; pass id or text: ' + '; '.join('%s=%s' % (r['id'], r['text']) for r in act[:6]))
        if not hits:
            raise ValueError('no matching active reminder or timer')
        for r in hits:
            store.cancel(r['id'])
        ctx['events'].append({'type': 'cancelled', 'ids': [r['id'] for r in hits]})
        return {'cancelled': [r['text'] for r in hits], 'summary': 'Cancelled: %s.' % say_list([r['text'] for r in hits])}
    if name == 'add_note':
        ln = list_name(inp.get('list') or 'notes')
        items = split_items(inp.get('text')) if ln != 'notes' else [_clean(inp.get('text'), 300)]
        items = [i for i in items if i]
        if not items:
            raise ValueError('text is required')
        added, dup = store.add_items(ln, items)
        total = len(store.items(ln))
        s = ('Added %s to %s.' % (say_list(added), ln if ln == 'notes' else 'the %s list' % ln)) if added else ''
        if dup:
            s += (' ' if s else '') + 'Already on it: %s.' % say_list(dup)
        ctx['events'].append({'type': 'list', 'list': ln})
        return {'list': ln, 'added': added, 'already_there': dup, 'count': total, 'summary': s + ' %d item%s now.' % (total, '' if total == 1 else 's')}
    if name == 'get_notes':
        ln = list_name(inp.get('list') or 'notes')
        items = [i['text'] for i in store.items(ln)]
        others = sorted(k for k, v in (store.data.get('lists') or {}).items() if v and k != ln)
        r = {'list': ln, 'count': len(items), 'items': items[:30], 'other_lists': others}
        r['summary'] = ('The %s list is empty.' % ln) if not items else '%s list (%d): %s.' % (ln.capitalize(), len(items), say_list(items, 8))
        return r
    if name == 'remove_note':
        ln = list_name(inp.get('list') or 'notes')
        items = split_items(inp.get('text')) or []
        if not items:
            raise ValueError('text is required (item to remove, or "all")')
        gone, missing = store.remove_items(ln, items)
        ctx['events'].append({'type': 'list', 'list': ln})
        left = len(store.items(ln))
        s = ('Removed %s.' % say_list(gone)) if gone else ''
        if missing:
            s += (' ' if s else '') + 'Not on the %s list: %s.' % (ln, say_list(missing))
        return {'list': ln, 'removed': gone, 'not_found': missing, 'left': left, 'summary': s + ' %d left.' % left}
    if name == 'track_habit':
        hk = habit_key(inp.get('name'))
        today = ctx['now'].date()
        if hk in ('all', 'habits', 'my habits', ''):
            hs = habits_summary(store, ctx)
            if not hk and not hs:
                raise ValueError('name is required')
            return {'habits': hs, 'summary': 'No habits tracked yet.' if not hs else '; '.join(
                '%s: %d-day streak, %d of last 7 days' % (h['name'], h['streak_days'], h['last_7_days']) for h in hs[:6]) + '.'}
        done = inp.get('done')
        if isinstance(done, str):
            done = {'true': True, 'yes': True, 'done': True, 'false': False, 'no': False}.get(done.lower())
        h = store.habit(hk, today.isoformat(), done if isinstance(done, bool) else None)
        st = habit_stats(h, today)
        if done is True:
            s = '%s logged for today. %s' % (hk.capitalize(), ('%d-day streak.' % st['streak_days']) if st['streak_days'] > 1 else 'First one counts.')
        elif done is False:
            s = 'Unmarked %s for today.' % hk
        else:
            s = '%s: %s today, %d of the last 7 days.' % (hk.capitalize(), 'done' if st['done_today'] else 'not yet', st['last_7_days'])
        ctx['events'].append({'type': 'habit', 'name': hk})
        return dict(habit=hk, summary=s, **st)
    if name == 'calc':
        r = calc(inp.get('expr'))
        return {'expr': r['expr'], 'result': r['result'], 'summary': '= %s' % r['result']}
    if name == 'convert':
        return convert(inp.get('value'), inp.get('from'), inp.get('to'), ctx)
    if name == 'get_weather':
        return get_weather(inp.get('place') or ctx.get('city'), inp.get('day') or 'today', ctx.get('mock'))
    if name == 'daily_briefing':
        out = {'date': ctx['now'].strftime('%A %d %B'), 'local_time': ctx['now'].strftime('%H:%M'), 'city': ctx.get('city') or None}
        try:
            w = get_weather(ctx.get('city'), 'today', ctx.get('mock')) if ctx.get('city') else None
            out['weather'] = w['summary'] if w else 'unknown (no city in the profile: ask the user for their city)'
        except ValueError as e:
            out['weather'] = 'unavailable (%s)' % e
        try:
            out['headlines'] = [h['title'] + (' (%s)' % h['source'] if h.get('source') else '') for h in headlines(ctx.get('country'), 3, ctx.get('mock'))]
        except Exception:
            out['headlines'] = []
        end = ctx['now'].replace(hour=23, minute=59, second=59)
        todays = [reminder_view(r, ctx) for r in store.active() if due_local(r, ctx) <= end]
        out['reminders_today'] = ['%s %s' % (x['at'], x['text']) for x in todays[:5]]
        hs = habits_summary(store, ctx)
        out['habit_streaks'] = ['%s %d days' % (h['name'], h['streak_days']) for h in hs if h['streak_days'] >= 2][:3]
        out['intention'] = _today_intention(ctx.get('memories'))
        shop = store.items('shopping')
        if shop:
            out['shopping_items'] = len(shop)
        out['close_with'] = ("Today's one thing: %s." % out['intention']) if out['intention'] else "What's your one thing today?"
        out['summary'] = 'Briefing data ready.'
        return out
    if name == 'get_directions':
        mode = str(inp.get('mode') or 'any').lower()
        mode = mode if mode in ('walk', 'drive', 'transit', 'any') else 'any'
        return get_directions(inp.get('destination'), inp.get('origin') or ctx.get('place'), mode, ctx)
    raise ValueError('unknown tool %s' % name)


def run_tool_text(name, inp, ctx, untrusted_note=''):
    """(tool_result_text, is_error) - compact JSON; web-derived results are wrapped as untrusted data."""
    if not isinstance(inp, dict) or '_invalid_json' in inp:
        return 'Error: INVALID_JSON tool input, please call the tool again with valid arguments', True
    try:
        res = run(name, inp, ctx)
    except ValueError as e:
        return json.dumps({'error': str(e)[:300]}, ensure_ascii=False), True
    except Exception as e:                      # pragma: no cover - never crash the turn
        return json.dumps({'error': 'tool failed: %s' % str(e)[:200]}, ensure_ascii=False), True
    txt = json.dumps(res, ensure_ascii=False, separators=(',', ':'))
    if name in UNTRUSTED_TOOLS and untrusted_note:
        txt = untrusted_note + '\n' + txt
    return txt, False


# ------------------------------------------------------------------ offline mock planner (tests / no key)
_RX_REMIND = re.compile(r'\bremind me\s+(?:(?P<w1>in .+?|at .+?|tomorrow.*?|tonight.*?)\s+(?:to|about)\s+(?P<t1>.+)|(?:to|about)\s+(?P<t2>.+?)\s+(?P<w2>in .+|at .+|tomorrow.*|tonight.*))$', re.I)
_RX_TIMER = re.compile(r'\b(?:set (?:a |an )?)?(?P<d>[\w\s.-]+?)\s+timer(?: for (?P<l>.+))?$|\btimer for (?P<d2>.+?)(?: for (?P<l2>.+))?$', re.I)
_RX_ADD = re.compile(r'\b(?:add|put)\s+(?P<i>.+?)\s+(?:to|on)\s+(?:my |the )?(?P<l>[\w -]+?)(?: list)?$', re.I)
_RX_GET = re.compile(r"\b(?:what'?s|what is|read|show)\s+(?:on\s+)?(?:my |the )?(?P<l>[\w -]+?)\s*list\b", re.I)
_RX_TIP = re.compile(r'(?P<p>\d+(?:\.\d+)?)\s*%\s*(?:tip\s*)?(?:on|of)\s*\$?(?P<v>\d+(?:\.\d+)?)', re.I)
_RX_CONV = re.compile(r'\bconvert\s+(?P<v>[\d.,]+)\s*(?P<a>[a-z$€£°/ ]+?)\s+(?:to|into|in)\s+(?P<b>[a-z$€£°/ ]+)\??$', re.I)
_RX_DIR = re.compile(r'\b(?:how do i get|directions|how can i get|how to get)\s+(?:from\s+(?P<o>.+?)\s+)?to\s+(?P<d>.+?)(?:\s+from\s+(?P<o2>.+?))?\??$', re.I)
_RX_HABIT = re.compile(r'\b(?:i (?:did|finished|completed|went for|had)|log(?:ged)?)\s+(?:my\s+)?(?P<h>[\w ]{3,30}?)(?: today)?[.!]?$', re.I)


def mock_plan(text):
    """Tool calls the mock brain makes for a user line, or [] (not a daily request)."""
    t = _clean(text, 300)
    tl = t.lower().rstrip('?.! ')
    if not t or re.match(r'^\s*(GESTURE|REMINDER)\b', t):
        return []
    m = _RX_REMIND.search(tl)
    if m:
        return [('set_reminder', {'text': (m.group('t1') or m.group('t2')).strip(), 'when': (m.group('w1') or m.group('w2')).strip()})]
    if re.search(r'\b(briefing|brief me)\b', tl):
        return [('daily_briefing', {})]
    if re.search(r'\b(what reminders|my reminders|list (my )?reminders|any reminders)\b', tl):
        return [('list_reminders', {})]
    if re.search(r'\bcancel\b.*\b(reminder|timer)\b', tl):
        return [('cancel_reminder', {'text': 'timer' if 'timer' in tl else ''})]
    m = _RX_TIMER.search(tl)
    if m and 'timer' in tl:
        d = parse_duration((m.group('d') or m.group('d2') or '').replace('-', ' '))
        if d:
            return [('set_timer', {'seconds': int(d), 'label': (m.group('l') or m.group('l2') or '').strip()})]
    m = _RX_ADD.search(tl)
    if m and re.search(r'list|shopping|todo|to-do|notes?', tl):
        return [('add_note', {'text': re.sub(r'\s+and\s+', ', ', m.group('i')), 'list': m.group('l')})]
    m = _RX_GET.search(tl)
    if m:
        return [('get_notes', {'list': m.group('l')})]
    m = _RX_TIP.search(tl)
    if m:
        return [('calc', {'expr': '%s%% of %s' % (m.group('p'), m.group('v'))}), ('calc', {'expr': '%s * (1 + %s/100)' % (m.group('v'), m.group('p'))})]
    m = re.match(r"^(?:what'?s|what is|calculate|compute)\s+(?P<e>[\d\s.+\-*/x×÷^()%]+(?:\s*(?:of|percent)\s*[\d.]+)?)$", tl)
    if m and re.search(r'\d\s*[-+*/x×÷^%]', m.group('e')):
        return [('calc', {'expr': m.group('e')})]
    m = _RX_CONV.search(tl)
    if m:
        return [('convert', {'value': m.group('v'), 'from': m.group('a').strip(), 'to': m.group('b').strip()})]
    if re.search(r'\b(weather|forecast)\b', tl) and not re.search(r'\bin [a-z]+', tl.split('weather')[-1] or ''):
        return [('get_weather', {})]
    m = _RX_DIR.search(tl)
    if m:
        return [('get_directions', {'origin': (m.group('o') or m.group('o2') or '').strip(), 'destination': m.group('d').strip(), 'mode': 'any'})]
    m = _RX_HABIT.search(tl)
    if m and re.search(r'\b(workout|run|walk|meditat|stretch|read|water|journal|yoga|gym|habit)', m.group('h')):
        return [('track_habit', {'name': m.group('h').strip(), 'done': True})]
    return []


def mock_answer(user_q, results):
    """JSON turn the mock brain gives after its tool round: speaks the tool summaries (max 3 sentences)."""
    speak, hud = [], []
    for name, res, err in results:
        if err:
            speak.append("I couldn't do that: %s." % (res.get('error') or 'error').rstrip('.'))
            continue
        if name == 'calc':
            speak.append('That comes to %s.' % res['result'])
        elif name == 'daily_briefing':
            speak.append('Good morning! %s' % (res.get('weather') or '').split(';')[0].rstrip('.') + '.')
            if res.get('headlines'):
                speak.append('Top story: %s.' % res['headlines'][0].rstrip('.'))
            speak.append("What's your one thing for today?" if not res.get('intention') else 'Your one thing today: %s.' % res['intention'])
            hud = [{'kind': 'card', 'text': ' '.join((res.get('weather') or '').split()[:8])}] + \
                  [{'kind': 'checklist', 'text': x} for x in (res.get('reminders_today') or [])[:1]]
        else:
            speak.append(res.get('summary') or 'Done.')
        if name in ('set_reminder', 'set_timer'):
            hud = [{'kind': 'tip', 'text': '%s %s' % (res.get('at', ''), res.get('text', ''))}]
        elif name == 'get_notes' and res.get('items'):
            hud = [{'kind': 'checklist', 'text': x} for x in res['items'][:3]]
        elif name == 'convert':
            hud = [{'kind': 'card', 'text': res.get('result', '')}]
        elif name == 'get_directions':
            hud = [{'kind': 'step', 'text': 'Drive ~%s' % fmt_dur((res.get('drive_min_no_traffic') or 0) * 60)}] if res.get('drive_min_no_traffic') else []
    sp = ' '.join(speak[:3])
    return {'speak': sp, 'hud': hud[:3], 'coach': 'main', 'mascot': {'emotion': 'happy', 'gesture': 'nod'},
            'exercise': None, 'remember': [], 'followup_s': None, 'safety': None}
