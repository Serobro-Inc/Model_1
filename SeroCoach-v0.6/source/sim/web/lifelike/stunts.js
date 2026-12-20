// Stunts for the lifelike mentors: jumping around, back / front flips, cartwheels, flying, riding a bicycle, juggling, dancing.
//
// Every stunt is a full-body pose over time written on top of TalkingHead's own pose and blended in / out (no snaps), plus a
// root path (offset from the mentor's anchor, heading, bank) for the travelling ones. Poses are built procedurally from the
// avatar's own skeleton: armature-space rotations on TalkingHead's 'straight' pose, two-bone IK for the legs (feet stay
// planted in a crouch, feet on the pedals) and arms (hands on the handlebars, juggling scoops). When a Mixamo clip with the
// stunt's name is in deps/avatars/anims (jump.fbx, backflip.fbx, frontflip.fbx, cartwheel.fbx, fly.fbx, dance.fbx), its
// motion-captured body motion replaces the built-in pose; paths, props and blending stay the same.
//
// Armature space: +Z = the mentor's forward, +X = the mentor's left, +Y = up; the Hips bone is a direct child of the armature.
import * as THREE from 'three';

const AX = { X: new THREE.Vector3(1, 0, 0), Y: new THREE.Vector3(0, 1, 0), Z: new THREE.Vector3(0, 0, 1) };
const OWN = new Set(['Neck', 'Head']);              // left to TalkingHead (look-at, nods) unless a stunt sets them
const TAU = Math.PI * 2;
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const lerp = (a, b, k) => a + (b - a) * k;
const ease = x => x <= 0 ? 0 : x >= 1 ? 1 : x * x * x * (x * (x * 6 - 15) + 10);       // quintic smootherstep
const seg = (t, a, b) => ease((t - a) / (b - a));                                       // 0 -> 1 between t = a and t = b
const bump = (t, a, b) => (t <= a || t >= b) ? 0 : Math.sin(Math.PI * (t - a) / (b - a)); // 0 -> 1 -> 0
const wrapA = a => Math.atan2(Math.sin(a), Math.cos(a));
const _q = new THREE.Quaternion(), _q2 = new THREE.Quaternion(), _m = new THREE.Matrix4(), _m2 = new THREE.Matrix4();
const _v = new THREE.Vector3(), _v2 = new THREE.Vector3(), _v3 = new THREE.Vector3(), _v4 = new THREE.Vector3(), _s = new THREE.Vector3();

// ------------------------------------------------------------------ the pose rig (one per loaded body)
export class StuntRig {
  constructor(person) {
    const h = person.head, arm = this.arm = person.armature;
    this.bones = {}; this.base = {}; this.Q = {}; this.active = new Set(); this.chain = {};
    for (const [k, q] of Object.entries(h.poseStraight || {})) {
      const [n, p] = k.split('.'); if (p !== 'quaternion' || OWN.has(n)) continue;
      const b = arm.getObjectByName(n); if (b) { this.bones[n] = b; this.base[n] = q.clone(); }
    }
    this.hipsBone = this.bone('Hips'); this.hips = new THREE.Vector3(); this.hipsBase = new THREE.Vector3();
  }
  bone(n) { if (!(n in this.bones)) this.bones[n] = this.arm.getObjectByName(n) || null; return this.bones[n]; }
  path(n) {   // bone names from Hips down to n
    if (this.chain[n]) return this.chain[n];
    const out = []; let b = this.bone(n);
    while (b && b !== this.arm) { out.unshift(b.name); b = b.parent; }
    return (this.chain[n] = out);
  }
  q(n) { return this.active.has(n) ? this.Q[n] : this.bone(n).quaternion; }
  own(n) { if (!this.active.has(n)) { (this.Q[n] || (this.Q[n] = new THREE.Quaternion())).copy(this.bone(n).quaternion); this.active.add(n); } return this.Q[n]; }
  // back to the reference standing pose (the stunt is built on it every frame)
  reset(armsOnly) {   // armsOnly: just the arm chains (holding an object while TalkingHead keeps animating the rest of the body)
    this.active.clear(); this.armsOnly = !!armsOnly;
    for (const n in this.base) {
      if (armsOnly && !/^(Left|Right)(Shoulder|Arm|ForeArm|Hand)/.test(n)) continue;
      (this.Q[n] || (this.Q[n] = new THREE.Quaternion())).copy(armsOnly ? this.bone(n).quaternion : this.base[n]); this.active.add(n);
    }
    this.hips.copy(armsOnly && this.hipsBone ? this.hipsBone.position : this.hipsBase);
  }
  armQ(n, out) { out.identity(); for (const k of this.path(n)) out.multiply(this.q(k)); return out; }   // bone n in armature space
  pos(n, out, local) {   // world position of bone n (or of a point in its local frame) in armature space
    _m.identity();
    for (const k of this.path(n)) { const b = this.bone(k); _m2.compose(k === 'Hips' ? this.hips : b.position, this.q(k), b.scale); _m.multiply(_m2); }
    return (out || new THREE.Vector3()).copy(local || _v4.set(0, 0, 0)).applyMatrix4(_m);
  }
  // rotate bone n by an armature-space rotation (around its own pivot); children follow
  rotQ(n, qa) {
    const b = this.bone(n); if (!b) return;
    const Q = this.own(n), p = b.parent; if (p && p !== this.arm) this.armQ(p.name, _q2); else _q2.identity();
    const d = _q.copy(_q2).invert().multiply(qa).multiply(_q2); Q.premultiply(d);
  }
  rot(n, axis, ang) { if (Math.abs(ang) > 1e-5) this.rotQ(n, new THREE.Quaternion().setFromAxisAngle(axis, ang)); }
  // keep bone n at an armature-space orientation (feet flat on a pedal / the ground)
  hold(n, qArm) { const b = this.bone(n); if (!b) return; const Q = this.own(n); this.armQ(b.parent.name, _q2); Q.copy(_q2.invert().multiply(qArm)); }
  // two-bone IK: upper -> lower -> end reaches `target` (armature space); `hint` = bend axis when the limb is straight
  ik(upper, lower, end, target, hint) {
    const H = this.pos(upper, new THREE.Vector3()), K = this.pos(lower, new THREE.Vector3()), E = this.pos(end, new THREE.Vector3());
    const a = H.distanceTo(K), b = K.distanceTo(E), d = clamp(H.distanceTo(target), Math.abs(a - b) + 1e-3, a + b - 1e-3);
    const u = _v.subVectors(K, H), v = _v2.subVectors(E, K), n = _v3.crossVectors(u, v);
    if (n.lengthSq() < 1e-8) n.copy(hint); n.normalize();
    const bend = u.angleTo(v), want = Math.PI - Math.acos(clamp((a * a + b * b - d * d) / (2 * a * b), -1, 1));
    this.rot(lower, n, want - bend);
    const E2 = this.pos(end, new THREE.Vector3());
    const from = E2.sub(H).normalize(), to = new THREE.Vector3().subVectors(target, H).normalize();
    this.rotQ(upper, new THREE.Quaternion().setFromUnitVectors(from, to));
  }
  // final pose onto the skeleton, blended with what TalkingHead posed this frame
  apply(w) {
    for (const n of this.active) { const b = this.bone(n); if (b) { if (w >= 0.999) b.quaternion.copy(this.Q[n]); else b.quaternion.slerp(this.Q[n], w); } }
    if (this.hipsBone && !this.armsOnly) this.hipsBone.position.lerp(this.hips, w);
  }
  // a Mixamo clip at time t: its rotations; its root motion relative to the first frame, scaled to this body
  clip(c, t, w) {
    w = w == null ? 1 : w; if (w <= 0) return;
    for (const tr of c.rot) { if (!this.bone(tr.bone)) continue; const v = tr.i.evaluate(t); _q.set(v[0], v[1], v[2], v[3]).normalize(); this.own(tr.bone).slerp(_q, w); }
    if (c.hips) { const v = c.hips.i.evaluate(t), k = this.hipsBase.y / Math.max(0.3, c.hips0[1]);
      _v.set(this.hipsBase.x + (v[0] - c.hips0[0]) * k, this.hipsBase.y + (v[1] - c.hips0[1]) * k, this.hipsBase.z + (v[2] - c.hips0[2]) * k); this.hips.lerp(_v, w); }
  }
}

