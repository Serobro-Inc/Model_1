// Sero Coach simulator - WEBCAM EYE / PUPIL TRACKING (DESIGN.md section 10 item 6).
// ES module. MediaPipe FaceLandmarker (478 landmarks incl. iris 468-477, blendshapes, facial transformation matrix) from
// /deps/vision/. The eye-camera frames stay in this browser tab: they are never drawn into the scene frame, never uploaded,
// never stored. Only gaze numbers (x, y, fix_ms, pupil_mm, conf) reach the sensor snapshot.
//
//   window.SeroEyeTrack = {
//     start(stream | deviceId | undefined) -> Promise<state>     open the user-facing camera and track
//     stop()                                                      release the eye camera (mouse gaze again)
//     calibrate({points: 9, frames: 20, settle_ms: 700, timeout_ms: 3500, validate: true}) -> Promise<result>
//     on('gaze'|'fixation'|'saccade'|'blink'|'raw'|'status', fn), off(name, fn)
//     state() -> {running, face, calibrated, locked, conf, gaze:{x,y,fx,fy}, raw:{u,v,...}, pupil_mm, pupil_note, blink, ...}
//     locked() -> bool                                            true = gaze comes from the eyes, mouse is ignored
//     setScene('same' | 'cam:<deviceId>' | 'screen' | 'file' | 'url:<url>')   outward/scene view source
//   }
//
// Pipeline per frame: landmarks -> per-eye iris centre in an eye-corner frame (u along the corner axis, v perpendicular,
// both / eye width, so roll-invariant) averaged over both eyes -> 2nd-order polynomial ridge regression (fitted from the
// 9-point calibration, per-point median + MAD outlier rejection) -> + geometric head-pose compensation (head yaw/pitch from
// the transformation matrix and head translation, both relative to the calibration pose, scaled by the iris-derived viewing
// distance) -> One-Euro filter -> I-VT fixation/saccade detection (deg/s) -> S.gaze / S.fixStart in app.js.
// Pupil: iris diameter = 11.7 mm reference (mm per px); pupil = dark core inside the iris disc (luminance threshold), so
// pupil_mm = 11.7 * pupil_px / iris_px. When the core contrast is too low the value is null with a note.

const BASE = '/deps/vision';
const VISION_BUNDLE = BASE + '/web/tasks-vision/vision_bundle.mjs';
const VISION_WASM = BASE + '/web/tasks-vision/wasm';
const MODEL = BASE + '/models/face_landmarker.task';
const LS_CAL = 'sero.eyetrack.cal.v1';
const LS_CFG = 'sero.eyetrack.cfg.v1';
const IRIS_MM = 11.7;
const L = {   // landmark indices (subject's right eye = image left when the camera faces the user)
  rOut: 33, rIn: 133, rUp: 159, rLo: 145, rIris: 468, rIrisRing: [469, 470, 471, 472],
  lIn: 362, lOut: 263, lUp: 386, lLo: 374, lIris: 473, lIrisRing: [474, 475, 476, 477],
  nose: 1, cheekR: 234, cheekL: 454, chin: 152, brow: 168,
};

const $ = id => document.getElementById(id);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const now = () => performance.now();
const median = a => { const s = [...a].sort((x, y) => x - y); const n = s.length; return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : 0; };

// ------------------------------------------------------------------ One-Euro filter (Casiez et al. 2012)
class LowPass { constructor() { this.y = null; } f(x, a) { this.y = this.y == null ? x : a * x + (1 - a) * this.y; return this.y; } }
class OneEuro {
  constructor(minCutoff = 0.8, beta = 0.004, dCutoff = 1.0) { Object.assign(this, { minCutoff, beta, dCutoff }); this.x = new LowPass(); this.dx = new LowPass(); this.t = null; }
  static alpha(cut, dt) { const tau = 1 / (2 * Math.PI * cut); return 1 / (1 + tau / dt); }
  reset() { this.x = new LowPass(); this.dx = new LowPass(); this.t = null; }
  f(v, t) {
    const dt = this.t == null ? 1 / 30 : Math.max(1e-3, (t - this.t) / 1000); this.t = t;
    const prev = this.x.y == null ? v : this.x.y;
    const d = this.dx.f((v - prev) / dt, OneEuro.alpha(this.dCutoff, dt));
    return this.x.f(v, OneEuro.alpha(this.minCutoff + this.beta * Math.abs(d), dt));
  }
}

// ------------------------------------------------------------------ ridge regression (tiny, closed form)
const polyTerms = (u, v) => [1, u, v, u * v, u * u, v * v];
function solve(A, b) {
  const n = b.length, M = A.map((r, i) => [...r, b[i]]);
  for (let i = 0; i < n; i++) {
    let p = i; for (let r = i + 1; r < n; r++) if (Math.abs(M[r][i]) > Math.abs(M[p][i])) p = r;
    [M[i], M[p]] = [M[p], M[i]]; const piv = M[i][i] || 1e-12;
    for (let r = i + 1; r < n; r++) { const f = M[r][i] / piv; if (f) for (let c = i; c <= n; c++) M[r][c] -= f * M[i][c]; }
  }
  const x = new Array(n).fill(0);
  for (let i = n - 1; i >= 0; i--) { let s = M[i][n]; for (let c = i + 1; c < n; c++) s -= M[i][c] * x[c]; x[i] = s / (M[i][i] || 1e-12); }
  return x;
}
const linTerms = (u, v) => [1, u, v];
// samples: [{u, v, tx, ty}] (tx, ty = target screen px). Features are standardised; the intercept is not penalised.
// deg 1 (default since v0.4) = linear ridge base; the non-linear part is a thin-plate spline on the per-point residuals (below).
// deg 2 = the v0.3 quadratic (kept so saved calibrations still load).
function fitMapping(samples, lambda = 1e-2, deg = 1) {
  const us = samples.map(s => s.u), vs = samples.map(s => s.v), terms = deg === 2 ? polyTerms : linTerms;
  const mu = { u: us.reduce((a, b) => a + b, 0) / us.length, v: vs.reduce((a, b) => a + b, 0) / vs.length };
  const sd = { u: Math.sqrt(us.reduce((a, b) => a + (b - mu.u) ** 2, 0) / us.length) || 1e-3, v: Math.sqrt(vs.reduce((a, b) => a + (b - mu.v) ** 2, 0) / vs.length) || 1e-3 };
  const X = samples.map(s => terms((s.u - mu.u) / sd.u, (s.v - mu.v) / sd.v)), d = X[0].length;
  const A = Array.from({ length: d }, () => new Array(d).fill(0)), bx = new Array(d).fill(0), by = new Array(d).fill(0);
  X.forEach((x, k) => { for (let i = 0; i < d; i++) { bx[i] += x[i] * samples[k].tx; by[i] += x[i] * samples[k].ty; for (let j = 0; j < d; j++) A[i][j] += x[i] * x[j]; } });
  for (let i = 1; i < d; i++) A[i][i] += lambda * samples.length;
  return { mu, sd, deg, wx: solve(A, bx), wy: solve(A, by), n: samples.length };
}
function applyMapping(m, u, v) {
  const nu = (u - m.mu.u) / m.sd.u, nv = (v - m.mu.v) / m.sd.v, t = (m.deg || 2) === 2 ? polyTerms(nu, nv) : linTerms(nu, nv);
  let x = 0, y = 0; for (let i = 0; i < t.length; i++) { x += m.wx[i] * t[i]; y += m.wy[i] * t[i]; }
  if (m.tps) { const r = applyTps(m.tps, nu, nv); x += r.x; y += r.y; }
  return { x, y };
}
// thin-plate spline (smoothing) through the per-point residuals of the linear base: bends the map exactly where the
// eye's response is non-linear (lids covering the iris at the extremes, corneal curvature) without the wild swings a global
// polynomial makes between the dots. Centres are in the base's standardised (u, v) units; the residual is capped at
// 1.5x the largest calibration residual so extrapolation outside the dot grid stays tame.
const tpsK = r => (r > 1e-9 ? r * r * Math.log(r) : 0);
function fitTps(ctrs, res, smooth = 0.02) {
  const n = ctrs.length, N = n + 3, A = Array.from({ length: N }, () => new Array(N).fill(0));
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) A[i][j] = tpsK(Math.hypot(ctrs[i][0] - ctrs[j][0], ctrs[i][1] - ctrs[j][1])) + (i === j ? smooth : 0);
    A[i][n] = A[n][i] = 1; A[i][n + 1] = A[n + 1][i] = ctrs[i][0]; A[i][n + 2] = A[n + 2][i] = ctrs[i][1];
  }
  const bx = [...res.map(r => r[0]), 0, 0, 0], by = [...res.map(r => r[1]), 0, 0, 0];
  const cap = 1.5 * Math.max(1, ...res.map(r => Math.hypot(r[0], r[1])));
  return { c: ctrs, wx: solve(A, bx), wy: solve(A, by), cap };
}
function applyTps(t, x, y) {
  const n = t.c.length; let dx = t.wx[n] + t.wx[n + 1] * x + t.wx[n + 2] * y, dy = t.wy[n] + t.wy[n + 1] * x + t.wy[n + 2] * y;
  for (let i = 0; i < n; i++) { const k = tpsK(Math.hypot(x - t.c[i][0], y - t.c[i][1])); dx += t.wx[i] * k; dy += t.wy[i] * k; }
  const m = Math.hypot(dx, dy); if (m > t.cap) { dx *= t.cap / m; dy *= t.cap / m; }
  return { x: dx, y: dy };
}
// full calibration fit: linear ridge on every inlier frame + TPS on each point's median residual
function fitGaze(samples, perPointMedians) {
  const map = fitMapping(samples);
  if (perPointMedians.length >= 4) {
    const ctrs = [], res = [];
    for (const p of perPointMedians) {
      const b = applyMapping(map, p.u, p.v);
      ctrs.push([(p.u - map.mu.u) / map.sd.u, (p.v - map.mu.v) / map.sd.v]); res.push([p.tx - b.x, p.ty - b.y]);
    }
    map.tps = fitTps(ctrs, res);
  }
  return map;
}

