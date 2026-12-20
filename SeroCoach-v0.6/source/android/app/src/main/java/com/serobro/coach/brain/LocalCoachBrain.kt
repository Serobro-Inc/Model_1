package com.serobro.coach.brain

import android.util.Log
import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.InputData
import com.google.ai.edge.litertlm.ResponseCallback
import com.google.ai.edge.litertlm.SamplerConfig
import com.google.ai.edge.litertlm.Session
import com.google.ai.edge.litertlm.SessionConfig
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import java.io.File

/**
 * v0.4 FREE, UNLIMITED, OFFLINE brain: a small open model (Qwen 2.5 1.5B / Gemma 3 1B / Gemma 3n, .litertlm) running on the
 * device itself with Google's LiteRT-LM. No key, no network, no per-question cost. Weaker than Claude on hard questions, so it
 * gets a short plain-text prompt (no JSON contract, no tools) and its reply becomes a simple turn. The reference library
 * (lookup_reference) is still used: matching book passages are put straight into the prompt.
 *
 * The engine loads once (several seconds, ~2 GB RAM for the 1.5B model) and is kept; [release] frees it under memory pressure.
 *
 * Several models form a chain (best first, e.g. Gemma 3n E2B then Qwen 2.5 1.5B): when the first one declines a question for
 * safety reasons ("I can't help with that"), or fails to load, the next one is asked. Only one model is in memory at a time.
 * Real danger (self-harm, emergencies) never depends on this: SafetyMonitor answers those on the device before any model.
 */
