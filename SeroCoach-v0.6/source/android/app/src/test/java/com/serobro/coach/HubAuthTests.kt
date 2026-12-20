package com.serobro.coach

import com.serobro.coach.brain.HubAuthInterceptor
import com.serobro.coach.core.AppSettings
import com.serobro.coach.core.BrainMode
import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HubAuthInterceptorTest {
    private val token = "s3cret-pairing-token-123"

    /** Runs [url] through the interceptor; a terminal interceptor captures the outgoing request (no network). */
    private fun send(hub: String, url: String, tok: String = token, extra: (Request.Builder) -> Unit = {}): Request {
        var seen: Request? = null
        val client = OkHttpClient.Builder()
            .addInterceptor(HubAuthInterceptor({ hub }, { tok }))
            .addInterceptor(Interceptor { chain ->
                seen = chain.request()
                Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
                    .body("{}".toResponseBody(null)).build()
            })
            .build()
        val b = Request.Builder().url(url)
        extra(b)
        client.newCall(b.build()).execute().close()
        return seen!!
    }

    @Test
    fun addsTokenForHubHost() {
        val r = send("http://192.168.1.20:8790", "http://192.168.1.20:8790/api/turn")
        assertEquals(token, r.header(HubAuthInterceptor.HEADER))
        assertEquals(token, send("http://192.168.1.20:8790/", "http://192.168.1.20:8790/api/tts").header("X-Sero-Token"))
        assertEquals(token, send("http://127.0.0.1:8790", "http://127.0.0.1:8790/api/tts").header("X-Sero-Token"))
        assertEquals(token, send("http://MyPc.lan:8790", "http://mypc.lan:8790/api/turn").header("X-Sero-Token"))
    }

    @Test
    fun neverSendsTokenToOtherHosts() {
        val hub = "http://192.168.1.20:8790"
        for (u in listOf(
            "https://html.duckduckgo.com/html/?q=x",
            "https://en.wikipedia.org/w/api.php",
            "https://api.anthropic.com/v1/messages",
            "http://192.168.1.21:8790/api/turn",      // other LAN host
            "http://192.168.1.20:8080/api/turn",      // same host, other port
            "https://192.168.1.20:8790/api/turn",     // same host, other scheme
            "http://192.168.1.20.evil.com:8790/api/turn",
        )) assertNull(u, send(hub, u).header("X-Sero-Token"))
    }

    @Test
    fun stripsCallerSetTokenForOtherHostsAndHandlesBlanks() {
        val r = send("http://192.168.1.20:8790", "https://example.com/") { it.header("X-Sero-Token", "leaked") }
        assertNull(r.header("X-Sero-Token"))
        // no hub configured / no token: nothing added, request still goes out
        assertNull(send("", "http://192.168.1.20:8790/api/turn").header("X-Sero-Token"))
        assertNull(send("not a url", "http://192.168.1.20:8790/api/turn").header("X-Sero-Token"))
        assertNull(send("http://192.168.1.20:8790", "http://192.168.1.20:8790/api/turn", tok = "  ").header("X-Sero-Token"))
    }
}

class HubTokenSettingsTest {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true; coerceInputValues = true }

    @Test
    fun tokenRoundTripsInMemoryButNeverInSettingsJson() {
        val s = AppSettings(hubUrl = "http://192.168.1.20:8790", brainMode = BrainMode.HUB, hubToken = "tok-ABCDEFGHIJKLMNOP")
        assertEquals("tok-ABCDEFGHIJKLMNOP", s.copy(hubTts = false).hubToken)
        val text = json.encodeToString(AppSettings.serializer(), s)
        assertFalse("token must not be in the plain settings file", text.contains("tok-ABCDEFGHIJKLMNOP"))
        assertFalse(text.contains("hubToken"))
        val back = json.decodeFromString(AppSettings.serializer(), text)
        assertEquals("", back.hubToken)
        assertEquals(s.hubUrl, back.hubUrl)
        assertEquals(BrainMode.HUB, back.brainMode)
        // MemoryRepository merges the encrypted token back in on load
        assertEquals(s, back.copy(hubToken = "tok-ABCDEFGHIJKLMNOP"))
        // old settings files without the field still load
        assertTrue(json.decodeFromString(AppSettings.serializer(), "{\"hubUrl\":\"http://x:1\"}").hubToken.isEmpty())
    }
}
