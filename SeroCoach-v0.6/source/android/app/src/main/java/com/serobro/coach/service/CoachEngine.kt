package com.serobro.coach.service

import android.content.Context
import android.util.Log
import androidx.lifecycle.LifecycleOwner
import com.serobro.coach.brain.AnthropicCoachBrain
import com.serobro.coach.brain.AntiRepeat
import com.serobro.coach.brain.HubCoachBrain
import com.serobro.coach.brain.FallbackBrain
import com.serobro.coach.brain.LocalCoachBrain
import com.serobro.coach.brain.LocalModels
import com.serobro.coach.brain.HubPayload
import com.serobro.coach.brain.BrainEvent
import com.serobro.coach.brain.CoachBrain
import com.serobro.coach.brain.CoachRouter
import com.serobro.coach.brain.GazeAnnotator
import com.serobro.coach.brain.HudItem
import com.serobro.coach.brain.MascotCue
import com.serobro.coach.brain.ProactiveScheduler
import com.serobro.coach.brain.PromptBuilder
import com.serobro.coach.brain.PartnerMode
import com.serobro.coach.brain.SafetyMonitor
import com.serobro.coach.brain.Turn
import com.serobro.coach.brain.TurnKind
import com.serobro.coach.brain.TurnRequest
import com.serobro.coach.core.AppSettings
import com.serobro.coach.core.BrainMode
import com.serobro.coach.core.GazeMode
import com.serobro.coach.device.DeviceProfile
import com.serobro.coach.device.HudAction
import com.serobro.coach.device.PowerBudget
import com.serobro.coach.device.PowerMonitor
import com.serobro.coach.sensors.HeadGazeSource
import com.serobro.coach.speech.HubTtsClient
import com.serobro.coach.speech.SentenceStreamer
import com.serobro.coach.state.HeadGazeCalibration
import com.serobro.coach.core.HeartMode
import com.serobro.coach.core.PromptAssets
import com.serobro.coach.core.SourceMode
import com.serobro.coach.hud.BodyPose
import com.serobro.coach.hud.ExerciseRun
import com.serobro.coach.hud.HandoffAnim
import com.serobro.coach.hud.HudState
import com.serobro.coach.hud.TimedHudItem
import com.serobro.coach.memory.MemoryRepository
import com.serobro.coach.memory.Secrets
import com.serobro.coach.perception.GestureCommand
import com.serobro.coach.perception.PerceptionHub
import com.serobro.coach.perception.PersonalObjectIndex
import com.serobro.coach.sensors.AndroidMotionSource
import com.serobro.coach.sensors.CameraSource
import com.serobro.coach.sensors.CameraXSource
import com.serobro.coach.sensors.FnirsSource
import com.serobro.coach.sensors.GazeSample
import com.serobro.coach.sensors.GazeSource
import com.serobro.coach.sensors.HealthConnectHeartSource
import com.serobro.coach.sensors.HeartSource
import com.serobro.coach.sensors.LocationSpeedSource
import com.serobro.coach.sensors.MockCameraSource
import com.serobro.coach.sensors.MockFnirsSource
import com.serobro.coach.sensors.MockGazeSource
import com.serobro.coach.sensors.MockHeartSource
import com.serobro.coach.sensors.MockMotionSource
import com.serobro.coach.sensors.MotionSample
import com.serobro.coach.sensors.MotionSource
import com.serobro.coach.sensors.MotionState
import com.serobro.coach.sensors.NoFnirs
import com.serobro.coach.sensors.NoGaze
import com.serobro.coach.sensors.NoHeart
import com.serobro.coach.sensors.NoMotion
import com.serobro.coach.sensors.ble.BleFnirsSource
import com.serobro.coach.sensors.ble.BleGazeSource
import com.serobro.coach.sensors.ble.BleHeartRateSource
import com.serobro.coach.speech.SpeechInput
import com.serobro.coach.speech.SpeechOutput
import com.serobro.coach.speech.WakePhrase
import com.serobro.coach.state.Baselines
import com.serobro.coach.state.DerivedFlag
import com.serobro.coach.state.DerivedState
import com.serobro.coach.state.DrivingDetector
import com.serobro.coach.state.Mapping2D
import com.serobro.coach.state.SensorFusion
import com.serobro.coach.state.SensorSnapshot
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.format.DateTimeFormatter

/**
 * The coach loop: sensors -> on-device perception -> fusion/derived states -> safety + proactive policy -> brain ->
 * speech + HUD. One instance per process (held by SeroApp); started and stopped by CoachForegroundService.
 */
class CoachEngine(private val context: Context, val repo: MemoryRepository, val assets: PromptAssets) {
    private val tag = "CoachEngine"
    private var scope: CoroutineScope? = null

    val baselines = Baselines().apply { restore(repo.loadBaselines()) }
    val fusion = SensorFusion(baselines)
    private val driving = DrivingDetector()
    private val scheduler = ProactiveScheduler()
    val router = CoachRouter(assets.coaches, repo.settings.value.disabledSpecialists) { repo.mascot.value.name }
    private val safety = SafetyMonitor({ repo.settings.value.emergencyNumber }, { repo.settings.value.crisisLine })
    private val prompts = PromptBuilder(assets)
    /** v0.3 daily assistant (reminders, lists, habits, calc, convert, weather, briefing, directions), local + encrypted. */
    val dailyStore = com.serobro.coach.daily.DailyStore({ repo.vaultRead("daily.json") }, { v -> repo.vaultWrite("daily.json", v) })
    val dailyTools = com.serobro.coach.daily.DailyTools(dailyStore, com.serobro.coach.daily.DailyNet())
    @Volatile private var dailyCtx: com.serobro.coach.daily.DailyCtx? = null
    /** v0.4 reference books pushed from the PC (scripts/push_library.ps1) into filesDir/knowledge. */
    val library: com.serobro.coach.memory.KnowledgeLibrary by lazy {
        com.serobro.coach.memory.KnowledgeLibrary(java.io.File(context.filesDir, "knowledge")).load()
    }

    private val directBrain: CoachBrain = AnthropicCoachBrain(
        {
            val s = repo.settings.value
            AnthropicCoachBrain.Config(s.apiBaseUrl, Secrets.apiKey(context), s.model, s.effort, 16000, s.serverFallback, router.ids, s.webTools)
        },
        daily = assets.dailyTools.let { (defs0, add0) ->
            // v0.4: the reference library tool rides along with the daily tools (one byte-stable tools prefix)
            val defs = kotlinx.serialization.json.JsonArray(defs0 + com.serobro.coach.memory.KnowledgeLibrary.TOOL_DEF)
            val add = (add0 + "\n\nREFERENCE LIBRARY: when a question falls in the subject of the user's imported books, call lookup_reference " +
                "and answer from it in 1-2 plain sentences; cite only as a HUD tip; explain, never diagnose.").trim()
            AnthropicCoachBrain.DailyToolset(defs, add) { name, input ->
                if (name == com.serobro.coach.memory.KnowledgeLibrary.TOOL_NAME)
                    return@DailyToolset com.serobro.coach.daily.DailyTools.Output(library.lookup(input), false)
                val ctx = dailyCtx ?: buildDailyCtx()
                val r = dailyTools.run(name, input, ctx, com.serobro.coach.brain.WebTools.UNTRUSTED_NOTE)
                if (!r.isError && name in setOf("set_reminder", "set_timer", "cancel_reminder")) ReminderAlarm.schedule(context, dailyStore.nextDue())
                r
            }
        },
    )
    private val hubBrain = HubCoachBrain({ repo.settings.value.hubUrl }, { router.ids }, { repo.settings.value.hubToken })
    /** v0.4 free on-device model (LiteRT-LM). */
    val localBrain = LocalCoachBrain({ LocalModels.chain(context, repo.settings.value.localModel) }, context.cacheDir, { library },
        { repo.settings.value.localGpu })
    private val brain: CoachBrain get() {
        val s = repo.settings.value
        return when (s.brainMode) {
            BrainMode.HUB -> if (s.hubUrl.isNotBlank()) hubBrain else directBrain
            BrainMode.LOCAL -> localBrain
            BrainMode.DIRECT -> directBrain
            BrainMode.AUTO -> when {
                s.hubUrl.isNotBlank() -> FallbackBrain(hubBrain, localBrain.takeIf { it.available })
                Secrets.apiKey(context).isNotBlank() -> FallbackBrain(directBrain, localBrain.takeIf { it.available })
                localBrain.available -> localBrain
                else -> directBrain                       // reports "No API key set" so the user knows what to do
            }
        }
    }

