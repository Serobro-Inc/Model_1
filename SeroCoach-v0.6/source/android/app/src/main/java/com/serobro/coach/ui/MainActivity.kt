package com.serobro.coach.ui

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Face
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.serobro.coach.SeroApp
import com.serobro.coach.hud.GlassesHudActivity

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = application as SeroApp
        setContent {
            SeroTheme {
                val onboarded by app.repo.onboarded.collectAsState()
                if (!onboarded) OnboardingScreen(app) { }
                else MainScaffold(app) { startActivity(Intent(this, GlassesHudActivity::class.java)) }
            }
        }
    }
}

private enum class Tab(val label: String) { HOME("Coach"), KNOWS("Knows"), RITUALS("Rituals"), LOG("Log"), SETTINGS("Settings") }

@Composable
private fun MainScaffold(app: SeroApp, openHud: () -> Unit) {
    var tab by remember { mutableStateOf(Tab.HOME) }
    Scaffold(
        bottomBar = {
            NavigationBar {
                Tab.values().forEach { t ->
                    NavigationBarItem(
                        selected = t == tab, onClick = { tab = t }, label = { Text(t.label) },
                        icon = {
                            Icon(
                                when (t) {
                                    Tab.HOME -> Icons.Filled.Home; Tab.KNOWS -> Icons.Filled.Face; Tab.RITUALS -> Icons.Filled.Star
                                    Tab.LOG -> Icons.Filled.List; Tab.SETTINGS -> Icons.Filled.Settings
                                },
                                contentDescription = t.label,
                            )
                        },
                    )
                }
            }
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            when (tab) {
                Tab.HOME -> HomeScreen(app, openHud)
                Tab.KNOWS -> MemoryScreen(app)
                Tab.RITUALS -> RitualsScreen(app)
                Tab.LOG -> SessionLogScreen(app)
                Tab.SETTINGS -> SettingsScreen(app)
            }
        }
    }
}
