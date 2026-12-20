package com.serobro.coach.device

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager
import androidx.core.content.ContextCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.util.concurrent.Executor

/** Raw device power state. thermal = PowerManager.THERMAL_STATUS_* (0 none, 1 light, 2 moderate, 3 severe, 4 critical, 5 emergency, 6 shutdown). */
data class PowerState(
    val thermal: Int = 0,
    val batteryPct: Int = 100,
    val charging: Boolean = false,
    val powerSave: Boolean = false,
    /** Battery temperature in deg C (BatteryManager EXTRA_TEMPERATURE / 10), null if unknown. */
    val batteryTempC: Float? = null,
)

/**
 * What the coach may spend right now (DESIGN 9 performance budget + DESIGN 11 power/thermal). Consumed by PerceptionHub
 * (vision rates), CameraXSource (perception fps), ProactiveScheduler (interval multiplier), MascotWebView (avatar fps).
 */
data class PowerBudget(
    val level: Level,
    /** 0..1 multiplier on all optional perception rates (0 = optional perception stopped). */
    val perceptionScale: Float,
    /** Camera -> perception frames per second. */
    val cameraFps: Float,
    /** Face expressions + pose are paused (they are the most expensive optional engines). */
    val pauseFacePose: Boolean,
    /** Multiplier on the proactive minimum interval (>= 1). */
    val proactiveMultiplier: Float,
    /** Avatar render fps cap (WebView companion); 0 = hide the 3D avatar, use the light Canvas figure. */
    val avatarFps: Int,
    /** Short HUD chip text when throttled, null when everything runs normally. */
    val chip: String?,
) {
    enum class Level { NORMAL, WARM, HOT, CRITICAL }

    val throttled: Boolean get() = level != Level.NORMAL
}

/**
 * Pure policy: thermal status + battery -> budget. Hysteresis is handled by the caller (PowerMonitor) by keeping the
 * last level for at least [BudgetHysteresis.minHoldMs]; the policy itself is stateless and unit tested.
 */
object PowerPolicy {
    fun evaluate(s: PowerState, profile: DeviceProfile = DeviceProfile.GENERIC): PowerBudget {
        val baseAvatar = profile.avatarFpsCap
        val hotBattery = (s.batteryTempC ?: 0f) >= 44f
        val warmBattery = (s.batteryTempC ?: 0f) >= 41f
        var level = when {
            s.thermal >= PowerManager.THERMAL_STATUS_CRITICAL -> PowerBudget.Level.CRITICAL
            s.thermal == PowerManager.THERMAL_STATUS_SEVERE || hotBattery -> PowerBudget.Level.HOT
            s.thermal == PowerManager.THERMAL_STATUS_MODERATE || warmBattery -> PowerBudget.Level.WARM
            else -> PowerBudget.Level.NORMAL
        }
        // battery: low battery is treated like warmth (less work), unless charging
        val lowBatt = !s.charging && s.batteryPct < 15
        val midBatt = !s.charging && s.batteryPct < 30
        if (lowBatt && level < PowerBudget.Level.HOT) level = PowerBudget.Level.HOT
        else if ((midBatt || s.powerSave) && level < PowerBudget.Level.WARM) level = PowerBudget.Level.WARM
        if (s.thermal == PowerManager.THERMAL_STATUS_LIGHT && level == PowerBudget.Level.NORMAL) {
            // light: tiny trim only, no chip
            return PowerBudget(level, 0.75f, 3f, false, 1f, baseAvatar, null)
        }
        val chip = when {
            level == PowerBudget.Level.NORMAL -> null
            lowBatt -> "BATTERY ${s.batteryPct}% · LITE"
            level == PowerBudget.Level.CRITICAL -> "HOT · PAUSED"
            level == PowerBudget.Level.HOT -> if (s.thermal >= 3 || hotBattery) "HOT · LITE" else "BATTERY ${s.batteryPct}% · LITE"
            midBatt && s.thermal < 2 && !warmBattery -> "BATTERY ${s.batteryPct}%"
            s.powerSave && s.thermal < 2 && !warmBattery -> "SAVER · LITE"
            else -> "WARM · LITE"
        }
        return when (level) {
            PowerBudget.Level.NORMAL -> PowerBudget(level, 1f, 4f, false, 1f, baseAvatar, null)
            PowerBudget.Level.WARM -> PowerBudget(level, 0.5f, 2f, false, 1.5f, minOf(baseAvatar, 24), chip)
            PowerBudget.Level.HOT -> PowerBudget(level, 0.25f, 1f, true, 2f, minOf(baseAvatar, 15), chip)
            PowerBudget.Level.CRITICAL -> PowerBudget(level, 0f, 0.5f, true, 3f, 0, chip)
        }
    }
}

