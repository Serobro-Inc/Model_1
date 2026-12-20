// Sero Coach - lifelike realism layer (used by ../lifelike.js): material upgrades, camera-matched IBL, film composite, quality modes.
//   Max      = physical skin (wrap-light subsurface, pores, roughness variation, faint sheen), wet eyes (clearcoat), hair highlight,
//              camera-frame IBL every 1.5 s, 2048 PCF shadows, one composite pass (grain + vignette + bloom + colour match)
//   Balanced = same materials without sheen, IBL every 4 s, 1024 shadows, no composite pass (direct render)
//   Battery  = the original glTF materials (+ cheap eye gloss, soft hairline), static room IBL, 512 shadows (as cheap as v0.2; INMO Air3)
import * as THREE from 'three';

export const MODES = {
  max:      { name: 'max', physical: true, sheen: true, pores: true, sss: 1, hairSpec: true, env: 1.5, shadow: 2048, post: true, pixelRatio: 1.5 },
  balanced: { name: 'balanced', physical: true, sheen: false, pores: true, sss: 1, hairSpec: true, env: 4, shadow: 1024, post: false, pixelRatio: 1.25 },
  battery:  { name: 'battery', physical: false, sheen: false, pores: false, sss: 0, hairSpec: false, env: 0, shadow: 512, post: false, pixelRatio: 1 }
};

// ---- material hook chain: several shader patches on one material (recolour, skin, hair, ...) with a stable program cache key
export function addHook(mat, key, fn) {
  const u = mat.userData; u.seroHooks = u.seroHooks || {};
  u.seroHooks[key] = fn;
  mat.onBeforeCompile = (sh, r) => { for (const k of Object.keys(u.seroHooks).sort()) u.seroHooks[k](sh, r); };
  mat.customProgramCacheKey = () => 'sero:' + Object.keys(u.seroHooks).sort().join(',') + ':' + (u.seroDefs || '');
  mat.needsUpdate = true;
}
function copyHooks(from, to) {
  const h = from.userData.seroHooks; if (!h) return;
  for (const [k, fn] of Object.entries(h)) addHook(to, k, fn);
  to.userData.seroTint = from.userData.seroTint;
}

// ---- procedural textures (shared, generated once)
let _pore = null;
export function poreTexture() {
  if (_pore) return _pore;
  const N = 256, c = document.createElement('canvas'); c.width = c.height = N; const g = c.getContext('2d'), im = g.createImageData(N, N);
  let seed = 1234567; const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const octave = (cells) => { const grid = new Float32Array(cells * cells).map(() => rnd()); return (x, y) => {
    const fx = x * cells / N, fy = y * cells / N, x0 = Math.floor(fx), y0 = Math.floor(fy), tx = fx - x0, ty = fy - y0, s = t => t * t * (3 - 2 * t);
    const G = (i, j) => grid[((j % cells + cells) % cells) * cells + ((i % cells + cells) % cells)];
    const a = G(x0, y0) + (G(x0 + 1, y0) - G(x0, y0)) * s(tx), b = G(x0, y0 + 1) + (G(x0 + 1, y0 + 1) - G(x0, y0 + 1)) * s(tx); return a + (b - a) * s(ty); }; };
  const o1 = octave(64), o2 = octave(128), o3 = octave(32);
  // pores = small dark pits (cellular-ish: thresholded fine noise) on a soft wrinkly base
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
    const f = o2(x, y), pit = Math.max(0, 0.32 - f) * 3.2, base = 0.5 * o1(x, y) + 0.5 * o3(x, y);
    const v = Math.max(0, Math.min(1, 0.55 + 0.35 * (base - 0.5) - pit * 0.6)), i = (y * N + x) * 4;
    im.data[i] = im.data[i + 1] = im.data[i + 2] = Math.round(v * 255); im.data[i + 3] = 255;
  }
  g.putImageData(im, 0, 0);
  _pore = new THREE.CanvasTexture(c); _pore.wrapS = _pore.wrapT = THREE.RepeatWrapping; _pore.colorSpace = THREE.NoColorSpace;
  _pore.minFilter = THREE.LinearMipmapLinearFilter; _pore.generateMipmaps = true; _pore.anisotropy = 4;
  return _pore;
}

