package com.serobro.coach.daily

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import java.time.LocalDate
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Network lookups for get_weather / daily_briefing / get_directions / currency (real: [DailyNet]; tests: fakes). */
interface DailyServices {
    fun weather(place: String, tomorrow: Boolean): Map<String, Any?>
    fun headlines(country: String, n: Int): List<Pair<String, String>>
    fun geocode(query: String, city: String, country: String): Triple<Double, Double, String>
    /** Road (km, minutes) without traffic, or null. */
    fun route(a: Triple<Double, Double, String>, b: Triple<Double, Double, String>): Pair<Double, Double>?
    fun rates(): Convert.Rates
}

/** Per-turn context: the user's local now/zone, city/country, coarse place, memories (for today's intention). */
data class DailyCtx(
    val now: ZonedDateTime,
    val realMs: Long,
    val city: String = "",
    val country: String = "",
    val place: String = "",
    val memories: List<String> = emptyList(),
)

/**
 * The 13 daily assistant tools (shared/prompts/daily_tools.json, contract in shared/README.md, reference sim/daily.py):
 * set_reminder, set_timer, list_reminders, cancel_reminder, add_note, get_notes, remove_note, track_habit, calc, convert,
 * get_weather, daily_briefing, get_directions. Inputs are validated here (eager input streaming = the API does not
 * validate them); errors -> is_error tool_result with {"error": "..."}; every result is compact JSON with a "summary".
 * Results of the three web tools carry the UNTRUSTED WEB DATA note.
 */
class DailyTools(private val store: DailyStore, private val services: DailyServices) {
    data class Output(val text: String, val isError: Boolean)

    fun run(name: String, input: JsonObject, ctx: DailyCtx, untrustedNote: String): Output {
        if (input.containsKey("_invalid_json")) return Output("Error: INVALID_JSON tool input, please call the tool again with valid arguments", true)
        return try {
            val res = exec(name, input, ctx)
            val txt = toJson(res)
            Output(if (name in UNTRUSTED && untrustedNote.isNotEmpty()) untrustedNote + "\n" + txt else txt, false)
        } catch (e: IllegalArgumentException) {
            Output(toJson(mapOf("error" to (e.message ?: "bad input").take(300))), true)
        } catch (e: Exception) {
            Output(toJson(mapOf("error" to ("tool failed: " + (e.message ?: e.javaClass.simpleName)).take(200))), true)
        }
    }

