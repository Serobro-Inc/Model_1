package com.serobro.coach.state

import kotlinx.serialization.Serializable
import kotlin.math.abs
import kotlin.math.sqrt

/** A 2D point mapping (affine or projective). Coefficients are row-major 3x3 with h[8] = 1. */
@Serializable
data class Mapping2D(val h: List<Double>) {
    init {
        require(h.size == 9)
    }

    fun map(x: Float, y: Float): Pair<Float, Float> {
        val w = h[6] * x + h[7] * y + h[8]
        val ww = if (abs(w) < 1e-9) 1e-9 else w
        return ((h[0] * x + h[1] * y + h[2]) / ww).toFloat() to ((h[3] * x + h[4] * y + h[5]) / ww).toFloat()
    }

    val isAffine: Boolean get() = h[6] == 0.0 && h[7] == 0.0

    companion object {
        val IDENTITY = Mapping2D(listOf(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))

        /** Default eye-vector (-1..1) to camera-frame (0..1) mapping used before calibration. */
        val DEFAULT_EYE = Mapping2D(listOf(0.5, 0.0, 0.5, 0.0, 0.5, 0.5, 0.0, 0.0, 1.0))
    }
}

/**
 * Least-squares fitting of affine (>= 3 points) and homography (>= 4 points) mappings. Used for:
 *  - gaze calibration: raw eye vector -> outward camera frame (5-point routine)
 *  - HUD registration: camera frame fraction -> display fraction (the same fit, with display targets)
 */
object PointFit {
    fun affine(src: List<Pair<Float, Float>>, dst: List<Pair<Float, Float>>): Mapping2D? {
        require(src.size == dst.size)
        if (src.size < 3) return null
        // Solve separately for x' = a x + b y + c and y' = d x + e y + f
        val a = Array(src.size) { i -> doubleArrayOf(src[i].first.toDouble(), src[i].second.toDouble(), 1.0) }
        val px = lstsq(a, DoubleArray(src.size) { dst[it].first.toDouble() }) ?: return null
        val py = lstsq(a, DoubleArray(src.size) { dst[it].second.toDouble() }) ?: return null
        return Mapping2D(listOf(px[0], px[1], px[2], py[0], py[1], py[2], 0.0, 0.0, 1.0))
    }

    /** DLT with h33 = 1, least squares over all points (normal equations). */
    fun homography(src: List<Pair<Float, Float>>, dst: List<Pair<Float, Float>>): Mapping2D? {
        require(src.size == dst.size)
        if (src.size < 4) return null
        val rows = ArrayList<DoubleArray>()
        val rhs = ArrayList<Double>()
        for (i in src.indices) {
            val x = src[i].first.toDouble(); val y = src[i].second.toDouble()
            val u = dst[i].first.toDouble(); val v = dst[i].second.toDouble()
            rows += doubleArrayOf(x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y); rhs += u
            rows += doubleArrayOf(0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y); rhs += v
        }
        val p = lstsq(rows.toTypedArray(), rhs.toDoubleArray()) ?: return null
        return Mapping2D(p.toList() + 1.0)
    }

    fun rmsError(m: Mapping2D, src: List<Pair<Float, Float>>, dst: List<Pair<Float, Float>>): Float {
        if (src.isEmpty()) return 0f
        var s = 0.0
        for (i in src.indices) {
            val (u, v) = m.map(src[i].first, src[i].second)
            val dx = u - dst[i].first; val dy = v - dst[i].second
            s += (dx * dx + dy * dy).toDouble()
        }
        return sqrt(s / src.size).toFloat()
    }

    /** Solves min ||A p - b|| through the normal equations with partial-pivot Gaussian elimination. */
    fun lstsq(a: Array<DoubleArray>, b: DoubleArray): DoubleArray? {
        val n = a[0].size
        val m = Array(n) { DoubleArray(n + 1) }
        for (r in a.indices) {
            for (i in 0 until n) {
                for (j in 0 until n) m[i][j] += a[r][i] * a[r][j]
                m[i][n] += a[r][i] * b[r]
            }
        }
        for (c in 0 until n) {
            var piv = c
            for (r in c + 1 until n) if (abs(m[r][c]) > abs(m[piv][c])) piv = r
            if (abs(m[piv][c]) < 1e-12) return null
            val tmp = m[c]; m[c] = m[piv]; m[piv] = tmp
            for (r in 0 until n) {
                if (r == c) continue
                val f = m[r][c] / m[c][c]
                if (f == 0.0) continue
                for (k in c..n) m[r][k] -= f * m[c][k]
            }
        }
        return DoubleArray(n) { m[it][n] / m[it][it] }
    }
}

/**
 * 5-point gaze calibration (DESIGN section 2): the HUD shows targets at the centre and four corners; while the user
 * fixates each one, raw eye vectors are averaged. Then an affine fit (robust with 5 points) is computed; a
 * homography is used instead when it reduces the error clearly (wide-FOV trackers with projective distortion).
 */
class GazeCalibration {
    @Serializable
    data class Result(val mapping: Mapping2D, val rmsError: Float, val kind: String)

    /** Calibration targets in camera-frame fractions. */
    val targets: List<Pair<Float, Float>> = listOf(0.5f to 0.5f, 0.15f to 0.15f, 0.85f to 0.15f, 0.85f to 0.85f, 0.15f to 0.85f)

    private val collected = HashMap<Int, MutableList<Pair<Float, Float>>>()

    fun reset() = collected.clear()

    fun addSample(targetIndex: Int, eyeX: Float, eyeY: Float) {
        require(targetIndex in targets.indices)
        collected.getOrPut(targetIndex) { ArrayList() }.add(eyeX to eyeY)
    }

    fun complete(minSamplesPerTarget: Int = 5): Boolean =
        targets.indices.all { (collected[it]?.size ?: 0) >= minSamplesPerTarget }

    /** Uses the per-target median eye vector (rejects saccade samples) and fits. */
    fun fit(): Result? {
        val src = ArrayList<Pair<Float, Float>>()
        val dst = ArrayList<Pair<Float, Float>>()
        for (i in targets.indices) {
            val s = collected[i] ?: continue
            if (s.isEmpty()) continue
            val mx = s.map { it.first }.sorted()[s.size / 2]
            val my = s.map { it.second }.sorted()[s.size / 2]
            src += mx to my; dst += targets[i]
        }
        return fitPoints(src, dst)
    }

    companion object {
        fun fitPoints(src: List<Pair<Float, Float>>, dst: List<Pair<Float, Float>>): Result? {
            val aff = PointFit.affine(src, dst) ?: return null
            val affErr = PointFit.rmsError(aff, src, dst)
            if (src.size >= 5) {
                val hom = PointFit.homography(src, dst)
                if (hom != null) {
                    val homErr = PointFit.rmsError(hom, src, dst)
                    if (homErr < affErr * 0.7f) return Result(hom, homErr, "homography")
                }
            }
            return Result(aff, affErr, "affine")
        }
    }
}
