// Sero Coach simulator - fNIRS source picker + live plot (DESIGN.md section 10 item 5).
// Loaded by index.html as a module ("fNIRS replay hook"). Talks to sim/fnirs_replay.py through the server:
//   GET /api/fnirs/sources   POST /api/fnirs/select {dataset, subject, session, speed, mode}   GET /api/fnirs/stream?since=t
// window.SeroFnirs = { active(), block(), state(), select(opts), sources() }
//   block() -> the section-4 fnirs block from the REAL replay (null when the source is "Sliders"); app.js sensors() uses it.
// While a replay runs the Load / Stress / Asymmetry / Quality sliders are driven by the replay (auto generator is paused).

const $ = id => document.getElementById(id);
const COL = { L: '#3987e5', R: '#d95926' };       // left = blue, right = orange (validated on the drawer surface #0c0d0f)
const WIN_S = 60;                                  // seconds shown in the mini plot

const st = { sources: null, active: false, cfg: null, block: null, samples: [], t: -1, polling: null, err: '', seg: null, hover: null };

function el(tag, attrs, html) { const e = document.createElement(tag); Object.assign(e, attrs || {}); if (html != null) e.innerHTML = html; return e; }
async function api(path, body) {
  const r = await fetch('./api/' + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { cache: 'no-store' });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || (path + ' ' + r.status));
  return j;
}

const CSS = `
#fnirsPanel{margin:6px 0 4px;padding:9px 10px 8px;border:1px solid #ffffff14;border-radius:7px;background:#08090b}
#fnirsPanel .fr{display:grid;grid-template-columns:62px 1fr;gap:6px;align-items:center;margin:4px 0}
#fnirsPanel .fr span{color:#9aa6bc;font-size:12px}
#fnirsPanel select{width:100%;background:#0d1118;color:#e9e6df;border:1px solid #ffffff2a;border-radius:5px;padding:3px 4px;font-size:12px}
#fnirsPanel canvas{width:100%;height:118px;display:block;margin-top:6px;background:#0c0d0f;border-radius:4px;cursor:crosshair}
#fnirsPanel .lg{display:flex;flex-wrap:wrap;gap:4px 10px;font:600 10px/1.3 ui-monospace,Consolas,monospace;color:#bfb9ab;margin-top:4px}
#fnirsPanel .lg i{display:inline-block;width:16px;height:0;border-top:2px solid var(--c);vertical-align:middle;margin-right:4px}
#fnirsPanel .lg i.d{border-top-style:dashed}
#fnirsPanel .bars{display:grid;grid-template-columns:86px 1fr 38px;gap:3px 6px;align-items:center;margin-top:7px;font-size:11.5px;color:#cdd5e3}
#fnirsPanel .bar{height:7px;border-radius:4px;background:#1c1e22;overflow:hidden}
#fnirsPanel .bar b{display:block;height:100%;width:0;background:#8d877a;border-radius:4px;transition:width .4s}
#fnirsPanel .num{font:600 11px ui-monospace,Consolas,monospace;text-align:right;color:#e9e6df}
#fnirsPanel .truth{margin-top:6px;font:700 10.5px/1.4 ui-monospace,Consolas,monospace;letter-spacing:1px;text-transform:uppercase;color:#C6A35C}
#fnirsPanel .meta{margin-top:4px;font:500 10.5px/1.45 ui-monospace,Consolas,monospace;color:#8d877a}
#fnirsPanel .credit{margin-top:6px;font-size:10.5px;line-height:1.4;color:#7d8088}
#fnirsPanel .credit a{color:#8CF0C9}
#fnirsPanel .tip{position:fixed;z-index:60;pointer-events:none;background:#16181c;border:1px solid #ffffff22;border-radius:4px;padding:4px 7px;font:500 11px/1.4 ui-monospace,Consolas,monospace;color:#e9e6df;display:none;white-space:nowrap}
`;

