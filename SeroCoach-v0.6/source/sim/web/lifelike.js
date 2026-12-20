// Sero Coach - LIFELIKE companion (DESIGN.md section 3 + 10.4).
// Realistic 3D human mentors (TalkingHead, MIT) standing / walking world-locked beside the user in the glasses view.
//   * GLB avatars with ARKit + Oculus viseme blendshapes and Mixamo-compatible rigs (C:\Temp\serocoach_deps\avatars, /deps/avatars/)
//   * real walk cycle (walking.fbx) synced to step cadence, idle breathing + weight shifts + micro-motion, natural blinks (~15/min),
//     saccades and real eye contact with the user (eyeball morphs calibrated per avatar), beat gestures on stressed words
//   * emotions through blendshape moods, gestures (wave, point, thumbs, nod, handup, cheer + per-mentor signature moves), IK pointing
//   * lip-sync from neural TTS word timings: speakTTS({audio, words:[{text, offset_ms, duration_ms}]})
//   * realism (lifelike/realism.js): Realism Max / Balanced / Battery - physical skin (wrap-light subsurface, pores, roughness
//     variation), wet eyes, soft hairline + strand highlight, IBL from the live camera frame, PCF shadows, film composite (grain,
//     vignette, bloom, colour match), AgX tone mapping; auto Battery on the Air3 / when fps < 24
//   * mentor signature styles (lifelike/styles.js + sculpt.js): Cartoon hero (default) / Heroic / Classic proportions baked into the
//     bind pose, props, posture, idle hold, walk feel, rim / aura colour; Glamour styling switch for the women mentors (adults only)
//   * speaking close-up: when the mentor talks to you (still, facing) the view eases to a head-and-shoulders 3/4 shot
//   * transparent canvas over the camera / waveguide (black = see-through)
// Same surface as mascot.js (window.SeroCompanion), so app.js and the Android WebView bridge can swap renderers:
//   window.SeroLifelike = { setLook, getLook, update({headYaw, headPitch, walking, cadence, heading}), emote, gesture, pointAt,
//     speak(on|level), say, breath, callCoach(look, name, opts), dismissCoach, setVisible, info, speakTTS, stopSpeech, destroy,
//     setRealism('max'|'balanced'|'battery'|'auto'), setStyle({style:'cartoon'|'heroic'|'classic', glamour:bool}) }
// Avatars are generic fictional people, never the likeness of a real person (DESIGN.md section 8); mentors are original characters.
// Licences: mpfb.glb CC0 (default). brunette (CC BY-NC), avaturn and avatarsdk (non-commercial) are for prototyping only.
// Needs the import map entries "three", "three/addons/" (three 0.186.1) and "talkinghead".
import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { FBXLoader } from 'three/addons/loaders/FBXLoader.js';
import { TalkingHead } from 'talkinghead';
import { MODES, addHook, poreTexture, skinHook, hairHook, irisHook, eyeOcclusionHook, hairEdge, toPhysical, CamEnv, Post, monsterSkinHook, monsterUniforms, heroSkinHook, heroUniforms } from './lifelike/realism.js';
import { sculpt, landmarks, faceMasks, eyeCalibration, headRatio } from './lifelike/sculpt.js';
import { STYLES, MENTOR, MONSTERS, resolveStyle, sculptSpec, buildProps, ikTemplates } from './lifelike/styles.js';
import { prepGarments, hairStreak } from './lifelike/outfit.js';
import { StuntRun, STUNTS, STUNT_NAMES, prepClip, libraryDef, HOLD_DEF, HANDS_BUSY } from './lifelike/stunts.js';
import { findMotion, loadMotion, motionIndex } from './lifelike/motions.js';
import { findObjects, loadObject, standIn } from './lifelike/objects.js';
import { Cinema } from './lifelike/cinema.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
// speaking close-up framing: eyes at ndc +0.26 (upper-middle third), head top at most ndc 0.86 (headroom), frame bottom
// at the shoulder line = shoulder joints - 0.015 m (scaled by body size): head and shoulders, never the chest or below
// inS / outS: seconds to ease in / out; holdS: the close-up holds this long after the voice stops (gaps between sentences)
// built-in stunts the composer recognises (library motions are matched by motions.js MOTION_WORDS)
const PERFORM_STUNTS = [['bike', /\b(ride|riding|rides|cycle|cycling)\b[^.?!]{0,30}\b(bike|bicycle|cycle)\b|\b(bike|bicycle)\b/], ['fly', /\b(fly|flying|soar|take off)\b/],
  ['backflip', /\bback ?flips?\b|\bsomersaults?\b/], ['frontflip', /\bfront ?flips?\b/], ['cartwheel', /\bcart ?wheels?\b/],
  ['jump', /\bjump(ing)? around\b|\bhop(ping)? around\b/], ['dance', /\b(dance|dancing)\b/]];
export const CLOSE = { eyeNdc: 0.26, eyeMin: 0.13, topNdc: 0.86, below: -0.01, inS: 3.0, outS: 2.6, holdS: 2.2 };   // in/out: a calm walk-in, not a jump
const damp = (a, b, rate, dt) => a + (b - a) * (1 - Math.exp(-rate * dt));
const wrapA = a => Math.atan2(Math.sin(a), Math.cos(a));
const dampA = (a, b, rate, dt) => a + wrapA(b - a) * (1 - Math.exp(-rate * dt));
const HEX = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i;
const isHex = c => typeof c === 'string' && HEX.test(c.trim());
function hash(s) { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
const LSK = 'sero.lifelike.';
const lsGet = (k, d) => { try { const v = localStorage.getItem(LSK + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } };
const lsSet = (k, v) => { try { localStorage.setItem(LSK + k, JSON.stringify(v)); } catch (e) { /* private mode */ } };
const isAir3 = () => /IMA301|INMO/i.test(navigator.userAgent || '') || !!(window.SERO_OPTS && window.SERO_OPTS.lowPower);

// ------------------------------------------------------------------ avatars + mentor casting
// mats: material-name groups that can be recoloured. 'top' / 'bottom' = clothing, 'hair' = hair cards.
// skin / eyes / hair / lashes: material-name patterns for the realism upgrade. eye: per-avatar gaze trim (eyeLook baseline,
// radians of head pitch that the eyes compensate), lids: upper-lid baseline (eyeBlink) between blinks.
export const AVATARS = {
  mpfb:      { file: 'mpfb.glb', body: 'F', license: 'CC0', mats: { top: ['Human.female_casualsuit01'], hair: ['Human.ponytail01'] }, shoes: true, uvSplit: true,
               skin: /^Human\.body$/, eyes: /high-poly/, irisFix: true, hair: /ponytail/, lashes: /eyelash|eyebrow/, lids: 0.0, wide: 0.12, eyeUp: 0.04, skinRough: [0.46, 0.6] },
  brunette:  { file: 'brunette.glb', body: 'F', license: 'CC BY-NC 4.0 (prototype only)',
               mats: { top: ['Wolf3D_Outfit_Top'], bottom: ['Wolf3D_Outfit_Bottom'], hair: ['Wolf3D_Hair'] }, hide: ['Wolf3D_Glasses'],
               skin: /Wolf3D_(Skin|Body)/, eyes: /Wolf3D_Eye/, hair: /Wolf3D_Hair/, lids: 0.0, wide: 0.0, eyeUp: 0.0, skinRough: [0.48, 0.62] },
  avaturn:   { file: 'avaturn.glb', body: 'F', license: 'non-commercial (prototype only)',
               mats: { top: ['avaturn_look_0_material'], hair: ['avaturn_hair_0_material', 'avaturn_hair_1_material'] },
               skin: /^(Head|Body)$/, eyes: /^Eyes$/, hair: /avaturn_hair/, lashes: /Eyelash|EyeAO/, lids: 0.0, wide: 0.06, eyeUp: 0.02, skinRough: [0.45, 0.58] },
  avatarsdk: { file: 'avatarsdk.glb', body: 'M', license: 'non-commercial (prototype only)',
               mats: { top: ['outfit_top'], bottom: ['outfit_bottom'] },
               skin: /Avatar(Head|Body)/, eyes: /Eyeball/, lashes: /Eyelashes/, lids: 0.0, wide: 0.08, eyeUp: 0.05, skinRough: [0.47, 0.6],
               // vendor logo on the chest + a label tag in the shirt albedo: covered with plain fabric copied from below (x, y, w, h, dy as texture fractions)
               paint: { outfit_top: [[0.49, 0.575, 0.24, 0.085, 0.095], [0.82, 0.8, 0.17, 0.135, -0.18]] } },
  // retired 2026-11 (TITAN / VEX / GRANITE / EMBER / RIME heroes): only the SEROBRO spec mentors below remain (models/retired_avatars)
  // the SEROBRO spec mentors (SEROBRO_Mentor_Appearance_Analysis rev 4): Epic MetaHuman Creator characters (UE 5.8, scanned skin,
  // card hair, rig-logic ARKit face baked to blend shapes) converted by tools/heroforge/metahuman (mh_mentor.py -> mh_glb.py)
  mh_nova: { file: 'mh_nova.glb', body: 'F', license: 'MetaHuman (Epic Games MetaHuman licence; built in Unreal Engine 5.8)', noSculpt: true, metahuman: true, mats: {},
           skin: /^MH\.skin$/, eyes: /^MH\.eyes/, hair: null /* card hair keeps its own alpha material */, lashes: /^MH\.lashes/, lids: 0.0, wide: 0.0, eyeUp: 0.0, skinRough: [0.45, 0.6] },
  mh_kade: { file: 'mh_kade.glb', body: 'M', license: 'MetaHuman (Epic Games MetaHuman licence; built in Unreal Engine 5.8)', noSculpt: true, metahuman: true, mats: {},
           skin: /^MH\.skin$/, eyes: /^MH\.eyes/, hair: null, lashes: /^MH\.lashes/, lids: 0.0, wide: 0.0, eyeUp: 0.0, skinRough: [0.5, 0.65] },
  mh_sage: { file: 'mh_sage.glb', body: 'M', license: 'MetaHuman (Epic Games MetaHuman licence; built in Unreal Engine 5.8)', noSculpt: true, metahuman: true, mats: {},
           skin: /^MH\.skin$/, eyes: /^MH\.eyes/, hair: null, lashes: /^MH\.lashes/, lids: 0.0, wide: 0.0, eyeUp: 0.0, skinRough: [0.5, 0.65] },
  mh_vessa: { file: 'mh_vessa.glb', body: 'M', license: 'MetaHuman (Epic Games MetaHuman licence; built in Unreal Engine 5.8)', noSculpt: true, metahuman: true, mats: {},
           skin: /^MH\.skin$/, eyes: /^MH\.eyes/, hair: null, lashes: /^MH\.lashes/, lids: 0.0, wide: 0.0, eyeUp: 0.0, skinRough: [0.5, 0.65] },
  mh_hale: { file: 'mh_hale.glb', body: 'F', license: 'MetaHuman (Epic Games MetaHuman licence; built in Unreal Engine 5.8)', noSculpt: true, metahuman: true, mats: {},
           skin: /^MH\.skin$/, eyes: /^MH\.eyes/, hair: null, lashes: /^MH\.lashes/, lids: 0.0, wide: 0.0, eyeUp: 0.0, skinRough: [0.45, 0.6] }
};
// top/bottom/hair: outfit colours (null = keep the original texture). The 5 serobro.com mentors + main + the specialists.
// AVATARS[].body is the ONE source of truth for a mentor's gender: the body shape, the glamour styling (styles.js) and the voice
// (the client sends it with /api/tts, sim/tts.py swaps a voice of the other gender) all follow it. Bodies: mpfb, avaturn and brunette
// are women, avatarsdk is the only man, so every male coach (coaches.json "he": KADE, HALE, Kofi, Mateo, Hiro, Elias, Sentinel) is
// cast on avatarsdk and told apart by outfit colour + props. Female mentors (NOVA, SAGE, VESSA) are cast on adult-reading bodies
// only: mpfb (CC0) and avaturn; brunette (RPM) reads young, so it gets the maturing pass and never the glamour styling (styles.js AVATAR_ADULT).
export const CAST = {
  main:       { avatar: 'mpfb' },
  nova:       { avatar: 'mh_nova' },   // MetaHuman build: its own textures, hair and outfit colours (spec rev 4)
  kade:       { avatar: 'mh_kade' },   // MetaHuman build: robe, topknot, beard (spec rev 4)
  hale:       { avatar: 'mh_hale' },   // MetaHuman build: work jacket, low ponytail, yellow band (spec rev 4)
  sage:       { avatar: 'mh_sage' },   // MetaHuman build: silver hair, beard, brass spectacles, waistcoat (spec rev 4)
  vessa:      { avatar: 'mh_vessa' },   // MetaHuman build: bald, grey beard, charcoal robe, sash (spec rev 4)
  health:     { avatar: 'avatarsdk', top: '#2EC4B6', bottom: '#253040' },
  nutrition:  { avatar: 'brunette',  top: '#F4A259', bottom: '#5B8E7D' },
  sleep:      { avatar: 'mpfb',      top: '#3D5A80', hair: '#3B2A22' },
  mind:       { avatar: 'mpfb',      top: '#9B5DE5', hair: '#1F1A24' },
  social:     { avatar: 'avatarsdk', top: '#E76F51', bottom: '#2B2F3A' },
  career:     { avatar: 'brunette',  top: '#1D3557', bottom: '#2B2F3A' },
  learning:   { avatar: 'avatarsdk', top: '#FFD166', bottom: '#118AB2' },
  money:      { avatar: 'mpfb',      top: '#06D6A0', hair: '#C9A26B' },
  spirit:     { avatar: 'avatarsdk', top: '#C9ADA7', bottom: '#4A4458' },
  focus:      { avatar: 'brunette',  top: '#EF476F', bottom: '#20232B' },
  confidence: { avatar: 'mpfb',      top: '#FF9F1C', hair: '#2A1B12' },
  safety:     { avatar: 'avatarsdk', top: '#E63946', bottom: '#22252E' }
};
const NAME_TO_ID = { nova: 'nova', kade: 'kade', hale: 'hale', sage: 'sage', vessa: 'vessa', kofi: 'health', lucia: 'nutrition', noor: 'sleep',
  aiyana: 'mind', mateo: 'social', priya: 'career', hiro: 'learning', ingrid: 'money', elias: 'spirit', zara: 'focus', maya: 'confidence', sentinel: 'safety' };
// which cast entry a look stands for: explicit look.lifelike / mentor preset / forge mentor / coach id / name
export function castFor(look, idHint) {
  look = look || {};
  const ll = look.lifelike && typeof look.lifelike === 'object' ? look.lifelike : null;
  let id = (ll && ll.cast) || null;
  if (!id && /^mentor-/.test(look.preset || '')) id = look.preset.slice(7);
  if (!id && look.forge && look.forge.mentor && !look.forge.skills) id = look.forge.mentor;
  if (!id && idHint && CAST[idHint] && idHint !== 'main') id = idHint;
  if (!id) id = NAME_TO_ID[String(look.name || '').trim().toLowerCase()] || null;
  const base = Object.assign({}, CAST[id] || CAST.main);
  if (!CAST[id]) {   // the user's own designed companion: the default (CC0) body in its own Sero shirt; only an explicit hair colour is used
    if (isHex(look.hair)) base.hair = look.hair;
  }
  if (ll) for (const k of ['avatar', 'top', 'bottom', 'hair']) if (ll[k] !== undefined) base[k] = ll[k];
  const mon = MONSTERS[look.monster];   // monster hero: its own body (and hair colour unless the look sets one); the suit is a garment
  if (mon && !CAST[id]) { base.avatar = mon.avatar; if (!(ll && isHex(ll.hair)) && mon.hair) base.hair = mon.hair; }
  if (!AVATARS[base.avatar]) base.avatar = 'mpfb';
  base.id = CAST[id] ? id : 'main';
  base.gender = AVATARS[base.avatar].body;   // 'F' / 'M': drives glamour + the voice
  return base;
}

// ------------------------------------------------------------------ helpers: textures, recolouring, disposal
const MAP_KEYS = ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'emissiveMap', 'aoMap', 'alphaMap', 'specularMap', 'specularColorMap', 'specularIntensityMap', 'sheenColorMap', 'clearcoatMap', 'bumpMap'];
const _lin = c => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
function downscaleTextures(root, maxTex) {
  const seen = new Set();
  root.traverse(o => {
    if (!o.isMesh) return;
    (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => {
      for (const k of MAP_KEYS) {
        const t = m && m[k]; if (!t || seen.has(t) || !t.image) continue; seen.add(t);
        const img = t.image, w = img.width || 0, h = img.height || 0;
        if (Math.max(w, h) <= maxTex) continue;
        const s = maxTex / Math.max(w, h), c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(w * s)); c.height = Math.max(1, Math.round(h * s));
        const g = c.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(img, 0, 0, c.width, c.height);
        try { if (img.close) img.close(); } catch (e) { /* not an ImageBitmap */ }
        t.image = c; t.needsUpdate = true;
      }
    });
  });
}
function refLuminance(tex) {   // average linear luminance of a texture (alpha weighted) -> recolour reference
  try {
    const img = tex && tex.image; if (!img || !img.width) return 0.5;
    const c = document.createElement('canvas'); c.width = c.height = 32; const g = c.getContext('2d', { willReadFrequently: true });
    g.drawImage(img, 0, 0, 32, 32); const d = g.getImageData(0, 0, 32, 32).data; let s = 0, n = 0;
    for (let i = 0; i < d.length; i += 4) { const a = d[i + 3] / 255; if (a < 0.3) continue; s += a * (0.2126 * _lin(d[i]) + 0.7152 * _lin(d[i + 1]) + 0.0722 * _lin(d[i + 2])); n += a; }
    return n ? Math.max(0.02, s / n) : 0.5;
  } catch (e) { return 0.5; }
}
// texture-preserving recolour: keeps the fabric/hair detail (luminance) and moves its average to the target colour
function recolor(mat, hex, amount) {
  if (!mat) return;
  const u = mat.userData;
  if (!u.seroTint) {
    u.seroTint = { uTint: { value: new THREE.Color(1, 1, 1) }, uAmt: { value: 0 }, uRef: { value: mat.map ? refLuminance(mat.map) : 0.5 } };
    addHook(mat, 'a_recolor', sh => {
      Object.assign(sh.uniforms, u.seroTint);
      sh.fragmentShader = 'uniform vec3 uTint;\nuniform float uAmt;\nuniform float uRef;\n' + sh.fragmentShader.replace('#include <map_fragment>',
        '#include <map_fragment>\n  { float sLum = dot(diffuseColor.rgb, vec3(0.2126, 0.7152, 0.0722));\n' +
        '    vec3 sRec = uTint * clamp(pow(sLum / max(uRef, 0.02), 0.85), 0.0, 2.4);\n    diffuseColor.rgb = mix(diffuseColor.rgb, sRec, uAmt); }');
    });
  }
  if (isHex(hex)) { u.seroTint.uTint.value.set(hex.trim()); u.seroTint.uAmt.value = amount == null ? 0.88 : amount; }
  else u.seroTint.uAmt.value = 0;
}
// cover texture regions (logos) with nearby plain fabric so the knit detail survives; rects are [x, y, w, h, dy] fractions of the image
function paintOut(root, spec) {
  if (!spec) return 0; let n = 0;
  root.traverse(o => {
    if (!o.isMesh) return;
    (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => {
      const rects = m && spec[m.name], t = m && m.map; if (!rects || !t || !t.image || t.userData.seroPainted) return;
      const img = t.image, W = img.width, H = img.height; if (!W || !H) return;
      const c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d'); g.drawImage(img, 0, 0);
      for (const [x, y, w, h, dy] of rects) {
        const X = Math.round(x * W), Y = Math.round(y * H), Ww = Math.round(w * W), Hh = Math.round(h * H), D = Math.round(dy * H);
        g.drawImage(c, X, Y + D, Ww, Hh, X, Y, Ww, Hh);
      }
      try { if (img.close) img.close(); } catch (e) { /* not an ImageBitmap */ }
      t.image = c; t.needsUpdate = true; t.userData.seroPainted = true; n++;
    });
  });
  return n;
}
// mpfb hairline: the scalp under the ponytail cards gets a hair-coloured gradient painted into the head texture (no bare-skin gap)
function scalpTint(root, LM, spec) {
  if (!spec.hair || !LM || !LM.face) return 0;
  const face = LM.face, m = face.material, t = m && m.map; if (!t || !t.image || t.userData.seroScalp) return 0;
  let hair = null; root.traverse(o => { if (!hair && o.isMesh && spec.hair.test((o.material && o.material.name) || '')) hair = o; }); if (!hair) return 0;
  // scalp vertices = head vertices inside the hair shell's footprint above the brow line
  const hb = new THREE.Box3(); const hp = hair.geometry.attributes.position, v = new THREE.Vector3();
  const pts = []; for (let i = 0; i < hp.count; i += 3) { v.fromBufferAttribute(hp, i).applyMatrix4(hair.bindMatrix); pts.push(v.clone()); hb.expandByPoint(v); }
  const P = face.geometry.attributes.position, UV = face.geometry.attributes.uv; if (!UV) return 0;
  const img = t.image, W = img.width, H = img.height, c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  // average hair colour from the hair texture
  let col = 'rgba(70,45,30,', hm = hair.material && hair.material.map;
  try { if (hm && hm.image) { const cc = document.createElement('canvas'); cc.width = cc.height = 16; const gg = cc.getContext('2d'); gg.drawImage(hm.image, 0, 0, 16, 16); const d = gg.getImageData(0, 0, 16, 16).data; let r = 0, gr = 0, b = 0, n = 0; for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 128) { r += d[i]; gr += d[i + 1]; b += d[i + 2]; n++; } if (n) col = 'rgba(' + Math.round(r / n * 0.8) + ',' + Math.round(gr / n * 0.8) + ',' + Math.round(b / n * 0.8) + ','; } } catch (e) { /* tainted */ }
  const brow = LM.eyes.y + 0.035 * LM.hs; let n = 0;
  for (let i = 0; i < P.count; i++) {
    v.fromBufferAttribute(P, i).applyMatrix4(face.bindMatrix); if (v.y < brow || !hb.containsPoint(v)) continue;
    let near = 1e9; for (let j = 0; j < pts.length; j += 2) near = Math.min(near, pts[j].distanceToSquared(v));
    if (near > 0.012 * 0.012) continue;
    const a = Math.min(1, (v.y - brow) / (0.03 * LM.hs)) * 0.75, x = UV.getX(i) * W, y = (t.flipY ? 1 - UV.getY(i) : UV.getY(i)) * H, r = W / 110;
    const gr = g.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, col + a + ')'); gr.addColorStop(1, col + '0)'); g.fillStyle = gr; g.fillRect(x - r, y - r, 2 * r, 2 * r); n++;
  }
  try { if (img.close) img.close(); } catch (e) { /* not an ImageBitmap */ }
  t.image = c; t.needsUpdate = true; t.userData.seroScalp = n; return n;
}

