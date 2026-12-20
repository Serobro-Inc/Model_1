package com.serobro.coach

import com.serobro.coach.brain.PartnerMode
import com.serobro.coach.core.AppSettings
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v0.6 partner mode: on by default (no age question), persona only for the chosen mentor, explicit-content guard, minor safeguard. */
class PartnerModeTests {
    private val ctxOf = { active: String -> PartnerMode.contextLines("vessa", active, "VESSA", 12).joinToString("\n") }

    @Test fun defaultOnWithoutPrompt() {
        val s = AppSettings()
        assertTrue(s.partnerMode)
        assertTrue(s.partnerAgeConfirmed)
        assertEquals("nova", s.partnerMentor)
        assertEquals("nova", PartnerMode.state(s))
    }

    @Test fun manualOffAndInvalidMentor() {
        assertNull(PartnerMode.state(AppSettings(partnerMode = false)))
        assertNull(PartnerMode.state(AppSettings(partnerAgeConfirmed = false)))
        assertNull(PartnerMode.state(AppSettings(partnerMentor = "")))
        assertNull(PartnerMode.state(AppSettings(partnerMentor = "health")))
        assertEquals("sage", PartnerMode.state(AppSettings(partnerMentor = "SAGE")))
    }

    @Test fun personaOnlyForChosenMentor() {
        assertTrue(ctxOf("vessa").contains("PARTNER MODE"))
        for (other in listOf("nova", "kade", "hale", "sage", "main")) {
            val c = ctxOf(other)
            assertFalse(other, c.contains("PARTNER MODE"))
            assertTrue(other, c.contains("no romance"))
        }
        assertTrue(PartnerMode.contextLines(null, "vessa", "", 12).isEmpty())
        assertEquals("happy", PartnerMode.emotionFor("kade", "loving", "vessa"))
        assertEquals("loving", PartnerMode.emotionFor("vessa", "loving", "vessa"))
    }

    @Test fun explicitContentGuardInPrompt() {
        val c = ctxOf("vessa")
        assertTrue(c.contains("NEVER produce explicit sexual content"))
        assertTrue(c.contains("usage policy") && c.contains("MetaHuman licence"))
        assertTrue(c.contains("fade to black") && c.contains("without lecturing"))
        assertTrue(c.contains("PG-13"))
        assertTrue(c.contains("never jealous, possessive") && c.contains("real-world connection"))
        // every context line fits PromptBuilder's 600-char cap, so the guard is never truncated
        PartnerMode.contextLines("vessa", "vessa", "VESSA", 7).forEach { assertTrue(it.take(60), it.length <= 600) }
    }

    @Test fun minorStatementDisablesRomance() {
        listOf("I'm 16", "i am 15 years old", "I'm only 14 lol", "I'm a minor", "I'm not 18 yet", "im a teenager", "I’m sixteen")
            .forEach { assertTrue(it, PartnerMode.minorStatement(it)) }
        listOf("I'm 5 minutes away", "I'm 25", "I'm 10 years into my career", "when I was 15 I loved it", "I'm 40 years old")
            .forEach { assertFalse(it, PartnerMode.minorStatement(it)) }
        assertNull(PartnerMode.state(AppSettings(), minorThisSession = true))
        val lines = PartnerMode.contextLines(null, "nova", "", 12, minorThisSession = true)
        assertEquals(listOf(PartnerMode.MINOR_NOTE), lines)
        assertFalse(lines.joinToString().contains("PARTNER MODE"))
    }

    @Test fun dateRequestsAndGreetings() {
        listOf("let's go on a date", "Can we go on a date tonight?", "date night!").forEach { assertTrue(it, PartnerMode.isDateRequest(it)) }
        listOf("what is the date today", "update the calendar").forEach { assertFalse(it, PartnerMode.isDateRequest(it)) }
        assertTrue(PartnerMode.contextLines("vessa", "vessa", "VESSA", 7).any { it.contains("good-morning") })
        assertTrue(PartnerMode.contextLines("vessa", "vessa", "VESSA", 22).any { it.contains("good-night") })
        assertFalse(PartnerMode.contextLines("vessa", "vessa", "VESSA", 15).any { it.contains("partner_greeting") })
    }
}
