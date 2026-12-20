package com.serobro.coach.state

import kotlinx.serialization.Serializable

/**
 * Fixed-capacity rolling median. Oldest values drop out first. O(n log n) per query, which is fine for the
 * few thousand samples a per-user baseline keeps (one value per minute for a few days).
 */
class RollingMedian(val capacity: Int) {
    init {
        require(capacity > 0)
    }

    private val buf = ArrayDeque<Float>(capacity)

    val size: Int get() = buf.size

    fun add(v: Float) {
        if (v.isNaN() || v.isInfinite()) return
        if (buf.size == capacity) buf.removeFirst()
        buf.addLast(v)
    }

    fun median(): Float? {
        if (buf.isEmpty()) return null
        val s = buf.sorted()
        val n = s.size
        return if (n % 2 == 1) s[n / 2] else (s[n / 2 - 1] + s[n / 2]) / 2f
    }

    fun values(): List<Float> = buf.toList()

    fun restore(values: List<Float>) {
        buf.clear()
        values.takeLast(capacity).forEach { add(it) }
    }
}

/** Serializable form for the encrypted store. */
@Serializable
data class BaselineState(
    val restingHr: List<Float> = emptyList(),
    val restingRmssd: List<Float> = emptyList(),
    val pupil: List<Float> = emptyList(),
    val fnirsLoad: List<Float> = emptyList(),
    val voicePitch: List<Float> = emptyList(),
    val voiceEnergy: List<Float> = emptyList(),
    val voiceRate: List<Float> = emptyList(),
)

/**
 * Per-user baselines learned over the first days (DESIGN section 4): one aggregated value per minute is added,
 * and only in comparable conditions (resting HR/HRV only while still). Until [MIN_SAMPLES] minutes exist the
 * population defaults are used and [ready] is false.
 */
class Baselines(capacity: Int = 4 * 24 * 60) {
    val restingHr = RollingMedian(capacity)
    val restingRmssd = RollingMedian(capacity)
    val pupil = RollingMedian(capacity)
    val fnirsLoad = RollingMedian(capacity)
    val voicePitch = RollingMedian(2000)
    val voiceEnergy = RollingMedian(2000)
    val voiceRate = RollingMedian(2000)

    val ready: Boolean get() = restingHr.size >= MIN_SAMPLES && restingRmssd.size >= MIN_SAMPLES

    fun hr(): Float = if (restingHr.size >= MIN_SAMPLES) restingHr.median()!! else DEFAULT_HR
    fun rmssd(): Float = if (restingRmssd.size >= MIN_SAMPLES) restingRmssd.median()!! else DEFAULT_RMSSD
    fun pupilMm(): Float? = if (pupil.size >= MIN_SAMPLES) pupil.median() else null

    fun export() = BaselineState(
        restingHr.values(), restingRmssd.values(), pupil.values(), fnirsLoad.values(),
        voicePitch.values(), voiceEnergy.values(), voiceRate.values(),
    )

    fun restore(s: BaselineState) {
        restingHr.restore(s.restingHr); restingRmssd.restore(s.restingRmssd); pupil.restore(s.pupil)
        fnirsLoad.restore(s.fnirsLoad); voicePitch.restore(s.voicePitch); voiceEnergy.restore(s.voiceEnergy)
        voiceRate.restore(s.voiceRate)
    }

    companion object {
        const val MIN_SAMPLES = 30
        const val DEFAULT_HR = 70f
        const val DEFAULT_RMSSD = 40f
    }
}

/** Tracks how long a condition has been continuously true. */
class SustainTracker {
    private var since: Long? = null

    /** Update with the current condition; returns how long (ms) it has been true, 0 if false. */
    fun update(cond: Boolean, nowMs: Long): Long {
        if (!cond) {
            since = null; return 0
        }
        val s = since ?: nowMs.also { since = it }
        return nowMs - s
    }

    fun reset() {
        since = null
    }
}
