package com.serobro.coach.perception

import android.content.Context
import android.graphics.Bitmap
import android.util.Log
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.framework.image.ByteBufferExtractor
import com.google.mediapipe.framework.image.MPImage
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker
import com.google.mediapipe.tasks.vision.gesturerecognizer.GestureRecognizer
import com.google.mediapipe.tasks.vision.imageclassifier.ImageClassifier
import com.google.mediapipe.tasks.vision.imageembedder.ImageEmbedder
import com.google.mediapipe.tasks.vision.imagesegmenter.ImageSegmenter
import com.google.mediapipe.tasks.vision.objectdetector.ObjectDetector
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarker
import com.serobro.coach.state.DetectedObject
import java.io.Closeable

/** Model files copied by Gradle into assets/models (DESIGN section 9). */
object Models {
    const val DET_LITE0 = "models/efficientdet_lite0.tflite"
    const val DET_LITE2 = "models/efficientdet_lite2.tflite"
    const val CLASSIFIER = "models/efficientnet_lite0.tflite"
    const val SEGMENTER = "models/deeplab_v3.tflite"
    const val GESTURE = "models/gesture_recognizer.task"
    const val HAND = "models/hand_landmarker.task"
    const val POSE = "models/pose_landmarker_lite.task"
    const val FACE = "models/face_landmarker.task"
    const val EMBEDDER = "models/mobilenet_v3_small_embedder.tflite"
    const val YAMNET = "models/yamnet.tflite"

    fun exists(context: Context, path: String): Boolean = runCatching {
        context.assets.openFd(path).use { true }
    }.getOrElse { runCatching { context.assets.open(path).use { true } }.getOrDefault(false) }

    fun base(path: String, gpu: Boolean = false): BaseOptions =
        BaseOptions.builder().setModelAssetPath(path).setDelegate(if (gpu) Delegate.GPU else Delegate.CPU).build()

    fun image(bmp: Bitmap): MPImage = BitmapImageBuilder(bmp).build()
}

private const val TAG = "Perception"

/** Lazily created MediaPipe task; null (feature off) when the model is missing or init fails. */
abstract class LazyEngine<T : AutoCloseable>(protected val context: Context, private val model: String) : Closeable {
    private var task: T? = null
    private var failed = false

    protected abstract fun create(): T

    @Synchronized
    fun get(): T? {
        if (task != null || failed) return task
        if (!Models.exists(context, model)) { failed = true; Log.i(TAG, "model missing: $model"); return null }
        task = runCatching { create() }.onFailure { failed = true; Log.w(TAG, "init $model", it) }.getOrNull()
        return task
    }

    val available: Boolean get() = get() != null

    @Synchronized
    override fun close() {
        runCatching { task?.close() }; task = null
    }
}

class ObjectDetectorEngine(context: Context, accurate: Boolean = false) :
    LazyEngine<ObjectDetector>(context, if (accurate && Models.exists(context, Models.DET_LITE2)) Models.DET_LITE2 else Models.DET_LITE0) {
    private val path = if (accurate && Models.exists(context, Models.DET_LITE2)) Models.DET_LITE2 else Models.DET_LITE0

    override fun create(): ObjectDetector = ObjectDetector.createFromOptions(
        context,
        ObjectDetector.ObjectDetectorOptions.builder()
            .setBaseOptions(Models.base(path))
            .setRunningMode(RunningMode.IMAGE)
            .setMaxResults(8)
            .setScoreThreshold(0.4f)
            .build(),
    )

    fun detect(bmp: Bitmap): List<DetectedObject> {
        val d = get() ?: return emptyList()
        val w = bmp.width.toFloat(); val h = bmp.height.toFloat()
        return runCatching {
            d.detect(Models.image(bmp)).detections().mapNotNull { det ->
                val c = det.categories().firstOrNull() ?: return@mapNotNull null
                val b = det.boundingBox()
                DetectedObject(
                    c.categoryName(), (c.score() * 100).toInt() / 100f,
                    listOf(b.left / w, b.top / h, b.width() / w, b.height() / h).map { (it.coerceIn(0f, 1f) * 1000).toInt() / 1000f },
                )
            }
        }.getOrElse { Log.w(TAG, "detect", it); emptyList() }
    }

    companion object {
        /** The object under (or nearest to) the gaze point = gaze.target. */
        fun underGaze(objs: List<DetectedObject>, gx: Float, gy: Float): DetectedObject? {
            val inside = objs.filter { o -> gx in o.box[0]..(o.box[0] + o.box[2]) && gy in o.box[1]..(o.box[1] + o.box[3]) }
            if (inside.isNotEmpty()) return inside.minByOrNull { it.box[2] * it.box[3] }
            return objs.minByOrNull { o ->
                val cx = o.box[0] + o.box[2] / 2; val cy = o.box[1] + o.box[3] / 2
                (cx - gx) * (cx - gx) + (cy - gy) * (cy - gy)
            }?.takeIf { o ->
                val cx = o.box[0] + o.box[2] / 2; val cy = o.box[1] + o.box[3] / 2
                (cx - gx) * (cx - gx) + (cy - gy) * (cy - gy) < 0.01f
            }
        }
    }
}

