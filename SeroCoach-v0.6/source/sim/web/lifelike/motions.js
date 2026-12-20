// 3D motion library for the lifelike mentors: skeletal clips retargeted onto the mentors' rig (tools/motion/retarget.py), stored in
// deps/avatars/motions/<id>.json + index.json. Each clip has a source: 'ai' (generated, research-only training data: replace before
// release), 'video' (tracked from Wan-generated video, tools/motion/video_motions.py: free for commercial use) or 'mocap'
// (studio motion capture: Bandai Namco, CMU, 100STYLE, ZeroEGGS via tools/motion/mocap_motions.py; licence in the index's 'credit'). Clips play through the stunt engine (stunts.js), so they blend in and out
// like the built-in stunts and can carry objects (objects.js).
import * as THREE from 'three';

const BASE = './deps/avatars/motions/';
let indexP = null;
const cache = {};

export function motionIndex() {
  if (!indexP) indexP = fetch(BASE + 'index.json', { cache: 'no-cache' }).then(r => r.ok ? r.json() : {}).catch(() => ({}));
  return indexP;
}

// clip JSON -> the structure StuntRig.clip() plays (same as a Mixamo clip from prepClip): rotation interpolants per bone,
// hips position relative to the first frame; inplace = the hips' horizontal travel is removed (the mentor stays where it is)
export function loadMotion(id) {
  if (!cache[id]) cache[id] = fetch(BASE + encodeURIComponent(id) + '.json').then(r => { if (!r.ok) throw new Error('motion ' + id + ' ' + r.status); return r.json(); })
    .then(c => {
      const n = c.frames, times = new Float32Array(n); for (let i = 0; i < n; i++) times[i] = i / c.fps;
      const rot = c.bones.map((b, i) => ({ bone: b, i: new THREE.QuaternionKeyframeTrack(b + '.quaternion', times, new Float32Array(c.rot[i])).createInterpolant() }));
      const hp = new Float32Array(c.hips);
      // the farthest the hips get from the start (march / stairs clips wander off and come back: their end point alone looked in place,
      // and the mentor walked into the camera)
      let travel = 0; for (let i = 0; i < n; i++) travel = Math.max(travel, Math.hypot(hp[i * 3], hp[i * 3 + 2]));
      if (travel > 0.25) for (let i = 0; i < n; i++) { hp[i * 3] = 0; hp[i * 3 + 2] = 0; }   // locomotion clips play in place
      const hips = { i: new THREE.VectorKeyframeTrack('Hips.position', times, hp).createInterpolant() };
      return { id: c.id, rot, hips, hips0: [0, c.hipsY0, 0], dur: (n - 1) / c.fps, flat: false, travel };
    });
  return cache[id];
}

