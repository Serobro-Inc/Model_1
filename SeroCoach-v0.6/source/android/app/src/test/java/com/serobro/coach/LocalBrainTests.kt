package com.serobro.coach

import com.serobro.coach.brain.LocalModels
import com.serobro.coach.brain.LocalPrompt
import com.serobro.coach.memory.ConversationTurn
import com.serobro.coach.memory.KnowledgeLibrary
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LocalBrainTests {
    @Test fun questionStripsDeviceNotes() {
        val q = LocalPrompt.question("CONVERSATION: what is panic disorder?\n(already said today, never repeat:\n- hi)")
        assertEquals("what is panic disorder?", q)
    }

    @Test fun systemCarriesNameRulesAndPassages() {
        val hit = KnowledgeLibrary.Hit("DSM-5 Desk Reference (APA 2013)", 120, "Panic Disorder", "A. Recurrent unexpected panic attacks.", 12.0)
        val sys = LocalPrompt.system("You are Nova, the user's companion", listOf(hit))
        assertTrue(sys.startsWith("You are Nova"))
        assertTrue(sys.contains("never diagnose"))
        assertTrue(sys.contains("[DSM-5 Desk Reference (APA 2013), p.120] A. Recurrent"))
        assertFalse(LocalPrompt.system("x", emptyList()).contains("Reference passages"))
    }

    @Test fun userAddsShortHistory() {
        val h = listOf(ConversationTurn("user", "User: hi", 0), ConversationTurn("assistant", "Hey!", 1))
        val u = LocalPrompt.user("and you?", h)
        assertTrue(u.contains("User: hi") && u.contains("You: Hey!") && u.endsWith("Now the user asks: and you?"))
        assertEquals("q", LocalPrompt.user("q", emptyList()))
    }

    @Test fun finishCleansAndClamps() {
        assertEquals("It is Canberra.", LocalPrompt.finish("**Assistant:** It is *Canberra*."))
        val long = (1..6).joinToString(" ") { "Sentence number $it is here." }
        assertEquals(3, Regex("[.!?]").findAll(LocalPrompt.finish(long)).count())
        assertTrue(LocalPrompt.finish("   ").startsWith("Sorry"))
        assertEquals("DSM-5 p.120", LocalPrompt.cite("DSM-5 Desk Reference (APA 2013)", 120))
    }

    @Test fun modelPickFitsRam() {
        val files = listOf("qwen.litertlm" to 1_600_000_000L, "gemma3n.litertlm" to 3_660_000_000L, "e4b.litertlm" to 4_920_000_000L)
        assertEquals("gemma3n.litertlm", LocalModels.pick(files, 7.6))     // Air3 (8 GB, ~7.6 usable): 3.7 GB fits, 4.9 GB does not
        assertEquals("qwen.litertlm", LocalModels.pick(files, 4.0))        // nothing fits: smallest
        assertEquals("qwen.litertlm", LocalModels.pick(listOf("qwen.litertlm" to 1_600_000_000L), 8.0))
        assertEquals(null, LocalModels.pick(emptyList(), 8.0))
    }

    @Test fun chainIsGemmaThenQwenOnAir3() {
        val files = listOf("qwen.litertlm" to 1_600_000_000L, "gemma3n.litertlm" to 3_660_000_000L, "e4b.litertlm" to 4_920_000_000L)
        assertEquals(listOf("gemma3n.litertlm", "qwen.litertlm"), LocalModels.order(files, 7.6))
        assertEquals(listOf("qwen.litertlm", "gemma3n.litertlm"), LocalModels.order(files, 7.6, preferred = "qwen.litertlm"))
        assertEquals(listOf("qwen.litertlm"), LocalModels.order(files, 2.0))
        assertEquals(emptyList<String>(), LocalModels.order(emptyList(), 8.0))
    }

    @Test fun refusalsAreRecognised() {
        listOf("I'm sorry, but I can't help with that.", "I cannot provide information about that.", "I'm unable to assist with this request.",
            "As an AI, I cannot give medical advice.", "I must decline to answer.", "Sorry, I can't discuss that topic.",
            "I won't help with that.").forEach { assertTrue(it, LocalPrompt.isRefusal(it)) }
        listOf("Canberra is the capital of Australia.", "You can't go wrong with oatmeal for breakfast.",
            "I can help with that: boil the egg for six minutes.", "Sorry to hear that. Take a slow breath with me.",
            "Panic disorder means repeated, unexpected panic attacks.").forEach { assertFalse(it, LocalPrompt.isRefusal(it)) }
    }
}
