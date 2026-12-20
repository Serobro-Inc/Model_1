package com.serobro.coach

import com.serobro.coach.memory.KnowledgeLibrary
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

class KnowledgeLibraryTests {
    private fun lib(): KnowledgeLibrary {
        val root = Files.createTempDirectory("sero_kn").toFile()
        val d = File(root, "test-book").apply { mkdirs() }
        File(d, "meta.json").writeText("""{"id":"test-book","title":"Test Manual","pages":3}""")
        File(d, "chunks.jsonl").writeText(listOf(
            """{"i":0,"page":1,"section":"Panic Disorder","text":"A. Recurrent unexpected panic attacks. B. At least one attack followed by 1 month of persistent worry about additional panic attacks."}""",
            """{"i":1,"page":2,"section":"Insomnia Disorder","text":"A. Dissatisfaction with sleep quantity or quality. C. At least 3 nights per week. D. Present for at least 3 months."}""",
            """{"i":2,"page":3,"section":"Classification","text":"300.01 (F41.0) Panic Disorder (208) 307.42 (F51.01) Insomnia Disorder (362)"}""",
        ).joinToString("\n"))
        return KnowledgeLibrary(root).load()
    }

    @Test fun findsCriteriaPageNotCodeList() {
        val h = lib().search("how long does worry last after a panic attack")
        assertEquals(1, h.first().page)
    }

    @Test fun aliasesExpandEverydayWords() {
        assertEquals(2, lib().search("insomnia symptoms").first().page)
        assertTrue(KnowledgeLibrary.expand("ADHD signs").contains("attention deficit"))
    }

    @Test fun lookupFormatsCitedPassages() {
        val out = lib().lookup(buildJsonObject { put("query", JsonPrimitive("panic attack")) })
        assertTrue(out, out.contains("[Test Manual, p.1 - Panic Disorder]"))
        val empty = KnowledgeLibrary(Files.createTempDirectory("sero_kn0").toFile()).load()
        assertTrue(empty.lookup(buildJsonObject { put("query", JsonPrimitive("x")) }).startsWith("No reference books"))
    }
}
