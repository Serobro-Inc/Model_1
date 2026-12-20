package com.serobro.coach.brain

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.floatOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive

/* Data classes matching shared/schema/turn.schema.json (DESIGN section 5). */

@Serializable
data class Point(val x: Float, val y: Float) {
    fun clamped() = Point(x.coerceIn(0f, 1f), y.coerceIn(0f, 1f))
}

@Serializable
data class HudItem(
    val kind: String = "card",
    val text: String = "",
    val anchor: Point? = null,
)

@Serializable
data class MascotCue(
    val emotion: String = "calm",
    val gesture: String = "none",
    @SerialName("point_at") val pointAt: Point? = null,
)

@Serializable
data class ExerciseCue(val type: String, val secs: Int = 60)

@Serializable
data class RememberItem(val kind: String = "fact", val text: String)

@Serializable
data class SafetyCue(val level: String, val reason: String = "")

/** A web page the coach used for its answer (DESIGN 10.1 sources chip). */
@Serializable
data class Source(val title: String = "", val url: String = "")

@Serializable
data class Turn(
    val speak: String = "",
    val hud: List<HudItem> = emptyList(),
    val coach: String = "main",
    val mascot: MascotCue = MascotCue(),
    val exercise: ExerciseCue? = null,
    val remember: List<RememberItem> = emptyList(),
    @SerialName("followup_s") val followupS: Int? = null,
    val safety: SafetyCue? = null,
    /** Optional HUD state readout under the mentor, e.g. "reading · focus rising · load climbing · state dialed-in" (<= 80 chars). */
    val readout: String? = null,
    /** Pages used for the answer (web_search / fetch_page), max 3; shown as a small HUD "source" chip. */
    val sources: List<Source> = emptyList(),
    /**
     * v0.6 explainer animation: a small scene of everyday objects (coach_system / sim/visual_spec.py). Kept as raw JSON:
     * the WebView page (visual.js) validates and clamps every field before drawing, so nothing in it can run as code.
     */
    val visual: JsonObject? = null,
) {
    val isSilent: Boolean get() = speak.isBlank() && hud.isEmpty()

    companion object {
        val SILENT = Turn()
    }
}

/**
 * Lenient parser for the model's turn JSON: strips markdown fences, finds the first balanced {...} object
 * (string-aware), decodes with unknown keys ignored, then normalises enums/limits to the schema so a slightly
 * off answer still drives the HUD safely. Plain prose (no JSON at all) becomes a speak-only turn.
 */
