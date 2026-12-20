package com.serobro.phonelink

import java.io.InputStream
import java.security.MessageDigest
import java.security.SecureRandom

/**
 * Pure logic of the phone link (no Android types, unit tested): pairing code, the tiny HTTP/1.1 request parser,
 * app-name matching and the one-line-per-element UI format the glasses agent reads.
 *
 * Pairing code = 8-char token + first 8 base32 chars of SHA-256(TLS certificate), shown as XXXX-XXXX-XXXX-XXXX.
 * The glasses pin the certificate by that prefix (no CA, no hostname) and then send the token (header X-Sero-Token).
 */
object LinkLogic {
    const val PORT = 8791
    const val TOKEN_HEADER = "X-Sero-Token"
    private const val B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

    fun base32(bytes: ByteArray): String {
        val sb = StringBuilder()
        var buf = 0; var bits = 0
        for (b in bytes) {
            buf = (buf shl 8) or (b.toInt() and 0xFF); bits += 8
            while (bits >= 5) { sb.append(B32[(buf shr (bits - 5)) and 31]); bits -= 5 }
        }
        if (bits > 0) sb.append(B32[(buf shl (5 - bits)) and 31])
        return sb.toString()
    }

    fun fingerprint8(certDer: ByteArray): String = base32(MessageDigest.getInstance("SHA-256").digest(certDer)).take(8)

    fun newToken(rnd: SecureRandom = SecureRandom()): String = (1..8).map { B32[rnd.nextInt(32)] }.joinToString("")

    fun pairingCode(token: String, fp8: String): String = (token + fp8).chunked(4).joinToString("-")

    /** Constant-time compare (token check). */
    fun same(a: String, b: String): Boolean = MessageDigest.isEqual(a.toByteArray(), b.toByteArray())

    // ---------------------------------------------------------------------------------------------- HTTP
    data class Request(val method: String, val path: String, val query: Map<String, String>, val headers: Map<String, String>, val body: ByteArray) {
        fun header(k: String): String? = headers[k.lowercase()]
    }

    class BadRequest(msg: String) : Exception(msg)

    /** Reads one request (headers <= 8 KB, body <= 256 KB). */
    fun readRequest(ins: InputStream): Request {
        val head = StringBuilder()
        var last4 = 0
        while (true) {
            val c = ins.read()
            if (c < 0) throw BadRequest("connection closed")
            head.append(c.toChar())
            last4 = (last4 shl 8) or c
            if (last4 == 0x0D0A0D0A) break
            if (head.length > 8192) throw BadRequest("headers too large")
        }
        val lines = head.trim().split("\r\n")
        val parts = lines.first().split(" ")
        if (parts.size < 2) throw BadRequest("bad request line")
        val headers = HashMap<String, String>()
        for (l in lines.drop(1)) {
            val i = l.indexOf(':'); if (i > 0) headers[l.substring(0, i).trim().lowercase()] = l.substring(i + 1).trim()
        }
        val target = parts[1]
        val qi = target.indexOf('?')
        val path = if (qi >= 0) target.substring(0, qi) else target
        val query = if (qi >= 0) parseQuery(target.substring(qi + 1)) else emptyMap()
        val n = headers["content-length"]?.toIntOrNull() ?: 0
        if (n < 0 || n > 256 * 1024) throw BadRequest("body too large")
        val body = ByteArray(n)
        var off = 0
        while (off < n) { val r = ins.read(body, off, n - off); if (r < 0) throw BadRequest("short body"); off += r }
        return Request(parts[0].uppercase(), path, query, headers, body)
    }

    fun parseQuery(q: String): Map<String, String> = q.split('&').filter { it.isNotEmpty() }.associate { kv ->
        val i = kv.indexOf('=')
        val k = if (i >= 0) kv.substring(0, i) else kv
        val v = if (i >= 0) kv.substring(i + 1) else ""
        java.net.URLDecoder.decode(k, "UTF-8") to java.net.URLDecoder.decode(v, "UTF-8")
    }

    // ---------------------------------------------------------------------------------------------- apps
    data class App(val label: String, val pkg: String, val activity: String)

    /** Best launcher app for a spoken name: exact label, then prefix, then word containment, then package name. */
    fun matchApp(name: String, apps: List<App>): App? {
        val q = norm(name)
        if (q.isEmpty()) return null
        apps.firstOrNull { norm(it.label) == q }?.let { return it }
        apps.filter { norm(it.label).startsWith(q) }.minByOrNull { it.label.length }?.let { return it }
        apps.filter { norm(it.label).contains(q) }.minByOrNull { it.label.length }?.let { return it }
        val words = q.split(' ').filter { it.length > 2 }
        if (words.isNotEmpty()) apps.filter { a -> words.all { norm(a.label).contains(it) } }.minByOrNull { it.label.length }?.let { return it }
        apps.firstOrNull { it.pkg.lowercase().contains(q.replace(" ", "")) }?.let { return it }
        return null
    }

    private fun norm(s: String) = s.lowercase().replace(Regex("[^a-z0-9 ]"), " ").replace(Regex("\\s+"), " ").trim()
        .removePrefix("the ").removeSuffix(" app")

    // ---------------------------------------------------------------------------------------------- UI tree
    data class Element(
        val id: Int, val cls: String, val text: String, val desc: String, val hint: String, val resId: String,
        val clickable: Boolean, val longClickable: Boolean, val editable: Boolean, val scrollable: Boolean,
        val checkable: Boolean, val checked: Boolean, val selected: Boolean, val focused: Boolean, val password: Boolean,
        val enabled: Boolean, val cx: Int, val cy: Int, val depth: Int,
    )

    fun clip(s: String, n: Int) = s.replace(Regex("\\s+"), " ").trim().let { if (it.length > n) it.take(n - 1) + "…" else it }

    /** `[12] Button "Send" (send_btn) {click} @540,1980` - what the agent reads. */
    fun line(e: Element): String = buildString {
        append('[').append(e.id).append("] ").append(e.cls)
        if (e.text.isNotEmpty()) append(" \"").append(if (e.password) "••••" else clip(e.text, 80)).append('"')
        if (e.desc.isNotEmpty() && e.desc != e.text) append(" desc=\"").append(clip(e.desc, 60)).append('"')
        if (e.hint.isNotEmpty() && e.text.isEmpty()) append(" hint=\"").append(clip(e.hint, 40)).append('"')
        if (e.resId.isNotEmpty()) append(" (").append(e.resId).append(')')
        val f = ArrayList<String>()
        if (e.clickable) f += "click"
        if (e.longClickable) f += "long"
        if (e.editable) f += "edit"
        if (e.scrollable) f += "scroll"
        if (e.checkable) f += if (e.checked) "checked" else "unchecked"
        if (e.selected) f += "selected"
        if (e.focused) f += "focused"
        if (e.password) f += "password"
        if (!e.enabled) f += "disabled"
        if (f.isNotEmpty()) append(" {").append(f.joinToString(",")).append('}')
        append(" @").append(e.cx).append(',').append(e.cy)
    }
}