function build() {
  if ($('fnirsPanel')) return;
  const style = el('style'); style.textContent = CSS; document.head.appendChild(style);
  const p = el('div', { id: 'fnirsPanel' });
  p.innerHTML = `
    <div class="fr"><span>Source</span><select id="fnSrc">
      <option value="off">fNIRS: Sliders</option>
      <option value="tufts">Real replay (Tufts n-back)</option>
      <option value="hot2000">Real replay (HOT-2000 headset)</option></select></div>
    <div class="fr fnx"><span>Subject</span><select id="fnSub"></select></div>
    <div class="fr fnx" id="fnSessRow"><span>Session</span><select id="fnSess"></select></div>
    <div class="fr fnx"><span>Play</span><div style="display:grid;grid-template-columns:1fr 64px;gap:6px">
      <select id="fnMode"><option value="replay">Replay (loop)</option><option value="scenario">Scenario: rest, 3-back, recovery</option></select>
      <select id="fnSpeed"><option value="1">1x</option><option value="4">4x</option><option value="16">16x</option></select></div></div>
    <div class="fnx" id="fnPlotWrap">
      <canvas id="fnPlot" width="600" height="236" role="img" aria-label="Live fNIRS traces, last 60 seconds"></canvas>
      <div class="lg" id="fnLegend"></div>
      <div class="bars">
        <span>Load</span><div class="bar"><b id="fnLoadB"></b></div><span class="num" id="fnLoad">-</span>
        <span>Stress</span><div class="bar"><b id="fnStressB"></b></div><span class="num" id="fnStress">-</span>
        <span>Asymmetry</span><div class="bar"><b id="fnAsymB"></b></div><span class="num" id="fnAsym">-</span>
      </div>
      <div class="truth" id="fnTruth"></div>
      <div class="meta" id="fnMeta"></div>
    </div>
    <div class="credit" id="fnCredit"></div>
    <div class="tip" id="fnTip"></div>`;
  // place it right below the Quality row of the fNIRS section
  const q = $('quality'), row = q && q.closest('.row');
  if (row && row.parentNode) row.parentNode.insertBefore(p, row.nextSibling);
  else ($('drawer') || document.body).appendChild(p);
  $('fnSrc').onchange = () => { fillSubjects(); apply(); };
  $('fnSub').onchange = () => { fillSessions(); apply(); };
  ['fnSess', 'fnMode', 'fnSpeed'].forEach(id => $(id).onchange = apply);
  const cv = $('fnPlot');
  cv.addEventListener('pointermove', e => { const r = cv.getBoundingClientRect(); st.hover = { fx: (e.clientX - r.left) / r.width, cx: e.clientX, cy: e.clientY }; draw(); });
  cv.addEventListener('pointerleave', () => { st.hover = null; $('fnTip').style.display = 'none'; draw(); });
  showRows();
}

function showRows() {
  const on = $('fnSrc').value !== 'off';
  document.querySelectorAll('#fnirsPanel .fnx').forEach(e => e.style.display = on ? '' : 'none');
  $('fnSessRow').style.display = on && $('fnSrc').value === 'hot2000' ? '' : 'none';
  const ds = dsInfo(), c = ds && ds.credit;
  $('fnCredit').innerHTML = !on ? 'Real recordings available: Tufts fNIRS2MW (68 people doing n-back) and a HOT-2000 2-channel headset dataset (CC BY 4.0).'
    : c ? `Data: <b>${esc(c.name)}</b>, ${esc(c.license)}. ${esc(c.cite)} <a href="${c.url}" target="_blank" rel="noopener">source</a>` : '';
}
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
const dsInfo = () => st.sources && st.sources.datasets.find(d => d.id === $('fnSrc').value);

function fillSubjects() {
  const ds = dsInfo(), sel = $('fnSub'); sel.innerHTML = '';
  (ds ? ds.subjects : []).forEach(s => sel.appendChild(el('option', { value: s, textContent: ds.id === 'tufts' ? 'Subject ' + s : s })));
  fillSessions(); showRows();
}
function fillSessions() {
  const ds = dsInfo(), sel = $('fnSess'); sel.innerHTML = '';
  if (!ds || ds.id !== 'hot2000') return;
  ((ds.sessions || {})[$('fnSub').value] || []).forEach(s => sel.appendChild(el('option', { value: s, textContent: s })));
}

