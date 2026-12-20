#!/usr/bin/env bash
# Install Sero Coach on an INMO Air3 (or any Android device) over adb, grant permissions, launch the HUD.
# usage: scripts/install_air3.sh [path/to/app.apk] [-s SERIAL] [--phone] [--no-launch] [--usb-hub]
#   --usb-hub (alias -UseUsbHub): adb reverse tcp:8790 tcp:8790 + push hub URL http://127.0.0.1:8790 (Hub brain over USB, debug builds)
# Default APK: app/build/outputs/apk/air3/debug/app-air3-debug.apk (build: gradle assembleAir3Debug)
set -euo pipefail
cd "$(dirname "$0")/.."

PKG=com.serobro.coach
APK=""
SERIAL=""
LAUNCH=1
FLAVOR=air3
USBHUB=0
while [ $# -gt 0 ]; do
  case "$1" in
    -s) SERIAL="$2"; shift 2 ;;
    --phone) FLAVOR=phone; shift ;;
    --no-launch) LAUNCH=0; shift ;;
    --usb-hub|-UseUsbHub) USBHUB=1; shift ;;
    *.apk) APK="$1"; shift ;;
    *) echo "unknown arg $1"; exit 2 ;;
  esac
done
[ -z "$APK" ] && APK="app/build/outputs/apk/$FLAVOR/debug/app-$FLAVOR-debug.apk"

ADB=${ADB:-adb}
if ! command -v "$ADB" >/dev/null 2>&1; then
  for c in "$ANDROID_HOME/platform-tools/adb" "/c/Temp/serocoach_deps/android-sdk/platform-tools/adb.exe"; do
    [ -x "$c" ] && ADB="$c" && break
  done
fi
command -v "$ADB" >/dev/null 2>&1 || [ -x "$ADB" ] || { echo "adb not found (set ADB=/path/to/adb)"; exit 1; }
A() { if [ -n "$SERIAL" ]; then "$ADB" -s "$SERIAL" "$@"; else "$ADB" "$@"; fi; }

[ -f "$APK" ] || { echo "APK not found: $APK (build it first)"; exit 1; }

echo "== devices"
"$ADB" devices -l
n=$("$ADB" devices | awk 'NR>1 && $2=="device"' | wc -l)
if [ -z "$SERIAL" ] && [ "$n" -ne 1 ]; then
  echo "Need exactly one authorised device (found $n). Use -s SERIAL. 'unauthorized' = accept the USB debugging prompt on the glasses."; exit 1
fi
MODEL=$(A shell getprop ro.product.model | tr -d '\r')
SDK=$(A shell getprop ro.build.version.sdk | tr -d '\r')
ABI=$(A shell getprop ro.product.cpu.abi | tr -d '\r')
echo "== device: $MODEL  (API $SDK, $ABI)"
[ "$MODEL" = "IMA301" ] || echo "   note: not an INMO Air3 (IMA301); installing anyway"
if [ "$FLAVOR" = air3 ] && [ "$ABI" != "arm64-v8a" ]; then echo "   the air3 APK is arm64-v8a only; use --phone for $ABI"; exit 1; fi

echo "== install $(du -h "$APK" | cut -f1) $APK"
A install -r -g "$APK" || A install -r "$APK"

echo "== permissions"
for p in RECORD_AUDIO CAMERA POST_NOTIFICATIONS BLUETOOTH_CONNECT BLUETOOTH_SCAN ACTIVITY_RECOGNITION BODY_SENSORS; do
  A shell pm grant "$PKG" "android.permission.$p" 2>/dev/null && echo "   granted $p" || echo "   (skip $p)"
done
A shell appops set "$PKG" SYSTEM_ALERT_WINDOW allow && echo "   appops SYSTEM_ALERT_WINDOW allow"
A shell appops set "$PKG" SCHEDULE_EXACT_ALARM allow 2>/dev/null && echo "   appops SCHEDULE_EXACT_ALARM allow (reminders on time)" || true
# keep the coach alive in the background (foreground service + no battery optimisation kill)
A shell dumpsys deviceidle whitelist +"$PKG" >/dev/null 2>&1 && echo "   battery optimisation: exempt" || true

if [ "$USBHUB" = 1 ]; then
  echo "== USB hub"
  A reverse tcp:80 tcp:80 >/dev/null; A reverse tcp:8790 tcp:8790 >/dev/null && echo "   adb reverse tcp:8790 tcp:8790 (glasses 127.0.0.1:8790 -> this PC; re-run after replugging)"
  if A shell am start -W -n "$PKG/.debug.ProvisionActivity" --es hub_url http://127.0.0.1:8790 --es brain hub >/dev/null; then
    echo "   hub URL http://127.0.0.1:8790, brain = hub (start the hub on this PC: python sim/server.py)"
  else echo "   (provisioning needs a debug build; set the hub URL in Settings)"; fi
fi

if [ "$LAUNCH" = 1 ]; then
  echo "== launch"
  A shell am start -n "$PKG/.ui.MainActivity" >/dev/null
  echo "   Phone-style setup UI opened. Open 'Sero HUD' from the launcher (or: adb shell am start -n $PKG/.hud.GlassesHudActivity)."
fi
if [ "$USBHUB" = 1 ]; then echo "done."; else
  echo "done. Next: scripts/push_config.sh --hub http://<pc-ip>:8790 --token <token>   (or --usb-hub here, or --key sk-... for Direct mode)"; fi
