package com.serobro.coach.sensors

import com.serobro.coach.state.HeadFixation
import com.serobro.coach.state.HeadGazeCalibration
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

/**
 * Head-gaze (DESIGN 11): no eye tracker on the INMO Air3, so the gaze point is where the display-centre reticle falls in
 * the outward-camera frame ([HeadGazeCalibration.reticleInCamera]); "fixation" = how long the head has been held still.
 * Driven by the motion source (rotation vector yaw/pitch). Pupil is unknown (null).
 */
class HeadGazeSource(motion: Flow<MotionSample>, private val calibration: () -> HeadGazeCalibration) : GazeSource {
    private val fix = HeadFixation()

    override val samples: Flow<GazeSample> = motion.map { m ->
        val (x, y) = calibration().reticleInCamera
        val fixMs = fix.update(m.yawDeg, m.pitchDeg, m.tMs)
        GazeSample(eyeX = 0f, eyeY = 0f, x = x, y = y, fixMs = fixMs, pupilMm = null, tMs = m.tMs, calibrated = true, confidence = 0.6f)
    }
}
