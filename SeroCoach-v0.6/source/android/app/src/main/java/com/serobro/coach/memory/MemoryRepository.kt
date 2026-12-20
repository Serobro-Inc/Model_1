package com.serobro.coach.memory

import android.content.Context
import com.serobro.coach.core.AppSettings
import com.serobro.coach.core.Consents
import com.serobro.coach.core.MascotDesign
import com.serobro.coach.core.UserProfile
import com.serobro.coach.state.BaselineState
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json

@Serializable
data class SessionEvent(val at: Long, val kind: String, val text: String)

@Serializable
data class ExportBundle(
    val exportedAt: Long,
    val profile: UserProfile,
    val mascot: MascotDesign,
    val memories: List<MemoryItem>,
    val conversation: List<ConversationTurn>,
    val baselines: BaselineState,
    val log: List<SessionEvent>,
    val personalObjects: List<String>,
)

/**
 * Single source of truth for everything the coach keeps about the user. All state lives in [EncryptedStore]
 * (Android Keystore AES-GCM); nothing is synced to a server. Exposes StateFlows for the Compose screens.
 */
class MemoryRepository(context: Context) {
    private val store = EncryptedStore(context.applicationContext)
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true; coerceInputValues = true }

    private fun <T> load(name: String, ser: KSerializer<T>, def: T): T =
        store.readText(name)?.let { runCatching { json.decodeFromString(ser, it) }.getOrNull() } ?: def

    private fun <T> save(name: String, ser: KSerializer<T>, v: T) = store.writeText(name, json.encodeToString(ser, v))

    private val appContext = context.applicationContext

    // hubToken is @Transient in AppSettings (never in settings.json); it lives in Secrets (EncryptedSharedPreferences).
    private val _settings = MutableStateFlow(
        load(F_SETTINGS, AppSettings.serializer(), AppSettings()).copy(hubToken = Secrets.hubToken(appContext), phoneLinkCode = Secrets.phoneLinkCode(appContext)),
    )
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    private val _profile = MutableStateFlow(load(F_PROFILE, UserProfile.serializer(), UserProfile()))
    val profile: StateFlow<UserProfile> = _profile.asStateFlow()

    private val _mascot = MutableStateFlow(load(F_MASCOT, MascotDesign.serializer(), MascotDesign()))
    val mascot: StateFlow<MascotDesign> = _mascot.asStateFlow()

    private val _consents = MutableStateFlow(load(F_CONSENT, Consents.serializer(), Consents()))
    val consents: StateFlow<Consents> = _consents.asStateFlow()

    private val _memories = MutableStateFlow(load(F_MEM, ListSerializer(MemoryItem.serializer()), emptyList()))
    val memories: StateFlow<List<MemoryItem>> = _memories.asStateFlow()

    private val _conversation = MutableStateFlow(load(F_CONV, ListSerializer(ConversationTurn.serializer()), emptyList()))
    val conversation: StateFlow<List<ConversationTurn>> = _conversation.asStateFlow()

    private val _log = MutableStateFlow(load(F_LOG, ListSerializer(SessionEvent.serializer()), emptyList()))
    val log: StateFlow<List<SessionEvent>> = _log.asStateFlow()

    private val _onboarded = MutableStateFlow(store.readText(F_ONBOARD) == "1")
    val onboarded: StateFlow<Boolean> = _onboarded.asStateFlow()

    @Synchronized
    fun updateSettings(f: (AppSettings) -> AppSettings) {
        val old = _settings.value
        val v = f(old)
        if (v.hubToken != old.hubToken) Secrets.setHubToken(appContext, v.hubToken)
        if (v.phoneLinkCode != old.phoneLinkCode) Secrets.setPhoneLinkCode(appContext, v.phoneLinkCode)
        _settings.value = v; save(F_SETTINGS, AppSettings.serializer(), v)
    }

    @Synchronized
    fun updateProfile(f: (UserProfile) -> UserProfile) {
        val v = f(_profile.value); _profile.value = v; save(F_PROFILE, UserProfile.serializer(), v)
    }

    @Synchronized
    fun updateMascot(f: (MascotDesign) -> MascotDesign) {
        val v = f(_mascot.value); _mascot.value = v; save(F_MASCOT, MascotDesign.serializer(), v)
    }

    @Synchronized
    fun updateConsents(f: (Consents) -> Consents) {
        val v = f(_consents.value); _consents.value = v; save(F_CONSENT, Consents.serializer(), v)
    }

    fun setOnboarded() {
        store.writeText(F_ONBOARD, "1"); _onboarded.value = true
    }

    /** Adds a memory with word-set dedupe. Returns the stored item, or null if it was a duplicate / sensitive. */
    @Synchronized
    fun remember(kind: String, text: String, src: String = "chat"): MemoryItem? {
        val now = System.currentTimeMillis()
        val item = MemoryItem(MemoryLogic.newId(text, now), kind, text.trim().take(300), now, src)
        val (list, added) = MemoryLogic.add(_memories.value, item)
        if (!added) return null
        _memories.value = list; save(F_MEM, ListSerializer(MemoryItem.serializer()), list)
        return item
    }

    @Synchronized
    fun editMemory(id: String, text: String, kind: String? = null, pinned: Boolean? = null) {
        val list = _memories.value.map {
            if (it.id == id) it.copy(text = text.trim(), kind = kind ?: it.kind, pinned = pinned ?: it.pinned) else it
        }
        _memories.value = list; save(F_MEM, ListSerializer(MemoryItem.serializer()), list)
    }

    @Synchronized
    fun deleteMemory(id: String) {
        val list = _memories.value.filterNot { it.id == id }
        _memories.value = list; save(F_MEM, ListSerializer(MemoryItem.serializer()), list)
    }

    fun relevantMemories(context: String, k: Int = 6) = MemoryLogic.relevant(_memories.value, context, k)

    @Synchronized
    fun appendTurn(role: String, text: String) {
        if (text.isBlank()) return
        val c = MemoryLogic.trimConversation(_conversation.value + ConversationTurn(role, text, System.currentTimeMillis()), 24)
        _conversation.value = c; save(F_CONV, ListSerializer(ConversationTurn.serializer()), c)
    }

    fun lastTurns(n: Int = 12) = MemoryLogic.trimConversation(_conversation.value, n)

    @Synchronized
    fun clearConversation() {
        _conversation.value = emptyList(); store.delete(F_CONV)
    }

    @Synchronized
    fun logEvent(kind: String, text: String) {
        val l = (_log.value + SessionEvent(System.currentTimeMillis(), kind, text.take(300))).takeLast(500)
        _log.value = l; save(F_LOG, ListSerializer(SessionEvent.serializer()), l)
    }

    fun loadBaselines(): BaselineState = load(F_BASE, BaselineState.serializer(), BaselineState())
    fun saveBaselines(s: BaselineState) = save(F_BASE, BaselineState.serializer(), s)

    /** Raw access for other local, encrypted stores (personal object embeddings). */
    fun vaultRead(name: String): String? = store.readText(name)
    fun vaultWrite(name: String, s: String) = store.writeText(name, s)

    fun exportJson(personalObjects: List<String>): String = Json { prettyPrint = true; encodeDefaults = true }.encodeToString(
        ExportBundle.serializer(),
        ExportBundle(
            System.currentTimeMillis(), _profile.value, _mascot.value, _memories.value, _conversation.value,
            loadBaselines(), _log.value, personalObjects,
        ),
    )

    /** Deletes every stored item, the Keystore key and the API key. The app returns to onboarding. */
    @Synchronized
    fun deleteAll(context: Context) {
        store.deleteAll()
        Secrets.clear(context)
        _memories.value = emptyList(); _conversation.value = emptyList(); _log.value = emptyList()
        _profile.value = UserProfile(); _mascot.value = MascotDesign(); _consents.value = Consents()
        _settings.value = AppSettings(); _onboarded.value = false
    }

    companion object {
        private const val F_SETTINGS = "settings.json"
        private const val F_PROFILE = "profile.json"
        private const val F_MASCOT = "mascot.json"
        private const val F_CONSENT = "consents.json"
        private const val F_MEM = "memories.json"
        private const val F_CONV = "conversation.json"
        private const val F_LOG = "session_log.json"
        private const val F_BASE = "baselines.json"
        private const val F_ONBOARD = "onboarded"
    }
}