// ------------------------------------------------------------------ blinks: adaptive per-user thresholds + double blink
// Open-eye baseline and closed peak are learnt from this user's own blendshape scores (eyeBlinkLeft/Right) and eye aspect
// ratio, so a hooded or narrow eye does not read as "closed" and a weak blink still counts. Both eyes must close (a wink or
// a squint on one side is not a blink). `partial` = lids half way down: the iris estimate is unreliable, gaze is held.
class BlinkModel {
  constructor() { this.base = 0.08; this.peak = 0.6; this.earBase = null; this.closed = false; this.max = 0; }
  thr(k) { return clamp(this.base + k * (this.peak - this.base), 0.18, 0.62); }
  update(bL, bR, earR, earL, k = 0.5) {
    const ear = (earR + earL) / 2;
    if (this.earBase == null) this.earBase = ear;
    const hasBs = bL != null && bR != null, thr = this.thr(k);
    const lo = hasBs ? Math.min(bL, bR) : null, mean = hasBs ? (bL + bR) / 2 : null;
    const earClosed = Math.max(earR, earL) < 0.5 * this.earBase;
    // hysteresis: close above thr, reopen below 85 % of it
    const bsClosed = hasBs ? (this.closed ? lo > 0.85 * thr : lo > thr) : false;
    const closed = bsClosed || earClosed;
    if (closed) this.max = Math.max(this.max, mean != null ? mean : 0);
    else {
      if (this.closed && this.max > 0) this.peak = clamp(0.8 * this.peak + 0.2 * this.max, this.base + 0.15, 1);   // learn the closed level
      this.max = 0;
      if (!hasBs || mean < thr) { if (hasBs) this.base = clamp(0.98 * this.base + 0.02 * mean, 0, 0.45); this.earBase = 0.98 * this.earBase + 0.02 * ear; }
    }
    this.closed = closed;
    // looking DOWN also lowers the lids (EAR -25..35 %), so "half closed" is the blendshape score close to the blink threshold;
    // EAR only without blendshapes, and only for a deeper drop
    const partial = !closed && (hasBs ? mean > this.base + 0.8 * (thr - this.base) : ear < 0.6 * this.earBase);
    return { closed, partial, thr, score: mean };
  }
}
// double-blink detector on completed closures. sensitivity: 'low' | 'normal' | 'high' (wider timing windows = easier).
export const BLINK_SENS = {
  low:    { k: 0.6, min_ms: 60, max_ms: 400, gap_ms: 450 },
  normal: { k: 0.5, min_ms: 50, max_ms: 500, gap_ms: 650 },
  high:   { k: 0.4, min_ms: 40, max_ms: 600, gap_ms: 900 },
};
class DoubleBlink {
  constructor() { this.first = null; this.coolUntil = 0; this.cooldown_ms = 1200; }
  // one completed closure (start, end in ms). Returns {first, second} on a double blink, else null.
  closure(start, end, sens) {
    const o = BLINK_SENS[sens] || BLINK_SENS.normal, d = end - start;
    if (start < this.coolUntil) { this.first = null; return null; }
    if (d < o.min_ms || d > o.max_ms) { this.first = null; return null; }        // flicker / deliberate long closure: resets
    const f = this.first;
    if (f && start - f.end >= 30 && start - f.end <= o.gap_ms) { this.first = null; this.coolUntil = end + this.cooldown_ms; return { first: f, second: { start, end } }; }
    this.first = { start, end }; return null;
  }
  pending(t, sens) { const o = BLINK_SENS[sens] || BLINK_SENS.normal; return !!(this.first && t - this.first.end <= o.gap_ms); }
}

// ------------------------------------------------------------------ geometry from landmarks
function eyeFrame(lm, W, H, a, b, iris, up, lo, ring) {
  // a = image-left corner, b = image-right corner (pixels), iris centre projected onto the corner axis
  const P = i => ({ x: lm[i].x * W, y: lm[i].y * H });
  const A = P(a), B = P(b), I = P(iris), U = P(up), D = P(lo);
  const ax = B.x - A.x, ay = B.y - A.y, w = Math.hypot(ax, ay) || 1, ex = ax / w, ey = ay / w;   // unit axis
  const mx = (A.x + B.x) / 2, my = (A.y + B.y) / 2, dx = I.x - mx, dy = I.y - my;
  const u = (dx * ex + dy * ey) / w, v = (-dx * ey + dy * ex) / w;                           // v: +down
  const open = Math.hypot(U.x - D.x, U.y - D.y) / w;                                          // eye aspect ratio
  const r0 = P(ring[0]), r2 = P(ring[2]), r1 = P(ring[1]), r3 = P(ring[3]);
  const irisPx = (Math.hypot(r0.x - r2.x, r0.y - r2.y) + Math.hypot(r1.x - r3.x, r1.y - r3.y)) / 2;
  return { u, v, open, w, irisPx, cx: I.x, cy: I.y };
}
function headPose(mat) {
  if (!mat || !mat.data || mat.data.length < 16) return null;
  const m = mat.data, R = (i, j) => m[j * 4 + i];    // column-major 4x4
  return { yaw: Math.atan2(R(0, 2), R(2, 2)), pitch: Math.asin(clamp(-R(1, 2), -1, 1)), roll: Math.atan2(R(1, 0), R(1, 1)), t: [m[12], m[13], m[14]] };
}