    /**
     * v0.6 phone link: mirror the phone (Sero Phone Link companion) and let the agent use its apps by voice.
     * Gets every utterance first ([userSaid]); runs on the hub when the coach does, else with this device's key.
     */
    @Volatile private var listenAfterSpeech = false
    val phone = com.serobro.coach.phone.PhoneController(
        settings = { repo.settings.value },
        apiKey = { Secrets.apiKey(context) },
        hubHttp = HubCoachBrain.defaultClient({ repo.settings.value.hubUrl }, { repo.settings.value.hubToken }),
        say = { say(it) },
        listenAfterSpeech = { listenAfterSpeech = true },
        log = { repo.logEvent("phone", it) },
    )

    /** DESIGN 11 hardware profile (auto-detected, overridable with "Air3 mode"). */
    val profile: DeviceProfile get() = DeviceProfile.resolve(DeviceProfile.current(), repo.settings.value.air3Mode)
    val power = PowerMonitor(context) { profile }
    val powerBudget: StateFlow<PowerBudget> get() = power.budget

    /** DESIGN 10.2 anti-repeat guard over what the coach said (restored from the stored conversation). */
    private val antiRepeat = AntiRepeat().also { ar ->
        val day = LocalDateTime.now().dayOfYear
        val today = java.time.LocalDate.now()
        repo.lastTurns(24).filter { it.role == "assistant" && java.time.Instant.ofEpochMilli(it.at).atZone(java.time.ZoneId.systemDefault()).toLocalDate() == today }
            .forEach { t -> ar.record(spokenPart(t.text), day) }
    }

    /** Head-gaze calibration in use (DESIGN 11): stored alignment, else the FOV ratio. */
    fun headGazeCalibration(): HeadGazeCalibration {
        val s = repo.settings.value
        return s.headGaze ?: HeadGazeCalibration.forFov(profile.horizontalFovDeg.takeIf { profile.isAir3 } ?: s.displayFovDeg, s.cameraFovDeg)
    }

    /** True when the gaze point is the head-pointing reticle (no eye tracker). */
    val headGazeActive: Boolean get() = when (repo.settings.value.gazeMode) {
        GazeMode.HEAD -> true
        GazeMode.AUTO -> !(repo.settings.value.gaze == SourceMode.REAL && repo.settings.value.gazeBle.serviceUuid.isNotBlank()) &&
            (profile.isAir3 || repo.settings.value.gaze == SourceMode.OFF)
        else -> false
    }

    private val _hud = MutableStateFlow(HudState())
    val hud: StateFlow<HudState> = _hud.asStateFlow()
    private val _pose = MutableStateFlow(BodyPose())
    val pose: StateFlow<BodyPose> = _pose.asStateFlow()
    private val _snapshot = MutableStateFlow<SensorSnapshot?>(null)
    val snapshot: StateFlow<SensorSnapshot?> = _snapshot.asStateFlow()
    private val _derived = MutableStateFlow(DerivedState.EMPTY)
    val derived: StateFlow<DerivedState> = _derived.asStateFlow()
    private val _running = MutableStateFlow(false)
    val running: StateFlow<Boolean> = _running.asStateFlow()

    private var camera: CameraSource = MockCameraSource()
    var perception: PerceptionHub? = null
        private set
    private var speechIn: SpeechInput? = null
    private var speechOut: SpeechOutput? = null
    private val turnLock = Mutex()
    private var turnJob: Job? = null
    private var exerciseJob: Job? = null
    @Volatile private var lastGaze: GazeSample? = null
    @Volatile private var lastMotion: MotionSample? = null
    private val motionBus = kotlinx.coroutines.flow.MutableSharedFlow<MotionSample>(extraBufferCapacity = 8, onBufferOverflow = kotlinx.coroutines.channels.BufferOverflow.DROP_OLDEST)
    private var stillSinceMs: Long? = null
    private var addressedUntilMs = 0L
    private var listeningForWake = false

    /** Gaze calibration routine state: index of current target or null. */
    private val calib = com.serobro.coach.state.GazeCalibration()

    /** v0.6 partner mode: the user said they are under 18 in this session -> no romance until the coach is restarted. */
    @Volatile private var partnerMinor = false

    /** The partner mentor id (brain/PartnerMode.kt) if partner mode applies right now and that mentor is enabled. */
    private fun partnerId(): String? = PartnerMode.state(repo.settings.value, partnerMinor)?.takeIf { it in router.ids }

