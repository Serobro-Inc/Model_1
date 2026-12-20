package com.serobro.coach.hud

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

/**
 * Live mentor on the hub PC (2026-12-06, sim/live_mentor.py): Unreal renders NOVA live (voice-driven face, mood) and
 * Pixel Streams her to the page (cinema.js setLive). This client asks the hub whether that is up and forwards each sentence's
 * voice, the reply's mood and "stop". The page plays the same audio [Status.delayMs] later so the voice meets the streamed lips.
 * Blocking calls: run them off the main thread. Every failure means "not live" (the normal on-glasses avatar keeps working).
 */
class LiveMentorClient(
    private val hubUrl: () -> String,
    token: () -> String = { "" },
    private val http: OkHttpClient = OkHttpClient.Builder()
        .addInterceptor(com.serobro.coach.brain.HubAuthInterceptor(hubUrl, token))
        .connectTimeout(2, TimeUnit.SECONDS).readTimeout(8, TimeUnit.SECONDS).build(),
) {
    /** Heights (cm) the streamed frame spans at the mentor + its pixel size: the page scales the keyed stream with them. */
    @Serializable
    data class Frame(val topZ: Float = 205f, val bottomZ: Float = -16f, val res: List<Int> = listOf(608, 1080))

    @Serializable
    data class Status(
        val active: Boolean = false, val ss: String = "", val delay_ms: Long = 380,
        /** framing in use now ("full" / "close"; one stream serves every viewer) and the size of each */
        val frame: String = "full", val frames: Map<String, Frame> = emptyMap(),
    )

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private fun base() = hubUrl().trim().trimEnd('/')
    val configured: Boolean get() = base().isNotBlank()

    fun status(): Status = try {
        if (!configured) Status() else
            http.newCall(Request.Builder().url(base() + "/api/live/status").get().build()).execute().use { r ->
                if (!r.isSuccessful) Status() else json.decodeFromString(Status.serializer(), r.body?.string().orEmpty())
            }
    } catch (e: Exception) { Status() }

    private fun post(path: String, body: String): Boolean = try {
        http.newCall(Request.Builder().url(base() + "/api/live/" + path).post(body.toRequestBody("application/json".toMediaType())).build())
            .execute().use { it.isSuccessful }
    } catch (e: Exception) { false }

    /** Queues one sentence (mp3 bytes) on the live face. */
    fun say(mp3: ByteArray): Boolean =
        post("say", buildJsonObject { put("audio_b64", android.util.Base64.encodeToString(mp3, android.util.Base64.NO_WRAP)) }.toString())

    fun mood(emotion: String): Boolean = post("mood", buildJsonObject { put("emotion", emotion) }.toString())
    fun stop(): Boolean = post("stop", "{}")
    /** "full" = head to feet (the glasses: tilt the head to see her whole body). */
    fun frame(name: String): Boolean = post("frame", buildJsonObject { put("name", name); put("client", "glasses") }.toString())
}
