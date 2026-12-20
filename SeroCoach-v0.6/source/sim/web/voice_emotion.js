// Sero Coach simulator - VOICE + SOUND perception (DESIGN.md section 9, `audio` block).
// ES module, no CDN: MediaPipe tasks-audio 1.1.1 (YAMNet) from /deps/vision/, prosody analyser in plain JS.
//
//   import './voice_emotion.js'          ->  window.SeroVoice
//   await SeroVoice.init(micStream, {getContext: () => ({place})})
//   sensors.audio = SeroVoice.snapshot();   SeroVoice.on('event', e => ...)   // e = {label, score, kind}
//   await SeroVoice.enrollUser(8)          // 8 s of the user talking -> local voice profile for user/other gating
//
// - YAMNet sound events every 1 s (siren, horn, alarm, baby cry, dog, speech, music ...).
// - Prosody of the USER's own voice: YIN pitch, RMS energy, zero-crossing rate, speech rate (syllable-nucleus peaks),
//   jitter, shimmer, pause ratio -> arousal 0..1, valence -1..1, label calm|happy|tense|sad|angry|tired, normalised
//   against a per-user baseline (rolling stats in localStorage).  A rough heuristic, worded as "seems" by the coach.
// - Speaker gating: enrolled user profile (pitch + spectral-centroid + band-envelope stats) -> 'user' vs 'other'.
// - Other people's voice tone ONLY when settings.socialCues && settings.otherVoice are opted in and the context is not
//   blocked (work / school ...).  No audio is stored; no speaker identity beyond "is this the enrolled user".

const BASE = '/deps/vision';
const AUDIO_BUNDLE = BASE + '/web/tasks-audio/audio_bundle.mjs';
const AUDIO_WASM = BASE + '/web/tasks-audio/wasm';
const YAMNET = BASE + '/models/yamnet.tflite';
const LS_SETTINGS = 'sero.social.settings.v1';
const LS_PROFILE = 'sero.voice.profile.v1';
const LS_BASE = 'sero.voice.baseline.v1';
const SR = 16000;                 // analysis rate
const FRAME = 640, HOP = 320;     // 40 ms frames, 20 ms hop
const WIN_S = 2.5;                // prosody window
const SAFETY_SOUNDS = [
  ['siren', /siren|ambulance|police car|fire engine|fire truck|emergency vehicle/i],
  ['horn', /horn|honk|toot/i],
  ['alarm', /alarm|smoke detector|buzzer/i],
  ['baby', /baby cry|infant cry/i],
  ['glass', /shatter|glass/i],
  ['scream', /scream/i],
];

// ----------------------------------------------------------------- shared settings (same object as perception.js)
function loadSettings() {
  let s = {};
  try { s = JSON.parse(localStorage.getItem(LS_SETTINGS) || '{}') || {}; } catch (e) { s = {}; }
  return Object.assign({ socialCues: false, faceExpr: false, otherVoice: false,
                         blockedPlaces: ['work', 'office', 'school', 'classroom', 'university', 'college', 'campus'] }, s);
}
const SETTINGS = window.SeroSocialSettings || (window.SeroSocialSettings = loadSettings());

const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
const r2 = (v) => Math.round(v * 100) / 100;
const mean = (a) => a.length ? a.reduce((s, v) => s + v, 0) / a.length : 0;
const std = (a) => { if (a.length < 2) return 0; const m = mean(a); return Math.sqrt(mean(a.map(v => (v - m) * (v - m)))); };
const median = (a) => { if (!a.length) return 0; const s = a.slice().sort((x, y) => x - y); return s[s.length >> 1]; };
const sigmoid = (x) => 1 / (1 + Math.exp(-x));
const semis = (f) => 12 * Math.log2(Math.max(f, 1) / 100);

// ----------------------------------------------------------------- DSP
export function yinPitch(x, sr = SR, fmin = 60, fmax = 420, thresh = 0.15) {
  const tmin = Math.floor(sr / fmax), tmax = Math.min(Math.floor(sr / fmin), (x.length >> 1) - 1);
  const W = x.length - tmax;
  const d = new Float32Array(tmax + 2);
  let run = 0, best = -1, bestVal = 1;
  for (let t = 1; t <= tmax + 1; t++) {
    let s = 0;
    for (let i = 0; i < W; i++) { const v = x[i] - x[i + t]; s += v * v; }
    run += s;
    d[t] = run > 0 ? s * t / run : 1;          // cumulative mean normalised difference
  }
  for (let t = tmin; t <= tmax; t++) {
    if (d[t] < thresh) { while (t + 1 <= tmax && d[t + 1] < d[t]) t++; best = t; bestVal = d[t]; break; }
    if (d[t] < bestVal) { bestVal = d[t]; best = t; }
  }
  if (best < 0 || bestVal > 0.35) return { f0: 0, conf: 0 };
  const a = d[best - 1], b = d[best], c = d[best + 1];          // parabolic interpolation
  const den = a - 2 * b + c, shift = den ? clamp(0.5 * (a - c) / den, -0.5, 0.5) : 0;
  return { f0: sr / (best + shift), conf: 1 - bestVal };
}

