package com.serobro.coach.perception

import com.serobro.coach.state.MoodFusion
import com.serobro.coach.state.RollingMedian
import com.serobro.coach.state.VoiceBlock
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.sqrt
import kotlin.math.tanh

/** YIN fundamental-frequency estimator (de Cheveigné & Kawahara 2002). Pure Kotlin. */
class Yin(
    private val sampleRate: Int = 16000,
    private val minHz: Float = 60f,
    private val maxHz: Float = 450f,
    private val threshold: Float = 0.15f,
) {
    val tauMin = (sampleRate / maxHz).toInt()
    val tauMax = (sampleRate / minHz).toInt()

    /** Returns the pitch in Hz, or null when the frame is unvoiced. Frame length must exceed 2 * tauMax. */
    fun pitch(frame: FloatArray, offset: Int = 0, length: Int = frame.size): Float? {
        val w = length - tauMax
        if (w <= tauMin) return null
        val d = FloatArray(tauMax + 1)
        for (tau in 1..tauMax) {
            var s = 0f
            var j = offset
            val end = offset + w
            while (j < end) {
                val diff = frame[j] - frame[j + tau]
                s += diff * diff
                j++
            }
            d[tau] = s
        }
        // cumulative mean normalised difference
        val cm = FloatArray(tauMax + 1)
        cm[0] = 1f
        var run = 0f
        for (tau in 1..tauMax) {
            run += d[tau]
            cm[tau] = if (run == 0f) 1f else d[tau] * tau / run
        }
        var tau = tauMin
        var found = -1
        while (tau <= tauMax) {
            if (cm[tau] < threshold) {
                while (tau + 1 <= tauMax && cm[tau + 1] < cm[tau]) tau++
                found = tau; break
            }
            tau++
        }
        if (found < 0) return null
        // parabolic interpolation
        val t = found
        val better = if (t > 1 && t < tauMax) {
            val s0 = cm[t - 1]; val s1 = cm[t]; val s2 = cm[t + 1]
            val den = 2f * (2f * s1 - s2 - s0)
            if (abs(den) < 1e-9f) t.toFloat() else t + (s2 - s0) / den
        } else t.toFloat()
        return sampleRate / better
    }
}

/** Prosodic features of one speech segment (DESIGN section 9). */
data class ProsodyFeatures(
    val pitchHz: Float?,
    /** Pitch standard deviation in semitones (intonation variability). */
    val pitchStdSt: Float,
    val energyDb: Float,
    /** Syllable nuclei per second of speech. */
    val speechRate: Float,
    /** Local jitter (relative period perturbation, 0..). */
    val jitter: Float,
    /** Local shimmer (relative amplitude perturbation, 0..). */
    val shimmer: Float,
    /** Share of the segment that is silence/pause, 0..1. */
    val pauseRatio: Float,
    val voicedRatio: Float,
    val durationS: Float,
)

object ProsodyExtractor {
    const val FRAME = 1024
    const val HOP = 512

    fun rms(x: FloatArray, off: Int, len: Int): Float {
        var s = 0.0
        for (i in off until off + len) s += x[i] * x[i]
        return sqrt(s / len).toFloat()
    }

    fun db(r: Float) = 20f * log10(max(r, 1e-6f))

    fun extract(pcm: FloatArray, sampleRate: Int = 16000, yin: Yin = Yin(sampleRate)): ProsodyFeatures {
        val n = if (pcm.size < FRAME) 0 else (pcm.size - FRAME) / HOP + 1
        val dur = pcm.size / sampleRate.toFloat()
        if (n == 0) return ProsodyFeatures(null, 0f, -120f, 0f, 0f, 0f, 1f, 0f, dur)
        val rmsArr = FloatArray(n) { rms(pcm, it * HOP, FRAME) }
        val maxR = rmsArr.maxOrNull() ?: 0f
        // silence threshold: 10 % of the peak frame or an absolute floor
        val silence = max(maxR * 0.1f, 0.003f)
        val pitches = arrayOfNulls<Float>(n)
        for (i in 0 until n) if (rmsArr[i] > silence) pitches[i] = yin.pitch(pcm, i * HOP, FRAME)
        val voiced = pitches.filterNotNull()
        val pause = rmsArr.count { it <= silence } / n.toFloat()
        val speechFrames = rmsArr.filter { it > silence }
        val energyDb = if (speechFrames.isEmpty()) -120f else db(speechFrames.average().toFloat())
        val pitch = if (voiced.isEmpty()) null else voiced.sorted()[voiced.size / 2]
        val pitchStd = if (voiced.size < 2 || pitch == null) 0f else {
            val st = voiced.map { 12f * ln(it / pitch) / ln(2f) }
            val m = st.average().toFloat()
            sqrt(st.map { (it - m) * (it - m) }.average().toFloat())
        }
        // jitter / shimmer over consecutive voiced frames
        var jSum = 0f; var jN = 0; var sSum = 0f; var sN = 0
        for (i in 1 until n) {
            val a = pitches[i - 1]; val b = pitches[i]
            if (a != null && b != null) {
                val pa = 1f / a; val pb = 1f / b
                jSum += abs(pa - pb) / ((pa + pb) / 2f); jN++
                val ra = rmsArr[i - 1]; val rb = rmsArr[i]
                sSum += abs(ra - rb) / ((ra + rb) / 2f).coerceAtLeast(1e-6f); sN++
            }
        }
        // speech rate: peaks in the smoothed envelope of voiced frames, >= 120 ms apart, above the speech threshold
        val env = FloatArray(n) { i ->
            var s = 0f; var c = 0
            for (k in max(0, i - 1)..minOf(n - 1, i + 1)) { s += rmsArr[k]; c++ }
            s / c
        }
        val minGap = (0.12f * sampleRate / HOP).toInt().coerceAtLeast(1)
        var peaks = 0
        var lastPeak = -minGap
        for (i in 1 until n - 1) {
            if (pitches[i] != null && env[i] > silence * 2f && env[i] >= env[i - 1] && env[i] > env[i + 1] && i - lastPeak >= minGap) {
                peaks++; lastPeak = i
            }
        }
        val speechS = (1f - pause) * dur
        val rate = if (speechS < 0.2f) 0f else peaks / speechS
        return ProsodyFeatures(
            pitch, pitchStd, energyDb, rate,
            if (jN == 0) 0f else jSum / jN, if (sN == 0) 0f else sSum / sN,
            pause, voiced.size / n.toFloat(), dur,
        )
    }
}

