// Sero Coach simulator - ON-DEVICE PERCEPTION (DESIGN.md section 9).
// ES module, no CDN: MediaPipe tasks-vision 1.1.1 + models from /deps/vision/, tesseract.js v5 from /deps/vision/web/tesseract/.
//
//   import './perception.js'            ->  window.SeroPerception
//   await SeroPerception.init(videoEl, {getGaze: () => ({x, y, fix_ms}), getContext: () => ({place}), getMotion: () => ({state})})
//   SeroPerception.start();  sensors.vision = SeroPerception.snapshot();  SeroPerception.on('command', c => ...)
//
// Guardrails (section 9): face expressions run ONLY when settings.socialCues && settings.faceExpr are both opted in and the
// context is not blocked (work/school...). Faces are never identified, embedded, stored or logged; landmarks are dropped right
// after the expression scores are computed; only one aggregate expression ("seems ...") for the face nearest the gaze is kept.
// Personal-object embeddings never use 'person' boxes. Nothing visual leaves this module except the small `vision` block.

const BASE = '/deps/vision';
const VISION_BUNDLE = BASE + '/web/tasks-vision/vision_bundle.mjs';
const VISION_WASM = BASE + '/web/tasks-vision/wasm';
const TESS = BASE + '/web/tesseract';
const M = (f) => BASE + '/models/' + f;
const LS_SETTINGS = 'sero.social.settings.v1';
const LS_OBJECTS = 'sero.objects.v1';

const VEHICLES = new Set(['car', 'truck', 'bus', 'motorcycle', 'bicycle', 'train']);
const TEXTY = new Set(['book', 'laptop', 'tv', 'cell phone', 'stop sign', 'keyboard', 'clock', 'parking meter']);
const DEEPLAB_VEHICLE = new Set(['bicycle', 'bus', 'car', 'motorbike', 'train']);
const GESTURE_CMDS = {           // gesture -> [command, hold ms]   (section 9)
  Thumb_Up: ['yes', 350], Thumb_Down: ['no', 350], Open_Palm: ['pause', 1000], Victory: ['what_is_this', 500],
};
const DEFAULT_SETTINGS = {
  socialCues: false,      // master "Social cue assistant" opt-in (faces + other voices), OFF by default
  faceExpr: false,        // facial expressions of people in view (needs socialCues)
  otherVoice: false,      // voice tone of other speakers (needs socialCues; used by voice_emotion.js)
  blockedPlaces: ['work', 'office', 'school', 'classroom', 'university', 'college', 'campus'],
  pose: true, ocrAuto: true, gestures: true, hazards: true,
};
const DEFAULT_RATES = {   // ms between runs
  objects: 333, scene: 1000, gestures: 100, gesturesIdle: 400, faces: 500, faceExpr: 100, faceExprIdle: 500,
  pose: 500, segment: 1000, personal: 2000, barcode: 1000, ocrCheck: 300,
};

// ----------------------------------------------------------------- shared settings (also used by voice_emotion.js)
function loadSettings() {
  let s = {};
  try { s = JSON.parse(localStorage.getItem(LS_SETTINGS) || '{}') || {}; } catch (e) { s = {}; }
  return Object.assign({}, DEFAULT_SETTINGS, s);
}
const SETTINGS = window.SeroSocialSettings || (window.SeroSocialSettings = loadSettings());
for (const k of Object.keys(DEFAULT_SETTINGS)) if (!(k in SETTINGS)) SETTINGS[k] = DEFAULT_SETTINGS[k];

export function contextBlocked(ctx) {
  const place = String((ctx && ctx.place) || '').toLowerCase();
  return !!place && (SETTINGS.blockedPlaces || []).some(w => w && place.includes(String(w).toLowerCase()));
}

// ----------------------------------------------------------------- helpers
const now = () => performance.now();
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
const r2 = (v) => Math.round(v * 100) / 100;
const r3 = (v) => Math.round(v * 1000) / 1000;
function dot(a, b) { let s = 0; const n = Math.min(a.length, b.length); for (let i = 0; i < n; i++) s += a[i] * b[i]; return s; }
function norm(a) { const n = Math.sqrt(dot(a, a)) || 1; return a.map(v => v / n); }
function boxContains(b, x, y, pad = 0) { return x >= b[0] - pad && x <= b[0] + b[2] + pad && y >= b[1] - pad && y <= b[1] + b[3] + pad; }
function angle(a, b, c) {      // angle ABC in degrees
  const v1 = [a.x - b.x, a.y - b.y], v2 = [c.x - b.x, c.y - b.y];
  const d = (v1[0] * v2[0] + v1[1] * v2[1]) / ((Math.hypot(...v1) * Math.hypot(...v2)) || 1);
  return Math.acos(clamp(d, -1, 1)) * 180 / Math.PI;
}
function loadScript(src) {
  return new Promise((res, rej) => {
    if (document.querySelector('script[data-sero="' + src + '"]')) return res();
    const s = document.createElement('script'); s.src = src; s.dataset.sero = src;
    s.onload = () => res(); s.onerror = () => rej(new Error('failed to load ' + src));
    document.head.appendChild(s);
  });
}

