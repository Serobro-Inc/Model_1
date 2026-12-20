package com.serobro.coach.hud

import android.content.Intent
import android.content.pm.ActivityInfo
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.core.withInfiniteAnimationFrameMillis
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.serobro.coach.SeroApp
import com.serobro.coach.brain.Point
import com.serobro.coach.brain.WebParse
import com.serobro.coach.core.AvatarStyle
import com.serobro.coach.device.Air3TouchpadInput
import com.serobro.coach.device.DeviceProfile
import com.serobro.coach.device.HudAction
import com.serobro.coach.device.PointerGestures
import com.serobro.coach.service.CoachEngine
import com.serobro.coach.service.CoachForegroundService
import com.serobro.coach.state.Mapping2D

/**
 * Glasses HUD (DESIGN 2, 3, 8, 11): full-screen black (= transparent on a waveguide), immersive, screen kept on,
 * landscape. On the INMO Air3 the layout uses the 1920x1080 / 30 px-corner profile and DESIGN 11 text sizes.
 * Input: the Air3 temple touchpad keys ([Air3TouchpadInput]: tap = talk toggle, hold = hold-to-talk, double tap = what is
 * this, swipe fwd/back = next/prev card, up = dismiss, down = menu, back = close), the INMO Ring/Touchpad pointer and a
 * phone touchscreen ([PointerGestures]). Volume / home / power stay with the system.
 * Layers: companion (WebView lifelike/cartoon or Canvas) in the bottom 35 %, HUD cards, reticle (head-gaze), chips
 * (sources, power, status), safety frame, indicators. Driving mode hides all visuals.
 */
class GlassesHudActivity : ComponentActivity() {
    private val keys = Air3TouchpadInput()
    private val pointer = PointerGestures()
    private val main = Handler(Looper.getMainLooper())
    private val app get() = application as SeroApp
    private val flushRunnable = Runnable { flushInput() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (app.engine.profile.isAir3) requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        hideSystemBars()
        // INMO firmware re-shows the bars at times: re-hide after layout settles (learned from inmo-air3-assist HudChrome)
        window.decorView.post { hideSystemBars() }
        window.decorView.postDelayed({ hideSystemBars() }, 1000)
        pointer.slopPx = 24f * resources.displayMetrics.density
        CoachForegroundService.start(this)
        val webAvailable = app.hasWebMascot()
        setContent { HudScreen(app, webAvailable) }
    }

    override fun onResume() {
        super.onResume()
        hideSystemBars()
        val s = app.repo.settings.value
        keys.swapHorizontal = s.swapSwipe; keys.mode = s.talkKey
        pointer.swapHorizontal = s.swapSwipe
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars() else dispatch(keys.reset())
    }

    override fun onPause() {
        dispatch(keys.reset())
        super.onPause()
    }

    private fun hideSystemBars() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
        @Suppress("DEPRECATION")
        window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or View.SYSTEM_UI_FLAG_FULLSCREEN or
            View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or
            View.SYSTEM_UI_FLAG_LAYOUT_STABLE
    }

    // ---------------------------------------------------------------------------------------------------- input
    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        val leave = event.keyCode == KeyEvent.KEYCODE_BACK && event.action == KeyEvent.ACTION_DOWN && nothingToClose()
        val r = keys.onKey(event.keyCode, event.action, event.repeatCount, event.eventTime)
        dispatch(r.actions)
        scheduleFlush()
        if (r.consumed) {
            if (leave) finish() // BACK with nothing to close leaves the HUD
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    private fun nothingToClose(): Boolean {
        val h = app.engine.hud.value
        return !h.menuOpen && h.aligning == null && !h.speaking && !h.listening
    }

    override fun dispatchTouchEvent(ev: MotionEvent): Boolean {
        // the urgent "Call" button must stay clickable
        if (app.engine.hud.value.safetyLevel == "urgent") return super.dispatchTouchEvent(ev)
        dispatch(pointer.onMotion(ev))
        scheduleFlush()
        return true
    }

    override fun dispatchGenericMotionEvent(ev: MotionEvent): Boolean {
        if (ev.actionMasked == MotionEvent.ACTION_SCROLL) {
            val acts = pointer.onMotion(ev)
            if (acts.isNotEmpty()) { dispatch(acts); return true }
        }
        return super.dispatchGenericMotionEvent(ev)
    }

    private fun dispatch(actions: List<HudAction>) = actions.forEach { app.engine.onHudAction(it) }

    private fun scheduleFlush() {
        main.removeCallbacks(flushRunnable)
        val next = listOfNotNull(keys.nextCheckMs(), pointer.pendingDeadlineMs).minOrNull() ?: return
        main.postDelayed(flushRunnable, (next - SystemClock.uptimeMillis()).coerceAtLeast(10))
    }

    private fun flushInput() {
        val now = SystemClock.uptimeMillis()
        dispatch(keys.flush(now) + pointer.flush(now))
        scheduleFlush()
    }
}

