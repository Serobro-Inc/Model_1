package com.serobro.coach.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.serobro.coach.SeroApp
import com.serobro.coach.hud.CanvasCompanion
import com.serobro.coach.hud.CompanionPlacement
import com.serobro.coach.hud.FigureLook
import com.serobro.coach.service.CoachEngine

/**
 * Onboarding (DESIGN sections 3, 6): welcome -> camera consent -> brain/body data consent -> privacy explanation ->
 * mascot designer -> goals/values. Each consent screen asks for the matching runtime permissions; declining is fine
 * and the matching feature simply stays off.
 */
@Composable
fun OnboardingScreen(app: SeroApp, onDone: () -> Unit) {
    var step by remember { mutableIntStateOf(0) }
    val repo = app.repo
    val consents by repo.consents.collectAsState()
    val camLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r ->
        repo.updateConsents { it.copy(camera = r.values.all { v -> v }) }; step++
    }
    val bodyLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { step++ }
    val micLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r ->
        repo.updateConsents { it.copy(microphone = r.values.all { v -> v }) }; step++
    }
    Column(Modifier.fillMaxSize().background(SeroColors.background).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Text("Step ${step + 1} of 8", fontSize = 12.sp, color = Color(0xFF9AA7B2))
        Gap()
        when (step) {
            0 -> {
                Title("Meet your coach")
                Body("Sero Coach is a friendly AI companion that lives in your smartglasses. It walks beside you, sees what you see, and helps you live well: habits, calm, focus, people, meaning.")
                Body("It is an AI, not a person, not a doctor and not a therapist. You decide what it can use, and you can switch anything off later.")
                Next { step++ }
            }
            1 -> {
                Title("Camera")
                Body("The outward camera lets your coach understand what you're looking at. Most of the seeing happens on this device.")
                Body("Frames are processed and then dropped. Nothing is stored by default. Strangers are never identified. Say \"privacy pause\" or hold up an open palm for a second to stop the camera.")
                Body("Where your glasses have a recording light, it is on whenever the camera runs.")
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Button(onClick = { camLauncher.launch(Perms.camera + Perms.notif) }) { Text("Allow camera") }
                    OutlinedButton(onClick = { repo.updateConsents { it.copy(camera = false) }; step++ }) { Text("Not now") }
                }
            }
            2 -> {
                Title("Body and brain signals")
                Body("Heart rate and HRV, motion, pupil size and, if your glasses have it, prefrontal fNIRS can show when you're stressed, overloaded or tired.")
                Body("These signals are only used to support you, for example to offer a 60-second reset. Never to judge, diagnose, or push you. They stay on this device, encrypted.")
                SwitchRow("Use heart rate, HRV and motion", consents.bodyData) { v -> repo.updateConsents { it.copy(bodyData = v) } }
                SwitchRow("Use brain signals (fNIRS) and pupil size", consents.brainData) { v -> repo.updateConsents { it.copy(brainData = v) } }
                Gap()
                Button(onClick = { bodyLauncher.launch(Perms.body + Perms.ble) }) { Text("Continue") }
            }
            3 -> {
                Title("Voice")
                Body("Talk to your coach by saying \"Hey ${repo.mascot.value.name}\" or by tapping. Speech recognition runs on the device where your phone supports it.")
                Body("Your own tone of voice can be used as a mood cue for you. Other people's voices and faces are never analysed unless you switch on the Social cue assistant later, and never at work or school.")
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Button(onClick = { micLauncher.launch(Perms.mic) }) { Text("Allow microphone") }
                    OutlinedButton(onClick = { repo.updateConsents { it.copy(microphone = false) }; step++ }) { Text("Not now") }
                }
            }
            4 -> {
                Title("Your privacy")
                Bullet("Memory and sensor history are stored only on this device, encrypted with the Android Keystore.")
                Bullet("You can view, edit, export or delete everything in \"What my coach knows\" and Settings.")
                Bullet("When the coach answers, one camera frame, the sensor summary and relevant memories go to the AI service you configure. Nothing else is uploaded.")
                Bullet("No face recognition of strangers. No covert recording. No manipulation, guilt or dark patterns.")
                Bullet("Driving: no visuals, safety-only audio.")
                Gap()
                Button(onClick = { repo.updateConsents { it.copy(privacyAck = true) }; step++ }) { Text("I understand") }
            }
            5 -> {
                Title("Forge your mentor")
                Body("Training, not therapy: your mentor builds your footing, not dependence on it, and works alongside the people and professionals in your corner.")
                MentorForge(app)
                Gap()
                Next { step++ }
            }
            6 -> {
                Title("Design your companion")
                MascotDesigner(app)
                Gap()
                Next { step++ }
            }
            7 -> {
                Title("What matters to you")
                GoalsEditor(app)
                Gap()
                Button(onClick = {
                    repo.updateProfile { if (it.startedAtMs > 0) it else it.copy(startedAtMs = System.currentTimeMillis()) }
                    repo.setOnboarded(); onDone()
                }) { Text("Start") }
            }
        }
    }
}

@Composable
private fun Title(t: String) = Text(t, fontSize = 26.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(bottom = 12.dp))

@Composable
private fun Body(t: String) = Text(t, fontSize = 16.sp, modifier = Modifier.padding(bottom = 10.dp))

@Composable
private fun Bullet(t: String) = Text("•  $t", fontSize = 15.sp, modifier = Modifier.padding(bottom = 8.dp))

@Composable
private fun Next(onClick: () -> Unit) = Button(onClick = onClick, modifier = Modifier.padding(top = 8.dp)) { Text("Next") }

