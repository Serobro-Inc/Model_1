# Sero Coach on the INMO Air3 smartglasses

This guide takes you from unboxing to a working coach on the glasses.
The device profile is in `../DESIGN.md` section 11.

## 1. What you need

- INMO Air3 (model `IMA301`, Android 14), charged.
- A USB-C data cable and a PC with `adb`.
  The portable copy is `C:\Temp\serocoach_deps\android-sdk\platform-tools\adb.exe`.
- The APK: `app\build\outputs\apk\air3\debug\app-air3-debug.apk`.
  Build it with `bash C:\Temp\serocoach_deps\run_gradle.sh assembleAir3Debug`.
- Pick one brain:
  - **Hub mode (recommended):** a PC or phone on the same Wi-Fi runs the Sero hub (`sim/server.py`).
    The hub holds the API key and provides web search, the neural voice and the daily tools.
  - **Direct mode:** an Anthropic API key stored on the glasses.
    Web search and the daily tools then run on the glasses.

## 2. First boot and developer mode

1. Power on and finish the Android setup. Connect to Wi-Fi.
2. Turn off auto-wake while charging (INMO settings).
   Otherwise the glasses wake up and heat up on the charger.
3. Open **Settings > About device** and tap **Build number** 7 times.
4. Open **Settings > System > Developer options** and turn on **USB debugging**.
5. Plug the glasses into the PC. Put them on and accept the "Allow USB debugging?" prompt.
   Tick "Always allow".
6. On the PC, run `adb devices`. The output should show `YM00...  device`.
   - `unauthorized` means the prompt was not accepted yet.
   - A message like `adb server version (40) doesn't match` is harmless.

## 3. Install

PowerShell:
```powershell
cd C:\Temp\serocoach\android
powershell -ExecutionPolicy Bypass -File scripts\install_air3.ps1
```
Git Bash:
```bash
cd /c/Temp/serocoach/android && scripts/install_air3.sh
```

The script does the following:
- checks that exactly one authorised device is connected and that it is arm64;
- runs `adb install -r -g`;
- grants RECORD_AUDIO, CAMERA, POST_NOTIFICATIONS, BLUETOOTH_CONNECT/SCAN, ACTIVITY_RECOGNITION and BODY_SENSORS;
- sets `appops SYSTEM_ALERT_WINDOW allow` and `appops SCHEDULE_EXACT_ALARM allow`, so reminders fire on time;
- exempts the app from battery optimisation;
- opens the setup screen.

## 4. Configure without typing on the glasses

The **debug** build has a provisioning entry point.

### Hub mode

The hub binds `127.0.0.1` by default.
Pick one of two ways to connect.

**A. USB (recommended).**
No token and no rebuild needed.
1. On the PC, start the hub normally: `python sim\server.py` (or `Start Sero Coach.bat`).
2. Install and connect in one step:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install_air3.ps1 -UseUsbHub
   ```
   This runs `adb reverse tcp:8790 tcp:8790`.
   It also sets the hub URL `http://127.0.0.1:8790` and brain = hub.
   Git Bash: `scripts/install_air3.sh --usb-hub`.
   Already installed? Run `scripts\push_config.ps1 -Hub http://127.0.0.1:8790 -Usb`.
3. Run `adb reverse` again after you replug the cable.

**B. Wi-Fi (LAN hub).**
1. On the PC, start the hub in LAN mode:
   ```powershell
   python sim\server.py --lan
   ```
   - Or with the launcher: `set SERO_LAN=1`, then `"Start Sero Coach.bat"`.
     The .bat does not forward a `--lan` argument, so use the variable.
   - It prints `http://<pc-ip>:8790` and a pairing token.
   - The token is stored in `sim\data\hub_token.txt`.
   - Allow port 8790 in the Windows firewall (private network).
2. Build with the hub IP so that Android allows plain http to it:
   ```bash
   bash C:\Temp\serocoach_deps\run_gradle.sh assembleAir3Debug -PseroHubHost=192.168.1.20
   ```
   - By default, cleartext http is allowed only to `127.0.0.1` and `localhost`.
   - Android cannot allow "all private IPs".
   - A host given with `-PseroHubHost` (comma-separated for several) is added to the network security config.
