package com.serobro.coach.service

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import com.serobro.coach.R
import com.serobro.coach.SeroApp
import com.serobro.coach.core.HeartMode
import com.serobro.coach.core.SourceMode
import com.serobro.coach.hud.GlassesHudActivity
import kotlinx.coroutines.launch

/**
 * Runs the camera + sensors + brain loop while the screen is off (DESIGN section 2). The foreground service type is
 * computed from what is actually permitted and enabled, because Android 14+ rejects types without their runtime
 * permission. The persistent notification also serves as the "coach is watching" indicator.
 */
class CoachForegroundService : LifecycleService() {

    override fun onCreate() {
        super.onCreate()
        createChannel(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        if (intent?.action == ACTION_STOP) {
            (application as SeroApp).engine.stop()
            ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
            stopSelf()
            return START_NOT_STICKY
        }
        val app = application as SeroApp
        val types = foregroundTypes()
        try {
            ServiceCompat.startForeground(this, NOTIF_ID, notification(), types)
        } catch (e: Exception) {
            // e.g. started from the background on Android 14 with a camera type: fall back to connectedDevice only
            Log.w(TAG, "startForeground with types $types failed, retrying minimal", e)
            runCatching {
                ServiceCompat.startForeground(this, NOTIF_ID, notification(), if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE else 0)
            }.onFailure { stopSelf(); return START_NOT_STICKY }
        }
        lifecycleScope.launch { app.engine.start(this@CoachForegroundService) }
        return START_STICKY
    }

    override fun onDestroy() {
        (application as SeroApp).engine.stop()
        super.onDestroy()
    }

    private fun granted(p: String) = ContextCompat.checkSelfPermission(this, p) == PackageManager.PERMISSION_GRANTED

    private fun foregroundTypes(): Int {
        if (Build.VERSION.SDK_INT < 29) return 0
        val repo = (application as SeroApp).repo
        val s = repo.settings.value
        val c = repo.consents.value
        var t = 0
        if (s.camera == SourceMode.REAL && c.camera && granted(Manifest.permission.CAMERA)) t = t or ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
        if (c.microphone && granted(Manifest.permission.RECORD_AUDIO)) t = t or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
        val bleWanted = s.gaze == SourceMode.REAL || s.fnirs == SourceMode.REAL || s.heart == HeartMode.BLE
        val bleOk = Build.VERSION.SDK_INT < 31 || granted(Manifest.permission.BLUETOOTH_CONNECT)
        if (bleWanted && bleOk) t = t or ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
        if (Build.VERSION.SDK_INT >= 34 && c.bodyData && (granted(Manifest.permission.BODY_SENSORS) || granted(Manifest.permission.ACTIVITY_RECOGNITION))) {
            t = t or ServiceInfo.FOREGROUND_SERVICE_TYPE_HEALTH
        }
        if (t == 0) t = ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
        return t
    }

    private fun notification(): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, GlassesHudActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val stop = PendingIntent.getService(
            this, 1, Intent(this, CoachForegroundService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notif)
            .setContentTitle("Sero Coach is on")
            .setContentText("Camera and sensors are processed on this device. Say \"privacy pause\" anytime.")
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(0, "Stop", stop)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .build()
    }

    companion object {
        private const val TAG = "CoachService"
        const val CHANNEL = "coach_running"
        const val NOTIF_ID = 42
        const val ACTION_STOP = "com.serobro.coach.STOP"

        fun createChannel(ctx: Context) {
            val nm = ctx.getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Coach running", NotificationManager.IMPORTANCE_LOW))
        }

        fun start(ctx: Context) {
            ContextCompat.startForegroundService(ctx, Intent(ctx, CoachForegroundService::class.java))
        }

        fun stop(ctx: Context) {
            ctx.startService(Intent(ctx, CoachForegroundService::class.java).setAction(ACTION_STOP))
        }
    }
}

/**
 * Boot-safe start: only if the user enabled auto-start and finished onboarding. Android 14+ forbids starting a
 * camera/microphone foreground service from BOOT_COMPLETED, so the service then falls back to the connected-device
 * type (sensors only) and the camera starts when the user opens the HUD.
 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED && intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val app = context.applicationContext as? SeroApp ?: return
        val ok = runCatching { app.repo.onboarded.value && app.repo.settings.value.autoStartOnBoot }.getOrDefault(false)
        if (ok) runCatching { CoachForegroundService.start(context) }.onFailure { Log.w("BootReceiver", "start failed", it) }
    }
}
