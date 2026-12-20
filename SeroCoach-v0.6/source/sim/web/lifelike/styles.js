// Sero Coach - mentor signature styles (used by ../lifelike.js). Original characters: archetype / shape language only
// (comic-book strongwoman, lanky spymaster, block-shaped foreman boss, big-headed wise scholar, long-necked serene mystic),
// never a copy of an existing character's design, costume, logo, colours or name.
//   style 'cartoon' (default) = full exaggeration, 'heroic' = about half, 'classic' = natural (no sculpt, no glamour)
//   glamour (female mentors, cartoon + heroic only; switchable) = hourglass figure (bust / hips 1.15-1.3x, smaller waist),
//   fuller lips + light make-up. Adults only: an avatar flagged adult:false never gets glamour (see AVATAR_ADULT).
// All body exaggeration is shoulders / head / limbs / hands / feet / posture; nothing explicit, clothing always opaque.
import * as THREE from 'three';
import { expandSym, frontZ, slice, limbRadius } from './sculpt.js';
import { skirt, sleeves } from './outfit.js';

export const STYLES = { cartoon: { k: 1, kg: 1 }, heroic: { k: 0.5, kg: 0.8 }, classic: { k: 0, kg: 0 } };
// forge.json style colours (shared/prompts/forge.json "styles": fierce / warm / calm / playful / stoic) -> rim + aura
export const STYLE_COLOURS = { fierce: '#F2A73C', warm: '#8D6EFF', calm: '#8CF0C9', playful: '#E4626F', stoic: '#4C6EF5' };
// avatars that read clearly as adults (25-45) after the face maturing pass; glamour is never applied to the others
export const AVATAR_ADULT = { mpfb: true, avaturn: true, avatarsdk: true, brunette: false, mh_nova: true, mh_kade: true, mh_hale: true, mh_sage: true, mh_vessa: true };
// body gender of each avatar (same as lifelike.js AVATARS[].body): a figure / make-up styling never goes on a body of the other gender
export const AVATAR_FEMALE = { mpfb: true, avaturn: true, brunette: true, avatarsdk: false, mh_nova: true, mh_kade: false, mh_hale: true, mh_sage: false, mh_vessa: false };

// ---- per mentor. bones: cartoon-strength values (scaled by style k). face(LM) -> warps. glam: female figure + make-up.
// posture (radians, armature space, + = forward bow / arms out / shoulders up), idle hold, walk feel, speaking gestures, props, mood.
export const MENTOR = {
  nova: {   // Strength: towering strongwoman, triangle torso, huge shoulders and arms, small head, power stance, springy
    female: true, aura: STYLE_COLOURS.fierce,
    bones: { Hips: { u: 1.05 }, '*UpLeg': { l: 1.09, t: 1.04 }, '*Leg': { l: 1.09, t: 1.02 }, Spine: { l: 1.05, tx: 0.84, tz: 0.92 }, Spine1: { l: 1.05, tx: 1.02, tz: 1.0 },
      Spine2: { l: 1.03, tx: 1.14, tz: 1.04 }, '*Shoulder': { l: 1.18, t: 1.12 }, '*Arm': { l: 1.03, t: 1.12 }, '*ForeArm': { l: 1.02, t: 1.1 }, '*Hand': { u: 1.1 },
      Neck: { l: 0.97, t: 1.12 }, Head: { u: 0.96 } },
    // defined muscles (local bulges along the bones, not a uniform inflate): deltoid cap, biceps / triceps, forearm, quads, calves
    muscles: [ { bone: 'Arm', at: 0.1, ra: 0.3, amt: 0.5, dir: 'out', bias: 0.6 }, { bone: 'Arm', at: 0.52, ra: 0.32, amt: 0.62, dir: 'front', bias: 0.85 },
      { bone: 'Arm', at: 0.45, ra: 0.36, amt: 0.22, dir: 'back', bias: 0.8 }, { bone: 'ForeArm', at: 0.22, ra: 0.3, amt: 0.26, dir: 'out', bias: 0.4 },
      { bone: 'UpLeg', at: 0.45, ra: 0.4, amt: 0.16, dir: 'front', bias: 0.8 },
      { bone: 'Leg', at: 0.3, ra: 0.3, amt: 0.2, dir: 'back', bias: 0.8 } ],
    outfit: { pattern: 'sport', legs: 'leggings', top: '#E8541E', accent: '#8E1B22', trim: '#F7E3D0', bottom: '#2A2530', stripe: '#E8541E', detail: [0.3, 0.35] },
    glam: { bust: 1.16, hips: 1.06, waist: 0.9, lips: 1.15, makeup: [0.5, 0.4, 0.45] },
    posture: { chest: -0.07, chin: -0.06, arms: 0.3, stance: 0.07, lift: 0.0 }, idle: 'hip', idleMove: 'bounce',
    walk: { speed: 1.18, bounce: 1.6 }, talk: ['pump', 'clap', 'beat'], props: ['headband', 'wristbands'], mood: 'sero_grin', accent: '#C81E2A'
  },
  kade: {   // Influence: tall lean strategist, long limbs, narrow waist, very sharp jaw and chin, chin up, steepled hands, slow walk
    female: false, aura: STYLE_COLOURS.stoic,
    bones: { Hips: { u: 1.05 }, '*UpLeg': { l: 1.17, t: 0.88 }, '*Leg': { l: 1.17, t: 0.86 }, Spine: { l: 1.06, tx: 0.78, tz: 0.84 }, Spine1: { l: 1.05, tx: 0.86, tz: 0.9 },
      Spine2: { l: 1.03, tx: 1.06 }, '*Shoulder': { l: 1.12 }, '*Arm': { l: 1.12, t: 0.86 }, '*ForeArm': { l: 1.12, t: 0.82 }, '*Hand': { u: 1.05 },
      Neck: { l: 1.15, t: 0.86 }, Head: { u: 0.95 } },
    face: LM => [ { c: LM.chin.clone().add(v3(0, 0.006, 0.004).multiplyScalar(LM.hs)), r: [0.05 * LM.hs, 0.035 * LM.hs, 0.06 * LM.hs], s: [0.78, 1.12, 1.0], d: [0, -0.009 * LM.hs, 0.007 * LM.hs], tree: ['Head'] },
      ...jawCorners(LM, [1.07, 1.0, 1.0], [0, 0.002, 0]) ],
    posture: { chest: -0.03, chin: -0.09, arms: 0.05, stance: 0.02 }, idle: 'steeple', idleMove: 'still',
    outfit: { pattern: 'suit', top: '#1E2230', inner: '#E9ECF2', trim: '#141722', bottom: '#1E2230', vWidth: 0.055, vDepth: 0.24, detail: [0.25, 0.3],
      jacket: { colour: '#262B3B', flare: 1.03 } },
    walk: { speed: 0.84, bounce: 0.8 }, talk: ['open', 'beat'], props: ['tie', 'pocket', 'jacket'], mood: 'sero_smirk', accent: '#8C1D2C'
  },
  hale: {   // Discipline: block-shaped foreman boss, very wide and stocky, short legs, oversized hands and boots, square head (a man, avatarsdk)
    female: false, aura: STYLE_COLOURS.fierce,
    bones: { Hips: { tx: 1.16, tz: 1.1 }, '*UpLeg': { l: 0.92, t: 1.36 }, '*Leg': { l: 0.92, t: 1.3 }, '*Foot': { u: 1.42 }, Spine: { tx: 1.32, tz: 1.28 }, Spine1: { tx: 1.38, tz: 1.3 },
      Spine2: { tx: 1.45, tz: 1.26 }, '*Shoulder': { l: 1.45, t: 1.4 }, '*Arm': { l: 0.97, t: 1.55 }, '*ForeArm': { t: 1.5 }, '*Hand': { u: 1.48 },
      Neck: { l: 0.72, t: 1.5 }, Head: { u: 1.02 } },
    face: LM => jawCorners(LM, [1.17, 1.02, 1.04], [0, -0.004, 0]),
    outfit: { pattern: 'work', legs: 'trousers', top: '#C9792A', trim: '#8A4F18', bottom: '#3A3F4A', stripe: '#D8F04A', detail: [0.3, 0.3] },
    posture: { chest: -0.02, chin: 0.0, arms: 0.22, stance: 0.11 }, idle: 'cross', idleMove: 'still',
    walk: { speed: 1.0, bounce: 0.9, stance: 0.06 }, talk: ['letsgo', 'nod', 'beat'], props: ['hardhat', 'hivis'], mood: 'sero_firm'
  },
  sage: {   // Mastery: wise scholar, big head and eyes, big round glasses, slight stoop, oversized book
    female: true, aura: '#4FD1C5',
    // adult (30-45) scholar: natural head (<= 1.08), full adult height, mature face (cheekbones, longer jaw), grey streak, cardigan
    bones: { Head: { u: 1.05 }, Neck: { l: 1.04 }, Spine: { l: 1.03 }, Spine1: { l: 1.02 }, '*UpLeg': { l: 1.05 }, '*Leg': { l: 1.05 }, '*Arm': { t: 0.98 }, Spine2: { tx: 1.0 } },
    eyes: 1.0, eyesMax: 1.04, mature: true,
    face: LM => [ ...cheekbones(LM), { c: LM.chin.clone(), r: [0.055 * LM.hs, 0.045 * LM.hs, 0.06 * LM.hs], s: [0.95, 1.1, 1.0], d: [0, -0.006 * LM.hs, 0.003 * LM.hs], tree: ['Head'] },
      ...jawCorners(LM, [1.06, 1.02, 1.0], [0, -0.002, 0]) ],
    outfit: { pattern: 'cardigan', top: '#6B4E3D', inner: '#EFE7DA', trim: '#4F382C', bottom: '#33363F', vWidth: 0.05, vDepth: 0.15, detail: [0.32, 0.3],
      sleeves: { colour: '#6B4E3D', from: 0.05 } },
    glam: { bust: 1.15, hips: 1.12, waist: 0.93, lips: 1.12, makeup: [0.4, 0.35, 0.4] },
    posture: { chest: 0.1, chin: -0.07, arms: 0.06, stance: 0.0 }, idle: 'book', idleMove: 'sway',
    walk: { speed: 0.95, bounce: 0.9 }, talk: ['explain', 'chin', 'beat'], props: ['glasses', 'book', 'sleeves'], mood: 'sero_wise'
  },
  vessa: {  // Stillness: serene mystic, very long neck, elongated graceful body, relaxed low shoulders, robe with glowing hem, floating glow
    female: true, aura: STYLE_COLOURS.calm,
    bones: { Hips: { u: 1.04 }, Neck: { l: 1.8, t: 0.88 }, Spine: { l: 1.1 }, Spine1: { l: 1.1, tx: 0.95 }, Spine2: { l: 1.05 }, '*UpLeg': { l: 1.1 }, '*Leg': { l: 1.1 },
      '*Arm': { l: 1.08, t: 0.86 }, '*ForeArm': { l: 1.08, t: 0.85 }, '*Shoulder': { l: 0.9 }, Head: { u: 0.94 } },
    glam: { bust: 1.18, hips: 1.18, waist: 0.88, lips: 1.15, makeup: [0.45, 0.35, 0.55] },
    posture: { chest: -0.03, chin: -0.03, arms: 0.08, stance: 0.0, lift: -0.08 }, idle: 'together', idleMove: 'breathe',
    outfit: { pattern: 'wrap', top: '#5E4B8B', inner: '#E8DFF2', trim: '#C9B37E', bottom: '#5E4B8B', vWidth: 0.05, vDepth: 0.17, detail: [0.2, 0.2],
      sleeves: { colour: '#5E4B8B', from: 0.05, flare: 1.9, folds: true, hem: true },
      robe: { colour: '#5E4B8B', flare: 1.85, folds: 9, foldAmp: 0.07, hem: true } },
    walk: { speed: 0.8, bounce: 0.25 }, talk: ['calm', 'beat'], props: ['pendant', 'sleeves', 'robe', 'glow'], mood: 'sero_serene'
  }
};
// specialists: one signature prop each (no sculpt beyond the style's eyes / glamour)
export const SPECIALIST_PROP = { health: 'wristbands', nutrition: 'apple', sleep: 'mask', mind: 'pendant', social: 'headphones', career: 'tie', learning: 'glasses',
  money: 'coin', spirit: 'pendant', focus: 'headphones', confidence: 'mic', safety: 'hivis' };
