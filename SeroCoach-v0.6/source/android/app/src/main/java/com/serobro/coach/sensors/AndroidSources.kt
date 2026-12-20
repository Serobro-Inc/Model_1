package com.serobro.coach.sensors

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.location.LocationListener
import android.location.LocationManager
import android.os.Looper
import android.util.Log
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.emptyFlow
import kotlin.math.sqrt

/**
 * Head pose and gait from the phone/glasses IMU (DESIGN section 2):
 *  - rotation vector -> yaw (azimuth, 0..360) and pitch (deg, negative = looking down)
 *  - step detector -> cadence (steps/min over the last 10 s) and total steps
 *  - activity state from cadence + linear-acceleration energy: still / walking / running / vehicle (smooth, no steps)
 * The pure classification is in [MotionClassifier] so it can be unit tested.
 */
class AndroidMotionSource(private val context: Context) : MotionSource {
    override val samples: Flow<MotionSample> = callbackFlow {
        val sm = context.getSystemService(SensorManager::class.java)
        if (sm == null) {
            awaitClose { }; return@callbackFlow
        }
        val rot = sm.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR) ?: sm.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)
        val step = if (context.checkSelfPermission(Manifest.permission.ACTIVITY_RECOGNITION) == PackageManager.PERMISSION_GRANTED)
            sm.getDefaultSensor(Sensor.TYPE_STEP_DETECTOR) else null
        val lin = sm.getDefaultSensor(Sensor.TYPE_LINEAR_ACCELERATION) ?: sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
        val light = sm.getDefaultSensor(Sensor.TYPE_LIGHT)
        val cls = MotionClassifier()
        val rm = FloatArray(9)
        val remapped = FloatArray(9)
        val ori = FloatArray(3)
        var yaw = 0f
        var pitch = 0f
        var lux: Float? = null
        var lastEmit = 0L
        val gravity = FloatArray(3)
        val listener = object : SensorEventListener {
            override fun onSensorChanged(e: SensorEvent) {
                val now = System.currentTimeMillis()
                when (e.sensor.type) {
                    Sensor.TYPE_ROTATION_VECTOR, Sensor.TYPE_GAME_ROTATION_VECTOR -> {
                        SensorManager.getRotationMatrixFromVector(rm, e.values)
                        // glasses/phone held upright looking forward: camera axis = device -Z -> remap so pitch is head pitch
                        SensorManager.remapCoordinateSystem(rm, SensorManager.AXIS_X, SensorManager.AXIS_Z, remapped)
                        SensorManager.getOrientation(remapped, ori)
                        yaw = ((Math.toDegrees(ori[0].toDouble()).toFloat() + 360f) % 360f)
                        pitch = -Math.toDegrees(ori[1].toDouble()).toFloat()
                    }
                    Sensor.TYPE_STEP_DETECTOR -> cls.onStep(now)
                    Sensor.TYPE_LINEAR_ACCELERATION -> {
                        cls.onAccel(sqrt(e.values[0] * e.values[0] + e.values[1] * e.values[1] + e.values[2] * e.values[2]), now)
                    }
                    Sensor.TYPE_ACCELEROMETER -> {
                        for (i in 0..2) gravity[i] = 0.9f * gravity[i] + 0.1f * e.values[i]
                        val x = e.values[0] - gravity[0]; val y = e.values[1] - gravity[1]; val z = e.values[2] - gravity[2]
                        cls.onAccel(sqrt(x * x + y * y + z * z), now)
                    }
                    Sensor.TYPE_LIGHT -> lux = e.values[0]
                }
                if (now - lastEmit >= 100) { // 10 Hz output
                    lastEmit = now
                    trySend(MotionSample(yaw, pitch, cls.state(now), cls.cadence(now), now, null, lux, cls.steps))
                }
            }

            override fun onAccuracyChanged(s: Sensor?, a: Int) {}
        }
        rot?.let { sm.registerListener(listener, it, SensorManager.SENSOR_DELAY_GAME) }
        step?.let { sm.registerListener(listener, it, SensorManager.SENSOR_DELAY_NORMAL) }
        lin?.let { sm.registerListener(listener, it, SensorManager.SENSOR_DELAY_GAME) }
        light?.let { sm.registerListener(listener, it, SensorManager.SENSOR_DELAY_NORMAL) }
        awaitClose { sm.unregisterListener(listener) }
    }
}