    private fun JsonObject.s(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull

    // ------------------------------------------------------------------------------------------------- presentation
    fun dueLocal(r: Reminder, ctx: DailyCtx): ZonedDateTime = ctx.now.plusNanos((r.due - ctx.realMs) * 1_000_000)

    fun view(r: Reminder, ctx: DailyCtx): LinkedHashMap<String, Any?> {
        val loc = dueLocal(r, ctx)
        val v = linkedMapOf<String, Any?>("id" to r.id, "kind" to r.kind, "text" to r.text, "at" to HHMM.format(loc),
            "say_at" to DailyTime.sayTime(loc), "in" to DailyTime.fmtDur((r.due - ctx.realMs) / 1000.0))
        if (loc.toLocalDate() != ctx.now.toLocalDate()) v["day"] = DateTimeFormatter.ofPattern("EEE dd MMM", Locale.ENGLISH).format(loc)
        if (r.label.isNotEmpty()) v["label"] = r.label
        return v
    }

    private fun exec(name: String, inp: JsonObject, ctx: DailyCtx): Map<String, Any?> = when (name) {
        "set_reminder" -> {
            val text = DailyTime.clean(inp.s("text"), 120).trim(' ', '.')
            if (text.isEmpty()) throw IllegalArgumentException("text is required (what to remind about)")
            val target = DailyTime.parseWhen(inp.s("when"), ctx.now)
            val deltaMs = java.time.Duration.between(ctx.now, target).toMillis()
            if (deltaMs < 5000) throw IllegalArgumentException("that time is in the past (now is ${HHMM.format(ctx.now)})")
            if (deltaMs > 366L * 86400_000) throw IllegalArgumentException("too far ahead (max one year)")
            val r = store.addReminder(text, ctx.realMs + deltaMs)
            val v = view(r, ctx)
            v["summary"] = "Reminder set for ${v["say_at"]}${v["day"]?.let { " $it" } ?: ""} (in ${v["in"]}): $text."
            v
        }
        "set_timer" -> {
            val raw = inp["seconds"]
            val secs = runCatching { Math.round(Convert.num((raw as? JsonPrimitive)?.contentOrNull)).toInt() }.getOrNull()
                ?: DailyTime.parseDuration((raw as? JsonPrimitive)?.contentOrNull)?.toInt()
                ?: throw IllegalArgumentException("seconds must be a number of seconds (e.g. 300)")
            if (secs !in 1..86400) throw IllegalArgumentException("timer must be 1 second to 24 hours")
            val label = DailyTime.clean(inp.s("label"), 40).trim(' ', '.')
            val r = store.addReminder(label.ifEmpty { "Timer" }, ctx.realMs + secs * 1000L, kind = "timer", label = label, seconds = secs)
            val v = view(r, ctx)
            v["summary"] = "${DailyTime.fmtDur(secs.toDouble())} timer started${if (label.isNotEmpty()) " for $label" else ""}, done at ${v["say_at"]}."
            v
        }
        "list_reminders" -> {
            val act = store.active().map { view(it, ctx) }
            linkedMapOf("count" to act.size, "reminders" to act.take(10), "summary" to
                if (act.isEmpty()) "No reminders or timers set." else "${act.size} set: " + act.take(5).joinToString("; ") {
                    "${it["at"]} ${it["text"]}" + (it["day"]?.let { d -> " ($d)" } ?: "")
                } + ".")
        }
        "cancel_reminder" -> {
            val rid = DailyTime.clean(inp.s("id"), 20)
            val text = DailyTime.clean(inp.s("text"), 120).lowercase()
            val act = store.active()
            var hits = when {
                text == "all" || text == "everything" -> act
                rid.isNotEmpty() -> act.filter { it.id == rid }
                text.isNotEmpty() -> act.filter { text in it.text.lowercase() || it.text.lowercase() in text || it.label.lowercase() == text }
                    .let { if (it.size > 1 && "timer" !in text) it.take(1) else it }
                else -> {
                    if (act.size > 1) throw IllegalArgumentException("several are set; pass id or text: " + act.take(6).joinToString("; ") { "${it.id}=${it.text}" })
                    act
                }
            }
            if (text == "timer") hits = act.filter { it.kind == "timer" }.ifEmpty { hits }
            if (hits.isEmpty()) throw IllegalArgumentException("no matching active reminder or timer")
            hits.forEach { store.cancel(it.id) }
            linkedMapOf("cancelled" to hits.map { it.text }, "summary" to "Cancelled: ${sayList(hits.map { it.text })}.")
        }
        "add_note" -> {
            val ln = listName(inp.s("list") ?: "notes")
            val items = (if (ln != "notes") splitItems(inp.s("text")) else listOf(DailyTime.clean(inp.s("text"), 300))).filter { it.isNotEmpty() }
            if (items.isEmpty()) throw IllegalArgumentException("text is required")
            val (added, dup) = store.addItems(ln, items)
            val total = store.items(ln).size
            var s = if (added.isNotEmpty()) "Added ${sayList(added)} to ${if (ln == "notes") ln else "the $ln list"}." else ""
            if (dup.isNotEmpty()) s += (if (s.isNotEmpty()) " " else "") + "Already on it: ${sayList(dup)}."
            linkedMapOf("list" to ln, "added" to added, "already_there" to dup, "count" to total,
                "summary" to "$s $total item${if (total == 1) "" else "s"} now.")
        }
        "get_notes" -> {
            val ln = listName(inp.s("list") ?: "notes")
            val items = store.items(ln).map { it.text }
            val others = store.data.lists.filter { it.value.isNotEmpty() && it.key != ln }.keys.sorted()
            linkedMapOf("list" to ln, "count" to items.size, "items" to items.take(30), "other_lists" to others, "summary" to
                if (items.isEmpty()) "The $ln list is empty." else "${ln.replaceFirstChar { it.uppercase() }} list (${items.size}): ${sayList(items, 8)}.")
        }
        "remove_note" -> {
            val ln = listName(inp.s("list") ?: "notes")
            val items = splitItems(inp.s("text"))
            if (items.isEmpty()) throw IllegalArgumentException("text is required (item to remove, or \"all\")")
            val (gone, missing) = store.removeItems(ln, items)
            val left = store.items(ln).size
            var s = if (gone.isNotEmpty()) "Removed ${sayList(gone)}." else ""
            if (missing.isNotEmpty()) s += (if (s.isNotEmpty()) " " else "") + "Not on the $ln list: ${sayList(missing)}."
            linkedMapOf("list" to ln, "removed" to gone, "not_found" to missing, "left" to left, "summary" to "$s $left left.")
        }
        "track_habit" -> {
            val hk = habitKey(inp.s("name"))
            val today = ctx.now.toLocalDate()
            if (hk in setOf("all", "habits", "my habits", "")) {
                val hs = habitsSummary(today)
                if (hk.isEmpty() && hs.isEmpty()) throw IllegalArgumentException("name is required")
                linkedMapOf("habits" to hs, "summary" to if (hs.isEmpty()) "No habits tracked yet." else hs.take(6).joinToString("; ") {
                    "${it["name"]}: ${it["streak_days"]}-day streak, ${it["last_7_days"]} of last 7 days"
                } + ".")
            } else {
                val dEl = inp["done"] as? JsonPrimitive
                val done: Boolean? = dEl?.booleanOrNull ?: dEl?.contentOrNull?.lowercase()?.let { mapOf("true" to true, "yes" to true, "done" to true, "false" to false, "no" to false)[it] }
                val h = store.habit(hk, today.toString(), done)
                val st = habitStats(h, today)
                val streak = st["streak_days"] as Int
                val s = when (done) {
                    true -> "${hk.replaceFirstChar { it.uppercase() }} logged for today. " + if (streak > 1) "$streak-day streak." else "First one counts."
                    false -> "Unmarked $hk for today."
                    null -> "${hk.replaceFirstChar { it.uppercase() }}: ${if (st["done_today"] == true) "done" else "not yet"} today, ${st["last_7_days"]} of the last 7 days."
                }
                linkedMapOf<String, Any?>("habit" to hk, "summary" to s).apply { putAll(st) }
            }
        }
        "calc" -> {
            val r = Calc.calc(inp.s("expr"))
            linkedMapOf("expr" to r.expr, "result" to r.result, "summary" to "= ${r.result}")
        }
        "convert" -> Convert.convert(inp["value"]?.let { (it as? JsonPrimitive)?.contentOrNull }, inp.s("from"), inp.s("to"), ctx.now) { services.rates() }
        "get_weather" -> {
            val place = placeOk(inp.s("place")?.takeIf { it.isNotBlank() } ?: ctx.city)
            if (place.isEmpty()) throw IllegalArgumentException("no place: ask the user which city (or set it in the profile)")
            services.weather(place, inp.s("day")?.lowercase()?.startsWith("tom") == true)
        }
        "daily_briefing" -> briefing(ctx)
        "get_directions" -> directions(inp, ctx)
        else -> throw IllegalArgumentException("unknown tool $name")
    }

    private fun briefing(ctx: DailyCtx): Map<String, Any?> {
        val out = linkedMapOf<String, Any?>("date" to DateTimeFormatter.ofPattern("EEEE dd MMMM", Locale.ENGLISH).format(ctx.now),
            "local_time" to HHMM.format(ctx.now), "city" to ctx.city.ifEmpty { null })
        out["weather"] = if (ctx.city.isEmpty()) "unknown (no city in the profile: ask the user for their city)" else
            runCatching { services.weather(placeOk(ctx.city), false)["summary"] }.getOrElse { "unavailable (${it.message})" }
        out["headlines"] = runCatching { services.headlines(ctx.country, 3).map { (t, s) -> t + if (s.isNotEmpty()) " ($s)" else "" } }.getOrDefault(emptyList())
        val end = ctx.now.withHour(23).withMinute(59).withSecond(59)
        out["reminders_today"] = store.active().filter { !dueLocal(it, ctx).isAfter(end) }.take(5).map { view(it, ctx).let { v -> "${v["at"]} ${v["text"]}" } }
        out["habit_streaks"] = habitsSummary(ctx.now.toLocalDate()).filter { (it["streak_days"] as Int) >= 2 }.take(3).map { "${it["name"]} ${it["streak_days"]} days" }
        val intention = ctx.memories.firstOrNull { Regex("(?i)^today:").containsMatchIn(it) }?.substringAfter(':')?.trim()?.take(120)
        out["intention"] = intention
        store.items("shopping").takeIf { it.isNotEmpty() }?.let { out["shopping_items"] = it.size }
        out["close_with"] = if (intention != null) "Today's one thing: $intention." else "What's your one thing today?"
        out["summary"] = "Briefing data ready."
        return out
    }

    private fun directions(inp: JsonObject, ctx: DailyCtx): Map<String, Any?> {
        val mode = (inp.s("mode") ?: "any").lowercase().let { if (it in setOf("walk", "drive", "transit", "any")) it else "any" }
        val dest = placeOk(inp.s("destination"))
        if (dest.isEmpty()) throw IllegalArgumentException("need a destination")
        val org = placeOk(inp.s("origin")?.takeIf { it.isNotBlank() } ?: ctx.place)
        if (org.isEmpty()) throw IllegalArgumentException("need the starting point: ask the user where they are starting from")
        val a = services.geocode(org, ctx.city, ctx.country)
        val b = services.geocode(dest, ctx.city, ctx.country)
        val line = haversineKm(a.first, a.second, b.first, b.second)
        val route = runCatching { services.route(a, b) }.getOrNull()
        val roadKm = route?.first?.let { Math.round(it * 10) / 10.0 }
        val driveMin = route?.second?.let { Math.round(it).toInt() }
        val walkKm = roadKm ?: (line * 1.3)
        val walkMin = Math.round(walkKm / 4.8 * 60).toInt()
        val out = linkedMapOf<String, Any?>("from" to a.third, "to" to b.third, "straight_line_km" to Math.round(line * 10) / 10.0,
            "road_km" to roadKm, "drive_min_no_traffic" to driveMin, "walk_min" to walkMin, "walk_practical" to (walkMin <= 45),
            "note" to "Estimates only (OpenStreetMap). No live traffic, transit times or turn-by-turn.", "source" to "openstreetmap.org / project-osrm.org")
        val bits = arrayListOf(if (roadKm != null) "${DailyTime.fmtNum(roadKm, 3)} km by road" else "${DailyTime.fmtNum(line, 3)} km as the crow flies")
        if (driveMin != null && driveMin > 0) bits += "about ${DailyTime.fmtDur(driveMin * 60.0)} by car without traffic"
        bits += "about ${DailyTime.fmtDur(walkMin * 60.0)} on foot" + if (walkMin <= 45) "" else " (too far to walk)"
        out["summary"] = "${a.third.substringBefore(',')} to ${b.third.substringBefore(',')}: ${bits.joinToString(", ")}."
        if ((mode == "transit" || mode == "any") && line > 1.5) out["next"] = "For public transport, web_search the best MRT/bus/train option between the two places."
        return out
    }

    // ------------------------------------------------------------------------------------------------- habits
    fun habitStats(h: Habit, today: LocalDate): LinkedHashMap<String, Any?> {
        val days = h.days.toSet()
        var d = if (today.toString() in days) today else today.minusDays(1)
        var streak = 0
        while (d.toString() in days) { streak++; d = d.minusDays(1) }
        val week = (0 until 7).count { today.minusDays(it.toLong()).toString() in days }
        var best = 0; var run = 0; var prev: LocalDate? = null
        for (s in days.sorted()) {
            val cur = runCatching { LocalDate.parse(s) }.getOrNull() ?: continue
            run = if (prev != null && cur.toEpochDay() - prev.toEpochDay() == 1L) run + 1 else 1
            best = maxOf(best, run); prev = cur
        }
        return linkedMapOf("done_today" to (today.toString() in days), "streak_days" to streak, "last_7_days" to week,
            "total_days" to days.size, "best_streak" to best)
    }

    fun habitsSummary(today: LocalDate): List<Map<String, Any?>> =
        store.data.habits.toSortedMap().mapNotNull { (n, h) ->
            val st = habitStats(h, today)
            if ((st["total_days"] as Int) > 0) linkedMapOf<String, Any?>("name" to n).apply { putAll(st) } else null
        }

    /** Readable line of active reminders for the TURN CONTEXT ("15:42 drink water (r1a2b3c, in 2 min); ..."). */
    fun activeReminderLine(ctx: DailyCtx): String? {
        val act = store.active().take(5).map { view(it, ctx) }
        if (act.isEmpty()) return null
        return "active_reminders: " + act.joinToString("; ") { "${it["at"]} ${it["text"]} (${it["id"]}, in ${it["in"]})" }
    }

    companion object {
        val NAMES = listOf("set_reminder", "set_timer", "list_reminders", "cancel_reminder", "add_note", "get_notes", "remove_note",
            "track_habit", "calc", "convert", "get_weather", "daily_briefing", "get_directions")
        val UNTRUSTED = setOf("get_weather", "daily_briefing", "get_directions")
        private val HHMM = DateTimeFormatter.ofPattern("HH:mm")
        const val LATE_MS = 15 * 60_000L

        fun statusLine(name: String, input: JsonObject): String? {
            val l = { listName((input["list"] as? JsonPrimitive)?.contentOrNull ?: "notes") }
            return when (name) {
                "set_reminder" -> "setting a reminder"; "set_timer" -> "starting a timer"; "list_reminders" -> "checking reminders"
                "cancel_reminder" -> "cancelling a reminder"; "add_note" -> "adding to ${l()}"; "get_notes" -> "reading ${l()}"
                "remove_note" -> "updating ${l()}"; "track_habit" -> "logging a habit"; "calc" -> "calculating"; "convert" -> "converting"
                "get_weather" -> "checking the weather"; "daily_briefing" -> "preparing your briefing"; "get_directions" -> "getting directions"
                else -> null
            }
        }

        private val LIST_ALIASES = mapOf("shopping" to "shopping", "shopping list" to "shopping", "grocery" to "shopping", "groceries" to "shopping",
            "grocery list" to "shopping", "todo" to "todo", "to do" to "todo", "to-do" to "todo", "todos" to "todo", "tasks" to "todo",
            "task" to "todo", "to-dos" to "todo", "notes" to "notes", "note" to "notes", "general" to "notes")

        fun listName(v: String?): String {
            var n = DailyTime.clean(v, 40).lowercase().trim(' ', '.')
            n = n.replace(Regex("^(my|the)\\s+"), "")
            if (n !in LIST_ALIASES) n = n.replace(Regex("\\s+list$"), "")
            n = LIST_ALIASES[n] ?: n
            n = n.replace(Regex("[^a-z0-9 _-]"), "").trim().take(30)
            return n.ifEmpty { "notes" }
        }

        fun splitItems(text: String?): List<String> {
            var parts = (text ?: "").split(Regex("[;\\n]|,\\s*(?:and\\s+)?")).map { it.trim(' ', '.', ';', ',') }
            if (parts.size > 1) {
                Regex("(.+?)\\s+and\\s+(.+)").matchEntire(parts.last())?.let { m ->
                    if (m.groupValues[1].split(' ').size <= 3 && m.groupValues[2].split(' ').size <= 3) parts = parts.dropLast(1) + m.groupValues[1] + m.groupValues[2]
                }
            }
            return parts.filter { it.trim(' ', '.', ';', ',').isNotEmpty() }.map { DailyTime.clean(it, 120) }.take(20)
        }

        fun sayList(items: List<String>, n: Int = 6): String = when {
            items.isEmpty() -> ""
            items.size == 1 -> items[0]
            items.size <= n -> items.dropLast(1).joinToString(", ") + " and " + items.last()
            else -> items.take(n).joinToString(", ") + " and ${items.size - n} more"
        }

        fun habitKey(n: String?): String {
            var k = DailyTime.clean(n, 40).lowercase().trim(' ', '.')
            k = k.replace(Regex("^(my|the)\\s+"), "")
            return k.replace(Regex("[^\\w '-]"), "").trim().take(40)
        }

        fun placeOk(p: String?): String {
            val c = DailyTime.clean(p, 60)
            if (c.isNotEmpty() && !Regex("[\\p{L}\\p{N}\\s,.'()_-]+").matches(c)) throw IllegalArgumentException("bad place name")
            return c
        }

        fun haversineKm(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
            val r = 6371.0
            val p1 = Math.toRadians(lat1); val p2 = Math.toRadians(lat2)
            val dp = p2 - p1; val dl = Math.toRadians(lon2 - lon1)
            val h = Math.sin(dp / 2).let { it * it } + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2).let { it * it }
            return 2 * r * Math.asin(Math.sqrt(h))
        }

        /** The device turn spoken when a reminder/timer fires (no model call). Returns (speak, hudText). */
        fun reminderSpeech(r: Reminder, nowMs: Long): Pair<String, String> {
            val late = nowMs - (r.firedAt ?: r.due) > LATE_MS || nowMs - r.due > LATE_MS
            val text = r.text.trimEnd('.', '!')
            var speak: String
            val hud: String
            if (r.kind == "timer") {
                val dur = DailyTime.fmtDur((r.seconds ?: 0).toDouble()).replace(" min", "-minute").replace(" s", "-second").replace(" h", "-hour")
                speak = (if (r.label.isNotEmpty()) "Your $dur ${r.label} timer is done." else "Your $dur timer is done.").replace("  ", " ")
                hud = "Timer done: " + r.label.ifEmpty { dur }
            } else if (text.lowercase() in setOf("alarm", "wake up", "wake-up alarm")) {
                speak = "It's time, your alarm is going off."; hud = "Alarm"
            } else {
                val phr = if (text.take(2) != text.take(2).uppercase()) text.replaceFirstChar { it.lowercase() } else text
                speak = if (!Regex("(?i)^(to |time to )").containsMatchIn(phr)) "Reminder: $phr." else "Reminder, $phr."
                speak = speak.replace(Regex("(?i)^reminder, to "), "Time to ")
                hud = "Reminder: $text"
            }
            if (late) speak = "Missed earlier: " + speak.replaceFirstChar { it.lowercase() }
            return speak to hud
        }

        // ---- compact JSON (like json.dumps(separators=(',',':'), ensure_ascii=False)) ----
        fun toJson(v: Any?): String = toEl(v).toString()

        private fun toEl(v: Any?): JsonElement = when (v) {
            null -> JsonNull
            is JsonElement -> v
            is String -> JsonPrimitive(v)
            is Boolean -> JsonPrimitive(v)
            is Int -> JsonPrimitive(v)
            is Long -> JsonPrimitive(v)
            is Number -> JsonPrimitive(v)
            is Map<*, *> -> JsonObject(v.entries.associate { (k, x) -> k.toString() to toEl(x) })
            is Iterable<*> -> JsonArray(v.map { toEl(it) })
            else -> JsonPrimitive(v.toString())
        }
    }
}
