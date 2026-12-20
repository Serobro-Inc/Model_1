package com.serobro.coach.core

import kotlinx.serialization.Serializable

/** Where each sensor comes from. MOCK = synthetic realistic signals for testing on a plain phone. */
enum class SourceMode { REAL, MOCK, OFF }

enum class HeartMode { BLE, HEALTH_CONNECT, MOCK, OFF }

/** DESIGN 10/11: who runs the coach turn. DIRECT = Anthropic API key on the glasses; HUB = Sero hub server (sim/server.py). */
/** DIRECT = Claude from the device, HUB = the PC hub, LOCAL = free on-device model only,
 *  AUTO = Claude when a key is set and the network works, the free on-device model otherwise (v0.4 default). */
enum class BrainMode { DIRECT, HUB, LOCAL, AUTO }

/** Where the gaze point comes from. AUTO = BLE eye tracker if configured and REAL, else head-gaze (display centre). */
enum class GazeMode { AUTO, HEAD, EYE_TRACKER, MOCK, OFF }

/** Companion renderer: lifelike 3D human (TalkingHead WebGL), stylised cartoon (three.js mascot), or the native Canvas figure. */
enum class AvatarStyle { LIFELIKE, CARTOON, CANVAS }

enum class Proactivity(val minMinutes: Int?) {
    OFF(null), LOW(30), NORMAL(10), HIGH(5), CUSTOM(-1);
}

/** Generic GATT endpoint (eye tracker / fNIRS band). Parser id selects a [com.serobro.coach.sensors.ble.PayloadParser]. */
@Serializable
data class BleEndpoint(
    val deviceNameFilter: String = "",
    val deviceAddress: String = "",
    val serviceUuid: String = "",
    val characteristicUuid: String = "",
    val parser: String = "",
)

@Serializable
data class MascotDesign(
    val name: String = "Sero",
    /** cartoon | animal | robot | lookalike | fantasy */
    val archetype: String = "cartoon",
    val primary: String = "#4CC9F0",
    val secondary: String = "#F72585",
    val outfit: String = "hoodie",
    val accessory: String = "none",
    /** For lookalikes: free-text "inspired by" note. Always stylised; never a real person's likeness or photo. */
    val inspiration: String = "",
    val voicePitch: Float = 1.0f,
    val voiceRate: Float = 1.0f,
    val voiceName: String = "",
    val warmth: Float = 0.8f,
    val humour: Float = 0.5f,
    val directness: Float = 0.5f,
    val energy: Float = 0.6f,
    /** Mentor Forge choices (shared/prompts/forge.json). Empty = not forged. */
    val forge: ForgeChoice = ForgeChoice(),
    /** Extra stylised look keys when started from a site mentor (passed to the three.js mascot). */
    val hairStyle: String = "",
    val skin: String = "",
    val hair: String = "",
    val eyes: String = "",
) {
    fun persona(): String = buildString {
        append("- Name: $name. Look: $archetype")
        if (archetype == "lookalike" && inspiration.isNotBlank()) append(" (stylised, loosely inspired by: $inspiration; NOT that person)")
        append(", colours $primary / $secondary, outfit $outfit, accessory $accessory.\n")
        append("- Sliders (0..1): warmth ${"%.1f".format(warmth)}, humour ${"%.1f".format(humour)}, ")
        append("directness ${"%.1f".format(directness)}, energy ${"%.1f".format(energy)}.")
    }
}

@Serializable
data class UserProfile(
    val name: String = "",
    val goals: List<String> = emptyList(),
    val values: List<String> = emptyList(),
    val faith: String = "",
    val notes: String = "",
    val language: String = "en",
    /** Inner Gym reps per track id (shared/prompts/inner_gym.json), stored locally like the rest of the profile. */
    val innerGym: Map<String, Int> = emptyMap(),
    /** When the user started (for the D1/D30/D90/Y1 milestones); 0 = not set yet. */
    val startedAtMs: Long = 0,
    /** v0.3 daily assistant: home city (weather, directions bias, time zone), IANA zone (optional), country code, units. */
    val city: String = "",
    val timezone: String = "",
    val country: String = "",
    val units: String = "",
) {
    fun addRep(track: String, n: Int = 1): UserProfile = copy(innerGym = innerGym + (track to ((innerGym[track] ?: 0) + n.coerceIn(1, 10))))

    fun describe(): String {
        val parts = ArrayList<String>()
        if (name.isNotBlank()) parts += "Name: $name"
        if (goals.isNotEmpty()) parts += "Goals: " + goals.joinToString("; ")
        if (values.isNotEmpty()) parts += "Values: " + values.joinToString("; ")
        if (faith.isNotBlank()) parts += "Faith/worldview (user-provided): $faith"
        if (notes.isNotBlank()) parts += "Notes: $notes"
        if (city.isNotBlank()) parts += "City: $city"
        parts += "Language: $language"
        return parts.joinToString("\n")
    }
}

@Serializable
data class Consents(
    val camera: Boolean = false,
    val bodyData: Boolean = false,
    val brainData: Boolean = false,
    val microphone: Boolean = false,
    val privacyAck: Boolean = false,
)

