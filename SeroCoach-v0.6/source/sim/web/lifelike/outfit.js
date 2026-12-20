// Sero Coach - per-mentor outfits (used by ../lifelike.js + styles.js). Opaque everyday / work / hero clothing only.
//   garment shader: the avatar's own clothing meshes are re-tailored in the fragment shader from their ORIGINAL bind-space
//   position + normal (stored as attributes before the sculpt): top / bottom colours, side panels, V openings (suit, cardigan,
//   wrap robe), lapel / trim bands, waist sash, legging stripes; the texture keeps only a little of its fabric detail, logos flattened.
//   skinned add-ons (low-poly, follow every pose): long sleeves (tubes along the arm bones), skirts with folds, jacket hems.
import * as THREE from 'three';
import { slice, limbRadius } from './sculpt.js';
import { addHook } from './realism.js';

const PAT = { none: 0, sport: 1, wrap: 2, cardigan: 3, suit: 4, work: 5, hero: 6 }, LEG = { none: 0, leggings: 1, trousers: 2 };
const HERO = { none: 0, chevron: 1, round: 2, plates: 3, tendrils: 4, harness: 5 };
const _lin = c => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
// mpfb casualsuit01 UV layout: shirt panels (v < 0.43) + sleeves (u > 0.735, 0.58 < v < 0.88); the rest = jeans. Logo rect on the front panel.
const MPFB_UV = { split: true, logo: [0.70, 0.14, 0.89, 0.33] };

function regionRef(tex, pred) {   // mean linear luminance of the texels that pass pred(u, v)
  try {
    const img = tex && tex.image; if (!img || !img.width) return [0.5, 0.5];
    const c = document.createElement('canvas'); c.width = c.height = 48; const g = c.getContext('2d', { willReadFrequently: true });
    g.drawImage(img, 0, 0, 48, 48); const d = g.getImageData(0, 0, 48, 48).data, s = [0, 0], n = [0, 0];
    for (let y = 0; y < 48; y++) for (let x = 0; x < 48; x++) {
      const i = (y * 48 + x) * 4; if (d[i + 3] < 80) continue; const u = (x + 0.5) / 48, v = (y + 0.5) / 48;
      const r = pred ? (pred(u, v) ? 0 : 1) : 0, l = 0.2126 * _lin(d[i]) + 0.7152 * _lin(d[i + 1]) + 0.0722 * _lin(d[i + 2]);
      if (l > 0.6 || l < 0.004) continue; s[r] += l; n[r]++;   // background grey / white seams out
    }
    return [n[0] ? s[0] / n[0] : 0.5, n[1] ? s[1] / n[1] : 0.5];
  } catch (e) { return [0.5, 0.5]; }
}
const isTopUV = (u, v) => v < 0.43 || (u > 0.735 && v > 0.58 && v < 0.88);

