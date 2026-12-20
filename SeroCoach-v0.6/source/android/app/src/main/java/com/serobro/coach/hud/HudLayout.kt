package com.serobro.coach.hud

import com.serobro.coach.brain.HudItem
import com.serobro.coach.brain.Point
import com.serobro.coach.state.Mapping2D

/**
 * Pure HUD layout rules (unit-testable):
 *  - anchored items (labels, anything with `anchor`) are drawn at the camera->display mapped position
 *  - unanchored cards/tips/steps stack in the upper periphery; while walking they move to the upper-left/right
 *    corners so the centre of vision stays clear
 *  - nothing except anchored labels may enter the companion band (bottom 35 %)
 *  - urgent safety items are centred (full contrast) because they are the most important thing in view
 */
object HudLayout {
    data class Placed(val item: HudItem, val x: Float, val y: Float, val centred: Boolean)

    const val COMPANION_TOP = 0.65f

    fun place(items: List<HudItem>, camToDisplay: Mapping2D, walking: Boolean, urgent: Boolean): List<Placed> {
        val out = ArrayList<Placed>()
        var stackY = if (walking) 0.06f else 0.10f
        var side = 0
        for (it in items) {
            val a = it.anchor
            if (a != null && (it.kind == "label" || !urgent)) {
                val (x, y) = camToDisplay.map(a.x, a.y)
                if (x in -0.05f..1.05f && y in -0.05f..1.05f) {
                    out += Placed(it, x.coerceIn(0.03f, 0.97f), y.coerceIn(0.03f, 0.97f), true)
                    continue
                }
            }
            if (urgent) {
                out += Placed(it, 0.5f, 0.32f + 0.12f * out.size, true)
                continue
            }
            if (walking) {
                val x = if (side % 2 == 0) 0.04f else 0.62f
                out += Placed(it, x, stackY + (side / 2) * 0.12f, false)
                side++
            } else {
                out += Placed(it, 0.5f, stackY, true)
                stackY += 0.12f
            }
        }
        return out.map { p -> if (p.item.kind != "label" && p.y > COMPANION_TOP - 0.08f) p.copy(y = COMPANION_TOP - 0.08f) else p }
    }

    fun mapPoint(p: Point?, m: Mapping2D): Point? = p?.let { val (x, y) = m.map(it.x, it.y); Point(x, y) }

    /** The readout line to draw now, or null (expired, blank, or hidden during an urgent safety moment). */
    fun readoutLine(readout: String?, untilMs: Long, nowMs: Long, urgent: Boolean): String? =
        readout?.takeIf { it.isNotBlank() && !urgent && nowMs < untilMs }?.take(80)

    /** serobro lens chrome label for the fNIRS signal ("FNIRS · LOCKED"); null when no fNIRS block is present. */
    fun fnirsLabel(quality: String?): String? = when (quality) {
        null -> null
        "good", "fair" -> "FNIRS · LOCKED"
        "poor" -> "FNIRS · SEARCHING"
        else -> "FNIRS · OFF"
    }
}