// ----------------------------------------------------------------- expressions from blendshapes (no identity, no storage)
const EXPR = ['happy', 'sad', 'angry', 'surprised', 'fearful', 'disgusted', 'neutral'];
export function expressionScores(cats) {
  const b = {}; for (const c of cats || []) b[c.categoryName] = c.score;
  const g = (n) => b[n] || 0, avg = (n) => (g(n + 'Left') + g(n + 'Right')) / 2;
  const smile = avg('mouthSmile'), frown = avg('mouthFrown'), browDown = avg('browDown'), wide = avg('eyeWide');
  const raw = {
    happy: clamp(smile * 1.1 + avg('cheekSquint') * 0.3 - frown * 0.3, 0, 1),
    sad: clamp(frown * 0.9 + g('browInnerUp') * 0.35 + g('mouthShrugLower') * 0.2 - smile * 0.5, 0, 1),
    angry: clamp(browDown * 0.9 + avg('mouthPress') * 0.3 + avg('noseSneer') * 0.2 - smile * 0.4, 0, 1),
    surprised: clamp(g('jawOpen') * 0.45 + g('browInnerUp') * 0.25 + avg('browOuterUp') * 0.2 + wide * 0.3, 0, 1),
    fearful: clamp(wide * 0.55 + g('browInnerUp') * 0.25 + avg('mouthStretch') * 0.4 - smile * 0.3, 0, 1),
    disgusted: clamp(avg('noseSneer') * 0.9 + avg('mouthUpperUp') * 0.4 - smile * 0.3, 0, 1),
  };
  const mx = Math.max(...Object.values(raw));
  raw.neutral = clamp(1 - mx * 1.4, 0, 1);
  return raw;
}

// ----------------------------------------------------------------- the perception engine
class Perception {
  constructor() {
    this.settings = SETTINGS;
    this.handlers = {};
    this.tasks = {};          // name -> MediaPipe task
    this.status = {};         // name -> {state: 'off|loading|ready|error', error, ms, runs, last_ms}
    this.last = {};           // name -> last run time
    this.state = this._emptyState();
    this.running = false; this.paused = false; this.video = null; this.opts = {};
    this.rates = Object.assign({}, DEFAULT_RATES);
    this._ts = {};
    this._gesture = { label: null, since: 0, fired: {} };
    this._hand = { prev: null, jitter: 0, fistSince: 0 };
    this._pose = { phase: null, reps: 0 };
    this._exprEma = null;
    this._ocrBusy = false; this._ocrLast = 0; this._fixStart = 0; this._fixPt = null;
    this._canvas = document.createElement('canvas');
  }

  _emptyState() {
    return { objects: [], objectsT: 0, scene: [], sceneT: 0, text: '', textT: 0, codes: [], codesT: 0, gesture: null, gestureT: 0,
             faces: { count: 0, near_gaze: false }, facesT: 0, expr: null, exprT: 0, pose: null, poseT: 0,
             hazardsSeg: [], hazardsDet: [], segT: 0, userHands: null, handsT: 0, personal: {}, segShares: null };
  }

  // -- events
  on(ev, cb) { (this.handlers[ev] = this.handlers[ev] || []).push(cb); return () => this.off(ev, cb); }
  off(ev, cb) { this.handlers[ev] = (this.handlers[ev] || []).filter(f => f !== cb); }
  emit(ev, data) {
    for (const f of (this.handlers[ev] || []).slice()) { try { f(data); } catch (e) { console.error('[perception] handler', ev, e); } }
  }

  // -- settings
  setSetting(k, v) {
    SETTINGS[k] = v;
    if (k === 'socialCues' && !v) { SETTINGS.faceExpr = false; SETTINGS.otherVoice = false; }
    if (!this.socialFaceOn()) { this._exprEma = null; this.state.expr = null; }
    try { localStorage.setItem(LS_SETTINGS, JSON.stringify(SETTINGS)); } catch (e) { /* private mode */ }
    if (this.socialFaceOn() && this.video) this._ensure('faceExpr');
    if (!this.socialFaceOn() && this.tasks.faceExpr) { try { this.tasks.faceExpr.close(); } catch (e) {} delete this.tasks.faceExpr; this.status.faceExpr = { state: 'off' }; }
    this.emit('settings', Object.assign({}, SETTINGS));
  }
  socialFaceOn() {
    return !!(SETTINGS.socialCues && SETTINGS.faceExpr) && !contextBlocked(this._ctx());
  }
  _ctx() { try { return (this.opts.getContext && this.opts.getContext()) || {}; } catch (e) { return {}; } }
  _motion() { try { return (this.opts.getMotion && this.opts.getMotion()) || {}; } catch (e) { return {}; } }
  _gaze() {
    try { const g = this.opts.getGaze && this.opts.getGaze(); if (g && isFinite(g.x) && isFinite(g.y)) return g; } catch (e) {}
    return null;
  }

  // -- loading
  async init(video, opts = {}) {
    this.video = video; this.opts = opts || {};
    Object.assign(this.rates, this.opts.rates || {});
    const want = this.opts.tasks || ['objects', 'scene', 'gestures', 'faces', 'pose', 'segment'];
    if (!this.vision) {
      this.vision = await import(VISION_BUNDLE);
      this.fileset = await this.vision.FilesetResolver.forVisionTasks(VISION_WASM);
    }
    this._loadObjects();
    if (this.opts.sequentialLoad === false) await Promise.all(want.map(t => this._ensure(t)));
    else for (const t of want) await this._ensure(t);       // one at a time: lower peak RAM
    if (this.socialFaceOn()) await this._ensure('faceExpr');
    if (Object.keys(this.objects).length) this._ensure('embedder');
    if ('BarcodeDetector' in window && this.opts.barcodes !== false) {
      try {
        const formats = await window.BarcodeDetector.getSupportedFormats();
        if (formats && formats.length) { this.barcode = new window.BarcodeDetector({ formats }); this.status.barcode = { state: 'ready' }; }
      } catch (e) { this.status.barcode = { state: 'error', error: String(e) }; }
    } else this.status.barcode = { state: 'unsupported' };
    this.emit('ready', this.getStatus());
    return this.getStatus();
  }

