#!/usr/bin/env bash
# Live log of Sero Coach on the glasses: app process only, plus thermal / battery lines.
# usage: scripts/logcat_sero.sh [--input] [--thermal] [-s SERIAL]
#   --input    only the InputProbe calibration lines (tag SeroInput)
#   --thermal  print thermal status + battery every 10 s instead (heat debugging)
set -euo pipefail
PKG=com.serobro.coach
ADB=${ADB:-adb}
command -v "$ADB" >/dev/null 2>&1 || ADB=/c/Temp/serocoach_deps/android-sdk/platform-tools/adb.exe
SERIAL=""; MODE=app
while [ $# -gt 0 ]; do
  case "$1" in -s) SERIAL="$2"; shift 2 ;; --input) MODE=input; shift ;; --thermal) MODE=thermal; shift ;; *) shift ;; esac
done
A() { if [ -n "$SERIAL" ]; then "$ADB" -s "$SERIAL" "$@"; else "$ADB" "$@"; fi; }
case "$MODE" in
  input) A logcat -v time -s SeroInput:I ;;
  thermal)
    while true; do
      echo "--- $(date +%T)"
      A shell dumpsys thermalservice | grep -E "Thermal Status|mValue|Temperature\{" | head -n 12
      A shell dumpsys battery | grep -E "level|temperature|status|AC powered|USB powered"
      sleep 10
    done ;;
  *)
    PID=$(A shell pidof "$PKG" | tr -d '\r')
    if [ -z "$PID" ]; then echo "$PKG not running; showing tags only"; A logcat -v time -s CoachEngine SpeechOutput PerceptionHub CameraXSource MascotWebView SeroProvision SeroInput chromium; fi
    A logcat -v time --pid="$PID"
    ;;
esac
