package com.serobro.coach.state

import com.serobro.coach.sensors.MotionState

/**
 * Driving / fast-motion detection (DESIGN sections 6 and 8): speed > 20 km/h -> safety-only audio, no visuals.
 *
 * Sources, best first:
 *  1. location speed (opt-in coarse location), or motion.speed_kmh from the glasses
 *  2. motion heuristics: activity state VEHICLE for a while without steps
 *
 * Hysteresis: enter after [enterMs] above threshold, leave after [exitMs] below (traffic lights must not flicker
 * the HUD back on). The user can declare "I'm a passenger", which disables driving mode until motion stops.
 */
class DrivingDetector(
    private val thresholdKmh: Float = 20f,
    private val enterMs: Long = 4_000,
    private val exitMs: Long = 60_000,
) {
    var driving: Boolean = false
        private set
    var passenger: Boolean = false

    private var aboveSince: Long? = null
    private var belowSince: Long? = null
    private var lastSpeedMs: Long = Long.MIN_VALUE / 2
    private var lastSpeed: Float = 0f
    private var vehicleSince: Long? = null

    fun onSpeed(kmh: Float, tMs: Long) {
        lastSpeed = kmh; lastSpeedMs = tMs
    }

    /** Update with the motion state; returns the current driving flag. */
    fun update(state: MotionState, cadence: Float, tMs: Long): Boolean {
        val speedFresh = tMs - lastSpeedMs < 15_000
        val fast: Boolean = if (speedFresh) {
            // walking/running at > 20 km/h from GPS noise is filtered by requiring no step cadence (or very high speed)
            lastSpeed > thresholdKmh && (cadence < 60f || lastSpeed > 35f)
        } else {
            if (state == MotionState.VEHICLE && cadence < 30f) {
                val s = vehicleSince ?: tMs.also { vehicleSince = it }
                tMs - s >= 20_000
            } else {
                vehicleSince = null; false
            }
        }
        if (fast) {
            belowSince = null
            val s = aboveSince ?: tMs.also { aboveSince = it }
            if (!driving && tMs - s >= enterMs) driving = true
        } else {
            aboveSince = null
            val s = belowSince ?: tMs.also { belowSince = it }
            if (driving && tMs - s >= exitMs) {
                driving = false
                passenger = false
            }
        }
        return driving && !passenger
    }

    /** True when visuals must be suppressed (driving and not declared passenger). */
    val safetyOnly: Boolean get() = driving && !passenger
}
