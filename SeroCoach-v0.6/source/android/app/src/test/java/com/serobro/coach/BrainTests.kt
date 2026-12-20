package com.serobro.coach

import com.serobro.coach.brain.CoachRouter
import com.serobro.coach.brain.HudItem
import com.serobro.coach.brain.ProactiveScheduler
import com.serobro.coach.brain.PromptBuilder
import com.serobro.coach.brain.SafetyMonitor
import com.serobro.coach.brain.SseParser
import com.serobro.coach.brain.StreamingSpeak
import com.serobro.coach.brain.Turn
import com.serobro.coach.brain.TurnKind
import com.serobro.coach.brain.TurnParser
import com.serobro.coach.core.AssetReader
import com.serobro.coach.core.MascotDesign
import com.serobro.coach.core.PromptAssets
import com.serobro.coach.core.UserProfile
import com.serobro.coach.memory.ConversationTurn
import com.serobro.coach.brain.AnthropicCoachBrain
import com.serobro.coach.state.CtxBlock
import com.serobro.coach.state.DerivedFlag
import com.serobro.coach.state.DerivedState
import com.serobro.coach.state.HeartBlock
import com.serobro.coach.state.MotionBlock
import com.serobro.coach.state.SensorSnapshot
import com.serobro.coach.state.VisionBlock
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TurnParserTest {
    private val full = """{"speak":"Hi there!","hud":[{"kind":"tip","text":"Drink water","anchor":{"x":0.3,"y":0.6}}],"coach":"main",
        "mascot":{"emotion":"happy","gesture":"wave","point_at":{"x":0.6,"y":0.5}},"exercise":{"type":"box_breathing","secs":60},
        "remember":[{"kind":"goal","text":"8k steps"}],"followup_s":600,"safety":null}"""

    @Test
    fun parsesFullTurn() {
        val t = TurnParser.parse(full)
        assertEquals("Hi there!", t.speak)
        assertEquals("tip", t.hud[0].kind)
        assertEquals(0.3f, t.hud[0].anchor!!.x, 1e-6f)
        assertEquals("wave", t.mascot.gesture)
        assertEquals(0.6f, t.mascot.pointAt!!.x, 1e-6f)
        assertEquals("box_breathing", t.exercise!!.type)
        assertEquals(600, t.followupS)
        assertEquals("goal", t.remember[0].kind)
        assertNull(t.safety)
    }

    @Test
    fun stripsFencesAndProse() {
        val t = TurnParser.parse("Sure! Here you go:\n```json\n$full\n```\nHope that helps")
        assertEquals("Hi there!", t.speak)
    }

    @Test
    fun findsFirstObjectWithBracesInStrings() {
        val raw = """noise {"speak":"use {curly} and \"quotes\"","hud":[],"coach":"main","mascot":{"emotion":"calm","gesture":"none"}} {"speak":"second"}"""
        val t = TurnParser.parse(raw)
        assertEquals("use {curly} and \"quotes\"", t.speak)
    }

    @Test
    fun onlyRequiredKeys() {
        val t = TurnParser.parse("""{"speak":"","hud":[],"coach":"main","mascot":{"emotion":"calm","gesture":"none"}}""")
        assertTrue(t.isSilent)
        assertTrue(t.remember.isEmpty())
        assertNull(t.exercise)
    }

    @Test
    fun normalisesBadValues() {
        val raw = """{"speak":"x","hud":[{"kind":"banner","text":"a"},{"kind":"tip","text":""},{"kind":"tip","text":"b","anchor":{"x":1.7,"y":-1}},{"kind":"card","text":"c"},{"kind":"card","text":"d"}],
            "coach":"wizard","mascot":{"emotion":"furious","gesture":"dance"},"exercise":{"type":"yoga","secs":5},"followup_s":5,
            "safety":{"level":"weird","reason":"x"},"extra_key":1}"""
        val t = TurnParser.parse(raw, setOf("main", "safety", "mind"))
        assertEquals(3, t.hud.size)
        assertEquals("card", t.hud[0].kind)
        assertEquals(1f, t.hud[1].anchor!!.x, 0f)
        assertEquals(0f, t.hud[1].anchor!!.y, 0f)
        assertEquals("main", t.coach)
        assertEquals("calm", t.mascot.emotion)
        assertEquals("none", t.mascot.gesture)
        assertNull(t.exercise)
        assertEquals(30, t.followupS)
        assertNull(t.safety)
    }

    @Test
    fun salvagesWrongTypes() {
        val raw = """{"speak":"ok","hud":"not a list","coach":"main","mascot":{"emotion":"happy","gesture":"nod"},"followup_s":"soon"}"""
        val t = TurnParser.parse(raw)
        assertEquals("ok", t.speak)
        assertTrue(t.hud.isEmpty())
        assertEquals("happy", t.mascot.emotion)
    }

    @Test
    fun plainProseBecomesSpeech() {
        assertEquals("I can't see much right now.", TurnParser.parse("I can't see much right now.").speak)
    }

    @Test
    fun streamingSpeakExtraction() {
        assertNull(StreamingSpeak.extract("""{"speak":"Hello wor"""))
        assertEquals("Hello \"world\"", StreamingSpeak.extract("""{"speak":"Hello \"world\"","hud":["""))
    }

    @Test
    fun sseParser() {
        val p = SseParser()
        assertNull(p.feed("event: content_block_delta"))
        assertNull(p.feed("""data: {"delta":{"type":"text_delta","text":"hi"}}"""))
        val ev = p.feed("")!!
        assertEquals("content_block_delta", ev.event)
        assertTrue(ev.data.contains("text_delta"))
        assertNull(p.feed(": ping comment"))
    }

    @Test
    fun historyAlternatesAndStartsWithUser() {
        val h = listOf(
            ConversationTurn("assistant", "hello", 1), ConversationTurn("user", "a", 2), ConversationTurn("user", "b", 3),
            ConversationTurn("assistant", "c", 4), ConversationTurn("user", "pending", 5),
        )
        val n = AnthropicCoachBrain.normaliseHistory(h)
        assertEquals(listOf("user" to "a\nb", "assistant" to "c"), n)
    }
}

