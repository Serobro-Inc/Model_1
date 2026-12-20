package com.serobro.coach.brain

/**
 * DESIGN 10.2 "no repetition":
 *  - [similarity]: word-bigram Jaccard of two lines; a re-used full sentence (>= 6 words) counts as well
 *    (same measure as sim/memory.py, re-implemented here)
 *  - [AntiRepeat]: keeps the last [keep] spoken lines (+ what was said today) and flags a reply whose speak is more
 *    than [threshold] similar to any of them; the engine then regenerates ONCE with a "rephrase / say something new"
 *    note, and for proactive turns falls back to silence.
 *  - [historyLine]: readable history ("Coach (Sero): ... [HUD: tip "..."]") instead of raw JSON.
 * Pure Kotlin, unit tested.
 */
object Similarity {
    private val WORD = Regex("[a-z0-9]+(?:'[a-z]+)?")

    fun shingles(text: String, k: Int = 2): Set<String> {
        val ws = WORD.findAll(text.lowercase().replace('’', '\'')).map { it.value }.toList()
        if (ws.size < k) return ws.toSet()
        return (0..ws.size - k).map { ws.subList(it, it + k).joinToString(" ") }.toSet()
    }

    private fun jac(a: Set<String>, b: Set<String>): Double =
        if (a.isEmpty() || b.isEmpty()) 0.0 else (a intersect b).size.toDouble() / (a union b).size

    private fun sentences(text: String): List<String> =
        text.trim().split(Regex("(?<=[.!?])\\s+")).filter { it.split(Regex("\\s+")).size >= 6 }

    fun similarity(a: String, b: String): Double {
        var best = jac(shingles(a), shingles(b))
        for (sa in sentences(a)) {
            val ha = shingles(sa)
            for (sb in sentences(b)) best = maxOf(best, jac(ha, shingles(sb)))
        }
        return best
    }
}

class AntiRepeat(val threshold: Double = 0.6, private val keep: Int = 20, private val dailyCap: Int = 200) {
    private val recent = ArrayDeque<String>()
    private val today = ArrayDeque<String>()
    private var day = -1

    @Synchronized
    fun record(line: String, dayOfYear: Int) {
        val t = line.trim()
        if (t.isEmpty()) return
        rollDay(dayOfYear)
        recent.addLast(t); while (recent.size > keep) recent.removeFirst()
        today.addLast(t); while (today.size > dailyCap) today.removeFirst()
    }

    @Synchronized
    fun restore(lines: List<String>, dayOfYear: Int) { lines.forEach { record(it, dayOfYear) } }

    private fun rollDay(d: Int) {
        if (d != day) { today.clear(); day = d }
    }

    /** The most similar earlier line and its score, or null when [speak] is new enough. */
    @Synchronized
    fun check(speak: String, dayOfYear: Int): Pair<String, Double>? {
        if (speak.isBlank()) return null
        rollDay(dayOfYear)
        // very short acknowledgements ("Okay.", "Got it.") are allowed to recur
        if (speak.trim().split(Regex("\\s+")).size < 4) return null
        var best: Pair<String, Double>? = null
        for (l in (recent + today).distinct()) {
            val s = Similarity.similarity(speak, l)
            if (s > threshold && (best == null || s > best.second)) best = l to s
        }
        return best
    }

    /** Last lines said today (for the prompt: "already said today, never repeat"). */
    @Synchronized
    fun saidToday(n: Int = 12, dayOfYear: Int): List<String> { rollDay(dayOfYear); return today.toList().takeLast(n) }

    companion object {
        /** Readable assistant line for the history (DESIGN 10.2): what was said + what the HUD showed. */
        fun historyLine(t: Turn, coachName: String): String {
            val bits = ArrayList<String>()
            if (t.hud.isNotEmpty()) bits += "HUD: " + t.hud.joinToString("; ") { "${it.kind} \"${it.text}\"" }
            t.exercise?.let { bits += "exercise: ${it.type} ${it.secs}s" }
            if (t.sources.isNotEmpty()) bits += "sources: " + t.sources.joinToString(", ") { WebParse.hostOf(it.url) }
            t.safety?.let { bits += "safety: ${it.level}" }
            return "Coach ($coachName): " + t.speak.ifBlank { "(stayed silent)" } + bits.joinToString("") { " [$it]" }
        }

        /** Note appended to the user text when the first reply repeated an earlier line. */
        fun regenerateNote(similarTo: String): String =
            "\n(device note: your reply repeated something already said today: \"${similarTo.take(160)}\". " +
                "Do not repeat it. Say something new and useful in different words, or stay silent (speak \"\") if there is nothing new.)"
    }
}
