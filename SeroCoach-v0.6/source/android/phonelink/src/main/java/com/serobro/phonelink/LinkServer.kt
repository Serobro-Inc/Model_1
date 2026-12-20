package com.serobro.phonelink

import android.graphics.BitmapFactory
import android.util.Log
import org.json.JSONObject
import java.io.BufferedOutputStream
import java.io.OutputStream
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.util.concurrent.atomic.AtomicInteger

/**
 * The link server the glasses talk to (TLS, port 8791, every request needs the token):
 *   GET  /info                     {app, version, screen{w,h}, mirroring, accessibility, control_allowed}
 *   GET  /ui                       the UI tree as numbered lines + screen size (AccessibilityService)
 *   GET  /shot.jpg?max=1280        one screenshot (headers X-Image-W/H, X-Screen-W/H)
 *   GET  /stream.mjpg?fps=8        multipart/x-mixed-replace JPEG stream (the mirror shown on the glasses)
 *   POST /act {action, ...}        open_app | tap | type | scroll | swipe | key | enter -> {ok, result} / {ok:false, error}
 *   POST /session {active, text}   the red "agent is in control" banner on the phone
 * The token may also come as ?token= (MJPEG viewers that cannot set headers). Ten wrong tokens lock the server for a minute.
 */
class LinkServer(private val backend: Backend) {

    interface Backend {
        val token: String
        fun info(): JSONObject
        fun controlAllowed(): Boolean
        fun latestFrame(afterSeq: Long, waitMs: Long): Frame?
        fun screenshot(maxSide: Int): ByteArray?
        fun onSession(active: Boolean, text: String?)
        fun onActivity()
    }

    data class Frame(val jpeg: ByteArray, val seq: Long)

    private var server: ServerSocket? = null
    private val clients = AtomicInteger(0)
    @Volatile private var badTokens = 0
    @Volatile private var lockedUntil = 0L
    @Volatile var running = false
        private set
    val streamClients = AtomicInteger(0)

    fun start(port: Int = LinkLogic.PORT) {
        if (running) return
        val ss = LinkTls.serverSocket(port)
        server = ss; running = true
        Thread({
            while (running) {
                val s = try { ss.accept() } catch (e: Exception) { if (running) Log.w(TAG, "accept: ${e.message}"); break }
                if (clients.incrementAndGet() > 8) { clients.decrementAndGet(); runCatching { s.close() }; continue }
                Thread({ try { serve(s) } finally { clients.decrementAndGet(); runCatching { s.close() } } }, "link-conn").start()
            }
        }, "link-accept").start()
    }

    fun stop() {
        running = false
        runCatching { server?.close() }; server = null
    }

    private fun serve(s: Socket) {
        s.soTimeout = 30_000
        val out = BufferedOutputStream(s.getOutputStream(), 64 * 1024)
        val req = try { LinkLogic.readRequest(s.getInputStream()) } catch (e: Exception) { return }
        val now = System.currentTimeMillis()
        if (now < lockedUntil) { json(out, 429, JSONObject().put("error", "too many wrong pairing codes: wait a minute")); return }
        val got = req.header(LinkLogic.TOKEN_HEADER) ?: req.query["token"] ?: ""
        if (!LinkLogic.same(got, backend.token)) {
            if (++badTokens >= 10) { badTokens = 0; lockedUntil = now + 60_000 }
            json(out, 401, JSONObject().put("error", "wrong pairing code")); return
        }
        badTokens = 0
        try {
            when ("${req.method} ${req.path}") {
                "GET /info" -> json(out, 200, backend.info())
                "GET /ui" -> {
                    val c = ControlService.instance ?: return json(out, 503, JSONObject().put("error", A11Y_OFF))
                    val snap = c.snapshot()
                    json(out, 200, JSONObject().put("package", snap.pkg).put("screen", JSONObject().put("w", snap.w).put("h", snap.h))
                        .put("count", snap.elements.size).put("text", snap.text))
                }
                "GET /shot.jpg" -> {
                    val max = (req.query["max"]?.toIntOrNull() ?: 1280).coerceIn(160, 2560)
                    val jpg = backend.screenshot(max) ?: return json(out, 503, JSONObject().put("error",
                        "no screenshot: start screen sharing in Sero Phone Link (or Android 11+ with the accessibility service on)"))
                    val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    BitmapFactory.decodeByteArray(jpg, 0, jpg.size, o)
                    val (sw, sh) = ControlService.instance?.screenSize() ?: (0 to 0)
                    head(out, 200, "image/jpeg", jpg.size.toLong(), mapOf("X-Image-W" to "${o.outWidth}", "X-Image-H" to "${o.outHeight}",
                        "X-Screen-W" to "$sw", "X-Screen-H" to "$sh"))
                    out.write(jpg); out.flush()
                }
                "GET /stream.mjpg" -> stream(s, out, (req.query["fps"]?.toIntOrNull() ?: 8).coerceIn(1, 15))
                "POST /session" -> {
                    val b = JSONObject(String(req.body, Charsets.UTF_8).ifBlank { "{}" })
                    backend.onSession(b.optBoolean("active"), b.optString("text").takeIf { it.isNotBlank() })
                    json(out, 200, JSONObject().put("ok", true))
                }
                "POST /act" -> json(out, 200, act(JSONObject(String(req.body, Charsets.UTF_8).ifBlank { "{}" })))
                else -> json(out, 404, JSONObject().put("error", "not found"))
            }
        } catch (e: SocketException) {
            // client went away
        } catch (e: Exception) {
            runCatching { json(out, 500, JSONObject().put("error", e.message ?: e.javaClass.simpleName)) }
        }
    }

