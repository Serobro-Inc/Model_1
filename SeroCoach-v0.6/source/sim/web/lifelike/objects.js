// 3D everyday objects for the mentors to hold (tools/obj3d/make_objects.py: generated picture -> TripoSR 3D mesh), stored in
// deps/avatars/objects/<id>.glb + catalog.json (real size in metres, grip: one / two / hug). Anything not in the catalogue gets a
// stand-in parcel (and the server can be asked to generate it for next time), so a request never fails.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const BASE = './deps/avatars/objects/';
let catP = null, catT = 0; const meshes = {};

// re-read every 30 s: objects the server generated on request appear without a reload
export function objectCatalog() {
  if (!catP || performance.now() - catT > 30000) { catT = performance.now(); catP = fetch(BASE + 'catalog.json', { cache: 'no-cache' }).then(r => r.ok ? r.json() : {}).catch(() => ({})); }
  return catP;
}

// words for the catalogue objects (plurals handled by the matcher)
export const OBJECT_WORDS = {
  watermelon: ['watermelon', 'melon'], apple: ['apple'], banana: ['banana'], cup: ['cup', 'coffee', 'mug', 'tea'], water_bottle: ['water bottle', 'bottle'],
  smartphone: ['phone', 'smartphone', 'mobile'], book: ['book', 'novel'], umbrella: ['umbrella'], basketball: ['basketball'], football: ['football', 'soccer ball', 'ball'],
  tennis_racket: ['tennis racket', 'racket', 'racquet'], guitar: ['guitar'], backpack: ['backpack', 'rucksack'], shopping_bag: ['shopping bag', 'bag', 'groceries'],
  flowers: ['flowers', 'bouquet', 'flower'], pizza_box: ['pizza'], dumbbell: ['dumbbell', 'weight'], yoga_mat: ['yoga mat', 'mat'], laptop: ['laptop', 'computer'],
  teddy_bear: ['teddy bear', 'teddy', 'stuffed animal', 'bear'],
};

// objects named in a request: [{id, word}] for catalogue objects, plus {unknown: 'chainsaw'} for things held but not known
export async function findObjects(text) {
  const cat = await objectCatalog(), t = ' ' + String(text || '').toLowerCase().replace(/[^a-z\s-]/g, ' ').replace(/\s+/g, ' ') + ' ', out = [];
  let rest = t;
  const entries = Object.entries(OBJECT_WORDS).flatMap(([id, ws]) => ws.map(w => [id, w])).sort((a, b) => b[1].length - a[1].length);
  for (const [id, w] of entries) {
    const re = new RegExp('\\b' + w + '(s|es)?\\b');
    if (re.test(rest) && cat[id] && !out.find(o => o.id === id)) { out.push({ id, word: w, info: cat[id] }); rest = rest.replace(re, ' '); }
  }
  if (!out.length) {   // "holding a chainsaw", "with an octopus", "carrying a ladder"
    const m = /\b(?:hold(?:ing)?|carry(?:ing)?|with|grab(?:bing)?|juggl(?:e|ing)|throw(?:ing)?)\s+(?:a|an|the|some|my|your|two|three|four)?\s*([a-z]+(?:\s[a-z]+)?)/.exec(rest);
    if (m && !/^(me|you|it|them|style|joy|both|one|hands?|care|friends?|while|and|then|as|when|riding|ride|walking|running|on|in|at|to|for)\b/.test(m[1]))
      out.push({ unknown: m[1].trim().replace(/\s+(while|and|on|in|then)$/, '') });
  }
  return out;
}

const loader = new GLTFLoader();
// a fresh copy of the object's mesh (materials shared); real-world size is baked into the file
export function loadObject(id) {
  if (!meshes[id]) meshes[id] = loader.loadAsync(BASE + id + '.glb').then(g => {
    g.scene.traverse(o => { if (o.isMesh) { o.castShadow = true; o.material.vertexColors = !!o.geometry.attributes.color; o.material.roughness = 0.6; o.material.metalness = 0; } });
    return g.scene;
  });
  return meshes[id].then(s => { const c = s.clone(true); c.name = 'sero_prop_obj_' + id; return c; });
}

// stand-in for an unknown object: a wrapped parcel with a ribbon (clearly a placeholder, never an error)
export function standIn(label) {
  const g = new THREE.Group(); g.name = 'sero_prop_obj_standin';
  const box = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.16, 0.16), new THREE.MeshStandardMaterial({ color: '#C6A35C', roughness: 0.7 }));
  const rib = new THREE.MeshStandardMaterial({ color: '#7A2232', roughness: 0.5 });
  const r1 = new THREE.Mesh(new THREE.BoxGeometry(0.225, 0.165, 0.03), rib), r2 = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.165, 0.165), rib);
  g.add(box, r1, r2); g.traverse(o => { if (o.isMesh) o.castShadow = true; }); g.userData.label = label; return g;
}

export function sizeOf(obj) { const b = new THREE.Box3().setFromObject(obj), s = b.getSize(new THREE.Vector3()); return { size: s, max: Math.max(s.x, s.y, s.z) }; }
