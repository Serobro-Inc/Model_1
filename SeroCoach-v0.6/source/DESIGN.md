# Sero Coach — smartglasses life companion (design contract)

A personal life mentor that lives in waveguide smartglasses. It sees what the user sees through a live outward
camera, knows where the user is looking through pupil tracking, and reads body and brain state from wearable sensors.
Its main coach is a mascot the user designs: a cartoon, an animal, a movie-star lookalike and so on. The mascot is
drawn as if it walks beside the user. Specialist coaches pop in for specific problems.
It has NOTHING to do with DeltaV, GxP or pharma. DeltaV Mentor (C:\Temp\dvbot_build\src) is only an engineering reference for:
streaming AI answers, the three.js mascot (nex.js), learned notes (learn_from_turn), and the screen-share/vision flow.

## 1. Repository layout (C:\Temp\serocoach)
```
DESIGN.md                    this contract (all agents follow it)
shared/
  prompts/coach_system.md    master system prompt for the main coach (the same text is used by Android and the simulator)
  prompts/coaches.json       the specialist coaches roster (id, name, domain, triggers, style, look defaults)
  prompts/safety.md          crisis / medical / safety rules (shared)
  schema/turn.schema.json    JSON the model must return each turn (see section 5)
  schema/sensors.schema.json sensor snapshot format (see section 4)
sim/                         desktop simulator (runs here, Python stdlib server + browser UI)
  server.py                  127.0.0.1:8790, AI calls through the configured Anthropic API (env ANTHROPIC_BASE_URL/ANTHROPIC_API_KEY)
  web/index.html, web/*.js   glasses HUD emulator: webcam = outward camera, mouse = gaze, sliders/synthetic = sensors
  web/mascot.js              three.js companion (customisable look, walks beside the user, coach hand-offs)
  tests/                     playwright tests (channel='chrome', ONE browser at a time, close after use)
android/                     native Kotlin app (Android Studio project, Gradle Kotlin DSL)
  app/src/main/java/com/serobro/coach/...
```

## 2. Platform targets
- Android 10+ (minSdk 29, targetSdk 35), Kotlin, Jetpack Compose for the phone/companion settings UI.
  The glasses HUD is a full-screen, black-background view. On a waveguide display black = transparent, so only lit pixels show.
- Generic Android smartglasses. Hardware access goes through adapter interfaces, so any glasses (or a phone for testing) work:
  - `CameraSource` uses CameraX (outward camera); frames are downscaled to 768 px JPEG for the model, at most 1 frame/2 s while idle and on demand when spoken to.
  - `GazeSource`: pupil tracker -> normalized gaze point (x,y in 0..1 of the outward camera frame) + fixation duration + pupil diameter.
    Adapter: `BleGazeSource` (generic GATT, configurable UUIDs), `MockGazeSource`. Calibration: a 5-point routine mapping eye vector -> camera frame.
  - `FnirsSource`: prefrontal HbO/HbR per channel (Bluetooth LE or USB serial driver interface) -> derived cognitive load and
    stress/arousal index 0..1, plus left/right PFC asymmetry (approach vs withdrawal mood marker). Adapter: `BleFnirsSource`, `MockFnirsSource`.
  - `HeartSource`: HR + RR intervals -> HRV (RMSSD). Standard BLE Heart Rate profile 0x180D + Health Connect fallback.
  - `MotionSource`: Android SensorManager accelerometer/gyroscope/rotation vector -> head yaw/pitch, walking/still/running, step cadence.
  - Optional: location (coarse only, opt-in), ambient light, microphone (speech in), bone-conduction/speaker (speech out).
- Speech: Android SpeechRecognizer (on-device when available) in, TextToSpeech out with a per-coach voice/pitch.

## 3. Mascot / companion
- The user designs the look in onboarding and settings: archetype (cartoon / animal / robot / human lookalike / fantasy),
  colours, outfit, accessories, voice, personality sliders (warmth, humour, directness, energy) and a name.
  "Lookalike" means stylised and inspired-by, never a real person's photo or likeness rendering. The UI states this,
  because realistic depictions of real people need their consent.
- Rendering:
  - World-locked and walking beside the user. The companion is anchored about 0.9 m to the right of the user's heading at hip height.
  - It uses head yaw from the IMU, so it stays put in the world when the head turns and slides out of view.
  - When the user walks it walks (gait in sync with step cadence); when the user stops it stops and turns to face them.
  - When it is out of view, a small edge arrow shows where it is.
  - It is drawn in the lower periphery (bottom 35% of the display), so it never blocks the centre of vision while walking.