private val ARCHETYPES = listOf("cartoon", "animal", "robot", "lookalike", "fantasy")
private val COLORS = listOf("#4CC9F0", "#F72585", "#FFC93C", "#2EC4B6", "#9D4EDD", "#FF8A5B", "#7FC8C9", "#E63946", "#FFFFFF")
private val OUTFITS = listOf("none", "tee", "hoodie", "jacket", "suit", "dress", "hero", "apron", "sport", "sharp", "workwear", "scholar", "robe")
private val ACCESSORIES = listOf("none", "hat", "glasses", "scarf", "headphones", "headband wristbands", "tie pocket square", "hard hat", "glasses book", "pendant")

@Composable
fun MascotDesigner(app: SeroApp) {
    val repo = app.repo
    val m by repo.mascot.collectAsState()
    var t by remember { mutableStateOf(0f) }
    androidx.compose.runtime.LaunchedEffect(Unit) {
        while (true) { androidx.compose.animation.core.withInfiniteAnimationFrameMillis { t = it / 1000f } }
    }
    Box(Modifier.fillMaxWidth().height(200.dp).background(Color.Black)) {
        CanvasCompanion(
            Modifier.fillMaxSize(),
            CompanionPlacement.Placement(0.5f, 0.95f, true, 0, 1f, true),
            FigureLook(m.archetype, Color(CoachEngine.parseColor(m.primary)), Color(CoachEngine.parseColor(m.secondary)), m.accessory),
            "happy", "wave", false, 0f, t, false, null, null,
        )
    }
    Gap()
    OutlinedTextField(m.name, { v -> repo.updateMascot { it.copy(name = v.take(20)) } }, label = { Text("Name") }, singleLine = true)
    Gap()
    Text("Archetype")
    ChipRow(ARCHETYPES, m.archetype, { if (it == "lookalike") "human lookalike" else it }) { v -> repo.updateMascot { it.copy(archetype = v) } }
    if (m.archetype == "lookalike") {
        Hint("Lookalikes are stylised characters inspired by someone, never a real person's photo or likeness. Realistic depictions of real people need their consent, so the app never renders one, and your coach never pretends to be that person.")
        OutlinedTextField(m.inspiration, { v -> repo.updateMascot { it.copy(inspiration = v.take(60)) } }, label = { Text("Inspired by (style only)") }, singleLine = true)
    }
    Text("Main colour"); ChipRow(COLORS, m.primary) { v -> repo.updateMascot { it.copy(primary = v) } }
    Text("Second colour"); ChipRow(COLORS, m.secondary) { v -> repo.updateMascot { it.copy(secondary = v) } }
    Text("Outfit"); ChipRow(OUTFITS, m.outfit) { v -> repo.updateMascot { it.copy(outfit = v) } }
    Text("Accessory"); ChipRow(ACCESSORIES, m.accessory) { v -> repo.updateMascot { it.copy(accessory = v) } }
    Gap()
    Text("Voice")
    SliderRow("Pitch", m.voicePitch, 0.6f..1.6f) { v -> repo.updateMascot { it.copy(voicePitch = v) } }
    SliderRow("Speed", m.voiceRate, 0.6f..1.5f) { v -> repo.updateMascot { it.copy(voiceRate = v) } }
    Text("Personality")
    SliderRow("Warmth", m.warmth) { v -> repo.updateMascot { it.copy(warmth = v) } }
    SliderRow("Humour", m.humour) { v -> repo.updateMascot { it.copy(humour = v) } }
    SliderRow("Directness", m.directness) { v -> repo.updateMascot { it.copy(directness = v) } }
    SliderRow("Energy", m.energy) { v -> repo.updateMascot { it.copy(energy = v) } }
}

@Composable
fun GoalsEditor(app: SeroApp) {
    val repo = app.repo
    val p by repo.profile.collectAsState()
    var goals by remember { mutableStateOf(p.goals.joinToString("\n")) }
    var values by remember { mutableStateOf(p.values.joinToString("\n")) }
    OutlinedTextField(p.name, { v -> repo.updateProfile { it.copy(name = v.take(40)) } }, label = { Text("What should your coach call you?") }, singleLine = true)
    Gap()
    OutlinedTextField(goals, { v -> goals = v; repo.updateProfile { it.copy(goals = v.lines().map(String::trim).filter(String::isNotEmpty)) } },
        label = { Text("Goals (one per line)") }, minLines = 3, modifier = Modifier.fillMaxWidth())
    Gap()
    OutlinedTextField(values, { v -> values = v; repo.updateProfile { it.copy(values = v.lines().map(String::trim).filter(String::isNotEmpty)) } },
        label = { Text("Values that matter to you (one per line)") }, minLines = 2, modifier = Modifier.fillMaxWidth())
    Gap()
    OutlinedTextField(p.faith, { v -> repo.updateProfile { it.copy(faith = v.take(60)) } },
        label = { Text("Faith or worldview (optional)") }, singleLine = true)
    Hint("Optional. Your coach respects any faith or none, and never pushes one.")
    Gap()
    OutlinedTextField(p.city, { v -> repo.updateProfile { it.copy(city = v.take(60)) } },
        label = { Text("Home city (weather, directions, time zone)") }, singleLine = true)
    OutlinedTextField(p.country, { v -> repo.updateProfile { it.copy(country = v.filter(Char::isLetter).take(2).lowercase()) } },
        label = { Text("Country code (e.g. sg, ie, us)") }, singleLine = true)
    OutlinedTextField(p.timezone, { v -> repo.updateProfile { it.copy(timezone = v.trim().take(40)) } },
        label = { Text("Time zone (optional, e.g. Asia/Singapore)") }, singleLine = true)
    Hint("Used only for daily help (reminders, weather, briefing). Stored on this device.")
}

@Suppress("unused")
@Composable
private fun Dot(c: Color) = Canvas(Modifier.height(10.dp)) { drawCircle(c) }
