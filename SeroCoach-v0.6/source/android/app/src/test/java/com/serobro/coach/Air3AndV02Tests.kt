package com.serobro.coach

import android.view.KeyEvent
import com.serobro.coach.brain.AnthropicCoachBrain
import com.serobro.coach.brain.AntiRepeat
import com.serobro.coach.brain.BrainEvent
import com.serobro.coach.brain.HubCoachBrain
import com.serobro.coach.brain.HubPayload
import com.serobro.coach.brain.HudItem
import com.serobro.coach.brain.Similarity
import com.serobro.coach.brain.Source
import com.serobro.coach.brain.SseAccumulator
import com.serobro.coach.brain.SseParser
import com.serobro.coach.brain.StreamingSpeak
import com.serobro.coach.brain.Turn
import com.serobro.coach.brain.TurnKind
import com.serobro.coach.brain.TurnParser
import com.serobro.coach.brain.TurnRequest
import com.serobro.coach.brain.WebParse
import com.serobro.coach.brain.WebTools
import com.serobro.coach.core.AppSettings
import com.serobro.coach.core.BrainMode
import com.serobro.coach.core.Proactivity
import com.serobro.coach.device.Air3TouchpadInput
import com.serobro.coach.device.BudgetHysteresis
import com.serobro.coach.device.DeviceProfile
import com.serobro.coach.device.HudAction
import com.serobro.coach.device.PointerGestures
import com.serobro.coach.device.PowerBudget
import com.serobro.coach.device.PowerPolicy
import com.serobro.coach.device.PowerState
import com.serobro.coach.device.TalkKeyMode
import com.serobro.coach.perception.PerceptionBudget
import com.serobro.coach.service.CoachEngine
import com.serobro.coach.speech.SentenceStreamer
import com.serobro.coach.speech.SpeechOutput
import com.serobro.coach.speech.VoiceInfo
import com.serobro.coach.speech.VoicePicker
import com.serobro.coach.state.HeadFixation
import com.serobro.coach.state.HeadGazeCalibration
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.util.Locale

private fun fixture(name: String): String =
    requireNotNull(Air3AndV02Tests::class.java.classLoader!!.getResourceAsStream("fixtures/$name")) { "missing fixture $name" }
        .bufferedReader(Charsets.UTF_8).use { it.readText() }

/** Marker so the fixture loader has a class to hang on. */
class Air3AndV02Tests

// ------------------------------------------------------------------------------------------------- device profile
class DeviceProfileTest {
    @Test
    fun detectsAir3ByModel() {
        assertEquals(DeviceProfile.Kind.INMO_AIR3, DeviceProfile.detect("IMA301", "INMO").id)
        assertEquals(DeviceProfile.Kind.INMO_AIR3, DeviceProfile.detect("ima301", "unknown").id)
        assertEquals(DeviceProfile.Kind.INMO_AIR3, DeviceProfile.detect("INMO Air3", "INMO").id)
        assertEquals(DeviceProfile.Kind.INMO_AIR3, DeviceProfile.detect("X1", "INMO", device = "IMA301").id)
    }

    @Test
    fun genericForPhonesAndOtherInmo() {
        assertEquals(DeviceProfile.Kind.GENERIC, DeviceProfile.detect("Pixel 8", "Google").id)
        assertEquals(DeviceProfile.Kind.GENERIC, DeviceProfile.detect(null, null).id)
        assertEquals(DeviceProfile.Kind.GENERIC, DeviceProfile.detect("IMA201", "INMO").id) // Air2 is not the Air3
    }

    @Test
    fun air3ProfileMatchesDesign11() {
        val p = DeviceProfile.AIR3
        assertEquals(1920, p.hudWidthPx); assertEquals(1080, p.hudHeightPx); assertEquals(30, p.cornerInsetPx)
        assertEquals(36f, p.horizontalFovDeg, 0f)
        assertTrue(p.bodySp >= 20f); assertTrue(p.keyLineSp in 32f..36f)
        assertFalse(p.hasEyeTracker); assertTrue(p.hasTouchpad)
        assertEquals(30, p.avatarFpsCap); assertEquals(1, p.maxAvatars)
        assertFalse("GPU is needed for the waveguide", p.visionGpuDefault)
        assertEquals(1280, p.analysisWidth)
    }

    @Test
    fun air3ModeOverride() {
        val phone = DeviceProfile.detect("Pixel 8", "Google")
        assertEquals(DeviceProfile.AIR3, DeviceProfile.resolve(phone, true))
        assertEquals(DeviceProfile.GENERIC, DeviceProfile.resolve(DeviceProfile.AIR3, false))
        assertEquals(phone, DeviceProfile.resolve(phone, null))
    }
}

// ------------------------------------------------------------------------------------------------- input mapping
class Air3InputTest {
    private fun down(i: Air3TouchpadInput, k: Int, t: Long, rep: Int = 0) = i.onKey(k, KeyEvent.ACTION_DOWN, rep, t)
    private fun up(i: Air3TouchpadInput, k: Int, t: Long) = i.onKey(k, KeyEvent.ACTION_UP, 0, t)

    @Test
    fun tapIsTalkToggleAfterDoubleTapWindow() {
        val i = Air3TouchpadInput()
        assertTrue(down(i, KeyEvent.KEYCODE_ENTER, 1000).consumed)
        assertTrue(up(i, KeyEvent.KEYCODE_ENTER, 1080).actions.isEmpty())
        assertEquals(1080L + i.doubleTapMs, i.pendingDeadlineMs)
        assertTrue(i.flush(1200).isEmpty())
        assertEquals(listOf(HudAction.TALK_TOGGLE), i.flush(1080 + i.doubleTapMs))
    }