  getStatus() { return JSON.parse(JSON.stringify(this.status)); }

  _ensure(name) {
    if (this.tasks[name]) return Promise.resolve(this.tasks[name]);
    if (this['_p_' + name]) return this['_p_' + name];
    const V = this.vision, fs = this.fileset, delegate = this.opts.delegate || 'CPU';
    const bo = (f) => ({ baseOptions: { modelAssetPath: M(f), delegate } });
    const make = {
      objects: () => V.ObjectDetector.createFromOptions(fs, Object.assign(bo(this.opts.accurate ? 'efficientdet_lite2.tflite' : 'efficientdet_lite0.tflite'),
        { runningMode: 'VIDEO', scoreThreshold: 0.3, maxResults: 10 })),
      scene: () => V.ImageClassifier.createFromOptions(fs, Object.assign(bo('efficientnet_lite0.tflite'), { runningMode: 'VIDEO', maxResults: 3, scoreThreshold: 0.1 })),
      gestures: () => V.GestureRecognizer.createFromOptions(fs, Object.assign(bo('gesture_recognizer.task'), { runningMode: 'VIDEO', numHands: 2,
        minHandDetectionConfidence: 0.4, minHandPresenceConfidence: 0.4, minTrackingConfidence: 0.4 })),
      faces: () => V.FaceDetector.createFromOptions(fs, Object.assign(bo('blaze_face_short_range.tflite'), { runningMode: 'VIDEO', minDetectionConfidence: 0.5 })),
      faceExpr: () => V.FaceLandmarker.createFromOptions(fs, Object.assign(bo('face_landmarker.task'), { runningMode: 'VIDEO', numFaces: 3,
        outputFaceBlendshapes: true, outputFacialTransformationMatrixes: false })),
      pose: () => V.PoseLandmarker.createFromOptions(fs, Object.assign(bo('pose_landmarker_lite.task'), { runningMode: 'VIDEO', numPoses: 1 })),
      segment: () => V.ImageSegmenter.createFromOptions(fs, Object.assign(bo('deeplab_v3.tflite'), { runningMode: 'VIDEO',
        outputCategoryMask: true, outputConfidenceMasks: false })),
      embedder: () => V.ImageEmbedder.createFromOptions(fs, Object.assign(bo('mobilenet_v3_small_embedder.tflite'), { runningMode: 'IMAGE',
        l2Normalize: true, quantize: false })),
    }[name];
    if (!make) return Promise.resolve(null);
    const t0 = now();
    this.status[name] = { state: 'loading' };
    this.emit('status', { task: name, state: 'loading' });
    const p = make().then(task => {
      this.tasks[name] = task;
      if (name === 'segment') { try { this.segLabels = task.getLabels(); } catch (e) { this.segLabels = []; } }
      this.status[name] = { state: 'ready', ms: Math.round(now() - t0), runs: 0 };
      this.emit('status', { task: name, state: 'ready' });
      return task;
    }).catch(e => {
      this.status[name] = { state: 'error', error: String(e && e.message || e) };
      this.emit('error', { task: name, error: String(e && e.message || e) });
      console.warn('[perception] load failed', name, e);
      return null;
    }).finally(() => { delete this['_p_' + name]; });
    this['_p_' + name] = p;
    return p;
  }

  async enable(name, on = true) {
    if (on) return this._ensure(name);
    if (this.tasks[name]) { try { this.tasks[name].close(); } catch (e) {} delete this.tasks[name]; }
    this.status[name] = { state: 'off' };
  }

  // -- loop
  start() {
    if (this.running) return;
    this.running = true;
    const tick = () => {
      if (!this.running) return;
      try { this._tick(); } catch (e) { console.error('[perception] tick', e); }
      this._timer = setTimeout(tick, 25);
    };
    tick();
  }
  stop() { this.running = false; clearTimeout(this._timer); }
  pause(reason = 'privacy') {       // privacy pause: no frame is processed until resume()
    this.paused = true;
    this.state = Object.assign(this._emptyState(), { personal: this.state.personal });
    this._exprEma = null;
    this.emit('paused', { reason });
  }
  resume() { this.paused = false; this.emit('resumed', {}); }
  // load factor: the CPU models run on the page's main thread, so while the 3D mentor needs every frame (the speaking close-up)
  // the app slows them down (interval x factor). Hand gestures keep their rate: the open-palm privacy pause must stay instant.
  setLoad(factor) { this.loadFactor = Math.max(1, +factor || 1); }

  _videoReady() {
    const v = this.video;
    return v && v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0;
  }
  _stamp(name) { const t = Math.max(now(), (this._ts[name] || 0) + 1); this._ts[name] = t; return t; }

  _due(name, interval) { return (this.tasks[name] || name === 'ocrCheck' || name === 'barcode' || name === 'personal') && now() - (this.last[name] || 0) >= interval; }

