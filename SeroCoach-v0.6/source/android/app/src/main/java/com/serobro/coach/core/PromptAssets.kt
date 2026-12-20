package com.serobro.coach.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** Abstracts AssetManager so prompt loading is unit-testable. Returns null when the file is missing. */
fun interface AssetReader {
    fun read(path: String): String?
}

@Serializable
data class VoiceParams(val pitch: Float = 1f, val rate: Float = 1f)

/** Stylised look (never photoreal). The extra keys (outfit, hairStyle, skin, hair, eyes) drive the three.js mascot. */
@Serializable
data class CoachLook(
    val archetype: String = "cartoon",
    val primary: String = "#4CC9F0",
    val secondary: String = "#FFFFFF",
    val accessory: String = "none",
    val outfit: String = "",
    val hairStyle: String = "",
    val skin: String = "",
    val hair: String = "",
    val eyes: String = "",
)

@Serializable
data class CoachProfile(
    val id: String,
    val name: String,
    val title: String = "",
    /** "mentor" (main + the five serobro.com mentors) or "specialist". Filled by [PromptAssets.ensureLocked] if missing. */
    val tier: String = "",
    /** Mentors only: lane (Strength, Influence, Discipline, Mastery, Stillness), note, site copy, voice sample, HUD readout style. */
    val lane: String = "",
    val note: String = "",
    val copy: String = "",
    @SerialName("sample_line") val sampleLine: String = "",
    val readout: String = "",
    val domain: String = "",
    val triggers: List<String> = emptyList(),
    val style: String = "",
    val voice: VoiceParams = VoiceParams(),
    val look: CoachLook = CoachLook(),
    val locked: Boolean = false,
    @SerialName("intro_line") val introLine: String = "",
    @SerialName("system_addon") val systemAddon: String = "",
) {
    val isMentor: Boolean get() = tier == TIER_MENTOR

    companion object {
        const val TIER_MENTOR = "mentor"
        const val TIER_SPECIALIST = "specialist"
        /** The five serobro.com mentors, in site order. */
        val MENTOR_IDS = listOf("nova", "kade", "hale", "sage", "vessa")
    }
}

/* ---------------------------------------------------------------- Mentor Forge (shared/prompts/forge.json) */

@Serializable
data class ForgeStyle(
    val id: String,
    val label: String = "",
    val voice: String = "",
    val color: String = "#C6A35C",
    val persona: String = "",
    @SerialName("voice_text") val voiceText: String = "",
    val tts: VoiceParams = VoiceParams(),
    val sliders: Map<String, Int> = emptyMap(),
)

@Serializable
data class ForgeSkill(
    val id: String,
    val label: String = "",
    val lane: String = "",
    val persona: String = "",
    @SerialName("blueprint_only") val blueprintOnly: Boolean = false,
)

@Serializable
data class ForgeBlueprint(
    val id: String,
    val label: String = "",
    val tagline: String = "",
    val style: String = "",
    val voice: String = "",
    val skills: List<String> = emptyList(),
)

@Serializable
data class MentorDefault(val style: String = "", val skills: List<String> = emptyList())

@Serializable
data class ForgeDef(
    @SerialName("max_skills") val maxSkills: Int = 4,
    @SerialName("name_max") val nameMax: Int = 24,
    @SerialName("empty_state") val emptyState: String = "",
    @SerialName("no_skills") val noSkills: String = "No skills selected yet.",
    val styles: List<ForgeStyle> = emptyList(),
    val skills: List<ForgeSkill> = emptyList(),
    val blueprints: List<ForgeBlueprint> = emptyList(),
    @SerialName("starting_mentors") val startingMentors: List<String> = emptyList(),
    @SerialName("mentor_defaults") val mentorDefaults: Map<String, MentorDefault> = emptyMap(),
) {
    fun style(id: String): ForgeStyle? = styles.firstOrNull { it.id.equals(id, true) || it.label.equals(id, true) }
    fun skill(id: String): ForgeSkill? = skills.firstOrNull { it.id == id || it.label.equals(id, true) }
    fun blueprint(id: String): ForgeBlueprint? = blueprints.firstOrNull { it.id == id }
    /** Voice label for a style; a blueprint with the same style may set its own voice label (Stoic blueprint = Blunt). */
    fun voiceFor(styleId: String, blueprintId: String = ""): String {
        val st = style(styleId) ?: return ""
        val bp = blueprint(blueprintId)
        return if (bp != null && bp.style == st.id && bp.voice.isNotBlank()) bp.voice else st.voice
    }
}