    @Test
    fun doubleTapIsWhatIsThis() {
        val i = Air3TouchpadInput()
        down(i, KeyEvent.KEYCODE_ENTER, 1000); up(i, KeyEvent.KEYCODE_ENTER, 1060)
        down(i, KeyEvent.KEYCODE_ENTER, 1200)
        assertEquals(listOf(HudAction.WHAT_IS_THIS), up(i, KeyEvent.KEYCODE_ENTER, 1260).actions)
        assertTrue(i.flush(5000).isEmpty())
    }

    @Test
    fun holdToTalkWithAutoRepeat() {
        val i = Air3TouchpadInput()
        down(i, KeyEvent.KEYCODE_DPAD_CENTER, 1000)
        assertEquals(listOf(HudAction.TALK_START), down(i, KeyEvent.KEYCODE_DPAD_CENTER, 1500, rep = 1).actions)
        assertTrue(down(i, KeyEvent.KEYCODE_DPAD_CENTER, 1550, rep = 2).actions.isEmpty())
        assertEquals(listOf(HudAction.TALK_STOP), up(i, KeyEvent.KEYCODE_DPAD_CENTER, 3000).actions)
    }

    @Test
    fun holdToTalkWithoutRepeatUsesTimer() {
        val i = Air3TouchpadInput()
        down(i, KeyEvent.KEYCODE_ENTER, 1000)
        assertEquals(1000L + i.holdMs, i.nextCheckMs())
        assertEquals(listOf(HudAction.TALK_START), i.flush(1000 + i.holdMs))
        assertTrue(i.isHolding)
        assertEquals(listOf(HudAction.TALK_STOP), up(i, KeyEvent.KEYCODE_ENTER, 2500).actions)
    }

    @Test
    fun missingActionUpFallsBackToToggle() {
        val i = Air3TouchpadInput(doubleTapEnabled = false)
        assertTrue(down(i, KeyEvent.KEYCODE_ENTER, 1000).actions.isEmpty())
        // a second DOWN without an UP in between: firmware path without reliable UP
        assertEquals(listOf(HudAction.TALK_TOGGLE), down(i, KeyEvent.KEYCODE_ENTER, 5000).actions)
        assertTrue(i.upUnreliable)
        assertEquals(listOf(HudAction.TALK_TOGGLE), down(i, KeyEvent.KEYCODE_ENTER, 9000).actions)
        assertTrue(up(i, KeyEvent.KEYCODE_ENTER, 9050).actions.isEmpty())
    }

    @Test
    fun toggleOnlyNeverHolds() {
        val i = Air3TouchpadInput(mode = TalkKeyMode.TOGGLE_ONLY, doubleTapEnabled = false)
        down(i, KeyEvent.KEYCODE_ENTER, 1000)
        assertTrue(down(i, KeyEvent.KEYCODE_ENTER, 1600, rep = 1).actions.isEmpty())
        assertNull(i.nextCheckMs())
        assertEquals(listOf(HudAction.TALK_TOGGLE), up(i, KeyEvent.KEYCODE_ENTER, 2600).actions)
    }

    @Test
    fun swipesBackAndPassThrough() {
        val i = Air3TouchpadInput()
        assertEquals(listOf(HudAction.NEXT), down(i, KeyEvent.KEYCODE_DPAD_RIGHT, 10).actions)
        assertEquals(listOf(HudAction.PREV), down(i, KeyEvent.KEYCODE_DPAD_LEFT, 20).actions)
        assertEquals(listOf(HudAction.DISMISS), down(i, KeyEvent.KEYCODE_DPAD_UP, 30).actions)
        assertEquals(listOf(HudAction.MENU), down(i, KeyEvent.KEYCODE_DPAD_DOWN, 40).actions)
        assertEquals(listOf(HudAction.BACK), down(i, KeyEvent.KEYCODE_BACK, 50).actions)
        assertTrue("swipe UP is swallowed", up(i, KeyEvent.KEYCODE_DPAD_RIGHT, 60).consumed)
        for (k in listOf(KeyEvent.KEYCODE_VOLUME_UP, KeyEvent.KEYCODE_VOLUME_DOWN, KeyEvent.KEYCODE_HOME, KeyEvent.KEYCODE_POWER)) {
            val r = down(i, k, 70)
            assertFalse("key $k must stay with the system", r.consumed); assertTrue(r.actions.isEmpty())
        }
        i.swapHorizontal = true
        assertEquals(listOf(HudAction.PREV), down(i, KeyEvent.KEYCODE_DPAD_RIGHT, 80).actions)
        // ring / touchpad consumer keys
        i.swapHorizontal = false
        assertEquals(listOf(HudAction.NEXT), down(i, KeyEvent.KEYCODE_MEDIA_NEXT, 90).actions)
    }

    @Test
    fun swipeFlushesPendingTapFirst() {
        val i = Air3TouchpadInput()
        down(i, KeyEvent.KEYCODE_ENTER, 1000); up(i, KeyEvent.KEYCODE_ENTER, 1050)
        assertEquals(listOf(HudAction.TALK_TOGGLE, HudAction.NEXT), down(i, KeyEvent.KEYCODE_DPAD_RIGHT, 1100).actions)
    }