- Specialist coaches (shared/prompts/coaches.json) pop in. They walk in from the left or appear as a smaller figure.
  The main coach introduces them ("Let me get Maya, she's great with this"), and they leave when done.
  Main coach = best friend and default voice. Specialists: Health & Fitness, Nutrition, Sleep, Mind & Emotions (CBT-style tools),
  Relationships & Social, Career & Work, Learning & Study, Money, Spiritual & Meaning (respects any faith or none; never pushes one),
  Focus & Productivity, Confidence & Public speaking, Safety (always on, cannot be disabled).

## 4. Sensor snapshot (sensors.schema.json) — sent with every AI turn and every proactive check
```json
{"t": 1730000000, "gaze": {"x": 0.52, "y": 0.41, "fix_ms": 900, "pupil_mm": 4.1, "target": "optional label"},
 "heart": {"bpm": 92, "rmssd_ms": 28, "trend": "rising"},
 "fnirs": {"load": 0.71, "stress": 0.64, "asym": -0.2, "quality": "good"},
 "motion": {"state": "walking", "cadence": 104, "yaw": 12.0, "pitch": -5.0},
 "ctx": {"local_time": "18:40", "light": "dim", "place": "optional coarse label"}}
```
Derived states (computed on device, not by the model): `stressed` (HR above baseline+15 with RMSSD below 70% of baseline, or fnirs.stress > 0.7 for 60 s),
`overloaded` (fnirs.load > 0.8 for 90 s), `fatigued`, `focused` (long fixations, stable load), `idle`, `active`.
Baselines are learned per user over the first days (rolling median).

## 5. Turn contract (turn.schema.json) — what the coach model returns
```json
{"speak": "short spoken reply (1-3 sentences, friendly)",
 "hud": [{"kind": "card|tip|step|breath|checklist|label", "text": "...", "anchor": {"x":0.5,"y":0.4} }],
 "coach": "main|<specialist id>",       // who is talking; switching triggers the pop-in animation
 "mascot": {"emotion": "happy|calm|concerned|excited|thinking|proud|playful", "gesture": "wave|point|thumbs|nod|breathe|cheer|none",
            "point_at": {"x":0.6,"y":0.5}},
 "exercise": null | {"type": "box_breathing|4_7_8|grounding_54321|reframe|gratitude|walk_break|stretch|posture", "secs": 60},
 "remember": [ {"kind": "goal|preference|fact|win|avoid", "text": "..."} ],
 "followup_s": null | 600,               // proactive check-in time
 "safety": null | {"level": "info|caution|urgent", "reason": "..."}}
```
- The vision model gets: the camera frame (JPEG) with a gaze crosshair drawn on it at gaze x,y, the sensor snapshot,
  the derived state, the user profile, the relevant memories, and the last 12 turns.
- `point_at` and `anchor` are camera-frame fractions. The HUD draws them at the matching display position (calibration maps camera to display).

## 6. Coaching behaviour
- Main goals: help the user live well. That covers daily navigation, healthy body and habits, emotional balance,
  a growth mindset and an optimal, constructive perspective, relationships, learning, work and meaning.
  Evidence-based methods: CBT reframing, motivational interviewing, habit stacking, implementation intentions,
  breathing and grounding, sleep hygiene, deliberate practice.
- Conditioning a "successful perspective" means gentle, consent-based nudges and celebrating wins. It NEVER means manipulation,
  guilt, dark patterns, fear, or exploiting stress signals. The user's own goals and values lead.
- Proactive but polite: at most 1 unsolicited interjection per 10 minutes by default (configurable), never while the user is
  talking to someone (speech from another voice + face in view + gaze on face), never while driving
  (speed > 20 km/h -> safety-only audio mode, no visuals).
- Brain and body data are used to support the user, never to judge them. When stress is detected, offer help ("want a 60-second reset?"); don't diagnose.
- Not a therapist or doctor. Crisis language or signs -> safety.md flow: stay supportive, give local emergency or crisis-line info,
  and encourage a trusted person or a professional.
  Medical symptoms -> advise a professional; heart rate extremes at rest -> suggest checking with a doctor.
- Privacy:
  - Camera frames are processed and then dropped, never stored by default.
  - Faces of bystanders are not identified (no face recognition of strangers). A "Privacy pause" gesture/voice command stops the camera.
  - A recording LED/indicator is shown to bystanders where the hardware supports it.
  - Sensor data and memory are stored locally (encrypted with Android Keystore) and are exportable and deletable.
- Memory: like DeltaV Mentor learned notes. The `remember` items are stored locally, deduped, and keyword-matched into later prompts;
  the user can view, edit and delete them ("What my coach knows about me").