async function apply() {
  showRows();
  const dataset = $('fnSrc').value;
  try {
    const r = await select({ dataset, subject: $('fnSub').value, session: $('fnSess').value || undefined, speed: +$('fnSpeed').value, mode: $('fnMode').value });
    st.err = ''; return r;
  } catch (e) { st.err = e.message; $('fnMeta').textContent = 'error: ' + e.message; }
}

async function select(o) {
  const r = await api('fnirs/select', o);
  st.active = !!r.active; st.cfg = r.cfg; st.samples = []; st.t = -1; st.block = null;
  const auto = $('autoFnirs');
  if (st.active) { if (auto) { if (auto.dataset.fnPrev == null) auto.dataset.fnPrev = auto.checked ? '1' : '0'; auto.checked = false; auto.disabled = true; } startPoll(); }
  else { if (auto) { auto.disabled = false; if (auto.dataset.fnPrev != null) { auto.checked = auto.dataset.fnPrev === '1'; delete auto.dataset.fnPrev; } } stopPoll(); draw(); setBars(null); }
  if ($('fnSrc') && $('fnSrc').value !== (r.cfg && r.cfg.dataset || 'off')) { $('fnSrc').value = r.active ? r.cfg.dataset : 'off'; showRows(); }
  return r;
}

function startPoll() { stopPoll(); poll(); st.polling = setInterval(poll, 500); }
function stopPoll() { if (st.polling) clearInterval(st.polling); st.polling = null; }
async function poll() {
  try {
    const r = await api('fnirs/stream?since=' + st.t + (st.t < 0 ? '&max=' + Math.round(WIN_S * 10) : ''));
    if (!r.active) { st.active = false; return; }
    if (r.samples.length && st.samples.length && r.samples[0].t < st.t) st.samples = [];   // replay restarted
    st.samples.push(...r.samples);
    if (r.samples.length) st.t = r.samples[r.samples.length - 1].t;
    const cut = st.t - WIN_S; let i = 0; while (i < st.samples.length && st.samples[i].t < cut) i++; if (i) st.samples.splice(0, i);
    st.block = r.fnirs; st.cfg = r.cfg; st.seg = r.segment;
    setBars(r.fnirs); pushSliders(r.fnirs); draw();
  } catch (e) { $('fnMeta').textContent = 'stream error: ' + e.message; }
}

function setBar(id, v, lo, hi, txt) {
  const b = $(id + 'B'), n = $(id); if (!b) return;
  if (v == null) { b.style.width = '0'; n.textContent = '-'; return; }
  b.style.width = Math.round(100 * (v - lo) / (hi - lo)) + '%'; n.textContent = txt != null ? txt : v.toFixed(2);
}
function setBars(f) {
  setBar('fnLoad', f && f.load, 0, 1); setBar('fnStress', f && f.stress, 0, 1); setBar('fnAsym', f && f.asym, -1, 1, f ? (f.asym >= 0 ? '+' : '') + f.asym.toFixed(2) : null);
  if (!f) { $('fnTruth').textContent = ''; $('fnMeta').textContent = ''; return; }
  $('fnTruth').textContent = f.nback_truth != null ? 'n-back level (ground truth): ' + f.nback_truth + '-back'
    : 'task (ground truth): ' + (f.task_truth || '?');
  const m = [];
  m.push('quality ' + f.quality + (f.snr_db != null ? ' · SNR ' + f.snr_db + ' dB' : ''));
  if (f.pulse_bpm) m.push('pulse ' + f.pulse_bpm + ' bpm' + (f.pulse_base ? ' (base ' + f.pulse_base + ')' : ''));
  if (f.motion_dps != null) m.push('gyro ' + f.motion_dps + ' °/s');
  if (f.ssr_beta) m.push('short-sep β ' + f.ssr_beta.join(' / '));
  if (f.notes && f.notes.load) m.push('load: ' + f.notes.load);
  const cv = st.sources && st.sources.model_cv;
  if (cv && st.cfg && st.cfg.dataset === 'tufts') m.push('model, held-out people: low/high ' + Math.round(cv.low_vs_high_acc * 100) + '%, 0- vs 3-back ' + Math.round(cv.nback0_vs_3_acc * 100) + '% (chance 50%)');
  if (st.seg && st.cfg && st.cfg.mode === 'scenario') m.push('scenario segment ' + (st.seg.index + 1) + '/' + st.seg.count);
  $('fnMeta').innerHTML = m.map(esc).join('<br>');
}
// keep the existing sliders showing the real values (and so every consumer of the sliders sees the replay)
function pushSliders(f) {
  if (!f) return;
  const set = (id, v) => { const s = $(id); if (!s) return; s.value = v; if (s.upd) s.upd(); else { const o = $(id + 'O'); if (o) o.textContent = (v / 100).toFixed(2); } };
  set('load', Math.round(f.load * 100)); set('stress', Math.round(f.stress * 100)); set('asym', Math.round(f.asym * 100));
  const q = $('quality'); if (q && f.quality && q.value !== f.quality) { q.value = f.quality; q.dispatchEvent(new Event('change')); }
}