  _tick() {
    if (this.paused || !this._videoReady()) return;
    const handsPresent = now() - this.state.handsT < 1500;
    const facesPresent = this.state.faces.count > 0 && now() - this.state.facesT < 1500;
    const plan = [
      ['gestures', SETTINGS.gestures !== false ? (handsPresent ? this.rates.gestures : this.rates.gesturesIdle) : 1e12, () => this._runGestures()],
      ['faceExpr', this.socialFaceOn() ? (facesPresent ? this.rates.faceExpr : this.rates.faceExprIdle) : 1e12, () => this._runFaceExpr()],
      ['objects', this.rates.objects, () => this._runObjects()],
      ['faces', this.rates.faces, () => this._runFaces()],
      ['ocrCheck', SETTINGS.ocrAuto !== false ? this.rates.ocrCheck : 1e12, () => this._ocrCheck()],
      ['pose', SETTINGS.pose !== false ? this.rates.pose : 1e12, () => this._runPose()],
      ['scene', this.rates.scene, () => this._runScene()],
      ['segment', SETTINGS.hazards !== false ? this.rates.segment : 1e12, () => this._runSegment()],
      ['personal', Object.keys(this.objects).length ? this.rates.personal : 1e12, () => this._personalScan()],
      ['barcode', this.barcode ? this.rates.barcode : 1e12, () => this._runBarcode()],
    ];
    if (!this.socialFaceOn() && this.state.expr) { this.state.expr = null; this._exprEma = null; }
    if (this.socialFaceOn() && !this.tasks.faceExpr && this.vision) this._ensure('faceExpr');   // settings flipped directly
    const t0 = now();
    // fair scheduling: most overdue first (relative to its own interval), so a slow task can't starve the others
    const lf = this.loadFactor || 1;
    if (lf > 1) for (const p of plan) if (p[0] !== 'gestures' && p[1] < 1e11) p[1] *= lf;
    const due = plan.filter(([name, iv]) => iv < 1e11 && this._due(name, iv))
      .map(p => [p, (now() - (this.last[p[0]] || 0)) / p[1]]).sort((a, b) => b[1] - a[1]).map(x => x[0]);
    let ran = 0;
    for (const [name, iv, fn] of due) {
      if (ran >= (lf > 1 ? 1 : 2) || now() - t0 > (lf > 1 ? 20 : 45)) break;   // under load: one model per tick
      this.last[name] = now();
      const s0 = now();
      try { fn(); } catch (e) {
        const st = this.status[name] || (this.status[name] = {});
        st.lastError = String(e && e.message || e);
        if (!st._warned) { console.warn('[perception]', name, e); st._warned = true; }
      }
      const st = this.status[name];
      if (st) { st.runs = (st.runs || 0) + 1; st.last_ms = Math.round(now() - s0); }
      ran++;
    }
  }

  _norm() { return [this.video.videoWidth, this.video.videoHeight]; }

  // -- object detection (+ gaze target, + detector-based hazards)
  _runObjects() {
    const [W, H] = this._norm();
    const res = this.tasks.objects.detectForVideo(this.video, this._stamp('objects'));
    const objs = [];
    for (const d of res.detections || []) {
      const c = (d.categories || [])[0]; const bb = d.boundingBox;
      if (!c || !bb) continue;
      objs.push({ label: c.categoryName || c.displayName || String(c.index), score: r2(c.score),
                  box: [r3(clamp(bb.originX / W, 0, 1)), r3(clamp(bb.originY / H, 0, 1)), r3(clamp(bb.width / W, 0, 1)), r3(clamp(bb.height / H, 0, 1))] });
    }
    objs.sort((a, b) => b.score - a.score);
    this.state.objects = objs.slice(0, 8); this.state.objectsT = now();
    const hz = [];
    for (const o of objs) {
      const [x, y, w, h] = o.box;
      if (VEHICLES.has(o.label) && o.score >= 0.4 && (w * h > 0.25 || (y + h > 0.85 && h > 0.4))) hz.push('vehicle_close');
    }
    this.state.hazardsDet = [...new Set(hz)];
    this.emit('objects', this.state.objects);
  }

  gazeTarget() {
    const g = this._gaze(); if (!g || now() - this.state.objectsT > 2500) return null;
    let best = null;
    for (const o of this.state.objects) {
      if (boxContains(o.box, g.x, g.y) && (!best || o.box[2] * o.box[3] < best.box[2] * best.box[3])) best = o;
    }
    return best;
  }

  // -- scene labels
  _runScene() {
    const res = this.tasks.scene.classifyForVideo(this.video, this._stamp('scene'));
    const cats = ((res.classifications || [])[0] || {}).categories || [];
    this.state.scene = cats.slice(0, 3).map(c => (c.categoryName || c.displayName || '').split(',')[0].trim()).filter(Boolean);
    this.state.sceneT = now();
  }

