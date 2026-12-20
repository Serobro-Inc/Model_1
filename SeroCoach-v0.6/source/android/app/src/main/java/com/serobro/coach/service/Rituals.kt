package com.serobro.coach.service

import com.serobro.coach.core.Ritual
import java.time.DayOfWeek
import java.time.LocalDateTime
import java.time.LocalTime

/** Picks the ritual whose time window (parsed from time_hint "HH:MM-HH:MM", optional weekday) is open now. */
object RitualClock {
    private val RANGE = Regex("(\\d{1,2}):(\\d{2})\\s*-\\s*(\\d{1,2}):(\\d{2})")

    fun window(r: Ritual): Pair<LocalTime, LocalTime>? {
        val m = RANGE.find(r.timeHint) ?: return null
        val (h1, m1, h2, m2) = m.destructured
        return LocalTime.of(h1.toInt().coerceIn(0, 23), m1.toInt().coerceIn(0, 59)) to LocalTime.of(h2.toInt().coerceIn(0, 23), m2.toInt().coerceIn(0, 59))
    }

    fun weekday(r: Ritual): DayOfWeek? {
        val h = r.timeHint.lowercase()
        return DayOfWeek.values().firstOrNull { h.contains(it.name.lowercase()) }
            ?: if (r.id.contains("weekly")) DayOfWeek.SUNDAY else null
    }

    fun due(rituals: List<Ritual>, now: LocalDateTime, done: (String) -> Boolean): Ritual? = rituals.firstOrNull { r ->
        if (done(r.id)) return@firstOrNull false
        val w = window(r) ?: return@firstOrNull false
        val wd = weekday(r)
        if (wd != null && now.dayOfWeek != wd) return@firstOrNull false
        val t = now.toLocalTime()
        !t.isBefore(w.first) && t.isBefore(w.second)
    }
}