function series() {
  const ds = st.cfg && st.cfg.dataset;
  return ds === 'hot2000'
    ? [{ k: 'hbt_l', c: COL.L, d: false, n: 'HbT left (short-sep corrected)' }, { k: 'hbt_r', c: COL.R, d: false, n: 'HbT right' }]
    : [{ k: 'hbo_l', c: COL.L, d: false, n: 'HbO left' }, { k: 'hbr_l', c: COL.L, d: true, n: 'HbR left' },
       { k: 'hbo_r', c: COL.R, d: false, n: 'HbO right' }, { k: 'hbr_r', c: COL.R, d: true, n: 'HbR right' }];
}

function draw() {
  const cv = $('fnPlot'); if (!cv) return;
  const g = cv.getContext('2d'), W = cv.width, H = cv.height, pad = { l: 34, r: 8, t: 10, b: 20 };
  g.clearRect(0, 0, W, H);
  const S = series();
  $('fnLegend').innerHTML = S.map(s => `<span><i class="${s.d ? 'd' : ''}" style="--c:${s.c}"></i>${s.n}</span>`).join('');
  const sm = st.samples;
  g.font = '18px ui-monospace,Consolas,monospace'; g.fillStyle = '#8d877a';
  if (!st.active || sm.length < 2) { g.fillText(st.active ? 'buffering real signal…' : 'replay off', pad.l, H / 2); return; }
  const t1 = sm[sm.length - 1].t, t0 = t1 - WIN_S;
  let lo = Infinity, hi = -Infinity;
  for (const p of sm) for (const s of S) { const v = p[s.k]; if (v != null) { if (v < lo) lo = v; if (v > hi) hi = v; } }
  if (!(hi > lo)) { hi = lo + 1; }
  const m = (hi - lo) * 0.08; lo -= m; hi += m;
  const X = t => pad.l + (t - t0) / WIN_S * (W - pad.l - pad.r), Y = v => pad.t + (hi - v) / (hi - lo) * (H - pad.t - pad.b);
  // ground-truth shading: label > 0 (n-back level / feedback) as a faint band at the bottom
  const maxLab = st.cfg.dataset === 'tufts' ? 3 : 1;
  for (let i = 1; i < sm.length; i++) {
    const l = sm[i].label; if (!l) continue;
    g.fillStyle = `rgba(198,163,92,${0.06 + 0.12 * l / maxLab})`;
    g.fillRect(X(sm[i - 1].t), pad.t, Math.max(1, X(sm[i].t) - X(sm[i - 1].t)), H - pad.t - pad.b);
  }
  // recessive grid + zero line
  g.strokeStyle = '#ffffff14'; g.lineWidth = 1; g.beginPath();
  for (let k = 0; k <= 2; k++) { const y = pad.t + k * (H - pad.t - pad.b) / 2; g.moveTo(pad.l, y); g.lineTo(W - pad.r, y); }
  g.stroke();
  if (lo < 0 && hi > 0) { g.strokeStyle = '#ffffff30'; g.beginPath(); g.moveTo(pad.l, Y(0)); g.lineTo(W - pad.r, Y(0)); g.stroke(); }
  g.fillStyle = '#8d877a'; g.font = '16px ui-monospace,Consolas,monospace';
  g.fillText(hi.toFixed(1), 2, pad.t + 12); g.fillText(lo.toFixed(1), 2, H - pad.b);
  g.fillText('-' + WIN_S + ' s', pad.l, H - 3); g.fillText('now', W - pad.r - 34, H - 3);
  g.fillText('z', 2, (H - pad.b + pad.t) / 2 + 5);
  // traces
  g.lineWidth = 2; g.lineJoin = 'round';
  for (const s of S) {
    g.strokeStyle = s.c; g.setLineDash(s.d ? [7, 5] : []); g.beginPath(); let first = true;
    for (const p of sm) { const v = p[s.k]; if (v == null) continue; const x = X(p.t), y = Y(v); if (first) { g.moveTo(x, y); first = false; } else g.lineTo(x, y); }
    g.stroke();
  }
  g.setLineDash([]);
  // hover crosshair + tooltip
  const tip = $('fnTip');
  if (st.hover) {
    const t = t0 + (st.hover.fx * W - pad.l) / (W - pad.l - pad.r) * WIN_S;
    let best = sm[0]; for (const p of sm) if (Math.abs(p.t - t) < Math.abs(best.t - t)) best = p;
    const x = X(best.t); g.strokeStyle = '#ffffff55'; g.lineWidth = 1; g.beginPath(); g.moveTo(x, pad.t); g.lineTo(x, H - pad.b); g.stroke();
    tip.innerHTML = `t ${best.t.toFixed(1)} s · truth ${best.label}<br>` + S.map(s => `${s.n}: ${best[s.k] != null ? best[s.k].toFixed(2) : '-'}`).join('<br>');
    tip.style.display = 'block'; tip.style.left = (st.hover.cx + 12) + 'px'; tip.style.top = (st.hover.cy - 10) + 'px';
  } else tip.style.display = 'none';
}

