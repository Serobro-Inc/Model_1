# Sero Coach: session log and resume plan (keep updated)

Last update: 2026-10-26 (overnight run). If the laptop shut down, read this first.

## What the user asked for (in order)
1. A new tool modelled on the DeltaV Mentor, with nothing DeltaV/GxP in it: an Android smartglasses life-coach.
   - Live camera, fNIRS (prefrontal), pupil tracking matched to the camera, heart rate, gyro.
   - A mascot whose look the user designs, which walks beside the user.
   - Specialist coaches who pop in.
2. Use the current API for now; it will change later. Download every package needed, to run in a safe environment later.
3. Add object recognition plus emotion recognition in faces, hand gestures and voices.
4. Check serobro.com. It is blocked by AbbVie DNS, so it was read from the user's own Chrome tab on debug port 9223, read-only.
   Notes: research/serobro_site_notes.md (5 mentors NOVA/KADE/HALE/SAGE/VESSA, Inner Gym, Forge, brass/mint style).
5. "v0.1 is subpar, make it 100x better":
   - internet answers, no repetition, a real human voice, lifelike graphics
   - real online fNIRS data, the camera tracking the pupils
6. Run until morning non-stop. Use the internet's best ideas. Fully functional, ready to run, compatible with the INMO Air3.
   - Concise, genuinely helpful answers to any question, with internet connectivity.
   - Never stop to ask questions.
7. Record the chat details on the PC in case the laptop shuts down. This file is that record.

## Where everything is
- Project (git): C:\Temp\serocoach. The design contract is DESIGN.md, sections 1-11 (10 = the v0.2 upgrade, 11 = the INMO Air3 profile).
- Offline deps: C:\Temp\serocoach_deps
  - JDK 17, Android SDK 35, Gradle 8.10.2
  - three 0.160 + 0.186.1, TalkingHead, avatars, MediaPipe models, fNIRS datasets
  - Found automatically by sim/paths.py.
- Corporate TLS inspection: Python uses `truststore.inject_into_ssl()`, Java uses `-Djavax.net.ssl.trustStoreType=Windows-ROOT`.
- v0.1 package (old): OneDrive\Pictures\Sero Coach v0.1 + Sero_Coach_v0.1_FULL.zip.

## How to run
- Desktop simulator: double-click `Start Sero Coach.bat`. It runs in mock mode if ANTHROPIC_API_KEY is missing.
- Hub for the glasses: `Start Sero Hub for Glasses.bat`. It sets SERO_LAN=1 and prints the URL and pairing token.
- Android build: `bash C:\Temp\serocoach_deps\run_gradle.sh assembleAir3Debug testAir3DebugUnitTest`
  - Flavors: air3 (arm64), phone.
  - APK: android/app/build/outputs/apk/air3/debug/app-air3-debug.apk
- Install on the Air3: android/scripts/install_air3.ps1 (-UseUsbHub). Guide: android/INMO_AIR3.md.

## Done (all committed)
- Shared brain: 18 coaches (5 site mentors, 12 specialists, Safety).
  - safety.md, forge.json, inner_gym.json, voices.json, daily_tools.json.
  - coach_system.md section 5a "Answering any question": answer first, concise, search when unsure.
- Sim backend:
  - web_search/fetch_page tools (Bing works; DuckDuckGo bot-challenges), sources chip.
  - Anti-repeat guard, proactive floor of 120 s (default 600).
  - edge-tts neural voices per coach (/api/tts with word timings).
  - Prompt caching.
  - Daily tools: reminders, timers, notes/lists, habits, calc, convert, weather, briefing, directions; /api/translate.
  - Real fNIRS replay (Tufts n-back + HOT-2000). Load model accuracy is honestly weak: 57-61% vs 50% chance.
  - LAN hub mode with a pairing token (tests/test_lan.py 7/7).
- Sim web:
  - Glasses HUD, perception (objects/OCR/gestures/pose/sounds/opt-in emotion cues).
  - Lifelike TalkingHead mentors with lip-sync (lifelike.js); cartoon mascot as a fallback.
  - Webcam eye tracking (eyetrack.js, 9-point calibration).
  - fNIRS panel, daily.js (chips, captions, translation).
- Android:
  - Air3 profile/flavor, touchpad input, head-gaze, thermal governor.
  - Direct + Hub brains, on-device tools, anti-repeat, neural TTS via the hub, lifelike WebView avatar.
  - Hub token, install/push scripts. 171 unit tests green.
- Live answer eval: sim/tests/eval_answers.py. 14 varied questions answered concisely and correctly.

## In progress when this was written
- QA agent: toolbar redesign (pill bar + More menu), shoes for the mpfb avatar, removing KADE's logo,
  the no-camera background, and a live end-to-end session (sim/tests/uitest_e2e_live.py).

