package com.serobro.coach.state

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/*
 * Sensor snapshot exactly as in DESIGN section 4 / shared/schema/sensors.schema.json, plus the section 9 `vision`
 * and `audio` blocks. Every block except `t` is optional: null = sensor absent or disconnected.
 */

@Serializable
data class GazeBlock(
    val x: Float,
    val y: Float,
    @SerialName("fix_ms") val fixMs: Int? = null,
    @SerialName("pupil_mm") val pupilMm: Float? = null,
    val target: String? = null,
)

@Serializable
data class HeartBlock(
    val bpm: Int,
    @SerialName("rmssd_ms") val rmssdMs: Int? = null,
    val trend: String? = null,
)

@Serializable
data class FnirsBlock(
    val load: Float,
    val stress: Float,
    val asym: Float,
    val quality: String = "good",
)

@Serializable
data class MotionBlock(
    val state: String,
    val cadence: Int = 0,
    val yaw: Float = 0f,
    val pitch: Float = 0f,
    @SerialName("speed_kmh") val speedKmh: Float? = null,
)

@Serializable
data class CtxBlock(
    @SerialName("local_time") val localTime: String,
    val light: String? = null,
    val place: String? = null,
)

@Serializable
data class DetectedObject(
    val label: String,
    val score: Float,
    /** [x, y, w, h] as camera-frame fractions. */
    val box: List<Float>,
)

@Serializable
data class GestureBlock(
    val label: String,
    val hand: String? = null,
    val who: String = "user",
)

@Serializable
data class ExprScore(val label: String, val score: Float)

@Serializable
data class FacesBlock(
    val count: Int,
    /** Aggregate expression cue; only present when the Social cue assistant is opted in and allowed here. */
    val expr: ExprScore? = null,
    @SerialName("near_gaze") val nearGaze: Boolean = false,
)

@Serializable
data class PoseBlock(
    val posture: String? = null,
    val reps: Int = 0,
    val exercise: String? = null,
)

@Serializable
data class VisionBlock(
    val objects: List<DetectedObject> = emptyList(),
    val scene: List<String> = emptyList(),
    val text: String? = null,
    val codes: List<String> = emptyList(),
    val gesture: GestureBlock? = null,
    val faces: FacesBlock? = null,
    val pose: PoseBlock? = null,
    val hazards: List<String> = emptyList(),
    /** Personal object the user taught that is in view right now ("my keys"). */
    val personal: List<String> = emptyList(),
)

@Serializable
data class SoundEvent(val label: String, val score: Float)

@Serializable
data class VoiceBlock(
    val arousal: Float,
    val valence: Float,
    val label: String,
)

@Serializable
data class AudioBlock(
    val events: List<SoundEvent> = emptyList(),
    @SerialName("user_voice") val userVoice: VoiceBlock? = null,
    @SerialName("other_voice") val otherVoice: VoiceBlock? = null,
    val speaking: String = "none",
)

@Serializable
data class SensorSnapshot(
    val t: Long,
    val gaze: GazeBlock? = null,
    val heart: HeartBlock? = null,
    val fnirs: FnirsBlock? = null,
    val motion: MotionBlock? = null,
    val ctx: CtxBlock? = null,
    val vision: VisionBlock? = null,
    val audio: AudioBlock? = null,
) {
    fun toJson(): String = SnapshotJson.encodeToString(serializer(), this)
}

/** Derived states computed on device (DESIGN section 4); the model is told to trust these over raw numbers. */
enum class DerivedFlag(val wire: String) {
    STRESSED("stressed"), OVERLOADED("overloaded"), FATIGUED("fatigued"), FOCUSED("focused"),
    IDLE("idle"), ACTIVE("active"), DRIVING("driving"), IN_CONVERSATION("in_conversation");
}

@Serializable
data class Mood(
    val label: String,
    val arousal: Float,
    val valence: Float,
    val confidence: Float,
)

data class DerivedState(
    val flags: Set<DerivedFlag>,
    val reasons: List<String> = emptyList(),
    val mood: Mood? = null,
    val baselineReady: Boolean = false,
) {
    fun has(f: DerivedFlag) = f in flags

    /** Compact text for the prompt's {{derived_state}} placeholder. */
    fun describe(): String = buildString {
        append(if (flags.isEmpty()) "none" else flags.joinToString(", ") { it.wire })
        mood?.let { append("; mood (cue, not a diagnosis): ${it.label} (arousal ${"%.2f".format(it.arousal)}, valence ${"%.2f".format(it.valence)})") }
        if (reasons.isNotEmpty()) append("; because: ").append(reasons.joinToString("; "))
        if (!baselineReady) append("; baselines still learning (first days)")
    }

    companion object {
        val EMPTY = DerivedState(emptySet())
    }
}

val SnapshotJson = Json {
    encodeDefaults = false
    explicitNulls = false
    ignoreUnknownKeys = true
}