// ---- skin: wrap-lit subsurface tint at the terminator, pore bump, roughness from albedo + pores, socket AO, make-up masks
const SKIN_VERT_DECL = 'attribute vec4 seroMk;\nvarying vec4 vSeroMk;\n';
const SKIN_FRAG_DECL = `uniform sampler2D seroPore; uniform float seroPoreAmt; uniform float seroPoreTile; uniform vec3 seroSSS; uniform float seroWrap;
uniform vec2 seroRough; uniform float seroAO; uniform vec4 seroGlam; uniform vec3 seroLipCol; uniform vec3 seroBlushCol; uniform vec3 seroLidCol; uniform float seroGlow;
varying vec4 vSeroMk;
vec3 seroBump( vec3 p, vec3 n, vec2 dh, float fd ) { vec3 sx = dFdx( p ), sy = dFdy( p ), r1 = cross( sy, n ), r2 = cross( n, sx ); float det = dot( sx, r1 ) * fd;
  vec3 gr = sign( det ) * ( dh.x * r1 + dh.y * r2 ); return normalize( abs( det ) * n - gr ); }
vec3 seroTint( vec3 c, vec3 t ) { float l = dot( c, vec3( 0.2126, 0.7152, 0.0722 ) ); return t * ( l / max( dot( t, vec3( 0.2126, 0.7152, 0.0722 ) ), 0.02 ) ); }
`;
// ---- monster hero skin (styles.js MONSTERS[].skin): a tint that keeps the face's own light and shade (so expressions and lip-sync
// read), plus one procedural pattern in UV space: veins (gamma brute), gloss (symbiote), stone (rock hero), embers (hellfire),
// frost (frost giant). Runs after the skin hook (key 'e_monster'), at the emissive stage so it also sets roughness / glow.
export const MONSTER_PATTERNS = { none: 0, veins: 1, gloss: 2, stone: 3, embers: 4, frost: 5 };
export function monsterUniforms(skin) {
  const s = skin || {};
  return { mTint: { value: new THREE.Color(s.tint || '#888888') }, mGlow: { value: new THREE.Color(s.glow || '#000000') },
    mPat: { value: MONSTER_PATTERNS[s.pattern] || 0 }, mAmt: { value: s.amt != null ? s.amt : 0.7 }, mGloss: { value: s.gloss || 0 } };
}
export function monsterSkinHook(U) {
  return (sh) => {
    Object.assign(sh.uniforms, U);
    sh.fragmentShader = `uniform vec3 mTint, mGlow; uniform int mPat; uniform float mAmt, mGloss;
float mHash( vec2 p ) { return fract( sin( dot( p, vec2( 127.1, 311.7 ) ) ) * 43758.5453 ); }
vec2 mHash2( vec2 p ) { return fract( sin( vec2( dot( p, vec2( 127.1, 311.7 ) ), dot( p, vec2( 269.5, 183.3 ) ) ) ) * 43758.5453 ); }
float mNoise( vec2 p ) { vec2 i = floor( p ), f = fract( p ); f = f * f * ( 3.0 - 2.0 * f );
  return mix( mix( mHash( i ), mHash( i + vec2( 1, 0 ) ), f.x ), mix( mHash( i + vec2( 0, 1 ) ), mHash( i + vec2( 1, 1 ) ), f.x ), f.y ); }
float mFbm( vec2 p ) { float a = 0.5, s = 0.0; for ( int i = 0; i < 4; i++ ) { s += a * mNoise( p ); p *= 2.03; a *= 0.5; } return s; }
// voronoi: x = distance to the nearest cell point, y = distance to the cell edge, z = cell id hash
vec3 mVoronoi( vec2 p ) { vec2 n = floor( p ), f = fract( p ), mg, mr; float md = 8.0;
  for ( int j = -1; j <= 1; j++ ) for ( int i = -1; i <= 1; i++ ) { vec2 g = vec2( i, j ), o = mHash2( n + g ), r = g + o - f; float d = dot( r, r ); if ( d < md ) { md = d; mr = r; mg = g; } }
  float me = 8.0;
  for ( int j = -2; j <= 2; j++ ) for ( int i = -2; i <= 2; i++ ) { vec2 g = mg + vec2( i, j ), o = mHash2( n + g ), r = g + o - f;
    if ( dot( mr - r, mr - r ) > 0.00001 ) me = min( me, dot( 0.5 * ( mr + r ), normalize( r - mr ) ) ); }
  return vec3( sqrt( md ), me, mHash( n + mg ) ); }
` + sh.fragmentShader.replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
  if ( mPat > 0 ) {
    float mL = dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) );
    vec3 mBase = mTint * clamp( pow( mL / 0.42, 0.85 ), 0.22, 1.7 );          // the skin's own shading carried onto the new colour
    vec2 mu = vMapUv;
    if ( mPat == 1 ) {           // veins: thin branching darker lines (ridged noise), faint green-blue under-glow
      float n = 1.0 - abs( mFbm( mu * 38.0 ) * 2.0 - 1.0 ), vein = smoothstep( 0.86, 0.98, n ) * mAmt;
      mBase *= 1.0 - 0.38 * vein; mBase += vec3( 0.0, 0.025, 0.04 ) * vein;
      mBase *= 0.9 + 0.2 * mFbm( mu * 9.0 );
    } else if ( mPat == 2 ) {    // gloss: a near-black living suit, subtle oily colour shift
      mBase = mTint * ( 0.6 + 0.8 * mL ) + vec3( 0.01, 0.015, 0.03 ) * mFbm( mu * 6.0 );
    } else if ( mPat == 3 ) {    // stone: big chunky plates with bevelled edges, deep dark cracks, per-plate tone, grit, rough
      vec3 v = mVoronoi( mu * 13.0 + mFbm( mu * 8.0 ) * 0.35 );
      float crack = 1.0 - smoothstep( 0.0, 0.09, v.y ), bevel = smoothstep( 0.0, 0.22, v.y );
      mBase = mTint * ( 0.5 + 0.7 * mL );                                     // less of the skin texture: rock first
      mBase *= ( 0.6 + 0.6 * v.z ) * ( 0.8 + 0.35 * mFbm( mu * 90.0 ) ) * ( 0.62 + 0.38 * bevel );
      mBase *= 1.0 - 0.9 * crack * mAmt; totalEmissiveRadiance += mGlow * crack * 0.6;
      roughnessFactor = max( roughnessFactor, 0.92 );
    } else if ( mPat == 4 ) {    // embers: glowing fissures across darker crimson skin
      vec3 v = mVoronoi( mu * 18.0 + mFbm( mu * 12.0 ) * 0.6 ); float fis = 1.0 - smoothstep( 0.0, 0.035, v.y );
      mBase *= 0.85 - 0.35 * fis; totalEmissiveRadiance += mGlow * fis * mAmt * ( 0.75 + 0.5 * mFbm( mu * 30.0 ) );
    } else if ( mPat == 5 ) {    // frost: pale crystalline patches, faint glowing cracks, tiny sparkles
      float pat = mFbm( mu * 20.0 ); vec3 v = mVoronoi( mu * 34.0 ); float crack = 1.0 - smoothstep( 0.0, 0.03, v.y );
      mBase = mix( mBase, vec3( 0.86, 0.95, 1.0 ) * ( 0.6 + 0.6 * mL ), 0.3 * smoothstep( 0.45, 0.8, pat ) * mAmt );
      float sp = step( 0.992, mHash( floor( mu * 900.0 ) ) );
      totalEmissiveRadiance += mGlow * ( crack * 0.18 + sp * 0.8 ) * mAmt;
    }
    diffuseColor.rgb = mBase;
    roughnessFactor = mix( roughnessFactor, 0.14, mGloss );
  }`);
  };
}
// ---- skin of the heroforge bodies (tools/heroforge: meshes built from scratch, no UV layout): every pattern is a 3D field over
// the bind-pose position, so it stays glued to the skin while the body moves. Pores = 3D noise bump, soft wrap lighting (SSS),
// the vertex colour carries the painted regions (lips, nostrils, lid creases), then the monster pattern (MONSTER_PATTERNS).
export function heroUniforms(skin, M) {
  return Object.assign(monsterUniforms(skin), { hPore: { value: M && M.pores ? 1 : 0 }, hSSS: { value: new THREE.Color(0.75, 0.26, 0.16).multiplyScalar(M ? M.sss : 0.5) },
    hWrap: { value: 0.45 }, hTime: { value: 0 } });
}
export function heroSkinHook(U, opts) {
  return (sh) => {
    Object.assign(sh.uniforms, U);
    sh.vertexShader = 'varying vec3 vHeroP;\n' + sh.vertexShader.replace('#include <uv_vertex>', '#include <uv_vertex>\n\tvHeroP = position;');
    let f = `varying vec3 vHeroP; uniform vec3 mTint, mGlow; uniform int mPat; uniform float mAmt, mGloss, hPore, hWrap, hTime; uniform vec3 hSSS;
