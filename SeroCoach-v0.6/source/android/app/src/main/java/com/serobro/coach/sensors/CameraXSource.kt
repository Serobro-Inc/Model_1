package com.serobro.coach.sensors

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Matrix
import android.util.Log
import android.util.Size
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.withTimeoutOrNull
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.max

/**
 * Outward camera through CameraX ImageAnalysis (DESIGN section 2):
 *  - frames are downscaled so the longest side is <= 768 px and JPEG encoded for the model
 *  - idle: at most 1 frame / [idleIntervalMs] (default 2 s) on [frames]; on demand via [captureNow] when spoken to
 *  - [perceptionFrames]: small bitmaps (<= 640 px) for on-device perception at up to [perceptionFps] (section 9 budget)
 *  - privacy pause unbinds the camera entirely; frames are never written to disk
 */
class CameraXSource(
    private val context: Context,
    private val owner: LifecycleOwner,
    @Volatile var idleIntervalMs: Long = 2000,
    @Volatile var perceptionFps: Float = 4f,
    private val maxSide: Int = 768,
    private val jpegQuality: Int = 80,
    /** ImageAnalysis target (DESIGN 11: 1280x720 on the Air3; avoids continuous high-res capture / heat). */
    private val analysisSize: Size = Size(1280, 720),
) : CameraSource {
    private val tag = "CameraXSource"
    private val exec = Executors.newSingleThreadExecutor { r -> Thread(r, "sero-camera") }
    private val _frames = MutableSharedFlow<CameraFrame>(replay = 0, extraBufferCapacity = 1, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    override val frames: Flow<CameraFrame> = _frames.asSharedFlow()
    private val _perception = MutableSharedFlow<Pair<Bitmap, Long>>(extraBufferCapacity = 1, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    val perceptionFrames: SharedFlow<Pair<Bitmap, Long>> = _perception.asSharedFlow()
    private val _active = MutableStateFlow(false)
    override val active: Flow<Boolean> = _active

    private var provider: ProcessCameraProvider? = null
    private var analysis: ImageAnalysis? = null
    @Volatile private var paused = false
    @Volatile private var lastIdleMs = 0L
    @Volatile private var lastPerceptionMs = 0L
    private val pending = AtomicReference<CompletableDeferred<CameraFrame?>?>(null)
    /** Long side of the next on-demand frame (1024 for visual questions, shared/README.md "Visual Q&A"). */
    @Volatile private var pendingSide = maxSide

    fun start() {
        if (paused) return
        val f = ProcessCameraProvider.getInstance(context)
        f.addListener({
            try {
                val p = f.get(); provider = p
                val a = ImageAnalysis.Builder()
                    .setResolutionSelector(
                        ResolutionSelector.Builder()
                            .setResolutionStrategy(ResolutionStrategy(analysisSize, ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER))
                            .build(),
                    )
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                    .build()
                a.setAnalyzer(exec, ::analyze)
                p.unbindAll()
                p.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, a)
                analysis = a
                _active.value = true
            } catch (e: Exception) {
                Log.w(tag, "camera start failed", e)
                _active.value = false
            }
        }, ContextCompat.getMainExecutor(context))
    }

    private fun analyze(img: ImageProxy) {
        try {
            val now = System.currentTimeMillis()
            val want = pending.get()
            val idleDue = now - lastIdleMs >= idleIntervalMs
            val percDue = perceptionFps > 0f && now - lastPerceptionMs >= (1000f / perceptionFps).toLong()
            if (want == null && !idleDue && !percDue) return
            val full = img.toBitmap()
            val rot = img.imageInfo.rotationDegrees
            val side = if (want != null) maxOf(maxSide, pendingSide) else maxSide
            val scaled = scaleRotate(full, side, rot)
            if (scaled !== full) full.recycle()
            if (percDue) {
                lastPerceptionMs = now
                val small = if (max(scaled.width, scaled.height) > 640) scaleRotate(scaled, 640, 0).let { if (it === scaled) scaled.copy(Bitmap.Config.ARGB_8888, false) else it }
                    else scaled.copy(Bitmap.Config.ARGB_8888, false)
                _perception.tryEmit(small to now)
            }
            if (want != null || idleDue) {
                val out = ByteArrayOutputStream()
                scaled.compress(Bitmap.CompressFormat.JPEG, jpegQuality, out)
                val frame = CameraFrame(out.toByteArray(), scaled.width, scaled.height, now)
                if (idleDue && side == maxSide) { lastIdleMs = now; _frames.tryEmit(frame) }
                if (want != null && pending.compareAndSet(want, null)) want.complete(frame)
            }
            scaled.recycle()
        } catch (e: Exception) {
            Log.w(tag, "analyze", e)
        } finally {
            img.close()
        }
    }

    override suspend fun captureNow(timeoutMs: Long): CameraFrame? = captureNow(timeoutMs, maxSide)

    /** On-demand frame with the long side scaled to [side] px (768 normal, 1024 for visual questions). */
    suspend fun captureNow(timeoutMs: Long, side: Int): CameraFrame? {
        if (paused || !_active.value) return null
        pendingSide = side.coerceIn(320, 1600)
        val d = CompletableDeferred<CameraFrame?>()
        pending.set(d)
        return withTimeoutOrNull(timeoutMs) { d.await() }.also { pending.compareAndSet(d, null) }
    }

    override fun setPaused(paused: Boolean) {
        this.paused = paused
        if (paused) {
            ContextCompat.getMainExecutor(context).execute {
                provider?.unbindAll(); analysis = null; _active.value = false
            }
            pending.getAndSet(null)?.complete(null)
        } else start()
    }

    override fun stop() {
        ContextCompat.getMainExecutor(context).execute { provider?.unbindAll(); _active.value = false }
        exec.shutdown()
    }

    companion object {
        fun scaleRotate(src: Bitmap, maxSide: Int, rotation: Int): Bitmap {
            val s = maxSide.toFloat() / max(src.width, src.height)
            if (s >= 1f && rotation == 0) return src
            val m = Matrix()
            if (s < 1f) m.postScale(s, s)
            if (rotation != 0) m.postRotate(rotation.toFloat())
            return Bitmap.createBitmap(src, 0, 0, src.width, src.height, m, true)
        }
    }
}