// Mixamo FBX -> {rot: [{bone, i}], hips, hips0, dur, flat}: tracks renamed (mixamorig prefix), cm -> m, interpolants kept
export function prepClip(fbx) {
  const a = fbx && fbx.animations && fbx.animations[0]; if (!a) return null;
  const out = { rot: [], hips: null, hips0: [0, 1, 0], dur: a.duration, name: a.name };
  for (const t of a.tracks) {
    const [bn, prop] = t.name.replace(/mixamorig\d*:?/g, '').split('.');
    if (/(End|_end|HeadTop)$/.test(bn)) continue;
    if (prop === 'quaternion') out.rot.push({ bone: bn, i: t.createInterpolant() });
    else if (prop === 'position' && bn === 'Hips') {
      for (let i = 0; i < t.values.length; i++) t.values[i] *= 0.01;
      out.hips = { i: t.createInterpolant() }; out.hips0 = [t.values[0], t.values[1], t.values[2]];
    }
  }
  // is the body already horizontal in the clip (a flying pose)? then the flight adds no pitch of its own
  const hq = out.rot.find(r => r.bone === 'Hips');
  if (hq) { const v = hq.i.evaluate(Math.min(a.duration * 0.5, 1)); const up = new THREE.Vector3(0, 1, 0).applyQuaternion(new THREE.Quaternion(v[0], v[1], v[2], v[3])); out.flat = Math.abs(up.y) < 0.5; }
  return out;
}