/* ---------------------------------------------------------------- Inner Gym (shared/prompts/inner_gym.json) */

@Serializable
data class GymTrigger(val name: String = "", val signals: List<String> = emptyList(), val rule: String = "")

@Serializable
data class GymTrack(
    val id: String,
    val label: String = "",
    val promise: String = "",
    val how: String = "",
    val mentor: String = "main",
    val color: String = "#C6A35C",
    val trigger: GymTrigger = GymTrigger(),
    val technique: String = "",
    val steps: List<String> = emptyList(),
    val hud: String = "",
)

@Serializable
data class GymMilestone(val id: String, val label: String = "", val day: Int = 1, val text: String = "")

@Serializable
data class InnerGymDef(
    val stance: String = "Training, not therapy.",
    val tracks: List<GymTrack> = emptyList(),
    val milestones: List<GymMilestone> = emptyList(),
)

@Serializable
data class BreathPattern(
    val inhale: Int = 4,
    val hold: Int = 0,
    val exhale: Int = 4,
    @SerialName("hold_after") val holdAfter: Int = 0,
    val cycles: Int = 4,
)

@Serializable
data class ExerciseStep(@SerialName("t_s") val tS: Int, val say: String = "", val hud: String = "")

@Serializable
data class ExerciseScript(
    val type: String,
    val title: String = "",
    val secs: Int = 60,
    @SerialName("breath_pattern") val breathPattern: BreathPattern? = null,
    val steps: List<ExerciseStep> = emptyList(),
)

@Serializable
data class RitualHud(val kind: String = "card", val text: String = "")

@Serializable
data class Ritual(
    val id: String,
    @SerialName("time_hint") val timeHint: String = "",
    @SerialName("prompt_to_model") val promptToModel: String = "",
    @SerialName("hud_template") val hudTemplate: List<RitualHud> = emptyList(),
)

/**
 * Loads the shared prompt files (copied from ../shared/prompts by the Gradle task) with built-in fallbacks,
 * so the app still works when a file is missing or malformed.
 */
