package com.serobro.coach.memory

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject
import java.io.File
import kotlin.math.ln

/**
 * v0.4 reference library on the device (parity with sim/knowledge.py): books imported on the PC
 * (python sim/knowledge.py add book.pdf) and pushed with scripts/push_library.ps1 into filesDir/knowledge/<id>/{meta.json,chunks.jsonl}.
 * BM25 over page chunks, lay-term aliases, code-list penalty, section-heading boost. Used by the lookup_reference tool in Direct mode
 * (Hub mode gets it from the PC). Nothing leaves the device except the few passages shown to the model for a question.
 */
class KnowledgeLibrary(private val root: File) {
    data class Chunk(val book: String, val page: Int, val section: String, val text: String)
    data class Hit(val book: String, val page: Int, val section: String, val text: String, val score: Double)

    var titles: List<String> = emptyList(); private set
    private var chunks: List<Chunk> = emptyList()
    private var tf: List<Map<String, Int>> = emptyList()
    private var lens: IntArray = IntArray(0)
    private var df: Map<String, Int> = emptyMap()
    private var quality: DoubleArray = DoubleArray(0)
    private var avg = 1.0

    val isEmpty: Boolean get() = chunks.isEmpty()

    fun load(): KnowledgeLibrary {
        val books = mutableListOf<String>()
        val cs = mutableListOf<Chunk>()
        root.listFiles()?.sortedBy { it.name }?.forEach { d ->
            val meta = runCatching { Json.parseToJsonElement(File(d, "meta.json").readText()).jsonObject }.getOrNull() ?: return@forEach
            val title = meta["title"]?.jsonPrimitive?.contentOrNull ?: d.name
            val f = File(d, "chunks.jsonl")
            if (!f.isFile) return@forEach
            books += title
            f.forEachLine { line ->
                if (line.isBlank()) return@forEachLine
                val o = runCatching { Json.parseToJsonElement(line).jsonObject }.getOrNull() ?: return@forEachLine
                cs += Chunk(title, o["page"]?.jsonPrimitive?.intOrNull ?: 0, o["section"]?.jsonPrimitive?.contentOrNull.orEmpty(),
                    o["text"]?.jsonPrimitive?.contentOrNull.orEmpty())
            }
        }
        val tfs = ArrayList<Map<String, Int>>(cs.size)
        val ls = IntArray(cs.size)
        val dfs = HashMap<String, Int>()
        cs.forEachIndexed { i, c ->
            val toks = tokens(c.section + " " + c.text)
            val m = HashMap<String, Int>()
            toks.forEach { m[it] = (m[it] ?: 0) + 1 }
            m.keys.forEach { dfs[it] = (dfs[it] ?: 0) + 1 }
            tfs += m; ls[i] = toks.size
        }
        titles = books; chunks = cs; tf = tfs; lens = ls; df = dfs
        quality = DoubleArray(cs.size) { 1.0 / (1 + 6.0 * CODE.findAll(cs[it].text).count() / maxOf(1, cs[it].text.split(' ').size)) }
        avg = if (ls.isNotEmpty()) ls.average() else 1.0
        return this
    }

    fun search(query: String, n: Int = 3, k1: Double = 1.4, b: Double = 0.75, sectionBoost: Double = 1.6): List<Hit> {
        val q = tokens(expand(query)).distinct()
        if (q.isEmpty() || chunks.isEmpty()) return emptyList()
        val total = chunks.size
        val idf = q.associateWith { t -> val d = df[t] ?: 0; ln(1 + (total - d + 0.5) / (d + 0.5)) }
        val scored = ArrayList<Pair<Double, Int>>()
        for (j in chunks.indices) {
            var s = 0.0
            for (t in q) {
                val f = tf[j][t] ?: continue
                s += idf.getValue(t) * f * (k1 + 1) / (f + k1 * (1 - b + b * lens[j] / avg))
            }
            if (s > 0) {
                s *= quality[j]
                val sec = tokens(chunks[j].section).toSet()
                s *= 1 + (sectionBoost - 1) * (sec.intersect(q.toSet()).size.toDouble() / q.size)
                scored += s to j
            }
        }
        scored.sortByDescending { it.first }
        val seen = HashSet<String>()
        val out = ArrayList<Hit>()
        for ((s, j) in scored) {
            val c = chunks[j]
            if (!seen.add(c.book + "#" + c.page)) continue
            out += Hit(c.book, c.page, c.section, c.text, s)
            if (out.size >= n) break
        }
        return out
    }