// ------------------------------------------------------------------ props
function mat(color, o) { return new THREE.MeshStandardMaterial(Object.assign({ color, roughness: 0.45, metalness: 0.3, transparent: true, opacity: 0 }, o || {})); }
function tube(a, b, r, m) {   // cylinder from a to b
  const d = new THREE.Vector3().subVectors(b, a), g = new THREE.CylinderGeometry(r, r, d.length(), 10);
  const o = new THREE.Mesh(g, m); o.position.copy(a).addScaledVector(d, 0.5); o.quaternion.setFromUnitVectors(AX.Y, d.normalize()); return o;
}
function wheel(R, m, mSpoke, mHub) {
  const g = new THREE.Group();
  const tyre = new THREE.Mesh(new THREE.TorusGeometry(R - 0.018, 0.018, 10, 48), m); tyre.rotation.y = Math.PI / 2; g.add(tyre);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(R - 0.04, 0.008, 6, 48), mHub); rim.rotation.y = Math.PI / 2; g.add(rim);
  const spokes = new THREE.Group();
  for (let i = 0; i < 16; i++) { const a = i / 16 * TAU, s = new THREE.Mesh(new THREE.CylinderGeometry(0.0018, 0.0018, R - 0.05, 4), mSpoke);
    s.position.set(0, Math.cos(a) * (R - 0.05) / 2, Math.sin(a) * (R - 0.05) / 2); s.rotation.x = a; spokes.add(s); }
  g.add(spokes);
  const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.022, 0.07, 12), mHub); hub.rotation.z = Math.PI / 2; g.add(hub);
  return g;
}
// a city bike sized for the rider: wheel axles on the ground plane of the armature, saddle under the hips
function buildBike(G, colour) {
  const g = new THREE.Group(); g.name = 'sero_prop_bike';
  const mFrame = mat(colour || '#C6A35C', { metalness: 0.55, roughness: 0.3 }), mTyre = mat('#1b1c1f', { metalness: 0, roughness: 0.9 }),
    mMetal = mat('#c9ccd2', { metalness: 0.9, roughness: 0.25 }), mDark = mat('#2a2c31', { metalness: 0.4, roughness: 0.5 });
  const mats = [mFrame, mTyre, mMetal, mDark];
  const R = G.R, rear = new THREE.Vector3(0, R, G.rearZ), front = new THREE.Vector3(0, R, G.frontZ), bb = new THREE.Vector3(0, G.bbY, G.bbZ);
  const seatTop = new THREE.Vector3(0, G.seatY - 0.05, G.seatZ), headTop = new THREE.Vector3(0, G.barY - 0.1, G.frontZ - 0.12), headBot = new THREE.Vector3(0, R + 0.2, G.frontZ - 0.05);
  const r = 0.017;
  [[bb, seatTop], [bb, headBot], [seatTop, headTop], [headBot, headTop]].forEach(([a, b]) => g.add(tube(a, b, r, mFrame)));
  for (const s of [-1, 1]) { const o = new THREE.Vector3(0.05 * s, 0, 0);
    g.add(tube(bb.clone().add(o), rear.clone().add(o), 0.011, mFrame)); g.add(tube(seatTop.clone().add(o.clone().multiplyScalar(0.6)), rear.clone().add(o), 0.01, mFrame));
    g.add(tube(headBot.clone().add(o.clone().multiplyScalar(0.7)), front.clone().add(o), 0.012, mMetal)); }
  g.add(tube(headTop, new THREE.Vector3(0, G.barY, G.barZ), 0.014, mMetal));   // stem
  const bar = tube(new THREE.Vector3(-G.barW, G.barY, G.barZ), new THREE.Vector3(G.barW, G.barY, G.barZ), 0.012, mMetal); g.add(bar);
  for (const s of [-1, 1]) g.add(tube(new THREE.Vector3(s * (G.barW - 0.09), G.barY, G.barZ), new THREE.Vector3(s * (G.barW + 0.01), G.barY, G.barZ), 0.018, mDark));
  const saddle = new THREE.Mesh(new THREE.SphereGeometry(1, 14, 8), mDark); saddle.scale.set(0.075, 0.03, 0.13); saddle.position.set(0, G.seatY - 0.02, G.seatZ - 0.02); g.add(saddle);
  g.add(tube(new THREE.Vector3(0, G.seatY - 0.05, G.seatZ), new THREE.Vector3(0, G.seatY - 0.02, G.seatZ), 0.012, mMetal));
  const wR = wheel(R, mTyre, mMetal, mMetal), wF = wheel(R, mTyre, mMetal, mMetal); wR.position.copy(rear); wF.position.copy(front); g.add(wR, wF);
  const crank = new THREE.Group(); crank.position.copy(bb); g.add(crank);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.09, 0.008, 6, 32), mMetal); ring.rotation.y = Math.PI / 2; ring.position.x = -0.06; crank.add(ring);
  const pedals = [];
  for (const s of [1, -1]) {   // +1 = the rider's left (its pedal starts down), -1 = the right (up)
    const y = s > 0 ? -G.crank : G.crank;
    crank.add(tube(new THREE.Vector3(s * 0.075, 0, 0), new THREE.Vector3(s * 0.075, y, 0), 0.01, mMetal));
    const pd = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.018, 0.06), mDark); pd.position.set(s * 0.12, y, 0); crank.add(pd); pedals.push(pd);
  }
  g.add(tube(rear.clone().add(new THREE.Vector3(-0.06, 0, 0)), bb.clone().add(new THREE.Vector3(-0.06, 0.06, 0)), 0.004, mDark));   // chain
  g.userData = { mats, wR, wF, crank };
  return g;
}
function buildBalls(colours, template) {
  const g = new THREE.Group(); g.name = 'sero_prop_balls'; const balls = [];
  if (template) {   // juggle anything: three copies of the object, shrunk to juggling size when it is big
    const s = new THREE.Box3().setFromObject(template).getSize(new THREE.Vector3()), k = Math.min(1, 0.2 / Math.max(s.x, s.y, s.z, 1e-3));
    for (let i = 0; i < 3; i++) { const b = new THREE.Group(), c = template.clone(true); c.scale.setScalar(k); b.add(c); g.add(b); balls.push(b); }
    g.userData = { balls, mats: [], keep: true }; return g;
  }
  colours.forEach(c => { const m = mat(c, { metalness: 0.05, roughness: 0.35 }); const b = new THREE.Mesh(new THREE.SphereGeometry(0.042, 20, 14), m); b.castShadow = true; g.add(b); balls.push(b); });
  g.userData = { balls, mats: balls.map(b => b.material) };
  return g;
}
const fadeProp = (g, k) => { if (!g) return; g.visible = k > 0.01; (g.userData.mats || []).forEach(m => { m.opacity = k; m.transparent = k < 0.999; m.depthWrite = k > 0.5; }); };

