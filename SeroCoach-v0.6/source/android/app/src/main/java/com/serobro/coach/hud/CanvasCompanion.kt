package com.serobro.coach.hud

import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.translate
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

/** Visual parameters of one figure for the 2D fallback renderer. */
data class FigureLook(
    val archetype: String,
    val primary: Color,
    val secondary: Color,
    val accessory: String = "none",
)

/**
 * Native Compose Canvas companion (fallback when the three.js page is not packaged or fails): a simple stylised
 * figure in the lower periphery that walks with the user's cadence (leg/arm swing phase-locked to steps), stops and
 * turns to face the user when they stop, shows emotion through eyes/mouth, and does basic gestures. A smaller
 * specialist figure pops in from the left during hand-offs.
 *
 * @param place world-locked placement from [CompanionPlacement]
 * @param tS animation time in seconds
 */
@Composable
fun CanvasCompanion(
    modifier: Modifier,
    place: CompanionPlacement.Placement,
    look: FigureLook,
    emotion: String,
    gesture: String,
    walking: Boolean,
    cadence: Float,
    tS: Float,
    speaking: Boolean,
    breath: Float?,
    specialist: Pair<FigureLook, Float>?, // look + entry progress 0..1
) {
    Canvas(modifier) {
        val h = size.height
        val figH = h * 0.26f
        if (place.visible) {
            val cx = place.x * size.width
            val baseY = place.y * h
            drawFigure(Offset(cx, baseY), figH, look, emotion, gesture, walking, cadence, tS, place.facingUser, speaking, breath)
        } else {
            drawEdgeArrow(place.edge, h, look.primary)
        }
        specialist?.let { (sl, p) ->
            // walks in from the left edge, slightly smaller, stands left of centre in the periphery
            val x = -0.1f * size.width + p * 0.32f * size.width
            drawFigure(Offset(x, h * 0.95f), figH * 0.8f, sl, "happy", if (p >= 1f) "wave" else "none", p < 1f, 110f, tS, p >= 1f, speaking, null)
        }
    }
}

private fun DrawScope.drawEdgeArrow(edge: Int, h: Float, c: Color) {
    if (edge == 0) return
    val y = h * 0.86f
    val x = if (edge < 0) 18f else size.width - 18f
    val dir = if (edge < 0) -1f else 1f
    val p = Path().apply {
        moveTo(x + dir * 14f, y)
        lineTo(x - dir * 10f, y - 16f)
        lineTo(x - dir * 10f, y + 16f)
        close()
    }
    drawPath(p, c.copy(alpha = 0.9f))
}

