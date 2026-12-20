package com.serobro.coach.hud

import com.serobro.coach.brain.HudItem
import com.serobro.coach.brain.Point
import com.serobro.coach.core.BreathPattern
import kotlin.math.abs
import kotlin.math.atan2

/** Everything the glasses HUD renders. Produced by CoachEngine, consumed by GlassesHudActivity. */
data class HudState(
    val items: List<TimedHudItem> = emptyList(),
    val caption: String = "",
    val coachId: String = "main",
    val coachName: String = "Sero",
    val emotion: String = "calm",
    val gesture: String = "none",
    val pointAt: Point? = null,
    val exercise: ExerciseRun? = null,
    val safetyLevel: String? = null,
    val emergencyNumber: String = "112",
    val driving: Boolean = false,
    val privacyPaused: Boolean = false,
    val cameraActive: Boolean = false,
    val listening: Boolean = false,
    val speaking: Boolean = false,
    val thinking: Boolean = false,
    val handoff: HandoffAnim? = null,
    val error: String? = null,
    val gaze: Point? = null,
    val calibrating: Int? = null,
    /** HUD state readout line under the mentor (turn.readout), with its expiry. */
    val readout: String? = null,
    val readoutUntilMs: Long = 0,
    // ---- v0.2 / INMO Air3 ----
    /** Progress line from the brain ("searching: ...", "reading: bbc.com", "rephrasing"). */
    val status: String? = null,
    /** Pages the last answer used (sources chip), with expiry. */
    val sources: List<com.serobro.coach.brain.Source> = emptyList(),
    /** v0.6 explainer scene JSON for the WebView (null = none), its id (changes per turn) and the sentence being spoken. */
    val visualJson: String? = null,
    val visualId: Long = 0,
    val visualStep: Int = 0,
    val sourcesUntilMs: Long = 0,
    /** Gaze = head-pointing reticle (no eye tracker). */
    val headGaze: Boolean = false,
    /** Thermal / battery chip text when throttled. */
    val powerChip: String? = null,
    /** Avatar fps cap from the power governor (0 = Canvas figure). */
    val avatarFps: Int = 30,
    /** Card the temple swipes point at. */
    val focusIndex: Int = 0,
    val menuOpen: Boolean = false,
    val menuIndex: Int = 0,
    /** Head-gaze alignment step index or null, cross position in the camera thumbnail, latest thumbnail JPEG. */
    val aligning: Int? = null,
    val alignMarker: Point? = null,
    val alignPreview: ByteArray? = null,
)

data class TimedHudItem(val item: HudItem, val untilMs: Long)

data class HandoffAnim(val coachId: String, val name: String, val entering: Boolean, val startMs: Long, val color: Long, val archetype: String)

data class ExerciseRun(
    val type: String,
    val title: String,
    val startMs: Long,
    val secs: Int,
    val pattern: BreathPattern?,
    val currentHud: String,
) {
    /** Breathing phase (0 inhale, 1 hold, 2 exhale, 3 hold-after) and progress 0..1 within it, or null. */
    fun breathPhase(nowMs: Long): Pair<Int, Float>? {
        val p = pattern ?: return null
        val phases = intArrayOf(p.inhale, p.hold, p.exhale, p.holdAfter)
        val cycle = phases.sum()
        if (cycle <= 0) return null
        val t = ((nowMs - startMs) / 1000f) % cycle
        var acc = 0f
        for (i in phases.indices) {
            val d = phases[i].toFloat()
            if (d <= 0f) continue
            if (t < acc + d) return i to ((t - acc) / d)
            acc += d
        }
        return 0 to 0f
    }
}

/** Head pose + gait at 10 Hz for the companion layer. */
data class BodyPose(val yaw: Float = 0f, val pitch: Float = 0f, val walking: Boolean = false, val cadence: Float = 0f, val tMs: Long = 0)

/**
 * World-locked placement of the companion (DESIGN section 3): anchored ~0.9 m to the right of the walking heading,
 * a few metres ahead at hip height; uses head yaw so it stays put in the world when the head turns and slides out of
 * view; drawn only in the bottom 35 % of the display. Pure Kotlin, unit tested.
 */
class CompanionPlacement(
    var hFovDeg: Float = 40f,
    var vFovDeg: Float = 22f,
    private val lateralM: Float = 0.9f,
    private val forwardM: Float = 3.0f,
    private val eyeAboveHipM: Float = 0.75f,
) {
    data class Placement(
        /** Display fraction 0..1, may be outside when out of view. */
        val x: Float,
        val y: Float,
        val visible: Boolean,
        /** -1 = arrow on left edge, 1 = right edge, 0 = none. */
        val edge: Int,
        /** Scale factor for drawing (1 = nominal). */
        val scale: Float,
        /** True when the companion should turn to face the user (stopped). */
        val facingUser: Boolean,
    )

    var anchorHeading: Float? = null
        private set
    private var lastWalking = false

    val offsetDeg: Float get() = Math.toDegrees(atan2(lateralM.toDouble(), forwardM.toDouble())).toFloat()

    fun update(pose: BodyPose, dtS: Float): Placement {
        val a = anchorHeading
        if (a == null) anchorHeading = pose.yaw
        else if (pose.walking) {
            // follow the walking direction slowly (the head scans; the path changes slowly)
            val k = (dtS / 2.5f).coerceIn(0f, 1f)
            anchorHeading = wrap360(a + wrap180(pose.yaw - a) * k)
        }
        lastWalking = pose.walking
        val rel = wrap180(anchorHeading!! + offsetDeg - pose.yaw)
        val half = hFovDeg / 2f
        val x = 0.5f + rel / hFovDeg
        val below = Math.toDegrees(atan2(eyeAboveHipM.toDouble(), forwardM.toDouble())).toFloat()
        // pitch negative = looking down -> the companion rises in view
        var y = 0.5f + (below + pose.pitch) / vFovDeg
        y = y.coerceIn(0.65f + 0.02f, 0.98f)
        val visible = abs(rel) <= half
        val edge = if (visible) 0 else if (rel < 0) -1 else 1
        return Placement(x, y, visible, edge, 1f, facingUser = !pose.walking)
    }

    fun reset() { anchorHeading = null }

    companion object {
        fun wrap180(d: Float): Float { var v = d % 360f; if (v > 180f) v -= 360f; if (v < -180f) v += 360f; return v }
        fun wrap360(d: Float): Float { var v = d % 360f; if (v < 0) v += 360f; return v }
    }
}