float hHash( vec3 p ) { p = fract( p * 0.3183099 + 0.1 ); p *= 17.0; return fract( p.x * p.y * p.z * ( p.x + p.y + p.z ) ); }
float hNoise( vec3 x ) { vec3 i = floor( x ), f = fract( x ); f = f * f * ( 3.0 - 2.0 * f );
  return mix( mix( mix( hHash( i ), hHash( i + vec3( 1, 0, 0 ) ), f.x ), mix( hHash( i + vec3( 0, 1, 0 ) ), hHash( i + vec3( 1, 1, 0 ) ), f.x ), f.y ),
              mix( mix( hHash( i + vec3( 0, 0, 1 ) ), hHash( i + vec3( 1, 0, 1 ) ), f.x ), mix( hHash( i + vec3( 0, 1, 1 ) ), hHash( i + vec3( 1, 1, 1 ) ), f.x ), f.y ), f.z ); }
float hFbm( vec3 p ) { float a = 0.5, s = 0.0; for ( int i = 0; i < 4; i++ ) { s += a * hNoise( p ); p = p * 2.03 + 1.7; a *= 0.5; } return s; }
vec2 hVor( vec3 p ) { vec3 n = floor( p ), f = fract( p ); float d1 = 8.0, d2 = 8.0;
  for ( int k = -1; k <= 1; k++ ) for ( int j = -1; j <= 1; j++ ) for ( int i = -1; i <= 1; i++ ) { vec3 g = vec3( i, j, k ), c = n + g;
    vec3 r = g + vec3( hHash( c ), hHash( c + 11.7 ), hHash( c + 27.3 ) ) - f; float d = dot( r, r ); if ( d < d1 ) { d2 = d1; d1 = d; } else if ( d < d2 ) d2 = d; }
  return vec2( sqrt( d1 ), sqrt( d2 ) - sqrt( d1 ) ); }