// the user's forged mentor: proportion tweaks from the chosen Forge skills
const SKILL_BONES = {
  strength: { '*Shoulder': { l: 1.25, t: 1.2 }, '*Arm': { t: 1.3 }, '*ForeArm': { t: 1.22 }, Spine2: { tx: 1.15 }, Neck: { t: 1.15 } },
  discipline: { Spine2: { tx: 1.06 }, '*UpLeg': { t: 1.06 } },
  confidence: { Spine2: { tx: 1.06, tz: 1.04 }, Hips: { u: 1.02 } },
  calm: { '*Shoulder': { l: 0.95 }, Neck: { l: 1.12 } },
  focus: { Head: { u: 1.04 } }, public_speaking: { Head: { u: 1.05 } }, creativity: { Head: { u: 1.05 } },
  motivation: { '*UpLeg': { l: 1.03 }, '*Leg': { l: 1.03 } }, boundaries: { Spine2: { tx: 1.05 }, '*Arm': { t: 1.06 } }
};
const SKILL_POSTURE = { strength: { arms: 0.12 }, discipline: { chest: -0.04 }, confidence: { chin: -0.05, chest: -0.04 }, calm: { lift: -0.06 },
  focus: {}, public_speaking: { chin: -0.03 }, motivation: {}, creativity: {}, boundaries: { stance: 0.04 } };
const SKILL_MOVE = { motivation: 'bounce', calm: 'breathe', boundaries: 'still' };

