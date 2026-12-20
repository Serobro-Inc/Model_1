package com.serobro.coach.perception

import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.sqrt

/** Simple 2D/3D landmark used by the pure logic (decoupled from MediaPipe types). */
data class Lm(val x: Float, val y: Float, val z: Float = 0f)

object Cosine {
    fun similarity(a: FloatArray, b: FloatArray): Float {
        require(a.size == b.size)
        var dot = 0.0; var na = 0.0; var nb = 0.0
        for (i in a.indices) { dot += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i] }
        if (na == 0.0 || nb == 0.0) return 0f
        return (dot / (sqrt(na) * sqrt(nb))).toFloat()
    }
}

// ------------------------------------------------------------------------------------------------------------------
// Gesture commands (DESIGN section 9): thumb up = yes/like, thumb down = no, open palm held 1 s = privacy pause,
// victory = "what is this?". Commands fire once per hold; the hand must disappear or change before it fires again.
// ------------------------------------------------------------------------------------------------------------------
enum class GestureCommand { YES, NO, PAUSE, WHAT_IS_THIS }

class GestureCommandMapper(
    private val minScore: Float = 0.6f,
    private val pauseHoldMs: Long = 1000,
    private val defaultHoldMs: Long = 300,
) {
    private var current: String? = null
    private var since = 0L
    private var fired = false

    fun holdFor(label: String): Long = if (label == "Open_Palm") pauseHoldMs else defaultHoldMs

    fun commandFor(label: String): GestureCommand? = when (label) {
        "Thumb_Up" -> GestureCommand.YES
        "Thumb_Down" -> GestureCommand.NO
        "Open_Palm" -> GestureCommand.PAUSE
        "Victory" -> GestureCommand.WHAT_IS_THIS
        else -> null
    }

    /**
     * Feed the top gesture of the USER's hand each frame (null / "None" when no hand). Others' gestures must not be
     * fed here: they are only conversational cues.
     */
    fun update(label: String?, score: Float, tMs: Long): GestureCommand? {
        val l = label?.takeIf { it != "None" && score >= minScore }
        if (l != current) {
            current = l; since = tMs; fired = false
            return null
        }
        if (l == null || fired) return null
        if (tMs - since >= holdFor(l)) {
            val c = commandFor(l) ?: return null
            fired = true
            return c
        }
        return null
    }
}

/**
 * Stress cues from the USER's own hands (hand_landmarker): clenched fist, face touching, fidgeting (landmark jitter).
 * Only used for the user's hands, which appear in the lower part of the outward camera frame.
 */
class HandStressCues(private val windowMs: Long = 10_000) {
    data class Cues(val clenched: Boolean, val faceTouch: Boolean, val fidget: Float) {
        val any: Boolean get() = clenched || faceTouch || fidget > 0.6f
    }

    private val wrist = ArrayDeque<Pair<Long, Lm>>()

    /** 21 hand landmarks (MediaPipe order), camera-frame fractions. */
    fun update(hand: List<Lm>?, faceBox: FloatArray?, tMs: Long, gestureLabel: String?): Cues {
        while (wrist.isNotEmpty() && wrist.first().first < tMs - windowMs) wrist.removeFirst()
        if (hand == null || hand.size < 21) return Cues(false, false, fidget())
        wrist.addLast(tMs to hand[0])
        val clenched = gestureLabel == "Closed_Fist" || isFist(hand)
        val faceTouch = faceBox?.let { b ->
            val tip = hand[8]
            tip.x in b[0]..(b[0] + b[2]) && tip.y in b[1]..(b[1] + b[3])
        } ?: false
        return Cues(clenched, faceTouch, fidget())
    }

    /** Fidget score 0..1: mean frame-to-frame wrist movement normalised (0.02 of frame per sample ~ 1). */
    fun fidget(): Float {
        if (wrist.size < 5) return 0f
        var s = 0f
        for (i in 1 until wrist.size) {
            val a = wrist.elementAt(i - 1).second; val b = wrist.elementAt(i).second
            s += sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y))
        }
        return (s / (wrist.size - 1) / 0.02f).coerceIn(0f, 1f)
    }

    companion object {
        /** All four fingertips closer to the wrist than their PIP joints. */
        fun isFist(h: List<Lm>): Boolean {
            val w = h[0]
            fun d(a: Lm) = sqrt((a.x - w.x) * (a.x - w.x) + (a.y - w.y) * (a.y - w.y))
            return listOf(8 to 6, 12 to 10, 16 to 14, 20 to 18).all { (tip, pip) -> d(h[tip]) < d(h[pip]) }
        }
    }
}

