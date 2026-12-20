package com.serobro.coach

import com.serobro.coach.sensors.FnirsSample
import com.serobro.coach.sensors.GazeSample
import com.serobro.coach.sensors.HeartSample
import com.serobro.coach.sensors.MotionSample
import com.serobro.coach.sensors.MotionState
import com.serobro.coach.state.Baselines
import com.serobro.coach.state.DerivedFlag
import com.serobro.coach.state.DrivingDetector
import com.serobro.coach.state.GazeCalibration
import com.serobro.coach.state.MoodFusion
import com.serobro.coach.state.PointFit
import com.serobro.coach.state.RollingMedian
import com.serobro.coach.state.SensorFusion
import com.serobro.coach.state.VoiceBlock
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalTime

class BaselineTest {
    @Test
    fun medianOddEven() {
        val m = RollingMedian(10)
        assertNull(m.median())
        listOf(5f, 1f, 3f).forEach(m::add)
        assertEquals(3f, m.median()!!, 0f)
        m.add(10f)
        assertEquals(4f, m.median()!!, 0f)
    }

    @Test
    fun rollingDropsOldest() {
        val m = RollingMedian(3)
        listOf(100f, 100f, 100f, 1f, 2f, 3f).forEach(m::add)
        assertEquals(2f, m.median()!!, 0f)
        assertEquals(3, m.size)
    }

    @Test
    fun ignoresNaN() {
        val m = RollingMedian(3)
        m.add(Float.NaN); m.add(4f)
        assertEquals(4f, m.median()!!, 0f)
    }

    @Test
    fun baselinesFallbackUntilReady() {
        val b = Baselines()
        assertEquals(Baselines.DEFAULT_HR, b.hr(), 0f)
        assertFalse(b.ready)
        repeat(Baselines.MIN_SAMPLES) { b.restingHr.add(58f); b.restingRmssd.add(55f) }
        assertTrue(b.ready)
        assertEquals(58f, b.hr(), 0f)
        val copy = Baselines().apply { restore(b.export()) }
        assertEquals(55f, copy.rmssd(), 0f)
    }
}

class SensorFusionTest {
    private fun fusion(time: LocalTime = LocalTime.of(14, 0)) = SensorFusion(Baselines().apply {
        repeat(40) { restingHr.add(62f); restingRmssd.add(50f) }
    }) { time }

    private fun still(t: Long) = MotionSample(0f, 0f, MotionState.STILL, 0f, t)

    @Test
    fun stressedByHeartAndHrv() {
        val f = fusion()
        var t = 1_000_000L
        f.onMotion(still(t))
        // HR 85 (> 62+15), RR alternating +-8 ms around 706 -> RMSSD ~16 (< 0.7*50)
        repeat(30) { i ->
            f.onHeart(HeartSample(85, listOf(706f + if (i % 2 == 0) 8f else -8f), t)); t += 700
        }
        val d = f.derive(t)
        assertTrue(d.flags.toString(), d.has(DerivedFlag.STRESSED))
        assertNotNull(f.snapshot(t).heart)
    }

    @Test
    fun notStressedWhileWalking() {
        val f = fusion()
        var t = 1_000_000L
        f.onMotion(MotionSample(0f, 0f, MotionState.WALKING, 105f, t))
        repeat(30) { i -> f.onHeart(HeartSample(110, listOf(545f + if (i % 2 == 0) 5f else -5f), t)); t += 550 }
        val d = f.derive(t)
        assertFalse(d.has(DerivedFlag.STRESSED))
        assertTrue(d.has(DerivedFlag.ACTIVE))
    }

    @Test
    fun stressedByFnirsAfter60s() {
        val f = fusion()
        var t = 0L
        f.onMotion(still(t))
        var flagged = false
        while (t <= 70_000) {
            f.onFnirs(FnirsSample(FloatArray(0), FloatArray(0), IntArray(0), IntArray(0), t, 0.5f, 0.8f, 0f))
            val d = f.derive(t)
            if (t < 59_000) assertFalse("too early at $t", d.has(DerivedFlag.STRESSED))
            if (d.has(DerivedFlag.STRESSED)) flagged = true
            t += 1000
        }
        assertTrue(flagged)
    }