/**
 * Prosody -> arousal 0..1, valence -1..1 and a label (calm, happy, tense, sad, angry, tired), normalised against the
 * speaker's own baseline (rolling medians), so a naturally loud or high-pitched voice is not read as "tense".
 * Used for the USER's own voice by default; other speakers only when the user opted in (see [SocialCueGuard]).
 * The neural SER model can replace [score] later behind the same output.
 */
class VoiceEmotionAnalyzer {
    private val pitchBase = RollingMedian(400)
    private val energyBase = RollingMedian(400)
    private val rateBase = RollingMedian(400)
    private val varBase = RollingMedian(400)

    val baselineSize: Int get() = pitchBase.size

    fun restore(pitch: List<Float>, energy: List<Float>, rate: List<Float>) {
        pitchBase.restore(pitch); energyBase.restore(energy); rateBase.restore(rate)
    }

    fun exportPitch() = pitchBase.values()
    fun exportEnergy() = energyBase.values()
    fun exportRate() = rateBase.values()

    /** Scores a segment; [learn] adds it to the baseline (only for calm-ish everyday speech of the enrolled user). */
    fun analyze(f: ProsodyFeatures, learn: Boolean = true): VoiceBlock? {
        if (f.voicedRatio < 0.1f || f.durationS < 0.8f || f.pitchHz == null) return null
        val out = score(f)
        if (learn) {
            pitchBase.add(f.pitchHz); energyBase.add(f.energyDb); rateBase.add(f.speechRate); varBase.add(f.pitchStdSt)
        }
        return out
    }

    fun score(f: ProsodyFeatures): VoiceBlock {
        val p0 = pitchBase.median() ?: f.pitchHz ?: 160f
        val e0 = energyBase.median() ?: -26f
        val r0 = rateBase.median() ?: 4f
        val v0 = varBase.median() ?: 2.5f
        val p = f.pitchHz ?: p0
        val zP = (12f * ln(p / p0) / ln(2f)) / 2.5f // 2.5 semitones ~ 1 sd
        val zE = (f.energyDb - e0) / 6f
        val zR = (f.speechRate - r0) / 1.2f
        val zV = (f.pitchStdSt - v0) / 1.5f
        val zJ = (f.jitter - 0.02f) / 0.015f
        val zS = (f.shimmer - 0.1f) / 0.08f
        val zPause = (f.pauseRatio - 0.3f) / 0.15f
        val arousal = sigmoid(0.8f * zP + 0.9f * zE + 0.5f * zR + 0.3f * zV - 0.3f * zPause)
        val valence = tanh(0.45f * zV + 0.15f * zR - 0.25f * zJ - 0.2f * zS - 0.25f * zPause + 0.1f * zP).coerceIn(-1f, 1f)
        val label = MoodFusion.label(arousal, valence)
        return VoiceBlock(round2(arousal), round2(valence), label)
    }

    private fun sigmoid(x: Float) = 1f / (1f + exp(-x))
    private fun round2(v: Float) = Math.round(v * 100f) / 100f
}

/**
 * Enrolled-user speaker gate. Smartglasses mics sit centimetres from the wearer's mouth, so the user's own voice is
 * both louder and spectrally stable. The gate combines (a) cosine similarity of the long-term average mel spectrum
 * to the enrolled voice print and (b) level relative to the enrolled level. No voice data leaves the device and the
 * print is not an identity of anyone else: other speakers are only classified as "other".
 */
