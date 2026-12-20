package com.serobro.coach.sensors.ble

import com.serobro.coach.sensors.FnirsSample
import com.serobro.coach.sensors.GazeSample
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Standard Bluetooth Heart Rate Measurement (service 0x180D, characteristic 0x2A37) parser.
 * Flags byte: bit0 HR format (0 = UINT8, 1 = UINT16), bits1-2 sensor contact status, bit3 energy expended present,
 * bit4 RR intervals present (UINT16 each, unit 1/1024 s).
 */
object HeartRateParser {
    data class Measurement(
        val bpm: Int,
        val contactSupported: Boolean,
        val contactDetected: Boolean,
        val energyKj: Int?,
        val rrMs: List<Float>,
    )

    fun parse(b: ByteArray): Measurement? {
        if (b.isEmpty()) return null
        val flags = b[0].toInt() and 0xFF
        var i = 1
        val u16 = flags and 0x01 != 0
        val bpm: Int
        if (u16) {
            if (b.size < 3) return null
            bpm = (b[1].toInt() and 0xFF) or ((b[2].toInt() and 0xFF) shl 8); i = 3
        } else {
            if (b.size < 2) return null
            bpm = b[1].toInt() and 0xFF; i = 2
        }
        val contactSupported = flags and 0x04 != 0
        val contactDetected = flags and 0x02 != 0
        var energy: Int? = null
        if (flags and 0x08 != 0) {
            if (b.size < i + 2) return Measurement(bpm, contactSupported, contactDetected, null, emptyList())
            energy = (b[i].toInt() and 0xFF) or ((b[i + 1].toInt() and 0xFF) shl 8); i += 2
        }
        val rr = ArrayList<Float>()
        if (flags and 0x10 != 0) {
            while (i + 1 < b.size) {
                val raw = (b[i].toInt() and 0xFF) or ((b[i + 1].toInt() and 0xFF) shl 8)
                rr += raw * 1000f / 1024f
                i += 2
            }
        }
        return Measurement(bpm, contactSupported, contactDetected, energy, rr)
    }
}

/**
 * Pluggable byte parser for vendor GATT notifications. Implement one per glasses model and register it in
 * [ParserRegistry] (see README "Plugging in your glasses"). Return null for packets that are not data.
 */
fun interface PayloadParser<T> {
    fun parse(bytes: ByteArray, tMs: Long): T?
}

object ParserRegistry {
    /**
     * Built-in generic gaze format "float_xy_fix_pupil" (little endian):
     *   float32 eyeX, float32 eyeY (eye vector, -1..1), [float32 fixMs], [float32 pupilMm], [float32 confidence]
     */
    val gazeFloatXy = PayloadParser<GazeSample> { b, t ->
        if (b.size < 8) return@PayloadParser null
        val bb = ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN)
        val ex = bb.float; val ey = bb.float
        val fix = if (b.size >= 12) bb.float else 0f
        val pupil = if (b.size >= 16) bb.float else null
        val conf = if (b.size >= 20) bb.float else 1f
        if (ex.isNaN() || ey.isNaN()) return@PayloadParser null
        GazeSample(ex, ey, (ex + 1f) / 2f, (ey + 1f) / 2f, fix.coerceAtLeast(0f), pupil?.takeIf { it in 1f..10f }, t, false, null, conf)
    }

    /**
     * Built-in generic gaze format "uint16_norm_xy": uint16 x, uint16 y as 0..65535 of the camera frame already
     * (tracker does its own scene-camera registration), [uint16 fixMs], [uint8 pupil*10].
     */
    val gazeU16Norm = PayloadParser<GazeSample> { b, t ->
        if (b.size < 4) return@PayloadParser null
        val bb = ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN)
        val x = (bb.short.toInt() and 0xFFFF) / 65535f
        val y = (bb.short.toInt() and 0xFFFF) / 65535f
        val fix = if (b.size >= 6) (bb.short.toInt() and 0xFFFF).toFloat() else 0f
        val pupil = if (b.size >= 7) (bb.get().toInt() and 0xFF) / 10f else null
        GazeSample(x * 2 - 1, y * 2 - 1, x, y, fix, pupil, t, calibrated = true)
    }

    /**
     * Built-in generic fNIRS format "int16_hbo_hbr": uint8 channelCount N, then N x int16 HbO, N x int16 HbR in
     * 0.01 micromolar units. Channels 0..N/2-1 are taken as left PFC, the rest right PFC.
     */
    val fnirsInt16 = PayloadParser<FnirsSample> { b, t ->
        if (b.isEmpty()) return@PayloadParser null
        val n = b[0].toInt() and 0xFF
        if (n == 0 || b.size < 1 + 4 * n) return@PayloadParser null
        val bb = ByteBuffer.wrap(b, 1, b.size - 1).order(ByteOrder.LITTLE_ENDIAN)
        val hbo = FloatArray(n) { bb.short / 100f }
        val hbr = FloatArray(n) { bb.short / 100f }
        FnirsSample(hbo, hbr, IntArray(n / 2) { it }, IntArray(n - n / 2) { n / 2 + it }, t)
    }

    private val gaze = mutableMapOf("float_xy_fix_pupil" to gazeFloatXy, "uint16_norm_xy" to gazeU16Norm)
    private val fnirs = mutableMapOf("int16_hbo_hbr" to fnirsInt16)

    fun registerGaze(id: String, p: PayloadParser<GazeSample>) { gaze[id] = p }
    fun registerFnirs(id: String, p: PayloadParser<FnirsSample>) { fnirs[id] = p }
    fun gaze(id: String): PayloadParser<GazeSample> = gaze[id] ?: gazeFloatXy
    fun fnirs(id: String): PayloadParser<FnirsSample> = fnirs[id] ?: fnirsInt16
    val gazeIds: Set<String> get() = gaze.keys
    val fnirsIds: Set<String> get() = fnirs.keys
}