// ------------------------------------------------------------------ helpers shared by the stunts
function arms(P, s, fwd, out, elbow, twist) {   // side s: +1 = left, -1 = right; body frame (apply before the Hips rotation)
  const S = s > 0 ? 'Left' : 'Right';
  if (elbow) P.rot(S + 'ForeArm', AX.X, -elbow);
  if (twist) P.rot(S + 'ForeArm', AX.Y, twist * s);
  if (out) P.rot(S + 'Arm', AX.Z, out * s);
  if (fwd) P.rot(S + 'Arm', AX.X, -fwd);
}
function legs(P, s, fwd, out, knee) {
  const S = s > 0 ? 'Left' : 'Right';
  if (knee) P.rot(S + 'Leg', AX.X, knee);
  if (out) P.rot(S + 'UpLeg', AX.Z, out * s);
  if (fwd) P.rot(S + 'UpLeg', AX.X, -fwd);
}
function crouch(P, C, k, lean) {   // hips down by k (m), feet planted where they stood, knees forward
  P.hips.y -= k; P.hips.z -= k * 0.25;
  if (lean) { P.rot('Spine', AX.X, lean * 0.5); P.rot('Spine1', AX.X, lean * 0.3); }
  for (const s of ['Left', 'Right']) { P.ik(s + 'UpLeg', s + 'Leg', s + 'Foot', C.feet[s], AX.X); P.hold(s + 'Foot', C.footQ[s]); }
}
function look(P, up) { if (up) { P.rot('Neck', AX.X, -up * 0.5); P.rot('Head', AX.X, -up * 0.5); } }
// a hop: crouch, launch, airborne (tuck), land and absorb. tau in seconds from the hop start; returns {lift, air}
function hop(P, C, tau, H, o) {
  o = o || {}; const T = { c: 0.26, l: 0.34, a: 0.34 + (o.air || 0.46) }; T.e = T.a + 0.3;
  const air = clamp((tau - T.l) / (T.a - T.l), 0, 1), inAir = tau > T.l && tau < T.a;
  const k = 0.17 * bump(tau, -0.02, T.l + 0.02) + 0.15 * bump(tau, T.a - 0.02, T.e);
  if (!inAir) crouch(P, C, k, k * 2.2);
  else { const tk = Math.sin(Math.PI * air) * (o.tuck || 0.5); legs(P, 1, tk * 0.9, o.star ? 0.5 * Math.sin(Math.PI * air) : 0, tk * 1.4); legs(P, -1, tk * 0.9, o.star ? 0.5 * Math.sin(Math.PI * air) : 0, tk * 1.4); }
  // arms: back in the crouch, up through the launch, out / down on the landing
  const back = bump(tau, 0, T.l) * 0.7, up = seg(tau, T.c, T.l + 0.08) * (1 - seg(tau, T.a - 0.1, T.e));
  for (const s of [1, -1]) arms(P, s, (o.star ? 0.2 : 2.4) * up - back + 0.3 * bump(tau, T.a, T.e), (o.star ? 2.5 : 0.25) * up, 0.4 + 0.5 * bump(tau, T.a, T.e), 0);
  return { lift: inAir ? H * 4 * air * (1 - air) : 0, air: inAir ? air : tau >= T.a ? 1 : 0, end: T.e };
}