// before the sculpt: bind-space position + normal on every clothing mesh of the avatar, and the garment shader hook
export function prepGarments(root, LM, spec, O) {
  if (!O || !LM || !spec || !spec.mats) return 0;
  const B = LM.bones, hsB = (LM.eyes.y + 0.1) / 1.72, groups = spec.mats; let n = 0;
  const body = [B.Hips ? B.Hips.x : LM.eyes.x, B.Neck ? B.Neck.y - 0.01 : LM.eyes.y - 0.2, B.Spine2 ? B.Spine2.y : LM.eyes.y - 0.35,
    B.Spine && B.Spine1 ? (B.Spine.y + B.Spine1.y) / 2 + 0.01 : LM.eyes.y - 0.6];
  const c = k => new THREE.Color(O[k] || O.top || '#888888');
  root.traverse(o => {
    if (!o.isMesh || !o.geometry || Array.isArray(o.material)) return;
    const m = o.material, nm = m.name || '', inTop = (groups.top || []).includes(nm), inBot = (groups.bottom || []).includes(nm);
    if (!inTop && !inBot) return;
    const g = o.geometry, P = g.attributes.position, N = g.attributes.normal; if (!P || !N) return;
    const bp = new Float32Array(P.count * 3), bn = new Float32Array(P.count * 3), v = new THREE.Vector3(), nm3 = new THREE.Matrix3().getNormalMatrix(o.bindMatrix || new THREE.Matrix4());
    for (let i = 0; i < P.count; i++) {
      v.fromBufferAttribute(P, i); if (o.bindMatrix) v.applyMatrix4(o.bindMatrix); bp.set([v.x, v.y, v.z], i * 3);
      v.fromBufferAttribute(N, i).applyMatrix3(nm3).normalize(); bn.set([v.x, v.y, v.z], i * 3);
    }
    g.setAttribute('seroBind', new THREE.BufferAttribute(bp, 3)); g.setAttribute('seroBN', new THREE.BufferAttribute(bn, 3));
    // mode: 0 top, 1 bottom, 2 split by the mpfb casualsuit UV layout, 3 one-piece outfit split at the waist (MakeHuman clothes)
    const split = inTop && spec.uvSplit, mode = split ? 2 : inTop && spec.splitWaist ? 3 : inTop ? 0 : 1, uvs = split ? MPFB_UV : null;
    const refs = split ? regionRef(m.map, isTopUV) : (() => { const r = regionRef(m.map, null)[0]; return [r, r]; })();
    const det = O.detail || [0.35, 0.3], H = O.hero || {};
    const knee = B.LeftLeg ? B.LeftLeg.y : LM.eyes.y * 0.3, ankle = B.LeftFoot ? B.LeftFoot.y : 0.08;
    const U = {
      gTop: { value: c('top') }, gAcc: { value: c('accent') }, gInner: { value: c('inner') }, gTrim: { value: c('trim') }, gBot: { value: c('bottom') }, gStripe: { value: c('stripe') },
      gBody: { value: new THREE.Vector4(...body) },
      gBody2: { value: new THREE.Vector4(B.Spine2 ? B.Spine2.z : 0, O.vWidth || 0.06, O.vDepth || 0.2, hsB) },
      gMode: { value: new THREE.Vector4(mode, PAT[O.pattern] || 0, LEG[O.legs] || 0, O.stripe ? 1 : 0) },   // w: hi-vis bands on a work shirt
      gRef: { value: new THREE.Vector2(refs[0], refs[1]) }, gDet: { value: new THREE.Vector2(det[0], det[1]) },
      gLogo: { value: new THREE.Vector4(...(uvs ? uvs.logo : [0, 0, -1, -1])) },
      // hero suit: chest design, muscle definition, boots, glowing seams; knee / ankle heights; boot + glow colours
      gHero: { value: new THREE.Vector4(HERO[H.chest] || 0, H.muscle || 0, H.boots ? 1 : 0, H.glow || 0) },
      gLeg: { value: new THREE.Vector4(knee, ankle, H.kneePads ? 1 : 0, H.sides == null ? 0.72 : H.sides) },
      gBoot: { value: new THREE.Color(H.boots || '#202227') }, gGlowCol: { value: new THREE.Color(H.glowCol || O.stripe || '#FFFFFF') }
    };
    addHook(m, 'a_garment', sh => {
      Object.assign(sh.uniforms, U);
      sh.vertexShader = 'attribute vec3 seroBind;\nattribute vec3 seroBN;\nvarying vec3 vSeroBind;\nvarying vec3 vSeroBN;\n' +
        sh.vertexShader.replace('#include <uv_vertex>', '#include <uv_vertex>\n\tvSeroBind = seroBind; vSeroBN = seroBN;');
      sh.fragmentShader = GARMENT_PARS + sh.fragmentShader.replace('#include <map_fragment>', '#include <map_fragment>\n' + GARMENT_FRAG)
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n\ttotalEmissiveRadiance += gGlowCol * gGlowK;');
    });
    m.userData.seroGarment = U; n++;
  });
  return n;
}
const GARMENT_PARS = `uniform vec3 gTop, gAcc, gInner, gTrim, gBot, gStripe, gBoot, gGlowCol; uniform vec4 gBody, gBody2, gMode, gLogo, gHero, gLeg; uniform vec2 gRef, gDet;
varying vec3 vSeroBind; varying vec3 vSeroBN;
`;
// gBody: centre x, neck y, chest y, waist y. gBody2: chest z, V half-width at the neck, V depth, body scale. gMode: region, top pattern, legs
const GARMENT_FRAG = `float gGlowK = 0.0;
{
  vec2 gUv = vec2( 0.5 );
#ifdef USE_MAP
  gUv = vMapUv;
#endif
  bool gIsTop = gMode.x < 0.5 || ( gMode.x > 1.5 && gMode.x < 2.5 && ( gUv.y < 0.43 || ( gUv.x > 0.735 && gUv.y > 0.58 && gUv.y < 0.88 ) ) ) || ( gMode.x > 2.5 && vSeroBind.y > gBody.w - 0.03 * gBody2.w );
  float gL = dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) / max( gIsTop ? gRef.x : gRef.y, 0.02 );
  if ( gUv.x > gLogo.x && gUv.x < gLogo.z && gUv.y > gLogo.y && gUv.y < gLogo.w ) gL = 1.0;
  gL = clamp( gL, 0.6, 1.35 );
  vec3 P = vSeroBind, N = normalize( vSeroBN ); float s = gBody2.w, sx = P.x - gBody.x, ax = abs( sx ), side = sx >= 0.0 ? 1.0 : -1.0;
  bool front = N.z > 0.15 && P.z > gBody2.x - 0.03 * s;
  vec3 col;
  if ( gIsTop ) {
    col = gTop; int pat = int( gMode.y + 0.5 );
    float dep = gBody.y - P.y, w = gBody2.y * s * ( 1.0 - dep / ( gBody2.z * s ) ), edge = ax - w;
    if ( pat == 1 ) {   // sport top: contrasting side panels + shoulder yoke line + centre zip
      if ( N.x * side > 0.5 && P.y < gBody.z + 0.02 * s ) col = gAcc;
      if ( abs( P.y - ( gBody.y - 0.055 * s ) ) < 0.009 * s && N.y < 0.6 ) col = gAcc;
      if ( front && ax < 0.004 * s && dep > 0.0 ) col = gTrim;
    } else if ( pat == 5 ) {   // work shirt: button placket + chest pocket (avaturn's original HALE shirt, now drawn on avatarsdk)
      if ( front && ax < 0.006 * s && dep > 0.02 * s ) col = gTrim;
      if ( front && sx > 0.0 && ax > 0.035 * s && ax < 0.085 * s && dep > 0.07 * s && dep < 0.15 * s ) col = abs( dep - 0.075 * s ) < 0.008 * s ? gTrim : gTop * 0.86;
      // hi-vis: two reflective bands painted on the shirt (they follow the torso, never float through crossed arms)
      if ( gMode.w > 0.5 && abs( N.y ) < 0.8 && ( abs( P.y - ( gBody.z - 0.01 * s ) ) < 0.014 * s || abs( P.y - ( gBody.w + 0.06 * s ) ) < 0.014 * s ) ) col = gStripe;
    } else if ( pat >= 2 && pat <= 4 && front && dep > -0.03 * s && dep < gBody2.z * s ) {   // V opening + lapel / trim band
      float band = pat == 4 ? 0.024 * s : 0.012 * s;
      if ( edge < 0.0 ) col = gInner; else if ( edge < band ) col = gTrim;
    }
    if ( pat == 6 ) {   // hero suit (monster heroes): darker side panels (V taper), chest design, belt + buckle, muscle definition
      int ch = int( gHero.x + 0.5 ); float cy = gBody.z, wy = gBody.w, gl = 0.0;
      if ( N.x * side > gLeg.w && P.y < cy + 0.04 * s ) col = gTop * 0.62;
      float vy = cy - 0.075 * s + ax * 0.95, vd = P.y - vy;
      if ( ch == 1 ) {   // chevron yoke over the shoulders, piped edge
        if ( vd > 0.0 ) col = gAcc; if ( abs( vd ) < 0.006 * s ) { col = gTrim; gl = 1.0; }
      } else if ( ch == 2 ) {   // round chest plate with a rim
        float r = length( vec2( sx, P.y - ( cy + 0.012 * s ) ) );
        if ( front && r < 0.075 * s ) col = gAcc; if ( front && abs( r - 0.075 * s ) < 0.006 * s ) { col = gTrim; gl = 1.0; }
        if ( vd > 0.03 * s && !front ) col = gAcc;
      } else if ( ch == 3 ) {   // armour: overlapping horizontal plates on the chest and belly, a shoulder yoke, glowing gaps
        if ( vd > 0.02 * s ) col = gAcc;
        if ( front && P.y < cy + 0.02 * s && P.y > wy + 0.02 * s && ax < 0.12 * s ) {
          float b = fract( ( P.y - wy ) / ( 0.048 * s ) ); col = gAcc * ( 0.82 + 0.3 * b );
          if ( b < 0.12 ) { col = gTrim; gl = 1.0; } if ( ax < 0.005 * s ) col = gTrim; }
        if ( abs( vd - 0.02 * s ) < 0.005 * s ) { col = gTrim; gl = 1.0; }
      } else if ( ch == 4 ) {   // living-suit tendrils spreading from the chest emblem
        vec2 d = vec2( sx, P.y - ( cy + 0.01 * s ) ); float r = length( d ), a = atan( d.y, d.x );
        float t = abs( sin( a * 6.0 + r * 30.0 / s + sin( a * 3.0 ) * 1.5 ) );
        if ( r > 0.05 * s && r < 0.34 * s && t < 0.13 * ( 1.0 - r / ( 0.34 * s ) ) + 0.02 ) col = gAcc;
      } else if ( ch == 5 ) {   // crossed harness straps (shoulder to opposite hip) with glowing edges, studs at the cross
        float k = 0.62, d1 = abs( sx - k * ( P.y - ( cy - 0.04 * s ) ) ), d2 = abs( sx + k * ( P.y - ( cy - 0.04 * s ) ) ), dm = min( d1, d2 );
        if ( P.y > wy && P.y < gBody.y - 0.02 * s && dm < 0.016 * s ) { col = gAcc; if ( dm > 0.012 * s ) { col = gTrim; gl = 1.0; } }
        if ( length( vec2( sx, P.y - ( cy - 0.04 * s ) ) ) < 0.016 * s && front ) col = gTrim;
      }
      // muscle definition: pec line, centre line, three rows of abs, a deltoid line - dark grooves with a light edge above
      float mu = gHero.y;
      if ( mu > 0.0 && front && ch != 4 ) {
        float pec = cy - 0.06 * s + 0.6 * ax * ax / s, g = 1.0;
        if ( ax < 0.13 * s && abs( P.y - pec ) < 0.007 * s ) g = 0.55;
        if ( P.y < pec && P.y > wy + 0.015 * s ) {
          if ( ax < 0.0045 * s ) g = 0.6;
          if ( ax < 0.07 * s ) { float r = fract( ( P.y - wy ) / ( 0.045 * s ) ); if ( r < 0.09 ) g = 0.62; else if ( r < 0.2 ) g = 1.12; }
          if ( abs( ax - 0.075 * s ) < 0.005 * s ) g = 0.7;
        }
        col *= mix( 1.0, g, mu );
      }
      if ( mu > 0.0 && abs( P.y - ( gBody.y - 0.09 * s ) + ax * 0.15 ) < 0.006 * s && ax > 0.12 * s ) col *= mix( 1.0, 0.65, mu );
      gGlowK = gl * gHero.w;
    }
    if ( pat == 3 && front && ax < 0.009 * s && dep >= gBody2.z * s ) col = gTrim;   // cardigan button band below the V
    if ( pat == 4 && front && dep >= gBody2.z * s && abs( ax - 0.004 * s ) < 0.0016 * s ) col = gTrim * 0.8;   // jacket front edge
    if ( pat == 2 && abs( P.y - gBody.w ) < 0.022 * s ) col = gTrim;   // wrap robe: sash at the waist
  } else {
    col = gBot; int leg = int( gMode.z + 0.5 );
    if ( leg == 1 && N.x * side > 0.72 && P.y < gBody.w && gMode.y < 5.5 ) col = gStripe;   // leggings: outer side stripe
    if ( gMode.y > 5.5 ) {   // hero suit legs: outer seam piping, knee pads, knee-high boots with a cuff
      float kn = gLeg.x, ab = kn - 0.035 * s;
      if ( leg == 1 && N.x * side > 0.86 && P.y < gBody.w - 0.03 * s ) { col = gStripe; gGlowK = gHero.w; }   // leggings only (trouser folds make it ragged)
      if ( N.x * side > 0.55 && N.x * side <= 0.86 ) col = gBot * 0.75;
      if ( gLeg.z > 0.5 && N.z > 0.35 && abs( P.y - kn ) < 0.04 * s ) col = abs( abs( P.y - kn ) - 0.036 * s ) < 0.005 * s ? gTrim : gAcc * 0.9;
      if ( gHero.z > 0.5 && P.y < ab ) { col = gBoot * ( 0.9 + 0.2 * smoothstep( gLeg.y, ab, P.y ) ); if ( P.y > ab - 0.022 * s ) { col = gAcc; gGlowK = gHero.w * 0.7; } }
    }
  }
  diffuseColor.rgb = col * mix( 1.0, gL, gIsTop ? gDet.x : gDet.y );
}`;

