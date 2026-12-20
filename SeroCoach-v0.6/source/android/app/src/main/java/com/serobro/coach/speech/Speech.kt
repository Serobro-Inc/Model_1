package com.serobro.coach.speech

import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.File
import java.util.Locale
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.LinkedBlockingDeque
import java.util.concurrent.TimeUnit

/** Pure wake-phrase matching ("Hey <mascot name>"), tolerant to ASR spelling variants. */
object WakePhrase {
    private val greetings = listOf("hey", "hi", "hello", "ok", "okay", "yo")

    /** Returns the command after the wake phrase ("" if only the wake phrase), or null if not addressed. */
    fun match(transcript: String, name: String): String? {
        val t = transcript.lowercase().replace(Regex("[^\\p{L}\\p{N}' ]"), " ").replace(Regex("\\s+"), " ").trim()
        val n = name.lowercase().trim()
        if (n.isEmpty() || t.isEmpty()) return null
        val words = t.split(' ')
        // the recogniser often starts listening just after the speech onset and drops the greeting ("Sero, what's...")
        if (similar(words[0], n) && words.size >= 1) return words.drop(1).joinToString(" ").trim()
        for (i in words.indices) {
            if (words[i] !in greetings) continue
            if (i + 1 >= words.size) break
            if (similar(words[i + 1], n)) return words.drop(i + 2).joinToString(" ").trim()
        }
        return null
    }

    /** Edit distance <= 1 for short names, <= 2 for names of 6+ letters, or same first 4 letters. */
    fun similar(a: String, b: String): Boolean {
        if (a == b) return true
        if (a.length >= 4 && b.length >= 4 && a.take(4) == b.take(4)) return true
        val d = lev(a, b)
        return d <= (if (b.length >= 6) 2 else 1)
    }

    private fun lev(a: String, b: String): Int {
        val dp = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            var prev = dp[0]; dp[0] = i
            for (j in 1..b.length) {
                val tmp = dp[j]
                dp[j] = minOf(dp[j] + 1, dp[j - 1] + 1, prev + if (a[i - 1] == b[j - 1]) 0 else 1)
                prev = tmp
            }
        }
        return dp[b.length]
    }
}

/**
 * SpeechRecognizer wrapper (DESIGN section 2): prefers the on-device recogniser (API 31+), falls back to the default
 * service with EXTRA_PREFER_OFFLINE. Must be used from the main thread; results arrive on [results].
 */
class SpeechInput(private val context: Context) {
    data class Result(val text: String, val final: Boolean)

    private val main = Handler(Looper.getMainLooper())
    private var rec: SpeechRecognizer? = null
    private val _results = MutableSharedFlow<Result>(extraBufferCapacity = 8)
    val results: SharedFlow<Result> = _results.asSharedFlow()
    private val _listening = MutableStateFlow(false)
    val listening: StateFlow<Boolean> = _listening.asStateFlow()
    private val _level = MutableStateFlow(0f)
    val level: StateFlow<Float> = _level.asStateFlow()
    var onEnd: (() -> Unit)? = null

    val available: Boolean get() = SpeechRecognizer.isRecognitionAvailable(context)

