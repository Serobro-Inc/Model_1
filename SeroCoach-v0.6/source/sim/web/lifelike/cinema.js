// Sero Coach - cinematic mentor (used by ../lifelike.js). Pre-rendered Unreal Engine clips of a MetaHuman mentor (strand hair,
// cloth, lip-synced phrases; tools/heroforge/metahuman/mh_clips.py) play as transparent video exactly where the 3D mentor stands,
// and the 3D body is hidden underneath while a clip shows. The 3D mentor still runs (audio, gestures, close-up camera), so the
// overlay simply follows its projected feet / height; anything without a clip (walking, stunts, a coach on stage) shows the 3D
// mentor again.
//   <avatarBase>clips/<avatar>/clips.json : { name: {kind: idle|emotion|talk|phrase|exercise|gesture, loop, seconds, text, topZ, bottomZ, res} }
//   exercise / gesture clips are named ex_<library motion id> and replace that motion (lifelike.js perform()).
//   <name>.webm (VP9 + alpha; Chrome / Android WebView) or <name>.mp4 (no alpha) next to it.
// Glasses (stage.opts.clipFormat 'mp4'): the 720x1280 H.264 on black (hardware decode on the INMO Air3) drawn with screen
// blending, so its black background adds nothing: on the waveguide black is see-through anyway.
// topZ / bottomZ (cm above the floor, Unreal units = real cm) give each clip frame's world extent at the mentor; the overlay is
// scaled by the projected size of a real centimetre at the mentor's depth, so every mentor (160-186 cm) shows at true size.
const FADE_S = 0.35;
const norm = s => String(s || '').toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();
const canWebmAlpha = (() => { try { return !!document.createElement('video').canPlayType('video/webm; codecs="vp9"'); } catch (e) { return false; } })();