private fun DrawScope.drawFigure(
    foot: Offset, height: Float, look: FigureLook, emotion: String, gesture: String,
    walking: Boolean, cadence: Float, tS: Float, facingUser: Boolean, speaking: Boolean, breath: Float?,
) {
    val stepHz = if (walking) (cadence.coerceIn(60f, 180f) / 60f) / 2f else 0f // one gait cycle = 2 steps
    val phase = (tS * stepHz * 2 * PI).toFloat()
    val swing = if (walking) sin(phase) * 0.45f else 0f
    val bob = if (walking) abs(sin(phase)) * height * 0.025f else 0f
    val breathe = (breath ?: (0.5f + 0.5f * sin(tS * 1.3f))) * height * 0.01f
    val headR = height * 0.17f
    val bodyH = height * 0.36f
    val legH = height * 0.30f
    val hipY = foot.y - legH - bob
    val shoulderY = hipY - bodyH
    val headC = Offset(foot.x, shoulderY - headR * 0.9f - breathe)
    val stroke = height * 0.045f
    val robot = look.archetype == "robot"
    // facing: in profile when walking (forward = screen left-ish since it walks to our right), front when stopped
    val profile = walking && !facingUser

    // legs
    for (side in listOf(-1f, 1f)) {
        val a = swing * side
        translate(foot.x + side * height * 0.05f, hipY) {
            rotate(Math.toDegrees(a.toDouble()).toFloat(), Offset.Zero) {
                drawLine(look.secondary, Offset.Zero, Offset(0f, legH), stroke * 1.3f)
                drawCircle(look.secondary, stroke, Offset(0f, legH))
            }
        }
    }
    // body
    val bodyW = height * 0.28f
    drawRoundRect(
        look.primary, Offset(foot.x - bodyW / 2, shoulderY), Size(bodyW, bodyH + breathe),
        CornerRadius(if (robot) bodyW * 0.15f else bodyW * 0.45f),
    )
    // arms
    val armLen = height * 0.27f
    for (side in listOf(-1f, 1f)) {
        val base = if (walking) -swing * side else 0.15f * side
        val ang = when {
            gesture == "wave" && side > 0 -> -2.4f + 0.35f * sin(tS * 9f)
            gesture == "cheer" -> -2.7f * side.coerceAtLeast(0f) - 2.7f * (-side).coerceAtLeast(0f) * -1f
            gesture == "point" && side > 0 -> -1.4f
            gesture == "thumbs" && side > 0 -> -1.0f
            gesture == "breathe" -> -0.4f * side + 0.2f * sin(tS * 1.2f)
            else -> base
        }
        val sx = foot.x + side * bodyW * 0.5f
        translate(sx, shoulderY + stroke) {
            rotate(Math.toDegrees((ang * if (gesture == "cheer") side else 1f).toDouble()).toFloat(), Offset.Zero) {
                drawLine(look.primary, Offset.Zero, Offset(0f, armLen), stroke)
                drawCircle(look.secondary, stroke * 0.9f, Offset(0f, armLen))
            }
        }
    }
    // head
    if (robot) {
        drawRoundRect(look.secondary, Offset(headC.x - headR, headC.y - headR), Size(headR * 2, headR * 1.8f), CornerRadius(headR * 0.3f))
        drawLine(look.primary, Offset(headC.x, headC.y - headR), Offset(headC.x, headC.y - headR * 1.4f), stroke * 0.6f)
        drawCircle(look.primary, stroke * 0.7f, Offset(headC.x, headC.y - headR * 1.45f))
    } else {
        drawCircle(look.secondary, headR, headC)
        if (look.archetype == "animal") {
            drawCircle(look.secondary, headR * 0.35f, Offset(headC.x - headR * 0.7f, headC.y - headR * 0.8f))
            drawCircle(look.secondary, headR * 0.35f, Offset(headC.x + headR * 0.7f, headC.y - headR * 0.8f))
        }
        if (look.archetype == "fantasy") {
            val p = Path().apply {
                moveTo(headC.x - headR * 0.3f, headC.y - headR * 0.9f)
                lineTo(headC.x, headC.y - headR * 1.7f)
                lineTo(headC.x + headR * 0.3f, headC.y - headR * 0.9f); close()
            }
            drawPath(p, look.primary)
        }
    }
    // face (front or profile)
    val eyeDy = -headR * 0.1f
    val eyeColor = Color(0xFF101010)
    val faceShift = if (profile) headR * 0.35f else 0f
    val eyeH = when (emotion) {
        "happy", "proud", "excited", "playful" -> headR * 0.10f
        "concerned" -> headR * 0.16f
        "thinking" -> headR * 0.08f
        else -> headR * 0.13f
    }
    for (side in if (profile) listOf(1f) else listOf(-1f, 1f)) {
        val ex = headC.x + side * headR * 0.38f + faceShift
        if (robot) drawRect(Color(0xFF9DF7FF), Offset(ex - headR * 0.14f, headC.y + eyeDy - eyeH / 2), Size(headR * 0.28f, eyeH))
        else drawOval(eyeColor, Offset(ex - headR * 0.09f, headC.y + eyeDy - eyeH), Size(headR * 0.18f, eyeH * 2))
    }
    val mouthY = headC.y + headR * 0.42f
    val mouthW = headR * 0.5f
    val open = if (speaking) (0.5f + 0.5f * sin(tS * 18f)) * headR * 0.18f else 0f
    val mp = Path().apply {
        val mx = headC.x + faceShift
        when (emotion) {
            "concerned" -> { moveTo(mx - mouthW / 2, mouthY + 4f); quadraticTo(mx, mouthY - 6f, mx + mouthW / 2, mouthY + 4f) }
            "thinking", "calm" -> { moveTo(mx - mouthW / 2.5f, mouthY); lineTo(mx + mouthW / 2.5f, mouthY) }
            else -> { moveTo(mx - mouthW / 2, mouthY - 2f); quadraticTo(mx, mouthY + headR * 0.3f + open, mx + mouthW / 2, mouthY - 2f) }
        }
    }
    drawPath(mp, eyeColor, style = Stroke(width = stroke * 0.5f))
    if (look.accessory.contains("hat", true)) {
        drawRect(look.primary, Offset(headC.x - headR, headC.y - headR * 1.05f), Size(headR * 2, headR * 0.2f))
        drawRect(look.primary, Offset(headC.x - headR * 0.6f, headC.y - headR * 1.5f), Size(headR * 1.2f, headR * 0.5f))
    }
    if (look.accessory.contains("scarf", true)) drawRect(look.secondary.copy(alpha = 0.9f), Offset(foot.x - bodyW / 2, shoulderY), Size(bodyW, stroke * 1.4f))
    if (look.accessory.contains("glasses", true)) {
        drawCircle(eyeColor, headR * 0.2f, Offset(headC.x - headR * 0.38f, headC.y + eyeDy), style = Stroke(stroke * 0.3f))
        drawCircle(eyeColor, headR * 0.2f, Offset(headC.x + headR * 0.38f, headC.y + eyeDy), style = Stroke(stroke * 0.3f))
    }
}