class SafetyMonitorTest {
    private val sm = SafetyMonitor({ "911" }, { "" })

    @Test
    fun crisisIsUrgentWithNumbers() {
        val a = sm.checkUtterance("Honestly I want to die, I have the pills right here")!!
        assertEquals("urgent", a.level)
        assertEquals("safety", a.fallbackTurn.coach)
        assertTrue(a.fallbackTurn.speak.contains("911"))
        assertTrue(a.fallbackTurn.speak.contains("a local crisis line"))
    }

    @Test
    fun medicalRedFlag() {
        assertEquals("urgent", sm.checkUtterance("my chest feels tight and my arm is weird")!!.level)
    }

    @Test
    fun distressIsCaution() {
        assertEquals("caution", sm.checkUtterance("Sometimes I think everyone would be better off without me")!!.level)
    }

    @Test
    fun ordinaryTextIsFine() {
        assertNull(sm.checkUtterance("What a gorgeous evening for a walk"))
        assertNull(sm.checkUtterance(""))
    }

    private fun snap(bpm: Int, state: String) = SensorSnapshot(0, heart = HeartBlock(bpm), motion = MotionBlock(state), ctx = CtxBlock("12:00"))

    @Test
    fun highRestingHeartRateAfterFiveMinutes() {
        val m = SafetyMonitor({ "112" }, { "" })
        var t = 0L
        var alert: SafetyMonitor.Alert? = null
        while (t <= 6 * 60_000L && alert == null) { alert = m.checkSnapshot(snap(128, "still"), DerivedState.EMPTY, t); t += 10_000 }
        assertNotNull(alert)
        assertEquals("caution", alert!!.level)
        assertTrue(t >= 5 * 60_000L)
    }

    @Test
    fun exerciseHeartRateIsNormal() {
        val m = SafetyMonitor({ "112" }, { "" })
        var t = 0L
        while (t <= 10 * 60_000L) { assertNull(m.checkSnapshot(snap(160, "running"), DerivedState.EMPTY, t)); t += 10_000 }
    }

    @Test
    fun vehicleHazardWhileWalkingIsImmediate() {
        val m = SafetyMonitor({ "112" }, { "" })
        val s = SensorSnapshot(0, motion = MotionBlock("walking"), vision = VisionBlock(hazards = listOf("vehicle_close")))
        val a = m.checkSnapshot(s, DerivedState.EMPTY, 0)!!
        assertTrue(a.immediate)
        assertEquals("urgent", a.level)
        assertNull(m.checkSnapshot(s, DerivedState.EMPTY, 5_000)) // rate limited
    }

    @Test
    fun drivingModeStripsVisuals() {
        val t = Turn("Nice view! Want to hear a fun fact? It's long.", listOf(HudItem("card", "x")))
        val d = SafetyMonitor.applyDrivingMode(t)
        assertTrue(d.hud.isEmpty())
        assertEquals("Nice view!", d.speak)
        assertEquals("none", d.mascot.gesture)
    }
}

class ProactiveSchedulerTest {
    private fun st(vararg f: DerivedFlag) = DerivedState(f.toSet())

    @Test
    fun onePerTenMinutes() {
        val s = ProactiveScheduler()
        val t0 = 10 * 60_000L
        assertTrue(s.evaluate(t0, st(DerivedFlag.STRESSED)).allowed)
        s.onUnsolicitedDelivered(t0)
        // a new trigger 3 minutes later is blocked by the budget
        s.evaluate(t0 + 60_000, st())
        assertFalse(s.evaluate(t0 + 3 * 60_000, st(DerivedFlag.OVERLOADED)).allowed)
        s.evaluate(t0 + 9 * 60_000, st())
        assertTrue(s.evaluate(t0 + 11 * 60_000, st(DerivedFlag.FATIGUED)).allowed)
    }

    @Test
    fun silentReplyDoesNotUseBudget() {
        val s = ProactiveScheduler()
        assertTrue(s.evaluate(1_000_000, st(DerivedFlag.STRESSED)).allowed)
        // no onUnsolicitedDelivered: model stayed silent
        s.evaluate(1_030_000, st())
        assertTrue(s.evaluate(1_100_000, st(DerivedFlag.OVERLOADED)).allowed)
    }

