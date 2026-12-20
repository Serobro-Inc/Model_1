package com.serobro.coach

import com.serobro.coach.brain.CoachRouter
import com.serobro.coach.brain.PromptBuilder
import com.serobro.coach.brain.SafetyMonitor
import com.serobro.coach.brain.TurnParser
import com.serobro.coach.core.AssetReader
import com.serobro.coach.core.CoachProfile
import com.serobro.coach.core.Forge
import com.serobro.coach.core.ForgeChoice
import com.serobro.coach.core.MascotDesign
import com.serobro.coach.core.PromptAssets
import com.serobro.coach.core.UserProfile
import com.serobro.coach.hud.HudLayout
import com.serobro.coach.state.CtxBlock
import com.serobro.coach.state.DerivedState
import com.serobro.coach.state.SensorSnapshot
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** serobro.com alignment: mentors vs specialists, Mentor Forge, Inner Gym, HUD readout (shared/prompts). */
class MentorForgeTests {
    /** The real shared prompt files (unit tests run in android/app). Falls back to built-ins if not found. */
    private val shared: File? = listOf("../../shared/prompts", "../shared/prompts", "C:/Temp/serocoach/shared/prompts")
        .map { File(it) }.firstOrNull { File(it, "coaches.json").isFile }
    private val real = PromptAssets(AssetReader { p -> shared?.let { File(it, p) }?.takeIf { it.isFile }?.readText() })
    private val fallback = PromptAssets(AssetReader { null })

    @Test
    fun sharedFilesLoadWithMentorsAndTiers() {
        assertNotNull("shared/prompts not found from ${File(".").absolutePath}", shared)
        val ids = real.mentors.map { it.id }
        assertEquals(CoachProfile.MENTOR_IDS, ids)
        val kade = real.coaches.first { it.id == "kade" }
        assertEquals("KADE", kade.name); assertEquals("Influence", kade.lane); assertEquals("The Strategist", kade.title)
        assertTrue(kade.readout.startsWith("reading · ") && kade.readout.length <= 80)
        assertTrue(kade.systemAddon.contains("no manipulation", ignoreCase = true) && kade.systemAddon.contains("Social cue assistant"))
        assertEquals("robe", kade.look.outfit)
        assertTrue(real.coaches.first { it.id == "vessa" }.systemAddon.contains("any faith or none"))
        assertTrue(real.coaches.first { it.id == "main" }.isMentor)
        assertTrue(real.coaches.first { it.id == "safety" }.locked)
        assertEquals(12, real.specialists.size)
    }

    @Test
    fun forgeAndInnerGymLoad() {
        val f = real.forge
        assertEquals(listOf("Blunt", "Gentle", "Poetic", "Witty", "Tactical"), f.styles.map { it.voice })
        assertEquals("#8CF0C9", f.style("calm")!!.color)
        assertEquals(4, f.maxSkills)
        assertEquals(listOf("The Stoic", "The Realist", "The Optimist"), f.blueprints.map { it.label })
        assertEquals(listOf("boundaries", "calm", "drive", "voice", "peace", "worth"), real.innerGym.tracks.map { it.id })
        assertEquals("appease-spike", real.innerGym.tracks.first().trigger.name)
        assertEquals(listOf("D1", "D30", "D90", "Y1"), real.innerGym.milestones.map { it.id })
        // built-in fallbacks have the same shape
        assertEquals(5, fallback.forge.styles.size); assertEquals(6, fallback.innerGym.tracks.size)
    }

    @Test
    fun skillsCappedAtFourAndBlueprintsApply() {
        val f = real.forge
        var c = ForgeChoice()
        for (k in listOf("discipline", "confidence", "focus", "calm", "boundaries")) c = Forge.toggleSkill(f, c, k)
        assertEquals(listOf("discipline", "confidence", "focus", "calm"), c.skills)
        c = Forge.toggleSkill(f, c, "focus"); assertEquals(3, c.skills.size)
        assertEquals(c, Forge.toggleSkill(f, c, "not_a_skill"))
        val opt = Forge.applyBlueprint(f, ForgeChoice(), "optimist")
        assertEquals("warm", opt.style); assertEquals(listOf("confidence", "motivation", "creativity"), opt.skills)
        assertEquals("Gentle", f.voiceFor(opt.style, opt.blueprint))
        assertEquals("Blunt", f.voiceFor("stoic", "stoic"))      // the Stoic blueprint: Stoic style, Blunt voice
        assertEquals("Tactical", f.voiceFor("stoic"))
    }

    @Test
    fun mentorStartAppliesStylisedLookAndVoice() {
        val f = real.forge
        val sage = real.mentors.first { it.id == "sage" }
        val c = Forge.applyMentor(f, ForgeChoice(), "sage")
        assertEquals("sage", c.mentor); assertEquals("calm", c.style)
        val m = Forge.applyToMascot(f, MascotDesign(name = ""), c, sage)
        assertEquals("SAGE", m.name); assertEquals("scholar", m.outfit); assertEquals("lookalike", m.archetype)
        assertEquals(f.style("calm")!!.tts.rate, m.voiceRate, 0.001f)
        assertEquals("", m.inspiration)   // never "inspired by a real person"
        assertEquals(ForgeChoice(), Forge.applyMentor(f, ForgeChoice(), "elvis"))
    }