// ------------------------------------------------------------------------------------------------------------------
// Pose: posture and exercise reps (pose_landmarker, 33 landmarks).
// ------------------------------------------------------------------------------------------------------------------
object PoseLogic {
    const val NOSE = 0; const val L_EAR = 7; const val R_EAR = 8; const val L_SH = 11; const val R_SH = 12
    const val L_HIP = 23; const val R_HIP = 24; const val L_KNEE = 25; const val R_KNEE = 26; const val L_ANK = 27; const val R_ANK = 28
    const val L_ELB = 13; const val R_ELB = 14; const val L_WR = 15; const val R_WR = 16

    fun angle(a: Lm, b: Lm, c: Lm): Float {
        val v1x = a.x - b.x; val v1y = a.y - b.y; val v2x = c.x - b.x; val v2y = c.y - b.y
        val n = sqrt(v1x * v1x + v1y * v1y) * sqrt(v2x * v2x + v2y * v2y)
        if (n == 0f) return 180f
        return Math.toDegrees(acos(((v1x * v2x + v1y * v2y) / n).coerceIn(-1f, 1f).toDouble())).toFloat()
    }

    /**
     * "upright" | "slouched": slouched when the ear is clearly forward of the shoulder (forward head) or the
     * shoulder-hip line leans more than 20 degrees from vertical. Side or front views both work roughly.
     */
    fun posture(p: List<Lm>): String? {
        if (p.size < 25) return null
        val ear = mid(p[L_EAR], p[R_EAR]); val sh = mid(p[L_SH], p[R_SH]); val hip = mid(p[L_HIP], p[R_HIP])
        val torso = sqrt((sh.x - hip.x) * (sh.x - hip.x) + (sh.y - hip.y) * (sh.y - hip.y))
        if (torso < 0.05f) return null
        val lean = Math.toDegrees(kotlin.math.atan2(abs(sh.x - hip.x).toDouble(), abs(hip.y - sh.y).toDouble())).toFloat()
        val forwardHead = abs(ear.x - sh.x) / torso
        val neckDrop = (ear.y - sh.y) / torso // ear below shoulder line -> head hanging
        return if (lean > 20f || forwardHead > 0.35f || neckDrop > -0.15f) "slouched" else "upright"
    }

    fun mid(a: Lm, b: Lm) = Lm((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2)
}

/** Counts reps from a joint angle with hysteresis (e.g. squat: knee angle; curl: elbow angle). */
class RepCounter(
    val exercise: String = "squat",
    private val downDeg: Float = 100f,
    private val upDeg: Float = 160f,
) {
    var reps = 0
        private set
    private var down = false

    fun update(p: List<Lm>): Int {
        if (p.size < 29) return reps
        val a = when (exercise) {
            "curl" -> minOf(PoseLogic.angle(p[PoseLogic.L_SH], p[PoseLogic.L_ELB], p[PoseLogic.L_WR]), PoseLogic.angle(p[PoseLogic.R_SH], p[PoseLogic.R_ELB], p[PoseLogic.R_WR]))
            else -> minOf(PoseLogic.angle(p[PoseLogic.L_HIP], p[PoseLogic.L_KNEE], p[PoseLogic.L_ANK]), PoseLogic.angle(p[PoseLogic.R_HIP], p[PoseLogic.R_KNEE], p[PoseLogic.R_ANK]))
        }
        return updateAngle(a)
    }

    fun updateAngle(a: Float): Int {
        if (!down && a < downDeg) down = true
        else if (down && a > upDeg) { down = false; reps++ }
        return reps
    }

    fun reset() { reps = 0; down = false }
}

// ------------------------------------------------------------------------------------------------------------------
// Face expression cues from FaceLandmarker blendshapes (ARKit-style names). Probabilistic cues only, see SocialCueGuard.
// ------------------------------------------------------------------------------------------------------------------
object ExpressionMapper {
    val LABELS = listOf("happy", "sad", "angry", "surprised", "fearful", "disgusted", "neutral")

