package com.serobro.coach.service

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import com.serobro.coach.R
import com.serobro.coach.SeroApp
import com.serobro.coach.daily.DailyTools

/**
 * Wakes the app for the next reminder/timer even when the coach loop is not running (AlarmManager; exact when the user
 * allowed exact alarms, else a windowed alarm within ~1 min). While the coach runs, its 1 s tick delivers reminders
 * itself (spoken, no model call); when it does not, [ReminderReceiver] shows a notification and marks the reminder done.
 */
object ReminderAlarm {
    private const val REQ = 4711

    private fun pending(ctx: Context): PendingIntent = PendingIntent.getBroadcast(
        ctx, REQ, Intent(ctx, ReminderReceiver::class.java).setAction("com.serobro.coach.REMINDER"),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    fun schedule(ctx: Context, dueMs: Long?) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val pi = pending(ctx)
        if (dueMs == null) { am.cancel(pi); return }
        runCatching {
            if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, dueMs, pi)
            else am.setWindow(AlarmManager.RTC_WAKEUP, dueMs, 60_000, pi)
        }.onFailure { Log.w("ReminderAlarm", "schedule", it) }
    }
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as? SeroApp ?: return
        val engine = app.engine
        if (engine.running.value) return // the coach loop speaks it on its next tick
        val store = engine.dailyStore
        val fired = store.fireDue() + store.undelivered()
        val nm = context.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26) nm?.createNotificationChannel(NotificationChannel(CHANNEL, "Reminders and timers", NotificationManager.IMPORTANCE_HIGH))
        for (r in fired.distinctBy { it.id }) {
            val (speak, _) = DailyTools.reminderSpeech(r, System.currentTimeMillis())
            store.markDelivered(r.id)
            runCatching {
                nm?.notify(r.id.hashCode(), NotificationCompat.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_notif)
                    .setContentTitle(if (r.kind == "timer") "Timer done" else "Reminder").setContentText(speak)
                    .setPriority(NotificationCompat.PRIORITY_HIGH).setCategory(NotificationCompat.CATEGORY_ALARM).setAutoCancel(true).build())
            }
        }
        ReminderAlarm.schedule(context, store.nextDue())
    }

    companion object { const val CHANNEL = "sero_reminders" }
}
