# Model_1: Sero Coach v0.6
 
Sero Coach is an AI life mentor for smartglasses (built against the INMO Air3) that walks beside you as a 3D mentor and answers by voice and on a heads-up display. It ships as a Windows PC simulator, a PC "hub" that powers the glasses, an Android app for the glasses, and the shared prompts and schemas that both use.
 
The five signature mentors are NOVA (strength), KADE (influence), HALE (discipline), SAGE (mastery) and VESSA (stillness), plus a "Forge" for building your own mentor, 12 specialist coaches and a Safety coach that cannot be turned off.
 
This repository holds the working code of the v0.6 release package (`SeroCoach-v0.6/`). It is private to Serobro Inc. and MIT licensed (see `LICENSE`; third-party credits are in `SeroCoach-v0.6/CREDITS.md`).
 
## What is in this repo, and what is not
 
```
SeroCoach-v0.6/
  Start Sero Coach.bat                 start the PC simulator (glasses view in Chrome)
  Start Sero Hub for Glasses.bat       start the PC hub for the glasses / phone app
  Install on Glasses (free offline AI).bat   install the app + on-device models over USB
  Add a Book.bat                       add a PDF to the coach's reference library
  START HERE.txt, README_PACKAGE.txt   full release guide and package notes
  deps/                                offline runtime files (three.js, TalkingHead, avatars + mentor clips)
  source/
    DESIGN.md                          the design contract (read this first for architecture)
    SESSION_LOG.md                     build history v0.1 to v0.6
    sim/                               Python PC app / hub (server.py, brain.py, run_sim.py) + web UI (sim/web)
    android/                           Kotlin / Compose glasses app (:app) and phone companion (:phonelink)
    shared/                            prompts/ and schema/ used by BOTH apps (the coach "brain")
    tools/                             avatar, motion and asset pipelines, dependency fetcher, packager
```
 
Not in this repo (too large, personal, or kept elsewhere):
 
- `apk/`: the built Android apps. Build them (see below) or get them from the release package on Google Drive.
- `models/`: the free on-device AI models (Gemma 3n E2B 3.7 GB, Qwen 2.5 1.5B 1.6 GB).
- Android build tools (JDK 17, Android SDK, Gradle). `source/tools/fetch_deps.py` downloads them.
- `live/` and `voice_styletts2/`: scripts for the live Unreal mentor and its expressive voice. The Unreal project itself is not distributed.
- Your API key, settings, chat memory, profile and imported books. `source/sim/data/` is git-ignored and must stay that way.
 
## Requirements
 
For the PC simulator or hub:
 
- Windows 10 or 11
- Python 3.10 or newer (python.org)
- Google Chrome (Edge is used as a fallback)
- Internet on the first run. The launcher installs these Python packages for you: pillow, truststore, edge-tts, numpy, pymupdf, litert-lm.
- Optional: an Anthropic API key for live answers, a webcam for eye tracking, a microphone for voice.
 
For the glasses:
 
- An INMO Air3 with developer mode and USB debugging on, a USB-C data cable, and the PC above.
- About 5.5 GB free on the glasses if you copy both on-device models.
 
To build the Android apps from source: JDK 17, the Android SDK (platform 35, build-tools 35.0.0), and Gradle 8.10.2 (AGP 8.7 does not work with Gradle 9). `source/tools/fetch_deps.py` fetches a portable copy into `C:\Temp\serocoach_deps` without installing anything system-wide.
 
## Run the PC simulator
 
1. Clone or download the repo and open the `SeroCoach-v0.6` folder.
2. Set your key once as a Windows **user** environment variable (see the next section). Without a key the launcher falls back to the free on-device model if the `models` folder is present, otherwise to a clearly marked offline demo.
3. Double-click `Start Sero Coach.bat`. It checks Python, installs missing packages, starts the server on `http://127.0.0.1:8790/`, and opens a Chrome app window.
4. Optional: drag a text PDF onto `Add a Book.bat` so the coach answers from it with page citations. Books stay on this PC.
 
