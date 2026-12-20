package com.serobro.coach

import com.serobro.coach.brain.AnthropicCoachBrain
import com.serobro.coach.core.AssetReader
import com.serobro.coach.core.PromptAssets
import com.serobro.coach.daily.Calc
import com.serobro.coach.daily.Convert
import com.serobro.coach.daily.DailyCtx
import com.serobro.coach.daily.DailyNet
import com.serobro.coach.daily.DailyServices
import com.serobro.coach.daily.DailyStore
import com.serobro.coach.daily.DailyTime
import com.serobro.coach.daily.DailyTools
import com.serobro.coach.daily.Reminder
import com.serobro.coach.service.CoachEngine
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.File
import java.time.ZoneId
import java.time.ZonedDateTime

private val SG = ZoneId.of("Asia/Singapore")
/** Monday 26 October 2026 15:40 in Singapore. */
private val NOW = ZonedDateTime.of(2026, 10, 26, 15, 40, 0, 0, SG)

class DailyTimeTest {
    @Test
    fun durations() {
        assertEquals(120.0, DailyTime.parseDuration("in 2 minutes")!!, 0.0)
        assertEquals(5400.0, DailyTime.parseDuration("1h30m")!!, 0.0)
        assertEquals(1800.0, DailyTime.parseDuration("half an hour")!!, 0.0)
        assertEquals(300.0, DailyTime.parseDuration("PT5M")!!, 0.0)
        assertEquals(5400.0, DailyTime.parseDuration("an hour and a half")!!, 0.0)
        assertEquals(9000.0, DailyTime.parseDuration("2 and a half hours")!!, 0.0)
        assertEquals(5430.0, DailyTime.parseDuration("1:30:30")!!, 0.0)
        assertEquals(180.0, DailyTime.parseDuration("a few minutes")!!, 0.0)
        assertNull(DailyTime.parseDuration("15:30"))
        assertNull(DailyTime.parseDuration("tomorrow"))
        assertEquals("5 min", DailyTime.fmtDur(300.0)); assertEquals("1 min 30 s", DailyTime.fmtDur(90.0)); assertEquals("2 h 5 min", DailyTime.fmtDur(7500.0))
    }

    @Test
    fun whenParsing() {
        fun hm(w: String) = DailyTime.parseWhen(w, NOW).let { "%s %02d:%02d".format(it.toLocalDate(), it.hour, it.minute) }
        assertEquals("2026-10-26 15:42", hm("in 2 minutes"))
        assertEquals("2026-10-26 17:30", hm("17:30"))
        assertEquals("2026-10-27 15:30", hm("15:30"))           // past today -> tomorrow
        assertEquals("2026-10-26 20:00", hm("tonight at 8"))
        assertEquals("2026-10-27 09:00", hm("tomorrow 9am"))
        assertEquals("2026-10-27 09:00", hm("tomorrow"))
        assertEquals("2026-10-30 18:00", hm("friday 18:00"))
        assertEquals("2026-11-02 09:00", hm("monday"))          // same weekday -> next week
        assertEquals("2026-10-26 20:00", hm("8"))               // bare 8 at 15:40 -> 20:00
        assertEquals("2026-10-26 16:00", hm("4pm"))
        assertEquals("2026-10-27 12:00", hm("tomorrow at noon"))
        assertEquals("2026-12-24 18:00", hm("2026-12-24 18:00"))
        try { DailyTime.parseWhen("whenever", NOW); fail() } catch (e: IllegalArgumentException) { assertTrue(e.message!!.contains("could not understand")) }
        assertEquals("3:42 pm", DailyTime.sayTime(NOW.withMinute(42)))
        assertEquals("noon", DailyTime.sayTime(NOW.withHour(12).withMinute(0)))
        assertEquals("9 am", DailyTime.sayTime(NOW.withHour(9).withMinute(0)))
    }

    @Test
    fun timeZones() {
        assertEquals("Asia/Singapore", DailyTime.tzFor("Singapore")!!.id)
        assertEquals("America/Los_Angeles", DailyTime.tzFor("PST")!!.id)
        assertEquals("Europe/Dublin", DailyTime.tzFor("ie")!!.id)
        assertEquals("+08:00", DailyTime.tzFor("UTC+8")!!.id)
        assertEquals("Europe/Lisbon", DailyTime.tzFor("Lisbon")!!.id)  // from the zone database
        assertNull(DailyTime.tzFor("Atlantis"))
        assertEquals("Asia/Tokyo", DailyTime.userTz("", "Tokyo", "us").id)
        assertEquals("Europe/Paris", DailyTime.userTz("Europe/Paris", "Tokyo", "").id)
    }
}