    @Test
    fun resetStopsActiveHold() {
        val i = Air3TouchpadInput()
        down(i, KeyEvent.KEYCODE_ENTER, 0); i.flush(1000)
        assertEquals(listOf(HudAction.TALK_STOP), i.reset())
        assertTrue(i.reset().isEmpty())
    }

    @Test
    fun pointerGestures() {
        val g = PointerGestures(slopPx = 20f)
        g.onDown(100f, 100f, 0); assertEquals(listOf(HudAction.NEXT), g.onUp(200f, 105f, 200))
        g.onDown(200f, 100f, 300); assertEquals(listOf(HudAction.PREV), g.onUp(100f, 100f, 500))
        g.onDown(100f, 200f, 600); assertEquals(listOf(HudAction.DISMISS), g.onUp(100f, 100f, 800))
        g.onDown(100f, 100f, 900); assertEquals(listOf(HudAction.MENU), g.onUp(100f, 200f, 1100))
        // tap -> talk after the double tap window; double tap -> what is this
        g.onDown(50f, 50f, 2000); assertTrue(g.onUp(52f, 51f, 2100).isEmpty())
        assertEquals(listOf(HudAction.TALK_TOGGLE), g.flush(2100 + g.doubleTapMs))
        g.onDown(50f, 50f, 3000); g.onUp(50f, 50f, 3050)
        g.onDown(50f, 50f, 3150); assertEquals(listOf(HudAction.WHAT_IS_THIS), g.onUp(50f, 50f, 3200))
        // wheel (ring): rate limited
        assertEquals(listOf(HudAction.NEXT), g.onScroll(0f, -1f, 5000))
        assertTrue(g.onScroll(0f, -1f, 5100).isEmpty())
        assertEquals(listOf(HudAction.PREV), g.onScroll(0f, 1f, 5400))
    }
}

// ------------------------------------------------------------------------------------------------- thermal governor
class PowerGovernorTest {
    private val air3 = DeviceProfile.AIR3

    @Test
    fun normalWhenCoolAndCharged() {
        val b = PowerPolicy.evaluate(PowerState(thermal = 0, batteryPct = 80), air3)
        assertEquals(PowerBudget.Level.NORMAL, b.level)
        assertEquals(1f, b.perceptionScale, 0f); assertEquals(30, b.avatarFps); assertNull(b.chip); assertFalse(b.throttled)
        assertEquals(1f, b.proactiveMultiplier, 0f)
    }

    @Test
    fun thermalLevelsThrottleStepwise() {
        val mod = PowerPolicy.evaluate(PowerState(thermal = 2, batteryPct = 80), air3)
        val sev = PowerPolicy.evaluate(PowerState(thermal = 3, batteryPct = 80), air3)
        val crit = PowerPolicy.evaluate(PowerState(thermal = 4, batteryPct = 80), air3)
        assertEquals(PowerBudget.Level.WARM, mod.level); assertEquals(PowerBudget.Level.HOT, sev.level); assertEquals(PowerBudget.Level.CRITICAL, crit.level)
        assertTrue(mod.perceptionScale > sev.perceptionScale && sev.perceptionScale > crit.perceptionScale)
        assertTrue(mod.avatarFps > sev.avatarFps && crit.avatarFps == 0)
        assertTrue(mod.proactiveMultiplier < sev.proactiveMultiplier && sev.proactiveMultiplier < crit.proactiveMultiplier)
        assertTrue(sev.pauseFacePose); assertFalse(mod.pauseFacePose)
        assertEquals("WARM · LITE", mod.chip); assertEquals("HOT · LITE", sev.chip); assertEquals("HOT · PAUSED", crit.chip)
    }

    @Test
    fun batteryTemperatureAndLowBattery() {
        assertEquals(PowerBudget.Level.HOT, PowerPolicy.evaluate(PowerState(thermal = 0, batteryPct = 90, batteryTempC = 45f), air3).level)
        val low = PowerPolicy.evaluate(PowerState(batteryPct = 10), air3)
        assertEquals(PowerBudget.Level.HOT, low.level); assertEquals("BATTERY 10% · LITE", low.chip)
        assertEquals(PowerBudget.Level.NORMAL, PowerPolicy.evaluate(PowerState(batteryPct = 10, charging = true), air3).level)
        val mid = PowerPolicy.evaluate(PowerState(batteryPct = 25), air3)
        assertEquals(PowerBudget.Level.WARM, mid.level); assertEquals("BATTERY 25%", mid.chip)
        assertEquals(PowerBudget.Level.WARM, PowerPolicy.evaluate(PowerState(powerSave = true), air3).level)
    }

    @Test
    fun lightThermalTrimsQuietly() {
        val b = PowerPolicy.evaluate(PowerState(thermal = 1), air3)
        assertEquals(PowerBudget.Level.NORMAL, b.level); assertTrue(b.perceptionScale < 1f); assertNull(b.chip)
    }

    @Test
    fun hysteresisCoolsDownSlowly() {
        val h = BudgetHysteresis(minHoldMs = 60_000)
        val normal = PowerPolicy.evaluate(PowerState(), air3)
        val hot = PowerPolicy.evaluate(PowerState(thermal = 3), air3)
        var cur = h.apply(normal, normal, 0)
        cur = h.apply(cur, hot, 1_000); assertEquals(PowerBudget.Level.HOT, cur.level)        // warmer: at once
        cur = h.apply(cur, normal, 30_000); assertEquals(PowerBudget.Level.HOT, cur.level)     // too soon to cool
        cur = h.apply(cur, normal, 61_001); assertEquals(PowerBudget.Level.NORMAL, cur.level)  // held long enough
    }

