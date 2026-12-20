"""Explainer animations (v0.6): the optional "visual" key of a turn. The model describes a small scene of everyday objects
(drawn + animated on the device by web/visual.js); this module holds the prompt rules and a server-side normaliser that
mirrors visual.js sanitize() (both clamp everything; the device never trusts the server either).
"""
import re

MAX_OBJ, MAX_LINK, MAX_CHART, MAX_STEP = 8, 10, 3, 6
STATE_BOOL = ('on', 'open', 'bad', 'locked')
STATE_NUM = ('value', 'level', 'hour')
CHARTS = ('bars', 'pie', 'numberline', 'equation', 'text')
COLOURS = ('mint', 'gold', 'coral', 'sky', 'violet', 'white', 'grey', 'red', 'green', 'blue', 'yellow', 'orange', 'brown', 'black', 'pink')

PROMPT = """EXPLAINER ANIMATION (optional key "visual"): when a picture makes an answer much easier to understand (how something
works, a process or cause-and-effect, a comparison, a fraction / sum / equation, money over time, the body, a daily routine),
add "visual": a tiny scene of EVERYDAY OBJECTS that the device draws and animates beside you while you speak. Skip it for
small talk, emotional support, yes/no facts, safety turns and while driving. Keep it simple: 2-5 objects, 2-4 steps.
"visual": {"title": "<= 6 words",
  "objects": [{"id": "short_id", "obj": "<any everyday noun: kettle, lungs, piggy bank, car, phone, brain, tooth, sun, plant...>",
               "label": "<= 3 words", "means": "optional analogy, <= 3 words", "x": 0..1, "y": 0..1 (optional), "hidden": true|false,
               "state": {"on": bool, "open": bool, "bad": bool (red glow + shake = the problem), "value": number, "text": "<= 10 chars",
                         "state": "red|amber|green" (traffic light only)}}],
  "links": [{"from": "id", "to": "id", "label": "<= 3 words", "style": "flow|plain|broken", "at": step}],
  "charts": [{"type": "bars", "values": [..], "labels": [..], "x", "y", "w", "at"} | {"type": "pie", "parts": n, "filled": k, ...} |
             {"type": "numberline", "from", "to", "marks": [..], ...} | {"type": "equation", "lines": ["2x+3=11","2x=8","x=4"], ...} |
             {"type": "text", "text": "...", ...}],
  "steps": [{"focus": "id", "caption": "<= 8 words", "show": ["id"], "hide": ["id"], "set": {"id": {"on": true, "x": 0.7, "bad": false}}}]}
- Step i plays while sentence i of "speak" is said, so write one step per spoken sentence (max 4). "set" switches objects on,
  marks the problem (bad), fixes it (bad false) or MOVES an object (x / y). Use "hidden": true + "show" to reveal a result.
- Use real, concrete nouns the user knows. Analogies are welcome: "means" puts "kettle = heart" style labels under objects.
- Charts only for numbers that matter; at most 3. Never put long text in a visual; speak carries the explanation."""


def _num(v, lo, hi, d):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return d
    return d if n != n else min(hi, max(lo, n))


def _str(v, n):
    return re.sub(r'[\x00-\x1f]', ' ', str(v if v is not None else '')).strip()[:n]


def _id(v):
    s = re.sub(r'[^a-z0-9_-]', '', _str(v, 24).lower())
    return s or None


def _state(s):
    out = {}
    if not isinstance(s, dict):
        return out
    for k in STATE_BOOL:
        if k in s:
            out[k] = bool(s[k])
    for k in STATE_NUM:
        if k in s:
            out[k] = _num(s[k], -1e6, 1e6, 0)
    if 'text' in s:
        out['text'] = _str(s['text'], 12)
    if s.get('state') in ('red', 'amber', 'green', 'redamber'):
        out['state'] = s['state']
    if s.get('color') in COLOURS:
        out['color'] = s['color']
    for k, lo, hi in (('x', 0.04, 0.96), ('y', 0.06, 0.94)):
        if k in s:
            out[k] = _num(s[k], lo, hi, 0.5)
    if 'hide' in s:
        out['hide'] = bool(s['hide'])
    return out


def normalise(v):
    """Clamp a model 'visual' to the contract; None when there is nothing drawable."""
    if not isinstance(v, dict):
        return None
    out = {'title': _str(v.get('title'), 60), 'objects': [], 'links': [], 'charts': [], 'steps': []}
    ids = set()
    for i, o in enumerate((v.get('objects') or [])[:MAX_OBJ] if isinstance(v.get('objects'), list) else []):
        if isinstance(o, str):
            o = {'obj': o}
        if not isinstance(o, dict):
            continue
        name = _str(o.get('obj') or o.get('object') or o.get('label'), 40)
        if not name:
            continue
        oid = _id(o.get('id')) or _id(name) or 'o%d' % i
        while oid in ids:
            oid += '_'
        ids.add(oid)
        item = {'id': oid, 'obj': name, 'label': _str(o.get('label') if o.get('label') is not None else name, 28)}
        if o.get('means'):
            item['means'] = _str(o['means'], 28)
        for k, lo, hi in (('x', 0.04, 0.96), ('y', 0.06, 0.94)):
            if k in o:
                item[k] = _num(o[k], lo, hi, 0.5)
        if o.get('hidden'):
            item['hidden'] = True
        st = _state(o.get('state'))
        if st:
            item['state'] = st
        out['objects'].append(item)
    for l in (v.get('links') or [])[:MAX_LINK] if isinstance(v.get('links'), list) else []:
        if not isinstance(l, dict):
            continue
        a, b = _id(l.get('from')), _id(l.get('to'))
        if a in ids and b in ids and a != b:
            out['links'].append({'from': a, 'to': b, 'label': _str(l.get('label'), 24),
                                 'style': l.get('style') if l.get('style') in ('flow', 'plain', 'broken') else 'flow',
                                 'at': int(_num(l.get('at'), 0, MAX_STEP, 0))})
    for c in (v.get('charts') or [])[:MAX_CHART] if isinstance(v.get('charts'), list) else []:
        if isinstance(c, dict) and c.get('type') in CHARTS:
            keep = {k: c[k] for k in ('type', 'x', 'y', 'w', 'h', 'at', 'color', 'values', 'labels', 'parts', 'filled', 'from', 'to',
                                      'marks', 'lines', 'text', 'size') if k in c}
            out['charts'].append(keep)                      # the device clamps every field (visual.js sanitize)
    for s in (v.get('steps') or [])[:MAX_STEP] if isinstance(v.get('steps'), list) else []:
        if not isinstance(s, dict):
            continue
        st = {'caption': _str(s.get('caption') or s.get('say'), 60)}
        f = _id(s.get('focus'))
        if f in ids:
            st['focus'] = f
        for k in ('show', 'hide'):
            lst = [x for x in (_id(y) for y in (s.get(k) or []) if isinstance(s.get(k), list)) if x in ids]
            if lst:
                st[k] = lst
        if isinstance(s.get('set'), dict):
            sets = {_id(k): _state(x) for k, x in s['set'].items() if _id(k) in ids}
            if sets:
                st['set'] = sets
        out['steps'].append(st)
    if not out['objects'] and not out['charts']:
        return None
    return out
