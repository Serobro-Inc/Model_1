package com.serobro.coach.perception

import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json

/**
 * "This is my keys" / "where did I leave my keys?" (DESIGN section 9). Each taught object keeps a few embeddings
 * (several views) plus the last time and place it was seen. Stored locally and encrypted through [persist];
 * objects only, never faces or people.
 */
@Serializable
data class PersonalObject(
    val name: String,
    val embeddings: List<List<Float>>,
    val lastSeenAt: Long? = null,
    val lastSeenPlace: String? = null,
    val lastSeenScene: List<String> = emptyList(),
)

class PersonalObjectIndex(
    private val threshold: Float = 0.78f,
    private val maxViews: Int = 6,
) {
    private val objects = LinkedHashMap<String, PersonalObject>()

    val all: List<PersonalObject> get() = objects.values.toList()

    fun names(): List<String> = objects.keys.toList()

    fun teach(name: String, emb: FloatArray): PersonalObject {
        val key = normalise(name)
        val prev = objects[key]
        val views = ((prev?.embeddings ?: emptyList()) + listOf(emb.toList())).takeLast(maxViews)
        val o = PersonalObject(key, views, prev?.lastSeenAt, prev?.lastSeenPlace, prev?.lastSeenScene ?: emptyList())
        objects[key] = o
        return o
    }

    fun forget(name: String) = objects.remove(normalise(name)) != null

    /** Best match above the threshold, with its similarity. */
    fun match(emb: FloatArray): Pair<PersonalObject, Float>? {
        var best: PersonalObject? = null
        var bestSim = -1f
        for (o in objects.values) {
            for (v in o.embeddings) {
                if (v.size != emb.size) continue
                val s = Cosine.similarity(v.toFloatArray(), emb)
                if (s > bestSim) { bestSim = s; best = o }
            }
        }
        return best?.takeIf { bestSim >= threshold }?.let { it to bestSim }
    }

    fun markSeen(name: String, at: Long, place: String?, scene: List<String>) {
        val k = normalise(name)
        objects[k]?.let { objects[k] = it.copy(lastSeenAt = at, lastSeenPlace = place, lastSeenScene = scene.take(3)) }
    }

    fun find(name: String): PersonalObject? = objects[normalise(name)]

    fun toJson(): String = json.encodeToString(ListSerializer(PersonalObject.serializer()), all)

    fun load(s: String?) {
        objects.clear()
        if (s.isNullOrBlank()) return
        runCatching { json.decodeFromString(ListSerializer(PersonalObject.serializer()), s) }.getOrNull()?.forEach { objects[it.name] = it }
    }

    companion object {
        private val json = Json { ignoreUnknownKeys = true }

        /** "My Keys" / "the keys" / "keys" -> "keys". */
        fun normalise(n: String): String =
            n.trim().lowercase().removePrefix("my ").removePrefix("the ").removePrefix("our ").trim()

        /** Parses teach / find commands from speech. Returns (command, object name). */
        fun parseCommand(text: String): Pair<String, String>? {
            val t = text.trim().lowercase().trimEnd('.', '!', '?')
            Regex("^(?:this is|these are|remember (?:this|these) (?:as|is|are))\\s+(my .+|our .+)$").find(t)?.let {
                return "teach" to normalise(it.groupValues[1])
            }
            Regex("(?:where (?:did i (?:leave|put)|are|is)|have you seen|find)\\s+(my .+?)$").find(t)?.let {
                return "find" to normalise(it.groupValues[1])
            }
            Regex("^forget (my .+)$").find(t)?.let { return "forget" to normalise(it.groupValues[1]) }
            return null
        }
    }
}

/** Android wrapper: embedder + encrypted persistence. */
class PersonalObjectMemory(
    private val embedder: EmbedderEngine,
    private val read: () -> String?,
    private val persist: (String) -> Unit,
) {
    val index = PersonalObjectIndex().apply { load(read()) }

    fun teach(name: String, bmp: android.graphics.Bitmap): Boolean {
        val e = embedder.embed(centreCrop(bmp)) ?: return false
        index.teach(name, e); persist(index.toJson()); return true
    }

    /** Checks the gaze-centred crop and the full frame; returns names seen now. */
    fun scan(bmp: android.graphics.Bitmap, place: String?, scene: List<String>, nowMs: Long): List<String> {
        if (index.all.isEmpty()) return emptyList()
        val seen = LinkedHashSet<String>()
        for (b in listOf(centreCrop(bmp), bmp)) {
            val e = embedder.embed(b) ?: continue
            index.match(e)?.let { (o, _) -> seen += o.name; index.markSeen(o.name, nowMs, place, scene) }
        }
        if (seen.isNotEmpty()) persist(index.toJson())
        return seen.toList()
    }

    fun forget(name: String) { if (index.forget(name)) persist(index.toJson()) }

    private fun centreCrop(b: android.graphics.Bitmap): android.graphics.Bitmap {
        val s = minOf(b.width, b.height) / 2
        return android.graphics.Bitmap.createBitmap(b, (b.width - s) / 2, (b.height - s) / 2, s, s)
    }
}
