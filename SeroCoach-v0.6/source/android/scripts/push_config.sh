#!/usr/bin/env bash
# Write the hub URL / API settings into Sero Coach on the glasses (DEBUG builds only: ProvisionActivity).
# usage:
#   scripts/push_config.sh --hub http://192.168.1.20:8790 --token <token>   # LAN hub (python sim/server.py --lan prints both)
#   scripts/push_config.sh --hub http://127.0.0.1:8790 --usb             # hub over USB: runs adb reverse tcp:8790 tcp:8790
#   scripts/push_config.sh --key sk-ant-... [--base https://api.anthropic.com] [--model claude-opus-5-5]   # Direct brain
#   options: --brain direct|hub  --air3 auto|on|off  --avatar lifelike|cartoon|canvas  --gaze auto|head|eye_tracker|mock|off
#            --phone-url https://192.168.1.30:8791 --phone-code ABCD-EFGH-IJKL-MNOP (Sero Phone Link)
#            --token none (clear the hub token)  --usb (adb reverse tcp:8790 tcp:8790)
#            --onboarded (skip the phone onboarding: consents camera/mic/body on)  -s SERIAL
# The key is passed as an intent extra over adb (stays on your USB link), stored with EncryptedSharedPreferences,
# never logged. Release builds have no provisioning entry point: use Settings on the device.
set -euo pipefail
PKG=com.serobro.coach
ADB=${ADB:-adb}
command -v "$ADB" >/dev/null 2>&1 || ADB=/c/Temp/serocoach_deps/android-sdk/platform-tools/adb.exe
SERIAL=""; EX=(); USB=0
while [ $# -gt 0 ]; do
  case "$1" in
    -s) SERIAL="$2"; shift 2 ;;
    --hub) EX+=(--es hub_url "$2" --es brain hub); shift 2 ;;
    --token|--hub-token) EX+=(--es hub_token "$2"); shift 2 ;;
    --phone-url) EX+=(--es phone_url "$2"); shift 2 ;;
    --phone-code) EX+=(--es phone_code "$2"); shift 2 ;;
    --usb) USB=1; shift ;;
    --key) EX+=(--es api_key "$2"); shift 2 ;;
    --base) EX+=(--es api_base "$2"); shift 2 ;;
    --model) EX+=(--es model "$2"); shift 2 ;;
    --effort) EX+=(--es effort "$2"); shift 2 ;;
    --brain) EX+=(--es brain "$2"); shift 2 ;;
    --air3) EX+=(--es air3 "$2"); shift 2 ;;
    --avatar) EX+=(--es avatar "$2"); shift 2 ;;
    --gaze) EX+=(--es gaze "$2"); shift 2 ;;
    --hub-tts) EX+=(--es hub_tts "$2"); shift 2 ;;
    --onboarded) EX+=(--ez onboarded true); shift ;;
    *) echo "unknown arg $1"; exit 2 ;;
  esac
done
[ ${#EX[@]} -eq 0 ] && { sed -n 2,14p "$0"; exit 2; }
A() { if [ -n "$SERIAL" ]; then "$ADB" -s "$SERIAL" "$@"; else "$ADB" "$@"; fi; }
# a hub on this PC: tell the user which LAN address the glasses should use
if [ "$USB" = 1 ]; then A reverse tcp:80 tcp:80 >/dev/null; A reverse tcp:8790 tcp:8790 >/dev/null && echo "adb reverse tcp:8790 tcp:8790 (glasses 127.0.0.1:8790 -> this PC)"
else case " ${EX[*]} " in *"hub_url http://127.0.0.1"*|*"hub_url http://localhost"*)
  echo "note: 127.0.0.1 is the glasses themselves; it reaches this PC only with: adb reverse tcp:8790 tcp:8790 (or pass --usb)"; esac; fi
A shell am start -W -n "$PKG/.debug.ProvisionActivity" "${EX[@]}" >/dev/null
sleep 1
A logcat -d -s SeroProvision:I | tail -n 1
