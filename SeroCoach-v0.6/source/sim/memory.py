"""Sero Coach simulator - local memory ("What my coach knows about me").

Same pattern as the DeltaV Mentor learned notes: JSONL file, word-set dedupe, keyword-overlap retrieval.
"""
import datetime, hashlib, json, os, re, threading, time

KINDS = ('goal', 'preference', 'fact', 'win', 'avoid')
_W = re.compile(r'[a-z0-9][a-z0-9\-\']{2,}')
_STOP = set(('the and for with that this what how why are you your from have has was were can not but all any its into '
             'about then than them they will would should could does did just like really very want wants user my me '
             'i\'m im our out get got some more less too also when where who which there here been being').split())


def words(t):
    return {w.strip("'") for w in _W.findall(str(t or '').lower())} - _STOP - {''}


class Memory:
    def __init__(self, path):
        self.path = path
        # re-entrant: add/delete/edit call all() under the lock. Readers take it too, so a delete/edit never os.replace()s
        # memory.jsonl while a turn or GET /api/memory has it open (PermissionError on Windows) or reads it half-written.
        self.lock = threading.RLock()

    def all(self):
        try:
            with self.lock, open(self.path, encoding='utf-8') as fh:
                out = []
                for line in fh:
                    line = line.strip()
                    if line:
                        try:
                            out.append(json.loads(line))
                        except ValueError:
                            pass
                return out
        except FileNotFoundError:
            return []

    def _write(self, items):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + '.part'
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.writelines(json.dumps(n, ensure_ascii=False) + '\n' for n in items)
        os.replace(tmp, self.path)

    @staticmethod
    def _dupe(a, b):
        wa, wb = words(a), words(b)
        if not wa or not wb:
            return str(a).strip().lower() == str(b).strip().lower()
        if wa == wb:
            return True
        small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
        return len(small) >= 3 and len(small & big) / len(small) >= 0.85   # near-identical restatement

    def add(self, item, source='coach'):
        """Add {kind,text}. Returns the stored note, or None when empty / already known."""
        if not isinstance(item, dict):
            return None
        text = re.sub(r'\s+', ' ', str(item.get('text') or '')).strip()[:160]
        if not text:
            return None
        kind = str(item.get('kind') or 'fact').lower()
        kind = kind if kind in KINDS else 'fact'
        note = {'id': hashlib.sha1((text + str(time.time())).encode()).hexdigest()[:12], 'kind': kind, 'text': text,
                'at': datetime.datetime.now().isoformat(timespec='seconds'), 'source': source}
        with self.lock:
            items = self.all()
            if any(self._dupe(n.get('text'), text) for n in items):
                return None
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(note, ensure_ascii=False) + '\n')
        return note

    def delete(self, nid):
        with self.lock:
            items = self.all()
            keep = [n for n in items if n.get('id') != nid]
            if len(keep) == len(items):
                return False
            self._write(keep)
        return True

    def edit(self, nid, text=None, kind=None):
        with self.lock:
            items = self.all()
            hit = None
            for n in items:
                if n.get('id') == nid:
                    if text:
                        n['text'] = re.sub(r'\s+', ' ', str(text)).strip()[:160]
                    if kind in KINDS:
                        n['kind'] = kind
                    hit = n
            if hit:
                self._write(items)
        return hit

    def clear(self):
        with self.lock:
            self._write([])

    def relevant(self, query, k=8):
        """Keyword-matched memories for the prompt. Goals/preferences/avoid apply broadly, so they score a bonus."""
        q = words(query)
        scored = []
        for n in self.all():
            ov = len(q & words(n.get('text')))
            kind = n.get('kind')
            bonus = 1 if kind in ('preference', 'avoid', 'goal') else 0
            if ov >= 1 or bonus:
                scored.append((ov * 2 + bonus, n.get('at', ''), n))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [n for _, _, n in scored[:k]]