    @Test
    fun personaTextFromForgeChoices() {
        val f = real.forge
        val m = MascotDesign(name = "Rex", archetype = "robot", forge = ForgeChoice("stoic", listOf("discipline", "calm"), "stoic"))
        val p = Forge.persona(f, m, real.mentors)
        assertTrue(p, p.contains("Rex") && p.contains("The Stoic") && p.contains("Voice: blunt") && p.contains("Discipline, Calm"))
        assertTrue(p.contains("stylised robot"))
        assertEquals(MascotDesign().persona(), Forge.persona(f, MascotDesign(), real.mentors))   // unshaped -> old persona text
        val sys = PromptBuilder(real).system(
            PromptBuilder.Inputs(m, UserProfile(), emptyList(), DerivedState.EMPTY, SensorSnapshot(1, ctx = CtxBlock("10:00")), "10:00",
                "main", CoachRouter(real.coaches).rosterText(), "112", ""),
        )
        assertTrue(sys.contains("Temperament: stoic"))
        assertTrue(sys.contains("Training, not therapy") && sys.contains("footing, not dependence"))
        assertFalse(Regex("\\{\\{[a-z_]+\\}\\}").containsMatchIn(sys))
    }

    @Test
    fun routerKnowsTiers() {
        val r = CoachRouter(real.coaches)
        assertTrue(r.isMentor("nova") && r.isMentor("main") && !r.isMentor("sleep") && !r.isMentor("safety"))
        assertEquals(listOf("main") + CoachProfile.MENTOR_IDS, r.tier(CoachProfile.TIER_MENTOR).map { it.id })
        assertTrue(r.rosterText().contains("- kade [mentor]: KADE, The Strategist"))
        assertEquals("hale", r.suggest("I keep putting off my tax forms")?.id)
        val h = r.apply("vessa")!!
        assertTrue(h.entering); assertTrue(r.activeText().contains("Stillness lane") && r.activeText().contains("Typical readout"))
        // fallback roster (no tier field) still classifies by id
        assertEquals(CoachProfile.TIER_SPECIALIST, fallback.coaches.first { it.id == "mind" }.tier)
        assertEquals(CoachProfile.TIER_MENTOR, fallback.coaches.first { it.id == "main" }.tier)
    }

    @Test
    fun readoutParsedNormalisedAndClearedWhenDriving() {
        val raw = """{"speak":"Brace.","hud":[],"coach":"nova","mascot":{"emotion":"excited","gesture":"cheer"},"readout":"Reading | Arousal Surging • focus locked · state unstoppable"}"""
        val t = TurnParser.parse(raw, setOf("main", "nova", "safety"))
        assertEquals("nova", t.coach)
        assertEquals("reading · arousal surging · focus locked · state unstoppable", t.readout)
        assertNull(TurnParser.parse("""{"speak":"hi","hud":[],"coach":"main","mascot":{}}""").readout)
        val long = TurnParser.normaliseReadout((listOf("reading") + (0..12).map { "signal number $it" }).joinToString(" · "))!!
        assertTrue(long.length <= 80 && long.startsWith("reading · signal number 0"))
        assertNull(TurnParser.normaliseReadout("   "))
        assertNull(SafetyMonitor.applyDrivingMode(t).readout)
        // salvage path (wrong type elsewhere) keeps the readout
        val s = TurnParser.parse("""{"speak":"x","hud":"oops","coach":"main","mascot":{},"readout":"reading · calm"}""")
        assertEquals("reading · calm", s.readout)
    }

    @Test
    fun hudReadoutAndChromeRules() {
        assertEquals("reading · calm", HudLayout.readoutLine("reading · calm", 2_000, 1_000, urgent = false))
        assertNull(HudLayout.readoutLine("reading · calm", 2_000, 3_000, urgent = false))   // expired
        assertNull(HudLayout.readoutLine("reading · calm", 2_000, 1_000, urgent = true))    // urgent safety wins
        assertEquals("FNIRS · LOCKED", HudLayout.fnirsLabel("good"))
        assertEquals("FNIRS · SEARCHING", HudLayout.fnirsLabel("poor"))
        assertEquals("FNIRS · OFF", HudLayout.fnirsLabel("none"))
        assertNull(HudLayout.fnirsLabel(null))
    }

    @Test
    fun innerGymRepsAccumulate() {
        val p = UserProfile().addRep("calm").addRep("calm", 2).addRep("worth", 99)
        assertEquals(3, p.innerGym["calm"]); assertEquals(10, p.innerGym["worth"])
    }
}