private val HudText = Color(0xFFE8FFF6)
private val HudAccent = Color(0xFF8CF0C9)
private val Mint = Color(0xFF8CF0C9)
private val Brass = Color(0xFFC6A35C)
private val Urgent = Color(0xFFFF3B3B)
private val Amber = Color(0xFFFFB703)

/** Text sizes per profile (DESIGN 11 on the Air3: body >= 20 sp, key line ~34 sp). */
private data class HudType(val key: TextUnit, val body: TextUnit, val card: TextUnit, val small: TextUnit, val micro: TextUnit, val chipW: Int, val labelW: Int)

private fun hudType(p: DeviceProfile) = if (p.isAir3) HudType(p.keyLineSp.sp, p.bodySp.sp, 24.sp, p.smallSp.sp, 13.sp, 520, 200)
else HudType(18.sp, 15.sp, 18.sp, 13.sp, 9.sp, 280, 100)

@Composable
private fun HudScreen(app: SeroApp, webAvailable: Boolean) {
    val engine = app.engine
    val hud by engine.hud.collectAsState()
    val phoneUi by engine.phone.ui.collectAsState()
    val pose by engine.pose.collectAsState()
    val settings by app.repo.settings.collectAsState()
    val mascot by app.repo.mascot.collectAsState()
    val profile = remember(settings.air3Mode) { engine.profile }
    val type = remember(profile) { hudType(profile) }
    // renderer chain: lifelike -> cartoon -> canvas
    var renderer by remember(settings.avatarStyle) {
        mutableStateOf(
            if (!webAvailable) "canvas" else when (settings.avatarStyle) {
                AvatarStyle.LIFELIKE -> if (app.hasLifelike()) "lifelike" else "cartoon"
                AvatarStyle.CARTOON -> "cartoon"
                AvatarStyle.CANVAS -> "canvas"
            },
        )
    }
    var tS by remember { mutableFloatStateOf(0f) }
    var now by remember { mutableStateOf(System.currentTimeMillis()) }
    val placement = remember { CompanionPlacement() }
    var place by remember { mutableStateOf(CompanionPlacement.Placement(0.8f, 0.85f, true, 0, 1f, true)) }
    val camToDisplay = remember(settings.hudCalibration, settings.headGaze, settings.cameraFovDeg, hud.headGaze) {
        settings.hudCalibration?.let { Mapping2D(it) }
            ?: if (hud.headGaze || profile.isAir3) engine.headGazeCalibration().cameraToDisplayMapping() else Mapping2D.IDENTITY
    }
    placement.hFovDeg = if (profile.isAir3) profile.horizontalFovDeg else settings.displayFovDeg
    val inset = with(LocalDensity.current) { profile.cornerInsetPx.toDp() }

    LaunchedEffect(Unit) {
        var last = 0L
        while (true) {
            withInfiniteAnimationFrameMillis { ms ->
                val dt = if (last == 0L) 0f else (ms - last) / 1000f
                last = ms
                tS += dt
                now = System.currentTimeMillis()
                place = placement.update(engine.pose.value, dt)
            }
        }
    }

    BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black)) {
        val w = maxWidth
        val h = maxHeight
        if (hud.driving) {
            // Driving: no visuals at all (safety-only audio). A tiny dim dot shows the app is alive.
            Box(Modifier.align(Alignment.BottomEnd).padding(8.dp + inset).size(4.dp).background(Color(0xFF202020), RoundedCornerShape(2.dp)))
            return@BoxWithConstraints
        }
        val urgent = hud.safetyLevel == "urgent"
        val useWeb = renderer != "canvas" && hud.avatarFps > 0
        val breath = hud.exercise?.breathPhase(now)?.let { (ph, p) -> when (ph) { 0 -> p; 1 -> 1f; 2 -> 1f - p; else -> 0f } }

        // ---- companion layer (bottom 35 %) ----
        if (useWeb) {
            key(renderer) {
                AndroidView(
                    factory = { ctx ->
                        lateinit var view: MascotWebView
                        view = MascotWebView(
                            ctx,
                            BridgeConfig(renderer, fpsCap = minOf(profile.avatarFpsCap, hud.avatarFps.coerceAtLeast(1)), maxAvatars = profile.maxAvatars, lowPower = profile.isAir3),
                            onFailed = {
                                engine.clearAudioSink(view)       // only this view: never unhook its replacement
                                renderer = if (renderer == "lifelike") "cartoon" else "canvas"
                            },
                            hubUrl = { app.repo.settings.value.hubUrl },
                            hubToken = { app.repo.settings.value.hubToken },
                        )
                        view.also { v -> engine.setAudioSink(v) }
                    },
                    onRelease = { engine.clearAudioSink(it); it.destroy() },
                    modifier = Modifier.fillMaxSize(),
                    update = { v ->
                        v.setFps(minOf(profile.avatarFpsCap, hud.avatarFps))
                        v.syncVisual(hud.visualId, hud.visualJson, hud.visualStep)
                        v.send(
                            BridgeState(
                                headYaw = pose.yaw, headPitch = pose.pitch, walking = pose.walking, cadence = pose.cadence,
                                emotion = hud.emotion, gesture = hud.gesture, gestureId = hud.handoff?.startMs ?: 0,
                                pointAt = hud.pointAt?.let { p -> HudLayout.mapPoint(p, camToDisplay) }?.let { BridgePoint(it.x, it.y) },
                                pointAtId = hud.pointAt?.hashCode()?.toLong() ?: 0,
                                coach = BridgeCoach(hud.coachId, hud.coachName, hud.handoff?.takeIf { it.coachId == hud.coachId }?.let {
                                    app.prompts.coaches.firstOrNull { c -> c.id == it.coachId }?.let { c -> BridgeLook.of(c, it.name) }
                                        ?: BridgeLook(it.archetype, it.name, "#%06X".format(it.color and 0xFFFFFF), "#FFFFFF")
                                }),
                                look = BridgeLook(
                                    if (mascot.archetype == "lookalike") "human" else mascot.archetype, mascot.name, mascot.primary, mascot.secondary,
                                    mascot.outfit, mascot.accessory, mascot.hairStyle, mascot.skin, mascot.hair, mascot.eyes,
                                ),
                                speaking = hud.speaking,
                                breath = breath,
                            ),
                        )
                    },
                )
            }
        } else {
            val look = FigureLook(mascot.archetype, Color(CoachEngine.parseColor(mascot.primary)), Color(CoachEngine.parseColor(mascot.secondary)), mascot.accessory)
            val specialist = hud.handoff?.takeIf { it.entering && hud.coachId == it.coachId && profile.maxAvatars > 1 }?.let {
                FigureLook(it.archetype, Color(it.color), Color(0xFFFFFFFF)) to ((now - it.startMs) / 1200f).coerceIn(0f, 1f)
            }
            CanvasCompanion(Modifier.fillMaxSize(), place, look, hud.emotion, hud.gesture, pose.walking, pose.cadence, tS,
                speaking = hud.speaking, breath = breath, specialist = specialist)
        }

        // ---- HUD items (the swipe-focused card is highlighted) ----
        val placed = HudLayout.place(hud.items.map { it.item }, camToDisplay, pose.walking, urgent)
        for ((i, p) in placed.withIndex()) {
            val isLabel = p.item.kind == "label"
            val boxW = if (isLabel) type.labelW.dp else type.chipW.dp
            val x = (w * p.x - (if (p.centred) boxW / 2 else 0.dp)).coerceIn(inset, (w - inset - boxW).coerceAtLeast(inset))
            val y = (h * p.y).coerceIn(inset, (h - inset - 40.dp).coerceAtLeast(inset))
            HudChip(p.item.kind, p.item.text, urgent, type, focused = placed.size > 1 && i == hud.focusIndex,
                Modifier.offset(x = x, y = y).widthIn(max = boxW))
            if (isLabel) {
                Canvas(Modifier.offset(x = w * p.x - 4.dp, y = h * p.y + if (profile.isAir3) 36.dp else 26.dp).size(8.dp)) { drawCircle(HudAccent, size.minDimension / 2) }
            }
        }

        // ---- point_at ping ----
        HudLayout.mapPoint(hud.pointAt, camToDisplay)?.let { pt ->
            Canvas(Modifier.offset(x = w * pt.x - 14.dp, y = h * pt.y - 14.dp).size(28.dp)) {
                val r = size.minDimension / 2 * (0.6f + 0.4f * ((tS * 2f) % 1f))
                drawCircle(HudAccent, r, style = Stroke(width = 3f))
            }
        }

        // ---- head-gaze reticle (display centre = gaze point) ----
        if (hud.headGaze && settings.showReticle && !urgent && hud.aligning == null) {
            Canvas(Modifier.align(Alignment.Center).size(if (profile.isAir3) 22.dp else 16.dp)) {
                drawCircle(HudAccent.copy(alpha = 0.55f), size.minDimension / 2, style = Stroke(2f))
                drawCircle(HudAccent.copy(alpha = 0.8f), 2.5f)
            }
        }

        // ---- breathing ring / exercise ----
        hud.exercise?.let { ex ->
            val ph = ex.breathPhase(now)
            Box(Modifier.align(Alignment.TopCenter).padding(top = 24.dp + inset), contentAlignment = Alignment.Center) {
                if (ph != null) {
                    val (phase, prog) = ph
                    val scale = when (phase) { 0 -> 0.5f + 0.5f * prog; 1 -> 1f; 2 -> 1f - 0.5f * prog; else -> 0.5f }
                    Canvas(Modifier.size(if (profile.isAir3) 160.dp else 120.dp)) {
                        drawCircle(HudAccent.copy(alpha = 0.25f), size.minDimension / 2, style = Stroke(2f))
                        drawCircle(HudAccent, size.minDimension / 2 * scale, style = Stroke(6f))
                    }
                    Text(listOf("In", "Hold", "Out", "Hold")[phase], color = HudText, fontSize = type.body)
                }
            }
            Text(ex.currentHud, color = HudText, fontSize = type.body, textAlign = TextAlign.Center,
                modifier = Modifier.align(Alignment.TopCenter).padding(top = (if (profile.isAir3) 196.dp else 152.dp) + inset))
        }

        // ---- calibration target (BLE eye tracker) ----
        hud.calibrating?.let { i ->
            val t = engine.calibrationTargets[i]
            val (x, y) = camToDisplay.map(t.first, t.second)
            Canvas(Modifier.offset(x = w * x - 12.dp, y = h * y - 12.dp).size(24.dp)) {
                drawCircle(Color.White, size.minDimension / 2, style = Stroke(3f))
                drawCircle(Urgent, 4f)
            }
        }

        // ---- head-gaze alignment overlay ----
        hud.aligning?.let { i -> AlignOverlay(engine, i, hud.alignPreview, hud.alignMarker, type, w, h) }

        // ---- v0.6 phone mode: the mirrored phone screen + what the agent is doing ----
        if (phoneUi.mode && !urgent) PhoneMirror(engine, phoneUi, type, w, h, inset)

        // ---- caption (what the coach says), upper periphery: the key line ----
        if (hud.caption.isNotBlank() && !urgent && hud.aligning == null) {
            Text(
                hud.caption, color = HudText.copy(alpha = 0.9f), fontSize = if (profile.isAir3) type.body * 1.2f else 14.sp, textAlign = TextAlign.Center,
                modifier = Modifier.align(Alignment.TopCenter).fillMaxWidth().padding(horizontal = 48.dp + inset, vertical = 4.dp + inset),
                maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
        }

        // ---- HUD state readout under the mentor (turn.readout) ----
        HudLayout.readoutLine(hud.readout, hud.readoutUntilMs, now, urgent)?.let { line ->
            val rx = (place.takeIf { it.visible }?.x ?: 0.5f).coerceIn(0.25f, 0.75f)
            Column(Modifier.offset(x = w * rx - 150.dp, y = h * 0.62f).widthIn(max = 300.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Text("◉ SERO · " + hud.coachName.uppercase(), color = Brass, fontSize = type.micro, fontFamily = FontFamily.Monospace, letterSpacing = 2.sp)
                Text(
                    line, color = Mint, fontSize = if (profile.isAir3) type.small else 11.sp, fontFamily = FontFamily.Monospace, textAlign = TextAlign.Center, maxLines = 2,
                    modifier = Modifier.border(1.dp, Mint.copy(alpha = 0.3f), RoundedCornerShape(3.dp)).padding(horizontal = 8.dp, vertical = 3.dp),
                )
            }
        }

        // ---- lens chrome + chips (status, sources) ----
        if (!urgent) {
            Column(Modifier.align(Alignment.TopStart).padding(10.dp + inset)) {
                Text("◉ LIVE · " + if (hud.headGaze) "HEAD GAZE" else "FIELD OF VIEW", color = Brass.copy(alpha = 0.8f), fontSize = type.micro,
                    fontFamily = FontFamily.Monospace, letterSpacing = 2.sp)
                hud.status?.let { Text(it.uppercase().take(48), color = Mint.copy(alpha = 0.85f), fontSize = type.micro, fontFamily = FontFamily.Monospace) }
            }
            Column(Modifier.align(Alignment.BottomStart).padding(10.dp + inset)) {
                if (hud.sources.isNotEmpty() && now < hud.sourcesUntilMs) {
                    MonoChip("SOURCE · " + hud.sources.joinToString(" · ") { WebParse.hostOf(it.url).ifBlank { it.title } }.take(60), Mint, type)
                }
                HudLayout.fnirsLabel(engine.snapshot.value?.fnirs?.quality)?.let { lbl ->
                    Text(lbl, color = Mint.copy(alpha = 0.8f), fontSize = type.micro, fontFamily = FontFamily.Monospace, letterSpacing = 2.sp)
                }
            }
        }

        // ---- quick menu (swipe down) ----
        if (hud.menuOpen && !urgent) {
            Column(
                Modifier.align(Alignment.CenterStart).padding(start = 40.dp + inset).border(1.dp, HudAccent.copy(alpha = 0.6f), RoundedCornerShape(12.dp))
                    .padding(horizontal = 16.dp, vertical = 10.dp),
            ) {
                engine.menuItems.forEachIndexed { i, label ->
                    val sel = i == hud.menuIndex
                    Text((if (sel) "▶ " else "   ") + label, color = if (sel) HudAccent else HudText.copy(alpha = 0.75f),
                        fontSize = type.body, fontWeight = if (sel) FontWeight.SemiBold else FontWeight.Normal)
                }
            }
        }

        // ---- urgent safety frame + one-tap call ----
        if (urgent) {
            Box(Modifier.fillMaxSize().padding(inset).border(4.dp, Urgent, RoundedCornerShape(if (profile.isAir3) 20.dp else 0.dp)))
            Row(
                Modifier.align(Alignment.Center).offset(y = 80.dp)
                    .background(Urgent, RoundedCornerShape(24.dp))
                    .clickable {
                        app.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + hud.emergencyNumber)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    }
                    .padding(horizontal = 24.dp, vertical = 12.dp),
            ) { Text("Call ${hud.emergencyNumber}", color = Color.White, fontWeight = FontWeight.Bold, fontSize = if (profile.isAir3) type.key else 20.sp) }
        }

        // ---- indicators (incl. the thermal/battery chip) ----
        Column(Modifier.align(Alignment.TopEnd).padding(8.dp + inset), horizontalAlignment = Alignment.End) {
            if (hud.privacyPaused) Indicator("PRIVACY PAUSE", Amber, type)
            else if (hud.cameraActive) Indicator("CAM", Urgent, type)
            if (hud.listening) Indicator("LISTENING", HudAccent, type)
            if (hud.thinking) Indicator("…", HudAccent, type)
            hud.powerChip?.let { Indicator(it, Amber, type) }
            hud.error?.let { Indicator("offline", Color(0xFF888888), type) }
        }
    }
}

