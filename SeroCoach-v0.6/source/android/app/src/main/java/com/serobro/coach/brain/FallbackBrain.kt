package com.serobro.coach.brain

import android.content.Context
import android.os.Environment
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import java.io.File

/**
 * v0.4 AUTO mode: the main brain (Claude direct or the PC hub) first; if it fails before producing a turn (no network,
 * quota, key rejected, hub off), the same question goes to the free on-device model, so the user always gets an answer.
 * Partial output of the failed attempt is discarded with [BrainEvent.PartialReset].
 */
class FallbackBrain(private val primary: CoachBrain, private val backup: CoachBrain?) : CoachBrain {
    override fun run(req: TurnRequest): Flow<BrainEvent> = flow {
        var failed: BrainEvent.Failed? = null
        var streamed = false
        primary.run(req).collect { ev ->
            when (ev) {
                is BrainEvent.Failed -> failed = ev
                is BrainEvent.Partial, is BrainEvent.PartialSpeak -> { streamed = true; emit(ev) }
                else -> emit(ev)
            }
        }
        val f = failed ?: return@flow
        if (backup == null || req.kind == TurnKind.PROACTIVE) { emit(f); return@flow }
        if (streamed) emit(BrainEvent.PartialReset)
        emit(BrainEvent.Status("offline: free on-device brain"))
        backup.run(req).collect { emit(it) }
    }
}

/** Where the on-device model lives: filesDir/models (pushed by scripts/push_model.ps1) or the shared Download folder. */
object LocalModels {
    const val EXT = ".litertlm"

    fun dirs(context: Context): List<File> = listOfNotNull(
        File(context.filesDir, "models"),
        context.getExternalFilesDir("models"),
        runCatching { Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS) }.getOrNull(),
    )

    /** The configured file name if present, else the best model found (prefers the larger, smarter files that fit in RAM). */
    fun find(context: Context, preferred: String = ""): File? {
        val all = dirs(context).flatMap { d -> d.listFiles { f -> f.isFile && f.name.endsWith(EXT) && f.canRead() }?.toList().orEmpty() }
        if (preferred.isNotBlank()) all.firstOrNull { it.name == preferred }?.let { return it }
        return pick(all.map { it.name to it.length() }, totalRamGb(context))?.let { n -> all.first { it.name == n } }
    }

    /** Every usable model, best first: the one chosen in Settings, then the others that fit in RAM, biggest first. */
    fun chain(context: Context, preferred: String = ""): List<File> {
        val all = dirs(context).flatMap { d -> d.listFiles { f -> f.isFile && f.name.endsWith(EXT) && f.canRead() }?.toList().orEmpty() }
            .distinctBy { it.name }
        return order(all.map { it.name to it.length() }, totalRamGb(context), preferred).map { n -> all.first { it.name == n } }
    }

    /** Pure ordering (unit tested): preferred first, then the models within 50% of RAM biggest first; if none fits,
     *  just the smallest. E.g. Air3 (8 GB): Gemma 3n E2B (3.7 GB) then Qwen 2.5 1.5B (1.6 GB). */
    fun order(files: List<Pair<String, Long>>, ramGb: Double, preferred: String = ""): List<String> {
        val budget = (ramGb * 0.5 * 1e9).toLong()
        val fit = files.filter { it.second <= budget }.sortedByDescending { it.second }.map { it.first }
        val base = fit.ifEmpty { listOfNotNull(files.minByOrNull { it.second }?.first) }
        val pref = files.firstOrNull { it.first == preferred && preferred.isNotBlank() }?.first
        return (listOfNotNull(pref) + base).distinct()
    }

    /** Pure choice (unit tested): biggest model that leaves headroom, i.e. file size <= 50% of RAM; else the smallest. */
    fun pick(files: List<Pair<String, Long>>, ramGb: Double): String? {
        if (files.isEmpty()) return null
        val budget = (ramGb * 0.5 * 1e9).toLong()
        return files.filter { it.second <= budget }.maxByOrNull { it.second }?.first ?: files.minByOrNull { it.second }?.first
    }

    /** Copies a picked .litertlm (Storage Access Framework, no storage permission needed) into filesDir/models. */
    fun import(context: Context, uri: android.net.Uri): Result<File> = runCatching {
        val cr = context.contentResolver
        val name = cr.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        } ?: "model$EXT"
        require(name.endsWith(EXT)) { "pick a $EXT model file" }
        val dir = File(context.filesDir, "models").apply { mkdirs() }
        val tmp = File(dir, "$name.part")
        cr.openInputStream(uri)!!.use { i -> tmp.outputStream().use { o -> i.copyTo(o, 1 shl 20) } }
        val head = tmp.inputStream().use { val b = ByteArray(8); it.read(b); String(b, Charsets.US_ASCII) }
        if (head != "LITERTLM") { tmp.delete(); error("not a LiteRT-LM model") }
        val out = File(dir, name); out.delete(); tmp.renameTo(out); out
    }

    fun totalRamGb(context: Context): Double {
        val am = context.getSystemService(Context.ACTIVITY_SERVICE) as android.app.ActivityManager
        val mi = android.app.ActivityManager.MemoryInfo(); am.getMemoryInfo(mi)
        return mi.totalMem / 1e9
    }
}
