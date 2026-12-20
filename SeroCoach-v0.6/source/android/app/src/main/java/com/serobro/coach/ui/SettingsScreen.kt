package com.serobro.coach.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.serobro.coach.SeroApp
import com.serobro.coach.brain.CoachRouter
import com.serobro.coach.core.AvatarStyle
import com.serobro.coach.core.BleEndpoint
import com.serobro.coach.core.BrainMode
import com.serobro.coach.core.GazeMode
import com.serobro.coach.core.HeartMode
import com.serobro.coach.core.Proactivity
import com.serobro.coach.core.SourceMode
import com.serobro.coach.memory.Secrets
import com.serobro.coach.perception.SocialCueGuard
import com.serobro.coach.sensors.ble.ParserRegistry
import kotlinx.coroutines.launch

@Composable
fun SettingsScreen(app: SeroApp) {
    val repo = app.repo
    val ctx = LocalContext.current
    val s by repo.settings.collectAsState()
    val consents by repo.consents.collectAsState()
    var apiKey by remember { mutableStateOf(Secrets.apiKey(ctx)) }
    var confirmDelete by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { }
    LaunchedEffect(s) { app.engine.onSettingsChanged(s) }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        Text("Settings", fontSize = 22.sp, fontWeight = FontWeight.Bold)

        Section("Brain") {
            Text("Brain")
            ChipRow(BrainMode.values().toList(), s.brainMode, {
                when (it) {
                    BrainMode.AUTO -> "Auto (Claude, free on-device when offline)"
                    BrainMode.LOCAL -> "Free on-device only"
                    BrainMode.DIRECT -> "Direct (API key on glasses)"
                    BrainMode.HUB -> "Hub (PC/phone server)"
                }
            }) { v ->
                repo.updateSettings { it.copy(brainMode = v) }
            }
            val ctx = androidx.compose.ui.platform.LocalContext.current
            val model = remember(s.localModel, s.brainMode) { com.serobro.coach.brain.LocalModels.find(ctx, s.localModel) }
            Hint(if (model != null) "On-device model: ${model.name} (${"%.1f".format(model.length() / 1e9)} GB). Free, unlimited, works offline."
                 else "No on-device model yet. Copy a .litertlm model with scripts/push_model.ps1 (or into Download) for free offline answers.")
            val scope = rememberCoroutineScope()
            var importMsg by remember { mutableStateOf<String?>(null) }
            val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
                if (uri != null) {
                    importMsg = "Copying the model (1-4 GB), please wait..."
                    scope.launch(kotlinx.coroutines.Dispatchers.IO) {
                        importMsg = com.serobro.coach.brain.LocalModels.import(ctx, uri).fold(
                            { f -> app.engine.localBrain.release(); repo.updateSettings { it.copy(localModel = f.name) }; "Model ready: ${f.name}" },
                            { e -> "Could not import: ${e.message}" })
                    }
                }
            }
            Button(onClick = { picker.launch(arrayOf("*/*")) }) { Text("Import on-device model (.litertlm)") }
            importMsg?.let { Hint(it) }
            SwitchRow("On-device model on the GPU", s.localGpu, sub = "Faster; falls back to the CPU automatically") { v -> repo.updateSettings { it.copy(localGpu = v) } }
            OutlinedTextField(s.hubUrl, { v -> repo.updateSettings { it.copy(hubUrl = v.trim().trimEnd('/')) } }, Modifier.fillMaxWidth(),
                label = { Text("Sero hub URL (e.g. http://192.168.1.20:8790)") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
            OutlinedTextField(
                s.hubToken, { v -> repo.updateSettings { it.copy(hubToken = v.trim()) } }, Modifier.fillMaxWidth(),
                label = { Text("Hub pairing token (stored encrypted)") }, singleLine = true, visualTransformation = PasswordVisualTransformation(),
            )
            Hint("LAN hub: python sim/server.py --lan prints the URL and token. Over USB (adb reverse) use http://127.0.0.1:8790; no token needed.")
            if (s.brainMode == BrainMode.HUB && s.hubUrl.isBlank()) Text("Hub mode needs a hub URL; Direct is used until then.", color = Color(0xFFFFB703), fontSize = 13.sp)
            SwitchRow("Human voice from the hub (neural TTS)", s.hubTts, sub = "Uses POST /api/tts when a hub URL is set; otherwise the best installed Android voice") { v -> repo.updateSettings { it.copy(hubTts = v) } }
            SwitchRow("Internet answers (web search on the glasses)", s.webTools, sub = "Direct mode: DuckDuckGo / Wikipedia, results treated as untrusted") { v -> repo.updateSettings { it.copy(webTools = v) } }
            Hint("Hub mode: the PC/phone runs sim/server.py (prompt, history, web search, anti-repeat, neural voice). The glasses send sensors + one frame per turn.")
        }

        Section("Phone link (mirror + phone agent)") {
            OutlinedTextField(s.phoneLinkUrl, { v -> repo.updateSettings { it.copy(phoneLinkUrl = v.trim().trimEnd('/')) } }, Modifier.fillMaxWidth(),
                label = { Text("Phone address (e.g. https://192.168.1.30:8791)") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
            OutlinedTextField(
                s.phoneLinkCode, { v -> repo.updateSettings { it.copy(phoneLinkCode = v.trim().uppercase()) } }, Modifier.fillMaxWidth(),
                label = { Text("Pairing code XXXX-XXXX-XXXX-XXXX (stored encrypted)") }, singleLine = true, visualTransformation = PasswordVisualTransformation(),
            )
            Hint("Install Sero Phone Link on your phone, turn on its accessibility service and tap Start link; it shows the address and code. " +
                "Then say \"phone mode\" to see the phone on the glasses and tell the agent what to do (\"open WhatsApp and read my last message\"). " +
                "It asks before sending, paying or deleting anything; say \"stop\" at any time.")
        }

        Section("Glasses (INMO Air3)") {
            val detected = com.serobro.coach.device.DeviceProfile.current()
            Hint("Detected: ${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL} -> ${detected.displayName}. In use: ${app.engine.profile.displayName}.")
            Text("Air3 mode")
            ChipRow(listOf<Boolean?>(null, true, false), s.air3Mode, { when (it) { null -> "auto"; true -> "on"; false -> "off" } }) { v -> repo.updateSettings { it.copy(air3Mode = v) } }
            Text("Gaze point")
            ChipRow(GazeMode.values().toList(), s.gazeMode, { when (it) { GazeMode.AUTO -> "auto"; GazeMode.HEAD -> "head (reticle)"; GazeMode.EYE_TRACKER -> "BLE eye tracker"; else -> it.name.lowercase() } }) { v ->
                repo.updateSettings { it.copy(gazeMode = v) }
            }
            SwitchRow("Show centre reticle (head gaze)", s.showReticle) { v -> repo.updateSettings { it.copy(showReticle = v) } }
            OutlinedTextField(
                s.cameraFovDeg.toInt().toString(), { v -> v.toIntOrNull()?.let { f -> repo.updateSettings { it.copy(cameraFovDeg = f.coerceIn(30, 140).toFloat()) } } },
                label = { Text("Outward camera horizontal FOV (deg)") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            )
            s.headGaze?.let { Hint("Head-gaze alignment: offset ${"%.3f".format(it.offsetX)}, ${"%.3f".format(it.offsetY)} · scale ${"%.2f".format(it.scaleX)} (${it.points} points)") }
                ?: Hint("Head-gaze not aligned yet (using the FOV ratio).")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { app.engine.beginHeadGazeAlignment() }, enabled = app.engine.running.value) { Text("Align head-gaze") }
                OutlinedButton(onClick = { repo.updateSettings { it.copy(headGaze = null) } }, enabled = s.headGaze != null) { Text("Reset alignment") }
            }
            Text("Talk key (temple tap)")
            ChipRow(com.serobro.coach.device.TalkKeyMode.values().toList(), s.talkKey, {
                when (it) { com.serobro.coach.device.TalkKeyMode.AUTO -> "tap toggles, hold = hold-to-talk"; com.serobro.coach.device.TalkKeyMode.TOGGLE_ONLY -> "tap toggles only"; else -> "act on press" }
            }) { v -> repo.updateSettings { it.copy(talkKey = v) } }
            SwitchRow("Swap swipe direction", s.swapSwipe, sub = "If a forward swipe goes to the previous card on your unit") { v -> repo.updateSettings { it.copy(swapSwipe = v) } }
            Text("Companion")
            ChipRow(AvatarStyle.values().toList(), s.avatarStyle, { it.name.lowercase() }) { v -> repo.updateSettings { it.copy(avatarStyle = v) } }
            if (s.avatarStyle == AvatarStyle.LIFELIKE && !app.hasLifelike()) Hint("Lifelike files are not in this build; the cartoon mascot is used.")
            SwitchRow("Heat & battery governor", s.powerGovernor, sub = "Lowers perception fps, avatar fps and nudges when warm or low on battery") { v -> repo.updateSettings { it.copy(powerGovernor = v) } }
            val pb by app.engine.powerBudget.collectAsState()
            val ps by app.engine.power.state.collectAsState()
            Hint("Now: ${pb.level.name.lowercase()} · thermal ${ps.thermal} · battery ${ps.batteryPct}%${if (ps.charging) " (charging)" else ""}${ps.batteryTempC?.let { " · ${"%.1f".format(it)} C" } ?: ""} · camera ${pb.cameraFps} fps · avatar ${pb.avatarFps} fps")
            Hint("Controls: tap = talk/stop · hold = hold-to-talk · double tap = what am I looking at · swipe fwd/back = next/prev card · swipe up = dismiss · swipe down = menu · back = close.")
        }

        Section("AI backend (Direct mode)") {
            OutlinedTextField(s.apiBaseUrl, { v -> repo.updateSettings { it.copy(apiBaseUrl = v.trim()) } }, Modifier.fillMaxWidth(), label = { Text("API base URL") }, singleLine = true)
            OutlinedTextField(
                apiKey, { apiKey = it; Secrets.setApiKey(ctx, it) }, Modifier.fillMaxWidth(), label = { Text("API key (stored encrypted)") },
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
            )
            OutlinedTextField(s.model, { v -> repo.updateSettings { it.copy(model = v.trim()) } }, Modifier.fillMaxWidth(), label = { Text("Model") }, singleLine = true)
            Text("Answer depth (effort)")
            ChipRow(listOf("low", "medium", "high"), s.effort) { v -> repo.updateSettings { it.copy(effort = v) } }
            SwitchRow("Server-side refusal fallback", s.serverFallback, sub = "Retried without it automatically if your endpoint rejects it") { v -> repo.updateSettings { it.copy(serverFallback = v) } }
        }

        Section("Sensors") {
            Text("Camera"); ChipRow(SourceMode.values().toList(), s.camera) { v -> repo.updateSettings { it.copy(camera = v) } }
            Text("Eye tracker"); ChipRow(SourceMode.values().toList(), s.gaze) { v -> repo.updateSettings { it.copy(gaze = v) } }
            if (s.gaze == SourceMode.REAL) BleEditor(s.gazeBle, ParserRegistry.gazeIds.toList()) { e -> repo.updateSettings { it.copy(gazeBle = e) } }
            Text("fNIRS"); ChipRow(SourceMode.values().toList(), s.fnirs) { v -> repo.updateSettings { it.copy(fnirs = v) } }
            if (s.fnirs == SourceMode.REAL) BleEditor(s.fnirsBle, ParserRegistry.fnirsIds.toList()) { e -> repo.updateSettings { it.copy(fnirsBle = e) } }
            Text("Heart rate"); ChipRow(HeartMode.values().toList(), s.heart) { v -> repo.updateSettings { it.copy(heart = v) } }
            if (s.heart == HeartMode.BLE) OutlinedTextField(s.heartDeviceFilter, { v -> repo.updateSettings { it.copy(heartDeviceFilter = v) } }, label = { Text("Device name contains (optional)") }, singleLine = true)
            Text("Motion"); ChipRow(SourceMode.values().toList(), s.motion) { v -> repo.updateSettings { it.copy(motion = v) } }
            SwitchRow("Use coarse location for driving detection", s.locationOptIn, sub = "Opt-in. Only speed is used, never stored.") { v ->
                repo.updateSettings { it.copy(locationOptIn = v) }; if (v) permLauncher.launch(Perms.location)
            }
            OutlinedTextField(
                s.displayFovDeg.toInt().toString(), { v -> v.toIntOrNull()?.let { f -> repo.updateSettings { it.copy(displayFovDeg = f.coerceIn(15, 120).toFloat()) } } },
                label = { Text("Display horizontal FOV (deg)") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { permLauncher.launch(Perms.ble + Perms.body + Perms.camera + Perms.mic + Perms.notif) }) { Text("Grant permissions") }
                OutlinedButton(onClick = { app.engine.beginCalibration() }, enabled = app.engine.running.value) { Text("Calibrate gaze") }
            }
            Hint("Changes to sources take effect when you restart the coach.")
        }

        Section("Consent") {
            SwitchRow("Camera", consents.camera) { v -> repo.updateConsents { it.copy(camera = v) } }
            SwitchRow("Microphone", consents.microphone) { v -> repo.updateConsents { it.copy(microphone = v) } }
            SwitchRow("Heart, HRV, motion", consents.bodyData) { v -> repo.updateConsents { it.copy(bodyData = v) } }
            SwitchRow("Brain signals (fNIRS), pupil", consents.brainData) { v -> repo.updateConsents { it.copy(brainData = v) } }
        }

        Section("On-device perception") {
            val p = s.perception
            fun up(f: (com.serobro.coach.core.PerceptionSettings) -> com.serobro.coach.core.PerceptionSettings) = repo.updateSettings { it.copy(perception = f(it.perception)) }
            SwitchRow("Objects", p.objects) { v -> up { it.copy(objects = v) } }
            SwitchRow("Scene and hazards", p.scene) { v -> up { it.copy(scene = v) } }
            SwitchRow("Read text near my gaze", p.text) { v -> up { it.copy(text = v) } }
            SwitchRow("Barcodes / QR", p.barcodes) { v -> up { it.copy(barcodes = v) } }
            SwitchRow("Hand gestures (thumb up, open palm = pause, victory = what is this)", p.gestures) { v -> up { it.copy(gestures = v) } }
            SwitchRow("Posture and rep counting", p.pose) { v -> up { it.copy(pose = v) } }
            SwitchRow("Find my things (taught objects)", p.personalObjects) { v -> up { it.copy(personalObjects = v) } }
            SwitchRow("Sounds (sirens, alarms, horns)", p.sounds) { v -> up { it.copy(sounds = v) } }
            SwitchRow("My own voice as a mood cue", p.userVoiceEmotion) { v -> up { it.copy(userVoiceEmotion = v) } }
            SwitchRow("Accurate object model (slower)", p.accurateDetector) { v -> up { it.copy(accurateDetector = v) } }
            OutlinedButton(onClick = { scope.launch { app.engine.perception?.enrollVoice() } }, enabled = app.engine.running.value) { Text("Enrol my voice (6 s)") }
            Hint("Lets the coach tell your voice from other people's. Kept on this device.")
        }

        Section("Social cue assistant (off by default)") {
            val p = s.perception
            fun up(f: (com.serobro.coach.core.PerceptionSettings) -> com.serobro.coach.core.PerceptionSettings) = repo.updateSettings { it.copy(perception = f(it.perception)) }
            Hint("Gives you gentle hints like \"the person you're talking to seems tense\" so you can respond kindly. These are guesses, not facts. Nobody is identified, nothing about other people is stored or logged, and it is never used to judge, rank or report on anyone.")
            SwitchRow("Face expression cues of people in view", p.socialCueAssistant) { v -> up { it.copy(socialCueAssistant = v) } }
            SwitchRow("Voice tone cues of other speakers", p.otherVoiceEmotion) { v -> up { it.copy(otherVoiceEmotion = v) } }
            Text("Where I am now")
            ChipRow(listOf("home", "work", "school", "out", "other"), p.currentContext) { v -> up { it.copy(currentContext = v) } }
            OutlinedTextField(
                p.socialCueBlockedContexts.joinToString(", "),
                { v -> up { it.copy(socialCueBlockedContexts = v.split(',').map(String::trim).filter(String::isNotEmpty)) } },
                Modifier.fillMaxWidth(), label = { Text("Always off in (comma separated)") },
            )
            val policy = SocialCueGuard.Policy(p.socialCueAssistant, p.otherVoiceEmotion, p.socialCueBlockedContexts, p.currentContext)
            if (SocialCueGuard.contextBlocked(policy) && (p.socialCueAssistant || p.otherVoiceEmotion))
                Text("Paused here: emotion recognition is not used at ${p.currentContext} (EU AI Act).", color = Color(0xFFFFB703), fontSize = 13.sp)
        }

        Section("Coaching") {
            Text("Proactivity")
            ChipRow(Proactivity.values().toList(), s.proactivity, { if (it.minMinutes != null && it.minMinutes > 0) "${it.name.lowercase()} (${it.minMinutes} min)" else it.name.lowercase() }) { v -> repo.updateSettings { it.copy(proactivity = v) } }
            if (s.proactivity == Proactivity.CUSTOM) OutlinedTextField(
                s.customMinMinutes.toString(), { v -> v.toIntOrNull()?.let { m -> repo.updateSettings { it.copy(customMinMinutes = m.coerceIn(1, 240)) } } },
                label = { Text("At most one nudge every N minutes") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            )
            SwitchRow("Wake phrase \"Hey ${app.repo.mascot.value.name}\"", s.wakePhrase) { v -> repo.updateSettings { it.copy(wakePhrase = v) } }
            SwitchRow("Start coach after reboot", s.autoStartOnBoot) { v -> repo.updateSettings { it.copy(autoStartOnBoot = v) } }
            OutlinedTextField(s.emergencyNumber, { v -> repo.updateSettings { it.copy(emergencyNumber = v.filter { c -> c.isDigit() || c == '+' }.take(15)) } }, label = { Text("Emergency number") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone))
            OutlinedTextField(s.crisisLine, { v -> repo.updateSettings { it.copy(crisisLine = v.take(80)) } }, label = { Text("Crisis line (number or name)") }, singleLine = true)
            Hint("Leave empty to say \"a local crisis line\". findahelpline.com lists lines worldwide.")
        }

        Section("Mentors and specialists") {
            for ((tier, title) in listOf(com.serobro.coach.core.CoachProfile.TIER_MENTOR to "Mentors", com.serobro.coach.core.CoachProfile.TIER_SPECIALIST to "Specialists")) {
                MicroLabel(title, Mint)
                for (c in app.prompts.coaches.filter { CoachRouter.tierOf(it) == tier }) {
                    val locked = c.id in CoachRouter.LOCKED || c.locked
                    SwitchRow(
                        "${c.name.replace("{{mascot_name}}", app.repo.mascot.value.name)}: ${c.title}" + if (c.lane.isNotBlank()) " · ${c.lane}" else "",
                        checked = locked || c.id !in s.disabledSpecialists, enabled = !locked,
                        sub = if (c.id == "safety") "Always on. Cannot be disabled." else if (locked) "Always on" else c.domain,
                    ) { on -> repo.updateSettings { st -> st.copy(disabledSpecialists = if (on) st.disabledSpecialists - c.id else st.disabledSpecialists + c.id) } }
                }
            }
        }

        Section("Partner mode") {
            SwitchRow("Partner mode", s.partnerMode, sub = "One mentor becomes an affectionate romantic companion. Always PG-13, never explicit.") { v ->
                repo.updateSettings { it.copy(partnerMode = v) }
            }
            Text("Partner")
            ChipRow(com.serobro.coach.core.CoachProfile.MENTOR_IDS, s.partnerMentor.ifBlank { "nova" }, { it.uppercase() }) { v ->
                repo.updateSettings { it.copy(partnerMentor = v) }
            }
            Hint("Sweet good-morning and good-night messages, imagined dates (say \"let's go on a date\": dinner, beach walk, dancing, " +
                "stargazing) and help with real dating: flirting practice, asking someone out, date plans and gift ideas. Your partner " +
                "is happy for you when you spend time with real people. The other mentors stay your coaches; safety always comes first.")
        }

        Section("Mentor Forge") { MentorForge(app) }
        Section("Inner Gym") { InnerGymPanel(app) }
        Section("Companion look") { MascotDesigner(app) }
        Section("Goals and values") { GoalsEditor(app) }

        Section("My data") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { shareExport(app, ctx) }) { Text("Export all") }
                OutlinedButton(onClick = { confirmDelete = true }) { Text("Delete everything") }
            }
        }
    }
    if (confirmDelete) AlertDialog(
        onDismissRequest = { confirmDelete = false },
        title = { Text("Delete everything?") },
        text = { Text("Memories, profile, companion, baselines, taught objects, logs and the API key are erased from this device. This cannot be undone.") },
        confirmButton = { TextButton(onClick = { app.engine.stop(); repo.deleteAll(ctx); confirmDelete = false }) { Text("Delete") } },
        dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Cancel") } },
    )
}

@Composable
private fun BleEditor(e: BleEndpoint, parsers: List<String>, onChange: (BleEndpoint) -> Unit) {
    Column(Modifier.padding(start = 8.dp, bottom = 8.dp)) {
        OutlinedTextField(e.deviceNameFilter, { onChange(e.copy(deviceNameFilter = it)) }, label = { Text("Device name contains") }, singleLine = true)
        OutlinedTextField(e.deviceAddress, { onChange(e.copy(deviceAddress = it.trim())) }, label = { Text("MAC address (optional)") }, singleLine = true)
        OutlinedTextField(e.serviceUuid, { onChange(e.copy(serviceUuid = it.trim())) }, label = { Text("Service UUID") }, singleLine = true)
        OutlinedTextField(e.characteristicUuid, { onChange(e.copy(characteristicUuid = it.trim())) }, label = { Text("Characteristic UUID") }, singleLine = true)
        Text("Payload parser", fontSize = 13.sp)
        ChipRow(parsers, e.parser.ifBlank { parsers.firstOrNull() ?: "" }) { onChange(e.copy(parser = it)) }
    }
}