    @Test
    fun overloadedAfter90s() {
        val f = fusion()
        var t = 0L
        var at = -1L
        while (t <= 100_000) {
            f.onFnirs(FnirsSample(FloatArray(0), FloatArray(0), IntArray(0), IntArray(0), t, 0.85f, 0.3f, 0f))
            if (f.derive(t).has(DerivedFlag.OVERLOADED) && at < 0) at = t
            t += 1000
        }
        assertEquals(90_000L, at)
    }

    @Test
    fun focusedWithLongFixations() {
        val f = fusion()
        var t = 0L
        f.onMotion(still(t))
        var focused = false
        while (t <= 45_000) {
            f.onGaze(GazeSample(0f, 0f, 0.5f, 0.5f, 900f, 4f, t, true))
            f.onFnirs(FnirsSample(FloatArray(0), FloatArray(0), IntArray(0), IntArray(0), t, 0.6f, 0.3f, 0f))
            focused = f.derive(t).has(DerivedFlag.FOCUSED)
            t += 500
        }
        assertTrue(focused)
    }

    @Test
    fun idleAfterTenMinutesStill() {
        val f = fusion()
        var t = 0L
        var idle = false
        while (t <= 11 * 60_000L) {
            f.onMotion(still(t)); idle = f.derive(t).has(DerivedFlag.IDLE); t += 5000
        }
        assertTrue(idle)
    }

    @Test
    fun fatiguedLateAndStill() {
        val f = fusion(LocalTime.of(23, 30))
        var t = 0L
        var tired = false
        while (t <= 21 * 60_000L) { f.onMotion(still(t)); tired = f.derive(t).has(DerivedFlag.FATIGUED); t += 10_000 }
        assertTrue(tired)
    }

    @Test
    fun drivingFlagAndSnapshotState() {
        val f = fusion()
        f.onMotion(MotionSample(10f, -3f, MotionState.VEHICLE, 0f, 0))
        f.driving = true
        assertTrue(f.derive(0).has(DerivedFlag.DRIVING))
        assertEquals("driving", f.snapshot(0).motion!!.state)
    }

    @Test
    fun snapshotJsonMatchesSchemaKeys() {
        val f = fusion()
        f.onGaze(GazeSample(0f, 0f, 0.52f, 0.41f, 900f, 4.1f, 0, true))
        f.onMotion(MotionSample(12f, -5f, MotionState.WALKING, 104f, 0))
        val j = f.snapshot(500).toJson()
        assertTrue(j, j.contains("\"fix_ms\":900"))
        assertTrue(j.contains("\"pupil_mm\":4.1"))
        assertTrue(j.contains("\"local_time\":\"14:00\""))
        assertFalse(j.contains("null"))
    }

    @Test
    fun rmssdRejectsArtefacts() {
        val f = fusion()
        var t = 0L
        repeat(20) { i -> f.onHeart(HeartSample(70, listOf(if (i == 10) 2500f else 850f + (i % 2) * 10f), t)); t += 850 }
        val r = f.rmssd()!!
        assertTrue("rmssd $r", r in 5f..15f)
    }
}

class MoodFusionTest {
    @Test
    fun tenseVoiceAndPhysiology() {
        val m = MoodFusion.fuse(MoodFusion.Inputs(VoiceBlock(0.8f, -0.2f, "tense"), bpm = 95f, baselineHr = 65f, rmssd = 20f, baselineRmssd = 50f, fnirsStress = 0.8f))!!
        assertEquals("tense", m.label)
        assertTrue(m.arousal > 0.7f)
    }

    @Test
    fun happyVoicePositiveAsym() {
        val m = MoodFusion.fuse(MoodFusion.Inputs(VoiceBlock(0.65f, 0.6f, "happy"), fnirsAsym = 0.4f))!!
        assertEquals("happy", m.label)
        assertTrue(m.valence > 0.3f)
    }

