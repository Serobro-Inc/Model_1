// Sero Coach simulator - optional perception debug overlay + Social cue assistant settings card.
//   import './perception_panel.js'  ->  window.SeroPerceptionPanel
//   SeroPerceptionPanel.attach(videoEl)          // overlay canvas over the video; toggle with key P (or .toggle())
//   SeroPerceptionPanel.openSettings()            // settings card with the opt-in toggles + guardrail text
// Self-contained: own DOM + styles (all ids/classes prefixed "spp-"), touches no other UI file.

export const GUARDRAIL_TEXT = 'Social cue assistant: reads facial expressions and voice tone of people you talk to as rough cues. ' +
  'Never identifies anyone, nothing is stored. Off at work/school.';

const CSS = `
.spp-overlay{position:absolute;pointer-events:none;z-index:40}
.spp-card{position:fixed;right:16px;top:16px;width:340px;z-index:1000;background:rgba(10,14,20,.94);color:#e8eef5;
  font:13px/1.45 system-ui,sans-serif;border:1px solid #2c3a4a;border-radius:12px;padding:14px 16px;box-shadow:0 8px 30px #0008}
.spp-card h3{margin:0 0 8px;font-size:15px}
.spp-card label{display:flex;gap:8px;align-items:flex-start;margin:8px 0;cursor:pointer}
.spp-card input[type=checkbox]{margin-top:3px}
.spp-guard{background:#16212d;border-left:3px solid #4fb3ff;padding:8px 10px;border-radius:6px;margin:8px 0;font-size:12.5px}
.spp-card .spp-sub{margin-left:22px}
.spp-card .spp-dis{opacity:.45}
.spp-card button{background:#24384d;color:#e8eef5;border:1px solid #3c5670;border-radius:6px;padding:4px 10px;cursor:pointer;margin:4px 4px 0 0}
.spp-card .spp-note{color:#9fb0c2;font-size:12px}
.spp-hud{position:fixed;left:12px;bottom:12px;z-index:999;background:rgba(0,0,0,.72);color:#cfe;font:11px/1.35 ui-monospace,monospace;
  padding:8px 10px;border-radius:8px;max-width:420px;white-space:pre-wrap;pointer-events:none}
`;

const COLORS = { obj: '#38d39f', target: '#ffd23f', hazard: '#ff4d4d', personal: '#c58cff', text: '#4fb3ff' };

class Panel {
  constructor() { this.visible = false; this.video = null; this.canvas = null; this._raf = 0; this._styled = false; }

  _style() {
    if (this._styled) return; this._styled = true;
    const s = document.createElement('style'); s.id = 'spp-style'; s.textContent = CSS; document.head.appendChild(s);
  }

