package com.serobro.coach.brain

import com.serobro.coach.state.DerivedFlag
import com.serobro.coach.state.DerivedState

/**
 * Decides WHEN an unsolicited (PROACTIVE) check may be sent to the model (DESIGN section 6):
 *  - at most one unsolicited interjection per [minIntervalMs] (default 10 min, from settings; null = off)
 *  - never while the user talks with someone (derived in_conversation) or within [quietAfterUserMs] of a user-initiated
 *    exchange (the conversation is still going)
 *  - driving -> only safety checks are allowed
 *  - focused -> no nudges (protect flow) unless a follow-up the user asked for is due
 *  - a check is only *useful* when something changed: a new derived flag (stressed/overloaded/fatigued), a due
 *    follow-up, a ritual window, or a long still period
 * The model can still answer silently; an empty reply does NOT count against the budget (nothing was said).
 * Pure Kotlin, unit tested.
 */
class ProactiveScheduler(
    var minIntervalMs: Long? = 10 * 60_000L,
    private val quietAfterUserMs: Long = 2 * 60_000L,
    private val minCheckGapMs: Long = 60_000L,
) {
    enum class Reason { STATE_CHANGE, FOLLOWUP, RITUAL, LONG_STILL, SAFETY }

    data class Decision(val allowed: Boolean, val reason: Reason?, val why: String)

    private var lastSpokenUnsolicitedMs: Long = Long.MIN_VALUE / 2
    private var lastUserTurnMs: Long = Long.MIN_VALUE / 2
    private var lastCheckMs: Long = Long.MIN_VALUE / 2
    private var followupAtMs: Long? = null
    private var prevFlags: Set<DerivedFlag> = emptySet()
    private var lastStillNudgeMs: Long = Long.MIN_VALUE / 2
    private val ritualDoneDay = HashMap<String, Int>()

    fun onUserTurn(nowMs: Long) {
        lastUserTurnMs = nowMs
    }

    /** Called when an unsolicited turn was actually spoken or shown. */
    fun onUnsolicitedDelivered(nowMs: Long) {
        lastSpokenUnsolicitedMs = nowMs
    }

    fun scheduleFollowup(nowMs: Long, seconds: Int?) {
        followupAtMs = seconds?.let { nowMs + it * 1000L }
    }

    fun markRitualDone(id: String, dayOfYear: Int) {
        ritualDoneDay[id] = dayOfYear
    }

    fun ritualDone(id: String, dayOfYear: Int) = ritualDoneDay[id] == dayOfYear

    val nextFollowupAtMs: Long? get() = followupAtMs

    /** Whether the budget allows an unsolicited non-safety interjection right now (ignores triggers). */
    fun budgetAllows(nowMs: Long): Boolean {
        val gap = minIntervalMs ?: return false
        return nowMs - lastSpokenUnsolicitedMs >= gap
    }

    /**
     * @param ritualDue id of a ritual whose time window is open and not yet done today, or null
     * @param stillMinutes minutes the user has been still (for a stretch offer)
     */
    fun evaluate(
        nowMs: Long,
        state: DerivedState,
        ritualDue: String? = null,
        stillMinutes: Int = 0,
        safetyPending: Boolean = false,
    ): Decision {
        val flags = state.flags
        val newFlags = flags - prevFlags
        prevFlags = flags

        if (safetyPending) return Decision(true, Reason.SAFETY, "safety").also { lastCheckMs = nowMs }
        if (flags.contains(DerivedFlag.DRIVING)) return Decision(false, null, "driving: safety only")
        if (flags.contains(DerivedFlag.IN_CONVERSATION)) return Decision(false, null, "user is talking with someone")
        if (nowMs - lastUserTurnMs < quietAfterUserMs) return Decision(false, null, "conversation with coach ongoing")
        if (nowMs - lastCheckMs < minCheckGapMs) return Decision(false, null, "checked recently")

        val followupDue = followupAtMs?.let { nowMs >= it } == true
        if (followupDue) {
            // follow-ups were requested by the coach/user, so they are allowed in focus but still respect the budget
            if (!budgetAllows(nowMs)) return Decision(false, null, "follow-up due but budget used")
            followupAtMs = null
            lastCheckMs = nowMs
            return Decision(true, Reason.FOLLOWUP, "follow-up due")
        }
        if (minIntervalMs == null) return Decision(false, null, "proactivity off")
        if (flags.contains(DerivedFlag.FOCUSED)) return Decision(false, null, "protecting focus")
        if (!budgetAllows(nowMs)) return Decision(false, null, "1 per interval budget used")

        val interesting = setOf(DerivedFlag.STRESSED, DerivedFlag.OVERLOADED, DerivedFlag.FATIGUED)
        val trig = newFlags.intersect(interesting)
        val decision = when {
            trig.isNotEmpty() -> Decision(true, Reason.STATE_CHANGE, "new state: " + trig.joinToString { it.wire })
            ritualDue != null -> Decision(true, Reason.RITUAL, "ritual $ritualDue")
            stillMinutes >= 50 && nowMs - lastStillNudgeMs > 50 * 60_000L -> {
                lastStillNudgeMs = nowMs
                Decision(true, Reason.LONG_STILL, "still for $stillMinutes min")
            }
            else -> Decision(false, null, "nothing new")
        }
        if (decision.allowed) lastCheckMs = nowMs
        return decision
    }
}
