package com.serobro.coach.sensors

import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.flow.flow
import kotlin.math.PI
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

/**
 * Synthetic but physiologically plausible signals so the whole app can be exercised on a plain phone.
 * A shared [MockScenario] lets Settings/the debug panel push the "user" into states (calm, stressed, walking, ...).
 */
object MockScenario {
    enum class Mode { CALM, STRESSED, FOCUSED, WALKING, RUNNING, DRIVING, TIRED }

    val mode = MutableStateFlow(Mode.CALM)
}

private fun now() = System.currentTimeMillis()

class MockHeartSource(private val rnd: Random = Random(7)) : HeartSource {
    override val samples: Flow<HeartSample> = flow {
        var hr = 68f
        while (true) {
            val target = when (MockScenario.mode.value) {
                MockScenario.Mode.CALM, MockScenario.Mode.DRIVING -> 68f
                MockScenario.Mode.FOCUSED -> 72f
                MockScenario.Mode.TIRED -> 62f
                MockScenario.Mode.STRESSED -> 98f
                MockScenario.Mode.WALKING -> 98f
                MockScenario.Mode.RUNNING -> 142f
            }
            hr += (target - hr) * 0.05f + rnd.nextFloat() * 1.2f - 0.6f
            // RR variability: high when calm (RSA), suppressed when stressed or exercising
            val variab = when (MockScenario.mode.value) {
                MockScenario.Mode.STRESSED -> 12f
                MockScenario.Mode.RUNNING -> 6f
                MockScenario.Mode.WALKING -> 18f
                else -> 45f
            }
            val base = 60000f / hr
            val t = now()
            val rr = List(1) { base + variab * sin(2 * PI * t / 5000.0).toFloat() + (rnd.nextFloat() - 0.5f) * variab * 0.6f }
            emit(HeartSample(hr.toInt(), rr, t))
            delay(1000)
        }
    }
}

class MockGazeSource(private val rnd: Random = Random(11)) : GazeSource {
    override val samples: Flow<GazeSample> = flow {
        var fx = 0.5f; var fy = 0.45f
        var fixStart = now()
        while (true) {
            val m = MockScenario.mode.value
            val fixLen = when (m) {
                MockScenario.Mode.FOCUSED -> 1400L
                MockScenario.Mode.STRESSED -> 250L
                MockScenario.Mode.TIRED -> 900L
                else -> 450L
            }
            val t = now()
            if (t - fixStart > fixLen + rnd.nextLong(0, fixLen / 2 + 1)) {
                // saccade to a new target (mostly near the centre, like real scene viewing)
                fx = (0.5f + (rnd.nextFloat() - 0.5f) * 0.6f).coerceIn(0.05f, 0.95f)
                fy = (0.45f + (rnd.nextFloat() - 0.5f) * 0.5f).coerceIn(0.05f, 0.95f)
                fixStart = t
            }
            val jx = fx + (rnd.nextFloat() - 0.5f) * 0.01f
            val jy = fy + (rnd.nextFloat() - 0.5f) * 0.01f
            val pupil = when (m) {
                MockScenario.Mode.STRESSED -> 5.2f
                MockScenario.Mode.TIRED -> 3.1f
                else -> 4.0f
            } + (rnd.nextFloat() - 0.5f) * 0.2f
            emit(GazeSample(jx * 2 - 1, jy * 2 - 1, jx, jy, (t - fixStart).toFloat(), pupil, t, calibrated = true))
            delay(50) // 20 Hz
        }
    }
}

class MockFnirsSource(private val rnd: Random = Random(5)) : FnirsSource {
    override val samples: Flow<FnirsSample> = flow {
        var load = 0.35f; var stress = 0.25f; var asym = 0.1f
        while (true) {
            val (tl, ts, ta) = when (MockScenario.mode.value) {
                MockScenario.Mode.STRESSED -> Triple(0.7f, 0.8f, -0.35f)
                MockScenario.Mode.FOCUSED -> Triple(0.72f, 0.35f, 0.2f)
                MockScenario.Mode.TIRED -> Triple(0.25f, 0.3f, -0.1f)
                MockScenario.Mode.DRIVING -> Triple(0.6f, 0.4f, 0f)
                else -> Triple(0.35f, 0.25f, 0.15f)
            }
            // slow haemodynamic response (~6 s time constant at 2 Hz)
            val k = 1f - exp(-0.5f / 6f)
            load += (tl - load) * k + (rnd.nextFloat() - 0.5f) * 0.02f
            stress += (ts - stress) * k + (rnd.nextFloat() - 0.5f) * 0.02f
            asym += (ta - asym) * k + (rnd.nextFloat() - 0.5f) * 0.02f
            val n = 8
            val hbo = FloatArray(n) { i -> load * 2f + (if (i < n / 2) asym else -asym) * 0.5f + rnd.nextFloat() * 0.1f }
            val hbr = FloatArray(n) { -load * 0.6f + rnd.nextFloat() * 0.05f }
            emit(
                FnirsSample(
                    hbo, hbr, IntArray(n / 2) { it }, IntArray(n / 2) { n / 2 + it }, now(),
                    load.coerceIn(0f, 1f), stress.coerceIn(0f, 1f), asym.coerceIn(-1f, 1f), "good",
                ),
            )
            delay(500)
        }
    }
}

class MockMotionSource(private val rnd: Random = Random(3)) : MotionSource {
    override val samples: Flow<MotionSample> = flow {
        var yaw = 0f
        var steps = 0L
        var lastStep = now()
        while (true) {
            val m = MockScenario.mode.value
            val t = now()
            // gentle head scanning
            yaw = (yaw + sin(t / 3000.0).toFloat() * 0.6f + 360f) % 360f
            val pitch = -5f + sin(t / 4100.0).toFloat() * 4f
            val (state, cad, speed) = when (m) {
                MockScenario.Mode.WALKING -> Triple(MotionState.WALKING, 104f + rnd.nextFloat() * 6f, 4.8f)
                MockScenario.Mode.RUNNING -> Triple(MotionState.RUNNING, 162f, 10.5f)
                MockScenario.Mode.DRIVING -> Triple(MotionState.VEHICLE, 0f, 48f)
                else -> Triple(MotionState.STILL, 0f, 0f)
            }
            if (cad > 0 && t - lastStep >= (60_000f / cad).toLong()) { steps++; lastStep = t }
            emit(MotionSample(yaw, pitch, state, cad, t, speed, 300f, steps))
            delay(100)
        }
    }
}

/** Mock camera: no frames (the HUD and brain work without an image). Real camera = CameraXSource. */
class MockCameraSource : CameraSource {
    override val frames: Flow<CameraFrame> = emptyFlow()
    override val active: Flow<Boolean> = MutableStateFlow(false)
    override suspend fun captureNow(timeoutMs: Long): CameraFrame? = null
    override fun setPaused(paused: Boolean) {}
    override fun stop() {}
}

object NoGaze : GazeSource { override val samples: Flow<GazeSample> = emptyFlow() }
object NoFnirs : FnirsSource { override val samples: Flow<FnirsSample> = emptyFlow() }
object NoHeart : HeartSource { override val samples: Flow<HeartSample> = emptyFlow() }
object NoMotion : MotionSource { override val samples: Flow<MotionSample> = emptyFlow() }