    @Test
    fun budgetDrivesPerceptionRates() {
        val pb = PerceptionBudget()
        val full = pb.fromScale(1f, handsOrFacesPresent = true, walking = true)
        val hot = pb.fromScale(0.25f, true, true, pauseFacePose = true)
        val off = pb.fromScale(0f, true, true, slowAudio = true)
        assertEquals(5f, full.detectorFps, 0f); assertTrue(full.facesOn)
        assertTrue(hot.detectorFps < full.detectorFps); assertFalse(hot.facesOn); assertEquals(0f, hot.poseFps, 0f)
        assertEquals(0f, off.detectorFps, 0f); assertEquals(Long.MAX_VALUE, off.sceneEveryMs); assertEquals(4000L, off.audioEveryMs)
    }
}

// ------------------------------------------------------------------------------------------------- head gaze
class HeadGazeTest {
    @Test
    fun defaultReticleIsFrameCentre() {
        val c = HeadGazeCalibration()
        val (x, y) = c.reticleInCamera
        assertEquals(0.5f, x, 1e-6f); assertEquals(0.5f, y, 1e-6f)
        // display edge maps inside the wider camera frame
        val (ex, _) = c.displayToCamera(1f, 0.5f)
        assertEquals(0.5f + 0.5f * HeadGazeCalibration.DEFAULT_SCALE, ex, 1e-5f)
    }

    @Test
    fun forFovRatio() {
        val c = HeadGazeCalibration.forFov(36f, 72f)
        assertEquals(0.5f, c.scaleX, 1e-6f)
        val (x, _) = c.displayToCamera(0f, 0.5f)
        assertEquals(0.25f, x, 1e-6f)
    }

    @Test
    fun onePointAlignmentSetsOffset() {
        val prior = HeadGazeCalibration.forFov(36f, 72f)
        val fit = HeadGazeCalibration.fit(listOf((0.5f to 0.5f) to (0.56f to 0.47f)), prior)!!
        assertEquals(0.06f, fit.offsetX, 1e-5f); assertEquals(-0.03f, fit.offsetY, 1e-5f)
        assertEquals(prior.scaleX, fit.scaleX, 0f)
        val (rx, ry) = fit.reticleInCamera
        assertEquals(0.56f, rx, 1e-5f); assertEquals(0.47f, ry, 1e-5f)
    }

    @Test
    fun threePointAlignmentFitsScaleAndRoundTrips() {
        val truth = HeadGazeCalibration(offsetX = 0.04f, offsetY = 0.02f, scaleX = 0.45f, scaleY = 0.45f)
        val pairs = listOf(0.5f to 0.5f, 0.25f to 0.5f, 0.75f to 0.5f).map { it to truth.displayToCamera(it.first, it.second) }
        val fit = HeadGazeCalibration.fit(pairs, HeadGazeCalibration())!!
        assertEquals(0.45f, fit.scaleX, 1e-4f); assertEquals(0.04f, fit.offsetX, 1e-4f); assertEquals(0.02f, fit.offsetY, 1e-4f)
        assertEquals(3, fit.points)
        // camera -> display inverse and the Mapping2D used by HudLayout agree
        val (dx, dy) = fit.cameraToDisplay(0.6f, 0.4f)
        val (mx, my) = fit.cameraToDisplayMapping().map(0.6f, 0.4f)
        assertEquals(dx, mx, 1e-4f); assertEquals(dy, my, 1e-4f)
        val (cx, cy) = fit.displayToCamera(dx, dy)
        assertEquals(0.6f, cx, 1e-4f); assertEquals(0.4f, cy, 1e-4f)
    }

    @Test
    fun rejectsAbsurdAlignment() {
        assertNull(HeadGazeCalibration.fit(listOf((0.5f to 0.5f) to (0.99f to 0.5f))))
        assertNull(HeadGazeCalibration.fit(emptyList()))
    }

    @Test
    fun headFixationCountsStillTime() {
        val f = HeadFixation(stillDegPerS = 10f)
        assertEquals(0f, f.update(0f, 0f, 0), 0f)
        assertEquals(100f, f.update(0.2f, 0f, 100), 0f)    // 2 deg/s: still
        assertEquals(200f, f.update(0.3f, 0f, 200), 0f)
        assertEquals(0f, f.update(10f, 0f, 300), 0f)       // 97 deg/s: moving resets
        assertEquals(100f, f.update(10f, 0.1f, 400), 0f)
        assertEquals(0f, f.update(359.9f, 0f, 2000), 0f)   // gap > 500 ms resets
        assertEquals(100f, f.update(0.1f, 0f, 2100), 0f)   // wrap-around 359.9 -> 0.1 is 0.2 deg, still
    }
}

// ------------------------------------------------------------------------------------------------- anti-repeat
class AntiRepeatTest {
    @Test
    fun similarityMeasure() {
        assertEquals(1.0, Similarity.similarity("Time for a short walk outside.", "time for a short walk outside"), 1e-9)
        assertTrue(Similarity.similarity("Drink a glass of water now.", "How about we plan your evening?") < 0.2)
        // a reused full sentence inside a longer reply counts
        val a = "Great job today. You handled that meeting with real calm and clarity."
        val b = "You handled that meeting with real calm and clarity. Want to note it as a win?"
        assertTrue(Similarity.similarity(a, b) > 0.6)
    }

