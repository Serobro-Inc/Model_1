// Sero Coach - lifelike proportion sculpting (bind-pose bake). Used by ../lifelike.js.
// Stylised proportions are baked into the skinned meshes AND the skeleton's bind pose before TalkingHead takes over:
//   * per-bone affine scale about the bone head: l = along the bone, t / tx / tz = thickness (perpendicular), u = uniform
//     (uniform scale propagates down the hierarchy like a real bone scale, non-uniform scale stays local so children never shear)
//   * children are translated with their parent's scaled shape (longer upper arm -> forearm and hand move, wider chest -> shoulders move)
//   * soft spatial warps for faces (eye size, jaw, chin, lips) and figure (inflate / move with a smooth falloff)
//   * linear-blend of the per-bone affines with the vertex skin weights, so joints stay smooth; normals use the cofactor matrix,
//     morph-target deltas are transformed by the same local linear map (expressions scale with the face)
// Only bone translations and inverse bind matrices change: rotations stay, so every TalkingHead pose / gesture / Mixamo clip still works.
import * as THREE from 'three';

const V3 = THREE.Vector3, M4 = THREE.Matrix4;
// which child gives the bone axis (Mixamo names; twist / extra neck bones fall back to their base name)
const AXIS_CHILD = { Hips: 'Spine', Spine: 'Spine1', Spine1: 'Spine2', Spine2: 'Neck', Neck: 'Head', Neck1: 'Neck2', Neck2: 'Head',
  LeftShoulder: 'LeftArm', RightShoulder: 'RightArm', LeftArm: 'LeftForeArm', RightArm: 'RightForeArm', LeftForeArm: 'LeftHand', RightForeArm: 'RightHand',
  LeftForeArm1: 'LeftHand', RightForeArm1: 'RightHand', LeftForeArm2: 'LeftHand', RightForeArm2: 'RightHand',
  LeftHand: 'LeftHandMiddle1', RightHand: 'RightHandMiddle1', LeftUpLeg: 'LeftLeg', RightUpLeg: 'RightLeg', LeftLeg: 'LeftFoot', RightLeg: 'RightFoot',
  LeftFoot: 'LeftToeBase', RightFoot: 'RightToeBase' };
const TWIST = /^((Left|Right)ForeArm|Neck)\d$/;   // avatarsdk LeftForeArm1/2, Neck1/2 share the spec of their base bone

// '*Arm' -> LeftArm + RightArm
export function expandSym(spec) {
  const out = {};
  for (const [k, v] of Object.entries(spec || {})) { if (k[0] === '*') { out['Left' + k.slice(1)] = v; out['Right' + k.slice(1)] = v; } else out[k] = v; }
  return out;
}
const lerp1 = (v, k) => 1 + ((v == null ? 1 : v) - 1) * k;
// 3x3 row-major helpers
const I3 = () => [1, 0, 0, 0, 1, 0, 0, 0, 1];
function addOuter(A, a, s) { for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) A[r * 3 + c] += s * a[r] * a[c]; }
function linFor(sp, axis, k) {
  const L = I3(), a = [axis.x, axis.y, axis.z];
  const l = lerp1(sp.l, k), t = sp.t != null ? sp.t : 1, tx = lerp1(sp.tx != null ? sp.tx : t, k), tz = lerp1(sp.tz != null ? sp.tz : t, k);
  const uz = new V3(0, 0, 1).addScaledVector(axis, -axis.z);
  if (uz.lengthSq() < 0.05) uz.set(0, 1, 0).addScaledVector(axis, -axis.y);
  uz.normalize(); const ux = new V3().crossVectors(uz, axis).normalize();
  addOuter(L, a, l - 1); addOuter(L, [ux.x, ux.y, ux.z], tx - 1); addOuter(L, [uz.x, uz.y, uz.z], tz - 1);
  return L;
}
function cof(A, out) {   // cofactor matrix (= det * inverse transpose): normal transform without the division
  const [a, b, c, d, e, f, g, h, i] = A;
  out[0] = e * i - f * h; out[1] = f * g - d * i; out[2] = d * h - e * g;
  out[3] = c * h - b * i; out[4] = a * i - c * g; out[5] = b * g - a * h;
  out[6] = b * f - c * e; out[7] = c * d - a * f; out[8] = a * e - b * d;
  return out;
}

