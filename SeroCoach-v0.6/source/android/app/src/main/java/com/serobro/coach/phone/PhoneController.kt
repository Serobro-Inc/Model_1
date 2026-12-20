package com.serobro.coach.phone

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Log
import com.serobro.coach.core.AppSettings
import com.serobro.coach.core.BrainMode
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import okhttp3.Call

/** HUD view of phone mode. */
data class PhoneUi(
    val mode: Boolean = false,
    /** "connecting", "live", or an error line. */
    val link: String = "",
    val task: PhoneTaskState = PhoneTaskState(),
    val runner: String = "",
)

/**
 * "Phone mode" (v0.6): the phone's screen mirrored on the glasses from the Sero Phone Link companion, and voice commands
 * for the phone agent. Owned by CoachEngine; [handle] gets every utterance first.
 *  - "phone mode" / "show my phone" / menu: mirror on; "exit phone mode" / temple back: off.
 *  - In phone mode anything said is a goal for the agent (or the answer to its question). Outside phone mode
 *    "on my phone, ..." / "... on my phone" starts phone mode with that goal.
 *  - "stop" / "cancel" stops a running task at once (no model call).
 * The runner follows the brain choice: the hub runs the task when the coach uses the hub, the glasses run it with their
 * own key otherwise.
 */