/**
 * The phone screen (Sero Phone Link MJPEG) centred, portrait, ~80 % of the display height; red frame + banner while the
 * agent is in control, the agent's question in amber, its current step on the left.
 */
@Composable
private fun PhoneMirror(engine: CoachEngine, ui: com.serobro.coach.phone.PhoneUi, type: HudType, w: Dp, h: Dp, inset: Dp) {
    val frame by engine.phone.frame.collectAsState()
    val img = remember(frame) { frame?.asImageBitmap() }
    val task = ui.task
    val controlling = task.active
    val ph = h * 0.80f
    val aspect = frame?.let { it.width.toFloat() / it.height.coerceAtLeast(1) } ?: 0.46f
    val pw = ph * aspect
    Box(
        Modifier.offset(x = w * 0.5f - pw / 2, y = h * 0.12f).size(width = pw, height = ph)
            .border(if (controlling) 3.dp else 1.dp, if (controlling) Urgent else HudAccent.copy(alpha = 0.45f), RoundedCornerShape(12.dp))
            .padding(3.dp),
        contentAlignment = Alignment.Center,
    ) {
        if (img != null) Image(img, null, Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
        else Text(if (ui.link == "connecting" || ui.link.isBlank()) "Connecting to your phone…" else ui.link, color = HudText.copy(alpha = 0.8f),
            fontSize = type.small, textAlign = TextAlign.Center, modifier = Modifier.padding(12.dp))
    }
    if (controlling) {
        Text(
            "● AGENT CONTROLLING PHONE · SAY \"STOP\"", color = Urgent, fontSize = type.micro, fontFamily = FontFamily.Monospace,
            letterSpacing = 2.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
            modifier = Modifier.offset(x = w * 0.5f - 260.dp, y = h * 0.12f - 22.dp).width(520.dp),
        )
    }
    // left column: what the agent is doing / asking
    Column(Modifier.offset(x = 24.dp + inset, y = h * 0.30f).widthIn(max = (w * 0.5f - pw / 2 - 40.dp).coerceAtLeast(160.dp))) {
        Text("◉ PHONE" + if (ui.link == "live") " · LIVE" else "", color = Brass, fontSize = type.micro, fontFamily = FontFamily.Monospace, letterSpacing = 2.sp)
        when {
            task.question != null -> Text("? " + task.question + "\n(say yes, no or stop)", color = Amber, fontSize = type.body, fontWeight = FontWeight.SemiBold)
            controlling -> {
                Text(task.goal, color = HudText, fontSize = type.small, maxLines = 3, overflow = TextOverflow.Ellipsis)
                Text("step ${task.step} · ${task.activity}".take(80), color = Mint, fontSize = type.micro, fontFamily = FontFamily.Monospace)
            }
            task.summary.isNotBlank() && task.status != com.serobro.coach.phone.PhoneTaskState.Status.IDLE ->
                Text(task.summary, color = HudText.copy(alpha = 0.85f), fontSize = type.small, maxLines = 4, overflow = TextOverflow.Ellipsis)
            else -> Text("Say what to do, e.g. \"open WhatsApp\".\nBack = leave phone mode.", color = HudText.copy(alpha = 0.7f), fontSize = type.small)
        }
    }
}

@Composable
private fun AlignOverlay(engine: CoachEngine, step: Int, preview: ByteArray?, marker: Point?, type: HudType, w: Dp, h: Dp) {
    val (tx, ty) = engine.alignTargets[step]
    // the dot the user looks through
    Canvas(Modifier.offset(x = w * tx - 14.dp, y = h * ty - 14.dp).size(28.dp)) {
        drawCircle(Color.White, size.minDimension / 2, style = Stroke(3f))
        drawCircle(Urgent, 5f)
    }
    // camera thumbnail with the movable cross (top-right, out of the line of sight)
    val bmp = remember(preview) { preview?.let { runCatching { BitmapFactory.decodeByteArray(it, 0, it.size)?.asImageBitmap() }.getOrNull() } }
    Box(Modifier.offset(x = w * 0.62f, y = h * 0.06f).size(width = w * 0.34f, height = w * 0.34f * 0.5625f).border(1.dp, HudAccent)) {
        bmp?.let { Image(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds, alpha = 0.85f) }
        marker?.let { m ->
            BoxWithConstraints(Modifier.fillMaxSize()) {
                Canvas(Modifier.offset(x = maxWidth * m.x - 10.dp, y = maxHeight * m.y - 10.dp).size(20.dp)) {
                    val c = size.minDimension / 2
                    drawLine(Urgent, Offset(0f, c), Offset(size.width, c), 3f)
                    drawLine(Urgent, Offset(c, 0f), Offset(c, size.height), 3f)
                }
            }
        }
    }
    Text(
        "Align ${step + 1}/${engine.alignTargets.size}: look through the dot at a small thing.\nSwipe to put the cross on it in the camera view, tap to confirm. Back = done.",
        color = HudText, fontSize = type.body, textAlign = TextAlign.Center,
        modifier = Modifier.offset(x = w * 0.1f, y = h * 0.62f).widthIn(max = w * 0.8f),
    )
}

@Composable
private fun Indicator(text: String, c: Color, type: HudType) {
    Row(Modifier.padding(2.dp), verticalAlignment = Alignment.CenterVertically) {
        Canvas(Modifier.size(8.dp)) { drawCircle(c, size.minDimension / 2) }
        Spacer(Modifier.width(4.dp))
        Text(text, color = c, fontSize = type.micro)
    }
}

@Composable
private fun MonoChip(text: String, c: Color, type: HudType) {
    Text(text, color = c, fontSize = type.micro, fontFamily = FontFamily.Monospace, letterSpacing = 1.sp, maxLines = 1,
        modifier = Modifier.border(1.dp, c.copy(alpha = 0.4f), RoundedCornerShape(3.dp)).padding(horizontal = 6.dp, vertical = 2.dp))
}

@Composable
private fun HudChip(kind: String, text: String, urgent: Boolean, type: HudType, focused: Boolean, modifier: Modifier) {
    val border = when {
        urgent -> Urgent
        focused -> HudAccent
        kind == "breath" || kind == "label" -> HudAccent
        else -> HudText.copy(alpha = 0.6f)
    }
    val prefix = when (kind) { "step" -> "→ "; "checklist" -> "☐ "; "tip" -> "· "; else -> "" }
    Box(modifier.border(if (urgent || focused) 3.dp else 1.dp, border, RoundedCornerShape(10.dp)).padding(horizontal = 10.dp, vertical = 6.dp)) {
        Text(
            prefix + text, color = if (urgent) Color.White else HudText,
            fontSize = if (kind == "card" || urgent) type.card else if (kind == "label") type.small else type.body,
            fontWeight = if (kind == "card" || urgent) FontWeight.SemiBold else FontWeight.Normal,
        )
    }
}
