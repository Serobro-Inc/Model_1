# Sero Coach for Android (smartglasses life companion)

**INMO Air3:** setup from unboxing, controls, calibration and troubleshooting are in [INMO_AIR3.md](INMO_AIR3.md).
Build the glasses APK with `assembleAir3Debug` (arm64 only) or the phone/emulator APK with `assemblePhoneDebug`.
Scripts: `scripts/install_air3.(ps1|sh)`, `scripts/push_config.(ps1|sh)`, `scripts/logcat_sero.(ps1|sh)`.

A native Kotlin and Jetpack Compose app. The binding contract is `../DESIGN.md`, sections 2-9.
It runs on Android smartglasses, or on a plain phone that uses mock sensors.

## Build with the portable toolchain (nothing is installed system-wide)

The toolchain is in `C:\Temp\serocoach_deps` (see `ENV.txt`).
Use **Gradle 8.10.2** (`GRADLE_8`), because AGP 8.7 does not support Gradle 9.

```bat
set JAVA_HOME=C:\Temp\serocoach_deps\jdk17_x\jdk-17.0.20.1+1
set ANDROID_HOME=C:\Temp\serocoach_deps\android-sdk
set GRADLE_USER_HOME=C:\Temp\serocoach_deps\gradle-home
rem the network does TLS inspection: trust the Windows certificate store
set GRADLE_OPTS=-Djavax.net.ssl.trustStoreType=Windows-ROOT
set JAVA_TOOL_OPTIONS=-Djavax.net.ssl.trustStoreType=Windows-ROOT

cd C:\Temp\serocoach\android
rem the wrapper (gradlew, gradle/wrapper/gradle-wrapper.jar) is already generated; to regenerate:
C:\Temp\serocoach_deps\gradle\gradle-8.10.2\bin\gradle.bat wrapper --gradle-version 8.10.2
gradlew --no-daemon assembleDebug testDebugUnitTest
```

- `local.properties` points to the portable SDK: `sdk.dir=C\:/Temp/serocoach_deps/android-sdk`.
- `gradle.properties` caps the Gradle JVM at 2 GB.
- The APK is written to `app/build/outputs/apk/debug/app-debug.apk`.
  The debug APK is about 180 MB, because the perception models are bundled.
- Versions: AGP 8.7.3, Kotlin 2.0.21 (Compose compiler plugin), compileSdk/targetSdk 35, minSdk 29, Java 17.

### Shared files copied at build time (`copySharedAssets`, runs before `merge*Assets`)

| Source | Target in APK assets | When it is missing |
|---|---|---|
| `../shared/prompts/*.md, *.json` | `coach_system.md`, `safety.md`, `coaches.json`, `exercises.json`, `daily_rituals.json` | Built-in fallbacks in `core/PromptAssets.kt` (`Fallbacks`) |
| `../shared/schema/*.json` | `schema/` | Not needed at runtime |
| `../sim/web/mascot.js` (+ `three.module.min.js` from there or `serocoach_deps/web`) | `mascot/` | The native Canvas companion is used |
| `serocoach_deps/vision/models/*.tflite, *.task` (`-PseroModelsDir=...`) | `models/` (stored uncompressed) | That perception engine switches off |

To include the larger efficientdet_lite2 detector, add `-PseroAccurateDetector=1`.

## Architecture (`app/src/main/java/com/serobro/coach`)