// ---- landmarks from the original bind-pose geometry (morph targets locate the mouth, jaw and lids on any ARKit avatar)
export function landmarks(root) {
  root.updateMatrixWorld(true);
  const meshes = []; root.traverse(o => { if (o.isSkinnedMesh && o.skeleton) meshes.push(o); });
  if (!meshes.length) return null;
  const sk = meshes[0].skeleton, bw = name => { const i = sk.bones.findIndex(b => b.name === name); return i < 0 ? null : new V3().setFromMatrixPosition(new M4().copy(sk.boneInverses[i]).invert()); };
  const eyeL = bw('LeftEye'), eyeR = bw('RightEye'); if (!eyeL || !eyeR) return null;
  const eyes = eyeL.clone().add(eyeR).multiplyScalar(0.5), hs = eyeL.distanceTo(eyeR) / 0.063;
  // the face mesh = the mesh with jawOpen and the most vertices
  let face = null; meshes.forEach(m => { const d = m.morphTargetDictionary; if (d && d.jawOpen != null && (!face || m.geometry.attributes.position.count > face.geometry.attributes.position.count)) face = m; });
  const L = { eyeL, eyeR, eyes, hs, bones: {} };
  for (const n of ['Hips', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head', 'LeftShoulder', 'RightShoulder', 'LeftArm', 'RightArm', 'LeftForeArm', 'RightForeArm', 'LeftHand', 'RightHand', 'LeftHandMiddle1', 'RightHandMiddle1', 'LeftUpLeg', 'RightUpLeg', 'LeftLeg', 'RightLeg', 'LeftFoot', 'RightFoot', 'LeftToeBase', 'RightToeBase', 'LeftBreast', 'RightBreast']) { const p = bw(n); if (p) L.bones[n] = p; }
  if (face) {
    const g = face.geometry, P = g.attributes.position, d = face.morphTargetDictionary, M = g.morphAttributes.position, v = new V3(), dv = new V3();
    const centroid = (names, filt) => {
      const k = names.map(n => d[n]).find(x => x != null); if (k == null) return null;
      let mx = 0; for (let i = 0; i < P.count; i++) { dv.fromBufferAttribute(M[k], i); mx = Math.max(mx, dv.lengthSq()); }
      const c = new V3(); let w = 0;
      for (let i = 0; i < P.count; i++) { dv.fromBufferAttribute(M[k], i); const q = dv.lengthSq() / (mx || 1); if (q < 0.25) continue; v.fromBufferAttribute(P, i).applyMatrix4(face.bindMatrix); if (filt && !filt(v)) continue; c.addScaledVector(v, q); w += q; }
      return w ? c.multiplyScalar(1 / w) : null;
    };
    L.mouth = centroid(['mouthPucker', 'viseme_U', 'mouthFunnel'], p => p.y < eyes.y - 0.03 * hs);
    L.chin = centroid(['jawOpen'], p => p.y < (L.mouth ? L.mouth.y : eyes.y - 0.07 * hs) - 0.012 * hs);
  }
  if (!L.mouth) L.mouth = eyes.clone().add(new V3(0, -0.068 * hs, 0.012 * hs));
  if (!L.chin) L.chin = eyes.clone().add(new V3(0, -0.11 * hs, 0.0));
  L.face = face; L.root = root;
  return L;
}

// front surface z of the body at (x, y): the furthest-forward vertex near that point (for chest props / figure warps)
export function frontZ(root, x, y, r) {
  let best = -1e9; r = r || 0.03;
  root.traverse(o => {
    if (!o.isSkinnedMesh) return; const P = o.geometry.attributes.position, v = new V3();
    for (let i = 0; i < P.count; i++) { v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix); if (Math.abs(v.x - x) < r && Math.abs(v.y - y) < r && v.z > best) best = v.z; }
  });
  return best;
}
// horizontal half extents (x, z) and centre of everything weighted to the given bones around height y (head slices for hats / bands)
export function slice(root, boneNames, y, dy, minW, skip) {
  const out = { x0: 1e9, x1: -1e9, z0: 1e9, z1: -1e9, n: 0 };
  root.traverse(o => {
    if (!o.isSkinnedMesh || (skip && skip.test(((o.material && o.material.name) || '') + ' ' + o.name))) return; const sk = o.skeleton, ids = new Set(boneNames.map(n => sk.bones.findIndex(b => b.name === n)).filter(i => i >= 0));
    const P = o.geometry.attributes.position, SI = o.geometry.attributes.skinIndex, SW = o.geometry.attributes.skinWeight, v = new V3();
    for (let i = 0; i < P.count; i++) {
      let w = 0; for (let c = 0; c < 4; c++) if (ids.has(SI.getComponent(i, c))) w += SW.getComponent(i, c);
      if (w < (minW || 0.5)) continue;
      v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix); if (Math.abs(v.y - y) > dy) continue;
      out.x0 = Math.min(out.x0, v.x); out.x1 = Math.max(out.x1, v.x); out.z0 = Math.min(out.z0, v.z); out.z1 = Math.max(out.z1, v.z); out.n++;
    }
  });
  return out.n ? { cx: (out.x0 + out.x1) / 2, cz: (out.z0 + out.z1) / 2, rx: (out.x1 - out.x0) / 2, rz: (out.z1 - out.z0) / 2, n: out.n } : null;
}
// radius of the limb around a point on a bone axis (wristbands)
export function limbRadius(root, boneName, at, axis, dl) {
  let r = 0, n = 0;
  root.traverse(o => {
    if (!o.isSkinnedMesh) return; const sk = o.skeleton, id = sk.bones.findIndex(b => b.name === boneName); if (id < 0) return;
    const P = o.geometry.attributes.position, SI = o.geometry.attributes.skinIndex, SW = o.geometry.attributes.skinWeight, v = new V3();
    for (let i = 0; i < P.count; i++) {
      let w = 0; for (let c = 0; c < 4; c++) if (SI.getComponent(i, c) === id) w += SW.getComponent(i, c);
      if (w < 0.3) continue;
      v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix).sub(at); const along = v.dot(axis); if (Math.abs(along) > dl) continue;
      r = Math.max(r, v.addScaledVector(axis, -along).length()); n++;
    }
  });
  return n ? r : 0;
}