function v3(x, y, z) { return new THREE.Vector3(x, y, z); }
function jawCorners(LM, s, d) {
  const out = [];
  for (const e of [LM.eyeL, LM.eyeR]) {
    const sx = Math.sign(e.x - LM.eyes.x) || 1, c = v3(LM.eyes.x + sx * 0.052 * LM.hs, LM.chin.y + 0.03 * LM.hs, LM.chin.z - 0.045 * LM.hs);
    out.push({ c, r: [0.045 * LM.hs, 0.05 * LM.hs, 0.06 * LM.hs], s, d: [d[0] + sx * 0.004 * LM.hs * (s[0] - 1) * 10, d[1] * LM.hs, d[2] * LM.hs], tree: ['Head'] });
  }
  return out;
}
function cheekbones(LM) {   // defined cheekbones: a little lift and width at the zygoma, hollow beneath (mature face)
  const out = [], hs = LM.hs;
  for (const e of [LM.eyeL, LM.eyeR]) {
    const sx = Math.sign(e.x - LM.eyes.x) || 1;
    out.push({ c: v3(e.x + sx * 0.016 * hs, e.y - 0.024 * hs, e.z - 0.006 * hs), r: [0.022 * hs, 0.014 * hs, 0.03 * hs], s: [1.05, 1, 1.04], d: [sx * 0.0015 * hs, 0.001 * hs, 0.001 * hs], tree: ['Head'] });
    out.push({ c: v3(e.x + sx * 0.012 * hs, e.y - 0.05 * hs, e.z - 0.004 * hs), r: [0.02 * hs, 0.016 * hs, 0.03 * hs], d: [-sx * 0.0016 * hs, 0, -0.0022 * hs], tree: ['Head'] });
  }
  return out;
}
const mergeBones = (a, b) => { const o = Object.assign({}, a); for (const [k, v] of Object.entries(b || {})) { const p = o[k] || {}; const q = Object.assign({}, p);
  for (const [kk, vv] of Object.entries(v)) q[kk] = (p[kk] == null ? 1 : p[kk]) * vv; o[k] = q; } return o; };

// ---- monster heroes (companion designer): ORIGINAL characters in the spirit of pop-culture monster heroes (gamma brute, symbiote,
// rock hero, hellfire demon, frost giant) - archetype and shape language only, never a copy of an existing character's design,
// costume, logo or name. They live on the same lip-synced bodies (the face rig is untouched, so lip-sync stays exact):
// skin = tint + procedural pattern (realism.js monsterSkinHook), eyeGlow = emissive eyes, hideHair, bones / muscles = silhouette,
// outfit = garment shader bodysuit, props = horns / ice crown / cape / emblem / gauntlets / belt (buildProps).
export const MONSTERS = {};   // the monster heroes (TITAN / VEX / GRANITE / EMBER / RIME) are retired: only the SEROBRO spec mentors remain