// ---- skinned add-ons. Built after the sculpt from the baked bind pose; geometry in bind (armature) space -> body mesh space.
function bodyMesh(armature) { let body = null; armature.traverse(o => { if (!body && o.isSkinnedMesh && o.skeleton.bones.some(b => b.name === 'LeftUpLeg')) body = o; }); return body; }
function finish(body, g, mat, name) {
  g.applyMatrix4(new THREE.Matrix4().copy(body.bindMatrix).invert()); g.computeVertexNormals();
  const m = new THREE.SkinnedMesh(g, mat); m.name = 'sero_prop_' + name; m.userData.prop = true; m.castShadow = true; m.frustumCulled = false;
  m.position.copy(body.position); m.quaternion.copy(body.quaternion); m.scale.copy(body.scale); body.parent.add(m); m.bind(body.skeleton, body.bindMatrix);
  return m;
}
export function fabricMat(hex, o) {
  o = o || {};
  const m = new THREE.MeshStandardMaterial({ color: new THREE.Color(hex), roughness: o.roughness || 0.86, metalness: 0, side: THREE.DoubleSide });
  if (o.hem) {   // glowing hem in the aura colour
    const uA = { value: new THREE.Color(o.hem) };
    m.onBeforeCompile = sh => { sh.uniforms.seroAura = uA;
      sh.vertexShader = 'attribute float seroHem;\nvarying float vSeroHem;\n' + sh.vertexShader.replace('#include <uv_vertex>', '#include <uv_vertex>\n\tvSeroHem = seroHem;');
      sh.fragmentShader = 'uniform vec3 seroAura;\nvarying float vSeroHem;\n' + sh.fragmentShader.replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n\ttotalEmissiveRadiance += seroAura * vSeroHem * 1.3;\n\tdiffuseColor.rgb = mix( diffuseColor.rgb, seroAura, vSeroHem * 0.5 );'); };
    m.customProgramCacheKey = () => 'sero-fabric-hem';
  }
  return m;
}
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

// skirt / robe / jacket hem: a flared tube from yTop to yBot with soft folds, skinned to the hips and legs
export function skirt(armature, LM, o) {
  const body = bodyMesh(armature); if (!body) return null;
  const sk = body.skeleton, bi = n => sk.bones.findIndex(b => b.name === n), B = LM.bones; if (!B.Hips || !B.LeftLeg || !B.LeftFoot) return null;
  const iH = bi('Hips'), iS = bi('Spine'), iUL = bi('LeftUpLeg'), iUR = bi('RightUpLeg'), iLL = bi('LeftLeg'), iLR = bi('RightLeg');
  const knee = (B.LeftLeg.y + B.RightLeg.y) / 2, yTop = o.yTop, yBot = o.yBot;
  const s0 = slice(armature, ['Hips', 'Spine', 'Spine1'], yTop, 0.025, 0.3, /sero_prop/) || { cx: B.Hips.x, cz: B.Hips.z, rx: 0.16, rz: 0.11 };
  const sl = slice(armature, ['LeftUpLeg', 'RightUpLeg', 'Hips'], B.Hips.y - 0.1, 0.03, 0.3, /sero_prop/) || s0;
  const sxL = Math.sign(B.LeftUpLeg.x - B.Hips.x) || 1, RR = o.seg || 40, S = o.rings || 14, P = [], SI = [], SW = [], HEM = [], idx = [];
  const rx0 = s0.rx * (o.fit || 1.06), rz0 = s0.rz * (o.fit || 1.06) * 1.04, rxL = Math.max(s0.rx, sl.rx * 1.02), rzL = Math.max(s0.rz, sl.rz) * 1.1;
  for (let a = 0; a <= S; a++) {
    const q = a / S, y = yTop + (yBot - yTop) * q, hipQ = smooth(yTop, B.Hips.y - 0.08, y);
    const fl = 1 + (o.flare - 1) * Math.pow(q, 1.4), rx = (rx0 + (rxL * 1.06 - rx0) * hipQ) * fl, rz = (rz0 + (rzL * 1.06 - rz0) * hipQ) * fl;
    for (let r = 0; r <= RR; r++) {
      const th = r / RR * Math.PI * 2, cx = Math.sin(th), cz = Math.cos(th);
      const fold = 1 + (o.folds ? o.foldAmp * Math.pow(q, 0.8) * (Math.sin(o.folds * th + 0.6) * 0.7 + Math.sin(o.folds * 2.03 * th + 1.7) * 0.3) : 0);
      P.push(s0.cx + cx * rx * fold, y, s0.cz + cz * rz * fold);
      const leftSide = cx * sxL > 0, sideK = Math.min(1, Math.abs(cx) * 1.3), wl = smooth(B.Hips.y, B.Hips.y - 0.25, y) * (0.3 + 0.7 * sideK);
      const wKnee = y < knee ? Math.min(1, (knee - y) / Math.max(0.05, knee - yBot)) * 0.55 * wl : 0, wSp = iS >= 0 ? smooth(B.Hips.y, B.Hips.y + 0.12, y) * 0.6 : 0;
      SI.push(iH, leftSide ? iUL : iUR, leftSide ? iLL : iLR, Math.max(0, iS)); SW.push((1 - wl) * (1 - wSp), wl - wKnee, wKnee, (1 - wl) * wSp);
      HEM.push(o.hem && q > 0.88 ? 1 : 0);
    }
  }
  const gap = (o.open || 0) * Math.PI;   // open front (jacket): no quads around the front centre line (theta = 0)
  for (let a = 0; a < S; a++) for (let r = 0; r < RR; r++) {
    const th = (r + 0.5) / RR * Math.PI * 2; if (gap && (th < gap || th > Math.PI * 2 - gap)) continue;
    const i0 = a * (RR + 1) + r, i1 = i0 + RR + 1; idx.push(i0, i1, i0 + 1, i1, i1 + 1, i0 + 1);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('seroHem', new THREE.Float32BufferAttribute(HEM, 1));
  g.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(SI, 4)); g.setAttribute('skinWeight', new THREE.Float32BufferAttribute(SW, 4)); g.setIndex(idx);
  return finish(body, g, fabricMat(o.colour, { hem: o.hem, roughness: o.roughness }), o.name || 'skirt');
}

// long sleeves: a tube from part-way down the upper arm to the wrist (both arms), optional flared cuff, skinned to Arm / ForeArm
export function sleeves(armature, LM, o) {
  const body = bodyMesh(armature); if (!body) return [];
  const sk = body.skeleton, bi = n => sk.bones.findIndex(b => b.name === n), B = LM.bones, out = [];
  for (const side of ['Left', 'Right']) {
    const A = B[side + 'Arm'], E = B[side + 'ForeArm'], W = B[side + 'Hand']; if (!A || !E || !W) continue;
    const iA = bi(side + 'Arm'), iE = bi(side + 'ForeArm'), iW = bi(side + 'Hand'); if (iA < 0 || iE < 0) continue;
    const up = E.clone().sub(A), lo = W.clone().sub(E), lu = up.length(), ll = lo.length(), u0 = o.from == null ? 0.35 : o.from;
    const L0 = lu * (1 - u0), Ltot = L0 + ll * 0.97, S = 16, RR = 18, P = [], SI = [], SW = [], HEM = [], idx = [];
    const ax1 = up.clone().normalize(), ax2 = lo.clone().normalize();
    for (let a = 0; a <= S; a++) {
      const d = Ltot * a / S, onUp = d < L0, c = onUp ? A.clone().addScaledVector(ax1, lu * u0 + d) : E.clone().addScaledVector(ax2, d - L0), ax = onUp ? ax1 : ax2;
      const axs = ax1.clone().lerp(ax2, smooth(L0 - 0.05, L0 + 0.05, d)).normalize();
      let r = armRadius(armature, onUp ? side + 'Arm' : side + 'ForeArm', c, ax, 0.02) || 0.04; r = r * 1.1 + 0.004;
      const q = a / S; r *= 1 + ((o.flare || 1) - 1) * smooth(0.55, 1, q);
      const t1 = new THREE.Vector3(0, 0, 1).addScaledVector(axs, -axs.z).normalize(), t2 = new THREE.Vector3().crossVectors(axs, t1);
      const wE = smooth(L0 - 0.045, L0 + 0.045, d), wW = smooth(Ltot - 0.06, Ltot, d) * 0.5;
      for (let k = 0; k <= RR; k++) {
        const th = k / RR * Math.PI * 2, f = 1 + (o.folds ? 0.05 * q * Math.sin(5 * th) : 0);
        P.push(c.x + (t1.x * Math.cos(th) + t2.x * Math.sin(th)) * r * f, c.y + (t1.y * Math.cos(th) + t2.y * Math.sin(th)) * r * f, c.z + (t1.z * Math.cos(th) + t2.z * Math.sin(th)) * r * f);
        SI.push(iA, iE, Math.max(0, iW), 0); SW.push(1 - wE, wE - wW * wE, wW * wE, 0); HEM.push(o.hem && q > 0.9 ? 1 : 0);
      }
    }
    for (let a = 0; a < S; a++) for (let k = 0; k < RR; k++) { const i0 = a * (RR + 1) + k, i1 = i0 + RR + 1; idx.push(i0, i1, i0 + 1, i1, i1 + 1, i0 + 1); }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('seroHem', new THREE.Float32BufferAttribute(HEM, 1));
    g.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(SI, 4)); g.setAttribute('skinWeight', new THREE.Float32BufferAttribute(SW, 4)); g.setIndex(idx);
    out.push(finish(body, g, fabricMat(o.colour, { hem: o.hem, roughness: o.roughness }), 'sleeve' + side));
  }
  return out;
}