export class Cinema {
  constructor(stage, enabled) {
    this.stage = stage; this.enabled = !!enabled;   // 2026-12-04: off by default (stale clips); the live 3D mentor lip-syncs from word timings
    this.idx = null; this.base = null; this.avatar = null;
    this.showing = 0; this.want = null; this.loop = null; this._seq = 0; this.liveTalk = false;
    try { this.sync3d = JSON.parse(localStorage.getItem('sero.lifelike.lipsync3d') ?? 'false'); } catch (e) { this.sync3d = false; }
    this.mp4 = (stage.opts && stage.opts.clipFormat) === 'mp4' || !canWebmAlpha;
    this.box = document.createElement('div'); this.box.className = 'sero-cinema';
    Object.assign(this.box.style, { position: 'absolute', left: '0', top: '0', pointerEvents: 'none', opacity: '0', willChange: 'transform,opacity' });
    this.vids = [0, 1].map(() => {
      const v = document.createElement('video'); v.playsInline = true; v.muted = true; v.preload = 'auto'; v.crossOrigin = 'anonymous';
      Object.assign(v.style, { position: 'absolute', inset: '0', width: '100%', height: '100%', opacity: '0', transition: `opacity ${FADE_S}s linear` });
      if (this.mp4) v.style.mixBlendMode = 'screen';
      this.box.appendChild(v); return v;
    });
    this.front = 0;
    // live mouth (2026-12-04): MuseTalk patches for the frame on screen (sim/lipsync.py), drawn over the talk clip
    this.cv = document.createElement('canvas');
    Object.assign(this.cv.style, { position: 'absolute', inset: '0', width: '100%', height: '100%', pointerEvents: 'none' });
    if (this.mp4) this.cv.style.mixBlendMode = 'screen';
    this.cx = this.cv.getContext('2d'); this.box.appendChild(this.cv);
    stage.el.appendChild(this.box);
  }
  // (re)load the clip index for the main mentor's avatar; no index = cinema stays off for this mentor
  async setAvatar(avatarId, base) {
    if (avatarId === this.avatar) return !!this.idx;
    this.avatar = avatarId; this.idx = null; this.loop = null; this._hide();
    if (!avatarId) return false;
    const url = `${base}clips/${avatarId.replace(/^mh_/, '')}/`;
    try {
      const r = await fetch(url + 'clips.json', { cache: 'no-cache' }); if (!r.ok) return false;
      const idx = await r.json(); if (this.avatar !== avatarId) return false;
      // a phrase clip carries the voice it was recorded with; after a voice change it is spoken live (TTS + talk loop) until re-recorded
      let cur = null; try { const vj = await (await fetch('./api/voices', { cache: 'no-cache' })).json(); const c = (vj.coaches || {})[avatarId.replace(/^mh_/, '')]; cur = c && c.voice; } catch (e) { /* offline: trust the clips */ cur = undefined; }
      this.idx = idx; this.base = url; this.phrases = Object.entries(idx).filter(([, c]) => c.kind === 'phrase' && (cur === undefined || (cur && c.voice === cur))).map(([k, c]) => [k, norm(c.text)]);
      if (this.enabled) this.playLoop('idle');
      return true;
    } catch (e) { return false; }
  }
  get active() { return this.enabled && !!this.idx && !!this.loop; }
  setEnabled(on) { on = !!on; this.enabled = on; if (!on) { this.demo = null; this.lip = null; clearInterval(this._lipI); clearTimeout(this._idleT); clearTimeout(this._forT); this._seq++; this._hide(); } else if (this.idx) this.playLoop('idle'); }
  has(name) { return !!(this.idx && this.idx[name]); }
  // a pre-recorded phrase whose text matches what the mentor is about to say (punctuation / case ignored)
  // The app speaks sentence by sentence: the first sentence of a phrase starts its clip (which speaks the whole phrase), the
  // following sentences of that phrase return 'skip'.
  phraseFor(text) {
    const t = norm(text); if (!this.enabled || !t || !this.phrases) return null;
    if (this.rest && this.rest.startsWith(t)) { this.rest = this.rest.slice(t.length).trim(); return 'skip'; }
    this.rest = '';
    const hit = this.phrases.find(([, p]) => p === t || p.startsWith(t + ' '));
    if (!hit) return null;
    this.rest = hit[1].slice(t.length).trim(); return hit[0];
  }
  // the clip actually shown for a logical loop name: in the settled close-up its head-and-shoulders version (close_<name>)
  _eff(name) { if (name === 'talk' && this.talkClip && this.has(this.talkClip)) return this.talkClip;   // the sentence's emotion face
    if (name === 'idle' && this.moodClip && this.closeMode && this.has(this.moodClip)) return this.moodClip;   // reacting to the user's news
    return this.closeMode && this.has('close_' + name) ? 'close_' + name : name; }
  _baseTalk() { return this.closeMode && this.has('close_talk') ? 'close_talk' : 'talk'; }
  // patches made for the plain talk clip of this framing, or (close-up) for one of its emotion faces
  _lipsFit(clip) { const b = this._baseTalk(); return clip === b || (b === 'close_talk' && /^close_(happy|sad|surprise)$/.test(clip) && this.has(clip)); }
  _src(name) { return this.base + this._eff(name) + (this.mp4 ? '.mp4' : '.webm'); }
  _hide() { this.vids.forEach(v => { try { v.pause(); } catch (e) { /* ignore */ } v.style.opacity = '0'; }); this.loop = null; }
  // show clip `name` on the back video, crossfade when it can play; resolves when a one-shot clip ends (or is replaced)
  _play(name, { loop = false, audio = false, at = 0 } = {}) {
    if (!this.enabled) return Promise.resolve('disabled');
    const seq = ++this._seq, back = 1 - this.front, v = this.vids[back], cur = this.vids[this.front];
    if (this._heldV === v) this._heldV = null;
    return new Promise(resolve => {
      const done = (why) => { v.onended = null; resolve(why); };
      v.loop = loop; v.muted = !audio; v.playbackRate = 1; v.src = this._src(name); v.currentTime = at || 0;
      v.oncanplay = () => {
        v.oncanplay = null; if (seq !== this._seq) return done('replaced');
        v.play().then(() => {
          if (seq !== this._seq) { v.pause(); return done('replaced'); }
          v.style.opacity = '1'; cur.style.opacity = '0'; this.front = back; this._clearMouth(); this.cur = this._eff(name);   // framing of what is on screen
          setTimeout(() => { if (this.vids[this.front] !== cur) { try { cur.pause(); } catch (e) { /* ignore */ } } }, FADE_S * 1000 + 50);
          if (loop) done('looping'); else v.onended = () => done('ended');
        }).catch(() => done('blocked'));
      };
      v.onerror = () => done('error');
    });
  }
  // an exercise / gesture demo in progress: the talk / idle loops wait for it. The spoken "On it!" that follows every request
  // used to swap the demo for the talk loop within a second, so asked-for moves seemed to be skipped (2026-11-25).
  get demoOn() { return !!this.demo && performance.now() < this.demoUntil; }
  _endDemo(name) {
    if (this.demo !== name) return;
    const next = this.after || 'idle'; this.demo = null; this.after = null; this.loop = null; this.playLoop(next);
  }
  playLoop(name) {
    if (!this.enabled) return;
    if (this.demoOn && name !== this.demo) { this.after = name; return; }
    if (!this.has(name)) name = 'idle'; if (!this.has(name)) return;
    if (this.loop === name && this.vids[this.front].src) return;
    this.loop = name; this._play(name, { loop: true });
  }
  // one-shot clip (a phrase with its own voice, a gesture), then back to the current loop
  async playOnce(name, audio) {
    if (!this.enabled || !this.has(name) || this.demoOn) return 'missing';   // a demo is showing: the caller speaks live instead
    const back = this.loop || 'idle', why = await this._play(name, { loop: false, audio: !!audio });
    if (why === 'ended') { this.loop = null; this.playLoop(back); }
    return why;
  }
  // an exercise / gesture demo: loops repeat for `secs`, one-shots play once; then back to idle
  playFor(name, secs) {
    const c = this.enabled && this.idx && this.idx[name]; if (!c) return;
    clearTimeout(this._forT);
    const len = c.loop ? secs : c.seconds;
    this.demo = null; this.after = null;
    if (c.loop) { this.loop = null; this.playLoop(name); }
    else { this.loop = name; this._play(name, { loop: false }).then(why => { if (why === 'ended') this._endDemo(name); }); }
    this.demo = name; this.demoUntil = performance.now() + len * 1000 + 400;
    this._forT = setTimeout(() => this._endDemo(name), len * 1000 + 450);   // safety net (a one-shot normally ends itself first)
  }
  // ---- live lip-sync on the film clip. The talk loop's mouth (clips.json talk.mouth: inner-lip gap per frame, tools mh_lipenv.py)
  // is matched to the live voice's loudness with dynamic time warping (rate 0 / 1 / 2 steps), then the video is steered along that
  // path with playbackRate (pausing on the voice's pauses), so the lips open on syllables and close on silences. Before this the
  // loop just ran at its own pace: the mouth moved through pauses and rested while words were spoken.
  // which clip the next sentence's mouth patches are made for (the talk clip in the current framing), or null
  // reaction face (app.js setMood): 'sad' | 'happy' | null -> the listening loop shows close_<mood> in the close-up
  setMood(m) { const clip = m ? 'close_' + m : null; if (clip === this.moodClip) return; this.moodClip = clip;
    if (this.loop === 'idle' && this.enabled && this.idx) { this.loop = null; this.playLoop('idle'); } }
  lipsTarget() { return this.active && this.avatar && !this.demoOn ? { mentor: this.avatar.replace(/^mh_/, ''), clip: this._baseTalk() } : null; }
  // decode a sentence's patches (from /api/tts "lips"); used by the next lipBegin when they fit the clip on screen
  async lipPrepare(lips) {
    this.patchNext = null;
    if (!lips || !Array.isArray(lips.frames) || !lips.frames.length || !this.enabled || !this.idx) return false;
    if (!this._lipsFit(lips.clip) || ('mh_' + lips.mentor) !== this.avatar) return false;   // framing / mentor changed since
    try {
      const frames = await Promise.all(lips.frames.map(async f => {
        const bin = atob(f[4]), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
        return { x: f[0], y: f[1], w: f[2], h: f[3], bmp: await createImageBitmap(new Blob([u], { type: 'image/webp' })) };
      }));
      this.patchNext = { fps: lips.fps, start: lips.start, n: lips.n, w: lips.w, h: lips.h, clip: lips.clip, frames,
        step: lips.step || 1, count: lips.count || frames.length * (lips.step || 1) };   // a patch per `step` clip frames (15 fps mouth)
      return true;
    } catch (e) { return false; }
  }
  _clearMouth() { if (this.cx && this._drawn) { this.cx.clearRect(0, 0, this.cv.width, this.cv.height); this._drawn = false; } }
  // paint the patch for the frame the video is showing (requestVideoFrameCallback: exact frame), so head and mouth always match
  _mouthLoop(v) {
    const P = this.lip && this.lip.patch; if (!P || !v.requestVideoFrameCallback) return;
    const cb = (now, md) => {
      const L = this.lip; if (!L || L.patch !== P || this.vids[this.front] !== v) return;
      const fi = Math.round(md.mediaTime * P.fps) % P.n, k = (fi - P.start + P.n) % P.n, f = k < P.count ? P.frames[Math.floor(k / P.step)] : null;
      if (f) { this.cx.clearRect(0, 0, this.cv.width, this.cv.height); this.cx.drawImage(f.bmp, f.x, f.y); this._drawn = true; }
      else this._clearMouth();
      v.requestVideoFrameCallback(cb);
    };
    v.requestVideoFrameCallback(cb);
  }
  _track() { const c = this.idx && (this.idx[this._eff('talk')] || this.idx.talk); return c && c.mouth && c.mouth.v && c.mouth.v.length > 30 ? c.mouth : null; }
  lipBegin(buf) {
    clearTimeout(this._idleT); this.lip = null;
    const Q = this.patchNext; this.patchNext = null;
    if (Q && !this.demoOn && this._lipsFit(Q.clip)) {
      const was = this._eff('talk'); this.talkClip = Q.clip === this._baseTalk() ? null : Q.clip;
      if (this.cv.width !== Q.w || this.cv.height !== Q.h) { this.cv.width = Q.w; this.cv.height = Q.h; }
      this.lip = { patch: Q, t0: null, fps: Q.fps, dur: Q.n / Q.fps };
      const fv = this.vids[this.front];
      if (!(this.loop === 'talk' && fv.src && fv.readyState >= 2 && this.cur === Q.clip && was === Q.clip)) { this.loop = 'talk'; this._play('talk', { loop: true, at: Q.start / Q.fps }); }
      else { try { fv.pause(); fv.currentTime = Q.start / Q.fps; } catch (e) { /* ignore */ } }
      return;
    }
    if (this.talkClip) {   // no mouth for this sentence: never an emotion face with a frozen mouth, back to the plain talk clip
      this.talkClip = null; if (this.loop === 'talk') { this.loop = null; this.playLoop('talk'); }
    }
    const tr = this._track();
    if (!tr || this.demoOn || !buf) { this.playLoop('talk'); return; }
    const fps = tr.fps || 30, C = tr.v.map(x => x / 100), N = C.length, dur = N / fps;
    // live loudness per clip frame -> 0..1 (35 dB below the sentence's peak = closed)
    const ch = buf.getChannelData(0), sr = buf.sampleRate, hop = sr / fps, M = Math.max(1, Math.floor(ch.length / hop));
    const L = new Float32Array(M); let peak = -120;
    for (let i = 0; i < M; i++) { let s = 0; const a = Math.floor(i * hop), b = Math.min(ch.length, Math.floor((i + 1) * hop)); for (let k = a; k < b; k++) s += ch[k] * ch[k];
      L[i] = 10 * Math.log10(s / Math.max(1, b - a) + 1e-10); if (L[i] > peak) peak = L[i]; }
    for (let i = 0; i < M; i++) L[i] = Math.min(1, Math.max(0, (L[i] - (peak - 35)) / 30));
    for (let i = M - 1; i > 0; i--) L[i] = Math.max(L[i], 0.6 * L[i - 1]);   // lips close a little after the sound stops
    // start: on from where the talk loop is (no jump) when it already shows, else at the best-matching frame (crossfade covers it)
    const fv = this.vids[this.front], cont = this.loop === 'talk' && fv.src && fv.readyState >= 2;
    const W = Math.min(2 * M + 2, 4 * N), INF = 1e9, D = new Float32Array(M * W), B = new Int8Array(M * W);
    const starts = cont ? [Math.round(fv.currentTime * fps) % N] : Array.from({ length: 12 }, (_, k) => Math.floor(k * N / 12));
    let best = null;
    for (const j0 of starts) {
      D.fill(INF);
      for (let j = 0; j < W; j++) D[j] = j === 0 ? Math.abs(L[0] - C[j0 % N]) : INF;
      for (let i = 1; i < M; i++) for (let j = 0; j < W; j++) {
        const c = Math.abs(L[i] - C[(j0 + j) % N]) + (L[i] < 0.05 && C[(j0 + j) % N] > 0.25 ? 0.5 : 0);   // open lips in a silence: extra cost
        const r = (i - 1) * W; let v = D[r + j] + 0.05, bk = 0;                      // hold (pause)
        if (j >= 1 && D[r + j - 1] < v) { v = D[r + j - 1]; bk = 1; }                // normal speed
        if (j >= 2 && D[r + j - 2] + 0.04 < v) { v = D[r + j - 2] + 0.04; bk = 2; }  // double speed
        D[i * W + j] = v + c; B[i * W + j] = bk;
      }
      let jb = 0; for (let j = 1; j < W; j++) if (D[(M - 1) * W + j] < D[(M - 1) * W + jb]) jb = j;
      const cost = D[(M - 1) * W + jb] / M;
      if (!best || cost < best.cost) { const path = new Float32Array(M); let j = jb; for (let i = M - 1; i >= 0; i--) { path[i] = j; j -= i ? B[i * W + j] : 0; } best = { cost, j0, path }; }
    }
    const P = best.path, S = new Float32Array(M);   // clip seconds (unwrapped from j0) per live frame, lightly smoothed
    for (let i = 0; i < M; i++) { let s = 0, n = 0; for (let k = Math.max(0, i - 2); k <= Math.min(M - 1, i + 2); k++) { s += P[k]; n++; } S[i] = (best.j0 + s / n) / fps; }
    for (let i = 1; i < M; i++) S[i] = Math.max(S[i], S[i - 1]);
    this.lip = { S, fps, dur, t0: null, paused: false, L, C, j0: best.j0, path: P };   // L / C / path: kept for tests
    if (!cont) { this.loop = 'talk'; this._play('talk', { loop: true, at: S[0] % dur }); }
  }
  // steered from its own 40 ms timer: the render loop can drop to a few frames a second (busy glasses / software GL)
  lipGo(ctx) { if (!this.lip) return; this.lip.ctx = ctx; this.lip.t0 = ctx.currentTime;
    if (this.lip.patch) { const v = this.vids[this.front], P = this.lip.patch;
      if (this.loop === 'talk' && v.src) { try { if (Math.abs(v.currentTime - P.start / P.fps) > 0.07) v.currentTime = P.start / P.fps; v.playbackRate = 1; v.play().catch(() => {}); } catch (e) { /* ignore */ } }
      this._mouthLoop(v); } clearInterval(this._lipI); this._lipI = setInterval(() => this._lipTick(), 40); }
  // the sentence ended: hold the talk clip still (closed lips) briefly; the idle loop follows unless the next sentence starts
  lipEnd() {
    const v = this.vids[this.front], had = !!this.lip; this.lip = null; clearInterval(this._lipI); this._clearMouth();
    if (v) { v.playbackRate = 1; if (had) { this._heldV = v; try { v.pause(); } catch (e) { /* ignore */ } } }
    clearTimeout(this._idleT);
    this._idleT = setTimeout(() => { const f = this.vids[this.front]; if (f && f.paused && this.loop === 'talk') f.play().catch(() => {}); this.playLoop('idle'); }, had ? 650 : 0);
  }
  _lipTick() {
    const L = this.lip, v = this.vids[this.front]; if (!L || L.t0 == null || !v || this.loop !== 'talk' || v.readyState < 2) return;
    if (L.patch) {   // clip at 1x in step with the voice; the painted mouth always matches the frame shown, this keeps it on time
      const P = L.patch, el = L.ctx.currentTime - L.t0; if (el * P.fps > P.count + 2) return;
      const want = ((P.start / P.fps + el) % L.dur); let err = want - v.currentTime;
      if (err > L.dur / 2) err -= L.dur; else if (err < -L.dur / 2) err += L.dur;
      if (this._mouthV !== v) { this._mouthV = v; this._mouthLoop(v); }   // the talk clip crossfaded in after lipGo
      if (Math.abs(err) > 0.3) { v.currentTime = want; return; }
      if (v.paused) v.play().catch(() => {});
      const rate = Math.min(1.2, Math.max(0.85, 1 + err * 1.5)); if (Math.abs(v.playbackRate - rate) > 0.02) v.playbackRate = rate;
      return;
    }
    const i = (L.ctx.currentTime - L.t0) * L.fps, n = L.S.length; if (i >= n) return;
    const at = k => L.S[Math.min(n - 1, Math.max(0, Math.floor(k)))];
    const want = at(i) % L.dur; let err = want - v.currentTime;
    if (err > L.dur / 2) err -= L.dur; else if (err < -L.dur / 2) err += L.dur;
    if (Math.abs(err) > 0.4) { v.currentTime = want; return; }                       // fell far behind (a stalled decoder): jump
    const ahead = 6, slope = (at(i + ahead) - at(i)) / (ahead / L.fps), r = slope + err * 3;
    if (r < 0.12) { this._heldV = v; if (!v.paused) { v.pause(); } return; }
    if (v.paused && r > 0.3) v.play().catch(() => {});
    const rate = Math.min(2.5, Math.max(0.35, r)); if (Math.abs(v.playbackRate - rate) > 0.04) v.playbackRate = rate;
  }
  // a new answer / interruption: back to the current loop, but a running demo plays on (it ends by itself)
  stop() { this.lip = null; this.patchNext = null; clearInterval(this._lipI); this._clearMouth(); clearTimeout(this._idleT); const fv = this.vids[this.front]; if (fv) fv.playbackRate = 1;
    if (this.demoOn) return; clearTimeout(this._forT); this.demo = null; this._seq++; const back = this.loop || 'idle'; this.loop = null; this.playLoop(back); }
  cancelDemo() { if (!this.demo) return; const d = this.demo; this.demoUntil = 0; this._endDemo(d); }
  // per frame: place the overlay on the 3D mentor's projected spot and hide the 3D body while a clip shows
  // ---- live mentor (2026-12-06): the MetaHuman rendered live in Unreal (voice-driven face, mood, 80-degree stance), streamed with
  // Pixel Streaming 2 on a green backdrop that a WebGL shader keys out. While it plays, the pre-rendered clips stay hidden; if the
  // stream drops, the clips come back. The live frame covers LIVE_FRAME.bottomZ..topZ cm at the mentor (Unreal LiveCam framing).
  async setLive(on, ss) {
    if (!on) { this.liveOn = false; if (this.live && this.live.cv) this.live.cv.style.display = 'none'; return; }
    this.liveOn = true;
    if (this.live) { this.live.cv.style.display = ''; return; }
    const L = this.live = { ready: false, video: null };
    L.cv = document.createElement('canvas'); L.cv.className = 'sero-live';
    Object.assign(L.cv.style, { position: 'absolute', inset: '0', width: '100%', height: '100%', pointerEvents: 'none' });
    this.box.appendChild(L.cv);
    L.gl = L.cv.getContext('webgl', { premultipliedAlpha: false, alpha: true });
    const gl = L.gl, sh = (t, src) => { const o = gl.createShader(t); gl.shaderSource(o, src); gl.compileShader(o); return o; };
    const pr = gl.createProgram();
    gl.attachShader(pr, sh(gl.VERTEX_SHADER, 'attribute vec2 p; varying vec2 uv; void main(){ uv = vec2(p.x * .5 + .5, .5 - p.y * .5); gl_Position = vec4(p, 0., 1.); }'));
    gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, 'precision mediump float; varying vec2 uv; uniform sampler2D t; void main(){ vec4 c = texture2D(t, uv);' +
      // 2026-12-06: tighter (glasses: black is see-through, so a green fringe glows). Hair/skin have r >= g: untouched.
      ' float k = c.g - max(c.r, c.b); float a = 1. - smoothstep(.04, .18, k);' +           // green dominance -> transparent
      ' c.g = min(c.g, max(c.r, c.b));' +                                                    // despill the edges (hair)
      ' gl_FragColor = vec4(c.rgb, a); }'));
    gl.linkProgram(pr); gl.useProgram(pr);
    const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(pr, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    L.tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, L.tex);
    [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(k => gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    // the Pixel Streaming player lives in an off-screen holder; its <video> is drawn through the key shader
    const holder = document.createElement('div');
    Object.assign(holder.style, { position: 'fixed', left: '0', top: '0', width: '4px', height: '4px', opacity: '0.01', pointerEvents: 'none', overflow: 'hidden', zIndex: '-1' });
    document.body.appendChild(holder); L.holder = holder;
    // the player library restyles its parent / video to fill the page: keep them invisible (the keyed canvas is what shows)
    if (!document.getElementById('sero-live-hide')) { const css = document.createElement('style'); css.id = 'sero-live-hide';
      css.textContent = '.sero-live-holder, .sero-live-holder * { position: fixed !important; left: -10px !important; top: -10px !important; width: 4px !important; height: 4px !important; opacity: 0.01 !important; pointer-events: none !important; z-index: -1 !important; }';
      document.head.appendChild(css); }
    holder.className = 'sero-live-holder';
    try {
      const { Config, PixelStreaming } = await import('../vendor/ps/frontend.mjs');
      const cfg = new Config({ useUrlParams: false, initialSettings: { ss, AutoConnect: true, AutoPlayVideo: true, StartVideoMuted: true, WaitForStreamer: true,
        HoveringMouse: false, MatchViewportRes: false, KeyboardInput: false, MouseInput: false, TouchInput: false, GamepadInput: false } });
      L.ps = new PixelStreaming(cfg, { videoElementParent: holder });
      const draw = () => {
        if (!this.live) return;
        const v = L.video || holder.querySelector('video'); L.video = v;
        if (v && v.videoWidth && v.readyState >= 2) {
          if (L.cv.width !== v.videoWidth) { L.cv.width = v.videoWidth; L.cv.height = v.videoHeight; }
          gl.viewport(0, 0, L.cv.width, L.cv.height);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, v);
          gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
          L.ready = true; L.lastFrame = performance.now();
        }
        if (v && v.requestVideoFrameCallback) v.requestVideoFrameCallback(draw); else requestAnimationFrame(draw);
      };
      const wait = () => { const v = holder.querySelector('video'); if (v) { v.muted = true; v.play().catch(() => {}); draw(); } else setTimeout(wait, 300); };
      wait();
    } catch (e) { console.warn('live mentor unavailable', e); this.liveOn = false; }
  }
  setLiveFrame(meta) { if (meta && meta.topZ != null) this.liveFrame = meta; }
  // 2026-12-07: once the stream has shown, a stall (Unreal busy while a sentence's voice is made) keeps the last frame for up to 15 s
  // instead of swapping in the old pre-recorded clips (no lip-sync, turned sideways) - the user saw those mid-answer
  get liveShowing() { return !!(this.liveOn && this.live && this.live.ready && performance.now() - (this.live.lastFrame || 0) < (this._wasLive ? 15000 : 1500)); }
  _liveTick(dt) {
    const st = this.stage, m = st.main, F = this.liveFrame || Cinema.LIVE_FRAME;
    this.vids.forEach(v => { v.style.opacity = '0'; if (!v.paused) try { v.pause(); } catch (e) { /* ignore */ } }); this.loop = null; this._clearMouth();
    if (m && m.group) m.group.visible = !!m.stuntS;                   // only a stunt with 3D props shows the 3D body
    this.box.style.opacity = (m && m.stuntS ? 0 : st.fade).toFixed(3);
    if (!m || !m.loaded) return;
    const base = m.pos.clone(), cam = st.camera, dz = Math.max(0.2, Math.abs(base.z - cam.position.z));
    const yc = Math.min(F.topZ / 100, Math.max(F.bottomZ / 100, cam.position.y + Math.tan(cam.rotation.x) * dz)) + m.pos.y;
    const a = st.project(base.clone().setY(yc + 0.05)), b = st.project(base.clone().setY(yc - 0.05));
    const pxPerCm = Math.max(0.01, (b.y - a.y) / 10), yRow = (a.y + b.y) / 2, x = (a.x + b.x) / 2;
    const h = (F.topZ - F.bottomZ) * pxPerCm, w = h * F.res[0] / F.res[1], top = yRow - (F.topZ - (yc - m.pos.y) * 100) * pxPerCm;
    this.box.style.width = w.toFixed(1) + 'px'; this.box.style.height = h.toFixed(1) + 'px';
    this.box.style.transform = `translate(${(x - w / 2).toFixed(1)}px, ${top.toFixed(1)}px)`;
  }
  tick(dt) {
    const st = this.stage, m = st.main;
    if (this.liveShowing) { this._wasLive = true; this._liveTick(dt); return; }
    if (this._wasLive) { this._wasLive = false; if (this.enabled && this.idx) { this.loop = null; this.playLoop('idle'); } }   // stream dropped: clips again
    if (this.live && this.live.cv) this.live.cv.style.display = this.liveOn ? '' : 'none';
    if (m && m.loaded && m.avatarId !== this.avatar && !this._loadingAv) {   // mentor changed: its own clip library (or none)
      this._loadingAv = true; this.setAvatar(m.avatarId, st.opts.avatarBase).finally(() => { this._loadingAv = false; });
    }
    // never hide the 3D body for a clip still loading. A clip held still on purpose (lip-sync pauses on the voice's silences) or
    // hiccuping for a moment (a seek re-buffers, readyState dips) still counts: those used to flash the 3D mentor into every reply.
    const fv = this.vids[this.front], nowS = performance.now() / 1000;
    if (fv.src && fv.readyState >= 2 && (!fv.paused || fv === this._heldV)) this._okAt = nowS;
    const playing = !!fv.src && nowS - (this._okAt || -9) < 0.6;
    // full-body clips at the normal distance, head-and-shoulders clips (close_<loop>) once the speaking close-up has settled; while
    // the close-up walks the mentor towards the user / back the live 3D mentor shows (real steps, no still clip sliding to the lens)
    let cm = (st.close || 0) > 0.995 && !m.approachOn;
    if (st.lifeSize && this.idx && m && m.loaded) {   // life-size: the head-and-shoulders clip while it covers everything below the view's bottom edge
      const ci = this.idx.close_idle;
      this.lifeScale = 1;
      if (ci) {
        const ny = st.project(m.pos.clone().setY(m.pos.y + ci.bottomZ / 100)).ny;
        // 2026-12-04: the full-body renders look up past the viewer (camera at chest height); the close-ups look straight at the
        // viewer and are sharper. When the close-up stops a little short of the bottom edge, it is enlarged about the eyes
        // (<= 1.3x: the mentor seems a step closer) instead of falling back to the full-body clip.
        const ne = st.project(m.pos.clone().setY(m.pos.y + (ci.eyeZ || (ci.topZ - 20)) / 100)).ny;
        const need = (-1.06 - ne) / Math.min(-1e-3, ny - ne);
        cm = this.closeMode ? need < 1.35 : need < 1.3;
        if (cm) this.lifeScale = Math.max(1, Math.min(1.35, need));
      }
      else cm = false;
    }
    if (cm !== !!this.closeMode) { this.closeMode = cm; if (this.loop && this.idx) this._play(this.loop, { loop: true, at: this.vids[this.front].currentTime || 0 }); }   // swap framing (crossfade), same moment of the loop
    const framed = st.lifeSize || (st.close || 0) < 0.002 || (cm && this.loop && this.has('close_' + this.loop));
    // live answers (TTS, no pre-recorded clip): the clip's mouth cannot follow new words, so with lip-sync on the 3D mentor speaks
    const lipsync = this.liveTalk && this.sync3d;
    // 2026-11-27: the live 3D (GLB) mentor looks broken (no hair strands, detached beard, face distorts under live lip-sync, bulky
    // clothes), so whenever a clip library exists the rendered clip is shown - also while talking, walking in, in coach mode or
    // mid-framing; only a stunt with 3D props still needs the live body. (old rule: + !coach !walking !approachOn framed !lipsync)
    void framed; void lipsync;
    const can = this.active && playing && m && m.loaded && st.world.visible && !m.stuntS;
    this.showing += ((can ? 1 : 0) - this.showing) * (1 - Math.exp(-dt * 8));
    // clip <-> live 3D body: one clean swap at the midpoint (exactly one of them visible). The clip used to vanish at once while the 3D
    // body was still hidden (an empty frame), and to fade in while the 3D body still showed (two mentors at different sizes).
    const on = this.showing > 0.5;
    // 2026-11-27: a MetaHuman mentor never shows its live 3D (GLB) body, also while its clip is still loading (that gap showed the
    // broken model at the start of every answer); only a stunt with 3D props needs it
    const mh = m && /^mh_/.test(m.avatarId || '');
    if (m && m.group) m.group.visible = (mh && !m.stuntS && this.enabled && this.idx) ? false : !on;   // cinema off / no clips: the live 3D body
    this.box.style.opacity = (on ? st.fade : 0).toFixed(3);
    if (!on || !this.idx) return;
    const c = this.idx[this.cur] || this.idx[this._eff(this.loop)] || this.idx[this.loop] || Object.values(this.idx)[0]; if (!c) return;
    // at the mentor's (stable) root depth: the hidden 3D body's idle sway must not make the clip breathe
    const base = m.pos.clone();
    // a flat billboard under a head-tracked camera: scale it locally where the view centre meets the mentor's plane (exact there,
    // and the narrow glasses FOV keeps the rest close); extremes of a frame far outside the view would be stretched by perspective
    const cam = st.camera, dz = Math.max(0.2, Math.abs(base.z - cam.position.z));
    const yc = Math.min(c.topZ / 100, Math.max(c.bottomZ / 100, cam.position.y + Math.tan(cam.rotation.x) * dz)) + m.pos.y;
    const a = st.project(base.clone().setY(yc + 0.05)), b = st.project(base.clone().setY(yc - 0.05));
    const pxPerCm = Math.max(0.01, (b.y - a.y) / 10), yRow = (a.y + b.y) / 2, x = (a.x + b.x) / 2;
    const h = (c.topZ - c.bottomZ) * pxPerCm, w = h * c.res[0] / c.res[1], top = yRow - (c.topZ - (yc - m.pos.y) * 100) * pxPerCm;
    this.box.style.width = w.toFixed(1) + 'px'; this.box.style.height = h.toFixed(1) + 'px';
    const ls = (st.lifeSize && this.closeMode && this.lifeScale > 1) ? this.lifeScale : 1;
    if (ls > 1 && c.eyeZ) this.box.style.transformOrigin = `50% ${((c.topZ - c.eyeZ) / (c.topZ - c.bottomZ) * 100).toFixed(1)}%`;   // grow about the eyes
    this.box.style.transform = `translate(${(x - w / 2).toFixed(1)}px, ${top.toFixed(1)}px)` + (ls > 1 ? ` scale(${ls.toFixed(3)})` : '');
  }
  dispose() { this._hide(); this.vids.forEach(v => { v.removeAttribute('src'); v.load(); }); this.box.remove(); }
}

// Unreal LiveCam (C:/Tools/live/stage.py): eye height 162 cm, 380 cm away, pitch -9.3, vertical FOV 31.6 -> the frame spans these heights at the mentor
Cinema.LIVE_FRAME = { topZ: 205, bottomZ: -16, res: [608, 1080] };