async function init() {
  build();
  try {
    st.sources = await api('fnirs/sources');
    const avail = new Set(st.sources.datasets.filter(d => d.available).map(d => d.id));
    [...$('fnSrc').options].forEach(o => { if (o.value !== 'off' && !avail.has(o.value)) { o.disabled = true; o.textContent += ' (data missing)'; } });
    const s = st.sources.status;
    if (s && s.active) {        // server already replaying (e.g. page reload)
      $('fnSrc').value = s.cfg.dataset; fillSubjects(); $('fnSub').value = s.cfg.subject; fillSessions();
      if (s.cfg.session && $('fnSess').options.length) $('fnSess').value = s.cfg.session;
      $('fnMode').value = s.cfg.mode; $('fnSpeed').value = String(s.cfg.speed >= 16 ? 16 : s.cfg.speed >= 4 ? 4 : 1);
      st.active = true; st.cfg = s.cfg; const auto = $('autoFnirs'); if (auto) { auto.dataset.fnPrev = auto.checked ? '1' : '0'; auto.checked = false; auto.disabled = true; }
      startPoll();
    } else fillSubjects();
    showRows(); draw();
  } catch (e) { $('fnCredit').textContent = 'fNIRS replay unavailable: ' + e.message; }
}

window.SeroFnirs = {
  active: () => st.active && !!st.block,
  block: () => (st.active && st.block ? Object.assign({}, st.block) : null),
  state: () => ({ active: st.active, cfg: st.cfg, block: st.block, n_samples: st.samples.length, t: st.t, err: st.err }),
  select, sources: () => st.sources,
};
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