class SpeakerGate(private val sampleRate: Int = 16000, private val bands: Int = 24) {
    var print: FloatArray? = null
        private set
    var enrolledDb: Float = -25f
        private set

    fun enroll(pcm: FloatArray): Boolean {
        val f = ltas(pcm) ?: return false
        print = f
        enrolledDb = ProsodyExtractor.db(ProsodyExtractor.rms(pcm, 0, pcm.size))
        return true
    }

    fun restore(p: FloatArray?, db: Float) {
        print = p; enrolledDb = db
    }

    /** "user" | "other" | "none" (silence). Without enrolment, loud close speech counts as the user. */
    fun classify(pcm: FloatArray, levelDb: Float): String {
        if (levelDb < -50f) return "none"
        val p = print ?: return if (levelDb > -32f) "user" else "other"
        val f = ltas(pcm) ?: return "none"
        val sim = Cosine.similarity(p, f)
        val levelOk = levelDb > enrolledDb - 10f
        return if (sim > 0.92f && levelOk) "user" else if (sim > 0.97f) "user" else "other"
    }

    /** Long-term average log-mel spectrum, mean-removed (gain invariant). */
    fun ltas(pcm: FloatArray): FloatArray? {
        val n = 512
        if (pcm.size < n) return null
        val acc = FloatArray(bands)
        var frames = 0
        val win = FloatArray(n) { (0.5 - 0.5 * kotlin.math.cos(2 * Math.PI * it / (n - 1))).toFloat() }
        val re = FloatArray(n); val im = FloatArray(n)
        var off = 0
        while (off + n <= pcm.size) {
            val r = ProsodyExtractor.rms(pcm, off, n)
            if (r > 0.003f) {
                for (i in 0 until n) { re[i] = pcm[off + i] * win[i]; im[i] = 0f }
                Fft.fft(re, im)
                val mel = melBands(re, im, n)
                for (b in 0 until bands) acc[b] += mel[b]
                frames++
            }
            off += n / 2
        }
        if (frames < 5) return null
        for (b in 0 until bands) acc[b] /= frames
        val m = acc.average().toFloat()
        for (b in 0 until bands) acc[b] -= m
        return acc
    }

    private fun melBands(re: FloatArray, im: FloatArray, n: Int): FloatArray {
        fun mel(f: Double) = 2595.0 * log10(1 + f / 700.0)
        fun inv(m: Double) = 700.0 * (Math.pow(10.0, m / 2595.0) - 1)
        val lo = mel(80.0); val hi = mel(min(7600.0, sampleRate / 2.0))
        val edges = DoubleArray(bands + 2) { inv(lo + (hi - lo) * it / (bands + 1)) }
        val out = FloatArray(bands)
        val binHz = sampleRate.toDouble() / n
        for (b in 0 until bands) {
            var s = 0.0
            val k0 = (edges[b] / binHz).toInt(); val k2 = (edges[b + 2] / binHz).toInt().coerceAtMost(n / 2)
            for (k in k0..k2) {
                val f = k * binHz
                val w = if (f < edges[b + 1]) (f - edges[b]) / (edges[b + 1] - edges[b]) else (edges[b + 2] - f) / (edges[b + 2] - edges[b + 1])
                if (w > 0) s += w * (re[k] * re[k] + im[k] * im[k])
            }
            out[b] = ln(s + 1e-9).toFloat()
        }
        return out
    }

    private fun min(a: Double, b: Double) = if (a < b) a else b
}

/** In-place radix-2 FFT. */
object Fft {
    fun fft(re: FloatArray, im: FloatArray) {
        val n = re.size
        require(n == im.size && n and (n - 1) == 0)
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while (j and bit != 0) { j = j xor bit; bit = bit shr 1 }
            j = j xor bit
            if (i < j) {
                var t = re[i]; re[i] = re[j]; re[j] = t
                t = im[i]; im[i] = im[j]; im[j] = t
            }
        }
        var len = 2
        while (len <= n) {
            val ang = -2 * Math.PI / len
            val wr = kotlin.math.cos(ang).toFloat(); val wi = kotlin.math.sin(ang).toFloat()
            var i = 0
            while (i < n) {
                var cr = 1f; var ci = 0f
                for (k in 0 until len / 2) {
                    val ur = re[i + k]; val ui = im[i + k]
                    val vr = re[i + k + len / 2] * cr - im[i + k + len / 2] * ci
                    val vi = re[i + k + len / 2] * ci + im[i + k + len / 2] * cr
                    re[i + k] = ur + vr; im[i + k] = ui + vi
                    re[i + k + len / 2] = ur - vr; im[i + k + len / 2] = ui - vi
                    val nr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = nr
                }
                i += len
            }
            len = len shl 1
        }
    }
}