class LocalCoachBrain(
    /** Models to try in order (best first): a refusal or a load failure moves on to the next. */
    private val modelFiles: () -> List<File>,
    private val cacheDir: File,
    private val library: () -> com.serobro.coach.memory.KnowledgeLibrary?,
    private val useGpu: () -> Boolean = { false },
) : CoachBrain {
    private val tag = "LocalBrain"
    private val lock = Any()
    @Volatile private var engine: Engine? = null
    @Volatile private var enginePath: String? = null

    val available: Boolean get() = modelFiles().any { it.isFile }

    /** Loads the model if needed. Throws with a readable message when it cannot. */
    private fun engineFor(f: File): Engine = synchronized(lock) {
        engine?.takeIf { enginePath == f.absolutePath && it.isInitialized() }?.let { return it }
        release()
        val cpu = Backend.CPU(CPU_THREADS)
        val backends: List<Backend> = if (useGpu()) listOf(Backend.GPU(), cpu) else listOf(cpu)
        var last: Throwable? = null
        for (b in backends) {
            try {
                val e = Engine(EngineConfig(f.absolutePath, b, null, null, MAX_TOKENS, cacheDir.absolutePath))
                e.initialize()
                engine = e; enginePath = f.absolutePath
                Log.i(tag, "loaded ${f.name} on ${b.name}")
                return e
            } catch (t: Throwable) {
                last = t
                Log.w(tag, "load on ${b.name} failed: ${t.message}")
            }
        }
        throw IllegalStateException("could not load the on-device model: ${last?.message}")
    }

    fun release() = synchronized(lock) {
        runCatching { engine?.close() }
        engine = null; enginePath = null
    }

    override fun run(req: TurnRequest): Flow<BrainEvent> = callbackFlow {
        val files = modelFiles().filter { it.isFile }
        if (files.isEmpty()) {
            trySend(BrainEvent.Failed("No on-device model found. Copy a .litertlm model to the glasses (scripts/push_model.ps1).", false))
            close(); return@callbackFlow
        }
        if (req.kind == TurnKind.PROACTIVE) {          // the small model stays quiet unless spoken to (no unsolicited guesses)
            trySend(BrainEvent.Done(Turn.SILENT, "", false, 0)); close(); return@callbackFlow
        }
        val cancelled = java.util.concurrent.atomic.AtomicBoolean(false)
        val live = java.util.concurrent.atomic.AtomicReference<Session?>(null)
        val worker = Thread {
            try {
                val question = LocalPrompt.question(req.hub?.text?.takeIf { it.isNotBlank() } ?: req.userText)
                val refs = library()?.takeIf { !it.isEmpty }?.let { lib ->
                    lib.search(question, 2).filter { it.score >= LocalPrompt.REF_MIN_SCORE }
                }.orEmpty()
                var lastErr: Throwable? = null
                var refusal: String? = null
                for ((i, f) in files.withIndex()) {
                    if (cancelled.get()) return@Thread
                    val isLast = i == files.lastIndex
                    // a model that may still hand over to the next one is not streamed to the voice: if it declines,
                    // the user hears the next model's answer instead of the refusal
                    val out = try {
                        generate(f, req, question, refs, stream = isLast, live = live,
                            status = { trySend(BrainEvent.Status(it)) },
                            partial = { trySend(BrainEvent.Partial(it)); trySend(BrainEvent.PartialSpeak(it)) })
                    } catch (t: Throwable) {
                        Log.w(tag, "${f.name} failed: ${t.message}")
                        lastErr = t
                        continue
                    }
                    val speak = LocalPrompt.finish(out)
                    if (!isLast && LocalPrompt.isRefusal(speak)) {
                        Log.i(tag, "${f.name} declined, asking ${files[i + 1].name}")
                        if (refusal == null) refusal = speak
                        trySend(BrainEvent.Status("asking the second on-device brain"))
                        continue
                    }
                    if (!isLast) trySend(BrainEvent.PartialSpeak(speak))   // not streamed: hand the whole answer to the voice now
                    val hud = refs.firstOrNull()?.let { listOf(HudItem("tip", LocalPrompt.cite(it.book, it.page))) }.orEmpty() +
                        listOf(HudItem("tip", "Free on-device answer"))
                    trySend(BrainEvent.Done(Turn(speak = speak, hud = hud.take(3), coach = "main",
                        mascot = MascotCue(emotion = "calm", gesture = "nod")), out, false, 0))
                    return@Thread
                }
                val r = refusal
                if (r != null) {                               // every model declined: say the first (polite) refusal
                    trySend(BrainEvent.Done(Turn(speak = r, coach = "main", mascot = MascotCue("calm", "none")), r, false, 0))
                } else {
                    trySend(BrainEvent.Failed("on-device brain: ${lastErr?.message}", false))
                }
            } catch (t: Throwable) {
                Log.w(tag, "local turn failed", t)
                trySend(BrainEvent.Failed("on-device brain: ${t.message}", false))
            } finally {
                close()
            }
        }
        worker.name = "sero-local-brain"
        worker.start()
        awaitClose { cancelled.set(true); runCatching { live.get()?.cancelProcess() } }
    }

    /** One answer from one model file (loaded if it is not the current one). Returns the raw generated text. */
    private fun generate(
        f: File,
        req: TurnRequest,
        question: String,
        refs: List<com.serobro.coach.memory.KnowledgeLibrary.Hit>,
        stream: Boolean,
        live: java.util.concurrent.atomic.AtomicReference<Session?>,
        status: (String) -> Unit,
        partial: (String) -> Unit,
    ): String {
        status(if (engine == null || enginePath != f.absolutePath) "waking the on-device brain" else "thinking (on device)")
        val e = engineFor(f)
        val sys = LocalPrompt.system(req.systemPrompt, refs)
        // raw Session + our own chat format: some community .litertlm files ship a broken Jinja chat template
        // (Qwen 2.5: "tried to use + operator on unsupported types"), so the template inside the file is not used.
        val c = e.createSession(SessionConfig(SamplerConfig(40, 0.9, 0.6, 0)))
        live.set(c)
        try {
            val prompt = LocalPrompt.format(f.name, sys, LocalPrompt.user(question, req.history))
            val out = StringBuilder()
            val done = java.util.concurrent.CountDownLatch(1)
            var err: Throwable? = null
            c.generateContentStream(listOf(InputData.Text(prompt)), object : ResponseCallback {
                override fun onNext(response: String) {
                    if (response.isEmpty()) return
                    out.append(response)
                    if (LocalPrompt.STOPS.any { out.contains(it) }) { runCatching { c.cancelProcess() }; done.countDown(); return }
                    if (stream) partial(LocalPrompt.clean(out.toString()))
                }
                override fun onDone() { done.countDown() }
                override fun onError(throwable: Throwable) { if (out.isEmpty()) err = throwable; done.countDown() }
            })
            done.await(LocalPrompt.TIMEOUT_S, java.util.concurrent.TimeUnit.SECONDS)
            err?.let { throw it }
            return out.toString()
        } finally {
            live.set(null)
            runCatching { c.close() }
        }
    }

    companion object {
        const val MAX_TOKENS = 2048
        /** 4 of the 8 cores: answers stay quick while the camera, voice and HUD keep running. */
        const val CPU_THREADS = 4
    }
}

/** Prompt + output shaping for the small on-device model (pure functions, unit tested). */
object LocalPrompt {
    const val TIMEOUT_S = 90L
    const val REF_MIN_SCORE = 6.0
    private val MARKER = Regex("^\\s*(PROACTIVE|CONVERSATION|RITUAL[^:]*):?\\s*", RegexOption.IGNORE_CASE)

    /** End-of-turn markers of the supported families: generation stops at the first one, and they are cut from the text. */
    val STOPS = listOf("<|im_end|>", "<|im_start|>", "<end_of_turn>", "<start_of_turn>", "<|end|>", "<|user|>", "<|eot_id|>")

