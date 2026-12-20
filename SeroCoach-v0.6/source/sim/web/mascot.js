// Sero Coach companion (three.js, ES module, runs offline).
// A fully customisable, procedurally built toy-like companion that walks beside the user in the glasses view.
//   archetypes: cartoon | animal (cat, bear, fox, bunny, owl) | robot | human (stylised toy figure, never photoreal) | fantasy
//   emotions:   happy calm concerned excited thinking proud playful
//   gestures:   wave point thumbs nod breathe cheer (none)
// The same file runs in the simulator (sim/web/index.html) and in the Android app's transparent WebView.
// three.js is imported as the bare specifier 'three' (the page provides an import map; works with three 0.160 and 0.186.1).
//
// window.SeroCompanion = { setLook(look), update({headYaw, headPitch, walking, cadence, heading}), emote(e), gesture(g, secs),
//   pointAt(x, y), speak(on|level), say(text, ms), callCoach(look, name, opts), dismissCoach(), setVisible(on), getLook() }
// Android: the native side calls window.onSeroBridge('{"fn":"emote","args":["happy"]}') (or an object); events go back
// through window.SeroBridge.postMessage(json) when that exists.
// Techniques adapted from the DeltaV Mentor mascot (nex.js): PMREM studio env, two-bone IK arms, glove hands with curling
// fingers, wrapped face features, expression table, frame-rate independent damping.
import * as THREE from 'three';

const TAU = Math.PI * 2;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const damp = (a, b, rate, dt) => a + (b - a) * (1 - Math.exp(-rate * dt));
const wrapA = a => Math.atan2(Math.sin(a), Math.cos(a));
const dampA = (a, b, rate, dt) => a + wrapA(b - a) * (1 - Math.exp(-rate * dt));
const smooth = (e0, e1, x) => { const t = clamp((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t); };
const reduceMotion = typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function hash(s) { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
const HEX = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i;
const color = (c, fb) => new THREE.Color(typeof c === 'string' && HEX.test(c.trim()) ? c.trim() : fb);
function shade(c, k, sat) { const x = c.clone(), h = {}; x.getHSL(h); x.setHSL(h.h, clamp(h.s * (sat || 1), 0, 1), clamp(h.l * k, 0, 1)); return x; }

// ------------------------------------------------------------------ look model
export const ARCHETYPES = ['cartoon', 'animal', 'robot', 'human', 'fantasy'];
export const SPECIES = ['cat', 'bear', 'fox', 'bunny', 'owl'];
export const HAIRSTYLES = ['short', 'quiff', 'long', 'bun', 'curly', 'spiky', 'ponytail', 'bald'];
export const OUTFITS = ['none', 'tee', 'hoodie', 'jacket', 'suit', 'dress', 'hero', 'apron', 'sport', 'sharp', 'workwear', 'scholar', 'robe'];
export const ACCESSORIES = ['none', 'hat', 'glasses', 'scarf', 'headphones', 'headband', 'wristbands', 'pocket square', 'hard hat', 'book', 'pendant'];
export const EYES = ['round', 'bean', 'sparkle', 'sleepy', 'dot', 'visor'];
export const EMOTIONS = ['happy', 'calm', 'concerned', 'excited', 'thinking', 'proud', 'playful'];
export const GESTURES = ['wave', 'point', 'thumbs', 'nod', 'breathe', 'cheer', 'none'];
const SKINS = ['#F6D3B3', '#E9B98F', '#C98E66', '#A06A45', '#7A4E31', '#FBE0C8', '#D9A47A', '#5E3B26'];
const HAIRS = ['#2A1B12', '#5A3825', '#8A5A33', '#C9A26B', '#1F1F24', '#A0442C', '#E6D3A3', '#3B2A4A'];
export const DEFAULT_LOOK = {
  archetype: 'cartoon', name: 'Sunny', species: '', primary: '#FFC93C', secondary: '#FF8A5B', skin: '', hair: '', hairStyle: '',
  outfit: '', accessory: 'none', eyes: '', eyeColor: '', body: { height: 1, head: 1, build: 1, legs: 1 }
};
export const PRESETS = [
  { id: 'sunny', label: 'Sunny cartoon pal', look: { archetype: 'cartoon', name: 'Sunny', primary: '#FFC93C', secondary: '#FF7F50', eyes: 'round', eyeColor: '#3A2A1E', accessory: 'none', hairStyle: 'tuft', body: { height: 1, head: 1.12, build: 1.1, legs: 0.95 } } },
  { id: 'owl', label: 'Wise owl', look: { archetype: 'animal', species: 'owl', name: 'Hoot', primary: '#9A7356', secondary: '#F3E2C4', eyes: 'round', eyeColor: '#E8A33A', accessory: 'glasses', body: { height: 1, head: 1.05, build: 1.15, legs: 0.85 } } },
  { id: 'robot', label: 'Retro robot', look: { archetype: 'robot', name: 'Bolt', primary: '#7FC8C9', secondary: '#F25F5C', eyes: 'visor', eyeColor: '#9DF7FF', accessory: 'none', body: { height: 1, head: 1, build: 1, legs: 1 } } },
  { id: 'hero', label: 'Movie-hero inspired', look: { archetype: 'human', name: 'Ace', primary: '#2F5DB8', secondary: '#E23B4E', skin: '#E9B98F', hair: '#2A1B12', hairStyle: 'quiff', outfit: 'hero', eyes: 'bean', accessory: 'none', body: { height: 1.05, head: 0.95, build: 1.08, legs: 1.05 } } },
  { id: 'spirit', label: 'Forest spirit', look: { archetype: 'fantasy', name: 'Moss', primary: '#8FD18E', secondary: '#FFE7A3', eyes: 'sparkle', eyeColor: '#2E6B4A', accessory: 'none', body: { height: 0.95, head: 1.1, build: 0.95, legs: 0.9 } } },
  { id: 'cat', label: 'Cosy cat', look: { archetype: 'animal', species: 'cat', name: 'Miso', primary: '#F2A65A', secondary: '#FFF3E2', eyes: 'bean', accessory: 'scarf', body: { height: 1, head: 1.05, build: 1, legs: 0.95 } } }
];

// Companion designer presets: Lifelike only (the high-resolution CC0 mpfb body; the cartoon figures above stay for the Cartoon
// look and the gallery). look.lifelike = outfit/hair colours on that body (lifelike.js castFor), look.brain = which free on-device
// model answers for this companion when there is no AI key, or always for 'qwen' / 'gemma' (sim/server.py).
// Superheroes (lifelike/styles.js MONSTERS has the full design): id -> body, default suit colour, hair colour, label.
// Original characters in the spirit of pop-culture monster heroes; never a copy of an existing character.
export const MONSTER_LOOKS = {};   // retired 2026-11: TITAN / VEX / GRANITE / EMBER / RIME (only the SEROBRO spec mentors remain)
const monsterPreset = (id, name, brain, persona) => { const m = MONSTER_LOOKS[id];
  return { id: 'mon-' + id + (name ? '-' + name.toLowerCase() : ''), label: name ? `${name} · ${m.label.split(' · ')[1]} (Qwen AI)` : m.label,
    look: { archetype: 'human', name: name || m.label.split(' · ')[0][0] + m.label.split(' · ')[0].slice(1).toLowerCase(), monster: id, primary: m.top, hair: m.hair,
      lifelike: { avatar: m.avatar, top: m.top, hair: m.hair }, brain: brain || 'auto', persona } }; };
export const LIFELIKE_PRESETS = [
  // the SEROBRO spec mentors (MetaHuman builds, lifelike.js AVATARS mh_*): realistic faces + bodies from the rev-4 character sheets
  { id: 'mh-nova', label: 'NOVA · strength coach (MetaHuman)', look: { archetype: 'human', name: 'NOVA', monster: null, primary: '#49C9C5', hair: '#C49A4E',
    lifelike: { avatar: 'mh_nova', cast: 'nova' }, brain: 'auto', persona: { warmth: 80, humour: 55, directness: 80, energy: 90 } } },
  { id: 'mh-kade', label: 'KADE · strategist (MetaHuman)', look: { archetype: 'human', name: 'KADE', monster: null, primary: '#62695F', hair: '#3A3634',
    lifelike: { avatar: 'mh_kade', cast: 'kade' }, brain: 'auto', persona: { warmth: 65, humour: 35, directness: 75, energy: 45 } } },
  { id: 'mh-hale', label: 'HALE · foreman (MetaHuman)', look: { archetype: 'human', name: 'HALE', monster: null, primary: '#B9C1BE', hair: '#513A30',
    lifelike: { avatar: 'mh_hale', cast: 'hale' }, brain: 'auto', persona: { warmth: 75, humour: 45, directness: 80, energy: 65 } } },
  { id: 'mh-sage', label: 'SAGE · scholar (MetaHuman)', look: { archetype: 'human', name: 'SAGE', monster: null, primary: '#59626B', hair: '#D3D0C7',
    lifelike: { avatar: 'mh_sage', cast: 'sage' }, brain: 'auto', persona: { warmth: 80, humour: 40, directness: 60, energy: 40 } } },
  { id: 'mh-vessa', label: 'VESSA · anchor (MetaHuman)', look: { archetype: 'human', name: 'VESSA', monster: null, primary: '#3A3B3D', hair: '#C9C6BE',
    lifelike: { avatar: 'mh_vessa', cast: 'vessa' }, brain: 'auto', persona: { warmth: 90, humour: 25, directness: 45, energy: 25 } } },
];

// The five serobro.com mentors (shared/prompts/coaches.json tier 'mentor') for the Mentor Forge: the MetaHuman builds (spec rev 4).
export const MENTOR_PRESETS = ['nova', 'kade', 'hale', 'sage', 'vessa'].map(id => {   // the five serobro.com mentors = their MetaHuman builds
  const p = LIFELIKE_PRESETS.find(x => x.id === 'mh-' + id);
  return { id, label: p.label.replace(' (MetaHuman)', ''), mentor: true, look: JSON.parse(JSON.stringify(p.look)) };
});

export function normLook(l, seed) {
  l = l && typeof l === 'object' ? l : {};
  const L = Object.assign({}, DEFAULT_LOOK);
  for (const k of Object.keys(l)) if (l[k] !== undefined && l[k] !== null && l[k] !== '' && l[k] !== 'user') L[k] = l[k];
  L.body = Object.assign({}, DEFAULT_LOOK.body, l.body || l.proportions || {});
  for (const k of ['height', 'head', 'build', 'legs']) L.body[k] = clamp(+L.body[k] || 1, 0.7, 1.35);
  let a = String(L.archetype || 'cartoon').toLowerCase();
  if (/look|human|person|hero|star/.test(a)) a = 'human';
  if (!ARCHETYPES.includes(a)) a = 'cartoon';
  L.archetype = a;
  const h = hash(L.name || seed || 'sero');
  L.accessory = String(L.accessory || 'none').toLowerCase();
  if (!L.skin) L.skin = a === 'human' ? SKINS[h % SKINS.length] : '#FFE3CC';
  if (!L.hair) L.hair = HAIRS[(h >> 4) % HAIRS.length];
  if (!L.hairStyle) L.hairStyle = a === 'human' ? HAIRSTYLES[(h >> 7) % 7] : a === 'cartoon' ? 'tuft' : 'none';
  if (a === 'animal' && !SPECIES.includes(L.species)) L.species = SPECIES[(h >> 9) % SPECIES.length];
  if (!L.eyes || !EYES.includes(L.eyes)) L.eyes = { cartoon: 'round', animal: 'bean', robot: 'visor', human: 'bean', fantasy: 'sparkle' }[a];
  if (a === 'robot' && L.eyes !== 'visor' && L.eyes !== 'dot') L.eyes = 'visor';
  if (a !== 'robot' && L.eyes === 'visor') L.eyes = 'bean';
  if (!L.eyeColor) L.eyeColor = a === 'robot' ? '#9DF7FF' : '#3A2A22';
  if (!L.outfit || !OUTFITS.includes(L.outfit)) {
    L.outfit = /apron/.test(L.accessory) ? 'apron' : /blazer/.test(L.accessory) ? 'suit' : a === 'human' ? 'tee' : 'none';
  }
  return L;
}

// ------------------------------------------------------------------ shared textures
let _glowTex = null, _shadowTex = null;
function glowTex() {
  if (_glowTex) return _glowTex;
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  const r = g.createRadialGradient(32, 32, 0, 32, 32, 32); r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(0.35, 'rgba(255,255,255,.45)'); r.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = r; g.fillRect(0, 0, 64, 64); _glowTex = new THREE.CanvasTexture(c); return _glowTex;
}
function shadowTex() {
  if (_shadowTex) return _shadowTex;
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64); r.addColorStop(0, 'rgba(0,0,0,.55)'); r.addColorStop(0.5, 'rgba(0,0,0,.25)'); r.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = r; g.fillRect(0, 0, 128, 128); _shadowTex = new THREE.CanvasTexture(c); return _shadowTex;
}
const glowSprite = (c, s, op) => { const m = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex(), color: c, transparent: true, opacity: op == null ? 1 : op, depthWrite: false, blending: THREE.AdditiveBlending })); m.scale.set(s, s, 1); return m; };