    private fun create(): SpeechRecognizer? {
        if (Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context)) {
            runCatching { return SpeechRecognizer.createOnDeviceSpeechRecognizer(context) }
        }
        return if (available) SpeechRecognizer.createSpeechRecognizer(context) else null
    }

    fun start(language: String = Locale.getDefault().toLanguageTag()) = main.post {
        if (_listening.value) return@post
        val r = rec ?: create()?.also { rec = it } ?: return@post
        r.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(p: Bundle?) { _listening.value = true }
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rms: Float) { _level.value = ((rms + 2f) / 12f).coerceIn(0f, 1f) }
            override fun onBufferReceived(b: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onError(error: Int) {
                _listening.value = false
                if (error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY || error == SpeechRecognizer.ERROR_CLIENT) {
                    runCatching { rec?.destroy() }; rec = null
                }
                onEnd?.invoke()
            }
            override fun onResults(b: Bundle?) {
                _listening.value = false
                b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.let { _results.tryEmit(Result(it, true)) }
                onEnd?.invoke()
            }
            override fun onPartialResults(b: Bundle?) {
                b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.takeIf { it.isNotBlank() }?.let { _results.tryEmit(Result(it, false)) }
            }
            override fun onEvent(t: Int, p: Bundle?) {}
        })
        val i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, language)
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 1200L)
        }
        runCatching { r.startListening(i) }.onFailure { Log.w("SpeechInput", "start", it); _listening.value = false; onEnd?.invoke() }
    }

    fun stop() = main.post { runCatching { rec?.stopListening() } }

    fun destroy() = main.post { runCatching { rec?.destroy() }; rec = null; _listening.value = false }
}

/**
 * Something that can play hub neural audio with lip-sync (the WebView avatar). [onDone] must be called exactly once:
 * played = false means the sink could not play it (SpeechOutput then plays it natively).
 */
interface AudioSink {
    fun play(audio: TtsAudio, onDone: (played: Boolean) -> Unit)
    fun stop()
}

/**
 * Speech out (DESIGN 10.3 "human voice"):
 *  - Hub configured: each sentence -> POST {hub}/api/tts (neural edge-tts voice per coach) -> mp3 + word timings, played
 *    by the avatar WebView ([sink], lip-synced via speakTTS) or natively (MediaPlayer). The next sentence is synthesised
 *    while the current one plays. Falls back to Android TTS for a sentence if the hub fails.
 *  - Otherwise Android TextToSpeech with the best installed voice ([VoicePicker]: QUALITY_VERY_HIGH first, network
 *    voices allowed), per-coach pitch/rate, routed as USAGE_MEDIA / CONTENT_TYPE_SPEECH (on the Air3 the default
 *    attributes can land on a muted bus; learned from lealvona/inmo-air3-assist, Apache-2.0).
 * Sentences are queued in order; [speaking] is true from the first queued sentence until the queue drains.
 */
class SpeechOutput(context: Context, private val hub: HubTtsClient? = null) {
    private val app = context.applicationContext
    private val tag = "SpeechOutput"
    @Volatile private var ready = false
    private val pendingTts = ArrayList<Item>()
    private val _speaking = MutableStateFlow(false)
    val speaking: StateFlow<Boolean> = _speaking.asStateFlow()
    var onDone: (() -> Unit)? = null
    /** Set by the HUD when the avatar page can play audio with lip-sync. */
    @Volatile var sink: AudioSink? = null
    @Volatile var preferredVoice: String = ""
    @Volatile var chosenVoice: String = ""
        private set
    /** Body gender ("F"/"M") of each coach (shared/prompts/voices.json "gender"), so the local voice matches the face. */
    @Volatile var coachGender: Map<String, String> = loadCoachGenders(app)
    @Volatile private var voiceGender: String? = null

    private data class Item(val text: String, val pitch: Float, val rate: Float, val coach: String, val gen: Int)

    private val queue = LinkedBlockingDeque<Item>()
    @Volatile private var gen = 0
    private var pending = 0
    private var player: MediaPlayer? = null
    private val exec = Executors.newSingleThreadExecutor { r -> Thread(r, "sero-tts-fetch").apply { isDaemon = true } }
    private val worker: Thread

    private val tts: TextToSpeech = TextToSpeech(app) { status ->
        ready = status == TextToSpeech.SUCCESS
        if (ready) onTtsReady()
    }

    init {
        worker = Thread({ loop() }, "sero-tts").apply { isDaemon = true; start() }
    }