    @Test
    fun neverWhileInConversationOrDriving() {
        val s = ProactiveScheduler()
        assertFalse(s.evaluate(1_000_000, st(DerivedFlag.STRESSED, DerivedFlag.IN_CONVERSATION)).allowed)
        assertFalse(s.evaluate(2_000_000, st(DerivedFlag.STRESSED, DerivedFlag.DRIVING)).allowed)
        assertTrue(s.evaluate(3_000_000, st(DerivedFlag.DRIVING), safetyPending = true).allowed)
    }

    @Test
    fun quietRightAfterUserTalked() {
        val s = ProactiveScheduler()
        s.onUserTurn(1_000_000)
        assertFalse(s.evaluate(1_060_000, st(DerivedFlag.STRESSED)).allowed)
    }

    @Test
    fun protectsFocusAndHonoursOff() {
        val s = ProactiveScheduler()
        assertFalse(s.evaluate(1_000_000, st(DerivedFlag.FOCUSED, DerivedFlag.STRESSED)).allowed)
        val off = ProactiveScheduler(minIntervalMs = null)
        assertFalse(off.evaluate(1_000_000, st(DerivedFlag.STRESSED)).allowed)
    }

    @Test
    fun followupDue() {
        val s = ProactiveScheduler()
        s.scheduleFollowup(1_000_000, 600)
        assertFalse(s.evaluate(1_300_000, st()).allowed)
        val d = s.evaluate(1_600_000, st(DerivedFlag.FOCUSED))
        assertTrue(d.allowed)
        assertEquals(ProactiveScheduler.Reason.FOLLOWUP, d.reason)
    }

    @Test
    fun customInterval() {
        val s = ProactiveScheduler(minIntervalMs = 30 * 60_000L)
        assertTrue(s.evaluate(10_000_000, st(DerivedFlag.STRESSED)).allowed)
        s.onUnsolicitedDelivered(10_000_000)
        s.evaluate(10_100_000, st())
        assertFalse(s.evaluate(10_000_000 + 20 * 60_000, st(DerivedFlag.OVERLOADED)).allowed)
    }
}

class RouterAndPromptTest {
    private val assets = PromptAssets(AssetReader { null }) // all fallbacks

    @Test
    fun safetyCannotBeDisabled() {
        val r = CoachRouter(assets.coaches, setOf("safety", "main", "mind"))
        assertTrue("safety" in r.ids)
        assertTrue("main" in r.ids)
        assertFalse("mind" in r.ids)
        assertEquals(null, r.apply("mind")) // disabled -> stays main
        assertNotNull(r.apply("safety"))
        assertEquals("safety", r.activeId)
    }

    @Test
    fun handoffAndBack() {
        val r = CoachRouter(assets.coaches)
        val h = r.apply("mind")!!
        assertTrue(h.entering)
        assertEquals("Aiyana", h.coach.name)
        assertFalse(r.apply("main")!!.entering)
    }

    @Test
    fun suggestByTrigger() {
        val r = CoachRouter(assets.coaches)
        assertEquals("mind", r.suggest("I'm so worried and anxious today")?.id)
        assertNull(r.suggest("nice weather"))
    }

    @Test
    fun placeholdersSubstituted() {
        val p = PromptBuilder(assets)
        val r = CoachRouter(assets.coaches) { "Pip" }
        val sys = p.system(
            PromptBuilder.Inputs(
                MascotDesign(name = "Pip"), UserProfile(name = "Sam"), emptyList(), DerivedState(setOf(DerivedFlag.STRESSED)),
                SensorSnapshot(1, ctx = CtxBlock("18:40")), "18:40", r.activeText(), r.rosterText(), "911", "",
            ),
        )
        assertFalse(sys, Regex("\\{\\{[a-z_]+\\}\\}").containsMatchIn(sys))
        assertTrue(sys.contains("Pip"))
        assertTrue(sys.contains("911"))
        assertTrue(sys.contains("stressed"))
        assertTrue(sys.contains("a local crisis line"))
    }

    @Test
    fun userTextMarkers() {
        assertTrue(PromptBuilder.userText(TurnKind.PROACTIVE, "").startsWith("PROACTIVE"))
        assertTrue(PromptBuilder.userText(TurnKind.CONVERSATION, "hi").startsWith("CONVERSATION. hi"))
        assertEquals("hello", PromptBuilder.userText(TurnKind.USER, "hello"))
    }

    @Test
    fun assetsFallbackAndOverride() {
        val coachesJson = """[{"id":"focus","name":"Zara","triggers":["procrastinating"]},{"id":"safety","name":"Sentinel","locked":false}]"""
        val a = PromptAssets(AssetReader { p -> if (p == "coaches.json") coachesJson else null })
        val ids = a.coaches.map { it.id }
        assertTrue("main" in ids && "safety" in ids && "focus" in ids)
        assertTrue(a.coaches.first { it.id == "safety" }.locked)
        assertNotNull(a.exercise("box_breathing"))
        assertEquals(4, a.rituals.size)
    }
}