    /** Tool result text for lookup_reference (same format as the PC hub). */
    fun lookup(input: JsonObject): String {
        val q = input["query"]?.jsonPrimitive?.contentOrNull?.replace(Regex("\\s+"), " ")?.trim()?.take(300).orEmpty()
        if (q.isEmpty()) return "Error: empty query"
        if (isEmpty) return "No reference books are imported yet. Answer from your own knowledge or web_search."
        val n = (input["n"]?.jsonPrimitive?.intOrNull ?: 3).coerceIn(1, 6)
        val hits = search(q, n)
        if (hits.isEmpty()) return "No matching passage in the library for \"$q\"."
        return "REFERENCE PASSAGES (user library):\n" + hits.joinToString("\n\n") { h ->
            val t = if (h.text.length <= 1200) h.text else h.text.take(1200).substringBeforeLast(' ') + " ..."
            "[${h.book}, p.${h.page}${if (h.section.isNotEmpty()) " - " + h.section else ""}]\n$t"
        }
    }

    companion object {
        const val TOOL_NAME = "lookup_reference"

        /** Same definition as sim/brain.py KNOWLEDGE_TOOL. */
        val TOOL_DEF: JsonObject = buildJsonObject {
            put("name", TOOL_NAME)
            put("description", "Search the user's own reference library (books / PDFs they imported, e.g. a clinical manual) and return the " +
                "best matching passages with book and page. Use it first for questions those books cover; answer from the passages in 1-2 plain " +
                "sentences (never read book names or page numbers aloud; cite as one HUD tip like \"DSM-5 p.169\"). Never diagnose anyone.")
            put("eager_input_streaming", true)
            putJsonObject("input_schema") {
                put("type", "object"); put("additionalProperties", false)
                put("required", kotlinx.serialization.json.buildJsonArray { add(kotlinx.serialization.json.JsonPrimitive("query")) })
                putJsonObject("properties") {
                    putJsonObject("query") { put("type", "string"); put("description", "Key terms, e.g. \"panic disorder criteria\".") }
                    putJsonObject("n") { put("type", "integer"); put("minimum", 1); put("maximum", 6) }
                }
            }
        }

        private val STOP = ("a an and are as at be by for from has have in into is it its of on or that the this to was were will with " +
            "not no nor but if then than so such can may must should would could do does did i you he she they we me my your our their " +
            "what which who whom how when where why also other more most any all each one two three per via e.g i.e etc").split(' ').toSet()
        private val WORD = Regex("[a-z0-9]+(?:'[a-z]+)?")
        private val CODE = Regex("\\b(?:[VZ]?\\d{2,3}\\.\\d{1,2}|[A-Z]\\d{2}(?:\\.\\d{1,3})?)\\b|\\(\\d{2,3}\\)")
        private val SUFFIXES = listOf("ations", "ation", "ions", "ion", "ives", "ive", "ings", "ing", "ness", "ities", "ity", "ies", "ied",
            "ers", "er", "es", "ed", "ly", "s")
        val ALIASES = mapOf(
            "adhd" to "attention deficit hyperactivity", "add" to "attention deficit", "ocd" to "obsessive compulsive",
            "ptsd" to "posttraumatic stress", "gad" to "generalized anxiety", "bpd" to "borderline personality", "asd" to "autism spectrum",
            "autism" to "autism spectrum", "autistic" to "autism spectrum", "depression" to "depressive major", "depressed" to "depressive major",
            "bipolar" to "bipolar manic", "anorexia" to "anorexia nervosa", "bulimia" to "bulimia nervosa", "binge" to "binge eating",
            "insomnia" to "insomnia sleep", "nightmares" to "nightmare", "dementia" to "major neurocognitive", "alzheimers" to "alzheimer neurocognitive",
            "alcoholism" to "alcohol use", "addiction" to "use disorder", "addicted" to "use disorder", "schizophrenic" to "schizophrenia",
            "psychosis" to "psychotic", "phobia" to "phobia specific", "tourette" to "tourette tic", "tics" to "tic",
            "dyslexia" to "specific learning reading", "symptoms" to "criteria", "signs" to "criteria", "diagnosed" to "criteria",
            "diagnose" to "criteria", "last" to "duration", "long" to "duration")

        fun stem(w: String): String {
            for (s in SUFFIXES) if (w.length > s.length + 3 && w.endsWith(s)) return w.dropLast(s.length)
            return w
        }

        fun tokens(text: String): List<String> =
            WORD.findAll(text.lowercase()).map { it.value }.filter { it !in STOP && it.length > 1 }.map(::stem).toList()

        fun expand(query: String): String {
            val low = query.lowercase()
            val extra = ALIASES.filter { (k, _) -> Regex("(?<![a-z])" + Regex.escape(k) + "(?![a-z])").containsMatchIn(low) }.values
            return if (extra.isEmpty()) query else query + " " + extra.joinToString(" ")
        }
    }
}
