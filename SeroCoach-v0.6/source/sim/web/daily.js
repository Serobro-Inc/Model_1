// Sero Coach simulator: daily assistant UI (v0.3). Self-contained module, loaded by one <script type=module> line.
//  - countdown chips for timers / reminders (GET /api/daily), cancel with x
//  - fired reminders are spoken as device turns: SeroSim.turn({text: 'REMINDER <id>'}) (server bypasses the proactive limit)
//  - "Captions" mode: Web Speech API continuous recognition of people talking to the user, shown as large HUD subtitles,
//    optional translation via POST /api/translate. Guardrails (DESIGN 8/9): nothing is stored or sent to the coach, no
//    speaker identification, captions only, hidden while driving.
//  - double-click on the view = the touchpad double-tap: "what am I looking at?" (GESTURE what_is_this, 1024 px frame)
//  - Settings: city + time zone in the profile (local context for weather, time, reminders)
const $ = id => document.getElementById(id);
const SIM = () => window.SeroSim || null;
const api = async (path, body) => {
  const r = await fetch('./api/' + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  const j = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error(j.error || path + ' ' + r.status), { status: r.status }); return j;
};
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// css
const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = './daily.css'; document.head.appendChild(link);

const D = { reminders: [], due: [], fetchedAt: 0, delivering: new Set(), state: null };
window.SeroDaily = D;
const driving = () => { const m = $('motion'); return !!(m && m.value === 'driving'); };

// ------------------------------------------------------------------ countdown chips
const view = $('view') || document.body;
const chips = document.createElement('div'); chips.id = 'dlyChips'; view.appendChild(chips);
function fmt(s) {
  s = Math.max(0, Math.round(s));
  if (s >= 86400) return Math.floor(s / 86400) + 'd';
  if (s >= 3600) return Math.floor(s / 3600) + 'h ' + String(Math.floor(s % 3600 / 60)).padStart(2, '0') + 'm';
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}
function renderChips() {
  const el = (performance.now() - D.fetchedAt) / 1000;
  const items = D.reminders.slice(0, 4);
  chips.innerHTML = items.map(r => {
    const left = r.secs_left - el, timer = r.kind === 'timer';
    const p = timer && r.total ? Math.round(100 * Math.max(0, left) / r.total) : 0;
    const label = timer ? (r.label || 'Timer') : r.text;
    const tm = timer || left < 3600 ? fmt(left) : r.at;
    return `<div class="chip ${timer ? 'tmr' : 'rem'}${left < 30 ? ' soon' : ''}" data-id="${esc(r.id)}" title="${esc(r.text)} at ${esc(r.at)}">` +
      `<span class="ic" style="--p:${p}%"></span><span class="tx">${esc(label)}</span><span class="tm">${esc(tm)}</span>` +
      `<button title="Cancel">&times;</button></div>`;
  }).join('');
  chips.querySelectorAll('.chip button').forEach(b => b.onclick = async e => {
    e.stopPropagation(); const id = b.parentElement.dataset.id;
    try { const r = await api('daily', { cancel: id }); apply(r.state); } catch (err) { console.warn('cancel', err); }
  });
  document.body.classList.toggle('dly-driving', driving());
}
function apply(st) {
  if (!st) return; D.state = st; D.reminders = st.reminders || []; D.due = st.due || []; D.fetchedAt = performance.now();
  renderChips(); deliverDue(); renderLists();
}
async function poll() { try { apply(await api('daily')); } catch (e) { /* server restarting */ } }
setInterval(poll, 2000); setInterval(renderChips, 500); poll();

