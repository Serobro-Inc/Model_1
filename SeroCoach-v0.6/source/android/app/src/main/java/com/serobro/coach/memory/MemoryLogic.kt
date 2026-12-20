package com.serobro.coach.memory

import kotlinx.serialization.Serializable
import java.security.MessageDigest

@Serializable
data class MemoryItem(
    val id: String,
    val kind: String,
    val text: String,
    val at: Long,
    val src: String = "chat",
    val pinned: Boolean = false,
)

@Serializable
data class ConversationTurn(val role: String, val text: String, val at: Long)

/**
 * "What my coach knows" logic, modelled on the DeltaV Mentor learned notes (learned_add / learned_for):
 *  - dedupe: two notes with the same content-word set are the same note (case, punctuation, stop words ignored);
 *    additionally a near-duplicate (Jaccard >= 0.8 on word sets of size >= 4) is treated as a duplicate.
 *  - retrieval: keyword overlap with the current context; preferences apply broadly (+1), goals get +1 as well
 *    because they steer most coaching; >= 2 overlapping words (or >= 1 for preferences/goals) qualifies.
 * Pure Kotlin, unit tested.
 */
object MemoryLogic {
    private val WORD = Regex("[\\p{L}\\p{N}][\\p{L}\\p{N}'_-]{1,}")

    val STOP = setOf(
        "the", "and", "for", "that", "this", "with", "you", "your", "are", "was", "were", "have", "has", "had", "not",
        "but", "what", "when", "where", "which", "who", "how", "why", "can", "could", "would", "should", "will", "into",
        "from", "about", "they", "them", "their", "there", "then", "than", "been", "being", "its", "it's", "also", "just",
        "like", "likes", "user", "users", "very", "really", "some", "more", "most", "any", "all", "our", "out", "off",
        "his", "her", "she", "him", "does", "doesn't", "don't", "did", "per", "each", "via", "a", "an", "to", "of", "in",
        "on", "is", "be", "it", "at", "or", "as", "by", "me", "my", "we", "do", "so", "if", "no", "up", "i", "i'm",
        "goal", "today", "prefers", "wants",
    )

    fun words(t: String?): Set<String> =
        WORD.findAll((t ?: "").lowercase()).map { it.value.trim('\'', '-', '_') }.filter { it.length > 1 && it !in STOP }.toSet()

    fun isDuplicate(a: String, b: String): Boolean {
        val wa = words(a); val wb = words(b)
        if (wa.isEmpty() || wb.isEmpty()) return a.trim().equals(b.trim(), ignoreCase = true)
        if (wa == wb) return true
        if (wa.size >= 4 && wb.size >= 4) {
            val inter = wa.intersect(wb).size.toFloat()
            val union = wa.union(wb).size.toFloat()
            if (inter / union >= 0.8f) return true
        }
        return false
    }

    /** Adds [item] unless a duplicate exists. Returns the new list and whether it was added. */
    fun add(list: List<MemoryItem>, item: MemoryItem): Pair<List<MemoryItem>, Boolean> {
        if (item.text.isBlank()) return list to false
        if (looksSensitive(item.text)) return list to false
        if (list.any { isDuplicate(it.text, item.text) }) return list to false
        return (list + item) to true
    }

    /** Never stores passwords, card numbers, IBANs and similar (coach_system.md section 14). */
    fun looksSensitive(t: String): Boolean {
        val s = t.lowercase()
        if (Regex("\\b(password|passcode|pin code|pin is|cvv|iban|social security|ssn)\\b").containsMatchIn(s)) return true
        if (Regex("\\b(?:\\d[ -]?){13,19}\\b").containsMatchIn(t)) return true
        return false
    }

    fun relevant(list: List<MemoryItem>, context: String, k: Int = 6): List<MemoryItem> {
        val q = words(context)
        val scored = ArrayList<Pair<Int, MemoryItem>>()
        for (n in list) {
            val w = words(n.text)
            var ov = q.intersect(w).size
            val broad = n.kind == "preference" || n.kind == "goal" || n.kind == "avoid" || n.pinned
            if (broad) ov += 1
            if (ov >= 2 || (broad && ov >= 1)) scored += ov to n
        }
        return scored.sortedWith(compareByDescending<Pair<Int, MemoryItem>> { it.first }.thenByDescending { it.second.at })
            .take(k).map { it.second }
    }

    fun newId(text: String, at: Long): String {
        val d = MessageDigest.getInstance("SHA-1").digest((text + at).toByteArray())
        return d.take(6).joinToString("") { "%02x".format(it) }
    }

    fun format(list: List<MemoryItem>): String =
        if (list.isEmpty()) "(none yet)" else list.joinToString("\n") { "- [${it.kind}] ${it.text}" }

    /** Keeps only the last [max] turns (DESIGN: last 12 turns go into each prompt). */
    fun trimConversation(c: List<ConversationTurn>, max: Int = 12): List<ConversationTurn> = c.takeLast(max)
}