// ------------------------------------------------------------------ tracker
class EyeTracker {
  constructor() {
    this.ev = {}; this.running = false; this.lm = null; this.video = null; this.stream = null; this.ownStream = false;
    this.cal = null; this.calibrating = false; this.collect = null;
    this.fx = new OneEuro(); this.fy = new OneEuro();
    this.st = { face: false, lastFace: 0, conf: 0, raw: null, gaze: null, blink: false, blinkStart: 0, blinks: 0, pupil_mm: null, pupil_note: '',
      pupil_conf: 0, dist_mm: null, fps: 0, fix: null, saccades: 0, fixations: 0, lastPupil: 0, frames: 0, error: '', vel_dps: 0 };
    this.signYaw = 0; this.signPitch = 0;   // running correlation between matrix angles and landmark proxies (sign alignment)
    // blink_click: double blink = click at the gaze point (only once calibrated + locked); blink_sens: low | normal | high
    this.cfg = Object.assign({ always_on: true, idle_fps: 10, hfov_deg: 63, mm_per_px: 0.25, ivt_dps: 40, min_fix_ms: 100, head_comp: true, blink_click: true, blink_sens: 'normal' }, load(LS_CFG, {}));
    this.cal = load(LS_CAL, null);
    this.bm = new BlinkModel(); this.db = new DoubleBlink(); this.hist = []; this.anchor = null; this.clicks = 0;
    this.pcan = document.createElement('canvas'); this.pcan.width = this.pcan.height = 40;
    this.pctx = this.pcan.getContext('2d', { willReadFrequently: true });
  }
  on(n, f) { (this.ev[n] = this.ev[n] || []).push(f); return () => this.off(n, f); }
  off(n, f) { this.ev[n] = (this.ev[n] || []).filter(x => x !== f); }
  emit(n, d) { for (const f of this.ev[n] || []) { try { f(d); } catch (e) { console.warn('eyetrack listener', n, e); } } }

  async ensureModel() {
    if (this.lm) return;
    const V = await import(VISION_BUNDLE);
    const fs = await V.FilesetResolver.forVisionTasks(VISION_WASM);
    const opts = d => ({ baseOptions: { modelAssetPath: MODEL, delegate: d }, runningMode: 'VIDEO', numFaces: 1,
      outputFaceBlendshapes: true, outputFacialTransformationMatrixes: true, minFaceDetectionConfidence: 0.4, minFacePresenceConfidence: 0.4, minTrackingConfidence: 0.4 });
    try { this.lm = await V.FaceLandmarker.createFromOptions(fs, opts('GPU')); }
    catch (e) { this.lm = await V.FaceLandmarker.createFromOptions(fs, opts('CPU')); }
  }

