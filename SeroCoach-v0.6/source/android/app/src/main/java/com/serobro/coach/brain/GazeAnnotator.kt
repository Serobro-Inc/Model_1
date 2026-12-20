package com.serobro.coach.brain

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import java.io.ByteArrayOutputStream
import kotlin.math.max

/**
 * Draws the red gaze crosshair onto the camera JPEG at the gaze point (DESIGN section 5) before it is sent.
 * The image stays in memory only and is dropped after the request.
 */
object GazeAnnotator {
    fun annotate(jpeg: ByteArray, gx: Float?, gy: Float?, quality: Int = 80): ByteArray {
        if (gx == null || gy == null) return jpeg
        val src = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) ?: return jpeg
        val bmp = src.copy(Bitmap.Config.ARGB_8888, true)
        src.recycle()
        val c = Canvas(bmp)
        val x = gx.coerceIn(0f, 1f) * bmp.width
        val y = gy.coerceIn(0f, 1f) * bmp.height
        val s = max(bmp.width, bmp.height) / 768f
        val outline = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xCC000000.toInt(); strokeWidth = 6f * s; style = Paint.Style.STROKE }
        val red = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFFF2020.toInt(); strokeWidth = 3f * s; style = Paint.Style.STROKE }
        val r = 14f * s
        val arm = 26f * s
        for (p in listOf(outline, red)) {
            c.drawCircle(x, y, r, p)
            c.drawLine(x - arm, y, x - r * 0.4f, y, p)
            c.drawLine(x + r * 0.4f, y, x + arm, y, p)
            c.drawLine(x, y - arm, x, y - r * 0.4f, p)
            c.drawLine(x, y + r * 0.4f, x, y + arm, p)
        }
        val out = ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.JPEG, quality, out)
        bmp.recycle()
        return out.toByteArray()
    }
}