// ---- the bake. spec = { bones: {Name|*Name: {l,t,tx,tz,u}}, warps: [{c:Vector3, r:number|[rx,ry,rz], s:number|[sx,sy,sz], d:[dx,dy,dz]}] }, k = strength 0..1
export function sculpt(root, spec, k) {
  if (!spec || !(k > 0)) return null;
  root.updateMatrixWorld(true);
  const meshes = []; root.traverse(o => { if (o.isSkinnedMesh && o.skeleton) meshes.push(o); });
  if (!meshes.length) return null;
  const sk = meshes[0].skeleton, bones = sk.bones, B = bones.length, bspec = expandSym(spec.bones);
  meshes.forEach(m => m.skeleton.pose()); root.updateMatrixWorld(true);   // rest = bind pose (offsets below are added to it)
  const bind = bones.map((b, i) => new M4().copy(sk.boneInverses[i]).invert());
  const P0 = bind.map(m => new V3().setFromMatrixPosition(m));
  const idx = new Map(bones.map((b, i) => [b, i])), byName = new Map(bones.map((b, i) => [b.name, i]));
  const parentOf = i => { let p = bones[i].parent; while (p && !idx.has(p)) p = p.isBone ? p.parent : null; return p ? idx.get(p) : -1; };
  const par = bones.map((b, i) => parentOf(i)), depth = bones.map((b, i) => { let d = 0, p = par[i]; while (p >= 0) { d++; p = par[p]; } return d; });
  const order = bones.map((b, i) => i).sort((a, b) => depth[a] - depth[b]);
  const specOf = n => bspec[n] || (TWIST.test(n) ? bspec[n.replace(/\d$/, '')] : null) || null;
  const axisOf = i => {
    const n = bones[i].name, cn = AXIS_CHILD[n], ci = cn != null ? byName.get(cn) : bones.findIndex((b, j) => par[j] === i);
    if (ci != null && ci >= 0 && P0[ci].distanceToSquared(P0[i]) > 1e-8) return P0[ci].clone().sub(P0[i]).normalize();
    return null;
  };
  const U = new Array(B).fill(1), L = new Array(B), O = new Array(B), AX = new Array(B);
  let touched = 0;
  for (const i of order) {
    const sp = specOf(bones[i].name), p = par[i];
    AX[i] = axisOf(i) || (p >= 0 ? AX[p] : new V3(0, 1, 0));
    U[i] = (p >= 0 ? U[p] : 1) * (sp && sp.u != null ? lerp1(sp.u, k) : 1);
    const Ln = sp && sp.u == null ? linFor(sp, AX[i], k) : I3();
    L[i] = Ln.map(x => x * U[i]); if (sp) touched++;
    if (p < 0) O[i] = new V3();
    else { const d = P0[i].clone().sub(P0[p]), A = L[p]; O[i] = new V3(A[0] * d.x + A[1] * d.y + A[2] * d.z, A[3] * d.x + A[4] * d.y + A[5] * d.z, A[6] * d.x + A[7] * d.y + A[8] * d.z).add(P0[p]).add(O[p]).sub(P0[i]); }
  }
  // bone filters: w.tree = names whose whole subtree counts, w.bones = exact names; vertex weight on that set scales the warp
  const subtree = n => { const i0 = byName.get(n), out = new Set(); if (i0 == null) return out; out.add(i0); let grew = true; while (grew) { grew = false; for (let j = 0; j < B; j++) if (!out.has(j) && out.has(par[j])) { out.add(j); grew = true; } } return out; };
  const warps = (spec.warps || []).filter(w => w && w.c).map(w => {
    const r = Array.isArray(w.r) ? w.r : [w.r, w.r, w.r], s = w.s == null ? [1, 1, 1] : Array.isArray(w.s) ? w.s : [w.s, w.s, w.s], d = w.d || [0, 0, 0];
    let set = null; if (w.tree || w.bones) { set = new Set(); (w.tree || []).forEach(n => subtree(n).forEach(j => set.add(j))); (w.bones || []).forEach(n => { const j = byName.get(n); if (j != null) set.add(j); }); }
    const kk = w.k == null ? k : w.k;
    // muscle bulge along a bone: ax = unit axis, ra = half length along it, amt = radial growth, dir = bias direction (front = biceps ...)
    if (w.ax) return { c: w.c, ax: w.ax, ra: w.ra, rr: w.rr || 1, amt: (w.amt || 0) * kk, dir: w.dir || null, bias: w.bias == null ? 0.75 : w.bias, set, r: [1, 1, 1], s: [1, 1, 1], d: [0, 0, 0], core: 0 };
    return { c: w.c, r, s: s.map(x => lerp1(x, kk)), d: d.map(x => x * kk), core: w.core || 0, set };
  });
  const skipRx = spec.warpSkip || /teeth|tongue/i, eyeRx = spec.eyeMeshes || null, eyeS = spec.eyeScale ? lerp1(spec.eyeScale, spec.eyeK == null ? k : spec.eyeK) : 1, eyeC = spec.eyeCentres || [];
  // pass 1: transformed positions (+ min y so the feet stay on the floor)
  const work = [], seen = new Set(); let minOld = 1e9, minNew = 1e9;
  const v = new V3(), w3 = new V3(), q = [0, 0, 0];
  for (const m of meshes) {
    const g = m.geometry; if (seen.has(g)) continue; seen.add(g);
    const P = g.attributes.position, SI = g.attributes.skinIndex, SW = g.attributes.skinWeight, n = P.count;
    const gi = m.skeleton.bones.map(b => idx.has(b) ? idx.get(b) : 0);   // this mesh's joint order -> global bone index
    const out = new Float32Array(n * 3), lin = new Float32Array(n * 9), sc = new Float32Array(n);
    const mname = (m.material && m.material.name) || m.name || '', skipW = skipRx.test(mname), isEye = !!(eyeRx && eyeRx.test(mname) && eyeC.length && eyeS !== 1);
    for (let i = 0; i < n; i++) {
      v.fromBufferAttribute(P, i).applyMatrix4(m.bindMatrix); minOld = Math.min(minOld, v.y);
      let ws = 1;
      if (isEye) {   // eyeballs: rigid uniform scale about the nearer eye centre (stays a sphere inside the scaled lids)
        const c = eyeC.length > 1 && v.distanceToSquared(eyeC[1]) < v.distanceToSquared(eyeC[0]) ? eyeC[1] : eyeC[0];
        v.sub(c).multiplyScalar(eyeS).add(c); ws = eyeS;
      }
      for (const W of (skipW || isEye ? [] : warps)) {   // soft warps in the original bind space
        if (W.ax) {
          const rx = v.x - W.c.x, ry = v.y - W.c.y, rz = v.z - W.c.z, al = rx * W.ax.x + ry * W.ax.y + rz * W.ax.z, ta = al / W.ra; if (ta * ta >= 1) continue;
          const px = rx - al * W.ax.x, py = ry - al * W.ax.y, pz = rz - al * W.ax.z, pl = Math.hypot(px, py, pz); if (pl > W.rr || pl < 1e-6) continue;
          let f = (1 - ta * ta) * (1 - ta * ta);
          if (W.dir) { const dd = (px * W.dir.x + py * W.dir.y + pz * W.dir.z) / pl; f *= (1 - W.bias) + W.bias * Math.pow(Math.max(0, dd), 1.3); }
          if (W.set) { let bw = 0; for (let c = 0; c < 4; c++) if (W.set.has(gi[SI.getComponent(i, c)])) bw += SW.getComponent(i, c); f *= bw; }
          if (f <= 0) continue; const g = W.amt * f; v.x += px * g; v.y += py * g; v.z += pz * g; ws *= 1 + g * 0.5; continue;
        }
        q[0] = (v.x - W.c.x) / W.r[0]; q[1] = (v.y - W.c.y) / W.r[1]; q[2] = (v.z - W.c.z) / W.r[2];
        const qq = q[0] * q[0] + q[1] * q[1] + q[2] * q[2]; if (qq >= 1) continue;
        let f; if (W.core > 0) { const t = Math.min(1, Math.max(0, (Math.sqrt(qq) - W.core) / (1 - W.core))); f = 1 - t * t * (3 - 2 * t); } else f = (1 - qq) * (1 - qq);
        if (W.set) { let bw = 0; for (let c = 0; c < 4; c++) if (W.set.has(gi[SI.getComponent(i, c)])) bw += SW.getComponent(i, c); f *= bw; if (f <= 0) continue; }
        v.x += ((W.s[0] - 1) * (v.x - W.c.x) + W.d[0]) * f; v.y += ((W.s[1] - 1) * (v.y - W.c.y) + W.d[1]) * f; v.z += ((W.s[2] - 1) * (v.z - W.c.z) + W.d[2]) * f;
        ws *= 1 + ((W.s[0] + W.s[1] + W.s[2]) / 3 - 1) * f;
      }
      w3.set(0, 0, 0); const A = lin.subarray(i * 9, i * 9 + 9); let wt = 0;
      for (let c = 0; c < 4; c++) {
        const wi = SW.getComponent(i, c); if (!wi) continue; const b = gi[SI.getComponent(i, c)], Lb = L[b], pb = P0[b], ob = O[b];
        const dx = v.x - pb.x, dy = v.y - pb.y, dz = v.z - pb.z;
        w3.x += wi * (pb.x + ob.x + Lb[0] * dx + Lb[1] * dy + Lb[2] * dz); w3.y += wi * (pb.y + ob.y + Lb[3] * dx + Lb[4] * dy + Lb[5] * dz); w3.z += wi * (pb.z + ob.z + Lb[6] * dx + Lb[7] * dy + Lb[8] * dz);
        for (let e = 0; e < 9; e++) A[e] += wi * Lb[e]; wt += wi;
      }
      if (wt > 0) { w3.multiplyScalar(1 / wt); for (let e = 0; e < 9; e++) A[e] /= wt; } else { w3.copy(v); A.set([1, 0, 0, 0, 1, 0, 0, 0, 1]); }
      out[i * 3] = w3.x; out[i * 3 + 1] = w3.y; out[i * 3 + 2] = w3.z; sc[i] = ws; minNew = Math.min(minNew, w3.y);
    }
    work.push({ m, g, out, lin, sc });
  }
  const lift = isFinite(minOld) && isFinite(minNew) ? minOld - minNew : 0;
  for (let i = 0; i < B; i++) O[i].y += lift;
  // pass 2: write positions, normals and morph deltas back
  const C = new Array(9), inv = new M4();
  for (const { m, g, out, lin, sc } of work) {
    inv.copy(m.bindMatrix).invert();
    const P = g.attributes.position, N = g.attributes.normal, n = P.count;
    for (let i = 0; i < n; i++) { v.set(out[i * 3], out[i * 3 + 1] + lift, out[i * 3 + 2]).applyMatrix4(inv); P.setXYZ(i, v.x, v.y, v.z); }
    P.needsUpdate = true;
    const tr = (attr, i, normal) => {
      const A = lin.subarray(i * 9, i * 9 + 9), M = normal ? cof(A, C) : A, x = attr.getX(i), y = attr.getY(i), z = attr.getZ(i);
      let nx = M[0] * x + M[1] * y + M[2] * z, ny = M[3] * x + M[4] * y + M[5] * z, nz = M[6] * x + M[7] * y + M[8] * z;
      if (normal === 1) { const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l; } else if (!normal) { nx *= sc[i]; ny *= sc[i]; nz *= sc[i]; }
      attr.setXYZ(i, nx, ny, nz);
    };
    if (N) { for (let i = 0; i < n; i++) tr(N, i, 1); N.needsUpdate = true; }
    const MP = g.morphAttributes.position || [], MN = g.morphAttributes.normal || [];
    MP.forEach(a => { for (let i = 0; i < n; i++) tr(a, i, 0); a.needsUpdate = true; });
    MN.forEach(a => { for (let i = 0; i < n; i++) tr(a, i, 2); a.needsUpdate = true; });
    g.computeBoundingBox(); g.computeBoundingSphere();
  }
  meshes.forEach(m => { m.boundingBox = null; m.boundingSphere = null; });
  // skeleton: move the bone rest translations and the inverse bind matrices by the same offsets (rotations unchanged)
  const tmp = new M4(), d3 = new V3(), pinv = new M4();
  for (const i of order) {
    const b = bones[i], p = par[i];
    d3.copy(O[i]); if (p >= 0) d3.sub(O[p]);
    if (d3.lengthSq() > 0) {
      const parent = b.parent; pinv.copy(parent ? parent.matrixWorld : tmp.identity()).invert();
      const e = pinv.elements; b.position.x += e[0] * d3.x + e[4] * d3.y + e[8] * d3.z; b.position.y += e[1] * d3.x + e[5] * d3.y + e[9] * d3.z; b.position.z += e[2] * d3.x + e[6] * d3.y + e[10] * d3.z;
    }
    sk.boneInverses[i].copy(tmp.makeTranslation(O[i].x, O[i].y, O[i].z).multiply(bind[i]).invert());
  }
  // every other skeleton object of the same rig (GLTFLoader makes one per mesh) gets the same inverse binds
  const done = new Set([sk]);
  meshes.forEach(m => { const s2 = m.skeleton; if (done.has(s2)) return; done.add(s2); s2.bones.forEach((b, j) => { if (idx.has(b)) s2.boneInverses[j].copy(sk.boneInverses[idx.get(b)]); }); });
  root.updateMatrixWorld(true);
  return { bones: touched, warps: warps.length, lift, U: Object.fromEntries(bones.map((b, i) => [b.name, U[i]]).filter(x => Math.abs(x[1] - 1) > 1e-4)),
    L: Object.fromEntries(bones.map((b, i) => [b.name, L[i]]).filter(x => x[1].some((e, j) => Math.abs(e - (j % 4 === 0 ? 1 : 0)) > 1e-4)).map(([n, A]) => [n, [A[0], A[4], A[8]].map(x => +x.toFixed(3))])) };
}