/** efficientnet_lite0 scene/objects labels + deeplab_v3 segmentation shares for hazards. */
class SceneClassifier(context: Context) : Closeable {
    private val cls = object : LazyEngine<ImageClassifier>(context, Models.CLASSIFIER) {
        override fun create(): ImageClassifier = ImageClassifier.createFromOptions(
            context,
            ImageClassifier.ImageClassifierOptions.builder()
                .setBaseOptions(Models.base(Models.CLASSIFIER))
                .setRunningMode(RunningMode.IMAGE)
                .setMaxResults(3)
                .setScoreThreshold(0.15f)
                .build(),
        )
    }
    private val seg = object : LazyEngine<ImageSegmenter>(context, Models.SEGMENTER) {
        override fun create(): ImageSegmenter = ImageSegmenter.createFromOptions(
            context,
            ImageSegmenter.ImageSegmenterOptions.builder()
                .setBaseOptions(Models.base(Models.SEGMENTER))
                .setRunningMode(RunningMode.IMAGE)
                .setOutputCategoryMask(true)
                .setOutputConfidenceMasks(false)
                .build(),
        )
    }

    fun labels(bmp: Bitmap): List<String> {
        val c = cls.get() ?: return emptyList()
        return runCatching {
            c.classify(Models.image(bmp)).classificationResult().classifications().firstOrNull()?.categories()
                ?.map { it.categoryName().substringBefore(',').trim() }.orEmpty()
        }.getOrElse { emptyList() }
    }

    /** Share of the lower-centre region (where the path ahead is) per PASCAL VOC class. */
    fun lowerCentreShares(bmp: Bitmap): Map<String, Float> {
        val s = seg.get() ?: return emptyMap()
        return runCatching {
            val res = s.segment(Models.image(bmp))
            val mask = res.categoryMask().orElse(null) ?: return emptyMap()
            val buf = ByteBufferExtractor.extract(mask)
            val w = mask.width; val h = mask.height
            val counts = IntArray(VOC.size)
            var total = 0
            for (y in h / 2 until h) for (x in w / 4 until 3 * w / 4) {
                val v = buf.get(y * w + x).toInt() and 0xFF
                if (v < counts.size) counts[v]++
                total++
            }
            if (total == 0) emptyMap() else VOC.indices.filter { counts[it] > 0 }.associate { VOC[it] to counts[it] / total.toFloat() }
        }.getOrElse { Log.w(TAG, "segment", it); emptyMap() }
    }

    override fun close() { cls.close(); seg.close() }

    companion object {
        val VOC = listOf(
            "background", "aeroplane", "bicycle", "bird", "boat", "bottle", "bus", "car", "cat", "chair", "cow",
            "diningtable", "dog", "horse", "motorbike", "person", "pottedplant", "sheep", "sofa", "train", "tv",
        )
    }
}

data class HandResult(val label: String, val score: Float, val handedness: String, val landmarks: List<Lm>, val who: String)

/**
 * gesture_recognizer: gestures + 21 landmarks per hand. Hands entering from the bottom of the frame and large
 * (close to the camera) are the USER's; others are "other" and only used as conversational cues.
 */
class GestureEngine(context: Context) : LazyEngine<GestureRecognizer>(context, Models.GESTURE) {
    override fun create(): GestureRecognizer = GestureRecognizer.createFromOptions(
        context,
        GestureRecognizer.GestureRecognizerOptions.builder()
            .setBaseOptions(Models.base(Models.GESTURE))
            .setRunningMode(RunningMode.IMAGE)
            .setNumHands(2)
            .setMinHandDetectionConfidence(0.5f)
            .build(),
    )

    fun recognize(bmp: Bitmap): List<HandResult> {
        val g = get() ?: return emptyList()
        return runCatching {
            val r = g.recognize(Models.image(bmp))
            r.landmarks().indices.map { i ->
                val lms = r.landmarks()[i].map { Lm(it.x(), it.y(), it.z()) }
                val top = r.gestures().getOrNull(i)?.firstOrNull()
                val hand = r.handedness().getOrNull(i)?.firstOrNull()?.categoryName() ?: ""
                HandResult(top?.categoryName() ?: "None", top?.score() ?: 0f, hand.lowercase(), lms, whoseHand(lms))
            }
        }.getOrElse { Log.w(TAG, "gesture", it); emptyList() }
    }