// ------------------------------------------------------------------ the stunts
// root(t, C) -> {x, y, z (world offset from the anchor), yaw (absolute; null = keep facing the user), roll, pitch}
// pose(t, P, C) -> the body (P = rig, already reset to the standing pose)
export const STUNTS = {
  // jumping around: hop left, hop back, a spinning hop, a star jump
  jump: {
    dur: 4.6, clip: 'jump', line: ['Watch this!', 'Hup! Hup!', 'Bouncy day!'],
    hops: [{ t: 0, x: 0.55, H: 0.32 }, { t: 1.05, x: -0.55, H: 0.32 }, { t: 2.1, x: 0, H: 0.5, spin: 1 }, { t: 3.3, x: 0, H: 0.42, star: 1 }],
    _at(t) { const hs = this.hops; let i = hs.length - 1; while (i > 0 && t < hs[i].t) i--; return [hs[i], hs[i - 1]]; },
    root(t, C) {
      let x = 0, yaw = 0, y = 0;
      for (const h of this.hops) { const tau = t - h.t, air = clamp((tau - 0.34) / 0.46, 0, 1); x += h.x * ease(air); yaw += (h.spin || 0) * TAU * ease(air);
        if (tau > 0.34 && tau < 0.8) y = h.H * 4 * air * (1 - air); }
      const w = C.side(x); return { x: w.x, z: w.z, y, yaw: C.yaw0 + yaw };
    },
    pose(t, P, C) { const [h] = this._at(t); hop(P, C, t - h.t, h.H, { star: h.star, tuck: h.spin ? 0.7 : 0.45 }); },
  },
  backflip: {
    dur: 2.3, clip: 'backflip', line: ['Backflip!', 'Hold my tea.'],
    root(t) { const a = clamp((t - 0.55) / 0.8, 0, 1); return { y: t > 0.55 && t < 1.35 ? 1.05 * 4 * a * (1 - a) : 0, z: 0, x: 0, yaw: null }; },
    pose(t, P, C) { flip(P, C, t, -1); },
  },
  frontflip: {
    dur: 2.3, clip: 'frontflip', line: ['Front flip!', 'Here goes!'],
    root(t) { const a = clamp((t - 0.55) / 0.8, 0, 1); return { y: t > 0.55 && t < 1.35 ? 1.05 * 4 * a * (1 - a) : 0, x: 0, z: 0, yaw: null }; },
    pose(t, P, C) { flip(P, C, t, 1); },
  },
  // two cartwheels: one to the mentor's right, one back
  cartwheel: {
    dur: 4.6, clip: 'cartwheel', line: ['Cartwheel!', 'Wheee!'],
    _w(t) { return t < 2.3 ? [t, 1] : [t - 2.1, -1]; },
    root(t, C) {
      const a = seg(t, 0.45, 1.6) - seg(t - 2.1, 0.45, 1.6), [tt] = this._w(t), w = C.side(-1.5 * a);
      return { x: w.x, z: w.z, y: 0.42 * Math.sin(Math.PI * clamp((tt - 0.45) / 1.15, 0, 1)), yaw: null };
    },
    pose(t, P, C) {
      const [tt, dir] = this._w(t), up = seg(tt, 0.05, 0.45) * (1 - seg(tt, 1.6, 2.3) * (dir < 0 ? 1 : 0)), a = seg(tt, 0.45, 1.6), sp = Math.sin(Math.PI * clamp((tt - 0.4) / 1.25, 0, 1));
      if (tt < 0.45 || tt > 1.6) crouch(P, C, 0.1 * bump(tt, 0.15, 0.5) + 0.12 * bump(tt, 1.5, 2.1), 0);
      for (const s of [1, -1]) { arms(P, s, 0, 2.75 * Math.max(up, t > 1.6 && t < 2.6 ? 1 : 0), 0.1, 0); if (tt >= 0.45 && tt <= 1.6) legs(P, s, 0, 0.55 * sp, 0.05); }
      P.rot('Hips', AX.Z, dir * TAU * a);
    },
  },
  // flying: crouch, launch, pitch forward into the superhero pose, a big banked loop, back above the spot, land
  fly: {
    dur: 11.5, clip: 'fly', line: ['Up, up and away!', 'Hold on, I\'m going for a spin!', 'Time to fly!'],
    _u(t) { return ease((t - 1.0) / 8.9); },
    _p(u, C, out) { const a = u * TAU; return C.world(-2.4 * Math.sin(a) - 1.2 * (1 - Math.cos(a)), -1.7 * (1 - Math.cos(a)), out); },
    root(t, C) {
      const H = 1.75 * seg(t, 0.7, 2.4) * (1 - seg(t, 9.0, 10.6)) + 0.07 * Math.sin(t * 2.2) * bump(t, 2, 9.5);
      const u = this._u(t), p = this._p(u, C, new THREE.Vector3()), q = this._p(Math.min(1, u + 0.004), C, new THREE.Vector3());
      const d = q.sub(p), sp = d.length();
      if (sp > 1e-4) C.head = Math.atan2(d.x, d.z);
      const k = clamp(sp / 0.02, 0, 1) * bump(t, 1.0, 10.1);
      const yaw = C.head != null ? C.lerpYaw(C.yaw0, C.head, k) : C.yaw0;
      const roll = -clamp(C.turnRate * 0.55, -0.6, 0.6) * k;
      return { x: p.x, z: p.z, y: H, yaw, roll };
    },
    pose(t, P, C) {
      const pitch = (C.clip && C.clip.flat ? 0 : 1.35) * seg(t, 1.2, 2.6) * (1 - seg(t, 8.9, 10.2));
      const cruise = seg(t, 1.0, 2.0) * (1 - seg(t, 9.2, 10.4));
      if (C.clip) P.clip(C.clip, t % C.clip.dur, cruise);
      else {
        // superhero pose: right fist forward over the head, left arm along the side, legs together, one knee bent a little
        arms(P, -1, 2.95 * cruise, 0.1 * cruise, 0.12, 0); arms(P, 1, -0.25 * cruise, 0.12, 0.2 * cruise, 0);
        legs(P, 1, -0.05 * cruise, 0, 0.35 * cruise); legs(P, -1, 0.02 * cruise, 0, 0.06 * cruise);
        look(P, 1.0 * cruise * (pitch / 1.35));
      }
      const k = 0.2 * bump(t, 0.0, 1.0) + 0.22 * bump(t, 10.1, 11.2);
      if (t < 1.0 || t > 10.1) { crouch(P, C, k, k * 2); for (const s of [1, -1]) arms(P, s, -0.6 * bump(t, 0, 0.9), 0.15, 0.3, 0); }
      if (pitch) P.rot('Hips', AX.X, pitch);
    },
  },
  // riding a bicycle: two banked laps of an oval beside the user, pedalling in step with the wheels
  bike: {
    dur: 13, line: ['Let\'s ride!', 'Two laps, watch me!', 'Pedal power!'],
    begin(C, P, run) {
      const L = C.legLen, R = 0.34, bbY = 0.29, reach = 0.8 * L, dz = 0.17;
      const G = { R, crank: 0.17, bbY, seatZ: C.hipJ.z, bbZ: C.hipJ.z + dz, rearZ: 0, frontZ: 0, barW: 0.27 };
      const joint = bbY + Math.sqrt(Math.max(0.1, reach * reach - dz * dz));   // hip joint height on the saddle
      G.hipsY = joint + (C.hipsBase.y - C.hipJ.y); G.hipsZ = G.seatZ + (C.hipsBase.z - C.hipJ.z); G.seatY = joint - 0.06;
      G.rearZ = G.bbZ - 0.43; G.frontZ = G.bbZ + 0.62;
      G.barY = C.shoulderY - 0.38; G.barZ = C.hipJ.z + 0.52;
      C.G = G; C.bike = buildBike(G, run.person.cast.top); run.person.armature.add(C.bike); run.addProp(C.bike);
    },
    _s(t) { return 2 * TAU * ease((t - 0.7) / 11.4); },
    _p(a, C, out) { return C.world(-2.0 * Math.sin(a) - 0.9 * (1 - Math.cos(a)), -1.15 * (1 - Math.cos(a)), out); },
    root(t, C) {
      const a = this._s(t), p = this._p(a, C, new THREE.Vector3()), q = this._p(a + 0.01, C, new THREE.Vector3()), d = q.sub(p);
      C.head = Math.atan2(d.x, d.z);
      const k = seg(t, 0.2, 1.4) * (1 - seg(t, 11.6, 12.6));
      C.dist = a * 1.6;   // ~ metres ridden (wheels / cranks)
      return { x: p.x, z: p.z, y: 0, yaw: C.lerpYaw(C.yaw0, C.head, k), roll: -clamp(C.turnRate * 0.35, -0.35, 0.35) * k };
    },
    pose(t, P, C) {
      const G = C.G, on = seg(t, 0.0, 0.8) * (1 - seg(t, 12.0, 12.9));
      fadeProp(C.bike, on);
      const ud = C.bike.userData, wa = (C.dist || 0) / G.R, ca = wa / 2.6;
      ud.wR.rotation.x = wa; ud.wF.rotation.x = wa; ud.crank.rotation.x = ca;
      // seated: hips on the saddle, back leaning forward, hands on the grips, feet on the pedals
      P.hips.y = lerp(P.hips.y, G.hipsY, on); P.hips.z = lerp(P.hips.z, G.hipsZ, on);
      P.rot('Spine', AX.X, 0.28 * on); P.rot('Spine1', AX.X, 0.18 * on); P.rot('Spine2', AX.X, 0.08 * on); look(P, 0.55 * on);
      for (const [S, s] of [['Left', 1], ['Right', -1]]) {
        const ph = ca + (s > 0 ? 0 : Math.PI), ped = new THREE.Vector3(s * 0.13, G.bbY - Math.cos(ph) * G.crank + 0.07, G.bbZ - Math.sin(ph) * G.crank - 0.05);
        const stand = C.feet[S], tgt = stand.clone().lerp(ped, on);
        P.ik(S + 'UpLeg', S + 'Leg', S + 'Foot', tgt, AX.X); P.hold(S + 'Foot', C.footQ[S]);
        if (on > 0.3) { const g = new THREE.Vector3(s * (G.barW - 0.05), G.barY + 0.02, G.barZ - 0.03); P.ik(S + 'Arm', S + 'ForeArm', S + 'Hand', g, AX.X.clone().negate()); }
      }
    },
  },
  // juggling three balls in a cascade: each hand scoops, throws from the inside, catches on the outside
  juggle: {
    dur: 9, line: ['Three balls, no problem.', 'Juggling time!', 'Keep your eyes on the balls!'],
    begin(C, P, run) {
      C.balls = buildBalls(['#E8463A', '#F2C230', '#3A8FE8'], C.jugTemplate); run.person.armature.add(C.balls); run.addProp(C.balls);
      C.jc = { L: new THREE.Vector3(0.17, C.elbowY + 0.12, C.hipJ.z + 0.42), R: new THREE.Vector3(-0.17, C.elbowY + 0.12, C.hipJ.z + 0.42) };
    },
    beat: 0.29, r: 0.075,
    _hand(side, tb, out) {   // hand target at time tb (in beats); side 'L' throws on even beats
      const ph = Math.PI * (tb - (side === 'L' ? 0 : 1)), s = side === 'L' ? 1 : -1, c = this._C.jc[side];
      const b = Math.PI - ph;   // throw at b = pi (inside), catch at b = 0 (outside), clockwise for the left hand
      return out.set(c.x + s * this.r * Math.cos(b), c.y + this.r * 0.8 * Math.sin(b), c.z);
    },
    root() { return { x: 0, y: 0, z: 0, yaw: null }; },
    pose(t, P, C) {
      this._C = C; const on = seg(t, 0, 0.6) * (1 - seg(t, 8.2, 8.9)), play = seg(t, 0.5, 1.0) * (1 - seg(t, 7.8, 8.3)), tb = Math.max(0, (t - 0.6) / this.beat);
      fadeProp(C.balls, on);
      look(P, 0.12 * on);
      const hand = {};
      for (const [S, s] of [['Left', 'L'], ['Right', 'R']]) {
        const rest = C.jc[s].clone(), h = this._hand(s, tb, new THREE.Vector3()), tgt = rest.lerp(h, play);
        hand[s] = tgt; const cur = P.pos(S + 'Hand', new THREE.Vector3()), want = cur.lerp(tgt, on);
        P.ik(S + 'Arm', S + 'ForeArm', S + 'Hand', want, AX.X.clone().negate());
        P.rot(S + 'Hand', P.limbAxis(S), (s === 'L' ? 1 : -1) * 1.2 * on);   // palm up
      }
      // the balls: in the air between hands for 2 beats (thrown from one hand's inside point to the other's outside point), 1 beat in a hand
      const balls = C.balls.userData.balls, palm = new THREE.Vector3(0, 0.05, 0.06);
      balls.forEach((b, j) => {
        if (play < 0.01) { b.position.copy(hand[j === 1 ? 'R' : 'L']).add(palm).addScaledVector(AX.X, j === 2 ? -0.05 : 0); return; }
        const k = j + 3 * Math.floor((tb - j) / 3), s = tb - k;
        if (tb < j) { b.position.copy(hand[j % 2 ? 'R' : 'L']).add(palm).addScaledVector(AX.X, j === 2 ? 0.05 : 0); return; }
        const from = k % 2 === 0 ? 'L' : 'R', to = from === 'L' ? 'R' : 'L';
        if (s < 2) { const f = s / 2, p0 = this._hand(from, k, new THREE.Vector3()).add(palm), p1 = this._hand(to, k + 2, new THREE.Vector3()).add(palm);
          b.position.copy(p0).lerp(p1, f).y += 0.62 * 4 * f * (1 - f); }
        else b.position.copy(hand[to]).add(palm);
      });
    },
  },
  // 120 bpm: step-touch side to side with a bounce on every beat; "raise the roof" pumps, then arms swinging in turn
  dance: {
    dur: 8, clip: 'dance', line: ['Dance break!', 'Feel the beat!'],
    root(t, C) { return { x: 0, y: 0, z: 0, yaw: C.yaw0 + 0.3 * Math.sin(t * Math.PI / 2) * seg(t, 0, 1) * (1 - seg(t, 7, 8)) }; },
    pose(t, P, C) {
      const on = seg(t, 0, 0.5) * (1 - seg(t, 7.3, 8)), b = t * 2, side = Math.sin(Math.PI * b / 2), hit = Math.abs(Math.sin(Math.PI * b));
      P.hips.x += 0.07 * side * on;
      crouch(P, C, (0.03 + 0.06 * hit) * on, 0.1 * on);
      P.rot('Spine1', AX.Z, -0.1 * side * on); P.rot('Spine', AX.Y, 0.18 * Math.sin(Math.PI * b / 4) * on);
      const roof = 1 - seg(t, 3.6, 4.2), swing = 1 - roof;
      for (const s of [1, -1]) {
        const pump = Math.abs(Math.sin(Math.PI * b)), alt = Math.sin(Math.PI * b + (s > 0 ? 0 : Math.PI));
        arms(P, s, (0.35 * roof + (0.7 + 0.8 * alt) * swing) * on, ((1.1 + 0.5 * pump) * roof + 0.25 * swing) * on, (1.7 * roof + 1.5 * swing) * on, 0);
      }
      look(P, 0.12 * Math.sin(2 * Math.PI * b) * on);
    },
  },
};
function flip(P, C, t, dir) {   // dir -1 = backflip (head goes back), +1 = front flip
  const air = clamp((t - 0.55) / 0.8, 0, 1), inAir = t > 0.55 && t < 1.35;
  const k = 0.25 * bump(t, -0.05, 0.6) + 0.22 * bump(t, 1.3, 2.1);
  if (!inAir) crouch(P, C, k, k * 2.2);
  const tuck = Math.sin(Math.PI * air) * (inAir ? 1 : 0);
  if (inAir) for (const s of [1, -1]) legs(P, s, 1.7 * tuck, 0.08, 2.0 * tuck);
  const back = bump(t, 0, 0.6) * 0.8, up = seg(t, 0.35, 0.6) * (1 - seg(t, 0.75, 1.0));
  for (const s of [1, -1]) arms(P, s, 2.6 * up - back + 1.1 * tuck + 0.5 * bump(t, 1.3, 2.0), 0.2, 0.5 + 1.2 * tuck, 0);
  if (inAir || t > 0.55) P.rot('Hips', AX.X, dir * TAU * ease(air));
}