    private fun onTtsReady() {
        runCatching { tts.setAudioAttributes(speechAttrs()) }
        selectBestVoice()
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) { if (genOf(id) == gen) _speaking.value = true }
            override fun onDone(id: String?) { itemFinished(genOf(id)) }
            @Deprecated("deprecated in API")
            override fun onError(id: String?) { itemFinished(genOf(id)) }
        })
        synchronized(pendingTts) { pendingTts.forEach { speakTts(it) }; pendingTts.clear() }
    }

    private fun speechAttrs(): AudioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()

    private fun selectBestVoice() {
        runCatching {
            val all = tts.voices.orEmpty()
            val infos = all.map {
                VoiceInfo(it.name, it.locale, it.quality, it.latency, it.isNetworkConnectionRequired,
                    it.features?.contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED) == true)
            }
            val best = VoicePicker.pick(infos, Locale.getDefault(), allowNetwork = true, preferred = preferredVoice, gender = voiceGender)
            val v = best?.let { b -> all.firstOrNull { it.name == b.name } }
            if (v != null) { tts.voice = v; chosenVoice = v.name } else tts.language = Locale.getDefault()
            Log.i(tag, "TTS voice: $chosenVoice (${infos.size} installed)")
        }.onFailure { runCatching { tts.language = Locale.getDefault() } }
    }

    fun voices(): List<String> = runCatching { tts.voices?.map { it.name }?.sorted().orEmpty() }.getOrDefault(emptyList())

    fun setVoice(name: String) {
        preferredVoice = name
        if (ready) selectBestVoice()
    }

    /** Queue one utterance (a sentence or a whole reply). [coach] picks the hub neural voice. */
    fun speak(text: String, pitch: Float = 1f, rate: Float = 1f, interrupt: Boolean = false, coach: String = "main") {
        if (text.isBlank()) return
        if (interrupt) stop()
        synchronized(this) {
            pending++
            _speaking.value = true
            queue.add(Item(text, pitch, rate, coach, gen))
        }
    }

    /** Local TTS: switch to a voice of the coach's body gender when the speaker changes gender. */
    private fun matchGender(coach: String) {
        val g = coachGender[coach] ?: coachGender["main"]
        if (g != voiceGender) { voiceGender = g; if (ready) selectBestVoice() }
    }

    private fun synthAsync(h: HubTtsClient, it: Item): Future<TtsAudio?> =
        exec.submit<TtsAudio?> { runCatching { h.synth(it.text, it.coach, it.rate, it.pitch) }.onFailure { e -> Log.w(tag, "hub tts: ${e.message}") }.getOrNull() }

    private fun loop() {
        var prefetch: Pair<Item, Future<TtsAudio?>>? = null
        while (true) {
            val it = try { queue.take() } catch (e: InterruptedException) { return }
            if (it.gen != gen) { itemFinished(it.gen); continue }
            val h = hub
            if (h == null || !h.configured) { matchGender(it.coach); speakTts(it); continue }
            val fut = prefetch?.takeIf { p -> p.first === it }?.second ?: synthAsync(h, it)
            prefetch = null
            queue.peekFirst()?.let { nx -> if (nx.gen == gen) prefetch = nx to synthAsync(h, nx) }
            val audio = runCatching { fut.get(20, TimeUnit.SECONDS) }.getOrNull()
            if (it.gen != gen) { itemFinished(it.gen); continue }
            if (audio == null) { matchGender(it.coach); speakTts(it); continue }
            playBlocking(audio)
            itemFinished(it.gen)
        }
    }

    private fun playBlocking(audio: TtsAudio) {
        val maxMs = (audio.words.lastOrNull()?.let { it.offset_ms + it.duration_ms } ?: 15_000L) + 4000
        val s = sink
        if (s != null) {
            val done = CountDownLatch(1)
            var played = true
            s.play(audio) { ok -> played = ok; done.countDown() }
            runCatching { done.await(maxMs, TimeUnit.MILLISECONDS) }
            if (played) return
        }
        val done = CountDownLatch(1)
        playing = done
        val f = File.createTempFile("sero_tts", ".mp3", app.cacheDir)
        try {
            f.writeBytes(audio.mp3)
            val mp = MediaPlayer()
            player = mp
            mp.setAudioAttributes(speechAttrs())
            mp.setDataSource(f.absolutePath)
            mp.setOnCompletionListener { done.countDown() }
            mp.setOnErrorListener { _, _, _ -> done.countDown(); true }
            mp.prepare()
            mp.start()
            runCatching { done.await(maxMs, TimeUnit.MILLISECONDS) }
        } catch (e: Exception) {
            Log.w(tag, "play", e)
        } finally {
            runCatching { player?.release() }; player = null
            playing = null
            f.delete()
        }
    }

    private fun speakTts(it: Item) {
        if (it.gen != gen) { itemFinished(it.gen); return }
        if (!ready) { synchronized(pendingTts) { pendingTts += it }; return }
        tts.setPitch(it.pitch.coerceIn(0.5f, 2f))
        tts.setSpeechRate(it.rate.coerceIn(0.5f, 2f))
        // the generation rides in the utterance id, so callbacks of utterances cut by stop() are ignored
        if (tts.speak(it.text, TextToSpeech.QUEUE_ADD, null, "g${it.gen}-" + UUID.randomUUID()) != TextToSpeech.SUCCESS) itemFinished(it.gen)
    }

    private fun genOf(id: String?): Int = id?.takeIf { it.startsWith("g") }?.substringBefore('-')?.drop(1)?.toIntOrNull() ?: -1

    /** Speech MediaPlayer playback in progress (released by [stop], which does not fire the completion listener). */
    @Volatile private var playing: CountDownLatch? = null

    /**
     * One queued item finished. Items of an older generation (cut by [stop]) don't count: otherwise the playback that
     * was interrupted would decrement the NEW reply's count, flag "not speaking" mid-reply (mic opens on the coach's
     * own voice) and fire [onDone] twice.
     */
    private fun itemFinished(itemGen: Int) {
        val left = synchronized(this) {
            if (itemGen != gen) return
            pending = (pending - 1).coerceAtLeast(0); pending
        }
        if (left == 0) { _speaking.value = false; onDone?.invoke() }
    }

    /** Stop now and drop everything queued. */
    fun stop() {
        synchronized(this) {
            gen++
            queue.clear()
            pending = 0
            _speaking.value = false
        }
        synchronized(pendingTts) { pendingTts.clear() }
        if (ready) runCatching { tts.stop() }
        runCatching { player?.stop() }
        playing?.countDown()          // the worker must not sit out the rest of the clip before the next reply
        sink?.stop()
    }

    companion object {
        /** coach id -> "F"/"M" from assets voices.json ({"coaches": {"main": {"gender": "F", ...}}}); empty if missing. */
        fun loadCoachGenders(ctx: Context): Map<String, String> = runCatching {
            val txt = ctx.assets.open("voices.json").bufferedReader().use { it.readText() }
            parseCoachGenders(txt)
        }.getOrDefault(emptyMap())

        fun parseCoachGenders(json: String): Map<String, String> = runCatching {
            val root = kotlinx.serialization.json.Json.parseToJsonElement(json) as kotlinx.serialization.json.JsonObject
            val cs = root["coaches"] as? kotlinx.serialization.json.JsonObject ?: return emptyMap()
            cs.mapNotNull { (k, v) ->
                val g = ((v as? kotlinx.serialization.json.JsonObject)?.get("gender") as? kotlinx.serialization.json.JsonPrimitive)?.content
                if (g == "F" || g == "M") k to g else null
            }.toMap()
        }.getOrDefault(emptyMap())
    }

    fun shutdown() {
        stop()
        worker.interrupt()
        exec.shutdownNow()
        runCatching { tts.shutdown() }
    }
}