class CalcTest {
    private fun r(e: String) = Calc.calc(e).result

    @Test
    fun arithmeticExact() {
        assertEquals("0.3", r("0.1 + 0.2"))
        assertEquals("1,234,567", r("1234567"))
        assertEquals("7", r("1 + 2 * 3"))
        assertEquals("9", r("(1 + 2) * 3"))
        assertEquals("1,024", r("2^10"))
        assertEquals("0.5", r("2**-1"))
        assertEquals("3.3333333333", r("10/3"))
        assertEquals("3", r("10 // 3")); assertEquals("1", r("mod(10, 3)"))
        try { Calc.calc("10 % 3"); fail() } catch (e: IllegalArgumentException) { /* "%" is percent, like sim/daily.py */ }
        assertEquals("14", r("2(3+4)"))
        assertEquals("-8", r("-2^3"))
        assertEquals("1,234.5", r("1,234.50"))
    }

    @Test
    fun percentagesAndWords() {
        assertEquals("99.36", r("86.40 + 15%"))
        assertEquals("12.96", r("15% of 86.40"))
        assertEquals("85", r("100 - 15%"))
        assertEquals("12", r("3 times 4"))
        assertEquals("25", r("5 squared"))
        assertEquals("12", r("3 x 4"))
        assertEquals("4", r("square root of 16"))
        assertEquals("4", r("sqrt(16)"))
        assertEquals("3", r("max(1, 3, 2)"))
        assertEquals("2", r("round(2.5)"))  // banker's rounding like Python
        assertEquals("3.14", r("round(pi, 2)"))
        assertEquals("2", r("log(100)"))
    }

    @Test
    fun rejectsUnsafeOrHuge() {
        for (bad in listOf("__import__('os')", "open('x')", "1/0", "2**5000", "10**31", "sqrt(-1)", "foo(2)", "a" + "1".repeat(300), "(".repeat(50) + "1" + ")".repeat(50))) {
            try { Calc.calc(bad); fail("should reject $bad") } catch (e: IllegalArgumentException) { /* ok */ }
        }
    }
}

class ConvertTest {
    private fun c(v: String, a: String, b: String) = Convert.convert(v, a, b, NOW) { Convert.MOCK_RATES }

    @Test
    fun units() {
        assertEquals("3.107 miles", c("5", "km", "miles")["result"])
        assertEquals("2.205 lb", c("1", "kg", "lb")["result"])
        assertEquals("236.6 ml", c("1", "cup", "ml")["result"])
        assertEquals("212°F", c("100", "C", "F")["result"])
        assertEquals("-40°C", c("-40", "fahrenheit", "celsius")["result"])
        assertEquals("7.84 L/100 km", c("30", "mpg", "l/100km")["result"])
        try { c("5", "km", "kg"); fail() } catch (e: IllegalArgumentException) { assertTrue(e.message!!.contains("cannot convert")) }
        try { c("5", "blargs", "km"); fail() } catch (e: IllegalArgumentException) { assertTrue(e.message!!.contains("unknown unit")) }
    }

    @Test
    fun currencyAndZones() {
        val cur = c("100", "usd", "sgd")
        assertEquals("currency", cur["kind"]); assertEquals("130.00 SGD", cur["result"]); assertEquals("1 USD = 1.3 SGD", cur["rate"])
        assertEquals("15,000 JPY", c("100", "dollars", "yen")["result"])
        val tz = c("15:00", "Singapore", "London")
        assertEquals("time_zone", tz["kind"]); assertEquals("07:00", tz["result"]); assertEquals("-8", tz["difference_h"])
        assertEquals("19:00", c("18:00", "here", "Tokyo")["result"])
        assertEquals("16:40", c("now", "here", "Tokyo")["result"])
        val next = c("23:30", "Singapore", "Tokyo")
        assertEquals("00:30 (next day)", next["result"])
    }
}