// ------------------------------------------------------------------ geometry helpers
function roundedBox(w, h, d, r, s) {
  s = s || 5; const g = new THREE.BoxGeometry(w, h, d, s * 2, s * 2, s * 2), p = g.attributes.position, n = g.attributes.normal;
  const lo = new THREE.Vector3(-w / 2 + r, -h / 2 + r, -d / 2 + r), hi = lo.clone().negate(), v = new THREE.Vector3(), c = new THREE.Vector3();
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i); c.copy(v).clamp(lo, hi); const off = v.clone().sub(c);
    if (off.lengthSq() > 1e-12) { off.normalize(); v.copy(c).addScaledVector(off, r); n.setXYZ(i, off.x, off.y, off.z); }
    p.setXYZ(i, v.x, v.y, v.z);
  }
  p.needsUpdate = n.needsUpdate = true; return g;
}
// map a flat XY geometry onto the front of a sphere of radius R (centred at origin), lifted by `lift`
function wrapSphere(geo, R, lift) {
  const p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i), zz = R * R - x * x - y * y, z = Math.sqrt(Math.max(0, zz));
    const v = new THREE.Vector3(x, y, z).normalize().multiplyScalar(R + (lift || 0.001)); p.setXYZ(i, v.x, v.y, v.z);
  }
  p.needsUpdate = true; geo.computeVertexNormals(); return geo;
}
// paint vertex colours: base colour + layers of {c, w(pos, normal)->0..1}
function paint(geo, base, layers) {
  const p = geo.attributes.position, nrm = geo.attributes.normal, cols = new Float32Array(p.count * 3), v = new THREE.Vector3(), n = new THREE.Vector3(), c = new THREE.Color();
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i); n.fromBufferAttribute(nrm, i); c.copy(base);
    for (const L of layers || []) { const w = L.w(v, n); if (w > 0) c.lerp(L.c, clamp(w, 0, 1)); }
    cols[i * 3] = c.r; cols[i * 3 + 1] = c.g; cols[i * 3 + 2] = c.b;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(cols, 3)); return geo;
}
// same layer functions, rendered into a crisp canvas texture over lathe UVs (u = around from the front, v = height)
function layerTexture(base, layers, H, R) {
  const W = 512, Hh = 256, c = document.createElement('canvas'); c.width = W; c.height = Hh; const g = c.getContext('2d'), img = g.createImageData(W, Hh);
  const v = new THREE.Vector3(), n = new THREE.Vector3(), col = new THREE.Color(), sub = [[0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]];
  for (let y = 0; y < Hh; y++) for (let x = 0; x < W; x++) {
    let r = 0, gg = 0, b = 0;
    for (const [ox, oy] of sub) {   // 4x supersampling = smooth edges
      const phi = (x + ox) / W * TAU, u = 1 - (y + oy) / Hh; v.set(Math.sin(phi) * R, u * H, Math.cos(phi) * R); n.set(Math.sin(phi), 0, Math.cos(phi)); col.copy(base);
      for (const L of layers) { const w = L.w(v, n); if (w > 0) col.lerp(L.c, clamp(w, 0, 1)); }
      r += col.r; gg += col.g; b += col.b;
    }
    const k = (y * W + x) * 4, cc = new THREE.Color(r / 4, gg / 4, b / 4).convertLinearToSRGB();
    img.data[k] = cc.r * 255; img.data[k + 1] = cc.g * 255; img.data[k + 2] = cc.b * 255; img.data[k + 3] = 255;
  }
  g.putImageData(img, 0, 0); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
function latheProfile(R, H, kind, u0, u1) {
  const pts = [], N = 72; u0 = u0 || 0; u1 = u1 == null ? 1 : u1;
  for (let i = 0; i <= N; i++) {
    const u = u0 + (u1 - u0) * i / N, p = kind === 'human' ? 3.0 : 2.3;
    const e = Math.pow(Math.max(0, 1 - Math.pow(Math.abs(2 * u - 1), p)), 1 / p);
    const taper = kind === 'human' ? 0.84 + 0.26 * smooth(0, 0.85, u) : kind === 'robot' ? 1 : 1.1 - 0.26 * u;
    pts.push(new THREE.Vector2(Math.max(0.0005, R * e * taper), u * H));
  }
  return pts;
}
const unitCyl = (() => { const cache = {}; return (rt, rb) => { const k = rt.toFixed(4) + ':' + rb.toFixed(4); return cache[k] || (cache[k] = new THREE.CylinderGeometry(rt, rb, 1, 18, 1, true)); }; })();
function placeBetween(m, A, B) {   // unit-height cylinder from A to B
  const d = new THREE.Vector3().subVectors(B, A), L = d.length();
  m.position.copy(A).addScaledVector(d, 0.5); m.scale.set(1, Math.max(L, 1e-4), 1);
  if (L > 1e-6) m.quaternion.setFromUnitVectors(_Y, d.multiplyScalar(1 / L));
}
const _Y = new THREE.Vector3(0, 1, 0);
function mouthShape(w, o, c) {
  const s = new THREE.Shape(), cy = c * w * 0.35;
  s.moveTo(-w, cy);
  s.quadraticCurveTo(0, -c * w * 0.25 + o * w * 0.25, w, cy);
  s.quadraticCurveTo(0, -c * w * 0.25 - (0.26 * w + o * w * 1.5), -w, cy);
  return s;
}

// ------------------------------------------------------------------ expressions
const EMO = {
  happy:     { c: 1.0,  o: 0.28, w: 1.0,  brow: 0.06, bt: -0.12, lid: 1.0,  blush: 0.75, bounce: 0.25, tilt: 0.04 },
  calm:      { c: 0.65, o: 0.04, w: 0.85, brow: 0.0,  bt: 0.0,   lid: 0.8,  blush: 0.45, bounce: 0,    tilt: 0.02 },
  concerned: { c: -0.5, o: 0.1,  w: 0.75, brow: 0.05, bt: 0.42,  lid: 0.96, blush: 0.2,  bounce: 0,    tilt: 0.13 },
  excited:   { c: 1.0,  o: 0.75, w: 1.12, brow: 0.12, bt: -0.06, lid: 1.14, blush: 0.9,  bounce: 1.0,  tilt: 0 },
  thinking:  { c: 0.15, o: 0.02, w: 0.6,  brow: 0.04, bt: 0.0,   lid: 0.9,  blush: 0.35, bounce: 0,    tilt: -0.1, browOne: true, look: [0.5, 0.45] },
  proud:     { c: 1.0,  o: 0.4,  w: 1.05, brow: 0.08, bt: -0.15, lid: 1.0,  blush: 0.85, bounce: 0.15, tilt: 0, arc: true, chin: -0.12 },
  playful:   { c: 0.95, o: 0.32, w: 1.0,  brow: 0.07, bt: -0.1,  lid: 1.0,  blush: 0.8,  bounce: 0.45, tilt: 0.16, wink: true, tongue: true }
};
const GDUR = { wave: 2.4, point: 3.0, thumbs: 1.9, nod: 1.5, breathe: 8, cheer: 2.1, none: 0 };
// hand shapes: finger curl [index, middle, ring], thumb {spread, tuck}
const HAND = {
  open: { f: [0.05, 0.05, 0.08], ts: 1.1, tt: 0 }, relax: { f: [0.45, 0.55, 0.65], ts: 0.55, tt: 0.35 },
  fist: { f: [1.65, 1.65, 1.65], ts: 0.45, tt: 1.1 }, point: { f: [0, 1.65, 1.65], ts: 0.45, tt: 1.0 },
  thumb: { f: [1.65, 1.65, 1.65], ts: 1.55, tt: 0 }, hold: { f: [1.2, 1.25, 1.3], ts: 0.8, tt: 0.8 }
};

// ------------------------------------------------------------------ the figure
export class Figure {
  constructor(look, opts) {
    this.opts = opts || {};
    this.look = normLook(look, this.opts.seed);
    this.root = new THREE.Group(); this.root.name = 'figure:' + this.look.name;
    this.t = Math.random() * 10; this.walkPh = 0; this.walkAmt = 0; this.emotion = 'happy'; this.emoUntil = 0; this.baseEmotion = 'happy';
    this.talk = 0; this.talkTarget = 0; this.gest = null; this.pointWorld = null; this.lookWorld = null;
    this.blinkT = 1.5 + Math.random() * 2; this.cur = { c: 1, o: 0.2, w: 1, brow: 0, bt: 0, lid: 1, blush: 0.5 };
    this.facing = 0; this.breathLevel = null; this.idleT = 4 + Math.random() * 4; this.idleLook = new THREE.Vector2();
    this._mouthKey = ''; this.popT = 0;
    this.build();
  }
  dispose() {
    this.root.traverse(o => { if (o.geometry && !o.geometry._shared) o.geometry.dispose();
      if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => m.dispose()); });
    this.root.removeFromParent();
  }
  mat(c, o) {
    o = o || {}; const m = new THREE.MeshPhysicalMaterial(Object.assign({ color: c instanceof THREE.Color ? c : color(c, '#cccccc'), roughness: 0.55, metalness: 0, clearcoat: 0.25, clearcoatRoughness: 0.35, sheen: 0, envMapIntensity: 0.9 }, o));
    return m;
  }
  add(parent, geo, mat, x, y, z) { const m = new THREE.Mesh(geo, mat); m.position.set(x || 0, y || 0, z || 0); parent.add(m); return m; }

  build() {
    const L = this.look, A = L.archetype, B = L.body, s = this;
    const P = color(L.primary, '#FFC93C'), S2 = color(L.secondary, '#FF8A5B'), SK = color(L.skin, '#F6D3B3'), HR = color(L.hair, '#3a2a20');
    const robot = A === 'robot', human = A === 'human', animal = A === 'animal', fantasy = A === 'fantasy', cartoon = A === 'cartoon';
    const fabric = { roughness: 0.78, sheen: 0.8, sheenRoughness: 0.5, clearcoat: 0.0 };
    const vinyl = { roughness: 0.42, clearcoat: 0.55, clearcoatRoughness: 0.3, sheen: 0.25, sheenRoughness: 0.6 };
    const metal = { roughness: 0.26, metalness: 0.55, clearcoat: 1, clearcoatRoughness: 0.12, envMapIntensity: 1.3 };
    const M = this.M = {};
    M.skin = this.mat(SK, Object.assign({}, vinyl, { roughness: 0.5, clearcoat: 0.2, sheen: 0.5, sheenColor: shade(SK, 1.15) }));
    M.body = this.mat(P, robot ? metal : fantasy ? Object.assign({}, vinyl, { emissive: shade(P, 0.6), emissiveIntensity: 0.18 }) : animal ? { roughness: 0.82, sheen: 1, sheenColor: shade(P, 1.4), sheenRoughness: 0.4 } : vinyl);
    M.prim = this.mat(P, robot ? metal : human ? fabric : M.body === undefined ? vinyl : vinyl);
    M.sec = this.mat(S2, robot ? Object.assign({}, metal, { metalness: 0.2 }) : human ? fabric : vinyl);
    M.hair = this.mat(HR, { roughness: 0.48, clearcoat: 0.5, clearcoatRoughness: 0.4, sheen: 0.6, sheenColor: shade(HR, 1.8) });
    M.dark = this.mat('#17131f', { roughness: 0.12, clearcoat: 1, clearcoatRoughness: 0.05 });
    M.white = this.mat('#ffffff', { roughness: 0.22, clearcoat: 0.8 });
    M.joint = this.mat('#3a3f4b', { roughness: 0.4, metalness: 0.3, clearcoat: 0.6 });
    M.hl = new THREE.MeshBasicMaterial({ color: 0xffffff });
    M.vc = this.mat('#ffffff', human ? fabric : robot ? metal : animal ? { roughness: 0.82, sheen: 1, sheenColor: shade(P, 1.4) } : vinyl); M.vc.vertexColors = true;
    if (fantasy) { M.vc.emissive = shade(P, 0.5); M.vc.emissiveIntensity = 0.15; }

    // ---- proportions (figure units, total height about 1.0)
    const legLen = (human ? 0.29 : robot ? 0.25 : 0.215) * B.legs * B.height, footH = 0.035, hipY = footH + legLen;
    const torsoH = (human ? 0.27 : 0.25) * B.height, R = (human ? 0.17 : robot ? 0.19 : 0.225) * B.head, TR = (human ? 0.125 : 0.15) * B.build * (cartoon || animal ? 1.05 : 1);
    const y0 = hipY - 0.06, shoulderY = hipY + torsoH * 0.82, headY = hipY + torsoH + 0.02 + R * 0.92;
    Object.assign(this, { legLen, hipY, torsoH, R, TR, y0, shoulderY, headY, H: headY + R * (robot ? 1.15 : 1.05) });
    this.upL = 0.165 * (human ? 1.05 : 1); this.foreL = 0.155 * (human ? 1.05 : 1);

    const body = this.body = new THREE.Group(); this.root.add(body);
    // soft contact shadow
    const sh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: shadowTex(), transparent: true, depthWrite: false, opacity: 0.8 }));
    sh.rotation.x = -Math.PI / 2; sh.position.y = 0.003; sh.scale.set(0.5 * B.build, 0.4, 1); sh.renderOrder = -1; this.root.add(sh); this.shadow = sh;

    // ---- torso (lathe, vertex-painted outfit)
    const torsoH2 = shoulderY + 0.06 - y0;
    const kind = human ? 'human' : robot ? 'robot' : 'round';
    const outfit = L.outfit, front = (v) => Math.atan2(v.x, v.z);   // angle around the body, 0 = front
    const uOf = v => (v.y) / torsoH2;
    let torsoGeo;
    if (robot) {
      torsoGeo = roundedBox(TR * 2.1, torsoH2 * 0.92, TR * 1.6, TR * 0.45, 4); torsoGeo.translate(0, torsoH2 * 0.5, 0);
      paint(torsoGeo, P, [{ c: shade(S2, 1), w: (v, n) => n.z > 0.6 && Math.abs(v.x) < TR * 0.62 && Math.abs(v.y - torsoH2 * 0.55) < torsoH2 * 0.22 ? 1 : 0 },
        { c: shade(P, 0.62), w: (v) => smooth(0.06, 0.0, v.y) }]);
    } else {
      torsoGeo = new THREE.LatheGeometry(latheProfile(TR, torsoH2, kind), 120);
      const layers = [];
      const belly = (u0, h, wd) => (v) => { const a = front(v) / wd, u = (uOf(v) - u0) / h; return 1 - smooth(0.75, 1.0, Math.sqrt(a * a + u * u)); };
      if (cartoon || animal || fantasy) layers.push({ c: S2, w: belly(0.42, 0.3, 0.95) });
      if (human || outfit !== 'none') {
        const pants = color(L.pants, outfit === 'suit' ? '#2B2E3A' : outfit === 'hero' ? '#' + shade(P, 0.7).getHexString()
          : outfit === 'sharp' ? '#' + shade(P, 0.92).getHexString() : outfit === 'sport' ? '#' + S2.getHexString() : outfit === 'workwear' ? '#3B3F45'
          : outfit === 'scholar' ? '#5A4B3E' : outfit === 'robe' ? '#' + shade(P, 0.82).getHexString() : '#3E4F75');
        this.pantsColor = outfit === 'dress' ? SK : pants;
        if (outfit !== 'dress') layers.push({ c: pants, w: v => smooth(0.33, 0.29, uOf(v)) });
        if (outfit === 'tee' || outfit === 'none') layers.push({ c: shade(P, 0.8), w: v => uOf(v) > 0.29 && uOf(v) < 0.34 ? 0.7 : 0 });
        if (outfit === 'jacket') layers.push({ c: S2, w: v => uOf(v) > 0.3 && Math.abs(front(v)) < 0.16 + 0.22 * uOf(v) ? 1 : 0 });
        if (outfit === 'sharp') {   // tailored suit: darker lapel edge, crisp shirt V, tie, belt
          layers.push({ c: shade(P, 0.62), w: v => { const u = uOf(v), e = 0.62 * (u - 0.5) / 0.5 + 0.02, a = Math.abs(front(v)); return u > 0.5 && a >= e && a < e + 0.11 ? 1 : 0; } });
          layers.push({ c: color('#101218'), w: v => uOf(v) > 0.315 && uOf(v) < 0.345 ? 1 : 0 });
          layers.push({ c: color('#C9CED8'), w: v => uOf(v) > 0.322 && uOf(v) < 0.338 && Math.abs(front(v)) < 0.06 ? 1 : 0 });
        }
        if (outfit === 'sport') {   // tank top with racer side stripes, scoop neck, white waistband
          layers.push({ c: S2, w: v => uOf(v) > 0.34 && Math.abs(Math.abs(front(v)) - 1.57) < 0.16 ? 1 : 0 });
          layers.push({ c: color('#FFFFFF'), w: v => uOf(v) > 0.34 && Math.abs(Math.abs(front(v)) - 1.57) < 0.05 ? 1 : 0 });
          layers.push({ c: SK, w: v => uOf(v) > 0.86 && Math.abs(front(v)) < 0.55 * (uOf(v) - 0.86) / 0.14 + 0.05 ? 1 : 0 });
          layers.push({ c: color('#F4F4F4'), w: v => uOf(v) > 0.3 && uOf(v) < 0.34 ? 1 : 0 });
        }
        if (outfit === 'workwear') {   // canvas work jacket, hi-vis bands, zip, darker collar
          layers.push({ c: S2, w: v => (uOf(v) > 0.6 && uOf(v) < 0.66) || (uOf(v) > 0.44 && uOf(v) < 0.5) ? 1 : 0 });
          layers.push({ c: color('#E9EEF2'), w: v => (uOf(v) > 0.62 && uOf(v) < 0.64) || (uOf(v) > 0.46 && uOf(v) < 0.48) ? 1 : 0 });
          layers.push({ c: color('#2A2522'), w: v => uOf(v) > 0.33 && Math.abs(front(v)) < 0.022 ? 1 : 0 });
          layers.push({ c: shade(P, 0.7), w: v => uOf(v) > 0.9 ? 1 : 0 });
          layers.push({ c: shade(P, 0.78), w: v => uOf(v) > 0.33 && uOf(v) < 0.37 ? 1 : 0 });
          layers.push({ c: shade(P, 0.82), w: v => uOf(v) > 0.68 && uOf(v) < 0.8 && Math.abs(Math.abs(front(v)) - 0.45) < 0.17 ? 1 : 0 });   // chest pockets
        }
        if (outfit === 'scholar') {   // knit sweater over a collared shirt, ribbed hem
          layers.push({ c: S2, w: v => uOf(v) > 0.7 && Math.abs(front(v)) < 0.6 * (uOf(v) - 0.7) / 0.3 + 0.03 ? 1 : 0 });
          layers.push({ c: color('#7A2E2E'), w: v => uOf(v) > 0.7 && uOf(v) < 0.95 && Math.abs(front(v)) < 0.045 ? 1 : 0 });
          layers.push({ c: shade(P, 0.78), w: v => uOf(v) > 0.3 && uOf(v) < 0.37 && (Math.floor(front(v) * 30) % 2 === 0) ? 1 : 0.55 * (uOf(v) > 0.3 && uOf(v) < 0.37) });
        }
        if (outfit === 'robe') {   // flowing robe: crossed collar, sash
          layers.push({ c: S2, w: v => { const u = uOf(v), f = front(v); return u > 0.62 && Math.abs(f - (u - 0.62) * 1.2 + 0.1) < 0.05 ? 1 : 0; } });
          layers.push({ c: S2, w: v => uOf(v) > 0.39 && uOf(v) < 0.46 ? 1 : 0 });
          layers.push({ c: shade(S2, 0.75), w: v => uOf(v) > 0.415 && uOf(v) < 0.435 ? 1 : 0 });
          layers.push({ c: SK, w: v => uOf(v) > 0.9 && Math.abs(front(v)) < 0.35 ? 1 : 0 });
        }
        if (outfit === 'suit' || outfit === 'sharp') { layers.push({ c: color('#F7F7F2'), w: v => uOf(v) > 0.5 && Math.abs(front(v)) < 0.62 * (uOf(v) - 0.5) / 0.5 + 0.02 ? 1 : 0 });
          layers.push({ c: S2, w: v => uOf(v) > 0.38 && uOf(v) < 0.93 && Math.abs(front(v)) < 0.06 + 0.02 * (0.93 - uOf(v)) ? 1 : 0 }); }
        if (outfit === 'hoodie') layers.push({ c: shade(P, 0.85), w: v => Math.abs(front(v)) < 0.62 && uOf(v) > 0.36 && uOf(v) < 0.55 ? 1 : 0 });
        if (outfit === 'apron') layers.push({ c: S2, w: v => Math.abs(front(v)) < 0.78 && uOf(v) > 0.22 && uOf(v) < 0.8 ? 1 : 0 });
        if (outfit === 'hero') { layers.push({ c: S2, w: v => { const a = front(v) / 0.3, u = (uOf(v) - 0.68) / 0.1; return 1 - smooth(0.85, 1.0, Math.sqrt(a * a + u * u)); } });
          layers.push({ c: color('#FFD54A'), w: v => smooth(0.335, 0.31, uOf(v)) * smooth(0.27, 0.29, uOf(v)) }); }
      }
      M.torso = M.vc.clone(); M.torso.vertexColors = false; M.torso.map = layerTexture(P, layers, torsoH2, TR);
    }
    const torso = this.add(body, torsoGeo, robot ? M.vc : M.torso, 0, y0, 0); this.torso = torso;
    if (human && outfit === 'dress') {
      const sk = new THREE.LatheGeometry([...Array(9)].map((_, i) => { const u = i / 8; return new THREE.Vector2(TR * (0.98 + 0.7 * u * u + 0.15 * u), -u * 0.15 + 0.02); }), 48);
      this.add(body, sk, this.mat(P, Object.assign({}, fabric, { side: THREE.DoubleSide })), 0, hipY + 0.02, 0);
    }
    if (human && outfit === 'robe') {   // long flowing skirt to the ankles + glowing hem trim
      const len = hipY - 0.055, N = 14;
      const pts = [...Array(N + 1)].map((_, i) => { const u = i / N; return new THREE.Vector2(TR * (1.0 + 0.55 * u * u + 0.25 * u), 0.03 - u * len); });
      const skG = new THREE.LatheGeometry(pts, 64), sp = skG.attributes.position;
      for (let i = 0; i < sp.count; i++) { const x = sp.getX(i), z = sp.getZ(i), y = sp.getY(i), a = Math.atan2(x, z), k = 1 + 0.035 * Math.sin(a * 7) * smooth(0.0, -len, y); sp.setX(i, x * k); sp.setZ(i, z * k); }
      skG.computeVertexNormals();
      this.robe = this.add(body, skG, this.mat(P, Object.assign({}, fabric, { side: THREE.DoubleSide, sheen: 1, sheenColor: shade(S2, 1.2) })), 0, hipY, 0);
      const hem = this.add(this.robe, new THREE.TorusGeometry(TR * 1.8, 0.006, 8, 64), new THREE.MeshStandardMaterial({ color: S2, emissive: S2, emissiveIntensity: 0.7, roughness: 0.4 }), 0, 0.03 - len + 0.004, 0);
      hem.rotation.x = Math.PI / 2;
    }
    if (human && outfit === 'sharp') {   // 3D tie: knot + blade in the accent colour
      const tm = this.mat(S2, { roughness: 0.35, clearcoat: 0.8, sheen: 0.6 });
      const knot = this.add(body, new THREE.SphereGeometry(TR * 0.075, 14, 10), tm, 0, shoulderY + 0.012, TR * 0.86); knot.scale.set(1.1, 0.9, 0.6);
      const ts = new THREE.Shape(), w = TR * 0.08, h = torsoH * 0.5;
      ts.moveTo(-w * 0.55, 0); ts.lineTo(w * 0.55, 0); ts.lineTo(w, -h * 0.85); ts.lineTo(0, -h); ts.lineTo(-w, -h * 0.85); ts.lineTo(-w * 0.55, 0);
      const blade = this.add(body, new THREE.ExtrudeGeometry(ts, { depth: 0.004, bevelEnabled: true, bevelSize: 0.002, bevelThickness: 0.002, bevelSegments: 1 }), tm, 0, shoulderY + 0.002, TR * 0.9);
      blade.rotation.x = -0.12;
    }
    if (human && outfit === 'workwear') {   // stand-up collar
      const col = this.add(body, new THREE.CylinderGeometry(R * 0.42, R * 0.5, 0.035, 24, 1, true), this.mat(shade(P, 0.72), Object.assign({}, fabric, { side: THREE.DoubleSide })), 0, shoulderY + 0.045, 0);
      col.scale.z = 0.9;
    }
    if (human && outfit === 'hoodie') { const hood = this.add(body, new THREE.TorusGeometry(TR * 0.62, TR * 0.2, 12, 36), M.prim, 0, shoulderY + 0.035, -0.01); hood.rotation.x = Math.PI / 2 + 0.25; }
    if (human && outfit === 'hero') {   // cape: curved sheet behind the shoulders
      const cg = new THREE.PlaneGeometry(TR * 2.4, torsoH2 + legLen * 0.7, 10, 12), cp = cg.attributes.position;
      for (let i = 0; i < cp.count; i++) { const x = cp.getX(i), y = cp.getY(i), yy = (y + (torsoH2 + legLen * 0.7) / 2) / (torsoH2 + legLen * 0.7);
        const wide = 0.75 + 0.45 * (1 - yy); cp.setX(i, x * wide); cp.setZ(i, -Math.pow(x / (TR * 1.4), 2) * 0.06 * wide + 0.02 * Math.sin(y * 30)); }
      cg.translate(0, -(torsoH2 + legLen * 0.7) / 2, 0); cg.computeVertexNormals();
      const capeG = new THREE.Group(); capeG.position.set(0, shoulderY + 0.03, -TR * 0.78); body.add(capeG); this.cape = capeG;
      const cm = this.mat(S2, Object.assign({}, fabric, { side: THREE.DoubleSide })); this.add(capeG, cg, cm).rotation.x = 0.06;
    }
    // neck
    this.add(body, new THREE.CylinderGeometry(R * 0.28, R * 0.34, 0.07, 16), robot ? M.joint : human ? M.skin : M.body, 0, shoulderY + 0.035, 0);

    // ---- head
    const head = this.head = new THREE.Group(); head.position.set(0, headY - R * 0.85, 0); head.rotation.order = 'YXZ'; body.add(head);
    const skull = this.skull = new THREE.Group(); skull.position.y = R * 0.85; head.add(skull);
    this.face = new THREE.Group(); skull.add(this.face);
    if (robot) this.buildRobotHead(); else this.buildSoftHead();

    // ---- arms + hands (IK every frame)
    const sleeveUp = robot ? M.body : human ? (outfit === 'dress' || outfit === 'sport' ? M.skin : M.prim) : outfit !== 'none' && outfit !== 'apron' ? M.prim : M.body;
    const sleeveFore = robot ? M.joint : human ? (['tee', 'dress', 'apron', 'none', 'sport'].includes(outfit) ? M.skin : M.prim) : M.body;
    const handMat = robot ? this.mat('#4b5160', { roughness: 0.35, metalness: 0.5, clearcoat: 1 }) : human ? M.skin : cartoon ? M.white : animal ? M.body : this.mat(shade(P, 1.1), vinyl);
    const rUp = (human ? 0.034 : robot ? 0.036 : 0.047) * B.build, rFore = (human ? 0.03 : robot ? 0.03 : 0.042) * B.build;
    this.arms = [1, -1].map(sd => {
      const a = { sd, S: new THREE.Vector3(sd * (TR * (human ? 1.0 : 0.88) + rUp * 0.4), shoulderY, 0) };
      a.shoulder = this.add(body, new THREE.SphereGeometry(rUp * 1.12, 20, 14), sleeveUp);
      a.up = this.add(body, unitCyl(rUp * 0.92, rUp * 1.05), sleeveUp); a.up.geometry._shared = true;
      a.elbow = this.add(body, new THREE.SphereGeometry(rUp * (human && outfit === 'scholar' ? 1.08 : 0.93), 16, 12),
        human && outfit === 'tee' ? M.skin : human && outfit === 'scholar' ? this.mat(shade(S2, 0.62), { roughness: 0.9, sheen: 0.6 }) : sleeveFore);
      a.fore = this.add(body, human && outfit === 'robe' ? unitCyl(rFore * 1.05, rFore * 1.9) : unitCyl(rFore * 0.9, rFore),
        human && outfit === 'robe' ? this.mat(P, Object.assign({}, fabric, { side: THREE.DoubleSide })) : sleeveFore); a.fore.geometry._shared = true;
      if (human && outfit === 'workwear') { a.band = this.add(body, unitCyl(rUp * 1.08, rUp * 1.1), M.sec); a.band.geometry._shared = true; a.bandAt = [0.5, 0.66]; }
      if (human && outfit === 'robe') { a.band = this.add(body, unitCyl(rFore * 1.92, rFore * 1.95), this.mat(S2, { roughness: 0.5, emissive: S2, emissiveIntensity: 0.25 })); a.band.geometry._shared = true; a.bandOnFore = [0.93, 1.0]; }
      if (human && outfit === 'tee') { a.cuff = this.add(body, unitCyl(rUp * 1.22, rUp * 1.25), M.prim); a.cuff.geometry._shared = true; }
      a.hand = this.buildHand(sd, handMat, robot ? 0.9 : human ? 0.82 : cartoon ? 1.12 : 1, animal && L.species === 'owl');
      body.add(a.hand.g);
      a.cur = { W: a.S.clone().add(new THREE.Vector3(sd * 0.04, -0.3, 0.02)), F: new THREE.Vector3(0, -1, 0), N: new THREE.Vector3(-sd, 0, 0), f: [0.4, 0.5, 0.6], ts: 0.6, tt: 0.3, pole: new THREE.Vector3(sd * 0.5, -0.4, -0.7) };
      return a;
    });
    // ---- legs
    const legMat = robot ? M.joint : human ? this.mat(this.pantsColor || '#3E4F75', fabric) : M.body;
    const shoeC = { suit: '#1d1d24', sharp: '#14151b', hero: S2, sport: P, workwear: '#5A3A22', scholar: '#6B4A2E', robe: '#D9CBB8' }[outfit] || '#F5F5F2';
    const shoeMat = robot ? this.mat(shade(P, 0.7), metal) : human ? this.mat(shoeC, { roughness: outfit === 'sharp' ? 0.25 : 0.5, clearcoat: outfit === 'sharp' ? 1 : 0.5 }) : cartoon ? M.sec : animal ? this.mat(shade(P, 0.85), { roughness: 0.8, sheen: 1, sheenColor: shade(P, 1.3) }) : M.sec;
    const solC = { suit: '#111', sharp: '#0b0b0e', sport: '#FFFFFF', workwear: '#2a1d14', scholar: '#3a2a1c', robe: '#B9A88F' }[outfit];
    const solMat = this.mat(human ? (solC || shade(S2, 0.9)) : '#2a2a33', { roughness: 0.7 });
    const shinMat = human && outfit === 'sport' ? M.skin : null, boot = human && outfit === 'workwear' ? 1.18 : 1;
    this.legs = [1, -1].map(sd => {
      const hip = new THREE.Group(); hip.position.set(sd * TR * (human || robot ? 0.48 : 0.5), hipY, 0); body.add(hip);
      const rT = (human ? 0.042 : robot ? 0.044 : 0.06) * B.build, rS = rT * (human || robot ? 0.86 : 0.92), tl = legLen * 0.5;
      this.add(hip, new THREE.SphereGeometry(rT, 16, 12), legMat);
      const th = this.add(hip, new THREE.CylinderGeometry(rT * 0.95, rT, tl, 16), legMat, 0, -tl / 2, 0);
      const knee = new THREE.Group(); knee.position.y = -tl; hip.add(knee);
      this.add(knee, new THREE.SphereGeometry(rT * 0.92, 16, 12), robot ? this.mat(S2, metal) : legMat);
      this.add(knee, new THREE.CylinderGeometry(rS, rS * 0.92, tl - 0.01, 16), robot ? this.mat(shade(P, 0.9), metal) : shinMat || legMat, 0, -(tl - 0.01) / 2, 0);
      if (shinMat) this.add(knee, new THREE.CylinderGeometry(rS * 0.98, rS * 0.98, tl * 0.18, 16), this.mat('#FFFFFF', fabric), 0, -(tl - 0.01) + tl * 0.12, 0);   // sport socks
      if (boot > 1) this.add(knee, new THREE.CylinderGeometry(rS * 1.12, rS * 1.18, tl * 0.3, 16), shoeMat, 0, -(tl - 0.01) + tl * 0.13, 0);      // boot shaft
      const ankle = new THREE.Group(); ankle.position.y = -(tl - 0.012); knee.add(ankle);
      const shoe = this.add(ankle, new THREE.SphereGeometry(1, 24, 16), shoeMat, 0, -footH * 0.55, rS * 0.9);
      shoe.scale.set(rT * 1.35 * boot, footH * 0.95 * boot, rT * 2.1 * (boot > 1 ? 1.06 : 1));
      if (!animal) { const sole = this.add(ankle, new THREE.SphereGeometry(1, 24, 10, 0, TAU, Math.PI / 2, Math.PI / 2), solMat, 0, -footH * 0.5, rS * 0.9); sole.scale.set(rT * 1.4, footH * 0.6, rT * 2.15); }
      else { [-1, 0, 1].forEach(k => this.add(ankle, new THREE.SphereGeometry(rT * 0.32, 10, 8), this.mat(shade(S2, 0.95), vinyl), k * rT * 0.55, -footH * 0.75, rS * 0.9 + rT * 1.9)); }
      return { hip, knee, ankle, sd };
    });
    // ---- tails / extras
    if (animal) this.buildTail(L.species, P, S2);
    if (fantasy) {
      this.flies = [0, 1, 2, 3, 4].map(i => { const f = glowSprite(color(L.secondary, '#FFE7A3'), 0.07, 0.9); this.root.add(f); return { f, ph: i * 1.3, r: 0.32 + (i % 2) * 0.1, h: 0.35 + i * 0.12 }; });
    }
    this.buildAccessory();
    this.root.traverse(o => { if (o.isMesh) o.frustumCulled = false; });
  }

  buildSoftHead() {
    const L = this.look, A = L.archetype, R = this.R, M = this.M, sk = this.skull, F = this.face;
    const P = color(L.primary, '#FFC93C'), S2 = color(L.secondary, '#FF8A5B'), SK = color(L.skin, '#F6D3B3');
    const human = A === 'human', animal = A === 'animal', sp = L.species, cartoon = A === 'cartoon', fantasy = A === 'fantasy';
    sk.scale.set(1.05, human ? 1.0 : 0.95, 0.98);
    const hg = new THREE.SphereGeometry(R, 64, 44);
    const headBase = human ? SK : P, layers = [];
    if (animal && sp === 'owl') [-1, 1].forEach(sd => layers.push({ c: S2, w: v => { const dx = v.x - sd * R * 0.36, dy = v.y - R * 0.04; return v.z > 0 ? 1 - smooth(R * 0.33, R * 0.4, Math.sqrt(dx * dx + dy * dy)) : 0; } }));
    if (animal && (sp === 'cat' || sp === 'fox' || sp === 'bunny')) layers.push({ c: S2, w: v => v.z > 0 ? 1 - smooth(R * 0.4, R * 0.5, Math.hypot(v.x * 0.9, v.y + R * 0.38)) : 0 });
    if (fantasy) layers.push({ c: shade(P, 1.25, 0.8), w: v => v.z > 0 ? 1 - smooth(R * 0.55, R * 0.85, Math.hypot(v.x, v.y + R * 0.1)) : 0 });
    paint(hg, headBase, layers);
    const headMat = human ? M.skin.clone() : M.body.clone(); headMat.vertexColors = true; headMat.color.set(0xffffff);
    this.add(sk, hg, headMat);
    // eyes
    const ex = R * (human ? 0.34 : 0.37), ey = R * (human ? -0.02 : 0.04);
    this.eyes = [1, -1].map(sd => this.buildEye(sd, ex, ey));
    // brows
    if (!(animal && sp === 'owl')) {
      const bm = this.mat(human ? color(L.hair, '#3a2a20') : shade(animal ? P : P, 0.45), { roughness: 0.6 });
      const re = this.eyeR;
      this.brows = [1, -1].map(sd => {
        const g = new THREE.Group(), x = sd * ex, y = ey + re * (L.eyes === 'dot' ? 2.2 : 1.55) + R * 0.03, n = new THREE.Vector3(x, y, Math.sqrt(Math.max(0, R * R - x * x - y * y))).normalize();
        g.position.copy(n).multiplyScalar(R + 0.002); g.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), n); F.add(g);
        const b = this.add(g, new THREE.CapsuleGeometry(R * 0.04, R * 0.2, 4, 10), bm); b.rotation.z = Math.PI / 2; b.scale.z = 0.6;
        return { g, b, sd, y0: g.position.clone(), n };
      });
    }
    // mouth (+ tongue), wrapped on the sphere
    this.mouthMat = new THREE.MeshPhysicalMaterial({ color: 0x4a1f2a, roughness: 0.4, clearcoat: 0.6, polygonOffset: true, polygonOffsetFactor: -2 });
    this.tongueMat = new THREE.MeshPhysicalMaterial({ color: 0xff7f96, roughness: 0.5, polygonOffset: true, polygonOffsetFactor: -3 });
    this.mouthY = animal && sp !== 'owl' ? -R * 0.42 : -R * (human ? 0.4 : 0.33); this.mouthW = R * (human ? 0.2 : 0.24);
    this.mouth = this.add(F, new THREE.BufferGeometry(), this.mouthMat); this.tongue = this.add(F, new THREE.BufferGeometry(), this.tongueMat);
    this.mouth.renderOrder = 2; this.tongue.renderOrder = 3;
    // blush
    const bl = new THREE.MeshBasicMaterial({ color: human ? 0xff8f8f : 0xff7a9a, transparent: true, opacity: 0.5, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 });
    this.blush = [1, -1].map(sd => { const g = new THREE.CircleGeometry(R * 0.11, 24); g.scale(1.25, 0.8, 1); g.translate(sd * R * 0.6, -R * 0.2, 0); wrapSphere(g, R, 0.0015); return this.add(F, g, bl); });
    this.blushMat = bl;
    if (human) {   // nose + ears
      this.add(F, new THREE.SphereGeometry(R * 0.07, 16, 12), M.skin, 0, -R * 0.18, R * 0.985).scale.set(1, 0.85, 0.8);
      [1, -1].forEach(sd => this.add(sk, new THREE.SphereGeometry(R * 0.15, 16, 12), M.skin, sd * R * 0.97, -R * 0.05, 0).scale.set(0.5, 1, 0.8));
      this.buildHair(L.hairStyle);
    }
    if (cartoon) {
      if (L.hairStyle !== 'none' && L.hairStyle !== 'bald') {   // a cute curl on top
        const pts = [...Array(14)].map((_, i) => { const a = i / 13 * 4.2; const r = 0.06 * R + i * 0.012 * R; return new THREE.Vector3(Math.sin(a) * r * 0.6, R * 0.95 + i * 0.022 * R + Math.cos(a) * r * 0.5, Math.cos(a) * r * 0.4); });
        this.add(sk, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 40, R * 0.045, 10), M.body);
      }
      [1, -1].forEach(sd => this.add(sk, new THREE.SphereGeometry(R * 0.22, 20, 14), M.body, sd * R * 0.82, R * 0.62, -R * 0.05).scale.set(1, 1, 0.55));
    }
    if (animal) this.buildAnimalHead(sp, P, S2);
    if (fantasy) {
      const leafS = new THREE.Shape(); leafS.moveTo(0, 0); leafS.quadraticCurveTo(R * 0.22, R * 0.28, 0, R * 0.62); leafS.quadraticCurveTo(-R * 0.22, R * 0.28, 0, 0);
      const lg = new THREE.ExtrudeGeometry(leafS, { depth: R * 0.015, bevelEnabled: true, bevelSize: R * 0.012, bevelThickness: R * 0.012, bevelSegments: 2, curveSegments: 10 });
      const lm = this.mat(shade(P, 0.78, 1.2), { roughness: 0.5, clearcoat: 0.6, side: THREE.DoubleSide, emissive: shade(P, 0.3), emissiveIntensity: 0.2 });
      const lm2 = this.mat(S2, { roughness: 0.4, clearcoat: 0.6, emissive: S2, emissiveIntensity: 0.25 });
      [-2, -1, 0, 1, 2].forEach((k, i) => { const g = new THREE.Group(); const a = k * 0.42; g.position.set(Math.sin(a) * R * 0.75, R * 0.66, Math.cos(a) * R * 0.25 - R * 0.05);
        g.rotation.set(-0.35, 0, -k * 0.38); sk.add(g); this.add(g, lg, i === 2 ? lm2 : lm).scale.setScalar(i === 2 ? 1.25 : 0.95 - Math.abs(k) * 0.08); });
      [1, -1].forEach(sd => { const e = this.add(sk, new THREE.ConeGeometry(R * 0.12, R * 0.42, 14), M.body, sd * R * 0.98, R * 0.12, -R * 0.05); e.rotation.z = -sd * 1.15; e.scale.z = 0.5; });
      const glow = glowSprite(color(L.secondary, '#FFE7A3'), R * 2.6, 0.25); glow.position.set(0, 0, -R * 0.3); sk.add(glow); this.aura = glow;
    }
  }

  buildEye(sd, ex, ey) {
    const L = this.look, R = this.R, st = L.eyes, F = this.face, M = this.M;
    const re = this.eyeR = R * ({ round: 0.2, sparkle: 0.23, bean: 0.12, sleepy: 0.12, dot: 0.065 }[st] || 0.15) * (L.archetype === 'cartoon' ? 1.08 : 1);
    const x = sd * ex, y = ey, n = new THREE.Vector3(x, y, Math.sqrt(Math.max(0, R * R - x * x - y * y))).normalize();
    const g = new THREE.Group(); g.position.copy(n).multiplyScalar(R - re * 0.12); g.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), n); F.add(g);
    const inner = new THREE.Group(); g.add(inner); const look = new THREE.Group(); inner.add(look);
    const irisC = color(L.eyeColor, '#3A2A22');
    if (st === 'round' || st === 'sparkle') {
      const sc = this.add(inner, new THREE.SphereGeometry(re, 32, 20), M.white); sc.scale.set(st === 'sparkle' ? 0.9 : 0.92, 1.08, 0.5);
      const ir = this.add(look, new THREE.SphereGeometry(re * (st === 'sparkle' ? 0.74 : 0.6), 28, 18), this.mat(irisC, { roughness: 0.2, clearcoat: 1 }), 0, -re * 0.04, re * 0.36); ir.scale.set(0.95, 1.08, 0.32);
      const pu = this.add(look, new THREE.SphereGeometry(re * (st === 'sparkle' ? 0.42 : 0.34), 24, 16), M.dark, 0, -re * 0.04, re * 0.46); pu.scale.set(1, 1.08, 0.3);
      this.add(look, new THREE.CircleGeometry(re * (st === 'sparkle' ? 0.24 : 0.2), 18), M.hl, -re * 0.24, re * 0.26, re * 0.6);
      this.add(look, new THREE.CircleGeometry(re * 0.09, 12), M.hl, re * 0.22, -re * 0.24, re * 0.6);
      if (st === 'sparkle') this.add(look, new THREE.CircleGeometry(re * 0.06, 10), M.hl, re * 0.3, re * 0.3, re * 0.6);
    } else if (st === 'dot') {
      this.add(look, new THREE.SphereGeometry(re, 18, 12), M.dark).scale.set(0.9, 1.1, 0.45);
      this.add(look, new THREE.CircleGeometry(re * 0.3, 10), M.hl, -re * 0.3, re * 0.35, re * 0.48);
    } else {   // bean / sleepy
      this.add(look, new THREE.SphereGeometry(re, 28, 18), M.dark).scale.set(0.8, 1.12, 0.42);
      this.add(look, new THREE.CircleGeometry(re * 0.3, 14), M.hl, -re * 0.25, re * 0.42, re * 0.45);
      this.add(look, new THREE.CircleGeometry(re * 0.13, 10), M.hl, re * 0.22, -re * 0.3, re * 0.44);
    }
    // happy arc (^) and lid line
    const arcR = re * 0.82, arc = new THREE.TubeGeometry(new THREE.CatmullRomCurve3([...Array(11)].map((_, i) => { const a = Math.PI * (0.08 + 0.84 * i / 10); return new THREE.Vector3(Math.cos(a) * arcR, Math.sin(a) * arcR * 0.75 - arcR * 0.3, re * 0.25); })), 24, re * 0.17, 8, false);
    const am = this.add(g, arc, M.dark); am.visible = false;
    return { g, inner, look, arc: am, sd, base: g.position.clone() };
  }

  buildHair(style) {
    const R = this.R, sk = this.skull, M = this.M;
    if (style === 'bald' || style === 'none') return;
    const cap = this.add(sk, new THREE.SphereGeometry(R * 1.055, 48, 24, 0, TAU, 0, style === 'long' ? 1.95 : 1.62), M.hair); cap.rotation.x = -0.42;
    if (style === 'quiff') {
      const q = this.add(sk, new THREE.SphereGeometry(R * 0.42, 24, 16), M.hair, R * 0.12, R * 0.92, R * 0.42); q.scale.set(1.3, 0.62, 0.8); q.rotation.set(-0.5, 0, -0.25);
      const q2 = this.add(sk, new THREE.SphereGeometry(R * 0.3, 20, 14), M.hair, -R * 0.25, R * 0.86, R * 0.38); q2.scale.set(1.2, 0.55, 0.8); q2.rotation.z = 0.3;
    } else if (style === 'short' || style === 'ponytail' || style === 'bun') {
      [-0.5, -0.15, 0.2, 0.55].forEach((x, i) => { const f = this.add(sk, new THREE.SphereGeometry(R * 0.24, 18, 12), M.hair, x * R, R * 0.72 - Math.abs(x) * R * 0.12, R * 0.6); f.scale.set(1.2, 0.55, 0.7); f.rotation.z = -x * 0.8; f.rotation.x = -0.6; });
    }
    if (style === 'long') {
      const back = this.add(sk, new THREE.CapsuleGeometry(R * 0.78, R * 0.6, 8, 24), M.hair, 0, -R * 0.45, -R * 0.28); back.scale.set(1.12, 1, 0.6);
      [-1, 1].forEach(sd => { const s = this.add(sk, new THREE.CapsuleGeometry(R * 0.2, R * 0.75, 6, 12), M.hair, sd * R * 0.88, -R * 0.38, R * 0.05); s.rotation.z = sd * 0.12; });
      [-0.4, 0, 0.4].forEach(x => { const f = this.add(sk, new THREE.SphereGeometry(R * 0.3, 18, 12), M.hair, x * R, R * 0.7, R * 0.6); f.scale.set(1.2, 0.5, 0.65); f.rotation.x = -0.5; });
    }
    if (style === 'bun') this.add(sk, new THREE.SphereGeometry(R * 0.36, 24, 16), M.hair, 0, R * 1.05, -R * 0.35);
    if (style === 'ponytail') { const p = this.add(sk, new THREE.CapsuleGeometry(R * 0.2, R * 0.7, 6, 12), M.hair, 0, R * 0.1, -R * 1.12); p.rotation.x = 0.35; this.ponytail = p; }
    if (style === 'curly') for (let i = 0; i < 18; i++) { const a = i / 18 * TAU, b = 0.35 + (i % 3) * 0.28;
      this.add(sk, new THREE.SphereGeometry(R * 0.24, 14, 10), M.hair, Math.sin(a) * Math.sin(b) * R * 1.0, Math.cos(b) * R * 0.95 + R * 0.05, Math.cos(a) * Math.sin(b) * R * 0.95 - R * 0.08); }
    if (style === 'spiky') for (let i = 0; i < 9; i++) { const a = (i / 9 - 0.5) * 2.6, c = this.add(sk, new THREE.ConeGeometry(R * 0.17, R * 0.5, 12), M.hair);
      c.position.set(Math.sin(a) * R * 0.7, R * 0.82 - Math.abs(a) * R * 0.1, Math.cos(a) * R * 0.15 - R * 0.1); c.rotation.set(-0.5 - (i % 2) * 0.3, 0, -a * 0.6); }
  }

  buildAnimalHead(sp, P, S2) {
    const R = this.R, sk = this.skull, M = this.M;
    const inner = this.mat(new THREE.Color('#FFB3C1'), { roughness: 0.6 });
    const ear = (sd, geo, x, y, z, rz, rx, sx, mat) => { const e = this.add(sk, geo, mat || M.body, sd * x, y, z); e.rotation.set(rx || 0, 0, -sd * rz); if (sx) e.scale.set(sx[0], sx[1], sx[2]); return e; };
    if (sp === 'cat' || sp === 'fox') {
      const big = sp === 'fox' ? 1.25 : 1;
      [1, -1].forEach(sd => { const g = new THREE.Group(); g.position.set(sd * R * 0.58, R * 0.68, -R * 0.02); g.rotation.set(-0.15, 0, -sd * 0.42); sk.add(g);
        this.add(g, new THREE.ConeGeometry(R * 0.3 * big, R * 0.58 * big, 4, 1), M.body, 0, R * 0.2 * big, 0).scale.set(1, 1, 0.45);
        const inn = this.add(g, new THREE.ConeGeometry(R * 0.18 * big, R * 0.4 * big, 4, 1), sp === 'fox' ? this.mat(S2, { roughness: 0.8 }) : inner, 0, R * 0.17 * big, R * 0.05); inn.scale.set(1, 1, 0.3);
        g.children.forEach(c => c.rotation.y = Math.PI / 4); });
    } else if (sp === 'bear') {
      [1, -1].forEach(sd => { ear(sd, new THREE.SphereGeometry(R * 0.26, 20, 14), R * 0.7, R * 0.68, -R * 0.05, 0, 0, [1, 1, 0.6]);
        ear(sd, new THREE.SphereGeometry(R * 0.15, 16, 12), R * 0.71, R * 0.67, R * 0.06, 0, 0, [1, 1, 0.4], this.mat(S2, { roughness: 0.8 })); });
    } else if (sp === 'bunny') {
      [1, -1].forEach(sd => { const g = new THREE.Group(); g.position.set(sd * R * 0.38, R * 0.78, -R * 0.05); g.rotation.set(-0.2, 0, -sd * 0.2); sk.add(g); this.bunnyEars = (this.bunnyEars || []).concat(g);
        this.add(g, new THREE.CapsuleGeometry(R * 0.16, R * 0.75, 6, 14), M.body, 0, R * 0.5, 0).scale.set(1, 1, 0.5);
        this.add(g, new THREE.CapsuleGeometry(R * 0.09, R * 0.6, 6, 12), inner, 0, R * 0.5, R * 0.06).scale.set(1, 1, 0.3); });
    } else if (sp === 'owl') {
      [1, -1].forEach(sd => { const t = this.add(sk, new THREE.ConeGeometry(R * 0.14, R * 0.42, 12), M.body, sd * R * 0.62, R * 0.8, -R * 0.02); t.rotation.z = -sd * 0.55; t.scale.z = 0.5; });
      const beak = this.add(this.face, new THREE.ConeGeometry(R * 0.09, R * 0.24, 14), this.mat('#F2A93B', { roughness: 0.35, clearcoat: 0.8 }), 0, -R * 0.2, R * 1.0); beak.rotation.x = Math.PI / 2 + 0.55;
      this.mouthY = -R * 0.43; this.mouthW = R * 0.12;
      // a little belly feather pattern
      for (let i = 0; i < 6; i++) { const a = (i % 3 - 1) * 0.42, yy = this.hipY + this.torsoH * (0.32 + Math.floor(i / 3) * 0.17);
        const v = this.add(this.body, new THREE.TorusGeometry(this.TR * 0.12, this.TR * 0.02, 6, 16, Math.PI), this.mat(shade(S2, 0.8), { roughness: 0.8 }), Math.sin(a) * this.TR * 0.98, yy, Math.cos(a) * this.TR * 1.0); v.rotation.set(0, a, Math.PI); }
    }
    if (sp !== 'owl') {   // muzzle + nose
      const mz = this.add(sk, new THREE.SphereGeometry(R * 0.3, 24, 16), this.mat(S2, { roughness: 0.75, sheen: 0.8, sheenColor: new THREE.Color(0xffffff) }), 0, -R * 0.3, R * 0.8); mz.scale.set(1.15, 0.78, 0.7);
      this.add(sk, new THREE.SphereGeometry(R * 0.085, 16, 12), M.dark, 0, -R * 0.2, R * 1.0).scale.set(1.3, 0.85, 0.8);
      this.mouthZ = 0.06;
      if (sp === 'cat') [1, -1].forEach(sd => [0, 1].forEach(k => { const w = this.add(sk, new THREE.CylinderGeometry(R * 0.006, R * 0.006, R * 0.42, 4), M.dark, sd * R * 0.42, -R * 0.3 - k * R * 0.06, R * 0.83); w.rotation.z = Math.PI / 2 + sd * (k ? -0.12 : 0.08); }));
    }
  }

  buildTail(sp, P, S2) {
    const M = this.M, b = this.body, y = this.hipY + 0.02, z = -this.TR * 0.9;
    const g = new THREE.Group(); g.position.set(0, y, z); b.add(g); this.tail = g;
    if (sp === 'cat') { const pts = [...Array(9)].map((_, i) => new THREE.Vector3(Math.sin(i * 0.5) * 0.02, i * 0.03, -i * 0.012 - Math.pow(i / 8, 2) * 0.05)); this.add(g, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 30, 0.018, 10), M.body); }
    else if (sp === 'fox') { const t = this.add(g, new THREE.SphereGeometry(0.06, 20, 14), M.body, 0, 0.05, -0.08); t.scale.set(0.8, 1.6, 0.8); t.rotation.x = -0.9;
      const tip = this.add(g, new THREE.SphereGeometry(0.035, 16, 12), this.mat(S2, { roughness: 0.8 }), 0, 0.11, -0.15); tip.scale.set(1, 1.3, 1); }
    else if (sp === 'bunny') this.add(g, new THREE.SphereGeometry(0.04, 16, 12), this.mat('#ffffff', { roughness: 0.9, sheen: 1 }));
    else if (sp === 'bear') this.add(g, new THREE.SphereGeometry(0.03, 14, 10), M.body);
    else if (sp === 'owl') [-1, 0, 1].forEach(k => { const f = this.add(g, new THREE.CapsuleGeometry(0.018, 0.06, 4, 8), M.body, k * 0.025, -0.02, -0.02); f.rotation.set(-1.0, 0, k * 0.4); });
  }

  buildRobotHead() {
    const L = this.look, R = this.R, sk = this.skull, M = this.M, F = this.face;
    const P = color(L.primary, '#7FC8C9'), S2 = color(L.secondary, '#F25F5C'), EC = color(L.eyeColor, '#9DF7FF');
    const w = R * 2.05, h = R * 1.7, d = R * 1.6;
    this.add(sk, roundedBox(w, h, d, R * 0.42, 5), M.body);
    const scr = this.add(sk, roundedBox(w * 0.8, h * 0.62, R * 0.2, R * 0.2, 4), this.mat('#0d1420', { roughness: 0.08, clearcoat: 1, clearcoatRoughness: 0.03, metalness: 0.3 }), 0, -R * 0.02, d / 2 - R * 0.06);
    this.screenZ = d / 2 + R * 0.05;
    F.position.z = 0;
    [1, -1].forEach(sd => { const e = this.add(sk, new THREE.CylinderGeometry(R * 0.28, R * 0.28, R * 0.16, 28), M.sec, sd * (w / 2 + R * 0.04), 0, 0); e.rotation.z = Math.PI / 2;
      this.add(sk, new THREE.CylinderGeometry(R * 0.14, R * 0.14, R * 0.2, 20), this.mat(shade(S2, 0.7), { roughness: 0.3, metalness: 0.4 }), sd * (w / 2 + R * 0.1), 0, 0).rotation.z = Math.PI / 2; });
    this.add(sk, new THREE.CylinderGeometry(R * 0.03, R * 0.03, R * 0.4, 10), M.joint, 0, h / 2 + R * 0.18, 0);
    const bulb = this.add(sk, new THREE.SphereGeometry(R * 0.11, 18, 12), new THREE.MeshStandardMaterial({ color: S2, emissive: S2, emissiveIntensity: 1.2, roughness: 0.3 }), 0, h / 2 + R * 0.42, 0);
    this.bulb = glowSprite(S2, R * 0.9, 0.7); bulb.add(this.bulb);
    // emissive face on the screen
    const eyeMat = new THREE.MeshBasicMaterial({ color: EC }); this.eyeGlowMat = eyeMat;
    const re = this.eyeR = R * 0.16;
    this.eyes = [1, -1].map(sd => {
      const g = new THREE.Group(); g.position.set(sd * R * 0.4, R * 0.06, this.screenZ); F.add(g);
      const inner = new THREE.Group(); g.add(inner); const look = new THREE.Group(); inner.add(look);
      const sh = new THREE.Shape(); const ew = re * 0.75, eh = re * 1.05, r = re * 0.6;
      sh.moveTo(-ew + r, -eh); sh.lineTo(ew - r, -eh); sh.quadraticCurveTo(ew, -eh, ew, -eh + r); sh.lineTo(ew, eh - r); sh.quadraticCurveTo(ew, eh, ew - r, eh); sh.lineTo(-ew + r, eh); sh.quadraticCurveTo(-ew, eh, -ew, eh - r); sh.lineTo(-ew, -eh + r); sh.quadraticCurveTo(-ew, -eh, -ew + r, -eh);
      this.add(look, new THREE.ShapeGeometry(sh, 10), eyeMat); const gl = glowSprite(EC, re * 4.2, 0.55); gl.position.z = 0.002; look.add(gl);
      const arcR = re * 0.8, arc = new THREE.TubeGeometry(new THREE.CatmullRomCurve3([...Array(11)].map((_, i) => { const a = Math.PI * (0.08 + 0.84 * i / 10); return new THREE.Vector3(Math.cos(a) * arcR, Math.sin(a) * arcR * 0.75 - arcR * 0.3, 0); })), 24, re * 0.2, 8, false);
      const am = this.add(g, arc, eyeMat); am.visible = false;
      return { g, inner, look, arc: am, sd, base: g.position.clone(), flat: true };
    });
    this.mouthMat = new THREE.MeshBasicMaterial({ color: EC }); this.tongueMat = new THREE.MeshBasicMaterial({ color: shade(EC, 0.6) });
    this.mouthY = -R * 0.36; this.mouthW = R * 0.22; this.flatMouth = true;
    this.mouth = this.add(F, new THREE.BufferGeometry(), this.mouthMat); this.tongue = this.add(F, new THREE.BufferGeometry(), this.tongueMat); this.tongue.visible = false;
    const bl = new THREE.MeshBasicMaterial({ color: 0xff6f9a, transparent: true, opacity: 0.5 });
    this.blush = [1, -1].map(sd => this.add(F, new THREE.CircleGeometry(R * 0.08, 18).scale(1.4, 0.7, 1), bl, sd * R * 0.66, -R * 0.2, this.screenZ)); this.blushMat = bl;
    // chest light
    const cl = this.add(this.body, new THREE.CircleGeometry(this.TR * 0.22, 24), new THREE.MeshBasicMaterial({ color: EC }), 0, this.y0 + (this.shoulderY + 0.06 - this.y0) * 0.55, this.TR * 0.81);
    const g2 = glowSprite(EC, this.TR * 1.0, 0.35); g2.position.z = 0.01; cl.add(g2); this.chestLight = g2;
  }

  buildHand(sd, mat, k, wing) {
    const g = new THREE.Group(), rh = 0.042 * k * this.look.body.build, ts = -sd;
    const palm = this.add(g, new THREE.SphereGeometry(rh, 24, 16), mat); palm.scale.set(wing ? 0.8 : 1.0, wing ? 1.5 : 1.0, 0.62);
    const fg = new THREE.CapsuleGeometry(rh * (wing ? 0.32 : 0.36), rh * (wing ? 1.1 : 0.72), 4, 10);
    const f = [-1, 0, 1].map(i => { const j = new THREE.Group(); j.position.set(i * rh * 0.55, rh * (wing ? 1.1 : 0.72) - Math.abs(i) * rh * 0.1, 0); g.add(j);
      const m = this.add(j, fg, mat, 0, rh * (wing ? 0.6 : 0.42), 0); m.scale.z = 0.85; j.rotation.z = -i * 0.08; return j; });
    const tb = new THREE.Group(); tb.position.set(ts * rh * 0.7, -rh * 0.05, rh * 0.18); g.add(tb);
    const tt = new THREE.Group(); tb.add(tt); this.add(tt, new THREE.CapsuleGeometry(rh * 0.36, rh * 0.55, 4, 10), mat, 0, rh * 0.4, 0);
    return { g, f, tb, tt, ts, rh, props: new THREE.Group() };
  }

  buildAccessory() {
    const L = this.look, acc = L.accessory, R = this.R, sk = this.skull, M = this.M, A = L.archetype;
    const S2 = color(L.secondary, '#FF8A5B'), P = color(L.primary, '#FFC93C');
    const robot = A === 'robot', top = robot ? R * 0.85 : R * (A === 'human' ? 0.98 : 0.92);
    const am = this.mat(robot ? P : S2, { roughness: 0.55, clearcoat: 0.4, sheen: 0.5 });
    const has = k => acc.indexOf(k) >= 0;
    if (has('hard hat')) {   // safety helmet: shell, ridge, full brim
      const hh = new THREE.Group(); hh.position.set(0, top * 0.5, 0); hh.rotation.x = -0.1; sk.add(hh);
      const hm = this.mat('#F5B82E', { roughness: 0.32, clearcoat: 1, clearcoatRoughness: 0.15 });
      const dome = this.add(hh, new THREE.SphereGeometry(R * 1.1, 40, 20, 0, TAU, 0, Math.PI / 2), hm); dome.scale.y = 0.82;
      const brim = this.add(hh, new THREE.CylinderGeometry(R * 1.2, R * 1.24, R * 0.06, 40), hm, 0, R * 0.02, R * 0.06); brim.scale.z = 1.12;
      const ridge = this.add(hh, new THREE.TorusGeometry(R * 1.02, R * 0.06, 8, 32, Math.PI), hm, 0, 0, 0); ridge.rotation.y = Math.PI / 2; ridge.scale.y = 0.86;
      this.add(hh, roundedBox(R * 0.36, R * 0.16, R * 0.05, R * 0.03, 2), this.mat('#ffffff', { roughness: 0.4 }), 0, R * 0.5, R * 0.98).rotation.x = -0.5;
    }
    if (has('hat') && !has('night') && !has('hard hat')) {
      const hat = new THREE.Group(); hat.position.set(0, top * 0.5, 0); hat.rotation.x = -0.12; sk.add(hat);
      const dome = this.add(hat, new THREE.SphereGeometry(R * 1.08, 40, 20, 0, TAU, 0, Math.PI / 2), am); dome.scale.y = 0.85;
      const brim = this.add(hat, new THREE.CylinderGeometry(R * 0.7, R * 0.72, R * 0.05, 32, 1, false, -Math.PI / 2, Math.PI), am, 0, 0, R * 0.62); brim.scale.z = 1.1;
      this.add(hat, new THREE.SphereGeometry(R * 0.1, 12, 8), this.mat(shade(S2, 0.7)), 0, R * 0.92, 0);
    }
    if (has('night')) {
      const g = new THREE.Group(); g.position.set(0, top * 0.62, -R * 0.05); g.rotation.set(-0.2, 0, 0.18); sk.add(g);
      const c = this.add(g, new THREE.ConeGeometry(R * 0.9, R * 1.3, 32, 4, true), this.mat(S2, { roughness: 0.85, sheen: 1, side: THREE.DoubleSide }), 0, R * 0.55, 0); c.rotation.z = -0.35; c.position.x = R * 0.2;
      this.add(g, new THREE.TorusGeometry(R * 0.86, R * 0.13, 12, 40), this.mat('#ffffff', { roughness: 0.95, sheen: 1 }), 0, 0, 0).rotation.x = Math.PI / 2;
      this.add(g, new THREE.SphereGeometry(R * 0.18, 16, 12), this.mat('#ffffff', { roughness: 0.95, sheen: 1 }), R * 0.75, R * 0.95, 0);
    }
    if (has('glasses')) {
      const gm = this.mat('#2b2230', { roughness: 0.3, metalness: 0.5, clearcoat: 1 }), lensM = new THREE.MeshPhysicalMaterial({ color: 0xffffff, transparent: true, opacity: 0.18, roughness: 0.05, clearcoat: 1 });
      const er = Math.max(this.eyeR * 1.35, R * 0.2);
      (this.eyes || []).forEach(e => { const g = new THREE.Group(); g.position.copy(e.base); g.quaternion.copy(e.g.quaternion); this.face.add(g);
        this.add(g, new THREE.TorusGeometry(er, R * 0.035, 10, 32), gm, 0, 0, this.eyeR * 0.5); this.add(g, new THREE.CircleGeometry(er, 28), lensM, 0, 0, this.eyeR * 0.48); });
      if (this.eyes) { const a = this.eyes[0].base, b = this.eyes[1].base; const br = this.add(this.face, new THREE.CylinderGeometry(R * 0.025, R * 0.025, Math.abs(a.x - b.x) - er * 2 + R * 0.04, 8), gm, 0, a.y + er * 0.3, a.z + this.eyeR * 0.5); br.rotation.z = Math.PI / 2; }
    }
    if (has('headphone')) {
      const band = this.add(sk, new THREE.TorusGeometry(R * 1.08, R * 0.06, 10, 40, Math.PI), this.mat('#2a2d36', { roughness: 0.4, clearcoat: 0.8 }), 0, 0, -R * 0.05);
      [1, -1].forEach(sd => { const c = this.add(sk, new THREE.CylinderGeometry(R * 0.3, R * 0.3, R * 0.2, 28), am, sd * R * 1.06, 0, -R * 0.05); c.rotation.z = Math.PI / 2;
        this.add(sk, new THREE.CylinderGeometry(R * 0.24, R * 0.24, R * 0.22, 24), this.mat('#2a2d36'), sd * R * 1.1, 0, -R * 0.05).rotation.z = Math.PI / 2; });
      band.rotation.z = 0;
    }
    if (has('headband')) { const hb = this.add(sk, new THREE.TorusGeometry(R * 1.07, R * 0.085, 10, 48), L.outfit === 'sport' ? this.mat(P, { roughness: 0.8, sheen: 1, sheenColor: shade(P, 1.3) }) : am, 0, R * 0.42, 0); hb.rotation.x = Math.PI / 2 - 0.25; hb.scale.set(1, 1, 0.75); }
    if (has('scarf')) {
      const hs = {}; S2.getHSL(hs); const scC = hs.l > 0.78 || hs.s < 0.15 ? (() => { const c = P.clone(), h2 = {}; c.getHSL(h2); c.setHSL((h2.h + 0.5) % 1, 0.55, 0.5); return c; })() : S2;
      const sm = this.mat(scC, { roughness: 0.9, sheen: 1, sheenColor: shade(scC, 1.4) });
      const t = this.add(this.body, new THREE.TorusGeometry(this.TR * 0.62, this.TR * 0.26, 14, 32), sm, 0, this.shoulderY + 0.02, 0); t.rotation.x = Math.PI / 2; t.scale.set(1, 1, 0.8);
      const tail = this.add(this.body, roundedBox(this.TR * 0.36, this.torsoH * 0.5, this.TR * 0.12, this.TR * 0.05, 3), sm, this.TR * 0.32, this.shoulderY - this.torsoH * 0.25, this.TR * 0.95); tail.rotation.set(0.12, 0, 0.12); this.scarfTail = tail;
      [0, 1].forEach(k => this.add(this.body, roundedBox(this.TR * 0.37, this.torsoH * 0.045, this.TR * 0.13, this.TR * 0.02, 2), this.mat(shade(scC, 0.7)), this.TR * 0.32 + k * 0.004, this.shoulderY - this.torsoH * (0.36 + k * 0.1), this.TR * 0.975).rotation.set(0.12, 0, 0.12));
    }
    if (has('leaf') && A !== 'fantasy') { const s = new THREE.Shape(); s.moveTo(0, 0); s.quadraticCurveTo(R * 0.25, R * 0.3, 0, R * 0.7); s.quadraticCurveTo(-R * 0.25, R * 0.3, 0, 0);
      const lf = this.add(sk, new THREE.ShapeGeometry(s, 12), new THREE.MeshStandardMaterial({ color: 0x8dffb0, emissive: 0x3ddc84, emissiveIntensity: 1.1, side: THREE.DoubleSide }), R * 0.1, top * 0.95, 0); lf.rotation.z = -0.4;
      lf.add(glowSprite(0x8dffb0, R * 1.2, 0.6)); }
    if (has('pocket square')) {   // folded pocket square peaking out of the left chest pocket
      const g = new THREE.Group(); g.position.set(-this.TR * 0.5, this.shoulderY - this.torsoH * 0.2, this.TR * 1.06); g.rotation.y = -0.45; g.scale.setScalar(1.5); this.body.add(g);
      const pm = this.mat(S2, { roughness: 0.45, sheen: 1, sheenColor: shade(S2, 1.3), clearcoat: 0.3 });
      [-1, 0, 1].forEach(k => { const c = this.add(g, new THREE.ConeGeometry(this.TR * 0.07, this.TR * 0.17, 4), pm, k * this.TR * 0.07, this.TR * 0.04 + (k ? 0 : this.TR * 0.03), 0); c.scale.z = 0.3; c.rotation.z = -k * 0.25; });
      this.add(g, roundedBox(this.TR * 0.3, this.TR * 0.025, this.TR * 0.03, this.TR * 0.01, 2), this.mat(shade(P, 0.6)), 0, -this.TR * 0.02, 0.002);
    }
    if (has('pendant')) {   // glowing gem on a fine cord
      const gm = new THREE.MeshStandardMaterial({ color: S2, emissive: S2, emissiveIntensity: 0.9, roughness: 0.2, metalness: 0.3 });
      const cord = this.add(this.body, new THREE.TorusGeometry(this.TR * 0.56, 0.0028, 6, 40), this.mat('#C6A35C', { metalness: 0.8, roughness: 0.3 }), 0, this.shoulderY - 0.005, 0.012);
      cord.rotation.x = Math.PI / 2 - 0.55;
      const gem = this.add(this.body, new THREE.OctahedronGeometry(this.TR * 0.12, 0), gm, 0, this.shoulderY - this.torsoH * 0.3, this.TR * 0.98); gem.scale.set(0.8, 1.2, 0.5);
      gem.add(glowSprite(S2, this.TR * 1.2, 0.5)); this.pendant = gem;
    }
    if (has('wristband')) this.arms.forEach(a => { a.wrist = this.add(this.body, unitCyl(this.TR * 0.3, this.TR * 0.3), this.mat(P, { roughness: 0.85, sheen: 1 })); a.wrist.geometry._shared = true; });
    if (has('pin') || has('badge') || has('shield')) {
      const sh = new THREE.Shape(), w = this.TR * 0.22; sh.moveTo(0, -w * 1.2); sh.quadraticCurveTo(w, -w * 0.4, w, w * 0.6); sh.lineTo(0, w * 0.9); sh.lineTo(-w, w * 0.6); sh.quadraticCurveTo(-w, -w * 0.4, 0, -w * 1.2);
      const pin = this.add(this.body, new THREE.ExtrudeGeometry(sh, { depth: 0.006, bevelEnabled: true, bevelSize: 0.003, bevelThickness: 0.003, bevelSegments: 2 }), this.mat(has('shield') ? S2 : '#E8C15A', { metalness: 0.7, roughness: 0.25, clearcoat: 1 }), this.TR * 0.45, this.shoulderY - this.torsoH * 0.22, this.TR * (robot ? 0.8 : 0.83));
      pin.rotation.y = 0.45;
    }
    // little held props go into the figure's right hand (sd = -1)
    const hand = this.arms[1].hand, pg = hand.props; hand.g.add(pg); const rh = hand.rh; let prop = false;
    if (has('piggy')) { prop = true; const pm = this.mat('#FFB0C4', { roughness: 0.4, clearcoat: 0.8 }); const b = this.add(pg, new THREE.SphereGeometry(rh * 1.3, 20, 14), pm, 0, rh * 0.6, rh * 1.3); b.scale.set(1, 0.85, 1.15);
      this.add(pg, new THREE.CylinderGeometry(rh * 0.4, rh * 0.4, rh * 0.3, 14), pm, 0, rh * 0.5, rh * 2.75).rotation.x = Math.PI / 2; }
    if (has('lantern')) { prop = true; this.add(pg, new THREE.CylinderGeometry(rh * 0.6, rh * 0.7, rh * 1.6, 12), new THREE.MeshStandardMaterial({ color: 0xffd27a, emissive: 0xffb43a, emissiveIntensity: 1.4 }), 0, -rh * 1.6, rh * 0.6);
      const gl = glowSprite(0xffc46a, rh * 6, 0.7); gl.position.set(0, -rh * 1.6, rh * 0.6); pg.add(gl); }
    if (has('stopwatch')) { prop = true; const s = this.add(pg, new THREE.CylinderGeometry(rh * 0.9, rh * 0.9, rh * 0.4, 24), this.mat('#e8e8ee', { metalness: 0.7, roughness: 0.2 }), 0, rh * 0.5, rh * 1.1); s.rotation.x = Math.PI / 2;
      this.add(pg, new THREE.CircleGeometry(rh * 0.75, 24), new THREE.MeshBasicMaterial({ color: 0xffffff }), 0, rh * 0.5, rh * 1.32); }
    if (has('book')) { prop = true;   // a hardback held at the side: cover, spine, page block
      const bk = new THREE.Group(); bk.position.set(0, rh * 0.4, rh * 1.15); bk.rotation.set(0, Math.PI / 2, 0.12); pg.add(bk);
      const cover = this.mat('#7A2E2E', { roughness: 0.6, clearcoat: 0.3 });
      this.add(bk, roundedBox(rh * 3.0, rh * 3.9, rh * 0.18, rh * 0.06, 2), cover, 0, 0, rh * 0.42);
      this.add(bk, roundedBox(rh * 3.0, rh * 3.9, rh * 0.18, rh * 0.06, 2), cover, 0, 0, -rh * 0.42);
      this.add(bk, roundedBox(rh * 2.85, rh * 3.75, rh * 0.7, rh * 0.03, 2), this.mat('#F3E9D2', { roughness: 0.9 }), rh * 0.06, 0, 0);
      this.add(bk, roundedBox(rh * 0.2, rh * 3.9, rh * 1.02, rh * 0.06, 2), cover, -rh * 1.48, 0, 0);
      this.add(bk, roundedBox(rh * 0.06, rh * 0.6, rh * 0.03, rh * 0.01, 1), this.mat('#C6A35C', { metalness: 0.8, roughness: 0.3 }), 0.0, rh * 0.8, rh * 0.52); }
    if (has('microphone')) { prop = true; this.add(pg, new THREE.CylinderGeometry(rh * 0.3, rh * 0.24, rh * 2.2, 12), this.mat('#2a2d36'), 0, rh * 0.4, rh * 0.5);
      this.add(pg, new THREE.SphereGeometry(rh * 0.65, 18, 12), this.mat('#FFD54A', { metalness: 0.6, roughness: 0.3 }), 0, rh * 1.7, rh * 0.5); }
    if (has('apron') && A !== 'human') {
      const ap = this.add(this.body, new THREE.SphereGeometry(1, 28, 16, -0.9, 1.8, 0.75, 1.5), this.mat(S2, { roughness: 0.85, sheen: 0.8, side: THREE.DoubleSide }), 0, this.hipY + this.torsoH * 0.25, 0); ap.scale.set(this.TR * 1.08, this.torsoH * 0.6, this.TR * 1.08);
    }
    this.holding = prop;
  }

  // ---------------------------------------------------------------- behaviour API
  setEmotion(e, secs) { if (!EMO[e]) return; if (secs) { this.emotion = e; this.emoUntil = this.t + secs; } else { this.baseEmotion = e; if (this.t >= this.emoUntil) this.emotion = e; } }
  gesture(g, secs) { if (!g || g === 'none' || GDUR[g] === undefined) { this.gest = null; return; } this.gest = { name: g, t0: this.t, dur: secs || GDUR[g] };
    if (g === 'cheer') this.setEmotion('excited', this.gest.dur + 0.3); if (g === 'thumbs') this.setEmotion('proud', this.gest.dur); if (g === 'wave' && this.emotion === 'calm') this.setEmotion('happy', this.gest.dur); }
  speak(level) { this.talkTarget = level === true ? 1 : level === false || level == null ? 0 : clamp(+level || 0, 0, 1); }

  // ---------------------------------------------------------------- per frame
  tick(dt, ctx) {
    this.t += dt; const t = this.t, L = this.look, R = this.R, ctxW = ctx || {};
    if (t >= this.emoUntil) this.emotion = this.baseEmotion;
    const E = EMO[this.emotion] || EMO.happy, G = this.gest && t - this.gest.t0 < this.gest.dur ? this.gest : null; if (!G) this.gest = null;
    const gp = G ? (t - G.t0) / G.dur : 0, gn = G ? G.name : '';
    // walking blend + phase (cadence = steps / min; one full cycle = two steps)
    const walking = !!ctxW.walking;
    this.walkAmt = damp(this.walkAmt, walking ? 1 : 0, 6, dt);
    const cad = clamp(ctxW.cadence || 100, 40, 190);
    if (this.walkAmt > 0.01) this.walkPh += dt * Math.PI * cad / 60;
    const wa = this.walkAmt, ph = this.walkPh, run = clamp((cad - 135) / 40, 0, 1) * wa;
    // pop-in scale
    this.popT = Math.min(1, this.popT + dt * 2.2); const pk = this.popT, pop = pk >= 1 ? 1 : 1 - Math.pow(1 - pk, 3) * Math.cos(pk * 6) * 1;
    this.body.scale.setScalar(clamp(pop, 0.01, 1.2));
    // body bob, lean, breathing
    const breath = this.breathLevel != null ? this.breathLevel : gn === 'breathe' ? 0.5 - 0.5 * Math.cos(gp * G.dur / 8 * TAU) : 0.5 + 0.5 * Math.sin(t * 1.6);
    const bounce = reduceMotion ? 0 : (E.bounce || 0) * Math.abs(Math.sin(t * 5.5)) * 0.03 * (1 - wa);
    const cheerHop = gn === 'cheer' ? Math.max(0, Math.sin(gp * Math.PI * 3)) * 0.07 : 0;
    this.body.position.y = -Math.abs(Math.cos(ph)) * 0.022 * wa + 0.011 * wa + bounce + cheerHop - run * 0.015;
    this.body.rotation.x = (0.07 + run * 0.12) * wa + (E.chin ? -0.02 : 0);
    this.body.rotation.z = Math.sin(ph) * 0.035 * wa + (1 - wa) * Math.sin(t * 0.9) * 0.012;
    this.body.rotation.y = Math.sin(ph) * 0.08 * wa;
    this.torso.scale.set(1 + breath * 0.025, 1 + breath * 0.015, 1 + breath * 0.03);
    this.shadow.scale.set((0.5 - bounce * 2 - cheerHop * 2) * this.look.body.build, 0.4 - cheerHop * 2, 1);
    // legs
    this.legs.forEach(Lg => {
      const p = ph + (Lg.sd > 0 ? 0 : Math.PI);
      let hip = -Math.sin(p) * (0.42 + run * 0.25) * wa, knee = (0.06 + (0.72 + run * 0.4) * Math.max(0, Math.cos(p))) * wa + 0.05 * (1 - wa);
      if (gn === 'cheer') { const k = Math.max(0, Math.sin(gp * Math.PI * 3)); hip -= 0.25 * k; knee += 0.5 * k; }
      Lg.hip.rotation.x = damp(Lg.hip.rotation.x, hip, 22, dt); Lg.knee.rotation.x = damp(Lg.knee.rotation.x, knee, 22, dt);
      Lg.ankle.rotation.x = -(Lg.hip.rotation.x + Lg.knee.rotation.x) * 0.85;
      Lg.hip.rotation.z = Lg.sd * 0.03;
    });
    // head: look target (camera / point / idle wander), emotion tilt, nod, talk bob
    let yaw = 0, pitch = 0;
    const tgt = this.pointWorld && gn === 'point' ? this.pointWorld : this.lookWorld;
    if (tgt) {
      const v = this.head.worldToLocal(tgt.clone()); // relative to head pivot (already includes body yaw)
      yaw = clamp(Math.atan2(v.x, v.z) + this.head.rotation.y, -1.25, 1.25); pitch = clamp(-Math.atan2(v.y - R, Math.hypot(v.x, v.z)) + this.head.rotation.x, -0.5, 0.5);
    }
    this.idleT -= dt; if (this.idleT < 0) { this.idleT = 3 + Math.random() * 5; this.idleLook.set((Math.random() - 0.5) * 0.7, (Math.random() - 0.5) * 0.25); if (Math.random() < 0.5) this.idleLook.set(0, 0); }
    if (!walking && !tgt) { yaw = this.idleLook.x; pitch = this.idleLook.y; }
    if (this.emotion === 'thinking') { yaw += 0.25; pitch -= 0.25; }
    if (E.chin) pitch += E.chin;
    const nod = gn === 'nod' ? Math.sin(gp * Math.PI * 4) * 0.22 * (1 - gp) : 0;
    const talkBob = this.talk * Math.sin(t * 9) * 0.03;
    this.head.rotation.y = dampA(this.head.rotation.y, yaw, 5, dt);
    this.head.rotation.x = damp(this.head.rotation.x, pitch + nod + talkBob + Math.cos(ph * 2) * 0.03 * wa, 8, dt);
    this.head.rotation.z = damp(this.head.rotation.z, (E.tilt || 0) + Math.sin(t * 0.7) * 0.02, 4, dt);
    if (this.cape) this.cape.rotation.x = 0.12 + wa * (0.25 + 0.06 * Math.sin(ph * 2)) + run * 0.3 + Math.sin(t * 1.3) * 0.03;
    if (this.tail) { this.tail.rotation.y = Math.sin(t * 2.2 + ph) * 0.35; this.tail.rotation.x = -0.2 + Math.sin(t * 1.7) * 0.08; }
    if (this.bunnyEars) this.bunnyEars.forEach((g, i) => { g.rotation.x = -0.2 + Math.sin(t * 2 + i) * 0.06 + wa * Math.cos(ph * 2) * 0.08; });
    if (this.ponytail) this.ponytail.rotation.x = 0.35 + Math.sin(ph * 2) * 0.15 * wa + Math.sin(t * 1.5) * 0.04;
    if (this.flies) this.flies.forEach(f => { const a = t * 0.8 + f.ph; f.f.position.set(Math.cos(a) * f.r, f.h + Math.sin(t * 1.7 + f.ph) * 0.06, Math.sin(a) * f.r); f.f.material.opacity = 0.55 + 0.45 * Math.sin(t * 3 + f.ph); });
    if (this.aura) this.aura.material.opacity = 0.18 + 0.08 * Math.sin(t * 1.4);
    if (this.bulb) this.bulb.material.opacity = 0.5 + 0.3 * Math.sin(t * 3.2) + this.talk * 0.3;
    if (this.chestLight) this.chestLight.scale.setScalar(this.TR * (0.8 + 0.15 * Math.sin(t * 2) + this.talk * 0.3));
    // face
    this.talk = damp(this.talk, this.talkTarget, 14, dt);
    this.faceTick(dt, E, gn);
    // arms
    this.armsTick(dt, gn, gp, G, wa, ph, breath);
  }

  faceTick(dt, E, gn) {
    const t = this.t, R = this.R, c = this.cur;
    ['c', 'o', 'w', 'brow', 'bt', 'lid', 'blush'].forEach(k => { c[k] = damp(c[k], E[k] || 0, 9, dt); });
    // blink
    this.blinkT -= dt; let blink = 1;
    if (this.blinkT < 0) { blink = Math.max(0.06, Math.abs(Math.cos((this.blinkT + 0.13) / 0.13 * Math.PI / 2 * 2))); if (this.blinkT < -0.13) this.blinkT = 2.2 + Math.random() * 3.5; }
    const sleepy = this.look.eyes === 'sleepy' ? 0.55 : 1;
    const arcOn = E.arc || (gn === 'cheer') || (this.emotion === 'happy' && this.talk < 0.1 && Math.sin(t * 0.37) > 0.93);
    const lx = E.look ? E.look[0] : 0, ly = E.look ? E.look[1] : 0;
    (this.eyes || []).forEach(e => {
      const wink = E.wink && e.sd < 0;
      const showArc = arcOn || wink;
      e.inner.visible = !showArc; e.arc.visible = showArc;
      e.inner.scale.y = clamp(c.lid * blink * sleepy, 0.05, 1.3); e.inner.scale.x = 1 + (c.lid - 1) * 0.3;
      e.look.position.x = damp(e.look.position.x, (lx + Math.sin(t * 0.5) * 0.12) * this.eyeR * 0.3, 6, dt);
      e.look.position.y = damp(e.look.position.y, ly * this.eyeR * 0.3, 6, dt);
    });
    if (this.brows) this.brows.forEach(b => {
      const one = E.browOne && b.sd > 0 ? 0.08 : 0, lift = (c.brow + one + this.talk * 0.02 * Math.abs(Math.sin(t * 7))) * R;
      b.g.position.copy(b.y0).addScaledVector(new THREE.Vector3(0, 1, 0), lift);
      b.b.rotation.z = Math.PI / 2 - b.sd * c.bt;
    });
    this.blushMat.opacity = c.blush * 0.55;
    // mouth: talking modulates openness and width ("vowels")
    const tk = this.talk, talkO = tk * (0.25 + 0.55 * Math.abs(Math.sin(t * 13.1)) * (0.6 + 0.4 * Math.sin(t * 5.3)));
    const o = clamp(c.o + talkO, 0, 1), w = this.mouthW * (c.w * (1 - tk * 0.15 * Math.abs(Math.sin(t * 7.7)))), cc = c.c * (1 - tk * 0.3);
    const key = (o * 50 | 0) + ':' + (w * 4000 | 0) + ':' + (cc * 30 | 0);
    if (key !== this._mouthKey) {
      this._mouthKey = key;
      const g = new THREE.ShapeGeometry(mouthShape(w, o, cc), 12); g.translate(0, this.mouthY, 0);
      this.mouth.geometry.dispose(); this.mouth.geometry = this.flatMouth ? g.translate(0, 0, this.screenZ) : wrapSphere(g, R, 0.0015 + (this.mouthZ || 0) * R * 0);
      if (this.mouthZ) this.mouth.position.z = 0;
      const showT = o > 0.22 && !this.flatMouth;
      this.tongue.visible = showT || (EMO[this.emotion].tongue && !this.flatMouth);
      if (this.tongue.visible) {
        const upMid = (2 * cc * w * 0.35 + 2 * (-cc * w * 0.25 + o * w * 0.25)) / 4, loMid = (2 * cc * w * 0.35 + 2 * (-cc * w * 0.25 - (0.26 * w + o * w * 1.5))) / 4;
        const th = Math.max(0.04 * R, (upMid - loMid) * 0.32), tg = new THREE.CircleGeometry(1, 20); tg.scale(w * 0.5, th, 1);
        const playfulT = EMO[this.emotion].tongue && o <= 0.22;
        tg.translate(playfulT ? w * 0.25 : 0, this.mouthY + (playfulT ? loMid - th * 0.2 : loMid + th * 0.95), 0);
        this.tongue.geometry.dispose(); this.tongue.geometry = wrapSphere(tg, R, 0.0025);
      }
    }
    // pupils of robot eyes flicker slightly when talking
    if (this.eyeGlowMat) this.eyeGlowMat.color.setRGB(...color(this.look.eyeColor, '#9DF7FF').toArray().map(v => v * (0.92 + this.talk * 0.12)));
  }

  armsTick(dt, gn, gp, G, wa, ph, breath) {
    const t = this.t, R = this.R, emo = this.emotion;
    const shoulderUp = new THREE.Vector3();
    const pointLocal = this.pointWorld && gn === 'point' ? this.body.worldToLocal(this.pointWorld.clone()) : null;
    this.arms.forEach(a => {
      const sd = a.sd, S = a.S, reach = (this.upL + this.foreL) * 0.97, T = { W: new THREE.Vector3(), F: new THREE.Vector3(), N: new THREE.Vector3(), hand: HAND.relax, pole: new THREE.Vector3(sd * 0.55, -0.45, -0.7), rate: 9 };
      // rest: hanging at the sides with a gentle idle sway; swing while walking
      const swing = Math.sin(ph + (sd > 0 ? Math.PI : 0)) * wa;
      T.W.set(S.x + sd * (0.035 + 0.01 * Math.sin(t * 1.3)), S.y - reach * 0.93 + 0.01 * breath, 0.02 + swing * 0.11);
      T.F.set(sd * 0.05, -1, swing * 0.45 + 0.08).normalize(); T.N.set(-sd, 0, 0.25);
      const isRightHand = sd < 0;   // gestures mostly use the figure's right hand
      if (this.holding && isRightHand) { T.W.set(S.x - 0.02, S.y - reach * 0.68, 0.16); T.F.set(0, -0.15, 1).normalize(); T.N.set(-sd, 0.4, 0); T.hand = HAND.hold; }
      if (emo === 'proud' && !gn) {   // hands on hips
        T.W.set(sd * this.TR * 1.02, this.hipY + 0.06, 0.0); T.F.set(-sd * 0.6, -1, 0.15).normalize(); T.N.set(-sd, 0, -0.4); T.hand = HAND.fist; T.pole.set(sd, 0.1, -0.35);
      }
      if (emo === 'thinking' && !gn && isRightHand) {
        T.W.set(-R * 0.06, this.headY - R * 1.05, R * 0.82); T.F.set(0.15, 1, 0.1).normalize(); T.N.set(0, 0.1, -1); T.hand = { f: [0.4 + Math.abs(Math.sin(t * 4.5)) * 0.5, 1.5, 1.6], ts: 0.6, tt: 0.6 }; T.pole.set(sd * 0.4, -1, 0.1);
      }
      if (emo === 'concerned' && !gn && !isRightHand && wa < 0.5) { T.W.set(S.x * 0.2, S.y - 0.08, 0.13); T.F.set(-sd * 0.4, 0.4, 0.5).normalize(); T.N.set(0, 0, -1); T.hand = HAND.relax; }
      if (gn === 'wave' && isRightHand) {
        const w = Math.sin(t * 11) * 0.45 * smooth(0, 0.12, gp) * (1 - smooth(0.85, 1, gp));
        T.W.set(S.x + sd * 0.11, S.y + reach * 0.62, 0.07); T.F.set(Math.sin(w) * -sd * -1, Math.cos(w), 0.05).normalize(); T.N.set(0, 0, 1); T.hand = HAND.open; T.pole.set(sd, -0.7, -0.2); T.rate = 14;
      }
      if (gn === 'point' && isRightHand) {
        let D = pointLocal ? pointLocal.clone().sub(S) : new THREE.Vector3(sd * 0.5, 0.25, 1);
        if (D.lengthSq() < 1e-6) D.set(0, 0, 1); D.normalize(); if (D.y < -0.6) D.y = -0.6; D.normalize();
        T.W.copy(S).addScaledVector(D, reach * 0.94); T.F.copy(D); T.N.set(0, -1, 0); T.hand = HAND.point; T.pole.set(sd * 0.6, -0.8, -0.2); T.rate = 10;
      }
      if (gn === 'thumbs' && (isRightHand || G.dur > 1.8)) {
        T.W.set(S.x * 0.75, S.y - 0.04, reach * 0.8); T.F.set(-sd * 0.15, 0.1, 1).normalize(); T.N.set(-sd, 0, 0); T.hand = HAND.thumb; T.rate = 12;
      }
      if (gn === 'cheer') {
        const k = Math.max(0, Math.sin(gp * Math.PI * 3));
        T.W.set(S.x + sd * 0.12, S.y + reach * (0.72 + 0.15 * k), 0.03); T.F.set(sd * 0.25, 1, 0).normalize(); T.N.set(0, 0, 1); T.hand = HAND.fist; T.pole.set(sd, -0.4, -0.4); T.rate = 14;
      }
      if (gn === 'breathe' || this.breathLevel != null) {
        const lv = breath;
        T.W.set(sd * 0.09, this.hipY + 0.07 + lv * this.torsoH * 0.8, 0.17); T.F.set(-sd * 0.8, 0.1, 0.6).normalize(); T.N.set(0, 1, 0); T.hand = HAND.open; T.pole.set(sd, -0.5, -0.3); T.rate = 5;
      }
      if (gn === 'nod' && !isRightHand) { /* keep rest */ }
      const C = a.cur, k = 1 - Math.exp(-T.rate * dt);
      C.W.lerp(T.W, k); C.F.lerp(T.F, k).normalize(); C.N.lerp(T.N, k); C.pole.lerp(T.pole, k).normalize();
      ['f'].forEach(() => { for (let i = 0; i < 3; i++) C.f[i] += (T.hand.f[i] - C.f[i]) * k; }); C.ts += (T.hand.ts - C.ts) * k; C.tt += (T.hand.tt - C.tt) * k;
      // 2-bone IK
      const W = C.W.clone(), dv = W.clone().sub(S); let d = dv.length(); const a1 = this.upL, b1 = this.foreL;
      d = clamp(d, Math.abs(a1 - b1) + 0.01, a1 + b1 - 0.002); dv.setLength(d); W.copy(S).add(dv); const D = dv.clone().normalize();
      const along = (a1 * a1 - b1 * b1 + d * d) / (2 * d), h = Math.sqrt(Math.max(0, a1 * a1 - along * along));
      const pl = C.pole.clone().addScaledVector(D, -C.pole.dot(D)); if (pl.lengthSq() < 1e-6) pl.set(sd, 0, 0); pl.normalize();
      const El = S.clone().addScaledVector(D, along).addScaledVector(pl, h);
      a.shoulder.position.copy(S); placeBetween(a.up, S, El); a.elbow.position.copy(El); placeBetween(a.fore, El, W);
      if (a.cuff) { const m = S.clone().lerp(El, 0.55); placeBetween(a.cuff, S, m); }
      if (a.band) { const r = a.bandAt || a.bandOnFore, P0 = a.bandAt ? S : El, P1 = a.bandAt ? El : W; placeBetween(a.band, P0.clone().lerp(P1, r[0]), P0.clone().lerp(P1, r[1])); }
      if (a.wrist) placeBetween(a.wrist, El.clone().lerp(W, 0.74), El.clone().lerp(W, 0.93));
      // hand orientation: fingers along F, palm normal N
      const H = a.hand, Y = C.F.clone().normalize(), Z = C.N.clone().addScaledVector(Y, -C.N.dot(Y)); if (Z.lengthSq() < 1e-6) Z.set(0, 0, 1); Z.normalize();
      const X = new THREE.Vector3().crossVectors(Y, Z), m4 = new THREE.Matrix4().makeBasis(X, Y, Z);
      H.g.quaternion.setFromRotationMatrix(m4); H.g.position.copy(W).addScaledVector(Y, H.rh * 0.35);
      H.f.forEach((j, i) => { j.rotation.x = C.f[i]; });
      H.tb.rotation.z = -H.ts * C.ts; H.tt.rotation.x = C.tt;
    });
  }
}

