package com.serobro.coach.ui

import android.content.Intent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.serobro.coach.SeroApp
import com.serobro.coach.brain.TurnKind
import com.serobro.coach.memory.MemoryItem
import com.serobro.coach.sensors.MockScenario
import com.serobro.coach.service.CoachForegroundService
import com.serobro.coach.service.RitualClock
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun HomeScreen(app: SeroApp, openHud: () -> Unit) {
    val engine = app.engine
    val ctx = LocalContext.current
    val running by engine.running.collectAsState()
    val hud by engine.hud.collectAsState()
    val derived by engine.derived.collectAsState()
    val snap by engine.snapshot.collectAsState()
    val mascot by app.repo.mascot.collectAsState()
    var text by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        Text("Hi, I'm ${mascot.name}", fontSize = 24.sp, fontWeight = FontWeight.Bold)
        Hint("An AI companion, not a person.")
        Gap()
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (!running) Button(onClick = { CoachForegroundService.start(ctx) }) { Text("Start coach") }
            else OutlinedButton(onClick = { CoachForegroundService.stop(ctx) }) { Text("Stop coach") }
            Button(onClick = openHud) { Text("Open glasses HUD") }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { engine.setPrivacyPause(!hud.privacyPaused) }, enabled = running) {
                Text(if (hud.privacyPaused) "Resume camera" else "Privacy pause")
            }
            OutlinedButton(onClick = { engine.tapToTalk() }, enabled = running) { Text("Talk") }
        }
        Section("Say something") {
            OutlinedTextField(text, { text = it }, Modifier.fillMaxWidth(), label = { Text("Type to your coach") })
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { engine.userSaid(text); text = "" }, enabled = running && text.isNotBlank()) { Text("Send") }
                OutlinedButton(onClick = { engine.startExercise("box_breathing") }, enabled = running) { Text("60 s reset") }
            }
            if (hud.caption.isNotBlank()) { Gap(); Text("${hud.coachName}: ${hud.caption}") }
            if (hud.thinking) Hint("thinking…")
            hud.error?.let { Text(it, color = Color(0xFFFF8A80), fontSize = 13.sp) }
        }
        Section("Right now") {
            Text("State: " + derived.describe(), fontSize = 13.sp)
            snap?.let { s ->
                s.heart?.let { Text("Heart ${it.bpm} bpm, HRV ${it.rmssdMs ?: "-"} ms, ${it.trend ?: ""}", fontSize = 13.sp) }
                s.fnirs?.let { Text("Load ${it.load}, stress ${it.stress}, asym ${it.asym} (${it.quality})", fontSize = 13.sp) }
                s.motion?.let { Text("Motion ${it.state}, cadence ${it.cadence}, yaw ${it.yaw}, pitch ${it.pitch}", fontSize = 13.sp) }
                s.gaze?.let { Text("Gaze ${"%.2f".format(it.x)}, ${"%.2f".format(it.y)} fix ${it.fixMs} ms ${it.target ?: ""}", fontSize = 13.sp) }
                s.vision?.let { v ->
                    if (v.objects.isNotEmpty()) Text("Seeing: " + v.objects.joinToString { it.label }, fontSize = 13.sp)
                    if (v.hazards.isNotEmpty()) Text("Hazards: " + v.hazards.joinToString(), fontSize = 13.sp, color = Color(0xFFFFB703))
                }
                s.audio?.let { a -> if (a.events.isNotEmpty()) Text("Hearing: " + a.events.joinToString { it.label }, fontSize = 13.sp) }
            }
        }
        Section("Test with mock sensors") {
            Hint("When a sensor is set to Mock in Settings, pick a scenario:")
            val mode by MockScenario.mode.collectAsState()
            ChipRow(MockScenario.Mode.values().toList(), mode, { it.name.lowercase() }) { MockScenario.mode.value = it }
            OutlinedButton(onClick = { engine.ask(TurnKind.PROACTIVE, "", unsolicited = true, extra = "manual test") }, enabled = running) { Text("Proactive check now") }
        }
    }
}