  // -- gestures (GestureRecognizer includes the hand landmarker; stress cues use its landmarks)
  _runGestures() {
    const res = this.tasks.gestures.recognizeForVideo(this.video, this._stamp('gestures'));
    const hands = res.landmarks || [];
    const handed = res.handedness || res.handednesses || [];
    if (!hands.length) { this._gesture.label = null; this.state.gesture = null; this._hand.prev = null; return; }
    this.state.handsT = now();
    let pick = null;
    for (let i = 0; i < hands.length; i++) {
      const lm = hands[i]; const g = ((res.gestures || [])[i] || [])[0];
      const xs = lm.map(p => p.x), ys = lm.map(p => p.y);
      const size = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
      // outward camera: the USER's own hands enter from the bottom and look big; everyone else's are "other"
      const who = (lm[0].y > 0.55 && size > 0.18) || this.opts.handsAreUser ? 'user' : 'other';
      const cand = { label: g && g.score >= 0.5 ? g.categoryName : 'None', score: g ? r2(g.score) : 0,
                     hand: ((handed[i] || [])[0] || {}).categoryName ? String(handed[i][0].categoryName).toLowerCase() : 'unknown',
                     who, size, lm };
      if (!pick || (cand.label !== 'None' && pick.label === 'None') || (cand.who === 'user' && pick.who !== 'user')) pick = cand;
    }
    const prevLabel = this._gesture.label;
    this.state.gesture = pick.label !== 'None' ? { label: pick.label, hand: pick.hand, who: pick.who, score: pick.score } : null;
    this.state.gestureT = now();
    if (pick.label !== prevLabel) {
      this._gesture.label = pick.label; this._gesture.since = now();
      if (this.state.gesture) this.emit('gesture', this.state.gesture);
    }
    // commands
    const cmd = GESTURE_CMDS[pick.label];
    const fromOk = this.opts.commandsFrom === 'any' || pick.who === 'user';
    if (cmd && fromOk && now() - this._gesture.since >= cmd[1]) {
      const lastFire = this._gesture.fired[cmd[0]] || 0;
      if (now() - lastFire > 2500 && this._gesture.firedFor !== this._gesture.since) {
        this._gesture.fired[cmd[0]] = now(); this._gesture.firedFor = this._gesture.since;
        const c = { cmd: cmd[0], gesture: pick.label, who: pick.who, marker: 'GESTURE ' + cmd[0], t: Date.now() };
        if (cmd[0] === 'what_is_this') { const tg = this.gazeTarget(); if (tg) c.target = tg.label; }
        this.emit('command', c);
        if (cmd[0] === 'pause' && this.opts.autoPause !== false) this.pause('gesture');
      }
    }
    // user stress cues: clenched fist held, fidgeting = landmark jitter normalised by hand size
    if (pick.who === 'user' || this.opts.handsAreUser) {
      const lm = pick.lm, h = this._hand;
      if (h.prev && h.prev.length === lm.length) {
        let d = 0; for (let k = 0; k < lm.length; k++) d += Math.hypot(lm[k].x - h.prev[k].x, lm[k].y - h.prev[k].y);
        const j = d / lm.length / Math.max(pick.size, 0.05);
        h.jitter = h.jitter * 0.85 + j * 0.15;
      }
      h.prev = lm.map(p => ({ x: p.x, y: p.y }));
      if (pick.label === 'Closed_Fist') { if (!h.fistSince) h.fistSince = now(); } else h.fistSince = 0;
      const fist = !!h.fistSince && now() - h.fistSince > 2000;
      const fidget = clamp((h.jitter - 0.02) / 0.08, 0, 1);
      this.state.userHands = { fist, fidget: r2(fidget), cues: [fist ? 'clenched_fist' : null, fidget > 0.6 ? 'fidgeting' : null].filter(Boolean) };
    }
  }

  // -- face presence (count + near gaze only: no identity, no landmarks kept)
  _runFaces() {
    const [W, H] = this._norm(); const g = this._gaze();
    const res = this.tasks.faces.detectForVideo(this.video, this._stamp('faces'));
    const dets = res.detections || [];
    let near = false;
    for (const d of dets) {
      const bb = d.boundingBox; if (!bb || !g) continue;
      const b = [bb.originX / W, bb.originY / H, bb.width / W, bb.height / H];
      if (boxContains(b, g.x, g.y, Math.max(b[2], b[3]) * 0.6)) near = true;
    }
    this.state.faces = { count: dets.length, near_gaze: near }; this.state.facesT = now();
  }

  // -- facial expression cues (opt-in only)
  _runFaceExpr() {
    if (!this.socialFaceOn()) { this.state.expr = null; this._exprEma = null; return; }
    const res = this.tasks.faceExpr.detectForVideo(this.video, this._stamp('faceExpr'));
    const faces = res.faceLandmarks || [], shapes = res.faceBlendshapes || [];
    if (!faces.length) { this.state.expr = null; this._exprEma = null; return; }
    const g = this._gaze() || { x: 0.5, y: 0.5 };
    let bi = 0, bd = 1e9;
    faces.forEach((lm, i) => {        // the face nearest the gaze point (the person the user is talking to)
      let cx = 0, cy = 0; for (const p of lm) { cx += p.x; cy += p.y; } cx /= lm.length; cy /= lm.length;
      const d = Math.hypot(cx - g.x, cy - g.y); if (d < bd) { bd = d; bi = i; }
    });
    const sc = expressionScores((shapes[bi] || {}).categories);
    const e = this._exprEma || sc;
    for (const k of EXPR) e[k] = e[k] * 0.6 + sc[k] * 0.4;
    this._exprEma = e;
    let label = 'neutral', best = -1;
    for (const k of EXPR) if (e[k] > best) { best = e[k]; label = k; }
    this.state.expr = { label, score: r2(best), text: 'seems ' + label, scores: Object.fromEntries(EXPR.map(k => [k, r2(e[k])])) };
    this.state.exprT = now();
    this.emit('face', { count: faces.length, expr: { label, score: r2(best), text: 'seems ' + label } });
  }

  // -- posture + reps
  _runPose() {
    const res = this.tasks.pose.detectForVideo(this.video, this._stamp('pose'));
    const lm = (res.landmarks || [])[0];
    try { res.close && res.close(); } catch (e) {}
    if (!lm) { this.state.pose = null; return; }
    const vis = (i) => (lm[i].visibility === undefined ? 1 : lm[i].visibility) > 0.5;
    let posture = null;
    if (vis(0) && vis(11) && vis(12)) {
      const sw = Math.hypot(lm[11].x - lm[12].x, lm[11].y - lm[12].y) || 1e-3;
      const head = ((lm[11].y + lm[12].y) / 2 - lm[0].y) / sw;      // how far the nose sits above the shoulder line
      const tilt = Math.abs(lm[11].y - lm[12].y) / sw;
      posture = head < 0.45 || tilt > 0.25 ? 'slouched' : 'upright';
    }
    // reps: squats when legs are visible, else arm raises
    const P = this._pose;
    let phase = P.phase;
    if ([23, 24, 25, 26, 27, 28].every(vis)) {
      const knee = (angle(lm[23], lm[25], lm[27]) + angle(lm[24], lm[26], lm[28])) / 2;
      if (knee < 105) phase = 'down'; else if (knee > 160) phase = 'up';
    } else if (vis(15) && vis(16) && vis(11) && vis(12)) {
      const wr = (lm[15].y + lm[16].y) / 2, sh = (lm[11].y + lm[12].y) / 2;
      if (wr < lm[0].y) phase = 'down'; else if (wr > sh + 0.05) phase = 'up';   // "down" = arms raised (the effort part)
    }
    if (P.phase === 'down' && phase === 'up') { P.reps++; this.emit('rep', { reps: P.reps }); }
    P.phase = phase;
    this.state.pose = { posture: posture || 'unknown', reps: P.reps }; this.state.poseT = now();
  }
  resetReps() { this._pose = { phase: null, reps: 0 }; }