// per-vertex face masks from the morph targets: x = lips (pucker), y = cheeks, z = upper lids (blink), w = 1 - eye socket (AO)
export function faceMasks(root, LM) {
  if (!LM) return 0; let n = 0;
  root.traverse(o => {
    if (!o.isSkinnedMesh || !o.morphTargetDictionary) return;
    const d = o.morphTargetDictionary, g = o.geometry, P = g.attributes.position, M = g.morphAttributes.position; if (!M || d.jawOpen == null) return;
    const mag = names => { const k = names.map(x => d[x]).find(x => x != null); if (k == null) return null; const a = new Float32Array(P.count); let mx = 0; const dv = new V3(); for (let i = 0; i < P.count; i++) { dv.fromBufferAttribute(M[k], i); a[i] = dv.length(); mx = Math.max(mx, a[i]); } if (mx) for (let i = 0; i < P.count; i++) a[i] /= mx; return a; };
    const lip = mag(['mouthPucker', 'viseme_U']), bl = mag(['eyeBlinkLeft']), br = mag(['eyeBlinkRight']);
    const hs = LM.hs, out = new Float32Array(P.count * 4), v = new V3(), sm = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
    const cheeks = [LM.eyeL, LM.eyeR].map(e => new V3(e.x + Math.sign(e.x - LM.eyes.x) * 0.012 * hs, e.y - 0.038 * hs, e.z));
    for (let i = 0; i < P.count; i++) {
      v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix);
      const nearMouth = Math.abs(v.y - LM.mouth.y) < 0.022 * hs && Math.abs(v.x - LM.mouth.x) < 0.032 * hs && v.z > LM.mouth.z - 0.02 * hs;
      const L = lip && nearMouth ? sm(0.42, 0.8, lip[i]) : 0;
      let ch = 0; for (const c of cheeks) { const dx = (v.x - c.x) / (0.026 * hs), dy = (v.y - c.y) / (0.02 * hs); if (v.z > c.z - 0.01 * hs) ch = Math.max(ch, Math.max(0, 1 - dx * dx - dy * dy)); }
      const lid = Math.max(bl ? bl[i] : 0, br ? br[i] : 0), aboveEye = v.y > LM.eyes.y - 0.004 * hs;
      let so = 0; for (const e of [LM.eyeL, LM.eyeR]) { const dx = (v.x - e.x) / (0.024 * hs), dy = (v.y - e.y) / (0.017 * hs); so = Math.max(so, Math.max(0, 1 - dx * dx - dy * dy)); }
      out[i * 4] = L; out[i * 4 + 1] = ch; out[i * 4 + 2] = aboveEye ? sm(0.25, 0.75, lid) : 0; out[i * 4 + 3] = 1 - so;   // w = 1 - socket: 1 (the GL default) = no AO
    }
    g.setAttribute('seroMk', new THREE.BufferAttribute(out, 4)); n++;
  });
  return n;
}

