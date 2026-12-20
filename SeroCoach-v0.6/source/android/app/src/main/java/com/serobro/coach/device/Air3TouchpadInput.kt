package com.serobro.coach.device

import android.view.KeyEvent
import android.view.MotionEvent
import kotlin.math.abs
import kotlin.math.hypot

/** HUD commands produced by the glasses' controls (DESIGN 11 mapping). */
enum class HudAction {
    /** Tap: start talking, or stop listening / stop speaking if already active. */
    TALK_TOGGLE,
    /** Hold-to-talk: key held -> start listening; released -> stop (the recogniser finalises). */
    TALK_START, TALK_STOP,
    /** Swipe forward / back: next / previous HUD card (or coach card). */
    NEXT, PREV,
    /** Swipe up: dismiss the HUD cards. */
    DISMISS,
    /** Swipe down: open / close the quick menu. */
    MENU,
    /** Double tap: "what am I looking at?". */
    WHAT_IS_THIS,
    /** Back key: close menu / stop / leave the HUD. */
    BACK,
}

/** How the talk key behaves. AUTO = tap toggles, holding > [Air3TouchpadInput.holdMs] = hold-to-talk (needs ACTION_UP). */
enum class TalkKeyMode { AUTO, TOGGLE_ONLY, ON_DOWN }

/**
 * Pure key state machine for the INMO Air3 right-temple touchpad (`iqs7211e_keys`: KEY_ENTER tap, DPAD swipes,
 * BACK, HOME), the INMO Ring 3 / Touchpad consumer keys (media/navigation) and generic remotes.
 *
 * - Tap (ENTER / DPAD_CENTER / HEADSETHOOK / BUTTON_A / MEDIA_PLAY_PAUSE / SPACE) -> TALK_TOGGLE, after a short wait for
 *   a second tap (double tap -> WHAT_IS_THIS). The caller must call [flush] at [pendingDeadlineMs] (Handler.postDelayed).
 * - Hold (DOWN with repeat, or DOWN held for [holdMs] before UP) -> TALK_START, then TALK_STOP on UP (AUTO mode only).
 *   If the device never sends ACTION_UP (a DOWN arrives while the previous DOWN is still "open"), the machine falls
 *   back to treating every DOWN as a tap ([upUnreliable] becomes true), as recommended in AIR3_INPUT_COMPATIBILITY.
 * - DPAD_RIGHT / MEDIA_NEXT -> NEXT, DPAD_LEFT / MEDIA_PREVIOUS -> PREV ([swapHorizontal] flips them, because which
 *   way is "forward" on the temple has to be checked on the real device), DPAD_UP -> DISMISS, DPAD_DOWN -> MENU.
 * - BACK -> BACK (consumed). HOME, VOLUME_*, POWER are never consumed: the system keeps volume and home.
 *
 * Learned from (not copied): Norman-w/CodeX-Commander-By-INMO (MIT) PttStateMachine + input notes.
 */