  // -- segmentation hazards: share of vehicle / person pixels in the bottom band of the frame
  _runSegment() {
    // deeplab is 257x257 inside; feeding a small canvas keeps the CPU path cheap (the mask comes back at input size)
    const sm = this._small || (this._small = document.createElement('canvas'));
    sm.width = 256; sm.height = Math.round(256 * this.video.videoHeight / this.video.videoWidth) || 192;
    sm.getContext('2d').drawImage(this.video, 0, 0, sm.width, sm.height);
    const res = this.tasks.segment.segmentForVideo(sm, this._stamp('segment'));
    const mask = res.categoryMask;
    if (!mask) { try { res.close && res.close(); } catch (e) {} return; }
    const w = mask.width, h = mask.height, data = mask.getAsUint8Array();
    const labels = this.segLabels || [];
    const isVeh = new Uint8Array(256), isPer = new Uint8Array(256);
    labels.forEach((l, i) => { const n = String(l).toLowerCase(); if (DEEPLAB_VEHICLE.has(n)) isVeh[i] = 1; if (n === 'person') isPer[i] = 1; });
    if (!labels.length) { [2, 6, 7, 14, 19].forEach(i => isVeh[i] = 1); isPer[15] = 1; }   // PASCAL VOC order fallback
    let vAll = 0, vBot = 0, pBot = 0, nBot = 0;
    const y0 = Math.floor(h * 0.55);
    for (let y = 0; y < h; y++) {
      const row = y * w, bottom = y >= y0;
      for (let x = 0; x < w; x++) {
        const c = data[row + x];
        if (isVeh[c]) { vAll++; if (bottom) vBot++; }
        if (bottom) { nBot++; if (isPer[c]) pBot++; }
      }
    }
    try { res.close && res.close(); } catch (e) {}
    const vehAll = vAll / (w * h), vehBot = vBot / Math.max(nBot, 1), perBot = pBot / Math.max(nBot, 1);
    this.state.segShares = { vehicle: r2(vehAll), vehicle_bottom: r2(vehBot), person_bottom: r2(perBot) };
    const hz = [];
    if (vehBot > 0.2 || vehAll > 0.3) hz.push('vehicle_close');
    const mo = String(this._motion().state || '').toLowerCase();
    if (perBot > 0.35 && ['walking', 'running', 'cycling'].includes(mo)) hz.push('person_close');
    const before = this.state.hazardsSeg.join();
    this.state.hazardsSeg = hz; this.state.segT = now();
    if (hz.length && hz.join() !== before) this.emit('hazard', { hazards: hz, shares: this.state.segShares });
  }

  // -- barcodes / QR
  async _runBarcode() {
    if (this._bcBusy) return; this._bcBusy = true;
    try {
      const codes = await this.barcode.detect(this.video);
      if (codes && codes.length) { this.state.codes = codes.slice(0, 4).map(c => String(c.rawValue).slice(0, 120)); this.state.codesT = now(); this.emit('codes', this.state.codes); }
    } catch (e) { /* ignore */ } finally { this._bcBusy = false; }
  }

  // -- crops (never of faces/persons for embeddings)
  _crop(box, minPx = 0, scale = 1) {
    const v = this.video, [W, H] = this._norm();
    let [x, y, w, h] = box;
    x = clamp(x, 0, 1); y = clamp(y, 0, 1); w = clamp(w, 0.01, 1 - x); h = clamp(h, 0.01, 1 - y);
    let cw = Math.round(w * W * scale), ch = Math.round(h * H * scale);
    if (minPx && Math.min(cw, ch) < minPx) { const k = minPx / Math.min(cw, ch); cw = Math.round(cw * k); ch = Math.round(ch * k); }
    const c = document.createElement('canvas'); c.width = Math.max(1, cw); c.height = Math.max(1, ch);
    c.getContext('2d', { willReadFrequently: true }).drawImage(v, x * W, y * H, w * W, h * H, 0, 0, c.width, c.height);
    return c;
  }
  _gazeBox(g, w = 0.36, h = 0.24) { return [clamp(g.x - w / 2, 0, 1 - w), clamp(g.y - h / 2, 0, 1 - h), w, h]; }

  // -- OCR
  async _tesseract() {
    if (this._tessWorker) return this._tessWorker;
    if (this._tessP) return this._tessP;
    this.status.ocr = { state: 'loading' };
    const t0 = now();
    this._tessP = (async () => {
      await loadScript(TESS + '/tesseract.min.js');
      const abs = (p) => new URL(p, location.href).href;
      const w = await window.Tesseract.createWorker('eng', 1, {
        workerPath: abs(TESS + '/worker.min.js'), corePath: abs(TESS + '/'), langPath: abs(TESS), gzip: true,
        cacheMethod: 'none', logger: () => {},
      });
      this._tessWorker = w;
      this.status.ocr = { state: 'ready', ms: Math.round(now() - t0), runs: 0 };
      return w;
    })().catch(e => { this.status.ocr = { state: 'error', error: String(e && e.message || e) }; this._tessP = null; throw e; });
    return this._tessP;
  }