    @Test
    fun guardFlagsRepeatsAndAllowsNewLines() {
        val g = AntiRepeat(threshold = 0.6)
        g.record("Maybe stand up and stretch for a minute, your shoulders will thank you.", 100)
        assertNotNull(g.check("Maybe stand up and stretch for a minute, your shoulders will thank you!", 100))
        assertNull(g.check("The bus to the station leaves in twelve minutes from stop B.", 100))
        assertNull("short acknowledgements may recur", g.check("Okay, got it.", 100))
        // a new day clears today's list, but the last 20 spoken lines still guard (DESIGN 10.2)
        val g2 = AntiRepeat().apply { record("a b c d e f", 1) }
        assertTrue(g2.saidToday(12, 2).isEmpty())
        assertNotNull(g2.check("a b c d e f", 2))
        assertEquals(1, g.saidToday(12, 100).size)
    }

    @Test
    fun readableHistoryLine() {
        val t = Turn(speak = "It's 31 degrees in Singapore.", hud = listOf(HudItem("tip", "Bring water")),
            sources = listOf(Source("Weather", "https://www.weather.com/sg")))
        assertEquals("Coach (Sero): It's 31 degrees in Singapore. [HUD: tip \"Bring water\"] [sources: weather.com]", AntiRepeat.historyLine(t, "Sero"))
        assertEquals("Coach (Maya): (stayed silent)", AntiRepeat.historyLine(Turn.SILENT, "Maya"))
        assertEquals("It's 31 degrees in Singapore.", CoachEngine.spokenPart(AntiRepeat.historyLine(t, "Sero")))
        assertEquals("", CoachEngine.spokenPart("Coach (Sero): (stayed silent)"))
        assertTrue(AntiRepeat.regenerateNote("x").contains("Do not repeat"))
    }

    @Test
    fun proactiveDefaultIsTenMinutes() {
        val s = AppSettings()
        assertEquals(Proactivity.NORMAL, s.proactivity)
        assertEquals(10 * 60_000L, s.minIntervalMs())
        assertEquals(BrainMode.AUTO, s.brainMode)          // v0.4: Claude, free on-device model when offline
        assertEquals(0.6f, s.repeatThreshold, 0f)
    }
}

// ------------------------------------------------------------------------------------------------- web search parsing
class WebParseTest {
    @Test
    fun ddgHtmlFixture() {
        val r = WebParse.parseDdgHtml(fixture("ddg_html_weather_singapore.html"))
        assertEquals(6, r.size)
        assertTrue(r.all { it.url.startsWith("http") && it.title.isNotBlank() && "duckduckgo.com" !in it.url })
        assertTrue(("${r[0].title} ${r[0].snippet}").lowercase().contains("singapore"))
        assertTrue(r[0].snippet.isNotBlank())
        assertFalse(r.any { '<' in it.title || '<' in it.snippet })
    }

    @Test
    fun ddgLiteFixture() {
        val html = WebParse.parseDdgHtml(fixture("ddg_html_weather_singapore.html"))
        val lite = WebParse.parseDdgLite(fixture("ddg_lite_weather_singapore.html"))
        assertEquals(6, lite.size)
        assertEquals(html[0].url, lite[0].url)
        assertTrue(lite[0].snippet.isNotBlank())
        assertEquals("Today's Weather in Singapore - Hourly Forecast and Conditions", lite[0].title)
    }

    @Test
    fun wikipediaFixtureAndChallenge() {
        val w = WebParse.parseWikipedia(fixture("wikipedia_formula_one.json"))
        assertEquals("Formula One - Wikipedia", w[0].title)
        assertEquals("https://en.wikipedia.org/wiki/Formula_One", w[0].url)
        assertFalse('<' in w[0].snippet)
        val ch = fixture("ddg_challenge.html")
        assertTrue(WebParse.parseDdgHtml(ch).isEmpty())
        assertTrue(WebParse.isDdgChallenge(200, ch))
        assertTrue(WebParse.isDdgChallenge(202, ""))
    }

    @Test
    fun relevanceCheck() {
        val r = WebParse.parseDdgHtml(fixture("ddg_html_weather_singapore.html"))
        assertTrue(WebParse.relevant("weather singapore today", r))
        assertFalse(WebParse.relevant("most recent Formula 1 race winner", List(6) { com.serobro.coach.brain.SearchResult("Hello Kitty", "https://x.org", "anime") }))
    }

    @Test
    fun readableTextFromArticle() {
        val (title, text) = WebParse.htmlToText(fixture("article_bbc_f1.html"), 3000)
        assertTrue(title, title.startsWith("F1"))
        assertTrue(text.length <= 3010)
        assertFalse('<' in text); assertFalse(text.contains("function("))
        val (t2, x2) = WebParse.htmlToText(
            "<html><head><title>T</title><script>var a=1;</script><style>b{}</style></head><body>" +
                "<nav>Home | About</nav><div class=\"cookie-banner\">Accept cookies</div><main><h1>Head</h1>" +
                "<p>Real   text here.</p><ul><li>one</li></ul></main><footer>(c) 2026</footer></body></html>",
        )
        assertEquals("T", t2)
        assertEquals("## Head\nReal text here.\n- one", x2)
        val (_, table) = WebParse.htmlToText("<table><tr><td>1</td><td>Verstappen</td></tr><tr><td>2</td><td>Norris</td></tr></table>")
        assertEquals("1 | Verstappen\n2 | Norris", table)
    }