  async start(src) {
    this.st.error = '';
    try {
      await this.ensureModel();
      let stream = null;
      if (src && typeof src === 'object' && src.getVideoTracks) { stream = src; this.ownStream = false; }
      else {
        const shared = sharedSceneStream(src);   // single webcam: reuse the scene stream instead of opening it twice
        if (shared) { stream = shared.clone(); this.ownStream = true; }
        else {
          stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: Object.assign({ width: { ideal: 1280 }, height: { ideal: 720 } },
            src ? { deviceId: { exact: src } } : { facingMode: 'user' }) });
          this.ownStream = true;
        }
      }
      this.stopStream();
      this.stream = stream;
      if (!this.video) { this.video = document.createElement('video'); this.video.muted = true; this.video.playsInline = true; this.video.autoplay = true; this.video.setAttribute('data-private', 'eye-camera'); }
      this.video.srcObject = stream; await this.video.play().catch(() => {});
      if (!this.video.videoWidth) await new Promise(r => { this.video.addEventListener('loadeddata', r, { once: true }); setTimeout(r, 4000); });
      const tr = stream.getVideoTracks()[0]; this.deviceId = tr && tr.getSettings ? tr.getSettings().deviceId : '';
      this.running = true; this.lastTs = 0; this.fx.reset(); this.fy.reset();
      this.loop();
      this.emit('status', this.state());
      return this.state();
    } catch (e) { this.st.error = e.message || String(e); this.running = false; this.emit('status', this.state()); throw e; }
  }
  stopStream() { if (this.stream && this.ownStream) this.stream.getTracks().forEach(t => t.stop()); this.stream = null; }
  stop() { this.running = false; this.stopStream(); if (this.video) this.video.srcObject = null; this.st.face = false; this._chipT = 0; this.updateChip(); this.emit('status', this.state()); }

  loop() {
    if (!this.running) return;
    const v = this.video, go = () => this.loop();
    // always-on tracking (2026-12-05): ~10 fps for the mentor's eye contact; full rate while calibrating or once calibrated gaze is used
    const fast = this.calibrating || !!this.cal, t = now();
    if (fast || t - (this._lastRun || 0) >= 1000 / (this.cfg.idle_fps || 10)) { this._lastRun = t; try { this.frame(); } catch (e) { this.st.error = e.message; } }
    if (v.requestVideoFrameCallback && !document.hidden) v.requestVideoFrameCallback(go); else setTimeout(go, 33);
  }

  frame() {
    const v = this.video; if (!v || !v.videoWidth || v.readyState < 2) return;
    let ts = now(); if (ts <= this.lastTs) ts = this.lastTs + 1;
    const dtF = ts - (this.lastTs || ts); this.lastTs = ts;
    if (dtF > 0) this.st.fps = this.st.fps ? 0.9 * this.st.fps + 0.1 * (1000 / dtF) : 1000 / dtF;
    const res = this.lm.detectForVideo(v, ts);
    this.st.frames++;
    const lm = res && res.faceLandmarks && res.faceLandmarks[0];
    if (!lm || lm.length < 478) { this.st.face = false; this.st.conf = 0; this.updateChip(); return; }
    const W = v.videoWidth, H = v.videoHeight;
    const R = eyeFrame(lm, W, H, L.rOut, L.rIn, L.rIris, L.rUp, L.rLo, L.rIrisRing);    // subject's right eye (image left)
    const Lf = eyeFrame(lm, W, H, L.lIn, L.lOut, L.lIris, L.lUp, L.lLo, L.lIrisRing);   // subject's left eye (image right)
    // blink: both eyes, adaptive per-user thresholds on the blendshapes (eye aspect ratio when there are none)
    const bs = res.faceBlendshapes && res.faceBlendshapes[0] && res.faceBlendshapes[0].categories;
    const g = n => (bs.find(c => c.categoryName === n) || {}).score || 0;
    const bk = this.bm.update(bs ? g('eyeBlinkLeft') : null, bs ? g('eyeBlinkRight') : null, R.open, Lf.open, (BLINK_SENS[this.cfg.blink_sens] || BLINK_SENS.normal).k);
    const blinkScore = bk.score, closed = bk.closed, partial = bk.partial;
    const ear = (R.open + Lf.open) / 2;
    // head pose (+ sign alignment against landmark proxies so screen-space compensation has the right direction)
    const hp = headPose(res.facialTransformationMatrixes && res.facialTransformationMatrixes[0]);
    const cw = Math.hypot((lm[L.cheekL].x - lm[L.cheekR].x) * W, (lm[L.cheekL].y - lm[L.cheekR].y) * H) || 1;
    const yawProxy = ((lm[L.nose].x - (lm[L.cheekL].x + lm[L.cheekR].x) / 2) * W) / cw;     // + = nose to image right
    const pitchProxy = ((lm[L.nose].y - (lm[L.rOut].y + lm[L.lOut].y) / 2) * H) / cw;        // + = nose lower (looking down)
    if (hp) { this.signYaw = 0.995 * this.signYaw + hp.yaw * yawProxy; this.signPitch = 0.995 * this.signPitch + hp.pitch * pitchProxy; }
    const yawImg = hp ? (this.signYaw >= 0 ? 1 : -1) * hp.yaw : Math.asin(clamp(yawProxy * 2, -1, 1));
    const pitchImg = hp ? (this.signPitch >= 0 ? 1 : -1) * hp.pitch : 0;
    // viewing distance from the iris size (11.7 mm) and an assumed webcam field of view
    const irisPx = (R.irisPx + Lf.irisPx) / 2, fpx = (W / 2) / Math.tan(this.cfg.hfov_deg * Math.PI / 360);
    const dist = irisPx > 2 ? fpx * IRIS_MM / irisPx : null;
    this.st.dist_mm = dist ? Math.round(this.st.dist_mm ? 0.9 * this.st.dist_mm + 0.1 * dist : dist) : this.st.dist_mm;
    const faceCx = (lm[L.cheekL].x + lm[L.cheekR].x) / 2, faceCy = (lm[L.cheekL].y + lm[L.cheekR].y) / 2;
    const headX = dist ? (faceCx - 0.5) * W * dist / fpx : 0, headY = dist ? (faceCy - 0.5) * H * dist / fpx : 0;   // mm, image axes
    const raw = { u: (R.u + Lf.u) / 2, v: (R.v + Lf.v) / 2, uR: R.u, uL: Lf.u, vR: R.v, vL: Lf.v, ear: +ear.toFixed(3), blink: blinkScore,
      yaw: yawImg, pitch: pitchImg, headX, headY, irisPx: +irisPx.toFixed(2), t: ts };
    const conf = clamp(Math.min(1, irisPx / 9) * (closed ? 0.2 : partial ? 0.6 : 1) * (1 - Math.min(1, Math.abs(yawImg) / 0.6)) * (1 - Math.min(1, Math.abs(R.u - Lf.u) / 0.35)), 0, 1);
    this.st.face = true; this.st.lastFace = ts; this.st.conf = this.st.conf ? 0.8 * this.st.conf + 0.2 * conf : conf; this.st.raw = raw;
    // where the user's face is, for the mentor's eye contact: x 0 = user's left .. 1 = right as the mentor sees them (mirrored)
    const fx = 1 - faceCx, fy = faceCy, k = this.st.userFace ? 0.75 : 0;
    this.st.userFace = { x: k * (this.st.userFace ? this.st.userFace.x : fx) + (1 - k) * fx, y: k * (this.st.userFace ? this.st.userFace.y : fy) + (1 - k) * fy,
      dist_mm: this.st.dist_mm || null, yaw: +yawImg.toFixed(3), t: ts };
    this.emit('raw', raw);
    // blinks
    if (closed && !this.st.blink) {
      this.st.blink = true; this.st.blinkStart = ts;
      // the click point of a double blink = the gaze from just before the FIRST closure (the iris estimate jumps as the lids drop)
      if (!this.db.pending(ts, this.cfg.blink_sens)) this.anchor = this.preBlinkGaze(ts);
    } else if (!closed && this.st.blink) {
      this.st.blink = false; const d = ts - this.st.blinkStart;
      if (d >= 30 && d <= 800) { this.st.blinks++; this.emit('blink', { dur_ms: Math.round(d), t: ts, count: this.st.blinks }); }
      else if (d > 800) this.emit('blink', { dur_ms: Math.round(d), t: ts, long: true, count: this.st.blinks });
      const dbl = this.db.closure(this.st.blinkStart, ts, this.cfg.blink_sens);
      if (dbl) this.doubleBlink(dbl, ts);
      cursor().armed(this.db.pending(ts, this.cfg.blink_sens) && this.blinkClickOn());
    }
    if (!this.st.blink && this.db.first && !this.db.pending(ts, this.cfg.blink_sens)) { this.db.first = null; cursor().armed(false); }
    if (this.collect && !closed && !partial && conf > 0.25) this.collect.push(raw);
    // pupil (5 Hz, local pixels only)
    if (!closed && !partial && ts - this.st.lastPupil > 200) { this.st.lastPupil = ts; this.pupil(v, [R, Lf]); }
    // gaze: held (not updated) while the lids are closed or half closed
    if (this.cal && !closed && !partial && !this.calibrating) this.gaze(raw, ts);
    this.updateChip();
  }

  preBlinkGaze(ts) {
    // newest gaze sample at least 90 ms older than the closure start (the lids start moving before the threshold trips)
    for (let i = this.hist.length - 1; i >= 0; i--) if (this.hist[i].t <= ts - 90) return { x: this.hist[i].x, y: this.hist[i].y, t: this.hist[i].t };
    return this.st.gaze ? { x: this.st.gaze.x, y: this.st.gaze.y, t: this.st.gaze.t } : null;
  }
  blinkClickOn() { return !!(this.cfg.blink_click && this.cal && !this.calibrating); }
  doubleBlink(dbl, ts) {
    const p = this.anchor || this.preBlinkGaze(dbl.first.start); this.anchor = null;
    const ev = { t: ts, gap_ms: Math.round(dbl.second.start - dbl.first.end), dur_ms: [Math.round(dbl.first.end - dbl.first.start), Math.round(dbl.second.end - dbl.second.start)],
      x: p ? Math.round(p.x) : null, y: p ? Math.round(p.y) : null };
    this.emit('doubleblink', ev);
    if (!p || !this.blinkClickOn() || now() - this.st.lastFace > this.lostMs() + 200) return;
    ev.target = clickAt(p.x, p.y); this.clicks++;
    this.emit('click', ev);
  }

  screenPoint(raw) {
    const c = this.cal; let p = applyMapping(c.map, raw.u, raw.v);
    if (c.offset) p = { x: p.x + c.offset.x, y: p.y + c.offset.y };
    if (this.cfg.head_comp && c.ref && this.st.dist_mm) {
      const Dpx = this.st.dist_mm / this.cfg.mm_per_px;
      // user turns head to their right -> nose moves to image left (yawImg down) -> gaze moves to screen right
      p = { x: p.x - Dpx * Math.tan(raw.yaw - c.ref.yaw) - (raw.headX - c.ref.headX) / this.cfg.mm_per_px,
            y: p.y + Dpx * Math.tan(raw.pitch - c.ref.pitch) + (raw.headY - c.ref.headY) / this.cfg.mm_per_px };
    }
    return p;
  }

  gaze(raw, ts) {
    const p = this.screenPoint(raw);
    const x = this.fx.f(clamp(p.x, -50, innerWidth + 50), ts), y = this.fy.f(clamp(p.y, -50, innerHeight + 50), ts);
    const prev = this.st.gaze;
    // I-VT on the filtered signal
    if (prev) {
      const dt = Math.max(1, ts - prev.t) / 1000, dpx = Math.hypot(x - prev.x, y - prev.y);
      const vel = this.pxToDeg(dpx) / dt; this.st.vel_dps = 0.6 * this.st.vel_dps + 0.4 * vel;
      const sac = this.st.vel_dps > this.cfg.ivt_dps;
      if (sac) {
        if (this.st.fix && this.st.fix.on) { const d = ts - this.st.fix.start; this.st.fix.on = false; if (d >= this.cfg.min_fix_ms) this.emit('fixation', { phase: 'end', x: this.st.fix.x, y: this.st.fix.y, dur_ms: Math.round(d) }); }
        if (!this.st.sac) { this.st.sac = { start: ts, x0: prev.x, y0: prev.y, peak: 0 }; }
        this.st.sac.peak = Math.max(this.st.sac.peak, this.st.vel_dps);
        this.st.fix = null;
      } else {
        if (this.st.sac) { const s = this.st.sac; this.st.sac = null; this.st.saccades++;
          this.emit('saccade', { amp_deg: +this.pxToDeg(Math.hypot(x - s.x0, y - s.y0)).toFixed(2), peak_dps: Math.round(s.peak), dur_ms: Math.round(ts - s.start) }); }
        if (!this.st.fix) this.st.fix = { start: ts, x, y, on: false, n: 1 };
        else { const f = this.st.fix; f.n++; f.x += (x - f.x) / f.n; f.y += (y - f.y) / f.n;
          if (!f.on && ts - f.start >= this.cfg.min_fix_ms) { f.on = true; this.st.fixations++; this.emit('fixation', { phase: 'start', x: f.x, y: f.y }); } }
      }
    }
    this.st.gaze = { x, y, t: ts };
    this.hist.push({ x, y, t: ts }); while (this.hist.length > 30 || (this.hist.length && ts - this.hist[0].t > 1500)) this.hist.shift();
    this.push(x, y, ts);
    this.emit('gaze', Object.assign({ conf: +this.st.conf.toFixed(2) }, this.st.gaze, frameOf(x, y)));
  }

  pxToDeg(px) { const d = this.st.dist_mm || 600; return Math.atan2(px * this.cfg.mm_per_px, d) * 180 / Math.PI; }

  // write the gaze into app.js state (S.gaze in camera-frame fractions, S.fixStart) and move the gaze ring
  push(x, y, ts) {
    if (!this.locked()) return;
    const S = window.SeroSim; if (!S) return;
    const g = frameOf(x, y);
    const fixStart = this.st.fix ? this.st.fix.start : ts;
    S.gaze = { x: g.fx, y: g.fy }; S.gazeFrozen = false;
    // performance.now() clock is shared with app.js (fix_ms = now - S.fixStart)
    if (!S._eyeFix || S._eyeFix !== fixStart) { S._eyeFix = fixStart; S.fixStart = fixStart; S.lastGazeMove = { x: g.fx, y: g.fy }; }
    const el = $('gaze'); if (el) { el.style.left = x + 'px'; el.style.top = y + 'px'; el.classList.add('eye'); }
    cursor().move(x, y, this.blinkClickOn());
  }

  pupil(v, eyes) {
    // dark-core estimate inside each iris disc. Pixels are read into a 40x40 offscreen canvas and discarded immediately.
    const g = this.pctx, N = 40, est = [];
    let contrastSum = 0;
    for (const e of eyes) {
      const r = e.irisPx / 2; if (r < 3) continue;
      try { g.drawImage(v, e.cx - r, e.cy - r, 2 * r, 2 * r, 0, 0, N, N); } catch (err) { return; }
      const d = g.getImageData(0, 0, N, N).data, lum = [];
      for (let yy = 0; yy < N; yy++) for (let xx = 0; xx < N; xx++) {
        const dx = xx + 0.5 - N / 2, dy = yy + 0.5 - N / 2; if (dx * dx + dy * dy > (0.82 * N / 2) ** 2) continue;
        const i = (yy * N + xx) * 4; lum.push(0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]);
      }
      const s = [...lum].sort((a, b) => a - b), lo = s[Math.floor(s.length * 0.03)], med = s[Math.floor(s.length * 0.6)];
      const contrast = med - lo; contrastSum += contrast;
      if (contrast < 18) continue;
      const thr = lo + 0.45 * contrast;
      const frac = lum.filter(x => x < thr).length / lum.length;   // dark-area share of the 0.82-radius iris disc
      est.push(IRIS_MM * Math.sqrt(clamp(frac, 0, 1)) * 0.82);
    }
    // eyes.forEach: nothing about the pixels is kept
    g.clearRect(0, 0, N, N);
    if (est.length) {
      const mm = clamp(median(est), 1.5, 8.5);
      this.st.pupil_mm = +(this.st.pupil_mm ? 0.8 * this.st.pupil_mm + 0.2 * mm : mm).toFixed(2);
      this.st.pupil_conf = clamp(contrastSum / eyes.length / 60, 0, 1);
      this.st.pupil_note = 'dark-core ratio inside iris x 11.7 mm (webcam estimate; light/eye colour dependent)';
    } else { this.st.pupil_conf = 0; this.st.pupil_note = 'pupil not separable from iris (low contrast) - iris-normalised value unavailable'; }
  }

  // face-lost window: 400 ms, or 3 frame intervals on a slow camera / busy CPU (a 5 fps tracker must not flicker LOST)
  lostMs() { return Math.max(400, this.st.fps > 0 ? 3000 / this.st.fps : 400); }
  locked() { const fresh = now() - this.st.lastFace < this.lostMs(); return !!(this.running && this.cal && fresh && ((this.st.face && this.st.conf > 0.3) || this.st.blink)); }

  state() {
    const s = this.st, g = s.gaze;
    return { running: this.running, face: s.face, calibrated: !!this.cal, calibrating: this.calibrating, locked: this.locked(), conf: +s.conf.toFixed(2),
      gaze: g ? Object.assign({ x: Math.round(g.x), y: Math.round(g.y) }, frameOf(g.x, g.y)) : null,
      fix_ms: s.fix ? Math.round(now() - s.fix.start) : 0, vel_dps: Math.round(s.vel_dps),
      raw: s.raw ? { u: +s.raw.u.toFixed(4), v: +s.raw.v.toFixed(4), uR: +s.raw.uR.toFixed(4), uL: +s.raw.uL.toFixed(4), ear: s.raw.ear, blink: s.raw.blink != null ? +s.raw.blink.toFixed(3) : null,
        yaw_deg: +(s.raw.yaw * 180 / Math.PI).toFixed(1), pitch_deg: +(s.raw.pitch * 180 / Math.PI).toFixed(1), iris_px: s.raw.irisPx, t: Math.round(s.raw.t) } : null,
      blink: s.blink, blinks: s.blinks, saccades: s.saccades, fixations: s.fixations, pupil_mm: s.pupil_mm, pupil_conf: +s.pupil_conf.toFixed(2), pupil_note: s.pupil_note,
      dist_mm: s.dist_mm, fps: Math.round(s.fps), frames: s.frames, error: s.error, deviceId: this.deviceId || '',
      blink_click: this.blinkClickOn(), blink_sens: this.cfg.blink_sens, clicks: this.clicks, blink_thr: +this.bm.thr((BLINK_SENS[this.cfg.blink_sens] || BLINK_SENS.normal).k).toFixed(2),
      accuracy: this.cal ? this.cal.accuracy || null : null };
  }

  // sensor-snapshot gaze block (section 4) or null when not locked
  snapshot() {
    if (!this.locked() || !this.st.gaze) return null;
    const g = frameOf(this.st.gaze.x, this.st.gaze.y);
    const out = { x: +g.fx.toFixed(3), y: +g.fy.toFixed(3), fix_ms: this.st.fix ? Math.round(now() - this.st.fix.start) : 0, source: 'eyetrack', conf: +this.st.conf.toFixed(2) };
    if (this.st.pupil_mm && this.st.pupil_conf > 0.2) out.pupil_mm = this.st.pupil_mm;
    if (this.cal && this.cal.accuracy) out.cal_err_deg = this.cal.accuracy.mean_err_deg;
    return out;
  }

  updateChip() {
    const c = chip(); if (!c) return;
    const t = now(); if (this._chipT && t - this._chipT < 150) return; this._chipT = t;
    let txt, cls;
    if (!this.running) { txt = 'EYE · OFF'; cls = 'off'; }
    else if (this.calibrating) { txt = 'EYE · CALIBRATING'; cls = 'noisy'; }
    else if (!this.st.face || t - this.st.lastFace > this.lostMs()) { txt = 'EYE · LOST'; cls = 'bad'; }
    else if (!this.cal) { txt = 'EYE · CALIBRATE'; cls = 'noisy'; }
    else if (this.locked()) { txt = 'EYE · LOCKED'; cls = ''; }
    else { txt = 'EYE · WEAK'; cls = 'noisy'; }
    if (c.textContent !== txt) c.textContent = txt;
    c.className = 'micro ' + cls;
    if (!this.locked()) { const el = $('gaze'); if (el) el.classList.remove('eye'); cursor().hide(); }
  }

  // ---------------------------------------------------------------- calibration
  async calibrate(o = {}) {
    if (!this.running) throw new Error('eye tracking is not running');
    const opt = Object.assign({ points: 13, frames: 20, settle_ms: 700, timeout_ms: 3500, validate: true, margin: 0.1 }, o);
    const n = opt.points >= 9 ? 3 : 2;   // 3x3 grid (9; 13 = + the 4 inner diagonals) or 2x2 corners + centre (5)
    const xs = n === 3 ? [opt.margin, 0.5, 1 - opt.margin] : [opt.margin, 1 - opt.margin];
    let targets = [];
    for (const fy of xs) for (const fx of xs) targets.push([fx, fy]);
    if (n === 2) targets.push([0.5, 0.5]);
    if (opt.points >= 13) for (const fy of [0.3, 0.7]) for (const fx of [0.3, 0.7]) targets.push([fx, fy]);
    opt.layout = opt.points >= 13 ? 13 : n === 3 ? 9 : 5;
    targets = shuffleKeepFirstCentre(targets);
    this.calibrating = true; this.updateChip();
    const ov = overlay(); ov.show('Look at each dot until it shrinks. Keep your head still. Esc cancels.');
    const samples = [], perPoint = [], medians = [];
    try {
      for (let k = 0; k < targets.length; k++) {
        const [fx, fy] = targets[k], tx = fx * innerWidth, ty = fy * innerHeight;
        const got = await this.gather(ov, tx, ty, opt, k + 1, targets.length);
        const inl = robust(got);
        perPoint.push({ fx, fy, n: got.length, kept: inl.length });
        if (inl.length >= 3) medians.push({ u: median(inl.map(r => r.u)), v: median(inl.map(r => r.v)), tx, ty });
        for (const r of inl) samples.push({ u: r.u, v: r.v, tx, ty, yaw: r.yaw, pitch: r.pitch, headX: r.headX, headY: r.headY });
      }
      const goodPts = perPoint.filter(p => p.kept >= 3).length;
      if (goodPts < Math.min(5, targets.length)) throw new Error('not enough eye data (' + goodPts + '/' + targets.length + ' points). Is your face in the camera view?');
      const map = fitGaze(samples, medians);
      const ref = { yaw: median(samples.map(s => s.yaw)), pitch: median(samples.map(s => s.pitch)), headX: median(samples.map(s => s.headX)), headY: median(samples.map(s => s.headY)) };
      const fitErr = samples.reduce((a, s) => { const p = applyMapping(map, s.u, s.v); return a + Math.hypot(p.x - s.tx, p.y - s.ty); }, 0) / samples.length;
      this.cal = { map, ref, at: Date.now(), screen: [innerWidth, innerHeight], points: perPoint, layout: opt.layout, fit_err_px: Math.round(fitErr), deviceId: this.deviceId };
      this.fx.reset(); this.fy.reset();
      let accuracy = null;
      if (opt.validate) accuracy = await this.validate(ov, opt);
      this.cal.accuracy = accuracy;
      save(LS_CAL, this.cal);
      const msg = (accuracy ? `Calibrated. Mean error ${accuracy.mean_err_px} px (${accuracy.mean_err_deg}°) on ${accuracy.points.length} check points.` : 'Calibrated.') +
        (this.cfg.blink_click ? ' Blink twice quickly to click where you look.' : '');
      ov.say(msg); await sleep(opt.settle_ms > 300 ? 1800 : 200);
      return { ok: true, points: perPoint, samples: samples.length, fit_err_px: this.cal.fit_err_px, accuracy };
    } catch (e) {
      ov.say('Calibration stopped: ' + e.message); await sleep(opt.settle_ms > 300 ? 1600 : 100);
      return { ok: false, error: e.message, points: perPoint };
    } finally { this.calibrating = false; this.collect = null; ov.hide(); this.updateChip(); this.emit('status', this.state()); }
  }

  // re-centre: one dot in the middle -> constant offset (drift / small head shift since the calibration)
  async recentre(o = {}) {
    if (!this.running || !this.cal) throw new Error('calibrate first');
    const opt = Object.assign({ frames: 14, settle_ms: 600, timeout_ms: 3000 }, o), tx = innerWidth / 2, ty = innerHeight / 2;
    this.calibrating = true; this.updateChip();
    const ov = overlay(); ov.show('Re-centre: look at the dot.');
    try {
      const got = robust(await this.gather(ov, tx, ty, opt, 1, 1));
      if (got.length < 3) throw new Error('no steady eye data');
      const prev = this.cal.offset || { x: 0, y: 0 }, ps = got.map(r => this.screenPoint(r));
      const dx = tx - median(ps.map(p => p.x)), dy = ty - median(ps.map(p => p.y));
      this.cal.offset = { x: prev.x + dx, y: prev.y + dy }; save(LS_CAL, this.cal); this.fx.reset(); this.fy.reset();
      return { ok: true, shift_px: Math.round(Math.hypot(dx, dy)), offset: { x: Math.round(this.cal.offset.x), y: Math.round(this.cal.offset.y) } };
    } catch (e) { return { ok: false, error: e.message }; }
    finally { this.calibrating = false; this.collect = null; ov.hide(); this.updateChip(); }
  }

  async gather(ov, tx, ty, opt, i, n) {
    ov.dot(tx, ty, i + ' / ' + n);
    await sleep(opt.settle_ms); if (ov.cancelled) throw new Error('cancelled');
    this.collect = []; const t0 = now();
    while (this.collect.length < opt.frames && now() - t0 < opt.timeout_ms) { await sleep(30); if (ov.cancelled) throw new Error('cancelled'); ov.progress(this.collect.length / opt.frames); }
    const got = this.collect; this.collect = null; return got;
  }

  async validate(ov, opt) {
    // check points that were NOT calibration dots (held-out error, not the fit error)
    const pts = opt.layout === 13 ? [[0.5, 0.3], [0.3, 0.5], [0.7, 0.5], [0.5, 0.7]] : [[0.3, 0.3], [0.7, 0.3], [0.5, 0.5], [0.3, 0.7], [0.7, 0.7]], res = [];
    ov.say('Checking accuracy: look at the green dots.');
    for (let k = 0; k < pts.length; k++) {
      const tx = pts[k][0] * innerWidth, ty = pts[k][1] * innerHeight;
      const got = robust(await this.gather(ov, tx, ty, Object.assign({}, opt, { frames: Math.max(6, Math.round(opt.frames * 0.6)) }), 'check ' + (k + 1), pts.length));
      if (got.length < 3) continue;
      const ps = got.map(r => this.screenPoint(r)), mx = median(ps.map(p => p.x)), my = median(ps.map(p => p.y));
      const e = Math.hypot(mx - tx, my - ty);
      res.push({ fx: pts[k][0], fy: pts[k][1], err_px: Math.round(e), err_deg: +this.pxToDeg(e).toFixed(2) });
    }
    if (!res.length) return null;
    const m = res.reduce((a, r) => a + r.err_px, 0) / res.length;
    return { points: res, mean_err_px: Math.round(m), mean_err_deg: +this.pxToDeg(m).toFixed(2), dist_mm: this.st.dist_mm,
      note: 'degrees assume ' + this.cfg.mm_per_px + ' mm per CSS px and the iris-based viewing distance' };
  }
}

