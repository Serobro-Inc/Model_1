package com.serobro.coach

import com.serobro.coach.brain.CoachRouter
import com.serobro.coach.brain.PartnerMode
import com.serobro.coach.core.AssetReader
import com.serobro.coach.core.PromptAssets
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Router / HUD hand-off sync: a coach forced before the reply (date request, partner greeting) still reaches the HUD. */
class RouterHandoffTests {
    private val shared: File? = listOf("../../shared/prompts", "../shared/prompts", "C:/Temp/serocoach/shared/prompts")
        .map { File(it) }.firstOrNull { File(it, "coaches.json").isFile }
    private val assets = PromptAssets(AssetReader { p -> shared?.let { File(it, p) }?.takeIf { it.isFile }?.readText() })

    @Test fun forcedCoachIsReportedWithTheReply() {
        val r = CoachRouter(assets.coaches) { "Sero" }
        assertNotNull(r.force("nova"))
        assertEquals("nova", r.activeId)
        // the model confirms nova: the hand-off made by force() is handed to the HUD now (was null -> no look/pop-in)
        val h = r.apply("nova")
        assertNotNull(h)
        assertEquals("nova", h!!.to)
        assertTrue(h.entering)
        // reported once only
        assertNull(r.apply("nova"))
    }

    @Test fun forcedCoachOverriddenByModel() {
        val r = CoachRouter(assets.coaches) { "Sero" }
        r.force("nova")
        val h = r.apply("main")
        assertEquals("main", h!!.to)
        assertFalse(h.entering)
        assertNull(r.apply("main"))
    }

    @Test fun mascotNamedAsPartnerStaysMain() {
        val r = CoachRouter(assets.coaches) { "NOVA" }
        assertTrue(r.isMascot("nova"))
        assertFalse(r.isMascot("main"))
        assertNull(r.force("nova"))
        assertEquals("main", r.activeId)
        assertNull(r.apply("nova"))
        // the engine treats "main" as the partner here, so the companion gets the persona and keeps romantic expressions
        val partner = "nova"
        val active = if (r.activeId == "main" && r.isMascot(partner)) partner else r.activeId
        assertTrue(PartnerMode.contextLines(partner, active, "NOVA", 12).joinToString("\n").contains("PARTNER MODE"))
        assertFalse(PartnerMode.contextLines(partner, r.activeId, "NOVA", 12).joinToString("\n").contains("PARTNER MODE"))
    }
}