object TurnParser {
    private val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
        explicitNulls = false
    }

    val HUD_KINDS = setOf("card", "tip", "step", "breath", "checklist", "label")
    val EMOTIONS = setOf("happy", "calm", "concerned", "excited", "thinking", "proud", "playful", "shy", "loving")   // shy/loving: partner mode
    val GESTURES = setOf("wave", "point", "thumbs", "nod", "breathe", "cheer", "none")
    val EXERCISES = setOf("box_breathing", "4_7_8", "grounding_54321", "reframe", "gratitude", "walk_break", "stretch", "posture")
    val REMEMBER_KINDS = setOf("goal", "preference", "fact", "win", "avoid")
    val SAFETY_LEVELS = setOf("info", "caution", "urgent")

    fun stripFences(s: String): String {
        val t = s.trim()
        val fence = Regex("```(?:json|JSON)?\\s*([\\s\\S]*?)```")
        return fence.find(t)?.groupValues?.get(1)?.trim() ?: t
    }

    /** First balanced JSON object in [s], aware of strings and escapes; null if none. */
    fun firstObject(s: String): String? {
        var start = -1
        var depth = 0
        var inStr = false
        var esc = false
        for (i in s.indices) {
            val c = s[i]
            if (inStr) {
                when {
                    esc -> esc = false
                    c == '\\' -> esc = true
                    c == '"' -> inStr = false
                }
                continue
            }
            when (c) {
                '"' -> if (start >= 0) inStr = true
                '{' -> { if (depth == 0) start = i; depth++ }
                '}' -> if (depth > 0) {
                    depth--
                    if (depth == 0 && start >= 0) return s.substring(start, i + 1)
                }
            }
        }
        return null
    }

    fun parse(raw: String, knownCoaches: Set<String> = emptySet()): Turn {
        val body = stripFences(raw)
        val obj = firstObject(body) ?: firstObject(raw)
        if (obj == null) {
            val text = body.trim().take(400)
            return Turn(speak = text)
        }
        val turn = try {
            json.decodeFromString(Turn.serializer(), obj)
        } catch (e: Exception) {
            salvage(obj) ?: return Turn(speak = "")
        }
        return normalise(turn, knownCoaches)
    }

    /** Field-by-field decode for objects where one field has the wrong type. */
    private fun salvage(obj: String): Turn? {
        val el = try {
            json.parseToJsonElement(obj) as? JsonObject
        } catch (e: Exception) {
            null
        } ?: return null
        fun <T> field(name: String, f: (JsonElement) -> T): T? = el[name]?.let { runCatching { f(it) }.getOrNull() }
        return Turn(
            speak = field("speak") { (it as JsonPrimitive).content } ?: "",
            hud = field("hud") { json.decodeFromJsonElement<List<HudItem>>(it) } ?: emptyList(),
            coach = field("coach") { (it as JsonPrimitive).content } ?: "main",
            mascot = field("mascot") { json.decodeFromJsonElement<MascotCue>(it) } ?: MascotCue(),
            exercise = field("exercise") { json.decodeFromJsonElement<ExerciseCue>(it) },
            remember = field("remember") { json.decodeFromJsonElement<List<RememberItem>>(it) } ?: emptyList(),
            followupS = field("followup_s") { it.jsonPrimitive.intOrNull ?: it.jsonPrimitive.floatOrNull?.toInt() },
            safety = field("safety") { json.decodeFromJsonElement<SafetyCue>(it) },
            readout = field("readout") { (it as JsonPrimitive).content },
            sources = field("sources") { json.decodeFromJsonElement<List<Source>>(it) } ?: emptyList(),
            visual = field("visual") { it as? JsonObject },
        )
    }

    /** A visual is kept only if it has something to draw and is small (the page clamps the rest). */
    fun normaliseVisual(v: JsonObject?): JsonObject? {
        if (v == null) return null
        val objs = (v["objects"] as? kotlinx.serialization.json.JsonArray)?.size ?: 0
        val charts = (v["charts"] as? kotlinx.serialization.json.JsonArray)?.size ?: 0
        if (objs + charts == 0) return null
        return if (v.toString().length > 12_000) null else v
    }

    /** Readout line: lowercase, ' · ' separators, whole segments trimmed to <= 80 chars; blank -> null. */
    fun normaliseReadout(r: String?, maxLen: Int = 80): String? {
        if (r == null) return null
        var t = r.replace(Regex("\\s+"), " ").trim().trim('"').lowercase()
        t = t.replace(Regex("\\s*[·|•]\\s*"), " · ")
        if (t.isBlank() || t == "null") return null
        if (t.length > maxLen) {
            val parts = t.split(" · ").toMutableList()
            while (parts.size > 1 && parts.joinToString(" · ").length > maxLen) parts.removeAt(parts.size - 1)
            t = parts.joinToString(" · ").take(maxLen).trimEnd(' ', '·')
        }
        return t.ifBlank { null }
    }

    fun normalise(t: Turn, knownCoaches: Set<String>): Turn {
        val coach = when {
            t.coach.isBlank() -> "main"
            knownCoaches.isNotEmpty() && t.coach !in knownCoaches -> "main"
            else -> t.coach
        }
        val hud = t.hud.filter { it.text.isNotBlank() }.take(3).map {
            HudItem(if (it.kind in HUD_KINDS) it.kind else "card", it.text.trim().take(80), it.anchor?.clamped())
        }
        val mascot = MascotCue(
            if (t.mascot.emotion in EMOTIONS) t.mascot.emotion else "calm",
            if (t.mascot.gesture in GESTURES) t.mascot.gesture else "none",
            t.mascot.pointAt?.clamped(),
        )
        val ex = t.exercise?.takeIf { it.type in EXERCISES }?.let { it.copy(secs = it.secs.coerceIn(10, 1800)) }
        val rem = t.remember.filter { it.text.isNotBlank() }.take(3).map {
            RememberItem(if (it.kind in REMEMBER_KINDS) it.kind else "fact", it.text.trim().take(160))
        }
        val fu = t.followupS?.coerceIn(30, 86400)
        val safety = t.safety?.takeIf { it.level in SAFETY_LEVELS }?.let { it.copy(reason = it.reason.take(200)) }
        val sources = t.sources.filter { it.url.startsWith("http://") || it.url.startsWith("https://") }
            .distinctBy { it.url }.take(3).map { Source(it.title.trim().take(80), it.url.trim().take(500)) }
        return Turn(t.speak.trim().take(400), hud, coach, mascot, ex, rem, fu, safety, normaliseReadout(t.readout), sources, normaliseVisual(t.visual))
    }
}