function robust(rows) {
  // per-point outlier rejection: keep frames within 3 MAD of the median (u, v)
  if (rows.length < 4) return rows;
  const mu = median(rows.map(r => r.u)), mv = median(rows.map(r => r.v));
  const du = median(rows.map(r => Math.abs(r.u - mu))) || 1e-4, dv = median(rows.map(r => Math.abs(r.v - mv))) || 1e-4;
  return rows.filter(r => Math.abs(r.u - mu) <= 3 * 1.4826 * du + 1e-4 && Math.abs(r.v - mv) <= 3 * 1.4826 * dv + 1e-4);
}
function shuffleKeepFirstCentre(t) {
  const c = t.findIndex(p => p[0] === 0.5 && p[1] === 0.5), first = c >= 0 ? t.splice(c, 1) : [];
  for (let i = t.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [t[i], t[j]] = [t[j], t[i]]; }
  return first.concat(t);
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
function load(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
function save(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* private mode */ } }

// screen px -> camera-frame fractions, through app.js viewToFrame (object-fit: cover), reimplemented if not exposed
function frameOf(px, py) {
  const S = window.SeroSim;
  if (S && typeof S.viewToFrame === 'function') { const g = S.viewToFrame(px, py); return { fx: g.x, fy: g.y }; }
  const cam = $('cam'), W = innerWidth, H = innerHeight, vw = (cam && cam.videoWidth) || 16, vh = (cam && cam.videoHeight) || 9, k = Math.max(W / vw, H / vh);
  return { fx: clamp(0.5 + (px - W / 2) / (vw * k), 0, 1), fy: clamp(0.5 + (py - H / 2) / (vh * k), 0, 1) };
}
function sharedSceneStream(deviceId) {
  const cam = $('cam'), s = cam && cam.srcObject;
  if (!s || !s.getVideoTracks || !deviceId) return null;
  const t = s.getVideoTracks()[0]; if (!t || t.readyState !== 'live') return null;
  return t.getSettings && t.getSettings().deviceId === deviceId ? s : null;
}

// ------------------------------------------------------------------ double-blink click: in-page only
// pointerdown / mousedown / pointerup / mouseup / click on the element under the gaze point (inputs get focus).
// Never leaves this page: no OS-level input. The gaze cursor ring and our own overlays are skipped by elementFromPoint
// (pointer-events: none).
function clickAt(x, y) {
  const el = document.elementFromPoint(x, y); if (!el) return null;
  const o = { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y, button: 0, view: window };
  const tgt = el.closest('button,a,input,select,textarea,label,[role="button"],[onclick],[tabindex]') || el;
  try {
    tgt.dispatchEvent(new PointerEvent('pointerdown', Object.assign({ pointerId: 1, pointerType: 'mouse', isPrimary: true, buttons: 1 }, o)));
    tgt.dispatchEvent(new MouseEvent('mousedown', Object.assign({ buttons: 1 }, o)));
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(tgt.tagName) || tgt.isContentEditable) tgt.focus();
    tgt.dispatchEvent(new PointerEvent('pointerup', Object.assign({ pointerId: 1, pointerType: 'mouse', isPrimary: true }, o)));
    tgt.dispatchEvent(new MouseEvent('mouseup', o));
    if (!tgt.disabled) tgt.dispatchEvent(new MouseEvent('click', Object.assign({ detail: 1 }, o)));   // runs the default action too (buttons, links, checkboxes)
  } catch (e) { console.warn('eye click', e); }
  cursor().pulse(x, y);
  return { tag: tgt.tagName.toLowerCase(), id: tgt.id || '', text: (tgt.textContent || tgt.value || '').trim().slice(0, 40) };
}
let _cur = null;
function cursor() {
  if (_cur) return _cur;
  ensureCss();
  const el = document.createElement('div'); el.id = 'eyeCursor'; document.body.appendChild(el);
  _cur = {
    el,
    move(x, y, on) { el.style.left = x + 'px'; el.style.top = y + 'px'; el.classList.toggle('on', !!on); },
    armed(a) { el.classList.toggle('armed', !!a); },
    hide() { el.classList.remove('on', 'armed'); },
    pulse(x, y) {
      const p = document.createElement('div'); p.className = 'eyePulse'; p.style.left = x + 'px'; p.style.top = y + 'px';
      document.body.appendChild(p); setTimeout(() => p.remove(), 650); el.classList.remove('armed');
    },
  };
  return _cur;
}