private class FakeServices : DailyServices {
    override fun weather(place: String, tomorrow: Boolean) = linkedMapOf<String, Any?>("place" to place, "summary" to "$place: 29°C, showers.", "source" to "wttr.in (fake)")
    override fun headlines(country: String, n: Int) = listOf("Park opens" to "Example News", "Markets steady" to "Wire", "Team wins" to "Sport").take(n)
    override fun geocode(query: String, city: String, country: String) = when (query.lowercase()) {
        "marina bay sands" -> Triple(1.2837, 103.8607, "Marina Bay Sands, Singapore")
        "changi airport" -> Triple(1.3644, 103.9915, "Changi Airport, Singapore")
        else -> throw IllegalArgumentException("could not find \"$query\"")
    }
    override fun route(a: Triple<Double, Double, String>, b: Triple<Double, Double, String>) = 20.3 to 19.6
    override fun rates() = Convert.MOCK_RATES
}

class DailyToolsTest {
    private var saved: String? = null
    private var clock = 1_800_000_000_000L
    private val store = DailyStore({ saved }, { saved = it }, { clock })
    private val tools = DailyTools(store, FakeServices())
    private fun ctx() = DailyCtx(NOW, clock, "Singapore", "sg", memories = listOf("today: finish the report"))
    private val json = Json { ignoreUnknownKeys = true }

    private fun run(name: String, vararg kv: Pair<String, Any>): Pair<JsonObject, Boolean> {
        val inp = buildJsonObject { kv.forEach { (k, v) -> when (v) { is String -> put(k, v); is Int -> put(k, v); is Boolean -> put(k, v) } } }
        val o = tools.run(name, inp, ctx(), "UNTRUSTED")
        val body = if (o.text.startsWith("UNTRUSTED")) o.text.substringAfter('\n') else o.text
        return json.parseToJsonElement(body).jsonObject to o.isError
    }

    private fun JsonObject.str(k: String) = (this[k] as? JsonPrimitive)?.content

    @Test
    fun reminderLifecycleAndDelivery() {
        val (r, err) = run("set_reminder", "text" to "drink water", "when" to "in 2 minutes")
        assertFalse(err)
        assertEquals("15:42", r.str("at")); assertEquals("3:42 pm", r.str("say_at")); assertEquals("2 min", r.str("in"))
        assertTrue(r.str("summary")!!.startsWith("Reminder set for 3:42 pm"))
        assertTrue(r.str("id")!!.startsWith("r"))
        val (t, _) = run("set_timer", "seconds" to 300, "label" to "pasta")
        assertTrue(t.str("id")!!.startsWith("t")); assertEquals("5 min timer started for pasta, done at 3:45 pm.", t.str("summary"))
        val (l, _) = run("list_reminders")
        assertEquals("2", l.str("count"))
        assertTrue(tools.activeReminderLine(ctx())!!.startsWith("active_reminders: 15:42 drink water (r"))
        // past / bad input
        assertTrue(run("set_reminder", "text" to "x", "when" to "in 1 second").second)
        assertTrue(run("set_reminder", "when" to "in 5 minutes").second)
        assertTrue(run("set_timer", "seconds" to 0).second)
        // fire + speak without a model call
        clock += 121_000
        val fired = store.fireDue()
        assertEquals(listOf("drink water"), fired.map { it.text })
        assertEquals("Reminder: drink water." to "Reminder: drink water", DailyTools.reminderSpeech(fired[0], clock))
        assertTrue(store.markDelivered(fired[0].id) != null); assertNull(store.markDelivered(fired[0].id))   // delivered once
        // timer speech + late prefix
        val timer = store.get(t.str("id")!!)!!
        assertEquals("Your 5-minute pasta timer is done." to "Timer done: pasta", DailyTools.reminderSpeech(timer.copy(firedAt = timer.due), timer.due))
        assertTrue(DailyTools.reminderSpeech(timer, timer.due + 20 * 60_000).first.startsWith("Missed earlier: your 5-minute"))
        assertEquals("Time to stretch.", DailyTools.reminderSpeech(Reminder("r1", text = "to stretch", due = 0), 0).first)
        // cancel
        val (c, _) = run("cancel_reminder", "text" to "timer")
        assertEquals("Cancelled: pasta.", c.str("summary"))
        assertTrue(run("cancel_reminder", "text" to "nothing like this").second)
        assertTrue("persisted to the vault", saved!!.contains("drink water"))
    }