    fun start(owner: LifecycleOwner) {
        if (_running.value) return
        partnerMinor = false
        // an exception in one loop (sensor, perception, a turn) must not crash the whole app: log it, keep the rest running
        val sc = CoroutineScope(SupervisorJob() + Dispatchers.Default + kotlinx.coroutines.CoroutineExceptionHandler { _, e ->
            Log.e(tag, "coach coroutine failed", e)
            runCatching { repo.logEvent("error", "internal: ${e.javaClass.simpleName}: ${e.message}") }
        })
        scope = sc
        _running.value = true
        val s = repo.settings.value
        if (s.powerGovernor) power.start()
        applyProactiveInterval(s)
        router.setDisabled(s.disabledSpecialists)
        _hud.update { it.copy(coachName = repo.mascot.value.name, emergencyNumber = s.emergencyNumber) }

        // --- sources ---------------------------------------------------------------------------------------------
        val consents = repo.consents.value
        camera = if (s.camera == SourceMode.REAL && consents.camera) {
            CameraXSource(context, owner, s.idleFrameIntervalMs, analysisSize = android.util.Size(profile.analysisWidth, profile.analysisHeight)).also { it.start() }
        } else MockCameraSource()
        val gazeMapping = s.gazeCalibration?.let { Mapping2D(it) }
        // head-gaze reuses the engine's single motion stream (one sensor listener)
        val motionForGaze = motionBus
        val gazeSrc: GazeSource = when (s.gazeMode) {
            GazeMode.HEAD -> HeadGazeSource(motionForGaze) { headGazeCalibration() }
            GazeMode.EYE_TRACKER -> BleGazeSource(context, s.gazeBle) { gazeMapping }
            GazeMode.MOCK -> MockGazeSource()
            GazeMode.OFF -> NoGaze
            GazeMode.AUTO -> when {
                s.gaze == SourceMode.REAL && s.gazeBle.serviceUuid.isNotBlank() -> BleGazeSource(context, s.gazeBle) { gazeMapping }
                headGazeActive -> HeadGazeSource(motionForGaze) { headGazeCalibration() }
                s.gaze == SourceMode.MOCK -> MockGazeSource()
                s.gaze == SourceMode.REAL -> BleGazeSource(context, s.gazeBle) { gazeMapping }
                else -> NoGaze
            }
        }
        _hud.update { it.copy(headGaze = gazeSrc is HeadGazeSource) }
        val fnirsSrc: FnirsSource = if (!consents.brainData) NoFnirs else when (s.fnirs) {
            SourceMode.REAL -> BleFnirsSource(context, s.fnirsBle)
            SourceMode.MOCK -> MockFnirsSource()
            SourceMode.OFF -> NoFnirs
        }
        val heartSrc: HeartSource = if (!consents.bodyData) NoHeart else when (s.heart) {
            HeartMode.BLE -> BleHeartRateSource(context, s.heartDeviceFilter)
            HeartMode.HEALTH_CONNECT -> HealthConnectHeartSource(context)
            HeartMode.MOCK -> MockHeartSource()
            HeartMode.OFF -> NoHeart
        }
        val motionSrc: MotionSource = when (s.motion) {
            SourceMode.REAL -> AndroidMotionSource(context)
            SourceMode.MOCK -> MockMotionSource()
            SourceMode.OFF -> NoMotion
        }

        sc.launch { gazeSrc.samples.collect { lastGaze = it; synchronized(fusion) { fusion.onGaze(it) } } }
        sc.launch { fnirsSrc.samples.collect { synchronized(fusion) { fusion.onFnirs(it) } } }
        sc.launch { heartSrc.samples.collect { synchronized(fusion) { fusion.onHeart(it) } } }
        sc.launch {
            motionSrc.samples.collect { m ->
                lastMotion = m
                motionBus.tryEmit(m)
                m.speedKmh?.let { driving.onSpeed(it, m.tMs) }
                synchronized(fusion) { fusion.onMotion(m) }
                _pose.value = BodyPose(m.yawDeg, m.pitchDeg, m.state == MotionState.WALKING || m.state == MotionState.RUNNING, m.cadence, m.tMs)
            }
        }
        if (s.locationOptIn) sc.launch { LocationSpeedSource(context).speeds.collect { (v, t) -> driving.onSpeed(v, t) } }
        sc.launch { camera.active.collect { a -> _hud.update { it.copy(cameraActive = a) } } }
        sc.launch {
            power.budget.collect { b ->
                (camera as? CameraXSource)?.perceptionFps = b.cameraFps
                applyProactiveInterval(repo.settings.value)
                _hud.update { it.copy(powerChip = b.chip, avatarFps = b.avatarFps) }
            }
        }

        // --- on-device perception --------------------------------------------------------------------------------
        val hub = PerceptionHub(
            context, sc, { repo.settings.value.perception },
            { lastGaze?.let { Triple(it.x, it.y, it.fixMs) } },
            { _pose.value.walking }, { null },
            Pair({ repo.vaultRead("personal_objects.json") }, { v: String -> repo.vaultWrite("personal_objects.json", v) }),
            power = { if (repo.settings.value.powerGovernor) power.budget.value else null },
        )
        hub.micAllowed = consents.microphone
        perception = hub
        (camera as? CameraXSource)?.let { cam -> hub.start(cam.perceptionFrames) }
            ?: hub.start(kotlinx.coroutines.flow.emptyFlow())
        sc.launch { hub.vision.collect { v -> synchronized(fusion) { fusion.onVision(v) } } }
        sc.launch { hub.audio.collect { a -> synchronized(fusion) { fusion.onAudio(a, System.currentTimeMillis()) } } }
        sc.launch { hub.gazeTarget.collect { t -> synchronized(fusion) { fusion.setGazeTarget(t) } } }
        sc.launch { hub.commands.collect { onGestureCommand(it) } }
        sc.launch { hub.userSpeechOnset.collect { if (repo.settings.value.wakePhrase) listen(wake = true) } }

        // --- speech ---------------------------------------------------------------------------------------------
        val hubTts = HubTtsClient({ repo.settings.value.let { st -> if (st.hubTts) st.hubUrl else "" } }, { repo.settings.value.hubToken })
        speechOut = SpeechOutput(context, hubTts).also { out ->
            out.setVoice(repo.mascot.value.voiceName)
            out.sink = audioSink
            out.onDone = {
                addressedUntilMs = System.currentTimeMillis() + 30_000
                // the phone agent asked a yes/no question: open the mic for the answer without the wake phrase
                if (listenAfterSpeech) { listenAfterSpeech = false; listen(wake = false) }
            }
            sc.launch { out.speaking.collect { sp -> _hud.update { it.copy(speaking = sp) } } }
        }
        if (consents.microphone) {
            speechIn = SpeechInput(context).also { si ->
                si.onEnd = { perception?.resumeAudio(); _hud.update { it.copy(listening = false) } }
                sc.launch {
                    si.results.collect { r ->
                        if (!r.final) { _hud.update { it.copy(caption = r.text) }; return@collect }
                        val wake = listeningForWake
                        listeningForWake = false
                        handleTranscript(r.text, wake)
                    }
                }
            }
        }

        ReminderAlarm.schedule(context, dailyStore.nextDue())
        phone.attach(sc)

        // settings / mascot edits while running (Settings, Forge, calibration) reach the engine even when the Settings
        // screen is not open; the voice and HUD name follow the forged mentor
        sc.launch(Dispatchers.Main) { repo.settings.collect { st -> onSettingsChanged(st) } }   // main: same thread as SettingsScreen
        sc.launch(Dispatchers.Main) {
            repo.mascot.collect { m ->
                speechOut?.setVoice(m.voiceName)
                _hud.update { if (it.coachId == "main") it.copy(coachName = m.name) else it }
            }
        }

        // --- 1 Hz state loop --------------------------------------------------------------------------------------
        sc.launch { tickLoop() }
        repo.logEvent("session", "coach started")
    }

    fun stop() {
        if (!_running.value) return
        _running.value = false
        repo.saveBaselines(baselines.export())
        runCatching { camera.stop() }
        perception?.close(); perception = null
        phone.detach()
        speechIn?.destroy(); speechIn = null
        speechOut?.shutdown(); speechOut = null
        scope?.cancel(); scope = null
        turnJob = null; exerciseJob = null
        // nothing of the stopped session may stay on the HUD (a stuck "thinking"/"listening" or exercise card after restart)
        _hud.update { it.copy(thinking = false, listening = false, speaking = false, status = null, exercise = null, aligning = null, alignPreview = null, calibrating = null) }
        power.stop()
        runCatching { localBrain.release() }
        repo.logEvent("session", "coach stopped")
    }

    private suspend fun tickLoop() {
        var lastBaselineSave = System.currentTimeMillis()
        while (scope?.isActive == true) {
            try { tickOnce(lastBaselineSave)?.let { lastBaselineSave = it } } catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (e: Exception) { Log.w(tag, "tick failed", e) }   // one bad tick must not end the state loop for the session
            delay(1000)
        }
    }