// ------------------------------------------------------------------ one running stunt
export class StuntRun {
  constructor(person, name, def, opts) {
    this.person = person; this.name = name; this.def = def; this.t = 0; this.w = 0; this.props = []; this.done = false; this.opts = opts || {};
    const P = this.P = person.rig || (person.rig = new StuntRig(person));
    P.limbAxis = S => { const f = P.pos(S + 'ForeArm', new THREE.Vector3()), h = P.pos(S + 'Hand', new THREE.Vector3()); return h.sub(f).normalize(); };
    const C = this.C = { clip: (opts && opts.clip) || null, jugTemplate: (opts && opts.jugTemplate) || null };
    this.clipMode = !!(C.clip && def.clip && def.clip !== 'fly');
    this.dur = (opts && opts.dur) || (this.clipMode ? Math.max(1, C.clip.dur) : def.dur);
    // reference: TalkingHead's standing hips height, the straight pose's feet where the body stands now
    const arm = person.armature; arm.updateMatrixWorld(true);
    const realFeet = {}; for (const S of ['Left', 'Right']) realFeet[S] = arm.worldToLocal(P.bone(S + 'Foot').getWorldPosition(new THREE.Vector3()));
    P.hipsBase.copy(P.hipsBone.position); P.reset();
    const fk = {}; for (const S of ['Left', 'Right']) fk[S] = P.pos(S + 'Foot', new THREE.Vector3());
    P.hipsBase.y += Math.min(realFeet.Left.y, realFeet.Right.y) - Math.min(fk.Left.y, fk.Right.y); P.reset();
    C.feet = {}; C.footQ = {};
    for (const S of ['Left', 'Right']) { C.feet[S] = P.pos(S + 'Foot', new THREE.Vector3()); C.footQ[S] = P.armQ(S + 'Foot', new THREE.Quaternion()); }
    C.hipsBase = P.hipsBase.clone(); C.hipJ = P.pos('LeftUpLeg', new THREE.Vector3()); C.hipJ.x = 0;
    C.legLen = P.pos('LeftUpLeg', new THREE.Vector3()).distanceTo(P.pos('LeftLeg', new THREE.Vector3())) + P.pos('LeftLeg', new THREE.Vector3()).distanceTo(C.feet.Left);
    C.shoulderY = P.pos('LeftArm', new THREE.Vector3()).y; C.elbowY = P.pos('LeftForeArm', new THREE.Vector3()).y;
    C.yaw0 = person.yaw; C.turnRate = 0; C.head = null;
    const sy = Math.sin(C.yaw0), cy = Math.cos(C.yaw0);
    C.side = x => new THREE.Vector3(cy * x, 0, -sy * x);   // along the mentor's left (+) at the start
    C.world = (x, z, out) => (out || new THREE.Vector3()).set(x, 0, z);   // world-axis offsets from the anchor
    C.lerpYaw = (a, b, k) => a + wrapA(b - a) * k;
    this.root = { x: 0, y: 0, z: 0, yaw: null, roll: 0 };
    if (def.begin) def.begin(C, P, this);
    // juggling as an arm layer on top of another action ("juggle while riding a bike")
    this.jugLayer = !!(opts && opts.armLayer === 'juggle' && name !== 'juggle');
    if (this.jugLayer) STUNTS.juggle.begin(C, P, this);
    // an object in the hands: hand (follows the right hand), two (both hands in front), hug (against the chest), carryL (under the left arm)
    const H = opts && opts.hold;
    if (H && H.obj) {
      const s = new THREE.Box3().setFromObject(H.obj).getSize(new THREE.Vector3()); H.r = Math.max(s.x, s.z) / 2; H.h = s.y;
      H.obj.userData.keep = true; person.armature.add(H.obj); this.addProp(H.obj); this.hold = H;
    }
  }
  addProp(o) { o.traverse(x => { if (x.isMesh) { x.castShadow = true; x.userData.prop = true; } }); this.props.push(o); }
  // object + arm IK for the hold modes (armature space; runs after the action's own pose)
  holdPose(P, C) {
    const H = this.hold, o = H.obj, r = H.r, v = new THREE.Vector3(), inner = AX.X.clone().negate();
    const ikArm = (S, tgt) => P.ik(S + 'Arm', S + 'ForeArm', S + 'Hand', tgt, inner);
    if (H.mode === 'two' || H.mode === 'hug') {
      const c = H.mode === 'two' ? new THREE.Vector3(0, C.elbowY + 0.04, C.hipJ.z + 0.26 + r) : new THREE.Vector3(0, C.shoulderY - 0.2 - H.h * 0.15, C.hipJ.z + 0.1 + r * 0.95);
      ikArm('Left', c.clone().add(v.set(r * 0.92, -0.02, H.mode === 'hug' ? r * 0.3 : 0))); ikArm('Right', c.clone().add(v.set(-r * 0.92, -0.02, H.mode === 'hug' ? r * 0.3 : 0)));
      o.position.copy(c).y -= H.h / 2; o.quaternion.identity();
    } else if (H.mode === 'carryL') {
      const c = new THREE.Vector3(0.17 + r * 0.7, C.elbowY - 0.06, C.hipJ.z + 0.05);
      ikArm('Left', c.clone().add(v.set(0.02, -0.01, r * 0.75)));
      o.position.copy(c).y -= H.h / 2; o.quaternion.identity();
    } else {   // in the right hand: the object sits in the curled fingers, upright (just holding it: forearm raised, like a cup)
      if (this.def.armsOnly && !H.hang) arms(P, -1, 0.12, 0.08, 1.3, 0);
      const a = P.pos('RightHand', new THREE.Vector3()), m = P.pos('RightHandMiddle1', new THREE.Vector3()), c = a.lerp(m, 0.75);
      o.position.set(c.x, c.y - H.h * (H.hang ? 1 : 0.45), c.z); o.quaternion.identity();
    }
  }
  // advance + root path (before TalkingHead animates the body)
  step(dt) {
    this.t += dt; const t = this.t, d = this.dur;
    const fi = this.def.fadeIn || 0.3, fo = this.def.fadeOut || 0.45;
    this.w = this.stopping != null ? Math.min(this.w, 1 - clamp((t - this.stopping) / 0.5, 0, 1)) : clamp(t / fi, 0, 1) * clamp((d - t) / fo, 0, 1);
    this.w = ease(this.w);
    const prev = this.C.head;
    const r = this.def.root && !this.clipMode ? this.def.root(Math.min(t, d), this.C) : null; Object.assign(this.root, { x: 0, y: 0, z: 0, yaw: null, roll: 0 }, r || {});
    if (prev != null && this.C.head != null && dt > 0) this.C.turnRate = lerp(this.C.turnRate, wrapA(this.C.head - prev) / dt, 1 - Math.exp(-dt * 4));
    if (this.stopping != null) { const k = this.w; this.root.x *= k; this.root.y *= k; this.root.z *= k; this.root.roll *= k; }
    if (t >= d || (this.stopping != null && this.w <= 0.001)) this.done = true;
  }
  // body (after TalkingHead animated it)
  pose() {
    const P = this.P; P.reset(!!this.def.armsOnly); const t = Math.min(this.t, this.dur);
    try {
      if (this.clipMode) P.clip(this.C.clip, this.def.loop ? t % this.C.clip.dur : Math.min(t, this.C.clip.dur - 1e-3));
      else this.def.pose(t, P, this.C);
      if (this.jugLayer) STUNTS.juggle.pose(t, P, this.C);
      if (this.hold) this.holdPose(P, this.C);
    } catch (e) { console.warn('stunt', this.name, e); this.done = true; return; }
    P.apply(this.w);
  }
  stop() { if (this.stopping == null) this.stopping = this.t; }
  // loaded objects share geometry / materials with the object cache: removed, not disposed
  dispose() { this.props.forEach(o => { o.removeFromParent(); if (!o.userData.keep) o.traverse(x => { if (x.isMesh) { x.geometry.dispose(); x.material.dispose(); } }); }); this.props = []; }
}
// a clip from the motion library (motions.js) played through the same engine; loop = repeat until its duration is up
export function libraryDef(clip, loop) { return { dur: clip.dur, clip: 'lib', loop: !!loop, fadeIn: 0.35, fadeOut: 0.5 }; }
// just holding an object: only the arms are posed, TalkingHead keeps breathing / weight shifts / gestures for the rest
export const HOLD_DEF = { dur: 8, armsOnly: true, fadeIn: 0.4, fadeOut: 0.5, root: () => null, pose: () => {} };
// actions whose hands are busy (an object then goes under the left arm, a small one stays in the right hand)
export const HANDS_BUSY = new Set(['bike', 'fly', 'backflip', 'frontflip', 'cartwheel', 'juggle', 'pushups', 'plank', 'burpees', 'crawl', 'handstand', 'climb_ladder',
  'climb_wall', 'swim', 'row_boat', 'push_cart', 'pull_rope', 'situps']);
export const STUNT_NAMES = Object.keys(STUNTS);
export const STUNT_CLIPS = ['jump', 'backflip', 'frontflip', 'cartwheel', 'fly', 'dance', 'run'];