// ------------------------------------------------------------------ UI: chip, calibration overlay, camera picker
const CSS = `
#eyeChip{position:absolute;right:var(--inset,30px);top:calc(var(--inset,30px) + 56px);z-index:9;color:var(--mint,#8CF0C9);pointer-events:none}
#eyeChip.noisy{color:var(--warn,#F2A73C)} #eyeChip.off{color:#7b7e86} #eyeChip.bad{color:var(--bad,#E4626F)}
#gaze.eye{border-color:var(--mint,#8CF0C9);box-shadow:0 0 12px rgba(140,240,201,.55)}
#eyeCal{position:fixed;inset:0;z-index:200;background:rgba(5,5,6,.94);display:none;cursor:none}
#eyeCal.on{display:block}
#eyeCal .msg{position:absolute;left:50%;top:6%;transform:translateX(-50%);font:600 13px/1.5 var(--mono,monospace);letter-spacing:1.4px;text-transform:uppercase;color:#C6A35C;text-align:center;max-width:80vw}
#eyeCal .dot{position:absolute;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;border:2px solid #C6A35C;transition:left .35s,top .35s}
#eyeCal .dot::after{content:"";position:absolute;left:50%;top:50%;width:8px;height:8px;margin:-4px 0 0 -4px;border-radius:50%;background:#8CF0C9;box-shadow:0 0 10px #8CF0C9}
#eyeCal .dot .ring{position:absolute;inset:-2px;border-radius:50%;border:2px solid #8CF0C9;transform:scale(1);transition:transform .1s linear}
#eyeCal .dot small{position:absolute;top:40px;left:50%;transform:translateX(-50%);font:600 10px var(--mono,monospace);color:#8d877a;white-space:nowrap}
#eyePanel{position:fixed;left:50%;bottom:96px;transform:translateX(-50%);z-index:25;width:min(560px,94vw);background:#0c0d0f;color:#e9e6df;border:1px solid rgba(198,163,92,.3);border-radius:8px;padding:12px 14px;display:none;font-size:13px;cursor:default}
#eyePanel.on{display:block}
#eyePanel .r{display:grid;grid-template-columns:110px 1fr;gap:8px;align-items:center;margin:6px 0}
#eyePanel .r span{color:#9aa6bc;font-size:12px}
#eyePanel select{width:100%;background:#0d1118;color:#e9e6df;border:1px solid #ffffff2a;border-radius:5px;padding:4px}
#eyePanel .bt{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
#eyePanel .bt button{background:#16181c;color:#e9e6df;border:1px solid #ffffff22;border-radius:5px;padding:7px 10px;cursor:pointer;font:600 11px/1 var(--mono,monospace);letter-spacing:1.2px;text-transform:uppercase}
#eyePanel .bt button.pri{background:#C6A35C;color:#120f08;border-color:#C6A35C}
#eyePanel .st{margin-top:8px;font:500 11px/1.5 var(--mono,monospace);color:#8d877a;white-space:pre-wrap}
#eyePanel .pv{font-size:11px;color:#7d8088;margin-top:6px;line-height:1.4}
#eyePanel label.ck{display:flex;gap:8px;align-items:center;font-size:12px;color:#e9e6df}
#eyeCursor{position:fixed;left:-99px;top:-99px;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;border:2px dotted rgba(140,240,201,.7);pointer-events:none;z-index:150;display:none;transition:transform .12s}
#eyeCursor.on{display:block} #eyeCursor.armed{border-style:solid;border-color:#C6A35C;transform:scale(.8)}
.eyePulse{position:fixed;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;border:3px solid #8CF0C9;pointer-events:none;z-index:151;animation:eyePulse .6s ease-out forwards}
@keyframes eyePulse{from{transform:scale(.6);opacity:1}to{transform:scale(2.2);opacity:0}}
`;
function ensureCss() { if ($('eyeCss')) return; const s = document.createElement('style'); s.id = 'eyeCss'; s.textContent = CSS; document.head.appendChild(s); }
function chip() {
  let c = $('eyeChip');
  if (!c) { const v = $('view'); if (!v) return null; ensureCss(); c = document.createElement('div'); c.id = 'eyeChip'; c.className = 'micro off'; c.textContent = 'EYE · OFF'; v.appendChild(c); }
  return c;
}
function overlay() {
  ensureCss();
  let o = $('eyeCal');
  if (!o) { o = document.createElement('div'); o.id = 'eyeCal'; o.innerHTML = '<div class="msg"></div><div class="dot"><div class="ring"></div><small></small></div>'; document.body.appendChild(o); }
  const api = {
    cancelled: false,
    show(m) { api.cancelled = false; o.classList.add('on'); o.querySelector('.msg').textContent = m; addEventListener('keydown', api.key); },
    say(m) { o.querySelector('.msg').textContent = m; },
    dot(x, y, label) { const d = o.querySelector('.dot'); d.style.left = x + 'px'; d.style.top = y + 'px'; d.querySelector('small').textContent = label || ''; api.progress(0); },
    progress(f) { o.querySelector('.ring').style.transform = 'scale(' + (1 - 0.75 * clamp(f, 0, 1)) + ')'; },
    hide() { o.classList.remove('on'); removeEventListener('keydown', api.key); },
    key(e) { if (e.key === 'Escape') api.cancelled = true; },
  };
  return api;
}

