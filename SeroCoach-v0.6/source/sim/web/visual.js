// Sero Coach - animated explainer scenes (v0.6). A turn may carry an optional "visual": a small declarative scene that this file
// plays on a canvas panel next to the mentor, in step with the spoken sentences. It is DATA, never code: only the parts below
// exist, numbers are clamped, text is drawn as text, so a reply can never run script or load anything. Same file in the PC
// simulator and in the glasses WebView.
//
//   window.SeroVisual = { show(visual, opts) -> bool, stepTo(i), next(), clear(), sanitize(v), demo(name), active(), DEMOS }
//
// visual = { title, objects:[...], links:[...], charts:[...], steps:[...] }   (coordinates: 0..1 of the panel, y down)
//   object : {id, obj:"kettle" | any everyday noun, label?, means?, x?, y?, size?(0.5..2), state?{on,open,bad,value,text,level,
//             color,locked,hour,flow}}  -> 65 hand-drawn animated objects (visual_objects.js), any other noun = its picture
//             (visual_icons.js, ~2,800 names), unknown = a labelled box
//   link   : {from, to, label?, style?:"flow"|"plain"|"broken"}  -> arrow; "flow" sends moving dots along it
//   chart  : {type:"bars", values, labels?} | {type:"pie", parts, filled} | {type:"numberline", from, to, marks?} |
//            {type:"equation", lines} | {type:"text", text}   each with x, y (0..1), w?, at? (step index it appears)
//   step   : {say?, focus?:id, set?:{id:{...state, x?, y?, hide?}}, show?:[ids], hide?:[ids], caption?}
//            step i plays while sentence i is spoken; set changes state (switch on, open, mark bad) or MOVES the object.
import { OBJ, ALIAS } from './visual_objects.js';
import { ICONS } from './visual_icons.js';

const MAX_OBJ = 10, MAX_LINK = 12, MAX_CHART = 4, MAX_STEP = 8, MAX_TXT = 40;
const STATE_KEYS = ['on', 'open', 'bad', 'locked', 'ring', 'boil', 'spin', 'bolt'], STATE_VALS = ['value', 'level', 'hour', 'flow', 'day', 'month'];
const PALETTE = { mint: '#8CF0C9', gold: '#C6A35C', coral: '#F2836B', sky: '#6BB8F2', violet: '#B39DFF', white: '#F4F1EA', grey: '#9AA0A6',
  red: '#e5484d', green: '#3fae5a', blue: '#2d8cf0', yellow: '#ffd166', orange: '#f29a38', brown: '#8a5a3a', black: '#1b2a36', pink: '#ff8fb1' };
