package com.serobro.coach.core

import kotlinx.serialization.Serializable

/** The user's Mentor Forge choices (serobro.com "Build your own"): style (voice follows), up to 4 skills, origin. */
@Serializable
data class ForgeChoice(
    val style: String = "",
    val skills: List<String> = emptyList(),
    val blueprint: String = "",
    val mentor: String = "",
) {
    val shaped: Boolean get() = style.isNotBlank() || skills.isNotEmpty()
}

/**
 * Pure Forge logic shared by onboarding and settings (unit tested): skill limits, blueprints, starting mentors,
 * and the `{{mascot_persona}}` text built from the choices (forge.json `persona_template`).
 */
object Forge {
    /** Adds or removes a skill; never more than [ForgeDef.maxSkills]. Unknown ids are ignored. */
    fun toggleSkill(def: ForgeDef, c: ForgeChoice, skillId: String): ForgeChoice {
        val id = def.skill(skillId)?.id ?: return c
        return when {
            id in c.skills -> c.copy(skills = c.skills - id)
            c.skills.size >= def.maxSkills -> c
            else -> c.copy(skills = c.skills + id)
        }
    }

    fun applyBlueprint(def: ForgeDef, c: ForgeChoice, id: String): ForgeChoice {
        val b = def.blueprint(id) ?: return c
        return c.copy(blueprint = b.id, mentor = "", style = b.style, skills = b.skills.filter { def.skill(it) != null }.take(def.maxSkills))
    }

    /** Starts from one of the five site mentors: their default style/skills and stylised look. */
    fun applyMentor(def: ForgeDef, c: ForgeChoice, mentorId: String): ForgeChoice {
        if (mentorId !in CoachProfile.MENTOR_IDS) return c
        val d = def.mentorDefaults[mentorId]
        return c.copy(mentor = mentorId, blueprint = "", style = d?.style?.ifBlank { null } ?: c.style,
            skills = d?.skills?.filter { def.skill(it) != null }?.take(def.maxSkills) ?: c.skills)
    }

    /** Applies the choice to the mascot: name, TTS pitch/rate from the style, sliders, and the mentor's look. */
    fun applyToMascot(def: ForgeDef, m: MascotDesign, c: ForgeChoice, mentor: CoachProfile?): MascotDesign {
        var out = m.copy(forge = c)
        def.style(c.style)?.let { st ->
            out = out.copy(voicePitch = st.tts.pitch, voiceRate = st.tts.rate)
            st.sliders["warmth"]?.let { out = out.copy(warmth = it / 100f) }
            st.sliders["humour"]?.let { out = out.copy(humour = it / 100f) }
            st.sliders["directness"]?.let { out = out.copy(directness = it / 100f) }
            st.sliders["energy"]?.let { out = out.copy(energy = it / 100f) }
        }
        if (mentor != null && c.mentor == mentor.id) {
            val l = mentor.look
            out = out.copy(
                archetype = if (l.archetype == "human") "lookalike" else l.archetype, primary = l.primary, secondary = l.secondary,
                outfit = l.outfit.ifBlank { out.outfit }, accessory = l.accessory, hairStyle = l.hairStyle, skin = l.skin, hair = l.hair, eyes = l.eyes,
                inspiration = "", name = out.name.ifBlank { mentor.name },
            )
        }
        return out
    }

    /** `{{mascot_persona}}` text. Falls back to [MascotDesign.persona] when nothing was forged. */
    fun persona(def: ForgeDef, m: MascotDesign, mentors: List<CoachProfile> = emptyList()): String {
        val c = m.forge
        if (!c.shaped) return m.persona()
        val st = def.style(c.style)
        val mentor = mentors.firstOrNull { it.id == c.mentor }
        val bp = def.blueprint(c.blueprint)
        val origin = when {
            mentor != null -> " (started from ${mentor.name}, ${mentor.title})"
            bp != null -> " (started from ${bp.label})"
            else -> ""
        }
        val lines = ArrayList<String>()
        lines += "Name: ${m.name.ifBlank { "Sero" }.take(def.nameMax)}. Forged mentor$origin."
        if (st != null) {
            lines += st.persona.ifBlank { "Temperament: ${st.label.lowercase()}." }
            val voice = def.voiceFor(st.id, c.blueprint)
            lines += if (voice == st.voice && st.voiceText.isNotBlank()) st.voiceText else "Voice: ${voice.lowercase()}."
        }
        val skills = c.skills.mapNotNull { def.skill(it) }.take(def.maxSkills)
        if (skills.isNotEmpty()) {
            lines += "Skills the user picked (lean on these first): " + skills.joinToString(", ") { it.label } + "."
            skills.filter { it.persona.isNotBlank() }.forEach { lines += it.persona }
        }
        lines += "Sliders (0..1): warmth ${"%.1f".format(m.warmth)}, humour ${"%.1f".format(m.humour)}, directness ${"%.1f".format(m.directness)}, energy ${"%.1f".format(m.energy)}."
        mentor?.sampleLine?.takeIf { it.isNotBlank() }?.let { lines += "Voice reference: \"$it\"" }
        lines += "Look: stylised ${if (m.archetype == "lookalike") "human" else m.archetype}; inspired-by only, never a real person's likeness."
        return lines.joinToString("\n") { "- $it" }
    }
}