/** All non-secret settings. The API key is stored separately in EncryptedSharedPreferences. */
@Serializable
data class AppSettings(
    val apiBaseUrl: String = "https://api.anthropic.com",
    val model: String = "claude-opus-5-5",
    val effort: String = "low",
    val serverFallback: Boolean = true,
    val camera: SourceMode = SourceMode.REAL,
    val gaze: SourceMode = SourceMode.MOCK,
    val fnirs: SourceMode = SourceMode.MOCK,
    val heart: HeartMode = HeartMode.MOCK,
    val motion: SourceMode = SourceMode.REAL,
    val gazeBle: BleEndpoint = BleEndpoint(parser = "float_xy_fix_pupil"),
    val fnirsBle: BleEndpoint = BleEndpoint(parser = "int16_hbo_hbr"),
    val heartDeviceFilter: String = "",
    val proactivity: Proactivity = Proactivity.NORMAL,
    val customMinMinutes: Int = 10,
    val emergencyNumber: String = "112",
    val crisisLine: String = "",
    /** Specialist ids switched off by the user. main and safety are locked on and ignored here. */
    val disabledSpecialists: Set<String> = emptySet(),
    val locationOptIn: Boolean = false,
    val wakePhrase: Boolean = true,
    val autoStartOnBoot: Boolean = false,
    val idleFrameIntervalMs: Long = 2000,
    val displayFovDeg: Float = 40f,
    val perception: PerceptionSettings = PerceptionSettings(),
    val hudCalibration: List<Double>? = null,
    val gazeCalibration: List<Double>? = null,
    // ---- v0.2 / INMO Air3 (DESIGN 10 + 11) ----
    val brainMode: BrainMode = BrainMode.AUTO,
    /** v0.4 on-device model file name in filesDir/models (blank = the first .litertlm found there or in Download). */
    val localModel: String = "",
    /** Run the on-device model on the GPU (faster, falls back to CPU if the driver refuses). */
    val localGpu: Boolean = true,
    /** Sero hub base URL, e.g. http://192.168.1.20:8790 (blank = none). Used for Hub brain and neural TTS. */
    val hubUrl: String = "",
    /**
     * Hub pairing token (sim/server.py --lan prints it; header X-Sero-Token). Never written to settings.json: it is kept
     * in EncryptedSharedPreferences next to the API key ([com.serobro.coach.memory.Secrets]) and merged in by MemoryRepository.
     */
    @kotlinx.serialization.Transient
    val hubToken: String = "",
    /** Use the hub's neural TTS (/api/tts) when a hub URL is set, even in Direct brain mode. */
    val hubTts: Boolean = true,
    /** On-device web_search / fetch_page tools in Direct mode. */
    val webTools: Boolean = true,
    /** null = auto-detect (Build.MODEL IMA301), true/false = force Air3 profile on/off. */
    val air3Mode: Boolean? = null,
    val gazeMode: GazeMode = GazeMode.AUTO,
    /** One-time "look at the dot, tap" alignment of camera vs display (head-gaze). */
    val headGaze: com.serobro.coach.state.HeadGazeCalibration? = null,
    /** Assumed horizontal FOV of the outward camera (deg) for head-gaze before alignment. */
    val cameraFovDeg: Float = 78f,
    /** Temple swipe direction: flip if "forward" feels like "back" on your unit. */
    val swapSwipe: Boolean = false,
    val talkKey: com.serobro.coach.device.TalkKeyMode = com.serobro.coach.device.TalkKeyMode.AUTO,
    val avatarStyle: AvatarStyle = AvatarStyle.LIFELIKE,
    /** Show a centre reticle in head-gaze mode. */
    val showReticle: Boolean = true,
    /** Thermal/battery governor on (perception fps, proactive interval, avatar fps). */
    val powerGovernor: Boolean = true,
    /** Anti-repeat similarity threshold (DESIGN 10.2). */
    val repeatThreshold: Float = 0.6f,
    // ---- v0.6 phone link (Sero Phone Link companion app: mirror the phone + let the agent use its apps) ----
    /** Companion address shown in the phone app, e.g. https://192.168.1.30:8791 (blank = no phone linked). */
    val phoneLinkUrl: String = "",
    /**
     * Pairing code from the phone app (XXXX-XXXX-XXXX-XXXX: token + certificate pin). @Transient like [hubToken]: kept in
     * EncryptedSharedPreferences ([com.serobro.coach.memory.Secrets]), merged in by MemoryRepository.
     */
    @kotlinx.serialization.Transient
    val phoneLinkCode: String = "",
    // ---- v0.6 partner mode (brain/PartnerMode.kt): non-explicit romantic companion persona for ONE chosen mentor ----
    /** On by default in this build and never switched off automatically; the user can switch it off in Settings. */
    val partnerMode: Boolean = true,
    /** Adult use assumed in this build (no age question). A stated age under 18 still drops the romance for the session. */
    val partnerAgeConfirmed: Boolean = true,
    /** nova | kade | hale | sage | vessa (blank = nobody, partner mode inactive). */
    val partnerMentor: String = "nova",
) {
    fun minIntervalMs(): Long? = when (proactivity) {
        Proactivity.OFF -> null
        Proactivity.CUSTOM -> customMinMinutes.coerceAtLeast(1) * 60_000L
        else -> proactivity.minMinutes!! * 60_000L
    }
}

/** DESIGN section 9 toggles, including the emotion-recognition guardrail switches. */
@Serializable
data class PerceptionSettings(
    val objects: Boolean = true,
    val scene: Boolean = true,
    val text: Boolean = true,
    val barcodes: Boolean = true,
    val gestures: Boolean = true,
    val pose: Boolean = true,
    val personalObjects: Boolean = true,
    val sounds: Boolean = true,
    val userVoiceEmotion: Boolean = true,
    /** "Social cue assistant": face expressions of people in view. OFF by default, explicit opt-in. */
    val socialCueAssistant: Boolean = false,
    /** Voice emotion of other speakers. OFF by default, same guardrails. */
    val otherVoiceEmotion: Boolean = false,
    /** Contexts where social cues auto-disable (EU AI Act: workplace / education). */
    val socialCueBlockedContexts: List<String> = listOf("work", "school"),
    /** The context the user says they are in now: home | work | school | out | other. */
    val currentContext: String = "other",
    val accurateDetector: Boolean = false,
)