class Air3TouchpadInput(
    var mode: TalkKeyMode = TalkKeyMode.AUTO,
    var swapHorizontal: Boolean = false,
    var doubleTapEnabled: Boolean = true,
    val holdMs: Long = 450,
    val doubleTapMs: Long = 320,
) {
    data class Result(val consumed: Boolean, val actions: List<HudAction>)

    private var downAtMs: Long? = null
    private var holding = false
    private var pendingTapAtMs: Long? = null
    var upUnreliable = false
        private set

    /** When a single tap is waiting to see whether a second one follows. */
    val pendingDeadlineMs: Long? get() = pendingTapAtMs?.let { it + doubleTapMs }

    val isHolding: Boolean get() = holding

    fun onKey(keyCode: Int, action: Int, repeatCount: Int, timeMs: Long): Result {
        when {
            isTalkKey(keyCode) -> return Result(true, onTalkKey(action, repeatCount, timeMs))
            isPassThrough(keyCode) -> return Result(false, emptyList())
        }
        if (action != KeyEvent.ACTION_DOWN) {
            // swipes/back act on DOWN; swallow the matching UP so the framework doesn't move focus
            return Result(mapNav(keyCode) != null, emptyList())
        }
        if (repeatCount > 0) return Result(mapNav(keyCode) != null, emptyList())
        val a = mapNav(keyCode) ?: return Result(false, emptyList())
        return Result(true, flushPending(timeMs) + a)
    }

    private fun mapNav(keyCode: Int): HudAction? = when (keyCode) {
        KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent.KEYCODE_MEDIA_NEXT, KeyEvent.KEYCODE_PAGE_DOWN, KeyEvent.KEYCODE_TAB ->
            if (swapHorizontal) HudAction.PREV else HudAction.NEXT
        KeyEvent.KEYCODE_DPAD_LEFT, KeyEvent.KEYCODE_MEDIA_PREVIOUS, KeyEvent.KEYCODE_PAGE_UP ->
            if (swapHorizontal) HudAction.NEXT else HudAction.PREV
        KeyEvent.KEYCODE_DPAD_UP -> HudAction.DISMISS
        KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_MENU -> HudAction.MENU
        KeyEvent.KEYCODE_BACK, KeyEvent.KEYCODE_ESCAPE -> HudAction.BACK
        else -> null
    }

    private fun onTalkKey(action: Int, repeat: Int, t: Long): List<HudAction> {
        if (action == KeyEvent.ACTION_DOWN) {
            if (mode == TalkKeyMode.ON_DOWN || upUnreliable) return tap(t)
            if (repeat > 0) {
                // long press reported as auto-repeat
                if (mode == TalkKeyMode.AUTO && !holding && downAtMs != null) {
                    holding = true; pendingTapAtMs = null
                    return listOf(HudAction.TALK_START)
                }
                return emptyList()
            }
            if (downAtMs != null) {
                // the previous DOWN never got an UP: this firmware path has no reliable ACTION_UP -> taps only from now on
                upUnreliable = true
                downAtMs = null
                if (holding) { holding = false; return listOf(HudAction.TALK_STOP) } // acts as the 2nd tap of a toggle
                return tap(t)
            }
            downAtMs = t
            return emptyList()
        }
        if (action == KeyEvent.ACTION_UP) {
            val d = downAtMs
            downAtMs = null
            if (mode == TalkKeyMode.ON_DOWN || upUnreliable) return emptyList()
            if (holding) { holding = false; return listOf(HudAction.TALK_STOP) }
            if (d == null) return emptyList()
            return tap(t)
        }
        return emptyList()
    }

    /** Called periodically (or at [pendingDeadlineMs]) to emit a single tap once the double-tap window has passed. */
    fun flush(nowMs: Long): List<HudAction> {
        // AUTO hold detection without auto-repeat: if a DOWN is still open past holdMs, start hold-to-talk
        val d = downAtMs
        if (mode == TalkKeyMode.AUTO && !upUnreliable && !holding && d != null && nowMs - d >= holdMs) {
            holding = true; pendingTapAtMs = null
            return listOf(HudAction.TALK_START)
        }
        val p = pendingTapAtMs ?: return emptyList()
        if (nowMs - p < doubleTapMs) return emptyList()
        pendingTapAtMs = null
        return listOf(HudAction.TALK_TOGGLE)
    }

    /** Next time the caller should call [flush] (pending tap or hold detection), or null. */
    fun nextCheckMs(): Long? {
        val d = downAtMs?.takeIf { mode == TalkKeyMode.AUTO && !upUnreliable && !holding }?.let { it + holdMs }
        val p = pendingDeadlineMs
        return listOfNotNull(d, p).minOrNull()
    }

    private fun flushPending(t: Long): List<HudAction> {
        if (pendingTapAtMs == null) return emptyList()
        pendingTapAtMs = null
        return listOf(HudAction.TALK_TOGGLE)
    }

    private fun tap(t: Long): List<HudAction> {
        if (!doubleTapEnabled) return listOf(HudAction.TALK_TOGGLE)
        val p = pendingTapAtMs
        if (p != null && t - p < doubleTapMs) { pendingTapAtMs = null; return listOf(HudAction.WHAT_IS_THIS) }
        pendingTapAtMs = t
        return emptyList()
    }

    /** Cancel any half-finished gesture (activity paused / window lost focus). Returns TALK_STOP if a hold was active. */
    fun reset(): List<HudAction> {
        val wasHolding = holding
        downAtMs = null; holding = false; pendingTapAtMs = null
        return if (wasHolding) listOf(HudAction.TALK_STOP) else emptyList()
    }

    companion object {
        fun isTalkKey(k: Int) = k == KeyEvent.KEYCODE_ENTER || k == KeyEvent.KEYCODE_NUMPAD_ENTER || k == KeyEvent.KEYCODE_DPAD_CENTER ||
            k == KeyEvent.KEYCODE_HEADSETHOOK || k == KeyEvent.KEYCODE_BUTTON_A || k == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE ||
            k == KeyEvent.KEYCODE_SPACE

        /** Keys the system must keep (volume, home, power, app switch, camera). */
        fun isPassThrough(k: Int) = k == KeyEvent.KEYCODE_HOME || k == KeyEvent.KEYCODE_VOLUME_UP || k == KeyEvent.KEYCODE_VOLUME_DOWN ||
            k == KeyEvent.KEYCODE_VOLUME_MUTE || k == KeyEvent.KEYCODE_POWER || k == KeyEvent.KEYCODE_APP_SWITCH ||
            k == KeyEvent.KEYCODE_CAMERA || k == KeyEvent.KEYCODE_ASSIST
    }
}