class PhoneController(
    private val settings: () -> AppSettings,
    private val apiKey: () -> String,
    private val hubHttp: okhttp3.OkHttpClient,
    private val say: (String) -> Unit,
    private val listenAfterSpeech: () -> Unit,
    private val log: (String) -> Unit,
) {
    private val _ui = MutableStateFlow(PhoneUi())
    val ui: StateFlow<PhoneUi> = _ui.asStateFlow()
    private val _frame = MutableStateFlow<Bitmap?>(null)
    val frame: StateFlow<Bitmap?> = _frame.asStateFlow()

    private var scope: CoroutineScope? = null
    private var streamJob: Job? = null
    private var watchJob: Job? = null
    @Volatile private var streamCall: Call? = null
    private var runner: PhoneTaskRunner? = null
    private var client: Pair<String, PhoneLinkClient>? = null

    private val direct = DirectPhoneAgent({
        val s = settings()
        DirectPhoneAgent.Config(s.apiBaseUrl, apiKey(), s.model, "medium", s.serverFallback)
    }, { linkClient() })
    private val hub = HubPhoneTask({ settings().hubUrl }, {
        val s = settings(); if (s.phoneLinkUrl.isBlank() || s.phoneLinkCode.isBlank()) null else s.phoneLinkUrl to s.phoneLinkCode
    }, hubHttp)

    fun attach(sc: CoroutineScope) { scope = sc }

    fun detach() {
        runner?.stop(); exitMode(); scope = null
    }

    val linked: Boolean get() = settings().let { it.phoneLinkUrl.isNotBlank() && it.phoneLinkCode.isNotBlank() }

    /** Same choice as the coach brain: hub when the coach goes through the hub, else this device's key. */
    private fun pickRunner(): PhoneTaskRunner {
        val s = settings()
        val useHub = s.hubUrl.isNotBlank() && (s.brainMode == BrainMode.HUB || s.brainMode == BrainMode.AUTO)
        return if (useHub) hub else direct
    }

    private fun linkClient(): PhoneLinkClient? {
        val s = settings()
        if (s.phoneLinkUrl.isBlank() || s.phoneLinkCode.isBlank()) return null
        val key = s.phoneLinkUrl + "|" + s.phoneLinkCode
        client?.takeIf { it.first == key }?.let { return it.second }
        return runCatching { PhoneLinkClient(s.phoneLinkUrl, s.phoneLinkCode) }.getOrNull()?.also { client = key to it }
    }

    // ------------------------------------------------------------------------------------------------ voice routing
    /** True when the utterance was for the phone (handled here). */
    fun handle(text: String): Boolean {
        val t = text.trim()
        val active = runner?.state?.value?.active == true
        if (active && PhoneAgentLogic.isStop(t)) { stopTask(); return true }
        if (PhoneAgentLogic.isEnterMode(t)) { enterMode(); return true }
        if (_ui.value.mode && PhoneAgentLogic.isExitMode(t)) { if (active) stopTask(); exitMode(); return true }
        val waiting = runner?.state?.value?.status == PhoneTaskState.Status.WAITING
        if (waiting) { runner?.answer(t); return true }
        val goal = PhoneAgentLogic.onPhoneGoal(t) ?: if (_ui.value.mode) t else null
        if (goal == null) return false
        if (active) { say("I'm still working on the phone. Say stop to cancel it."); return true }
        if (!_ui.value.mode) enterMode()
        startTask(goal)
        return true
    }

    fun startTask(goal: String) {
        if (!linked) { say("No phone is linked yet. Open Sero Phone Link on your phone and enter its address and code in Settings."); return }
        val r = pickRunner()
        runner = r
        _ui.update { it.copy(runner = if (r === hub) "hub" else "glasses") }
        log("phone task: ${goal.take(120)}")
        r.start(goal)
        watch(r)
    }

    fun stopTask() {
        runner?.stop()
        say("Stopped.")
    }

    private fun watch(r: PhoneTaskRunner) {
        watchJob?.cancel()
        val sc = scope ?: return
        watchJob = sc.launch {
            var lastStatus: PhoneTaskState.Status? = null
            var lastQ: String? = null
            r.state.collect { st ->
                _ui.update { it.copy(task = st) }
                when (st.status) {
                    PhoneTaskState.Status.WAITING -> if (st.question != null && st.question != lastQ) {
                        lastQ = st.question; say(st.question); listenAfterSpeech()
                    }
                    PhoneTaskState.Status.DONE, PhoneTaskState.Status.FAILED ->
                        if (lastStatus != st.status) { say(st.summary); log("phone task ${st.status.name.lowercase()}: ${st.summary.take(120)}") }
                    PhoneTaskState.Status.STOPPED -> if (lastStatus != st.status) log("phone task stopped")
                    else -> Unit
                }
                if (st.status != PhoneTaskState.Status.WAITING) lastQ = null
                lastStatus = st.status
            }
        }
    }

    // ------------------------------------------------------------------------------------------------ mirror
    fun toggleMode() = if (_ui.value.mode) exitMode() else enterMode()

    fun enterMode() {
        if (_ui.value.mode) return
        if (!linked) { say("No phone is linked yet. Open Sero Phone Link on your phone and enter its address and code in Settings."); return }
        _ui.update { it.copy(mode = true, link = "connecting") }
        say("Phone mode. Tell me what to do on your phone.")
        val sc = scope ?: return
        streamJob = sc.launch(Dispatchers.IO) {
            var backoff = 1000L
            while (isActive && _ui.value.mode) {
                val c = linkClient()
                if (c == null) { _ui.update { it.copy(link = "no phone linked") }; break }
                try {
                    c.stream(8, { streamCall = it }) { jpg ->
                        val bmp = BitmapFactory.decodeByteArray(jpg, 0, jpg.size)
                        if (bmp != null) { _frame.value = bmp; if (_ui.value.link != "live") _ui.update { it.copy(link = "live") } }
                        backoff = 1000L
                    }
                } catch (e: Exception) {
                    if (!_ui.value.mode) break
                    Log.w("SeroPhone", "mirror: ${e.message}")
                    _ui.update { it.copy(link = (e.message ?: "link lost").take(90)) }
                }
                delay(backoff); backoff = (backoff * 2).coerceAtMost(8000L)
            }
        }
    }

    fun exitMode() {
        _ui.update { it.copy(mode = false, link = "") }
        streamCall?.cancel(); streamCall = null
        streamJob?.cancel(); streamJob = null
        _frame.value = null
    }

    /** Temple "back" in phone mode: stop a running task first, then leave phone mode. */
    fun onBack(): Boolean {
        if (runner?.state?.value?.active == true) { stopTask(); return true }
        if (_ui.value.mode) { exitMode(); return true }
        return false
    }
}
