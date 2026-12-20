package com.serobro.coach.ui

import android.Manifest
import android.os.Build
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** serobro.com look: near-black, brass primary, mint secondary. */
val SeroColors: ColorScheme = darkColorScheme(
    primary = Color(0xFFC6A35C),
    secondary = Color(0xFF8CF0C9),
    background = Color(0xFF0A0B0C),
    surface = Color(0xFF141619),
    onPrimary = Color(0xFF120F08),
    onSecondary = Color(0xFF06140F),
    onBackground = Color(0xFFE9E6DF),
    onSurface = Color(0xFFE9E6DF),
)

@Composable
fun SeroTheme(content: @Composable () -> Unit) = MaterialTheme(colorScheme = SeroColors, content = content)

@Composable
fun Section(title: String, content: @Composable ColumnScope.() -> Unit) {
    Card(
        Modifier.fillMaxWidth().padding(vertical = 6.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(Modifier.padding(14.dp)) {
            Text(title, fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}

@Composable
fun SwitchRow(label: String, checked: Boolean, enabled: Boolean = true, sub: String? = null, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(label)
            sub?.let { Text(it, fontSize = 12.sp, color = Color(0xFF9AA7B2)) }
        }
        Switch(checked = checked, onCheckedChange = onChange, enabled = enabled)
    }
}

@Composable
fun SliderRow(label: String, value: Float, range: ClosedFloatingPointRange<Float> = 0f..1f, onChange: (Float) -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Text("$label: ${"%.2f".format(value)}", fontSize = 14.sp)
        Slider(value = value, onValueChange = onChange, valueRange = range)
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun <T> ChipRow(options: List<T>, selected: T, label: (T) -> String = { it.toString() }, onSelect: (T) -> Unit) {
    androidx.compose.foundation.layout.FlowRow(Modifier.fillMaxWidth()) {
        options.forEach { o ->
            FilterChip(selected = o == selected, onClick = { onSelect(o) }, label = { Text(label(o)) }, modifier = Modifier.padding(end = 6.dp))
        }
    }
}

@Composable
fun Hint(text: String) = Text(text, fontSize = 13.sp, color = Color(0xFF9AA7B2), modifier = Modifier.padding(vertical = 2.dp))

@Composable
fun Gap(h: Int = 8) = Spacer(Modifier.height(h.dp).width(1.dp))

/** Runtime permissions grouped by consent screen. */
object Perms {
    val camera = arrayOf(Manifest.permission.CAMERA)
    val mic = arrayOf(Manifest.permission.RECORD_AUDIO)
    val body: Array<String> = arrayOf(Manifest.permission.BODY_SENSORS, Manifest.permission.ACTIVITY_RECOGNITION)
    val ble: Array<String> = if (Build.VERSION.SDK_INT >= 31) arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT) else arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION)
    val notif: Array<String> = if (Build.VERSION.SDK_INT >= 33) arrayOf(Manifest.permission.POST_NOTIFICATIONS) else emptyArray()
    val location = arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION)
}
