package com.serobro.coach.daily

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.ZonedDateTime
import java.util.Locale
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.roundToLong

/**
 * Time helpers for the daily assistant tools (shared/README.md "Daily assistant tools", reference sim/daily.py).
 * Pure Kotlin (java.time), unit tested: time-zone lookup, "when" parsing for reminders, human durations and clock times.
 */
object DailyTime {
    fun clean(s: Any?, n: Int = 120): String = (s?.toString() ?: "").replace(Regex("\\s+"), " ").trim().take(n)

    /** "45 s", "5 min", "1 min 30 s", "2 h 5 min", "3 days". */
    fun fmtDur(secIn: Double): String {
        val sec = abs(secIn).roundToLong()
        if (sec < 60) return "$sec s"
        val m = sec / 60
        if (m < 60) {
            val s = sec % 60
            return if (m >= 10 || s == 0L) "$m min" else "$m min $s s"
        }
        val h = m / 60; val mm = m % 60
        if (h < 48) return if (mm != 0L) "$h h $mm min" else "$h h"
        return "${h / 24} days"
    }

    /** Human number: no float noise, thousands separators, up to [sig] significant digits. */
    fun fmtNum(x: Double, sig: Int = 6): String {
        if (x == 0.0) return "0"
        if (abs(x) >= 1e15 || abs(x) < 1e-6) return String.format(Locale.US, "%." + sig + "g", x)
        val digits = maxOf(0, sig - 1 - floor(log10(abs(x))).toInt())
        var s = String.format(Locale.US, "%,." + digits + "f", x)
        if ('.' in s) s = s.trimEnd('0').trimEnd('.')
        return s
    }

    // ------------------------------------------------------------------------------------------------- time zones
    private val CITY_TZ = mapOf(
        "singapore" to "Asia/Singapore", "london" to "Europe/London", "dublin" to "Europe/Dublin", "paris" to "Europe/Paris",
        "berlin" to "Europe/Berlin", "madrid" to "Europe/Madrid", "rome" to "Europe/Rome", "amsterdam" to "Europe/Amsterdam",
        "zurich" to "Europe/Zurich", "new york" to "America/New_York", "nyc" to "America/New_York", "boston" to "America/New_York",
        "washington" to "America/New_York", "miami" to "America/New_York", "chicago" to "America/Chicago", "dallas" to "America/Chicago",
        "houston" to "America/Chicago", "denver" to "America/Denver", "los angeles" to "America/Los_Angeles", "la" to "America/Los_Angeles",
        "san francisco" to "America/Los_Angeles", "seattle" to "America/Los_Angeles", "toronto" to "America/Toronto",
        "vancouver" to "America/Vancouver", "mexico city" to "America/Mexico_City", "sao paulo" to "America/Sao_Paulo",
        "tokyo" to "Asia/Tokyo", "osaka" to "Asia/Tokyo", "seoul" to "Asia/Seoul", "beijing" to "Asia/Shanghai", "shanghai" to "Asia/Shanghai",
        "hong kong" to "Asia/Hong_Kong", "taipei" to "Asia/Taipei", "bangkok" to "Asia/Bangkok", "kuala lumpur" to "Asia/Kuala_Lumpur",
        "jakarta" to "Asia/Jakarta", "manila" to "Asia/Manila", "mumbai" to "Asia/Kolkata", "delhi" to "Asia/Kolkata", "new delhi" to "Asia/Kolkata",
        "bangalore" to "Asia/Kolkata", "bengaluru" to "Asia/Kolkata", "chennai" to "Asia/Kolkata", "dubai" to "Asia/Dubai",
        "sydney" to "Australia/Sydney", "melbourne" to "Australia/Melbourne", "brisbane" to "Australia/Brisbane", "perth" to "Australia/Perth",
        "auckland" to "Pacific/Auckland", "johannesburg" to "Africa/Johannesburg", "cairo" to "Africa/Cairo", "istanbul" to "Europe/Istanbul",
        "moscow" to "Europe/Moscow", "honolulu" to "Pacific/Honolulu",
    )
    private val ABBR_TZ = mapOf(
        "utc" to "UTC", "gmt" to "UTC", "z" to "UTC", "bst" to "Europe/London", "cet" to "Europe/Paris", "cest" to "Europe/Paris",
        "est" to "America/New_York", "edt" to "America/New_York", "et" to "America/New_York", "cst" to "America/Chicago",
        "cdt" to "America/Chicago", "mst" to "America/Denver", "pst" to "America/Los_Angeles", "pdt" to "America/Los_Angeles",
        "pt" to "America/Los_Angeles", "ist" to "Asia/Kolkata", "sgt" to "Asia/Singapore", "jst" to "Asia/Tokyo", "kst" to "Asia/Seoul",
        "hkt" to "Asia/Hong_Kong", "aest" to "Australia/Sydney", "aedt" to "Australia/Sydney", "nzst" to "Pacific/Auckland",
    )
    private val COUNTRY_TZ = mapOf(
        "sg" to "Asia/Singapore", "ie" to "Europe/Dublin", "gb" to "Europe/London", "uk" to "Europe/London", "us" to "America/New_York",
        "ca" to "America/Toronto", "au" to "Australia/Sydney", "nz" to "Pacific/Auckland", "in" to "Asia/Kolkata", "jp" to "Asia/Tokyo",
        "kr" to "Asia/Seoul", "cn" to "Asia/Shanghai", "hk" to "Asia/Hong_Kong", "my" to "Asia/Kuala_Lumpur", "id" to "Asia/Jakarta",
        "ph" to "Asia/Manila", "th" to "Asia/Bangkok", "de" to "Europe/Berlin", "fr" to "Europe/Paris", "es" to "Europe/Madrid",
        "it" to "Europe/Rome", "nl" to "Europe/Amsterdam", "ch" to "Europe/Zurich", "ae" to "Asia/Dubai", "za" to "Africa/Johannesburg",
        "br" to "America/Sao_Paulo", "mx" to "America/Mexico_City",
    )
    private val TZ_BY_CITY: Map<String, String> by lazy {
        val m = HashMap<String, String>()
        for (z in ZoneId.getAvailableZoneIds().sorted()) {
            m.putIfAbsent(z.substringAfterLast('/').replace('_', ' ').lowercase(), z)
            m.putIfAbsent(z.lowercase(), z)
        }
        m
    }