// ------------------------------------------------------------------ procedural sneakers for barefoot avatars (mpfb.glb)
// Fitted to the foot vertices of the rest pose, skinned to Foot + ToeBase of the avatar's own skeleton, so they walk and bend with it.
const _sm = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
function addShoes(armature, colours) {
  let body = null, best = 0;
  armature.traverse(o => { if (o.isSkinnedMesh && o.geometry.attributes.position && o.skeleton.bones.some(b => b.name === 'LeftFoot') && (/body/i.test((o.material && o.material.name) || '') ? 1e7 : 0) + o.geometry.attributes.position.count > best) { best = (/body/i.test((o.material && o.material.name) || '') ? 1e7 : 0) + o.geometry.attributes.position.count; body = o; } });
  if (!body) return [];
  body.updateMatrixWorld(true); const bmi = new THREE.Matrix4().copy(body.bindMatrix).invert();
  const sk = body.skeleton, bi = name => sk.bones.findIndex(b => b.name === name);
  const pos = body.geometry.attributes.position, si = body.geometry.attributes.skinIndex, sw = body.geometry.attributes.skinWeight;
  const bindPos = i => new THREE.Vector3().setFromMatrixPosition(new THREE.Matrix4().copy(sk.boneInverses[i]).invert());
  const out = [];
  for (const side of ['Left', 'Right']) {
    const iF = bi(side + 'Foot'), iT = bi(side + 'ToeBase'); if (iF < 0 || iT < 0) continue;
    const set = new Set([iF, iT]); sk.bones.forEach((b, k) => { let p = b.parent; while (p) { if (p === sk.bones[iT]) set.add(k); p = p.parent; } });
    const pF = bindPos(iF), pT = bindPos(iT), up = new THREE.Vector3(0, 1, 0);
    const fwd = pT.clone().sub(pF); fwd.y = 0; if (fwd.lengthSq() < 1e-10) continue; fwd.normalize();
    const sd = new THREE.Vector3().crossVectors(up, fwd).normalize();
    const pts = [], v = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
      let w = 0; for (let k = 0; k < 4; k++) if (set.has(si.getComponent(i, k))) w += sw.getComponent(i, k);
      if (w < 0.6) continue;
      v.fromBufferAttribute(pos, i).applyMatrix4(body.bindMatrix).sub(pF);
      pts.push([v.dot(fwd), v.dot(up), v.dot(sd)]);
    }
    if (pts.length < 30) continue;
    let uMin = 1e9, f0 = 1e9, f1 = -1e9; pts.forEach(p => { uMin = Math.min(uMin, p[1]); f0 = Math.min(f0, p[0]); f1 = Math.max(f1, p[0]); });
    // robust foot frame: centre line + half width from percentiles, top height per zone (smoothed), so the shell is smooth, not lumpy
    const L = f1 - f0, low = pts.filter(p => p[1] < uMin + 0.34 * L), pct = (arr, k) => { const a = arr.slice().sort((x, y) => x - y); return a[clamp(Math.floor(k * (a.length - 1)), 0, a.length - 1)]; };
    const mid = pct(low.map(p => p[2]), 0.5), halfW = Math.max(pct(low.map(p => Math.abs(p[2] - mid)), 0.97), 0.16 * L);
    const N = 10, tops = new Array(N).fill(-1e9);
    low.forEach(p => { const q = clamp(Math.floor((p[0] - f0) / L * N), 0, N - 1); tops[q] = Math.max(tops[q], p[1]); });
    for (let q = 0; q < N; q++) if (tops[q] < -1e8) tops[q] = q ? tops[q - 1] : uMin + 0.2 * L;
    for (let q = N - 2; q >= 0; q--) tops[q] = Math.max(tops[q], tops[q + 1]);   // monotone envelope heel -> toe: no ripples on the vamp
    const topAt = x => { const f = clamp(x, 0, 1) * (N - 1), i = Math.min(N - 2, Math.floor(f)), t = _sm(0, 1, f - i); return tops[i] + (tops[i + 1] - tops[i]) * t; };
    const sole = uMin - 0.035 * L, fJ = pT.clone().sub(pF).dot(fwd), len = 1.15 * L, x0 = f0 - 0.04 * L;
    const S = 40, RR = 28, P = [], C = [], SI = [], SW = [], idx = [], band = [];
    const cUp = new THREE.Color(colours.upper), cSole = new THREE.Color(colours.sole), cAcc = new THREE.Color(colours.accent);
    for (let a = 0; a <= S; a++) {
      const q = a / S, fq = x0 + q * len;
      // plan-view outline: rounded heel, widest at the ball (~0.7), rounded toe; closes to a point at both ends
      const heel = Math.sqrt(Math.max(0, 1 - Math.pow(1 - clamp(q / 0.16, 0, 1), 2))), toe = Math.sqrt(Math.max(0, 1 - Math.pow(clamp((q - 0.84) / 0.16, 0, 1), 2.4)));
      const half = halfW * 1.13 * heel * toe * (0.84 + 0.16 * _sm(0.1, 0.68, q)) + 0.002 * L;
      // side-view: collar at the heel, sloping vamp, low rounded toe box; never below the foot's own top
      const prof = (0.3 - 0.13 * _sm(0.3, 0.78, q)) * L, need = topAt((fq - f0) / L) - sole + 0.025 * L;
      const ht = Math.max(prof, need) * Math.min(heel * 1.05, 1) * (0.3 + 0.7 * Math.sqrt(toe));
      for (let r = 0; r <= RR; r++) {
        const th = (r / RR) * Math.PI * 2, cs = Math.cos(th), sn = Math.sin(th);
        const ex = Math.sign(cs) * Math.pow(Math.abs(cs), 0.45), ey = sn < 0 ? -Math.pow(-sn, 0.18) : Math.pow(sn, 0.9);   // flat sole, domed upper
        const hh = ht * 0.5 * (1 + ey), lip = hh < 0.06 * L ? 1.045 : 1;     // the sole sticks out a little
        const P3 = pF.clone().addScaledVector(fwd, fq).addScaledVector(up, sole + hh).addScaledVector(sd, mid + half * ex * lip);
        P3.applyMatrix4(bmi); P.push(P3.x, P3.y, P3.z);
        const hn = hh / L, isSole = hn < 0.055;
        const stripe = !isSole && Math.abs(ex) > 0.55 && q > 0.24 && q < 0.74 && Math.abs(hn - (0.085 + 0.07 * (0.74 - q))) < 0.016;   // side stripe
        const tab = !isSole && q < 0.07 && hn > 0.16;                                                                           // heel tab
        const k = isSole ? 0 : stripe || tab ? 2 : 1; const col = [cSole, cUp, cAcc][k]; C.push(col.r, col.g, col.b); band.push(k);
        const wt = _sm(fJ - 0.06 * L, fJ + 0.12 * L, fq); SI.push(iF, iT, 0, 0); SW.push(1 - wt, wt, 0, 0);
      }
    }
    for (let a = 0; a < S; a++) for (let r = 0; r < RR; r++) { const i0 = a * (RR + 1) + r, i1 = i0 + RR + 1; idx.push(i0, i1, i0 + 1, i1, i1 + 1, i0 + 1); }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('color', new THREE.Float32BufferAttribute(C, 3));
    g.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(SI, 4)); g.setAttribute('skinWeight', new THREE.Float32BufferAttribute(SW, 4));
    g.setIndex(idx); g.computeVertexNormals();
    const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.55, metalness: 0, side: THREE.DoubleSide, envMapIntensity: 0.7 });
    const shoe = new THREE.SkinnedMesh(g, mat); shoe.name = 'sero_shoe_' + side; shoe.castShadow = true; shoe.frustumCulled = false; shoe.userData.band = band;
    shoe.position.copy(body.position); shoe.quaternion.copy(body.quaternion); shoe.scale.copy(body.scale);
    body.parent.add(shoe); shoe.bind(sk, body.bindMatrix); out.push(shoe);
  }
  return out;
}

function disposeDeep(root) {
  root.traverse(o => {
    if (o.geometry) o.geometry.dispose();
    const mats = o.material ? (Array.isArray(o.material) ? o.material : [o.material]) : [];
    mats.forEach(m => { if (m.userData && m.userData.shared) return; for (const k of MAP_KEYS) if (m[k] && !(m[k].userData && m[k].userData.shared)) m[k].dispose(); m.dispose(); });
    if (o.isSkinnedMesh && o.skeleton && o.skeleton.boneTexture) o.skeleton.boneTexture.dispose();
  });
}
let _blobTex = null;
function blobTex() {
  if (_blobTex) return _blobTex;
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  r.addColorStop(0, 'rgba(0,0,0,.62)'); r.addColorStop(0.35, 'rgba(0,0,0,.38)'); r.addColorStop(0.7, 'rgba(0,0,0,.1)'); r.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = r; g.fillRect(0, 0, 128, 128); _blobTex = new THREE.CanvasTexture(c); _blobTex.colorSpace = THREE.SRGBColorSpace; return _blobTex;
}
function b64ToArrayBuffer(b64) {
  const s = atob(String(b64).replace(/^data:[^,]*,/, '')), u = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i);
  return u.buffer;
}

// ------------------------------------------------------------------ emotions -> TalkingHead moods (+ a short expression kick)
const MOOD_OF = { happy: 'happy', excited: 'sero_excited', proud: 'sero_proud', playful: 'happy', calm: 'sero_calm', thinking: 'sero_thinking', concerned: 'sero_concerned',
  shy: 'sero_shy', loving: 'sero_loving' };   // shy / loving: partner mode (opt-in) only
const KICK = { excited: '😃', proud: '😊', playful: '😉', thinking: '🤔', happy: '🙂', shy: '😊', loving: '🙂' };
function addMoods(head) {
  const M = head.animMoods, mk = (from, baseline) => Object.assign({}, M[from], { baseline: Object.assign({}, M[from].baseline, { eyesLookDown: 0 }, baseline) });
  M.sero_calm = mk('neutral', { mouthSmile: 0.12, eyeSquintLeft: 0.06, eyeSquintRight: 0.06 });
  M.sero_thinking = mk('neutral', { browDownLeft: 0.3, browOuterUpRight: 0.25, mouthPressLeft: 0.25, mouthRollLower: 0.15 });
  M.sero_concerned = mk('neutral', { browInnerUp: 0.55, mouthFrownLeft: 0.22, mouthFrownRight: 0.22, mouthPressLeft: 0.2, mouthPressRight: 0.2, eyeSquintLeft: 0.12, eyeSquintRight: 0.12 });
  M.sero_excited = mk('happy', { mouthSmile: 0.42, eyeWideLeft: 0.18, eyeWideRight: 0.18, browInnerUp: 0.15 });
  M.sero_proud = mk('happy', { mouthSmile: 0.36, headRotateX: -0.06 });
  // partner mode: a bashful smile with a little blush (cheeks up, eyes dipping) and a soft, warm smile that holds eye contact
  M.sero_shy = mk('happy', { mouthSmile: 0.3, cheekSquintLeft: 0.3, cheekSquintRight: 0.3, eyeSquintLeft: 0.18, eyeSquintRight: 0.18, eyesLookDown: 0.18, browInnerUp: 0.2, headRotateX: 0.05 });
  M.sero_loving = mk('happy', { mouthSmile: 0.34, cheekSquintLeft: 0.15, cheekSquintRight: 0.15, eyeSquintLeft: 0.14, eyeSquintRight: 0.14, browInnerUp: 0.12 });
  // signature resting expressions (stronger = more readable at glasses size)
  M.sero_grin = mk('happy', { mouthSmile: 0.5, cheekSquintLeft: 0.25, cheekSquintRight: 0.25, eyeWideLeft: 0.12, eyeWideRight: 0.12, browOuterUpLeft: 0.15, browOuterUpRight: 0.15 });
  M.sero_smirk = mk('neutral', { mouthSmileLeft: 0.42, mouthSmileRight: 0.08, mouthDimpleLeft: 0.2, eyeSquintLeft: 0.22, eyeSquintRight: 0.12, browDownRight: 0.18, browOuterUpLeft: 0.22 });
  M.sero_firm = mk('neutral', { mouthPressLeft: 0.3, mouthPressRight: 0.3, browDownLeft: 0.28, browDownRight: 0.28, jawForward: 0.12, mouthSmile: 0.08 });
  M.sero_wise = mk('neutral', { mouthSmile: 0.22, browInnerUp: 0.22, browOuterUpLeft: 0.18, eyeSquintLeft: 0.1, eyeSquintRight: 0.1 });
  M.sero_serene = mk('neutral', { mouthSmile: 0.2, eyeSquintLeft: 0.18, eyeSquintRight: 0.18, browInnerUp: 0.1 });
  // wave = raised open hand, alternated left/right at the wrist
  const up = head.gestureTemplates.handup;
  head.gestureTemplates.sero_wave_a = Object.assign({}, up, { 'LeftHand.rotation': { x: -0.529, y: -0.2, z: 0.45 }, 'LeftForeArm.rotation': { x: -0.815, y: -0.25, z: 1.575 } });
  head.gestureTemplates.sero_wave_b = Object.assign({}, up, { 'LeftHand.rotation': { x: -0.529, y: -0.2, z: -0.35 }, 'LeftForeArm.rotation': { x: -0.815, y: 0.15, z: 1.575 } });
}

// ------------------------------------------------------------------ one avatar
const WALK_URL_KEY = 'sero-walk', _UP = new THREE.Vector3(0, 1, 0), AX_X = new THREE.Vector3(1, 0, 0), AX_Z = new THREE.Vector3(0, 0, 1);
const ARM_GEST = new Set(['wave', 'thumbs', 'handup', 'cheer', 'point', 'think']);
// mouth shaper (Person._mouth): the 14 visemes TalkingHead keys from the word timings, minus jawOpen
const VIS_KEYS = ['viseme_aa', 'viseme_O', 'viseme_E', 'viseme_I', 'viseme_U', 'viseme_PP', 'viseme_FF', 'viseme_DD', 'viseme_SS', 'viseme_kk', 'viseme_CH', 'viseme_nn', 'viseme_RR', 'viseme_TH'];
// how far each viseme opens the jaw (open vowels most, closures none); the rigs' visemes barely move the jaw on their own
const JAW_OF = { viseme_aa: 0.42, viseme_O: 0.3, viseme_E: 0.2, viseme_I: 0.12, viseme_U: 0.16, viseme_CH: 0.1, viseme_kk: 0.12, viseme_DD: 0.1, viseme_nn: 0.08,
  viseme_RR: 0.1, viseme_SS: 0.05, viseme_TH: 0.06, viseme_FF: 0, viseme_PP: 0 };
