package com.serobro.coach.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.serobro.coach.SeroApp
import com.serobro.coach.core.CoachProfile
import com.serobro.coach.core.Forge
import com.serobro.coach.hud.CanvasCompanion
import com.serobro.coach.hud.CompanionPlacement
import com.serobro.coach.hud.FigureLook
import com.serobro.coach.service.CoachEngine

val Brass = Color(0xFFC6A35C)
val Mint = Color(0xFF8CF0C9)

@Composable
fun MicroLabel(t: String, c: Color = Brass) =
    Text(t.uppercase(), color = c, fontSize = 10.sp, fontFamily = FontFamily.Monospace, letterSpacing = 2.sp, modifier = Modifier.padding(top = 10.dp, bottom = 4.dp))

private fun col(hex: String) = Color(CoachEngine.parseColor(hex))

/**
 * The Mentor Forge (serobro.com "Build your own"): name, style chips (the voice follows the style), up to 4 skills,
 * the three blueprints and the five site mentors as starting points. Looks stay stylised (never a real person).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MentorForge(app: SeroApp) {
    val repo = app.repo
    val def = app.prompts.forge
    val mentors = app.prompts.mentors
    val m by repo.mascot.collectAsState()
    val c = m.forge
    fun set(next: com.serobro.coach.core.ForgeChoice, mentor: CoachProfile? = null) =
        repo.updateMascot { Forge.applyToMascot(def, it, next, mentor ?: mentors.firstOrNull { x -> x.id == next.mentor && x.id != it.forge.mentor }) }

    MicroLabel("Build your own")
    Text("Forge the mentor only you need.", fontSize = 20.sp, fontWeight = FontWeight.Bold)
    Hint("Start from a mentor or an archetype, then shape their temperament, voice and the fights they help you win. Looks are stylised characters, never a real person's likeness.")

    MicroLabel("Start from a mentor")
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        mentors.forEach { mt ->
            val on = c.mentor == mt.id
            Column(
                Modifier.weight(1f).border(1.dp, if (on) Mint else Color(0x22FFFFFF), RoundedCornerShape(8.dp))
                    .background(Color(0xFF0D0E10), RoundedCornerShape(8.dp)).clickable {
                        val next = if (on) c.copy(mentor = "") else Forge.applyMentor(def, c, mt.id)
                        set(next, if (on) null else mt)
                    }.padding(4.dp),
            ) {
                Box(Modifier.fillMaxWidth().height(74.dp)) {
                    CanvasCompanion(
                        Modifier.fillMaxSize(), CompanionPlacement.Placement(0.5f, 0.97f, true, 0, 1f, true),
                        FigureLook(mt.look.archetype, col(mt.look.primary), col(mt.look.secondary), mt.look.accessory),
                        "happy", "none", false, 0f, 0f, false, null, null,
                    )
                }
                Text(mt.name, fontSize = 11.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                Text(mt.lane, fontSize = 9.sp, color = Brass, fontFamily = FontFamily.Monospace)
            }
        }
    }
    mentors.firstOrNull { it.id == c.mentor }?.let { Hint("${it.name}, ${it.title}: ${it.copy}") }

    MicroLabel("Or an archetype")
    FlowRow(Modifier.fillMaxWidth()) {
        def.blueprints.forEach { b ->
            FilterChip(selected = c.blueprint == b.id, onClick = { set(if (c.blueprint == b.id) c.copy(blueprint = "") else Forge.applyBlueprint(def, c, b.id)) },
                label = { Text("${b.label} · ${def.style(b.style)?.label ?: b.style}/${b.voice}") }, modifier = Modifier.padding(end = 6.dp))
        }
    }

    MicroLabel("Name your mentor")
    OutlinedTextField(m.name, { v -> repo.updateMascot { it.copy(name = v.take(def.nameMax)) } }, label = { Text("Name") }, singleLine = true)

    MicroLabel("Style" + (def.style(c.style)?.let { " · voice: ${def.voiceFor(it.id, c.blueprint)} (auto)" } ?: ""))
    FlowRow(Modifier.fillMaxWidth()) {
        def.styles.forEach { st ->
            FilterChip(
                selected = c.style == st.id, onClick = { set(c.copy(style = if (c.style == st.id) "" else st.id)) },
                label = { Text(st.label) }, modifier = Modifier.padding(end = 6.dp),
                leadingIcon = { Box(Modifier.width(8.dp).height(8.dp).background(col(st.color), RoundedCornerShape(4.dp))) },
                colors = FilterChipDefaults.filterChipColors(selectedContainerColor = col(st.color).copy(alpha = 0.25f)),
            )
        }
    }

    MicroLabel("Skills — pick up to ${def.maxSkills}")
    FlowRow(Modifier.fillMaxWidth()) {
        def.skills.filter { !it.blueprintOnly || it.id in c.skills }.forEach { k ->
            val on = k.id in c.skills
            FilterChip(selected = on, enabled = on || c.skills.size < def.maxSkills, onClick = { set(Forge.toggleSkill(def, c, k.id)) },
                label = { Text(k.label) }, modifier = Modifier.padding(end = 6.dp))
        }
    }

    // "Your mentor" card, like the site
    Column(Modifier.fillMaxWidth().padding(top = 10.dp).border(1.dp, Brass.copy(alpha = 0.4f), RoundedCornerShape(10.dp)).padding(12.dp)) {
        Text(m.name.ifBlank { "Your mentor" }, fontSize = 17.sp, fontWeight = FontWeight.Bold)
        val st = def.style(c.style)
        Text(if (c.shaped) listOfNotNull(st?.label, st?.let { def.voiceFor(it.id, c.blueprint) }).joinToString(" · ").uppercase() else "UNSHAPED",
            color = Mint, fontSize = 10.sp, fontFamily = FontFamily.Monospace, letterSpacing = 2.sp)
        Text(if (!c.shaped) def.emptyState else mentors.firstOrNull { it.id == c.mentor }?.sampleLine?.let { "\"$it\"" } ?: st?.persona.orEmpty(),
            fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp))
        Text(if (c.skills.isEmpty()) def.noSkills else "Skills: " + c.skills.mapNotNull { def.skill(it)?.label }.joinToString(" · "),
            fontSize = 11.sp, color = Color(0xFF9AA7B2), fontFamily = FontFamily.Monospace)
    }
}

/** The Inner Gym: the six training tracks with reps/progress, milestones D1/D30/D90/Y1, and the stance. */
@Composable
fun InnerGymPanel(app: SeroApp) {
    val repo = app.repo
    val g = app.prompts.innerGym
    val p by repo.profile.collectAsState()
    MicroLabel("The Inner Gym")
    Text("The gym was for your body. This is for everything else.", fontSize = 17.sp, fontWeight = FontWeight.Bold)
    g.tracks.forEach { t ->
        val reps = p.innerGym[t.id] ?: 0
        val next = listOf(1, 10, 30, 90).firstOrNull { it > reps } ?: 90
        Column(Modifier.fillMaxWidth().padding(vertical = 4.dp).border(1.dp, col(t.color).copy(alpha = 0.5f), RoundedCornerShape(8.dp)).padding(10.dp)) {
            Row(Modifier.fillMaxWidth()) {
                Column(Modifier.weight(1f)) {
                    Text(t.label, fontWeight = FontWeight.Bold)
                    if (t.promise.isNotBlank()) Text(t.promise, fontSize = 13.sp)
                    if (t.trigger.name.isNotBlank()) Text("TRIGGER · ${t.trigger.name}".uppercase(), fontSize = 9.sp, color = Brass, fontFamily = FontFamily.Monospace)
                }
                OutlinedButton(onClick = { repo.updateProfile { it.addRep(t.id) } }) { Text("+ rep") }
            }
            if (t.technique.isNotBlank()) Text(t.technique, fontSize = 12.sp, color = Color(0xFFB8C0C8))
            LinearProgressIndicator(progress = { (reps.toFloat() / next).coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth().padding(top = 6.dp), color = col(t.color))
            Text("$reps reps", fontSize = 10.sp, fontFamily = FontFamily.Monospace, color = Color(0xFF9AA7B2))
        }
    }
    val days = if (p.startedAtMs <= 0) 1 else ((System.currentTimeMillis() - p.startedAtMs) / 86_400_000L + 1).toInt()
    MicroLabel("Progression")
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        g.milestones.forEach { ms ->
            Column(Modifier.weight(1f).border(1.dp, if (days >= ms.day) Mint else Color(0x22FFFFFF), RoundedCornerShape(6.dp)).padding(6.dp)) {
                Text(ms.id, color = if (days >= ms.day) Mint else Brass, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                Text(ms.text, fontSize = 10.sp)
            }
        }
    }
    Hint(g.stance)
}