// words people use for the motions -> clip ids (the clip's own description is searched too)
export const MOTION_WORDS = {
  walk: ['walk', 'stroll'], jog: ['jog'], run: ['run', 'sprint'], walk_back: ['walk backwards', 'back up'], turn_around: ['turn around', 'spin around'],
  sit_down: ['sit down', 'take a seat', 'sit'], stand_up: ['stand up'], lie_down: ['lie down', 'lay down'], get_up: ['get up'],
  pick_up: ['pick up', 'pick something up'], carry_box: ['carry a box', 'carry'], drink: ['drink', 'sip'], eat: ['eat'], phone_call: ['phone', 'call someone', 'on the phone'],
  wave_hello: ['wave', 'say hello', 'hi'], wave_bye: ['say goodbye', 'bye'], clap: ['clap', 'applaud'], point: ['point'], stretch_arms: ['stretch'], yawn: ['yawn'],
  scratch_head: ['scratch your head'], shrug: ['shrug'], check_watch: ['check your watch', 'what time'], look_around: ['look around'], bow: ['bow'], salute: ['salute'],
  cross_arms: ['cross your arms'], hands_hips: ['hands on hips'], open_door: ['open a door', 'open the door'], stairs_up: ['climb stairs', 'go upstairs', 'walk up stairs'],
  stairs_down: ['go downstairs', 'walk down stairs'], climb_ladder: ['climb a ladder', 'ladder'], push_cart: ['push a cart', 'push'], pull_rope: ['pull a rope', 'tug of war', 'pull'],
  think: ['think'], celebrate: ['celebrate', 'victory dance'], cheer: ['cheer'], laugh: ['laugh'], sad: ['be sad', 'sad'], angry_stomp: ['stomp', 'angry'],
  tiptoe: ['tiptoe', 'sneak'], march: ['march'], skip: ['skip'], limp: ['limp'], crawl: ['crawl'], kneel: ['kneel'], balance: ['balance', 'stand on one leg'],
  jump_in_place: ['jump up and down'], jump_forward: ['jump forward', 'leap'], hop_one_leg: ['hop'], jumping_jacks: ['jumping jacks', 'star jumps'], squats: ['squat'],
  lunges: ['lunge'], pushups: ['push up', 'push-up', 'pushup'], situps: ['sit up', 'sit-up', 'situp', 'crunches'], plank: ['plank'], burpees: ['burpee'],
  stretch_legs: ['touch your toes', 'stretch your legs'], yoga_tree: ['tree pose', 'yoga'], yoga_warrior: ['warrior pose'], tai_chi: ['tai chi'], meditate: ['meditate'],
  jump_rope: ['jump rope', 'skip rope', 'skipping rope'], hula_hoop: ['hula hoop'], bicep_curl: ['curl', 'lift weights', 'dumbbell'], shoulder_press: ['press'],
  deadlift: ['deadlift', 'barbell'], handstand: ['handstand'], throw_ball: ['throw'], catch_ball: ['catch'], dribble: ['dribble'], shoot_basket: ['shoot a basket', 'basketball', 'shoot hoops'],
  kick_ball: ['kick a ball', 'soccer', 'football'], tennis_forehand: ['tennis', 'forehand'], tennis_serve: ['serve'], golf_swing: ['golf'], baseball_swing: ['baseball', 'bat'],
  bowling: ['bowling', 'bowl'], volleyball_spike: ['volleyball', 'spike'], boxing: ['box', 'boxing', 'punch'], kick_karate: ['karate', 'kick'], fencing: ['fence', 'fencing', 'sword'],
  archery: ['archery', 'bow and arrow', 'shoot an arrow'], swim: ['swim'], ski: ['ski'], surf: ['surf'], skateboard: ['skateboard'], row_boat: ['row', 'rowing'],
  fishing: ['fish', 'fishing'], climb_wall: ['climb', 'rock climbing'], dance_hiphop: ['hip hop'], dance_salsa: ['salsa'], dance_waltz: ['waltz'], dance_ballet: ['ballet', 'pirouette'],
  dance_disco: ['disco'], dance_robot: ['robot dance', 'the robot'], sweep: ['sweep', 'broom'], mop: ['mop'], wash_dishes: ['wash dishes', 'do the dishes'], cook_stir: ['cook', 'stir'],
  chop: ['chop'], type_keyboard: ['type'], write_board: ['write'], read_book: ['read'], take_photo: ['take a photo', 'take a picture', 'photo'], play_guitar: ['guitar'],
  play_drums: ['drums', 'drum'], play_violin: ['violin'], garden_dig: ['dig', 'shovel', 'garden'], paint_wall: ['paint'], hero_pose: ['hero pose', 'superhero pose', 'pose'],
  flex: ['flex', 'show your muscles'], victory_pose: ['victory'], thinker_pose: ['thinker'], karate_stance: ['fighting stance'], selfie: ['selfie'],
  // talking gestures: specific phrases only (perform() sees every request, and "explain" / "talk" are ordinary questions)
  talk_explain: ['give a speech', 'talk with your hands'], talk_agree: ['act like you agree', 'show agreement'], talk_disagree: ['act like you disagree', 'show disagreement'],
  talk_happy: ['talk happily', 'chat happily'], talk_pensive: ['talk thoughtfully'], talk_relaxed: ['talk casually', 'chat casually'],
};

// best clip for a request; null when nothing fits. Longer phrases win ("walk down stairs" over "walk").
export async function findMotion(text) {
  const idx = await motionIndex(), t = ' ' + String(text || '').toLowerCase().replace(/[^a-z\s-]/g, ' ').replace(/\s+/g, ' ') + ' ';
  let best = null, bestLen = 0;
  for (const [id, words] of Object.entries(MOTION_WORDS)) {
    if (!idx[id]) continue;
    for (const w of words) { const re = new RegExp('\\b' + w.replace(/[-]/g, '[- ]?') + '(s|es|ing|ed)?\\b'); if (re.test(t) && w.length > bestLen) { best = id; bestLen = w.length; } }
  }
  return best;
}