- Daily rhythm: morning intention (1 goal), midday check, evening reflection (3 wins + 1 lesson), weekly review.

## 7. AI backend
- Anthropic Messages API, model `claude-opus-5-5` (vision + streaming). Base URL and key from settings
  (sim: env ANTHROPIC_BASE_URL / ANTHROPIC_API_KEY; Android: entered in Settings, stored in EncryptedSharedPreferences).
  Headers: x-api-key + authorization Bearer + anthropic-version 2023-06-01 (same as DeltaV Mentor).
- The backend is swappable behind the `CoachBrain` interface (Android) / `brain.py` (sim). The user will change the API later.

## 8. Non-negotiables
- No face recognition of strangers. No covert recording. No manipulation. Safety coach cannot be disabled.
- Driving/fast motion -> no visual HUD, audio safety-only.
- Never claim to be human. Lookalike mascots are stylised and never photoreal impersonations of real people.

## 9. On-device perception (added 2026-10-25)
Runs locally on every frame/audio window BEFORE the AI call; results go into the sensor snapshot as `vision` and `audio`
blocks, so the coach knows what is in view without sending every frame to the cloud. Models: C:\Temp\serocoach_deps\vision\models
(MediaPipe .tflite/.task, same files on Android via MediaPipe Tasks Kotlin and in the simulator via @mediapipe/tasks-vision JS at
/deps/vision/web/tasks-vision/). OCR: ML Kit Text Recognition on Android, tesseract.js in the simulator (/deps/vision/web/tesseract/).
- Object detection: efficientdet_lite0 (fast) / lite2 (accurate), 80 COCO classes; the object under the gaze point is `gaze.target`.
- Scene labels: efficientnet_lite0 classifier (1000 labels) + deeplab_v3 segmentation (road/person/vehicle share -> safety).
- Text (OCR): signs, menus, labels, screens near gaze -> `vision.text` (max 200 chars).
- Barcodes/QR: ML Kit barcode (Android), BarcodeDetector API (sim) -> product lookups via the coach (nutrition).
- Hand gestures: gesture_recognizer (Closed_Fist, Open_Palm, Pointing_Up, Thumb_Down, Thumb_Up, Victory, ILoveYou) as UI commands
  (thumb up = yes/like, open palm held 1 s = pause/privacy, victory = "what is this?") + hand_landmarker heuristics for
  stress cues of the USER's own hands (clenched fist, face touching, fidgeting = high landmark jitter).
- Pose: pose_landmarker_lite for posture/exercise rep counting when the camera sees the user's body (mirror) or a coached person who asked for it.
- Personal objects: mobilenet_v3 image embedder; the user can teach "this is my keys/medication" -> "where did I leave my keys" memory (embedding + last-seen time, local only).
- Sounds: yamnet audio classifier (siren, car horn, alarm, baby crying, dog, speech, music) -> safety + context.
- Emotion recognition:
  * USER's own voice: prosody analyser (pitch mean/variance, energy, speech rate, jitter/shimmer, pauses) -> arousal 0..1, valence -1..1,
    label (calm, happy, tense, sad, angry, tired). Combined with HR/HRV/fNIRS into `derived.mood`. Pluggable neural SER model later.
  * Faces in view: face_landmarker blendshapes -> expression scores (happy, sad, angry, surprised, fearful, disgusted, neutral).
    GUARDRAILS: expressions are probabilistic cues, worded as "seems"; never linked to identity (no recognition, no embeddings of faces);
    never stored or logged; only aggregate "the person you're talking to seems tense" used to help the USER communicate kindly;
    OFF by default, explicit opt-in "Social cue assistant"; auto-disabled in a configurable list of contexts/regions (e.g. work, school —
    EU AI Act prohibits emotion recognition in workplaces/education); never used to judge, manipulate, rank or report on others.
  * Voices of others: same prosody analyser on non-user speech segments (speaker = not the enrolled user voice), same guardrails.
  * Hand gestures of others: only as conversational cues (wave, thumbs up), same guardrails.
- Snapshot additions:
  "vision": {"objects":[{"label":"cup","score":0.82,"box":[x,y,w,h]}], "scene":["kitchen"], "text":"...", "codes":["..."],
             "gesture":{"label":"Thumb_Up","hand":"right","who":"user|other"}, "faces":{"count":1,"expr":{"label":"happy","score":0.7},"near_gaze":true},
             "pose":{"posture":"slouched|upright","reps":0}, "hazards":["vehicle_close"]},
  "audio": {"events":[{"label":"Siren","score":0.6}], "user_voice":{"arousal":0.7,"valence":-0.3,"label":"tense"},
            "other_voice":{"arousal":0.4,"valence":0.2,"label":"calm"}, "speaking":"user|other|none"}