You can also run the code directly from `source/`:
 
```
python sim\run_sim.py            server + Chrome app window
python sim\run_sim.py --no-open  server only
python sim\run_sim.py --mock     offline canned turns (SERO_MOCK=1)
```
 
Controls: mouse = gaze (Shift freezes it), arrows or Q/E turn the head, W walks, Enter talks, M opens the menu, P toggles the perception overlay. The Eye button starts webcam eye tracking (13-point calibration), and a double blink clicks.
 
## Setting the API key
 
The server reads `ANTHROPIC_API_KEY` from the environment when it starts.
 
1. Create a key at console.anthropic.com.
2. Add it as a Windows user environment variable (Start menu, "Edit environment variables for your account", New, name `ANTHROPIC_API_KEY`), or run `setx ANTHROPIC_API_KEY "sk-ant-..."` in Command Prompt.
3. Close Sero Coach and start it again. Environment variables are only read at launch.
 
Never commit a key. Do not put it in any file in this repo or in a shared folder.
 
**Error "This API key is not scoped to a workspace"** (HTTP 400): the request code in `source/sim/brain.py` sends the key in the `x-api-key` and `authorization` headers and does not send an `anthropic-workspace-id` header. Create the key from inside a specific workspace in the Anthropic Console (select the workspace, then API Keys, then Create Key) and use that key instead.
 
### Environment variables used by the simulator and hub
 
| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Key for live Claude answers |
| `ANTHROPIC_BASE_URL` | Only if you use an API gateway |
| `SERO_MODEL` | Override the model name (the simulator reports the model it is using at startup) |
| `SERO_FALLBACKS` | Fallback model list used by the brain when the main model fails |
| `SERO_MOCK` | `1` forces the offline demo mode |
| `SERO_PORT` | Server port (default `8790`) |
| `SERO_LAN` | `1` makes the server listen on Wi-Fi and require a private pairing token from other devices |
| `SERO_DATA_DIR` | Where settings, memory and books are stored (`source/sim/data` by default, git-ignored) |
| `SERO_DEPS_DIR`, `SERO_DEPS_ROOT` | Location of the offline `deps` folder (`paths.py` also searches next to the project) |
| `SERO_AVATAR_DIR`, `SERO_VISION_DIR` | Override the avatar and vision-model folders |
| `SERO_SHARED_DIR` | Override the `shared/` prompts folder |
| `SERO_TTS_PREWARM`, `SERO_LOG`, `SERO_PC_DRYRUN` | Voice pre-warming, logging, and a dry-run switch for the PC agent |
 
## Put it on the INMO Air3
 
Full guide: `source/android/INMO_AIR3.md`.
 
1. On the glasses: Settings, About, tap Build number 7 times, Developer options, USB debugging on. Plug in by USB and check that `adb devices` lists the glasses.
2. Install the app and point it at the PC hub over USB:
   `powershell -File source\android\scripts\install_air3.ps1 -UseUsbHub`
   This installs with `adb install -r -g` and runs `adb reverse tcp:8790 tcp:8790`. Run the reverse again after replugging the cable.