    @Test
    fun walkingIgnoresHeartRate() {
        val a = MoodFusion.fuse(MoodFusion.Inputs(VoiceBlock(0.4f, 0.1f, "calm"), bpm = 130f, moving = true))!!
        assertEquals(0.4f, a.arousal, 0.001f)
    }

    @Test
    fun nothingKnown() = assertNull(MoodFusion.fuse(MoodFusion.Inputs()))

    @Test
    fun labels() {
        assertEquals("angry", MoodFusion.label(0.8f, -0.6f))
        assertEquals("sad", MoodFusion.label(0.2f, -0.5f))
        assertEquals("tired", MoodFusion.label(0.1f, 0f))
        assertEquals("calm", MoodFusion.label(0.4f, 0.2f))
    }
}

class GazeCalibrationTest {
    @Test
    fun affineRecoversMapping() {
        val cal = GazeCalibration()
        // simulated tracker: eye = ((x - 0.5) * 1.6 + 0.05, (y - 0.5) * 1.2 - 0.1) plus a little noise
        cal.targets.forEachIndexed { i, (x, y) ->
            repeat(8) { k ->
                val n = (k - 4) * 0.001f
                cal.addSample(i, (x - 0.5f) * 1.6f + 0.05f + n, (y - 0.5f) * 1.2f - 0.1f - n)
            }
        }
        assertTrue(cal.complete())
        val r = cal.fit()!!
        assertTrue("rms ${r.rmsError}", r.rmsError < 0.01f)
        val (x, y) = r.mapping.map(0.05f + (0.3f - 0.5f) * 1.6f, -0.1f + (0.7f - 0.5f) * 1.2f)
        assertEquals(0.3f, x, 0.01f)
        assertEquals(0.7f, y, 0.01f)
    }

    @Test
    fun homographyFitsProjective() {
        val h = listOf(1.1, 0.05, 0.02, -0.03, 0.95, 0.04, 0.3, 0.2, 1.0)
        fun proj(x: Float, y: Float): Pair<Float, Float> {
            val w = h[6] * x + h[7] * y + h[8]
            return ((h[0] * x + h[1] * y + h[2]) / w).toFloat() to ((h[3] * x + h[4] * y + h[5]) / w).toFloat()
        }
        val src = listOf(0.1f to 0.1f, 0.9f to 0.1f, 0.9f to 0.9f, 0.1f to 0.9f, 0.5f to 0.5f, 0.3f to 0.7f)
        val dst = src.map { proj(it.first, it.second) }
        val m = PointFit.homography(src, dst)!!
        assertTrue(PointFit.rmsError(m, src, dst) < 1e-4f)
        val r = GazeCalibration.fitPoints(src, dst)!!
        assertEquals("homography", r.kind)
    }

    @Test
    fun tooFewPoints() {
        assertNull(PointFit.affine(listOf(0f to 0f, 1f to 1f), listOf(0f to 0f, 1f to 1f)))
    }
}

class DrivingDetectorTest {
    @Test
    fun speedWithHysteresis() {
        val d = DrivingDetector()
        var t = 0L
        repeat(10) { d.onSpeed(45f, t); d.update(MotionState.VEHICLE, 0f, t); t += 1000 }
        assertTrue(d.safetyOnly)
        // a red light: 30 s stop does not end driving mode
        repeat(30) { d.onSpeed(0f, t); d.update(MotionState.STILL, 0f, t); t += 1000 }
        assertTrue(d.safetyOnly)
        repeat(40) { d.onSpeed(0f, t); d.update(MotionState.STILL, 0f, t); t += 1000 }
        assertFalse(d.safetyOnly)
    }

    @Test
    fun runningIsNotDriving() {
        val d = DrivingDetector()
        var t = 0L
        repeat(20) { d.onSpeed(22f, t); d.update(MotionState.RUNNING, 170f, t); t += 1000 }
        assertFalse(d.safetyOnly)
    }

    @Test
    fun vehicleHeuristicWithoutSpeed() {
        val d = DrivingDetector()
        var t = 0L
        repeat(30) { d.update(MotionState.VEHICLE, 0f, t); t += 1000 }
        assertTrue(d.safetyOnly)
        d.passenger = true
        assertFalse(d.safetyOnly)
    }
}