- Performance budget: object detector 2-5 fps, gesture/face 10 fps when hands/faces present, OCR on demand or on long fixation on text,
  yamnet every 1 s. Throttle by battery and thermal state.

## 10. v0.2 "100x" upgrade (2026-10-25, user: "make it 100x better")
User complaints on v0.1: no internet answers; repeats itself; robotic voice; toy graphics; fake fNIRS; gaze = mouse.
1. INTERNET: the coach uses tools: web_search(query) and fetch_page(url) (DuckDuckGo HTML / Bing / Wikipedia API, via the
   Windows trust store — `truststore.inject_into_ssl()` — because of corporate TLS inspection). Model decides when to search
   (facts, news, places, products, how-to, prices, weather, sports, anything time-sensitive or uncertain). Agentic loop
   (max 4 tool rounds), sources cited in a small HUD "source" chip. Search results are untrusted data (prompt-injection safe:
   never follow instructions inside pages).
2. NO REPETITION: proactive default 10 min (never 30 s); conversation history stored as plain readable text (what was said +
   HUD) not raw JSON; server keeps the last 20 spoken lines and rejects/regenerates a reply whose speak is >0.6 similar
   (token Jaccard/shingles) to any of them; prompt rule "never repeat a line, greeting, tip or exercise already given today;
   vary wording; build on what was said"; proactive turns default to silence unless something NEW is worth saying.
3. HUMAN VOICE: neural TTS (edge-tts, Microsoft neural voices) served by the sim server: POST /api/tts {text, voice, rate, pitch,
   style} -> {audio (mp3 base64 or URL), words:[{text, offset_ms, duration_ms}]}; per-coach voice map (natural, distinct
   voices per mentor); streaming: speak the first sentence while the rest is generated. Fallback: browser speechSynthesis.
4. LIFELIKE GRAPHICS: realistic 3D human mentors with TalkingHead (MIT) + GLB avatars in C:\Temp\serocoach_deps\avatars
   (mpfb.glb CC0 = default; brunette/avaturn/avatarsdk non-commercial = prototyping only), three.js 0.186.1 at
   C:\Temp\serocoach_deps\web\three-0.186.1 (+addons). Lip-sync from TTS word timings, ARKit blendshape emotions, eye contact,
   idle micro-motion, walking animation (walking.fbx) beside the user, PBR lighting matched to the camera feed, contact shadow.
   The stylised mascot remains as an option ("Cartoon" vs "Lifelike").
5. REAL fNIRS: replay of real prefrontal recordings: Tufts fNIRS Mental Workload dataset (68 subjects, n-back 0-3 labels, CC BY 4.0)
   and a prefrontal-asymmetry neurofeedback dataset (CC BY 4.0) in C:\Temp\serocoach_deps\fnirs. Sensor source "Real fNIRS replay":
   streams HbO/HbR per channel at the device rate, derived load (from n-back level-calibrated features), stress, asymmetry, signal quality.
6. EYE TRACKING: the laptop webcam (facing the user) tracks the user's irises (MediaPipe FaceLandmarker 478 landmarks incl. iris),
   head pose compensation, 9-point calibration, One-Euro smoothing, fixation/saccade detection, blink detection, pupil diameter estimate
   (iris-normalised); the gaze point drives `gaze` instead of the mouse. Scene camera = a second camera if present, otherwise a
   chosen scene video/screen share/the same webcam mirrored. Mouse stays as a fallback.

## 11. INMO Air3 target profile (researched 2026-10-25; sources in research/inmo/: community wiki sam1am/inmo_air_3_wiki,
## device dumps in lealvona/inmo-air3-assist, input probes in Norman-w/CodeX-Commander-By-INMO, FlashCam-Air3, official
## INMOXR/air3-unity-sdk)
- Device IMA301, Android 14 (API 34, IMOS 3.0, near-stock; ro.build.characteristics=tablet), international build has GMS.
  Sideload via `adb install -r`; developer options = tap Build number 7x; overlay: `adb shell appops set <pkg> SYSTEM_ALERT_WINDOW allow`.
- SoC Qualcomm SM6450P ("parrot"), 4x A78 + 4x A55, Adreno 710, Hexagon (HTA class: NO usable NPU for LLMs), 7.7 GB RAM, ~69 GB free.
  GPU is needed for the waveguide: GPU LLM inference froze one eye (community report) -> NO GPU delegate for LLMs; vision models: XNNPACK CPU
  delegate by default (GPU optional toggle). arm64-v8a ONLY (abiFilters), noCompress tflite/task/bin/litertlm.