    /** One 1 Hz tick; returns the new baseline-save time when baselines were saved. */
    private fun tickOnce(lastBaselineSave: Long): Long? {
        run {
            val now = System.currentTimeMillis()
            val m = lastMotion
            val isDriving = driving.update(m?.state ?: MotionState.UNKNOWN, m?.cadence ?: 0f, now)
            val (snap, d) = synchronized(fusion) {
                fusion.driving = isDriving
                fusion.snapshot(now) to fusion.derive(now)
            }
            _snapshot.value = snap
            _derived.value = d
            stillSinceMs = if (m?.state == MotionState.STILL) stillSinceMs ?: now else null
            val wasDriving = _hud.value.driving
            _hud.update { h ->
                h.copy(
                    driving = isDriving,
                    gaze = lastGaze?.let { com.serobro.coach.brain.Point(it.x, it.y) },
                    items = h.items.filter { it.untilMs > now },
                    caption = if (h.items.isEmpty() && now - lastCaptionMs > 8000) "" else h.caption,
                )
            }
            if (isDriving && !wasDriving) repo.logEvent("driving", "driving mode on: visuals off, safety-only audio")

            safety.checkSnapshot(snap, d, now)?.let { alert ->
                repo.logEvent("safety", "${alert.level}: ${alert.reason}")
                applyTurn(alert.fallbackTurn, unsolicited = true)
                if (!alert.immediate) ask(TurnKind.SAFETY, "SAFETY CHECK: the device noticed: ${alert.reason}. Respond per the safety rules.")
            }

            val ritual = RitualClock.due(assets.rituals, LocalDateTime.now()) { scheduler.ritualDone(it, LocalDateTime.now().dayOfYear) }
            val stillMin = stillSinceMs?.let { ((now - it) / 60_000).toInt() } ?: 0
            val dec = scheduler.evaluate(now, d, ritual?.id, stillMin)
            if (dec.allowed && turnJob?.isActive != true) {
                when (dec.reason) {
                    ProactiveScheduler.Reason.RITUAL -> {
                        scheduler.markRitualDone(ritual!!.id, LocalDateTime.now().dayOfYear)
                        ask(TurnKind.RITUAL, ritual.promptToModel, unsolicited = true)
                    }
                    else -> ask(TurnKind.PROACTIVE, "", unsolicited = true, extra = "trigger: ${dec.why}")
                }
            }
            runCatching { tickReminders() }.onFailure { Log.w(tag, "reminders", it) }
            if (now - lastBaselineSave > 10 * 60_000) { repo.saveBaselines(baselines.export()); return now }
        }
        return null
    }

    // --------------------------------------------------------------------------------------------------------------
    // input
    // --------------------------------------------------------------------------------------------------------------

    /** Tap on the glasses / phone: talk without the wake phrase. Tapping again while listening/speaking stops. */
    fun tapToTalk() {
        val si = speechIn
        when {
            speechOut?.speaking?.value == true -> { speechOut?.stop(); _hud.update { it.copy(speaking = false) } }
            si != null && si.listening.value -> si.stop()
            else -> listen(wake = false)
        }
    }

    /** Hold-to-talk release: stop listening so the recogniser finalises what was said. */
    fun stopTalking() { speechIn?.stop() }

    /** Air3 touchpad / Ring / phone gestures (DESIGN 11 mapping). */
    fun onHudAction(a: HudAction) {
        if (_hud.value.aligning != null) { onAlignAction(a); return }
        if (_hud.value.menuOpen) { onMenuAction(a); return }
        when (a) {
            HudAction.TALK_TOGGLE -> tapToTalk()
            HudAction.TALK_START -> { speechOut?.stop(); listen(wake = false) }
            HudAction.TALK_STOP -> stopTalking()
            HudAction.NEXT -> _hud.update { h -> h.copy(focusIndex = if (h.items.isEmpty()) 0 else (h.focusIndex + 1) % h.items.size) }
            HudAction.PREV -> _hud.update { h -> h.copy(focusIndex = if (h.items.isEmpty()) 0 else (h.focusIndex - 1 + h.items.size) % h.items.size) }
            HudAction.DISMISS -> _hud.update { it.copy(items = emptyList(), caption = "", sources = emptyList(), menuOpen = false, focusIndex = 0) }
            HudAction.MENU -> _hud.update { it.copy(menuOpen = true, menuIndex = 0) }
            HudAction.WHAT_IS_THIS -> userSaid("What am I looking at?")
            HudAction.BACK -> {
                if (_hud.value.menuOpen) _hud.update { it.copy(menuOpen = false) }
                else if (speechOut?.speaking?.value == true) speechOut?.stop()
                else if (speechIn?.listening?.value == true) speechIn?.stop()
                else phone.onBack()                       // phone mode: stop the agent, then leave phone mode
            }
        }
    }

    private fun listen(wake: Boolean) {
        val si = speechIn ?: return
        if (si.listening.value || speechOut?.speaking?.value == true) return
        listeningForWake = wake && System.currentTimeMillis() > addressedUntilMs
        perception?.pauseAudio()
        _hud.update { it.copy(listening = true) }
        si.start()
    }

    private fun handleTranscript(text: String, needWake: Boolean) {
        val name = repo.mascot.value.name
        val cmd = if (needWake) WakePhrase.match(text, name) ?: return else (WakePhrase.match(text, name) ?: text)
        if (cmd.isBlank()) {
            speechOut?.speak("Yes?", repo.mascot.value.voicePitch, repo.mascot.value.voiceRate)
            addressedUntilMs = System.currentTimeMillis() + 15_000
            return
        }
        userSaid(cmd)
    }

    /** Typed or spoken user text. Local commands first, then local safety, then the brain. */
    fun userSaid(text: String) {
        val t = text.trim()
        if (t.isEmpty()) return
        val low = t.lowercase()
        lastCaptionMs = System.currentTimeMillis()
        _hud.update { it.copy(caption = t) }
        when {
            low.contains("privacy pause") || low == "pause camera" || low.contains("stop the camera") -> { setPrivacyPause(true); return }
            low.contains("resume camera") || low.contains("camera back on") || low.contains("end privacy pause") -> { setPrivacyPause(false); return }
            low.contains("i'm a passenger") || low.contains("i am a passenger") -> {
                driving.passenger = true; say("Got it, passenger mode. I'll keep it light."); return
            }
            low.contains("i'm driving") || low.contains("i am driving") -> { driving.passenger = false }
        }
        // v0.6 phone mode: stop words, phone-mode commands, goals and answers for the phone agent. Crisis / medical
        // language always goes to the coach and the local safety rules instead.
        if (safety.checkUtterance(t) == null && phone.handle(t)) return
        PersonalObjectIndex.parseCommand(t)?.let { (cmd, obj) ->
            val hub = perception
            when (cmd) {
                "teach" -> {
                    val ok = hub?.teach(obj) == true
                    say(if (ok) "Got it, I'll remember what your $obj look like." else "I can't see clearly right now. Try again with it in view.")
                    if (ok) repo.logEvent("object", "taught: $obj")
                    return
                }
                "find" -> {
                    val o = hub?.personal?.index?.find(obj)
                    val seen = o?.lastSeenAt
                    if (o == null) say("You haven't shown me your $obj yet. Say \"this is my $obj\" while looking at them.")
                    else if (seen == null) say("I haven't spotted your $obj since you showed me.")
                    else {
                        val ago = (System.currentTimeMillis() - seen) / 60_000
                        val where = o.lastSeenScene.firstOrNull()?.let { " near the $it" } ?: ""
                        say("I last saw your $obj ${if (ago < 1) "just now" else "$ago minutes ago"}$where.")
                    }
                    return
                }
                "forget" -> { hub?.personal?.forget(obj); say("Forgotten."); return }
            }
        }
        scheduler.onUserTurn(System.currentTimeMillis())
        if (PartnerMode.minorStatement(t)) partnerMinor = true          // passive safeguard: no romance this session, no lecture
        partnerId()?.let { p -> if (PartnerMode.isDateRequest(t)) router.force(p) }   // "let's go on a date" -> the partner answers
        val alert = safety.checkUtterance(t)
        if (alert != null) {
            repo.logEvent("safety", "${alert.level}: ${alert.reason}")
            // show the local safe response at once; the model answer replaces it when it arrives
            applyTurn(alert.fallbackTurn, unsolicited = false, record = false)
        }
        val inConversation = _derived.value.has(DerivedFlag.IN_CONVERSATION)
        val kind = if (alert != null) TurnKind.SAFETY else if (inConversation) TurnKind.CONVERSATION else TurnKind.USER
        val hint = router.suggest(t)?.id
        ask(kind, t, coachHint = hint)
    }