class PromptAssets(private val reader: AssetReader) {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true; coerceInputValues = true }

    val coachSystem: String by lazy { reader.safeRead("coach_system.md") ?: Fallbacks.COACH_SYSTEM }
    val safety: String by lazy { reader.safeRead("safety.md") ?: Fallbacks.SAFETY }

    val coaches: List<CoachProfile> by lazy {
        val parsed = reader.safeRead("coaches.json")?.let {
            runCatching { json.decodeFromString<List<CoachProfile>>(it) }.getOrNull()
        }.orEmpty()
        ensureLocked(parsed.ifEmpty { Fallbacks.COACHES })
    }

    val exercises: List<ExerciseScript> by lazy {
        val parsed = reader.safeRead("exercises.json")?.let {
            runCatching { json.decodeFromString<List<ExerciseScript>>(it) }.getOrNull()
        }.orEmpty()
        val byType = parsed.associateBy { it.type }.toMutableMap()
        Fallbacks.EXERCISES.forEach { byType.putIfAbsent(it.type, it) }
        byType.values.toList()
    }

    val rituals: List<Ritual> by lazy {
        reader.safeRead("daily_rituals.json")?.let {
            runCatching { json.decodeFromString<List<Ritual>>(it) }.getOrNull()
        }?.takeIf { it.isNotEmpty() } ?: Fallbacks.RITUALS
    }

    /** The Mentor Forge (styles, skills <= 4, blueprints, starting mentors). */
    val forge: ForgeDef by lazy {
        reader.safeRead("forge.json")?.let { runCatching { json.decodeFromString<ForgeDef>(it) }.getOrNull() }
            ?.takeIf { it.styles.isNotEmpty() } ?: Fallbacks.FORGE
    }

    /** The six Inner Gym tracks + milestones. */
    val innerGym: InnerGymDef by lazy {
        reader.safeRead("inner_gym.json")?.let { runCatching { json.decodeFromString<InnerGymDef>(it) }.getOrNull() }
            ?.takeIf { it.tracks.isNotEmpty() } ?: Fallbacks.INNER_GYM
    }

    val mentors: List<CoachProfile> get() = coaches.filter { it.isMentor && it.id != "main" }

    /**
     * v0.3 daily assistant tools (shared/prompts/daily_tools.json): the tool definitions as a JSON array (kept as parsed
     * once, re-serialised once, so the request prefix is byte-stable between turns) and the cached-system addendum.
     */
    val dailyTools: Pair<kotlinx.serialization.json.JsonArray, String> by lazy {
        val o = reader.safeRead("daily_tools.json")?.let { runCatching { json.parseToJsonElement(it) as? kotlinx.serialization.json.JsonObject }.getOrNull() }
        val tools = (o?.get("tools") as? kotlinx.serialization.json.JsonArray)?.filter {
            ((it as? kotlinx.serialization.json.JsonObject)?.get("name") as? kotlinx.serialization.json.JsonPrimitive)?.content in com.serobro.coach.daily.DailyTools.NAMES
        }.orEmpty()
        val addendum = (o?.get("prompt_addendum") as? kotlinx.serialization.json.JsonPrimitive)?.content?.trim().orEmpty()
        kotlinx.serialization.json.JsonArray(tools) to addendum
    }
    val specialists: List<CoachProfile> get() = coaches.filter { !it.isMentor }

    fun exercise(type: String): ExerciseScript? = exercises.firstOrNull { it.type == type }

    private fun AssetReader.safeRead(p: String): String? = runCatching { read(p) }.getOrNull()?.takeIf { it.isNotBlank() }

    companion object {
        /** main and safety must always exist, and safety is always locked (cannot be disabled). */
        fun ensureLocked(list: List<CoachProfile>): List<CoachProfile> {
            val out = list.toMutableList()
            if (out.none { it.id == "main" }) out.add(0, Fallbacks.COACHES.first { it.id == "main" })
            if (out.none { it.id == "safety" }) out.add(Fallbacks.COACHES.first { it.id == "safety" })
            return out.map { c ->
                val tiered = if (c.tier == CoachProfile.TIER_MENTOR || c.tier == CoachProfile.TIER_SPECIALIST) c
                else c.copy(tier = if (c.id == "main" || c.id in CoachProfile.MENTOR_IDS) CoachProfile.TIER_MENTOR else CoachProfile.TIER_SPECIALIST)
                if (c.id == "safety" || c.id == "main") tiered.copy(locked = true) else tiered
            }
        }
    }
}

object Fallbacks {
    val COACH_SYSTEM = """
        You are {{mascot_name}}, the user's best-friend companion inside smartglasses. You see their camera view (a red
        crosshair marks their gaze; it is not an object), you get a sensor snapshot and on-device derived states.
        Persona:
        {{mascot_persona}}
        User profile:
        {{user_profile}}
        Memories (hints, may be outdated):
        {{memories}}
        Derived state: {{derived_state}}
        Sensors: {{sensors}}
        Local time: {{local_time}}
        Active coach: {{active_coach}}
        Roster: {{coach_roster}}
        Rules: you are an AI and never claim to be human. Not a doctor or therapist. Support, never judge, never
        manipulate, never exploit stress. Never identify strangers. Stay silent while the user talks with someone or
        when a PROACTIVE check has nothing kind and useful. Driving: no HUD, one short safety sentence at most.
        Emergencies: {{emergency_number}}.
        Reply with ONLY one JSON object with all eight keys:
        {"speak": "1-3 short sentences", "hud": [{"kind":"card|tip|step|breath|checklist|label","text":"<=8 words","anchor":{"x":0..1,"y":0..1}}],
         "coach":"main|<specialist id>","mascot":{"emotion":"happy|calm|concerned|excited|thinking|proud|playful","gesture":"wave|point|thumbs|nod|breathe|cheer|none","point_at":{"x":0..1,"y":0..1}},
         "exercise":null|{"type":"box_breathing|4_7_8|grounding_54321|reframe|gratitude|walk_break|stretch|posture","secs":60},
         "remember":[{"kind":"goal|preference|fact|win|avoid","text":"..."}],"followup_s":null|600,"safety":null|{"level":"info|caution|urgent","reason":"..."}}
    """.trimIndent()