// eyeball morph calibration: radians of eye rotation per unit weight of eyeLook{Out,In,Up,Down}{Left,Right}
export function eyeCalibration(root, LM) {
  const res = {}; if (!LM) return res;
  for (const side of ['Left', 'Right']) {
    const e = side === 'Left' ? LM.eyeL : LM.eyeR, R = 0.021 * LM.hs;
    for (const dir of ['Out', 'In', 'Up', 'Down']) {
      const name = 'eyeLook' + dir + side; let best = 0, rv = 0.012 * LM.hs;
      root.traverse(o => {
        if (!o.isSkinnedMesh || !o.morphTargetDictionary || o.morphTargetDictionary[name] == null) return;
        const g = o.geometry, P = g.attributes.position, M = g.morphAttributes.position[o.morphTargetDictionary[name]], v = new V3(), dv = new V3();
        for (let i = 0; i < P.count; i++) {
          v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix); const r = v.distanceTo(e); if (r > R || r < 0.004 * LM.hs) continue;
          dv.fromBufferAttribute(M, i); const dd = dv.length(); if (dd > best) { best = dd; rv = r; }
        }
      });
      res[name] = best > 1e-5 ? 2 * Math.asin(Math.min(1, best / (2 * rv))) : 0;
    }
  }
  return res;
}