  attach(video, opts = {}) {
    this._style();
    this.video = video; this.opts = opts;
    if (!this.canvas) {
      this.canvas = document.createElement('canvas'); this.canvas.className = 'spp-overlay'; this.canvas.id = 'spp-overlay';
      this.canvas.style.display = 'none';
      (opts.container || document.body).appendChild(this.canvas);
      this.hud = document.createElement('div'); this.hud.className = 'spp-hud'; this.hud.id = 'spp-hud'; this.hud.style.display = 'none';
      document.body.appendChild(this.hud);
    }
    if (!this._keys) {
      this._keys = (e) => {
        const tag = (e.target && e.target.tagName || '').toLowerCase();
        if (tag === 'input' || tag === 'textarea' || (e.target && e.target.isContentEditable)) return;
        if ((e.key === 'p' || e.key === 'P') && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); this.toggle(); }
      };
      window.addEventListener('keydown', this._keys);
    }
    return this;
  }

  toggle(on) {
    this.visible = on === undefined ? !this.visible : !!on;
    if (!this.canvas) return this.visible;
    this.canvas.style.display = this.visible ? 'block' : 'none';
    this.hud.style.display = this.visible ? 'block' : 'none';
    if (this.visible) this._loop(); else cancelAnimationFrame(this._raf);
    return this.visible;
  }

  _place() {
    const v = this.video, c = this.canvas; if (!v || !c) return null;
    const r = v.getBoundingClientRect();
    const host = c.offsetParent ? c.offsetParent.getBoundingClientRect() : { left: -window.scrollX, top: -window.scrollY };
    c.style.left = (r.left - host.left) + 'px'; c.style.top = (r.top - host.top) + 'px';
    c.style.width = r.width + 'px'; c.style.height = r.height + 'px';
    const dpr = window.devicePixelRatio || 1;
    if (c.width !== Math.round(r.width * dpr) || c.height !== Math.round(r.height * dpr)) { c.width = Math.round(r.width * dpr); c.height = Math.round(r.height * dpr); }
    // object-fit: cover/contain mapping from video frame fractions to the element box
    const vw = v.videoWidth || r.width, vh = v.videoHeight || r.height;
    const fit = getComputedStyle(v).objectFit || 'contain';
    const sc = fit === 'cover' ? Math.max(r.width / vw, r.height / vh) : fit === 'fill' ? null : Math.min(r.width / vw, r.height / vh);
    if (!sc) return { sx: c.width, sy: c.height, ox: 0, oy: 0, dpr };
    const dw = vw * sc, dh = vh * sc;
    return { sx: dw * dpr, sy: dh * dpr, ox: (r.width - dw) / 2 * dpr, oy: (r.height - dh) / 2 * dpr, dpr };
  }

  _loop() {
    cancelAnimationFrame(this._raf);
    const step = () => { if (!this.visible) return; try { this._draw(); } catch (e) { /* keep going */ } this._raf = requestAnimationFrame(step); };
    step();
  }

  _draw() {
    const P = window.SeroPerception, V = window.SeroVoice;
    const m = this._place(); if (!m) return;
    const c = this.canvas, g = c.getContext('2d');
    g.clearRect(0, 0, c.width, c.height);
    const X = (x) => m.ox + x * m.sx, Y = (y) => m.oy + y * m.sy;
    const fs = Math.round(12 * m.dpr); g.font = `${fs}px system-ui,sans-serif`; g.lineWidth = 2 * m.dpr;
    const label = (txt, x, y, col) => { const w = g.measureText(txt).width + 8 * m.dpr; g.fillStyle = col; g.fillRect(x, y - fs - 4 * m.dpr, w, fs + 6 * m.dpr); g.fillStyle = '#000'; g.fillText(txt, x + 4 * m.dpr, y - 3 * m.dpr); };
    const snap = P && P.snapshot ? P.snapshot() : {};
    const dbg = P && P.debug ? P.debug() : {};
    for (const o of snap.objects || []) {
      const isT = snap.gaze_target === o.label; const col = isT ? COLORS.target : COLORS.obj;
      g.strokeStyle = col; g.strokeRect(X(o.box[0]), Y(o.box[1]), o.box[2] * m.sx, o.box[3] * m.sy);
      label(`${o.label} ${Math.round(o.score * 100)}%`, X(o.box[0]), Y(o.box[1]), col);
    }
    for (const p of snap.personal || []) {
      g.strokeStyle = COLORS.personal; g.setLineDash([6 * m.dpr, 4 * m.dpr]);
      g.strokeRect(X(p.box[0]), Y(p.box[1]), p.box[2] * m.sx, p.box[3] * m.sy); g.setLineDash([]);
      label(`my ${p.name} ${Math.round(p.score * 100)}%`, X(p.box[0]), Y(p.box[1] + p.box[3]) + fs, COLORS.personal);
    }
    let y = 20 * m.dpr;
    const line = (txt, col = '#fff') => { label(txt, 8 * m.dpr, y + fs, col); y += fs + 10 * m.dpr; };
    if (snap.paused) line('CAMERA PAUSED (privacy)', COLORS.hazard);
    if ((snap.hazards || []).length) line('HAZARD: ' + snap.hazards.join(', '), COLORS.hazard);
    if (snap.gesture) line(`gesture ${snap.gesture.label} (${snap.gesture.who})`, '#ffb86b');
    if (snap.text) line('text: ' + snap.text.slice(0, 60), COLORS.text);
    if ((snap.codes || []).length) line('code: ' + snap.codes[0].slice(0, 40), COLORS.text);
    if (snap.pose) line(`posture ${snap.pose.posture}, reps ${snap.pose.reps}`, '#9fe');
    if (snap.faces && snap.faces.count) line(`faces ${snap.faces.count}${snap.faces.near_gaze ? ' (near gaze)' : ''}`, '#ddd');
    // expression bars: only when opted in (dbg.expr is null otherwise)
    if (dbg.expr && dbg.expr.scores) {
      line('social cue (rough): ' + dbg.expr.text, '#ffd9f0');
      const bw = 120 * m.dpr;
      for (const [k, v] of Object.entries(dbg.expr.scores)) {
        g.fillStyle = 'rgba(0,0,0,.55)'; g.fillRect(8 * m.dpr, y, bw + 80 * m.dpr, fs + 4 * m.dpr);
        g.fillStyle = '#ff8fc8'; g.fillRect(80 * m.dpr, y + 2 * m.dpr, bw * v, fs);
        g.fillStyle = '#fff'; g.fillText(k, 12 * m.dpr, y + fs); y += fs + 6 * m.dpr;
      }
    }
    // gaze point
    const gz = this.opts && this.opts.getGaze ? this.opts.getGaze() : (P && P._gaze ? P._gaze() : null);
    if (gz) { g.strokeStyle = COLORS.target; g.beginPath(); g.arc(X(gz.x), Y(gz.y), 10 * m.dpr, 0, Math.PI * 2); g.stroke(); }
    // text HUD (status + audio)
    const st = dbg.status || {};
    const a = V && V.snapshot ? V.snapshot() : null;
    const rows = ['perception  [P to hide]'];
    rows.push('models: ' + Object.entries(st).map(([k, v]) => `${k}:${v.state}${v.last_ms !== undefined ? '/' + v.last_ms + 'ms' : ''}`).join(' '));
    if (snap.scene && snap.scene.length) rows.push('scene: ' + snap.scene.join(', '));
    if (dbg.seg) rows.push(`seg: vehicle ${dbg.seg.vehicle} (bottom ${dbg.seg.vehicle_bottom}), person bottom ${dbg.seg.person_bottom}`);
    if (snap.user_hands) rows.push(`your hands: fidget ${snap.user_hands.fidget}${snap.user_hands.fist ? ', clenched fist' : ''}`);
    if (a) {
      rows.push('sounds: ' + (a.events || []).map(e => `${e.label} ${Math.round(e.score * 100)}%`).join(', '));
      rows.push(`speaking: ${a.speaking}${a.enrolled ? '' : ' (voice not enrolled)'}`);
      if (a.user_voice) rows.push(`your voice seems ${a.user_voice.label} (arousal ${a.user_voice.arousal}, valence ${a.user_voice.valence})`);
      if (a.other_voice) rows.push(`other voice seems ${a.other_voice.label} (rough cue)`);
    }
    this.hud.textContent = rows.join('\n');
  }

  // ---------------------------------------------------------------- settings card
  openSettings() {
    this._style();
    let card = document.getElementById('spp-settings');
    if (card) { card.style.display = 'block'; this._sync(); return card; }
    card = document.createElement('div'); card.id = 'spp-settings'; card.className = 'spp-card';
    card.innerHTML = `
      <h3>Perception &amp; social cues</h3>
      <div class="spp-note">Everything runs on this device. Camera frames are processed and dropped.</div>
      <label><input type="checkbox" id="spp-socialCues"><span><b>Social cue assistant</b> (off by default)</span></label>
      <div class="spp-guard" id="spp-guard"></div>
      <label class="spp-sub"><input type="checkbox" id="spp-faceExpr"><span>Facial expressions of the person you talk to</span></label>
      <label class="spp-sub"><input type="checkbox" id="spp-otherVoice"><span>Voice tone of other speakers</span></label>
      <div class="spp-note" id="spp-blocked"></div>
      <hr style="border-color:#2c3a4a">
      <label><input type="checkbox" id="spp-gestures"><span>Hand gesture commands (thumb up = yes, open palm 1 s = privacy pause, victory = what is this?)</span></label>
      <label><input type="checkbox" id="spp-ocrAuto"><span>Read text when I look at it (OCR)</span></label>
      <label><input type="checkbox" id="spp-hazards"><span>Traffic hazard check</span></label>
      <label><input type="checkbox" id="spp-pose"><span>Posture &amp; rep counting</span></label>
      <div>
        <button id="spp-enroll">Enrol my voice (8 s)</button>
        <button id="spp-forget-voice">Forget my voice</button>
        <button id="spp-forget-objects">Forget taught objects</button>
        <button id="spp-close">Close</button>
      </div>
      <div class="spp-note" id="spp-msg"></div>`;
    document.body.appendChild(card);
    card.querySelector('#spp-guard').textContent = GUARDRAIL_TEXT;
    const S = () => window.SeroSocialSettings || {};
    const set = (k, v) => {
      if (window.SeroPerception && window.SeroPerception.setSetting) window.SeroPerception.setSetting(k, v);
      else { S()[k] = v; if (k === 'socialCues' && !v) { S().faceExpr = false; S().otherVoice = false; } try { localStorage.setItem('sero.social.settings.v1', JSON.stringify(S())); } catch (e) {} }
      this._sync();
    };
    for (const k of ['socialCues', 'faceExpr', 'otherVoice', 'gestures', 'ocrAuto', 'hazards', 'pose']) {
      card.querySelector('#spp-' + k).addEventListener('change', (e) => set(k, e.target.checked));
    }
    const msg = (t) => { card.querySelector('#spp-msg').textContent = t; };
    card.querySelector('#spp-close').onclick = () => { card.style.display = 'none'; };
    card.querySelector('#spp-enroll').onclick = async () => {
      if (!window.SeroVoice || !window.SeroVoice.enrollUser) return msg('Microphone not started.');
      msg('Listening... please talk normally for 8 seconds.');
      try { const r = await window.SeroVoice.enrollUser(8); msg('Voice enrolled (about ' + Math.round(r.f0_hz) + ' Hz). Stored on this device only.'); }
      catch (e) { msg(String(e.message || e)); }
    };
    card.querySelector('#spp-forget-voice').onclick = () => { window.SeroVoice && window.SeroVoice.forgetVoice && window.SeroVoice.forgetVoice(); msg('Voice profile deleted.'); };
    card.querySelector('#spp-forget-objects').onclick = () => { window.SeroPerception && window.SeroPerception.forgetAllObjects && window.SeroPerception.forgetAllObjects(); msg('Taught objects deleted.'); };
    this._sync();
    return card;
  }

  closeSettings() { const c = document.getElementById('spp-settings'); if (c) c.style.display = 'none'; }

  _sync() {
    const card = document.getElementById('spp-settings'); if (!card) return;
    const S = window.SeroSocialSettings || {};
    const def = { gestures: true, ocrAuto: true, hazards: true, pose: true };
    for (const k of ['socialCues', 'faceExpr', 'otherVoice', 'gestures', 'ocrAuto', 'hazards', 'pose']) {
      const el = card.querySelector('#spp-' + k); el.checked = S[k] === undefined ? !!def[k] : !!S[k];
    }
    for (const k of ['faceExpr', 'otherVoice']) {
      const el = card.querySelector('#spp-' + k); el.disabled = !S.socialCues; el.closest('label').classList.toggle('spp-dis', !S.socialCues);
    }
    const P = window.SeroPerception;
    const ctx = P && P._ctx ? P._ctx() : {};
    const blocked = P && P.socialFaceOn && S.socialCues && S.faceExpr && !P.socialFaceOn();
    card.querySelector('#spp-blocked').textContent = blocked ? `Paused here: "${ctx.place}" is a work/school context.` : '';
  }
}

const SeroPerceptionPanel = window.SeroPerceptionPanel || new Panel();
window.SeroPerceptionPanel = SeroPerceptionPanel;
export default SeroPerceptionPanel;