  // OCR on demand. region: [x,y,w,h] fractions | 'gaze' (crop around gaze) | undefined (whole frame)
  async ocr(region) {
    if (!this._videoReady()) return '';
    if (this._ocrBusy) return this.state.text;
    this._ocrBusy = true;
    try {
      const w = await this._tesseract();
      let box = [0, 0, 1, 1];
      if (Array.isArray(region)) box = region;
      else if (region === 'gaze') { const g = this._gaze(); if (g) box = this._gazeBox(g, 0.62, 0.36); }
      const crop = this._crop(box, 240, box[2] < 0.6 ? 2 : 1);
      const t0 = now();
      const { data } = await w.recognize(crop);
      const lines = (data.lines || []).filter(l => l.confidence >= 55).map(l => l.text.trim()).filter(t => /[A-Za-z0-9]{2,}/.test(t));
      let text = (lines.length ? lines.join(' ') : (data.confidence >= 55 ? String(data.text || '') : '')).replace(/\s+/g, ' ').trim().slice(0, 200);
      this.status.ocr.runs = (this.status.ocr.runs || 0) + 1; this.status.ocr.last_ms = Math.round(now() - t0);
      this._ocrLast = now();
      if (text) { this.state.text = text; this.state.textT = now(); this.emit('text', { text, region: box, confidence: Math.round(data.confidence) }); }
      return text;
    } finally { this._ocrBusy = false; }
  }

  // text-like region under a long fixation (> 1.2 s) -> OCR the crop around the gaze point
  _ocrCheck() {
    const g = this._gaze(); if (!g) { this._fixStart = 0; return; }
    if (!this._fixPt || Math.hypot(g.x - this._fixPt.x, g.y - this._fixPt.y) > 0.04) { this._fixPt = { x: g.x, y: g.y }; this._fixStart = now(); }
    const fix = isFinite(g.fix_ms) ? Math.max(g.fix_ms, now() - this._fixStart) : now() - this._fixStart;
    if (fix < 1200 || this._ocrBusy || now() - this._ocrLast < 4000) return;
    const tg = this.gazeTarget();
    const box = this._gazeBox(g, 0.62, 0.36);       // signs/labels: wide crop around the gaze point
    if (!(tg && TEXTY.has(tg.label)) && !this._textLike(this._gazeBox(g, 0.3, 0.2))) return;
    this._ocrLast = now();
    this.ocr(box).catch(e => console.warn('[perception] ocr', e));
  }

