SERO COACH v0.6 - release package (2026-12-08)
==========================================

What is in here
- START HERE.txt            full guide (features, install, settings)
- apk/                      SeroCoach-v0.6-INMO-Air3.apk  = the glasses app (INMO Air3)
                            SeroCoach-Phone-Companion.apk / SeroCoach-v0.6-Phone.apk = phone apps
- models/                   the free on-device AI models the glasses installer copies (Gemma 3n E2B, Qwen 2.5 1.5B)
- source/                   the app's source: sim (PC app / hub), android (glasses app), shared (prompts)
- deps/                     runtime files (web libraries, avatars, vision, fNIRS); clips/ = mentor clips
- live/                     scripts for the LIVE Unreal mentor (NOVA): start, stance, health checks, RESUME_NOTES.md
- voice_styletts2/          NOVA's expressive live voice (StyleTTS2 worker + per-emotion reference clips). Setup: a Python venv
                            with torch (CUDA), the yl4579/StyleTTS2 repo and its LibriTTS checkpoint (see live/RESUME_NOTES.md)

Quick start (PC app): double-click "Start Sero Coach.bat" (needs Python 3.10+). For real AI answers set your own
ANTHROPIC_API_KEY as a Windows user environment variable (no key is included in this package).
Glasses: "Install on Glasses (free offline AI).bat" with the glasses on USB, or install apk/SeroCoach-v0.6-INMO-Air3.apk.

Live Unreal mentor: needs Unreal Engine 5.8 and the SeroMentors Unreal project, which is NOT in this package (too large;
it stays on the original PC). See live/RESUME_NOTES.md.

Not included on purpose: your API key, hub token and settings, chat memory and profile, browser profile, face scans,
caches, build tools (Android SDK, Gradle, JDK - re-downloaded by the build), backups and old APK builds.