## Next steps (resume here)
1. When QA finishes: review its screenshots, commit, then run every test one at a time:
   - test_api --no-live, test_daily --no-live, test_fnirs, test_lan
   - uitest_hud, uitest_lifelike, uitest_eyetrack, uitest_perception, uitest_e2e_live
   - the gradle tests
2. Rebuild the APKs (air3 + phone) after the final sim/web changes, because the copy task ships sim/web.
3. Update START_HERE.txt for v0.2 (launchers, hub, Air3 install, honest limits).
4. Package v0.2: `python tools/make_package.py 0.2 "C:\Users\demirsx2\OneDrive - AbbVie Inc (O365)\Pictures"`
   - Add the air3 + phone APKs to make_package.
   - Disk free about 26 GB; the package is about 1.5 GB.
5. Morning report to the user: what works, what was tested live, and the honest limits.
   - Limits: no device test, fNIRS accuracy, non-commercial avatars, DuckDuckGo blocked.

## Rules to keep
- Never touch the user's own Chrome, except reading the tab they opened (port 9223, read-only).
- One test browser at a time; kill only the headless ones I started.
- No AbbVie content in this project; a personal product.
- Emotion recognition of others: opt-in, no identity, nothing stored, off at work/school.
- Write Python patches as files or use Edit. Heredocs mangle backslashes.

## Update 2026-10-27: v0.3 released
- Package: OneDrive\Pictures\Sero Coach v0.3\ and Sero_Coach_v0.3_FULL.zip (1552 MB). The zip was verified clean.
  The live smoke test passed from the Pictures copy. The older v0.1 and v0.2 were moved to C:\Temp\serocoach_old_versions\.
- v0.3 adds:
  - Signature mentors in the Cartoon-hero style (round 2, reviewed): NOVA athlete, KADE suit, HALE foreman, SAGE adult scholar, VESSA robe.
  - Realism: eyes, skin, hair, lighting from the camera.
  - Settings: Realism / Mentor style / Glamour (adult women mentors only, non-explicit, can be switched off).
  - Early speech: first audio about 8 s.
- Tests at release:
  - api 30/30, daily 11/11, fnirs 32/32, lan 7/7, validate OK, Android 171/171 (both APKs rebuilt).
  - uitest_lifelike 45/45 was from round 1. The round-2 re-run did not finish: the agent ran past its time box and was stopped.
- Open: run uitest_lifelike / uitest_hud / uitest_e2e_live --panels once more on round 2; HALE's hair is streaky in close-up; SAGE's glasses are thick;
  test on a real INMO Air3; true photoreal needs an RTX GPU or a cloud avatar service.

## v0.4 session (2026-10-31, user away 10:20-16:20, "keep running and perfect it")
User complaints on v0.3: graphics messed up; mentor gender vs voice mismatch; glitch when the mascot comes close (speaking
close-up); mouth movement needs better graphics; answers generic/repeating; train it on DSM-5 PDF
(C:\Users\demirsx2\Downloads\DSM-5-By-American-Psychiatric-Association.pdf); quick helpful answers; better eye tracking;
double blink = mouse click.
Findings: live brain answers fine through the server (52/52 e2e). Generic repeating lines = the OFFLINE MOCK brain (no key /
SERO_MOCK) - its fallback lines are vague coaching phrases. Default "Sero" renders on the female mpfb body but used a male
voice (Andrew); HALE female sculpt on the male avaturn body.
Done so far (uncommitted):
- sim/knowledge.py: local book library (pdftotext/PyMuPDF/pypdf -> page chunks, BM25 + lay-term aliases, code-list penalty).
  lookup_reference tool + auto-attached passages when the question clearly matches (server.reference_note), /api/library
  (GET list, POST add base64 PDF / search / remove), Settings > Answers & reference books (web/library.js), DSM-5 imported.
- effort setting (default low) -> 5-11 s answers; offline mock now says plainly it is offline for questions + red banner.
- tests: test_knowledge.py 8/8, test_api --no-live 30/30.
Workers (forks): avatar graphics/voice/lip-sync/close-up glitch; eye tracking + double-blink click (in-page only;
an OS-wide click endpoint was refused by the permission classifier - ask the user).
- 10:45 Android parity: memory/KnowledgeLibrary.kt (same BM25/aliases), lookup_reference added to the direct brain via the daily
  toolset in CoachEngine, scripts/push_library.ps1 (run-as copy to filesDir/knowledge), KnowledgeLibraryTests 3/3, all 174/174.
- speak clamp drops whole sentences (no mid-sentence "..."), prompt: <= ~60 words. Wide live session eval (14 q) all good.
- DSM-5 is APA copyright: import it into the user's local sim/data only, never into the shareable zip.
- 11:05 knowledge.py: line-based chunker (works with pdftotext AND PyMuPDF/pypdf), most-specific heading, printed page numbers
  (pdf index - offset voted from page headers; DSM-5 offset 49: Panic Disorder p.119-120). "Add a Book.bat" (drag a PDF),
  pymupdf added to launcher installs. Server warms edge-tts (first call ~17 s cold) + indexes books at start.