const MOUTH = { attack: 0.03, release: 0.065, jawMax: 0.36 };
const VISEMES = ['viseme_aa', 'viseme_O', 'viseme_E', 'viseme_I', 'viseme_U', 'viseme_PP', 'viseme_FF', 'viseme_DD', 'viseme_SS', 'viseme_kk', 'viseme_CH', 'viseme_nn', 'viseme_RR', 'viseme_TH', 'jawOpen'];
const EYE_LOOK = ['eyeLookOutLeft', 'eyeLookInLeft', 'eyeLookUpLeft', 'eyeLookDownLeft', 'eyeLookOutRight', 'eyeLookInRight', 'eyeLookUpRight', 'eyeLookDownRight'];
const GEST_OF = { pump: 'sero_pump', clap: 'sero_clap', open: 'sero_open', explain: 'index', chin: 'sero_chin', letsgo: 'index', calm: 'sero_calm', steeple: 'sero_steeple',
  cross: 'sero_cross', together: 'sero_together', book: 'sero_book', hip: 'sero_hip' };
const _q1 = new THREE.Quaternion(), _q2 = new THREE.Quaternion(), _q3 = new THREE.Quaternion(), _v1 = new THREE.Vector3(), _v2 = new THREE.Vector3(), _v3 = new THREE.Vector3();
class Person {
  constructor(stage, look, role, idHint) {
    this.stage = stage; this.role = role; this.idHint = idHint; this.look = Object.assign({}, look || {}); this.cast = castFor(this.look, idHint);
    // TalkingHead's hip/feet balance and eye contact read armature.position/quaternion, so the world placement lives on the
    // armature itself (pos/yaw below); the container group stays at the identity transform.
    this.group = new THREE.Group(); this.group.name = 'person:' + role; stage.world.add(this.group);
    this.pos = new THREE.Vector3();
    this.head = new TalkingHead(stage.el, { avatarOnly: true, avatarOnlyScene: this.group, avatarOnlyCamera: stage.camera,
      audioCtx: stage.audioCtx, lipsyncModules: ['en'], lipsyncLang: 'en', modelFPS: 60, avatarMood: 'sero_calm',
      avatarIdleEyeContact: 0.55, avatarIdleHeadMove: 0.45, avatarSpeakingEyeContact: 0.8, avatarSpeakingHeadMove: 0.55 });
    addMoods(this.head);
    this.head.speakTo = stage.camera;     // eye contact = the user's eyes (the virtual camera)
    this.loaded = false; this.loading = null; this.walking = false; this.emotion = 'calm'; this.mood = 'sero_calm'; this.gest = 'none';
    this.yaw = 0; this.nextGlance = 0; this.talk = 0; this.talkLevel = 0; this.breathLevel = null; this.nav = null; this.visemePeak = 0;
    this.eyeS = { yaw: 0, pitch: 0, ty: 0, tp: 0, mode: 'contact', until: 0, micro: 0, nextMicro: 0, blinkT0: -9, nextBlink: 1 + Math.random() * 2, blinks: 0, t0: performance.now() / 1000, dbl: false, blink: 0 };
    this.nod = 0; this.beatTimers = []; this.nextBeat = 0; this.nextBigBeat = 0; this.armBlend = 1; this.idleNext = 0; this.idleOn = false; this.mats = [];
    const blob = this.blob = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: blobTex(), transparent: true, depthWrite: false, opacity: 0.85, polygonOffset: true, polygonOffsetFactor: -2 }));
    blob.rotation.x = -Math.PI / 2; blob.position.y = 0.004; blob.renderOrder = 1; stage.world.add(blob);
  }
  get armature() { return this.head.armature; }
  get height() { return this.loaded ? this.head.avatarHeight : 1.72; }
  async load() {
    const spec = AVATARS[this.cast.avatar], st = this.stage, file = st.opts.avatarBase + spec.file, myTry = (this._try = (this._try || 0) + 1);
    this.endStunt(); this.rig = null;
    if (this.armature) { try { this.head.stopAnimation(); } catch (e) { console.warn("stopAnimation after a failed load", e); } this.armature.visible = false; (this.props || []).forEach(p => { p.visible = false; }); this._disposeMats(); this.armature.traverse(o => { if (o.userData && o.userData.seroOrig && o.material !== o.userData.seroOrig) o.material = o.userData.seroOrig; }); disposeDeep(this.armature); }
    this.loaded = false; this.avatarId = this.cast.avatar;
    const R = this.R = resolveStyle(this.cast.id, this.cast.avatar, this.look, st.styleOpts);
    let LM = null, sc = null;
    await this.head.showAvatar({ url: file, body: spec.body, lipsyncLang: 'en', avatarMood: R.mood || this.mood,
      baseline: Object.assign({ eyeBlinkLeft: 0.25, eyeBlinkRight: 0.25 }, spec.baseline || {}) }, null,
      gltf => {
        downscaleTextures(gltf.scene, st.opts.maxTexture); paintOut(gltf.scene, spec.paint); (spec.hide || []).forEach(n => { const o = gltf.scene.getObjectByName(n); if (o) o.visible = false; });
        // signature proportions baked into the bind pose (before TalkingHead reads the rig), then landmarks of the result
        try {
          LM = landmarks(gltf.scene);
          if (R.outfit && !spec.hero && !spec.metahuman) this.garments = prepGarments(gltf.scene, LM, spec, R.outfit);
          const S = spec.hero || spec.noSculpt ? null : sculptSpec(R, LM, this.cast.avatar);   // built bodies are already shaped
          if (S && (S.k > 0 || S.warps.length || S.eyeScale !== 1)) sc = sculpt(gltf.scene, S, Math.max(S.k, 1e-6));
          LM = landmarks(gltf.scene) || LM;
          faceMasks(gltf.scene, LM); this.eyeCal = eyeCalibration(gltf.scene, LM); scalpTint(gltf.scene, LM, spec);
          if (R.streak) hairStreak(gltf.scene, LM, R.streak, 0.7);
          this.headRatio = headRatio(gltf.scene, LM);
        } catch (e) { console.warn('sculpt', e); }
      });
    if (myTry !== this._try || this.disposed) return;
    this.LM = LM; this.sculpted = sc;
    this.armature.position.copy(this.pos); this.armature.quaternion.setFromAxisAngle(_UP, this.yaw);
    this.armature.updateMatrixWorld(true);
    this.shoes = [];
    if (spec.shoes) { try { this.shoes = addShoes(this.armature, this.shoeColours()); } catch (e) { console.warn('shoes', e); } }
    this.props = []; if (!spec.metahuman) try { this.props = buildProps(this.armature, LM, R, { accent: this.cast.top, top: this.cast.top, robe: this.cast.top }); } catch (e) { console.warn('props', e); }
    this.ikNames = []; try { this.ikNames = ikTemplates(this.head, LM, this.armature); } catch (e) { console.warn('ik', e); }
    this.armature.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = false; } });
    this.bones = {}; for (const n of ['Hips', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head', 'LeftShoulder', 'RightShoulder', 'LeftArm', 'RightArm', 'LeftUpLeg', 'RightUpLeg', 'LeftEye', 'RightEye']) this.bones[n] = this.armature.getObjectByName(n);
    // head-bone frame -> armature axes (gaze is measured in the head's own forward / up / left frame)
    const hb = this.bones.Head; let sk = null; this.armature.traverse(o => { if (!sk && o.isSkinnedMesh) sk = o.skeleton; });
    const hi = sk ? sk.bones.indexOf(hb) : -1; const qb = new THREE.Quaternion();
    if (hi >= 0) new THREE.Matrix4().copy(sk.boneInverses[hi]).invert().decompose(_v1, qb, _v2);
    const qi = qb.clone().invert(); this.hF = new THREE.Vector3(0, 0, 1).applyQuaternion(qi); this.hU = new THREE.Vector3(0, 1, 0).applyQuaternion(qi); this.hL = new THREE.Vector3(1, 0, 0).applyQuaternion(qi);
    this.applyColours();
    // hero boots: the body's own shoes (avatarsdk) take the boot colour (the white sneaker texture becomes a dark boot)
    const boots = R.outfit && R.outfit.hero && R.outfit.hero.boots;
    if (boots) this.armature.traverse(o => { if (o.isMesh && o.material && /shoes/i.test(o.material.name || '')) { const m = o.material.clone(); m.color.set(boots).multiplyScalar(0.8); m.roughness = 0.45; o.material = m; } });
    this.applyRealism(st.mode);
    const clip = await st.walkClip();
    if (clip && !this.head.animClips.find(x => x.url === WALK_URL_KEY + '-0')) this.head.animClips.push({ url: WALK_URL_KEY + '-0', clip: clip.clip, pose: clip.pose });
    if (R.mood && this.emotion === 'calm') { try { this.head.setMood(R.mood); this.mood = R.mood; } catch (e) { /* ignore */ } }
    this.loaded = true; this.idleNext = performance.now() / 1000 + 2;
    if (this.walking) { this.walking = false; this.setWalking(true, this.cadence); }
    st._post({ event: 'avatarLoaded', role: this.role, avatar: this.cast.avatar, style: R.style });
  }
  // ---- realism: materials per mode, built from the original glTF materials (kept for switching back)
  _disposeMats() { (this.mats || []).forEach(m => { try { m.dispose(); } catch (e) { /* ignore */ } }); this.mats = []; }
  applyRealism(mode) {
    if (!this.armature) return; const spec = AVATARS[this.cast.avatar], M = mode || MODES.max, LM = this.LM, R = this.R || {};
    this._disposeMats(); const built = this.mats, glam = R.glam && R.kg > 0 && !spec.metahuman ? R.glam : null, mk = glam ? glam.makeup.map(x => x * R.kg) : [0, 0, 0];
    let skins = 0, eyes = 0, hair = 0, soft = 0;
    this.armature.traverse(o => {
      if (!o.isMesh || (o.userData && o.userData.prop)) return;
      if (!o.userData.seroOrig) o.userData.seroOrig = o.material;
      const orig = o.userData.seroOrig; if (Array.isArray(orig)) return;
      const nm = orig.name || '';
      const make = phys => { const m = phys ? toPhysical(orig) : cloneStd(orig); built.push(m); return m; };
      // bald monster heroes (stone, symbiote): no hair, no eyebrows (the skin pattern covers the head)
      if (R.hideHair && ((spec.hair && spec.hair.test(nm)) || /eyebrow/i.test(nm + ' ' + o.name))) { o.visible = false; o.material = orig; return; }
      if (spec.hero && spec.skin && spec.skin.test(nm)) {   // heroforge skin: 3D patterns (no UV layout), vertex-painted regions
        const m = make(M.physical); m.metalness = 0; m.userData.seroSkin = true; m.vertexColors = !!orig.vertexColors;
        if (M.physical) { m.clearcoat = (R.skin && R.skin.gloss) || 0; m.clearcoatRoughness = 0.18; m.sheen = M.sheen ? 0.15 : 0; m.sheenRoughness = 0.55; m.sheenColor = new THREE.Color(1.0, 0.86, 0.8); m.specularIntensity = 0.5; }
        m.userData.seroDefs = 'hero' + (M.pores ? 'p' : '') + (M.sss ? 's' : '') + (R.skin ? R.skin.pattern : '');
        addHook(m, 'h_hero', heroSkinHook(heroUniforms(R.skin, M), { sss: M.sss }));
        o.material = m; skins++;
      } else if (spec.skin && spec.skin.test(nm)) {
        const m = make(M.physical); m.metalness = 0; m.metalnessMap = null; m.userData.seroSkin = true;
        if (M.physical) { m.clearcoat = 0; m.sheen = M.sheen ? 0.18 : 0; m.sheenRoughness = 0.55; m.sheenColor = new THREE.Color(1.0, 0.86, 0.8); m.specularIntensity = 0.55; m.ior = 1.4; }
        const U = { seroPore: { value: poreTexture() }, seroPoreAmt: { value: M.pores ? 0.9 : 0 }, seroPoreTile: { value: 38 }, seroSSS: { value: new THREE.Color(0.75, 0.26, 0.16).multiplyScalar(M.sss) },
          seroWrap: { value: 0.45 }, seroRough: { value: new THREE.Vector2(...(spec.skinRough || [0.45, 0.6])) }, seroAO: { value: 0.3 },
          seroGlam: { value: new THREE.Vector4(mk[0], mk[1], mk[2], 0) }, seroLipCol: { value: new THREE.Color('#A8384B') }, seroBlushCol: { value: new THREE.Color('#D9706C') },
          seroLidCol: { value: new THREE.Color(0.8, 0.66, 0.68) }, seroGlow: { value: 1 } };
        m.userData.seroDefs = (M.pores ? 'p' : '') + (M.sss ? 's' : '');
        addHook(m, 'b_skin', skinHook(U, { pores: M.pores, sss: M.sss }));
        if (R.skin) addHook(m, 'e_monster', monsterSkinHook(monsterUniforms(R.skin)));   // monster hero skin (styles.js MONSTERS)
        o.material = m; skins++;
      } else if (spec.eyes && spec.eyes.test(nm)) {
        const m = make(M.physical); m.metalness = 0; m.metalnessMap = null;
        if (M.physical) { m.clearcoat = 1; m.clearcoatRoughness = 0.04; m.roughness = 0.3; m.ior = 1.38; m.specularIntensity = 0.8; }
        else { m.roughness = 0.18; }
        m.envMapIntensity = 1.4; if (spec.irisFix && !R.eyeGlow) addHook(m, 'd_iris', irisHook()); if (!R.eyeGlow) addHook(m, 'e_eyeocc', eyeOcclusionHook());
        if (R.eyeGlow) {   // monster: solid glowing eyes in its colour (the iris texture would keep reading as a human eye)
          m.color = new THREE.Color(R.eyeGlow); m.map = null; m.emissive = new THREE.Color(R.eyeGlow); m.emissiveMap = null; m.emissiveIntensity = 1.3; m.needsUpdate = true; }
        o.material = m; eyes++;
      } else if (spec.hair && spec.hair.test(nm)) {
        const m = make(false); if (m.alphaTest > 0 || m.transparent) { m.alphaToCoverage = true; if (m.alphaTest > 0) m.alphaTest = Math.min(m.alphaTest, 0.35); }
        m.metalness = 0; m.metalnessMap = null; m.roughness = 0.55;
        if (LM && o.isSkinnedMesh && !o.geometry.attributes.seroEdge) soft += hairEdge(o, LM);
        if (!o.geometry.attributes.seroEdge) o.geometry.setAttribute('seroEdge', new THREE.BufferAttribute(new Float32Array(o.geometry.attributes.position.count).fill(1), 1));
        addHook(m, 'c_hair', hairHook({ seroHairSpec: { value: M.hairSpec ? 1 : 0 }, seroHairTint: { value: new THREE.Color(1, 0.93, 0.85) } }, { hairSpec: M.hairSpec }));
        m.userData.seroDefs = M.hairSpec ? 'h' : ''; o.material = m; hair++;
      } else if (/teeth|tongue/i.test(nm)) {   // inside the mouth: less light reaches it - darker, matte, no environment glow
        const m = make(false); m.metalness = 0; m.metalnessMap = null;
        if (/tongue/i.test(nm)) { m.color.multiplyScalar(0.62); m.roughness = 0.6; } else { m.color.multiplyScalar(0.86); m.roughness = 0.42; }
        m.envMapIntensity = 0.35; o.material = m;
      } else if (spec.lashes && spec.lashes.test(nm) && /lash/i.test(nm) && glam) {
        const m = make(false); m.color.multiplyScalar(0.5); o.material = m;
      } else o.material = orig;
    });
    this.realism = { mode: M.name, skins, eyes, hair, soft, physical: skins > 0 && built.some(m => m.isMeshPhysicalMaterial) };
  }
  applyColours() {
    if (!this.armature) return;
    const spec = AVATARS[this.cast.avatar], groups = spec.mats || {};
    const want = { top: this.cast.top, bottom: this.cast.bottom, hair: this.cast.hair };
    this.armature.traverse(o => {
      if (!o.isMesh) return;
      const m0 = o.userData.seroOrig || o.material;
      (Array.isArray(m0) ? m0 : [m0]).forEach(m => {
        for (const g of Object.keys(groups)) if (groups[g].includes(m.name) || groups[g].includes(o.name)) recolor(m, g !== 'hair' && m.userData.seroGarment ? null : want[g], g === 'hair' ? 0.8 : 0.88);
      });
      if (o.material !== m0 && o.material && m0 && m0.userData && m0.userData.seroTint && !o.material.userData.seroTint) this.applyRealism(this.stage.mode);
    });
  }
  // sneakers: deep neutral upper, a thin stripe in the outfit colour, off-white sole
  shoeColours() { const o = this.R && this.R.outfit, hb = o && o.hero && o.hero.boots;
    if (hb) return { upper: hb, sole: '#141518', accent: hb };   // hero boots: the shoes become the boot's foot
    return { upper: '#2a2d34', sole: '#ece7dd', accent: o && isHex(o.top) ? o.top : isHex(this.cast.top) ? this.cast.top : '#C6A35C' }; }
  recolourShoes() {
    const c = this.shoeColours(), k = [new THREE.Color(c.sole), new THREE.Color(c.upper), new THREE.Color(c.accent)];
    (this.shoes || []).forEach(sh => { const col = sh.geometry.attributes.color, b = sh.userData.band || [];
      for (let i = 0; i < col.count; i++) { const x = k[b[i] || 0]; col.setXYZ(i, x.r, x.g, x.b); } col.needsUpdate = true; });
  }
  setLook(look, idHint) {
    this.look = Object.assign({}, look || {}); const c = castFor(this.look, idHint), prev = this.cast;
    const mon = (look && look.monster) || '';
    const fileChanged = c.avatar !== prev.avatar || c.id !== prev.id || mon !== (this._monster || '') ||
      (c.id === 'main' && JSON.stringify((look && look.forge) || null) !== JSON.stringify(this._forge || null));
    this.cast = c; this._forge = (look && look.forge) || null; this._monster = mon;
    if (fileChanged || (!this.loaded && !this.loading)) this.reload();
    else {
      this.applyColours(); this.recolourShoes();
      // a monster's hero suit is a garment shader: the designer's suit colour goes straight into its uniform (no reload)
      const top = look && look.lifelike && look.lifelike.top;
      if (mon && isHex(top) && this.armature) this.armature.traverse(o => { const m = o.userData && o.userData.seroOrig; const U = m && m.userData && m.userData.seroGarment;
        if (U && U.gTop) U.gTop.value.set(top); });
    }
  }
  reload() { this.loading = this.load().catch(e => this.stage._fail(e)).finally(() => { this.loading = null; }); return this.loading; }
  setWalking(on, cadence) {
    this.cadence = cadence || this.cadence || 104;
    if (on === this.walking) { this._cadence(); return; }
    this.walking = on; if (!this.loaded) return;
    if (on) this.approachOn = false;
    const h = this.head;
    if (on) {
      h.stopGesture(400); this.idleOn = false;
      h.playAnimation(WALK_URL_KEY, null, 3600, 0);
      this._cadence();
    } else if (h.mixer) {
      // blend out of the walk from the current pose (no snap): the pose transition starts from where the legs are now
      Object.entries(h.poseAvatar.props).forEach(([k, v]) => { if (h.poseBase.props[k]) h.poseBase.props[k].copy(v); });
      h.stopAnimation(); this.idleNext = performance.now() / 1000 + 1.5;
    }
  }
  _cadence() {
    const h = this.head, clip = this.stage._walk;
    if (!h.mixer || !clip) return;
    const a = h.mixer.existingAction(clip.clip); if (!a) return;
    const w = (this.R && this.R.walk) || {};
    a.timeScale = clamp((this.cadence || 104) / clip.cadence * (w.speed || 1), 0.55, 1.9); this.timeScale = a.timeScale; this.walkAction = a;
  }
  setEmotion(e) {
    if (!MOOD_OF[e]) return; this.emotion = e;
    let m = MOOD_OF[e]; if (e === 'calm' && this.R && this.R.mood) m = this.R.mood;
    if (this.loaded && m !== this.mood) { try { this.head.setMood(m); } catch (err) { /* unknown mood */ } }
    this.mood = m;
    if (this.loaded && KICK[e] && !this.walking) this.head.playGesture(KICK[e], e === 'thinking' ? 2.6 : 1.6);
  }
  gesture(g, secs) {
    this.gest = g || 'none'; this.gestUntil = performance.now() + 1000 * (secs || 2.2); this.gestLeft = secs || 2.2;
    if (!this.loaded) return;
    const h = this.head, near = true;   // the hand on the user's side (avatar's right hand when facing the user)
    clearInterval(this._waveT); this.idleOn = false; this.idleNext = performance.now() / 1000 + (secs || 2.2) + 2;
    switch (g) {
      case 'wave': {
        let i = 0, n = Math.max(3, Math.round((secs || 2.2) / 0.34));
        h.playGesture('sero_wave_a', 0, near, 420); h.playGesture('🙂', 1.5);
        this._waveT = setInterval(() => { i++; if (i >= n) { clearInterval(this._waveT); h.stopGesture(700); return; } h.playGesture(i % 2 ? 'sero_wave_b' : 'sero_wave_a', 0, near, 300); }, 340);
        break;
      }
      case 'thumbs': h.playGesture('thumbup', secs || 2, near); h.playGesture('🙂', 1.5); break;
      case 'handup': h.playGesture('handup', secs || 2.4, near); break;
      case 'nod': h.playGesture('yes', secs || 1.4); break;
      case 'cheer': h.playGesture('handup', secs || 2, !near); h.playGesture('😃', 1.8); break;
      case 'point': h.playGesture('index', secs || 2.6, near); break;
      case 'think': if (h.gestureTemplates.sero_chin) h.playGesture('sero_chin', secs || 2.6, false, 600); h.playGesture('🤔', secs || 2.6); break;
      case 'breathe': break;
      default:
        if (GEST_OF[g] && h.gestureTemplates[GEST_OF[g]]) h.playGesture(GEST_OF[g], secs || 1.6, false, 450);
        else h.stopGesture(700);
    }
  }
  // ---- stunts (lifelike/stunts.js): one at a time; a new one replaces the running one
  startStunt(name, clip) { return STUNTS[name] ? this.startRun(name, STUNTS[name], { clip }) : false; }
  // any action through the stunt engine: a built-in stunt, a library clip (libraryDef), just holding (HOLD_DEF); opts: clip, hold, armLayer, jugTemplate, dur
  startRun(name, def, opts) {
    if (!this.loaded || !def) return false;
    this.endStunt(); clearInterval(this._waveT); this.gest = 'none';
    try { this.head.stopGesture(300); } catch (e) { /* ignore */ }
    this.idleOn = false;
    try { this.stuntS = new StuntRun(this, name, def, opts || {}); } catch (e) { console.warn('stunt', name, e); this.stuntS = null; return false; }
    this.stage._post({ event: 'stunt', name, phase: 'start', clip: !!(opts && opts.clip) });
    return true;
  }
  endStunt() { const S = this.stuntS; if (!S) return; this.stuntS = null; S.dispose(); this.lift = 0; this.idleNext = performance.now() / 1000 + 3;
    this.stage._post({ event: 'stunt', name: S.name, phase: 'end' }); }
  stopStunt() { if (this.stuntS) this.stuntS.stop(); }
  // steps while easing into / out of the speaking close-up: forward towards the user, backwards away (the walk clip reversed)
  approachWalk(v) {
    const h = this.head, clip = this.stage._walk; if (!this.loaded || !clip || this.walking || this.stuntS) v = 0;
    if (Math.abs(v) > 0.06) {   // low threshold: the eased start / end of the dolly also steps (no glide at either end)
      if (!this.approachOn) { this.approachOn = true; h.stopGesture(300); this.idleOn = false; h.playAnimation(WALK_URL_KEY, null, 3600, 0); }
      const a = h.mixer && h.mixer.existingAction(clip.clip); if (!a) return;
      const ts = clamp(Math.abs(v) / (1.5 / clip.clip.duration), 0.35, 1.5) * Math.sign(v);   // step rate follows the dolly speed
      a.timeScale = a.timeScale + (ts - a.timeScale) * 0.15;
    } else if (this.approachOn) {
      this.approachOn = false;
      if (!this.walking && h.mixer) { Object.entries(h.poseAvatar.props).forEach(([k, val]) => { if (h.poseBase.props[k]) h.poseBase.props[k].copy(val); }); h.stopAnimation(); }
    }
  }
  // speaking beats: a small head nod on stressed words, a signature hand gesture now and then
  get inClose() { return this.role === 'main' && this.stage.close > 0.12; }
  beat(strong) {
    const t = performance.now() / 1000; if (!this.loaded || this.walking || this.stuntS) return;
    this.nod = Math.min(1, this.nod + (strong ? 0.9 : 0.55));
    const R = this.R || {}, talk = (R.talk || []).filter(x => x !== 'beat' && x !== 'nod');
    if (strong && talk.length && !this.inClose && t > this.nextBigBeat && this.gest === 'none' && !this.head.gesture) {
      const g = talk[Math.floor(Math.random() * talk.length)], name = GEST_OF[g] || g;
      if (this.head.gestureTemplates[name]) { this.head.playGesture(name, 0.9 + Math.random() * 0.5, Math.random() < 0.3, 380); this.idleOn = false; this.idleNext = t + 3; }
      this.nextBigBeat = t + 3.2 + Math.random() * 2.5;
    }
  }
  scheduleBeats(words, wtimes) {
    this.clearBeats(); let last = -9, lastBig = -9;
    words.forEach((w, i) => {
      const s = String(w), tm = (wtimes[i] || 0) / 1000, clean = s.replace(/[^A-Za-z0-9']/g, '');
      const stressed = clean.length >= 6 || /\d/.test(clean) || (i > 0 && /[A-Z]/.test(clean[0] || '')) || /[!?]$/.test(s) || (i > 0 && /[,.;:]$/.test(String(words[i - 1])));
      if (!stressed || tm - last < 0.9) return; last = tm;
      const big = tm - lastBig > 2.6; if (big) lastBig = tm;
      this.beatTimers.push(setTimeout(() => this.beat(big), Math.max(0, tm * 1000 - 60)));
    });
  }
  clearBeats() { this.beatTimers.forEach(clearTimeout); this.beatTimers = []; }
  // point the arm at a world position (IK), index finger extended, head turned to it
  pointTo(world, secs, screen) {
    if (!this.loaded) return;
    const h = this.head; this.gest = 'point'; this.gestUntil = performance.now() + 1000 * (secs || 3); this.gestLeft = secs || 3; this.idleOn = false; this.idleNext = performance.now() / 1000 + (secs || 3) + 2;
    const hips = new THREE.Vector3(); h.objectHips.getWorldPosition(hips);
    // right hand = screen-left side when facing the user
    const toT = world.clone().sub(hips), plusX = new THREE.Vector3(1, 0, 0).applyQuaternion(this.armature.quaternion);   // +X = the avatar's left
    const useRight = toT.dot(plusX) < 0;
    h.playGesture('index', secs || 3, useRight, 500);
    const side = useRight ? 'Right' : 'Left';
    const links = useRight
      ? [{ link: 'RightHand', minx: -0.5, maxx: 0.5, miny: -1, maxy: 1, minz: -0.5, maxz: 0.5, maxAngle: 0.1 }, { link: 'RightForeArm', minx: -0.5, maxx: 1.5, miny: -1.5, maxy: 1.5, minz: -3, maxz: 0.5, maxAngle: 0.2 }, { link: 'RightArm', minx: -1.5, maxx: 1.5, miny: -1.2, maxy: 1.2, minz: -1, maxz: 3 }]
      : [{ link: 'LeftHand', minx: -0.5, maxx: 0.5, miny: -1, maxy: 1, minz: -0.5, maxz: 0.5, maxAngle: 0.1 }, { link: 'LeftForeArm', minx: -0.5, maxx: 1.5, miny: -1.5, maxy: 1.5, minz: -0.5, maxz: 3, maxAngle: 0.2 }, { link: 'LeftArm', minx: -1.5, maxx: 1.5, miny: -1.2, maxy: 1.2, minz: -3, maxz: 1 }];
    try { h.ikSolve({ iterations: 20, root: side + 'Shoulder', effector: side + 'HandMiddle1', links }, world.clone(), false, 600); }
    catch (e) { /* IK is best effort */ }
    if (screen) h.lookAt(screen.x, screen.y, 1500);
    this.lookTarget = { p: world.clone(), until: performance.now() / 1000 + (secs || 3) };
  }
  // eye contact (2026-12-05): with the webcam eye tracker running, look where the user's face actually is (they lean left -> the
  // mentor looks to their left); without it, into the camera as before
  _lookAtUser(ms) {
    const h = this.head, uf = window.SeroEyeTrack && window.SeroEyeTrack.userFace && window.SeroEyeTrack.userFace();
    if (!uf || !this.stage) { h.lookAtCamera(ms); return; }
    const W = this.stage.W || innerWidth, H = this.stage.Hh || innerHeight;
    h.lookAt(W * (0.5 + (uf.x - 0.5) * 0.8), H * (0.35 + (uf.y - 0.5) * 0.5), ms);
  }
  speakLevel(on) {   // mouth motion without TTS timings (browser speechSynthesis fallback)
    if (on === true) this.talkLevel = 0.8; else if (!on) this.talkLevel = 0; else this.talkLevel = clamp(+on || 0, 0, 1);
  }
  get speakingNow() { return !!(this.head && this.head.isSpeaking) || this.talkLevel > 0.01; }
  // ---- eyes: own gaze + blink controller (TalkingHead's eye morphs are overridden through `realtime`)
  _eyes(dt, now) {
    const h = this.head, mt = h.mtAvatar, E = this.eyeS, cam = this.stage.camera, B = this.bones, spec = AVATARS[this.cast.avatar], R = this.R || {};
    if (!B.Head || !B.LeftEye || !B.RightEye) return;
    const speaking = this.speakingNow;
    // gaze mode: eye contact (the user's eyes) with micro-saccades, short glances away (thinking / looking around), ahead when walking
    if (now > E.until) {
      const r = Math.random(), pContact = this.walking ? 0.35 : speaking ? 0.82 : 0.66;
      if (this.lookTarget && now < this.lookTarget.until) { E.mode = 'target'; E.until = this.lookTarget.until; }
      else if (r < pContact) { E.mode = 'contact'; E.until = now + (speaking ? 2.2 + Math.random() * 4.5 : 1.6 + Math.random() * 3.5); }
      else { E.mode = this.walking ? 'ahead' : 'away'; E.until = now + 0.5 + Math.random() * (this.walking ? 2 : 1.1);
        E.awayY = (Math.random() < 0.5 ? -1 : 1) * (0.18 + Math.random() * 0.3); E.awayP = speaking ? 0.06 + Math.random() * 0.12 : -0.12 + Math.random() * 0.2; }
    }
    // head frame (forward / up / left of the head bone, mapped from the bind pose)
    B.Head.getWorldQuaternion(_q1);
    const F = _v1.copy(this.hF).applyQuaternion(_q1), U = _v2.copy(this.hU).applyQuaternion(_q1), Lf = _v3.copy(this.hL).applyQuaternion(_q1);
    const pe = B.LeftEye.getWorldPosition(new THREE.Vector3()).add(B.RightEye.getWorldPosition(new THREE.Vector3())).multiplyScalar(0.5);
    let ty, tp;
    if (E.mode === 'contact' || E.mode === 'target') {
      const tgt = E.mode === 'target' && this.lookTarget ? this.lookTarget.p : cam.position;
      const d = tgt.clone().sub(pe).normalize();
      ty = Math.atan2(d.dot(Lf), d.dot(F)); tp = Math.atan2(d.dot(U), Math.hypot(d.dot(Lf), d.dot(F)));
      if (now > E.nextMicro) { E.micro = (Math.random() - 0.5) * 0.035; E.microP = (Math.random() - 0.5) * 0.02; E.nextMicro = now + 0.25 + Math.random() * 0.7; }
      ty += E.micro; tp += E.microP || 0;
      if (R.gaze === 'sharp') { ty *= 1.0; }
    } else if (E.mode === 'ahead') { ty = E.awayY * 0.4; tp = -0.08; }
    else { ty = E.awayY; tp = E.awayP; }
    tp += spec.eyeUp || 0;
    ty = clamp(ty, -0.62, 0.62); tp = clamp(tp, -0.42, 0.34);
    const jump = Math.hypot(ty - E.ty, tp - E.tp); E.ty = ty; E.tp = tp;
    E.yaw = damp(E.yaw, ty, 32, dt); E.pitch = damp(E.pitch, tp, 32, dt);   // saccade: ~40 ms
    if (jump > 0.22 && Math.random() < 0.3 && now - E.blinkT0 > 0.6) E.nextBlink = now;   // blinks often ride on big saccades
    // blink: ~15 / min (mean 4 s, exponential), 10 % doubles; close 70 ms, hold 40 ms, open 160 ms
    if (now >= E.nextBlink) { E.blinkT0 = now; E.blinks++; E.dbl = Math.random() < 0.1; E.nextBlink = now + 0.9 + -Math.log(1 - Math.random() * 0.98) * 3.1; }
    const bt = now - E.blinkT0, prof = t => t < 0 ? 0 : t < 0.07 ? t / 0.07 : t < 0.11 ? 1 : t < 0.27 ? 1 - (t - 0.11) / 0.16 : 0;
    const blink = Math.max(prof(bt), E.dbl ? prof(bt - 0.32) : 0); E.blink = blink;
    const cal = this.eyeCal || {}, C = k => cal[k] > 0.05 ? cal[k] : 0.45;
    const W = {
      eyeLookOutLeft: E.yaw > 0 ? E.yaw / C('eyeLookOutLeft') : 0, eyeLookInLeft: E.yaw < 0 ? -E.yaw / C('eyeLookInLeft') : 0,
      eyeLookInRight: E.yaw > 0 ? E.yaw / C('eyeLookInRight') : 0, eyeLookOutRight: E.yaw < 0 ? -E.yaw / C('eyeLookOutRight') : 0,
      eyeLookUpLeft: E.pitch > 0 ? E.pitch / C('eyeLookUpLeft') : 0, eyeLookUpRight: E.pitch > 0 ? E.pitch / C('eyeLookUpRight') : 0,
      eyeLookDownLeft: E.pitch < 0 ? -E.pitch / C('eyeLookDownLeft') : 0, eyeLookDownRight: E.pitch < 0 ? -E.pitch / C('eyeLookDownRight') : 0 };
    const set = (k, v) => { const o = mt[k]; if (o) { o.realtime = clamp(v, 0, 1); o.needsUpdate = true; } };
    for (const k of EYE_LOOK) set(k, W[k]);
    set('eyesLookDown', 0); set('eyesLookUp', 0); set('eyesClosed', 0);
    // lids: open between blinks, follow a downward gaze a little; a hint of eyeWide keeps the eyes bright
    const lidF = E.pitch < 0 ? Math.min(0.35, -E.pitch * 0.9) : 0, base = clamp((spec.lids || 0) + lidF, 0, 0.5);
    set('eyeBlinkLeft', base + (1 - base) * blink); set('eyeBlinkRight', base + (1 - base) * blink);
    const wide = (spec.wide || 0) * (1 - blink) * (E.pitch > 0.05 ? 1.3 : 1) + (R.gaze === 'sharp' ? 0.06 : 0);
    if (mt.eyeWideLeft) { set('eyeWideLeft', Math.max(wide, mt.eyeWideLeft.baseline || 0)); set('eyeWideRight', Math.max(wide, (mt.eyeWideRight && mt.eyeWideRight.baseline) || 0)); }
    if (R.gaze === 'sharp' && mt.eyeSquintLeft) { set('eyeSquintLeft', 0.18 * (1 - blink)); set('eyeSquintRight', 0.18 * (1 - blink)); }
    // eye contact quality (tests / HUD): angular error between the eye aim and the user's eyes
    const dC = cam.position.clone().sub(pe).normalize(), yC = Math.atan2(dC.dot(Lf), dC.dot(F)), pC = Math.atan2(dC.dot(U), Math.hypot(dC.dot(Lf), dC.dot(F))) + (spec.eyeUp || 0);
    E.err = Math.hypot(E.yaw - clamp(yC, -0.62, 0.62), E.pitch - clamp(pC, -0.42, 0.34));
  }
  // ---- posture / attitude on top of TalkingHead's pose (armature-space rotations, applied after its update every frame)
  _rot(name, axis, ang) {
    const b = this.bones[name]; if (!b || !b.parent || Math.abs(ang) < 1e-5) return;
    b.parent.updateWorldMatrix(true, false);
    this.armature.getWorldQuaternion(_q2).invert(); b.parent.getWorldQuaternion(_q3); _q3.premultiply(_q2);   // parent in armature space
    _q1.setFromAxisAngle(axis, ang); _q2.copy(_q3).invert().multiply(_q1).multiply(_q3);
    b.quaternion.premultiply(_q2);
  }
  _posture(dt, now) {
    const P = (this.R && this.R.posture) || {}, R = this.R || {}, h = this.head, w = R.walk || {};
    const gestOn = !!h.gesture || this.walking; this.armBlend = damp(this.armBlend, gestOn ? 0 : 1, 5, dt);
    const breathHz = R.idleMove === 'breathe' ? 1 / 5.5 : 1 / 4.2, br = Math.sin(now * Math.PI * 2 * breathHz), brAmp = R.idleMove === 'breathe' ? 2.2 : 1;
    this.nod = damp(this.nod, 0, 5, dt);
    let chest = (P.chest || 0) + 0.01 * br * brAmp, chin = (P.chin || 0) - 0.008 * br * brAmp + 0.07 * this.nod * Math.sin(Math.min(1, this.nod) * Math.PI);
    let sway = 0;
    if (!this.walking) {
      if (R.idleMove === 'bounce') { chest += 0.018 * Math.sin(now * Math.PI * 2 * 1.35); }
      else if (R.idleMove === 'sway') sway = 0.018 * Math.sin(now * Math.PI * 2 * 0.17);
    }
    if (this.speakingNow) chin += 0.012 * Math.sin(now * 7.1) * this.talk;
    this.armature.updateMatrixWorld(true);
    if (sway) this._rot('Spine', AX_Z, sway);
    this._rot('Spine2', AX_X, chest);
    this._rot('Head', AX_X, chin);
    const lift = (P.lift || 0) + 0.012 * br * brAmp, arms = (P.arms || 0) * this.armBlend, st = (P.stance || 0) + (this.walking ? (w.stance || 0) : 0);
    this._rot('LeftShoulder', AX_Z, lift); this._rot('RightShoulder', AX_Z, -lift);
    this._rot('LeftArm', AX_Z, arms); this._rot('RightArm', AX_Z, -arms);
    if (st) { this._rot('LeftUpLeg', AX_Z, st); this._rot('RightUpLeg', AX_Z, -st); }
    // speaking close-up (main): aim the face at the camera (pitch), so the mentor looks INTO the lens instead of down
    const cl = this.role === 'main' ? this.stage.close : 0;
    if (cl > 0.02 && this.bones.Head && this.hF) {
      this.armature.updateMatrixWorld(true); this.bones.Head.getWorldQuaternion(_q1);
      // measured from the eyes, not the head pivot (8 cm lower: at close-up distance that alone read as ~12 deg of error)
      const F = _v1.copy(this.hF).applyQuaternion(_q1), E = this.bones.LeftEye || this.bones.Head, pe = E.getWorldPosition(_v2);
      if (this.bones.RightEye) pe.add(this.bones.RightEye.getWorldPosition(_v3)).multiplyScalar(0.5);
      const d = _v3.copy(this.stage.camera.position).sub(pe).normalize();
      const err = Math.asin(clamp(d.y, -1, 1)) - Math.asin(clamp(F.y, -1, 1));
      this.headAim = damp(this.headAim || 0, clamp(-err, -0.45, 0.45), 6, dt); this._rot('Head', AX_X, this.headAim * 0.85 * cl);
      // ...and keep the head turn within ~10 deg of the lens: TalkingHead's speaking head moves swung the face up to 37 deg
      // (near profile) at head-and-shoulders distance; the excess beyond the soft limit is turned back (split neck / head)
      const yawErr = Math.atan2(F.z * d.x - F.x * d.z, F.x * d.x + F.z * d.z), ex = (yawErr - clamp(yawErr, -0.18, 0.18)) * cl;
      if (Math.abs(ex) > 1e-4) { this._rot('Neck', _UP, ex * 0.5); this.armature.updateMatrixWorld(true); this._rot('Head', _UP, ex * 0.5); }
    } else this.headAim = damp(this.headAim || 0, 0, 6, dt);
    // springy walk (NOVA): extra vertical bob in step with the gait
    if (this.walking && this.walkAction && (w.bounce || 1) > 1) {
      const ph = (this.walkAction.time / this.stage._walk.clip.duration) * 2 * Math.PI * 2;
      this.armature.position.y += ((w.bounce || 1) - 1) * 0.012 * (0.5 - 0.5 * Math.cos(ph));
    }
  }
  // ---- mouth shaper: runs after TalkingHead's own morph update and writes the final mouth influences. TalkingHead keys each
  // viseme as a separate triangle; overlapping keys stacked two full shapes (over-stretched lips), the jaw stayed shut (teeth
  // behind closed-looking lips) and shapes popped on and off. Here: fast-attack / slower-release smoothing per viseme
  // (coarticulation), total viseme weight capped at 1, the jaw opens with vowel energy, P/B/M press the lips fully closed (and
  // pull the other shapes out), E/I add a little smile + cheek, O/U a little funnel. mt[k].applied keeps TalkingHead's raw value.
  _mouth(dt) {
    const mt = this.head.mtAvatar, S = this.mouthS || (this.mouthS = { v: {}, on: false });
    let any = 0;
    for (const k of VIS_KEYS) { const r = mt[k] ? mt[k].applied || 0 : 0, p = S.v[k] || 0; any = Math.max(any, r, p);
      S.v[k] = p + (r - p) * (1 - Math.exp(-dt / (r > p ? MOUTH.attack : MOUTH.release))); }
    if (any < 0.003) { if (S.on) { S.on = false; this._mouthWrite(null); } return; }
    S.on = true;
    const v = S.v, pp = clamp(v.viseme_PP * 1.25, 0, 1), ff = v.viseme_FF;
    let sum = 0, jaw = 0; for (const k of VIS_KEYS) { sum += v[k]; jaw += JAW_OF[k] * v[k]; }
    const kc = sum > 1 ? 1 / sum : 1, out = {};
    for (const k of VIS_KEYS) out[k] = v[k] * kc * (k === 'viseme_PP' ? 1 : 1 - 0.85 * pp);
    out.viseme_PP = Math.max(out.viseme_PP, pp * 0.95);
    jaw = Math.min(jaw * kc, MOUTH.jawMax) * (1 - pp) * (1 - 0.6 * ff);
    const ei = (v.viseme_E + v.viseme_I) * kc, ou = (v.viseme_O + v.viseme_U) * kc;
    this._mouthWrite(out, { jawOpen: jaw, mouthPressLeft: 0.3 * pp, mouthPressRight: 0.3 * pp, mouthRollLower: 0.12 * pp, mouthRollUpper: 0.08 * pp,
      mouthSmileLeft: 0.1 * ei, mouthSmileRight: 0.1 * ei, cheekSquintLeft: 0.07 * ei, cheekSquintRight: 0.07 * ei, mouthFunnel: 0.14 * ou, mouthLowerDownLeft: 0.12 * jaw, mouthLowerDownRight: 0.12 * jaw });
  }
  _mouthWrite(set, add) {   // set: replace these influences; add: on top of TalkingHead's value (mood smile, jaw from emotes). null = restore raw
    const mt = this.head.mtAvatar;
    const put = (k, val) => { const o = mt[k]; if (!o || !o.ms) return; val = clamp(val, 0, 1); for (let i = 0; i < o.ms.length; i++) o.ms[i][o.is[i]] = val; };
    if (!set) { for (const k of VIS_KEYS.concat(['jawOpen', 'mouthPressLeft', 'mouthPressRight', 'mouthRollLower', 'mouthRollUpper', 'mouthSmileLeft', 'mouthSmileRight', 'cheekSquintLeft', 'cheekSquintRight', 'mouthFunnel', 'mouthLowerDownLeft', 'mouthLowerDownRight'])) if (mt[k]) put(k, mt[k].applied || 0); return; }
    for (const [k, val] of Object.entries(set)) put(k, val);
    for (const [k, val] of Object.entries(add || {})) if (mt[k]) put(k, (k === 'jawOpen' ? Math.max(mt[k].applied || 0, val) : (mt[k].applied || 0) + val));
  }
  // signature idle hold (steeple, arms crossed, hands together, book, hand on hip), released now and then for a weight shift
  _idle(now) {
    const R = this.R || {}, h = this.head, name = R.idle && GEST_OF[R.idle];
    if (this.stuntS) { if (this.idleOn) { this.idleOn = false; this.idleNext = now + 3; } return; }
    if (!name || !h.gestureTemplates[name] || this.walking || this.speakingNow) { if (this.idleOn && (this.walking || this.speakingNow)) { h.stopGesture(800); this.idleOn = false; this.idleNext = now + 2; } return; }
    if (now < this.idleNext || this.gest !== 'none' && performance.now() < this.gestUntil) return;
    if (!this.idleOn && !h.gesture) { h.playGesture(name, Infinity, false, 1200); this.idleOn = true; this.idleNext = now + 7 + Math.random() * 8; }
    else if (this.idleOn) { h.stopGesture(1100); this.idleOn = false; this.idleNext = now + 2.5 + Math.random() * 3; }
  }
  tick(dt, now) {
    const h = this.head; if (!this.loaded || !h.isRunning) return;
    this.armature.position.copy(this.pos); this.armature.quaternion.setFromAxisAngle(_UP, this.yaw);
    const S = this.stuntS;
    if (S) {   // the stunt's path: offset from the anchor, heading, bank into the turns (blended in / out with the stunt)
      S.step(dt); const r = S.root;
      this.armature.position.x += r.x; this.armature.position.y += r.y; this.armature.position.z += r.z;
      const yaw = r.yaw != null ? this.yaw + wrapA(r.yaw - this.yaw) * S.w : this.yaw;
      this.armature.quaternion.setFromAxisAngle(_UP, yaw); if (r.roll) this.armature.quaternion.multiply(_q1.setFromAxisAngle(AX_Z, r.roll * S.w));
      this.lift = r.y;
    } else this.lift = 0;
    // gesture state runs on rendered time (dt), so a long frame stall does not end it before it was shown
    if (this.gest !== 'none') { this.gestLeft = (this.gestLeft == null ? 2.2 : this.gestLeft) - Math.min(dt, 0.1); if (this.gestLeft <= 0) this.gest = 'none'; }
    // procedural visemes when speaking without word timings
    const mt = h.mtAvatar, talking = this.talkLevel > 0.01 && !h.isSpeaking;
    this.talk = damp(this.talk, talking ? this.talkLevel : 0, 10, dt);
    if (talking || this._procOn) {
      const syl = 0.5 + 0.5 * Math.sin(now * 13.5 + Math.sin(now * 3.1) * 2), a = this.talk;
      const set = (k, v) => { if (mt[k]) { mt[k].realtime = this.talk > 0.02 ? v : null; mt[k].needsUpdate = true; } };
      set('viseme_aa', a * 0.55 * syl); set('viseme_O', a * 0.3 * (1 - syl) * (0.5 + 0.5 * Math.sin(now * 5.3)));
      set('viseme_E', a * 0.25 * Math.max(0, Math.sin(now * 7.7))); set('viseme_PP', a * 0.4 * Math.max(0, Math.sin(now * 2.9) - 0.6) * 2.5);
      this._procOn = this.talk > 0.02;
      if (talking && now > this.nextBeat) { this.beat(Math.random() < 0.35); this.nextBeat = now + 1.1 + Math.random() * 1.2; }
    }
    // close-up: arm gestures end smoothly (hands would come right up to the lens); head nods + face stay
    if (this.inClose && ARM_GEST.has(this.gest) && !this._closeArmStop) { clearInterval(this._waveT); h.stopGesture(500); this.gest = 'none'; this._closeArmStop = true; }
    else if (!this.inClose) this._closeArmStop = false;
    // chest follows the breathing exercise
    if (mt.chestInhale) { if (this.breathLevel != null) { mt.chestInhale.realtime = this.breathLevel; mt.chestInhale.needsUpdate = true; this._breathOn = true; }
      else if (this._breathOn) { mt.chestInhale.realtime = null; mt.chestInhale.needsUpdate = true; this._breathOn = false; } }
    // head turns to the user every few seconds (TalkingHead also does it while speaking); the eyes are aimed by _eyes()
    if (now > this.nextGlance && !h.isSpeaking) {
      if (this.walking && Math.random() < 0.4) h.lookAhead(1400); else this._lookAtUser(900 + Math.random() * 1600);
      this.nextGlance = now + (this.walking ? 2.5 : 3) + Math.random() * 4;
    }
    this._eyes(dt, now);
    this._idle(now);
    // real elapsed time (TalkingHead's clock must track the audio clock for lip-sync), in <= 40 ms sub-steps so short viseme
    // keyframes are never skipped on a slow frame
    const ms = dt * 1000, n = Math.max(1, Math.min(12, Math.ceil(ms / 40))); let pk = 0;
    for (let i = 0; i < n; i++) { h.animate(ms / n); for (const k of VISEMES) if (mt[k]) pk = Math.max(pk, mt[k].applied || 0); }
    this.visemePeak = pk;   // mouth opening this frame (tests / HUD)
    let now1 = 0; for (const k of VISEMES) if (mt[k]) now1 = Math.max(now1, mt[k].applied || 0); this.visemeNow = now1;   // at the end of the frame
    this._mouth(dt);
    this._posture(dt, now);
    if (S) { S.pose(); if (S.done) this.endStunt(); }
    // framing reference for the speaking close-up (world y of the head top and the shoulders)
    const B = this.bones; if (B.LeftEye && B.LeftArm && B.RightArm && this.LM) {
      const ey = B.LeftEye.getWorldPosition(_v1).y, sy = (B.LeftArm.getWorldPosition(_v2).y + B.RightArm.getWorldPosition(_v3).y) / 2;
      const d = this.dims, k = d && !this.stuntS ? 1 - Math.exp(-dt * (this.approachOn ? 3 : 12)) : 1, f = (a, b) => a + (b - a) * k;
      this.dims = d ? { top: f(d.top, ey + 0.115 * this.LM.hs), eye: f(d.eye, ey), shoulder: f(d.shoulder, sy), hs: (this.LM.eyes.y + 0.1) / 1.72 }
        : { top: ey + 0.115 * this.LM.hs, eye: ey, shoulder: sy, hs: (this.LM.eyes.y + 0.1) / 1.72 };
    }
    (this.props || []).forEach(p => { if (p.userData.glow) { p.position.y = 0.06 + 0.04 * Math.sin(now * 1.3); p.material.opacity = 0.32 + 0.12 * Math.sin(now * 0.9); } });
  }
  dispose() {
    this.disposed = true; clearInterval(this._waveT); this.clearBeats();
    try { if (this.armature) { this._disposeMats(); this.armature.traverse(o => { if (o.userData && o.userData.seroOrig && o.material !== o.userData.seroOrig) o.material = o.userData.seroOrig; }); disposeDeep(this.armature); } } catch (e) { /* ignore */ }
    try { this.head.dispose(); } catch (e) { /* ignore */ }
    this.group.removeFromParent(); this.blob.removeFromParent(); this.blob.geometry.dispose(); this.blob.material.dispose();
    if (this.bubble) this.bubble.remove(); if (this.tag) this.tag.remove();
  }
}
function cloneStd(orig) {
  const m = new THREE.MeshStandardMaterial(); THREE.MeshStandardMaterial.prototype.copy.call(m, orig);
  m.name = orig.name; m.userData = Object.assign({}, orig.userData, { seroHooks: undefined });
  const hk = orig.userData.seroHooks; if (hk) for (const [k, fn] of Object.entries(hk)) addHook(m, k, fn);
  return m;
}

// ------------------------------------------------------------------ the stage
const CSS = `
.sero-life{position:absolute;inset:0;pointer-events:none;overflow:hidden}
.sero-life canvas{position:absolute;inset:0;width:100%;height:100%;display:block}
.sero-life .sero-bubble{position:absolute;left:0;top:0;max-width:min(320px,40vw);padding:10px 14px;border-radius:14px;background:rgba(10,12,16,.8);color:#fff;
 font:600 16px/1.32 system-ui,"Segoe UI",sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.35);border:1px solid rgba(198,163,92,.3);
 transform:translate(-50%,-100%) scale(.9);opacity:0;transition:opacity .25s,transform .25s;backdrop-filter:blur(6px)}
.sero-life .sero-bubble.on{opacity:1;transform:translate(-50%,-100%) scale(1)}
.sero-life .sero-tag{position:absolute;left:0;top:0;transform:translate(-50%,0);padding:3px 9px;border-radius:3px;background:rgba(8,9,11,.66);color:#C6A35C;
 font:700 11px/1.2 ui-monospace,Consolas,monospace;letter-spacing:1.6px;text-transform:uppercase;border:1px solid rgba(198,163,92,.34);opacity:0;transition:opacity .3s;white-space:nowrap}
.sero-life .sero-tag.on{opacity:1}
.sero-life .sero-edge{position:absolute;display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:22px;background:rgba(14,18,28,.7);color:#fff;
 font:700 15px system-ui,sans-serif;opacity:0;transition:opacity .3s;border:1px solid rgba(255,255,255,.25)}
.sero-life .sero-edge.on{opacity:1}
.sero-life .sero-edge svg{width:22px;height:22px;flex:none}
.sero-life .sero-edge .dot{width:10px;height:10px;border-radius:50%;background:var(--c,#C6A35C);box-shadow:0 0 10px var(--c,#C6A35C)}
.sero-life .sero-ping{position:absolute;width:46px;height:46px;margin:-23px 0 0 -23px;border-radius:50%;border:3px solid #ffd76a;box-shadow:0 0 18px #ffd76a;opacity:0;transition:opacity .3s}
.sero-life .sero-ping.on{opacity:1;animation:seroLifePing 1.2s ease-out infinite}
@keyframes seroLifePing{0%{transform:scale(.6)}70%{transform:scale(1.15)}100%{transform:scale(1)}}
`;
function injectCSS() { if (document.getElementById('sero-life-css')) return; const s = document.createElement('style'); s.id = 'sero-life-css'; s.textContent = CSS; document.head.appendChild(s); }

export class LifelikeStage {
  constructor(container, opts) {
    injectCSS();
    this.opts = Object.assign({ fov: 46, avatarBase: './deps/avatars/', walkUrl: null, maxTexture: 1024, topNdc: -0.18, feetNdc: -0.8, xNdc: 0.6,
      coachXNdc: 0.16, video: null, camBrightness: null, look: null, closeup: true, refH: null,
      realism: null, style: null, glamour: null,
      // placement 'life' (default): a real-size person standing `dist` m in front of the wearer, camera at the wearer's eye height,
      // field of view = the glasses' optics (INMO Air3: 36 deg diagonal), no zoom. 'framed': the older fitted full-body view.
      placement: null, dist: null, eyeHeight: null, side: null, glassesFov: 36 }, opts || {});
    const phone = /Android/i.test(navigator.userAgent || '') && !isAir3();   // the phone build has no see-through optics: fitted view
    this.place = { mode: this.opts.placement || lsGet('placement', phone ? 'framed' : 'life'), dist: +(this.opts.dist || lsGet('dist', 2.0)), side: +(this.opts.side != null ? this.opts.side : lsGet('side', -0.35)), eye: +(this.opts.eyeHeight || lsGet('eyeHeight', 1.62)) };
    if (!this.opts.walkUrl) this.opts.walkUrl = this.opts.avatarBase + 'walking.fbx';
    // settings: explicit option > stored choice > default (Realism auto = Max, or Battery on the Air3 / when fps < 24)
    this.realismPref = this.opts.realism || lsGet('realism', 'auto');
    // natural (lifelike) proportions by default; the old default 'cartoon' (Bold hero) is moved over once unless it was chosen
    if (!lsGet('styleV2', false)) { if (!lsGet('styleChosen', false)) lsSet('style', 'classic'); lsSet('styleV2', true); }
    this.styleOpts = { style: this.opts.style || lsGet('style', 'classic'), glamour: this.opts.glamour != null ? !!this.opts.glamour : lsGet('glamour', false) };
    if (!STYLES[this.styleOpts.style]) this.styleOpts.style = 'classic';
    this.mode = MODES[this.realismPref] || (isAir3() ? MODES.battery : MODES.max); this.autoWhy = this.realismPref === 'auto' ? (isAir3() ? 'air3' : 'default') : 'user';
    // Max on a PC: the CC0 body's full 4K skin / eye / hair textures (pores and iris detail in the close-up); glasses stay at 1024
    if (!(opts && opts.maxTexture) && this.mode.name === 'max' && !isAir3()) this.opts.maxTexture = 4096;
    this.el = document.createElement('div'); this.el.className = 'sero-life'; container.appendChild(this.el);
    const r = this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: !!this.opts.preserve });
    this.el.appendChild(r.domElement);
    r.setClearColor(0x000000, 0); r.outputColorSpace = THREE.SRGBColorSpace; r.toneMapping = THREE.AgXToneMapping; r.toneMappingExposure = 1.2;
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFShadowMap;
    const sc = this.scene = new THREE.Scene();
    const pm = new THREE.PMREMGenerator(r); this.envTex = pm.fromScene(new RoomEnvironment(), 0.04).texture; pm.dispose();
    sc.environment = this.envTex; sc.environmentIntensity = 0.8;
    this.camera = new THREE.PerspectiveCamera(this.opts.fov, 1, 0.05, 80); this.camera.rotation.order = 'YXZ'; sc.add(this.camera);
    this.hemi = new THREE.HemisphereLight(0xfff6ec, 0x4a4540, 0.6); sc.add(this.hemi);
    const key = this.key = new THREE.DirectionalLight(0xfff1e0, 2.2); key.castShadow = true;
    key.shadow.radius = 4; key.shadow.bias = -0.0004; key.shadow.normalBias = 0.03;
    Object.assign(key.shadow.camera, { left: -3.5, right: 3.5, top: 3.5, bottom: -3.5, near: 0.5, far: 30 });
    sc.add(key); sc.add(key.target);
    this.rim = new THREE.DirectionalLight(0xcfe4ff, 1.1); sc.add(this.rim); sc.add(this.rim.target);
    this.world = new THREE.Group(); sc.add(this.world);
    const ground = this.ground = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.ShadowMaterial({ opacity: 0.3 }));
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; this.world.add(ground);
    this.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    this.state = { headYaw: 0, headPitch: 0, walking: false, cadence: 0, heading: 0 };
    this.yawS = 0; this.pitchS = 0; this.visible = true; this.fade = 1; this.speaker = 'main'; this.coach = null; this.failed = null; this.close = 0;
    this.light = { lum: 0.35, col: new THREE.Color(1, 1, 1), sky: new THREE.Color(1, 1, 1), gnd: new THREE.Color(0.3, 0.28, 0.26), side: -1, t: 0, src: 'default', bx: 0.5, by: 0.3 };
    this.fps = { n: 0, t0: performance.now(), value: 0, low: 0 };
    this.edge = this.mkDiv('sero-edge', '<svg viewBox="0 0 24 24"><path fill="currentColor" d="M8 5l8 7-8 7z"/></svg><span class="dot"></span><span class="nm"></span>');
    this.ping = this.mkDiv('sero-ping', ''); this.pingUntil = 0; this.pingAt = null;
    this._lc = document.createElement('canvas'); this._lc.width = 32; this._lc.height = 18; this._lg = this._lc.getContext('2d', { willReadFrequently: true });
    this.resize(); this._ro = new ResizeObserver(() => this.resize()); this._ro.observe(container);
    this._applyMode(this.mode, true);
    this.main = new Person(this, this.opts.look || {}, 'main', 'main');
    this.main.tag = this.mkDiv('sero-tag', ''); this._mainTag();
    // cinematic mentor: pre-rendered Unreal clips over the 3D body where the mentor has a clip library (NOVA); setting 'cinema'
    this.cinema = new Cinema(this, lsGet('cinema3', true));   // new key: the old saved 'cinema'=true (stale clips) no longer turns it on
    this.main.pos.copy(this.anchor('main'));
    this.ready = (this.main.loading = this.main.load().catch(e => this._fail(e)).finally(() => { this.main.loading = null; }));
    // compile every shader of the loaded body in the background (KHR_parallel_shader_compile) instead of on the first frames
    this.ready.then(() => { if (!this.disposed && r.compileAsync) r.compileAsync(this.scene, this.camera).catch(() => {}); });
    this.walkClip();
    this._tPrev = performance.now(); this._loop = this._loop.bind(this); this._raf = requestAnimationFrame(this._loop);
  }
  mkDiv(cls, html) { const d = document.createElement('div'); d.className = cls; d.innerHTML = html; this.el.appendChild(d); return d; }
  _mainTag() { const l = this.main.look || {}; this.main.tag.textContent = l.name || 'Sero'; this.edge.querySelector('.nm').textContent = l.name || '';
    this.edge.style.setProperty('--c', isHex(this.main.cast.top) ? this.main.cast.top : '#C6A35C'); }
  _fail(e) { console.warn('lifelike avatar failed', e); this.failed = String((e && e.message) || e); this._post({ event: 'lifelikeError', error: this.failed }); if (this.opts.onError) this.opts.onError(e); }
  _post(o) { try { if (window.SeroBridge && window.SeroBridge.postMessage) window.SeroBridge.postMessage(JSON.stringify(o)); } catch (e) { /* ignore */ }
    this.el.dispatchEvent(new CustomEvent('sero', { detail: o, bubbles: true })); }
  // ---- realism modes (Max / Balanced / Battery; 'auto' = Max, Battery on the Air3, steps down when fps < 24)
  _applyMode(M, first) {
    const r = this.renderer; this.mode = M;
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, M.pixelRatio)); this.resize();
    const s = this.key.shadow; if (s.mapSize.x !== M.shadow) { s.mapSize.set(M.shadow, M.shadow); if (s.map) { s.map.dispose(); s.map = null; } }
    s.radius = M.name === 'battery' ? 2 : 4;
    if (M.post && !this.post) this.post = new Post(r); else if (!M.post && this.post) { this.post.dispose(); this.post = null; }
    if (M.env && !this.camEnv) this.camEnv = new CamEnv(r); else if (!M.env && this.camEnv) { this.camEnv.dispose(); this.camEnv = null; this.scene.environment = this.envTex; }
    if (!first) [this.main, this.coach].forEach(p => { if (p && p.loaded) p.applyRealism(M); });
    this._post({ event: 'realism', mode: M.name, why: this.autoWhy });
  }
  setRealism(m) {
    m = String(m || 'auto').toLowerCase(); if (!MODES[m] && m !== 'auto') return this.realismPref;
    this.realismPref = m; lsSet('realism', m); this.fps.low = 0;
    this.autoWhy = m === 'auto' ? (isAir3() ? 'air3' : 'default') : 'user';
    this._applyMode(MODES[m] || (isAir3() ? MODES.battery : MODES.max));
    return m;
  }
  // placement: { mode: 'life' | 'framed', dist: metres (0.6..4), eyeHeight: metres (1.0..2.1) } - stored, applied right away
  setPlacement(o) {
    o = o || {}; const P = this.place;
    if (o.mode === 'life' || o.mode === 'framed') { P.mode = o.mode; lsSet('placement', P.mode); }
    if (o.dist != null && isFinite(+o.dist)) { P.dist = clamp(+o.dist, 0.6, 4); lsSet('dist', P.dist); }
    if (o.side != null && isFinite(+o.side)) { P.side = clamp(+o.side, -1.5, 1.5); lsSet('side', P.side); }   // metres, - = left
    if (o.eyeHeight != null && isFinite(+o.eyeHeight)) { P.eye = clamp(+o.eyeHeight, 1.0, 2.1); lsSet('eyeHeight', P.eye); }
    this.closeT = 0; this.close = 0; this.resize();
    return Object.assign({}, P);
  }
  get lifeSize() { return this.place.mode === 'life'; }
  setStyle(o) {
    o = o || {}; const prev = JSON.stringify(this.styleOpts);
    if (o.style && STYLES[o.style]) this.styleOpts.style = o.style;
    if (o.glamour != null) this.styleOpts.glamour = !!o.glamour;
    lsSet('style', this.styleOpts.style); lsSet('glamour', this.styleOpts.glamour); lsSet('styleChosen', true);
    if (JSON.stringify(this.styleOpts) !== prev) [this.main, this.coach].forEach(p => { if (p && !p.disposed) p.reload(); });
    return Object.assign({}, this.styleOpts);
  }
  _fpsWatch(tN) {
    const F = this.fps; F.n++;
    if (tN - F.t0 < 3000) return;
    F.value = F.n * 1000 / (tN - F.t0); F.n = 0; F.t0 = tN;
    if (document.hidden || !this.main.loaded) return;
    if (F.value < 24) F.low++; else F.low = 0;
    if (F.low < 2) return; F.low = 0;
    if (this.realismPref === 'auto') {   // step down one level
      const next = this.mode.name === 'max' ? MODES.balanced : this.mode.name === 'balanced' ? MODES.battery : null;
      if (next) { this.autoWhy = 'fps ' + F.value.toFixed(0); this._applyMode(next); }
    } else if (this.mode.post && this.post) { this.post.dispose(); this.post = null; this.postOffWhy = 'fps ' + F.value.toFixed(0); }   // explicit Max: only drop the film pass
  }
  // the Mixamo walk cycle, loaded once and shared by both avatars: renamed tracks, cm -> m, root motion removed (walks in place)
  walkClip() {
    if (this._walkP) return this._walkP;
    this._walkP = new FBXLoader().loadAsync(this.opts.walkUrl).then(fbx => {
      const clip = fbx.animations && fbx.animations[0]; if (!clip) return null;
      const props = {};
      clip.tracks.forEach(t => {
        t.name = t.name.replaceAll('mixamorig', '');
        const ids = t.name.split('.');
        if (ids[1] === 'position') {
          for (let i = 0; i < t.values.length; i++) t.values[i] *= 0.01;
          if (ids[0] === 'Hips') { const x0 = t.values[0], z0 = t.values[2]; for (let i = 0; i < t.values.length; i += 3) { t.values[i] = x0; t.values[i + 2] = z0; } }
          props[t.name] = new THREE.Vector3(t.values[0], t.values[1], t.values[2]);
        } else if (ids[1] === 'quaternion') props[t.name] = new THREE.Quaternion(t.values[0], t.values[1], t.values[2], t.values[3]);
      });
      // keep only tracks for bones the avatars have (avoids binding warnings)
      clip.tracks = clip.tracks.filter(t => !/(End|_end|HeadTop)/.test(t.name.split('.')[0]));
      const pose = { props, standing: true };
      this._walk = { clip, pose, cadence: 2 * 60 / clip.duration };   // two steps per cycle
      return this._walk;
    }).catch(e => { console.warn('walk animation not loaded', e); return null; });
    return this._walkP;
  }
  // Mixamo clips in deps/avatars/anims (names listed by the server in window.SeroAnims); null when not there
  anim(name) {
    this._anims = this._anims || {};
    if (!(window.SeroAnims || []).includes(name)) return Promise.resolve(null);
    if (!this._anims[name]) this._anims[name] = new FBXLoader().loadAsync(this.opts.avatarBase + 'anims/' + name + '.fbx').then(prepClip)
      .catch(e => { console.warn('anim ' + name + ' not loaded', e); return null; });
    return this._anims[name];
  }
  async stunt(name, who) {
    name = String(name || '').toLowerCase(); const def = STUNTS[name], p = this.who(who) || this.main;
    if (!def || !p) return false;
    if (p.loading) await p.loading.catch(() => {});
    const clip = def.clip ? await this.anim(def.clip) : null;
    return p.startStunt(name, clip);
  }
  stopStunt(who) { const p = this.who(who) || this.main; if (p) p.stopStunt(); }
  // a library motion by id (QA renders, tools/motion review): the same start path as perform()
  async playMotion(id, who) {
    const p = this.who(who) || this.main; if (!p || !p.loaded) return null;
    const clip = await loadMotion(id), cyc = clip.travel > 0.25 || /dance|jog|run|march|skip|swim|jump_rope|hula|row|dribble|tai_chi|walk|crawl|limp|tiptoe|ski|surf|skate/.test(id);
    const opts = { clip, dur: cyc ? Math.max(clip.dur, 7) : clip.dur };
    return p.startRun(id, libraryDef(clip, cyc), opts) ? { id, dur: opts.dur, clipDur: clip.dur } : null;
  }
  // ---- composer: a free-text request -> action (built-in stunt or library motion) + objects + how to hold them. Never throws:
  // unknown objects get a stand-in parcel (and the server is asked to make the real one for next time); if nothing usable is
  // found it returns null and the app answers normally. Result: {action, kind, objects: [names], standIn, juggle, mode, dur}
  async perform(text, who) {
    try {
      const p = this.who(who) || this.main; if (!p) return null;
      if (p.loading) await p.loading.catch(() => {});
      if (!p.loaded) return null;
      const t = ' ' + String(text || '').toLowerCase() + ' ';
      const juggle = /\bjuggl/.test(t);
      let stunt = null;
      for (const [n, re] of PERFORM_STUNTS) if (re.test(t)) { stunt = n; break; }
      if (stunt === 'dance' && /\b(hip hop|salsa|waltz|ballet|disco|robot)\b/.test(t)) stunt = null;   // a named dance style: the library clip
      let motion = stunt ? null : await findMotion(t.replace(/\bjuggl\w*/g, ' '));
      // a plain "dance": a studio-mocap dance (Bandai Namco / CMU) instead of the procedural stunt pose, which looked stiff and robotic
      if (stunt === 'dance') {
        const idx = await motionIndex(), ok = ['dance_hiphop', 'dance_disco', 'dance_salsa'].filter(id => idx[id] && idx[id].source === 'mocap');
        if (ok.length) { stunt = null; motion = ok[Math.floor(Math.random() * ok.length)]; }
      }
      const objs = await findObjects(t);
      if (!stunt && !motion && !juggle && !objs.length) return null;
      // a motion with a pre-rendered clip of this mentor (no props): the film-quality clip plays instead of the 3D motion
      if (motion && !objs.length && !juggle && p === this.main && this.cinema.active && this.cinema.has('ex_' + motion)) {
        const c = this.cinema.idx['ex_' + motion], dur = c.loop ? Math.max(c.seconds * 2, 8) : c.seconds;
        this.cinema.playFor('ex_' + motion, dur);
        this._clipMoveUntil = performance.now() / 1000 + dur + 0.3;   // life-size: step back for the clip too (whole body in view)
        return { action: motion, kind: 'clip', objects: [], standIn: null, juggle: false, mode: null, dur };
      }
      // the objects: real meshes, or a parcel standing in for an unknown one
      let obj = null, info = null, unknown = null;
      const o = objs[0];
      if (o && o.unknown) { unknown = o.unknown; obj = standIn(unknown); this._requestObject(unknown); }
      else if (o) { info = o.info; try { obj = await loadObject(o.id); } catch (e) { unknown = o.word; obj = standIn(o.word); } }
      // the action
      let name, def, opts = {};
      if (stunt) {
        name = stunt; def = STUNTS[stunt]; opts.clip = def.clip ? await this.anim(def.clip) : null;
      } else if (motion) {
        const clip = await loadMotion(motion), cyc = clip.travel > 0.25 || /dance|jog|run|march|skip|swim|jump_rope|hula|row|dribble|tai_chi|walk|crawl|limp|tiptoe|ski|surf|skate/.test(motion);
        name = motion; def = libraryDef(clip, cyc); opts.clip = clip; opts.dur = cyc ? Math.max(clip.dur, 7) : clip.dur;
      } else if (juggle) {
        name = 'juggle'; def = STUNTS.juggle;
      } else {
        name = 'hold'; def = HOLD_DEF;
      }
      if (juggle && name !== 'juggle') opts.armLayer = 'juggle';
      // how the object is held
      let mode = null;
      if (obj) {
        if (juggle) opts.jugTemplate = obj;
        else {
          const grip = (info && info.grip) || 'one', big = !info || (info.size || 0.3) > 0.26;
          mode = grip === 'hug' ? 'hug' : grip === 'two' ? 'two' : 'hand';
          if (HANDS_BUSY.has(name) && mode !== 'hand') mode = 'carryL';
          if (HANDS_BUSY.has(name) && mode === 'hand' && big) mode = 'carryL';
          opts.hold = { obj, mode, hang: /bag|backpack/.test((info && info.name) || unknown || '') };
        }
      }
      const ok = p.startRun(name, def, opts);
      if (!ok) return null;
      return { action: name, kind: stunt ? 'stunt' : motion ? 'motion' : name, objects: objs.map(x => x.id || x.unknown), standIn: unknown, juggle, mode, dur: p.stuntS ? p.stuntS.dur : 0 };
    } catch (e) { console.warn('perform', e); return null; }
  }
  // ask the simulator to generate an object it does not have yet (3D from a generated picture, a minute or two on this PC)
  _requestObject(name) {
    try { fetch('./api/object', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) }).catch(() => {}); } catch (e) { /* offline */ }
  }
  resize() {
    const w = Math.max(1, this.el.clientWidth), h = Math.max(1, this.el.clientHeight);
    this.renderer.setSize(w, h, false); this.camera.aspect = w / h;
    if (this.place && this.place.mode === 'life') {   // the view fills the glasses display: its diagonal spans the optics' diagonal FOV
      const td = Math.tan(THREE.MathUtils.degToRad(this.opts.glassesFov / 2));
      this.camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(td * h / Math.hypot(w, h)));
    } else this.camera.fov = this.opts.fov;
    this.camera.updateProjectionMatrix(); this.camera.projectionMatrix.elements[9] = 0.0001; this.W = w; this.Hh = h;
  }
  // layout in the heading frame: real-size person standing on a floor (y = 0), feet low in the periphery, head in the bottom ~40%.
  // The reference height is only half normalised, so tall mentors stand taller than short ones (silhouette contrast).
  // close (0..1): speaking close-up - head and shoulders fill the lower view; the frame bottom never goes below the shoulders.
  layout(close) {
    if (this.place.mode === 'life') {   // physical: no fitting, no zoom - the wearer moves their head to look the mentor up and down
      const t = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
      // a move (dance, exercise, gesture...): the mentor steps back and the view centres on the whole body (feet to head plus 15 %
      // margin), then comes back to the talking distance. perf (0..1) is eased in _loop.
      const k = this.perf || 0, h = (this.main && this.main.height) || 1.75;
      const Df = Math.max(this.place.dist, 1.15 * h / (2 * t)), yf = 0.5 * h;
      return { t, asp: this.camera.aspect, D: this.place.dist + (Df - this.place.dist) * k, camY: this.place.eye + (yf - this.place.eye) * k,
               x: (this.place.side || 0) * (1 - 0.6 * k), shift: 0, life: true };
    }
    const t = Math.tan(THREE.MathUtils.degToRad(this.opts.fov / 2)), asp = this.camera.aspect, m = this.main, h = this.opts.refH || (0.5 * 1.72 + 0.5 * m.height);
    let D = h / ((this.opts.topNdc - this.opts.feetNdc) * t), camY = -this.opts.feetNdc * t * D, x = this.opts.xNdc * t * asp * D;
    const c = close == null ? this.close : close;
    let shift = 0;
    if (c > 0.001 && m.dims) {
      const eye = m.dims.eye, top = m.dims.top + 0.012, hs = m.dims.hs || 1, bot = m.dims.shoulder - CLOSE.below * hs;
      let ye = CLOSE.eyeNdc, Dc = (eye - bot) / ((ye + 1) * t);
      if ((top - eye) / ((CLOSE.topNdc - ye) * t) > Dc) {
        // a tall head (hair, crown) over a short neck: eyes at +0.26 would need the camera so far back that the frame shows the
        // chest, and lifting the camera to hide it makes the mentor look down past the lens. Keep the camera at eye height and
        // fit head top (ndc 0.86) and shoulder line (frame bottom) exactly by moving the eyes towards the centre instead.
        Dc = (top - bot) / ((CLOSE.topNdc + 1) * t); ye = (eye - bot) / (t * Dc) - 1;
        if (ye < CLOSE.eyeMin) { ye = CLOSE.eyeMin; Dc = (top - eye) / ((CLOSE.topNdc - ye) * t); }   // eyes not below the upper-middle band
      }
      const xc = Math.min(this.opts.xNdc, 0.55) * 0.75 * t * asp * Dc;
      D += (Dc - D) * c; camY += (eye - camY) * c; x += (xc - x) * c; shift = ye * c;
      // guard: the mentor may still be easing towards the anchor (slow GPU) - the frame bottom stays at or above the upper chest
      const Dz = m.pos ? -m.pos.z : 0; if (Dz > 0.2) { const yb = camY + (-1 - shift) * t * Dz; if (yb < bot - 0.005) camY += (bot - 0.005 - yb) * c; }
    }
    return { t, asp, D, camY, x, shift };
  }
  frameBottom() { const L = this.layout(), m = this.main, Dz = -m.pos.z; return L.camY + (-1 - L.shift) * L.t * Dz; }
  anchor(which) {
    const L = this.layout(which === 'coach' ? 0 : undefined);
    const toC = L.x < -0.05 ? 1 : -1;   // a specialist stands on the inner side of the main mentor (towards the view centre)
    if (which === 'coach' && L.life) return new THREE.Vector3(L.x + toC * 0.7, 0, -(L.D + 0.35));
    if (which === 'main' && L.life && this.coach) return new THREE.Vector3(L.x - toC * 0.15, 0, -L.D);
    if (which === 'coach') { const Dc = L.D + 0.9; return new THREE.Vector3(this.opts.coachXNdc * L.t * L.asp * Dc, 0, -Dc); }
    return new THREE.Vector3(L.x, 0, -L.D);
  }
  get speakerP() { return this.speaker === 'coach' && this.coach ? this.coach : this.main; }
  who(w) { return w === 'main' ? this.main : w === 'coach' ? this.coach : this.speakerP; }
  setLook(look) {
    this.main.setLook(look || {}, 'main'); this._mainTag();
    if (!this.main.walking) this.main.gesture('wave', 1.8);
    return this.main.look;
  }
  update(s) {
    s = s || {}; const st = this.state;
    if (s.headYaw != null) st.headYaw = +s.headYaw || 0;
    if (s.headPitch != null) st.headPitch = +s.headPitch || 0;
    if (s.heading != null) st.heading = +s.heading || 0;
    if (s.walking != null) st.walking = s.walking === true || s.walking === 'walking' || s.walking === 'running';
    if (s.cadence != null) st.cadence = +s.cadence || 0;
    this.main.setWalking(st.walking, st.cadence || 104);
    if (this.coach && !this.coach.nav) this.coach.setWalking(st.walking, st.cadence || 104);
  }
  emote(e, who) { const p = this.who(who); if (p) p.setEmotion(e); if (p !== this.main && this.main && e) this.main.setEmotion(e === 'concerned' ? 'calm' : 'happy'); }
  gesture(g, secs, who) { const p = this.who(who); if (p) p.gesture(g, secs); }
  speak(on) { const p = this.speakerP; [this.main, this.coach].forEach(x => { if (x) x.speakLevel(x === p ? on : 0); }); }
  breath(level) { [this.main, this.coach].forEach(p => { if (p) p.breathLevel = level == null ? null : clamp(level, 0, 1); }); }
  pointAt(x, y, secs) {
    const p = this.speakerP; if (!p) return;
    const cam = this.camera, v = new THREE.Vector3(x * 2 - 1, -(y * 2 - 1), 0.5).unproject(cam), dir = v.sub(cam.position).normalize();
    const dist = cam.position.distanceTo(p.pos);
    const target = cam.position.clone().addScaledVector(dir, dist * 0.92);
    const rect = this.el.getBoundingClientRect();
    p.pointTo(target, secs || 3.2, { x: rect.left + x * rect.width, y: rect.top + y * rect.height });
    this.pingAt = { x, y }; this.pingUntil = performance.now() / 1000 + (secs || 3.2);
    this.ping.style.left = x * this.W + 'px'; this.ping.style.top = y * this.Hh + 'px'; this.ping.classList.add('on');   // now, not on the next (maybe slow) frame
  }
  say(text, ms, who) {
    const p = this.who(who); if (!p) return;
    if (!p.bubble) p.bubble = this.mkDiv('sero-bubble', '');
    p.bubble.textContent = text; p.bubble.classList.add('on');
    clearTimeout(p.bubbleT); p.bubbleT = setTimeout(() => p.bubble && p.bubble.classList.remove('on'), ms || Math.min(9000, 2200 + text.length * 55));
  }
  // neural TTS with word timings -> audio through the avatar + viseme lip-sync + beat gestures. Resolves when this clip has finished playing.
  async speakTTS(o, who) {
    o = o || {}; const p = this.who(who) || this.main;
    if (p.loading) await p.loading.catch(() => {});
    if (!p.loaded) throw new Error('avatar not loaded');
    const ab = o.audio instanceof ArrayBuffer ? o.audio : ArrayBuffer.isView(o.audio) ? o.audio.buffer.slice(o.audio.byteOffset, o.audio.byteOffset + o.audio.byteLength)
      : b64ToArrayBuffer(o.audio_b64 || o.audio || '');
    if (this.audioCtx.state !== 'running') { try { await Promise.race([this.audioCtx.resume(), new Promise(r => setTimeout(r, 800))]); } catch (e) { /* stays suspended */ } }
    // autoplay policy: without a user gesture the context stays suspended and TalkingHead would silently drop the clip
    if (this.audioCtx.state !== 'running') throw new Error('audio blocked (no user gesture yet)');
    const ws = Array.isArray(o.words) ? o.words.filter(w => w && String(w.text || '').trim()) : [];
    const cin = p === this.main && this.cinema.active ? this.cinema : null;
    // a full-body phrase clip cannot show in the speaking close-up (it would play its voice with no visible lips): TTS there
    const farView = (this.close || 0) < 0.002 && !(p.approachOn);
    if (cin && !farView) cin.rest = '';
    const phrase = cin && farView && cin.phraseFor(o.text || ws.map(w => w.text).join(' '));
    if (phrase === 'skip') return 'ended';   // already spoken by the phrase clip
    if (phrase && cin.has('say_' + phrase)) {   // a pre-recorded line: the Unreal clip carries its own lip-synced voice
      if (o.onstart) try { o.onstart(); } catch (e) { /* ignore */ }
      const why = await cin.playOnce('say_' + phrase, true);
      if (why === 'ended' || why === 'replaced') return why;
    }
    if (cin && o.lips) await cin.lipPrepare(o.lips);   // MuseTalk mouth patches for this sentence (sim/lipsync.py)
    const buf = await this.audioCtx.decodeAudioData(ab);
    if (cin) { cin.lipBegin(buf); cin.liveTalk = true; }   // the talk clip is retimed to this voice (cinema.js lipBegin); lip-sync setting on: the 3D face speaks
    const r = { audio: buf, words: ws.map(w => String(w.text)), wtimes: ws.map(w => +w.offset_ms || 0), wdurations: ws.map(w => Math.max(60, +w.duration_ms || 200)) };
    [this.main, this.coach].forEach(x => { if (x) x.speakLevel(0); });
    const myGen = this._speechGen = (this._speechGen || 0) + 1;
    return new Promise(resolve => {
      let done = false; const fin = (why) => { if (done) return; done = true; clearTimeout(tm); p.clearBeats(); if (cin) { cin.liveTalk = false; cin.lipEnd(); } resolve(why || 'ended'); };
      r.markers = [() => { if (cin) cin.lipGo(this.audioCtx); p.scheduleBeats(r.words, r.wtimes); if (o.onstart) try { o.onstart(); } catch (e) { /* ignore */ } }, () => fin('ended')];
      r.mtimes = [0, buf.duration * 1000];
      const tm = setTimeout(() => fin('timeout'), buf.duration * 1500 + 8000);   // safety net only; the end marker normally resolves it
      p._finSpeech = fin; this._speechStop = () => { if (myGen === this._speechGen) fin('stopped'); };
      p.head.speakAudio(r);
    });
  }
  stopSpeech() {
    this.cinema.stop();
    [this.main, this.coach].forEach(p => { if (!p) return; try { p.head.stopSpeaking(); } catch (e) { /* ignore */ } if (p._finSpeech) p._finSpeech('stopped'); p.speakLevel(0); p.clearBeats(); });
  }
  callCoach(look, name, opts) {
    opts = opts || {};
    if (this.coach) this._removeCoach(true);
    const lk = Object.assign({}, look || {}, { name: name || (look && look.name) || 'Coach' });
    const idHint = NAME_TO_ID[String(lk.name).toLowerCase()] || opts.id;
    const p = this.coach = new Person(this, lk, 'coach', idHint); p.isCoach = true;
    const A = this.anchor('coach'), L = this.layout(0);
    const start = new THREE.Vector3(-(L.t * L.asp * (L.D + 0.9)) - 1.4, 0, A.z + 0.3);
    p.pos.copy(start); p.yaw = Math.PI / 2;
    p.tag = this.mkDiv('sero-tag', ''); p.tag.textContent = lk.name + (opts.title ? ' · ' + opts.title : '');
    p.loading = p.load().catch(e => console.warn('coach avatar failed', e)).finally(() => { p.loading = null; });
    p.nav = { to: A, speed: 1.45, arrive: () => {
      p.setWalking(false); p.gesture('wave', 2); p.setEmotion('happy');
      this.say(opts.hello || ('Hi! I\'m ' + lk.name + (opts.title ? ', your ' + opts.title.toLowerCase() : '') + '.'), 3800, 'coach');
      this._post({ event: 'coachArrived', name: lk.name });
    } };
    if (this.main.loaded) { const tgt = start.clone().add(new THREE.Vector3(2.2, 1.2, 0)); this.main.pointTo(tgt, 2.4); }
    if (opts.intro) this.say(opts.intro, 3600, 'main');
    this.speaker = 'coach';
    return p.look;
  }
  dismissCoach() {
    const p = this.coach; if (!p || p.leaving) return; p.leaving = true; this.speaker = 'main'; p.speakLevel(0);
    try { p.head.stopSpeaking(); } catch (e) { /* ignore */ }
    p.gesture('wave', 1.4); p.setEmotion('happy'); if (p.tag) p.tag.classList.remove('on');
    setTimeout(() => { if (p.disposed) return; const L = this.layout(0);
      p.nav = { to: new THREE.Vector3(-(L.t * L.asp * (L.D + 0.9)) - 1.6, 0, p.pos.z + 0.3), speed: 1.5, arrive: () => this._removeCoach(false, p) }; }, 900);
  }
  _removeCoach(now, p) {
    p = p || this.coach; if (!p) return; const name = p.look.name; p.dispose();
    if (this.coach === p) { this.coach = null; this.speaker = 'main'; }
    if (this.main && this.main.loaded && this.audioCtx.state === 'suspended') { try { this.audioCtx.resume().catch(() => {}); } catch (e) { /* ignore */ } }   // TalkingHead.stop() suspends the shared context
    this._post({ event: 'coachLeft', name });
  }
  setVisible(on) { this.visible = !!on; }
  project(v) {
    const p = v.clone().project(this.camera), cam = this.camera;
    const behind = new THREE.Vector3().subVectors(v, cam.position).dot(cam.getWorldDirection(new THREE.Vector3())) < 0;
    return { x: (p.x + 1) / 2 * this.W, y: (1 - p.y) / 2 * this.Hh, nx: p.x, ny: p.y, behind };
  }
  _at(p, f) { return p.pos.clone().add(new THREE.Vector3(0, p.height * f, 0)); }
  info() {
    const out = { mode: 'lifelike', main: null, coach: null, offscreen: false, loaded: this.main.loaded, failed: this.failed };
    out.main = this.project(this._at(this.main, 0.55));
    out.offscreen = out.main.behind || Math.abs(out.main.nx) > 1.02 || (Math.abs(out.main.ny) > 1.05 && this.close < 0.05);   // close-up: the body centre is below the frame on purpose
    if (this.lifeSize) {   // life-size at 1 m: most of the body is below the frame by design; off screen = no part of head..feet in view
      const hd = this.project(this._at(this.main, 0.93)), ft = this.project(this._at(this.main, 0));
      out.offscreen = (hd.behind && ft.behind) || Math.min(Math.abs(hd.nx), Math.abs(ft.nx)) > 1.05 || ft.ny > 1.02 || hd.ny < -1.02 && ft.ny < -1.02;
    }
    out.placement = Object.assign({ fov: +this.camera.fov.toFixed(2) }, this.place);
    const top = this.project(this._at(this.main, 1.02)), feet = this.project(this._at(this.main, 0));
    out.box = { top: top.y, feet: feet.y, x: feet.x };
    if (this.coach) { out.coach = this.project(this._at(this.coach, 0.55)); out.coachLoaded = this.coach.loaded; out.coachWalking = !!(this.coach.head && this.coach.head.mixer); }
    out.avatars = [this.main, this.coach].filter(p => p && p.loaded && !p.disposed).length;
    out.gender = this.main.cast.gender || null; out.coachGender = this.coach ? this.coach.cast.gender || null : null;   // voice must match the body
    out.avatar = this.main.cast.avatar; out.cast = this.main.cast.id; out.coachAvatar = this.coach ? this.coach.cast.avatar : null; out.coachCast = this.coach ? this.coach.cast.id : null;
    const h = this.main.head;
    out.walking = !!h.mixer && this.main.walking; out.walkTimeScale = this.main.timeScale || 0; out.walkAmt = out.walking ? 1 : 0;
    out.emotion = this.main.emotion; out.mood = h.moodName || null; out.gesture = this.main.gest; out.coachName = this.coach ? this.coach.look.name : null;
    out.mouth = this.speakerP.visemePeak; out.mouthNow = this.speakerP.visemeNow || 0; out.mainMouth = this.main.visemePeak; out.speaking = !!(this.speakerP.head && this.speakerP.head.isSpeaking);
    out.edge = this.edge.classList.contains('on'); out.light = { lum: +this.light.lum.toFixed(3), color: '#' + this.light.col.getHexString(), side: this.light.side, src: this.light.src, bright: [+this.light.bx.toFixed(2), +this.light.by.toFixed(2)] };
    out.audio = this.audioCtx.state; out.shoes = (this.main.shoes || []).length;
    const m = this.main, E = m.eyeS, mt = h.mtAvatar || {};
    out.realism = { pref: this.realismPref, mode: this.mode.name, why: this.autoWhy, fps: +this.fps.value.toFixed(1), post: !!this.post, camEnv: this.camEnv ? this.camEnv.n : 0,
      toneMapping: this.renderer.toneMapping === THREE.AgXToneMapping ? 'agx' : 'other', shadow: this.key.shadow.mapSize.x, materials: m.realism || null };
    out.eyes = { blink: +((mt.eyeBlinkLeft && mt.eyeBlinkLeft.applied) || 0).toFixed(3), blinkCmd: +E.blink.toFixed(3), blinks: E.blinks, perMin: +(E.blinks / Math.max(1 / 60, (performance.now() / 1000 - E.t0) / 60)).toFixed(1),
      contactErr: E.err != null ? +E.err.toFixed(3) : null, mode: E.mode, yaw: +E.yaw.toFixed(3), pitch: +E.pitch.toFixed(3) };
    const R = m.R || {};
    out.style = { style: this.styleOpts.style, glamour: this.styleOpts.glamour, k: R.k || 0, kg: R.kg || 0, female: !!R.female, adult: !!R.adult, props: (m.props || []).map(p => p.name.replace('sero_prop_', '')),
      sculpt: m.sculpted ? { bones: m.sculpted.bones, warps: m.sculpted.warps, L: m.sculpted.L, U: m.sculpted.U } : null, idle: R.idle || null, aura: R.aura || null, headRatio: m.headRatio || null, eyes: +(R.eyes || 1).toFixed(3), headScale: (R.bones && R.bones.Head && R.bones.Head.u) || 1, outfit: R.outfit ? R.outfit.pattern : null, garments: m.garments || 0 };
    out.closeup = +this.close.toFixed(3);
    out.stunt = m.stuntS ? { name: m.stuntS.name, t: +m.stuntS.t.toFixed(2), w: +m.stuntS.w.toFixed(2), clip: !!m.stuntS.clipMode, lift: +(m.lift || 0).toFixed(2) } : null;
    out.approach = !!m.approachOn;
    if (m.dims && this.close > 0.001) { const L = this.layout(), Dz = -m.pos.z, hs = m.dims.hs || 1; out.frameBottomY = +this.frameBottom().toFixed(3); out.shoulderY = +m.dims.shoulder.toFixed(3);
      out.closeFrame = { eyeNdc: +((m.dims.eye - L.camY) / (L.t * Dz) + L.shift).toFixed(3), topNdc: +((m.dims.top - L.camY) / (L.t * Dz) + L.shift).toFixed(3), camY: +L.camY.toFixed(3), eyeY: +m.dims.eye.toFixed(3),
        chestLimitY: +(m.dims.shoulder - CLOSE.below * hs).toFixed(3) }; }
    return out;
  }
  // light estimate from the camera frame: average colour + brightness, which side is brighter (key light), brightest region (rim)
  _estimateLight(now) {
    if (now - this.light.t < 0.4) return; this.light.t = now;
    const v = this.opts.video || document.getElementById('cam'), L = this.light;
    const ok = v && v.videoWidth && v.readyState >= 2, hidden = !ok || (v.closest && v.closest('.waveguide')) || getComputedStyle(v).opacity === '0';
    let lum = 0.42, col = [1, 1, 1], sky = [1, 1, 1], gnd = [0.32, 0.3, 0.28], side = -1, src = 'default', bx = L.bx, by = L.by;
    if (!hidden) {
      try {
        const g = this._lg; g.drawImage(v, 0, 0, 32, 18); const d = g.getImageData(0, 0, 32, 18).data;
        const acc = { all: [0, 0, 0, 0], top: [0, 0, 0, 0], bot: [0, 0, 0, 0], l: 0, r: 0 }, Y = new Float32Array(32 * 18);
        for (let y = 0; y < 18; y++) for (let x = 0; x < 32; x++) {
          const i = (y * 32 + x) * 4, rr = _lin(d[i]), gg = _lin(d[i + 1]), bb = _lin(d[i + 2]), yv = 0.2126 * rr + 0.7152 * gg + 0.0722 * bb;
          for (const k of ['all', y < 9 ? 'top' : 'bot']) { const a = acc[k]; a[0] += rr; a[1] += gg; a[2] += bb; a[3]++; }
          if (x < 16) acc.l += yv; else acc.r += yv; Y[y * 32 + x] = yv;
        }
        // brightest 5x5 window
        let best = -1; for (let y = 2; y < 16; y++) for (let x = 2; x < 30; x++) { let s = 0; for (let j = -2; j <= 2; j++) for (let k = -2; k <= 2; k++) s += Y[(y + j) * 32 + x + k]; if (s > best) { best = s; bx = x / 31; by = y / 17; } }
        let bri = this.opts.camBrightness;
        if (bri == null) { const m = /brightness\(([\d.]+)\)/.exec(getComputedStyle(v).filter || ''); bri = m ? +m[1] : 1; }
        const avg = a => a.slice(0, 3).map(c => c / a[3]);
        const norm = (c, maxSat) => { const mx = Math.max(1e-4, ...c); let n = c.map(x => x / mx); const m = (n[0] + n[1] + n[2]) / 3; return n.map(x => m + (x - m) * maxSat); };
        const a = avg(acc.all); lum = clamp((0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2]) * bri, 0.01, 1);
        col = norm(a, 0.45); sky = norm(avg(acc.top), 0.5); gnd = norm(avg(acc.bot), 0.6).map(x => x * 0.45);
        side = acc.l >= acc.r ? -1 : 1; src = 'camera';
      } catch (e) { /* tainted / not ready */ }
    }
    const k = L.src === 'default' && src === 'camera' ? 1 : 0.35;
    L.lum = L.lum + (lum - L.lum) * k; L.col.lerp(new THREE.Color(...col), k); L.sky.lerp(new THREE.Color(...sky), k); L.gnd.lerp(new THREE.Color(...gnd), k); L.side = side; L.src = src;
    L.bx += (bx - L.bx) * k; L.by += (by - L.by) * k;
    const s = Math.sqrt(L.lum);
    this.key.color.copy(L.col).lerp(new THREE.Color(1, 0.97, 0.92), 0.45); this.key.intensity = 1.1 + 3.0 * s;
    this.hemi.color.copy(L.sky).lerp(new THREE.Color(1, 1, 1), 0.35); this.hemi.groundColor.copy(L.gnd); this.hemi.intensity = 0.25 + 0.7 * s;
    this.scene.environmentIntensity = (this.camEnv && this.camEnv.n ? 0.45 : 0.28) + 0.7 * s; this.rim.intensity = 0.7 + 1.6 * s;
    // rim colour: the scene's brightest light, tinted by the mentor's signature aura (forge colour)
    const aura = this.main.R && this.main.R.aura && this.main.cast.id !== 'main' && this.styleOpts.style !== 'classic' ? new THREE.Color(this.main.R.aura) : null;
    this.rim.color.copy(L.sky).lerp(new THREE.Color(0.85, 0.92, 1), 0.4); if (aura) this.rim.color.lerp(aura, 0.3);
    this.renderer.toneMappingExposure = 1.12 + 0.2 * (1 - s);
    this.ground.material.opacity = 0.14 + 0.28 * s;
    if (this.post) { this.post.mat.uniforms.uGrade.value.copy(L.col); this.post.mat.uniforms.uGrain.value = 0.018 + 0.03 * (1 - s); }
  }
  _loop() {
    this._raf = requestAnimationFrame(this._loop);
    const tN = performance.now(), dt = Math.min(0.5, Math.max(0, (tN - this._tPrev) / 1000)); this._tPrev = tN;   // real time, also on slow GPUs
    this._fpsWatch(tN);
    const now = tN / 1000, cam = this.camera, st = this.state, m = this.main;
    // speaking close-up: the main mentor talks to you while still and facing -> ease in to head and shoulders; walking -> full body
    // Smooth, glitch-free: (1) the short pauses between TTS sentences keep the close-up (it used to zoom out to the full body
    // and back in between every sentence), (2) facing has hysteresis (enter < 0.5 rad, stay < 1.2 rad), (3) a smoothstep on a
    // linear progress instead of an exponential (no jerk at the start, no long creep at the end).
    const toUser = m.loaded ? Math.abs(wrapA(m.yaw - Math.atan2(cam.position.x - m.pos.x, cam.position.z - m.pos.z))) : 9;
    const talkingMain = m.loaded && m.speakingNow && this.speakerP === m;
    if (talkingMain) this.closeHoldUntil = now + CLOSE.holdS;
    const wantClose = this.opts.closeup && !this.lifeSize && m.loaded && !!m.dims && !this.coach && !st.walking && !m.stuntS && toUser < (this.closeT > 0.05 ? 1.2 : 0.5)
      && (talkingMain || now < (this.closeHoldUntil || 0));
    this.closeT = clamp((this.closeT || 0) + (wantClose ? dt / CLOSE.inS : -dt / CLOSE.outS), 0, 1);
    const ct = this.closeT; this.close = ct * ct * ct * (ct * (ct * 6 - 15) + 10);   // quintic: no jerk at either end
    // life-size: ease the step-back for moves in / out (perf), so the whole body shows while it moves
    const moving = this.lifeSize && m.loaded && (!!m.stuntS || now < (this._clipMoveUntil || 0));
    this.perfT = clamp((this.perfT || 0) + (moving ? dt / 0.9 : -dt / 1.2), 0, 1);
    const pt = this.perfT; this.perf = pt * pt * (3 - 2 * pt);
    if (this.perf > 0.001 && !this.close) m.pos.copy(this.anchor('main'));
    const L = this.layout();
    cam.position.set(0, L.camY, 0);
    this.yawS = dampA(this.yawS, THREE.MathUtils.degToRad(st.headYaw - st.heading), 14, dt);
    this.pitchS = damp(this.pitchS, THREE.MathUtils.degToRad(clamp(st.headPitch, -60, 60)), 10, dt);
    cam.rotation.set(this.pitchS, -this.yawS, 0); cam.updateMatrixWorld();
    if (Math.abs(cam.projectionMatrix.elements[9] + L.shift) > 1e-6) { cam.projectionMatrix.elements[9] = -L.shift; cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert(); }
    this.fade = damp(this.fade, this.visible ? 1 : 0, 6, dt); this.world.visible = this.fade > 0.02;
    this.renderer.domElement.style.opacity = this.fade.toFixed(3);
    this._estimateLight(now);
    const v = this.opts.video || document.getElementById('cam');
    if (this.camEnv && v && v.videoWidth && v.readyState >= 2) { const env = this.camEnv.update(v, now, this.mode.env); if (env) this.scene.environment = env; }
    // main: world-locked at the anchor; walking = 3/4 profile heading forward, still = turns to face the user
    // close-up: the anchor is a smooth function of `close`, so the mentor sits exactly on it (a lagging lerp slid them half out
    // of the frame / into the lens while the camera dollied); full body: eased, so a resize or layout change glides
    const p0 = this._mPrev || (this._mPrev = m.pos.clone());
    if (this.close > 0.001) m.pos.copy(this.anchor('main')); else m.pos.lerp(this.anchor('main'), 1 - Math.exp(-4 * dt));
    if (dt > 0) { const v = (Math.hypot(p0.x, p0.z) - Math.hypot(m.pos.x, m.pos.z)) / dt;   // > 0: coming towards the user
      this._apV = (this._apV || 0) + (v - (this._apV || 0)) * (1 - Math.exp(-dt * 10));
      m.approachWalk(this.close > 0.002 && this.close < 0.995 && !st.walking ? this._apV : 0); }
    p0.copy(m.pos);
    const toCam = Math.atan2(cam.position.x - m.pos.x, cam.position.z - m.pos.z);
    // while the close-up dollies in / out the mentor's bearing changes fast: turn with it, so the face never swings to profile
    m.yaw = dampA(m.yaw, st.walking ? toCam - 1.85 : toCam, st.walking ? 4 : this.close > 0.01 && this.close < 0.99 ? 18 : 3, dt);
    m.tick(dt, now);
    if (this.coach) this._tickCoach(dt, now);
    // lights follow the figures: key from the brighter side of the scene, rim from the brightest region (behind the mentor)
    const c = m.pos, ls = this.light.side, az = (this.light.bx - 0.5) * 2, el = 1 - this.light.by;
    this.key.position.set(c.x + L.D * 0.45 * ls, L.camY + 4.5, c.z + L.D * 0.55); this.key.target.position.set(c.x - 0.6, 0.9, c.z);
    this.key.shadow.camera.updateProjectionMatrix();
    this.rim.position.set(c.x + 3.2 * az, 1.6 + 3 * el, c.z - 4); this.rim.target.position.set(c.x, 1.1, c.z);
    this.ground.position.set(c.x - 2, 0, c.z);
    [m, this.coach].forEach(p => { if (!p) return; const lf = Math.max(0, p.lift || 0), s = (p.walking ? 0.95 : 0.85) / (1 + lf * 0.9), a = p.armature && p.loaded ? p.armature.position : p.pos;
      p.blob.position.set(a.x, 0.004, a.z); p.blob.scale.set(s, s * 0.8, 1); p.blob.material.opacity = 0.85 / (1 + lf * 1.5); p.blob.visible = p.loaded; });
    if (this.post) this.post.render(this.scene, cam, now); else this.renderer.render(this.scene, cam);
    this._overlays(now);
    this.cinema.tick(dt);
  }
  _tickCoach(dt, now) {
    const p = this.coach, cam = this.camera; let walking = false, face = null;
    if (p.nav) {
      const d = new THREE.Vector3().subVectors(p.nav.to, p.pos); d.y = 0; const Lr = d.length();
      const sp = p.nav.speed * ((p.R && p.R.walk && p.R.walk.speed) || 1);
      if (Lr > 0.03) { walking = true; if (p.loaded) { p.pos.addScaledVector(d.normalize(), Math.min(Lr, sp * dt)); face = Math.atan2(d.x, d.z); } }
      else { const cb = p.nav.arrive; p.nav = null; if (cb) cb(); }
    }
    if (p.disposed) return;
    if (face == null) face = Math.atan2(cam.position.x - p.pos.x, cam.position.z - p.pos.z) - (this.state.walking && !p.nav ? 1.85 : 0);
    p.yaw = dampA(p.yaw, face, 5, dt);
    if (p.nav) p.setWalking(walking && p.loaded, 112);
    else if (!p.leaving) p.setWalking(this.state.walking, this.state.cadence || 104);
    p.tick(dt, now);
  }
  _overlays(now) {
    const W = this.W, H = this.Hh;
    [this.main, this.coach].forEach(p => {
      if (!p || p.disposed) return;
      const top = this.project(this._at(p, 1.06)), offs = top.behind || top.x < 0 || top.x > W;
      if (p.bubble) { p.bubble.style.left = clamp(top.x, 170, W - 170) + 'px'; p.bubble.style.top = clamp(top.y - 8, 70, H) + 'px'; p.bubble.style.visibility = offs || !this.world.visible ? 'hidden' : 'visible'; }
      if (p.tag) { const ft = this.project(this._at(p, 0)); p.tag.style.left = clamp(ft.x, 60, W - 60) + 'px'; p.tag.style.top = Math.min(H - 24, ft.y + 6) + 'px';
        // shown/hidden through the 'on' class only, so the app may still hide a tag with style.visibility (readout line)
        const show = !offs && this.world.visible && p.loaded && !(p === this.coach && p.leaving) && !(p === this.main && this.close > 0.3) && !(this.lifeSize && ft.ny < -1); p.tag.classList.toggle('on', show); }
    });
    const i = this.info(), e = this.edge;
    if (i.offscreen && this.world.visible) {
      const right = i.main.behind ? (wrapA(this.yawS) < 0) : i.main.nx > 0;
      e.classList.add('on'); e.style.top = (H * 0.78) + 'px'; e.style.left = right ? 'auto' : '18px'; e.style.right = right ? '18px' : 'auto';
      e.querySelector('svg').style.transform = right ? '' : 'rotate(180deg)'; e.style.flexDirection = right ? 'row-reverse' : 'row';
    } else e.classList.remove('on');
    if (this.pingAt && now < this.pingUntil) { this.ping.classList.add('on'); this.ping.style.left = this.pingAt.x * W + 'px'; this.ping.style.top = this.pingAt.y * H + 'px'; }
    else this.ping.classList.remove('on');
  }
  destroy() {
    cancelAnimationFrame(this._raf); this._ro.disconnect();
    this.cinema.dispose();
    if (this.coach) this.coach.dispose(); this.main.dispose();
    this.ground.geometry.dispose(); this.ground.material.dispose(); this.envTex.dispose();
    if (this.post) this.post.dispose(); if (this.camEnv) this.camEnv.dispose();
    this.renderer.dispose(); try { this.renderer.forceContextLoss(); } catch (e) { /* ignore */ }
    const ac = this.audioCtx; setTimeout(() => { try { if (ac.state !== 'closed') ac.close().catch(() => {}); } catch (e) { /* ignore */ } }, 1500);   // after TalkingHead's own suspend() has settled
    this.el.remove();
  }
}