/** Pure gait/activity classifier. */
class MotionClassifier {
    private val stepTimes = ArrayDeque<Long>()
    private val accel = ArrayDeque<Pair<Long, Float>>()
    var steps: Long = 0
        private set
    private var smoothStart: Long? = null

    fun onStep(t: Long) {
        steps++
        stepTimes.addLast(t)
        while (stepTimes.isNotEmpty() && stepTimes.first() < t - 10_000) stepTimes.removeFirst()
    }

    fun onAccel(mag: Float, t: Long) {
        accel.addLast(t to mag)
        while (accel.isNotEmpty() && accel.first().first < t - 3_000) accel.removeFirst()
    }

    fun cadence(now: Long): Float {
        while (stepTimes.isNotEmpty() && stepTimes.first() < now - 10_000) stepTimes.removeFirst()
        if (stepTimes.size < 3) return 0f
        val span = (stepTimes.last() - stepTimes.first()).coerceAtLeast(1)
        return (stepTimes.size - 1) * 60_000f / span
    }

    fun state(now: Long): MotionState {
        val cad = cadence(now)
        val recent = accel.filter { it.first >= now - 3_000 }.map { it.second }
        val energy = if (recent.isEmpty()) 0f else recent.average().toFloat()
        return when {
            cad >= 140f || (cad >= 110f && energy > 6f) -> MotionState.RUNNING.also { smoothStart = null }
            cad >= 40f -> MotionState.WALKING.also { smoothStart = null }
            energy in 0.25f..2.5f && recent.size > 20 -> {
                // sustained low-level vibration without steps: likely a vehicle
                val s = smoothStart ?: now.also { smoothStart = it }
                if (now - s > 15_000) MotionState.VEHICLE else MotionState.STILL
            }
            else -> MotionState.STILL.also { smoothStart = null }
        }
    }
}

/** Opt-in coarse location speed for the driving detector. Fine location is never used. */
class LocationSpeedSource(private val context: Context) : SpeedSource {
    @SuppressLint("MissingPermission")
    override val speeds: Flow<Pair<Float, Long>> = callbackFlow {
        if (context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            awaitClose { }; return@callbackFlow
        }
        val lm = context.getSystemService(LocationManager::class.java)
        var last: android.location.Location? = null
        val l = LocationListener { loc ->
            val sp = if (loc.hasSpeed()) loc.speed * 3.6f else {
                val p = last
                if (p != null && loc.time > p.time) loc.distanceTo(p) / ((loc.time - p.time) / 1000f) * 3.6f else 0f
            }
            last = loc
            trySend(sp to System.currentTimeMillis())
        }
        val provider = if (lm?.isProviderEnabled(LocationManager.NETWORK_PROVIDER) == true) LocationManager.NETWORK_PROVIDER else LocationManager.PASSIVE_PROVIDER
        runCatching { lm?.requestLocationUpdates(provider, 5_000L, 10f, l, Looper.getMainLooper()) }
            .onFailure { Log.w("LocationSpeed", "unavailable", it) }
        awaitClose { lm?.removeUpdates(l) }
    }
}

/**
 * Health Connect fallback for heart rate (DESIGN section 2). Health Connect only exposes *recorded* heart-rate
 * samples (typically written by a watch app every few minutes), so it is a slow fallback, never a live stream.
 *
 * HARDWARE/VENDOR-SPECIFIC: to enable, add `androidx.health.connect:connect-client`, request
 * `android.permission.health.READ_HEART_RATE`, and poll `HealthConnectClient.readRecords(HeartRateRecord::class, ...)`
 * every 60 s, emitting the newest sample. Kept as a stub so the app has no hard dependency on the Health Connect APK.
 */
class HealthConnectHeartSource(@Suppress("unused") private val context: Context) : HeartSource {
    override val samples: Flow<HeartSample> = emptyFlow()
}