// ------------------------------------------------------------------ the stage (renderer, world placement, coaches, DOM overlays)
const CSS = `
.sero-stage{position:absolute;inset:0;pointer-events:none;overflow:hidden}
.sero-stage canvas{position:absolute;inset:0;width:100%;height:100%;display:block}
.sero-bubble{position:absolute;left:0;top:0;max-width:min(320px,40vw);padding:10px 14px;border-radius:18px;background:rgba(14,18,28,.82);color:#fff;
 font:600 17px/1.3 system-ui,"Segoe UI",sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.35);border:1px solid rgba(255,255,255,.18);
 transform:translate(-50%,-100%) scale(.85);opacity:0;transition:opacity .25s,transform .25s;white-space:normal;backdrop-filter:blur(6px)}
.sero-bubble.on{opacity:1;transform:translate(-50%,-100%) scale(1)}
.sero-bubble::after{content:"";position:absolute;left:50%;bottom:-7px;width:14px;height:14px;background:inherit;transform:translateX(-50%) rotate(45deg);border-right:1px solid rgba(255,255,255,.18);border-bottom:1px solid rgba(255,255,255,.18)}
.sero-bubble b{color:#ffd76a;font-weight:800}
.sero-tag{position:absolute;left:0;top:0;transform:translate(-50%,0);padding:3px 10px;border-radius:12px;background:rgba(255,255,255,.9);color:#141824;font:700 13px system-ui,sans-serif;opacity:0;transition:opacity .3s}
.sero-tag.on{opacity:1}
.sero-edge{position:absolute;display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:22px;background:rgba(14,18,28,.7);color:#fff;
 font:700 15px system-ui,sans-serif;opacity:0;transition:opacity .3s;border:1px solid rgba(255,255,255,.25)}
.sero-edge.on{opacity:1}
.sero-edge svg{width:22px;height:22px;flex:none}
.sero-edge .dot{width:10px;height:10px;border-radius:50%;background:var(--c,#ffc93c);box-shadow:0 0 10px var(--c,#ffc93c)}
.sero-ping{position:absolute;width:46px;height:46px;margin:-23px 0 0 -23px;border-radius:50%;border:3px solid #ffd76a;box-shadow:0 0 18px #ffd76a;opacity:0;transition:opacity .3s}
.sero-ping.on{opacity:1;animation:seroPing 1.2s ease-out infinite}
@keyframes seroPing{0%{transform:scale(.6)}70%{transform:scale(1.15)}100%{transform:scale(1)}}
`;
export function injectCSS() { if (document.getElementById('sero-stage-css')) return; const s = document.createElement('style'); s.id = 'sero-stage-css'; s.textContent = CSS; document.head.appendChild(s); }

