package com.serobro.coach.state

import kotlin.math.abs

/**
 * Fuses the USER's own voice prosody with HR/HRV and fNIRS into `derived.mood` (DESIGN section 9).
 * Output is a soft cue for the coach ("you sound a bit tense"), never a diagnosis.
 *
 * - arousal: weighted mean of voice arousal, HR above baseline, HRV below baseline and fNIRS stress
 *   (physiology is ignored while walking/running, where HR is high for good reasons)
 * - valence: voice valence plus a small prefrontal asymmetry term (positive asym = approach / positive)
 * - label: quadrant mapping matching the prosody labels: calm, happy, tense, sad, angry, tired
 */
object MoodFusion {
    data class Inputs(
        val voice: VoiceBlock? = null,
        val bpm: Float? = null,
        val baselineHr: Float = Baselines.DEFAULT_HR,
        val rmssd: Float? = null,
        val baselineRmssd: Float = Baselines.DEFAULT_RMSSD,
        val fnirsStress: Float? = null,
        val fnirsAsym: Float? = null,
        val moving: Boolean = false,
    )

    fun fuse(i: Inputs): Mood? {
        var aSum = 0f
        var aW = 0f
        var vSum = 0f
        var vW = 0f
        i.voice?.let {
            aSum += it.arousal * 0.5f; aW += 0.5f
            vSum += it.valence * 0.7f; vW += 0.7f
        }
        if (!i.moving) {
            i.bpm?.let {
                // +25 bpm over baseline maps to arousal 1
                val a = (0.5f + (it - i.baselineHr) / 50f).coerceIn(0f, 1f)
                aSum += a * 0.2f; aW += 0.2f
            }
            i.rmssd?.let {
                val ratio = (it / i.baselineRmssd.coerceAtLeast(1f)).coerceIn(0f, 2f)
                val a = (1f - ratio / 2f).coerceIn(0f, 1f)
                aSum += a * 0.15f; aW += 0.15f
            }
        }
        i.fnirsStress?.let { aSum += it.coerceIn(0f, 1f) * 0.25f; aW += 0.25f }
        i.fnirsAsym?.let { vSum += it.coerceIn(-1f, 1f) * 0.3f; vW += 0.3f }
        if (aW == 0f && vW == 0f) return null
        val arousal = if (aW > 0f) aSum / aW else 0.5f
        val valence = if (vW > 0f) vSum / vW else 0f
        val confidence = ((aW + vW) / 2.1f).coerceIn(0f, 1f)
        return Mood(label(arousal, valence), round2(arousal), round2(valence), round2(confidence))
    }

    /** Same label set as the prosody analyser. */
    fun label(arousal: Float, valence: Float): String = when {
        arousal >= 0.62f && valence <= -0.35f -> "angry"
        arousal >= 0.55f && valence < 0.1f -> "tense"
        arousal >= 0.5f && valence >= 0.1f -> "happy"
        arousal < 0.3f && valence <= -0.2f -> "sad"
        arousal < 0.25f && abs(valence) < 0.2f -> "tired"
        valence <= -0.35f -> "sad"
        else -> "calm"
    }

    private fun round2(v: Float) = Math.round(v * 100f) / 100f
}
