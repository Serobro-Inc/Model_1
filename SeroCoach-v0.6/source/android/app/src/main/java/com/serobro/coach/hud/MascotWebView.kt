package com.serobro.coach.hud

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.util.Log
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewAssetLoader
import com.serobro.coach.speech.AudioSink
import com.serobro.coach.speech.TtsAudio
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json
import java.util.concurrent.atomic.AtomicReference

/** JSON sent to the page on every frame of state change (`window.SeroBridge` contract). */
@Serializable
data class BridgeState(
    val headYaw: Float,
    val headPitch: Float,
    val walking: Boolean,
    val cadence: Float,
    val emotion: String,
    val gesture: String,
    val gestureId: Long = 0,
    val pointAt: BridgePoint? = null,
    val pointAtId: Long = 0,
    val coach: BridgeCoach? = null,
    val look: BridgeLook? = null,
    val speaking: Boolean = false,
    val breath: Float? = null,
    val visible: Boolean = true,
    val heading: Float? = null,
)

@Serializable
data class BridgePoint(val x: Float, val y: Float)

@Serializable
data class BridgeLook(
    val archetype: String,
    val name: String,
    val primary: String,
    val secondary: String,
    val outfit: String = "",
    val accessory: String = "none",
    val hairStyle: String = "",
    val skin: String = "",
    val hair: String = "",
    val eyes: String = "",
) {
    companion object {
        /** Stylised three.js look of a coach / site mentor (coaches.json look). */
        fun of(c: com.serobro.coach.core.CoachProfile, name: String) = c.look.let {
            BridgeLook(it.archetype, name, it.primary, it.secondary, it.outfit, it.accessory, it.hairStyle, it.skin, it.hair, it.eyes)
        }
    }
}

@Serializable
data class BridgeCoach(val id: String, val name: String, val look: BridgeLook? = null)

/** Page configuration sent once on load (`window.seroConfig(json)`). */
@Serializable
data class BridgeConfig(
    /** "lifelike" | "cartoon" */
    val renderer: String,
    val fpsCap: Int = 30,
    val maxAvatars: Int = 1,
    /** Default lifelike body, relative to assets/mascot/. */
    val avatarUrl: String = "avatars/mpfb.glb",
    val walkUrl: String = "avatars/walking.fbx",
    val lowPower: Boolean = false,
)

/**
 * Transparent WebView hosting the companion (assets/mascot/index.html):
 *  - "lifelike": sim/web/lifelike.js (window.SeroLifelike, TalkingHead + three.js 0.186.1 + GLB avatar) - DESIGN 10.4
 *  - "cartoon":  sim/web/mascot.js (window.SeroCompanion, stylised three.js mascot)
 * index.html picks the renderer from [BridgeConfig] and falls back lifelike -> cartoon -> error (-> native Canvas) when
 * WebGL or a module fails.
 * Native -> page: `window.seroConfig(json)`, `window.seroState(json)`, `window.seroSpeak(json {id, audio_b64, words})`,
 * `window.seroStopSpeak()`, `window.seroFps(n)`.
 * Page -> native: `window.SeroBridge.postMessage(json)` (events: page-ready {renderer}, speak-done {id}, error).
 * As an [AudioSink] it plays hub neural audio through the avatar (lip-sync from word timings via speakTTS).
 */
