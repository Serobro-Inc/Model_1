package com.serobro.coach.debug

import android.app.Activity
import android.graphics.Typeface
import android.hardware.input.InputManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.Gravity
import android.view.InputDevice
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import com.serobro.coach.device.Air3TouchpadInput
import com.serobro.coach.device.DeviceProfile
import com.serobro.coach.device.HudAction
import com.serobro.coach.device.PointerGestures

/**
 * DEBUG-ONLY input calibration screen for the INMO Air3 (DESIGN 11). Shows and logs (logcat tag "SeroInput") every key and
 * motion event with key code, scan code, repeat count, down/up timing and source device, plus what the Sero mapping
 * ([Air3TouchpadInput] / [PointerGestures]) would do with it. Use it to answer on the real device:
 *   - does a temple tap send ENTER DOWN+UP? does a long hold auto-repeat or deliver ACTION_UP late?
 *   - which DPAD direction is a forward swipe? (then set "Swap swipe direction" in Settings)
 *   - what do the INMO Ring 3 / Touchpad send?
 * Nothing is bound to an action here. Launch: adb shell am start -n com.serobro.coach/com.serobro.coach.debug.InputProbeActivity
 * (own implementation; idea from Norman-w/CodeX-Commander-By-INMO's debug probe, MIT).
 */
class InputProbeActivity : Activity(), InputManager.InputDeviceListener {
    private lateinit var log: TextView
    private lateinit var summary: TextView
    private val lines = ArrayDeque<String>()
    private val keys = Air3TouchpadInput()
    private val pointer = PointerGestures()
    private val main = Handler(Looper.getMainLooper())
    private val downAt = HashMap<Int, Long>()
    private var lastMoveLog = 0L
    private val flush = Runnable { mapped(keys.flush(SystemClock.uptimeMillis()) + pointer.flush(SystemClock.uptimeMillis()), "timer") }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        @Suppress("DEPRECATION")
        window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
        val inset = (30 * resources.displayMetrics.density / 1.5f).toInt() + 12
        summary = TextView(this).apply {
            setTextColor(0xFF8CF0C9.toInt()); textSize = 18f; typeface = Typeface.MONOSPACE; setPadding(inset, inset, inset, 8)
        }
        log = TextView(this).apply {
            setTextColor(0xFFE8FFF6.toInt()); textSize = 15f; typeface = Typeface.MONOSPACE; setPadding(inset, 0, inset, inset)
            gravity = Gravity.BOTTOM
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(0xFF000000.toInt())
            isFocusable = true; isFocusableInTouchMode = true
            addView(summary); addView(log, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))
            requestFocus()
        })
        val p = DeviceProfile.current()
        summary.text = "SERO INPUT PROBE · ${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL} · profile ${p.displayName}\n" +
            "tap / hold 2 s / double tap / swipe fwd, back, up, down / back / volume / ring. BACK twice quickly = exit."
        getSystemService(InputManager::class.java)?.registerInputDeviceListener(this, main)
        listDevices()
    }

    override fun onDestroy() {
        getSystemService(InputManager::class.java)?.unregisterInputDeviceListener(this)
        super.onDestroy()
    }

    private fun listDevices() {
        for (id in InputDevice.getDeviceIds()) {
            val d = InputDevice.getDevice(id) ?: continue
            record("DEV", "id=$id name='${d.name}' sources=0x${d.sources.toString(16)} ext=${d.isExternal} vendor=${d.vendorId} product=${d.productId}")
        }
    }

    override fun onInputDeviceAdded(deviceId: Int) { record("DEV+", InputDevice.getDevice(deviceId)?.name ?: "$deviceId") }
    override fun onInputDeviceRemoved(deviceId: Int) { record("DEV-", "$deviceId") }
    override fun onInputDeviceChanged(deviceId: Int) { record("DEV~", InputDevice.getDevice(deviceId)?.name ?: "$deviceId") }

    private var lastBack = 0L

    override fun dispatchKeyEvent(e: KeyEvent): Boolean {
        val dev = InputDevice.getDevice(e.deviceId)?.name ?: "?"
        val held = if (e.action == KeyEvent.ACTION_UP) downAt.remove(e.keyCode)?.let { " held=${e.eventTime - it}ms" } ?: " (UP without DOWN)" else {
            if (e.repeatCount == 0) downAt[e.keyCode] = e.eventTime; ""
        }
        record("KEY", "${if (e.action == KeyEvent.ACTION_DOWN) "DOWN" else if (e.action == KeyEvent.ACTION_UP) "UP  " else "A${e.action}"} " +
            "${KeyEvent.keyCodeToString(e.keyCode)}(${e.keyCode}) scan=${e.scanCode} rep=${e.repeatCount} flags=0x${e.flags.toString(16)}$held dev='$dev' src=0x${e.source.toString(16)}")
        val r = keys.onKey(e.keyCode, e.action, e.repeatCount, e.eventTime)
        mapped(r.actions, if (r.consumed) "consumed" else "system")
        if (keys.upUnreliable) summary.append("\n!! ACTION_UP looked unreliable -> tap-toggle only")
        reschedule()
        if (e.keyCode == KeyEvent.KEYCODE_BACK && e.action == KeyEvent.ACTION_DOWN) {
            if (e.eventTime - lastBack < 600) finish()
            lastBack = e.eventTime
            return true
        }
        // keep volume/home/power working, swallow everything else so focus doesn't move
        return if (Air3TouchpadInput.isPassThrough(e.keyCode)) super.dispatchKeyEvent(e) else true
    }

    override fun dispatchTouchEvent(e: MotionEvent): Boolean { motion("TOUCH", e); return true }

    override fun dispatchGenericMotionEvent(e: MotionEvent): Boolean { motion("GENERIC", e); return true }

    private fun motion(kind: String, e: MotionEvent) {
        val move = e.actionMasked == MotionEvent.ACTION_MOVE || e.actionMasked == MotionEvent.ACTION_HOVER_MOVE
        if (!move || e.eventTime - lastMoveLog > 150) {
            if (move) lastMoveLog = e.eventTime
            val dev = InputDevice.getDevice(e.deviceId)?.name ?: "?"
            record(kind, "${MotionEvent.actionToString(e.action)} x=${"%.0f".format(e.x)} y=${"%.0f".format(e.y)} p=${e.pointerCount} " +
                "btn=${e.buttonState} vs=${e.getAxisValue(MotionEvent.AXIS_VSCROLL)} hs=${e.getAxisValue(MotionEvent.AXIS_HSCROLL)} dev='$dev' src=0x${e.source.toString(16)}")
        }
        mapped(pointer.onMotion(e), "pointer")
        reschedule()
    }

    private fun reschedule() {
        main.removeCallbacks(flush)
        val next = listOfNotNull(keys.nextCheckMs(), pointer.pendingDeadlineMs).minOrNull() ?: return
        main.postDelayed(flush, (next - SystemClock.uptimeMillis()).coerceAtLeast(10))
    }

    private fun mapped(actions: List<HudAction>, how: String) {
        if (actions.isNotEmpty()) record("MAP", actions.joinToString() + " ($how)")
    }

    private fun record(tag: String, msg: String) {
        Log.i("SeroInput", "$tag $msg")
        lines.addLast("$tag $msg")
        while (lines.size > 22) lines.removeFirst()
        log.text = lines.joinToString("\n")
    }
}