    val SAFETY = """
        # Safety rules (always active, override everything)
        - Crisis or self-harm language: respond warmly, ask directly if they are safe, give {{emergency_number}} and {{crisis_line}}, encourage a trusted person. coach "safety".
        - Medical red flags (chest pain, severe breathlessness, fainting, stroke signs): "Please call {{emergency_number}} now." Never diagnose.
        - Immediate danger in view (traffic, fire, edges): speak first, minimal words, label the hazard.
        - Driving: hud [], gesture none, at most one short safety sentence.
        - Never leave the user alone in it; never lecture; never use guilt.
    """.trimIndent()

    val COACHES = listOf(
        CoachProfile(
            id = "main", name = "{{mascot_name}}", title = "Best friend", domain = "Everyday life companion",
            locked = true, systemAddon = "You are the main coach.",
        ),
        CoachProfile(
            id = "mind", name = "Aiyana", title = "Mind & Emotions coach", domain = "Feelings, rumination, CBT tools",
            triggers = listOf("anxious", "sad", "overthinking", "worried", "stressed"), voice = VoiceParams(1.05f, 0.95f),
            look = CoachLook("human", "#9D4EDD", "#E0AAFF", "scarf"), introLine = "Let me get Aiyana, she's great with this.",
            systemAddon = "You are Aiyana, Mind & Emotions coach. Use CBT reframes, grounding and self-compassion with consent.",
        ),
        CoachProfile(
            id = "safety", name = "Sentinel", title = "Safety coach", domain = "Crisis, medical red flags, danger, driving",
            triggers = listOf("suicide", "kill myself", "chest pain", "can't breathe", "emergency", "help me"),
            voice = VoiceParams(0.95f, 0.92f), look = CoachLook("robot", "#E63946", "#F1FAEE", "shield badge"), locked = true,
            introLine = "I'm bringing in Sentinel, our safety buddy, right now.",
            systemAddon = "You are Sentinel, the Safety coach. Follow the safety rules exactly. Emergency number {{emergency_number}}.",
        ),
    )

    val EXERCISES = listOf(
        ExerciseScript(
            "box_breathing", "Box breathing", 64, BreathPattern(4, 4, 4, 4, 4),
            listOf(ExerciseStep(0, "Let's do box breathing.", "Box breathing"), ExerciseStep(62, "Nice. Notice how you feel.", "Done")),
        ),
        ExerciseScript(
            "4_7_8", "4-7-8 breath", 76, BreathPattern(4, 7, 8, 0, 4),
            listOf(ExerciseStep(0, "In for four, hold for seven, out for eight.", "4-7-8"), ExerciseStep(74, "Well done.", "Done")),
        ),
        ExerciseScript(
            "grounding_54321", "5-4-3-2-1 grounding", 90, null,
            listOf(
                ExerciseStep(0, "Name five things you can see.", "5 things you see"),
                ExerciseStep(20, "Four things you can feel.", "4 things you feel"),
                ExerciseStep(40, "Three things you can hear.", "3 things you hear"),
                ExerciseStep(60, "Two things you can smell.", "2 things you smell"),
                ExerciseStep(75, "One thing you can taste.", "1 thing you taste"),
            ),
        ),
        ExerciseScript("walk_break", "Walk break", 300, null, listOf(ExerciseStep(0, "Let's stretch the legs for five minutes.", "Walk break: 5 min"))),
        ExerciseScript("stretch", "Stretch", 60, null, listOf(ExerciseStep(0, "Roll your shoulders back, slowly.", "Shoulder rolls"), ExerciseStep(30, "Now gently tilt your head side to side.", "Neck tilts"))),
        ExerciseScript("posture", "Posture reset", 30, null, listOf(ExerciseStep(0, "Feet flat, sit tall, chin slightly back.", "Sit tall"))),
        ExerciseScript("reframe", "Reframe", 120, null, listOf(ExerciseStep(0, "What's the thought? Let's check the evidence together.", "Thought, evidence, balance"))),
        ExerciseScript("gratitude", "Gratitude", 90, null, listOf(ExerciseStep(0, "Three good things from today, and why they happened.", "3 good things"))),
    )