` + sh.fragmentShader;
    f = f.replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
  if ( hPore > 0.5 ) {   // pores / skin grain: a 3D noise height turned into a bump (fades out where it would alias)
    float hh = hNoise( vHeroP * 1400.0 ) * 0.6 + hNoise( vHeroP * 380.0 ) * 0.4;
    vec3 dpx = dFdx( - vViewPosition ), dpy = dFdy( - vViewPosition ), r1 = cross( dpy, normal ), r2 = cross( normal, dpx );
    float det = dot( dpx, r1 ), k = 0.00055 * ( 1.0 - smoothstep( 0.0003, 0.0012, length( fwidth( vHeroP ) ) ) );
    normal = normalize( abs( det ) * normal - sign( det ) * ( dFdx( hh ) * r1 + dFdy( hh ) * r2 ) * k );
  }`);
    f = f.replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
  {
    vec3 P = vHeroP; float mL = dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) );
    if ( mPat == 1 ) {          // veins: branching darker lines, mottled tone
      float n = 1.0 - abs( hFbm( P * 26.0 ) * 2.0 - 1.0 ), vein = smoothstep( 0.86, 0.98, n ) * mAmt;
      diffuseColor.rgb *= ( 0.88 + 0.24 * hFbm( P * 7.0 ) ) * ( 1.0 - 0.36 * vein ); diffuseColor.rgb += vec3( 0.0, 0.02, 0.035 ) * vein;
    } else if ( mPat == 2 ) {   // symbiote: near-black with an oily colour drift
      diffuseColor.rgb += vec3( 0.006, 0.01, 0.025 ) * hFbm( P * 9.0 );
    } else if ( mPat == 3 ) {   // stone: per-plate tone + fine grit (the cracks are in the geometry)
      vec2 v = hVor( P * 13.0 ); diffuseColor.rgb *= ( 0.72 + 0.4 * hHash( floor( P * 13.0 + 0.5 ) ) ) * ( 0.8 + 0.35 * hFbm( P * 140.0 ) );
      diffuseColor.rgb *= 0.75 + 0.25 * smoothstep( 0.0, 0.12, v.y ); roughnessFactor = max( roughnessFactor, 0.9 );
    } else if ( mPat == 4 ) {   // embers: glowing fissures that breathe
      vec2 v = hVor( P * 15.0 + hFbm( P * 9.0 ) * 0.7 ); float fis = 1.0 - smoothstep( 0.0, 0.045, v.y );
      diffuseColor.rgb *= 0.85 - 0.4 * fis; totalEmissiveRadiance += mGlow * fis * mAmt * ( 0.7 + 0.5 * hFbm( P * 30.0 + hTime * 0.4 ) );
    } else if ( mPat == 5 ) {   // frost: pale crystalline patches, faint glowing cracks, sparkles
      float pat = hFbm( P * 16.0 ); vec2 v = hVor( P * 28.0 ); float crack = 1.0 - smoothstep( 0.0, 0.03, v.y );
      diffuseColor.rgb = mix( diffuseColor.rgb, vec3( 0.86, 0.95, 1.0 ) * ( 0.6 + 0.6 * mL ), 0.32 * smoothstep( 0.45, 0.8, pat ) * mAmt );
      totalEmissiveRadiance += mGlow * ( crack * 0.15 + step( 0.9965, hHash( floor( P * 700.0 ) ) ) * 0.9 ) * mAmt;
    }
    roughnessFactor = mix( roughnessFactor, 0.13, mGloss );
  }`);
    if (opts && opts.sss) f = f.replace('#include <lights_physical_pars_fragment>', THREE.ShaderChunk.lights_physical_pars_fragment.replace(
      'reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseContribution ) * ( 1.0 - F );',
      `reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseContribution ) * ( 1.0 - F );
	{ float hNL = dot( geometryNormal, directLight.direction ); float hW = saturate( ( hNL + hWrap ) / ( 1.0 + hWrap ) );
	  reflectedLight.directDiffuse += directLight.color * max( hW - saturate( hNL ), 0.0 ) * hSSS * BRDF_Lambert( material.diffuseContribution ); }`));
    sh.fragmentShader = f;
  };
}
export function skinHook(U, opts) {
  return (sh) => {
    Object.assign(sh.uniforms, U);
    sh.vertexShader = SKIN_VERT_DECL + sh.vertexShader.replace('#include <uv_vertex>', '#include <uv_vertex>\n\tvSeroMk = seroMk;');
    let f = SKIN_FRAG_DECL + sh.fragmentShader;
    f = f.replace('#include <map_fragment>', `#include <map_fragment>
  float seroLum = dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) );
  diffuseColor.rgb *= mix( 1.0 - seroAO, 1.0, vSeroMk.w );
  diffuseColor.rgb = mix( diffuseColor.rgb, seroTint( diffuseColor.rgb, seroLipCol ) * 1.04, saturate( vSeroMk.x * seroGlam.x ) );
  diffuseColor.rgb = mix( diffuseColor.rgb, seroTint( diffuseColor.rgb, seroBlushCol ), saturate( vSeroMk.y * seroGlam.y ) * 0.4 );
  diffuseColor.rgb = mix( diffuseColor.rgb, diffuseColor.rgb * seroLidCol, saturate( vSeroMk.z * seroGlam.z ) );
  diffuseColor.rgb *= 1.0 + seroGlow * vec3( 0.06, 0.03, 0.0 );`);
    const pores = opts.pores ? 'texture2D( seroPore, vMapUv * seroPoreTile ).r' : '0.5';
    f = f.replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
  float seroP = ${pores};
  roughnessFactor = clamp( mix( seroRough.x, seroRough.y, seroP ) + ( 0.3 - seroLum ) * 0.12, 0.3, 0.75 );
  roughnessFactor = mix( roughnessFactor, 0.34 - 0.08 * seroGlam.x, saturate( vSeroMk.x * 1.2 ) );`);
    if (opts.pores) f = f.replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
  { vec2 seroUv = vMapUv * seroPoreTile; float seroH = texture2D( seroPore, seroUv ).r;
    float seroTexel = length( fwidth( seroUv * 256.0 ) );   // texels per pixel: > ~0.7 the pores alias -> fade out
    vec2 seroD = vec2( dFdx( seroH ), dFdy( seroH ) ) * seroPoreAmt * 0.00035 * ( 1.0 - smoothstep( 0.25, 0.7, seroTexel ) ) * ( 1.0 - 0.7 * saturate( vSeroMk.x ) );
    normal = seroBump( - vViewPosition, normal, seroD, faceDirection ); }`);
    if (opts.sss) f = f.replace('#include <lights_physical_pars_fragment>', THREE.ShaderChunk.lights_physical_pars_fragment.replace(
      'reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseContribution ) * ( 1.0 - F );',
      `reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseContribution ) * ( 1.0 - F );
	{ float seroNL = dot( geometryNormal, directLight.direction );
	  // thin, strongly curved skin (ears, nostrils, fingertips) scatters more light: curvature from the normal's screen derivative
	  float seroCurv = clamp( length( fwidth( geometryNormal ) ) / max( length( fwidth( geometryPosition ) ), 1e-4 ) * 0.012, 0.0, 1.0 );
	  float seroWr = seroWrap * ( 0.7 + 0.9 * seroCurv ), seroW = saturate( ( seroNL + seroWr ) / ( 1.0 + seroWr ) );
	  reflectedLight.directDiffuse += directLight.color * max( seroW - saturate( seroNL ), 0.0 ) * seroSSS * ( 0.75 + 0.8 * seroCurv ) * BRDF_Lambert( material.diffuseContribution ); }`));
    sh.fragmentShader = f;
  };
}

// ---- hair: soft hairline (vertex fade + alpha to coverage) and a strand-aligned (Kajiya-Kay style) highlight pair
// eyes whose iris texture is red-orange (mpfb "brown_eye" reads as red on screen): saturated red texels -> warm brown
// eye occlusion: the eyeball darkens towards its rim, where the lids, lashes and socket shade it (no more bright 'doll eyes')
export function eyeOcclusionHook() {
  return (sh) => {
    sh.fragmentShader = sh.fragmentShader.replace('#include <lights_fragment_begin>', `{ float eoF = saturate( dot( normal, normalize( vViewPosition ) ) );
    diffuseColor.rgb *= mix( 0.42, 1.0, smoothstep( 0.18, 0.62, eoF ) ); }