// limb radius around a point on the bone axis: the 80th percentile of body-skin distances (shirt sleeves / torso verts at the armpit ignored)
function armRadius(root, boneName, at, axis, dl) {
  const ds = [], v = new THREE.Vector3();
  root.traverse(o => {
    if (!o.isSkinnedMesh || /sero_prop|hair|ponytail/i.test(o.name + ' ' + ((o.material && o.material.name) || ''))) return;
    const sk = o.skeleton, id = sk.bones.findIndex(b => b.name === boneName); if (id < 0) return;
    const P = o.geometry.attributes.position, SI = o.geometry.attributes.skinIndex, SW = o.geometry.attributes.skinWeight;
    for (let i = 0; i < P.count; i++) {
      let w = 0; for (let c = 0; c < 4; c++) if (SI.getComponent(i, c) === id) w += SW.getComponent(i, c);
      if (w < 0.6) continue;
      v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix).sub(at); const along = v.dot(axis); if (Math.abs(along) > dl) continue;
      ds.push(v.addScaledVector(axis, -along).length());
    }
  });
  if (!ds.length) return 0; ds.sort((x, y) => x - y); return ds[Math.min(ds.length - 1, Math.floor(ds.length * 0.85))];
}
// grey streak in the hair (front, one side) for a mature look: per-vertex mask + a tint hook on the hair material
export function hairStreak(root, LM, colour, amount) {
  let n = 0; const hs = LM.hs, sx = Math.sign(LM.eyeL.x - LM.eyes.x) || 1, cx = LM.eyes.x + sx * 0.03 * hs;
  root.traverse(o => {
    if (!o.isSkinnedMesh || !/hair|ponytail/i.test(((o.material && o.material.name) || '') + o.name)) return;
    const P = o.geometry.attributes.position, a = new Float32Array(P.count), v = new THREE.Vector3();
    for (let i = 0; i < P.count; i++) { v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix); const dx = Math.abs(v.x - cx) / (0.022 * hs); a[i] = v.z > LM.eyes.z - 0.06 * hs && v.y > LM.eyes.y ? Math.max(0, 1 - dx * dx) : 0; }
    o.geometry.setAttribute('seroStreak', new THREE.BufferAttribute(a, 1));
    const U = { seroStreakCol: { value: new THREE.Color(colour) }, seroStreakAmt: { value: amount == null ? 0.75 : amount } };
    addHook(o.material, 'd_streak', sh => { Object.assign(sh.uniforms, U);
      sh.vertexShader = 'attribute float seroStreak;\nvarying float vSeroStreak;\n' + sh.vertexShader.replace('#include <uv_vertex>', '#include <uv_vertex>\n\tvSeroStreak = seroStreak;');
      sh.fragmentShader = 'uniform vec3 seroStreakCol; uniform float seroStreakAmt;\nvarying float vSeroStreak;\n' + sh.fragmentShader.replace('#include <map_fragment>',
        '#include <map_fragment>\n\t{ float l = dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ); diffuseColor.rgb = mix( diffuseColor.rgb, seroStreakCol * ( 0.55 + 1.6 * l ), seroStreakAmt * smoothstep( 0.1, 0.6, vSeroStreak ) ); }'); });
    n++;
  });
  return n;
}