    private var lastCaptionMs = 0L

    private fun say(text: String) {
        val m = repo.mascot.value
        speechOut?.speak(text, m.voicePitch, m.voiceRate, coach = router.activeId)
        lastCaptionMs = System.currentTimeMillis()
        _hud.update { it.copy(caption = text) }
    }

    private fun onGestureCommand(c: GestureCommand) {
        when (c) {
            GestureCommand.PAUSE -> setPrivacyPause(!_hud.value.privacyPaused)
            GestureCommand.WHAT_IS_THIS -> userSaid("What is this?")
            GestureCommand.YES -> if (System.currentTimeMillis() < addressedUntilMs) userSaid("Yes")
            GestureCommand.NO -> if (System.currentTimeMillis() < addressedUntilMs) userSaid("No, thanks")
        }
    }

    fun setPrivacyPause(paused: Boolean) {
        camera.setPaused(paused)
        if (paused) perception?.clearVision()
        _hud.update { it.copy(privacyPaused = paused, cameraActive = !paused && it.cameraActive) }
        repo.logEvent("privacy", if (paused) "privacy pause on" else "privacy pause off")
        say(if (paused) "Privacy pause. Camera off." else "Camera back on.")
    }

    // --------------------------------------------------------------------------------------------------------------
    // brain
    // --------------------------------------------------------------------------------------------------------------