    private fun act(b: JSONObject): JSONObject {
        if (!backend.controlAllowed()) return err("control is switched off on the phone (Sero Phone Link: mirroring only)")
        val c = ControlService.instance ?: return err(A11Y_OFF)
        backend.onActivity()
        fun id(): Int? = if (b.has("element") && !b.isNull("element")) b.getInt("element") else null
        fun f(k: String): Float = b.getDouble(k).toFloat()
        return try {
            val r = when (b.optString("action")) {
                "open_app" -> c.openApp(b.getString("name"))
                "tap" -> id()?.let { c.tap(it, b.optBoolean("long")) } ?: c.tapXY(f("x"), f("y"), b.optBoolean("long"))
                "type" -> c.type(b.getString("text").take(4000), id(), b.optBoolean("submit"))
                "scroll" -> if (b.has("x") && b.has("y") && id() == null) {
                    val (w, h) = c.screenSize(); val x = f("x"); val y = f("y")
                    val l = minOf(w, h) * 0.12f * b.optInt("amount", 3).coerceIn(1, 8)
                    when (b.optString("direction")) {
                        "down" -> c.swipe(x, y, x, y - l); "up" -> c.swipe(x, y, x, y + l)
                        "right" -> c.swipe(x, y, x - l, y); "left" -> c.swipe(x, y, x + l, y)
                        else -> throw ControlService.ActionError("direction must be up, down, left or right")
                    }
                } else c.scroll(b.optString("direction"), id())
                "swipe" -> c.swipe(f("x0"), f("y0"), f("x1"), f("y1"), b.optLong("ms", 350))
                "key" -> c.key(b.getString("key"))
                "enter" -> c.enter()
                else -> throw ControlService.ActionError("unknown action ${b.optString("action")}")
            }
            JSONObject().put("ok", true).put("result", r)
        } catch (e: ControlService.ActionError) {
            err(e.message ?: "failed")
        } catch (e: org.json.JSONException) {
            err("bad arguments: ${e.message}")
        }
    }

    private fun err(m: String) = JSONObject().put("ok", false).put("error", m)

    private fun stream(s: Socket, out: OutputStream, fps: Int) {
        s.soTimeout = 0
        val boundary = "serolinkframe"
        out.write(("HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=$boundary\r\nCache-Control: no-store\r\n" +
            "Connection: close\r\n\r\n").toByteArray())
        out.flush()
        streamClients.incrementAndGet()
        try {
            var seq = -1L
            val minGap = 1000L / fps
            while (running) {
                val t0 = System.currentTimeMillis()
                val f = backend.latestFrame(seq, 2000) ?: continue
                seq = f.seq
                out.write("--$boundary\r\nContent-Type: image/jpeg\r\nContent-Length: ${f.jpeg.size}\r\n\r\n".toByteArray())
                out.write(f.jpeg); out.write("\r\n".toByteArray()); out.flush()
                val dt = System.currentTimeMillis() - t0
                if (dt < minGap) Thread.sleep(minGap - dt)
            }
        } finally {
            streamClients.decrementAndGet()
        }
    }

    private fun head(out: OutputStream, code: Int, type: String, len: Long, extra: Map<String, String> = emptyMap()) {
        val sb = StringBuilder("HTTP/1.1 $code ${if (code == 200) "OK" else "Error"}\r\nContent-Type: $type\r\nContent-Length: $len\r\n" +
            "Cache-Control: no-store\r\nConnection: close\r\n")
        extra.forEach { (k, v) -> sb.append(k).append(": ").append(v).append("\r\n") }
        sb.append("\r\n")
        out.write(sb.toString().toByteArray())
    }

    private fun json(out: OutputStream, code: Int, o: JSONObject) {
        val b = o.toString().toByteArray(Charsets.UTF_8)
        head(out, code, "application/json; charset=utf-8", b.size.toLong())
        out.write(b); out.flush()
    }

    companion object {
        private const val TAG = "SeroLink"
        const val A11Y_OFF = "the Sero Phone Link accessibility service is off: turn it on in the phone's Settings > Accessibility"
    }
}
