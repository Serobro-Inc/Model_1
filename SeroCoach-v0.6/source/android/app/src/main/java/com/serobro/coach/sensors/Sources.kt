package com.serobro.coach.sensors

import kotlinx.coroutines.flow.Flow

/*
 * Hardware adapter interfaces (DESIGN section 2). Every source is a cold or hot Kotlin Flow; the engine
 * collects them inside the foreground service scope. Real and mock implementations are selected in Settings.
 */

/** One downscaled outward-camera frame, already JPEG encoded (longest side <= 768 px). Never persisted. */
class CameraFrame(
    val jpeg: ByteArray,
    val width: Int,
    val height: Int,
    val tMs: Long,
)

interface CameraSource {
    /** Throttled idle frames (at most one every [idleIntervalMs]). */
    val frames: Flow<CameraFrame>

    /** True while the camera is actually streaming (drives the camera-active indicator). */
    val active: Flow<Boolean>

    /** Grab a fresh frame on demand (when the user speaks to the coach). Null when paused or unavailable. */
    suspend fun captureNow(timeoutMs: Long = 1500): CameraFrame?

    /** Privacy pause: stops the camera completely (no frames, indicator off). */
    fun setPaused(paused: Boolean)

    fun stop()
}

/**
 * Gaze sample. [eyeX]/[eyeY] are the raw eye vector from the tracker (device units, typically -1..1),
 * [x]/[y] the normalized point in the outward camera frame (0..1) after calibration.
 * [calibrated] is false when x/y came from the raw vector with the default mapping.
 */
data class GazeSample(
    val eyeX: Float,
    val eyeY: Float,
    val x: Float,
    val y: Float,
    val fixMs: Float,
    val pupilMm: Float?,
    val tMs: Long,
    val calibrated: Boolean = false,
    val target: String? = null,
    val confidence: Float = 1f,
)

interface GazeSource {
    val samples: Flow<GazeSample>
}

/**
 * fNIRS sample: prefrontal oxy (HbO) and deoxy (HbR) haemoglobin change per channel (micromolar, relative to the
 * device's own baseline). [leftChannels] / [rightChannels] are channel indexes over the left / right PFC.
 * Derived values (load, stress, asym) are filled by [FnirsProcessor] if the device does not provide them.
 */
data class FnirsSample(
    val hbo: FloatArray,
    val hbr: FloatArray,
    val leftChannels: IntArray,
    val rightChannels: IntArray,
    val tMs: Long,
    val load: Float? = null,
    val stress: Float? = null,
    val asym: Float? = null,
    val quality: String = "good",
)

interface FnirsSource {
    val samples: Flow<FnirsSample>
}

/** Heart sample: bpm plus RR intervals (ms) received in this notification (may be empty). */
data class HeartSample(
    val bpm: Int,
    val rrMs: List<Float>,
    val tMs: Long,
    val contactOk: Boolean = true,
)

interface HeartSource {
    val samples: Flow<HeartSample>
}

enum class MotionState(val wire: String) {
    STILL("still"), WALKING("walking"), RUNNING("running"), VEHICLE("vehicle"), UNKNOWN("unknown");
}

/** Motion sample: head yaw/pitch in degrees (yaw 0..360 clockwise from north or device reference), cadence steps/min. */
data class MotionSample(
    val yawDeg: Float,
    val pitchDeg: Float,
    val state: MotionState,
    val cadence: Float,
    val tMs: Long,
    val speedKmh: Float? = null,
    val lightLux: Float? = null,
    val stepsTotal: Long = 0,
)

interface MotionSource {
    val samples: Flow<MotionSample>
}

/** Optional coarse location speed (opt-in) for the driving detector. */
interface SpeedSource {
    /** Speed in km/h with the fix time. */
    val speeds: Flow<Pair<Float, Long>>
}