    fun ask(kind: TurnKind, text: String, unsolicited: Boolean = false, coachHint: String? = null, extra: String? = null) {
        val sc = scope ?: return
        if (kind != TurnKind.SAFETY && kind != TurnKind.USER && kind != TurnKind.CONVERSATION && turnJob?.isActive == true) return
        // a user turn supersedes the one in flight: its half-streamed sentences must not keep playing before the new reply
        // (a safety turn keeps the local safe response that userSaid just queued)
        if (turnJob?.isActive == true && kind != TurnKind.SAFETY) speechOut?.stop()
        turnJob?.cancel()
        turnJob = sc.launch {
            turnLock.withLock { try {
                val now = System.currentTimeMillis()
                val s = repo.settings.value
                val snap = _snapshot.value ?: synchronized(fusion) { fusion.snapshot(now) }
                val d = _derived.value
                val ctxWords = buildString {
                    append(text).append(' ')
                    snap.gaze?.target?.let { append(it).append(' ') }
                    snap.vision?.scene?.forEach { append(it).append(' ') }
                    d.flags.forEach { append(it.wire).append(' ') }
                }
                val mem = repo.relevantMemories(ctxWords)
                val dctx = buildDailyCtx(mem.map { it.text })
                dailyCtx = dctx
                val partner = partnerId()
                if (partner != null && kind == TurnKind.PROACTIVE && PartnerMode.greetingDue(dctx.now.hour)) router.force(partner)
                // the main companion IS the partner when the mascot carries the partner mentor's name (router keeps it "main")
                val activeForPartner = if (partner != null && router.activeId == "main" && router.isMascot(partner)) partner else router.activeId
                val partnerLines = PartnerMode.contextLines(partner, activeForPartner,
                    partner?.let { p -> router.byId(p)?.let { router.displayName(it) } ?: p.uppercase() } ?: "",
                    dctx.now.hour, partnerMinor && s.partnerMode)
                val (system, turnContext) = prompts.systemBlocks(
                    PromptBuilder.Inputs(
                        repo.mascot.value, repo.profile.value, mem, d, snap,
                        localTimeLabel(dctx.now),
                        router.activeText(), router.rosterText(), s.emergencyNumber, s.crisisLine,
                    ),
                    dailyContextLines(dctx) + partnerLines,
                )
                val visual = !unsolicited && isVisualQuestion(text)
                val image = if (_hud.value.privacyPaused) null else {
                    val cam = camera
                    val frame = if (visual && cam is CameraXSource) cam.captureNow(1500, VISUAL_MAX_SIDE) else cam.captureNow(if (unsolicited) 800 else 1500)
                    frame?.let { GazeAnnotator.annotate(it.jpeg, snap.gaze?.x, snap.gaze?.y) }
                }
                val day = LocalDateTime.now().dayOfYear
                val said = antiRepeat.saidToday(12, day)
                val visualNote = if (visual && image != null) "\n(VISUAL QUESTION: the frame is sent at higher detail. Name the object under the crosshair first; " +
                    "web_search to identify a product, landmark or plant if unsure; anchor one label HUD item on it.)" else ""
                val userText = PromptBuilder.userText(kind, text, coachHint, extra) + visualNote +
                    if (said.isNotEmpty()) "\n(already said today, never repeat these lines or their ideas:\n" + said.joinToString("\n") { "- " + it.take(160) } + ")" else ""
                val hubPayload = HubPayload(
                    text = if (kind == TurnKind.PROACTIVE) "" else text, proactive = kind == TurnKind.PROACTIVE || kind == TurnKind.RITUAL,
                    ritualId = extra?.takeIf { kind == TurnKind.RITUAL }, session = "glasses",
                    sensorsJson = snap.toJson(), activeCoach = router.activeId, conversation = kind == TurnKind.CONVERSATION,
                    profileJson = hubProfileJson(), mascotJson = hubMascotJson(),
                )
                val req = TurnRequest(system, userText, repo.lastTurns(12), image, kind,
                    repeatGuard = { sp -> antiRepeat.check(sp, day)?.first }, hub = hubPayload, turnContext = turnContext)
                _hud.update { it.copy(thinking = true, error = null, status = null) }
                if (kind != TurnKind.PROACTIVE && kind != TurnKind.RITUAL) repo.appendTurn("user", "User: " + text)
                val streamer = SentenceStreamer()
                spokenSentences = 0
                val streamTts = kind != TurnKind.PROACTIVE && kind != TurnKind.RITUAL
                brain.run(req).collect { ev ->
                    when (ev) {
                        is BrainEvent.PartialSpeak -> {
                            // sentence streaming: speak each complete sentence while the rest is generated
                            if (streamTts && !_hud.value.driving) streamer.feed(ev.speak).forEach { speakAs(it, router.byId(router.activeId)) }
                        }
                        is BrainEvent.PartialReset -> {
                            if (streamer.hasEmitted) speechOut?.stop()
                            streamer.reset()
                        }
                        is BrainEvent.Status -> _hud.update { it.copy(status = ev.text) }
                        is BrainEvent.EarlySpeak -> Unit
                        is BrainEvent.Done -> {
                            _hud.update { it.copy(thinking = false, status = null) }
                            val tail = if (!streamTts || _hud.value.driving) null else streamer.finish(ev.turn.speak)
                            val spoken = streamTts && !_hud.value.driving && streamer.hasEmitted
                            if (ev.regenerated) repo.logEvent("anti_repeat", "regenerated a repeated reply")
                            applyTurn(ev.turn, unsolicited, alreadySpoken = spoken, tail = tail)
                        }
                        is BrainEvent.Failed -> {
                            _hud.update { it.copy(thinking = false, status = null, error = ev.message) }
                            repo.logEvent("error", ev.message)
                            Log.w(tag, "brain failed: ${ev.message}")
                        }
                        is BrainEvent.Partial -> Unit
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                // a crash inside the turn (camera, memory, parsing) must not leave the HUD "thinking" forever
                Log.w(tag, "turn failed", e)
                _hud.update { it.copy(thinking = false, status = null, error = "turn failed: ${e.message}") }
            } }
        }
    }

    /** Sentences of the current reply handed to the voice so far (drives the explainer scene's step). */
    @Volatile private var spokenSentences = 0

    private fun speakAs(text: String, coach: com.serobro.coach.core.CoachProfile?) {
        var n = 1; var at = 0
        while (true) { val b = com.serobro.coach.speech.SentenceStreamer.nextBoundary(text, at) ?: break; if (b >= text.trimEnd().length) break; n++; at = b }
        val step = spokenSentences
        spokenSentences += n
        _hud.update { if (it.visualJson != null) it.copy(visualStep = step) else it }
        val m = repo.mascot.value
        val (p, r) = if (coach == null || coach.id == "main") m.voicePitch to m.voiceRate else coach.voice.pitch to coach.voice.rate
        speechOut?.speak(text, p, r, coach = coach?.id ?: "main")
    }

    /** Applies a turn to speech, HUD, memory, exercises and the scheduler. */
    fun applyTurn(raw: Turn, unsolicited: Boolean, alreadySpoken: Boolean = false, record: Boolean = true, tail: String? = null) {
        val now = System.currentTimeMillis()
        val s = repo.settings.value
        val en = s.emergencyNumber.ifBlank { "112" }
        val cl = s.crisisLine.ifBlank { "a local crisis line" }
        fun sub(x: String) = x.replace("{{emergency_number}}", en).replace("{{crisis_line}}", cl).replace("{{mascot_name}}", repo.mascot.value.name)
        var turn = raw.copy(speak = sub(raw.speak), hud = raw.hud.map { it.copy(text = sub(it.text)) })
        if (_hud.value.driving) turn = SafetyMonitor.applyDrivingMode(turn)
        // partner mode: romantic expressions only for the partner mentor
        val partner = partnerId()
        val emoCoach = if (partner != null && turn.coach == "main" && router.isMascot(partner)) partner else turn.coach
        turn = turn.copy(mascot = turn.mascot.copy(emotion = PartnerMode.emotionFor(emoCoach, turn.mascot.emotion, partner)))

        val handoff = router.apply(turn.coach)
        val coach = router.active
        if (!alreadySpoken && turn.speak.isNotBlank()) speakAs(turn.speak, coach)
        else if (alreadySpoken && !tail.isNullOrBlank() && !_hud.value.driving) speakAs(tail, coach)
        if (turn.speak.isNotBlank()) { lastCaptionMs = now; addressedUntilMs = now + 30_000 }

        val ttl = when (turn.safety?.level) { "urgent" -> 120_000L; "caution" -> 45_000L; else -> 15_000L }
        _hud.update { h ->
            h.copy(
                items = if (turn.safety?.level == "urgent") turn.hud.map { TimedHudItem(it, now + ttl) }
                else (h.items.filter { it.untilMs > now } + turn.hud.map { TimedHudItem(it, now + ttl) }).takeLast(3),
                caption = turn.speak,
                coachId = coach.id,
                coachName = router.displayName(coach),
                emotion = turn.mascot.emotion,
                gesture = turn.mascot.gesture,
                pointAt = turn.mascot.pointAt,
                safetyLevel = turn.safety?.level ?: h.safetyLevel?.takeIf { now - lastSafetyMs < 120_000 },
                emergencyNumber = en,
                handoff = handoff?.let {
                    HandoffAnim(it.to, router.displayName(it.coach), it.entering, now, parseColor(it.coach.look.primary), it.coach.look.archetype)
                } ?: h.handoff,
                readout = when {
                    h.driving -> null
                    turn.readout != null -> turn.readout
                    turn.isSilent -> h.readout?.takeIf { h.readoutUntilMs > now }
                    else -> null
                },
                readoutUntilMs = if (turn.readout != null && !h.driving) now + 20_000 else h.readoutUntilMs,
                sources = if (turn.sources.isNotEmpty()) turn.sources else if (turn.isSilent) h.sources else emptyList(),
                sourcesUntilMs = if (turn.sources.isNotEmpty()) now + 30_000 else h.sourcesUntilMs,
                visualJson = if (h.driving) null else turn.visual?.toString() ?: if (turn.isSilent) h.visualJson else null,
                visualId = if (turn.visual != null && !h.driving) now else if (turn.isSilent) h.visualId else 0,
                visualStep = if (turn.visual != null) spokenSentences else h.visualStep,
                focusIndex = 0,
            )
        }
        if (turn.safety != null) lastSafetyMs = now
        if (record) {
            if (turn.speak.isNotBlank() || turn.hud.isNotEmpty()) repo.appendTurn("assistant", AntiRepeat.historyLine(turn, router.displayName(coach)))
            if (turn.speak.isNotBlank()) antiRepeat.record(turn.speak, LocalDateTime.now().dayOfYear)
            turn.remember.forEach { repo.remember(it.kind, it.text) }
            turn.safety?.let { repo.logEvent("safety", "${it.level}: ${it.reason}") }
            if (turn.speak.isNotBlank()) repo.logEvent("coach", "${coach.id}: ${turn.speak}")
        }
        scheduler.scheduleFollowup(now, turn.followupS)
        if (unsolicited && !turn.isSilent) scheduler.onUnsolicitedDelivered(now)
        turn.exercise?.let { startExercise(it.type, it.secs) }
    }

    private var lastSafetyMs = 0L

    fun startExercise(type: String, secs: Int = 60) {
        val sc = scope ?: return
        if (_hud.value.driving) return
        val script = assets.exercise(type) ?: return
        exerciseJob?.cancel()
        val start = System.currentTimeMillis()
        _hud.update { it.copy(exercise = ExerciseRun(type, script.title, start, maxOf(secs, script.secs), script.breathPattern, script.steps.firstOrNull()?.hud ?: script.title)) }
        repo.logEvent("exercise", "started ${script.title}")
        exerciseJob = sc.launch {
            for (step in script.steps) {
                val wait = start + step.tS * 1000L - System.currentTimeMillis()
                if (wait > 0) delay(wait)
                if (_hud.value.driving) break
                if (step.say.isNotBlank()) speakAs(step.say, router.active)
                _hud.update { h -> h.copy(exercise = h.exercise?.copy(currentHud = step.hud.ifBlank { h.exercise.currentHud })) }
            }
            val end = start + maxOf(secs, script.secs) * 1000L - System.currentTimeMillis()
            if (end > 0) delay(minOf(end, 5000))
            _hud.update { it.copy(exercise = null) }
        }
    }

    fun stopExercise() {
        exerciseJob?.cancel(); _hud.update { it.copy(exercise = null) }
    }

    // --------------------------------------------------------------------------------------------------------------
    // calibration (5-point gaze)
    // --------------------------------------------------------------------------------------------------------------

    val calibrationTargets get() = calib.targets

    fun beginCalibration() {
        calib.reset(); _hud.update { it.copy(calibrating = 0) }
        scope?.launch {
            for (i in calib.targets.indices) {
                _hud.update { it.copy(calibrating = i) }
                delay(800) // let the eye settle on the target
                val end = System.currentTimeMillis() + 1500
                while (System.currentTimeMillis() < end) {
                    lastGaze?.let { calib.addSample(i, it.eyeX, it.eyeY) }
                    delay(50)
                }
            }
            val r = calib.fit()
            _hud.update { it.copy(calibrating = null) }
            if (r != null) {
                repo.updateSettings { it.copy(gazeCalibration = r.mapping.h) }
                say("Calibration done.")
                repo.logEvent("calibration", "gaze ${r.kind}, rms ${"%.3f".format(r.rmsError)}")
            } else say("Calibration didn't work. Let's try again later.")
        }
    }

    /** Applies settings changes that don't need a restart. */
    fun onSettingsChanged(s: AppSettings) {
        applyProactiveInterval(s)
        if (_running.value) { if (s.powerGovernor) power.start() else power.stop() }
        router.setDisabled(s.disabledSpecialists)
        (camera as? CameraXSource)?.idleIntervalMs = s.idleFrameIntervalMs
        perception?.micAllowed = repo.consents.value.microphone
    }

    /** Proactive minimum interval x governor multiplier (warm/low battery -> fewer nudges). */
    private fun applyProactiveInterval(s: AppSettings) {
        val mult = if (s.powerGovernor) power.budget.value.proactiveMultiplier else 1f
        scheduler.minIntervalMs = s.minIntervalMs()?.let { (it * mult).toLong() }
    }

    private fun hubProfileJson(): String = kotlinx.serialization.json.buildJsonObject {
        val p = repo.profile.value
        if (p.name.isNotBlank()) put("name", kotlinx.serialization.json.JsonPrimitive(p.name))
        if (p.goals.isNotEmpty()) put("goals", kotlinx.serialization.json.JsonPrimitive(p.goals.joinToString("; ")))
        if (p.values.isNotEmpty()) put("values", kotlinx.serialization.json.JsonPrimitive(p.values.joinToString("; ")))
        put("language", kotlinx.serialization.json.JsonPrimitive(p.language))
        repo.settings.value.emergencyNumber.takeIf { it.isNotBlank() }?.let { put("emergency_number", kotlinx.serialization.json.JsonPrimitive(it)) }
        repo.settings.value.crisisLine.takeIf { it.isNotBlank() }?.let { put("crisis_line", kotlinx.serialization.json.JsonPrimitive(it)) }
    }.toString()

    private fun hubMascotJson(): String = kotlinx.serialization.json.buildJsonObject {
        val m = repo.mascot.value
        put("name", kotlinx.serialization.json.JsonPrimitive(m.name)); put("archetype", kotlinx.serialization.json.JsonPrimitive(m.archetype))
        put("primary", kotlinx.serialization.json.JsonPrimitive(m.primary)); put("secondary", kotlinx.serialization.json.JsonPrimitive(m.secondary))
        put("warmth", kotlinx.serialization.json.JsonPrimitive(m.warmth)); put("humour", kotlinx.serialization.json.JsonPrimitive(m.humour))
        put("directness", kotlinx.serialization.json.JsonPrimitive(m.directness)); put("energy", kotlinx.serialization.json.JsonPrimitive(m.energy))
    }.toString()

    // --------------------------------------------------------------------------------------------------------------
    // daily assistant (v0.3): per-turn context, scheduler, reminder delivery
    // --------------------------------------------------------------------------------------------------------------

    fun userZone(): java.time.ZoneId = repo.profile.value.let { com.serobro.coach.daily.DailyTime.userTz(it.timezone, it.city, it.country) }

    fun buildDailyCtx(memories: List<String> = emptyList()): com.serobro.coach.daily.DailyCtx {
        val p = repo.profile.value
        return com.serobro.coach.daily.DailyCtx(java.time.ZonedDateTime.now(userZone()), System.currentTimeMillis(), p.city.trim(), p.country.trim().lowercase(),
            place = p.city.trim(), memories = memories)
    }

    /** TURN CONTEXT lines (uncached): user_local + active_reminders + units (shared/README.md). */
    fun dailyContextLines(ctx: com.serobro.coach.daily.DailyCtx): List<String> {
        val z = ctx.now.zone
        val lines = ArrayList<String>()
        lines += "user_local: " + java.time.format.DateTimeFormatter.ofPattern("EEEE dd MMMM yyyy HH:mm", java.util.Locale.ENGLISH).format(ctx.now) +
            ", time zone " + com.serobro.coach.daily.DailyTime.tzLabel(z) + if (ctx.city.isNotEmpty()) ", city ${ctx.city}" else ", city unknown (ask if needed)"
        dailyTools.activeReminderLine(ctx)?.let { lines += it }
        repo.profile.value.units.takeIf { it.isNotBlank() }?.let { lines += "units: ${it.take(20)}" }
        return lines
    }

    /** `{{local_time}}` = HH:MM (Weekday DD Month YYYY, zone) in the user's zone. */
    private fun localTimeLabel(now: java.time.ZonedDateTime): String =
        java.time.format.DateTimeFormatter.ofPattern("HH:mm (EEEE dd MMMM yyyy", java.util.Locale.ENGLISH).format(now) + ", " + now.zone.id + ")"

    /** 1 s tick: fire due reminders and speak them as device turns (no model call). */
    private fun tickReminders() {
        dailyStore.fireDue()
        val due = dailyStore.drain() + dailyStore.undelivered()
        for (r in due.distinctBy { it.id }) deliverReminder(r)
    }

    /**
     * Speaks a fired reminder/timer on time, without a model call, outside the proactive rate limit (shared/README.md):
     * driving -> audio only (no HUD); talking with someone -> HUD only (no voice); delivered once.
     */
    fun deliverReminder(r: com.serobro.coach.daily.Reminder) {
        if (dailyStore.markDelivered(r.id) == null) return
        val (speak, hudText) = com.serobro.coach.daily.DailyTools.reminderSpeech(r, System.currentTimeMillis())
        val inConversation = _derived.value.has(DerivedFlag.IN_CONVERSATION)
        val turn = Turn(
            speak = if (inConversation) "" else speak,
            hud = listOf(HudItem("card", hudText)),
            coach = "main",
            mascot = MascotCue("happy", "wave"),
        )
        repo.appendTurn("user", "User: (device: ${r.kind} ${r.id} fired)")
        // applyTurn applies the driving rules (audio only) and records the readable history line
        applyTurn(turn, unsolicited = false)
        repo.logEvent("reminder", "${r.kind} fired: ${r.text}")
        ReminderAlarm.schedule(context, dailyStore.nextDue())
    }

    // --------------------------------------------------------------------------------------------------------------
    // head-gaze alignment ("look at the dot, tap") - DESIGN 11
    // --------------------------------------------------------------------------------------------------------------

    private val alignPairs = ArrayList<Pair<Pair<Float, Float>, Pair<Float, Float>>>()

    /** Display targets of the alignment routine: centre first (enough for the offset), then two more for the scale. */
    val alignTargets = listOf(0.5f to 0.5f, 0.25f to 0.5f, 0.75f to 0.5f)

    /**
     * Starts the alignment: the HUD shows a dot; the user looks at a distinct real-world point *through* the dot and taps.
     * At each tap the camera frame is captured and the user's chosen point is located as the object/text nearest to the
     * expected position; if nothing is detected, the frame centre is used (offset 0) - see [alignTap].
     */
    fun beginHeadGazeAlignment() {
        val sc = scope ?: return
        alignPairs.clear()
        val start = headGazeCalibration().displayToCamera(alignTargets[0].first, alignTargets[0].second)
        _hud.update { it.copy(aligning = 0, alignMarker = com.serobro.coach.brain.Point(start.first, start.second)) }
        say("Look through the dot at a small thing. Swipe to put the cross on it, then tap.")
        alignJob?.cancel()
        alignJob = sc.launch {
            while (isActive && _hud.value.aligning != null) {
                camera.captureNow(1200)?.let { f -> _hud.update { it.copy(alignPreview = f.jpeg) } }
                delay(700)
            }
            _hud.update { it.copy(alignPreview = null) }
        }
    }

    private var alignJob: Job? = null

    /** Quick menu (swipe down): swipe to move, tap to choose, back / swipe up to close. */
    val menuItems = listOf("Talk", "What am I looking at?", "Privacy pause / resume", "Align head-gaze", "60 s breathing reset", "Phone mode on / off", "Close")

    private fun onMenuAction(a: HudAction) {
        val n = menuItems.size
        when (a) {
            HudAction.NEXT -> _hud.update { it.copy(menuIndex = (it.menuIndex + 1) % n) }
            HudAction.PREV -> _hud.update { it.copy(menuIndex = (it.menuIndex - 1 + n) % n) }
            HudAction.MENU, HudAction.BACK, HudAction.DISMISS -> _hud.update { it.copy(menuOpen = false) }
            HudAction.TALK_TOGGLE, HudAction.TALK_START, HudAction.WHAT_IS_THIS -> {
                val i = _hud.value.menuIndex
                _hud.update { it.copy(menuOpen = false) }
                when (i) {
                    0 -> listen(wake = false)
                    1 -> userSaid("What am I looking at?")
                    2 -> setPrivacyPause(!_hud.value.privacyPaused)
                    3 -> beginHeadGazeAlignment()
                    4 -> startExercise("box_breathing")
                    5 -> phone.toggleMode()
                }
            }
            HudAction.TALK_STOP -> Unit
        }
    }

    /** The HUD's avatar WebView plays hub neural audio with lip-sync when set. */
    @Synchronized fun setAudioSink(sink: com.serobro.coach.speech.AudioSink?) { audioSink = sink; speechOut?.sink = sink }

    /** Clears the sink only if it is still [sink]: a released/failed old WebView must not unhook its replacement. */
    @Synchronized fun clearAudioSink(sink: com.serobro.coach.speech.AudioSink) { if (audioSink === sink) setAudioSink(null) }

    @Volatile private var audioSink: com.serobro.coach.speech.AudioSink? = null

    /** During alignment: swipes nudge the cross over the camera thumbnail, tap confirms, back cancels. */
    private fun onAlignAction(a: HudAction) {
        val step = 0.015f
        fun nudge(dx: Float, dy: Float) = _hud.update { h ->
            val m = h.alignMarker ?: com.serobro.coach.brain.Point(0.5f, 0.5f)
            h.copy(alignMarker = com.serobro.coach.brain.Point((m.x + dx).coerceIn(0f, 1f), (m.y + dy).coerceIn(0f, 1f)))
        }
        when (a) {
            HudAction.NEXT -> nudge(step, 0f)
            HudAction.PREV -> nudge(-step, 0f)
            HudAction.DISMISS -> nudge(0f, -step)
            HudAction.MENU -> nudge(0f, step)
            HudAction.TALK_TOGGLE, HudAction.TALK_START, HudAction.WHAT_IS_THIS -> {
                val m = _hud.value.alignMarker ?: return
                if (!alignTap(m.x to m.y)) {
                    val i = _hud.value.aligning ?: return
                    val guess = headGazeCalibration().displayToCamera(alignTargets[i].first, alignTargets[i].second)
                    _hud.update { it.copy(alignMarker = com.serobro.coach.brain.Point(guess.first, guess.second)) }
                }
            }
            HudAction.BACK -> {
                // finish early with what we have (the centre alone already fixes the offset)
                if (alignPairs.isNotEmpty()) finishAlignment() else cancelAlignment()
            }
            HudAction.TALK_STOP -> Unit
        }
    }

    /**
     * One tap of the alignment. [observedCam] = where the looked-at point is in the camera frame (from the alignment
     * screen's tap on the camera preview, or detection). Returns true when the routine is finished.
     */
    fun alignTap(observedCam: Pair<Float, Float>): Boolean {
        val i = _hud.value.aligning ?: return true
        alignPairs += alignTargets[i] to observedCam
        val next = i + 1
        if (next < alignTargets.size) { _hud.update { it.copy(aligning = next) }; return false }
        finishAlignment()
        return true
    }

    fun finishAlignment() {
        val fit = HeadGazeCalibration.fit(alignPairs, headGazeCalibration())
        alignJob?.cancel()
        _hud.update { it.copy(aligning = null, alignPreview = null) }
        if (fit != null) {
            repo.updateSettings { it.copy(headGaze = fit) }
            repo.logEvent("calibration", "head-gaze offset ${"%.3f".format(fit.offsetX)},${"%.3f".format(fit.offsetY)} scale ${"%.2f".format(fit.scaleX)} (${fit.points} pts)")
            say("Aligned.")
        } else say("That didn't line up. Let's try again later.")
    }

    fun cancelAlignment() { alignPairs.clear(); alignJob?.cancel(); _hud.update { it.copy(aligning = null, alignPreview = null) } }

    /** Latest perception frame for the alignment preview (null when the camera is off). */
    suspend fun alignmentFrame(): com.serobro.coach.sensors.CameraFrame? = camera.captureNow(1500)

    companion object {
        const val VISUAL_MAX_SIDE = 1024
        private val VISUAL_RX = Regex(
            "(what am i (looking at|seeing)|what('?s| is) (this|that|it)\\b|what are (these|those)|identify (this|that)|" +
                "what (plant|flower|tree|bird|building|landmark|car|dog|brand|product|kind of \\w+) is (this|that|it)|" +
                "how much (is|does|are) (this|that|these)|tell me about (this|that)|read (this|that)|" +
                "what does (this|that) say|is this (a|an|the)\\b|^\\s*GESTURE what_is_this)",
            RegexOption.IGNORE_CASE,
        )

        /** Same detection as sim brain.VISUAL_RX (shared/README.md "Visual Q&A"). */
        fun isVisualQuestion(t: String): Boolean = VISUAL_RX.containsMatchIn(t)

        /** Spoken part of a stored readable history line ("Coach (Sero): text [HUD: ...]"). */
        fun spokenPart(line: String): String {
            val t = line.substringAfter("): ", line)
            val cut = t.indexOf(" [")
            return (if (cut > 0) t.substring(0, cut) else t).let { if (it == "(stayed silent)") "" else it }
        }

        fun parseColor(hex: String): Long = runCatching {
            val h = hex.removePrefix("#")
            val v = h.toLong(16)
            if (h.length == 6) 0xFF000000L or v else v
        }.getOrDefault(0xFF4CC9F0L)
    }
}