    /** Chat format by model family (from the file name): Qwen / DeepSeek = ChatML, Gemma = turn tags, Phi = <|role|>. */
    fun format(fileName: String, system: String, user: String): String {
        val n = fileName.lowercase()
        return when {
            "gemma" in n -> "<start_of_turn>user\n$system\n\n$user<end_of_turn>\n<start_of_turn>model\n"
            "phi" in n -> "<|system|>\n$system<|end|>\n<|user|>\n$user<|end|>\n<|assistant|>\n"
            else -> "<|im_start|>system\n$system<|im_end|>\n<|im_start|>user\n$user<|im_end|>\n<|im_start|>assistant\n"
        }
    }

    /** The user's words only: drops the device markers and the "already said today" note added for the big model. */
    fun question(userText: String): String =
        userText.substringBefore("\n(already said today").substringBefore("\n(VISUAL QUESTION").replace(MARKER, "").trim().take(600)

    /** Short system prompt: the persona line of the big prompt (name), the answer rules, and any matching book passages. */
    fun system(bigSystem: String, refs: List<com.serobro.coach.memory.KnowledgeLibrary.Hit>): String {
        val name = Regex("You are ([A-Z][A-Za-z]{1,20})").find(bigSystem)?.groupValues?.get(1) ?: "Sero"
        val sb = StringBuilder()
        sb.append("You are $name, a warm, practical life coach speaking through smart glasses. ")
        sb.append("Answer the user's question directly in 1 to 3 short spoken sentences (under 60 words). ")
        sb.append("Start with the answer itself. No lists, no markdown, no emojis. If you are not sure, say so briefly. ")
        sb.append("For health or mental-health topics explain in plain words, never diagnose, and suggest a doctor when it matters. ")
        sb.append("If someone may be in danger, tell them to call local emergency services now.")
        if (refs.isNotEmpty()) {
            sb.append("\n\nReference passages from the user's book (use them if they answer the question; do not read page numbers aloud):\n")
            refs.forEach { h -> sb.append("[").append(h.book).append(", p.").append(h.page).append("] ").append(h.text.take(900)).append("\n") }
        }
        return sb.toString()
    }

    /** The last few turns as plain context (the small model has a short memory). */
    fun user(question: String, history: List<com.serobro.coach.memory.ConversationTurn>): String {
        val recent = history.takeLast(4).joinToString("\n") { t ->
            val who = if (t.role == "user") "User" else "You"
            "$who: " + t.text.removePrefix("User: ").take(200)
        }
        return if (recent.isBlank()) question else "Earlier:\n$recent\n\nNow the user asks: $question"
    }

    /** "I can't help with that" style answers (a safety refusal by the first model): the next model is asked instead. */
    private val REFUSAL = Regex(
        "^((i'?m )?(really |very )?sorry,? (but )?)?(i ?(can(no|')?t|cannot|am not able to|'?m not able to|won'?t|am unable to|'?m unable to) " +
            "(help|assist|provide|answer|discuss|give|share|talk about|do that|comply|support)|" +
            "(as an ai|i'?m (just )?an ai)[^.]{0,60}(can(no|')?t|cannot|not able)|i must decline|i('m| am) not comfortable|" +
            "that'?s not something i can|i('d| would) rather not|i('m| am) not (allowed|permitted) to)",
        RegexOption.IGNORE_CASE,
    )

    fun isRefusal(speak: String): Boolean = REFUSAL.containsMatchIn(speak.trim().take(160))

    /** Streaming text -> speakable text (strip markdown / role echoes). */
    fun clean(s: String): String = STOPS.fold(s) { acc, st -> acc.substringBefore(st) }
        .replace(Regex("<\\|?[a-z_]+\\|?>"), "")
        .replace(Regex("[*#`_]+"), "")
        .replace(Regex("^\\s*(Assistant|Sero|You)\\s*:\\s*", RegexOption.IGNORE_CASE), "")
        .replace(Regex("\\s+"), " ")
        .trimStart()

    /** Final reply: cleaned and clamped to at most 3 sentences / ~400 chars, whole sentences only. */
    fun finish(s: String): String {
        val t = clean(s).trim()
        if (t.isEmpty()) return "Sorry, I didn't catch that. Could you ask again?"
        val parts = Regex("(?<=[.!?])\\s+").split(t).filter { it.isNotBlank() }.take(3).toMutableList()
        while (parts.size > 1 && parts.joinToString(" ").length > 400) parts.removeAt(parts.lastIndex)
        var out = parts.joinToString(" ")
        if (out.length > 400) out = out.take(400).substringBeforeLast(' ').trimEnd(',', ';', ':') + "..."
        return out
    }

    fun cite(book: String, page: Int): String {
        val short = Regex("^(DSM-5|[A-Z][A-Za-z0-9-]+)").find(book.trim())?.value ?: book.take(14)
        return "$short p.$page"
    }
}
