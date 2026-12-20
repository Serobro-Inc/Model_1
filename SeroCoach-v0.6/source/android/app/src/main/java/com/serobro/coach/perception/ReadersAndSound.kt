package com.serobro.coach.perception

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.util.Log
import com.google.mediapipe.tasks.audio.audioclassifier.AudioClassifier
import com.google.mediapipe.tasks.audio.core.RunningMode as AudioRunningMode
import com.google.mediapipe.tasks.components.containers.AudioData
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import com.serobro.coach.state.SoundEvent
import kotlinx.coroutines.suspendCancellableCoroutine
import java.io.Closeable
import kotlin.coroutines.resume

/** ML Kit on-device OCR (DESIGN section 9): on demand or on a long gaze fixation; prefers text near the gaze point. */
class TextReader : Closeable {
    private val rec by lazy { TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS) }

    suspend fun read(bmp: Bitmap, gx: Float?, gy: Float?, maxChars: Int = 200): String? = suspendCancellableCoroutine { cont ->
        rec.process(InputImage.fromBitmap(bmp, 0))
            .addOnSuccessListener { t ->
                val blocks = t.textBlocks
                if (blocks.isEmpty()) { cont.resume(null); return@addOnSuccessListener }
                val w = bmp.width.toFloat(); val h = bmp.height.toFloat()
                val ordered = if (gx == null || gy == null) blocks else blocks.sortedBy { b ->
                    val r = b.boundingBox ?: return@sortedBy Float.MAX_VALUE
                    val cx = r.exactCenterX() / w; val cy = r.exactCenterY() / h
                    (cx - gx) * (cx - gx) + (cy - gy) * (cy - gy)
                }
                val text = ordered.joinToString(" | ") { it.text.replace('\n', ' ') }.trim()
                cont.resume(text.take(maxChars).ifBlank { null })
            }
            .addOnFailureListener { cont.resume(null) }
    }

    override fun close() = rec.close()
}

/** ML Kit barcode/QR scanning -> raw values (product lookups go through the nutrition coach). */
class BarcodeReader : Closeable {
    private val scanner by lazy { BarcodeScanning.getClient() }

    suspend fun scan(bmp: Bitmap): List<String> = suspendCancellableCoroutine { cont ->
        scanner.process(InputImage.fromBitmap(bmp, 0))
            .addOnSuccessListener { list -> cont.resume(list.mapNotNull { it.rawValue?.take(120) }.distinct().take(3)) }
            .addOnFailureListener { cont.resume(emptyList()) }
    }

    override fun close() = scanner.close()
}

/**
 * Microphone analysis in one place, so the mic is opened once: yamnet sound events every ~1 s (MediaPipe Tasks Audio),
 * plus the PCM window handed to the prosody analyser. Runs only while the user has consented to the microphone and
 * the speech recogniser is not holding the mic (Android allows one capture client at a time on most devices).
 */
class SoundEngine(private val context: Context) : Closeable {
    private var classifier: AudioClassifier? = null
    private var record: AudioRecord? = null
    private var failed = false
    val sampleRate = 16000

    private fun cls(): AudioClassifier? {
        if (classifier != null || failed) return classifier
        if (!Models.exists(context, Models.YAMNET)) { failed = true; return null }
        classifier = runCatching {
            AudioClassifier.createFromOptions(
                context,
                AudioClassifier.AudioClassifierOptions.builder()
                    .setBaseOptions(Models.base(Models.YAMNET))
                    .setRunningMode(AudioRunningMode.AUDIO_CLIPS)
                    .setMaxResults(5)
                    .setScoreThreshold(0.25f)
                    .build(),
            )
        }.onFailure { failed = true; Log.w("SoundEngine", "init", it) }.getOrNull()
        return classifier
    }

    @SuppressLint("MissingPermission")
    fun start(): Boolean {
        if (record != null) return true
        val min = AudioRecord.getMinBufferSize(sampleRate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_FLOAT)
        if (min <= 0) return false
        val r = runCatching {
            AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, sampleRate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_FLOAT, maxOf(min, sampleRate * 4))
        }.getOrNull() ?: return false
        if (r.state != AudioRecord.STATE_INITIALIZED) { r.release(); return false }
        r.startRecording()
        record = r
        return true
    }

    fun stop() {
        runCatching { record?.stop(); record?.release() }
        record = null
    }

    /** Blocking read of [seconds] of audio (call on a background thread). */
    fun readWindow(seconds: Float = 1f): FloatArray? {
        val r = record ?: return null
        val n = (sampleRate * seconds).toInt()
        val buf = FloatArray(n)
        var off = 0
        while (off < n) {
            val k = r.read(buf, off, n - off, AudioRecord.READ_BLOCKING)
            if (k <= 0) return null
            off += k
        }
        return buf
    }

    fun classify(pcm: FloatArray): List<SoundEvent> {
        val c = cls() ?: return emptyList()
        return runCatching {
            val fmt = AudioFormat.Builder().setChannelMask(AudioFormat.CHANNEL_IN_MONO).setSampleRate(sampleRate).setEncoding(AudioFormat.ENCODING_PCM_FLOAT).build()
            val data = AudioData.create(fmt, pcm.size)
            data.load(pcm)
            val res = c.classify(data)
            res.classificationResults().flatMap { it.classifications() }.flatMap { it.categories() }
                .groupBy { it.categoryName() }.map { (k, v) -> SoundEvent(k, (v.maxOf { it.score() } * 100).toInt() / 100f) }
                .sortedByDescending { it.score }.take(4)
        }.getOrElse { Log.w("SoundEngine", "classify", it); emptyList() }
    }

    override fun close() {
        stop(); runCatching { classifier?.close() }; classifier = null
    }

    companion object {
        /** yamnet labels that matter for safety / context; others are only kept when confident. */
        val SAFETY_LABELS = setOf("Siren", "Civil defense siren", "Ambulance (siren)", "Police car (siren)", "Fire engine, fire truck (siren)", "Vehicle horn, car horn, honking", "Car alarm", "Smoke detector, smoke alarm", "Fire alarm", "Alarm", "Baby cry, infant cry", "Screaming", "Glass", "Shatter", "Explosion")

        fun keep(events: List<SoundEvent>): List<SoundEvent> =
            events.filter { it.label in SAFETY_LABELS || it.score >= 0.5f }
    }
}