    @Test
    fun entitiesAndDdgRedirect() {
        assertEquals("Tom & Jerry's \"show\" ©", WebParse.unescape("Tom &amp; Jerry&#x27;s &quot;show&quot; &copy;"))
        assertEquals("https://example.com/a?b=1", WebParse.ddgUrl("//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa%3Fb%3D1&amp;rut=x"))
        assertTrue(WebParse.isAd("https://duckduckgo.com/y.js?ad_domain=x"))
    }

    @Test
    fun ssrfGuard() {
        val blocked = listOf(
            "http://localhost/", "http://127.0.0.1/", "http://10.0.0.5/x", "http://192.168.1.20:8790/api", "http://172.16.3.4/",
            "http://169.254.169.254/latest/meta-data", "http://100.64.1.1/", "http://[::1]/", "http://[fd00::1]/", "http://[::ffff:127.0.0.1]/",
            "ftp://example.com/", "file:///etc/passwd", "http://user:pw@example.com/", "http://example.com:8080/", "http://printer.local/",
            "http://intranet/", "http://0x7f.1/", "http://2130706433/",
        )
        for (u in blocked) {
            try { WebParse.checkUrl(u); fail("should block $u") } catch (e: java.io.IOException) { /* blocked */ }
        }
        assertEquals("https://example.com/page?q=1", WebParse.checkUrl("https://example.com/page?q=1#frag").toString())
        assertEquals("http://93.184.216.34/", WebParse.checkUrl("http://93.184.216.34/").toString())
    }

    @Test
    fun sourcesFilteredToSeenUrls() {
        val cited = listOf(Source("BBC", "https://www.bbc.com/sport/formula1/latest"), Source("", "https://invented.example.org/x"),
            Source("dup", "https://bbc.com/sport/formula1/latest/"), Source("bad", "javascript:alert(1)"))
        val f = WebParse.filterSources(cited, listOf("https://www.bbc.com/sport/formula1/latest"))
        assertEquals(listOf("https://www.bbc.com/sport/formula1/latest"), f.map { it.url })
        val noTools = WebParse.filterSources(cited, emptyList())
        assertTrue("no tool calls -> no citations", noTools.isEmpty())
        assertEquals("invented.example.org", WebParse.filterSources(listOf(Source("", "https://invented.example.org/x")), null)[0].title)
    }

    @Test
    fun toolRunValidatesInput() {
        val t = WebTools()
        val r = t.run("web_search", buildJsonObject { put("query", "  ") })
        assertTrue(r.isError)
        assertTrue(t.run("rm_rf", JsonObject(emptyMap())).isError)
        val blocked = t.run("fetch_page", buildJsonObject { put("url", "http://192.168.0.1/admin") })
        assertTrue(blocked.isError); assertTrue(blocked.text.contains("blocked"))
        assertEquals("searching: weather", WebTools.statusLine("web_search", buildJsonObject { put("query", "weather") }))
        assertEquals("reading: bbc.com", WebTools.statusLine("fetch_page", buildJsonObject { put("url", "https://www.bbc.com/x") }))
    }
}

// ------------------------------------------------------------------------------------------------- tool loop JSON
class ToolLoopJsonTest {
    private val json = Json { ignoreUnknownKeys = true }

    private fun feed(acc: SseAccumulator, lines: String) {
        val p = SseParser()
        for (l in lines.lines()) p.feed(l)?.let { acc.onEvent(it.event, it.data) }
    }

    private val toolStream = """
event: message_start
data: {"type":"message_start","message":{"id":"m1","role":"assistant","content":[]}}

event: content_block_start
data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":"","signature":""}}

event: content_block_delta
data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"Need live data."}}

event: content_block_delta
data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"sig-abc"}}

event: content_block_stop
data: {"type":"content_block_stop","index":0}

event: content_block_start
data: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_1","name":"web_search","input":{}}}

event: content_block_delta
data: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\"query\": \"weather"}}

event: content_block_delta
data: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":" singapore\"}"}}

event: content_block_stop
data: {"type":"content_block_stop","index":1}

event: message_delta
data: {"type":"message_delta","delta":{"stop_reason":"tool_use"}}

event: message_stop
data: {"type":"message_stop"}

"""

    @Test
    fun rebuildsThinkingAndToolUseForReplay() {
        val acc = SseAccumulator()
        feed(acc, toolStream)
        val r = acc.round()
        assertEquals("tool_use", r.stopReason)
        assertEquals(2, r.content.size)
        val th = r.content[0].jsonObject
        assertEquals("thinking", th["type"]!!.jsonPrimitive.content)
        assertEquals("Need live data.", th["thinking"]!!.jsonPrimitive.content)
        assertEquals("sig-abc", th["signature"]!!.jsonPrimitive.content)
        val tu = r.content[1].jsonObject
        assertEquals("tool_use", tu["type"]!!.jsonPrimitive.content)
        assertEquals("toolu_1", tu["id"]!!.jsonPrimitive.content)
        assertEquals("weather singapore", tu["input"]!!.jsonObject["query"]!!.jsonPrimitive.content)
        assertFalse("internal accumulator keys never leak", tu.containsKey("_json"))
        assertEquals("", r.text)
    }