3. Start `Start Sero Hub for Glasses.bat` on the PC. Over USB the glasses use the PC for the AI, web search and the neural voice. Over Wi-Fi the hub window prints a URL and a pairing token to enter in the glasses' Settings, Brain, Hub.
4. For free offline AI on the glasses, run `Install on Glasses (free offline AI).bat` with the `apk\` and `models\` folders from the release package next to it.
5. Or use **Direct** mode: enter your API key in the glasses' Settings so they run standalone.
6. Optional: `source\android\scripts\push_library.ps1` copies your reference books to the glasses for Direct mode.
 
Touchpad: tap = talk, hold = push-to-talk, double-tap = "what am I looking at?", swipe = next or previous card, swipe up = dismiss, swipe down = menu, back = close.
 
## Build the Android apps
 
From `source/android`, with `JAVA_HOME`, `ANDROID_HOME` and Gradle 8.10.2 set up (see Requirements):
 
```
gradlew --no-daemon assembleAir3Debug       glasses APK (arm64) -> app/build/outputs/apk/air3/debug/
gradlew --no-daemon assemblePhoneDebug      phone / emulator APK
gradlew :phonelink:assembleDebug            phone companion (mirrors the phone, lets the agent use its apps)
gradlew testDebugUnitTest                   JVM unit tests, no device needed
```
 
The glasses APK is large (about 180 MB) because the perception models are bundled. Flavors: `air3` (arm64 only) and `phone` (arm64 and x86_64).
 
## How it works
 
- **Shared brain (`source/shared/`)**: `prompts/coach_system.md` and `prompts/safety.md` form the system prompt every turn. `coaches.json` holds the 18 coaches, `forge.json` the mentor builder, `inner_gym.json` the guided tracks, `exercises.json`, `daily_rituals.json`, `daily_tools.json` (reminders, timers, lists, habits, maths, weather, briefing, directions) and `voices.json`. `schema/turn.schema.json` is the contract for what the model returns (`speak`, `hud`, `coach`, `mascot`, plus optional `exercise`, `remember`, `followup_s`, `safety`), and `schema/sensors.schema.json` describes the sensor snapshot sent with each turn.
- **PC app and hub (`source/sim/`)**: `server.py` serves the web UI and an HTTP API; `brain.py` calls the Anthropic Messages API (with `local_llm.py` as the free on-device fallback); `websearch.py` and `knowledge.py` provide web lookup and your books; `tts*.py` generate speech; `fusion.py`, `fnirs_replay.py` and `safety.py` handle sensor fusion, replay of real fNIRS recordings, and safety rules; `pc_agent.py` lets the coach act on the PC. The browser side is in `sim/web/` (3D mentor, lip-sync, eye tracking, perception, explainer animations).
- **Glasses app (`source/android/app`)**: `service/CoachEngine.kt` is the main loop; `brain/` has the Anthropic, hub, local and fallback brains and the safety monitor; `hud/` renders the display; `perception/` and `sensors/` handle on-device vision, audio prosody and BLE sensors; `device/` covers Air3 touchpad input and power management.
- **Tools (`source/tools/`)**: pipelines used to produce assets: `heroforge/` and `heroes_mpfb/` (Blender and MetaHuman mentor builds), `motion/` (animation), `obj3d/` (everyday objects), plus `fetch_deps.py`, `fetch_vision.py` and `make_package.py`.
 
The binding design contract is `source/DESIGN.md`.
 
## Tests
 
From `source/`:
 
```
python sim\tests\test_api.py --no-live
python sim\tests\test_daily.py --no-live
python sim\tests\test_knowledge.py
python sim\tests\test_fnirs.py
python sim\tests\test_lan.py
```
 
The `uitest_*.py` scripts drive the web UI in a browser; the eye-tracking ones need a real GPU. The Android unit tests run with `gradlew testDebugUnitTest`. Pass counts reported in `START HERE.txt` are from the v0.4 release, so rerun them before relying on them for v0.6.
 
## Known limits
 
- Not yet run on a real INMO Air3. Touchpad mapping, display alignment, avatar frame rate, heat and battery need a first on-device check (an input probe screen and logcat scripts are included).
- The Air3 has no eye tracker, fNIRS or heart-rate sensor. On the glasses, gaze is the centre of view. Real eye tracking, fNIRS and heart rate come from external Bluetooth devices, or from the simulator's webcam tracking and recorded-data replay.
- fNIRS mental-load estimation from the real Tufts data is weak (57 to 61 percent against 50 percent chance), so it is treated as a hint.
- Three of the four realistic avatars in `deps/avatars` are licensed for non-commercial use only (see `deps/avatars/LICENSES.txt`). The default `mpfb` avatar is CC0.
- Books must be text PDFs. Scanned PDFs need OCR first.
- It is a coach, not a doctor or therapist. The Safety coach cannot be disabled, and reading other people's expressions or voice tone is off by default and opt-in.
 