    @Test
    fun listsAndHabits() {
        val (a, _) = run("add_note", "text" to "milk, eggs and bread", "list" to "groceries")
        assertEquals("shopping", a.str("list")); assertEquals(3, a["added"]!!.jsonArray.size)
        assertEquals("Added milk, eggs and bread to the shopping list. 3 items now.", a.str("summary"))
        val (d, _) = run("add_note", "text" to "Milk", "list" to "shopping list")
        assertEquals("Already on it: Milk. 3 items now.", d.str("summary"))
        assertEquals(1, run("add_note", "text" to "mac and cheese", "list" to "shopping").first["added"]!!.jsonArray.size)
        val (g, _) = run("get_notes", "list" to "shopping")
        assertEquals("4", g.str("count"))
        val (rm, _) = run("remove_note", "text" to "egg", "list" to "shopping")
        assertEquals("Removed eggs. 3 left.", rm.str("summary"))
        assertEquals("todo", DailyTools.listName("my to-do list")); assertEquals("notes", DailyTools.listName(""))
        // habits: no guilt, streaks
        val (h1, _) = run("track_habit", "name" to "walk", "done" to true)
        assertEquals("Walk logged for today. First one counts.", h1.str("summary")); assertEquals("1", h1.str("streak_days"))
        store.habit("walk", NOW.toLocalDate().minusDays(1).toString(), true)
        val (h2, _) = run("track_habit", "name" to "walk")
        assertEquals("2", h2.str("streak_days")); assertEquals("true", h2.str("done_today"))
        val (all, _) = run("track_habit", "name" to "all")
        assertTrue(all.str("summary")!!.startsWith("walk: 2-day streak"))
    }

    @Test
    fun calcConvertWeatherBriefingDirections() {
        assertEquals("= 99.36", run("calc", "expr" to "86.40 + 15%").first.str("summary"))
        val (e, err) = run("calc", "expr" to "import os")
        assertTrue(err); assertTrue(e.str("error")!!.isNotEmpty())
        assertEquals("130.00 SGD", run("convert", "value" to "100", "from" to "USD", "to" to "SGD").first.str("result"))
        // web-derived results carry the untrusted note
        val w = tools.run("get_weather", JsonObject(emptyMap()), ctx(), "UNTRUSTED")
        assertTrue(w.text.startsWith("UNTRUSTED\n")); assertTrue(w.text.contains("Singapore: 29"))
        assertTrue(tools.run("get_weather", JsonObject(emptyMap()), ctx().copy(city = ""), "U").isError)
        val (b, _) = run("daily_briefing")
        assertEquals("Today's one thing: finish the report.", b.str("close_with"))
        assertEquals(3, b["headlines"]!!.jsonArray.size)
        val (dir, _) = run("get_directions", "destination" to "Changi Airport", "origin" to "Marina Bay Sands")
        assertTrue(dir.str("summary")!!.startsWith("Marina Bay Sands to Changi Airport: 20.3 km by road, about 20 min by car"))
        assertEquals("false", dir.str("walk_practical"))
        assertTrue(dir.str("next")!!.contains("web_search"))
        assertTrue(run("get_directions", "destination" to "Changi Airport").second)   // no origin known
        assertTrue(tools.run("calc", buildJsonObject { put("_invalid_json", "{") }, ctx(), "").text.startsWith("Error: INVALID_JSON"))
        assertTrue(run("rm_rf").second)
    }