const T = new EyeTracker();
let sceneOwned = null;

async function setScene(kind) {
  const cam = $('cam'); if (!cam) return;
  const stopOwned = () => { if (sceneOwned) { sceneOwned.getTracks().forEach(t => t.stop()); sceneOwned = null; } };
  if (!kind || kind === 'same') return;
  if (kind === 'screen') {
    const s = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
    stopOwned(); sceneOwned = s; cam.removeAttribute('src'); cam.srcObject = s; await cam.play().catch(() => {});
  } else if (kind.startsWith('cam:')) {
    const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { deviceId: { exact: kind.slice(4) }, width: { ideal: 1280 }, height: { ideal: 720 } } });
    stopOwned(); sceneOwned = s; cam.removeAttribute('src'); cam.srcObject = s; await cam.play().catch(() => {});
  } else if (kind === 'file' || kind.startsWith('url:')) {
    let url = kind.slice(4);
    if (kind === 'file') {
      url = await new Promise(res => { const i = document.createElement('input'); i.type = 'file'; i.accept = 'video/*'; i.onchange = () => res(i.files[0] ? URL.createObjectURL(i.files[0]) : null); i.click(); });
      if (!url) return;
    }
    stopOwned(); cam.srcObject = null; cam.src = url; cam.loop = true; cam.muted = true; await cam.play().catch(() => {});
  }
  const nc = $('nocam'); if (nc) nc.style.display = 'none';
}

