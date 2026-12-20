package com.serobro.coach.speech

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.Locale
import java.util.concurrent.TimeUnit

/** Word timing from the hub TTS (edge-tts WordBoundary), used for avatar lip-sync. */
@Serializable
data class TtsWord(val text: String = "", val offset_ms: Long = 0, val duration_ms: Long = 0)

/** Neural audio for one sentence. */
class TtsAudio(val mp3: ByteArray, val words: List<TtsWord>, val voice: String = "")

/**
 * Sentence streaming (DESIGN 10.3 "speak the first sentence while the rest is generated"). Feed the cumulative speak
 * text as it streams; complete sentences come out once. Pure, unit tested.
 */
class SentenceStreamer(private val minChars: Int = 12) {
    private var emitted = 0
    private var lastFull = ""

    /** New complete sentences in [cumulative] since the last call. */
    fun feed(cumulative: String): List<String> {
        if (!cumulative.startsWith(lastFull.take(emitted))) reset()
        lastFull = cumulative
        val out = ArrayList<String>()
        while (true) {
            val end = nextBoundary(cumulative, emitted) ?: break
            val s = cumulative.substring(emitted, end).trim()
            if (s.length < minChars && end < cumulative.length) {
                // too short to speak alone ("Hi!"): merge with the next sentence unless it is all we have
                val end2 = nextBoundary(cumulative, end) ?: break
                out += cumulative.substring(emitted, end2).trim()
                emitted = end2
                continue
            }
            if (s.isNotEmpty()) out += s
            emitted = end
        }
        return out
    }

    /**
     * Whatever is left to speak once the final text is known: everything if nothing was spoken yet, the unspoken tail
     * if [final] continues what was streamed, or null if the final text diverged (never speak a line twice).
     */
    fun finish(final: String): String? {
        if (emitted == 0) { lastFull = final; return final.trim().ifBlank { null } }
        val prefix = lastFull.take(emitted)
        val rest = if (final.startsWith(prefix)) final.substring(emitted) else null
        emitted = final.length; lastFull = final
        return rest?.trim()?.ifBlank { null }
    }

    fun reset() { emitted = 0; lastFull = "" }

    val hasEmitted: Boolean get() = emitted > 0

    companion object {
        private val ABBR = Regex("(?i)\\b(?:mr|mrs|ms|dr|prof|st|vs|etc|e\\.g|i\\.e|approx|no)\\.$")

        /** Index just after the next sentence end (. ! ? … followed by space + capital/digit/quote), or null. */
        fun nextBoundary(s: String, from: Int): Int? {
            var i = from
            while (i < s.length) {
                val c = s[i]
                if (c == '.' || c == '!' || c == '?' || c == '…') {
                    var j = i + 1
                    while (j < s.length && (s[j] == '.' || s[j] == '!' || s[j] == '?' || s[j] == '"' || s[j] == '\'' || s[j] == ')')) j++
                    if (j < s.length && s[j] == ' ') {
                        var k = j
                        while (k < s.length && s[k] == ' ') k++
                        if (k < s.length && (s[k].isUpperCase() || s[k].isDigit() || s[k] == '"' || s[k] == '\'' || s[k] == '(')) {
                            val head = s.substring(from, j)
                            val dec = c == '.' && i > 0 && s[i - 1].isDigit() && k < s.length && s[k].isDigit()
                            if (!ABBR.containsMatchIn(head) && !dec) return j
                        }
                    }
                    i = j; continue
                }
                i++
            }
            return null
        }
    }
}

/** Portable description of an installed TTS voice (android.speech.tts.Voice fields), so the picker is unit-testable. */
data class VoiceInfo(
    val name: String,
    val locale: Locale,
    val quality: Int,
    val latency: Int,
    val networkRequired: Boolean,
    val notInstalled: Boolean,
)

object VoicePicker {
    // android.speech.tts.Voice constants
    const val QUALITY_VERY_HIGH = 500
    const val QUALITY_HIGH = 400
    const val QUALITY_NORMAL = 300