// ---- resolve: cast id + avatar + style settings + look -> the full signature description used by the Person
export function resolveStyle(castId, avatarId, look, opts) {
  const st = STYLES[opts && opts.style] || STYLES.cartoon, glamOn = !(opts && opts.glamour === false);
  const mon = look && MONSTERS[look.monster] ? MONSTERS[look.monster] : null;
  const base = mon || MENTOR[castId] || null, isSpec = !base && SPECIALIST_PROP[castId];
  let r = { id: castId, k: st.k, kg: 0, bones: {}, face: null, glam: null, eyes: 1, posture: {}, idle: null, idleMove: 'sway', walk: { speed: 1, bounce: 1 },
    talk: ['beat'], props: [], mood: null, aura: '#C6A35C', female: !!AVATAR_FEMALE[avatarId], style: (opts && opts.style) || 'cartoon', glamour: glamOn };
  if (base) Object.assign(r, { bones: base.bones || {}, face: base.face || null, glam: base.glam || null, eyes: base.eyes || 1, posture: base.posture || {}, idle: base.idle,
    idleMove: base.idleMove, walk: base.walk, talk: base.talk, props: base.props.slice(), mood: base.mood, aura: base.aura, female: base.female,
    outfit: base.outfit || null, muscles: base.muscles || null, streak: base.streak || null, eyesMax: base.eyesMax || null, accent: base.accent || null });
  else if (isSpec) r.props = [SPECIALIST_PROP[castId]];
  else {   // the user's own forged mentor
    const f = (look && look.forge) || {}, skills = Array.isArray(f.skills) ? f.skills : [];
    let b = {}, p = { arms: 0.06 }; skills.forEach(s => { b = mergeBones(b, SKILL_BONES[s]); for (const [k, v] of Object.entries(SKILL_POSTURE[s] || {})) p[k] = (p[k] || 0) + v; });
    r.bones = b; r.posture = p; r.skills = skills;
    r.idleMove = skills.map(s => SKILL_MOVE[s]).find(Boolean) || 'sway';
    if (skills.includes('focus')) r.gaze = 'sharp';
    if (skills.includes('boundaries')) r.idle = 'cross';
    r.aura = STYLE_COLOURS[f.style] || (look && look.primary) || '#C6A35C';
    r.glam = { bust: 1.15, hips: 1.12, waist: 0.93, lips: 1.12, makeup: [0.4, 0.3, 0.4] };
  }
  r.female = !!AVATAR_FEMALE[avatarId];   // the body decides, never the mentor table (no bust / make-up on a man's body)
  r.eyes = 1 + (r.eyes - 1 + 0.06) * st.k;     // bigger, more readable eyes on every mentor (cartoon)
  if (r.eyesMax) r.eyes = Math.min(r.eyes, r.eyesMax);   // adult-reading faces: never child-like big eyes
  r.eyes = Math.min(r.eyes, 1.05);
  // adults only: glamour needs a female mentor on an adult-reading avatar, a non-classic style and the switch on
  r.adult = !!AVATAR_ADULT[avatarId];
  r.kg = r.glam && r.female && r.adult && glamOn ? st.kg : 0;
  if (!r.kg) r.glam = null;
  if (r.glam && r.glam.waist) r.bones = mergeBones(r.bones, { Spine: { tx: 1 + (r.glam.waist - 1) * r.kg / Math.max(st.k, 1e-3) } });
  if (mon) {   // monster hero: its silhouette is the character (kept even in the 'classic' style), no glamour styling, own skin / eyes / props
    const ll = (look && look.lifelike) || {};
    Object.assign(r, { monster: look.monster, k: Math.max(st.k, 0.6), kg: 0, glam: null, eyes: 1, skin: mon.skin, eyeGlow: mon.eyeGlow || null,
      hideHair: !!mon.hideHair, cape: mon.cape || null, emblem: mon.emblem || null });
    // the designer's outfit colour repaints the hero suit; everything else is the monster's own
    if (r.outfit && /^#[0-9a-f]{6}$/i.test(ll.top || '')) r.outfit = Object.assign({}, r.outfit, { top: ll.top });
  }
  return r;
}

// ---- sculpt spec (bones + warps) from the resolved style and the avatar landmarks
export function sculptSpec(R, LM, avatarId) {
  if (!LM) return null;
  const warps = [], hs = LM.hs, B = LM.bones, H = LM.eyes.y + 0.1;
  if (R.face) for (const w of R.face(LM)) warps.push(w);
  // maturing pass for youthful-reading avatars: smaller eyes, longer jaw, defined cheekbones (applied in every style)
  if (avatarId === 'brunette') {
    for (const e of [LM.eyeL, LM.eyeR]) warps.push({ c: e.clone(), r: [0.022 * hs, 0.018 * hs, 0.03 * hs], s: [0.88, 0.86, 0.95], tree: ['Head'], k: 1 });
    warps.push({ c: LM.chin.clone(), r: [0.06 * hs, 0.05 * hs, 0.07 * hs], d: [0, -0.008 * hs, 0.002 * hs], s: [0.92, 1.12, 1], tree: ['Head'], k: 1 });
  }
  // eyes (all mentors): soft enlargement of the lids around each eye + rigid eyeball scale (eyeScale)
  if (R.eyes > 1.001) for (const e of [LM.eyeL, LM.eyeR]) warps.push({ c: e.clone(), r: [0.026 * hs, 0.022 * hs, 0.035 * hs], s: R.eyes, tree: ['Head'], core: 0.45, k: 1 });
  if (R.glam && R.kg > 0) {
    const g = R.glam, k = R.kg;
    // bust: two soft lifts on the chest front (on the torso bones only, never the arms), hips: flanks outward
    const by = B.LeftBreast ? (B.LeftBreast.y + B.RightBreast.y) / 2 : (B.Spine2 ? B.Spine2.y - 0.01 * H / 1.7 : H * 0.72);
    for (const sx of [-1, 1]) {
      const bx = B.LeftBreast ? (sx > 0 ? Math.max(B.LeftBreast.x, B.RightBreast.x) : Math.min(B.LeftBreast.x, B.RightBreast.x)) : LM.eyes.x + sx * 0.085 * H / 1.7;
      const fz = frontZ(LM.root, bx, by, 0.03);
      if (fz > -1e8) warps.push({ c: v3(bx, by, fz - 0.045 * H / 1.7), r: [0.085 * H / 1.7, 0.085 * H / 1.7, 0.09 * H / 1.7], s: [1 + (g.bust - 1) * 0.8, g.bust, 1 + (g.bust - 1) * 1.15], d: [0, 0.004, 0.006], bones: ['Spine1', 'Spine2', 'LeftBreast', 'RightBreast'], k });
      if (B.Hips) warps.push({ c: v3(B.Hips.x + sx * 0.12 * H / 1.7, B.Hips.y - 0.04 * H / 1.7, B.Hips.z - 0.01), r: [0.12 * H / 1.7, 0.13 * H / 1.7, 0.14 * H / 1.7], s: [g.hips, 1, 1 + (g.hips - 1) * 0.5], bones: ['Hips', 'LeftUpLeg', 'RightUpLeg', 'LeftButtock', 'RightButtock'], k });
    }
    if (LM.mouth) warps.push({ c: LM.mouth.clone(), r: [0.03 * hs, 0.016 * hs, 0.03 * hs], s: [1.03, g.lips, 1 + (g.lips - 1) * 0.6], tree: ['Head'], core: 0.2, k });
  }
  if (R.muscles && R.k > 0) {
    for (const mu of R.muscles) for (const side of ['Left', 'Right']) {
      const a = B[side + mu.bone], cn = { Arm: 'ForeArm', ForeArm: 'Hand', UpLeg: 'Leg', Leg: 'Foot' }[mu.bone], b = B[side + cn]; if (!a || !b) continue;
      const ax = b.clone().sub(a), len = ax.length(); ax.normalize(); const c = a.clone().addScaledVector(ax, len * mu.at), sxo = Math.sign(a.x - LM.eyes.x) || 1;
      const dir = mu.dir === 'front' ? v3(0, 0, 1) : mu.dir === 'back' ? v3(0, 0, -1) : v3(sxo, 0, 0);
      dir.addScaledVector(ax, -dir.dot(ax)).normalize();
      const bones = mu.bone === 'Arm' && mu.at < 0.2 ? [side + 'Arm', side + 'Shoulder'] : [side + mu.bone];
      warps.push({ c, ax, ra: len * mu.ra, rr: 0.12 * H / 1.7, amt: mu.amt, dir, bias: mu.bias, bones, k: R.k });
    }
  }
  const eyeMeshes = { mpfb: /high-poly/i, brunette: /Wolf3D_Eye/i, avaturn: /^Eyes$/i, avatarsdk: /Eyeball/i }[avatarId];
  return { bones: R.bones, k: R.k, warps, eyeMeshes, eyeScale: R.eyes, eyeK: 1, eyeCentres: [LM.eyeL, LM.eyeR] };
}

// ---- props: low-poly, shared materials, parented to bones (follow every pose / walk); built from the baked bind pose
const _mats = new Map();
export function propMat(hex, o) {
  const key = hex + JSON.stringify(o || {}); if (_mats.has(key)) return _mats.get(key);
  const m = new THREE.MeshStandardMaterial(Object.assign({ color: new THREE.Color(hex), roughness: 0.55, metalness: 0 }, o || {}));
  m.userData.shared = true; _mats.set(key, m); return m;
}
function boneBind(armature, name) {
  let sk = null; armature.traverse(o => { if (!sk && o.isSkinnedMesh && o.skeleton) sk = o.skeleton; });
  if (!sk) return null; const i = sk.bones.findIndex(b => b.name === name); if (i < 0) return null;
  return { bone: sk.bones[i], inv: sk.boneInverses[i].clone(), pos: new THREE.Vector3().setFromMatrixPosition(new THREE.Matrix4().copy(sk.boneInverses[i]).invert()) };
}
// add geometry given in bind (armature) coordinates under a bone
function attach(armature, boneName, mesh) {
  const b = boneBind(armature, boneName); if (!b) return null;
  mesh.matrixAutoUpdate = false; mesh.matrix.copy(b.inv); mesh.castShadow = true; mesh.receiveShadow = false; mesh.name = 'sero_prop_' + mesh.name; mesh.userData.prop = true;
  b.bone.add(mesh); return mesh;
}
const place = (geo, x, y, z, rx, ry, rz) => { geo.rotateX(rx || 0); geo.rotateY(ry || 0); geo.rotateZ(rz || 0); geo.translate(x, y, z); return geo; };
function ellipseRing(c, rx, rz, tube, y, seg) {   // band around a horizontal ellipse (hats, headbands, hi-vis)
  const g = new THREE.TorusGeometry(1, tube, 6, seg || 28); g.rotateX(Math.PI / 2); g.scale(rx, 1, rz); g.translate(c.x, y, c.z); return g;
}

// a tube along a curve that tapers from r0 to r1, with shallow growth ridges (horns)
function taperTube(curve, r0, r1, seg, rad, ridge) {
  const g = new THREE.TubeGeometry(curve, seg, 1, rad, false), pos = g.attributes.position, p = new THREE.Vector3(), c = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    const ring = Math.floor(i / (rad + 1)), t = ring / seg; curve.getPointAt(t, c);
    const r = (r0 + (r1 - r0) * Math.pow(t, 0.8)) * (1 + (ridge || 0) * Math.sin(t * Math.PI * 14) * (1 - t));
    p.fromBufferAttribute(pos, i).sub(c).normalize().multiplyScalar(r).add(c); pos.setXYZ(i, p.x, p.y, p.z);
  }
  g.computeVertexNormals();
  // tip glow: vertex colours from dark keratin at the root to the aura near the tip (read by hornMat)
  const col = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) { const t = Math.floor(i / (rad + 1)) / seg, k = Math.pow(t, 3); col.set([0.08 + 0.9 * k, 0.06 + 0.4 * k, 0.05 + 0.1 * k], i * 3); }
  g.setAttribute('color', new THREE.BufferAttribute(col, 3));
  return g;
}
function hornMat(aura) { return propMat('#ffffff', { vertexColors: true, roughness: 0.38, metalness: 0.05, emissive: new THREE.Color(aura), emissiveIntensity: 0.12 }); }

