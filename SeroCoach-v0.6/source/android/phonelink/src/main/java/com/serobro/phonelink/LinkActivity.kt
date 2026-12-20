package com.serobro.phonelink

import android.Manifest
import android.app.Activity
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.View
import android.widget.Button
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.net.Inet4Address
import java.net.NetworkInterface

/**
 * Setup screen: accessibility status, start / stop the link (asks for screen capture), the address and pairing code to
 * enter on the glasses, and the "allow control" switch.
 */
class LinkActivity : Activity() {
    private val ui = Handler(Looper.getMainLooper())
    private lateinit var a11y: TextView
    private lateinit var status: TextView
    private lateinit var address: TextView
    private lateinit var startStop: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val pad = (16 * resources.displayMetrics.density).toInt()
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(pad, pad * 2, pad, pad); setBackgroundColor(0xFF101418.toInt()) }
        fun text(s: String, size: Float = 15f, bold: Boolean = false, color: Int = Color.WHITE) = TextView(this).apply {
            this.text = s; textSize = size; setTextColor(color); if (bold) setTypeface(typeface, Typeface.BOLD); setPadding(0, pad / 3, 0, pad / 3)
        }
        fun button(s: String, on: () -> Unit) = Button(this).apply { text = s; setOnClickListener { on() } }

        col.addView(text("Sero Phone Link", 24f, true, 0xFF4CC9F0.toInt()))
        col.addView(text("Shows this phone on your Sero Coach glasses and lets the glasses' agent use apps for you when you ask by voice."))
        a11y = text("", 15f, true)
        col.addView(a11y)
        col.addView(button("Open Accessibility settings") { startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) })
        status = text("", 15f, true)
        col.addView(status)
        startStop = button("Start link") { toggle() }
        col.addView(startStop)
        address = text("", 18f, true, 0xFFFFD166.toInt()).apply { typeface = Typeface.MONOSPACE; setTextIsSelectable(true) }
        col.addView(address)
        col.addView(button("New pairing code") {
            LinkTls.newToken(this); refresh()
        })
        col.addView(CheckBox(this).apply {
            text = "Allow the agent to control this phone (off = mirroring only)"
            setTextColor(Color.WHITE)
            isChecked = prefs().getBoolean("allow_control", true)
            setOnCheckedChangeListener { _, c -> prefs().edit().putBoolean("allow_control", c).apply() }
        })
        col.addView(text(
            "How it works\n" +
                "1. Turn on Settings > Accessibility > Sero Phone Link (glasses agent).\n" +
                "2. Tap Start link and allow screen sharing (choose \"Entire screen\").\n" +
                "3. On the glasses: Settings > Phone link, enter the address and pairing code above " +
                "(or run android\\scripts\\push_config.ps1 -PhoneUrl ... -PhoneCode ... from the PC).\n" +
                "4. Say \"phone mode\" to see this screen on the glasses, then say what to do, e.g. \"open WhatsApp and read my last message\".\n\n" +
                "Safety: the agent asks you before sending, paying, deleting or anything that cannot be undone. A red banner shows " +
                "whenever it is in control; say \"stop\" or tap Stop in the notification to end it at once. It never types passwords. " +
                "Screen contents go to the glasses and from there to the AI service to decide the next step; nothing is stored here. " +
                "The link is encrypted (TLS) and only accepts the glasses that know the pairing code. Use it on your own Wi-Fi or hotspot.",
            13f, false, 0xFFB8C0CC.toInt()))
        setContentView(ScrollView(this).apply { addView(col) })
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 2)
        }
    }

    private fun prefs() = getSharedPreferences("link", Context.MODE_PRIVATE)

    override fun onResume() {
        super.onResume(); refresh(); ui.postDelayed(tick, 1000)
    }

    override fun onPause() {
        ui.removeCallbacks(tick); super.onPause()
    }

    private val tick = object : Runnable { override fun run() { refresh(); ui.postDelayed(this, 1000) } }

    private fun a11yOn(): Boolean {
        val me = ComponentName(this, ControlService::class.java).flattenToString()
        val list = Settings.Secure.getString(contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES).orEmpty()
        return list.split(':').any { it.equals(me, ignoreCase = true) } || ControlService.instance != null
    }

    private fun refresh() {
        val on = a11yOn()
        a11y.text = if (on) "Accessibility control: ON" else "Accessibility control: OFF (the agent cannot tap or read the screen)"
        a11y.setTextColor(if (on) 0xFF06D6A0.toInt() else 0xFFEF476F.toInt())
        status.text = "Link: " + LinkService.state
        startStop.text = if (LinkService.running) "Stop link" else "Start link"
        val code = runCatching { LinkTls.pairingCode(this) }.getOrElse { "(key error: ${it.message})" }
        val ips = ipv4()
        address.text = (if (ips.isEmpty()) "No Wi-Fi address (join Wi-Fi or turn on the hotspot)" else
            ips.joinToString("\n") { "https://$it:${LinkLogic.PORT}" }) + "\nPairing code: $code"
        address.visibility = View.VISIBLE
    }

    private fun toggle() {
        if (LinkService.running) {
            startService(Intent(this, LinkService::class.java).setAction(LinkService.ACTION_STOP)); refresh(); return
        }
        val mpm = getSystemService(MediaProjectionManager::class.java)
        @Suppress("DEPRECATION")
        startActivityForResult(mpm.createScreenCaptureIntent(), REQ_CAPTURE)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQ_CAPTURE) return
        // declined -> the link still runs (control + accessibility screenshots), started as a connectedDevice service
        val i = Intent(this, LinkService::class.java).putExtra(LinkService.EXTRA_CODE, resultCode)
        if (resultCode == RESULT_OK && data != null) i.putExtra(LinkService.EXTRA_DATA, data)
        startForegroundService(i)
        ui.postDelayed({ refresh() }, 600)
    }

    private fun ipv4(): List<String> = runCatching {
        NetworkInterface.getNetworkInterfaces().toList().filter { it.isUp && !it.isLoopback }
            .flatMap { it.inetAddresses.toList() }.filterIsInstance<Inet4Address>().filter { it.isSiteLocalAddress }
            .map { it.hostAddress.orEmpty() }.distinct()
    }.getOrDefault(emptyList())

    companion object { private const val REQ_CAPTURE = 1 }
}