| Package | What it contains |
|---|---|
| `sensors/` | Flow interfaces: `CameraSource`, `GazeSource`, `FnirsSource`, `HeartSource`, `MotionSource`. `CameraXSource` downscales to 768 px JPEG, sends at most 1 frame per 2 s when idle, captures on demand when spoken to, and feeds perception frames at the budget rate. `AndroidMotionSource` turns the rotation vector into yaw/pitch, the step detector into cadence, and estimates the activity. `MockSources`: synthetic HR/RR, gaze/pupil, fNIRS and motion, with scenarios (calm, stressed, focused, walking, running, driving, tired). `FnirsProcessor` turns HbO/HbR into load, stress and asymmetry. `HealthConnectHeartSource` is a stub. |
| `sensors/ble/` | `GattNotifyClient` (generic GATT, auto-reconnect), `BleHeartRateSource` (0x180D/0x2A37 with RR), `BleGazeSource`, `BleFnirsSource`, `HeartRateParser`, `ParserRegistry` + `PayloadParser` |
| `state/` | `SensorFusion` (section 4 snapshot + derived states), `Baselines` (per-user rolling medians), `MoodFusion`, `GazeCalibration` (5-point affine/homography), `DrivingDetector` (speed > 20 km/h with hysteresis, plus a vehicle heuristic) |
| `perception/` | Section 9: `ObjectDetectorEngine`, `SceneClassifier` (+ deeplab hazards), `GestureEngine` + `GestureCommandMapper`, `HandStressCues`, `PoseEngine` + `PoseLogic`/`RepCounter`, `FaceExpressionEngine` (opt-in), `PersonalObjectMemory`, `TextReader` (ML Kit), `BarcodeReader`, `SoundEngine` (yamnet), `VoiceEmotionAnalyzer` (YIN pitch, energy, rate, jitter/shimmer, pauses, baseline-normalised), `SpeakerGate`, `SocialCueGuard`, `PerceptionBudget`, `PerceptionHub` |
| `brain/` | `CoachBrain`, `AnthropicCoachBrain` (OkHttp SSE, early TTS of `speak`), `TurnParser` (lenient), `PromptBuilder` (placeholder substitution), `GazeAnnotator` (red crosshair), `ProactiveScheduler`, `CoachRouter`, `SafetyMonitor` |
| `memory/` | `EncryptedStore` (AES-256-GCM, Android Keystore key), `Secrets` (EncryptedSharedPreferences API key), `MemoryRepository`, `MemoryLogic` (word-set dedupe like the DeltaV Mentor `learned_add`, keyword retrieval like `learned_for`) |
| `speech/` | `SpeechInput` (on-device recogniser preferred), `SpeechOutput` (per-coach pitch/rate), `WakePhrase` ("Hey <name>") |
| `hud/` | `GlassesHudActivity`, `HudLayout`, `CompanionPlacement` (world-locked 0.9 m right, bottom 35 %, edge arrow), `MascotWebView` + `assets/mascot/index.html` (three.js, `window.SeroBridge`), `CanvasCompanion` (native fallback) |
| `ui/` | Onboarding (consents, privacy, mascot designer, goals), Home, "What my coach knows", Daily rituals, Session log, Settings |
| `service/` | `CoachEngine` (the loop), `CoachForegroundService` (type camera\|microphone\|connectedDevice\|health, computed from the granted permissions), `BootReceiver`, `RitualClock` |

### AI backend

- The request is `POST {base}/v1/messages` with `stream: true` and `model` = `claude-opus-5-5` (configurable).
- Headers: `x-api-key` + `Authorization: Bearer` + `anthropic-version: 2023-06-01`.
- Latency is tuned with `output_config.effort` (default `low`). Thinking is left at the model default.
- `fallbacks: "default"` + `anthropic-beta: server-side-fallback-2026-07-01` is **on by default**.
  It re-runs a declined request on a fallback model. If your endpoint or proxy answers 400, the request is retried once without it.
  You can switch it off in Settings.
- The base URL and the key are set in Settings. The key is stored in EncryptedSharedPreferences.
- To swap the backend, implement `CoachBrain`.

## Phone link (v0.6): mirror the phone and let the agent use its apps

Two APKs: the glasses app (`:app`) and the phone companion **Sero Phone Link** (`:phonelink`, `com.serobro.phonelink`,
plain views, no extra libraries). Build the companion with `gradlew :phonelink:assembleDebug`.

| Piece | Where | What it does |
|---|---|---|
| `LinkService` | phonelink | Foreground service: TLS server on port 8791 + MediaProjection capture (<= 720 px, JPEG) -> `GET /stream.mjpg` |
| `ControlService` | phonelink | AccessibilityService: numbered UI tree (`GET /ui`), `POST /act` open_app / tap / type / scroll / swipe / key / enter, screenshots (Android 11+), red "agent is controlling" banner |
| `LinkTls` | phonelink | EC key in the Android Keystore, self-signed certificate. Pairing code `XXXX-XXXX-XXXX-XXXX` = token + first 8 base32 chars of the certificate's SHA-256 |
| `phone/PhoneLinkClient` | app | OkHttp with that certificate pinned (no CA / host name), token in `X-Sero-Token`. Plain http is refused |
| `phone/PhoneAgent` | app | `DirectPhoneAgent`: Claude tool-use loop (raw OkHttp like `AnthropicCoachBrain`, `claude-opus-5-5`, effort medium, prompt caching). Tools: look_at_screen, open_app, tap, type_text, scroll, press_key, confirm_with_user. `HubPhoneTask`: the same task run by the hub (`POST /api/pc {device: "phonelink"}`) |
| `phone/PhoneController` | app | Phone mode (mirror on the HUD), voice routing, spoken questions/results. The hub runs the task when the coach uses the hub |

Safety: the agent must call `confirm_with_user` (spoken yes/no) before sending, paying, deleting and the like, and the
glasses also block taps on send/pay/delete-like controls and enter-in-a-chat until the user said yes. "Stop" / "cancel"
stops at once without a model call; the temple back swipe stops the task, then leaves phone mode; the phone's
notification has Stop. Password fields are refused. Screen text is treated as untrusted data.

Phone setup: install `SeroCoach-Phone-Companion.apk`, turn on Settings > Accessibility > Sero Phone Link, tap *Start link*
and allow screen sharing (entire screen). Glasses: Settings > Phone link (address + code), or
`scripts\push_config.ps1 -PhoneUrl https://<phone-ip>:8791 -PhoneCode <code>`. Say "phone mode", then e.g.
"open WhatsApp and read my last message"; outside phone mode "on my phone, ..." works too.