# ------------------------------------------------------------------ anti-repeat: what the coach already said (DESIGN 10.2)
_SW = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def shingles(text, k=2):
    ws = _SW.findall(str(text or '').lower().replace('’', "'"))
    if len(ws) < k:
        return set(ws)
    return {' '.join(ws[i:i + k]) for i in range(len(ws) - k + 1)}


def _jac(a, b):
    return len(a & b) / float(len(a | b)) if a and b else 0.0


def _sentences(text):
    return [s for s in re.split(r'(?<=[.!?])\s+', str(text or '').strip()) if len(s.split()) >= 6]


def similarity(a, b):
    """Word-bigram Jaccard of the two lines; a re-used full sentence (>= 6 words) counts as well."""
    best = _jac(shingles(a), shingles(b))
    for sa in _sentences(a):
        ha = shingles(sa)
        for sb in _sentences(b):
            best = max(best, _jac(ha, shingles(sb)))
    return best


class SaidLog:
    """Last `per_session` spoken lines per session (RAM) + every line said today (said_today.jsonl, survives restarts).
    Entries from earlier days are dropped on load / on the first write of a new day."""

    def __init__(self, path, per_session=30, daily_cap=400):
        self.path, self.per_session, self.daily_cap = path, per_session, daily_cap
        self.lock = threading.Lock()
        self.sessions = {}
        self.day = None
        self.daily = []
        self._load()

    @staticmethod
    def _today():
        return datetime.date.today().isoformat()

    def _load(self):
        self.day, self.daily = self._today(), []
        stale = False
        try:
            with open(self.path, encoding='utf-8') as fh:
                for line in fh:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e.get('date') == self.day and e.get('speak'):
                        self.daily.append(e)
                    else:
                        stale = True
        except OSError:
            return
        self.daily = self.daily[-self.daily_cap:]
        if stale:
            self._rewrite()

    def _rewrite(self):
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        with open(self.path + '.part', 'w', encoding='utf-8') as fh:
            fh.writelines(json.dumps(e, ensure_ascii=False) + '\n' for e in self.daily)
        os.replace(self.path + '.part', self.path)

    def _roll(self):
        if self.day != self._today():
            self.day, self.daily = self._today(), []
            self.sessions = {k: [] for k in self.sessions}
            self._rewrite()

    def add(self, session, speak, coach='main'):
        speak = re.sub(r'\s+', ' ', str(speak or '')).strip()
        if not speak:
            return
        with self.lock:
            self._roll()
            s = self.sessions.setdefault(str(session), [])
            s.append(speak)
            del s[:-self.per_session]
            e = {'date': self.day, 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'session': str(session),
                 'coach': coach, 'speak': speak}
            self.daily.append(e)
            del self.daily[:-self.daily_cap]
            try:
                os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
                with open(self.path, 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(e, ensure_ascii=False) + '\n')
            except OSError:
                pass

    def recent(self, session, n=None):
        """Session lines + today's lines from anywhere (oldest first, de-duplicated)."""
        with self.lock:
            self._roll()
            lines = [e['speak'] for e in self.daily] + list(self.sessions.get(str(session), []))
        out, seen = [], set()
        for l in reversed(lines):
            k = l.lower()
            if k not in seen:
                seen.add(k)
                out.append(l)
        out.reverse()
        return out[-n:] if n else out

    def match(self, session, speak):
        """(best similarity, that line) against the recent lines."""
        best, line = 0.0, None
        for l in self.recent(session):
            s = similarity(speak, l)
            if s > best:
                best, line = s, l
        return best, line

    def similar(self, session, speak, thr=0.3, n=10):
        """Lines to list in an anti-repeat note: the most similar ones first, then the latest ones."""
        rec = self.recent(session)
        scored = sorted(((similarity(speak, l), i, l) for i, l in enumerate(rec)), reverse=True)
        pick = [l for s, _, l in scored if s >= thr][:n]
        for l in reversed(rec):
            if len(pick) >= n:
                break
            if l not in pick:
                pick.append(l)
        return pick

    def reset_session(self, session):
        with self.lock:
            self.sessions.pop(str(session), None)
