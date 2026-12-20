package com.serobro.coach.perception

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Bitmap
import android.os.BatteryManager
import android.os.PowerManager
import android.util.Log
import com.serobro.coach.core.PerceptionSettings
import com.serobro.coach.state.AudioBlock
import com.serobro.coach.state.DetectedObject
import com.serobro.coach.state.ExprScore
import com.serobro.coach.state.FacesBlock
import com.serobro.coach.state.GestureBlock
import com.serobro.coach.state.PoseBlock
import com.serobro.coach.state.VisionBlock
import com.serobro.coach.state.VoiceBlock
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Runs all on-device perception BEFORE the AI call (DESIGN section 9) and publishes the `vision` and `audio`
 * snapshot blocks. Throttled with [PerceptionBudget] by battery and thermal state.
 *
 * Mic arbitration: the hub owns the microphone for yamnet + prosody; when the speech recogniser needs it,
 * call [pauseAudio] and then [resumeAudio]. User-speech onsets are emitted on [userSpeechOnset] so the
 * speech layer can start recognising ("Hey <name>" wake phrase).
 */
class PerceptionHub(
    private val context: Context,
    private val scope: CoroutineScope,
    private val settings: () -> PerceptionSettings,
    private val gaze: () -> Triple<Float, Float, Float>?, // x, y, fixMs
    private val walking: () -> Boolean,
    private val place: () -> String?,
    private val vault: Pair<() -> String?, (String) -> Unit>,
    /** DESIGN 11 thermal/battery governor; null = the built-in battery/thermal check below. */
    private val power: (() -> com.serobro.coach.device.PowerBudget?)? = null,
) {
    private val tag = "PerceptionHub"
    private val budget = PerceptionBudget()

    val detector by lazy { ObjectDetectorEngine(context, settings().accurateDetector) }
    val scene by lazy { SceneClassifier(context) }
    val gestures by lazy { GestureEngine(context) }
    val pose by lazy { PoseEngine(context) }
    val faces by lazy { FaceExpressionEngine(context) }
    val embedder by lazy { EmbedderEngine(context) }
    val personal by lazy { PersonalObjectMemory(embedder, vault.first, vault.second) }
    val text by lazy { TextReader() }
    val barcodes by lazy { BarcodeReader() }
    val sound by lazy { SoundEngine(context) }
    val voice = VoiceEmotionAnalyzer()
    val speaker = SpeakerGate()

    private val gestureMapper = GestureCommandMapper()
    private val handCues = HandStressCues()

    private val detGate = RateGate()
    private val handGate = RateGate()
    private val sceneGate = RateGate()
    private val poseGate = RateGate()
    private val codeGate = RateGate()
    private val personalGate = RateGate()
    private var lastOcrMs = 0L

    private val _vision = MutableStateFlow<VisionBlock?>(null)
    val vision: StateFlow<VisionBlock?> = _vision.asStateFlow()
    private val _audio = MutableStateFlow<AudioBlock?>(null)
    val audio: StateFlow<AudioBlock?> = _audio.asStateFlow()
    private val _gazeTarget = MutableStateFlow<String?>(null)
    val gazeTarget: StateFlow<String?> = _gazeTarget.asStateFlow()
    private val _commands = MutableSharedFlow<GestureCommand>(extraBufferCapacity = 4, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    val commands: SharedFlow<GestureCommand> = _commands.asSharedFlow()
    private val _onset = MutableSharedFlow<Long>(extraBufferCapacity = 2, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    val userSpeechOnset: SharedFlow<Long> = _onset.asSharedFlow()
    private val _handStress = MutableStateFlow(false)
    val handStress: StateFlow<Boolean> = _handStress.asStateFlow()

    @Volatile private var lastFrame: Bitmap? = null
    private var objects: List<DetectedObject> = emptyList()
    private var sceneLabels: List<String> = emptyList()
    private var segShares: Map<String, Float> = emptyMap()
    private var gestureBlock: GestureBlock? = null
    private var facesBlock: FacesBlock? = null
    private var faceBoxes: List<FloatArray> = emptyList()
    private var poseBlock: PoseBlock? = null
    private var codes: List<String> = emptyList()
    private var ocr: String? = null
    private var ocrAt = 0L
    private var personalSeen: List<String> = emptyList()
    private var handsOrFaces = false

    private val audioPaused = AtomicBoolean(false)
    private var audioJob: Job? = null
    @Volatile var micAllowed: Boolean = false

    fun start(frames: Flow<Pair<Bitmap, Long>>) {
        scope.launch(Dispatchers.Default) {
            frames.collect { (bmp, t) ->
                try {
                    onFrame(bmp, t)
                } catch (e: Exception) {
                    Log.w(tag, "frame", e)
                }
            }
        }
        startAudio()
    }

    fun deviceState(): PerceptionBudget.Device {
        val bm = context.getSystemService(BatteryManager::class.java)
        val pct = bm?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) ?: 100
        val st = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val plugged = (st?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0
        val pm = context.getSystemService(PowerManager::class.java)
        return PerceptionBudget.Device(pct, plugged, pm?.currentThermalStatus ?: 0, pm?.isPowerSaveMode == true)
    }

    private var devState = PerceptionBudget.Device()
    private var devStateAt = 0L

    private suspend fun onFrame(bmp: Bitmap, t: Long) {
        val old = lastFrame
        lastFrame = bmp
        if (old != null && old !== bmp && !old.isRecycled) old.recycle()
        if (t - devStateAt > 30_000) { devState = deviceState(); devStateAt = t }
        val s = settings()
        val pb = power?.invoke()
        val r = if (pb != null) budget.fromScale(pb.perceptionScale, handsOrFaces, walking(), pb.level == com.serobro.coach.device.PowerBudget.Level.CRITICAL, pb.pauseFacePose)
        else budget.rates(devState, handsOrFaces, walking())
        val g = gaze()

        if (s.objects && detGate.due(t, r.detectorFps)) {
            objects = detector.detect(bmp)
            _gazeTarget.value = g?.let { ObjectDetectorEngine.underGaze(objects, it.first, it.second)?.label }
        }
        if (s.scene && sceneGate.dueEvery(t, r.sceneEveryMs)) {
            sceneLabels = scene.labels(bmp)
            segShares = scene.lowerCentreShares(bmp)
        }
        if (handGate.due(t, r.handsFaceFps)) {
            var anyHands = false
            if (s.gestures) {
                val hands = gestures.recognize(bmp)
                anyHands = hands.isNotEmpty()
                val user = hands.filter { it.who == "user" }.maxByOrNull { it.score }
                val other = hands.filter { it.who == "other" }.maxByOrNull { it.score }
                gestureMapper.update(user?.label, user?.score ?: 0f, t)?.let { _commands.tryEmit(it) }
                gestureBlock = when {
                    user != null && user.label != "None" -> GestureBlock(user.label, user.handedness, "user")
                    // others' gestures only as conversational cues (wave/thumbs) with the same guardrails
                    other != null && other.label != "None" -> GestureBlock(other.label, null, "other")
                    else -> null
                }
                val cues = handCues.update(user?.landmarks, faceBoxes.firstOrNull(), t, user?.label)
                _handStress.value = cues.any
            }
            val policy = SocialCueGuard.Policy(s.socialCueAssistant, s.otherVoiceEmotion, s.socialCueBlockedContexts, s.currentContext, s.userVoiceEmotion)
            val f = if (r.facesOn) faces.analyze(bmp, g?.first, g?.second, SocialCueGuard.faceExpressionsAllowed(policy))
            else FaceExpressionEngine.Faces(0, false, null, emptyList())
            faceBoxes = f.boxes
            // aggregate only: count + one "seems" cue for the face near the gaze; nothing stored or logged
            facesBlock = if (f.count == 0) null else FacesBlock(
                f.count,
                f.expr?.takeIf { it.second >= SocialCueGuard.MIN_EXPR_SCORE && it.first != "neutral" }?.let { ExprScore(it.first, (it.second * 100).toInt() / 100f) },
                f.nearGaze,
            )
            handsOrFaces = anyHands || f.count > 0
        }
        if (s.pose && poseGate.due(t, r.poseFps)) {
            val lms = pose.landmarks(bmp)
            poseBlock = lms?.let { PoseBlock(PoseLogic.posture(it), pose.reps.update(it), pose.reps.exercise) }
        }
        if (s.barcodes && codeGate.dueEvery(t, 2500)) {
            codes = barcodes.scan(bmp)
        }
        if (s.text && g != null && g.third >= r.ocrOnFixationMs && t - lastOcrMs > 4000) {
            lastOcrMs = t
            ocr = text.read(bmp, g.first, g.second); ocrAt = t
        }
        if (ocr != null && t - ocrAt > 15_000) ocr = null
        if (s.personalObjects && personalGate.dueEvery(t, 3000)) {
            personalSeen = personal.scan(bmp, place(), sceneLabels, t)
        }
        publish()
    }

    private fun publish() {
        val objs = objects.sortedByDescending { it.score }.take(6)
        _vision.value = VisionBlock(
            objects = objs,
            scene = sceneLabels,
            text = ocr,
            codes = codes,
            gesture = gestureBlock,
            faces = facesBlock,
            pose = poseBlock,
            hazards = HazardLogic.hazards(objs.map { it.label to it.box.toFloatArray() }, segShares, sceneLabels),
            personal = personalSeen,
        )
    }

    /** Reads the text near the gaze point now ("read this"). */
    suspend fun readNow(): String? {
        val b = lastFrame ?: return null
        val g = gaze()
        return text.read(b, g?.first, g?.second, 400).also { ocr = it; ocrAt = System.currentTimeMillis(); publish() }
    }

    fun teach(name: String): Boolean {
        val b = lastFrame ?: return false
        return personal.teach(name, b)
    }

    fun clearVision() {
        objects = emptyList(); sceneLabels = emptyList(); codes = emptyList(); ocr = null; gestureBlock = null
        facesBlock = null; poseBlock = null; personalSeen = emptyList(); _vision.value = null; _gazeTarget.value = null
        lastFrame = null
    }

    // ---------------------------------------------------------------------------------------------------------------
    // audio: yamnet every ~1 s, speaker gate, prosody per speech segment
    // ---------------------------------------------------------------------------------------------------------------

    fun pauseAudio() {
        audioPaused.set(true); sound.stop()
    }

    fun resumeAudio() {
        audioPaused.set(false)
    }

    private fun startAudio() {
        if (audioJob != null) return
        audioJob = scope.launch(Dispatchers.IO) {
            val seg = ArrayList<FloatArray>()
            var segWho = "none"
            var lastWho = "none"
            var events = emptyList<com.serobro.coach.state.SoundEvent>()
            var userVoice: VoiceBlock? = null
            var otherVoice: VoiceBlock? = null
            var lastYamnet = 0L
            var userVoiceAt = 0L
            var otherVoiceAt = 0L
            while (isActive) {
                val s = settings()
                if (!micAllowed || audioPaused.get() || (!s.sounds && !s.userVoiceEmotion)) {
                    sound.stop(); kotlinx.coroutines.delay(500); continue
                }
                if (!sound.start()) { kotlinx.coroutines.delay(2000); continue }
                val w = sound.readWindow(0.5f) ?: run { kotlinx.coroutines.delay(200); null } ?: continue
                val now = System.currentTimeMillis()
                val levelDb = ProsodyExtractor.db(ProsodyExtractor.rms(w, 0, w.size))
                val who = speaker.classify(w, levelDb)
                if (who == "user" && lastWho != "user") _onset.tryEmit(now)
                lastWho = who
                // yamnet on 1 s (two windows)
                val audioEvery = power?.invoke()?.let { budget.fromScale(it.perceptionScale, false, false, it.level == com.serobro.coach.device.PowerBudget.Level.CRITICAL).audioEveryMs }
                    ?: budget.rates(devState, false, false).audioEveryMs
                if (s.sounds && now - lastYamnet >= audioEvery) {
                    lastYamnet = now
                    val clip = if (seg.isNotEmpty()) seg.last() + w else w
                    events = SoundEngine.keep(sound.classify(clip))
                }
                // prosody per segment (consecutive windows from the same speaker, up to 4 s)
                if (who == segWho && who != "none" && seg.size < 8) {
                    seg += w
                } else {
                    if (seg.size >= 2) {
                        val pcm = concat(seg)
                        val policy = SocialCueGuard.Policy(s.socialCueAssistant, s.otherVoiceEmotion, s.socialCueBlockedContexts, s.currentContext, s.userVoiceEmotion)
                        val f = ProsodyExtractor.extract(pcm, sound.sampleRate)
                        if (segWho == "user" && SocialCueGuard.userVoiceAllowed(policy)) {
                            voice.analyze(f, learn = true)?.let { userVoice = it; userVoiceAt = now }
                        } else if (segWho == "other" && SocialCueGuard.otherVoiceAllowed(policy)) {
                            // other speakers: never added to the user's baseline, never stored
                            voice.analyze(f, learn = false)?.let { otherVoice = it; otherVoiceAt = now }
                        }
                    }
                    seg.clear(); segWho = who
                    if (who != "none") seg += w
                }
                if (now - userVoiceAt > 60_000) userVoice = null
                if (now - otherVoiceAt > 30_000) otherVoice = null
                val policyNow = SocialCueGuard.Policy(s.socialCueAssistant, s.otherVoiceEmotion, s.socialCueBlockedContexts, s.currentContext, s.userVoiceEmotion)
                if (!SocialCueGuard.otherVoiceAllowed(policyNow)) otherVoice = null
                _audio.value = AudioBlock(events, userVoice, otherVoice, who)
            }
        }
    }

    /** Records a few seconds of the user's voice for the speaker gate (Settings > Enrol my voice). */
    suspend fun enrollVoice(seconds: Int = 6): Boolean {
        pauseAudio()
        return try {
            if (!sound.start()) return false
            val parts = (0 until seconds * 2).mapNotNull { sound.readWindow(0.5f) }
            speaker.enroll(concat(parts))
        } finally {
            sound.stop(); resumeAudio()
        }
    }

    fun close() {
        audioJob?.cancel()
        runCatching { detector.close(); scene.close(); gestures.close(); pose.close(); faces.close(); embedder.close(); text.close(); barcodes.close(); sound.close() }
    }

    companion object {
        fun concat(parts: List<FloatArray>): FloatArray {
            val out = FloatArray(parts.sumOf { it.size })
            var o = 0
            for (p in parts) { p.copyInto(out, o); o += p.size }
            return out
        }
    }
}