    fun scores(bs: Map<String, Float>): Map<String, Float> {
        fun g(k: String) = bs[k] ?: 0f
        fun avg(vararg k: String) = k.map { g(it) }.average().toFloat()
        val happy = avg("mouthSmileLeft", "mouthSmileRight") * 0.8f + avg("cheekSquintLeft", "cheekSquintRight") * 0.2f
        val sad = avg("mouthFrownLeft", "mouthFrownRight") * 0.6f + g("browInnerUp") * 0.4f
        val angry = avg("browDownLeft", "browDownRight") * 0.6f + avg("mouthPressLeft", "mouthPressRight") * 0.2f + avg("noseSneerLeft", "noseSneerRight") * 0.2f
        val surprised = avg("eyeWideLeft", "eyeWideRight") * 0.4f + g("jawOpen") * 0.3f + avg("browOuterUpLeft", "browOuterUpRight") * 0.3f
        val fearful = avg("eyeWideLeft", "eyeWideRight") * 0.4f + g("browInnerUp") * 0.3f + avg("mouthStretchLeft", "mouthStretchRight") * 0.3f
        val disgusted = avg("noseSneerLeft", "noseSneerRight") * 0.6f + g("mouthUpperUpLeft") * 0.2f + g("mouthUpperUpRight") * 0.2f
        val maxOther = listOf(happy, sad, angry, surprised, fearful, disgusted).maxOrNull() ?: 0f
        val neutral = (1f - maxOther * 1.6f).coerceIn(0f, 1f)
        return mapOf(
            "happy" to happy, "sad" to sad, "angry" to angry, "surprised" to surprised,
            "fearful" to fearful, "disgusted" to disgusted, "neutral" to neutral,
        ).mapValues { (it.value.coerceIn(0f, 1f) * 100f).toInt() / 100f }
    }

    fun top(bs: Map<String, Float>): Pair<String, Float> = scores(bs).maxByOrNull { it.value }!!.toPair()
}

/**
 * Emotion-recognition guardrails (DESIGN section 9, binding):
 *  - face expressions of people in view and other people's voice emotion are OFF by default; explicit opt-in only
 *  - auto-disabled in the contexts the user lists (default work, school: EU AI Act Art. 5(1)(f) prohibits
 *    emotion recognition in workplaces and education)
 *  - output is an aggregate, probabilistic cue worded with "seems"; never linked to identity, never stored or logged
 *  - the user's OWN voice is self-monitoring and allowed when the user keeps it on
 */
object SocialCueGuard {
    data class Policy(
        val socialCueOptIn: Boolean,
        val otherVoiceOptIn: Boolean,
        val blockedContexts: List<String>,
        val currentContext: String,
        val userVoiceOn: Boolean = true,
    )

    fun contextBlocked(p: Policy): Boolean {
        val c = p.currentContext.trim().lowercase()
        return c.isNotEmpty() && p.blockedContexts.any { it.trim().lowercase() == c }
    }

    fun faceExpressionsAllowed(p: Policy): Boolean = p.socialCueOptIn && !contextBlocked(p)

    fun otherVoiceAllowed(p: Policy): Boolean = p.otherVoiceOptIn && !contextBlocked(p)

    fun userVoiceAllowed(p: Policy): Boolean = p.userVoiceOn

    /** Minimum confidence before an expression cue is passed on at all. */
    const val MIN_EXPR_SCORE = 0.45f

    /** Prompt wording for the coach: "seems", aggregate, about helping the user communicate kindly. */
    fun phrase(label: String, score: Float): String? {
        if (score < MIN_EXPR_SCORE || label == "neutral") return null
        val adj = when (label) {
            "happy" -> "happy"; "sad" -> "a bit down"; "angry" -> "tense"; "surprised" -> "surprised"
            "fearful" -> "uneasy"; "disgusted" -> "put off"; else -> return null
        }
        return "the person you're talking to seems $adj"
    }
}

// ------------------------------------------------------------------------------------------------------------------
// Hazards from detections + segmentation (safety.md section 5).
// ------------------------------------------------------------------------------------------------------------------
object HazardLogic {
    val VEHICLES = setOf("car", "bus", "truck", "motorcycle", "motorbike", "bicycle", "train")