// a fired reminder is spoken through the normal turn renderer (TTS, HUD, mascot) as soon as the coach is free
function deliverDue() {
  const S = SIM(); if (!S || !S.turn) return;
  for (const r of D.due) {
    if (D.delivering.has(r.id)) continue;
    D.delivering.add(r.id);
    const go = () => { if (S.busy || S.listening) return setTimeout(go, 400); S.turn({ text: 'REMINDER ' + r.id }).finally(() => setTimeout(poll, 300)); };
    go();
  }
}
// after every coach turn that touched reminders/lists, refresh quickly
const _fetch = window.fetch.bind(window);
let refreshT = null;
const VISUAL = /(what am i (looking at|seeing)|what('?s| is) (this|that|it)\b|what are (these|those)|identify (this|that)|how much (is|does|are) (this|that|these)|tell me about (this|that)|read (this|that)|what does (this|that) say|is this (a|an|the)\b|^\s*GESTURE what_is_this)/i;
const hi = document.createElement('canvas');
function hiFrame() {   // visual questions: higher-detail frame (server crops to 1024 px); only replaces a frame the turn already has
  const cam = $('cam'); if (!cam || !cam.videoWidth) return null;
  const k = Math.min(1, 1280 / Math.max(cam.videoWidth, cam.videoHeight));
  hi.width = Math.round(cam.videoWidth * k); hi.height = Math.round(cam.videoHeight * k);
  hi.getContext('2d').drawImage(cam, 0, 0, hi.width, hi.height);
  try { return hi.toDataURL('image/jpeg', 0.85); } catch (e) { return null; }
}
window.fetch = function (u, o) {   // ---- daily hook: hi-detail frame for visual questions + refresh chips after /api/turn
  if (typeof u === 'string' && u.indexOf('api/turn') >= 0 && o && typeof o.body === 'string') {
    try {
      const b = JSON.parse(o.body);
      if (b.frame && !b.proactive && VISUAL.test(b.text || '')) { const f = hiFrame(); if (f) o = Object.assign({}, o, { body: JSON.stringify(Object.assign(b, { frame: f })) }); }
    } catch (e) { /* not JSON: leave untouched */ }
  }
  const p = _fetch(u, o);
  if (typeof u === 'string' && u.indexOf('api/turn') >= 0) p.then(() => { clearTimeout(refreshT); refreshT = setTimeout(poll, 1500); }).catch(() => {});
  return p;
};

// ------------------------------------------------------------------ double-tap = "what am I looking at?"
view.addEventListener('dblclick', e => {
  if (e.target.closest('button,input,select,textarea,#dlyChips,#bar,#drawer,#modal')) return;
  const S = SIM(); if (!S || !S.turn || S.busy || S.listening) return;
  S.turn({ text: 'GESTURE what_is_this' });
});

// ------------------------------------------------------------------ live captions (+ translation)
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const caps = document.createElement('div'); caps.id = 'dlyCaps';
caps.innerHTML = '<div class="note">captions &middot; not stored &middot; no speaker identification</div><div class="ln old" id="dlyOld"></div><div class="ln" id="dlyNow"></div><div class="tr" id="dlyTr"></div>';
view.appendChild(caps);
const C = { on: false, rec: null, to: '', lastFinal: '', seq: 0 };
D.captions = C;
const LANGS = ['', 'English', 'Spanish', 'French', 'German', 'Chinese', 'Japanese', 'Korean', 'Malay', 'Tamil', 'Hindi', 'Arabic', 'Portuguese', 'Italian', 'Indonesian', 'Thai', 'Vietnamese'];
const HEAR = { '': '', 'English': 'en-US', 'Spanish': 'es-ES', 'French': 'fr-FR', 'German': 'de-DE', 'Chinese': 'zh-CN', 'Japanese': 'ja-JP', 'Korean': 'ko-KR',
  'Malay': 'ms-MY', 'Tamil': 'ta-IN', 'Hindi': 'hi-IN', 'Arabic': 'ar-SA', 'Portuguese': 'pt-PT', 'Italian': 'it-IT', 'Indonesian': 'id-ID', 'Thai': 'th-TH', 'Vietnamese': 'vi-VN' };
const bar = $('bar');
const capBtn = document.createElement('button'); capBtn.id = 'capBtn'; capBtn.className = 'ib';
capBtn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5.5" width="18" height="13" rx="3"/><path d="M10.5 10.3a2.1 2.1 0 1 0 0 3.4M16.5 10.3a2.1 2.1 0 1 0 0 3.4"/></svg><span class="lbl">Captions</span>';
const capTip = t => { capBtn.dataset.tip = t; capBtn.setAttribute('aria-label', t); capBtn.title = ''; };
capTip(SR ? 'Live captions (nothing stored)' : 'Captions: no speech recognition here');
const hearSel = document.createElement('select'); hearSel.className = 'dly'; hearSel.id = 'capHear'; hearSel.title = 'Language being spoken';
hearSel.innerHTML = Object.keys(HEAR).map(k => `<option value="${HEAR[k]}">${k ? 'hear ' + k : 'hear: auto'}</option>`).join('');
const toSel = document.createElement('select'); toSel.className = 'dly'; toSel.id = 'capTo'; toSel.title = 'Translate captions to';
toSel.innerHTML = LANGS.map(l => `<option value="${l}">${l ? '&rarr; ' + l : 'no translation'}</option>`).join('');
hearSel.style.display = toSel.style.display = 'none';
// icon button in the HUD pill; the language pickers live in the More sheet (shown while captions run)
if (bar) { const slot = $('slotCap'); if (slot) slot.appendChild(capBtn); else bar.appendChild(capBtn);
  const ex = $('moreExtra') || bar; ex.appendChild(hearSel); ex.appendChild(toSel); }
toSel.onchange = () => { C.to = toSel.value; $('dlyTr').textContent = ''; };
hearSel.onchange = () => { if (C.on) { stopCaps(); startCaps(); } };

function showLine(txt, interim) { const n = $('dlyNow'); n.textContent = txt; n.classList.toggle('interim', !!interim); }
async function translateLine(txt) {
  if (!C.to) return; const my = ++C.seq;
  try { const r = await api('translate', { text: txt, to: C.to }); if (my === C.seq && C.on) $('dlyTr').textContent = r.text || ''; }
  catch (e) { if (my === C.seq) $('dlyTr').textContent = '(translation unavailable)'; }
}
function startCaps() {
  if (!SR) { capTip('Captions: no speech recognition here'); return; }
  const micBtn = $('mic'); if (micBtn && micBtn.classList.contains('rec')) micBtn.click();   // one recogniser at a time
  const rec = new SR(); rec.continuous = true; rec.interimResults = true; rec.lang = hearSel.value || navigator.language || 'en-US';
  rec.onresult = e => {
    let fin = '', tmp = '';
    for (let i = e.resultIndex; i < e.results.length; i++) (e.results[i].isFinal ? (fin += e.results[i][0].transcript) : (tmp += e.results[i][0].transcript));
    if (driving()) return;
    if (fin.trim()) { if (C.lastFinal) $('dlyOld').textContent = C.lastFinal; C.lastFinal = fin.trim(); showLine(C.lastFinal, false); translateLine(C.lastFinal); }
    else if (tmp.trim()) showLine(tmp.trim(), true);
  };
  rec.onerror = e => { if (e.error === 'not-allowed' || e.error === 'service-not-allowed') { stopCaps(); capTip('Captions: microphone blocked'); } };
  rec.onend = () => { if (C.on) { try { rec.start(); } catch (e) { /* restarting */ } } };   // continuous: restart after pauses
  C.rec = rec; C.on = true;
  try { rec.start(); } catch (e) { /* already started */ }
  caps.classList.add('on'); capBtn.classList.add('on'); hearSel.style.display = toSel.style.display = '';
  showLine('Listening...', true);
}
function stopCaps() {
  C.on = false; C.seq++;
  if (C.rec) { try { C.rec.onend = null; C.rec.abort(); } catch (e) { /* ignore */ } C.rec = null; }
  C.lastFinal = ''; $('dlyOld').textContent = ''; $('dlyNow').textContent = ''; $('dlyTr').textContent = '';   // nothing kept
  caps.classList.remove('on'); capBtn.classList.remove('on'); hearSel.style.display = toSel.style.display = 'none';
}
capBtn.onclick = () => (C.on ? stopCaps() : startCaps());
const micBtn = $('mic'); if (micBtn) micBtn.addEventListener('click', () => { if (C.on) stopCaps(); }, true);   // talking to the coach wins

// ------------------------------------------------------------------ Settings: local context (city, time zone) + lists overview
function mountSettings() {
  const pane = $('pSettings'); if (!pane || $('dlyLocal')) return;
  const box = document.createElement('div'); box.className = 'dlyLocal'; box.id = 'dlyLocal';
  box.innerHTML = '<div class="sect">Local context (weather, time, reminders)</div>' +
    '<div class="row2"><span style="width:90px">City</span><input id="dlyCity" placeholder="e.g. Singapore"></div>' +
    '<div class="row2"><span style="width:90px">Time zone</span><input id="dlyTz" placeholder="auto from city (e.g. Asia/Singapore)"></div>' +
    '<div class="row2"><button class="btn" id="dlySave">Save local context</button><span class="muted" id="dlySaved"></span></div>' +
    '<div class="sect">Lists, reminders &amp; habits (stored on this device only)</div><div class="lists" id="dlyLists">-</div>';
  const save = pane.querySelector('.save'); pane.insertBefore(box, save || null);
  const S = SIM(); const p = (S && S.profile) || {};
  $('dlyCity').value = p.city || ''; $('dlyTz').value = p.timezone || '';
  $('dlySave').onclick = async () => {
    try {
      const pr = await api('profile', { city: $('dlyCity').value.trim(), timezone: $('dlyTz').value.trim() });
      if (SIM()) SIM().profile = pr; await poll();
      $('dlySaved').textContent = 'Saved. Time zone: ' + ((D.state && D.state.tz) || '?') + ', local time ' + ((D.state && D.state.now) || '?');
    } catch (e) { $('dlySaved').textContent = 'Could not save: ' + e.message; }
  };
  renderLists();
}
function renderLists() {
  const el = $('dlyLists'); if (!el || !D.state) return;
  const L = D.state.lists || {}, lines = [];
  for (const k of Object.keys(L)) lines.push(k + ': ' + L[k].join(', '));
  for (const r of D.reminders) lines.push((r.kind === 'timer' ? 'timer ' : 'reminder ') + r.at + ' ' + r.text);
  for (const h of D.state.habits || []) lines.push('habit ' + h.name + ': ' + h.streak_days + '-day streak, ' + h.total_days + ' days total');
  el.textContent = lines.join('\n') || 'Nothing yet. Try "add milk to my shopping list" or "remind me in 10 minutes to stretch".';
}
const setBtn = $('setBtn'); if (setBtn) setBtn.addEventListener('click', () => setTimeout(mountSettings, 50));
document.querySelectorAll('.tabs button[data-p="pSettings"]').forEach(b => b.addEventListener('click', () => setTimeout(mountSettings, 50)));
setTimeout(mountSettings, 1500);