// stature / head height (chin -> skull top, hair and props excluded) from the baked bind pose: adults ~7-8, children 4-6
export function headRatio(root, LM) {
  if (!LM || !LM.chin) return null; let top = -1e9, low = 1e9; const v = new V3();
  root.traverse(o => {
    if (!o.isSkinnedMesh || /hair|ponytail|lash|brow|sero_prop/i.test(((o.material && o.material.name) || '') + ' ' + o.name)) return;
    const sk = o.skeleton, hi = sk.bones.findIndex(b => b.name === 'Head'), P = o.geometry.attributes.position, SI = o.geometry.attributes.skinIndex, SW = o.geometry.attributes.skinWeight;
    for (let i = 0; i < P.count; i++) {
      v.fromBufferAttribute(P, i).applyMatrix4(o.bindMatrix); low = Math.min(low, v.y);
      let w = 0; for (let c = 0; c < 4; c++) if (SI.getComponent(i, c) === hi) w += SW.getComponent(i, c);
      if (w > 0.6 && Math.abs(v.x - LM.eyes.x) < 0.09 * LM.hs) top = Math.max(top, v.y);
    }
  });
  if (top < -1e8) return null; const head = top - LM.chin.y + 0.012 * LM.hs, stature = top - low;
  return { ratio: +(stature / head).toFixed(2), head: +head.toFixed(3), stature: +stature.toFixed(3) };
}