/**
 * Android side: PowerManager thermal listener (API 29+) + sticky battery broadcast + power-save changes -> [state] and
 * [budget]. A level may only go DOWN (cooler) after it has been held for [BudgetHysteresis.minHoldMs], so the HUD doesn't flicker.
 */
class PowerMonitor(private val context: Context, private val profile: () -> DeviceProfile) {
    private val _state = MutableStateFlow(PowerState())
    val state: StateFlow<PowerState> = _state.asStateFlow()
    private val _budget = MutableStateFlow(PowerPolicy.evaluate(PowerState(), DeviceProfile.GENERIC))
    val budget: StateFlow<PowerBudget> = _budget.asStateFlow()
    val hysteresis = BudgetHysteresis()
    private var started = false
    private val pm = context.getSystemService(PowerManager::class.java)
    private val thermalListener = PowerManager.OnThermalStatusChangedListener { st -> update { it.copy(thermal = st) } }

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            when (i.action) {
                Intent.ACTION_BATTERY_CHANGED -> update { readBattery(i, it) }
                PowerManager.ACTION_POWER_SAVE_MODE_CHANGED -> update { it.copy(powerSave = pm?.isPowerSaveMode == true) }
            }
        }
    }

    fun start() {
        if (started) return
        started = true
        val exec: Executor = ContextCompat.getMainExecutor(context)
        runCatching { pm?.addThermalStatusListener(exec, thermalListener) }
        val f = IntentFilter().apply { addAction(Intent.ACTION_BATTERY_CHANGED); addAction(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED) }
        val sticky = runCatching { ContextCompat.registerReceiver(context, receiver, f, ContextCompat.RECEIVER_NOT_EXPORTED) }.getOrNull()
        update { s ->
            var n = s.copy(thermal = pm?.currentThermalStatus ?: 0, powerSave = pm?.isPowerSaveMode == true)
            sticky?.let { n = readBattery(it, n) }
            n
        }
    }

    fun stop() {
        if (!started) return
        started = false
        runCatching { pm?.removeThermalStatusListener(thermalListener) }
        runCatching { context.unregisterReceiver(receiver) }
    }

    /** Thermal headroom forecast (0..1+, >= 1 means throttling soon), or null. Logged by the InputProbe/diagnostics. */
    fun headroom(): Float? = if (Build.VERSION.SDK_INT >= 30) runCatching { pm?.getThermalHeadroom(10) }.getOrNull()?.takeIf { !it.isNaN() } else null

    private fun readBattery(i: Intent, s: PowerState): PowerState {
        val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
        val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
        val pct = if (level >= 0 && scale > 0) level * 100 / scale else s.batteryPct
        val plugged = i.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0
        val t = i.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Int.MIN_VALUE).takeIf { it != Int.MIN_VALUE }?.let { it / 10f }
        return s.copy(batteryPct = pct, charging = plugged, batteryTempC = t ?: s.batteryTempC)
    }

    private fun update(f: (PowerState) -> PowerState) {
        val s = f(_state.value)
        _state.value = s
        val now = System.currentTimeMillis()
        val next = PowerPolicy.evaluate(s, profile())
        val cur = _budget.value
        _budget.value = hysteresis.apply(cur, next, now)
    }
}

/** Hysteresis: a warmer level applies at once, a cooler one only after it was held for [minHoldMs]. Pure, unit tested. */
class BudgetHysteresis(var minHoldMs: Long = 60_000L) {
    private var levelSinceMs = Long.MIN_VALUE

    fun apply(cur: PowerBudget, next: PowerBudget, now: Long): PowerBudget {
        if (levelSinceMs == Long.MIN_VALUE || next.level > cur.level) { levelSinceMs = now; return next }
        if (next.level == cur.level) return next
        return if (now - levelSinceMs >= minHoldMs) { levelSinceMs = now; next } else cur
    }
}