const num = (v, a, b, d) => { const n = Number(v); return Number.isFinite(n) ? Math.min(b, Math.max(a, n)) : d; };
const str = (v, n = MAX_TXT) => String(v == null ? '' : v).replace(/[\u0000-\u001f]/g, ' ').trim().slice(0, n);
const id = v => str(v, 24).toLowerCase().replace(/[^a-z0-9_-]/g, '') || null;
const col = (c, d) => { const s = String(c || '').trim().toLowerCase(); return PALETTE[s] || (/^#([0-9a-f]{3}|[0-9a-f]{6})$/.test(s) ? s : d); };

function cleanState(s) {
  const o = {};
  if (!s || typeof s !== 'object') return o;
  for (const k of STATE_KEYS) if (k in s) o[k] = !!s[k];
  for (const k of STATE_VALS) if (k in s) o[k] = num(s[k], -1e6, 1e6, 0);
  if ('text' in s) o.text = str(s.text, 12);
  if (['red', 'amber', 'green', 'redamber'].includes(s.state)) o.state = s.state;          // traffic light
  if ('color' in s) { const c = col(s.color, null); if (c) o.color = c; }
  if ('x' in s) o.x = num(s.x, 0.04, 0.96, 0.5);
  if ('y' in s) o.y = num(s.y, 0.06, 0.94, 0.5);
  if ('hide' in s) o.hide = !!s.hide;
  if ('size' in s) o.size = num(s.size, 0.4, 2.2, 1);
  return o;
}

// multi-word names that should use a hand-drawn object (they would otherwise hit a plainer emoji first)
const DRAWN_PHRASE = { piggybank: 'piggy', moneybox: 'piggy', alarmclock: 'clock', lightbulb: 'bulb', teacup: 'cup', coffeecup: 'cup',
  shoppingcart: 'cart', shoppingbag: 'bag', mobilephone: 'phone', cellphone: 'phone', postbox: 'mailbox', desklamp: 'lamp' };
const sing = w => w.length > 3 ? w.replace(/ies$/, 'y').replace(/([^s])s$/, '$1') : w;

// picture for a noun, on WHOLE words only (so "brain" never becomes the drawn "rain" cloud):
//   1. the whole name is a drawn object or its alias  ("kettle", "washing machine", "piggy bank")
//   2. the whole name is an emoji name                 ("person walking", "stethoscope", "hot beverage")
//   3. one word of it is a drawn object / alias        ("cups of coffee" -> cup, "old car" -> car)
//   4. one word (or word pair) of it is an emoji name  ("blood cells" -> drop of blood ...)
//   null -> a labelled box
export function pictureFor(name) {
  const k = String(name || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
  if (!k) return null;
  const whole = DRAWN_PHRASE[k.replace(/ /g, '')] || exactDrawn(k.replace(/ /g, '')) || exactDrawn(sing(k).replace(/ /g, ''));
  if (whole) return { kind: 'drawn', key: whole };
  if (ICONS[k]) return { kind: 'icon', ch: ICONS[k] };
  const ks = k.split(' ').map(sing).join(' ');
  if (ICONS[ks]) return { kind: 'icon', ch: ICONS[ks] };
  const ws = ks.split(' ');
  for (let i = ws.length - 1; i >= 0; i--) { const d = exactDrawn(ws[i]); if (d) return { kind: 'drawn', key: d }; }   // the head noun is usually last
  for (let n = Math.min(3, ws.length - 1); n >= 1; n--) for (let i = ws.length - n; i >= 0; i--) {
    const p = ws.slice(i, i + n).join(' ');
    if (ICONS[p]) return { kind: 'icon', ch: ICONS[p] };
  }
  return null;
}
// drawn object id for an exact word (object name or one of its aliases), never a substring
function exactDrawn(w) {
  if (!w) return null;
  if (OBJ[w]) return w;
  return Object.prototype.hasOwnProperty.call(ALIAS, w) && OBJ[ALIAS[w]] ? ALIAS[w] : null;
}

// ---- validation: unknown parts are dropped, everything kept is bounded
export function sanitize(v) {
  if (!v || typeof v !== 'object') return null;
  const out = { title: str(v.title, 60), objects: [], links: [], charts: [], steps: [] };
  const ids = new Set();
  for (const [i, o] of (Array.isArray(v.objects) ? v.objects : []).slice(0, MAX_OBJ).entries()) {
    if (!o || (typeof o !== 'object' && typeof o !== 'string')) continue;
    const it = typeof o === 'string' ? { obj: o } : o;
    const name = str(it.obj || it.object || it.label || it.name, 40);
    if (!name) continue;
    let oid = id(it.id) || id(name) || 'o' + i;
    while (ids.has(oid)) oid += '_';
    ids.add(oid);
    const st = cleanState(it.state);
    out.objects.push({ id: oid, obj: name, label: str(it.label != null ? it.label : name, 28), means: str(it.means, 28),
      x: 'x' in it ? num(it.x, 0.04, 0.96, 0.5) : null, y: 'y' in it ? num(it.y, 0.06, 0.94, 0.5) : null,
      size: num(it.size, 0.4, 2.2, 1), state: st, hidden: !!it.hidden, pic: pictureFor(name) });
  }
  for (const l of (Array.isArray(v.links) ? v.links : []).slice(0, MAX_LINK)) {
    if (!l || typeof l !== 'object') continue;
    const a = id(l.from), b = id(l.to);
    if (!ids.has(a) || !ids.has(b) || a === b) continue;
    out.links.push({ from: a, to: b, label: str(l.label, 24), style: ['flow', 'plain', 'broken'].includes(l.style) ? l.style : 'flow', at: Math.round(num(l.at, 0, MAX_STEP, 0)) });
  }
  for (const c of (Array.isArray(v.charts) ? v.charts : []).slice(0, MAX_CHART)) {
    if (!c || typeof c !== 'object') continue;
    const base = { type: c.type, x: num(c.x, 0, 1, 0.5), y: num(c.y, 0, 1, 0.5), w: num(c.w, 0.1, 1, 0.4), at: Math.round(num(c.at, 0, MAX_STEP, 0)), color: col(c.color, PALETTE.mint) };
    if (c.type === 'bars') {
      const vals = (Array.isArray(c.values) ? c.values : []).slice(0, 8).map(x => num(x, -1e9, 1e9, 0));
      if (vals.length) out.charts.push(Object.assign(base, { values: vals, labels: (Array.isArray(c.labels) ? c.labels : []).slice(0, 8).map(s => str(s, 10)), h: num(c.h, 0.1, 1, 0.35) }));
    } else if (c.type === 'pie') {
      const parts = Math.round(num(c.parts, 1, 12, 4));
      out.charts.push(Object.assign(base, { parts, filled: Math.round(num(c.filled, 0, parts, 1)) }));
    } else if (c.type === 'numberline') {
      const from = num(c.from, -1e6, 1e6, 0), to = num(c.to, -1e6, 1e6, 10);
      if (to > from) out.charts.push(Object.assign(base, { from, to, marks: (Array.isArray(c.marks) ? c.marks : []).slice(0, 6).map(m => num(m, from, to, from)) }));
    } else if (c.type === 'equation') {
      const lines = (Array.isArray(c.lines) ? c.lines : []).slice(0, 5).map(s => str(s, 40)).filter(Boolean);
      if (lines.length) out.charts.push(Object.assign(base, { lines }));
    } else if (c.type === 'text') {
      const t = str(c.text, 48);
      if (t) out.charts.push(Object.assign(base, { text: t, size: num(c.size, 0.5, 2, 1) }));
    }
  }
  for (const s of (Array.isArray(v.steps) ? v.steps : []).slice(0, MAX_STEP)) {
    if (!s || typeof s !== 'object') continue;
    const set = {};
    if (s.set && typeof s.set === 'object') for (const [k, st] of Object.entries(s.set)) { const oid = id(k); if (ids.has(oid)) set[oid] = cleanState(st); }
    const list = a => (Array.isArray(a) ? a : []).map(id).filter(x => ids.has(x));
    out.steps.push({ focus: ids.has(id(s.focus)) ? id(s.focus) : null, set, show: list(s.show), hide: list(s.hide), caption: str(s.caption || s.say, 60) });
  }
  if (!out.objects.length && !out.charts.length) return null;
  if (!out.steps.length) out.steps.push({ focus: null, set: {}, show: [], hide: [], caption: '' });
  return out;
}

// ---- layout: objects without x/y go on one or two rows
// Objects never overlap each other or a chart: with charts the objects get the left part of the panel and the charts are
// re-flowed into the right part; then any two objects closer than one object-width are pushed apart (a few relaxation passes).
function layout(objs, charts) {
  const hasChart = charts.some(c => c.type !== 'text'), xmax = hasChart && objs.length ? 0.48 : 1;
  const free = objs.filter(o => o.x == null || o.y == null), n = free.length, rows = n > 4 || (hasChart && n > 2) ? 2 : 1, per = Math.ceil(n / rows) || 1;
  free.forEach((o, i) => {
    const r = Math.floor(i / per), c = i % per, cnt = r === rows - 1 ? n - per * (rows - 1) : per;
    if (o.x == null) o.x = (c + 0.5) / cnt * xmax;
    if (o.y == null) o.y = rows === 1 ? 0.5 : (r ? 0.74 : 0.3);
  });
  if (hasChart && objs.length) {
    objs.forEach(o => { o.x = 0.06 + (o.x * 0.42); });                       // squeeze the model's x into the left half
    // charts side by side in the right half; bars / number lines / equations sit lower so their labels fit
    const cs = charts.filter(c => c.type !== 'text'), k = cs.length;
    cs.forEach((c, i) => { c.w = Math.min(c.w, 0.44 / k); c.x = 0.52 + (i + 0.5) * 0.46 / k; c.y = c.type === 'bars' ? 0.8 : c.type === 'equation' ? 0.28 : 0.46; });
  }
  // keep objects (and their labels) apart. The canvas is ~1.85:1 and objects sit in 86% of its height, so 1 unit of x is
  // ~2.15 units of y; an object with its label is ~0.45 of the height tall.
  const AX = 2.15, minD = objs.length > 4 ? 0.36 : 0.46;
  for (let pass = 0; pass < 40; pass++) {
    let moved = false;
    for (let i = 0; i < objs.length; i++) for (let j = i + 1; j < objs.length; j++) {
      const a = objs[i], b = objs[j], dx = (b.x - a.x) * AX, dy = b.y - a.y, d = Math.hypot(dx, dy);
      if (d >= minD) continue;
      const push = (minD - d) / 2 + 0.002, ux = d ? dx / d : 1, uy = d ? dy / d : 0;
      a.x -= ux * push / AX; b.x += ux * push / AX; a.y -= uy * push; b.y += uy * push; moved = true;
    }
    objs.forEach(o => { o.x = Math.min(hasChart ? 0.5 : 0.92, Math.max(0.08, o.x)); o.y = Math.min(0.78, Math.max(0.22, o.y)); });
    if (!moved) break;
  }
}

// ---- drawing helpers
function rr(x, X, Y, W, H, r) { x.beginPath(); if (x.roundRect) x.roundRect(X, Y, W, H, r); else x.rect(X, Y, W, H); }
function txt(x, s, X, Y, c, size, w, align) { x.fillStyle = c; x.font = (w || 600) + ' ' + size + 'px system-ui,Segoe UI,Arial'; x.textAlign = align || 'center'; x.textBaseline = 'middle'; x.fillText(s, X, Y); }
function pill(x, s, X, Y, size, on) {
  x.font = (on ? 700 : 600) + ' ' + size + 'px system-ui,Segoe UI,Arial';
  const w = Math.min(x.measureText(s).width + size, size * 15), h = size * 1.6;      // long labels are cut, never wider than ~1.5 objects
  x.fillStyle = on ? 'rgba(255,209,102,.95)' : 'rgba(8,26,38,.86)'; rr(x, X - w / 2, Y - h / 2, w, h, h / 2); x.fill();
  let t = s; while (t.length > 3 && x.measureText(t).width > w - size * 0.8) t = t.slice(0, -2);
  if (t !== s) t = t.slice(0, -1) + '…';
  txt(x, t, X, Y + 0.5, on ? '#2a1d00' : '#eaf6f8', size, on ? 700 : 600);
}
const ease = t => t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
const fmtN = n => Math.abs(n) >= 1000 ? Math.round(n).toLocaleString() : String(Math.round(n * 100) / 100);

function drawObject(x, o, S, T, unit) {
  const st = o.st, sz = unit * (st.size || o.size), bad = st.bad, on = st.on;
  x.save(); x.translate(S.px, S.py);
  if (S.focus) { x.save(); x.shadowColor = '#ffd166'; x.shadowBlur = 22; x.beginPath(); x.arc(0, 0, 54 * sz, 0, Math.PI * 2);
    x.strokeStyle = 'rgba(255,209,102,' + (0.55 + 0.35 * Math.sin(T * 5)) + ')'; x.lineWidth = 3; x.stroke(); x.restore(); }
  if (bad) { const sh = Math.sin(T * 30) * 2 * sz; x.translate(sh, 0); x.save(); x.shadowColor = '#ff6b5e'; x.shadowBlur = 20; x.beginPath(); x.arc(0, 0, 48 * sz, 0, Math.PI * 2); x.fillStyle = 'rgba(255,107,94,.13)'; x.fill(); x.restore(); }
  const bob = S.focus ? Math.sin(T * 3) * 3 * sz : 0;
  x.translate(0, bob); x.scale(sz * S.pop, sz * S.pop);
  if (o.pic && o.pic.kind === 'drawn') { try { OBJ[o.pic.key](x, st, T); } catch (e) { box(x, o); } }
  else if (o.pic && o.pic.kind === 'icon') {
    if (on) { x.save(); x.shadowColor = '#ffe28a'; x.shadowBlur = 26; }
    x.font = '74px "Segoe UI Emoji","Apple Color Emoji","Noto Color Emoji",sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
    x.globalAlpha = st.open === false ? 0.6 : 1; x.fillText(o.pic.ch, 0, 4); x.globalAlpha = 1;
    if (on) x.restore();
    if ('value' in st || st.text) txt(x, st.text || fmtN(st.value), 0, 46, '#b8ffd6', 13, 800);
  } else box(x, o);
  x.restore();
  const lab = o.label + (o.means ? '  =  ' + o.means : '');
  if (lab) pill(x, lab, S.px, S.py + 58 * sz + 4, Math.max(10, 12.5 * unit), S.focus);
}
function box(x, o) { rr(x, -38, -26, 76, 52, 10); x.fillStyle = 'rgba(140,240,201,.12)'; x.fill(); x.strokeStyle = '#8CF0C9'; x.lineWidth = 1.5; x.stroke(); txt(x, str(o.obj, 12), 0, 0, '#F4F1EA', 12, 700); }

function drawLink(x, l, a, b, T, unit, hot) {
  const dx = b.px - a.px, dy = b.py - a.py, d = Math.hypot(dx, dy) || 1, ux = dx / d, uy = dy / d, ra = 54 * unit * a.sz, rb = 54 * unit * b.sz;
  if (d < ra + rb + 8) return;
  const x0 = a.px + ux * ra, y0 = a.py + uy * ra, x1 = b.px - ux * rb, y1 = b.py - uy * rb, broken = l.style === 'broken';
  x.strokeStyle = broken ? 'rgba(255,107,94,.7)' : hot ? '#ffd166' : 'rgba(127,247,225,.6)'; x.lineWidth = hot ? 3 : 2;
  x.setLineDash(broken ? [4, 6] : l.style === 'flow' ? [8, 6] : []); x.lineDashOffset = l.style === 'flow' ? -T * 30 : 0;
  x.beginPath(); x.moveTo(x0, y0); x.lineTo(x1, y1); x.stroke(); x.setLineDash([]);
  const an = Math.atan2(y1 - y0, x1 - x0); x.fillStyle = x.strokeStyle; x.beginPath(); x.moveTo(x1, y1);
  x.lineTo(x1 - Math.cos(an - 0.4) * 11, y1 - Math.sin(an - 0.4) * 11); x.lineTo(x1 - Math.cos(an + 0.4) * 11, y1 - Math.sin(an + 0.4) * 11); x.fill();
  if (l.style === 'flow') for (let k = 0; k < 2; k++) { const p = (T * 0.55 + k / 2) % 1; x.beginPath(); x.arc(x0 + (x1 - x0) * p, y0 + (y1 - y0) * p, 3.6, 0, Math.PI * 2); x.fillStyle = '#fff'; x.fill(); }
  if (broken) { const mx = (x0 + x1) / 2, my = (y0 + y1) / 2; x.strokeStyle = '#ff6b5e'; x.lineWidth = 3; x.beginPath(); x.moveTo(mx - 6, my - 6); x.lineTo(mx + 6, my + 6); x.moveTo(mx + 6, my - 6); x.lineTo(mx - 6, my + 6); x.stroke(); }
  if (l.label) pill(x, l.label, (x0 + x1) / 2, (y0 + y1) / 2 - 12, Math.max(9.5, 11 * unit), hot);
}

function drawChart(x, c, W, H, T, age) {
  const X = c.x * W, Y = c.y * H, w = c.w * W, a = Math.min(1, age / 0.8);
  x.save(); x.globalAlpha = Math.min(1, age / 0.4);
  if (c.type === 'text') txt(x, c.text, X, Y, '#F4F1EA', 15 * c.size, 700);
  else if (c.type === 'equation') c.lines.forEach((ln, i) => { if (age > i * 0.6) txt(x, ln, X, Y + i * 22, i === c.lines.length - 1 ? '#C6A35C' : '#F4F1EA', 17, 700); });
  else if (c.type === 'bars') {
    const n = c.values.length, max = Math.max(...c.values.map(Math.abs), 1e-9), bw = w / n, h = c.h * H, x0 = X - w / 2;
    x.strokeStyle = '#9AA0A6'; x.lineWidth = 1; x.beginPath(); x.moveTo(x0, Y); x.lineTo(x0 + w, Y); x.stroke();
    c.values.forEach((v, i) => { const bh = Math.abs(v) / max * h * ease(a), bx = x0 + i * bw + bw * 0.15; x.fillStyle = c.color; rr(x, bx, Y - bh, bw * 0.7, bh, 3); x.fill();
      if (a >= 1) txt(x, fmtN(v), bx + bw * 0.35, Y - bh - 9, '#F4F1EA', 11, 700); if (c.labels[i]) txt(x, c.labels[i], bx + bw * 0.35, Y + 10, '#9AA0A6', 10.5, 600); });
  } else if (c.type === 'pie') {
    const r = Math.min(w, H * 0.5) / 2;
    for (let i = 0; i < c.parts; i++) { const a0 = -Math.PI / 2 + i * 2 * Math.PI / c.parts, a1 = a0 + 2 * Math.PI / c.parts, shown = i < c.filled && age > 0.3 + i * 0.4;
      x.beginPath(); x.moveTo(X, Y); x.arc(X, Y, r, a0, a1); x.closePath(); if (shown) { x.fillStyle = c.color; x.fill(); } x.strokeStyle = c.color; x.lineWidth = 1.5; x.stroke(); }
    txt(x, c.filled + '/' + c.parts, X, Y + r + 14, '#F4F1EA', 14, 800);
  } else if (c.type === 'numberline') {
    const x0 = X - w / 2, P = v => x0 + (v - c.from) / (c.to - c.from) * w;
    x.strokeStyle = c.color; x.lineWidth = 2; x.beginPath(); x.moveTo(x0, Y); x.lineTo(x0 + w * ease(a), Y); x.stroke();
    const span = c.to - c.from, raw = span / 6, p10 = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p10, step = (m < 1.5 ? 1 : m < 3.5 ? 2 : m < 7.5 ? 5 : 10) * p10;
    for (let v = Math.ceil(c.from / step) * step; v <= c.to + 1e-9; v += step) { x.beginPath(); x.moveTo(P(v), Y - 4); x.lineTo(P(v), Y + 4); x.stroke(); txt(x, fmtN(v), P(v), Y + 14, '#9AA0A6', 10.5, 600); }
    c.marks.forEach((mk, i) => { if (age > 0.6 + i * 0.5) { x.beginPath(); x.arc(P(mk), Y, 5, 0, Math.PI * 2); x.fillStyle = '#ffd166'; x.fill(); txt(x, fmtN(mk), P(mk), Y - 14, '#ffd166', 12, 800); } });
  }
  x.restore();
}

// ---- panel + loop
const CSS = `
#seroVisual{position:absolute;right:var(--inset,30px);top:calc(var(--inset,30px) + 110px);width:min(46vw,620px);aspect-ratio:16/10;
  background:rgba(5,8,7,.66);border:1px solid rgba(140,240,201,.28);border-radius:12px;opacity:0;transform:translateY(8px) scale(.98);
  transition:opacity .35s,transform .35s;pointer-events:none;z-index:7;overflow:hidden}
#seroVisual.on{opacity:1;transform:none}
#seroVisual .vt{position:absolute;left:12px;top:8px;right:12px;font:700 12px system-ui,sans-serif;letter-spacing:1.2px;color:#C6A35C;text-transform:uppercase;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#seroVisual .vc{position:absolute;left:12px;right:12px;bottom:8px;font:600 13px system-ui,sans-serif;color:#eaf6f8;text-align:center;min-height:16px}
#seroVisual .vd{position:absolute;right:10px;top:8px;font:700 11px system-ui,sans-serif;color:#8fb3bd}
#seroVisual canvas{position:absolute;left:0;top:26px;width:100%;height:calc(100% - 52px)}
.sero-air3 #seroVisual{width:42vw;top:calc(var(--inset,30px) + 60px)}`;

let box_ = null, cv = null, ctx = null, scene = null, step = -1, raf = 0, t0 = 0, last = 0, timers = [], stepAt = 0;
function ensure() {
  if (box_) return;
  const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
  box_ = document.createElement('div'); box_.id = 'seroVisual';
  const vt = document.createElement('div'); vt.className = 'vt';
  const vd = document.createElement('div'); vd.className = 'vd';
  const vc = document.createElement('div'); vc.className = 'vc';
  cv = document.createElement('canvas'); ctx = cv.getContext('2d');
  box_.append(vt, vd, cv, vc);
  (document.getElementById('hud') || document.body).appendChild(box_);
}
function fit() {
  const r = cv.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.max(10, Math.round(r.width * dpr)), h = Math.max(10, Math.round(r.height * dpr));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  return { W: r.width, H: r.height, dpr };
}

function frame(now) {
  raf = 0;
  if (!scene) return;
  const T = (now - t0) / 1000, dt = Math.min(0.1, (now - (last || now)) / 1000); last = now;
  const { W, H, dpr } = fit();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
  const n = scene.objects.filter(o => !o.st.hide).length || 1, per = n > 4 ? Math.ceil(n / 2) : n, rows = n > 4 ? 2 : 1;
  const unit = Math.max(0.45, Math.min(1.15, Math.min(W / per, H / rows) / 150));
  const S = {};
  for (const o of scene.objects) {                       // ease positions and pop-in
    const tx = (o.st.x != null ? o.st.x : o.x) * W, ty = (o.st.y != null ? o.st.y : o.y) * H * 0.86;
    o.px = o.px == null ? tx : o.px + (tx - o.px) * Math.min(1, dt * 3.2);
    o.py = o.py == null ? ty : o.py + (ty - o.py) * Math.min(1, dt * 3.2);
    const vis = !o.st.hide; o.pop = Math.max(0, Math.min(1, (o.pop || 0) + (vis ? dt * 3 : -dt * 4)));
    S[o.id] = { px: o.px, py: o.py, focus: scene.focus === o.id, pop: ease(o.pop), sz: o.st.size || o.size };
  }
  for (const l of scene.links) if (l.at <= step && S[l.from].pop > 0.5 && S[l.to].pop > 0.5) drawLink(ctx, l, S[l.from], S[l.to], T, unit, scene.focus === l.to);
  for (const c of scene.charts) if (c.at <= step) drawChart(ctx, c, W, H, T, (now - (c.shownAt || (c.shownAt = now))) / 1000);
  for (const o of scene.objects) if (S[o.id].pop > 0.02) drawObject(ctx, o, S[o.id], T, unit);
  raf = requestAnimationFrame(frame);
}

function apply(i) {
  // replay steps 0..i on the initial state, so jumping to any step gives the same picture
  for (const o of scene.objects) { o.st = Object.assign({}, o.state); if (o.hidden) o.st.hide = true; }
  scene.focus = null;
  for (let j = 0; j <= i && j < scene.steps.length; j++) {
    const s = scene.steps[j];
    for (const k of s.show) scene.byId[k].st.hide = false;
    for (const k of s.hide) scene.byId[k].st.hide = true;
    for (const [k, v] of Object.entries(s.set)) Object.assign(scene.byId[k].st, v);
    scene.focus = s.focus;
  }
  const s = scene.steps[Math.min(i, scene.steps.length - 1)];
  box_.querySelector('.vc').textContent = s ? s.caption : '';
  box_.querySelector('.vd').textContent = scene.steps.length > 1 ? (Math.min(i, scene.steps.length - 1) + 1) + ' / ' + scene.steps.length : '';
}

export function show(visual, opts) {
  const v = sanitize(visual);
  clear(true);
  if (!v) return false;
  ensure();
  layout(v.objects, v.charts);
  v.byId = {}; v.objects.forEach(o => { v.byId[o.id] = o; o.st = Object.assign({}, o.state); });
  scene = v; step = -1; t0 = performance.now(); last = 0;
  box_.querySelector('.vt').textContent = v.title || '';
  box_.classList.add('on');
  stepTo(0);
  const auto = opts && opts.auto;                         // no speech timing: advance on a clock
  if (auto) for (let s = 1; s < v.steps.length; s++) timers.push(setTimeout(() => stepTo(s), s * (auto === true ? 2600 : auto)));
  if (opts && opts.holdMs) timers.push(setTimeout(() => clear(), opts.holdMs));
  if (!raf) raf = requestAnimationFrame(frame);
  return true;
}

// step i = sentence i of the spoken answer; never goes backwards, extra sentences keep the last step
export function stepTo(i) {
  if (!scene || i <= step) return;
  step = Math.min(i, Math.max(scene.steps.length - 1, Math.max(...scene.charts.map(c => c.at), 0), Math.max(...scene.links.map(l => l.at), 0)));
  stepAt = performance.now();
  apply(step);
}
export const next = () => stepTo(step + 1);
export function clear(now) {
  timers.forEach(clearTimeout); timers = [];
  scene = null; step = -1;
  if (raf) { cancelAnimationFrame(raf); raf = 0; }
  if (!box_) return;
  box_.classList.remove('on');
  if (now && ctx) ctx.clearRect(0, 0, cv.width, cv.height);
}
export const active = () => !!scene;
export const current = () => scene && { step, steps: scene.steps.length, objects: scene.objects.map(o => ({ id: o.id, pic: o.pic && (o.pic.kind === 'drawn' ? 'drawn:' + o.pic.key : o.pic.kind === 'icon' ? 'icon' : 'box'), st: o.st })) };
void stepAt;

// ---- examples (tests, the gallery and the offline demo brain)
export const DEMOS = {
  kettle: { title: 'How a kettle boils water', objects: [
      { id: 'plug', obj: 'plug', label: 'Power' }, { id: 'kettle', obj: 'kettle', label: 'Kettle', state: { on: false } }, { id: 'cup', obj: 'cup', label: 'Tea', hidden: true }],
    links: [{ from: 'plug', to: 'kettle', label: 'electricity', at: 1 }, { from: 'kettle', to: 'cup', label: 'hot water', at: 2 }],
    steps: [{ focus: 'kettle', caption: 'A coil sits under the water' }, { focus: 'kettle', set: { kettle: { on: true } }, caption: 'Current heats the coil, the coil heats the water' },
      { focus: 'cup', show: ['cup'], caption: 'At 100 °C it boils and switches off' }] },
  savings: { title: 'Saving a little every month', objects: [
      { id: 'wallet', obj: 'wallet', label: 'Pay', state: { value: 2000 } }, { id: 'piggy', obj: 'piggy bank', label: 'Savings', state: { value: 0 } }, { id: 'house', obj: 'house', label: 'Goal', hidden: true }],
    links: [{ from: 'wallet', to: 'piggy', label: '10% each month', at: 1 }, { from: 'piggy', to: 'house', label: 'deposit', at: 2 }],
    charts: [{ type: 'bars', x: 0.5, y: 0.97, w: 0.6, h: 0.18, values: [200, 1200, 2400], labels: ['1 mo', '6 mo', '1 yr'], at: 2, color: 'gold' }],
    steps: [{ focus: 'wallet', caption: 'Money comes in' }, { focus: 'piggy', set: { piggy: { value: 200 } }, caption: 'Pay yourself first: move 10% straight away' },
      { focus: 'house', show: ['house'], set: { piggy: { value: 2400 } }, caption: 'Small amounts add up' }] },
  breathing: { title: 'Why slow breathing calms you', objects: [
      { id: 'lungs', obj: 'lungs', label: 'Slow breath out' }, { id: 'heart', obj: 'heart', label: 'Heart rate', state: { bad: true } }, { id: 'brain', obj: 'brain', label: 'Calm', hidden: true }],
    links: [{ from: 'lungs', to: 'heart', label: 'vagus nerve', at: 1 }, { from: 'heart', to: 'brain', label: 'safe signal', at: 2 }],
    steps: [{ focus: 'lungs', caption: 'Breathe out longer than you breathe in' }, { focus: 'heart', set: { heart: { bad: false } }, caption: 'The heart slows down' },
      { focus: 'brain', show: ['brain'], caption: 'The brain reads it as safety' }] },
  fractions: { title: '1/4 + 2/4', objects: [], charts: [
      { type: 'pie', x: 0.2, y: 0.42, w: 0.3, parts: 4, filled: 1, color: 'sky', at: 0 }, { type: 'text', text: '+', x: 0.4, y: 0.42, size: 1.8, at: 0 },
      { type: 'pie', x: 0.6, y: 0.42, w: 0.3, parts: 4, filled: 2, color: 'violet', at: 1 }, { type: 'text', text: '= 3/4', x: 0.86, y: 0.42, size: 1.6, color: 'gold', at: 2 }],
    steps: [{ caption: 'One quarter' }, { caption: 'plus two quarters' }, { caption: 'is three quarters' }] },
  traffic: { title: 'Traffic lights take turns', objects: [
      { id: 'light', obj: 'traffic light', label: 'Signal', state: { state: 'red' } }, { id: 'car', obj: 'car', label: 'Car', x: 0.2, y: 0.75 }, { id: 'walker', obj: 'person walking', label: 'Walker', x: 0.8, y: 0.75 }],
    steps: [{ focus: 'light', caption: 'Red: cars wait' }, { focus: 'walker', set: { walker: { x: 0.55 } }, caption: 'People cross' },
      { focus: 'car', set: { light: { state: 'green' }, car: { x: 0.8, on: true }, walker: { x: 0.95 } }, caption: 'Green: cars go' }] },
};
export function demo(name, opts) { return show(DEMOS[name] || DEMOS.kettle, Object.assign({ auto: true }, opts)); }

window.SeroVisual = { show, stepTo, next, clear, sanitize, demo, active, current, pictureFor, DEMOS };