async function listCams() { try { return (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'videoinput'); } catch (e) { return []; } }

function buildUi() {
  ensureCss(); chip();
  const bar = $('bar');
  if (bar && !$('eyeBtn')) {
    const b = document.createElement('button'); b.id = 'eyeBtn'; b.className = 'ib'; b.dataset.tip = 'Eyes: webcam gaze'; b.setAttribute('aria-label', 'Eye tracking (webcam gaze instead of the mouse)');
    b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2.5 12S6 6 12 6s9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/><circle cx="12" cy="12" r="2.8"/></svg><span class="lbl">Eyes</span>';
    const slot = $('slotEye'); if (slot) slot.appendChild(b); else bar.insertBefore(b, $('sensBtn') || null);
    b.onclick = () => togglePanel();
  }
  if (!$('eyePanel')) {
    const p = document.createElement('div'); p.id = 'eyePanel';
    p.innerHTML = `<div style="font-weight:800;font-size:15px">Eye tracking</div>
      <div class="r"><span>Eye camera</span><select id="eyeCamSel"></select></div>
      <div class="r"><span>Scene view</span><select id="eyeSceneSel">
        <option value="same">Keep current view</option><option value="screen">Screen share</option><option value="file">Video file…</option></select></div>
      <div class="r"><span>Blink click</span><label class="ck"><input type="checkbox" id="eyeBlinkClick"> Double-blink to click where you look</label></div>
      <div class="r"><span>Sensitivity</span><select id="eyeBlinkSens"><option value="low">Low (fewer accidental clicks)</option><option value="normal">Normal</option><option value="high">High (easier to trigger)</option></select></div>
      <div class="bt"><button class="pri" id="eyeStart">Start + calibrate</button><button id="eyeCalBtn">Recalibrate</button><button id="eyeRecentre">Re-centre</button><button id="eyeStop">Stop</button><button id="eyeClose">Close</button></div>
      <div class="st" id="eyeStat">off</div>
      <div class="pv">Privacy: the eye-camera image stays in this tab. Only gaze numbers (point, fixation time, pupil estimate) go into the coach's sensor snapshot. The mouse is the fallback whenever the eyes are lost. With one webcam, pick "Screen share" or a video file as the scene view, or keep the webcam as the scene too.</div>`;
    document.body.appendChild(p);
    $('eyeClose').onclick = () => p.classList.remove('on');
    $('eyeStop').onclick = () => { T.stop(); $('eyeBtn').classList.remove('on'); };
    $('eyeCalBtn').onclick = async () => { p.classList.remove('on'); const r = await T.calibrate(); p.classList.add('on'); showResult(r); };
    $('eyeRecentre').onclick = async () => { p.classList.remove('on'); try { const r = await T.recentre(); p.classList.add('on'); stat(r.ok ? 're-centred (moved ' + r.shift_px + ' px)' : 're-centre failed: ' + r.error); } catch (e) { p.classList.add('on'); stat(e.message); } };
    const bc = $('eyeBlinkClick'), bsel = $('eyeBlinkSens');
    bc.checked = !!T.cfg.blink_click; bsel.value = T.cfg.blink_sens || 'normal';
    bc.onchange = () => { T.cfg.blink_click = bc.checked; save(LS_CFG, T.cfg); };
    bsel.onchange = () => { T.cfg.blink_sens = bsel.value; save(LS_CFG, T.cfg); };
    $('eyeStart').onclick = async () => {
      try {
        const sc = $('eyeSceneSel').value; if (sc !== 'same') await setScene(sc).catch(e => stat('scene: ' + e.message));
        await T.start($('eyeCamSel').value || undefined); $('eyeBtn').classList.add('on');
        p.classList.remove('on'); const r = await T.calibrate(); p.classList.add('on'); showResult(r);
      } catch (e) { stat('could not start: ' + e.message); }
    };
  }
}
function stat(t) { const s = $('eyeStat'); if (s) s.textContent = t; }
function showResult(r) {
  if (!r) return;
  stat(r.ok ? 'calibrated on ' + r.points.length + ' points, ' + r.samples + ' frames' + (r.accuracy ? '\nmean error ' + r.accuracy.mean_err_px + ' px = ' + r.accuracy.mean_err_deg + '° (distance ~' + Math.round((r.accuracy.dist_mm || 0) / 10) + ' cm)' : '') +
    (T.cfg.blink_click ? '\ndouble-blink to click is ON' : '') : 'calibration failed: ' + r.error);
}
function syncPanel() { const bc = $('eyeBlinkClick'), bs = $('eyeBlinkSens'); if (bc) bc.checked = !!T.cfg.blink_click; if (bs) bs.value = T.cfg.blink_sens || 'normal'; }
async function togglePanel() {
  buildUi(); const p = $('eyePanel'); const on = !p.classList.contains('on'); p.classList.toggle('on', on); if (!on) return;
  const cams = await listCams(), cs = $('eyeCamSel'), ss = $('eyeSceneSel'), keep = cs.value;
  cs.innerHTML = '<option value="">Default (user-facing)</option>' + cams.map((c, i) => `<option value="${c.deviceId}">${(c.label || 'Camera ' + (i + 1)).replace(/</g, '&lt;')}</option>`).join('');
  if (keep) cs.value = keep;
  ss.querySelectorAll('option[data-cam]').forEach(o => o.remove());
  cams.forEach((c, i) => { const o = document.createElement('option'); o.value = 'cam:' + c.deviceId; o.dataset.cam = '1'; o.textContent = 'Camera: ' + (c.label || 'Camera ' + (i + 1)); ss.appendChild(o); });
  const s = T.state(); stat(s.running ? (s.locked ? 'LOCKED' : s.face ? 'face found' : 'no face') + ' · ' + s.fps + ' fps' + (s.accuracy ? ' · last check ' + s.accuracy.mean_err_deg + '°' : '') : 'off');
}

// always on (2026-12-05): tracking starts with the page (user-facing / shared webcam); the frames never leave this tab. A refused
// camera is retried on the next click or key press.
async function autoStart() {
  if (!T.cfg.always_on || T.running || T._autoBusy) return;
  T._autoBusy = true;
  try { await T.start(); const b = $('eyeBtn'); if (b) b.classList.add('on'); }
  catch (e) { const retry = () => { removeEventListener('pointerdown', retry, true); removeEventListener('keydown', retry, true); autoStart(); };
    addEventListener('pointerdown', retry, true); addEventListener('keydown', retry, true); }
  finally { T._autoBusy = false; }
}
setTimeout(autoStart, 4000);   // after the scene camera, so a single webcam is shared instead of opened twice

window.SeroEyeTrack = {
  userFace: () => (T.running && T.st.face && now() - T.st.lastFace < 1500 ? Object.assign({}, T.st.userFace) : null),
  start: s => T.start(s), stop: () => T.stop(), calibrate: o => T.calibrate(o),
  on: (n, f) => T.on(n, f), off: (n, f) => T.off(n, f), state: () => T.state(), locked: () => T.locked(), snapshot: () => T.snapshot(),
  setScene, openPanel: togglePanel, config: c => { Object.assign(T.cfg, c || {}); save(LS_CFG, T.cfg); syncPanel(); return Object.assign({}, T.cfg); },
  recentre: o => T.recentre(o),
  // double-blink click (also for the Android WebView): enable / sensitivity, and clickAt(x, y) for any other trigger
  blinkClick: (on, sens) => { if (on != null) T.cfg.blink_click = !!on; if (sens && BLINK_SENS[sens]) T.cfg.blink_sens = sens; save(LS_CFG, T.cfg); syncPanel();
    return { on: T.cfg.blink_click, sens: T.cfg.blink_sens, active: T.blinkClickOn() }; },
  clickAt: (x, y) => clickAt(x, y),
  clearCalibration: () => { T.cal = null; try { localStorage.removeItem(LS_CAL); } catch (e) { /* */ } },
  _fit: fitMapping, _fitGaze: fitGaze, _apply: applyMapping, _OneEuro: OneEuro, _robust: robust, _DoubleBlink: DoubleBlink, _BlinkModel: BlinkModel, get _video() { return T.video; },
};
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', buildUi); else buildUi();