export function buildProps(armature, LM, R, colours) {
  const out = []; if (!LM || !R.props || !R.props.length) return out;
  const hs = LM.hs, B = LM.bones, H = LM.eyes.y + 0.1, accent = R.accent || colours.accent || R.aura;
  const head = (y, dy) => slice(armature, ['Head'], y, dy || 0.012 * hs, 0.5, /hair|ponytail|lash|brow/i);
  const add = (bone, geo, mat, name) => { const m = new THREE.Mesh(geo, mat); m.name = name; if (attach(armature, bone, m)) out.push(m); return m; };
  const chestFront = (x, y) => { const z = frontZ(armature, x, y, 0.035); return z > -1e8 ? z : (B.Spine2 ? B.Spine2.z + 0.12 : 0.12); };
  for (const p of R.props) {
    try {
      if (p === 'headband') {
        const y = LM.eyes.y + 0.045 * hs, s = head(y); if (!s) continue;
        add('Head', ellipseRing(v3(s.cx, 0, s.cz), s.rx * 1.04, s.rz * 1.04, 0.009 * hs, y), propMat(accent, { roughness: 0.8 }), 'headband');
      } else if (p === 'wristbands') {
        for (const side of ['Left', 'Right']) {
          const h = B[side + 'Hand'], f = B[side + 'ForeArm']; if (!h || !f) continue;
          const ax = h.clone().sub(f).normalize(), at = h.clone().addScaledVector(ax, -0.045 * H / 1.7), r = limbRadius(armature, side + 'ForeArm', at, ax, 0.02) || 0.03;
          const g = new THREE.CylinderGeometry(r * 1.12, r * 1.12, 0.05 * H / 1.7, 14, 1, true); g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(v3(0, 1, 0), ax)); g.translate(at.x, at.y, at.z);
          add(side + 'ForeArm', g, propMat(accent, { roughness: 0.85, side: THREE.DoubleSide }), 'wristband' + side);
        }
      } else if (p === 'hardhat') {
        const y = LM.eyes.y + 0.05 * hs, s = head(y, 0.015 * hs) || head(LM.eyes.y + 0.04 * hs); if (!s) continue;
        const top = v3(s.cx, y, s.cz), dome = new THREE.SphereGeometry(1, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2); dome.scale(s.rx * 1.36, 0.115 * hs, s.rz * 1.3); dome.translate(top.x, top.y, top.z + 0.004 * hs);
        add('Head', dome, propMat('#F2B705', { roughness: 0.35 }), 'hardhat');
        const brim = new THREE.CylinderGeometry(1, 1, 0.006 * hs, 24); brim.scale(s.rx * 1.48, 1, s.rz * 1.5); brim.translate(top.x, top.y + 0.002 * hs, top.z + 0.012 * hs);
        add('Head', brim, propMat('#F2B705', { roughness: 0.35 }), 'hardhat_brim');
      } else if (p === 'hivis') {
        if (R.outfit && R.outfit.pattern === 'work') continue;    // painted into the work shirt instead (outfit.js)
        const bands = [B.Spine1 ? B.Spine1.y + 0.02 : H * 0.6, B.Spine2 ? B.Spine2.y + 0.04 : H * 0.7];
        for (const [i, y] of bands.entries()) {
          const s = slice(armature, ['Spine', 'Spine1', 'Spine2'], y, 0.015, 0.4); if (!s) continue;
          add(i ? 'Spine2' : 'Spine1', ellipseRing(v3(s.cx, 0, s.cz), s.rx * 1.035, s.rz * 1.05, 0.012, y, 32), propMat('#D8F04A', { roughness: 0.5, emissive: new THREE.Color('#5a6a10'), emissiveIntensity: 0.6 }), 'hivis' + i);
        }
      } else if (p === 'glasses') {
        const z = Math.max(LM.eyeL.z, LM.eyeR.z) + 0.024 * hs, mat = propMat('#2B2420', { roughness: 0.3, metalness: 0.4 }), r = 0.019 * hs * Math.max(1, R.eyes * 0.98);
        for (const e of [LM.eyeL, LM.eyeR]) add('Head', place(new THREE.TorusGeometry(r, 0.0018 * hs, 6, 24), e.x, e.y + 0.001 * hs, z), mat, 'glasses_rim');
        const br = new THREE.CylinderGeometry(0.0016 * hs, 0.0016 * hs, Math.abs(LM.eyeL.x - LM.eyeR.x) - 2 * r, 6); br.rotateZ(Math.PI / 2); br.translate(LM.eyes.x, LM.eyes.y + 0.006 * hs, z);
        add('Head', br, mat, 'glasses_bridge');
        for (const e of [LM.eyeL, LM.eyeR]) { const sx = Math.sign(e.x - LM.eyes.x), arm = new THREE.BoxGeometry(0.002 * hs, 0.002 * hs, 0.085 * hs); arm.translate(e.x + sx * r * 1.02, e.y + 0.004 * hs, z - 0.042 * hs); add('Head', arm, mat, 'glasses_arm'); }
      } else if (p === 'book') {
        const side = 'Right', h = B[side + 'Hand'], m1 = B[side + 'HandMiddle1']; if (!h) continue;
        const g = new THREE.BoxGeometry(0.2 * H / 1.7, 0.27 * H / 1.7, 0.045 * H / 1.7), c = (m1 || h).clone(); g.translate(c.x, c.y - 0.06, c.z + 0.035);
        add(side + 'Hand', g, propMat('#7A2E2E', { roughness: 0.7 }), 'book');
        const pg = new THREE.BoxGeometry(0.205 * H / 1.7, 0.255 * H / 1.7, 0.036 * H / 1.7); pg.translate(c.x + 0.004, c.y - 0.06, c.z + 0.035); add(side + 'Hand', pg, propMat('#EFE6D2', { roughness: 0.9 }), 'book_pages');
      } else if (p === 'pendant') {
        const y = (B.Spine2 ? B.Spine2.y : H * 0.72) + 0.05 * H / 1.7, x = LM.eyes.x, z = chestFront(x, y) + 0.008;
        add('Spine2', place(new THREE.OctahedronGeometry(0.016 * H / 1.7, 0), x, y, z), propMat(R.aura, { roughness: 0.15, metalness: 0.3, emissive: new THREE.Color(R.aura), emissiveIntensity: 0.9 }), 'pendant');
        const ny = (B.Neck ? B.Neck.y : y + 0.12), ns = slice(armature, ['Neck', 'Spine2'], ny - 0.01, 0.02, 0.3);
        if (ns) { const ch = new THREE.TorusGeometry(1, 0.0016, 4, 24, Math.PI); ch.rotateX(Math.PI / 2 + 0.95); ch.scale(ns.rx * 1.05, 1, ns.rz * 1.2); ch.translate(ns.cx, (ny + y) / 2 + 0.01, ns.cz + 0.01); add('Spine2', ch, propMat('#C9B37E', { metalness: 0.8, roughness: 0.3 }), 'pendant_chain'); }
      } else if (p === 'tie') {
        const y0 = B.Neck ? B.Neck.y - 0.02 : H * 0.8, y1 = (B.Spine1 ? B.Spine1.y : H * 0.6) - 0.02, x = LM.eyes.x, z = chestFront(x, (y0 + y1) / 2) + 0.006;
        const sh = new THREE.Shape(); sh.moveTo(-0.012, 0); sh.lineTo(0.012, 0); sh.lineTo(0.03, -(y0 - y1) + 0.03); sh.lineTo(0, -(y0 - y1)); sh.lineTo(-0.03, -(y0 - y1) + 0.03); sh.closePath();
        const g = new THREE.ExtrudeGeometry(sh, { depth: 0.006, bevelEnabled: false }); g.translate(x, y0, z); add('Spine2', g, propMat(accent, { roughness: 0.45 }), 'tie');
      } else if (p === 'pocket') {
        const y = (B.Spine2 ? B.Spine2.y : H * 0.72) + 0.01, sx = Math.sign(LM.eyeL.x - LM.eyes.x), x = LM.eyes.x + sx * 0.1 * H / 1.7, z = chestFront(x, y) + 0.004;
        const g = new THREE.ConeGeometry(0.022, 0.03, 3); g.rotateZ(Math.PI); g.translate(x, y + 0.012, z); add('Spine2', g, propMat('#C6A35C', { roughness: 0.5 }), 'pocket');
      } else if (p === 'robe' && R.outfit && R.outfit.robe) {
        const o = R.outfit.robe, yb = B.LeftFoot.y + 0.07 * H / 1.7;
        const m = skirt(armature, LM, { yTop: (B.Spine ? B.Spine.y : B.Hips.y + 0.08) + 0.01, yBot: yb, flare: o.flare, folds: o.folds, foldAmp: o.foldAmp, colour: o.colour, hem: o.hem ? R.aura : null, name: 'robe', fit: 1.05, rings: 16, seg: 48 });
        if (m) out.push(m);
      } else if (p === 'robe') {
        const sk = robeSkirt(armature, LM, R, colours); if (sk) out.push(sk);
      } else if (p === 'jacket' && R.outfit && R.outfit.jacket) {
        const o = R.outfit.jacket, m = skirt(armature, LM, { yTop: (B.Spine ? B.Spine.y : B.Hips.y + 0.08) + 0.02, yBot: B.Hips.y - 0.1 * H / 1.7, flare: o.flare || 1.03, colour: o.colour, name: 'jacket', fit: 1.035, rings: 6, seg: 36, roughness: 0.8, open: 0.1 });
        if (m) out.push(m);
      } else if (p === 'sleeves' && R.outfit && R.outfit.sleeves) {
        const o = R.outfit.sleeves; sleeves(armature, LM, { colour: o.colour, from: o.from, flare: o.flare, folds: o.folds, hem: o.hem ? R.aura : null }).forEach(m => out.push(m));
      } else if (p === 'glow') {
        const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d'), gr = x.createRadialGradient(32, 32, 0, 32, 32, 32);
        gr.addColorStop(0, 'rgba(255,255,255,0.9)'); gr.addColorStop(0.4, 'rgba(255,255,255,0.35)'); gr.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = gr; x.fillRect(0, 0, 64, 64);
        const t = new THREE.CanvasTexture(c), sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, color: new THREE.Color(R.aura), transparent: true, opacity: 0.45, depthWrite: false, blending: THREE.AdditiveBlending }));
        sp.scale.set(0.9, 0.9, 1); sp.name = 'sero_prop_glow'; sp.userData.prop = true; sp.userData.glow = true; sp.position.set(0, 0.06, 0); armature.add(sp); out.push(sp);
      } else if (p === 'apple') {
        const h = B.RightHandMiddle1 || B.RightHand; if (!h) continue; add('RightHand', place(new THREE.SphereGeometry(0.035, 12, 8), h.x, h.y - 0.03, h.z + 0.04), propMat('#C0262D', { roughness: 0.35 }), 'apple');
      } else if (p === 'coin') {
        const h = B.RightHandMiddle1 || B.RightHand; if (!h) continue; add('RightHand', place(new THREE.CylinderGeometry(0.02, 0.02, 0.004, 16), h.x, h.y - 0.02, h.z + 0.03, Math.PI / 2), propMat('#D4AF37', { metalness: 0.9, roughness: 0.25 }), 'coin');
      } else if (p === 'mic') {
        const h = B.RightHandMiddle1 || B.RightHand; if (!h) continue; const g = new THREE.CylinderGeometry(0.012, 0.009, 0.14, 10); g.translate(h.x, h.y - 0.02, h.z + 0.03); add('RightHand', g, propMat('#1B1B1E', { roughness: 0.4 }), 'mic');
        add('RightHand', place(new THREE.SphereGeometry(0.02, 10, 8), h.x, h.y + 0.06, h.z + 0.03), propMat('#7E8288', { metalness: 0.7, roughness: 0.35 }), 'mic_head');
      } else if (p === 'mask' || p === 'headphones') {
        const y = LM.eyes.y + (p === 'mask' ? 0.05 : 0.08) * hs, s = head(y); if (!s) continue;
        if (p === 'mask') add('Head', ellipseRing(v3(s.cx, 0, s.cz), s.rx * 1.05, s.rz * 1.05, 0.012 * hs, y), propMat('#6C5B9E', { roughness: 0.9 }), 'mask');
        else { const band = new THREE.TorusGeometry(1, 0.005 * hs, 6, 20, Math.PI); band.scale(s.rx * 1.12, 0.1 * hs, 1); band.translate(s.cx, LM.eyes.y + 0.02 * hs, s.cz); add('Head', band, propMat('#22252B', { roughness: 0.4 }), 'headphones_band');
          for (const sx of [-1, 1]) add('Head', place(new THREE.CylinderGeometry(0.026 * hs, 0.026 * hs, 0.018 * hs, 14), s.cx + sx * s.rx * 1.1, LM.eyes.y - 0.01 * hs, s.cz, 0, 0, Math.PI / 2), propMat(accent, { roughness: 0.4 }), 'headphones_cup'); }
      } else if (p === 'horns') {   // monster: two swept-back horns from the upper forehead (tapered, ridged, dark keratin to a glowing tip)
        const y = LM.eyes.y + 0.075 * hs, s = head(y); if (!s) continue;
        for (const sx of [-1, 1]) {
          const r0 = v3(s.cx + sx * s.rx * 0.55, y, s.cz + s.rz * 0.55), u = 0.11 * hs;
          const curve = new THREE.CatmullRomCurve3([r0, r0.clone().add(v3(sx * u * 0.35, u * 0.65, -u * 0.15)), r0.clone().add(v3(sx * u * 0.65, u * 1.05, -u * 0.75)),
            r0.clone().add(v3(sx * u * 0.7, u * 1.0, -u * 1.45))]);
          add('Head', taperTube(curve, 0.016 * hs, 0.0015 * hs, 28, 10, 0.12), hornMat(R.aura), 'horn');
        }
      } else if (p === 'icecrown') {   // a slim ice tiara: a thin silver band over the hairline, small crystal points, tallest in the middle
        const y = LM.eyes.y + 0.062 * hs, s = head(y); if (!s) continue;
        const ice = propMat('#DDF6FF', { roughness: 0.06, metalness: 0.15, transparent: true, opacity: 0.9, emissive: new THREE.Color(R.aura), emissiveIntensity: 0.12 });
        const silver = propMat('#D9DEE6', { roughness: 0.22, metalness: 0.9 });
        const pts = []; for (let i = 0; i <= 24; i++) { const a = (i / 24 - 0.5) * 2.6; pts.push(new THREE.Vector3(s.cx + Math.sin(a) * s.rx * 1.01, y, s.cz + Math.cos(a) * s.rz * 1.01)); }
        add('Head', new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 48, 0.0018 * hs, 6), silver, 'tiara');
        for (let i = 0; i < 7; i++) {
          const a = (i - 3) / 3 * 1.05, front = Math.cos(a / 1.05 * Math.PI / 2), len = (0.008 + 0.022 * front * front) * hs;
          const g = new THREE.ConeGeometry(0.0035 * hs * (0.7 + 0.5 * front), len, 6); g.translate(0, len / 2, 0);
          g.rotateZ(-0.25 * Math.sin(a)); g.translate(s.cx + Math.sin(a) * s.rx * 1.015, y, s.cz + Math.cos(a) * s.rz * 1.015);
          add('Head', g, ice, 'tiara_crystal');
        }
      } else if (p === 'cape' && B.Spine2 && B.Neck) {   // monster hero: a long cape from the shoulders, falling behind the back to the calves
        const yTop = B.Neck.y - 0.03 * H / 1.7, yBot = (B.LeftLeg ? B.LeftLeg.y : B.Hips.y - 0.45 * H / 1.7) - 0.18 * H / 1.7;
        const sl = slice(armature, ['Spine2', 'Spine1'], B.Spine2.y, 0.03, 0.45); if (!sl) continue;
        const w = sl.rx * 2.5, hgt = yTop - yBot, g = new THREE.PlaneGeometry(1, 1, 16, 24), pos = g.attributes.position;
        for (let i = 0; i < pos.count; i++) {
          const u = pos.getX(i) + 0.5, v = 0.5 - pos.getY(i);                   // u across, v down (0 at the shoulders)
          const spread = 0.62 + 0.38 * Math.min(1, v * 2.2), x = sl.cx + (u - 0.5) * w * spread;
          const wrap = Math.cos((u - 0.5) * Math.PI) * sl.rz * 0.55;             // wraps around the back
          const fold = Math.sin(u * Math.PI * 7) * 0.012 * v;                     // soft vertical folds, deeper towards the hem
          pos.setXYZ(i, x, yTop - v * hgt, sl.cz - sl.rz * 1.08 - wrap - 0.03 * v - fold);
        }
        g.computeVertexNormals();
        const capeM = propMat(R.cape || R.aura, { roughness: 0.75, side: THREE.DoubleSide });
        add('Spine2', g, capeM, 'cape');
        const cg = new THREE.CylinderGeometry(0.011 * H / 1.7, 0.011 * H / 1.7, 0.003, 20); cg.rotateX(Math.PI / 2);   // a small flat brooch
        const clasp = place(cg, sl.cx, yTop + 0.004, chestFront(sl.cx, yTop) + 0.002);
        add('Spine2', clasp, propMat('#B8A46A', { metalness: 0.8, roughness: 0.35 }), 'cape_clasp');
      } else if (p === 'emblem' && B.Spine2) {   // monster hero: a glowing abstract chest emblem (original shape: a split diamond)
        const y = B.Spine2.y + 0.035 * H / 1.7, x = LM.eyes.x, z = chestFront(x, y) + 0.004, sz = 0.05 * H / 1.7, col = R.emblem || R.aura;
        const sh = new THREE.Shape(); sh.moveTo(0, sz); sh.lineTo(sz * 0.8, 0); sh.lineTo(0, -sz * 1.1); sh.lineTo(-sz * 0.8, 0); sh.closePath();
        const hole = new THREE.Path(); hole.moveTo(0, sz * 0.55); hole.lineTo(sz * 0.12, 0); hole.lineTo(0, -sz * 0.6); hole.lineTo(-sz * 0.12, 0); hole.closePath(); sh.holes.push(hole);
        const g = new THREE.ExtrudeGeometry(sh, { depth: 0.004, bevelEnabled: true, bevelSize: 0.0015, bevelThickness: 0.0015, bevelSegments: 1 }); g.translate(x, y, z);
        add('Spine2', g, propMat(col, { roughness: 0.3, metalness: 0.2, emissive: new THREE.Color(col), emissiveIntensity: 0.8 }), 'emblem');
      } else if (p === 'gauntlets') {   // monster hero: armoured forearm guards with a glowing seam
        for (const side of ['Left', 'Right']) {
          const h = B[side + 'Hand'], f = B[side + 'ForeArm']; if (!h || !f) continue;
          const ax = h.clone().sub(f), len = ax.length(); ax.normalize();
          const at = f.clone().addScaledVector(ax, len * 0.62), r = (limbRadius(armature, side + 'ForeArm', at, ax, 0.02) || 0.04) * 1.12;
          const g = new THREE.CylinderGeometry(r * 1.08, r * 0.95, len * 0.62, 18, 1, true); g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(v3(0, 1, 0), ax)); g.translate(at.x, at.y, at.z);
          add(side + 'ForeArm', g, propMat('#2A2F27', { roughness: 0.4, metalness: 0.6, side: THREE.DoubleSide }), 'gauntlet' + side);
          const seam = new THREE.TorusGeometry(r * 1.09, r * 0.06, 6, 24); seam.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(v3(0, 0, 1), ax));
          seam.translate(at.x + ax.x * len * 0.2, at.y + ax.y * len * 0.2, at.z + ax.z * len * 0.2);
          add(side + 'ForeArm', seam, propMat(R.aura, { emissive: new THREE.Color(R.aura), emissiveIntensity: 1.0, roughness: 0.3 }), 'gauntlet_seam' + side);
        }
      } else if (p === 'belt' && B.Hips) {   // monster hero: a broad belt with a glowing buckle
        const y = B.Hips.y + 0.07 * H / 1.7, s = slice(armature, ['Hips', 'Spine'], y, 0.02, 0.45); if (!s) continue;
        add('Hips', ellipseRing(v3(s.cx, 0, s.cz), s.rx * 1.05, s.rz * 1.08, 0.016 * H / 1.7, y, 36), propMat('#1C1E22', { roughness: 0.45, metalness: 0.4 }), 'belt');
        const bz = s.cz + s.rz * 1.08 + 0.01, bk = new THREE.BoxGeometry(0.06 * H / 1.7, 0.045 * H / 1.7, 0.012); bk.translate(s.cx, y, bz);
        add('Hips', bk, propMat(R.aura, { metalness: 0.6, roughness: 0.25, emissive: new THREE.Color(R.aura), emissiveIntensity: 0.7 }), 'belt_buckle');
      }
    } catch (e) { console.warn('prop ' + p, e); }
  }
  return out;
}
// flowing robe skirt over the legs: a skinned flared tube from the hips to mid-calf (Hips -> thighs -> shins), opaque, glowing hem
function robeSkirt(armature, LM, R, colours) {
  let body = null; armature.traverse(o => { if (!body && o.isSkinnedMesh && o.skeleton.bones.some(b => b.name === 'LeftUpLeg')) body = o; });
  if (!body) return null;
  const sk = body.skeleton, bi = n => sk.bones.findIndex(b => b.name === n), B = LM.bones; if (!B.Hips || !B.LeftLeg || !B.LeftFoot) return null;
  const iH = bi('Hips'), iUL = bi('LeftUpLeg'), iUR = bi('RightUpLeg'), iLL = bi('LeftLeg'), iLR = bi('RightLeg');
  const top = B.Hips.y + 0.03, knee = (B.LeftLeg.y + B.RightLeg.y) / 2, bot = knee - (knee - B.LeftFoot.y) * 0.62;
  const s0 = slice(armature, ['Hips', 'Spine'], top, 0.03, 0.3) || { cx: B.Hips.x, cz: B.Hips.z, rx: 0.17, rz: 0.12 };
  const sl = slice(armature, ['LeftUpLeg', 'RightUpLeg', 'Hips'], B.Hips.y - 0.1, 0.03, 0.3) || s0;
  const sxL = Math.sign(B.LeftUpLeg.x - B.Hips.x) || 1, RR = 28, S = 12, P = [], SI = [], SW = [], HEM = [], idx = [];
  for (let a = 0; a <= S; a++) {
    const q = a / S, y = top + (bot - top) * q, flare = 1.06 + 0.42 * Math.pow(q, 1.25), rx = Math.max(s0.rx, sl.rx) * flare, rz = Math.max(s0.rz, sl.rz) * flare * 1.1;
    for (let r = 0; r <= RR; r++) {
      const th = r / RR * Math.PI * 2, cx = Math.sin(th), cz = Math.cos(th);
      P.push(s0.cx + cx * rx, y, s0.cz + cz * rz);
      const leftSide = cx * sxL > 0, side = Math.min(1, Math.abs(cx) * 1.3), wl = Math.min(1, q * 1.5) * (0.3 + 0.7 * side);
      const wKnee = y < knee ? Math.min(1, (knee - y) / Math.max(0.05, knee - bot)) * 0.55 * wl : 0;
      SI.push(iH, leftSide ? iUL : iUR, leftSide ? iLL : iLR, 0); SW.push(1 - wl, wl - wKnee, wKnee, 0);
      HEM.push(q > 0.86 ? 1 : 0);
    }
  }
  for (let a = 0; a < S; a++) for (let r = 0; r < RR; r++) { const i0 = a * (RR + 1) + r, i1 = i0 + RR + 1; idx.push(i0, i1, i0 + 1, i1, i1 + 1, i0 + 1); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('seroHem', new THREE.Float32BufferAttribute(HEM, 1));
  g.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(SI, 4)); g.setAttribute('skinWeight', new THREE.Float32BufferAttribute(SW, 4)); g.setIndex(idx); g.computeVertexNormals();
  g.applyMatrix4(new THREE.Matrix4().copy(body.bindMatrix).invert());
  const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(colours.robe || colours.top || '#ECE6F5'), roughness: 0.78, side: THREE.DoubleSide });
  const uA = { value: new THREE.Color(R.aura) };
  mat.onBeforeCompile = sh => { sh.uniforms.seroAura = uA;
    sh.vertexShader = 'attribute float seroHem;\nvarying float vSeroHem;\n' + sh.vertexShader.replace('#include <uv_vertex>', '#include <uv_vertex>\n\tvSeroHem = seroHem;');
    sh.fragmentShader = 'uniform vec3 seroAura;\nvarying float vSeroHem;\n' + sh.fragmentShader.replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n\ttotalEmissiveRadiance += seroAura * vSeroHem * 1.4;'); };
  mat.customProgramCacheKey = () => 'sero-robe';
  const m = new THREE.SkinnedMesh(g, mat); m.name = 'sero_prop_robe'; m.userData.prop = true; m.castShadow = true; m.frustumCulled = false;
  m.position.copy(body.position); m.quaternion.copy(body.quaternion); m.scale.copy(body.scale); body.parent.add(m); m.bind(sk, body.bindMatrix);
  return m;
}

