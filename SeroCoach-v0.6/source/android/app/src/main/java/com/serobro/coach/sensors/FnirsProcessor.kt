package com.serobro.coach.sensors

import kotlin.math.abs
import kotlin.math.exp

/**
 * Turns raw prefrontal HbO/HbR into cognitive load, stress/arousal (0..1) and left/right asymmetry (-1..1),
 * for devices that only stream haemoglobin values (DESIGN section 2).
 *
 * Heuristics (wellness cues, not clinical measures):
 *  - activation per channel = HbO - HbR (oxygenation index), smoothed with an EMA (fNIRS is slow, ~5-8 s haemodynamics)
 *  - load: logistic of the mean activation relative to a slow running baseline, scaled by its running spread
 *  - stress: right-dominant PFC activation plus fast rise of activation (arousal)
 *  - asym: (left - right) / (|left| + |right|), positive = approach / positive affect marker
 *  - quality: "poor" when channels saturate or variance collapses (no skin contact)
 */
class FnirsProcessor(private val alpha: Float = 0.1f, private val baseAlpha: Float = 0.002f) {
    private var ema: FloatArray? = null
    private var base = 0f
    private var spread = 1f
    private var prevMean = 0f
    private var initialised = false

    fun process(s: FnirsSample): FnirsSample {
        if (s.load != null && s.stress != null && s.asym != null) return s
        val n = minOf(s.hbo.size, s.hbr.size)
        if (n == 0) return s.copy(load = 0f, stress = 0f, asym = 0f, quality = "poor")
        val act = FloatArray(n) { s.hbo[it] - s.hbr[it] }
        val e = ema?.takeIf { it.size == n } ?: act.copyOf().also { ema = it }
        for (i in 0 until n) e[i] += alpha * (act[i] - e[i])
        val mean = e.average().toFloat()
        if (!initialised) { base = mean; prevMean = mean; initialised = true }
        base += baseAlpha * (mean - base)
        spread += baseAlpha * (abs(mean - base) - spread)
        val z = (mean - base) / spread.coerceAtLeast(0.05f)
        val load = sigmoid(z * 1.2f)

        val left = s.leftChannels.filter { it < n }.map { e[it] }.average().toFloat().takeIf { !it.isNaN() } ?: 0f
        val right = s.rightChannels.filter { it < n }.map { e[it] }.average().toFloat().takeIf { !it.isNaN() } ?: 0f
        val denom = abs(left) + abs(right)
        val asym = if (denom < 1e-4f) 0f else ((left - right) / denom).coerceIn(-1f, 1f)
        val rise = (mean - prevMean) / spread.coerceAtLeast(0.05f)
        prevMean = mean
        val stress = sigmoid(z * 0.8f + (-asym) * 1.2f + rise * 4f - 0.5f)

        val saturated = act.any { abs(it) > 50f }
        val flat = act.all { abs(it) < 1e-4f }
        val quality = when {
            saturated || flat -> "poor"
            spread < 0.08f -> "fair"
            else -> s.quality
        }
        return s.copy(load = round2(load), stress = round2(stress), asym = round2(asym), quality = quality)
    }

    private fun sigmoid(x: Float) = (1f / (1f + exp(-x))).coerceIn(0f, 1f)
    private fun round2(v: Float) = Math.round(v * 100f) / 100f
}
