package com.serobro.coach.phone

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import okhttp3.Call
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

/**
 * Client for the Sero Phone Link companion (phonelink module). HTTPS with the phone's self-signed certificate pinned by
 * the 8-char SHA-256 prefix inside the pairing code (no CA, no host-name check); the token goes in X-Sero-Token.
 * Plain http is refused: the link carries the phone's screen.
 */
class PhoneLinkClient(val baseUrl: String, code: String) {
    val pairing: Pairing = Pairing.parse(code) ?: throw IllegalArgumentException("the pairing code must look like XXXX-XXXX-XXXX-XXXX")
    private val base = baseUrl.trim().trimEnd('/').let { if (it.startsWith("https://")) it else throw IllegalArgumentException("the phone address must start with https://") }
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    data class Pairing(val token: String, val fp8: String) {
        companion object {
            fun parse(code: String): Pairing? {
                val c = code.uppercase().filter { it in 'A'..'Z' || it in '2'..'7' }
                return if (c.length == 16) Pairing(c.take(8), c.drop(8)) else null
            }
        }
    }

    class LinkError(msg: String, val retryable: Boolean = false) : IOException(msg)

    private val trust = object : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) = throw CertificateException("client certs not used")
        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
            val leaf = chain?.firstOrNull() ?: throw CertificateException("no certificate")
            if (fingerprint8(leaf.encoded) != pairing.fp8) throw CertificateException("this is not the paired phone (certificate mismatch): check the pairing code")
        }
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    val http: OkHttpClient = run {
        val ctx = SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }
        OkHttpClient.Builder()
            .sslSocketFactory(ctx.socketFactory, trust)
            .hostnameVerifier { _, _ -> true }          // identity = the pinned certificate, not a host name (LAN IP)
            .connectTimeout(6, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(15, TimeUnit.SECONDS)
            .build()
    }

    private fun req(path: String) = Request.Builder().url(base + path).header(TOKEN_HEADER, pairing.token)

    private fun call(r: Request): String {
        try {
            http.newCall(r).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    val msg = runCatching { json.parseToJsonElement(body).jsonObject["error"]?.toString()?.trim('"') }.getOrNull() ?: "HTTP ${resp.code}"
                    throw LinkError(if (resp.code == 401) "the phone rejected the pairing code" else msg, resp.code >= 500)
                }
                return body
            }
        } catch (e: LinkError) {
            throw e
        } catch (e: javax.net.ssl.SSLException) {
            throw LinkError("secure connection to the phone failed: ${e.message}")
        } catch (e: IOException) {
            throw LinkError("phone not reachable (${e.message}). Is Sero Phone Link running on the same Wi-Fi?", true)
        }
    }

    fun info(): JsonObject = json.parseToJsonElement(call(req("/info").get().build())).jsonObject
    fun ui(): JsonObject = json.parseToJsonElement(call(req("/ui").get().build())).jsonObject
    fun act(body: JsonObject): JsonObject = json.parseToJsonElement(call(req("/act").post(body.toString().toRequestBody(JSON_MT)).build())).jsonObject
    fun session(active: Boolean, text: String? = null) {
        runCatching {
            val b = kotlinx.serialization.json.buildJsonObject {
                put("active", kotlinx.serialization.json.JsonPrimitive(active)); text?.let { put("text", kotlinx.serialization.json.JsonPrimitive(it)) }
            }
            call(req("/session").post(b.toString().toRequestBody(JSON_MT)).build())
        }
    }

    data class Shot(val jpeg: ByteArray, val imageW: Int, val imageH: Int, val screenW: Int, val screenH: Int)

    fun screenshot(maxSide: Int = 1280): Shot {
        try {
            http.newCall(req("/shot.jpg?max=$maxSide").get().build()).execute().use { resp ->
                if (!resp.isSuccessful) throw LinkError("no screenshot (HTTP ${resp.code})")
                val b = resp.body?.bytes() ?: throw LinkError("empty screenshot")
                fun h(k: String) = resp.header(k)?.toIntOrNull() ?: 0
                return Shot(b, h("X-Image-W"), h("X-Image-H"), h("X-Screen-W"), h("X-Screen-H"))
            }
        } catch (e: LinkError) { throw e } catch (e: IOException) { throw LinkError("phone not reachable: ${e.message}", true) }
    }

    /** Blocking MJPEG reader: calls [onFrame] per JPEG until [Call.cancel] or the stream ends. Returns the call for cancel. */
    fun stream(fps: Int, onCall: (Call) -> Unit, onFrame: (ByteArray) -> Unit) {
        val c = http.newBuilder().readTimeout(15, TimeUnit.SECONDS).build().newCall(req("/stream.mjpg?fps=$fps").get().build())
        onCall(c)
        c.execute().use { resp ->
            if (!resp.isSuccessful) throw LinkError(if (resp.code == 401) "the phone rejected the pairing code" else "mirror stream HTTP ${resp.code}")
            val src = resp.body?.source() ?: throw LinkError("empty stream")
            while (!src.exhausted()) {
                var len = -1
                while (true) {                                  // part headers up to the blank line
                    val line = src.readUtf8LineStrict(4096)
                    if (line.isEmpty()) { if (len >= 0) break else continue }
                    if (line.startsWith("Content-Length:", ignoreCase = true)) len = line.substringAfter(':').trim().toIntOrNull() ?: -1
                }
                if (len <= 0 || len > 8_000_000) throw LinkError("bad stream frame")
                onFrame(src.readByteArray(len.toLong()))
            }
        }
    }

    companion object {
        const val TOKEN_HEADER = "X-Sero-Token"
        private val JSON_MT = "application/json".toMediaType()
        private const val B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

        fun fingerprint8(der: ByteArray): String {
            val d = MessageDigest.getInstance("SHA-256").digest(der)
            val sb = StringBuilder(); var buf = 0; var bits = 0
            for (b in d) {
                buf = (buf shl 8) or (b.toInt() and 0xFF); bits += 8
                while (bits >= 5) { sb.append(B32[(buf shr (bits - 5)) and 31]); bits -= 5 }
                if (sb.length >= 8) break
            }
            return sb.toString().take(8)
        }
    }
}
