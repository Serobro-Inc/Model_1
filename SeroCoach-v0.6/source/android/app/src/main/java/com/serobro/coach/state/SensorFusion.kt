package com.serobro.coach.state

import com.serobro.coach.sensors.FnirsSample
import com.serobro.coach.sensors.GazeSample
import com.serobro.coach.sensors.HeartSample
import com.serobro.coach.sensors.MotionSample
import com.serobro.coach.sensors.MotionState
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import kotlin.math.abs
import kotlin.math.sqrt

/**
 * Combines the latest sensor samples into the DESIGN section 4 snapshot and computes the derived states on device.
 * Pure Kotlin (no Android types), so it is unit tested directly. Thread-safety: call from one coroutine
 * (the engine serialises updates), or wrap calls in a lock.
 *
 * Derived-state rules (DESIGN section 4):
 *  - stressed:   HR > baseline + 15 with RMSSD < 70 % of baseline (not while walking/running),
 *                or fnirs.stress > 0.7 sustained for 60 s
 *  - overloaded: fnirs.load > 0.8 sustained for 90 s
 *  - fatigued:   pupil < 85 % of baseline for 2 min, or still late at night (23:00-05:00) for 20 min with low arousal,
 *                or the user's own voice sounds tired
 *  - focused:    long fixations (median >= 600 ms over the last minute) with stable load, while still
 *  - idle:       still for 10 min, not focused and nobody speaking
 *  - active:     walking or running
 *  - driving / in_conversation: from DrivingDetector and the audio/vision blocks
 */