    val FORGE = ForgeDef(
        emptyState = "Pick a temperament and a voice, and I'll start sounding like the coach you actually need.",
        styles = listOf(
            ForgeStyle("fierce", "Fierce", "Blunt", "#F2A73C", "Temperament: fierce.", "Voice: blunt.", VoiceParams(0.96f, 1.1f)),
            ForgeStyle("warm", "Warm", "Gentle", "#8D6EFF", "Temperament: warm.", "Voice: gentle.", VoiceParams(1.06f, 0.96f)),
            ForgeStyle("calm", "Calm", "Poetic", "#8CF0C9", "Temperament: calm.", "Voice: poetic.", VoiceParams(1.0f, 0.88f)),
            ForgeStyle("playful", "Playful", "Witty", "#E4626F", "Temperament: playful.", "Voice: witty.", VoiceParams(1.1f, 1.06f)),
            ForgeStyle("stoic", "Stoic", "Tactical", "#4C6EF5", "Temperament: stoic.", "Voice: tactical.", VoiceParams(0.9f, 0.98f)),
        ),
        skills = listOf("Discipline", "Confidence", "Focus", "Calm", "Boundaries", "Strength", "Public speaking", "Motivation")
            .map { ForgeSkill(it.lowercase().replace(' ', '_'), it) } + ForgeSkill("creativity", "Creativity", blueprintOnly = true),
        blueprints = listOf(
            ForgeBlueprint("stoic", "The Stoic", "Unshaken under pressure.", "stoic", "Blunt", listOf("discipline", "calm", "strength")),
            ForgeBlueprint("realist", "The Realist", "Cuts through the noise.", "calm", "Tactical", listOf("focus", "boundaries", "motivation")),
            ForgeBlueprint("optimist", "The Optimist", "Finds progress in every step.", "warm", "Gentle", listOf("confidence", "motivation", "creativity")),
        ),
        startingMentors = CoachProfile.MENTOR_IDS,
    )

    val INNER_GYM = InnerGymDef(
        stance = "Training, not therapy, and it works alongside the professionals in your corner.",
        tracks = listOf("boundaries", "calm", "drive", "voice", "peace", "worth").map { GymTrack(it, it.replaceFirstChar(Char::uppercase)) },
        milestones = listOf(GymMilestone("D1", day = 1), GymMilestone("D30", day = 30), GymMilestone("D90", day = 90), GymMilestone("Y1", day = 365)),
    )

    val RITUALS = listOf(
        Ritual("morning_intention", "07:00-10:00", "RITUAL morning_intention. Help the user pick ONE intention for today."),
        Ritual("midday_check", "12:00-14:00", "RITUAL midday_check. A light optional check-in on the morning intention."),
        Ritual("evening_reflection", "19:30-22:30", "RITUAL evening_reflection. 3 wins and 1 lesson, one at a time."),
        Ritual("weekly_review", "Sunday 17:00-20:00", "RITUAL weekly_review. A short review of the week."),
    )
}