@SuppressLint("SetJavaScriptEnabled", "ViewConstructor")
class MascotWebView(
    context: Context,
    private val config: BridgeConfig,
    private val onFailed: () -> Unit,
    private val onRenderer: (String) -> Unit = {},
    /** Sero hub base URL + pairing token: the live Unreal mentor (NOVA) streams from there when it is up ([LiveMentorClient]). */
    hubUrl: () -> String = { "" },
    hubToken: () -> String = { "" },
) : WebView(context), AudioSink {
    private val live = LiveMentorClient(hubUrl, hubToken)
    private val io = java.util.concurrent.Executors.newSingleThreadExecutor()
    @Volatile private var liveOn = false
    @Volatile private var liveDelayMs = 380L
    private var liveLook = ""
    private var liveEmotion = ""
    private var liveFrameSent = ""
    private var liveFrameAskedAt = 0L
    /** Hub poll every 5 s: live mentor up (and the companion is NOVA) -> the page shows her stream, else the normal avatar. */
    private val livePoll = object : Runnable {
        override fun run() {
            if (released) return
            if (ready && live.configured) io.execute {
                val st = live.status()
                main.post { applyLive(st) }
            }
            main.postDelayed(this, 5000)
        }
    }

    private fun applyLive(st: LiveMentorClient.Status) {
        if (released) return
        liveDelayMs = st.delay_ms.coerceIn(0, 2000)
        val want = st.active && st.ss.isNotBlank() && renderer == "lifelike" && (liveLook.isBlank() || liveLook.equals("nova", true))
        if (want) {
            // glasses: the whole body (tilt the head to see her feet). Asked again every 30 s: a restarted Play session starts on the
            // default camera, and the hub holds 'full' against a desktop page's close-up only while the glasses keep asking.
            val now = System.currentTimeMillis()
            if (st.frame != "full" || now - liveFrameAskedAt > 30_000) {
                liveFrameAskedAt = now
                io.execute { live.frame("full"); if (liveEmotion.isNotBlank()) live.mood(liveEmotion) }
            }
        }
        val frameJson = json.encodeToString(LiveMentorClient.Frame.serializer(), st.frames[st.frame] ?: LiveMentorClient.Frame())
        if (want == liveOn && (!want || frameJson == liveFrameSent)) return
        liveOn = want
        liveFrameSent = frameJson
        val payload = "{\"on\":$want,\"ss\":${quote(st.ss)},\"frame\":$frameJson}"
        evaluateJavascript("window.seroLive && window.seroLive(${quote(payload)})", null)
    }
    private val json = Json { encodeDefaults = true; explicitNulls = false }
    private val main = Handler(Looper.getMainLooper())
    @Volatile var ready = false
        private set
    @Volatile var renderer: String = ""
        private set
    private var lastSent: String? = null
    private val speakDone = AtomicReference<Pair<Long, (Boolean) -> Unit>?>(null)
    private var speakSeq = 0L
    private var lastFps = -1

    inner class NativeBridge {
        @JavascriptInterface
        fun postMessage(msg: String) {
            when {
                // index.html sends page-ready once the renderer (and for lifelike: the avatar) is up
                msg.contains("\"page-ready\"") -> {
                    renderer = Regex("\"renderer\"\\s*:\\s*\"([a-z]+)\"").find(msg)?.groupValues?.get(1) ?: "cartoon"
                    main.post {
                        // ready flips on the main thread, so the queued first state goes out before any newer one
                        ready = true
                        main.removeCallbacks(loadTimeout)
                        onRenderer(renderer)
                        flushPending()
                    }
                }
                msg.contains("\"speak-done\"") -> {
                    val id = Regex("\"id\"\\s*:\\s*(\\d+)").find(msg)?.groupValues?.get(1)?.toLongOrNull()
                    val p = speakDone.get()
                    val played = !msg.contains("\"played\":false")
                    if (p != null && (id == null || id == p.first) && speakDone.compareAndSet(p, null)) p.second(played)
                }
                // page error or lifelike.js "lifelikeError" (avatar failed): fall back one renderer
                msg.contains("\"event\":\"error\"") || msg.contains("\"lifelikeError\"") -> { Log.w("MascotWebView", msg); main.post { fail() } }
            }
        }
    }

    private val loadTimeout = Runnable { if (!ready) fail() }
    private var failed = false
    private var released = false

    /**
     * Reports a failure ONCE per view and never after the view is gone: a page can send both "error" and "lifelikeError",
     * and the load timeout of an already replaced view used to fire later and downgrade its replacement (cartoon -> canvas).
     */
    private fun fail() {
        if (failed || released) return
        failed = true
        main.removeCallbacks(loadTimeout)
        onFailed()
    }

    // state that arrived before page-ready, sent once the page can take it (otherwise the first look/coach/visual is
    // lost until something else changes)
    private var pendingState: BridgeState? = null
    private var pendingVisual: Triple<Long, String?, Int>? = null
    private var pendingFps: Int? = null

    private fun flushPending() {
        pendingFps?.let { pendingFps = null; setFps(it) }
        pendingVisual?.let { (id, j, st) -> pendingVisual = null; syncVisual(id, j, st) }
        pendingState?.let { pendingState = null; send(it) }
    }

    init {
        setBackgroundColor(Color.TRANSPARENT)
        setLayerType(LAYER_TYPE_HARDWARE, null)
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = false
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        // hub audio is played by the page without a user gesture
        settings.mediaPlaybackRequiresUserGesture = false
        // live mentor stream from a LAN hub (ws://<hub ip>) inside the https asset page; loopback (adb reverse) needs no exception
        if (live.configured) settings.mixedContentMode = android.webkit.WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
        isVerticalScrollBarEnabled = false
        isHorizontalScrollBarEnabled = false
        val loader = WebViewAssetLoader.Builder().addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(context)).build()
        webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                loader.shouldInterceptRequest(request.url)

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = true // no navigation

            override fun onPageFinished(view: WebView?, url: String?) {
                evaluateJavascript("window.seroConfig && window.seroConfig(${quote(json.encodeToString(BridgeConfig.serializer(), config))})", null)
            }
        }
        addJavascriptInterface(NativeBridge(), "SeroBridge")
        loadUrl(pageUrl(config))
        // a GLB avatar can take a while to parse on the Air3 CPU
        main.postDelayed(loadTimeout, if (config.renderer == "lifelike") 25_000 else 8000)
        main.postDelayed(livePoll, 3000)
    }


    /** The companion is display-only: taps fall through to the HUD (tap to talk). */
    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(event: android.view.MotionEvent?): Boolean = false

    fun send(state: BridgeState) {
        state.look?.name?.let { liveLook = it }
        if (state.emotion.isNotBlank() && state.emotion != liveEmotion) {
            liveEmotion = state.emotion
            if (liveOn) { val e = state.emotion; io.execute { live.mood(e) } }
        }
        if (!ready) { pendingState = state; return }
        val s = json.encodeToString(BridgeState.serializer(), state)
        if (s == lastSent) return
        lastSent = s
        evaluateJavascript("window.seroState && window.seroState(${quote(s)})", null)
    }

    /** v0.6 explainer scene (the turn's "visual" JSON, already parsed by the brain) or null to clear it. */
    fun showVisual(visualJson: String?, holdMs: Long) {
        if (!ready) return
        val payload = if (visualJson == null) "null" else "{\"visual\":$visualJson,\"holdMs\":$holdMs}"
        main.post { evaluateJavascript("window.seroVisual && window.seroVisual(${quote(payload)})", null) }
    }

    private var visualShownId = -1L
    private var visualShownStep = -1

    /** Called on every HUD recomposition: shows a new scene once per turn, then follows the spoken sentence. */
    fun syncVisual(id: Long, json: String?, step: Int) {
        if (!ready) { pendingVisual = Triple(id, json, step); return }
        if (id != visualShownId) {
            visualShownId = id; visualShownStep = -1
            showVisual(json, 20_000L + (json?.length ?: 0) * 4L)
        }
        if (json != null && step > visualShownStep) { visualShownStep = step; visualStep(step) }
    }

    /** Sentence [i] of the reply is being spoken: the scene moves to step i. */
    fun visualStep(i: Int) {
        if (!ready) return
        main.post { evaluateJavascript("window.seroVisualStep && window.seroVisualStep($i)", null) }
    }

    /** Power governor: cap the page render loop (0 = pause rendering). */
    fun setFps(fps: Int) {
        if (!ready) { pendingFps = fps; return }
        if (fps == lastFps) return
        lastFps = fps
        evaluateJavascript("window.seroFps && window.seroFps($fps)", null)
    }

    /** Plays hub audio in the page (speakTTS lip-sync). [onDone](true) on speak-done or stop, (false) if the page could not play it. */
    override fun play(audio: TtsAudio, onDone: (played: Boolean) -> Unit) {
        val id = ++speakSeq
        speakDone.getAndSet(id to onDone)?.second?.invoke(true)
        if (liveOn) {
            // live mentor: Unreal gets the voice first, the page plays it liveDelayMs later (her streamed lips are that far behind)
            main.post {
                evaluateJavascript("!!(window.seroLiveShowing && window.seroLiveShowing())") { r ->
                    if (r?.contains("true") == true) io.execute {
                        val ok = live.say(audio.mp3)
                        if (ok) Thread.sleep(liveDelayMs)
                        main.post { if (speakDone.get()?.first == id) pagePlay(id, audio, ok) }
                    } else pagePlay(id, audio, false)
                }
            }
            return
        }
        pagePlay(id, audio, false)
    }

    private fun pagePlay(id: Long, audio: TtsAudio, liveVoice: Boolean) {
        val words = json.encodeToString(ListSerializer(com.serobro.coach.speech.TtsWord.serializer()), audio.words)
        val payload = "{\"id\":$id,\"live\":$liveVoice,\"audio_b64\":\"${Base64.encodeToString(audio.mp3, Base64.NO_WRAP)}\",\"mime\":\"audio/mpeg\",\"words\":$words}"
        main.post {
            evaluateJavascript("(window.seroSpeak && window.seroSpeak(${quote(payload)})) ? 'ok' : 'no'") { r ->
                if (r?.contains("ok") != true) speakDone.getAndSet(null)?.second?.invoke(false)
            }
        }
    }

    override fun stop() {
        speakDone.getAndSet(null)?.second?.invoke(true)
        if (liveOn) io.execute { live.stop() }
        main.post { evaluateJavascript("window.seroStopSpeak && window.seroStopSpeak()", null) }
    }

    override fun onDetachedFromWindow() {
        released = true
        main.removeCallbacks(loadTimeout)
        main.removeCallbacks(livePoll)
        io.shutdown()
        speakDone.getAndSet(null)?.second?.invoke(false)
        super.onDetachedFromWindow()
    }

    private fun quote(s: String) = Json.encodeToString(kotlinx.serialization.serializer<String>(), s)

    companion object {
        /** Page URL with the renderer config as query parameters (read before any module loads). */
        fun pageUrl(c: BridgeConfig): String {
            fun e(v: String) = java.net.URLEncoder.encode(v, "UTF-8")
            return "https://appassets.androidplatform.net/assets/mascot/index.html?r=${e(c.renderer)}&fps=${c.fpsCap}&max=${c.maxAvatars}" +
                "&avatar=${e(c.avatarUrl)}&walk=${e(c.walkUrl)}&low=${if (c.lowPower) 1 else 0}"
        }
    }
}