  _textLike(box) {
    const c = this._crop(box); const s = document.createElement('canvas'); s.width = 160; s.height = 100;
    const ctx = s.getContext('2d', { willReadFrequently: true }); ctx.drawImage(c, 0, 0, 160, 100);
    const px = ctx.getImageData(0, 0, 160, 100).data;
    const gray = new Float32Array(160 * 100);
    for (let i = 0; i < gray.length; i++) gray[i] = 0.299 * px[i * 4] + 0.587 * px[i * 4 + 1] + 0.114 * px[i * 4 + 2];
    let edges = 0; const hist = new Uint32Array(256);
    for (let y = 0; y < 100; y++) for (let x = 1; x < 160; x++) {
      const i = y * 160 + x; if (Math.abs(gray[i] - gray[i - 1]) > 45) edges++; hist[gray[i] | 0]++;
    }
    let acc = 0, p10 = 0, p90 = 255; const n = 160 * 100;
    for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc < n * 0.1) p10 = v; if (acc < n * 0.9) p90 = v; }
    const density = edges / (159 * 100);
    return density > 0.03 && density < 0.35 && (p90 - p10) > 70;
  }

  // -- personal objects (embedding + label + last seen, localStorage only)
  _loadObjects() {
    try { this.objects = JSON.parse(localStorage.getItem(LS_OBJECTS) || '{}') || {}; } catch (e) { this.objects = {}; }
  }
  _saveObjects() { try { localStorage.setItem(LS_OBJECTS, JSON.stringify(this.objects)); } catch (e) { console.warn('[perception] storage', e); } }

  async _embed(canvas) {
    const emb = await this._ensure('embedder');
    if (!emb) throw new Error('embedder not available');
    const r = emb.embed(canvas);
    const e = (r.embeddings || [])[0];
    return e && e.floatEmbedding ? norm(Array.from(e.floatEmbedding)) : null;
  }

  _candidateBoxes(includeGaze = true) {
    const out = [];
    const fresh = now() - this.state.objectsT < 2500;
    if (fresh) for (const o of this.state.objects) if (o.label !== 'person' && o.box[2] * o.box[3] > 0.003) out.push({ box: o.box, label: o.label });
    const g = this._gaze();
    if (includeGaze && g) out.push({ box: this._gazeBox(g, 0.3, 0.3), label: 'gaze' });
    if (!out.length) out.push({ box: [0.25, 0.25, 0.5, 0.5], label: 'center' });
    return out.slice(0, 5);
  }

  // teach "this is my <name>": the object under the gaze (or the gaze crop / centre)
  async teachObject(name) {
    name = String(name || '').trim().toLowerCase().slice(0, 40);
    if (!name) throw new Error('name required');
    if (!this._videoReady()) throw new Error('camera not ready');
    const tg = this.gazeTarget();
    if (tg && tg.label === 'person') throw new Error('people cannot be taught as objects');
    const g = this._gaze();
    const box = tg ? tg.box : g ? this._gazeBox(g, 0.3, 0.3) : [0.25, 0.25, 0.5, 0.5];
    const e = await this._embed(this._crop(box));
    if (!e) throw new Error('no embedding');
    const ent = this.objects[name] || (this.objects[name] = { name, embs: [], detector_label: null, last_seen: null, where: null, taught: Date.now() });
    ent.embs.push(e.map(v => Math.round(v * 1e4) / 1e4)); if (ent.embs.length > 5) ent.embs.shift();
    ent.detector_label = tg ? tg.label : ent.detector_label;
    ent.last_seen = Date.now(); ent.where = this._where(); ent.box = box;
    this._saveObjects();
    this.emit('taught', { name, samples: ent.embs.length, label: ent.detector_label });
    return { ok: true, name, samples: ent.embs.length, label: ent.detector_label, box };
  }

  _where() {
    const ctx = this._ctx();
    return [ctx.place, this.state.scene[0]].filter(Boolean).join(' / ') || null;
  }

  async _match(names) {
    const cands = this._candidateBoxes();
    const best = {};
    for (const c of cands) {
      const e = await this._embed(this._crop(c.box));
      if (!e) continue;
      for (const n of names) {
        const ent = this.objects[n]; if (!ent) continue;
        const s = Math.max(...ent.embs.map(x => dot(e, x)));
        if (!best[n] || s > best[n].score) best[n] = { score: r2(s), box: c.box, label: c.label };
      }
    }
    return best;
  }

  async _personalScan() {
    const names = Object.keys(this.objects); if (!names.length || this._scanBusy) return;
    this._scanBusy = true;
    try {
      const best = await this._match(names);
      let changed = false;
      for (const n of names) {
        const b = best[n];
        if (b && b.score >= (this.opts.matchThreshold || 0.72)) {
          const ent = this.objects[n]; const first = !ent.last_seen || Date.now() - ent.last_seen > 30000;
          ent.last_seen = Date.now(); ent.where = this._where(); ent.box = b.box; changed = true;
          this.state.personal[n] = { score: b.score, t: now(), box: b.box };
          if (first) this.emit('object_seen', { name: n, score: b.score, box: b.box });
        }
      }
      if (changed && now() - (this._savedAt || 0) > 5000) { this._saveObjects(); this._savedAt = now(); }
    } finally { this._scanBusy = false; }
  }

  // "where did I leave my keys?" -> {name, known, seen_now, score, last_seen, last_seen_ago_s, where}
  async findObject(name) {
    name = String(name || '').trim().toLowerCase();
    const ent = this.objects[name];
    if (!ent) return { name, known: false, seen_now: false };
    let seen = false, score = null, box = null;
    if (this._videoReady() && !this.paused) {
      const b = (await this._match([name]))[name];
      if (b) { score = b.score; box = b.box; seen = b.score >= (this.opts.matchThreshold || 0.72); }
      if (seen) { ent.last_seen = Date.now(); ent.where = this._where(); ent.box = box; this._saveObjects(); }
    }
    return { name, known: true, seen_now: seen, score, box: seen ? box : null, last_seen: ent.last_seen,
             last_seen_ago_s: ent.last_seen ? Math.round((Date.now() - ent.last_seen) / 1000) : null, where: ent.where, label: ent.detector_label };
  }
  listObjects() { return Object.values(this.objects).map(o => ({ name: o.name, samples: o.embs.length, last_seen: o.last_seen, where: o.where, label: o.detector_label })); }
  forgetObject(name) { delete this.objects[String(name || '').toLowerCase()]; this._saveObjects(); }
  forgetAllObjects() { this.objects = {}; this._saveObjects(); }

  // -- the `vision` block for the sensor snapshot (DESIGN.md section 9)
  snapshot() {
    if (this.paused) return { paused: true, objects: [], hazards: [] };
    const t = now(), fresh = (k, ms = 2500) => t - (this.state[k] || 0) < ms;
    const tg = this.gazeTarget();
    const faces = fresh('facesT') ? { count: this.state.faces.count, near_gaze: this.state.faces.near_gaze } : { count: 0, near_gaze: false };
    const social = this.socialFaceOn();
    if (social && this.state.expr && fresh('exprT', 1500)) {
      faces.expr = { label: this.state.expr.label, score: this.state.expr.score, text: this.state.expr.text };
      faces.count = Math.max(faces.count, 1);
    }
    const hazards = [...new Set([...(fresh('segT', 3000) ? this.state.hazardsSeg : []), ...(fresh('objectsT') ? this.state.hazardsDet : [])])];
    const personal = Object.entries(this.state.personal).filter(([, v]) => t - v.t < 5000).map(([n, v]) => ({ name: n, score: v.score, box: v.box }));
    const out = {
      objects: fresh('objectsT') ? this.state.objects : [],
      scene: fresh('sceneT', 4000) ? this.state.scene : [],
      text: fresh('textT', 15000) ? this.state.text : '',
      codes: fresh('codesT', 10000) ? this.state.codes : [],
      gesture: fresh('gestureT', 1500) ? this.state.gesture : null,
      faces,
      pose: fresh('poseT', 3000) ? this.state.pose : null,
      hazards,
      gaze_target: tg ? tg.label : null,
      social_cues: social,
    };
    if (this.state.userHands && fresh('handsT', 2000)) out.user_hands = this.state.userHands;
    if (personal.length) out.personal = personal;
    return out;
  }

  // debug details for the overlay (never sent to the server)
  debug() {
    return { status: this.getStatus(), expr: this.socialFaceOn() ? this.state.expr : null, seg: this.state.segShares,
             userHands: this.state.userHands, paused: this.paused, objectsKnown: this.listObjects() };
  }
}

const SeroPerception = window.SeroPerception || new Perception();
window.SeroPerception = SeroPerception;
export default SeroPerception;