// ---- gesture templates built with the avatar's own IK (so they fit every rig): both hands to targets in front of the body
export function ikTemplates(head, LM, armature) {
  const T = {}; if (!LM || !head.ikSolve || !armature.getObjectByName('Spine2')) return T;
  armature.updateMatrixWorld(true);
  const B = LM.bones, H = LM.eyes.y + 0.1, sx = Math.sign(LM.eyeL.x - LM.eyes.x) || 1;   // +sx = the avatar's Left side in armature x
  const chestY = B.Spine2 ? B.Spine2.y : H * 0.72, waistY = B.Spine1 ? B.Spine1.y : H * 0.6, front = frontZ(armature, LM.eyes.x, chestY, 0.05);
  const fz = front > -1e8 ? front : (B.Spine2 ? B.Spine2.z + 0.12 : 0.12);
  // bind-space target -> world, relative to the chest as posed now (the rest pose differs a little from the bind pose)
  const sp2 = armature.getObjectByName('Spine2'), aq = armature.getWorldQuaternion(new THREE.Quaternion());
  const toWorld = p => { const c = sp2.getWorldPosition(new THREE.Vector3()); return p.clone().sub(B.Spine2 || p).applyQuaternion(aq).add(c); };
  const solve = (side, p) => {
    const links = side === 'Right'
      ? [{ link: 'RightHand', minx: -0.6, maxx: 0.6, miny: -1, maxy: 1, minz: -0.6, maxz: 0.6, maxAngle: 0.15 }, { link: 'RightForeArm', minx: -0.5, maxx: 1.5, miny: -1.5, maxy: 1.5, minz: -3, maxz: 0.5, maxAngle: 0.25 }, { link: 'RightArm', minx: -1.5, maxx: 1.5, miny: -1.2, maxy: 1.2, minz: -1, maxz: 3 }]
      : [{ link: 'LeftHand', minx: -0.6, maxx: 0.6, miny: -1, maxy: 1, minz: -0.6, maxz: 0.6, maxAngle: 0.15 }, { link: 'LeftForeArm', minx: -0.5, maxx: 1.5, miny: -1.5, maxy: 1.5, minz: -0.5, maxz: 3, maxAngle: 0.25 }, { link: 'LeftArm', minx: -1.5, maxx: 1.5, miny: -1.2, maxy: 1.2, minz: -3, maxz: 1 }];
    head.ikSolve({ iterations: 24, root: side + 'Shoulder', effector: side + 'HandMiddle1', links }, toWorld(p), false, null);
    const o = {}; links.forEach(x => { const q = x.bone.quaternion; o[x.link + '.quaternion'] = { x: q.x, y: q.y, z: q.z, w: q.w }; }); return o;
  };
  const both = (pl, pr) => Object.assign(solve('Left', pl), solve('Right', pr));
  try {
    // L = avatar's left side (+sx), R = right side (-sx)
    T.sero_steeple = both(v3(LM.eyes.x + sx * 0.03, chestY - 0.06, fz + 0.16), v3(LM.eyes.x - sx * 0.03, chestY - 0.06, fz + 0.16));
    T.sero_together = both(v3(LM.eyes.x + sx * 0.025, waistY + 0.02, fz + 0.13), v3(LM.eyes.x - sx * 0.025, waistY + 0.02, fz + 0.13));
    T.sero_cross = both(v3(LM.eyes.x - sx * 0.13, chestY - 0.1, fz + 0.06), v3(LM.eyes.x + sx * 0.13, chestY - 0.07, fz + 0.1));
    T.sero_clap = both(v3(LM.eyes.x + sx * 0.02, chestY + 0.02, fz + 0.24), v3(LM.eyes.x - sx * 0.02, chestY + 0.02, fz + 0.24));
    T.sero_open = both(v3(LM.eyes.x + sx * 0.22, waistY + 0.04, fz + 0.18), v3(LM.eyes.x - sx * 0.22, waistY + 0.04, fz + 0.18));
    T.sero_book = solve('Right', v3(LM.eyes.x - sx * 0.1, chestY - 0.1, fz + 0.14));
    T.sero_chin = solve('Right', LM.chin.clone().add(v3(-sx * 0.01, -0.02, 0.05)));
    T.sero_pump = solve('Right', v3(LM.eyes.x - sx * 0.25, LM.eyes.y + 0.12, fz + 0.05));
    if (B.Hips) T.sero_hip = solve('Left', v3(B.Hips.x + sx * 0.2 * H / 1.7, B.Hips.y + 0.06, B.Hips.z + 0.02));
    T.sero_calm = both(v3(LM.eyes.x + sx * 0.18, waistY - 0.02, fz + 0.2), v3(LM.eyes.x - sx * 0.18, waistY - 0.02, fz + 0.2));
  } catch (e) { console.warn('ik templates', e); }
  Object.assign(head.gestureTemplates, T);
  return Object.keys(T);
}
export { expandSym };
