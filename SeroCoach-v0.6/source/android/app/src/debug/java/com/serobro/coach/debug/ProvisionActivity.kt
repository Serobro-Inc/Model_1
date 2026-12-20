package com.serobro.coach.debug

import android.app.Activity
import android.os.Bundle
import android.util.Log
import android.widget.Toast
import com.serobro.coach.SeroApp
import com.serobro.coach.core.AvatarStyle
import com.serobro.coach.core.BrainMode
import com.serobro.coach.core.GazeMode
import com.serobro.coach.memory.Secrets

/**
 * DEBUG-ONLY provisioning (exported only in debug builds, see src/debug/AndroidManifest.xml): writes the hub URL and the
 * API base URL / key into the app from `scripts/push_config.*`, so nobody has to type a key on the glasses:
 *
 *   adb shell am start -n com.serobro.coach/com.serobro.coach.debug.ProvisionActivity \
 *       --es hub_url http://192.168.1.20:8790 --es hub_token <token> --es brain hub --es api_base https://api.anthropic.com --es api_key sk-... \
 *       --es air3 auto --es avatar lifelike --es gaze auto --es model claude-opus-5-5 --ez onboarded true  *       --es phone_url https://192.168.1.30:8791 --es phone_code ABCD-EFGH-IJKL-MNOP
 *
 * Unknown / empty extras are ignored. The key and hub token go to EncryptedSharedPreferences, never to logcat.
 */
class ProvisionActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = application as SeroApp
        val x = intent?.extras
        val changed = ArrayList<String>()
        if (x != null) {
            fun str(k: String) = x.getString(k)?.trim()?.takeIf { it.isNotEmpty() }
            app.repo.updateSettings { s0 ->
                var s = s0
                str("hub_url")?.let { s = s.copy(hubUrl = if (it == "none") "" else it.trimEnd('/')); changed += "hub_url" }
                str("hub_token")?.let { s = s.copy(hubToken = if (it == "none") "" else it); changed += "hub_token" }
                str("api_base")?.let { s = s.copy(apiBaseUrl = it.trimEnd('/')); changed += "api_base" }
                str("model")?.let { s = s.copy(model = it); changed += "model" }
                str("effort")?.let { if (it in setOf("low", "medium", "high")) { s = s.copy(effort = it); changed += "effort" } }
                str("brain")?.let { b -> runCatching { BrainMode.valueOf(b.uppercase()) }.getOrNull()?.let { s = s.copy(brainMode = it); changed += "brain" } }
                str("air3")?.let { a -> s = s.copy(air3Mode = when (a.lowercase()) { "on", "true", "1" -> true; "off", "false", "0" -> false; else -> null }); changed += "air3" }
                str("avatar")?.let { a -> runCatching { AvatarStyle.valueOf(a.uppercase()) }.getOrNull()?.let { s = s.copy(avatarStyle = it); changed += "avatar" } }
                str("gaze")?.let { g -> runCatching { GazeMode.valueOf(g.uppercase()) }.getOrNull()?.let { s = s.copy(gazeMode = it); changed += "gaze" } }
                str("hub_tts")?.let { s = s.copy(hubTts = it == "true" || it == "1"); changed += "hub_tts" }
                str("phone_url")?.let { s = s.copy(phoneLinkUrl = if (it == "none") "" else it.trimEnd('/')); changed += "phone_url" }
                str("phone_code")?.let { s = s.copy(phoneLinkCode = if (it == "none") "" else it.uppercase()); changed += "phone_code" }
                str("web_tools")?.let { s = s.copy(webTools = it == "true" || it == "1"); changed += "web_tools" }
                s
            }
            str("api_key")?.let { Secrets.setApiKey(this, it); changed += "api_key" }
            if (x.getBoolean("onboarded", false)) {
                // dev convenience: consent to camera + mic + body data so a fresh install can start without the phone UI
                app.repo.updateConsents { it.copy(camera = true, microphone = true, bodyData = true, privacyAck = true) }
                app.repo.setOnboarded(); changed += "onboarded"
            }
        }
        val msg = if (changed.isEmpty()) "Sero provisioning: nothing to change" else "Sero provisioned: " + changed.joinToString()
        Log.i("SeroProvision", msg)
        Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
        setResult(RESULT_OK)
        finish()
    }
}