    /**
     * Best voice for [want]: same language (and country if possible), highest quality, installed, network voices
     * allowed (they are the neural ones on Google TTS) when [allowNetwork], low latency as tie-break, names hinting at
     * neural/wavenet voices preferred. [preferred] = a voice name chosen by the user, used if present.
     */
    fun pick(voices: List<VoiceInfo>, want: Locale, allowNetwork: Boolean = true, preferred: String = "", gender: String? = null): VoiceInfo? {
        if (preferred.isNotBlank()) voices.firstOrNull { it.name == preferred && !it.notInstalled && genderOk(it.name, gender) }?.let { return it }
        val lang = voices.filter { it.locale.language == want.language && !it.notInstalled && (allowNetwork || !it.networkRequired) }
        if (lang.isEmpty()) return null
        return lang.maxWithOrNull(
            // [gender] = the gender of the mentor's body ("F"/"M"): a voice known to be the other gender ranks last
            compareBy<VoiceInfo> { if (genderOk(it.name, gender)) 1 else 0 }
                .thenBy { if (gender != null && guessGender(it.name) == gender) 1 else 0 }
                .thenBy { if (it.locale.country.equals(want.country, true)) 1 else 0 }
                .thenBy { it.quality }
                .thenBy { if (NEURAL_HINT.containsMatchIn(it.name)) 1 else 0 }
                .thenBy { -it.latency }
                .thenBy { if (it.networkRequired) 0 else 1 } // at equal quality prefer local (works offline)
                .thenBy { it.name },
        )
    }

    private val NEURAL_HINT = Regex("(?i)neural|wavenet|studio|journey|natural|-x-[a-z]{3}-network")

    /**
     * Gender of an Android TTS voice from its name: explicit words ("female"/"male") and the Google TTS voice codes
     * (en-us-x-sfg = female, iom/iol = male, ...). null = unknown (not penalised).
     */
    fun guessGender(name: String): String? {
        val n = name.lowercase()
        if ("female" in n || "woman" in n) return "F"
        if (Regex("\\bmale\\b|#male|_male|-male").containsMatchIn(n)) return "M"
        val code = Regex("-x-([a-z]{3})-").find(n)?.groupValues?.get(1) ?: return null
        return GOOGLE_CODES[code]
    }

    private fun genderOk(name: String, gender: String?) = gender == null || guessGender(name).let { it == null || it == gender }

    // Google TTS en-* voice codes (US / GB / AU / IN)
    private val GOOGLE_CODES = mapOf(
        "sfg" to "F", "tpc" to "F", "tpf" to "F", "iob" to "F", "iog" to "F", "gba" to "F", "gbc" to "F", "gbg" to "F",
        "aua" to "F", "auc" to "F", "ena" to "F", "enc" to "F", "ahp" to "F", "cxx" to "F",
        "iom" to "M", "iol" to "M", "tpd" to "M", "gbb" to "M", "gbd" to "M", "rjs" to "M", "aub" to "M", "aud" to "M",
        "end" to "M", "ene" to "M",
    )
}

/**
 * Sero hub neural TTS (sim/server.py POST /api/tts {text, coach, rate?, pitch?} -> {audio_b64, mime, words[]}).
 * rate/pitch are sent as multipliers (the hub converts 0.3..3 to edge-tts "+x%" / "+xHz").
 */
class HubTtsClient(
    private val baseUrl: () -> String,
    /** Hub pairing token (X-Sero-Token); added by [com.serobro.coach.brain.HubAuthInterceptor] only for the hub host. */
    private val token: () -> String = { "" },
    private val client: OkHttpClient = defaultClient(baseUrl, token),
) {
    @Serializable
    private data class Resp(val audio_b64: String = "", val mime: String = "", val words: List<TtsWord> = emptyList(), val voice: String = "")

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    val configured: Boolean get() = baseUrl().isNotBlank()

    @Throws(IOException::class)
    fun synth(text: String, coach: String, rate: Float? = null, pitch: Float? = null): TtsAudio {
        val url = baseUrl().trim().trimEnd('/')
        val body = buildJsonObject {
            put("text", text.take(1000)); put("coach", coach)
            rate?.takeIf { it != 1f }?.let { put("rate", it) }
            pitch?.takeIf { it != 1f }?.let { put("pitch", it) }
        }.toString()
        client.newCall(Request.Builder().url("$url/api/tts").post(body.toRequestBody("application/json".toMediaType())).build()).execute().use { r ->
            if (!r.isSuccessful) throw IOException("hub tts HTTP ${r.code}")
            val p = json.decodeFromString(Resp.serializer(), r.body?.string().orEmpty())
            if (p.audio_b64.isBlank()) throw IOException("hub tts: no audio")
            return TtsAudio(java.util.Base64.getDecoder().decode(p.audio_b64), p.words, p.voice)
        }
    }

    companion object {
        fun defaultClient(hubUrl: () -> String = { "" }, token: () -> String = { "" }): OkHttpClient = OkHttpClient.Builder()
            .addInterceptor(com.serobro.coach.brain.HubAuthInterceptor(hubUrl, token))
            .connectTimeout(4, TimeUnit.SECONDS).readTimeout(20, TimeUnit.SECONDS).build()
    }
}
