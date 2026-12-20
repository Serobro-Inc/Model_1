package com.serobro.coach.brain

import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.flowOn
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put
import okhttp3.Call
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * "Hub mode" (DESIGN 11 compute split): the whole turn is delegated to the Sero hub (sim/server.py on a PC/phone)
 * via POST {hub}/api/turn. The hub owns the prompt, history, web tools, anti-repeat guard and model key, so the glasses
 * only send the sensor snapshot + one camera frame and read the NDJSON stream:
 *   {"status": "..."} | {"partial_speak": "..."} | {"status":"rephrasing","partial_reset":true} | {"turn": {...}, "meta": {...}}
 *   | {"error": "...", "turn": {...}}
 * The JSON request fields match run_turn() in sim/server.py.
 */
class HubCoachBrain(
    private val baseUrl: () -> String,
    private val knownCoaches: () -> Set<String> = { emptySet() },
    /** Hub pairing token (X-Sero-Token); added by [HubAuthInterceptor] only for the hub host. */
    private val token: () -> String = { "" },
    private val client: OkHttpClient = defaultClient(baseUrl, token),
) : CoachBrain {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    override fun run(req: TurnRequest): Flow<BrainEvent> = callbackFlow {
        val hub = req.hub
        val url = baseUrl().trim().trimEnd('/')
        if (hub == null || url.isBlank()) {
            trySend(BrainEvent.Failed("Hub URL not set", false)); close(); return@callbackFlow
        }
        var call: Call? = null
        val worker = Thread {
            try {
                val c = client.newCall(
                    Request.Builder().url("$url/api/turn").header("accept", "application/x-ndjson")
                        .post(buildBody(req, hub).toRequestBody("application/json".toMediaType())).build(),
                )
                call = c
                c.execute().use { resp ->
                    if (!resp.isSuccessful) {
                        trySend(BrainEvent.Failed("hub HTTP ${resp.code}", resp.code >= 500)); return@Thread
                    }
                    val src = resp.body?.source() ?: run { trySend(BrainEvent.Failed("hub: empty response", true)); return@Thread }
                    var regenerated = false
                    var gotTurn = false
                    while (!src.exhausted()) {
                        val line = src.readUtf8Line() ?: break
                        val ev = parseLine(line) ?: continue
                        if (ev is BrainEvent.PartialReset) regenerated = true
                        if (ev is BrainEvent.Done) { gotTurn = true; trySend(ev.copy(regenerated = ev.regenerated || regenerated)); break }
                        trySend(ev)
                    }
                    if (!gotTurn) trySend(BrainEvent.Failed("hub: stream ended without a turn", true))
                }
            } catch (e: IOException) {
                if (call?.isCanceled() != true) trySend(BrainEvent.Failed("hub unreachable: ${e.message}", true))
            } catch (e: Exception) {
                trySend(BrainEvent.Failed("hub error: ${e.message}", false))
            } finally {
                close()
            }
        }
        worker.name = "sero-hub"
        worker.start()
        awaitClose { call?.cancel() }
    }.flowOn(Dispatchers.IO)

    fun buildBody(req: TurnRequest, hub: HubPayload): String = buildJsonObject {
        put("text", hub.text)
        put("proactive", hub.proactive)
        hub.ritualId?.let { put("ritual", it) }
        put("session", hub.session)
        put("active_coach", hub.activeCoach)
        if (hub.conversation) put("conversation", true)
        put("sensors", parseObj(hub.sensorsJson))
        put("profile", parseObj(hub.profileJson))
        put("mascot", parseObj(hub.mascotJson))
        // raw frame: the hub draws the gaze crosshair itself from sensors.gaze
        req.imageJpeg?.let { put("frame", "data:image/jpeg;base64," + Base64.encodeToString(it, Base64.NO_WRAP)) }
        put("client", "android-glasses")
    }.toString()

    private fun parseObj(s: String): JsonElement = runCatching { json.parseToJsonElement(s) }.getOrNull()?.takeIf { it is JsonObject } ?: JsonObject(emptyMap())

    /** One NDJSON line -> event (pure, unit tested). */
    fun parseLine(line: String): BrainEvent? {
        val t = line.trim()
        if (t.isEmpty()) return null
        val o = runCatching { json.parseToJsonElement(t).jsonObject }.getOrNull() ?: return null
        o["turn"]?.let { turnEl ->
            val raw = turnEl.toString()
            val turn = TurnParser.parse(raw, knownCoaches())
            val calls = ((o["meta"] as? JsonObject)?.get("tools") as? JsonObject)?.get("calls")?.let { runCatching { (it as kotlinx.serialization.json.JsonArray).size }.getOrNull() } ?: 0
            return BrainEvent.Done(turn, raw, toolCalls = calls)
        }
        if (o["partial_reset"].isTrue()) return BrainEvent.PartialReset
        o.str("partial_speak")?.let { return BrainEvent.PartialSpeak(it) }
        o.str("error")?.let { return BrainEvent.Failed("hub: $it", true) }
        o.str("status")?.let { return BrainEvent.Status(it) }
        return null
    }

    private fun JsonElement?.isTrue() = (this as? JsonPrimitive)?.content == "true"

    companion object {
        fun defaultClient(hubUrl: () -> String = { "" }, token: () -> String = { "" }): OkHttpClient = OkHttpClient.Builder()
            .addInterceptor(HubAuthInterceptor(hubUrl, token))
            .connectTimeout(6, TimeUnit.SECONDS).readTimeout(120, TimeUnit.SECONDS).writeTimeout(30, TimeUnit.SECONDS).build()
    }
}
