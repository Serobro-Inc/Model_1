package com.serobro.coach.daily

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.util.UUID

@Serializable
data class Reminder(
    val id: String,
    /** reminder | timer */
    val kind: String = "reminder",
    val text: String,
    val label: String = "",
    /** Due time, epoch ms. */
    val due: Long,
    val created: Long = 0,
    /** active | fired | done | cancelled */
    val state: String = "active",
    val seconds: Int? = null,
    val firedAt: Long? = null,
    val deliveredAt: Long? = null,
)

@Serializable
data class ListItem(val text: String, val added: Long = 0)

@Serializable
data class Habit(val days: List<String> = emptyList(), val created: Long = 0)

@Serializable
data class DailyData(
    val reminders: List<Reminder> = emptyList(),
    val lists: Map<String, List<ListItem>> = emptyMap(),
    val habits: Map<String, Habit> = emptyMap(),
)

/**
 * Reminders, lists and habits (shared/README.md "Daily assistant tools", like sim/daily.py DailyStore), persisted as one
 * JSON document through [persist] (the app passes the Keystore-encrypted vault: local only, never synced).
 * Thread-safe. Pure Kotlin, unit tested with an in-memory persister.
 */
class DailyStore(private val load: () -> String?, private val persist: (String) -> Unit, private val clock: () -> Long = System::currentTimeMillis) {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = false; coerceInputValues = true }
    @Volatile var data: DailyData = load()?.let { runCatching { json.decodeFromString(DailyData.serializer(), it) }.getOrNull() } ?: DailyData()
        private set
    private val outbox = ArrayList<String>()

    @Synchronized
    private fun save(d: DailyData) { data = d; persist(json.encodeToString(DailyData.serializer(), d)) }

    // ------------------------------------------------------------------------------------------------- reminders
    @Synchronized fun active(): List<Reminder> = data.reminders.filter { it.state == "active" }.sortedBy { it.due }

    @Synchronized fun get(id: String): Reminder? = data.reminders.firstOrNull { it.id == id }

    @Synchronized
    fun addReminder(text: String, due: Long, kind: String = "reminder", label: String = "", seconds: Int? = null): Reminder {
        if (active().size >= MAX_REMINDERS) throw IllegalArgumentException("too many active reminders (max $MAX_REMINDERS); cancel some first")
        val r = Reminder((if (kind == "timer") "t" else "r") + UUID.randomUUID().toString().replace("-", "").take(6), kind, text, label, due, clock(), "active", seconds)
        var list = data.reminders + r
        val done = list.filter { it.state != "active" }
        if (done.size > 100) {
            val drop = done.sortedBy { it.due }.take(done.size - 100).map { it.id }.toSet()
            list = list.filter { it.id !in drop }
        }
        save(data.copy(reminders = list))
        return r
    }

    @Synchronized
    fun cancel(id: String): Reminder? {
        val r = get(id)?.takeIf { it.state == "active" } ?: return null
        save(data.copy(reminders = data.reminders.map { if (it.id == id) it.copy(state = "cancelled") else it }))
        return r
    }

    /** Scheduler step: active reminders that are due -> fired (+ outbox). Returns them. */
    @Synchronized
    fun fireDue(now: Long = clock()): List<Reminder> {
        val due = data.reminders.filter { it.state == "active" && it.due <= now }
        if (due.isEmpty()) return emptyList()
        val ids = due.map { it.id }.toSet()
        save(data.copy(reminders = data.reminders.map { if (it.id in ids) it.copy(state = "fired", firedAt = now) else it }))
        outbox += ids
        while (outbox.size > 20) outbox.removeAt(0)
        return due.map { it.copy(state = "fired", firedAt = now) }
    }

    @Synchronized
    fun drain(): List<Reminder> { val ids = outbox.toList(); outbox.clear(); return ids.mapNotNull { get(it) } }

    @Synchronized
    fun markDelivered(id: String): Reminder? {
        val r = get(id)?.takeIf { it.state == "fired" } ?: return null
        save(data.copy(reminders = data.reminders.map { if (it.id == id) it.copy(state = "done", deliveredAt = clock()) else it }))
        return r
    }

    /** Fired but not yet spoken (e.g. fired while the coach was stopped). */
    @Synchronized fun undelivered(): List<Reminder> = data.reminders.filter { it.state == "fired" }.sortedBy { it.due }

    /** Next active due time (for AlarmManager), or null. */
    @Synchronized fun nextDue(): Long? = active().firstOrNull()?.due

    // ------------------------------------------------------------------------------------------------- lists
    @Synchronized fun items(name: String): List<ListItem> = data.lists[name].orEmpty()

    @Synchronized
    fun addItems(name: String, texts: List<String>): Pair<List<String>, List<String>> {
        val lst = data.lists[name].orEmpty().toMutableList()
        val have = lst.map { it.text.lowercase() }.toMutableSet()
        val added = ArrayList<String>(); val dup = ArrayList<String>()
        for (t in texts) {
            if (t.lowercase() in have) { dup += t; continue }
            if (lst.size >= MAX_LIST_ITEMS) throw IllegalArgumentException("list $name is full ($MAX_LIST_ITEMS items)")
            lst += ListItem(t, clock() / 1000); have += t.lowercase(); added += t
        }
        save(data.copy(lists = data.lists + (name to lst)))
        return added to dup
    }

    @Synchronized
    fun removeItems(name: String, texts: List<String>): Pair<List<String>, List<String>> {
        val lst = data.lists[name].orEmpty().toMutableList()
        if (texts.any { it.lowercase() in setOf("all", "everything", "*") }) {
            val gone = lst.map { it.text }
            save(data.copy(lists = data.lists + (name to emptyList())))
            return gone to emptyList()
        }
        val gone = ArrayList<String>(); val missing = ArrayList<String>()
        for (t in texts) {
            val tl = t.lowercase()
            val hit = lst.firstOrNull { it.text.lowercase() == tl } ?: lst.firstOrNull { tl in it.text.lowercase() || it.text.lowercase() in tl }
            if (hit != null) { lst.remove(hit); gone += hit.text } else missing += t
        }
        save(data.copy(lists = data.lists + (name to lst)))
        return gone to missing
    }

    // ------------------------------------------------------------------------------------------------- habits
    @Synchronized
    fun habit(name: String, dayIso: String? = null, done: Boolean? = null): Habit {
        val h = data.habits[name] ?: Habit(emptyList(), clock() / 1000)
        if (dayIso == null || done == null) {
            if (data.habits[name] == null) save(data.copy(habits = data.habits + (name to h)))
            return h
        }
        val days = h.days.toSortedSet()
        if (done) days += dayIso else days -= dayIso
        val n = h.copy(days = days.toList().takeLast(400))
        save(data.copy(habits = data.habits + (name to n)))
        return n
    }

    companion object {
        const val MAX_REMINDERS = 50
        const val MAX_LIST_ITEMS = 200
    }
}