3. Copy the URL and token into the glasses:
   ```powershell
   scripts\push_config.ps1 -Hub http://192.168.1.20:8790 -HubToken <token> -Onboarded
   ```
   - Or type them in **Settings > Brain > Sero hub URL / Hub pairing token**.
   - The token is stored encrypted, like the API key.
   - It is sent as `X-Sero-Token`, only to the hub's host and port.
   - It is never sent to web search or other hosts.
   - `-HubToken none` clears it.

### Direct mode
```powershell
scripts\push_config.ps1 -Key sk-ant-... -Onboarded          # optional: -Base https://your-proxy  -Model claude-opus-5-5
```

More details:
- `-Onboarded` skips the phone-style onboarding. It also switches on the camera, microphone and body-data consents (developer convenience).
- To review the consents, open **Sero Coach > Settings > Consent** on the glasses.
- The key and the hub token are stored with EncryptedSharedPreferences and are never logged.
- Release builds have no provisioning entry point. There, use Settings.
- Set the home city in **Settings > Goals and values**. Weather, the briefing, directions and the time zone use it.

## 5. Start

- Open **Sero HUD** from the launcher. You can also start it with:
  ```
  adb shell am start -n com.serobro.coach/.hud.GlassesHudActivity
  ```
- The HUD is full-screen black, which is see-through on the waveguide. It is landscape and stays on.
- The coach runs as a foreground service. A notification shows while it is running.

## 6. First-run calibration (head gaze)

The Air3 has no eye tracker. The gaze point is the small reticle in the display centre, so you aim by turning your head.
The camera sits beside the display, so align the two once:

1. Swipe down on the temple to open the menu. Choose **Align head-gaze**, or use **Settings > Glasses > Align head-gaze**.
2. Look *through the red dot* at a small, distinct object 2-5 m away.
3. A camera thumbnail with a red cross appears at the top right.
   Swipe forward/back/up/down until the cross sits on the same object.
4. Tap to confirm. Repeat for the left and right dots, which also fixes the scale.
   **Back** finishes early; the centre dot alone already fixes the offset.

The result is saved, and **Reset alignment** clears it.
Before alignment the app assumes a 78 degree camera FOV. You can change that in Settings.

A BLE eye tracker still works: set **Gaze point** to "BLE eye tracker" and configure it under Sensors.

## 7. Controls cheat sheet (right temple touchpad)