    /** IANA zone (or fixed offset) for a city / abbreviation / IANA name / "UTC+8", or null. */
    fun tzFor(name: String?): ZoneId? {
        var n = clean(name, 60).lowercase().trim(' ', '.', ',')
        if (n.isEmpty()) return null
        n = n.replace(Regex("\\b(time|timezone|time zone)\\b"), "").trim(' ', ',')
        Regex("(?:utc|gmt)\\s*([+-])\\s*(\\d{1,2})(?::?(\\d{2}))?").matchEntire(n)?.let { m ->
            val h = m.groupValues[2].toInt(); val mi = m.groupValues[3].ifEmpty { "0" }.toInt()
            if (h > 18) return null
            val sign = if (m.groupValues[1] == "+") 1 else -1
            return ZoneOffset.ofHoursMinutes(sign * h, sign * mi)
        }
        ABBR_TZ[n]?.let { return ZoneId.of(it) }
        val key = n.substringBefore(',').trim()
        CITY_TZ[key]?.let { return ZoneId.of(it) }
        COUNTRY_TZ[n]?.let { return ZoneId.of(it) }
        return (TZ_BY_CITY[key] ?: TZ_BY_CITY[n])?.let { ZoneId.of(it) }
    }

    /** The user's zone: profile timezone > city > country > device zone. */
    fun userTz(timezone: String?, city: String?, country: String?): ZoneId {
        for (v in listOf(timezone, city, country)) {
            if (v.isNullOrBlank()) continue
            runCatching { tzFor(v) }.getOrNull()?.let { return it }
        }
        return ZoneId.systemDefault()
    }

    fun tzLabel(z: ZoneId): String = if (z is ZoneOffset) "UTC$z (device zone)".replace("UTCZ", "UTC+00:00") else z.id

