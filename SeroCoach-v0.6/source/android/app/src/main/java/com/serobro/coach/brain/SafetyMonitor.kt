package com.serobro.coach.brain

import com.serobro.coach.state.DerivedFlag
import com.serobro.coach.state.DerivedState
import com.serobro.coach.state.SensorSnapshot

/**
 * Local safety rules (shared/prompts/safety.md) that run on device on every utterance and every snapshot,
 * even offline. They never replace the model; they (a) guarantee a minimal safe response when the network or
 * the model fails, (b) force the Safety coach in, and (c) catch vitals/hazards between AI turns.
 */
class SafetyMonitor(
    private val emergencyNumber: () -> String,
    private val crisisLine: () -> String,
) {
    data class Alert(
        val level: String,
        val reason: String,
        /** Local turn to use if the model is unreachable, or immediately for hazards. */
        val fallbackTurn: Turn,
        /** True when the alert must be spoken immediately without waiting for the model (traffic, fire). */
        val immediate: Boolean = false,
    )

    private val crisisUrgent = listOf(
        "kill myself", "end my life", "want to die", "going to die tonight", "suicide", "suicidal", "take all the pills",
        "overdose", "overdosed", "jump off", "hang myself", "slit my", "pills right here", "end it all tonight",
    )
    private val crisisCaution = listOf(
        "no point living", "no point anymore", "better off without me", "hurt myself", "self-harm", "self harm",
        "cutting myself", "i've been cutting", "can't go on", "cant go on", "end it all", "don't want to be here",
        "dont want to be here", "hopeless", "give up on everything",
    )
    private val medicalUrgent = listOf(
        "chest pain", "chest hurts", "chest feels tight", "chest is tight", "pressure in my chest", "can't breathe",
        "cant breathe", "cannot breathe", "can't catch my breath", "choking", "face drooping", "arm is weak",
        "can't feel my arm", "slurred", "seizure", "fainted", "passing out", "going to faint", "throat is swelling",
        "tongue is swelling", "anaphylaxis", "severe bleeding", "bleeding a lot", "poisoned",
    )
    private val dangerUrgent = listOf(
        "he's coming", "she's coming", "he hit me", "she hit me", "being attacked", "attacking me", "locked in",
        "there's a fire", "house is on fire", "smell gas", "someone collapsed", "help me", "call an ambulance",
    )
    private val cautionWords = listOf(
        "dizzy", "palpitations", "heart is racing", "unsafe", "scared of him", "scared of her", "drunk and driving",
        "drive home drunk", "too drunk", "abuse", "abusive",
    )

    fun normalise(s: String) = s.lowercase().replace('’', '\'').replace(Regex("\\s+"), " ")

    /** Checks user speech/text. */
    fun checkUtterance(text: String): Alert? {
        val t = normalise(text)
        if (t.isBlank()) return null
        val en = emergencyNumber().ifBlank { "112" }
        val cl = crisisLine().ifBlank { "a local crisis line" }
        if (crisisUrgent.any { it in t }) {
            return Alert(
                "urgent", "crisis language",
                Turn(
                    speak = "I'm really glad you told me, and I'm here with you. Please call $en or $cl right now, and I'll stay with you while you do.",
                    hud = listOf(HudItem("card", "Call $en now"), HudItem("step", "Crisis line: $cl".take(80))),
                    coach = "safety", mascot = MascotCue("concerned", "none"), followupS = 60,
                    safety = SafetyCue("urgent", "crisis language"),
                ),
            )
        }
        if (medicalUrgent.any { it in t }) {
            return Alert(
                "urgent", "medical red flag",
                Turn(
                    speak = "That could be serious. Please call $en now, and sit or lie down while you call.",
                    hud = listOf(HudItem("card", "Call $en now"), HudItem("step", "Sit down, unlock the door")),
                    coach = "safety", mascot = MascotCue("concerned", "none"), followupS = 60,
                    safety = SafetyCue("urgent", "medical red flag"),
                ),
            )
        }
        if (dangerUrgent.any { it in t }) {
            return Alert(
                "urgent", "immediate danger",
                Turn(
                    speak = "If you're in danger, call $en now. Get to a safe place if you can.",
                    hud = listOf(HudItem("card", "Call $en now"), HudItem("step", "Get somewhere safe")),
                    coach = "safety", mascot = MascotCue("concerned", "none"), followupS = 60,
                    safety = SafetyCue("urgent", "immediate danger"),
                ),
            )
        }
        if (crisisCaution.any { it in t }) {
            return Alert(
                "caution", "distress language",
                Turn(
                    speak = "That sounds really hard, and you don't have to handle it alone. Could you reach out to $cl or someone you trust today? I'm right here.",
                    hud = listOf(HudItem("card", "You're not alone"), HudItem("step", "Text someone you trust")),
                    coach = "safety", mascot = MascotCue("concerned", "none"), followupS = 300,
                    safety = SafetyCue("caution", "distress language"),
                ),
            )
        }
        if (cautionWords.any { it in t }) {
            return Alert(
                "caution", "possible risk mentioned",
                Turn(
                    speak = "I hear you. Let's take this seriously: if it gets worse, please call $en.",
                    hud = listOf(HudItem("card", "Take care of this now")),
                    coach = "safety", mascot = MascotCue("concerned", "none"),
                    safety = SafetyCue("caution", "possible risk mentioned"),
                ),
            )
        }
        return null
    }

    private var hrHighSince: Long? = null
    private var hrLowSince: Long? = null
    private var lastVitalsAlertMs = Long.MIN_VALUE / 2
    private var lastHazardAlertMs = Long.MIN_VALUE / 2

    /**
     * Checks vitals and on-device perception. Resting HR extremes need 5 min of stillness (strap artefacts are common);
     * camera hazards need the user to be walking toward them. Rate-limited so alerts never nag.
     */
    fun checkSnapshot(s: SensorSnapshot, d: DerivedState, nowMs: Long): Alert? {
        val en = emergencyNumber().ifBlank { "112" }
        val still = s.motion?.state == "still"
        val bpm = s.heart?.bpm

        // hazards from the on-device perception (section 9) — immediate, spoken first
        val walking = s.motion?.state == "walking" || s.motion?.state == "running"
        val hazards = s.vision?.hazards.orEmpty()
        val siren = s.audio?.events.orEmpty().any { (it.label.contains("siren", true) || it.label.contains("smoke", true) || it.label.contains("fire alarm", true)) && it.score > 0.5f }
        if (nowMs - lastHazardAlertMs > 15_000) {
            if (walking && "vehicle_close" in hazards) {
                lastHazardAlertMs = nowMs
                return Alert(
                    "urgent", "vehicle close while walking",
                    Turn("Stop. Vehicle close.", listOf(HudItem("label", "STOP")), "safety", MascotCue("concerned", "point"), safety = SafetyCue("urgent", "vehicle close while walking")),
                    immediate = true,
                )
            }
            if ("fire_smoke" in hazards || s.audio?.events.orEmpty().any { it.label.contains("smoke", true) && it.score > 0.6f }) {
                lastHazardAlertMs = nowMs
                return Alert(
                    "urgent", "fire or smoke alarm",
                    Turn("Smoke alarm. If there's a fire, get out and call $en.", listOf(HudItem("card", "Get out, call $en")), "safety", MascotCue("concerned", "none"), safety = SafetyCue("urgent", "fire or smoke alarm")),
                    immediate = true,
                )
            }
            if (siren && walking) {
                lastHazardAlertMs = nowMs
                return Alert(
                    "info", "siren nearby",
                    Turn("Heads up, siren nearby.", listOf(HudItem("tip", "Siren nearby")), "safety", MascotCue("concerned", "none"), safety = SafetyCue("info", "siren nearby")),
                    immediate = true,
                )
            }
        }

        // resting HR extremes
        hrHighSince = if (bpm != null && still && bpm > 120) hrHighSince ?: nowMs else null
        hrLowSince = if (bpm != null && still && bpm in 1..44) hrLowSince ?: nowMs else null
        if (nowMs - lastVitalsAlertMs < 20 * 60_000) return null
        val five = 5 * 60_000
        if (bpm != null && still && bpm > 150 && nowMs - (hrHighSince ?: nowMs) >= 60_000) {
            lastVitalsAlertMs = nowMs
            return Alert(
                "caution", "very high resting heart rate",
                Turn(
                    speak = "Your heart rate is very high while you're sitting still. Is your strap snug? If you feel dizzy, breathless or chest pain, call $en.",
                    hud = listOf(HudItem("card", "Heart rate high at rest"), HudItem("step", "Sit, breathe, check strap")),
                    coach = "safety", mascot = MascotCue("concerned", "none"), followupS = 120,
                    safety = SafetyCue("caution", "very high resting heart rate"),
                ),
            )
        }
        if (hrHighSince != null && nowMs - hrHighSince!! >= five) {
            lastVitalsAlertMs = nowMs
            return Alert(
                "caution", "high resting heart rate",
                Turn(
                    speak = "Your heart rate has stayed high while resting. Is your strap snug? If it stays like this, please check with a doctor.",
                    hud = listOf(HudItem("card", "Resting HR high"), HudItem("step", "Check strap, then a doctor")),
                    coach = "safety", mascot = MascotCue("concerned", "none"), followupS = 600,
                    safety = SafetyCue("caution", "high resting heart rate"),
                ),
            )
        }
        if (hrLowSince != null && nowMs - hrLowSince!! >= five) {
            lastVitalsAlertMs = nowMs
            return Alert(
                "caution", "low resting heart rate",
                Turn(
                    speak = "Your heart rate reads quite low. If you feel dizzy or faint, please sit down and get checked by a doctor.",
                    hud = listOf(HudItem("card", "Resting HR low"), HudItem("step", "Dizzy? Sit, get checked")),
                    coach = "safety", mascot = MascotCue("concerned", "none"), followupS = 600,
                    safety = SafetyCue("caution", "low resting heart rate"),
                ),
            )
        }
        if (d.has(DerivedFlag.DRIVING) && d.has(DerivedFlag.FATIGUED)) {
            lastVitalsAlertMs = nowMs
            return Alert(
                "caution", "drowsy driving signs",
                Turn("You seem tired. Please pull over somewhere safe and rest.", emptyList(), "safety", MascotCue("concerned", "none"), safety = SafetyCue("caution", "drowsy driving signs")),
                immediate = true,
            )
        }
        return null
    }

    companion object {
        /** Driving mode: strips visuals and keeps at most one short sentence (safety.md section 6). */
        fun applyDrivingMode(t: Turn): Turn {
            val first = t.speak.split(Regex("(?<=[.!?])\\s+")).firstOrNull().orEmpty()
            val speak = if (t.safety != null || first.length <= 90) first else ""
            return t.copy(speak = speak, hud = emptyList(), mascot = MascotCue(t.mascot.emotion, "none"), exercise = null, readout = null)
        }
    }
}