| Gesture | Action |
|---|---|
| Tap | Talk. Tap again to stop listening or stop the coach speaking |
| Hold (about 0.5 s) | Hold-to-talk: speak while holding, release to send |
| Double tap | "What am I looking at?" (sends a 1024 px frame) |
| Swipe forward / back | Next / previous HUD card (or menu item) |
| Swipe up | Dismiss the cards |
| Swipe down | Quick menu: Talk, What am I looking at, Privacy pause, Align head-gaze, 60 s breathing, Close |
| Back | Close the menu, stop speech or listening, otherwise leave the HUD |
| Volume / Home / Power | Unchanged (system) |
| Voice | "Hey Sero ..." (your mascot's name) when the wake phrase is on |

INMO Ring 3 / Touchpad: pointer taps and swipes work the same way, and the scroll wheel moves between cards. Media next/previous keys move between cards too.

If a forward swipe goes to the *previous* card, turn on **Settings > Glasses > Swap swipe direction**.
If holding never triggers hold-to-talk, set **Talk key** to "tap toggles only".
Some firmware sends no key-up; the app detects this by itself and switches to tap-toggle.

### Input probe (debug build)

Run `adb shell am start -n com.serobro.coach/.debug.InputProbeActivity`. Every key and motion event appears on screen and in logcat (`scripts/logcat_sero.sh --input`): key code, scan code, repeat count, hold time and source device, plus what the Sero mapping would do with it. Press Back twice quickly to exit.
Please record tap, hold 2 s, double tap and the four swipes for the "open points" list below.

## 8. What runs where

| On the glasses | Cloud / hub |
|---|---|
| sensors, head gaze, on-device perception (CPU / XNNPACK; the GPU drives the waveguide), HUD, avatar (WebGL, 30 fps, 1 avatar), speech recognition, reminders and timers | the coach LLM (`claude-opus-5-5`), web search (hub mode), neural voice (hub `/api/tts`), daily tools (hub mode) |

In Direct mode, `web_search` / `fetch_page` and the 13 daily tools run on the glasses:
reminders, timers, lists, habits, calc, convert, weather, briefing and directions.
They go through an SSRF-guarded HTTP client.

## 9. Heat and battery

The Air3 has a 660 mAh battery, which lasts 1.5-2 h under load. Skin temperatures of 37-46 °C are normal.
The **heat and battery governor** (Settings > Glasses) watches the thermal status and the battery:

| State | What changes | HUD chip |
|---|---|---|
| moderate heat, battery < 30 %, battery saver | perception at 50 %, camera 2 fps, avatar 24 fps, nudges 1.5x less often | `WARM · LITE` / `BATTERY 25%` |
| severe heat, battery < 15 %, battery temperature >= 44 °C | perception at 25 %, face/pose paused, avatar 15 fps, nudges 2x less often | `HOT · LITE` / `BATTERY 12% · LITE` |
| critical | optional perception stopped, avatar replaced by the light Canvas figure | `HOT · PAUSED` |

Recovery waits 60 s, so the HUD doesn't flicker.

Tips:
- **Privacy pause** (menu, or "privacy pause") stops the camera completely. It is the biggest single saving.
- Settings > Companion **canvas** uses less power than **lifelike**.
- A 5000 mAh power bank adds about 3 h.
- To watch the temperature live, run `scripts/logcat_sero.sh --thermal`.

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| `adb devices` is empty | Use a data cable (not a charge-only cable). Turn on USB debugging. Try another port. |
| `INSTALL_FAILED_NO_MATCHING_ABIS` | You installed the `phone` APK on an x86 emulator, or the `air3` APK on a non-arm64 device. Pick the right flavor. |
| HUD shows "offline" | Hub URL not reachable from the glasses (firewall, wrong IP), or no API key in Direct mode. Check with `scripts/logcat_sero.sh`. |
| No voice | Settings > Brain > "Human voice from the hub" needs the hub. Otherwise the best installed Android voice is used. Install Google Speech Services voices for neural quality. Check the media volume. |
| Robotic voice | Use the hub's neural TTS, or install a "network" / very-high-quality voice in Android TTS settings. |
| No 3D avatar | WebGL failed or the avatar is still loading (it can take up to 25 s the first time). The app falls back to the cartoon, then to the Canvas figure. |
| Reminder late | Grant exact alarms (`adb shell appops set com.serobro.coach SCHEDULE_EXACT_ALARM allow`). Keep the battery optimisation exemption. |
| Glasses hot | See section 9. Use privacy pause when you don't need vision. |
| Swipes reversed / hold doesn't work | Section 7: swap swipe direction, set Talk key to "tap toggles only", use the input probe. |

## 11. Builds

| Flavor | ABIs | Use |
|---|---|---|
| `air3` (default) | arm64-v8a | INMO Air3 (`assembleAir3Debug`) |
| `phone` | arm64-v8a + x86_64 | phones and the emulator (`assemblePhoneDebug`) |

The build ships these assets:
- the perception models listed in `build.gradle.kts`, stored uncompressed (noCompress tflite/task/bin/litertlm);
- the lifelike renderer: `sim/web/lifelike.js`, TalkingHead (MIT), three.js 0.186.1 (MIT), and ONE default avatar, `mpfb.glb` (CC0).
  Its textures are resized to 1024 px by the `optimizeAvatar` task (`-PseroAvatarTex=0` keeps the originals).
- `walking.fbx`.

`-PseroAllAvatars` adds the non-commercial prototype avatars, which must never ship commercially.
