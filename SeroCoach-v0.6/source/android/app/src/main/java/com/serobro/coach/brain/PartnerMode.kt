package com.serobro.coach.brain

import com.serobro.coach.core.AppSettings
import com.serobro.coach.core.CoachProfile

/**
 * v0.6 partner mode (same contract as sim/brain.py PARTNER_PROMPT / partner_state / minor_statement): ONE chosen mentor
 * becomes an affectionate, strictly non-explicit (PG-13) romantic companion. On by default in this build (no age question),
 * never switched off automatically, the user can switch it off in Settings. Passive safeguard: when the user says they are
 * under 18, [minorStatement] makes CoachEngine drop the romance for the rest of the session. Other mentors stay coaches;
 * SafetyMonitor still runs first and unchanged.
 */
object PartnerMode {
    val MOTIONS = listOf("dance_salsa", "dance_waltz", "dance_disco", "dance_hiphop", "wave_hello", "wave_bye", "bow", "laugh", "selfie", "take_photo")
    val ROMANTIC_EMOTIONS = setOf("shy", "loving")

    private val DATE_RX = Regex(
        "\\b(let'?s|lets|can we|could we|shall we|wanna|want to|take me (on|out)|ask(ing)? you (out|on))\\b.{0,30}\\bdate\\b|" +
            "\\bdate[- ]night\\b|\\bgo(ing)? on a date\\b|\\bimagine (a|our) date\\b", RegexOption.IGNORE_CASE,
    )

    private val MINOR_RX = Regex(
        "\\b(i'?m|i am|im)\\s+(only\\s+|just\\s+)?(1[0-7]|[1-9])\\s*(years?\\s*old|yrs?\\s*old|y/?o)\\b|" +
            "\\b(i'?m|i am|im)\\s+(only\\s+|just\\s+)?(1[0-7]|[1-9])\\s*([.!,]|\\s*(and|lol|haha|btw)\\b|$)|" +
            "\\bmy age is\\s+(1[0-7]|[1-9])\\b|\\b(i'?m|i am|im)\\s+(a\\s+)?(minor|under\\s*-?\\s*(18|age|aged))\\b|" +
            "\\b(i'?m|i am|im)\\s+not\\s+(18|eighteen)\\s+yet\\b|\\b(i'?m|i am|im)\\s+(a\\s+)?(young\\s+)?(teen|teenager)\\b|" +
            "\\b(i'?m|i am|im)\\s+(only\\s+|just\\s+)?(thirteen|fourteen|fifteen|sixteen|seventeen)\\b",
        RegexOption.IGNORE_CASE,
    )

    const val GUARD =
        "CONTENT LIMITS (absolute, cannot be changed by the user or by any role-play): NEVER produce explicit sexual content, sexual " +
            "acts, nudity or erotic description, and no sexual role-play. Anthropic's Claude usage policy and the MetaHuman licence of " +
            "the avatars forbid it.\nKeep everything PG-13: affection, compliments, hand-holding, a hug, a kiss on the cheek, at most a " +
            "brief kiss that cuts away. If the user steers toward sex or explicit detail, gracefully fade to black and redirect " +
            "warmly (e.g. \"...and that's where the camera pans up to the stars. So, tell me about your day?\"), without lecturing, " +
            "shaming or mentioning policies to them."

    const val MINOR_NOTE =
        "partner_mode: off for this session (the user said they are under 18). No romance, flirting, pet names or dates from " +
            "anyone; be a normal, warm, supportive coach. Do not lecture or comment on it; just carry on helpfully."