#include <lights_fragment_begin>`);
  };
}
export function irisHook() {
  return (sh) => {
    sh.fragmentShader = sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
  { vec3 c = diffuseColor.rgb; float red = saturate( ( c.r - max( c.g, c.b ) ) / max( c.r, 1e-3 ) * 1.8 - 0.75 );
    diffuseColor.rgb = mix( c, c.r * vec3( 0.55, 0.36, 0.2 ), red ); }`);
  };
}
export function hairHook(U, opts) {
  return (sh) => {
    Object.assign(sh.uniforms, U);
    sh.vertexShader = 'attribute float seroEdge;\nvarying float vSeroEdge;\n' + sh.vertexShader.replace('#include <uv_vertex>', '#include <uv_vertex>\n\tvSeroEdge = seroEdge;');
    let f = 'uniform float seroHairSpec; uniform vec3 seroHairTint;\nvarying float vSeroEdge;\n' + sh.fragmentShader;
    f = f.replace('#include <alphatest_fragment>', 'diffuseColor.a *= smoothstep( 0.0, 1.0, vSeroEdge );\n#include <alphatest_fragment>');
    if (opts.hairSpec) f = f.replace('#include <lights_fragment_end>', `#include <lights_fragment_end>
#if NUM_DIR_LIGHTS > 0
  { vec3 up = normalize( ( viewMatrix * vec4( 0.0, 1.0, 0.0, 0.0 ) ).xyz ); vec3 T = up - dot( up, normal ) * normal; T = length( T ) > 1e-3 ? normalize( T ) : vec3( 0.0, 1.0, 0.0 );
    vec3 L = directionalLights[ 0 ].direction, H = normalize( L + geometryViewDir );
    float t1 = dot( normalize( T + normal * 0.08 ), H ), t2 = dot( normalize( T - normal * 0.12 ), H );
    float s1 = pow( sqrt( max( 0.0, 1.0 - t1 * t1 ) ), 120.0 ), s2 = pow( sqrt( max( 0.0, 1.0 - t2 * t2 ) ), 28.0 );
    float vis = saturate( dot( normal, L ) * 0.6 + 0.4 );
    reflectedLight.directSpecular += directionalLights[ 0 ].color * vis * seroHairSpec * ( 0.32 * s1 * seroHairTint + 0.22 * s2 * diffuseColor.rgb ); }
#endif`);
    sh.fragmentShader = f;
  };
}
// per-vertex hairline fade: 0 on open mesh boundaries near the face (forehead / temples), 1 two rings in
export function hairEdge(mesh, LM) {
  const g = mesh.geometry, P = g.attributes.position, n = P.count;
  const key = i => Math.round(P.getX(i) * 2e4) + ',' + Math.round(P.getY(i) * 2e4) + ',' + Math.round(P.getZ(i) * 2e4);
  const weld = new Int32Array(n), map = new Map();
  for (let i = 0; i < n; i++) { const k = key(i); if (!map.has(k)) map.set(k, i); weld[i] = map.get(k); }
  const idx = g.index ? g.index.array : Array.from({ length: n }, (x, i) => i), edges = new Map();
  const ek = (a, b) => a < b ? a * n + b : b * n + a;
  for (let t = 0; t < idx.length; t += 3) for (let e = 0; e < 3; e++) { const a = weld[idx[t + e]], b = weld[idx[t + (e + 1) % 3]], k = ek(a, b); edges.set(k, (edges.get(k) || 0) + 1); }
  const dist = new Float32Array(n).fill(9), v = new THREE.Vector3(), front = [];
  const near = i => { if (!LM) return true; v.fromBufferAttribute(P, i).applyMatrix4(mesh.bindMatrix);
    return v.y < LM.eyes.y + 0.13 * LM.hs && v.y > LM.eyes.y - 0.06 * LM.hs && v.z > LM.eyes.z - 0.075 * LM.hs; };
  for (const [k, c] of edges) if (c === 1) { const a = Math.floor(k / n), b = k % n; if (near(a)) dist[a] = 0; if (near(b)) dist[b] = 0; }
  // two relaxation passes over the welded graph -> 0 at the hairline, 0.5 one ring in, 1 beyond
  const nb = new Map(); for (const k of edges.keys()) { const a = Math.floor(k / n), b = k % n; (nb.get(a) || nb.set(a, []).get(a)).push(b); (nb.get(b) || nb.set(b, []).get(b)).push(a); }
  for (let pass = 0; pass < 2; pass++) for (const [a, list] of nb) for (const b of list) dist[a] = Math.min(dist[a], dist[b] + 1);
  const out = new Float32Array(n); let soft = 0;
  for (let i = 0; i < n; i++) { const d = dist[weld[i]]; out[i] = d >= 2 ? 1 : d * 0.5; if (d < 2) soft++; }
  g.setAttribute('seroEdge', new THREE.BufferAttribute(out, 1));
  return soft;
}