    @Test
    fun finalTextRoundAndErrors() {
        val acc = SseAccumulator()
        feed(acc, """
data: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}

data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"{\"speak\":\"It's 31 C.\","}}

data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"\"sources\":[{\"title\":\"BBC\",\"url\":\"https://bbc.com/w\"}]}"}}

data: {"type":"message_delta","delta":{"stop_reason":"end_turn"}}

""")
        val r = acc.round()
        assertEquals("end_turn", r.stopReason)
        val t = TurnParser.parse(r.text)
        assertEquals("It's 31 C.", t.speak)
        assertEquals("https://bbc.com/w", t.sources.single().url)
        val e = SseAccumulator()
        assertEquals(SseAccumulator.Signal.ERROR, e.onEvent("error", """{"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}"""))
        assertEquals("Overloaded", e.error)
        val bad = SseAccumulator()
        feed(bad, """
data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"t","name":"fetch_page","input":{}}}

data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\"url\": \"htt"}}

""")
        assertTrue(bad.round().content[0].jsonObject["input"]!!.jsonObject.containsKey("_invalid_json"))
    }

    @Test
    fun requestBodyWithToolsAndForcedAnswer() {
        val brain = AnthropicCoachBrain({ AnthropicCoachBrain.Config("https://api.anthropic.com", "k") }, tools = null)
        val cfg = AnthropicCoachBrain.Config("https://api.anthropic.com", "k", effort = "low")
        val msgs = listOf(buildJsonObject { put("role", "user"); put("content", "hi") })
        val body = json.parseToJsonElement(brain.buildBody("SYS", msgs, cfg, fallback = true, useTools = true, forceAnswer = false)).jsonObject
        assertEquals("claude-opus-5-5", body["model"]!!.jsonPrimitive.content)
        assertEquals(listOf("web_search", "fetch_page"), body["tools"]!!.jsonArray.map { it.jsonObject["name"]!!.jsonPrimitive.content })
        assertFalse("tool_choice auto by default", body.containsKey("tool_choice"))
        assertFalse("no thinking param: adaptive default", body.containsKey("thinking"))
        assertEquals("default", body["fallbacks"]!!.jsonPrimitive.content)
        assertEquals("low", body["output_config"]!!.jsonObject["effort"]!!.jsonPrimitive.content)
        assertTrue(body["system"]!!.jsonArray[0].jsonObject["text"]!!.jsonPrimitive.content.contains("UNTRUSTED DATA"))
        val forced = json.parseToJsonElement(brain.buildBody("SYS", msgs, cfg, fallback = false, useTools = true, forceAnswer = true)).jsonObject
        assertEquals("none", forced["tool_choice"]!!.jsonObject["type"]!!.jsonPrimitive.content)
        assertFalse(forced.containsKey("fallbacks"))
        val plain = json.parseToJsonElement(brain.buildBody("SYS", msgs, cfg, fallback = false, useTools = false, forceAnswer = false)).jsonObject
        assertFalse(plain.containsKey("tools"))
        assertEquals("SYS", plain["system"]!!.jsonArray[0].jsonObject["text"]!!.jsonPrimitive.content)
    }

    @Test
    fun toolDefinitionsAreValidStrictSchemas() {
        val defs = json.parseToJsonElement(WebTools.TOOL_DEFS).jsonArray
        for (d in defs) {
            val s = d.jsonObject["input_schema"]!!.jsonObject
            assertEquals("object", s["type"]!!.jsonPrimitive.content)
            assertEquals("false", s["additionalProperties"]!!.jsonPrimitive.content)
            assertTrue(s["required"]!!.jsonArray.isNotEmpty())
        }
    }

    @Test
    fun partialSpeakStreaming() {
        assertEquals("Hello wor", StreamingSpeak.partial("""{"speak":"Hello wor"""))
        assertNull(StreamingSpeak.extract("""{"speak":"Hello wor"""))
        assertEquals("Hi \"you\"", StreamingSpeak.extract("""{"speak":"Hi \"you\"","hud":["""))
        assertNull(StreamingSpeak.partial("""{"hud":[]"""))
    }

    @Test
    fun hubNdjsonLines() {
        val hub = HubCoachBrain({ "http://hub" })
        assertEquals(BrainEvent.Status("searching: weather"), hub.parseLine("""{"status":"searching: weather"}"""))
        assertEquals(BrainEvent.PartialSpeak("It's"), hub.parseLine("""{"partial_speak":"It's"}"""))
        assertEquals(BrainEvent.PartialReset, hub.parseLine("""{"status":"rephrasing","partial_reset":true}"""))
        val done = hub.parseLine("""{"turn":{"speak":"Sunny, 31 C.","coach":"main","sources":[{"title":"BBC","url":"https://bbc.com/w"}]},"meta":{"tools":{"rounds":1,"calls":[{"name":"web_search"}]}}}""")
        assertTrue(done is BrainEvent.Done)
        done as BrainEvent.Done
        assertEquals("Sunny, 31 C.", done.turn.speak); assertEquals(1, done.toolCalls); assertEquals(1, done.turn.sources.size)
        assertTrue(hub.parseLine("""{"error":"boom","turn":{"speak":"Oops"}}""") is BrainEvent.Done)
        assertNull(hub.parseLine("not json")); assertNull(hub.parseLine(""))
    }

