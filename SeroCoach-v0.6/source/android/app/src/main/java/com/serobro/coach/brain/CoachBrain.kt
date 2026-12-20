package com.serobro.coach.brain

import com.serobro.coach.memory.ConversationTurn
import kotlinx.coroutines.flow.Flow

/** What kind of turn this is; the marker goes at the start of the user text (coach_system.md sections 10-11). */
enum class TurnKind(val marker: String?) {
    USER(null), PROACTIVE("PROACTIVE"), CONVERSATION("CONVERSATION"), RITUAL(null), SAFETY(null)
}

/** Extra fields for the Sero hub (sim/server.py POST /api/turn), which builds its own prompt. */
data class HubPayload(
    /** What the user said (no markers); "" for proactive checks. */
    val text: String,
    val proactive: Boolean,
    val ritualId: String? = null,
    val session: String = "glasses",
    /** sensors.schema.json snapshot (DESIGN 4/9), already serialised. */
    val sensorsJson: String = "{}",
    val profileJson: String = "{}",
    val mascotJson: String = "{}",
    val activeCoach: String = "main",
    val conversation: Boolean = false,
)

data class TurnRequest(
    val systemPrompt: String,
    /** Final user text, already including any PROACTIVE / CONVERSATION / RITUAL marker. */
    val userText: String,
    val history: List<ConversationTurn>,
    /** JPEG with the gaze crosshair already drawn, or null (privacy pause / no camera). */
    val imageJpeg: ByteArray?,
    val kind: TurnKind,
    /** DESIGN 10.2: returns the earlier line a reply repeats (similarity > threshold), or null. Null = no guard. */
    val repeatGuard: ((String) -> String?)? = null,
    /** Only used by [HubCoachBrain]. */
    val hub: HubPayload? = null,
    /** Uncached TURN CONTEXT system block (user_local, active_reminders, ...); the main system prompt stays cacheable. */
    val turnContext: String? = null,
)

sealed interface BrainEvent {
    /** Streaming text so far (raw model output of the current round, usually partial JSON). */
    data class Partial(val text: String) : BrainEvent

    /** The growing value of "speak" (cumulative, may end mid-sentence) for sentence-streamed TTS. */
    data class PartialSpeak(val speak: String) : BrainEvent

    /** Discard what was streamed so far (a regeneration starts: anti-repeat). */
    data object PartialReset : BrainEvent

    /** As soon as the "speak" field is complete in the stream. */
    data class EarlySpeak(val speak: String) : BrainEvent

    /** Progress line for the HUD ("searching: weather Singapore", "reading: bbc.com", "rephrasing"). */
    data class Status(val text: String) : BrainEvent

    data class Done(val turn: Turn, val raw: String, val regenerated: Boolean = false, val toolCalls: Int = 0) : BrainEvent

    data class Failed(val message: String, val retryable: Boolean) : BrainEvent
}

/** Swappable AI backend (DESIGN section 7). */
interface CoachBrain {
    fun run(req: TurnRequest): Flow<BrainEvent>
}