// ---- physical copy of a standard material (keeps maps, hooks, recolour state)
export function toPhysical(std) {
  const p = new THREE.MeshPhysicalMaterial();
  THREE.MeshStandardMaterial.prototype.copy.call(p, std);
  p.defines = { STANDARD: '', PHYSICAL: '' };
  p.name = std.name; p.userData = Object.assign({}, std.userData, { seroHooks: undefined });
  copyHooks(std, p);
  return p;
}

// ---- camera-frame environment: blurred panorama of the live view -> PMREM (reflections and fill match the scene)
export class CamEnv {
  constructor(renderer) {
    this.r = renderer; this.pm = new THREE.PMREMGenerator(renderer); this.rt = null;
    this.c = document.createElement('canvas'); this.c.width = 256; this.c.height = 128; this.g = this.c.getContext('2d');
    this.tex = new THREE.CanvasTexture(this.c); this.tex.mapping = THREE.EquirectangularReflectionMapping; this.tex.colorSpace = THREE.SRGBColorSpace;
    this.t = -1e9; this.n = 0;
  }
  update(video, now, every) {
    if (!every || now - this.t < every) return null; this.t = now;
    const g = this.g, W = 256, H = 128;
    try {
      g.filter = 'none'; g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
      // front half = the live view, back half = its mirror (the unseen surroundings), upper 62 % = horizon and above
      g.filter = 'blur(5px)';
      g.drawImage(video, 0, 0, W / 2, H * 0.62); g.save(); g.translate(W, 0); g.scale(-1, 1); g.drawImage(video, 0, 0, W / 2, H * 0.62); g.restore();
      // ground: the bottom rows of the frame stretched, darkened
      g.globalAlpha = 0.9; g.drawImage(video, 0, video.videoHeight * 0.8, video.videoWidth, video.videoHeight * 0.2, 0, H * 0.62, W, H * 0.38); g.globalAlpha = 1;
      g.filter = 'none'; g.fillStyle = 'rgba(0,0,0,0.35)'; g.fillRect(0, H * 0.62, W, H * 0.38);
      // soft overcast sky dome so faces never lose their fill light
      const sky = g.createLinearGradient(0, 0, 0, H * 0.3); sky.addColorStop(0, 'rgba(255,255,255,0.35)'); sky.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = sky; g.fillRect(0, 0, W, H * 0.3);
    } catch (e) { return null; }
    this.tex.needsUpdate = true;
    this.rt = this.pm.fromEquirectangular(this.tex, this.rt); this.n++;
    return this.rt.texture;
  }
  dispose() { try { this.pm.dispose(); if (this.rt) this.rt.dispose(); this.tex.dispose(); } catch (e) { /* ignore */ } }
}