class SensorFusion(
    val baselines: Baselines = Baselines(),
    private val clockTime: () -> LocalTime = { LocalTime.now() },
) {
    // latest raw values
    private var gaze: GazeSample? = null
    private var fnirs: FnirsSample? = null
    private var motion: MotionSample? = null
    private var vision: VisionBlock? = null
    private var audio: AudioBlock? = null
    private var gazeTarget: String? = null
    private var place: String? = null
    private var lightLux: Float? = null

    // heart: RR intervals (ms) with arrival time, bpm history for the trend
    private val rr = ArrayDeque<Pair<Long, Float>>()
    private val bpmHist = ArrayDeque<Pair<Long, Int>>()
    private var lastBpm: Int? = null
    private var lastHeartMs = 0L

    // fixation history for "focused"
    private val fixHist = ArrayDeque<Pair<Long, Float>>()
    private val loadHist = ArrayDeque<Pair<Long, Float>>()

    private val stressSustain = SustainTracker()
    private val overloadSustain = SustainTracker()
    private val pupilLowSustain = SustainTracker()
    private val stillSustain = SustainTracker()
    private val focusSustain = SustainTracker()
    private var lastOtherSpeechMs = Long.MIN_VALUE / 2
    private var lastUserSpeechMs = Long.MIN_VALUE / 2

    // baseline minute aggregation
    private var minuteStart = -1L
    private val minuteHr = ArrayList<Float>()
    private val minuteRmssd = ArrayList<Float>()
    private val minutePupil = ArrayList<Float>()
    private val minuteLoad = ArrayList<Float>()

    var driving: Boolean = false
    /** Set by the speech layer when another person is talking with the user (or the user taps "in a conversation"). */
    var conversationHint: Boolean = false

    fun onGaze(s: GazeSample) {
        gaze = s
        fixHist.addLast(s.tMs to s.fixMs)
        trim(fixHist, s.tMs, 60_000)
        s.pupilMm?.let { addMinute(minutePupil, it, s.tMs) }
    }

    fun setGazeTarget(label: String?) {
        gazeTarget = label
    }

    fun onHeart(s: HeartSample) {
        if (!s.contactOk || s.bpm <= 0) return
        lastBpm = s.bpm
        lastHeartMs = s.tMs
        bpmHist.addLast(s.tMs to s.bpm)
        trim(bpmHist, s.tMs, 120_000)
        // reject physiologically impossible RR (artefacts) and > 25 % jumps against the previous interval
        for (v in s.rrMs) {
            if (v < 270f || v > 2000f) continue
            val prev = rr.lastOrNull()?.second
            if (prev != null && abs(v - prev) / prev > 0.25f) continue
            rr.addLast(s.tMs to v)
        }
        trim(rr, s.tMs, 60_000)
        while (rr.size > 120) rr.removeFirst()
        val still = motion?.state == MotionState.STILL
        if (still) {
            addMinute(minuteHr, s.bpm.toFloat(), s.tMs)
            rmssd()?.let { addMinute(minuteRmssd, it, s.tMs) }
        }
    }

    fun onFnirs(s: FnirsSample) {
        fnirs = s
        s.load?.let {
            loadHist.addLast(s.tMs to it); trim(loadHist, s.tMs, 60_000)
            addMinute(minuteLoad, it, s.tMs)
        }
    }

    fun onMotion(s: MotionSample) {
        motion = s
        s.lightLux?.let { lightLux = it }
    }

    fun onVision(v: VisionBlock?) {
        vision = v
    }

    fun onAudio(a: AudioBlock?, nowMs: Long) {
        audio = a
        when (a?.speaking) {
            "other" -> lastOtherSpeechMs = nowMs
            "user" -> lastUserSpeechMs = nowMs
        }
    }

    fun setPlace(label: String?) {
        place = label
    }

    /** RMSSD over the RR intervals of the last minute, null with fewer than 10 intervals. */
    fun rmssd(): Float? {
        if (rr.size < 10) return null
        var sum = 0.0
        var n = 0
        var prev: Float? = null
        for ((_, v) in rr) {
            if (prev != null) {
                val d = (v - prev).toDouble(); sum += d * d; n++
            }
            prev = v
        }
        return if (n == 0) null else sqrt(sum / n).toFloat()
    }

    private fun trend(nowMs: Long): String? {
        if (bpmHist.size < 4) return null
        val recent = bpmHist.filter { it.first >= nowMs - 30_000 }.map { it.second }
        val older = bpmHist.filter { it.first < nowMs - 30_000 }.map { it.second }
        if (recent.isEmpty() || older.isEmpty()) return "stable"
        val d = recent.average() - older.average()
        return when {
            d > 4 -> "rising"
            d < -4 -> "falling"
            else -> "stable"
        }
    }

    private fun lightLabel(): String? = lightLux?.let {
        when {
            it < 10 -> "dark"
            it < 80 -> "dim"
            it < 2000 -> "normal"
            else -> "bright"
        }
    }

    fun snapshot(nowMs: Long): SensorSnapshot {
        val t = nowMs / 1000
        val g = gaze?.takeIf { nowMs - it.tMs < 3_000 }?.let {
            GazeBlock(it.x.coerceIn(0f, 1f), it.y.coerceIn(0f, 1f), it.fixMs.toInt(), it.pupilMm, gazeTarget ?: it.target)
        }
        val h = lastBpm?.takeIf { nowMs - lastHeartMs < 10_000 }?.let { HeartBlock(it, rmssd()?.toInt(), trend(nowMs)) }
        val f = fnirs?.takeIf { nowMs - it.tMs < 5_000 && it.load != null }?.let {
            FnirsBlock(it.load ?: 0f, it.stress ?: 0f, it.asym ?: 0f, it.quality)
        }
        val m = motion?.let {
            val state = if (driving) "driving" else it.state.wire
            MotionBlock(state, it.cadence.toInt(), round1(it.yawDeg), round1(it.pitchDeg), it.speedKmh)
        }
        val ctx = CtxBlock(clockTime().format(HHMM), lightLabel(), place)
        return SensorSnapshot(t, g, h, f, m, ctx, vision, audio)
    }

    /** Computes the derived states. Call about once per second (it advances the sustain timers). */
    fun derive(nowMs: Long): DerivedState {
        flushMinute(nowMs)
        val flags = LinkedHashSet<DerivedFlag>()
        val why = ArrayList<String>()
        val st = motion?.state ?: MotionState.UNKNOWN
        val moving = st == MotionState.WALKING || st == MotionState.RUNNING

        // stressed
        val bpm = lastBpm?.takeIf { nowMs - lastHeartMs < 10_000 }
        val rm = rmssd()
        val hrRoute = bpm != null && rm != null && !moving &&
            bpm > baselines.hr() + 15f && rm < 0.7f * baselines.rmssd()
        val fStress = fnirs?.takeIf { nowMs - it.tMs < 5_000 }?.stress
        val fnirsStressMs = stressSustain.update(fStress != null && fStress > 0.7f, nowMs)
        if (hrRoute) {
            flags += DerivedFlag.STRESSED
            why += "HR $bpm vs baseline ${baselines.hr().toInt()}, RMSSD ${rm!!.toInt()} vs ${baselines.rmssd().toInt()}"
        } else if (fnirsStressMs >= 60_000) {
            flags += DerivedFlag.STRESSED
            why += "fNIRS stress > 0.7 for ${fnirsStressMs / 1000} s"
        }

        // overloaded
        val load = fnirs?.takeIf { nowMs - it.tMs < 5_000 }?.load
        val overMs = overloadSustain.update(load != null && load > 0.8f, nowMs)
        if (overMs >= 90_000) {
            flags += DerivedFlag.OVERLOADED; why += "fNIRS load > 0.8 for ${overMs / 1000} s"
        }

        // still / active
        val stillMs = stillSustain.update(st == MotionState.STILL, nowMs)
        if (moving) flags += DerivedFlag.ACTIVE

        // fatigued
        val pupilBase = baselines.pupilMm()
        val pupilNow = gaze?.takeIf { nowMs - it.tMs < 3_000 }?.pupilMm
        val pupilLowMs = pupilLowSustain.update(pupilBase != null && pupilNow != null && pupilNow < 0.85f * pupilBase, nowMs)
        val hour = clockTime().hour
        val lateNight = hour >= 23 || hour < 5
        val tiredVoice = audio?.userVoice?.label == "tired"
        when {
            pupilLowMs >= 120_000 -> { flags += DerivedFlag.FATIGUED; why += "pupil below baseline for ${pupilLowMs / 1000} s" }
            lateNight && stillMs >= 20 * 60_000 -> { flags += DerivedFlag.FATIGUED; why += "still late at night" }
            tiredVoice -> { flags += DerivedFlag.FATIGUED; why += "voice sounds tired" }
        }

        // focused
        trim(fixHist, nowMs, 60_000)
        trim(loadHist, nowMs, 60_000)
        val fixMed = fixHist.map { it.second }.sorted().let { if (it.size >= 5) it[it.size / 2] else null }
        val loadStable = loadHist.size < 5 || stdev(loadHist.map { it.second }) < 0.08f
        val focusCond = fixMed != null && fixMed >= 600f && loadStable && !moving && DerivedFlag.OVERLOADED !in flags
        val focusMs = focusSustain.update(focusCond, nowMs)
        if (focusMs >= 30_000) {
            flags += DerivedFlag.FOCUSED; why += "long steady fixations"
        }

        // conversation: another voice recently + a face near the gaze (or an explicit hint)
        val otherRecently = nowMs - lastOtherSpeechMs < 20_000
        val faceNearGaze = vision?.faces?.let { it.count > 0 && it.nearGaze } == true
        if (conversationHint || (otherRecently && faceNearGaze)) flags += DerivedFlag.IN_CONVERSATION

        if (driving) flags += DerivedFlag.DRIVING

        // idle
        val nobodySpeaking = nowMs - lastOtherSpeechMs > 60_000 && nowMs - lastUserSpeechMs > 60_000
        if (stillMs >= 10 * 60_000 && DerivedFlag.FOCUSED !in flags && nobodySpeaking) flags += DerivedFlag.IDLE

        val mood = MoodFusion.fuse(
            MoodFusion.Inputs(
                voice = audio?.userVoice,
                bpm = bpm?.toFloat(), baselineHr = baselines.hr(),
                rmssd = rm, baselineRmssd = baselines.rmssd(),
                fnirsStress = fStress, fnirsAsym = fnirs?.takeIf { nowMs - it.tMs < 5_000 }?.asym,
                moving = moving,
            ),
        )
        return DerivedState(flags, why, mood, baselines.ready)
    }

    // --- baseline aggregation: one median value per minute per signal -------------------------------------------

    private fun addMinute(list: MutableList<Float>, v: Float, tMs: Long) {
        if (minuteStart < 0) minuteStart = tMs
        list.add(v)
    }

    private fun flushMinute(nowMs: Long) {
        if (minuteStart < 0 || nowMs - minuteStart < 60_000) return
        fun med(l: List<Float>) = l.sorted().let { it[it.size / 2] }
        if (minuteHr.size >= 5) baselines.restingHr.add(med(minuteHr))
        if (minuteRmssd.size >= 5) baselines.restingRmssd.add(med(minuteRmssd))
        if (minutePupil.size >= 5) baselines.pupil.add(med(minutePupil))
        if (minuteLoad.size >= 5) baselines.fnirsLoad.add(med(minuteLoad))
        minuteHr.clear(); minuteRmssd.clear(); minutePupil.clear(); minuteLoad.clear()
        minuteStart = nowMs
    }

    companion object {
        private val HHMM: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

        private fun <T> trim(q: ArrayDeque<Pair<Long, T>>, nowMs: Long, windowMs: Long) {
            while (q.isNotEmpty() && q.first().first < nowMs - windowMs) q.removeFirst()
        }

        private fun round1(v: Float) = Math.round(v * 10f) / 10f

        fun stdev(v: List<Float>): Float {
            if (v.size < 2) return 0f
            val m = v.average()
            return sqrt(v.sumOf { (it - m) * (it - m) } / (v.size - 1)).toFloat()
        }
    }
}
