package com.serobro.coach.brain

import com.serobro.coach.core.MascotDesign
import com.serobro.coach.core.PromptAssets
import com.serobro.coach.core.UserProfile
import com.serobro.coach.memory.MemoryItem
import com.serobro.coach.memory.MemoryLogic
import com.serobro.coach.state.DerivedState
import com.serobro.coach.state.SensorSnapshot

/**
 * Builds the system prompt from assets/coach_system.md + assets/safety.md with {{placeholder}} substitution
 * (the same contract as the simulator). Unknown placeholders are left as-is, so new prompt fields don't break.
 */
class PromptBuilder(private val assets: PromptAssets) {

    data class Inputs(
        val mascot: MascotDesign,
        val profile: UserProfile,
        val memories: List<MemoryItem>,
        val derived: DerivedState,
        val snapshot: SensorSnapshot,
        val localTime: String,
        val activeCoach: String,
        val roster: String,
        val emergencyNumber: String,
        val crisisLine: String,
    )

    fun system(i: Inputs): String {
        val values = mapOf(
            "mascot_name" to i.mascot.name.ifBlank { "Sero" },
            "mascot_persona" to com.serobro.coach.core.Forge.persona(assets.forge, i.mascot, assets.mentors),
            "user_profile" to i.profile.describe(),
            "memories" to MemoryLogic.format(i.memories),
            "derived_state" to i.derived.describe(),
            "sensors" to i.snapshot.toJson(),
            "local_time" to i.localTime,
            "active_coach" to i.activeCoach,
            "coach_roster" to i.roster,
            "emergency_number" to i.emergencyNumber.ifBlank { "112" },
            "crisis_line" to i.crisisLine.ifBlank { "a local crisis line" },
        )
        // substitute the two placeholders that occur inside other values (coaches.json addons, roster) last
        val body = assets.coachSystem + "\n\n" + assets.safety
        return substitute(substitute(body, values), values)
    }

    /**
     * Prompt-caching split (same layout as sim/brain.py build_system): the static block is coach_system.md + safety.md with
     * only rarely-changing values (mascot, roster, emergency numbers); per-turn values point to the TURN CONTEXT block.
     * [extraContext] = extra uncached lines (user_local, active_reminders, units).
     */
    fun systemBlocks(i: Inputs, extraContext: List<String> = emptyList()): Pair<String, String> {
        val values = values(i)
        val staticVals = values + DYNAMIC_KEYS.associateWith { "(see TURN CONTEXT $it below)" }
        val body = assets.coachSystem + "\n\n" + assets.safety
        val static = substitute(substitute(body, staticVals), staticVals)
        val ctx = ArrayList<String>()
        ctx += "TURN CONTEXT (changes every turn)"
        for (k in DYNAMIC_KEYS) ctx += "$k: " + substitute(values[k].orEmpty(), values)
        extraContext.forEach { ctx += it.take(600) }
        return static to ctx.joinToString("\n")
    }

    private fun values(i: Inputs): Map<String, String> = mapOf(
        "mascot_name" to i.mascot.name.ifBlank { "Sero" },
        "mascot_persona" to com.serobro.coach.core.Forge.persona(assets.forge, i.mascot, assets.mentors),
        "user_profile" to i.profile.describe(),
        "memories" to MemoryLogic.format(i.memories),
        "derived_state" to i.derived.describe(),
        "sensors" to i.snapshot.toJson(),
        "local_time" to i.localTime,
        "active_coach" to i.activeCoach,
        "coach_roster" to i.roster,
        "emergency_number" to i.emergencyNumber.ifBlank { "112" },
        "crisis_line" to i.crisisLine.ifBlank { "a local crisis line" },
    )

    companion object {
        val DYNAMIC_KEYS = listOf("user_profile", "memories", "derived_state", "sensors", "local_time", "active_coach")
        private val PH = Regex("\\{\\{([a-z_]+)\\}\\}")

        fun substitute(text: String, values: Map<String, String>): String =
            PH.replace(text) { m -> values[m.groupValues[1]] ?: m.value }

        fun userText(kind: TurnKind, text: String, coachHint: String? = null, extra: String? = null): String = buildString {
            kind.marker?.let { append(it).append(". ") }
            if (kind == TurnKind.PROACTIVE && text.isBlank()) append("Nobody spoke. Is an unsolicited nudge useful right now?")
            else append(text)
            if (!extra.isNullOrBlank()) append("\n(").append(extra).append(')')
            if (!coachHint.isNullOrBlank()) append("\n(device hint: this topic may suit the ").append(coachHint).append(" coach)")
        }
    }
}
