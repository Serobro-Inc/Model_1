package com.serobro.coach.state

import kotlinx.serialization.Serializable
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Head-gaze fallback (DESIGN 11): the INMO Air3 has no eye tracker, so the "gaze point" is the reticle at the display
 * centre, mapped into the outward-camera frame. The display (36 deg) covers only part of the wide camera frame and is
 * offset from it (camera on the frame, display in front of the eye), so the mapping is
 *
 *     cam = centre + offset + (disp - 0.5) * scale        (per axis; scale = displayFov / cameraFov)
 *
 * [offsetX]/[offsetY] come from the one-time "look at the dot, tap" alignment; [scaleX]/[scaleY] from the FOV ratio,
 * refined when the user aligns more than one dot. Pure Kotlin, unit tested.
 */
@Serializable
data class HeadGazeCalibration(
    val offsetX: Float = 0f,
    val offsetY: Float = 0f,
    val scaleX: Float = DEFAULT_SCALE,
    val scaleY: Float = DEFAULT_SCALE,
    val points: Int = 0,
) {
    /** Display fraction (0..1) -> camera-frame fraction (0..1, clamped). */
    fun displayToCamera(dx: Float, dy: Float): Pair<Float, Float> =
        (0.5f + offsetX + (dx - 0.5f) * scaleX).coerceIn(0f, 1f) to (0.5f + offsetY + (dy - 0.5f) * scaleY).coerceIn(0f, 1f)

    /** Camera-frame fraction -> display fraction (may fall outside 0..1 = not visible on the lenses). */
    fun cameraToDisplay(cx: Float, cy: Float): Pair<Float, Float> =
        (0.5f + (cx - 0.5f - offsetX) / scaleX) to (0.5f + (cy - 0.5f - offsetY) / scaleY)

    /** Where the reticle (display centre) lands in the camera frame. */
    val reticleInCamera: Pair<Float, Float> get() = displayToCamera(0.5f, 0.5f)

    /** The same mapping as a camera->display [Mapping2D] for HudLayout (anchors, point_at). */
    fun cameraToDisplayMapping(): Mapping2D {
        val ax = 1.0 / scaleX; val ay = 1.0 / scaleY
        return Mapping2D(listOf(ax, 0.0, 0.5 - (0.5 + offsetX) * ax, 0.0, ay, 0.5 - (0.5 + offsetY) * ay, 0.0, 0.0, 1.0))
    }

    companion object {
        /** INMO Air3: 36 deg display inside an assumed ~78 deg horizontal camera FOV (to be measured on the device). */
        const val DEFAULT_SCALE = 36f / 78f

        fun forFov(displayFovDeg: Float, cameraFovDeg: Float): HeadGazeCalibration {
            val s = (displayFovDeg / cameraFovDeg.coerceAtLeast(1f)).coerceIn(0.05f, 1f)
            return HeadGazeCalibration(scaleX = s, scaleY = s)
        }

        /**
         * Fits the calibration from (display dot, observed camera point) pairs. 1 pair -> offsets only (scale kept from
         * [prior]); >= 2 pairs spread enough on an axis -> least-squares scale + offset on that axis.
         */
        fun fit(pairs: List<Pair<Pair<Float, Float>, Pair<Float, Float>>>, prior: HeadGazeCalibration = HeadGazeCalibration()): HeadGazeCalibration? {
            if (pairs.isEmpty()) return null
            fun axis(sel: (Pair<Float, Float>) -> Float, priorScale: Float): Pair<Float, Float> {
                val xs = pairs.map { sel(it.first) - 0.5f }
                val ys = pairs.map { sel(it.second) - 0.5f }
                val mx = xs.average().toFloat(); val my = ys.average().toFloat()
                var sxx = 0f; var sxy = 0f
                for (i in xs.indices) { sxx += (xs[i] - mx) * (xs[i] - mx); sxy += (xs[i] - mx) * (ys[i] - my) }
                val scale = if (pairs.size >= 2 && sxx > 0.01f) (sxy / sxx).takeIf { it in 0.05f..1.5f } ?: priorScale else priorScale
                return scale to (my - scale * mx)
            }
            val (sx, ox) = axis({ it.first }, prior.scaleX)
            val (sy, oy) = axis({ it.second }, prior.scaleY)
            if (abs(ox) > 0.45f || abs(oy) > 0.45f) return null // the target was not where the dot was: reject
            return HeadGazeCalibration(ox, oy, sx, sy, pairs.size)
        }
    }
}

/**
 * Head-gaze "fixation": how long the head has been held still (angular speed under [stillDegPerS]). Gives the
 * snapshot a fix_ms comparable to an eye tracker's, so long-fixation features (OCR on dwell) keep working.
 */
class HeadFixation(private val stillDegPerS: Float = 12f, private val maxGapMs: Long = 500) {
    private var lastYaw = Float.NaN
    private var lastPitch = Float.NaN
    private var lastT = 0L
    private var stillSince: Long? = null

    fun update(yawDeg: Float, pitchDeg: Float, tMs: Long): Float {
        if (lastYaw.isNaN() || tMs - lastT > maxGapMs || tMs <= lastT) {
            lastYaw = yawDeg; lastPitch = pitchDeg; lastT = tMs; stillSince = tMs
            return 0f
        }
        val dt = (tMs - lastT) / 1000f
        var dy = yawDeg - lastYaw
        if (dy > 180f) dy -= 360f
        if (dy < -180f) dy += 360f
        val dp = pitchDeg - lastPitch
        val speed = sqrt(dy * dy + dp * dp) / max(dt, 1e-3f)
        lastYaw = yawDeg; lastPitch = pitchDeg; lastT = tMs
        if (speed > stillDegPerS) stillSince = tMs
        return (tMs - (stillSince ?: tMs)).toFloat()
    }
}