    /**
     * @param objects label + box [x,y,w,h] fractions
     * @param segShares share of the lower-centre region per segmentation class (deeplab: car, bus, motorbike, person...)
     */
    fun hazards(objects: List<Pair<String, FloatArray>>, segShares: Map<String, Float>, sceneLabels: List<String>): List<String> {
        val out = LinkedHashSet<String>()
        val bigVehicle = objects.any { (l, b) -> l.lowercase() in VEHICLES && b[2] * b[3] > 0.12f && b[1] + b[3] > 0.5f }
        val segVehicle = VEHICLES.sumOf { (segShares[it] ?: 0f).toDouble() } > 0.25
        if (bigVehicle || segVehicle) out += "vehicle_close"
        if (objects.any { (l, _) -> l.lowercase() in setOf("traffic light", "stop sign") }) out += "road_crossing"
        if (sceneLabels.any { s -> listOf("fire", "smoke", "volcano").any { it in s.lowercase() } }) out += "fire_smoke"
        if (sceneLabels.any { s -> listOf("cliff", "promontory", "steel arch bridge", "suspension bridge").any { it in s.lowercase() } }) out += "edge_height"
        if (sceneLabels.any { s -> listOf("lakeside", "seashore", "breakwater").any { it in s.lowercase() } }) out += "water"
        return out.toList()
    }
}

// ------------------------------------------------------------------------------------------------------------------
// Performance budget (DESIGN section 9): detector 2-5 fps, gesture/face 10 fps when present, OCR on demand / long
// fixation, yamnet every 1 s; throttled by battery and thermal state.
// ------------------------------------------------------------------------------------------------------------------
class PerceptionBudget {
    data class Device(val batteryPct: Int = 100, val charging: Boolean = false, val thermal: Int = 0, val powerSave: Boolean = false)

    data class Rates(
        val detectorFps: Float,
        val handsFaceFps: Float,
        val sceneEveryMs: Long,
        val audioEveryMs: Long,
        val poseFps: Float,
        val ocrOnFixationMs: Long,
        val facesOn: Boolean = true,
    )

    /** thermal: PowerManager THERMAL_STATUS_* (0 none .. 6 shutdown). */
    fun rates(d: Device, handsOrFacesPresent: Boolean, walking: Boolean): Rates {
        var scale = 1f
        if (!d.charging) {
            if (d.batteryPct < 15) scale *= 0.25f else if (d.batteryPct < 30) scale *= 0.5f
        }
        if (d.powerSave) scale *= 0.5f
        scale *= when {
            d.thermal >= 4 -> 0f // severe: stop optional perception
            d.thermal == 3 -> 0.25f
            d.thermal == 2 -> 0.5f
            else -> 1f
        }
        return fromScale(scale, handsOrFacesPresent, walking, slowAudio = d.thermal >= 4)
    }

    /**
     * Rates for an externally computed scale (the PowerGovernor's [com.serobro.coach.device.PowerBudget.perceptionScale]).
     * [pauseFacePose] stops the face and pose engines (hands keep running for gesture commands at the scaled rate).
     */
    fun fromScale(scale: Float, handsOrFacesPresent: Boolean, walking: Boolean, slowAudio: Boolean = false, pauseFacePose: Boolean = false): Rates {
        val det = ((if (walking) 5f else 2f) * scale).coerceAtMost(5f)
        val hf = if (handsOrFacesPresent) 10f * scale else 2f * scale
        return Rates(
            detectorFps = det,
            handsFaceFps = hf,
            sceneEveryMs = if (scale == 0f) Long.MAX_VALUE else (3000 / scale).toLong(),
            audioEveryMs = if (slowAudio || scale == 0f) 4000 else 1000,
            poseFps = if (pauseFacePose) 0f else 5f * scale,
            ocrOnFixationMs = 1200,
            facesOn = !pauseFacePose && scale > 0f,
        )
    }
}

/** Per-engine rate gate. */
class RateGate {
    private var last = Long.MIN_VALUE / 2
    fun due(nowMs: Long, fps: Float): Boolean {
        if (fps <= 0f) return false
        val gap = (1000f / fps).toLong()
        if (nowMs - last >= gap) { last = nowMs; return true }
        return false
    }

    fun dueEvery(nowMs: Long, everyMs: Long): Boolean {
        if (everyMs == Long.MAX_VALUE) return false
        if (nowMs - last >= everyMs) { last = nowMs; return true }
        return false
    }
}
