package com.serobro.coach.brain

import com.serobro.coach.core.CoachProfile

/**
 * Main coach + specialists from coaches.json (DESIGN section 3). Tracks who is speaking and emits hand-off events
 * for the HUD pop-in animation. Safety and main are locked: they can never be disabled.
 */
class CoachRouter(
    allCoaches: List<CoachProfile>,
    disabled: Set<String> = emptySet(),
    private val mascotName: () -> String = { "Sero" },
) {
    data class Handoff(val from: String, val to: String, val coach: CoachProfile, val entering: Boolean)

    private var coaches: List<CoachProfile> = allCoaches
    private var disabledIds: Set<String> = disabled

    var activeId: String = "main"
        private set

    fun setDisabled(ids: Set<String>) {
        disabledIds = ids - LOCKED
        if (activeId in disabledIds) activeId = "main"
    }

    fun setCoaches(list: List<CoachProfile>) {
        coaches = list
    }

    val enabled: List<CoachProfile> get() = coaches.filter { it.id in LOCKED || it.locked || it.id !in disabledIds }

    val ids: Set<String> get() = enabled.map { it.id }.toSet()

    fun byId(id: String): CoachProfile? = coaches.firstOrNull { it.id == id }

    val active: CoachProfile get() = byId(activeId) ?: coaches.first { it.id == "main" }

    fun displayName(c: CoachProfile): String = c.name.replace("{{mascot_name}}", mascotName())

    /** Applies the coach chosen by the model; returns a hand-off event if the speaker changed. */
    fun apply(turnCoach: String): Handoff? {
        // a switch made earlier by force() (before the reply arrived) is reported with the reply, so the HUD/WebView
        // gets the hand-off (coach look, pop-in) even when the model then confirms the same coach
        val pending = pendingHandoff
        pendingHandoff = null
        return switchTo(turnCoach) ?: pending?.takeIf { it.to == activeId }
    }

    @Synchronized
    private fun switchTo(turnCoach: String): Handoff? {
        // the main companion already IS this mentor (e.g. partner NOVA while the mascot is NOVA): no second copy, same voice
        val target = if (!isMascot(turnCoach) && turnCoach in ids) turnCoach else "main"
        if (target == activeId) return null
        val from = activeId
        activeId = target
        val c = byId(target) ?: return null
        return Handoff(from, target, c, entering = target != "main")
    }

    /** True when [id] is a mentor the main companion already is (the mascot carries that mentor's name). */
    fun isMascot(id: String): Boolean = id != "main" && id != "safety" && mascotName().trim().equals(id, ignoreCase = true)

    @Volatile private var pendingHandoff: Handoff? = null

    /** Forces a coach before a turn (date request, partner greeting); the hand-off is reported by the next [apply]. */
    fun force(id: String): Handoff? = switchTo(id)?.also { pendingHandoff = it }

    /** Keyword-based hint (lowercase substring match on coaches.json triggers); the model decides. */
    fun suggest(text: String): CoachProfile? {
        val t = text.lowercase()
        if (t.isBlank()) return null
        return enabled.filter { it.id != "main" }
            .map { c -> c to c.triggers.count { tr -> tr.isNotBlank() && Regex("\\b" + Regex.escape(tr.lowercase()) + "\\b").containsMatchIn(t) } }
            .filter { it.second > 0 }
            .maxByOrNull { it.second }?.first
    }

    /** Enabled coaches in a tier ("mentor" = main + the five site mentors, "specialist" = everyone else). */
    fun tier(t: String): List<CoachProfile> = enabled.filter { tierOf(it) == t }

    fun isMentor(id: String): Boolean = byId(id)?.let { tierOf(it) == CoachProfile.TIER_MENTOR } ?: false

    fun rosterText(): String = enabled.joinToString("\n") { "- ${it.id} [${tierOf(it)}]: ${displayName(it)}, ${it.title}, ${it.domain}" }

    fun activeText(): String {
        val c = active
        return buildString {
            append("${c.id}: ${displayName(c)} (${c.title}${if (c.lane.isNotBlank()) ", ${c.lane} lane" else ""}; ${tierOf(c)})")
            if (c.style.isNotBlank()) append("\nStyle: ${c.style}")
            if (c.systemAddon.isNotBlank()) append("\n${c.systemAddon}")
            if (c.readout.isNotBlank()) append("\nTypical readout: ${c.readout}")
        }
    }

    companion object {
        val LOCKED = setOf("main", "safety")

        fun tierOf(c: CoachProfile): String = when {
            c.tier == CoachProfile.TIER_MENTOR || c.tier == CoachProfile.TIER_SPECIALIST -> c.tier
            c.id == "main" || c.id in CoachProfile.MENTOR_IDS -> CoachProfile.TIER_MENTOR
            else -> CoachProfile.TIER_SPECIALIST
        }
    }
}