/**
 * Pure pointer gesture detector for the INMO Touchpad / Ring pointer (and a phone touchscreen): tap, double tap,
 * swipes, plus mouse wheel scrolls (ACTION_SCROLL) -> NEXT/PREV. Coordinates in px; thresholds scale with [slopPx].
 */
class PointerGestures(
    var slopPx: Float = 40f,
    val tapMaxMs: Long = 350,
    val doubleTapMs: Long = 320,
    var swapHorizontal: Boolean = false,
) {
    private var downX = 0f
    private var downY = 0f
    private var downT = 0L
    private var down = false
    private var pendingTapAt: Long? = null
    private var lastScrollAt = Long.MIN_VALUE / 2

    val pendingDeadlineMs: Long? get() = pendingTapAt?.let { it + doubleTapMs }

    fun onDown(x: Float, y: Float, t: Long) { down = true; downX = x; downY = y; downT = t }

    fun onUp(x: Float, y: Float, t: Long): List<HudAction> {
        if (!down) return emptyList()
        down = false
        val dx = x - downX; val dy = y - downY
        val dist = hypot(dx, dy)
        if (dist >= slopPx * 2) {
            pendingTapAt = null
            return listOf(
                if (abs(dx) >= abs(dy)) {
                    if ((dx > 0) xor swapHorizontal) HudAction.NEXT else HudAction.PREV
                } else if (dy < 0) HudAction.DISMISS else HudAction.MENU,
            )
        }
        if (dist <= slopPx && t - downT <= tapMaxMs) {
            val p = pendingTapAt
            if (p != null && t - p < doubleTapMs) { pendingTapAt = null; return listOf(HudAction.WHAT_IS_THIS) }
            pendingTapAt = t
        }
        return emptyList()
    }

    fun cancel() { down = false }

    fun flush(nowMs: Long): List<HudAction> {
        val p = pendingTapAt ?: return emptyList()
        if (nowMs - p < doubleTapMs) return emptyList()
        pendingTapAt = null
        return listOf(HudAction.TALK_TOGGLE)
    }

    /** Wheel / two-finger scroll: one step per 250 ms. vScroll > 0 = up/away. */
    fun onScroll(hScroll: Float, vScroll: Float, t: Long): List<HudAction> {
        if (t - lastScrollAt < 250) return emptyList()
        val h = if (abs(hScroll) >= abs(vScroll)) hScroll else 0f
        val v = if (h == 0f) vScroll else 0f
        val a = when {
            h > 0.1f -> if (swapHorizontal) HudAction.PREV else HudAction.NEXT
            h < -0.1f -> if (swapHorizontal) HudAction.NEXT else HudAction.PREV
            v > 0.1f -> HudAction.PREV
            v < -0.1f -> HudAction.NEXT
            else -> return emptyList()
        }
        lastScrollAt = t
        return listOf(a)
    }

    /** Feeds an Android MotionEvent (touch, or generic scroll). Mouse clicks arrive as DOWN/UP touch events. */
    fun onMotion(e: MotionEvent): List<HudAction> = when (e.actionMasked) {
        MotionEvent.ACTION_DOWN -> { onDown(e.x, e.y, e.eventTime); emptyList() }
        MotionEvent.ACTION_UP -> onUp(e.x, e.y, e.eventTime)
        MotionEvent.ACTION_CANCEL -> { cancel(); emptyList() }
        MotionEvent.ACTION_SCROLL -> onScroll(e.getAxisValue(MotionEvent.AXIS_HSCROLL), e.getAxisValue(MotionEvent.AXIS_VSCROLL), e.eventTime)
        else -> emptyList()
    }
}
