package com.serobro.phonelink

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.util.Log
import android.view.WindowManager
import org.json.JSONObject

/**
 * Foreground service that runs the link: the TLS server, and (when the user allowed screen capture) a MediaProjection
 * virtual display at <= 720 px whose frames become the JPEG stream mirrored on the glasses. Without screen capture the
 * stream falls back to accessibility screenshots (Android 11+, about one frame per second).
 * Stopping: the notification's Stop button, the app's Stop button, or the user ending the cast from the system UI.
 */
class LinkService : Service(), LinkServer.Backend {

    private val server = LinkServer(this)
    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var reader: ImageReader? = null
    private var thread: HandlerThread? = null
    private val frameLock = Object()
    @Volatile private var frame: LinkServer.Frame? = null
    @Volatile private var seq = 0L
    @Volatile private var lastEncodeMs = 0L
    @Volatile private var lastShotMs = 0L
    @Volatile private var sessionUntil = 0L
    private val main = Handler(android.os.Looper.getMainLooper())
    override lateinit var token: String

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) { stopSelf(); return START_NOT_STICKY }
        token = LinkTls.token(this)
        val code = intent?.getIntExtra(EXTRA_CODE, 0) ?: 0
        @Suppress("DEPRECATION")
        val data: Intent? = intent?.getParcelableExtra(EXTRA_DATA)
        val capture = code == Activity.RESULT_OK && data != null
        val type = if (capture) ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION else ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
        try {
            startForeground(NOTIF_ID, notification(if (capture) "Mirroring this screen to your glasses" else "Linked to your glasses (no screen capture)"), type)
        } catch (e: Exception) {
            Log.e(TAG, "startForeground failed", e); state = "Could not start: ${e.message}"; stopSelf(); return START_NOT_STICKY
        }
        if (capture && projection == null) runCatching { startCapture(code, data!!) }.onFailure {
            Log.e(TAG, "capture", it); state = "Screen capture failed: ${it.message}"
        }
        if (!server.running) runCatching { server.start() }.onFailure {
            Log.e(TAG, "server", it); state = "Link server failed: ${it.message}"; stopSelf(); return START_NOT_STICKY
        }
        running = true
        state = if (projection != null) "Running: mirroring + control" else "Running: control only (no screen capture)"
        main.postDelayed(sessionWatch, 5000)
        return START_NOT_STICKY
    }

    private fun startCapture(code: Int, data: Intent) {
        val mpm = getSystemService(MediaProjectionManager::class.java)
        val p = mpm.getMediaProjection(code, data) ?: error("no projection")
        projection = p
        val ht = HandlerThread("link-capture").also { it.start() }
        thread = ht
        val h = Handler(ht.looper)
        p.registerCallback(object : MediaProjection.Callback() {
            override fun onStop() { main.post { stopCaptureOnly() } }
        }, h)
        val (sw, sh, dpi) = screen()
        val k = minOf(1f, MAX_SIDE.toFloat() / maxOf(sw, sh))
        val w = ((sw * k).toInt() / 2) * 2; val hh = ((sh * k).toInt() / 2) * 2
        val r = ImageReader.newInstance(w, hh, PixelFormat.RGBA_8888, 2)
        reader = r
        r.setOnImageAvailableListener({ ir -> onImage(ir) }, h)
        display = p.createVirtualDisplay("SeroPhoneLink", w, hh, dpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, r.surface, null, h)
    }

    private fun screen(): Triple<Int, Int, Int> {
        val wm = getSystemService(WindowManager::class.java)
        val b = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) wm.maximumWindowMetrics.bounds else null
        val dpi = resources.displayMetrics.densityDpi
        return if (b != null) Triple(b.width(), b.height(), dpi)
        else resources.displayMetrics.let { Triple(it.widthPixels, it.heightPixels, dpi) }
    }

    private fun onImage(ir: ImageReader) {
        val img = runCatching { ir.acquireLatestImage() }.getOrNull() ?: return
        try {
            val now = System.currentTimeMillis()
            // encode only when someone watches (or a screenshot may be asked for), at most ~12 fps
            val wanted = server.streamClients.get() > 0 || now - lastShotMs < 10_000 || frame == null
            if (!wanted || now - lastEncodeMs < 80) return
            lastEncodeMs = now
            val plane = img.planes[0]
            val pxStride = plane.pixelStride; val rowStride = plane.rowStride
            val padW = rowStride / pxStride
            val bmp = Bitmap.createBitmap(padW, img.height, Bitmap.Config.ARGB_8888)
            bmp.copyPixelsFromBuffer(plane.buffer)
            val crop = if (padW != img.width) Bitmap.createBitmap(bmp, 0, 0, img.width, img.height) else bmp
            val jpg = Jpeg.encode(crop, MAX_SIDE, 60)
            if (crop !== bmp) crop.recycle()
            bmp.recycle()
            synchronized(frameLock) { frame = LinkServer.Frame(jpg, ++seq); frameLock.notifyAll() }
        } finally {
            img.close()
        }
    }

    override fun latestFrame(afterSeq: Long, waitMs: Long): LinkServer.Frame? {
        if (projection == null) {
            // fallback: accessibility screenshots, ~1 fps (the system rate-limits them)
            val gap = System.currentTimeMillis() - lastShotMs
            if (gap < 1000) Thread.sleep(1000 - gap)
            val jpg = screenshot(MAX_SIDE) ?: run { Thread.sleep(waitMs); return null }
            return LinkServer.Frame(jpg, ++seq)
        }
        synchronized(frameLock) {
            val f = frame
            if (f != null && f.seq != afterSeq) return f
            frameLock.wait(waitMs)
            return frame?.takeIf { it.seq != afterSeq }
        }
    }

    override fun screenshot(maxSide: Int): ByteArray? {
        lastShotMs = System.currentTimeMillis()
        ControlService.instance?.screenshotJpeg(maxSide)?.let { return it }
        // no accessibility screenshot: the latest mirrored frame (wait briefly for a fresh one)
        return latestFrame(-1, 1500)?.jpeg
    }

    override fun info(): JSONObject {
        val c = ControlService.instance
        val (w, h) = c?.screenSize() ?: screen().let { it.first to it.second }
        return JSONObject().put("app", "Sero Phone Link").put("version", BuildConfigVersion)
            .put("screen", JSONObject().put("w", w).put("h", h))
            .put("mirroring", projection != null).put("accessibility", c != null)
            .put("control_allowed", controlAllowed()).put("foreground", c?.foregroundPackage.orEmpty())
    }

    override fun controlAllowed(): Boolean = getSharedPreferences("link", Context.MODE_PRIVATE).getBoolean("allow_control", true)

    override fun onSession(active: Boolean, text: String?) {
        sessionUntil = if (active) System.currentTimeMillis() + 120_000 else 0
        ControlService.instance?.showBanner(if (active) "● " + (text ?: "Sero agent is controlling this phone") + " · stop: say \"stop\" or the notification" else null)
        val nm = getSystemService(NotificationManager::class.java)
        nm.notify(NOTIF_ID, notification(if (active) "Sero agent is controlling this phone" else
            if (projection != null) "Mirroring this screen to your glasses" else "Linked to your glasses"))
    }

    override fun onActivity() {
        if (sessionUntil > 0) sessionUntil = System.currentTimeMillis() + 120_000
    }

    /** The banner goes away if the glasses vanish mid-task (no end-of-session message for 2 minutes). */
    private val sessionWatch = object : Runnable {
        override fun run() {
            if (sessionUntil in 1 until System.currentTimeMillis()) onSession(false, null)
            if (running) main.postDelayed(this, 5000)
        }
    }

    private fun stopCaptureOnly() {
        display?.release(); display = null
        reader?.close(); reader = null
        runCatching { projection?.stop() }; projection = null
        thread?.quitSafely(); thread = null
        if (running) state = "Running: control only (screen capture ended)"
    }

    override fun onDestroy() {
        server.stop()
        stopCaptureOnly()
        ControlService.instance?.showBanner(null)
        main.removeCallbacks(sessionWatch)
        running = false
        if (!state.startsWith("Could not") && !state.contains("failed")) state = "Stopped"
        super.onDestroy()
    }

    private fun notification(text: String): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Sero Phone Link", NotificationManager.IMPORTANCE_LOW))
        }
        val stop = PendingIntent.getService(this, 1, Intent(this, LinkService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        val open = PendingIntent.getActivity(this, 2, Intent(this, LinkActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notif)
            .setContentTitle("Sero Phone Link")
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, "Stop", stop).build())
            .build()
    }

    companion object {
        private const val TAG = "SeroLink"
        private const val CHANNEL = "link"
        private const val NOTIF_ID = 7
        const val MAX_SIDE = 720
        const val ACTION_STOP = "com.serobro.phonelink.STOP"
        const val EXTRA_CODE = "code"
        const val EXTRA_DATA = "data"
        const val BuildConfigVersion = "0.6.0"
        @Volatile var running = false
        @Volatile var state = "Stopped"
    }
}