## Plugging in a specific pair of glasses

1. **Eye tracker / fNIRS over BLE.** In Settings > Sensors, set *Eye tracker* or *fNIRS* to `REAL`. Then enter:
   - a device name filter, or a MAC address
   - the service UUID and characteristic UUID (`180D`-style short forms work)
   - a payload parser
2. **Write a parser** if the built-in formats don't match:
   ```kotlin
   // e.g. in SeroApp.onCreate()
   ParserRegistry.registerGaze("acme_v2") { bytes, tMs ->
       val bb = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
       val ex = bb.float; val ey = bb.float           // vendor eye vector
       GazeSample(ex, ey, (ex + 1) / 2, (ey + 1) / 2, fixMs = bb.short.toFloat(), pupilMm = bb.get() / 10f, tMs = tMs)
   }
   ParserRegistry.registerFnirs("acme_fnirs") { bytes, tMs -> /* -> FnirsSample(hbo, hbr, leftIdx, rightIdx, tMs) */ null }
   ```
   - If the device computes load, stress and asymmetry itself, fill those fields in the parser. `FnirsProcessor` then passes them through.
   - Built-in gaze formats: `float_xy_fix_pupil` (float32 eye vector, fix ms, pupil mm, confidence) and `uint16_norm_xy` (already in camera-frame coordinates).
   - Built-in fNIRS format: `int16_hbo_hbr` (channel count N, then N HbO values and N HbR values in 0.01 µM; channels 0..N/2-1 are taken as the left PFC).
3. **Calibrate.** Start the coach, then use Settings > *Calibrate gaze*. A 5-point target routine runs on the HUD and stores the eye-to-camera mapping.
4. **Other transports** (USB serial, vendor SDK): implement `GazeSource` / `FnirsSource` as a `Flow` and select it in `CoachEngine.start`.
5. **Display registration.** `AppSettings.hudCalibration` is a 3x3 camera-to-display mapping (identity by default). Fit it with `PointFit.homography` from 4 or more targets for your optics. Also set the display FOV in Settings.

## Privacy

- **Camera frames:** processed in memory and dropped. Never written to disk.
  At most one annotated JPEG goes to the AI per turn.
  Privacy pause works three ways: say "privacy pause", hold an open palm for 1 s, or press the button. It unbinds the camera and clears all vision state.
  The camera indicator is shown on the HUD, and the persistent notification says the coach is on.
- **Strangers:** no face recognition and no face embeddings. Face expressions and other people's voice tone are only used as a **Social cue assistant**. It is:
  - off by default and explicit opt-in
  - automatically off in the contexts you list (default: work, school)
  - aggregate, worded "seems", and never stored or logged
- **Local storage:** memory, profile, baselines, taught objects (embeddings) and logs live in `filesDir/vault`. Everything there is AES-GCM encrypted with a non-exportable Keystore key.
  Backup and device transfer are disabled.
  Settings has *Export all* (JSON via the share sheet) and *Delete everything*, which also deletes the Keystore key and the API key.
- **Never stored:** the memory store rejects passwords, card numbers and similar sensitive data.
- **Driving** (speed > 20 km/h, or the vehicle heuristic): no visuals, and at most one short safety sentence. Say "I'm a passenger" to lift it.
- **Safety coach:** cannot be disabled. Local `SafetyMonitor` rules (crisis language, medical red flags, resting-HR extremes, vehicle/fire hazards) run even offline.

## Tests

Run `gradlew testDebugUnitTest`. These are pure JVM tests, with no device needed: 95 tests in 16 classes. They cover:

- sensor fusion and derived states, rolling-median baselines, mood fusion
- gaze calibration fit, driving detector
- lenient turn parsing, SSE parsing, history normalisation, prompt placeholders, router and locked safety coach
- proactive scheduler limits, safety rules, BLE HR / gaze / fNIRS parsers
- memory dedupe and retrieval
- prosody (YIN on synthetic tones and noise, pauses, baseline-relative arousal, speaker gate)
- gesture-to-command hold timing, emotion guardrails, cosine / personal objects
- HUD layout, companion placement, wake phrase, hazards, perception budget, rep counter

## Hardware-specific open points

- Vendor GATT UUIDs and byte formats for the eye tracker and fNIRS: plug in through `ParserRegistry`.
- `HealthConnectHeartSource` is a stub: add `androidx.health.connect:connect-client` and the `READ_HEART_RATE` permission.
- The display FOV and the camera-to-display homography for the target optics.
- A recording LED: drive it from `HudState.cameraActive` through the vendor SDK.
- Hand ownership ("user" vs "other") is a size/position heuristic. Glasses with a downward hand camera should set it directly.
