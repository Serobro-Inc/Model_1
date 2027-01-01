// Sero Coach simulator: glasses-view emulator, sensor synth, coach loop, HUD, exercises, designer, memory, settings.
import { install, Stage, PRESETS, MENTOR_PRESETS, LIFELIKE_PRESETS, MONSTER_LOOKS, normLook } from './mascot.js';

const $ = id => document.getElementById(id);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const LS = { get: (k, d) => { try { const v = localStorage.getItem('sero.' + k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set: (k, v) => { try { localStorage.setItem('sero.' + k, JSON.stringify(v)); } catch (e) { /* private mode */ } } };
const api = async (path, body) => {
  const r = await fetch('./api/' + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  if (!r.ok) throw new Error(path + ' ' + r.status); return r.json();
};

// ------------------------------------------------------------------ state
const S = {
  coaches: [], coachById: {}, exercises: {}, profile: {}, settings: {}, info: {},
  mascot: LS.get('mascot', null), session: 'sim-' + Math.random().toString(36).slice(2, 8),
  gaze: { x: 0.5, y: 0.45 }, gazeFrozen: false, fixStart: performance.now(), lastGazeMove: { x: 0.5, y: 0.45 },
  yaw: 0, pitch: 0, busy: false, activeCoach: 'main', lastProactive: Date.now(), voiceOn: true, specialistsOff: LS.get('specialistsOff', []),
  hr: { bpm: 72, rmssd: 42, hist: [] }, exercise: null,
  forge: null, innerGym: null, gymProgress: {}, readout: null, readoutUntil: 0
};
const DEFAULT_MASCOT = Object.assign({}, PRESETS[0].look, { persona: { warmth: 80, humour: 60, directness: 50, energy: 60 }, voice: { name: '', pitch: 1.05, rate: 1.0 } });
if (!S.mascot) S.mascot = JSON.parse(JSON.stringify(DEFAULT_MASCOT));

// ------------------------------------------------------------------ companion: Look = Lifelike (TalkingHead 3D mentors, default) | Cartoon (mascot.js)
// `companion` is a stable facade; window.SeroCompanion is aliased to the active renderer (same API, also used by the Android bridge).
S.look = 'lifelike';   // the low-resolution cartoon mascot is retired: the high-resolution lifelike mentors only
const C = { cur: null, kind: null, gen: 0, motion: {}, visible: true, coachArgs: null };
const API_FNS = ['setLook', 'getLook', 'update', 'emote', 'gesture', 'pointAt', 'speak', 'say', 'breath', 'callCoach', 'dismissCoach', 'setVisible', 'info', 'stunt', 'stopStunt', 'perform'];
const companion = { get stage() { return C.cur && C.cur.stage; }, get kind() { return C.kind; } };
API_FNS.forEach(k => { companion[k] = (...a) => { try { return C.cur && C.cur[k] ? C.cur[k](...a) : undefined; } catch (e) { console.warn('companion.' + k, e); } }; });
companion.update = s => { Object.assign(C.motion, s || {}); return C.cur && C.cur.update(s); };
companion.setVisible = on => { C.visible = !!on; return C.cur && C.cur.setVisible(on); };
companion.callCoach = (...a) => { C.coachArgs = a; return C.cur && C.cur.callCoach(...a); };
companion.dismissCoach = () => { C.coachArgs = null; return C.cur && C.cur.dismissCoach(); };
companion.info = () => (C.cur && C.cur.info()) || { main: null, coach: null, offscreen: false };
function mountBox() { const b = document.createElement('div'); b.style.cssText = 'position:absolute;inset:0;pointer-events:none'; $('companion').appendChild(b); return b; }
async function setLookMode(mode, why) {
  const gen = ++C.gen; mode = 'lifelike';
  let next = null;
  try {
    const mod = await import('./lifelike.js'); if (gen !== C.gen) return;
    const box = mountBox();
    next = mod.installLifelike(box, { look: S.mascot, video: cam, onError: e => { if (C.cur === next) status('3D mentor failed to load: ' + ((e && e.message) || e), ''); } });
    next._box = box;
  } catch (e) { console.error('lifelike renderer unavailable', e); status('3D mentor failed to load: ' + (e && e.message || e), ''); return; }
  const old = C.cur; C.cur = next; C.kind = mode; S.look = mode; window.SeroCompanion = next;
  next.update(Object.assign({ headYaw: S.yaw, headPitch: S.pitch }, C.motion)); next.setVisible(C.visible);
  if (C.coachArgs) next.callCoach(...C.coachArgs);
  if (old) { try { if (old.kind === 'lifelike') old.destroy(); else old.stage.destroy(); } catch (e) { /* ignore */ } if (old._box) old._box.remove(); }
  LS.set('look', 'lifelike');
}
// icon buttons keep their SVG; the label lives in the tooltip (data-tip), aria-label and a visually hidden span
function setTip(b, t) { if (!b) return; b.dataset.tip = t; b.setAttribute('aria-label', t); const l = b.querySelector('.lbl,.t'); if (l) l.textContent = t; else b.textContent = t; }
window.SeroSim = S;
// lifelike mentor settings (stored by lifelike.js under sero.lifelike.*; applied live when the lifelike look is on)
const LL = { get: (k, d) => LS.get('lifelike.' + k, d), set: (k, v) => LS.set('lifelike.' + k, v) };
function syncLifelikeSettings() {
  if ($('sRealism')) $('sRealism').value = LL.get('realism', 'auto');
  if ($('sStyle')) $('sStyle').value = LL.get('style', 'classic');
  if ($('sGlamour')) $('sGlamour').value = LL.get('glamour', false) ? 'on' : 'off';
  if ($('sCinema')) $('sCinema').value = LL.get('cinema3', true) ? 'on' : 'off';   // same key + default as lifelike.js
}
function applyLifelikeSettings(which) {
  const live = C.kind === 'lifelike' && C.cur && C.cur.setRealism ? C.cur : null;
  if (which === 'realism') { const m = $('sRealism').value; if (live) live.setRealism(m); else LL.set('realism', m); }
  else { const o = { style: $('sStyle').value, glamour: $('sGlamour').value === 'on' }; if (live) live.setStyle(o); else { LL.set('style', o.style); LL.set('glamour', o.glamour); } }
}
['sRealism', 'sStyle', 'sGlamour'].forEach(id => { const el = $(id); if (el) el.onchange = () => applyLifelikeSettings(id === 'sRealism' ? 'realism' : 'style'); });
if ($('sCinema')) $('sCinema').onchange = () => { const on = $('sCinema').value === 'on', live = C.kind === 'lifelike' && C.cur && C.cur.setCinema ? C.cur : null;
  if (live) live.setCinema(on); else LL.set('cinema3', on); };
// life-size placement (lifelike.js setPlacement): mode / distance / the wearer's eye height
function syncPlacement() {
  const pick = (id, v) => { const el = $(id); if (!el) return; const o = [...el.options].reduce((b, x) => Math.abs(+x.value - v) < Math.abs(+b.value - v) ? x : b, el.options[0]); el.value = o.value; };
  if ($('sPlacement')) $('sPlacement').value = LL.get('placement', /Android/i.test(navigator.userAgent) && !/IMA301|INMO/i.test(navigator.userAgent) ? 'framed' : 'life');
  pick('sDist', +LL.get('dist', 2)); pick('sSide', +LL.get('side', -0.35)); pick('sEyeH', +LL.get('eyeHeight', 1.62));
}
['sPlacement', 'sDist', 'sSide', 'sEyeH'].forEach(id => { const el = $(id); if (!el) return; el.onchange = () => {
  const o = { mode: $('sPlacement').value, dist: +$('sDist').value, side: +$('sSide').value, eyeHeight: +$('sEyeH').value }, live = C.kind === 'lifelike' && C.cur && C.cur.setPlacement ? C.cur : null;
  if (live) live.setPlacement(o); else { LL.set('placement', o.mode); LL.set('dist', o.dist); LL.set('side', o.side); LL.set('eyeHeight', o.eyeHeight); } }; });
syncPlacement();
if ($('sLipsync')) { $('sLipsync').value = LL.get('lipsync3d', false) ? 'on' : 'off';
  $('sLipsync').onchange = () => { const on = $('sLipsync').value === 'on'; LL.set('lipsync3d', on);
    const st = C.kind === 'lifelike' && C.cur && C.cur.stage; if (st && st.cinema) st.cinema.sync3d = on; }; }
syncLifelikeSettings();
S.setLookMode = m => setLookMode(m, 'user');
S.viewToFrame = (px, py) => viewToFrame(px, py);   // ---- eye tracking hook (eyetrack.js maps screen gaze -> camera frame)

// ------------------------------------------------------------------ camera
const cam = $('cam');
setLookMode(S.look, 'boot');

// browsers start audio suspended until a user gesture: wake the avatar's audio graph on the first one
['pointerdown', 'keydown'].forEach(ev => window.addEventListener(ev, () => { try { const st = companion.stage; if (st && st.audioCtx && st.audioCtx.state === 'suspended') st.audioCtx.resume().catch(() => {}); } catch (e) { /* ignore */ } }, true));
async function startCam() {
  try {
    const st = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'environment' }, audio: false });
    cam.srcObject = st; await cam.play().catch(() => {});
    setTimeout(() => { if (!cam.videoWidth) noCamScene(); }, 6000);   // a stream that never delivers frames = no camera
    cam.addEventListener('loadeddata', () => { document.getElementById('view').classList.remove('nocam'); document.getElementById('nocam').style.display = 'none'; });
  } catch (e) {
    noCamScene(); console.info('camera unavailable:', e.message);
    // say why instead of only the backdrop: a blocked permission is fixed in the address bar, a busy camera by closing the other app
    const why = e && e.name === 'NotAllowedError' ? 'Camera blocked: allow it with the camera icon in the address bar, then reload'
      : e && (e.name === 'NotReadableError' || e.name === 'TrackStartError') ? 'Camera busy: another app or window is using it' : 'No camera found';
    setTimeout(() => { try { flashCard({ kind: 'tip', text: why }); } catch (x) { status(why, ''); } }, 1500);
  }
}
// no camera: a calm, softly blurred park-and-city view at dusk (procedural, nothing loaded or sent) instead of an error
function noCamScene() {
  $('view').classList.add('nocam'); $('nocam').style.display = 'block';
  const cv = $('demoCanvas'); if (!cv) return;
  const draw = () => {
    const W = cv.width = Math.round(innerWidth / 2), H = cv.height = Math.round(innerHeight / 2), g = cv.getContext('2d');
    let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const sky = g.createLinearGradient(0, 0, 0, H * 0.62);
    sky.addColorStop(0, '#2c3f63'); sky.addColorStop(0.55, '#7d7f9e'); sky.addColorStop(1, '#e7b48a');
    g.fillStyle = sky; g.fillRect(0, 0, W, H);
    const sun = g.createRadialGradient(W * 0.68, H * 0.56, 0, W * 0.68, H * 0.56, H * 0.5);
    sun.addColorStop(0, 'rgba(255,214,160,.85)'); sun.addColorStop(1, 'rgba(255,214,160,0)'); g.fillStyle = sun; g.fillRect(0, 0, W, H);
    for (let layer = 0; layer < 2; layer++) {   // skyline: far (hazy) then near, with a few lit windows
      let x = -10; const base = H * (0.6 + layer * 0.03);
      while (x < W) { const w = W * (0.04 + rnd() * 0.06), h = H * (0.12 + rnd() * (layer ? 0.32 : 0.22));
        g.fillStyle = layer ? '#323a4d' : '#59607a'; g.fillRect(x, base - h, w, h + 2);
        if (layer) { g.fillStyle = 'rgba(255,214,150,.75)'; for (let wy = base - h + 6; wy < base - 6; wy += 7) for (let wx = x + 3; wx < x + w - 4; wx += 6) if (rnd() < 0.18) g.fillRect(wx, wy, 2.5, 3); }
        x += w + W * 0.004; }
    }
    const lawn = g.createLinearGradient(0, H * 0.62, 0, H); lawn.addColorStop(0, '#3e5a3a'); lawn.addColorStop(1, '#1f2d1f');
    g.fillStyle = lawn; g.fillRect(0, H * 0.62, W, H);
    g.fillStyle = '#b9a58a'; g.beginPath(); g.moveTo(W * 0.47, H * 0.62); g.lineTo(W * 0.53, H * 0.62); g.lineTo(W * 0.8, H); g.lineTo(W * 0.2, H); g.closePath(); g.fill();
    for (let i = 0; i < 9; i++) {   // trees either side of the path
      const left = i % 2 === 0, k = i / 9, tx = left ? W * (0.05 + k * 0.33) : W * (0.62 + k * 0.33), ty = H * (0.63 + rnd() * 0.05), r = H * (0.06 + rnd() * 0.05);
      g.fillStyle = '#2a2219'; g.fillRect(tx - 2, ty - r * 0.3, 4, r * 1.1);
      g.fillStyle = ['#355a35', '#41693c', '#2e4d31'][i % 3]; g.beginPath(); g.arc(tx, ty - r * 0.8, r, 0, 7); g.arc(tx - r * 0.6, ty - r * 0.5, r * 0.7, 0, 7); g.arc(tx + r * 0.6, ty - r * 0.55, r * 0.75, 0, 7); g.fill();
    }
    [[0.3, 0.7], [0.72, 0.72]].forEach(([fx, fy]) => { const x = W * fx, y = H * fy, lg = g.createRadialGradient(x, y, 0, x, y, H * 0.12);
      lg.addColorStop(0, 'rgba(255,230,170,.9)'); lg.addColorStop(1, 'rgba(255,230,170,0)'); g.fillStyle = lg; g.fillRect(x - H * 0.12, y - H * 0.12, H * 0.24, H * 0.24);
      g.fillStyle = '#1b1b1f'; g.fillRect(x - 1, y, 2, H * 0.2); });
  };
  draw(); addEventListener('resize', draw);
}
startCam();
const grab = document.createElement('canvas');
function captureFrame() {
  if (!$('frameOn').checked || !cam.videoWidth) return null;
  const k = 768 / Math.max(cam.videoWidth, cam.videoHeight); grab.width = Math.round(cam.videoWidth * k); grab.height = Math.round(cam.videoHeight * k);
  grab.getContext('2d').drawImage(cam, 0, 0, grab.width, grab.height);
  try { return grab.toDataURL('image/jpeg', 0.8); } catch (e) { return null; }
}
// display px <-> camera frame fractions (object-fit: cover crops the video)
function frameToView(fx, fy) {
  const W = innerWidth, H = innerHeight, vw = cam.videoWidth || 16, vh = cam.videoHeight || 9, k = Math.max(W / vw, H / vh);
  return { x: W / 2 + (fx - 0.5) * vw * k, y: H / 2 + (fy - 0.5) * vh * k };
}
function viewToFrame(px, py) {
  const W = innerWidth, H = innerHeight, vw = cam.videoWidth || 16, vh = cam.videoHeight || 9, k = Math.max(W / vw, H / vh);
  return { x: clamp(0.5 + (px - W / 2) / (vw * k), 0, 1), y: clamp(0.5 + (py - H / 2) / (vh * k), 0, 1) };
}

// ------------------------------------------------------------------ gaze (mouse), Shift freezes
const gazeEl = $('gaze');
let mouse = { x: innerWidth / 2, y: innerHeight * 0.45 };
$('view').addEventListener('pointermove', e => {
  mouse = { x: e.clientX, y: e.clientY };
  if (window.SeroEyeTrack && window.SeroEyeTrack.locked && window.SeroEyeTrack.locked()) return;   // ---- eye tracking hook: eyes drive gaze, mouse = fallback
  if (e.shiftKey) { S.gazeFrozen = true; gazeEl.classList.add('frozen'); return; }
  S.gazeFrozen = false; gazeEl.classList.remove('frozen');
  const g = viewToFrame(e.clientX, e.clientY);
  if (Math.hypot(g.x - S.lastGazeMove.x, g.y - S.lastGazeMove.y) > 0.035) { S.fixStart = performance.now(); S.lastGazeMove = g; }
  S.gaze = g; gazeEl.style.left = e.clientX + 'px'; gazeEl.style.top = e.clientY + 'px';
});
gazeEl.style.left = mouse.x + 'px'; gazeEl.style.top = mouse.y + 'px';

// ------------------------------------------------------------------ sensors (sliders + synthetic generators)
const sl = id => $(id), val = id => +$(id).value;
const fmt = { load: v => (v / 100).toFixed(2), stress: v => (v / 100).toFixed(2), asym: v => (v / 100).toFixed(2), pupil: v => (v / 10).toFixed(1) };
['bpm', 'rmssd', 'load', 'stress', 'asym', 'cadence', 'yaw', 'pitch', 'pupil'].forEach(id => {
  const upd = () => { $(id + 'O').textContent = fmt[id] ? fmt[id](val(id)) : val(id); };
  sl(id).addEventListener('input', () => { upd(); if (id === 'yaw') S.yaw = val('yaw'); if (id === 'pitch') S.pitch = val('pitch'); onMotionChange(); });
  sl(id).upd = upd; upd();
});
const setSl = (id, v) => { sl(id).value = v; sl(id).upd(); };
$('motion').addEventListener('change', () => { const m = $('motion').value;
  setSl('cadence', m === 'walking' ? 104 : m === 'running' ? 162 : 0); onMotionChange(); });
function onMotionChange() {
  const m = $('motion').value, walking = m === 'walking' || m === 'running';
  $('walkBtn').classList.toggle('on', walking);
  companion.update({ headYaw: S.yaw, headPitch: S.pitch, walking, cadence: val('cadence') });
  companion.setVisible(m !== 'driving');   // driving: no visuals
  if (m === 'driving') { clearHud(); stopExercise(); showReadout(null); }
}
function setWalking(on) { $('motion').value = on ? 'walking' : 'still'; setSl('cadence', on ? 104 : 0); onMotionChange(); }
$('walkBtn').onclick = () => setWalking(!['walking', 'running'].includes($('motion').value));
// realistic generators
let tSyn = 0, stressEpisode = 0, motionPlan = { state: 'still', until: 0 };
function synth(dt) {
  tSyn += dt; const m = $('motion').value, act = m === 'running' ? 2 : m === 'walking' ? 1 : 0;
  if ($('autoFnirs').checked) {
    if (Math.random() < dt / 90) stressEpisode = 25 + Math.random() * 35;   // occasional stress episode
    stressEpisode = Math.max(0, stressEpisode - dt);
    const st = clamp(0.25 + 0.08 * Math.sin(tSyn / 23) + (stressEpisode > 0 ? 0.5 * Math.min(1, stressEpisode / 8) : 0) + (Math.random() - 0.5) * 0.04, 0, 1);
    const ld = clamp(0.42 + 0.18 * Math.sin(tSyn / 37 + 1) + 0.15 * st + (Math.random() - 0.5) * 0.05, 0, 1);
    setSl('stress', Math.round(st * 100)); setSl('load', Math.round(ld * 100)); setSl('asym', Math.round(clamp(0.15 - st * 0.5 + Math.sin(tSyn / 51) * 0.15, -1, 1) * 100));
  }
  if ($('autoHeart').checked) {
    const target = 66 + act * 28 + val('stress') * 0.25 + 3 * Math.sin(tSyn / 9);
    S.hr.bpm += (target - S.hr.bpm) * Math.min(1, dt / 6) + (Math.random() - 0.5) * 0.8;
    const rm = clamp(58 - val('stress') * 0.42 - act * 9 + 4 * Math.sin(tSyn / 13) + (Math.random() - 0.5) * 2, 8, 110);
    S.hr.rmssd += (rm - S.hr.rmssd) * Math.min(1, dt / 4);
    setSl('bpm', Math.round(S.hr.bpm)); setSl('rmssd', Math.round(S.hr.rmssd));
  }
  if ($('autoEyes').checked) setSl('pupil', Math.round(clamp(32 + val('stress') * 0.18 + val('load') * 0.08 + Math.sin(tSyn / 5) * 2, 20, 80)));
  if ($('autoMotion').checked && tSyn > motionPlan.until) {
    const r = Math.random(); motionPlan = { state: r < 0.55 ? 'still' : r < 0.92 ? 'walking' : 'running', until: tSyn + 15 + Math.random() * 40 };
    $('motion').value = motionPlan.state; setSl('cadence', motionPlan.state === 'walking' ? 96 + Math.round(Math.random() * 18) : motionPlan.state === 'running' ? 150 + Math.round(Math.random() * 20) : 0); onMotionChange();
  }
  S.hr.hist.push(val('bpm')); if (S.hr.hist.length > 30) S.hr.hist.shift();
}
function sensors() {
  const m = $('motion').value, h = S.hr.hist, d = h.length > 10 ? h[h.length - 1] - h[0] : 0;
  const lt = $('ltime').value || new Date().toTimeString().slice(0, 5);
  const s = {
    t: Math.floor(Date.now() / 1000),
    gaze: { x: +S.gaze.x.toFixed(3), y: +S.gaze.y.toFixed(3), fix_ms: Math.round(performance.now() - S.fixStart), pupil_mm: val('pupil') / 10 },
    heart: { bpm: val('bpm'), rmssd_ms: val('rmssd'), trend: d > 4 ? 'rising' : d < -4 ? 'falling' : 'stable' },
    fnirs: { load: val('load') / 100, stress: val('stress') / 100, asym: val('asym') / 100, quality: $('quality').value },
    motion: { state: m, cadence: val('cadence'), yaw: S.yaw, pitch: S.pitch },
    ctx: { local_time: lt, light: $('light').value }
  };
  if (m === 'driving') s.motion.speed_kmh = 50;
  if ($('place').value.trim()) s.ctx.place = $('place').value.trim();
  if ($('convo').checked) s.ctx.conversation = true;
  // ---- fNIRS replay hook: real recordings (fnirs_panel.js) replace the slider block while a replay source is selected
  try { const fb = window.SeroFnirs && window.SeroFnirs.block && window.SeroFnirs.block(); if (fb) s.fnirs = fb; } catch (e) { console.warn('fnirs replay', e); }
  // ---- eye tracking hook: webcam gaze (eyetrack.js) replaces the mouse gaze while the eyes are LOCKED
  try { const eg = window.SeroEyeTrack && window.SeroEyeTrack.snapshot && window.SeroEyeTrack.snapshot(); if (eg) { if (eg.pupil_mm == null) eg.pupil_mm = s.gaze.pupil_mm; s.gaze = eg; } } catch (e) { console.warn('eyetrack', e); }
  // ---- end hooks
  try { if (window.SeroPerception && window.SeroPerception.snapshot) { const v = window.SeroPerception.snapshot(); if (v) { s.vision = v; if (v.gaze_target && !s.gaze.target) s.gaze.target = v.gaze_target; } } } catch (e) { console.warn('perception snapshot', e); }
  try { if (window.SeroVoice && window.SeroVoice.snapshot) { const a = window.SeroVoice.snapshot(); if (a) s.audio = a; } } catch (e) { console.warn('voice snapshot', e); }
  return s;
}

// ------------------------------------------------------------------ head turning (keys)
const keys = new Set();
addEventListener('keydown', e => {
  if (e.target.matches('input,textarea,select')) { if (e.key === 'Enter' && e.target.id === 'say') sendText(); return; }
  keys.add(e.key.toLowerCase());
  if (e.key === 'Enter') { $('say').focus(); e.preventDefault(); }
  if (e.key.toLowerCase() === 'w') setWalking(!['walking', 'running'].includes($('motion').value));
  if (e.key === 'Escape') { stopExercise(); closeModal(); }
  if (e.key === 'Shift') { S.gazeFrozen = true; gazeEl.classList.add('frozen'); }
  if (e.key.startsWith('Arrow')) e.preventDefault();
});
addEventListener('keyup', e => { keys.delete(e.key.toLowerCase()); if (e.key === 'Shift') { S.gazeFrozen = false; gazeEl.classList.remove('frozen'); } });
function keyTurn(dt) {
  let dy = 0, dp = 0;
  if (keys.has('arrowleft') || keys.has('q')) dy -= 1; if (keys.has('arrowright') || keys.has('e')) dy += 1;
  if (keys.has('arrowup')) dp += 1; if (keys.has('arrowdown')) dp -= 1;
  if (dy || dp) {
    S.yaw = clamp(S.yaw + dy * 90 * dt, -180, 180); S.pitch = clamp(S.pitch + dp * 50 * dt, -45, 45);
    setSl('yaw', Math.round(S.yaw)); setSl('pitch', Math.round(S.pitch)); onMotionChange();
  } else if (!keys.size && Math.abs(S.yaw) > 0.01 && S.recentre) { /* optional recentre */ }
}

// ------------------------------------------------------------------ main loop
let lastT = performance.now(), synthAcc = 0, derivedAcc = 0;
function loop() {
  const now = performance.now(), dt = Math.min(0.1, (now - lastT) / 1000); lastT = now;
  keyTurn(dt); synthAcc += dt; derivedAcc += dt;
  if (synthAcc > 0.5) { synth(synthAcc); synthAcc = 0; }
  if (derivedAcc > 5) { derivedAcc = 0; api('sensors', { sensors: sensors(), profile: profilePayload() }).then(r => showDerived(r.derived)).catch(() => {}); }
  // proactive
  const n = clamp(+$('proN').value || 600, 5, 3600);
  if ($('proOn').checked && !S.busy && !S.listening && !S.exercise && Date.now() - S.lastProactive > n * 1000 && !speaking()) { S.lastProactive = Date.now(); turn({ proactive: true }); }
  updateLabels(); placeReadout(); placeSources();
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
function showDerived(d) { if (!d) return; const st = (d.states || []).join(', ') || 'calm'; $('derived').textContent = 'derived: ' + st; }

// ------------------------------------------------------------------ speech in
// Keeps listening through the short pauses inside a sentence (continuous): sends after MIC_SILENCE_MS without new words, or at
// once when the mic is clicked again. (It used to send at the first pause, i.e. at Chrome's first "final" phrase.)
let rec = null, recOn = false, recText = '', recTimer = null;
const MIC_SILENCE_MS = 2500;
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
// ---- listening: while the mic is on the user has the floor. A reply still on its way is held, not spoken (it used to start talking
// over the user, and the mic heard it); it is used after all when nothing was said. S.listening also holds back check-ins, reminders, PC tasks.
const NOD_MS = 4000;
let held = null, nodAt = 0, heardFinal = 0;
function listenStart() {
  S.listening = true; nodAt = performance.now(); heardFinal = 0;
  const was = turnSeq, waiting = inflight > 0;
  hush();                                              // stops the voice and moves turnSeq on: the reply on its way is no longer current
  held = waiting ? { seq: was, now: turnSeq, got: null } : null;
  setMood(null); companion.emote('calm'); status('listening', 'live');
}
function listenEnd(said) {
  if (!S.listening) return; S.listening = false;
  const h = held; held = null;
  if (!said) status(inflight ? 'thinking' : 'ready', inflight ? 'busy' : 'live');
  if (said || !h || turnSeq !== h.now) return;
  turnSeq = h.seq;                                     // nothing was said: the held reply is current again
  if (h.got) { h.got._seq = h.seq; renderTurn(h.got.turn, h.got); }
}
// the mentor reacts while the user is still talking: the face follows the news, a small nod when a phrase is finished
function listenReact(text, finals) {
  const m = moodOf(text);
  if (m && m !== curMood) { setMood(m); companion.emote(m === 'sad' ? 'concerned' : 'happy'); }
  const now = performance.now();
  if (finals > heardFinal) { heardFinal = finals; if (now - nodAt > NOD_MS) { nodAt = now; companion.gesture('nod', 1.2); } }
}
function micDone() {   // stop listening and send what was heard (once)
  clearTimeout(recTimer); recTimer = null;
  const t = recText.trim(); recText = '';
  if (recOn) { recOn = false; try { rec.stop(); } catch (e) { /* already stopped */ } }
  $('mic').classList.remove('rec');
  if (t) { $('say').value = t; sendText(); } else listenEnd(false);
}
if (SR) {
  rec = new SR(); rec.lang = navigator.language || 'en-US'; rec.interimResults = true; rec.continuous = true;
  rec.onresult = e => {
    let fin = '', tmp = ''; for (const r of e.results) (r.isFinal ? (fin += r[0].transcript + ' ') : (tmp += r[0].transcript));
    recText = (fin + tmp).replace(/\s+/g, ' ').trim(); $('say').value = recText;
    if (recOn) listenReact(recText, [...e.results].filter(r => r.isFinal).length);
    clearTimeout(recTimer); recTimer = setTimeout(micDone, MIC_SILENCE_MS);   // every new word restarts the silence timer
  };
  rec.onend = () => { if (recOn) micDone(); };   // Chrome may end a long session itself: send what we have
  rec.onerror = e => { if (e.error === 'no-speech') return; recOn = false; recText = ''; clearTimeout(recTimer); $('mic').classList.remove('rec'); listenEnd(false); status('mic: ' + e.error); };
} else $('mic').title = 'Speech recognition is not available in this browser; type instead';
$('mic').onclick = () => { if (!rec) { $('say').focus(); return; } if (recOn) { micDone(); return; }
  try { rec.start(); recOn = true; recText = ''; $('say').value = ''; $('mic').classList.add('rec'); listenStart(); } catch (e) { /* already started */ } };
$('send').onclick = () => sendText();
function sendText() {
  if (recOn) { clearTimeout(recTimer); recTimer = null; recText = ''; recOn = false; try { rec.stop(); } catch (e) { /* stopped */ } $('mic').classList.remove('rec'); }
  const t = $('say').value.trim(); listenEnd(!!t); if (!t) return; $('say').value = ''; turn({ text: t }); }

// ------------------------------------------------------------------ speech out
let voices = [];
function loadVoices() { voices = window.speechSynthesis ? speechSynthesis.getVoices() : []; const sel = $('vName'), cur = (S.mascot.voice || {}).name || '';
  sel.innerHTML = '<option value="">System default</option>' + voices.map(v => `<option${v.name === cur ? ' selected' : ''}>${v.name.replace(/</g, '')}</option>`).join(''); }
if (window.speechSynthesis) { speechSynthesis.onvoiceschanged = loadVoices; loadVoices(); }
let talking = false;
const speaking = () => talking || (window.speechSynthesis && speechSynthesis.speaking);
let talkTimer = null, speechGen = 0, ttsAudio = null, lastSaid = { text: '', at: 0 };
const TTS = { off: false, retryAt: 0 };
// stop whatever is being said (neural clip on the avatar or <audio>, or browser speech)
function stopSpeech() {
  speechGen++; clearTimeout(talkTimer);
  if (typeof LIVE !== 'undefined' && LIVE.on) livePost('stop');   // the live face stops too (queued voice in Unreal dropped)
  if (ttsAudio) { const a = ttsAudio; ttsAudio = null; try { a.pause(); } catch (e) { /* ignore */ } }
  try { if (C.cur && C.cur.stopSpeech) C.cur.stopSpeech(); } catch (e) { /* ignore */ }
  if (window.speechSynthesis) speechSynthesis.cancel();
  if (talking) { talking = false; companion.speak(false); }
}
window.SeroSim.stopSpeech = stopSpeech;
// POST /api/tts -> {audio_b64, mime, words:[{text, offset_ms, duration_ms}], sentences, count}; one sentence per request
async function ttsGet(text, coach, i, vo, tries) {
  try { return await ttsGet1(text, coach, i, vo); }
  catch (e) { if ((tries || 0) >= 2 || TTS.off) throw e; await new Promise(r => setTimeout(r, 700)); return ttsGet(text, coach, i, vo, (tries || 0) + 1); }   // edge-tts hiccups: retry before the browser voice
}
// the main mentor's film clip gets a real mouth per sentence (server: local MuseTalk worker); null = none / not available
function lipsFor(coach) { try { const c = C.cur, t = (!coach || coach === 'main') && c && c.lipsTarget ? c.lipsTarget() : null;
  if (t && curMood) t.mood = curMood; return t; } catch (e) { return null; } }   // mood: the conversation's face for plain sentences
async function ttsGet1(text, coach, i, vo) {
  if (TTS.off) throw new Error('tts unavailable');
  const r = await fetch('./api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ text, coach, sentence: i, lips: lipsFor(coach) }, vo)) });
  if (r.status === 404) { TTS.off = true; throw new Error('no /api/tts'); }
  if (!r.ok) { if (r.status === 503) TTS.retryAt = Date.now() + 60000; throw new Error('tts ' + r.status); }
  const j = await r.json(); if (!j.audio_b64) throw new Error('tts: no audio'); return j;
}
// play one clip: lifelike avatar (lip-sync from word timings) or an <audio> element with the cartoon mouth driven by the same timings
// ---- live mentor (2026-12-06): Unreal renders the main mentor live (voice-driven face, mood); the page shows its stream
// (cinema.js setLive) and plays each sentence's audio LIVE.delay ms after handing it to Unreal, so voice and lips line up.
const LIVE = { on: false, delay: 380, ss: null, enabled: LS.get('liveMentor', true) };
async function liveCheck() {
  try {
    const st = await (await fetch('./api/live/status', { cache: 'no-store' })).json();
    const want = !!(st.active && LIVE.enabled && C.cur && C.cur.setLive);
    LIVE.delay = st.delay_ms || LIVE.delay; LIVE.ss = st.ss;
    if (want !== LIVE.on) { LIVE.on = want; try { C.cur && C.cur.setLive && C.cur.setLive(want, st.ss); } catch (e) { /* not lifelike */ } }
    if (LIVE.on && st.frames) {   // framing: glasses full body (tilt the head to see her feet); a desktop life-size view head..hips (sharper face)
      let life = false; try { life = (C.cur.getPlacement && C.cur.getPlacement().mode) === 'life'; } catch (e) { /* ignore */ }
      const glasses = /IMA301|INMO|Air3/i.test(navigator.userAgent), want = life && !glasses ? 'close' : 'full';
      if (st.frame !== want || Date.now() - (LIVE.frameAt || 0) > 30000) { livePost('frame', { name: want }); st.frame = want; LIVE.frameAt = Date.now(); }   // re-sent: a restarted Play session is back on 'full'
      try { C.cur.setLiveFrame && C.cur.setLiveFrame(st.frames[st.frame]); } catch (e) { /* ignore */ }
    }
  } catch (e) { /* server without live support */ }
}
setInterval(liveCheck, 5000); setTimeout(liveCheck, 1500);
const livePost = (path, body) => path === 'frame' ? liveFetch(path, body).catch(() => {}) : liveSend(path, body);
function liveFetch(path, body, signal) { return fetch('./api/live/' + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}), signal }); }
// mood, voice and stop reach Unreal in the order they were sent (the server answers requests in parallel: a "stop" could overtake the
// sentence it was meant to stop, and the first of two moods could win). ok(): checked when its turn comes; false = no longer wanted.
let liveQ = Promise.resolve();
function liveSend(path, body, ok) {
  const p = liveQ.then(async () => {
    if (ok && !ok()) return null;
    const c = new AbortController(), t = setTimeout(() => c.abort(), 8000);   // a stuck request never blocks the face for long
    try { return await liveFetch(path, body, c.signal); } catch (e) { return null; } finally { clearTimeout(t); }
  });
  liveQ = p; return p;
}
function liveMood(emotion) { if (LIVE.on && emotion) { LIVE.mood = emotion; livePost('mood', { emotion }); } }
window.SeroSim.live = LIVE;
async function livePlay(clip, toks, gen) {
  const r = await liveSend('say', { audio_b64: clip.audio_b64 }, () => gen === speechGen);
  if (gen !== speechGen) return;
  if (!r || !r.ok) throw new Error('live say ' + (r ? r.status : 'failed'));
  await new Promise(z => setTimeout(z, LIVE.delay));                      // the streamed face is ~LIVE.delay behind: hold the voice
  if (gen !== speechGen) return;
  await new Promise((res, rej) => {
    const a = new Audio('data:' + (clip.mime || 'audio/mpeg') + ';base64,' + clip.audio_b64);
    ttsAudio = a; talking = true; subRun(toks, () => a.paused && !a.currentTime ? null : a.currentTime * 1000);
    a.onended = () => res(); a.onpause = () => { if (ttsAudio !== a) res(); };
    a.onerror = () => rej(new Error('audio decode/play error'));
    a.play().catch(rej);
  });
}
async function playClip(clip, who, gen, sentence) {
  if (gen !== speechGen) return;
  const impl = C.cur, toks = timedTokens(sentence || (clip.words || []).map(w => w.text).join(' '), clip.words || []);
  if (LIVE.on && (!who || who === 'main') && impl && impl.liveShowing && impl.liveShowing()) {
    try { await livePlay(clip, toks, gen); return; } catch (e) { console.info('live mentor speech failed, local voice:', e && e.message); if (gen !== speechGen) return; }
  }
  if (impl && impl.kind === 'lifelike' && impl.speakTTS) {
    let t0 = null; subRun(toks, () => t0 == null ? null : performance.now() - t0);   // the subtitle clock starts with the audio
    try { await impl.speakTTS({ audio_b64: clip.audio_b64, words: clip.words, lips: who === "main" || !who ? clip.lips : null, text: sentence, onstart: () => { t0 = performance.now(); } }, who); return; }
    catch (e) { console.info('avatar speech unavailable, neural voice without lip-sync:', e && e.message); if (gen !== speechGen) return; }   // keep the neural voice (never the robotic browser one)
  }
  await new Promise((res, rej) => {
    const a = new Audio('data:' + (clip.mime || 'audio/mpeg') + ';base64,' + clip.audio_b64), words = clip.words || []; let raf = 0;
    ttsAudio = a; subRun(toks, () => a.paused && !a.currentTime ? null : a.currentTime * 1000);
    const tick = () => { if (ttsAudio !== a) return; const t = a.currentTime * 1000, w = words.find(x => t >= x.offset_ms - 30 && t <= x.offset_ms + x.duration_ms);
      companion.speak(w ? 0.5 + 0.5 * Math.abs(Math.sin(t / 75)) : 0.06); raf = requestAnimationFrame(tick); };
    const done = () => { cancelAnimationFrame(raf); companion.speak(0); res(); };
    a.onended = done; a.onpause = () => { if (ttsAudio !== a) done(); };
    a.onerror = () => { cancelAnimationFrame(raf); rej(new Error('audio decode/play error')); };
    a.play().then(() => { raf = requestAnimationFrame(tick); }).catch(rej);
  });
}
// sentence by sentence: sentence 0 is fetched first, sentence i+1 is fetched while sentence i plays
async function ttsSpeak(text, coach, who, gen, vo) {
  let cur;
  try { cur = await ttsGet(text, coach, 0, vo); } catch (e) { e.rest = text; throw e; }
  const sentences = cur.sentences && cur.sentences.length ? cur.sentences : [text], n = cur.count || sentences.length;
  const pre = i => { if (i >= n) return null; const p = ttsGet(text, coach, i, vo); p.catch(() => {}); return p; };
  let next = pre(1);
  for (let i = 0; i < n; i++) {
    if (gen !== speechGen) return;
    visualStep(i);                                        // the explainer animation moves on with each spoken sentence
    try { await playClip(cur, who, gen, sentences[i]); } catch (e) { e.rest = sentences.slice(i).join(' '); throw e; }
    if (i + 1 >= n || gen !== speechGen) return;
    try { cur = await next; } catch (e) { e.rest = sentences.slice(i + 1).join(' '); throw e; }
    next = pre(i + 2);
  }
}
// explainer animation (visual.js): step i while sentence i is spoken
function visualStep(i) { try { if (window.SeroVisual && window.SeroVisual.active()) window.SeroVisual.stepTo(i); } catch (e) { console.warn('visual', e); } }
function showVisual(v, speak) {
  const V = window.SeroVisual; if (!V) return;
  if (!v) { V.clear(); return; }
  const words = String(speak || '').split(/\s+/).length;
  // neural TTS steps it per sentence; browser voice / voice off: a clock at the reading pace; it stays up a while after
  V.show(v, { auto: TTS.off || !S.voiceOn ? Math.max(1800, words * 330 / 3) : false, holdMs: 9000 + words * 450 });
}
// gender ('F' / 'M') of the body the speaker is drawn with (lifelike mentors); null for the cartoon mascot
function bodyGender(who) { try { const i = companion.info && companion.info(); return (i && (who === 'coach' ? i.coachGender : i.gender)) || null; } catch (e) { return null; } }
// browser voices carry no gender field: well-known voice names (Windows / macOS / Chrome / Android) decide
const VOICE_F = /\b(female|woman|zira|aria|jenny|ava|emma|michelle|sonia|libby|natasha|clara|emily|hazel|susan|samantha|victoria|karen|moira|tessa|fiona|serena|allison|joanna|salli|kimberly|ivy|kendra|catherine|linda|heera|neerja|google uk english female|google us english)\b/i;
const VOICE_M = /\b(male|man|david|mark|guy|andrew|brian|christopher|eric|roger|steffan|ryan|thomas|liam|george|james|richard|daniel|alex|fred|oliver|arthur|aaron|tom|ravi|prabhat|google uk english male)\b/i;
function voiceGender(v) { const n = (v && v.name) || ''; return VOICE_M.test(n) && !/female/i.test(n) ? 'M' : VOICE_F.test(n) ? 'F' : null; }
function browserSpeak(text, c, mv, end, gender) {
  const pitch = c ? (c.voice && c.voice.pitch) || 1 : mv.pitch || 1, rate = c ? (c.voice && c.voice.rate) || 1 : mv.rate || 1;
  const est = 600 + text.split(/\s+/).length * 330 / rate;
  companion.speak(true);
  if (!window.speechSynthesis) { talkTimer = setTimeout(end, est); return; }
  try {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text); u.pitch = clamp(pitch, 0.1, 2); u.rate = clamp(rate, 0.5, 2);
    const vn = c ? '' : mv.name; let v = vn && voices.find(x => x.name === vn);
    if (gender && (!v || voiceGender(v) && voiceGender(v) !== gender)) {   // never a man's voice on a woman's face (or the reverse)
      const lang = (navigator.language || 'en').slice(0, 2), ok = voices.filter(x => voiceGender(x) === gender);
      v = ok.find(x => x.lang && x.lang.startsWith(lang) && /natural|neural|online/i.test(x.name)) || ok.find(x => x.lang && x.lang.startsWith(lang)) || ok[0] || v;
    }
    if (v) u.voice = v;
    // subtitles: the sentence being read, lit up to the word the browser voice is at (word boundary events)
    const sents = text.match(/[^.!?]+[.!?]*\s*/g) || [text]; let sAt = 0;
    const bounds = sents.map(s => { const b = [sAt, sAt + s.length]; sAt += s.length; return b; });
    let shown = -1; const lit = { at: -1 };
    u.onboundary = e => { companion.speak(0.6 + Math.random() * 0.4);
      const ci = e.charIndex || 0, si = Math.max(0, bounds.findIndex(b => ci >= b[0] && ci < b[1]));
      if (si !== shown) { shown = si; const base = bounds[si][0]; let off = 0;
        const toks = sents[si].split(/(\s+)/).reduce((a, p) => { if (p.trim()) a.push({ text: p, at: base + off }); off += p.length; return a; }, []);
        subRun(toks, () => lit.at); }
      lit.at = ci + 40; };   // the clock here is the character position (+40: the 'not yet' margin in subRun)
    u.onend = end; u.onerror = end;
    clearTimeout(talkTimer); talkTimer = setTimeout(end, est + 4000);   // safety net if onend never fires
    speechSynthesis.speak(u);
  } catch (e) { talkTimer = setTimeout(end, est); }
}
function speak(text, coachId, onDone, opt) {
  text = String(text || '').trim(); if (!text) { onDone && onDone(); return; }
  // never re-speak the caption that was just said (duplicate turns / re-renders)
  if (!(opt && opt.force) && text === lastSaid.text && Date.now() - lastSaid.at < 8000) { onDone && onDone(); return; }   // was 5 min: a repeated answer (same question, same exercise cue) went silent
  lastSaid = { text, at: Date.now() };
  stopSpeech(); const gen = speechGen;
  if (!S.voiceOn) subtitle(text); else caption('');   // with a voice, the subtitle follows the audio (playClip / browserSpeak)
  const coach = coachId && coachId !== 'main' ? coachId : 'main', c = coach !== 'main' ? S.coachById[coach] : null, mv = S.mascot.voice || {};
  const who = coach !== 'main' && companion.stage && companion.stage.coach ? 'coach' : 'main';
  const vo = coach === 'main' ? { rate: mv.rate || undefined, pitch: mv.pitch || undefined } : {};
  vo.gender = bodyGender(who);   // the server keeps the neural voice on the same gender as the rendered body
  talking = true;
  let ended = false; const end = () => { if (ended) return; ended = true; if (gen === speechGen) { clearTimeout(talkTimer); talking = false; companion.speak(false); subStop(); caption(''); } onDone && onDone(); };
  if (!S.voiceOn) { const rate = c ? (c.voice && c.voice.rate) || 1 : mv.rate || 1; companion.speak(true); talkTimer = setTimeout(end, 600 + text.split(/\s+/).length * 330 / rate); return; }
  ttsSpeak(text, coach, who, gen, vo).then(end).catch(e => {
    if (gen !== speechGen) return end();
    console.info('neural TTS unavailable, browser voice:', e && e.message);
    browserSpeak(e && e.rest ? e.rest : text, c, mv, end, vo.gender);
  });
}
// ---- early speech: each finished sentence of the reply is voiced while the model is still writing the rest (the page used to
// wait for the whole answer: 23 s on the on-device brain before the first word, 2026-11-25). Same sentence split as tts.py.
const EARLY = { seq: 0, said: [], chain: null, gen: -1, vo: null, active: false };
const sentSplit = t => String(t || '').replace(/\s+/g, ' ').trim().split(/(?<=[.!?…])\s+(?=["'(\[]?[A-Z0-9])/).filter(Boolean);
const normS = s => String(s || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
function earlyFeed(seq, partial) {
  if (!S.voiceOn || TTS.off || S.activeCoach !== 'main') return;
  const done = sentSplit(partial).slice(0, -1);                       // the last piece may still be growing
  if (!done.length) return;
  if (EARLY.seq !== seq) earlyInit(seq);
  while (EARLY.said.length < done.length) earlyQueue(done[EARLY.said.length]);
}
function earlyInit(seq) {
  stopSpeech(); etaStop(); caption('');
  const mv = S.mascot.voice || {};
  Object.assign(EARLY, { seq, said: [], gen: speechGen, active: true, chain: Promise.resolve(),
    vo: { rate: mv.rate || undefined, pitch: mv.pitch || undefined, gender: bodyGender('main') } });
  talking = true;
}
// ---- "let me think": when the answer has not started within ACK_MS of the user's message, the mentor says a short kind line
// in its own voice, then the answer follows in the same queue (2026-12-04: silence until the first word felt like being ignored)
const ACKS = ['Hmm, let me think about that.', 'Good question, give me a second.', 'Okay, let me gather my thoughts.',   // one sentence each:
  'Okay, one moment.', 'Mm, let me think.', 'Got it, let me put this together.', 'Alright, give me a moment to think.'];   // the request speaks sentence 0
// the user's message read for tone (2026-12-05): sad news -> a sympathetic line on the sad face, good news -> a happy one; the
// face then stays while the answer is prepared. Lines and their mouths are made in the background, so they play at once.
const ACKS_SAD = ["Oh, I'm so sorry.", "Oh no, I'm so sorry to hear that.", "Oh love, I'm sorry."];
const ACKS_HAPPY = ["Oh, that's amazing!", "That's wonderful news!", "Oh, I love that!"];
const MOOD_SAD = /\b(died|dead|passed away|funeral|lost my|losing|sick|ill|hospital|cancer|hurt|pain|sad|depress\w*|lonely|alone|crying|cried|cry|broke up|breakup|divorce|fired|laid off|failed|fail|rejected|awful|terrible|horrible|worst|bad day|rough|stress\w*|anxious|anxiety|scared|afraid|worried|miss (him|her|them)|heartbroken|tired of|hate my|moving away|leaving me|left me|miss you|missing|breaking up|argument|fight with)\b/i;
const MOOD_HAPPY = /\b(promoted|promotion|got the job|hired|passed|won|win|engaged|married|pregnant|graduated|accepted|new job|first (5k|10k|marathon)|personal best|pb|amazing|great news|so happy|excited|best day|did it|finally)\b/i;
function moodOf(t) { t = String(t || ''); if (MOOD_SAD.test(t)) return 'sad'; if (MOOD_HAPPY.test(t)) return 'happy'; return null; }
const ACK_MS = 300; let ackLast = -1;
function ackLine(mood) { const L = mood === 'sad' ? ACKS_SAD : mood === 'happy' ? ACKS_HAPPY : ACKS;
  let i; do { i = Math.floor(Math.random() * L.length); } while (L[i] === ackLast && L.length > 1); ackLast = L[i]; return L[i]; }
function ackStart(seq, mood) {
  if (seq !== turnSeq || EARLY.seq === seq || !S.voiceOn || TTS.off || S.activeCoach !== 'main') return;   // the answer already started
  earlyInit(seq);
  const line = ackLine(mood), gen = EARLY.gen, clip = ttsGet(line, 'main', 0, EARLY.vo); clip.catch(() => {});
  window.SeroSim.lastAck = { line, at: performance.now() };   // tests / debugging
  EARLY.chain = EARLY.chain.then(async () => { if (gen !== speechGen) return; try { await playClip(await clip, 'main', gen, line); } catch (e) { /* the answer follows anyway */ } });
}
// voice + mouth of the acknowledgement lines are made once in the background, so they play at once when needed
setTimeout(async () => { const mv = S.mascot.voice || {}; for (const l of ACKS_SAD.concat(ACKS_HAPPY, ACKS)) { try { await ttsGet1(l, 'main', 0, { rate: mv.rate || undefined, pitch: mv.pitch || undefined, gender: bodyGender('main'), bg: true }); } catch (e) { return; } } }, 20000);
// ---- stop: the Stop button (shown while the mentor talks or prepares an answer), Esc, or saying / typing "stop"
const STOP_RX = /^(ok(ay)?[, ]+)?(stop|stop (it|talking|please)|please stop|be quiet|quiet|hush|shush|enough|that'?s enough|hold on|wait|pause|shut up|cancel)[.! ]*$/i;
function hush() {
  if (LIVE.on) livePost('stop');
  ++turnSeq; EARLY.active = false; EARLY.seq = 0;   // drop the answer in flight too (its sentences check turnSeq / speechGen)
  stopSpeech(); etaStop(); subStop(); caption(''); talking = false; companion.speak(false); status('ready', 'live');
}
window.SeroSim.hush = hush;
// reaction face: the mentor's listening / thinking loop becomes its sad or happy close-up until the answer has been spoken
let moodT = null;
let curMood = null;
function setMood(m) { curMood = m || null; if (m) liveMood(m === 'sad' ? 'concerned' : m === 'happy' ? 'happy' : 'neutral');
  else if (LIVE.mood && LIVE.mood !== 'calm') liveMood('calm');   // the live face relaxes too (it kept the last emotion for good)
  try { const c = C.cur && C.cur.setMood; if (c) c(m); } catch (e) { /* no film clips */ }
  clearTimeout(moodT); if (m) moodT = setTimeout(() => setMood(null), 60000); }
window.SeroSim.setMood = setMood;
function earlyQueue(sentence) {
  EARLY.said.push(sentence); const gen = EARLY.gen, vo = EARLY.vo;
  const clip = ttsGet(sentence, 'main', 0, vo); clip.catch(() => {});   // synthesis starts now, in parallel with the sentence playing
  EARLY.chain = EARLY.chain.then(async () => {
    if (gen !== speechGen) return;
    try { await playClip(await clip, 'main', gen, sentence); }
    catch (e) { if (gen === speechGen) await new Promise(r => browserSpeak(sentence, null, S.mascot.voice || {}, r, vo.gender)); }
  });
}
// the final turn: speak only what the early sentences did not already say; true = handled here
function earlyFinish(text, coach, seq) {
  const on = EARLY.active && EARLY.seq === seq && EARLY.gen === speechGen; EARLY.active = false; EARLY.seq = 0;
  if (!on) return false;
  const all = sentSplit(text); let k = 0;
  while (k < all.length && k < EARLY.said.length && normS(all[k]) === normS(EARLY.said[k])) k++;
  const rest = all.slice(k), gen = EARLY.gen;
  lastSaid = { text: String(text).trim(), at: Date.now() };
  if (coach && coach !== 'main') { EARLY.chain.then(() => { if (gen !== speechGen) return; if (rest.length) speak(rest.join(' '), coach, null, { force: true });
    else { talking = false; companion.speak(false); subStop(); caption(''); } }); return true; }   // nothing left: release 'talking' (it stuck true)
  rest.forEach(s => earlyQueue(s));
  EARLY.chain.then(() => { if (gen !== speechGen) return; talking = false; companion.speak(false); subStop(); caption(''); });
  return true;
}
// a turn that early-spoke but then failed / was dropped / had nothing to say: finish the queued sentences, then release 'talking'
// (it stayed true for ever: no proactive check-ins, the HUD and the guest coach never cleared)
function earlyAbort(seq) {
  if (!EARLY.active || EARLY.seq !== seq) return;
  EARLY.active = false; EARLY.seq = 0; const gen = EARLY.gen;
  EARLY.chain.then(() => { if (gen === speechGen) { talking = false; companion.speak(false); subStop(); caption(''); } });
}
function caption(t) { const c = $('caption'); if (t) { c.textContent = t; c.classList.add('on'); } else c.classList.remove('on'); }
// ---- mentor subtitles (Settings > Subtitles): only the sentence being spoken; each word lights up when the voice says it.
// Timing comes from the neural TTS word timings (the same ones that drive the lip-sync) or the browser voice's word boundaries.
S.subs = LS.get('subtitles', true);
let subRaf = 0;
function subStop() { cancelAnimationFrame(subRaf); subRaf = 0; }
function subtitle(t) { subStop(); if (S.subs) caption(t); else caption(''); }
const normW = s => String(s || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
// sentence text (with its punctuation) + TTS word timings -> [{text, at_ms}] per displayed word
function timedTokens(sentence, words) {
  const toks = String(sentence || '').split(/\s+/).filter(Boolean); let j = 0, last = 0;
  return toks.map(tk => {
    const n = normW(tk);
    for (let k = j; n && k < Math.min(words.length, j + 4); k++) {   // next timing word that this token starts with (or contains)
      const w = normW(words[k].text); if (w && (n.startsWith(w) || w.startsWith(n) || n.includes(w))) { last = +words[k].offset_ms || last; j = k + 1; break; }
    }
    return { text: tk, at: last };
  });
}
// show tokens; clock() = ms since this sentence's audio started, or null before it starts
function subRun(tokens, clock) {
  subStop(); if (!S.subs || !tokens.length) return;
  const c = $('caption'); c.textContent = '';
  const spans = tokens.map((t, i) => { const s = document.createElement('span'); s.textContent = (i ? ' ' : '') + t.text; s.className = 'up'; c.appendChild(s); return s; });
  c.classList.add('on');
  const tick = () => { const t = clock(); if (t != null) spans.forEach((s, i) => s.classList.toggle('up', t < tokens[i].at - 40)); subRaf = requestAnimationFrame(tick); };
  tick();
}
$('sSubs').checked = S.subs;
$('sSubs').onchange = () => { S.subs = $('sSubs').checked; LS.set('subtitles', S.subs); if (!S.subs) { subStop(); caption(''); } };
$('voiceBtn').onclick = () => { S.voiceOn = !S.voiceOn; $('voiceBtn').classList.toggle('on', S.voiceOn); if (!S.voiceOn) stopSpeech(); };

// ------------------------------------------------------------------ status
function status(t, kind) { $('statusTxt').textContent = t; $('status').className = kind || ''; }

// ------------------------------------------------------------------ turn
function profilePayload() { return Object.assign({}, S.profile, { name: $('uName').value || S.profile.name || '', specialists_off: S.specialistsOff }); }
function mascotPayload() { const m = S.mascot; return { name: m.name, archetype: m.archetype, species: m.species, primary: m.primary, secondary: m.secondary, accessory: m.accessory, outfit: m.outfit, persona: m.persona, voice: m.voice, forge: m.forge || undefined, brain: m.brain || undefined }; }
let turnSeq = 0, inflight = 0;
const DEVICE_CMD = /^(REMINDER|PCTASK|GESTURE)\b/;   // device turns (daily.js, pcagent.js, perception): never a mentor action request
async function turn(o) {
  o = o || {};
  if (o.text && !o.proactive && STOP_RX.test(o.text.trim())) { hush(); return; }
  const ackAt = Date.now() + ACK_MS;   // the "let me think" clock starts at send, not after the action check below
  const mood = o.text && !o.proactive ? moodOf(o.text) : null;
  if (o.text && !o.proactive) setMood(mood);   // the face reacts at once (and the answer's lips are made for that face)
  if (o.text && !o.proactive && !DEVICE_CMD.test(o.text) && await doActionRequest(o.text)) { ++turnSeq; return; }   // "do a backflip"; drops an older in-flight reply
  const seq = ++turnSeq;
  if (o.text) { S.lastProactive = Date.now(); stopSpeech(); }
  const body = { lips: lipsFor('main'), frame: captureFrame(), gaze: Object.assign({}, S.gaze), sensors: sensors(), text: o.text || '', proactive: !!o.proactive,
    profile: profilePayload(), mascot: mascotPayload(), active_coach: S.activeCoach, session: S.session, conversation: $('convo').checked };
  if (o.ritual) body.ritual = o.ritual;
  inflight++; S.busy = true; status(o.proactive ? 'checking in' : 'thinking', 'busy');
  if (!o.proactive) companion.emote('thinking');
  if (o.text && !o.proactive) setTimeout(() => ackStart(seq, mood), Math.max(0, ackAt - Date.now()));
  let got = null;
  try {
    const r = await fetch('./api/turn', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (!r.ok || !r.body) throw new Error('turn ' + r.status);
    const rd = r.body.getReader(), dec = new TextDecoder(); let buf = '';
    for (;;) {
      const { value, done } = await rd.read(); if (done) break;
      buf += dec.decode(value, { stream: true }); let i;
      while ((i = buf.indexOf('\n')) >= 0) { const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (!line) continue;
        let m; try { m = JSON.parse(line); } catch (e) { continue; }
        if (m.status && seq === turnSeq) { status(m.status, 'busy'); webStatus(m.status); }
        // the answer's emotion, sent before its first word (prompt: "mascot" first): the face + every plain sentence's face follow it
        if (m.emotion && seq === turnSeq && !o.proactive) { const fm = { happy: 'happy', excited: 'happy', proud: 'happy', playful: 'happy', concerned: 'sad' }[m.emotion];
          if (fm) setMood(fm); liveMood(m.emotion); }
        if (m.eta_s && seq === turnSeq && !o.proactive) etaStart(m.eta_s, m.eta_verb);
        if (m.partial_reset && seq === turnSeq) caption('');          // 'rephrasing': the streamed draft is being replaced
        // the draft as the model writes it: shown only without a voice (with one, subtitles follow the audio instead; the
        // countdown stays up until the turn is done)
        if (m.partial_speak && seq === turnSeq && !S.voiceOn) { etaStop(); subtitle(m.partial_speak); }
        if (m.partial_speak && seq === turnSeq && S.voiceOn && !o.proactive) earlyFeed(seq, m.partial_speak);
        if (m.image && seq === turnSeq) { etaStop(); showGenImage(m.image, m.image_caption); }
        if (m.turn) got = m; }
    }
    if (buf.trim()) { try { const m = JSON.parse(buf); if (m.turn) got = m; } catch (e) { /* partial line */ } }
  } catch (e) { console.warn('turn failed', e); status('offline', ''); if (!o.proactive) companion.emote('concerned'); }
  // busy until EVERY turn is back: an older turn finishing used to clear it while a newer one was in flight, so a proactive
  // check-in (or a daily reminder / PC task waiting on S.busy) started and superseded the user's reply
  inflight = Math.max(0, inflight - 1); S.busy = inflight > 0; if (seq === turnSeq) { webStatus(null); etaStop(); }
  if (got && seq === turnSeq) { got._seq = seq; try { renderTurn(got.turn, got); } catch (e) { console.warn('renderTurn', e); } status((got.meta && got.meta.mode) || 'ready', 'live'); }
  else if (got && held && held.seq === seq) { held.got = got; if (got.turn && got.turn.safety) showSafety(got.turn.safety); }   // the user is speaking: an emergency card never waits
  else if (!got) { status('no reply', ''); if (seq === turnSeq) caption(''); }
  earlyAbort(seq);
}
window.SeroSim.turn = turn;
// ------------------------------------------------------------------ stunts (lifelike mentors): asked for in the chat or from the Stunts menu
const STUNT_ASK = [
  ['bike', /\b(ride|riding|rides|cycle|cycling)\b[^.?!]{0,24}\b(bike|bicycle|cycle)\b|\b(bike|bicycle) ride\b|\bgo (cycling|for a ride)\b/],
  ['juggle', /\bjuggl(e|ing)\b/], ['backflip', /\bback ?flips?\b|\bsomersaults?\b/], ['frontflip', /\bfront ?flips?\b/],
  ['cartwheel', /\bcart ?wheels?\b/], ['fly', /\b(fly|flying|take off|soar)\b/], ['dance', /\b(dance|dancing)\b/],
  ['jump', /\b(jump|jumping|hop|hopping)\b/], ['*', /\b(stunts?|tricks?)\b/]];
const STUNT_LINE = { jump: ['Watch this!', 'Hup, hup!'], backflip: ['Backflip, here goes!', 'Hold my tea.'], frontflip: ['Front flip!', 'Here goes!'],
  cartwheel: ['Cartwheels!', 'Wheee!'], fly: ['Up, up and away!', 'Time to fly!'], bike: ['Let\'s ride!', 'Two laps, watch me!'],
  juggle: ['Three balls, no problem.', 'Juggling time!'], dance: ['Dance break!', 'Feel the beat!'] };
const STUNT_PICK = ['jump', 'backflip', 'cartwheel', 'fly', 'bike', 'juggle'];
// a short request aimed at the mentor ("fly!", "can you do a backflip?", "show me some juggling"), not "I want to fly to Paris"
function stuntFor(text) {
  const t = String(text || '').toLowerCase().replace(/[’']/g, "'"), words = t.split(/\s+/).filter(Boolean);
  if (!words.length || words.length > 12) return null;
  for (const [name, rx] of STUNT_ASK) { const m = rx.exec(t); if (!m) continue;
    const before = t.slice(0, m.index).replace(/\bi('d| would)? (want|wanna|like|love)( to)? see you( to)?\b|\b(show me|let me see|for me|with me|can you|could you|will you|would you)\b/g, ' ');
    if (/\b(i|i'm|im|i've|my|we|we're|our|us)\b/.test(before) || /\b(how|what|why|when|where)\b/.test(before)) return null;
    return name === '*' ? STUNT_PICK[Math.floor(Math.random() * STUNT_PICK.length)] : name; }
  return null;
}
async function runStunt(name, say) {
  if (C.kind !== 'lifelike' || !C.cur || !C.cur.stunt) { status('stunts need the Lifelike look', ''); return false; }
  if (!name) { companion.stopStunt(); return true; }
  const ok = await C.cur.stunt(name); if (!ok) return false;
  if (say !== false) { const l = STUNT_LINE[name] || ['Watch this!']; speak(l[Math.floor(Math.random() * l.length)], 'main', null, { force: true }); }
  return true;
}
// ---- any physical request for the mentor: an action (stunt or motion-library clip) + objects, composed by lifelike.js perform()
// A request is short and aimed at the mentor; questions, statements about yourself and other app commands go to the brain.
const REQ_POLITE = /^(?:(?:hey|ok|okay|yo|so|now|alright)\b[\s,]*)*(?:[a-z]+,\s*)?(?:please\s+)?(?:can you|could you|would you|will you|show me(?: how you)?(?: how to)?|let me see(?: you)?|i(?:'d| would)? (?:want|wanna|like|love)(?: to)? see you(?: to)?|go(?: and)?|try(?: to)?|now)?\s*(?:please\s+)?/;
const REQ_NOT = /^(tell|explain|describe|what|who|whom|whose|why|how|when|where|which|give|help|teach|talk|remind|set|add|draw|paint|search|find|look up|google|is|are|am|was|were|does|did|has|have|had|should|i|i'm|im|i've|my|we|we're|our|us|it|it's|its|the|this|that|there|these|those|thanks|thank|yes|no|not|don't|do you|did you|are you)\b/;
function looksLikeRequest(text) {
  const t = String(text || '').toLowerCase().replace(/[’']/g, "'").replace(/[?!.]+$/g, '').trim(), words = t.split(/\s+/).filter(Boolean);
  if (!words.length || words.length > 16) return false;
  const rest = t.replace(REQ_POLITE, '').trim();
  return !!rest && !REQ_NOT.test(rest);
}
const STUNT_REQ = { jump: 'jump around', backflip: 'do a backflip', cartwheel: 'do a cartwheel', fly: 'fly', bike: 'ride a bike', juggle: 'juggle' };
const pickOne = a => a[Math.floor(Math.random() * a.length)];
function actionLine(r) {
  const obj = r.objects && r.objects[0] ? String(r.objects[0]).replace(/_/g, ' ') : null;
  if (r.standIn) return `I don't have a ${r.standIn} here yet, so imagine this parcel is one. I'm making a real one for next time!`;
  if (r.action === 'hold') return pickOne([`Here's the ${obj}.`, `Got the ${obj}!`, `One ${obj}, coming up.`]);
  const base = STUNT_LINE[r.action] ? pickOne(STUNT_LINE[r.action]) : pickOne(['On it!', 'Watch this!', 'Here we go!', 'Sure thing!']);
  return obj ? `${base} ${r.juggle ? 'Juggling' : 'With'} ${r.juggle ? obj + 's' : 'a ' + obj}!` : base;
}
async function doActionRequest(text) {
  if (C.kind !== 'lifelike' || !C.cur || !C.cur.perform || !looksLikeRequest(text)) return false;
  let req = String(text);
  if (/\b(stunts?|tricks?)\b/i.test(req) && !/\b(bike|fly|flip|cartwheel|juggl|jump|dance)/i.test(req)) req = STUNT_REQ[pickOne(STUNT_PICK)];
  const r = await C.cur.perform(req);
  if (!r) return false;
  stopSpeech(); speak(actionLine(r), 'main', null, { force: true });
  status('doing: ' + r.action + (r.objects.length ? ' + ' + r.objects.join(', ') : ''), 'live');
  return true;
}
window.SeroSim.stunt = runStunt; window.SeroSim.stuntFor = stuntFor; window.SeroSim.looksLikeRequest = looksLikeRequest; window.SeroSim.doActionRequest = doActionRequest;
$('stuntBtn').onclick = () => { $('stuntBar').hidden = !$('stuntBar').hidden; };
$('stuntBar').addEventListener('click', e => { const b = e.target.closest('button[data-stunt]'); if (!b) return; runStunt(b.dataset.stunt); $('stuntBar').hidden = true; });
// on-device brain: count down to the first words (the server sends eta_s from its recent answer times)
let etaTimer = null;
function etaStart(s, verb) {
  etaStop(); const end = Date.now() + s * 1000, who = S.mascot.name || 'Sero', v = verb === 'drawing' ? 'drawing' : 'thinking';
  const tick = () => { const left = Math.ceil((end - Date.now()) / 1000);
    caption(left > 0 ? `${who} is ${v}… about ${left} s` : `${who} is ${v}… almost there`); };
  tick(); etaTimer = setInterval(tick, 1000);
}
function etaStop() { if (etaTimer) { clearInterval(etaTimer); etaTimer = null; caption(''); } }
// a picture the coach drew on request (sim/imagegen.py); stays until closed or the next picture
function showGenImage(src, cap) {
  if (!/^data:image\/(png|jpeg|webp);base64,/.test(String(src || ''))) return;
  $('genImgEl').src = src; $('genImgEl').alt = cap || 'Generated picture'; $('genImgCap').textContent = cap || ''; $('genImg').hidden = false;
}
$('genImgX').onclick = () => { $('genImg').hidden = true; $('genImgEl').removeAttribute('src'); };
// web search in progress: subtle indicator + the mentor in a thinking pose
let webOn = false;
function webStatus(st) {
  const m = st && /^(searching|reading)\b:?\s*(.*)$/i.exec(st), el = $('webInd');
  if (!m) { if (webOn) { webOn = false; el.classList.remove('on'); } return; }
  $('webIndTxt').textContent = (m[1].toLowerCase() === 'reading' ? 'reading ' : 'searching the web') + (m[2] ? ' · ' + m[2].slice(0, 60) : '…');
  if (!webOn) { webOn = true; el.classList.add('on'); companion.emote('thinking'); companion.gesture('think', 4); }
}
window.SeroSim.webStatus = webStatus;
// sources the coach used (max 3) -> small chip above the caption; only http(s) links, text only
let srcTimer = null;
function showSources(list) {
  const el = $('sources'); clearTimeout(srcTimer);
  const ok = (Array.isArray(list) ? list : []).map(x => { try { const u = new URL(String(x.url || '')); return /^https?:$/.test(u.protocol) ? { u, title: String(x.title || '') } : null; } catch (e) { return null; } }).filter(Boolean).slice(0, 3);
  el.textContent = ''; if (!ok.length) { el.classList.remove('on'); return; }
  const lbl = document.createElement('span'); lbl.className = 'lbl'; lbl.textContent = ok.length > 1 ? 'SOURCES' : 'SOURCE'; el.appendChild(lbl);
  ok.forEach(({ u, title }) => { const a = document.createElement('a'); a.href = u.href; a.target = '_blank'; a.rel = 'noopener noreferrer';
    a.textContent = u.hostname.replace(/^www\./, ''); a.title = (title ? title + ' - ' : '') + u.href; el.appendChild(a); });
  el.classList.add('on'); srcTimer = setTimeout(() => el.classList.remove('on'), 30000);
}
window.SeroSim.showSources = showSources;
// the source chip sits just above the caption (captions can wrap to several lines)
let srcBottom = -1;
function placeSources() {
  const el = $('sources'); if (!el.classList.contains('on')) return;
  const c = $('caption'), base = innerHeight - c.getBoundingClientRect().bottom;
  const b = Math.round(c.classList.contains('on') && c.textContent ? base + c.offsetHeight + 8 : base + 8);
  if (b !== srcBottom) { srcBottom = b; el.style.bottom = b + 'px'; }
}

// ------------------------------------------------------------------ render a turn
function renderTurn(t, env) {
  if (!t) return;
  t = Object.assign({ speak: '', hud: [], coach: 'main', mascot: { emotion: 'calm', gesture: 'none' }, exercise: null, remember: [], followup_s: null, safety: null, readout: null }, t);
  $('lastTurn').textContent = 'last turn (' + ((env && env.meta && env.meta.source) || '?') + '):\n' + JSON.stringify(t, null, 1).slice(0, 900);
  const driving = $('motion').value === 'driving';
  // safety first
  showSafety(t.safety);
  // coach handoff
  let coach = t.coach || 'main';
  if (coach !== 'main' && coach !== 'safety' && S.specialistsOff.includes(coach)) coach = 'main';
  if (driving && coach !== 'safety') coach = 'main';
  const coachId = coach;   // the mentor the reply came from (partner mode checks this)
  if (isMainMentor(coach)) coach = 'main';   // e.g. partner NOVA while the main companion IS NOVA: no second copy, same voice
  const silent = !t.speak && !(t.hud && t.hud.length);
  if (!silent || coach === 'safety') handoff(coach);
  // mascot
  const mm = t.mascot || {};
  if (mm.emotion) companion.emote(mm.emotion);
  if (!driving) {
    if (mm.point_at && typeof mm.point_at.x === 'number') { const p = frameToView(mm.point_at.x, mm.point_at.y); companion.pointAt(p.x / innerWidth, p.y / innerHeight, 3.5); }
    else if (mm.gesture && mm.gesture !== 'none') companion.gesture(mm.gesture);
    if (mm.motion && window.SeroPartner) window.SeroPartner.motion(mm.motion, coachId);   // partner mode body language (partnermode.js)
  }
  // hud + state readout line under the mentor
  if (!driving && t.hud && t.hud.length) showHud(t.hud);
  if (!driving && t.readout) showReadout(t.readout, coach); else if (driving || !silent) showReadout(null);
  if (!driving && t.sources && t.sources.length) showSources(t.sources); else if (driving || !silent) showSources(null);
  // explainer animation (not while driving), then speech, then exercise
  if (!driving && t.visual) showVisual(t.visual, t.speak); else if (!silent) showVisual(null);
  if (t.speak && !earlyFinish(t.speak, coach, env && env._seq)) speak(t.speak, coach);
  if (t.exercise && !driving) setTimeout(() => startExercise(t.exercise.type, t.exercise.secs, coach, !!t.speak), 900);
  if (t.remember && t.remember.length) { flashCard({ kind: 'tip', text: 'Noted: ' + t.remember[0].text.slice(0, 40) }); if ($('modal').classList.contains('on')) loadMemory(); }
  if (t.followup_s) S.followupAt = Date.now() + t.followup_s * 1000;
}
window.SeroSim.renderTurn = renderTurn;

// the main companion already is this mentor (its MetaHuman build or its name)
function isMainMentor(coach) {
  if (!coach || coach === 'main' || coach === 'safety') return false;
  const m = S.mascot || {}, av = (m.lifelike && m.lifelike.avatar) || '';
  return av === 'mh_' + coach || String(m.name || '').trim().toLowerCase() === String(coach).toLowerCase();
}
window.SeroSim.isMainMentor = isMainMentor;
// after the main look changes: a guest who now IS the main mentor leaves (no second copy of the same mentor on screen)
function syncGuest() { if (isMainMentor(S.activeCoach)) { clearTimeout(dismissT); companion.dismissCoach(); S.activeCoach = 'main'; } }
let dismissT = null;
function handoff(coach) {
  clearTimeout(dismissT);
  if (isMainMentor(coach)) coach = 'main';
  const st = companion.stage, shown = !!(st && st.coach && !st.coach.leaving);
  // the guest can be gone without S.activeCoach knowing (bridge dismissCoach, a renderer swap): call it in again, or its reply
  // plays in its voice from the main mentor's mouth
  if (coach === S.activeCoach && (coach === 'main' || shown)) { if (coach !== 'main') scheduleDismiss(); return; }
  if (coach === 'main') { companion.dismissCoach(); S.activeCoach = 'main'; return; }
  const c = S.coachById[coach] || { id: coach, name: coach, look: {} };
  const look = Object.assign({ name: c.name }, c.look || {});
  if (look.archetype === 'user') Object.assign(look, S.mascot);
  companion.callCoach(look, c.name, { title: c.title, intro: c.intro_line || ('Let me bring in ' + c.name + '.') });
  S.activeCoach = coach; scheduleDismiss();
}
function scheduleDismiss() { clearTimeout(dismissT); dismissT = setTimeout(() => { if (S.exercise || speaking() || S.busy) return scheduleDismiss(); companion.dismissCoach(); S.activeCoach = 'main'; }, 45000); }
window.SeroSim.handoff = handoff;

// ------------------------------------------------------------------ HUD cards + labels
const ICON = { card: '▣', tip: '✦', step: '→', breath: '∿', checklist: '✓', label: '◎' };
let hudTimer = null;
function clearHud() { $('cards').querySelectorAll('.card').forEach(c => { c.classList.remove('on'); setTimeout(() => c.remove(), 500); }); $('labels').querySelectorAll('.label').forEach(c => { c.classList.remove('on'); setTimeout(() => c.remove(), 500); }); }
function showHud(items) {
  clearHud(); clearTimeout(hudTimer);
  items.slice(0, 3).forEach((h, i) => {
    if (h.anchor && typeof h.anchor.x === 'number') {
      const d = document.createElement('div'); d.className = 'label'; d.textContent = h.text; d.dataset.fx = h.anchor.x; d.dataset.fy = h.anchor.y; $('labels').appendChild(d);
      setTimeout(() => d.classList.add('on'), 60 + i * 140);
    } else {
      const d = document.createElement('div'); d.className = 'card ' + (h.kind || 'card'); d.innerHTML = '<span class="k"></span><span class="t"></span>';
      d.querySelector('.k').textContent = ICON[h.kind] || ICON.card; d.querySelector('.t').textContent = h.text; $('cards').appendChild(d);
      setTimeout(() => d.classList.add('on'), 60 + i * 160);
    }
  });
  // at least 14 s, and never while the answer is still being spoken (slow networks: audio can start late)
  const later = () => { hudTimer = setTimeout(() => { if (speaking() || S.busy) later(); else clearHud(); }, 4000); };
  hudTimer = setTimeout(() => (speaking() ? later() : clearHud()), 14000);
}
function flashCard(h) { const d = document.createElement('div'); d.className = 'card ' + h.kind; d.innerHTML = '<span class="k"></span><span class="t"></span>'; d.querySelector('.k').textContent = ICON[h.kind] || ''; d.querySelector('.t').textContent = h.text;
  if ($('cards').children.length >= 3) $('cards').firstElementChild.remove(); $('cards').appendChild(d); setTimeout(() => d.classList.add('on'), 30); setTimeout(() => { d.classList.remove('on'); setTimeout(() => d.remove(), 500); }, 5000); }
// ------------------------------------------------------------------ HUD state readout (under the speaking mentor) + lens chrome
function coachLabel(id) { const c = id && id !== 'main' ? S.coachById[id] : null; return c ? c.name + (c.lane ? ' · ' + c.lane : c.title ? ' · ' + c.title : '') : (S.mascot.name || 'Sero'); }
function showReadout(text, coach) {
  const el = $('readout');
  if (!text) { S.readout = null; el.classList.remove('on'); hideTag(null); return; }
  S.readout = { text: String(text).slice(0, 80), coach: coach || 'main' };
  $('readoutWho').textContent = '◉ SERO · ' + coachLabel(coach).toUpperCase(); $('readoutTxt').textContent = S.readout.text;
  el.classList.add('on'); S.readoutUntil = Date.now() + 20000; placeReadout();
}
let readoutTag = null;
function hideTag(tag) { if (readoutTag && readoutTag !== tag) readoutTag.style.visibility = ''; readoutTag = tag || null; if (tag) tag.style.visibility = 'hidden'; }
function placeReadout() {
  const el = $('readout'); if (!S.readout) { hideTag(null); return; }
  if (Date.now() > S.readoutUntil) { showReadout(null); return; }
  const inf = companion.info ? companion.info() : null, stg = companion.stage, isCoach = S.readout.coach !== 'main';
  const p = inf && (isCoach && inf.coach ? inf.coach : inf.main);
  if (!p || inf.offscreen) { hideTag(null); el.style.left = '50%'; el.style.top = '64px'; return; }
  // under the speaking figure; its name tag is hidden meanwhile (the readout's first line names the mentor)
  const f = isCoach && stg.coach ? stg.coach : stg.main, tag = f && f.tag && f.tag.classList.contains('on') ? f.tag : null;
  hideTag(tag);
  const y = tag ? tag.getBoundingClientRect().top - 2 : p.y + 0.1 * innerHeight, h = el.offsetHeight || 42;
  el.style.left = clamp(p.x, 230, innerWidth - 230) + 'px'; el.style.top = clamp(y, 60, innerHeight - 68 - h) + 'px';
}
function updateChrome() {
  const q = $('quality').value, r = $('chromeR');
  r.textContent = q === 'none' ? 'FNIRS · OFF' : q === 'poor' ? 'FNIRS · SEARCHING' : 'FNIRS · LOCKED';
  r.className = 'micro' + (q === 'none' ? ' off' : q === 'poor' ? ' noisy' : '');
}
$('quality').addEventListener('change', updateChrome);
window.SeroSim.showReadout = showReadout;
function updateLabels() { $('labels').querySelectorAll('.label').forEach(d => { const p = frameToView(+d.dataset.fx, +d.dataset.fy); d.style.left = p.x + 'px'; d.style.top = p.y + 'px'; }); }

// ------------------------------------------------------------------ safety banner
function showSafety(sf) {
  const el = $('safety');
  if (!sf || !sf.level) { if (!el.classList.contains('urgent')) el.classList.remove('on'); return; }
  const num = $('sEmerg').value || S.settings.emergency_number || S.profile.emergency_number || '112';
  el.className = 'on ' + sf.level;
  $('safetyIcon').textContent = sf.level === 'urgent' ? '⚠' : sf.level === 'caution' ? '!' : 'i';
  $('safetyText').textContent = sf.level === 'urgent' ? 'Call ' + num + ' now' : sf.level === 'caution' ? 'Take care - help is close' : 'Heads up';
  $('safetyCall').style.display = sf.level === 'info' ? 'none' : ''; $('safetyCall').textContent = 'Call ' + num; $('safetyCall').href = 'tel:' + num;
  $('redframe').classList.toggle('on', sf.level === 'urgent');
  if (sf.level !== 'urgent') setTimeout(() => el.classList.remove('on'), 12000);
}
$('safetyX').onclick = () => { $('safety').className = ''; $('redframe').classList.remove('on'); };

// ------------------------------------------------------------------ exercises
const FALLBACK_EX = {
  box_breathing: { title: 'Box breathing', secs: 64, breath_pattern: { inhale: 4, hold: 4, exhale: 4, hold_after: 4, cycles: 4 }, steps: [] },
  '4_7_8': { title: '4-7-8 breathing', secs: 76, breath_pattern: { inhale: 4, hold: 7, exhale: 8, hold_after: 0, cycles: 4 }, steps: [] },
  grounding_54321: { title: '5-4-3-2-1 grounding', secs: 90, breath_pattern: null, steps: [{ t_s: 0, hud: 'Grounding: 5-4-3-2-1' }, { t_s: 6, hud: '5 things you see' }, { t_s: 30, hud: '4 things you feel' }, { t_s: 50, hud: '3 things you hear' }, { t_s: 66, hud: '2 things you smell' }, { t_s: 78, hud: '1 thing you taste' }] }
};
let exRaf = null;
function startExercise(type, secs, coach, introSpoken) {
  stopExercise();
  const ex = S.exercises[type] || FALLBACK_EX[type] || { title: type.replace(/_/g, ' '), secs: secs || 60, breath_pattern: null, steps: [] };
  const bp = ex.breath_pattern, total = secs || ex.secs || 60, t0 = performance.now(), steps = (ex.steps || []).slice().sort((a, b) => a.t_s - b.t_s);
  S.exercise = { type, t0, total }; $('exercise').classList.add('on'); $('exTitle').textContent = ex.title || type;
  const ground = /grounding/.test(type);
  $('ring').style.display = bp ? '' : 'none';
  $('exSteps').innerHTML = ground ? [5, 4, 3, 2, 1].map(n => `<div class="s" data-n="${n}">${n}</div>`).join('') : '';
  $('exStep').style.display = 'none';
  if (bp) companion.gesture('breathe', total);
  let lastStep = -1, spokenStep = -1;
  const cyc = bp ? bp.inhale + bp.hold + bp.exhale + (bp.hold_after || 0) : 0;
  const tick = () => {
    if (!S.exercise) return;
    const el = (performance.now() - S.exercise.t0) / 1000;
    if (el > total + 1.5) { endExercise(coach); return; }
    if (bp) {
      const c = el % cyc, n = Math.floor(el / cyc) + 1, cycles = bp.cycles || Math.ceil(total / cyc);
      let ph, lv, rem;
      if (c < bp.inhale) { ph = 'Breathe in'; lv = c / bp.inhale; rem = bp.inhale - c; }
      else if (c < bp.inhale + bp.hold) { ph = 'Hold'; lv = 1; rem = bp.inhale + bp.hold - c; }
      else if (c < bp.inhale + bp.hold + bp.exhale) { const u = (c - bp.inhale - bp.hold) / bp.exhale; ph = 'Breathe out'; lv = 1 - u; rem = bp.exhale - (c - bp.inhale - bp.hold); }
      else { ph = 'Hold'; lv = 0; rem = cyc - c; }
      const e = lv < 0.5 ? 2 * lv * lv : 1 - Math.pow(-2 * lv + 2, 2) / 2;
      $('phase').textContent = ph; $('phaseN').textContent = Math.ceil(rem) + ' · round ' + Math.min(n, cycles) + '/' + cycles;
      document.querySelector('#ring .core').style.transform = 'scale(' + (0.55 + 0.5 * e) + ')';
      $('ringArc').style.strokeDashoffset = 628 * (1 - c / cyc);
      $('ringArc').style.stroke = ph === 'Hold' ? '#ffd76a' : ph === 'Breathe in' ? '#9fd0ff' : '#5ef2b0';
      companion.breath(e);
    }
    let si = -1; steps.forEach((s, i) => { if (el >= s.t_s) si = i; });
    if (si !== lastStep && si >= 0) {
      lastStep = si; const s = steps[si];
      if (s.hud) { $('exStep').textContent = s.hud; $('exStep').style.display = bp ? 'none' : ''; }
      if (ground) { const mm = /^(\d)/.exec(s.hud || ''); const k = mm ? +mm[1] : null;
        document.querySelectorAll('#exSteps .s').forEach(d => { const n = +d.dataset.n; d.classList.toggle('on', n === k); d.classList.toggle('done', k != null ? n > k : si === steps.length - 1); }); }
      if (s.say && si !== spokenStep && !speaking() && !(introSpoken && si === 0)) { spokenStep = si; speak(s.say, coach); }
    }
    exRaf = requestAnimationFrame(tick);
  };
  exRaf = requestAnimationFrame(tick);
}
function endExercise(coach) { stopExercise(); companion.emote('proud'); companion.gesture('thumbs'); flashCard({ kind: 'tip', text: 'Nice work. How do you feel?' }); }
function stopExercise() { if (exRaf) cancelAnimationFrame(exRaf); exRaf = null; if (S.exercise) { S.exercise = null; companion.breath(null); companion.gesture('none'); } $('exercise').classList.remove('on'); }
$('exStop').onclick = stopExercise;
window.SeroSim.startExercise = startExercise;

// ------------------------------------------------------------------ drawer + modal
// ------------------------------------------------------------------ More sheet (secondary controls; the bar keeps the 5 most used)
const more = $('more');
function setMore(on) { more.classList.toggle('on', !!on); $('moreBtn').classList.toggle('open', !!on); $('moreBtn').setAttribute('aria-expanded', on ? 'true' : 'false'); }
$('moreBtn').onclick = e => { e.stopPropagation(); setMore(!more.classList.contains('on')); };
more.addEventListener('click', e => { if (e.target.closest('.mi[data-close]')) setTimeout(() => setMore(false), 0); });
addEventListener('pointerdown', e => { if (more.classList.contains('on') && !e.target.closest('#more,#moreBtn')) setMore(false); }, true);
addEventListener('keydown', e => { if (e.key === 'Escape') setMore(false); if (e.target.matches('input,textarea,select')) return; if (e.key.toLowerCase() === 'm' && !e.ctrlKey && !e.metaKey) setMore(!more.classList.contains('on')); });
S.openMore = () => setMore(true); S.closeMore = () => setMore(false);
$('sensBtn').onclick = () => { $('drawer').classList.toggle('on'); $('sensBtn').classList.toggle('on', $('drawer').classList.contains('on')); };
$('drawerX').onclick = () => { $('drawer').classList.remove('on'); $('sensBtn').classList.remove('on'); };
$('wgBtn').onclick = () => { $('view').classList.toggle('waveguide'); $('wgBtn').classList.toggle('on', $('view').classList.contains('waveguide')); };
function openModal(p) { $('modal').classList.add('on'); tab(p); if (p === 'pDesign') ensurePreview(); if (p === 'pMemory') loadMemory(); if (p === 'pForge') renderForge(); if (p === 'pGym') renderGym(); }
function closeModal() {   // the designer's 3D preview is a second renderer: destroyed on close, not just hidden (it kept drawing)
  $('modal').classList.remove('on'); if (preview) { preview.destroy(); preview = null; window.SeroPreview = null; } }
function tabIsOpen(p) { return $('modal').classList.contains('on') && $(p).classList.contains('on'); }
$('modalX').onclick = closeModal;
$('designBtn').onclick = () => openModal('pDesign'); $('memBtn').onclick = () => openModal('pMemory'); $('setBtn').onclick = () => { syncLifelikeSettings(); openModal('pSettings'); };
document.querySelectorAll('.tabs button[data-p]').forEach(b => b.onclick = () => { tab(b.dataset.p); if (b.dataset.p === 'pMemory') loadMemory(); if (b.dataset.p === 'pDesign') ensurePreview(); if (b.dataset.p === 'pForge') renderForge(); if (b.dataset.p === 'pGym') renderGym(); });
$('forgeBtn').onclick = () => openModal('pForge'); $('gymBtn').onclick = () => openModal('pGym');
function tab(p) { document.querySelectorAll('.tabs button[data-p]').forEach(b => b.classList.toggle('on', b.dataset.p === p)); document.querySelectorAll('.pane').forEach(x => x.classList.toggle('on', x.id === p)); }

// ------------------------------------------------------------------ designer
let preview = null, draft = null, designerWired = false;
function ensurePreview() {
  draft = JSON.parse(JSON.stringify(S.mascot));
  if (!preview) { preview = lifelikePreview($('prev'), draft); window.SeroPreview = preview; }   // destroyed again by closeModal
  if (!designerWired) {   // form, presets and tool buttons: wired once (the preview itself comes and goes)
    designerWired = true;
    $('presets').innerHTML = LIFELIKE_PRESETS.map(p => `<button data-id="${p.id}">${p.label}</button>`).join('');
    $('presets').querySelectorAll('button').forEach(b => b.onclick = () => { const p = LIFELIKE_PRESETS.find(x => x.id === b.dataset.id);
      draft = Object.assign({}, draft, JSON.parse(JSON.stringify(p.look)), { preset: p.id, skin: p.look.skin || '', hair: p.look.hair || '', hairStyle: p.look.hairStyle || '', outfit: p.look.outfit || '', species: '' });
      fillForm(); applyDraft(); preview.main.gesture('wave'); });
    $('prevTools').innerHTML = ['happy', 'calm', 'concerned', 'excited', 'thinking', 'proud', 'playful'].map(e => `<button data-e="${e}">${e}</button>`).join('') +
      ['wave', 'point', 'thumbs', 'nod', 'breathe', 'cheer'].map(g => `<button data-g="${g}">${g}</button>`).join('') + '<button data-w="1">walk</button><button data-s="1">talk</button>';
    $('prevTools').querySelectorAll('button').forEach(b => b.onclick = () => {
      if (b.dataset.e) preview.main.setEmotion(b.dataset.e);
      if (b.dataset.g) { if (b.dataset.g === 'point') preview.pointAt(0.85, 0.3, 3); else preview.main.gesture(b.dataset.g, b.dataset.g === 'breathe' ? 8 : undefined); }
      if (b.dataset.w) { preview.update({ walking: !preview.state.walking, cadence: 108 }); b.classList.toggle('on'); }
      if (b.dataset.s) { preview.main.speak(1); setTimeout(() => preview.main.speak(0), 2500); }
    });
    $('dMonster').innerHTML = '<option value="">none (everyday clothes)</option>' +
      Object.entries(MONSTER_LOOKS).map(([id, m]) => `<option value="${id}">${m.label}</option>`).join('');
    $('dMonster').addEventListener('change', () => {   // a new monster brings its own suit and hair colours
      const m = MONSTER_LOOKS[$('dMonster').value]; if (m) { $('dPrimary').value = m.top; $('dHair').value = m.hair; } });
    const form = ['dName', 'dArch', 'dSpecies', 'dPrimary', 'dSecondary', 'dEye', 'dSkin', 'dHair', 'dHairStyle', 'dOutfit', 'dAcc', 'dEyes', 'bHeight', 'bHead', 'bBuild', 'bLegs', 'dBrain', 'dMonster'];
    form.forEach(id => $(id).addEventListener(id.startsWith('b') || id === 'dName' ? 'input' : 'change', () => { readForm(); applyDraft(id === 'dName'); }));
    ['dPrimary', 'dSecondary', 'dEye', 'dSkin', 'dHair'].forEach(id => $(id).addEventListener('input', () => { readForm(); applyDraft(); }));
    ['pWarmth', 'pHumour', 'pDirect', 'pEnergy', 'vPitch', 'vRate'].forEach(id => $(id).addEventListener('input', () => { readForm(); outs(); }));
    $('dRandom').onclick = () => {   // Lifelike only: a new outfit + a natural hair colour on the same body
      const hue = Math.random() * 360, HAIR = ['#2A1B12', '#3B2A22', '#5A3A22', '#8C2F1B', '#B0773F', '#D9B26A', '#1F1F24'];
      draft = Object.assign({}, draft, { archetype: 'human', preset: '', primary: hsl(hue, 55, 52), secondary: hsl(hue + 180, 25, 22), hair: HAIR[Math.floor(Math.random() * HAIR.length)] });
      fillForm(); readForm(); applyDraft(); };
    $('dSave').onclick = saveDesign;
    $('dPortrait').onclick = genPortrait;
    $('vTest').onclick = () => { readForm(); const keep = S.mascot; S.mascot = draft; speak('Hi, I\'m ' + (draft.name || 'your companion') + '. I\'ve got your back today.', 'main', null, { force: true }); S.mascot = keep; };
  }
  preview.setVisible(true); preview.setLook(draft); fillForm();
}
// designer preview on the Lifelike renderer (the high-resolution body), with the small API the designer code uses
// (main.setEmotion / main.gesture / main.speak, pointAt, update, state, setLook, setVisible); a message if WebGL / the body fails
function lifelikePreview(box, look) {
  let impl = null, pending = look, dead = false; const state = { walking: false };
  const keep = () => ({ ll: window.SeroLifelike, br: window.onSeroBridge });
  // a failed body shows a message; the preview stays alive, so the next look (setLook) loads normally
  const fallback = (e) => { if (dead) return; console.error('lifelike preview unavailable', e);
    box.querySelectorAll('.prev-err').forEach(x => x.remove());
    const m = document.createElement('div'); m.className = 'prev-err'; m.textContent = '3D preview failed to load: ' + ((e && e.message) || e); box.appendChild(m); };
  import('./lifelike.js').then(mod => {
    if (dead) return;                                          // the designer was closed before the renderer loaded
    const k = keep();
    impl = mod.installLifelike(box, { look: pending, alias: false, xNdc: 0, topNdc: 0.8, feetNdc: -0.92, closeup: false, onError: fallback });
    window.SeroLifelike = k.ll; window.onSeroBridge = k.br;   // the preview must not take over the main companion's bridge
    impl.ready.then(() => impl && impl.gesture('wave'));
  }).catch(fallback);
  const cur = () => impl;
  const call = (fn, ...a) => { const c = cur(); if (c && c[fn]) c[fn](...a); };
  return {
    main: { setEmotion: e => call('emote', e), gesture: (g, s) => call('gesture', g, s), speak: on => call('speak', on ? 1 : 0) },
    pointAt: (x, y, s) => call('pointAt', x, y, s), state,
    update: s => { Object.assign(state, s); call('update', s); },
    setLook: l => { pending = l; box.querySelectorAll('.prev-err').forEach(x => x.remove()); call('setLook', l); },
    setVisible: v => call('setVisible', v),
    destroy: () => { dead = true;
      if (impl) { try { impl.destroy(); } catch (e) { /* ignore */ } impl = null; }
      box.querySelectorAll('.sero-life, canvas, .prev-err').forEach(el => el.remove()); }
  };
}
// a free portrait of the companion from its look (sim/imagegen.py, SDXL-Lightning on this PC)
const COLOR_NAMES = [['black', 20, 20, 24], ['dark brown', 59, 42, 34], ['brown', 110, 70, 40], ['auburn', 140, 47, 27], ['blonde', 217, 178, 106],
  ['white', 236, 236, 236], ['grey', 128, 128, 128], ['red', 200, 40, 40], ['orange', 230, 130, 40], ['yellow', 240, 200, 60], ['green', 60, 150, 80],
  ['teal', 42, 157, 143], ['blue', 40, 90, 190], ['navy', 30, 42, 70], ['purple', 120, 70, 170], ['pink', 230, 120, 160], ['beige', 233, 228, 218]];
function colorName(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || '')); if (!m) return '';
  const n = parseInt(m[1], 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255;
  return COLOR_NAMES.reduce((best, c) => { const d = (c[1] - r) ** 2 + (c[2] - g) ** 2 + (c[3] - b) ** 2; return d < best[1] ? [c[0], d] : best; }, ['', 1e9])[0];
}
async function genPortrait() {
  readForm(); const ll = draft.lifelike || {}, btn = $('dPortrait'), msg = $('dPortraitMsg');
  const MON_DESC = {};   // superhero portraits retired 2026-11 (only the SEROBRO spec mentors remain)
  const prompt = MON_DESC[draft.monster]
    ? `portrait of ${draft.name || 'a superhero'}, ${MON_DESC[draft.monster]}, original character, heroic confident expression, ` +
      'dramatic cinematic lighting, head and shoulders, detailed comic-book digital painting, high quality'
    : `portrait of ${draft.name || 'a friendly coach'}, a friendly fictional woman life coach, warm confident smile, ` +
      `${colorName(ll.hair || draft.hair) || 'brown'} hair, wearing a ${colorName(ll.top || draft.primary) || 'casual'} top, ` +
      'soft studio lighting, head and shoulders, detailed digital painting, high quality';
  btn.disabled = true; const t0 = Date.now(); const tick = setInterval(() => { msg.textContent = `painting… ${Math.round((Date.now() - t0) / 1000)} s`; }, 500);
  try {
    const r = await api('image', { prompt, purpose: 'portrait' });
    if (!r.image) throw new Error(r.error || 'no image');
    $('dPortraitImg').src = r.image; $('dPortraitBox').hidden = false; msg.textContent = `done in ${(r.ms / 1000).toFixed(1)} s`;
  } catch (e) { msg.textContent = 'could not paint: ' + (e && e.message || e); }
  finally { clearInterval(tick); btn.disabled = false; }
}
function hsl(h, s, l) { h = ((h % 360) + 360) % 360; s /= 100; l /= 100;
  const k = n => (n + h / 30) % 12, a = s * Math.min(l, 1 - l), f = n => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return '#' + [f(0), f(8), f(4)].map(x => Math.round(x * 255).toString(16).padStart(2, '0')).join(''); }
function fillForm() {
  const L = normLook(draft); const set = (id, v) => { if (v != null) $(id).value = v; };
  const ll = draft.lifelike || {};
  set('dName', draft.name || L.name); set('dArch', L.archetype); set('dSpecies', L.species || 'cat');
  set('dPrimary', /^#/.test(ll.top || '') ? ll.top : L.primary); set('dSecondary', /^#/.test(ll.bottom || '') ? ll.bottom : L.secondary);
  set('dBrain', ['gemma', 'qwen'].includes(draft.brain) ? draft.brain : 'auto');
  set('dMonster', MONSTER_LOOKS[draft.monster] ? draft.monster : '');
  set('dEye', /^#/.test(L.eyeColor) ? L.eyeColor : '#3a2a22'); set('dSkin', L.skin); set('dHair', /^#/.test(ll.hair || '') ? ll.hair : L.hair); set('dHairStyle', L.hairStyle === 'none' ? 'short' : L.hairStyle); set('dOutfit', L.outfit); set('dAcc', [...$('dAcc').options].some(o => o.value === L.accessory) ? L.accessory : 'none'); set('dEyes', L.eyes);
  set('bHeight', Math.round(L.body.height * 100)); set('bHead', Math.round(L.body.head * 100)); set('bBuild', Math.round(L.body.build * 100)); set('bLegs', Math.round(L.body.legs * 100));
  const p = draft.persona || {}; set('pWarmth', p.warmth ?? 80); set('pHumour', p.humour ?? 60); set('pDirect', p.directness ?? 50); set('pEnergy', p.energy ?? 60);
  const v = draft.voice || {}; set('vPitch', Math.round((v.pitch || 1.05) * 100)); set('vRate', Math.round((v.rate || 1) * 100)); loadVoices();
  $('uName').value = S.profile.name || '';
  $('presets').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.id === draft.preset));
  vis(); outs();
}
function readForm() {
  draft = Object.assign({}, draft, { name: $('dName').value.trim() || 'Sero', archetype: $('dArch').value, species: $('dSpecies').value, primary: $('dPrimary').value, secondary: $('dSecondary').value,
    eyeColor: $('dEye').value, skin: $('dSkin').value, hair: $('dHair').value, hairStyle: $('dHairStyle').value, outfit: $('dOutfit').value, accessory: $('dAcc').value, eyes: $('dEyes').value,
    body: { height: val('bHeight') / 100, head: val('bHead') / 100, build: val('bBuild') / 100, legs: val('bLegs') / 100 },
    persona: { warmth: val('pWarmth'), humour: val('pHumour'), directness: val('pDirect'), energy: val('pEnergy') },
    voice: { name: $('vName').value, pitch: val('vPitch') / 100, rate: val('vRate') / 100 } });
  // Lifelike designer: the colours dress the high-resolution body; the brain picks the free model that answers for this companion
  draft.archetype = 'human';
  const mon = MONSTER_LOOKS[$('dMonster').value];
  draft.monster = mon ? $('dMonster').value : '';
  // the colour repaints the outfit (monster: the hero suit's top); a monster picks its own body (lifelike/styles.js MONSTERS)
  // a spec mentor preset (MetaHuman build, mascot.js LIFELIKE_PRESETS mh-*) keeps its own body, textures and colours
  const spec = !mon && draft.lifelike && /^mh_(nova|kade|hale|sage|vessa)$/.test(draft.lifelike.avatar || '') ? draft.lifelike : null;
  draft.lifelike = spec ? Object.assign({}, spec) : { avatar: mon ? mon.avatar : 'mpfb', top: $('dPrimary').value, hair: $('dHair').value };
  draft.brain = $('dBrain').value;
  $('dHair').closest('.f').style.display = mon && mon.bald ? 'none' : '';
  vis();
}
function vis() { const a = $('dArch').value; $('humanNotice').classList.toggle('on', a === 'human'); $('fSpecies').style.display = a === 'animal' ? '' : 'none'; $('fSkin').style.display = a === 'human' ? '' : 'none'; $('fHair').style.display = a === 'human' || a === 'cartoon' ? '' : 'none'; }
function outs() { document.querySelectorAll('#pDesign .f input[type=range]').forEach(r => { const o = r.nextElementSibling; if (o && o.tagName === 'OUTPUT') o.textContent = r.value; }); }
let applyT = null;
function applyDraft(nameOnly) { $('prevName').textContent = draft.name || ''; if (nameOnly) return; clearTimeout(applyT); applyT = setTimeout(() => preview && preview.setLook(draft), 60); }
async function saveDesign() {
  readForm(); if (S.mascot.forge && !draft.forge) draft.forge = S.mascot.forge; S.mascot = JSON.parse(JSON.stringify(draft)); LS.set('mascot', S.mascot); companion.setLook(S.mascot); syncGuest();
  S.profile = Object.assign({}, S.profile, { name: $('uName').value.trim(), mascot: S.mascot });
  try { S.profile = await api('profile', { name: S.profile.name, mascot: S.mascot, specialists_off: S.specialistsOff }); $('dSaved').textContent = 'Saved.'; }
  catch (e) { $('dSaved').textContent = 'Saved on this device (server offline).'; }
  companion.gesture('cheer'); setTimeout(() => $('dSaved').textContent = '', 3000);
}

// ------------------------------------------------------------------ Mentor Forge (serobro.com 'Build your own')
let fdraft = null, thumbs = {};
function forgeDef() { return (S.forge && S.forge.forge) || { styles: [], skills: [], blueprints: [], max_skills: 4 }; }
function mentorDefs() { return (S.forge && S.forge.mentors) || S.coaches.filter(c => c.tier === 'mentor' && c.id !== 'main'); }
let thumbsBusy = false;
async function mentorThumbs() {   // one offscreen lifelike stage photographs each mentor's 3D body once, then is destroyed
  const need = MENTOR_PRESETS.filter(p => !thumbs[p.id]); if (!need.length || thumbsBusy) return; thumbsBusy = true;
  const box = document.createElement('div'); box.style.cssText = 'position:fixed;left:-2000px;top:0;width:240px;height:320px'; document.body.appendChild(box);
  const keep = { ll: window.SeroLifelike, br: window.onSeroBridge }; let st = null;
  try {
    const mod = await import('./lifelike.js');
    st = mod.installLifelike(box, { look: need[0].look, alias: false, xNdc: 0, topNdc: 0.8, feetNdc: -0.92, closeup: false, preserve: true });
    window.SeroLifelike = keep.ll; window.onSeroBridge = keep.br;
    const loaded = () => new Promise(r => { const f = e => { if (e.detail && e.detail.event === 'avatarLoaded') { st.stage.el.removeEventListener('sero', f); r(); } };
      st.stage.el.addEventListener('sero', f); setTimeout(r, 20000); });
    for (let i = 0; i < need.length; i++) {
      const p = need[i]; if (i === 0) await st.ready; else { const w = loaded(); st.setLook(p.look); await w; }
      st.emote('happy'); await new Promise(r => setTimeout(r, 900));
      thumbs[p.id] = st.stage.renderer.domElement.toDataURL('image/png');
      document.querySelectorAll(`#fMentors img[data-id="${p.id}"]`).forEach(im => { im.src = thumbs[p.id]; });
    }
  } catch (e) { console.warn('thumbs', e); } finally { try { if (st) st.destroy(); } catch (e) { /* ignore */ } box.remove(); thumbsBusy = false; }
}
function renderForge() {
  const F = forgeDef(), max = F.max_skills || 4;
  if (!fdraft) fdraft = JSON.parse(JSON.stringify(S.mascot.forge || { name: S.mascot.forge ? S.mascot.name : '', style: '', skills: [], blueprint: '', mentor: '' }));
  $('fMax').textContent = max;
  $('fMentors').innerHTML = mentorDefs().map(m => `<div class="mcard${fdraft.mentor === m.id ? ' on' : ''}" data-id="${m.id}" title="${(m.copy || '').replace(/"/g, '&quot;')}"><img data-id="${m.id}" alt="${m.name}" src="${thumbs[m.id] || 'data:,'}"><b>${m.name}</b><small>${m.lane || ''} · ${m.title || ''}</small><i>${m.note || ''}</i></div>`).join('');
  $('fMentors').querySelectorAll('.mcard').forEach(el => el.onclick = () => pickMentor(el.dataset.id));
  $('fBlueprints').innerHTML = (F.blueprints || []).map(b => `<button class="bp${fdraft.blueprint === b.id ? ' on' : ''}" data-id="${b.id}"><b>${b.label}</b><span>${b.tagline || ''}</span><em>${(F.styles.find(x => x.id === b.style) || {}).label || b.style} · ${b.voice}</em></button>`).join('');
  $('fBlueprints').querySelectorAll('.bp').forEach(el => el.onclick = () => pickBlueprint(el.dataset.id));
  $('fStyles').innerHTML = (F.styles || []).map(x => `<button class="chip${fdraft.style === x.id ? ' on' : ''}" data-id="${x.id}" style="--c:${x.color}"><span class="sw"></span>${x.label}</button>`).join('');
  $('fStyles').querySelectorAll('.chip').forEach(el => el.onclick = () => { fdraft.style = fdraft.style === el.dataset.id ? '' : el.dataset.id; renderForge(); });
  const full = fdraft.skills.length >= max;
  $('fSkills').innerHTML = (F.skills || []).filter(k => !k.blueprint_only || fdraft.skills.includes(k.id)).map(k => { const on = fdraft.skills.includes(k.id);
    return `<button class="chip${on ? ' on' : ''}" data-id="${k.id}"${!on && full ? ' disabled' : ''}>${k.label}</button>`; }).join('');
  $('fSkills').querySelectorAll('.chip').forEach(el => el.onclick = () => { const i = fdraft.skills.indexOf(el.dataset.id);
    if (i >= 0) fdraft.skills.splice(i, 1); else if (fdraft.skills.length < max) fdraft.skills.push(el.dataset.id); renderForge(); });
  if (document.activeElement !== $('fName')) $('fName').value = fdraft.name || '';
  renderYours(); mentorThumbs();
}
function forgeStyle() { return forgeDef().styles.find(x => x.id === fdraft.style) || null; }
function renderYours() {
  const F = forgeDef(), st = forgeStyle(), bp = (F.blueprints || []).find(b => b.id === fdraft.blueprint), m = mentorDefs().find(x => x.id === fdraft.mentor);
  const voice = st ? (bp && bp.style === st.id ? bp.voice : st.voice) : '';
  $('fVoice').textContent = st ? '· voice: ' + voice + ' (auto from style)' : '';
  $('fYName').textContent = (fdraft.name || '').trim() || 'Your mentor';
  $('fQ').textContent = ((fdraft.name || '').trim()[0] || '?').toUpperCase(); $('fQ').style.color = st ? st.color : '';
  const shaped = !!(st || fdraft.skills.length);
  $('fYState').textContent = shaped ? [st && st.label, voice, m && 'from ' + m.name, bp && !m && 'from ' + bp.label].filter(Boolean).join(' · ') : 'Unshaped';
  $('fYText').textContent = !shaped ? (F.empty_state || '') : m && m.sample_line ? '"' + m.sample_line + '"' : st ? st.persona.replace(/^Temperament: \w+\. /, '') : '';
  $('fYSkills').textContent = fdraft.skills.length ? 'Skills: ' + fdraft.skills.map(id => (F.skills.find(k => k.id === id) || { label: id }).label).join(' · ') : (F.no_skills || 'No skills selected yet.');
}
$('fName').addEventListener('input', () => { if (fdraft) { fdraft.name = $('fName').value; renderYours(); } });
function pickMentor(id) {
  const F = forgeDef(), d = (F.mentor_defaults || {})[id] || {}, m = mentorDefs().find(x => x.id === id);
  if (fdraft.mentor === id) { fdraft.mentor = ''; renderForge(); return; }
  Object.assign(fdraft, { mentor: id, blueprint: '', style: d.style || fdraft.style, skills: (d.skills || []).slice(0, F.max_skills || 4) });
  if (!fdraft.name && m) fdraft.name = m.name;
  renderForge();
}
function pickBlueprint(id) {
  const F = forgeDef(), b = (F.blueprints || []).find(x => x.id === id); if (!b) return;
  if (fdraft.blueprint === id) { fdraft.blueprint = ''; renderForge(); return; }
  Object.assign(fdraft, { blueprint: id, mentor: '', style: b.style, skills: b.skills.slice(0, F.max_skills || 4) }); renderForge();
}
function forgedMascot() {
  const st = forgeStyle(), mp = MENTOR_PRESETS.find(p => p.id === fdraft.mentor);
  const out = JSON.parse(JSON.stringify(S.mascot));
  if (mp) Object.assign(out, JSON.parse(JSON.stringify(mp.look)), { preset: 'mentor-' + mp.id });
  out.name = (fdraft.name || '').trim() || out.name || 'Sero';
  if (st) { out.voice = Object.assign({}, out.voice, { pitch: st.tts.pitch, rate: st.tts.rate }); if (st.sliders) out.persona = Object.assign({}, st.sliders); }
  out.forge = { name: out.name, style: fdraft.style, skills: fdraft.skills.slice(), blueprint: fdraft.blueprint || '', mentor: fdraft.mentor || '' };
  return out;
}
$('fSave').onclick = async () => {
  S.mascot = forgedMascot(); LS.set('mascot', S.mascot); companion.setLook(S.mascot); syncGuest();
  try { S.profile = await api('profile', { mascot: S.mascot }); $('fSaved').textContent = 'Forged. ' + S.mascot.name + ' is with you.'; }
  catch (e) { $('fSaved').textContent = 'Forged on this device (server offline).'; }
  companion.gesture('cheer'); setTimeout(() => $('fSaved').textContent = '', 3500);
};
$('fLook').onclick = () => { S.mascot = forgedMascot(); LS.set('mascot', S.mascot); companion.setLook(S.mascot); syncGuest(); tab('pDesign'); ensurePreview(); };

// ------------------------------------------------------------------ Inner Gym (6 tracks + progress)
async function renderGym() {
  try { const g = await api('innergym'); S.innerGym = g.inner_gym; S.gymProgress = g.progress || {}; } catch (e) { /* offline: keep what we have */ }
  const G = S.innerGym; if (!G) { $('gTracks').innerHTML = '<div class="muted">Server offline.</div>'; return; }
  const lv = (G.progress && G.progress.levels) || [{ reps: 0, label: 'not started' }];
  const levelOf = n => lv.filter(l => n >= l.reps).pop() || lv[0], nextOf = n => lv.find(l => l.reps > n);
  $('gTracks').innerHTML = (G.tracks || []).map(t => { const n = S.gymProgress[t.id] || 0, nx = nextOf(n), pct = nx ? Math.round(100 * n / nx.reps) : 100;
    const m = S.coachById[t.mentor]; return `<div class="track" data-id="${t.id}" style="--c:${t.color || '#C6A35C'}"><h4>${t.label}</h4><div class="pr">${t.promise || ''}</div><div class="hw">${t.how || ''}</div>
    <div class="tg">Trigger · ${(t.trigger || {}).name || ''}${m ? ' · ' + (m.id === 'main' ? (S.mascot.name || 'you') : m.name) : ''}</div><div class="tq">${t.technique || ''}</div>
    <div class="bar"><i style="width:${pct}%"></i></div><div class="ft"><span class="reps">${n} reps · ${levelOf(n).label}</span><button data-id="${t.id}" title="Log one finished rep">+ rep</button></div></div>`; }).join('');
  $('gTracks').querySelectorAll('button[data-id]').forEach(b => b.onclick = async () => {
    try { const r = await api('innergym', { track: b.dataset.id }); S.gymProgress = r.progress || S.gymProgress; } catch (e) { S.gymProgress[b.dataset.id] = (S.gymProgress[b.dataset.id] || 0) + 1; }
    renderGym(); });
  const started = S.profile.started_at || Date.now(), days = Math.max(1, Math.floor((Date.now() - started) / 864e5) + 1);
  $('gMiles').innerHTML = (G.milestones || []).map(m => `<div class="mile${days >= (m.day || 1) ? ' on' : ''}"><b>${m.id}</b><span>${m.text || ''}</span></div>`).join('');
  const ex = (G.reframe_pattern || {}).example; $('gReframe').innerHTML = ex ? '<div class="kick">Sero · grounded reframe</div><div class="u"></div><div class="s"></div>' : '';
  if (ex) { $('gReframe').querySelector('.u').textContent = '"' + ex.user + '"'; $('gReframe').querySelector('.s').textContent = ex.sero; }
  if (G.stance) $('gDisc').textContent = G.stance;
}

// ------------------------------------------------------------------ memory
async function loadMemory() {
  let items = [];
  try { items = (await api('memory')).items || []; } catch (e) { $('memList').innerHTML = '<div class="muted">Server offline.</div>'; return; }
  renderMemory(items);
}
function renderMemory(items) {
  const el = $('memList'); el.innerHTML = items.length ? '' : '<div class="muted" style="margin:14px 0">Nothing yet. Your coach will note goals, wins and preferences as you chat.</div>';
  items.slice().reverse().forEach(n => {
    const d = document.createElement('div'); d.className = 'mem';
    d.innerHTML = '<span class="kind"></span><input><button title="Delete">&#x2715;</button>';
    d.querySelector('.kind').textContent = n.kind; d.querySelector('.kind').classList.add(n.kind); const inp = d.querySelector('input'); inp.value = n.text; inp.title = (n.at || '') + ' ' + (n.source || '');
    inp.onchange = async () => { try { renderMemory((await api('memory', { edit: { id: n.id, text: inp.value, kind: n.kind } })).items); } catch (e) { /* keep */ } };
    d.querySelector('button').onclick = async () => { try { renderMemory((await api('memory', { del: n.id })).items); } catch (e) { /* keep */ } };
    el.appendChild(d);
  });
  S.memory = items;
}
$('mAdd').onclick = async () => { const t = $('mText').value.trim(); if (!t) return; try { renderMemory((await api('memory', { add: { kind: $('mKind').value, text: t } })).items); $('mText').value = ''; } catch (e) { /* offline */ } };
$('mClear').onclick = async () => { if (!confirm('Delete everything your coach remembers? This cannot be undone.')) return; try { renderMemory((await api('memory', { clear: true })).items); } catch (e) { /* offline */ } };
$('mExport').onclick = () => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(S.memory || [], null, 1)], { type: 'application/json' })); a.download = 'sero-memory.json'; a.click(); };

// ------------------------------------------------------------------ settings
function renderSpecs() {
  $('specList').innerHTML = '';
  const tierOf = c => c.tier || (['nova', 'kade', 'hale', 'sage', 'vessa'].includes(c.id) ? 'mentor' : 'specialist');
  const list = S.coaches.filter(c => c.id !== 'main'), groups = [['mentor', 'Mentors'], ['specialist', 'Specialists']];
  groups.forEach(([tier, title]) => { const g = document.createElement('div'); g.className = 'grp'; g.textContent = title; g.dataset.tier = tier; $('specList').appendChild(g);
  list.filter(c => tierOf(c) === tier).forEach(c => {
    const locked = c.id === 'safety' || c.locked === true || c.always_on;
    const l = document.createElement('label'); if (locked) l.className = 'locked';
    l.innerHTML = '<input type="checkbox"><span><b></b><small></small></span>';
    const cb = l.querySelector('input'); cb.checked = locked || !S.specialistsOff.includes(c.id); cb.disabled = locked; cb.dataset.id = c.id;
    l.querySelector('b').textContent = c.name + (locked ? '  (always on)' : ''); l.querySelector('small').textContent = (c.lane ? c.lane + ' · ' : '') + (c.title || c.domain || '');
    l.dataset.tier = tier; $('specList').appendChild(l);
  }); });
}
$('sSave').onclick = async () => {
  S.specialistsOff = [...$('specList').querySelectorAll('input[type=checkbox]')].filter(c => !c.checked && !c.disabled && c.dataset.id !== 'safety').map(c => c.dataset.id);
  LS.set('specialistsOff', S.specialistsOff);
  const body = { proactive_interval_s: +$('sPro').value, emergency_number: $('sEmerg').value.trim(), crisis_line: $('sCrisis').value.trim() };
  try { S.settings = await api('settings', body); S.profile = await api('profile', { specialists_off: S.specialistsOff }); $('sSaved').textContent = 'Saved.'; }
  catch (e) { $('sSaved').textContent = 'Saved on this device (server offline).'; }
  LS.set('settings', body); setTimeout(() => $('sSaved').textContent = '', 3000);
};

// ------------------------------------------------------------------ boot
async function boot() {
  const [co, ex, pr, se, inf, fo] = await Promise.allSettled([api('coaches'), api('exercises'), api('profile'), api('settings'), api('info'), api('forge')]);
  if (fo.status === 'fulfilled') S.forge = fo.value;
  if (co.status === 'fulfilled') { S.coaches = co.value.coaches || co.value || []; S.coaches.forEach(c => S.coachById[c.id] = c); }
  if (ex.status === 'fulfilled') { (ex.value.exercises || ex.value || []).forEach(e => S.exercises[e.type] = e); }
  if (pr.status === 'fulfilled') { S.profile = pr.value || {}; if (S.profile.mascot && !LS.get('mascot', null)) { S.mascot = Object.assign({}, DEFAULT_MASCOT, S.profile.mascot); companion.setLook(S.mascot); syncGuest(); }
    if (Array.isArray(S.profile.specialists_off) && !LS.get('specialistsOff', null)) S.specialistsOff = S.profile.specialists_off; }
  if (se.status === 'fulfilled') { S.settings = se.value || {}; $('sEmerg').value = S.settings.emergency_number || ''; $('sCrisis').value = S.settings.crisis_line || '';
    const p = +S.settings.proactive_interval_s || 600; $('sPro').value = [300, 600, 1800, 86400].reduce((a, b) => Math.abs(b - p) < Math.abs(a - p) ? b : a); }
  if (inf.status === 'fulfilled') { S.info = inf.value; window.SeroAnims = inf.value.anims || []; $('aboutInfo').textContent = `${inf.value.name || 'Sero Coach'} ${inf.value.version || ''} - model ${inf.value.model || '?'} - ${inf.value.mock ? 'offline mock brain' : 'live'}`; status(inf.value.mock ? 'mock' : 'live', 'live'); }
  else status('server offline', '');
  renderSpecs(); updateChrome();
  if (!S.profile.started_at) { S.profile.started_at = Date.now(); api('profile', { started_at: S.profile.started_at }).catch(() => {}); }
  if (!LS.get('onboarded', false)) { LS.set('onboarded', true); if (!/[?&]noonboard/.test(location.search)) setTimeout(() => openModal('pDesign'), 600); }
  setTimeout(() => { companion.say('Hi, I\'m ' + (S.mascot.name || 'Sero') + '! I\'ll walk with you.', 4000); companion.gesture('wave'); }, 900);
}
boot();
onMotionChange();

// ------------------------------------------------------------------ optional perception modules (written by another agent)
for (const f of ['perception.js', 'voice_emotion.js', 'perception_panel.js']) {
  fetch('./' + f, { cache: 'no-store' }).then(r => { if (r.ok) return import('./' + f); }).then(() => hookPerception()).catch(e => console.info('optional module', f, 'not loaded:', e && e.message));
}
let perceptionHooked = false, voiceHooked = false, panelHooked = false;
const percGaze = () => ({ x: S.gaze.x, y: S.gaze.y, fix_ms: Math.round(performance.now() - S.fixStart) });
const percCtx = () => { const c = { local_time: $('ltime').value || '' }; if ($('place').value.trim()) c.place = $('place').value.trim(); return c; };
async function hookPerception() {
  if (!perceptionHooked && window.SeroPerception && window.SeroPerception.on) {
    perceptionHooked = true;
    try {
      // no camera frames, nothing to see: the 6 vision models (seconds of main-thread loading each) wait until a camera delivers
      if (!cam.videoWidth) await new Promise(r => cam.addEventListener('loadeddata', r, { once: true }));
      await window.SeroPerception.init(cam, { getGaze: percGaze, getContext: percCtx, getMotion: () => ({ state: $('motion').value }) });
      window.SeroPerception.start();
      // while the mentor speaks or is in the close-up, the CPU models run 6x less often so the face keeps up with the voice
      if (window.SeroPerception.setLoad) setInterval(() => {
        const c = window.SeroCompanion, close = c && c.kind === 'lifelike' && c.info ? c.info().closeup > 0.05 : false;
        window.SeroPerception.setLoad(close || speaking() || S.busy || EARLY.active ? 10 : 1);   // + while an answer is being voiced: the voice model needs the CPU (2026-12-05)   // speaking: the lip-synced clip needs the main thread (2026-12-04)
      }, 400);
    } catch (e) { console.info('perception not started:', e && e.message); }
    // events carry {cmd, marker:'GESTURE yes', ...}
    window.SeroPerception.on('command', c => {
      const cmd = typeof c === 'string' ? c : c && c.cmd;
      if (!['yes', 'no', 'pause', 'what_is_this'].includes(cmd)) return;
      if (cmd === 'pause') $('frameOn').checked = false;
      turn({ text: 'GESTURE ' + cmd });
    });
    // the camera checkbox is the privacy switch: keep perception in step with it
    $('frameOn').addEventListener('change', () => {
      if ($('frameOn').checked) { window.SeroPerception.resume && window.SeroPerception.resume(); turn({ text: 'GESTURE resume' }); }
      else window.SeroPerception.pause && window.SeroPerception.pause();
    });
  }
  if (!voiceHooked && window.SeroVoice && window.SeroVoice.init) {
    voiceHooked = true;
    try { const mic = await navigator.mediaDevices.getUserMedia({ audio: true }); await window.SeroVoice.init(mic, { getContext: percCtx }); }
    catch (e) { console.info('voice analysis not started:', e && e.message); }
  }
  if (!panelHooked && window.SeroPerceptionPanel && window.SeroPerceptionPanel.attach) {
    panelHooked = true;
    try {
      window.SeroPerceptionPanel.attach(cam, { getGaze: percGaze });
      const slot = $('perceptionSettings');
      if (slot) { slot.innerHTML = '<button class="btn" id="percOpen">Perception &amp; social cues…</button><div class="muted">Press P for the detection overlay.</div>'; $('percOpen').onclick = () => window.SeroPerceptionPanel.openSettings(); }
    } catch (e) { console.info('perception panel not attached:', e && e.message); }
  }
}

// Stop button: visible while the mentor talks or is preparing an answer; Esc does the same
setInterval(() => { const b = $('stopTalk'); if (b) b.style.display = (talking || (S.busy && inflight > 0)) ? '' : 'none'; }, 200);
if ($('stopTalk')) $('stopTalk').onclick = () => hush();
addEventListener('keydown', e => { if (e.key === 'Escape' && (talking || S.busy)) hush(); });

// the reaction face ends a few seconds after the mentor has finished speaking its answer
let moodWasTalking = false;
setInterval(() => { if (talking) moodWasTalking = true; else if (moodWasTalking && !S.busy && !S.listening) { moodWasTalking = false; clearTimeout(moodT); moodT = setTimeout(() => setMood(null), 4000); } }, 300);