export class Stage {
  constructor(container, opts) {
    injectCSS();
    this.opts = Object.assign({ mode: 'world', fov: 46 }, opts || {});
    this.el = document.createElement('div'); this.el.className = 'sero-stage'; container.appendChild(this.el);
    const cv = this.canvas = document.createElement('canvas'); this.el.appendChild(cv);
    const r = this.renderer = new THREE.WebGLRenderer({ canvas: cv, antialias: true, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: !!this.opts.preserve });
    r.setClearColor(0x000000, 0); r.outputColorSpace = THREE.SRGBColorSpace; r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.08;
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, this.opts.mode === 'preview' ? 2 : 1.5));
    const sc = this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(this.opts.fov, 1, 0.05, 60); this.camera.rotation.order = 'YXZ';
    this.buildEnv();
    // lights: warm key, cool rim, soft hemisphere
    sc.add(new THREE.HemisphereLight(0xfff4e6, 0x3a4660, 0.95));
    const key = this.key = new THREE.DirectionalLight(0xfff1de, 2.1); key.position.set(-2, 4, 3); sc.add(key); sc.add(key.target);
    const rim = this.rim = new THREE.DirectionalLight(0xbfe2ff, 1.5); rim.position.set(3, 2.5, -3); sc.add(rim); sc.add(rim.target);
    const fill = new THREE.DirectionalLight(0xffe0f0, 0.45); fill.position.set(2, 0.5, 3); sc.add(fill); this.fill = fill; sc.add(fill.target);
    this.world = new THREE.Group(); sc.add(this.world);
    this.state = { headYaw: 0, headPitch: 0, walking: false, cadence: 0, heading: 0 };
    this.yawS = 0; this.pitchS = 0; this.visible = true; this.fade = 1;
    this.main = null; this.coach = null; this.speaker = 'main'; this.figs = [];
    this.edge = this.mkDiv('sero-edge', '<svg viewBox="0 0 24 24"><path fill="currentColor" d="M8 5l8 7-8 7z"/></svg><span class="dot"></span><span class="nm"></span>');
    this.ping = this.mkDiv('sero-ping', ''); this.pingUntil = 0; this.pingAt = null;
    this._tPrev = performance.now(); this.dragYaw = 0;   // (THREE.Clock is deprecated in three r18x)
    this.resize(); this._ro = new ResizeObserver(() => this.resize()); this._ro.observe(container);
    if (this.opts.mode === 'preview') this.enableDrag();
    this.setLook(this.opts.look || DEFAULT_LOOK);
    this._loop = this._loop.bind(this); this._raf = requestAnimationFrame(this._loop);
  }
  mkDiv(cls, html) { const d = document.createElement('div'); d.className = cls; d.innerHTML = html; this.el.appendChild(d); return d; }
  buildEnv() {
    const pm = new THREE.PMREMGenerator(this.renderer), es = new THREE.Scene();
    const m = new THREE.ShaderMaterial({ side: THREE.BackSide, vertexShader: 'varying vec3 vP; void main(){ vP = position; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
      fragmentShader: `varying vec3 vP; void main(){ vec3 d = normalize(vP); float h = d.y;
        vec3 top = vec3(1.0,0.97,0.92), mid = vec3(0.55,0.58,0.66), bot = vec3(0.18,0.17,0.2);
        vec3 c = h > 0.0 ? mix(mid, top, pow(h, 0.7)) : mix(mid, bot, pow(-h, 0.5));
        c += vec3(1.0,0.95,0.85) * pow(max(dot(d, normalize(vec3(-0.5,0.6,0.6))), 0.0), 24.0) * 3.0;
        c += vec3(0.7,0.85,1.0) * pow(max(dot(d, normalize(vec3(0.7,0.3,-0.6))), 0.0), 16.0) * 1.5;
        gl_FragColor = vec4(c, 1.0); }` });
    es.add(new THREE.Mesh(new THREE.SphereGeometry(10, 32, 16), m));
    this.scene.environment = pm.fromScene(es, 0.03).texture; pm.dispose();
  }
  enableDrag() {
    let down = null; const el = this.el.parentElement; this.el.style.pointerEvents = 'auto'; this.el.style.cursor = 'grab';
    this.el.addEventListener('pointerdown', e => { down = { x: e.clientX, y0: this.dragYaw }; this.el.setPointerCapture(e.pointerId); });
    this.el.addEventListener('pointermove', e => { if (down) this.dragYaw = down.y0 + (e.clientX - down.x) * 0.012; });
    this.el.addEventListener('pointerup', () => { down = null; });
    this.el.addEventListener('dblclick', () => { this.dragYaw = 0; this.main && this.main.gesture('wave'); });
  }
  resize() {
    const w = Math.max(1, this.el.clientWidth), h = Math.max(1, this.el.clientHeight);
    this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); this.W = w; this.Hh = h;
  }
  // anchor in the heading frame: right of heading, lower periphery (feet on a virtual floor at hip height)
  // anchor in the heading frame: ~0.9 m right of heading, feet low in the periphery so the whole figure sits in the bottom 35%
  anchor(which) {
    const asp = this.camera.aspect, d = 2.2, tn = Math.tan(THREE.MathUtils.degToRad(this.opts.fov / 2));
    const x = Math.min(0.9, d * tn * asp * 0.62), ground = 1.6 - (this.opts.feetNdc || 0.76) * d * tn;
    if (which === 'coach') return new THREE.Vector3(x - Math.min(0.55, d * tn * asp * 0.36), ground + 0.02, -d - 0.12);
    return new THREE.Vector3(x, ground, -d);
  }
  figureHeight(which) { const tn = Math.tan(THREE.MathUtils.degToRad(this.opts.fov / 2)); return 2 * 2.2 * tn * (which === 'coach' ? 0.205 : 0.26); }
  setLook(look) {
    const prevSpeak = this.main ? this.main.talkTarget : 0, prevEmo = this.main ? this.main.baseEmotion : 'happy';
    if (this.main) this.main.dispose();
    const f = this.main = new Figure(look, { seed: 'main' }); this.world.add(f.root); f.popT = 0;
    f.root.scale.setScalar(this.opts.mode === 'preview' ? 1 : this.figureHeight('main') / f.H);
    if (this.opts.mode === 'world') f.root.position.copy(this.anchor('main')); else f.root.position.set(0, 0, 0);
    f.baseEmotion = prevEmo; f.speak(prevSpeak); f.gesture('wave', 1.6);
    this.edge.style.setProperty('--c', '#' + color(f.look.primary, '#ffc93c').getHexString());
    this.edge.querySelector('.nm').textContent = f.look.name || '';
    return f.look;
  }
  update(s) {
    s = s || {};
    if (s.headYaw != null) this.state.headYaw = +s.headYaw || 0;
    if (s.headPitch != null) this.state.headPitch = +s.headPitch || 0;
    if (s.heading != null) this.state.heading = +s.heading || 0;
    if (s.walking != null) this.state.walking = s.walking === true || s.walking === 'walking' || s.walking === 'running';
    if (s.cadence != null) this.state.cadence = +s.cadence || 0;
  }
  get speakerFig() { return this.speaker === 'coach' && this.coach ? this.coach : this.main; }
  emote(e, who) { const f = who === 'main' ? this.main : who === 'coach' ? this.coach : this.speakerFig; if (f) f.setEmotion(e); if (f !== this.main && this.main && e) this.main.setEmotion(e === 'concerned' ? 'calm' : 'happy'); }
  gesture(g, secs, who) { const f = who === 'main' ? this.main : who === 'coach' ? this.coach : this.speakerFig; if (f) f.gesture(g, secs); }
  speak(on) { const f = this.speakerFig; if (f) f.speak(on); [this.main, this.coach].forEach(x => { if (x && x !== f) x.speak(0); }); }
  breath(level) { [this.main, this.coach].forEach(f => { if (f) f.breathLevel = level == null ? null : clamp(level, 0, 1); }); }
  // x, y = fractions of the camera frame (= display after calibration)
  pointAt(x, y, secs) {
    const v = new THREE.Vector3(x * 2 - 1, -(y * 2 - 1), 0.5).unproject(this.camera), dir = v.sub(this.camera.position).normalize();
    const p = this.camera.position.clone().addScaledVector(dir, 3.0); const f = this.speakerFig; if (!f) return;
    f.pointWorld = p; f.gesture('point', secs || 3.2); this.pingAt = { x, y }; this.pingUntil = performance.now() / 1000 + (secs || 3.2);
  }
  say(text, ms, who) { const f = who === 'main' ? this.main : who === 'coach' ? this.coach : this.speakerFig; if (!f) return;
    if (!f.bubble) f.bubble = this.mkDiv('sero-bubble', ''); f.bubble.innerHTML = ''; f.bubble.textContent = text; f.bubble.classList.add('on');
    clearTimeout(f.bubbleT); f.bubbleT = setTimeout(() => f.bubble && f.bubble.classList.remove('on'), ms || Math.min(9000, 2200 + text.length * 55)); }
  callCoach(look, name, opts) {
    opts = opts || {};
    if (this.coach) this._removeCoach(true);
    const lk = Object.assign({}, look || {}, { name: name || (look && look.name) || 'Coach' });
    const f = this.coach = new Figure(lk, { seed: name }); f.isCoach = true; this.world.add(f.root);
    f.root.scale.setScalar(this.opts.mode === 'preview' ? 0.8 : this.figureHeight('coach') / f.H);
    const A = this.opts.mode === 'world' ? this.anchor('coach') : new THREE.Vector3(-0.55, 0, 0.1);
    const start = this.opts.mode === 'world' ? A.clone().add(new THREE.Vector3(-2.6, 0, 0.1)) : A.clone().add(new THREE.Vector3(-1.6, 0, 0));
    f.root.position.copy(start); f.popT = 1; f.nav = { to: A, speed: this.opts.mode === 'world' ? 1.25 : 0.9, arrive: () => {
      f.gesture('wave', 2); f.setEmotion('happy'); this.say(opts.hello || ('Hi! I\'m ' + lk.name + (opts.title ? ', your ' + opts.title.toLowerCase() : '') + '.'), 3800, 'coach'); this._post({ event: 'coachArrived', name: lk.name }); } };
    if (!f.tag) f.tag = this.mkDiv('sero-tag', ''); f.tag.textContent = lk.name + (opts.title ? ' · ' + opts.title : ''); f.tag.classList.add('on');
    if (this.main) { this.main.gesture('point', 2.4); this.main.pointWorld = start.clone().add(new THREE.Vector3(0.8, 0.25, 0)); if (opts.intro) this.say(opts.intro, 3600, 'main'); }
    this.speaker = 'coach';
    return f.look;
  }
  dismissCoach() {
    const f = this.coach; if (!f || f.leaving) return; f.leaving = true; this.speaker = 'main'; f.speak(0);
    f.gesture('wave', 1.4); f.setEmotion('happy'); if (f.tag) f.tag.classList.remove('on');
    setTimeout(() => { if (f !== this.coach && !f.leaving) return; f.nav = { to: f.root.position.clone().add(new THREE.Vector3(-3.2, 0, 0.2)), speed: 1.4, arrive: () => this._removeCoach(false, f) }; }, 900);
  }
  _removeCoach(now, f) { f = f || this.coach; if (!f) return; if (f.bubble) f.bubble.remove(); if (f.tag) f.tag.remove(); f.dispose(); if (this.coach === f) { this.coach = null; this.speaker = 'main'; } this._post({ event: 'coachLeft', name: f.look.name }); }
  setVisible(on) { this.visible = !!on; }
  _post(o) { try { if (window.SeroBridge && window.SeroBridge.postMessage) window.SeroBridge.postMessage(JSON.stringify(o)); } catch (e) { /* ignore */ } this.el.dispatchEvent(new CustomEvent('sero', { detail: o, bubbles: true })); }
  project(v) { const p = v.clone().project(this.camera); const cam = this.camera, behind = new THREE.Vector3().subVectors(v, cam.position).dot(cam.getWorldDirection(new THREE.Vector3())) < 0;
    return { x: (p.x + 1) / 2 * this.W, y: (1 - p.y) / 2 * this.Hh, nx: p.x, ny: p.y, behind }; }
  // where the main figure is on screen, in px (for tests / HUD layout)
  info() { const out = { main: null, coach: null, offscreen: false }; if (!this.main) return out;
    const h = this.main.root.localToWorld(new THREE.Vector3(0, this.main.H * 0.55, 0)), p = this.project(h);
    out.main = p; out.offscreen = p.behind || Math.abs(p.nx) > 1.02 || Math.abs(p.ny) > 1.05;
    if (this.coach) out.coach = this.project(this.coach.root.localToWorld(new THREE.Vector3(0, this.coach.H * 0.55, 0)));
    out.walkAmt = this.main.walkAmt; out.emotion = this.main.emotion; out.gesture = this.main.gest ? this.main.gest.name : 'none'; out.coachName = this.coach ? this.coach.look.name : null; return out; }
  _loop() {
    this._raf = requestAnimationFrame(this._loop);
    const tNow = performance.now(), dt = Math.min(0.05, Math.max(0, (tNow - this._tPrev) / 1000)); this._tPrev = tNow; const now = performance.now() / 1000, cam = this.camera, st = this.state;
    if (this.opts.mode === 'preview') {
      const f = this.main, H = f ? f.H : 1;
      cam.position.set(0, H * 0.55, H * 1.75); cam.lookAt(0, H * 0.5, 0);
      if (f) { f.root.rotation.y = dampA(f.root.rotation.y, this.dragYaw + Math.sin(now * 0.35) * 0.28, 4, dt); f.lookWorld = cam.position.clone(); f.tick(dt, { walking: this.state.walking, cadence: this.state.cadence || 104 }); }
      if (this.coach) this._tickCoach(dt, cam);
    } else {
      cam.position.set(0, 1.6, 0);
      this.yawS = dampA(this.yawS, THREE.MathUtils.degToRad(st.headYaw - st.heading), 14, dt); this.pitchS = damp(this.pitchS, THREE.MathUtils.degToRad(clamp(st.headPitch, -60, 60)), 10, dt);
      cam.rotation.set(this.pitchS, -this.yawS, 0); cam.updateMatrixWorld();
      this.fade = damp(this.fade, this.visible ? 1 : 0, 6, dt); this.world.visible = this.fade > 0.02;
      const f = this.main;
      if (f) {
        const A = this.anchor('main'); f.root.position.lerp(A, 1 - Math.exp(-4 * dt));
        const toCam = Math.atan2(cam.position.x - f.root.position.x, cam.position.z - f.root.position.z);
        const face = st.walking ? toCam - 1.95 : toCam;     // walking: heads forward, body angled so we see a 3/4 profile; still: turns to face the user
        f.root.rotation.y = dampA(f.root.rotation.y, face, st.walking ? 5 : 3.2, dt);
        f.lookWorld = st.walking && f.talkTarget < 0.05 && Math.sin(now * 0.45) < -0.4 ? null : cam.position.clone();   // glances at the user most of the time
        f.tick(dt, { walking: st.walking, cadence: st.cadence || 104 });
      }
      if (this.coach) this._tickCoach(dt, cam);
    }
    // key light follows the camera a little so the faces stay lit
    this.key.position.copy(cam.position).add(new THREE.Vector3(-2, 3, 2)); this.key.target.position.copy(this.main ? this.main.root.position : new THREE.Vector3());
    this.rim.target.position.copy(this.key.target.position); this.fill.target.position.copy(this.key.target.position);
    this.renderer.render(this.scene, cam);
    this._overlays(now);
  }
  _tickCoach(dt, cam) {
    const f = this.coach; let walking = false, face;
    if (f.nav) { const d = new THREE.Vector3().subVectors(f.nav.to, f.root.position); d.y = 0; const L = d.length();
      if (L > 0.02) { walking = true; f.root.position.addScaledVector(d.normalize(), Math.min(L, f.nav.speed * dt * (this.opts.mode === 'preview' ? 1 : 1))); face = Math.atan2(d.x, d.z); }
      else { const cb = f.nav.arrive; f.nav = null; if (cb) cb(); } }
    if (!f.root.parent) return;
    if (face == null) face = Math.atan2(cam.position.x - f.root.position.x, cam.position.z - f.root.position.z);
    f.root.rotation.y = dampA(f.root.rotation.y, face, 6, dt);
    f.lookWorld = walking ? null : cam.position.clone();
    f.tick(dt, { walking: walking || (this.opts.mode === 'world' && this.state.walking && !f.nav), cadence: walking ? 120 : (this.state.cadence || 104) });
  }
  _overlays(now) {
    const W = this.W, H = this.Hh;
    [this.main, this.coach].forEach(f => {
      if (!f || !f.root.parent) return;
      const top = this.project(f.root.localToWorld(new THREE.Vector3(0, f.H * 1.08, 0)));
      const offs = top.behind || top.x < 0 || top.x > W;
      if (f.bubble) { f.bubble.style.left = clamp(top.x, 170, W - 170) + 'px'; f.bubble.style.top = clamp(top.y - 8, 70, H) + 'px'; f.bubble.style.visibility = offs || !this.world.visible ? 'hidden' : 'visible'; }
      if (f.tag) { const ft = this.project(f.root.localToWorld(new THREE.Vector3(0, -0.02, 0))); f.tag.style.left = ft.x + 'px'; f.tag.style.top = Math.min(H - 26, ft.y + 4) + 'px'; f.tag.style.visibility = offs ? 'hidden' : 'visible'; }
    });
    if (this.opts.mode === 'world' && this.main) {
      const i = this.info(), e = this.edge;
      if (i.offscreen && this.world.visible) {
        let right = i.main.behind ? (wrapA(this.yawS) < 0) : i.main.nx > 0;
        e.classList.add('on'); e.style.top = (H * 0.78) + 'px'; e.style.left = right ? 'auto' : '18px'; e.style.right = right ? '18px' : 'auto';
        e.querySelector('svg').style.transform = right ? '' : 'rotate(180deg)'; e.style.flexDirection = right ? 'row-reverse' : 'row';
      } else e.classList.remove('on');
      if (this.pingAt && now < this.pingUntil) { this.ping.classList.add('on'); this.ping.style.left = this.pingAt.x * W + 'px'; this.ping.style.top = this.pingAt.y * H + 'px'; }
      else this.ping.classList.remove('on');
    }
  }
  destroy() { cancelAnimationFrame(this._raf); this._ro.disconnect(); if (this.main) this.main.dispose(); if (this.coach) this.coach.dispose(); this.renderer.dispose(); this.el.remove(); }
}