function fftMag(re) {           // in-place radix-2 on a copy; returns magnitude spectrum (n/2)
  const n = re.length, im = new Float32Array(n), r = Float32Array.from(re);
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit;
    if (i < j) { const t = r[i]; r[i] = r[j]; r[j] = t; }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = -2 * Math.PI / len, wr = Math.cos(ang), wi = Math.sin(ang);
    for (let i = 0; i < n; i += len) {
      let cr = 1, ci = 0;
      for (let k = 0; k < len / 2; k++) {
        const a = i + k, b = a + len / 2;
        const tr = r[b] * cr - im[b] * ci, ti = r[b] * ci + im[b] * cr;
        r[b] = r[a] - tr; im[b] = im[a] - ti; r[a] += tr; im[a] += ti;
        const ncr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = ncr;
      }
    }
  }
  const m = new Float32Array(n / 2);
  for (let i = 0; i < n / 2; i++) m[i] = Math.hypot(r[i], im[i]);
  return m;
}

const HANN = (() => { const w = new Float32Array(512); for (let i = 0; i < 512; i++) w[i] = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / 511); return w; })();
const BANDS = (() => {            // 12 mel-ish bands 100..6000 Hz on a 512-pt FFT at 16 kHz
  const edges = []; const mel = (f) => 2595 * Math.log10(1 + f / 700), imel = (m) => 700 * (10 ** (m / 2595) - 1);
  for (let i = 0; i <= 12; i++) edges.push(Math.round(imel(mel(100) + (mel(6000) - mel(100)) * i / 12) / (SR / 512)));
  return edges;
})();

function frameFeatures(x) {
  let e = 0, zc = 0;
  for (let i = 0; i < x.length; i++) { e += x[i] * x[i]; if (i && (x[i] >= 0) !== (x[i - 1] >= 0)) zc++; }
  return { rms: Math.sqrt(e / x.length), zcr: zc / x.length };
}

function spectral(x) {
  const buf = new Float32Array(512);
  const off = Math.max(0, (x.length - 512) >> 1);
  for (let i = 0; i < 512; i++) buf[i] = (x[off + i] || 0) * HANN[i];
  const m = fftMag(buf);
  let num = 0, den = 0;
  for (let i = 1; i < m.length; i++) { num += i * m[i]; den += m[i]; }
  const centroid = den > 0 ? num / den * SR / 512 : 0;
  const bands = [];
  for (let b = 0; b < 12; b++) { let s = 0; for (let i = BANDS[b]; i < Math.max(BANDS[b + 1], BANDS[b] + 1); i++) s += m[i] * m[i]; bands.push(Math.log10(s + 1e-9)); }
  const bm = mean(bands);
  return { centroid, bands: bands.map(v => v - bm) };     // level-independent envelope
}

// ----------------------------------------------------------------- worklet (capture -> main thread, 48k chunks)
const WORKLET = `class SeroTap extends AudioWorkletProcessor {
  constructor(){ super(); this.buf = new Float32Array(2048); this.n = 0; }
  process(inputs){ const ch = inputs[0] && inputs[0][0]; if (ch) { for (let i = 0; i < ch.length; i++) { this.buf[this.n++] = ch[i];
    if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; } } } return true; } }
registerProcessor('sero-tap', SeroTap);`;

class Voice {
  constructor() {
    this.settings = SETTINGS;
    this.handlers = {};
    this.status = { yamnet: { state: 'off' }, capture: { state: 'off' } };
    this.events = []; this.eventsT = 0;
    this.speaking = 'none'; this.speakingT = 0;
    this.user = null; this.userT = 0; this.other = null; this.otherT = 0;
    this.frames = [];                 // recent analysed frames {t, rms, zcr, f0, conf, centroid, bands, voiced}
    this.noise = 0.003;
    this.profile = this._load(LS_PROFILE);
    this.baseline = this._load(LS_BASE) || { n: 0, m: {}, s: {} };
    this._raw = new Float32Array(0); this._rawSR = 48000;
    this._ring = []; this._ringLen = 0;   // last ~1.1 s at the context rate for YAMNet
    this._ds = { acc: 0, n: 0, carry: 0 };
    this._an = new Float32Array(0);     // 16 kHz analysis buffer
    this._enroll = null;
    this.yamRuns = 0;
  }