@Composable
fun MemoryScreen(app: SeroApp) {
    val repo = app.repo
    val mems by repo.memories.collectAsState()
    var editing by remember { mutableStateOf<MemoryItem?>(null) }
    var adding by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Text("What my coach knows about me", fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Hint("Stored only on this phone, encrypted. Edit or delete anything. Your coach uses matching notes as hints.")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { adding = true }) { Text("Add") }
            OutlinedButton(onClick = { repo.clearConversation() }) { Text("Clear recent chat") }
        }
        Gap()
        val names = app.engine.perception?.personal?.index?.names().orEmpty()
        if (names.isNotEmpty()) Hint("Objects I can recognise: " + names.joinToString())
        LazyColumn(Modifier.fillMaxSize()) {
            if (mems.isEmpty()) item { Hint("Nothing yet. Your coach will remember goals, preferences and wins you share.") }
            items(mems.sortedByDescending { it.at }, key = { it.id }) { m ->
                Section("${m.kind}${if (m.pinned) " · pinned" else ""}") {
                    Text(m.text)
                    Hint(SimpleDateFormat("d MMM yyyy HH:mm", Locale.getDefault()).format(Date(m.at)))
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        TextButton(onClick = { editing = m }) { Text("Edit") }
                        TextButton(onClick = { repo.editMemory(m.id, m.text, pinned = !m.pinned) }) { Text(if (m.pinned) "Unpin" else "Pin") }
                        TextButton(onClick = { repo.deleteMemory(m.id) }) { Text("Delete") }
                    }
                }
            }
        }
    }
    editing?.let { m ->
        MemoryDialog(m.kind, m.text, { editing = null }) { k, t -> repo.editMemory(m.id, t, k); editing = null }
    }
    if (adding) MemoryDialog("fact", "", { adding = false }) { k, t -> repo.remember(k, t, "user"); adding = false }
}

@Composable
private fun MemoryDialog(kind0: String, text0: String, onDismiss: () -> Unit, onSave: (String, String) -> Unit) {
    var kind by remember { mutableStateOf(kind0) }
    var text by remember { mutableStateOf(text0) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Memory") },
        text = {
            Column {
                ChipRow(listOf("goal", "preference", "fact", "win", "avoid"), kind) { kind = it }
                OutlinedTextField(text, { text = it.take(300) }, Modifier.fillMaxWidth(), minLines = 2)
            }
        },
        confirmButton = { TextButton(onClick = { if (text.isNotBlank()) onSave(kind, text) }) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
fun RitualsScreen(app: SeroApp) {
    val engine = app.engine
    val running by engine.running.collectAsState()
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        Text("Daily rituals", fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Hint("Your coach offers these gently in their time window, once a day. You can also start one now.")
        for (r in app.prompts.rituals) {
            Section(r.id.replace('_', ' ').replaceFirstChar { it.uppercase() }) {
                Hint(r.timeHint)
                RitualClock.window(r)?.let { (a, b) -> Hint("Window: $a - $b") }
                Button(onClick = { engine.ask(TurnKind.RITUAL, r.promptToModel) }, enabled = running) { Text("Start now") }
            }
        }
        Section("Exercises") {
            for (e in app.prompts.exercises) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("${e.title} (${e.secs}s)", modifier = Modifier.padding(top = 12.dp))
                    TextButton(onClick = { engine.startExercise(e.type, e.secs) }, enabled = running) { Text("Start") }
                }
            }
        }
    }
}

@Composable
fun SessionLogScreen(app: SeroApp) {
    val log by app.repo.log.collectAsState()
    val fmt = remember { SimpleDateFormat("d MMM HH:mm:ss", Locale.getDefault()) }
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Text("Session log", fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Hint("Local only. No camera images, no other people's data.")
        LazyColumn {
            items(log.reversed()) { e ->
                Column(Modifier.padding(vertical = 4.dp)) {
                    Text("${fmt.format(Date(e.at))} · ${e.kind}", fontSize = 12.sp, color = Color(0xFF9AA7B2))
                    Text(e.text, fontSize = 14.sp)
                }
            }
        }
    }
}

/** Shares the export JSON through the system share sheet (user picks where it goes). */
fun shareExport(app: SeroApp, ctx: android.content.Context) {
    val json = app.repo.exportJson(app.engine.perception?.personal?.index?.names().orEmpty())
    val i = Intent(Intent.ACTION_SEND).apply {
        type = "application/json"
        putExtra(Intent.EXTRA_SUBJECT, "Sero Coach export")
        putExtra(Intent.EXTRA_TEXT, json)
    }
    ctx.startActivity(Intent.createChooser(i, "Export my data"))
}