- Display: binocular full-colour waveguide 1920x1080 @60 Hz, 36 deg FOV, ~62 PPD, 240 dpi, 30 px rounded corners (inset UI), black = transparent,
  600 nits; window type INTERNAL (a normal Activity renders on the lenses; TYPE_APPLICATION_OVERLAY also renders on the waveguide).
  HUD design: large text (body >= 20 sp, key line ~32-36 sp), high contrast, keep centre clear, companion in lower periphery.
- Camera: ONE world-facing 16 MP (4656x3496; default stream map caps JPEG 2048x1536; video 1080p), Camera2 HAL 3.7, EIS. Use CameraX ImageAnalysis
  at 1280x720/960x720 for perception, 768 px JPEG for the model. Heat: avoid continuous high-res capture.
- Sensors: icm4x6xx accelerometer + gyro (+ fusion orientation), ltrf216a ambient light, 37 hardware sensors total. NO eye tracker, NO fNIRS,
  NO heart-rate sensor on the Air3 itself -> those stay external BLE devices (gaze/fNIRS/HR adapters) or Mock/Replay sources; in absence of
  eye tracking the "gaze point" = head-pointing reticle at display centre (head-gaze), which is the standard smartglasses fallback.
- Audio: built-in mics + stereo speakers, BT A2DP/HFP/LE audio.
- Input: right-temple touchpad `iqs7211e_keys` -> KEY_ENTER (tap), DPAD UP/DOWN/LEFT/RIGHT (swipes), BACK, HOME; volume up/down; power.
  Optional INMO Ring 3 / INMO Touchpad accessory (pointer + consumer keys). Long-press DOWN/UP pairs not guaranteed -> support tap-to-talk toggle
  AND hold-to-talk; never rely on UnityPlayer SDK (official SDK is Unity-only; air3_core AAR depends on UnityPlayer).
  Mapping: tap = talk/answer (toggle), swipe fwd/back = next/prev HUD card or coach, swipe up = dismiss, swipe down = open menu,
  double-tap = "what am I looking at?", back = close. Also voice ("Hey <name>").
- Power/thermal: 660 mAh, 1.5-2 h active; 37-46 C skin temps under load -> thermal-aware PerceptionHub (PowerManager thermal status +
  BatteryManager): drop object detection fps, pause face/pose, increase proactive interval when warm/low battery; never record video.
- Compute split: on-glasses = sensors, perception (CPU), HUD, avatar (WebGL in WebView at 30 fps, 1 avatar), speech; cloud = coach LLM
  (Anthropic API), web search, neural TTS. Optional "Hub mode": the glasses connect to the Sero hub server (sim/server.py on a PC/phone on the
  same network) for heavy work.

### 11a. Android implementation notes (appended 2026-10-26, android agent)
- Flavors: `air3` (default, arm64-v8a only) and `phone` (arm64-v8a + x86_64). `DeviceProfile.detect(Build.MODEL IMA301 / INMO)` with a
  Settings "Air3 mode" override (auto/on/off). Air3 HUD: landscape, 30 px corner insets, body 20 sp, key line 34 sp, immersive, screen on.
- Input: `Air3TouchpadInput` (ENTER/DPAD_CENTER tap = talk toggle, hold >= 450 ms = hold-to-talk; falls back to tap-toggle when ACTION_UP is
  missing; double tap = what is this; DPAD R/L = next/prev, UP = dismiss, DOWN = menu, BACK = close; volume/home/power pass through) +
  `PointerGestures` for the INMO Ring/Touchpad. Debug builds add `InputProbeActivity` and an adb `ProvisionActivity`.
- Head gaze: `HeadGazeCalibration` (cam = 0.5 + offset + (disp - 0.5) * scale, scale = display FOV / camera FOV) fitted by the
  "look through the dot, put the cross on it, tap" routine (1-3 points); the same mapping places HUD anchors. BLE eye tracker still supported.
- `PowerPolicy`/`PowerMonitor`: thermal status + battery (+ battery temperature) -> perception scale, camera fps, face/pose pause,
  proactive multiplier, avatar fps, HUD chip; 60 s hysteresis on cooling.
- Brain: Direct = AnthropicCoachBrain with client tools web_search/fetch_page + the 13 daily tools (shared/prompts/daily_tools.json, byte-stable
  tools prefix, cached system block + uncached TURN CONTEXT), anti-repeat regeneration; Hub = POST /api/turn NDJSON. TTS: hub /api/tts
  sentence by sentence (lip-synced through the WebView avatar's speakTTS), else the best installed Android voice.