- 16:10-17:30 workers done. Avatar: body gender = single source (AVATARS[].body), men on avatarsdk, VESSA on avaturn, voices.json main=Ava
  + gender per coach + tts.resolve_voice gender swap; close-up hold/hysteresis/head-turn clamp; _mouth viseme shaper; irisHook.
  Me: HALE hi-vis painted into the work shirt (outfit.js gMode.w) instead of floating rings; NOVA bones toned down.
  Eye: piecewise residual mapping, 13-pt calib, held-out validation (59 -> ~30-39 px), adaptive blink, double-blink click in-page.
  Tests: api 31/31, daily 11/11, knowledge 8/8, lan 7/7, fnirs 32/32, uitest_hud 48/48. uitest_eyetrack 29-30/33: fails only
  fps-bound checks (SwiftShader landmarker 1-5 fps on this laptop; old v0.3 code also 1 fps here, 24/29); blink timing logic passes.
- NEXT: uitest_lifelike, gradle assemble air3+phone + unit tests, commit, package v0.4 (DSM import into user's local data only).
- 18:05 v0.4 RELEASED: commits 8bfcb82 + eea8f6e. Package: OneDrive\Pictures\Sero Coach v0.4\ + Sero_Coach_v0.4_FULL.zip (1551 MB).
  DSM-5 imported ONLY into the unpacked folder's source\sim\data\knowledge (not in the zip; APA copyright). Packaged app smoke-tested
  live (v0.4.0, live mode, library found, GAD answer cited "DSM-5 p.122-123" as a HUD tip). APKs rebuilt (air3 + phone).
  Open: OS-wide double-blink click was refused by the permission classifier (needs the user's explicit OK);
  close-up eyes slightly low while easing in (uitest_lifelike 48/49); eye-track fps-bound tests need a real GPU.

## v0.5 (2026-10-31 evening): free unlimited on-device AI on the glasses
- User wants a free, unlimited AI on the device (INMO Air3, 8 GB RAM). Hugging Face is blocked by Zscaler here; the user
  downloaded Qwen2.5-1.5B-Instruct (.litertlm, 1.6 GB) to Downloads themselves.
- Android: LiteRT-LM 0.8.0 (last build for Kotlin 2.0; -Xskip-metadata-version-check), brain/LocalCoachBrain.kt (Session API +
  own chat format per family: the Qwen file's Jinja template is broken), FallbackBrain (AUTO = Claude/hub, local on failure),
  LocalModels (filesDir/models, external models, Download; biggest file <= 50% RAM), Settings: Auto / Free on-device only /
  Direct / Hub, import picker (SAF), GPU switch, onTrimMemory release. scripts/push_model.ps1,
  "Install on Glasses (free offline AI).bat". Books passages go into the local prompt.
- Verified on PC with litert-lm CLI 0.19 + the user's file: correct short answers in 4-12 s (CPU). Not run on a real Air3.
- Tests: Android 180/180 (LocalBrainTests 5).
- 2026-11-01 01:45 Gemma 3n E2B (user's zip -> Downloads\gemma_extract\gemma-3n-E2B-it-int4.litertlm, size matches the allowlist).
  Desktop LiteRT-LM 0.10.0 / 0.16.1 / 0.19.0 all answer with both models (own chat format). Android engine 0.8.0 -> 0.10.0
  (Backend is now a class: Backend.CPU(threads) / Backend.GPU()); CPU 4 threads. push_model.ps1 picks the biggest model
  <= 4 GB (Gemma). Disk C: ~5 GB free: v0.5 folder updated in place (APKs + changed files), zip not rebuilt.
- 2026-11-01 02:45 Explainer animations (user: "generate animations ... all the daily objects ... DeltaV Mentor for reference").
  sim/web/visual.js (canvas scene engine: objects / links with flow dots / charts / steps synced to spoken sentences, sanitised
  data only), visual_objects.js (65 animated objects ported from DeltaV Mentor v6.1 sims_life.js, no DeltaV content),
  visual_icons.js (2,946 everyday names -> emoji, tools/build_icons.py from the `emoji` package, BSD), sim/visual_spec.py
  (prompt + server normaliser), turn.schema.json "visual". Android: Turn.visual (raw JSON, page sanitises), HudState
  visualJson/visualId/visualStep, MascotWebView.syncVisual, assets ship visual*.js. Tests: uitest_visual 11/11,
  test_visual 8/8, api 31/31, daily 11/11, knowledge 8/8, lan 7/7, uitest_hud 48/48, Android 180/180.
  Live: the model adds scenes for how-to/process questions and skips them for facts/feelings.