    companion object {
        fun whoseHand(lms: List<Lm>): String {
            if (lms.isEmpty()) return "other"
            val minX = lms.minOf { it.x }; val maxX = lms.maxOf { it.x }
            val minY = lms.minOf { it.y }; val maxY = lms.maxOf { it.y }
            val size = maxOf(maxX - minX, maxY - minY)
            val wristLow = lms[0].y > 0.55f
            return if (size > 0.18f && wristLow) "user" else "other"
        }
    }
}

class PoseEngine(context: Context) : LazyEngine<PoseLandmarker>(context, Models.POSE) {
    val reps = RepCounter("squat")

    override fun create(): PoseLandmarker = PoseLandmarker.createFromOptions(
        context,
        PoseLandmarker.PoseLandmarkerOptions.builder()
            .setBaseOptions(Models.base(Models.POSE))
            .setRunningMode(RunningMode.IMAGE)
            .setNumPoses(1)
            .build(),
    )

    fun landmarks(bmp: Bitmap): List<Lm>? {
        val p = get() ?: return null
        return runCatching {
            p.detect(Models.image(bmp)).landmarks().firstOrNull()?.map { Lm(it.x(), it.y(), it.z()) }
        }.getOrNull()
    }
}

/**
 * face_landmarker blendshapes -> expression scores. GUARDRAILS (DESIGN section 9): only called when
 * [SocialCueGuard.faceExpressionsAllowed]; nothing is stored, no embeddings, no identity, aggregate output only.
 * [countFaces] (no expressions) is used for the conversation detector even when expressions are off.
 */
class FaceExpressionEngine(context: Context) : LazyEngine<FaceLandmarker>(context, Models.FACE) {
    data class Faces(val count: Int, val nearGaze: Boolean, val expr: Pair<String, Float>?, val boxes: List<FloatArray>)

    override fun create(): FaceLandmarker = FaceLandmarker.createFromOptions(
        context,
        FaceLandmarker.FaceLandmarkerOptions.builder()
            .setBaseOptions(Models.base(Models.FACE))
            .setRunningMode(RunningMode.IMAGE)
            .setNumFaces(3)
            .setOutputFaceBlendshapes(true)
            .build(),
    )

    fun analyze(bmp: Bitmap, gx: Float?, gy: Float?, expressionsAllowed: Boolean): Faces {
        val f = get() ?: return Faces(0, false, null, emptyList())
        return runCatching {
            val r = f.detect(Models.image(bmp))
            val boxes = r.faceLandmarks().map { lms ->
                val minX = lms.minOf { it.x() }; val maxX = lms.maxOf { it.x() }
                val minY = lms.minOf { it.y() }; val maxY = lms.maxOf { it.y() }
                floatArrayOf(minX, minY, maxX - minX, maxY - minY)
            }
            val nearIdx = if (gx == null || gy == null) -1 else boxes.indexOfFirst { b ->
                gx in (b[0] - 0.05f)..(b[0] + b[2] + 0.05f) && gy in (b[1] - 0.05f)..(b[1] + b[3] + 0.05f)
            }
            var expr: Pair<String, Float>? = null
            if (expressionsAllowed && boxes.isNotEmpty()) {
                val idx = if (nearIdx >= 0) nearIdx else 0
                val bs = r.faceBlendshapes().orElse(null)?.getOrNull(idx)
                if (bs != null) expr = ExpressionMapper.top(bs.associate { it.categoryName() to it.score() })
            }
            Faces(boxes.size, nearIdx >= 0, expr, boxes)
        }.getOrElse { Faces(0, false, null, emptyList()) }
    }
}

/** mobilenet_v3 image embedder for "teach my keys" personal objects. */
class EmbedderEngine(context: Context) : LazyEngine<ImageEmbedder>(context, Models.EMBEDDER) {
    override fun create(): ImageEmbedder = ImageEmbedder.createFromOptions(
        context,
        ImageEmbedder.ImageEmbedderOptions.builder()
            .setBaseOptions(Models.base(Models.EMBEDDER))
            .setRunningMode(RunningMode.IMAGE)
            .setL2Normalize(true)
            .setQuantize(false)
            .build(),
    )

    fun embed(bmp: Bitmap): FloatArray? {
        val e = get() ?: return null
        return runCatching { e.embed(Models.image(bmp)).embeddingResult().embeddings().first().floatEmbedding() }.getOrNull()
    }
}
