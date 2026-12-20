package com.serobro.phonelink

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.DisplayMetrics
import android.view.Display
import android.view.Gravity
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import android.widget.TextView
import java.io.ByteArrayOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

/**
 * The control half of the link: reads the UI tree and performs actions for the glasses' phone agent.
 * Everything is called from the link server's worker threads; node work is thread-safe, gestures and the overlay are
 * posted to the main thread. It never handles the power / lock keys and never types into password fields.
 */
class ControlService : AccessibilityService() {

    class ActionError(msg: String) : Exception(msg)

    private val main = Handler(Looper.getMainLooper())
    @Volatile private var lastNodes: List<AccessibilityNodeInfo> = emptyList()
    @Volatile var foregroundPackage: String = ""
        private set
    private var banner: TextView? = null

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            event.packageName?.toString()?.takeIf { it.isNotEmpty() && it != packageName }?.let { foregroundPackage = it }
        }
    }

    override fun onInterrupt() = Unit

    override fun onUnbind(intent: Intent?): Boolean {
        instance = null; showBanner(null); return super.onUnbind(intent)
    }

    override fun onDestroy() {
        instance = null; showBanner(null); super.onDestroy()
    }

    fun screenSize(): Pair<Int, Int> {
        val wm = getSystemService(WindowManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val b = wm.maximumWindowMetrics.bounds; return b.width() to b.height()
        }
        val dm = DisplayMetrics()
        @Suppress("DEPRECATION") wm.defaultDisplay.getRealMetrics(dm)
        return dm.widthPixels to dm.heightPixels
    }

    // ------------------------------------------------------------------------------------------------ UI tree
    data class Snapshot(val pkg: String, val w: Int, val h: Int, val elements: List<LinkLogic.Element>, val text: String)

    /** Interactive + text-bearing elements of the app and system windows (not our own banner), numbered for the agent. */
    fun snapshot(maxElements: Int = 220): Snapshot {
        val (w, h) = screenSize()
        val roots = ArrayList<AccessibilityNodeInfo>()
        runCatching {
            windows.filter { it.type == AccessibilityWindowInfo.TYPE_APPLICATION || it.type == AccessibilityWindowInfo.TYPE_SYSTEM ||
                it.type == AccessibilityWindowInfo.TYPE_INPUT_METHOD }
                .sortedByDescending { it.layer }
                .mapNotNullTo(roots) { it.root }
        }
        if (roots.isEmpty()) rootInActiveWindow?.let { roots += it }
        val nodes = ArrayList<AccessibilityNodeInfo>()
        val els = ArrayList<LinkLogic.Element>()
        val screen = Rect(0, 0, w, h)
        fun walk(n: AccessibilityNodeInfo, depth: Int) {
            if (els.size >= maxElements || depth > 60) return
            if (!n.isVisibleToUser) return
            val r = Rect(); n.getBoundsInScreen(r)
            if (!r.intersect(screen) || r.width() <= 1 || r.height() <= 1) return
            val text = n.text?.toString().orEmpty()
            val desc = n.contentDescription?.toString().orEmpty()
            val hint = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) n.hintText?.toString().orEmpty() else ""
            val interesting = text.isNotBlank() || desc.isNotBlank() || n.isClickable || n.isLongClickable || n.isEditable ||
                n.isScrollable || n.isCheckable
            if (interesting) {
                nodes += n
                els += LinkLogic.Element(
                    id = els.size, cls = n.className?.toString()?.substringAfterLast('.').orEmpty().ifEmpty { "View" },
                    text = text, desc = desc, hint = hint,
                    resId = n.viewIdResourceName?.substringAfter(":id/").orEmpty(),
                    clickable = n.isClickable, longClickable = n.isLongClickable, editable = n.isEditable, scrollable = n.isScrollable,
                    checkable = n.isCheckable, checked = n.isChecked, selected = n.isSelected, focused = n.isFocused,
                    password = n.isPassword, enabled = n.isEnabled, cx = r.centerX(), cy = r.centerY(), depth = depth,
                )
            }
            for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it, depth + 1) }
        }
        roots.forEach { walk(it, 0) }
        lastNodes = nodes
        val pkg = roots.firstOrNull()?.packageName?.toString().orEmpty().ifEmpty { foregroundPackage }
        val sb = StringBuilder()
        sb.append("app: ").append(appLabel(pkg)).append(" (").append(pkg).append(")  screen ").append(w).append('x').append(h).append('\n')
        if (els.isEmpty()) sb.append("(no readable elements: use a screenshot)\n")
        els.forEach { sb.append("  ".repeat(minOf(it.depth, 6) / 2)).append(LinkLogic.line(it)).append('\n') }
        if (els.size >= maxElements) sb.append("(list truncated at $maxElements elements; scroll or open a narrower screen)\n")
        return Snapshot(pkg, w, h, els, sb.toString())
    }

    private fun appLabel(pkg: String): String = runCatching {
        packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
    }.getOrDefault(pkg)

    private fun node(id: Int): AccessibilityNodeInfo {
        val n = lastNodes.getOrNull(id) ?: throw ActionError("no element [$id] on the last screen: read the screen again")
        if (!n.refresh()) throw ActionError("element [$id] is gone: read the screen again")
        return n
    }

    private fun center(n: AccessibilityNodeInfo): Pair<Float, Float> {
        val r = Rect(); n.getBoundsInScreen(r); return r.exactCenterX() to r.exactCenterY()
    }

    // ------------------------------------------------------------------------------------------------ actions
    fun tap(id: Int, long: Boolean = false): String {
        val n = node(id)
        var c: AccessibilityNodeInfo? = n
        val action = if (long) AccessibilityNodeInfo.ACTION_LONG_CLICK else AccessibilityNodeInfo.ACTION_CLICK
        while (c != null) {
            if ((if (long) c.isLongClickable else c.isClickable) && c.isEnabled && c.performAction(action)) return "OK"
            c = c.parent
        }
        val (x, y) = center(n)                          // not clickable in the tree (custom views): tap its centre
        tapXY(x, y, long); return "OK (tapped the element's centre)"
    }

    fun tapXY(x: Float, y: Float, long: Boolean = false): String {
        val (w, h) = screenSize()
        if (x < 0 || y < 0 || x >= w || y >= h) throw ActionError("point $x,$y is outside the ${w}x$h screen")
        val p = Path().apply { moveTo(x, y) }
        gesture(GestureDescription.StrokeDescription(p, 0, if (long) 700 else 60))
        return "OK"
    }

    fun swipe(x0: Float, y0: Float, x1: Float, y1: Float, ms: Long = 350): String {
        val (w, h) = screenSize()
        fun cx(v: Float) = v.coerceIn(1f, w - 2f)
        fun cy(v: Float) = v.coerceIn(1f, h - 2f)
        val p = Path().apply { moveTo(cx(x0), cy(y0)); lineTo(cx(x1), cy(y1)) }
        gesture(GestureDescription.StrokeDescription(p, 0, ms.coerceIn(50, 3000)))
        return "OK"
    }

    private fun gesture(stroke: GestureDescription.StrokeDescription) {
        val done = CountDownLatch(1)
        val ok = AtomicBoolean(false)
        val g = GestureDescription.Builder().addStroke(stroke).build()
        main.post {
            val sent = dispatchGesture(g, object : GestureResultCallback() {
                override fun onCompleted(d: GestureDescription?) { ok.set(true); done.countDown() }
                override fun onCancelled(d: GestureDescription?) { done.countDown() }
            }, main)
            if (!sent) done.countDown()
        }
        if (!done.await(5, TimeUnit.SECONDS) || !ok.get()) throw ActionError("the gesture was not performed (screen off or locked?)")
    }

    /** Scroll an element (or the screen) in a direction: "down" shows content further down. */
    fun scroll(direction: String, id: Int?): String {
        val d = direction.lowercase()
        if (id != null) {
            var c: AccessibilityNodeInfo? = node(id)
            while (c != null && !c.isScrollable) c = c.parent
            if (c != null) {
                val a = when (d) {
                    "down" -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_DOWN
                    "up" -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_UP
                    "left" -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_LEFT
                    "right" -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_RIGHT
                    else -> throw ActionError("direction must be up, down, left or right")
                }
                if (c.performAction(a.id)) return "OK"
                val fb = if (d == "down" || d == "right") AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD
                if (c.performAction(fb)) return "OK"
            }
        }
        val (w, h) = screenSize()
        val cx = w / 2f; val cy = h / 2f; val dy = h * 0.3f; val dx = w * 0.35f
        return when (d) {                                // swipe against the scroll direction
            "down" -> swipe(cx, cy + dy, cx, cy - dy)
            "up" -> swipe(cx, cy - dy, cx, cy + dy)
            "right" -> swipe(cx + dx, cy, cx - dx, cy)
            "left" -> swipe(cx - dx, cy, cx + dx, cy)
            else -> throw ActionError("direction must be up, down, left or right")
        }
    }

    /** Set the text of an input (the element, or the focused input). Never into a password field. */
    fun type(text: String, id: Int?, submit: Boolean): String {
        val n = if (id != null) node(id) else (findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
            ?: throw ActionError("no text field is focused: tap one first or give its element number"))
        if (n.isPassword) throw ActionError("that is a password field: the user must type it themselves")
        if (!n.isEditable) throw ActionError("element is not a text field")
        if (!n.isFocused) n.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        val args = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) }
        if (!n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) throw ActionError("the app did not accept the text")
        if (submit) {
            val ok = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R &&
                n.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
            return if (ok) "OK (typed and pressed enter)" else "OK (typed; enter was not available: tap the send/search button)"
        }
        return "OK"
    }

    /** Enter / search / send on the IME of the focused field (Android 11+). */
    fun enter(): String {
        val n = findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: throw ActionError("no text field is focused")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R && n.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)) return "OK"
        throw ActionError("enter is not available here: tap the send / search button instead")
    }

    fun key(k: String): String {
        val a = when (k.lowercase()) {
            "back" -> GLOBAL_ACTION_BACK
            "home" -> GLOBAL_ACTION_HOME
            "recents", "app_switch", "recent_apps" -> GLOBAL_ACTION_RECENTS
            "notifications" -> GLOBAL_ACTION_NOTIFICATIONS
            "quick_settings" -> GLOBAL_ACTION_QUICK_SETTINGS
            else -> throw ActionError("key must be back, home, recents, notifications or quick_settings")
        }
        if (!performGlobalAction(a)) throw ActionError("the phone refused $k")
        return "OK"
    }

    fun launcherApps(): List<LinkLogic.App> {
        val i = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        @Suppress("DEPRECATION")
        val list = if (Build.VERSION.SDK_INT >= 33) packageManager.queryIntentActivities(i, PackageManager.ResolveInfoFlags.of(0))
        else packageManager.queryIntentActivities(i, 0)
        return list.map { LinkLogic.App(it.loadLabel(packageManager).toString(), it.activityInfo.packageName, it.activityInfo.name) }
            .filter { it.pkg != packageName }
    }

    fun openApp(name: String): String {
        val apps = launcherApps()
        val a = LinkLogic.matchApp(name, apps) ?: throw ActionError("no app called \"$name\" is installed. Some apps: " +
            apps.map { it.label }.sorted().take(40).joinToString(", "))
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).setClassName(a.pkg, a.activity)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
        startActivity(intent)
        return "OK (opened ${a.label})"
    }

    /** Accessibility screenshot (Android 11+), JPEG at most [maxSide] px; null when unavailable. */
    fun screenshotJpeg(maxSide: Int, quality: Int = 70): ByteArray? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return null
        val out = AtomicReference<ByteArray?>(null)
        val done = CountDownLatch(1)
        takeScreenshot(Display.DEFAULT_DISPLAY, mainExecutor, object : TakeScreenshotCallback {
            override fun onSuccess(r: ScreenshotResult) {
                try {
                    val hw = Bitmap.wrapHardwareBuffer(r.hardwareBuffer, r.colorSpace)
                    val bmp = hw?.copy(Bitmap.Config.ARGB_8888, false)
                    r.hardwareBuffer.close()
                    if (bmp != null) out.set(Jpeg.encode(bmp, maxSide, quality))
                } finally { done.countDown() }
            }
            override fun onFailure(errorCode: Int) { done.countDown() }
        })
        done.await(4, TimeUnit.SECONDS)
        return out.get()
    }

    // ------------------------------------------------------------------------------------------------ "agent is in control" banner
    /** Red banner across the top of the phone while the glasses agent is in control (null = hide). Not touchable. */
    fun showBanner(text: String?) {
        main.post {
            val wm = getSystemService(WindowManager::class.java)
            if (text == null) {
                banner?.let { runCatching { wm.removeView(it) } }; banner = null; return@post
            }
            val tv = banner ?: TextView(this).also { v ->
                v.setBackgroundColor(Color.argb(230, 190, 30, 30)); v.setTextColor(Color.WHITE); v.textSize = 13f
                v.setPadding(24, 10, 24, 10); v.gravity = Gravity.CENTER
                val lp = WindowManager.LayoutParams(
                    WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                        WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                    PixelFormat.TRANSLUCENT,
                ).apply { gravity = Gravity.TOP }
                runCatching { wm.addView(v, lp) }
                banner = v
            }
            tv.text = text
        }
    }

    companion object {
        @Volatile var instance: ControlService? = null
            private set
    }
}

object Jpeg {
    fun encode(src: Bitmap, maxSide: Int, quality: Int): ByteArray {
        val k = minOf(1f, maxSide.toFloat() / maxOf(src.width, src.height))
        val b = if (k < 1f) Bitmap.createScaledBitmap(src, maxOf(1, (src.width * k).toInt()), maxOf(1, (src.height * k).toInt()), true) else src
        val o = ByteArrayOutputStream(64 * 1024)
        b.compress(Bitmap.CompressFormat.JPEG, quality, o)
        if (b !== src) b.recycle()
        return o.toByteArray()
    }
}