// ------------------------------------------------------------------ global API (same surface as mascot.js) + Android bridge shim
export function installLifelike(container, opts) {
  const stage = new LifelikeStage(container, opts || {});
  const api = {
    kind: 'lifelike', stage, ready: stage.ready,
    setLook: (l) => stage.setLook(l),
    getLook: () => stage.main && stage.main.look,
    update: (s) => stage.update(s),
    emote: (e, who) => stage.emote(e, who),
    gesture: (g, secs, who) => stage.gesture(g, secs, who),
    pointAt: (x, y, secs) => stage.pointAt(+x, +y, secs),
    speak: (on) => stage.speak(on),
    stunt: (name, who) => stage.stunt(name, who),
    perform: (text, who) => stage.perform(text, who),
    motions: () => motionIndex(),
    stopStunt: (who) => stage.stopStunt(who),
    playMotion: (id, who) => stage.playMotion(id, who),
    stunts: () => STUNT_NAMES.slice(),
    say: (text, ms, who) => stage.say(String(text || ''), ms, who),
    breath: (lv) => stage.breath(lv),
    callCoach: (look, name, o) => stage.callCoach(look, name, o),
    dismissCoach: () => stage.dismissCoach(),
    setVisible: (on) => stage.setVisible(on),
    info: () => stage.info(),
    speakTTS: (o, who) => stage.speakTTS(o, who),
    stopSpeech: () => stage.stopSpeech(),
    setRealism: (m) => stage.setRealism(m),
    getRealism: () => ({ pref: stage.realismPref, mode: stage.mode.name, why: stage.autoWhy }),
    setStyle: (o) => stage.setStyle(o),
    getStyle: () => Object.assign({}, stage.styleOpts),
    setPlacement: (o) => stage.setPlacement(o),
    getPlacement: () => Object.assign({ fov: stage.camera.fov }, stage.place),
    setCinema: (on) => { lsSet('cinema3', !!on); stage.cinema.setEnabled(on); },
    getCinema: () => ({ enabled: stage.cinema.enabled, available: !!stage.cinema.idx }),
    lipsTarget: () => stage.cinema.lipsTarget(),
    setMood: (m) => stage.cinema.setMood(m),
    setLive: (on, ss) => stage.cinema.setLive(on, ss),
    liveShowing: () => stage.cinema.liveShowing,
    setLiveFrame: (meta) => stage.cinema.setLiveFrame(meta),
    destroy: () => { stage.destroy(); if (window.SeroLifelike === api) window.SeroLifelike = null; if (window.SeroCompanion === api) window.SeroCompanion = null; }
  };
  window.SeroLifelike = api;
  if (!opts || opts.alias !== false) window.SeroCompanion = api;
  window.onSeroBridge = (msg) => {
    try {
      const mm = typeof msg === 'string' ? JSON.parse(msg) : msg; if (!mm) return false;
      const cur = window.SeroCompanion || api, fn = mm.fn || mm.cmd || mm.type;
      if (typeof cur[fn] !== 'function' || fn === 'destroy') return false;
      const args = Array.isArray(mm.args) ? mm.args : mm.args !== undefined ? [mm.args] : mm.data !== undefined ? [mm.data] : [];
      cur[fn](...args); return true;
    } catch (e) { console.warn('SeroBridge message failed', e); return false; }
  };
  stage._post({ event: 'ready', mode: 'lifelike' });
  return api;
}