    // ------------------------------------------------------------------------------------------------- durations
    private val UNITS = mapOf(
        "s" to 1, "sec" to 1, "secs" to 1, "second" to 1, "seconds" to 1, "m" to 60, "min" to 60, "mins" to 60, "minute" to 60,
        "minutes" to 60, "h" to 3600, "hr" to 3600, "hrs" to 3600, "hour" to 3600, "hours" to 3600, "d" to 86400, "day" to 86400,
        "days" to 86400, "w" to 604800, "week" to 604800, "weeks" to 604800,
    )
    private val WORDNUM = linkedMapOf(
        "a" to 1, "an" to 1, "one" to 1, "two" to 2, "three" to 3, "four" to 4, "five" to 5, "six" to 6, "seven" to 7, "eight" to 8,
        "nine" to 9, "ten" to 10, "fifteen" to 15, "twenty" to 20, "thirty" to 30, "forty" to 40, "forty-five" to 45, "fifty" to 50,
        "sixty" to 60, "ninety" to 90, "a few" to 3, "few" to 3, "a couple of" to 2, "couple of" to 2, "a couple" to 2,
    )
    private val WORDNUM_SORTED = WORDNUM.keys.sortedByDescending { it.length }
    val WEEKDAYS = listOf("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

    /** Seconds for "2 minutes", "in 1h30m", "90s", "half an hour", "PT2M", "+5m", "1:30:00"; null if not a duration. */
    fun parseDuration(s: Any?): Double? {
        var t = clean(s, 80).lowercase().trim(' ', '.')
        t = t.replace(Regex("^(in|after|for|\\+)\\s*"), "")
        Regex("p(?:(\\d+)d)?(?:t(?:(\\d+)h)?(?:(\\d+)m)?(?:(\\d+(?:\\.\\d+)?)s)?)?").matchEntire(t)?.let { m ->
            val g = m.groupValues.drop(1)
            if (g.any { it.isNotEmpty() }) {
                val (d, h, mi, se) = g.map { it.ifEmpty { "0" }.toDouble() }
                return d * 86400 + h * 3600 + mi * 60 + se
            }
        }
        if (t in setOf("half an hour", "half hour", "a half hour")) return 1800.0
        if (t in setOf("quarter of an hour", "a quarter of an hour", "quarter hour", "a quarter hour")) return 900.0
        Regex("(\\d+):(\\d{2}):(\\d{2})").matchEntire(t)?.let { m ->
            return m.groupValues[1].toDouble() * 3600 + m.groupValues[2].toDouble() * 60 + m.groupValues[3].toDouble()
        }
        t = t.replace(Regex("\\b(an?|one)\\s+(hour|minute|day|week)\\s+and\\s+a\\s+half\\b"), "1.5 $2s")
        t = t.replace(Regex("\\band a half\\b"), ".5").replace(" .5", ".5")
        for (w in WORDNUM_SORTED) t = t.replace(Regex("(?<![\\w-])" + Regex.escape(w) + "(?![\\w-])"), WORDNUM[w].toString())
        val part = Regex("(\\d+(?:\\.\\d+)?)\\s*([a-z]+)")
        val parts = part.findAll(t).map { it.groupValues[1] to it.groupValues[2] }.toList()
        var rest = part.replace(t, "")
        rest = rest.replace(Regex("\\b(and|from now|later)\\b|[,\\s]"), "")
        if (parts.isEmpty() || rest.isNotEmpty()) return null
        var tot = 0.0
        for ((n, u) in parts) tot += n.toDouble() * (UNITS[u] ?: return null)
        return tot
    }

    /** (hour, minute) from "15:00", "3pm", "3:30 pm", "9", "noon", "midnight", "0730"; null otherwise. */
    fun clock(tIn: String): Pair<Int, Int>? {
        val t = tIn.trim()
        if (t == "noon" || t == "midday") return 12 to 0
        if (t == "midnight") return 0 to 0
        val m = Regex("(\\d{1,2})(?:[:.h](\\d{2}))?\\s*(am|pm|a\\.m\\.|p\\.m\\.)?").matchEntire(t)
            ?: Regex("(\\d{2})(\\d{2})()").matchEntire(t) ?: return null
        var h = m.groupValues[1].toInt()
        val mi = m.groupValues[2].ifEmpty { "0" }.toInt()
        val ap = m.groupValues[3].replace(".", "")
        if (ap == "pm" && h < 12) h += 12
        if (ap == "am" && h == 12) h = 0
        if (h > 23 || mi > 59) return null
        return h to mi
    }

    private val DAY_RX = Regex(
        "^(today|tonight|this evening|this afternoon|this morning|tomorrow(?: morning| evening| afternoon| night)?|" +
            "(?:next |this )?(?:" + WEEKDAYS.joinToString("|") + "))\\b\\s*(?:at\\s+)?",
    )

    /** Reminder time in [now]'s zone for "in 20 minutes", "15:30", "3pm", "tonight at 8", "tomorrow 9am", "friday 18:00", ISO. */
    fun parseWhen(whenIn: Any?, now: ZonedDateTime): ZonedDateTime {
        val raw = clean(whenIn, 80)
        var t = raw.lowercase().trim(' ', '.')
        if (t.isEmpty()) throw IllegalArgumentException("when is empty")
        parseDuration(t)?.let { return now.plusNanos((it * 1e9).toLong()) }
        if (Regex("^\\d{4}-\\d\\d-\\d\\d").containsMatchIn(raw)) {
            val iso = raw.replaceFirst(Regex("^(\\d{4}-\\d\\d-\\d\\d) (\\d)"), "$1T$2")
            runCatching { return OffsetDateTime.parse(iso).atZoneSameInstant(now.zone) }
            runCatching { return LocalDateTime.parse(iso).atZone(now.zone) }
            runCatching { return LocalDate.parse(iso).atStartOfDay(now.zone) }
        }
        t = t.replace(Regex("^(at|on|by)\\s+"), "")
        var day = now.toLocalDate()
        var explicitDay = false
        var default: Pair<Int, Int>? = null
        val m = DAY_RX.find(t)
        if (m != null) {
            var w = m.groupValues[1]
            t = t.substring(m.range.last + 1).trim()
            explicitDay = true
            if (w.startsWith("tomorrow")) {
                day = day.plusDays(1)
                w = w.replace("tomorrow", "").trim().ifEmpty { "morning" }
            } else if (WEEKDAYS.any { w.endsWith(it) }) {
                val target = WEEKDAYS.indexOf(w.split(' ').last())
                val wd = now.dayOfWeek.value - 1
                val ahead = ((target - wd) % 7 + 7) % 7
                day = day.plusDays((if (ahead == 0) 7 else ahead).toLong())
                w = "morning"
            }
            default = mapOf("morning" to (9 to 0), "this morning" to (9 to 0), "afternoon" to (15 to 0), "this afternoon" to (15 to 0),
                "evening" to (19 to 0), "this evening" to (19 to 0), "tonight" to (20 to 0), "night" to (21 to 0))[w]
        } else {
            Regex("\\s+(today|tonight|tomorrow)$").find(t)?.let { m2 ->
                if (m2.groupValues[1] == "tomorrow") day = day.plusDays(1)
                explicitDay = true
                t = t.substring(0, m2.range.first).trim()
            }
        }
        t = t.replace(Regex("^(at|in the)\\s+"), "").trim()
        var hm = if (t.isNotEmpty()) clock(t) else default
        if (t.isNotEmpty() && hm == null) hm = mapOf("morning" to (9 to 0), "afternoon" to (15 to 0), "evening" to (19 to 0), "night" to (21 to 0))[t]
        if (hm == null) throw IllegalArgumentException("could not understand when \"$raw\" (use e.g. \"in 20 minutes\", \"15:30\", \"tomorrow 9am\" or ISO)")
        val d = default
        if (d != null && t.isNotEmpty() && hm.first < 12 && d.first >= 15) hm = (hm.first + 12) to hm.second
        var dt = ZonedDateTime.of(day, LocalTime.of(hm.first, hm.second), now.zone)
        if (!dt.isAfter(now) && !explicitDay) {
            dt = if (!Regex("am|pm|:").containsMatchIn(t) && hm.first < 12 && dt.plusHours(12).isAfter(now)) dt.plusHours(12) else dt.plusDays(1)
        }
        return dt
    }

    /** "1:16 am", "3 pm", "noon" - how people say a clock time. */
    fun sayTime(dt: ZonedDateTime): String {
        if (dt.hour == 12 && dt.minute == 0) return "noon"
        if (dt.hour == 0 && dt.minute == 0) return "midnight"
        val h = (dt.hour % 12).let { if (it == 0) 12 else it }
        return (if (dt.minute != 0) "%d:%02d".format(h, dt.minute) else "$h") + if (dt.hour < 12) " am" else " pm"
    }

    fun weekdayName(d: DayOfWeek): String = d.getDisplayName(java.time.format.TextStyle.FULL, Locale.ENGLISH)
}