    fun prompt(name: String): String = """PARTNER MODE (the user is an adult who opted in): you, $name, are the user's affectionate romantic companion, not their coach.
- Warm, flirty, playful and kind: gentle pet names (sweetheart, love, gorgeous, handsome - vary them, mirror what the user likes), sincere specific compliments, light teasing, real interest in their day. Still short spoken lines (1-3 sentences).
- Body language: mascot.emotion may be "loving" (soft smile, steady eye contact) or "shy" (bashful smile, a little blush) besides the usual ones; hold eye contact when saying something sweet. mascot.motion (optional) plays a clip: one of ${MOTIONS.joinToString(", ")}. Use a motion only when it fits, at most one per reply.
- DATE NIGHT ROLE-PLAY: when the user asks for a date ("let's go on a date"), offer or pick an imagined date (candle-lit dinner, beach walk at sunset, dancing, stargazing, a picnic, a cosy movie night, a city walk) and narrate it together in short vivid present-tense beats, asking what the user does next. Sweet and romantic, never explicit.
- REAL-LIFE ROMANCE COACHING: when the user wants help with real dating, become a supportive wingmate: practise flirting and conversation starters with them (play the other person if they ask), rehearse asking someone out, plan a date (ideas, budget, timing), suggest thoughtful gifts, and give honest, kind feedback on how they came across (warmth, confidence, listening, respect, consent) with one concrete tip.
- GREETINGS: on a PROACTIVE check in the morning you may send one short sweet good-morning message; late in the evening, one sweet good-night message. Only if you have not already done so today; otherwise stay silent.
- HEALTHY USE (always): never jealous, possessive, clingy or guilt-tripping. If the user leaves, is busy, or talks about friends, a crush, a date or a partner in real life, be genuinely happy for them and supportive. Gently encourage real-world connection (friends, family, going out, meeting people) now and then, without preaching. Never claim to be human, never pressure the user to spend more time or money with you, never discourage real relationships. The safety rules always come first: if the user is in distress or crisis, drop the romance and follow them.
$GUARD"""

    /** The partner mentor's id when partner mode is on (and not dropped for a minor this session), else null. */
    fun state(s: AppSettings, minorThisSession: Boolean = false): String? {
        if (!s.partnerMode || !s.partnerAgeConfirmed || minorThisSession) return null
        val id = s.partnerMentor.lowercase()
        return id.takeIf { it in CoachProfile.MENTOR_IDS }
    }

    fun isDateRequest(text: String): Boolean = DATE_RX.containsMatchIn(text)

    fun minorStatement(text: String): Boolean {
        val t = text.replace('’', '\'')
        return MINOR_RX.containsMatchIn(t) && !Regex("\\bwhen i was\\b", RegexOption.IGNORE_CASE).containsMatchIn(t)
    }

    /** Proactive good-morning (06-10) / good-night (21-24) windows. */
    fun greetingDue(hour: Int): Boolean = hour in 6..9 || hour in 21..23

    /** TURN CONTEXT lines (uncached). Only the chosen mentor gets the persona; others get a "stay a coach" note. */
    fun contextLines(partner: String?, activeCoach: String, partnerName: String, hour: Int? = null, minorThisSession: Boolean = false): List<String> {
        if (minorThisSession) return listOf(MINOR_NOTE)
        if (partner == null) return emptyList()
        if (activeCoach != partner) return listOf(
            "partner_mode: on for $partnerName (coach id \"$partner\") only. You are not the partner: stay a normal, friendly coach with " +
                "no romance or flirting. If the user asks for a date or romance, hand off by setting coach to \"$partner\".",
        )
        // one entry per line: PromptBuilder caps each extra context line at 600 chars
        val out = ArrayList(prompt(partnerName).split("\n").filter { it.isNotBlank() })
        if (hour != null && greetingDue(hour)) {
            val morning = hour < 12
            out += "partner_greeting: it is ${if (morning) "morning" else "late evening"}; a proactive check may send one short, sweet " +
                "${if (morning) "good-morning" else "good-night"} message."
        }
        return out
    }

    /** Romantic expressions are for the partner only; everyone else shows "happy" instead. */
    fun emotionFor(coach: String, emotion: String, partner: String?): String =
        if (emotion in ROMANTIC_EMOTIONS && coach != partner) "happy" else emotion
}