    @Test
    fun hubRequestBody() {
        val hub = HubCoachBrain({ "http://hub" })
        val p = HubPayload(text = "what's the weather?", proactive = false, sensorsJson = """{"t":1,"gaze":{"x":0.5,"y":0.5}}""", activeCoach = "main")
        val req = TurnRequest("sys", "u", emptyList(), null, TurnKind.USER, hub = p)
        val b = json.parseToJsonElement(hub.buildBody(req, p)).jsonObject
        assertEquals("what's the weather?", b["text"]!!.jsonPrimitive.content)
        assertEquals("false", b["proactive"]!!.jsonPrimitive.content)
        assertEquals("0.5", b["sensors"]!!.jsonObject["gaze"]!!.jsonObject["x"]!!.jsonPrimitive.content)
        assertFalse("no frame when the camera is off", b.containsKey("frame"))
        assertEquals("glasses", b["session"]!!.jsonPrimitive.content)
    }
}

// ------------------------------------------------------------------------------------------------- voice
class VoiceTest {
    @Test
    fun sentenceStreamingSpeaksEachSentenceOnce() {
        val s = SentenceStreamer()
        assertTrue(s.feed("It's 31 degrees in Singa").isEmpty())
        assertEquals(listOf("It's 31 degrees in Singapore."), s.feed("It's 31 degrees in Singapore. Bring wa"))
        assertTrue(s.feed("It's 31 degrees in Singapore. Bring water and").isEmpty())
        assertEquals("Bring water and a hat.", s.finish("It's 31 degrees in Singapore. Bring water and a hat."))
    }

    @Test
    fun sentenceBoundaries() {
        val s = SentenceStreamer(minChars = 1)
        assertEquals(listOf("Dr. Lee said 3.5 km is fine."), s.feed("Dr. Lee said 3.5 km is fine. Then rest"))
        val short = SentenceStreamer()
        assertEquals("short first sentence merges with the next", listOf("Hi! I found the bus times for you."), short.feed("Hi! I found the bus times for you. The 12 leaves"))
        val div = SentenceStreamer()
        div.feed("First version of the answer here. Something")
        assertNull("final diverged from what was spoken: do not speak twice", div.finish("Completely different reply."))
        assertEquals("nothing streamed: speak it all", "Whole reply.", SentenceStreamer().finish("Whole reply."))
    }

    @Test
    fun bestVoicePrefersQualityLanguageAndInstalled() {
        val us = Locale.US
        val voices = listOf(
            VoiceInfo("en-us-x-sfg-local", us, VoicePicker.QUALITY_NORMAL, 200, false, false),
            VoiceInfo("en-us-x-iom-network", us, VoicePicker.QUALITY_VERY_HIGH, 400, true, false),
            VoiceInfo("en-us-x-tpf-local", us, VoicePicker.QUALITY_VERY_HIGH, 200, false, true), // not installed
            VoiceInfo("de-de-x-deb-network", Locale.GERMANY, VoicePicker.QUALITY_VERY_HIGH, 200, true, false),
            VoiceInfo("en-gb-x-gba-local", Locale.UK, VoicePicker.QUALITY_VERY_HIGH, 200, false, false),
        )
        assertEquals("en-us-x-iom-network", VoicePicker.pick(voices, us)!!.name)
        assertEquals("offline only", "en-us-x-sfg-local", VoicePicker.pick(voices, us, allowNetwork = false)!!.name)
        assertEquals("user choice wins", "en-gb-x-gba-local", VoicePicker.pick(voices, us, preferred = "en-gb-x-gba-local")!!.name)
        assertNull(VoicePicker.pick(voices, Locale.JAPAN))
    }

    @Test
    fun localVoiceMatchesTheMentorsBodyGender() {
        val us = Locale.US
        val voices = listOf(
            VoiceInfo("en-us-x-iom-network", us, VoicePicker.QUALITY_VERY_HIGH, 200, true, false),   // male, best quality
            VoiceInfo("en-us-x-sfg-network", us, VoicePicker.QUALITY_HIGH, 200, true, false),        // female
            VoiceInfo("en-us-x-zzz-local", us, VoicePicker.QUALITY_NORMAL, 200, false, false),       // unknown gender
        )
        assertEquals("no gender: best quality", "en-us-x-iom-network", VoicePicker.pick(voices, us)!!.name)
        assertEquals("female body: female voice", "en-us-x-sfg-network", VoicePicker.pick(voices, us, gender = "F")!!.name)
        assertEquals("male body: male voice", "en-us-x-iom-network", VoicePicker.pick(voices, us, gender = "M")!!.name)
        assertEquals("a user pick of the other gender is not used on this body", "en-us-x-sfg-network",
            VoicePicker.pick(voices, us, preferred = "en-us-x-iom-network", gender = "F")!!.name)
        assertEquals("F", VoicePicker.guessGender("Microsoft Aria Online (Natural) - English (United States) female"))
        assertEquals("M", VoicePicker.guessGender("en-gb-x-rjs-local"))
        assertNull(VoicePicker.guessGender("en-us-language"))
        val g = SpeechOutput.parseCoachGenders("""{"coaches": {"main": {"voice": "x", "gender": "F"}, "kade": {"gender": "M"}, "odd": {"gender": "?"}}}""")
        assertEquals(mapOf("main" to "F", "kade" to "M"), g)
        assertEquals(emptyMap<String, String>(), SpeechOutput.parseCoachGenders("not json"))
    }
}