// ---- one composite pass: un-premultiply -> colour match to the camera -> vignette -> grain -> tone map -> + bloom (mip blur)
export class Post {
  constructor(renderer) {
    this.r = renderer; this.size = new THREE.Vector2();
    this.rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, depthBuffer: true });
    this.rt.depthTexture = new THREE.DepthTexture(4, 4); this.rt.depthTexture.type = THREE.UnsignedIntType;   // for the ambient occlusion
    this.mat = new THREE.ShaderMaterial({
      uniforms: { tSrc: { value: this.rt.texture }, tDepth: { value: this.rt.depthTexture }, uTime: { value: 0 }, uGrain: { value: 0.025 }, uVig: { value: 0.22 }, uBloom: { value: 0.35 }, uThresh: { value: 0.85 },
        uGrade: { value: new THREE.Color(1, 1, 1) }, uGradeAmt: { value: 0.08 }, uRes: { value: new THREE.Vector2(1, 1) },
        uNear: { value: 0.05 }, uFar: { value: 80 }, uP11: { value: 2.4 }, uAspect: { value: 1.5 }, uAO: { value: 0.75 } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4( position.xy, 0.0, 1.0 ); }',
      fragmentShader: `uniform sampler2D tSrc, tDepth; uniform float uTime, uGrain, uVig, uBloom, uThresh, uGradeAmt, uNear, uFar, uP11, uAspect, uAO; uniform vec3 uGrade; uniform vec2 uRes; varying vec2 vUv;
        float hash( vec2 p ) { p = fract( p * vec2( 443.897, 441.423 ) ); p += dot( p, p.yx + 19.19 ); return fract( ( p.x + p.y ) * p.x ); }
        float linZ( float d ) { float z = d * 2.0 - 1.0; return 2.0 * uNear * uFar / ( uFar + uNear - z * ( uFar - uNear ) ); }
        // screen-space ambient occlusion: 16 depth samples in a ~4 cm world-space disc; nearer samples in front = occluded crease
        float ssao( vec2 uv ) {
          float d0 = texture2D( tDepth, uv ).r; if ( d0 >= 0.99999 ) return 1.0;
          float z0 = linZ( d0 ), rad = 0.04 * uP11 * 0.5 / z0, occ = 0.0, j = hash( uv * uRes ) * 6.2832;
          for ( int i = 0; i < 16; i++ ) {
            float fi = float( i ), ang = fi * 2.39996 + j, r = rad * ( 0.15 + 0.85 * fract( fi * 0.618034 + 0.31 ) );
            float z = linZ( texture2D( tDepth, uv + vec2( cos( ang ) / uAspect, sin( ang ) ) * r ).r ), dz = z0 - z;
            occ += smoothstep( 0.002, 0.012, dz ) * ( 1.0 - smoothstep( 0.04, 0.09, dz ) );
          }
          return 1.0 - uAO * occ / 16.0;
        }
        void main() {
          vec4 c = texture2D( tSrc, vUv ); float a = c.a; vec3 col = a > 1e-4 ? c.rgb / a : vec3( 0.0 );
          if ( a > 0.01 && uAO > 0.0 ) col *= ssao( vUv );
          col = mix( col, col * uGrade, uGradeAmt );
          vec2 q = vUv - 0.5; col *= 1.0 - uVig * dot( q, q ) * 2.0;
          float n = hash( vUv * uRes + fract( uTime ) * 61.0 ) + hash( vUv * uRes * 1.37 + fract( uTime * 1.3 ) * 17.0 ) - 1.0;
          col *= 1.0 + n * uGrain * 1.6;
          gl_FragColor = vec4( max( col, 0.0 ), 1.0 );
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
          vec4 b = ( textureLod( tSrc, vUv, 3.0 ) + textureLod( tSrc, vUv, 4.5 ) + textureLod( tSrc, vUv, 6.0 ) ) / 3.0;
          vec3 bl = max( b.rgb - uThresh * b.a, 0.0 ) * uBloom; float blA = clamp( max( bl.r, max( bl.g, bl.b ) ), 0.0, 1.0 );
          gl_FragColor = vec4( gl_FragColor.rgb * a + bl, max( a, blA ) );
        }`,
      depthTest: false, depthWrite: false, blending: THREE.NoBlending, toneMapped: true
    });
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.mat); this.quad.frustumCulled = false;
    this.scene = new THREE.Scene(); this.scene.add(this.quad); this.cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  }
  render(scene, camera, now) {
    const r = this.r; r.getDrawingBufferSize(this.size);
    if (this.rt.width !== this.size.x || this.rt.height !== this.size.y) { this.rt.setSize(this.size.x, this.size.y); this.mat.uniforms.uRes.value.copy(this.size); }
    const U = this.mat.uniforms; U.uTime.value = now;
    U.uNear.value = camera.near; U.uFar.value = camera.far; U.uP11.value = camera.projectionMatrix.elements[5]; U.uAspect.value = this.size.x / Math.max(1, this.size.y);
    r.setRenderTarget(this.rt); r.setClearColor(0x000000, 0); r.clear(); r.render(scene, camera);
    r.setRenderTarget(null); r.render(this.scene, this.cam);
  }
  dispose() { this.rt.dispose(); if (this.rt.depthTexture) this.rt.depthTexture.dispose(); this.mat.dispose(); this.quad.geometry.dispose(); }
}
