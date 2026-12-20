package com.serobro.coach

import android.app.Application
import com.serobro.coach.core.AssetReader
import com.serobro.coach.core.PromptAssets
import com.serobro.coach.memory.MemoryRepository
import com.serobro.coach.service.CoachEngine

class SeroApp : Application() {
    lateinit var repo: MemoryRepository
        private set
    lateinit var prompts: PromptAssets
        private set
    val engine: CoachEngine by lazy { CoachEngine(this, repo, prompts) }

    override fun onCreate() {
        super.onCreate()
        repo = MemoryRepository(this)
        prompts = PromptAssets(AssetReader { path -> runCatching { assets.open(path).bufferedReader().use { it.readText() } }.getOrNull() })
    }

    /** Free the on-device AI model (~2 GB) when Android runs short of memory; it reloads on the next question. */
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        @Suppress("DEPRECATION")
        if (level >= android.content.ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW) runCatching { engine.localBrain.release() }
    }

    /** True when the three.js mascot renderer was copied from sim/web at build time. */
    fun hasWebMascot(): Boolean = hasAsset("mascot/mascot.js") && hasAsset("mascot/three.module.min.js") || hasLifelike()

    /** True when the lifelike renderer (sim/web/lifelike.js + TalkingHead + three 0.186.1 + a GLB avatar) was packaged. */
    fun hasLifelike(): Boolean = hasAsset("mascot/lifelike.js") && hasAsset("mascot/talkinghead/talkinghead.mjs") &&
        hasAsset("mascot/three/build/three.module.min.js") && hasAsset("mascot/avatars/mpfb.glb")

    private fun hasAsset(path: String): Boolean = runCatching {
        runCatching { assets.openFd(path).close() }.getOrElse { assets.open(path).close() }; true
    }.getOrDefault(false)
}