// ------------------------------------------------------------------ global API + Android bridge shim
export function install(container, opts) {
  const stage = new Stage(container, Object.assign({ mode: 'world' }, opts || {}));
  const api = {
    stage,
    setLook: (l) => stage.setLook(l),
    getLook: () => stage.main && stage.main.look,
    update: (s) => stage.update(s),
    emote: (e, who) => stage.emote(e, who),
    gesture: (g, secs, who) => stage.gesture(g, secs, who),
    pointAt: (x, y, secs) => stage.pointAt(+x, +y, secs),
    speak: (on) => stage.speak(on),
    say: (text, ms, who) => stage.say(String(text || ''), ms, who),
    breath: (lv) => stage.breath(lv),
    callCoach: (look, name, opts) => stage.callCoach(look, name, opts),
    dismissCoach: () => stage.dismissCoach(),
    setVisible: (on) => stage.setVisible(on),
    info: () => stage.info()
  };
  window.SeroCompanion = api;
  window.onSeroBridge = (msg) => {
    try {
      const m = typeof msg === 'string' ? JSON.parse(msg) : msg; if (!m) return false;
      const fn = m.fn || m.cmd || m.type; if (!api[fn] || fn === 'stage') return false;
      const args = Array.isArray(m.args) ? m.args : m.args !== undefined ? [m.args] : m.data !== undefined ? [m.data] : [];
      api[fn](...args); return true;
    } catch (e) { console.warn('SeroBridge message failed', e); return false; }
  };
  stage._post({ event: 'ready' });
  return api;
}
// Android WebView / standalone embed: a page with <div id="sero-stage"></div> gets the companion automatically.
if (typeof document !== 'undefined') {
  const auto = () => { const el = document.getElementById('sero-stage'); if (el && !window.SeroCompanion) install(el); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', auto); else auto();
}