    @Test
    fun networkParsers() {
        val net = DailyNet()
        val wttr = """{"current_condition":[{"temp_C":"29","FeelsLikeC":"33","weatherDesc":[{"value":"Light rain shower"}]}],
            "nearest_area":[{"areaName":[{"value":"Singapore"}]}],
            "weather":[{"maxtempC":"31","mintempC":"26","hourly":[{"time":"900","chanceofrain":"40","weatherDesc":[{"value":"Patchy rain"}]},
            {"time":"1200","chanceofrain":"70","weatherDesc":[{"value":"Patchy rain"}]}]},{"maxtempC":"32","mintempC":"25","hourly":[]}]}"""
        val w = net.parseWttr(wttr, "Singapore", false)
        assertEquals("Singapore now: 29°C, light rain shower (feels 33°C); today 26°C to 31°C, 70% chance of rain.", w["summary"])
        assertEquals("Patchy rain", w["conditions"])
        val rss = "<rss><channel><item><title>Big news today - Example Times</title><source url=\"x\">Example Times</source></item>" +
            "<item><title><![CDATA[Second &amp; more]]></title></item></channel></rss>"
        assertEquals(listOf("Big news today" to "Example Times", "Second & more" to "BBC"), net.parseRss(rss, 3, bbc = true))
        assertEquals(Triple(1.2837, 103.8607, "Marina Bay Sands, Bayfront Avenue, Singapore"),
            net.parseNominatim("""[{"lat":"1.2837","lon":"103.8607","display_name":"Marina Bay Sands, Bayfront Avenue, Singapore, 018956"}]"""))
        assertEquals(Triple(1.36, 103.99, "Changi Airport, Singapore"),
            net.parsePhoton("""{"features":[{"geometry":{"coordinates":[103.99,1.36]},"properties":{"name":"Changi Airport","country":"Singapore"}}]}"""))
        val r = net.parseRates("""{"result":"success","time_last_update_utc":"Mon, 26 Oct 2026","rates":{"USD":1,"SGD":1.29}}""", "open.er-api.com")!!
        assertEquals(1.29, r.rates["SGD"]!!, 1e-9); assertEquals("open.er-api.com", r.source)
    }

    @Test
    fun visualQuestionDetection() {
        for (q in listOf("What am I looking at?", "what's this", "How much is this?", "what plant is this", "GESTURE what_is_this", "read this"))
            assertTrue(q, CoachEngine.isVisualQuestion(q))
        for (q in listOf("what's the weather", "remind me to call mum", "how are you")) assertFalse(q, CoachEngine.isVisualQuestion(q))
    }
}

/** The shared contract file ships into the APK and is sent byte-stable after web_search / fetch_page. */
class DailyContractTest {
    private fun shared(name: String): String? = listOf("../../shared/prompts/$name", "../shared/prompts/$name").map { File(it) }.firstOrNull { it.exists() }?.readText()

    @Test
    fun toolsFromSharedFileAreStableAndOrdered() {
        val text = requireNotNull(shared("daily_tools.json")) { "shared/prompts/daily_tools.json not found from ${File(".").absolutePath}" }
        val assets = PromptAssets(AssetReader { p -> if (p == "daily_tools.json") text else null })
        val (defs, addendum) = assets.dailyTools
        assertEquals(DailyTools.NAMES, defs.map { it.jsonObject["name"]!!.jsonPrimitive.content })
        assertTrue(addendum.startsWith("DAILY ASSISTANT"))
        val brain = AnthropicCoachBrain({ AnthropicCoachBrain.Config("https://x", "k") }, tools = null,
            daily = AnthropicCoachBrain.DailyToolset(defs, addendum) { _, _ -> DailyTools.Output("{}", false) })
        val cfg = AnthropicCoachBrain.Config("https://x", "k")
        val msgs = listOf(buildJsonObject { put("role", "user"); put("content", "hi") })
        val b1 = brain.buildBody("SYS", msgs, cfg, false, useTools = true, forceAnswer = false, turnContext = "TURN CONTEXT a")
        val b2 = brain.buildBody("SYS", msgs, cfg, false, useTools = true, forceAnswer = false, turnContext = "TURN CONTEXT b")
        val j1 = Json.parseToJsonElement(b1).jsonObject; val j2 = Json.parseToJsonElement(b2).jsonObject
        val names = j1["tools"]!!.jsonArray.map { it.jsonObject["name"]!!.jsonPrimitive.content }
        assertEquals(listOf("web_search", "fetch_page") + DailyTools.NAMES, names)
        assertEquals("tools prefix byte-identical across turns", j1["tools"].toString(), j2["tools"].toString())
        val sys1 = j1["system"]!!.jsonArray
        assertEquals("cached block identical across turns", sys1[0].toString(), j2["system"]!!.jsonArray[0].toString())
        assertTrue(sys1[0].jsonObject.containsKey("cache_control"))
        assertTrue(sys1[0].jsonObject["text"]!!.jsonPrimitive.content.endsWith(addendum))
        assertEquals("TURN CONTEXT a", sys1[1].jsonObject["text"]!!.jsonPrimitive.content)
    }
}