  on(ev, cb) { (this.handlers[ev] = this.handlers[ev] || []).push(cb); return () => this.off(ev, cb); }
  off(ev, cb) { this.handlers[ev] = (this.handlers[ev] || []).filter(f => f !== cb); }
  emit(ev, d) { for (const f of (this.handlers[ev] || []).slice()) { try { f(d); } catch (e) { console.error('[voice] handler', ev, e); } } }
  _load(k) { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } }
  _save(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* ignore */ } }
  _ctx() { try { return (this.opts.getContext && this.opts.getContext()) || {}; } catch (e) { return {}; } }
  otherVoiceOn() {
    const place = String((this._ctx() || {}).place || '').toLowerCase();
    const blocked = !!place && (SETTINGS.blockedPlaces || []).some(w => w && place.includes(String(w).toLowerCase()));
    return !!(SETTINGS.socialCues && SETTINGS.otherVoice) && !blocked;
  }
  setSetting(k, v) {
    if (window.SeroPerception && window.SeroPerception.setSetting) return window.SeroPerception.setSetting(k, v);
    SETTINGS[k] = v; if (k === 'socialCues' && !v) { SETTINGS.otherVoice = false; SETTINGS.faceExpr = false; }
    this._save(LS_SETTINGS, SETTINGS);
  }

  async init(stream, opts = {}) {
    this.opts = opts || {};
    this.stream = stream;
    const AC = window.AudioContext || window.webkitAudioContext;
    this.ac = opts.audioContext || new AC();
    this._rawSR = this.ac.sampleRate;
    if (this.ac.state === 'suspended') { try { await this.ac.resume(); } catch (e) { /* needs a gesture */ } }
    const src = this.ac.createMediaStreamSource(stream);
    try {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }));
      await this.ac.audioWorklet.addModule(url);
      this.node = new AudioWorkletNode(this.ac, 'sero-tap');
      this.node.port.onmessage = (e) => this._push(e.data);
    } catch (e) {          // fallback
      this.node = this.ac.createScriptProcessor(2048, 1, 1);
      this.node.onaudioprocess = (ev) => this._push(ev.inputBuffer.getChannelData(0).slice(0));
    }
    const mute = this.ac.createGain(); mute.gain.value = 0;
    src.connect(this.node); this.node.connect(mute); mute.connect(this.ac.destination);
    this.src = src; this.status.capture = { state: 'ready', sampleRate: this._rawSR };
    if (opts.yamnet !== false) await this._loadYamnet();
    this._timer = setInterval(() => this._everySecond(), 1000);
    this.emit('ready', this.getStatus());
    return this.getStatus();
  }

  getStatus() { return JSON.parse(JSON.stringify(Object.assign({}, this.status, { enrolled: !!this.profile, baseline_n: this.baseline.n }))); }

  async _loadYamnet() {
    const t0 = performance.now();
    this.status.yamnet = { state: 'loading' };
    try {
      const A = await import(AUDIO_BUNDLE);
      const fs = await A.FilesetResolver.forAudioTasks(AUDIO_WASM);
      this.yamnet = await A.AudioClassifier.createFromOptions(fs, { baseOptions: { modelAssetPath: YAMNET }, maxResults: 6, scoreThreshold: 0.05 });
      this.status.yamnet = { state: 'ready', ms: Math.round(performance.now() - t0), runs: 0 };
    } catch (e) {
      this.status.yamnet = { state: 'error', error: String(e && e.message || e) };
      this.emit('error', { task: 'yamnet', error: String(e && e.message || e) });
    }
  }

  stop() {
    clearInterval(this._timer);
    try { this.src && this.src.disconnect(); this.node && this.node.disconnect(); } catch (e) {}
    this.status.capture = { state: 'off' };
  }

  // ---- capture: keep ~1.05 s raw for YAMNet, decimate to 16 kHz for prosody
  _push(chunk) {
    this._ring.push(chunk); this._ringLen += chunk.length;
    const keep = Math.round(this._rawSR * 1.05);
    while (this._ringLen - this._ring[0].length >= keep) { this._ringLen -= this._ring.shift().length; }
    // decimate (box filter + pick) to SR
    const ratio = this._rawSR / SR, out = [];
    let { acc, n, carry } = this._ds;
    for (let i = 0; i < chunk.length; i++) {
      acc += chunk[i]; n++; carry += 1;
      if (carry >= ratio) { out.push(acc / n); acc = 0; n = 0; carry -= ratio; }
    }
    this._ds = { acc, n, carry };
    const a = new Float32Array(this._an.length + out.length); a.set(this._an); a.set(out, this._an.length); this._an = a;
    while (this._an.length >= FRAME) { this._frame(this._an.subarray(0, FRAME)); this._an = this._an.slice(HOP); }
  }

  _frame(x) {
    const t = performance.now();
    const { rms, zcr } = frameFeatures(x);
    if (rms < this.noise * 2) this.noise = this.noise * 0.95 + rms * 0.05; else this.noise = this.noise * 0.999 + rms * 0.001;
    this.noise = clamp(this.noise, 0.0005, 0.05);
    const loud = rms > Math.max(this.noise * 3, 0.004);
    let f0 = 0, conf = 0, sp = null;
    if (loud && zcr < 0.35) { const p = yinPitch(x); f0 = p.f0; conf = p.conf; }
    const voiced = f0 > 0 && conf > 0.6;
    if (voiced) sp = spectral(x);
    const fr = { t, rms, zcr, f0, conf, voiced, loud, centroid: sp ? sp.centroid : 0, bands: sp ? sp.bands : null };
    this.frames.push(fr);
    while (this.frames.length && t - this.frames[0].t > WIN_S * 1000 + 200) this.frames.shift();
    if (this._enroll && voiced) this._enroll.frames.push({ f0, centroid: fr.centroid, bands: fr.bands, rms });
    if (!this._fc) this._fc = 0;
    if (++this._fc % 25 === 0) this._analyse();     // every 0.5 s
  }

  // ---- prosody over the last window
  _features(frames) {
    const v = frames.filter(f => f.voiced);
    if (v.length < 8) return null;
    const f0s = v.map(f => f.f0), st = f0s.map(semis);
    const per = f0s.map(f => 1 / f);
    let jit = 0; for (let i = 1; i < per.length; i++) jit += Math.abs(per[i] - per[i - 1]); jit = jit / Math.max(per.length - 1, 1) / mean(per);
    const amps = v.map(f => f.rms);
    let shim = 0; for (let i = 1; i < amps.length; i++) shim += Math.abs(amps[i] - amps[i - 1]); shim = shim / Math.max(amps.length - 1, 1) / (mean(amps) || 1);
    const db = frames.filter(f => f.loud).map(f => 20 * Math.log10(f.rms + 1e-9));
    // syllable nuclei: local maxima of the smoothed voiced-energy envelope, >= 2 dB prominence, >= 100 ms apart
    const env = frames.map(f => f.voiced ? 20 * Math.log10(f.rms + 1e-9) : -100);
    const sm = env.map((_, i) => mean(env.slice(Math.max(0, i - 2), i + 3)));
    let peaks = 0, lastPk = -99;
    for (let i = 1; i < sm.length - 1; i++) {
      if (sm[i] > sm[i - 1] && sm[i] >= sm[i + 1] && sm[i] > -80) {
        const lo = Math.min(...sm.slice(Math.max(0, i - 6), i + 7));
        if (sm[i] - lo >= 2 && i - lastPk >= 5) { peaks++; lastPk = i; }
      }
    }
    const first = frames.findIndex(f => f.loud), last = frames.length - 1 - frames.slice().reverse().findIndex(f => f.loud);
    const span = first >= 0 ? frames.slice(first, last + 1) : [];
    const pauses = span.filter(f => !f.loud).length / Math.max(span.length, 1);
    const voicedS = v.length * HOP / SR;
    const spanS = Math.max(span.length * HOP / SR, 0.3);
    return { f0: mean(f0s), f0sd: std(st), db: mean(db), dbsd: std(db), rate: peaks / spanS, jitter: jit, shimmer: shim,
             pause: pauses, centroid: mean(v.map(f => f.centroid)), voicedS,
             bands: v[0].bands ? v[0].bands.map((_, k) => mean(v.filter(f => f.bands).map(f => f.bands[k]))) : null };
  }

  _isUser(ft) {
    const p = this.profile;
    if (!p) return { who: 'user', conf: 0.4 };            // not enrolled: the close-talk mic is most likely the user
    const zf = Math.abs(semis(ft.f0) - p.f0_st) / Math.max(p.f0_st_sd, 1.5);
    const zc = Math.abs(ft.centroid - p.centroid) / Math.max(p.centroid_sd, 150);
    let bd = 0; if (ft.bands && p.bands) { for (let k = 0; k < 12; k++) bd += (ft.bands[k] - p.bands[k]) ** 2; bd = Math.sqrt(bd / 12) / 0.25; }
    const score = zf * 0.5 + zc * 0.25 + bd * 0.25;
    return { who: score < 1.6 ? 'user' : 'other', conf: r2(clamp(Math.abs(score - 1.6) / 1.6, 0.1, 0.95)), score: r2(score) };
  }

  _z(name, val, def) {       // per-user baseline normalisation (population prior until learned)
    const b = this.baseline, n = b.n || 0;
    const m = n >= 10 ? b.m[name] : def[0], s = n >= 10 ? Math.max(b.s[name] || def[1], def[1] * 0.3) : def[1];
    return (val - m) / (s || 1);
  }

  _learn(ft) {
    const b = this.baseline, k = Math.min(b.n || 0, 199) + 1;
    for (const [name, val] of Object.entries({ f0st: semis(ft.f0), f0sd: ft.f0sd, db: ft.db, rate: ft.rate, jitter: ft.jitter, pause: ft.pause })) {
      const m0 = b.m[name] === undefined ? val : b.m[name];
      const m1 = m0 + (val - m0) / k;
      const v0 = (b.s[name] || 0) ** 2;
      b.m[name] = m1; b.s[name] = Math.sqrt(v0 + ((val - m0) * (val - m1) - v0) / k);
    }
    b.n = (b.n || 0) + 1;
    if (b.n % 10 === 0) this._save(LS_BASE, b);
  }

  _emotion(ft, useBaseline) {
    const P = { f0st: [semis(160), 4], f0sd: [2.5, 1.2], db: [-28, 6], rate: [4, 1.5], jitter: [0.02, 0.012], pause: [0.25, 0.15] };
    const z = useBaseline ? (n, v) => this._z(n, v, P[n]) : (n, v) => (v - P[n][0]) / P[n][1];
    const zE = z('db', ft.db), zF = z('f0st', semis(ft.f0)), zV = z('f0sd', ft.f0sd), zR = z('rate', ft.rate),
          zJ = z('jitter', ft.jitter), zP = z('pause', ft.pause);
    const arousal = sigmoid(0.9 * zE + 0.6 * zF + 0.45 * zV + 0.45 * zR - 0.35 * zP);
    let valence = Math.tanh(0.45 * zV + 0.25 * zF - 0.35 * zJ - 0.3 * zP + 0.15 * zR - 0.25 * Math.max(zE - 1.5, 0) * Math.max(zJ, 0));
    let label;
    if (arousal >= 0.62) label = valence > 0.15 ? 'happy' : valence < -0.35 && zE > 1 ? 'angry' : 'tense';
    else if (arousal <= 0.38) label = valence < -0.2 ? 'sad' : (zR < -0.6 || zP > 0.8) ? 'tired' : 'calm';
    else label = valence > 0.35 ? 'happy' : valence < -0.4 ? 'sad' : 'calm';
    const conf = clamp(0.25 + Math.min(ft.voicedS, 2) * 0.2 + (useBaseline && this.baseline.n >= 10 ? 0.15 : 0), 0, 0.8);
    return { arousal: r2(arousal), valence: r2(valence), label, confidence: r2(conf) };
  }

  _analyse() {
    const t = performance.now();
    const recent = this.frames.filter(f => t - f.t < 700);
    const speechNow = recent.filter(f => f.voiced).length >= 6;
    if (!speechNow) {
      if (t - this.speakingT > 1200 && this.speaking !== 'none') { this.speaking = 'none'; this.emit('speaking', 'none'); }
      return;
    }
    const ft = this._features(this.frames);
    if (!ft) return;
    const g = this._isUser(ft);
    const who = g.who;
    if (who !== this.speaking) this.emit('speaking', who);
    this.speaking = who; this.speakingT = t;
    this.lastFeatures = Object.assign({ who, gate: g }, ft, { bands: undefined });
    if (who === 'user') {
      const e = this._emotion(ft, true);
      this.user = e; this.userT = t;
      if (!this._enroll) this._learn(ft);
      this.emit('voice', { who: 'user', ...e });
    } else if (this.otherVoiceOn()) {
      const e = this._emotion(ft, false);
      this.other = e; this.otherT = t;
      this.emit('voice', { who: 'other', ...e });
    } else { this.other = null; }
  }

  // ---- YAMNet every second
  _everySecond() {
    if (!this.yamnet || !this._ringLen) return;
    const a = new Float32Array(this._ringLen); let o = 0;
    for (const c of this._ring) { a.set(c, o); o += c.length; }
    try {
      const t0 = performance.now();
      const res = this.yamnet.classify(a, this._rawSR);
      this.status.yamnet.runs = (this.status.yamnet.runs || 0) + 1; this.status.yamnet.last_ms = Math.round(performance.now() - t0);
      this.yamRuns++;
      this.events = this._aggregate(res); this.eventsT = performance.now();
      this.emit('sound', this.events);
      for (const e of this.events) {
        const k = SAFETY_SOUNDS.find(([, rx]) => rx.test(e.label));
        if (k && e.score >= 0.3) this.emit('event', { label: e.label, score: e.score, kind: k[0] });
      }
    } catch (e) {
      this.status.yamnet.lastError = String(e && e.message || e);
    }
  }

  _aggregate(results) {
    const best = {};
    for (const r of results || []) for (const c of (((r.classifications || [])[0] || {}).categories || [])) {
      const n = c.categoryName || c.displayName; if (!n) continue;
      best[n] = Math.max(best[n] || 0, c.score);
    }
    return Object.entries(best).map(([label, score]) => ({ label, score: r2(score) })).filter(e => e.score >= 0.1)
      .sort((a, b) => b.score - a.score).slice(0, 5);
  }

  // classify an arbitrary buffer (debug / tests)
  classifyBuffer(samples, sampleRate) { return this.yamnet ? this._aggregate(this.yamnet.classify(samples, sampleRate)) : []; }

  // ---- enrolment: the user talks for `seconds`; stores only summary statistics (no audio)
  enrollUser(seconds = 8) {
    if (this._enroll) return Promise.reject(new Error('enrolment already running'));
    return new Promise((resolve, reject) => {
      this._enroll = { frames: [] };
      this.emit('enroll', { state: 'listening', seconds });
      setTimeout(() => {
        const fr = this._enroll.frames; this._enroll = null;
        if (fr.length < 30) { this.emit('enroll', { state: 'failed' }); return reject(new Error('not enough voiced speech (' + fr.length + ' frames), please talk a bit longer')); }
        const st = fr.map(f => semis(f.f0)), cs = fr.map(f => f.centroid), bs = fr.filter(f => f.bands);
        this.profile = { f0_st: median(st), f0_st_sd: std(st), f0_hz: r2(100 * 2 ** (median(st) / 12)), centroid: mean(cs), centroid_sd: std(cs),
                         bands: bs[0].bands.map((_, k) => mean(bs.map(f => f.bands[k]))), frames: fr.length, t: Date.now() };
        this._save(LS_PROFILE, this.profile);
        this.emit('enroll', { state: 'done', f0_hz: this.profile.f0_hz });
        resolve({ ok: true, voiced_frames: fr.length, f0_hz: this.profile.f0_hz, centroid: Math.round(this.profile.centroid) });
      }, seconds * 1000);
    });
  }
  forgetVoice() { this.profile = null; this.baseline = { n: 0, m: {}, s: {} }; try { localStorage.removeItem(LS_PROFILE); localStorage.removeItem(LS_BASE); } catch (e) {} }

  // ---- the `audio` block (DESIGN.md section 9)
  snapshot() {
    const t = performance.now();
    const out = {
      events: t - this.eventsT < 2500 ? this.events : [],
      user_voice: this.user && t - this.userT < 6000 ? { arousal: this.user.arousal, valence: this.user.valence, label: this.user.label, confidence: this.user.confidence } : null,
      speaking: t - this.speakingT < 1500 ? this.speaking : 'none',
      enrolled: !!this.profile,
    };
    const ov = this.otherVoiceOn();
    out.other_voice_opt_in = ov;
    if (ov && this.other && t - this.otherT < 6000) out.other_voice = { arousal: this.other.arousal, valence: this.other.valence, label: this.other.label };
    return out;
  }

  debug() { return { status: this.getStatus(), features: this.lastFeatures || null, noise: this.noise, user: this.user, other: this.otherVoiceOn() ? this.other : null }; }
}

const SeroVoice = window.SeroVoice || new Voice();
window.SeroVoice = SeroVoice;
export default SeroVoice;
