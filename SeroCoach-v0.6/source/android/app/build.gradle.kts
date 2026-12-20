import java.awt.RenderingHints
import java.awt.image.BufferedImage
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import javax.imageio.IIOImage
import javax.imageio.ImageIO
import javax.imageio.ImageWriteParam

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

// ---------------------------------------------------------------------------------------------
// Shared assets: the prompts written in ../shared/prompts (coach_system.md, coaches.json, safety.md,
// exercises.json, daily_rituals.json) and the simulator's three.js mascot (../sim/web/mascot.js +
// three.module.min.js) are copied into a generated assets folder at build time. Missing files are
// fine: the app has built-in fallbacks (PromptAssets) and a native Canvas companion.
// ---------------------------------------------------------------------------------------------
val sharedAssetsDir = layout.buildDirectory.dir("generated/sharedAssets")
val repoRoot = rootProject.layout.projectDirectory.dir("..")
val avatarsDir = (project.findProperty("seroAvatarsDir") as String?)
    ?: rootProject.layout.projectDirectory.dir("../../deps/avatars").asFile.takeIf { it.isDirectory }?.path   // the package's deps
    ?: "C:/Temp/serocoach_deps/avatars"
// MetaHuman mentors (mh_<id>.glb, built in Unreal with tools/heroforge/metahuman) + their pre-rendered clip libraries
// (clips/<id>/clips.json + the 720x1280 H.264 .mp4s; lifelike/cinema.js plays them with screen blending on the waveguide).
// On by default; -PseroNoMetaHumans leaves them out (smaller APK: the CC0 default body only).
val metaHumans = project.findProperty("seroNoMetaHumans") == null

// ---------------------------------------------------------------------------------------------
// optimizeAvatar: the default lifelike body (mpfb.glb, CC0) ships 2048-4096 px textures (37 MB). On the INMO Air3 the
// avatar covers a corner of a 1920x1080 display and the Adreno 710 also drives the waveguide, so every texture is
// resized to <= seroAvatarTex px (default 1024; 0 = keep originals). Geometry, morph targets and materials are untouched.
// Pure JDK (javax.imageio), no extra build dependencies.
// ---------------------------------------------------------------------------------------------
val optimizeAvatar by tasks.registering {
    description = "Resizes the textures of the packaged default avatar (mpfb.glb)."
    group = "sero"
    val src = file("$avatarsDir/mpfb.glb")
    val maxTex = ((project.findProperty("seroAvatarTex") as String?) ?: "1024").toInt()
    val outDir = layout.buildDirectory.dir("generated/avatar")
    inputs.property("maxTex", maxTex)
    if (src.exists()) inputs.file(src)
    if (metaHumans) inputs.files(fileTree(avatarsDir) { include("mh_*.glb") })
    outputs.dir(outDir)
    doLast {
        val out = outDir.get().asFile.apply { deleteRecursively(); mkdirs() }
        if (!src.exists()) { logger.warn("optimizeAvatar: $src missing, lifelike avatar not packaged"); return@doLast }
        val dst = File(out, "mpfb.glb")
        if (maxTex <= 0) { src.copyTo(dst, overwrite = true); return@doLast }
        GlbTextureShrinker.shrink(src, dst, maxTex)
        logger.lifecycle("optimizeAvatar: mpfb.glb ${src.length() / 1_000_000} MB -> ${dst.length() / 1_000_000} MB (textures <= $maxTex px)")
        if (!metaHumans) return@doLast
        // MetaHuman faces keep more texel detail (skin pores / make-up): seroMhTex, default 2048
        val mhTex = ((project.findProperty("seroMhTex") as String?) ?: "2048").toInt()
        File(avatarsDir).listFiles { f -> f.name.startsWith("mh_") && f.name.endsWith(".glb") && !f.name.startsWith("mh_titan") &&
            !f.name.startsWith("mh_vex") && !f.name.startsWith("mh_granite") && !f.name.startsWith("mh_ember") && !f.name.startsWith("mh_rime") }
            ?.forEach { g ->
                val d = File(out, g.name)
                if (mhTex <= 0) g.copyTo(d, overwrite = true) else GlbTextureShrinker.shrink(g, d, mhTex)
                logger.lifecycle("optimizeAvatar: ${g.name} ${g.length() / 1_000_000} MB -> ${d.length() / 1_000_000} MB")
            }
    }
}

val copySharedAssets by tasks.registering(Sync::class) {
    description = "Copies ../shared/prompts and the sim mascot renderer into the app assets."
    group = "sero"
    into(sharedAssetsDir)
    from(repoRoot.dir("shared/prompts")) {
        include("*.md", "*.json", "*.txt")
    }
    from(repoRoot.dir("shared/schema")) {
        include("*.json")
        into("schema")
    }
    from(repoRoot.dir("sim/web")) {
        include("mascot.js", "three.module.min.js", "GLTFLoader.js", "BufferGeometryUtils.js")
        into("mascot")
    }
    // three.js itself is fetched by tools/fetch_deps into serocoach_deps/web (used if sim/web has no copy)
    // 2026-12-06: the project's own deps/web (what the simulator serves) comes first: the old default held no three-0.186.1 /
    // talkinghead, so the glasses silently fell back to the cartoon renderer
    val localDepsWeb = repoRoot.dir("../deps/web").asFile
    val depsWeb = (project.findProperty("seroDepsWeb") as String?)
        ?: if (localDepsWeb.resolve("three-0.186.1").isDirectory) localDepsWeb.path else "C:/Temp/serocoach_deps/web"
    from(depsWeb) {
        include("three.module.min.js")
        into("mascot")
    }
    // ---- DESIGN 10.4 lifelike companion (WebView): sim/web/lifelike.js + TalkingHead (MIT) + three.js 0.186.1 (MIT)
    //      + ONE default avatar mpfb.glb (MakeHuman/MPFB, CC0) + walking.fbx. Import map: assets/mascot/index.html.
    //      Missing files are fine: the app falls back to the cartoon mascot.js, then to the native Canvas figure.
    from(repoRoot.dir("sim/web")) {
        include("lifelike.js", "lifelike/**", "vendor/ps/**")   // vendor/ps: Pixel Streaming player (MIT) for the live mentor
        exclude("**/*.bak*")
        into("mascot")
    }
    // v0.6 explainer animations: everyday-object scenes drawn beside the mentor (2D canvas, no WebGL needed)
    from(repoRoot.dir("sim/web")) {
        include("visual.js", "visual_objects.js", "visual_icons.js")
        into("mascot")
    }
    from("$depsWeb/talkinghead") {
        include("*.mjs", "playback-worklet.js", "LICENSE")
        into("mascot/talkinghead")
    }
    // three 0.186.1: module + core (the minified module imports "./three.core.js", so the minified core is renamed to it)
    from("$depsWeb/three-0.186.1/build") {
        include("three.module.min.js")
        into("mascot/three/build")
    }
    from("$depsWeb/three-0.186.1/build") {
        include("three.core.min.js")
        rename { "three.core.js" }
        into("mascot/three/build")
    }
    from("$depsWeb/three-0.186.1/addons") {
        include("**/*.js")
        into("mascot/three/addons")
    }
    from(avatarsDir) {
        // mpfb.glb (CC0) comes from optimizeAvatar below (textures resized). brunette / avaturn / avatarsdk are
        // NON-COMMERCIAL: only with -PseroAllAvatars (prototyping), copied unmodified.
        include("walking.fbx", "LICENSES.txt")
        if (project.findProperty("seroAllAvatars") != null) include("brunette.glb", "avaturn.glb", "avatarsdk.glb")
        into("mascot/avatars")
    }
    from(optimizeAvatar) { into("mascot/avatars") }
    if (metaHumans) from("$avatarsDir/clips") {
        include("*/clips.json", "*/*.mp4")
        into("mascot/avatars/clips")
    }
    // On-device perception models (DESIGN section 9), downloaded by tools/fetch_deps into serocoach_deps/vision/models.
    // Path is overridable with -PseroModelsDir=...; missing models just disable the matching engine at runtime.
    val modelsDir = (project.findProperty("seroModelsDir") as String?) ?: "C:/Temp/serocoach_deps/vision/models"
    from(modelsDir) {
        include("*.tflite", "*.task")
        // lite0 is the default detector; lite2 is optional (-PseroAccurateDetector). The face detector, selfie segmenter
        // and standalone hand landmarker are not used (face_landmarker / gesture_recognizer bundle their own).
        if (project.findProperty("seroAccurateDetector") == null) exclude("efficientdet_lite2.tflite")
        exclude("blaze_face_short_range.tflite", "selfie_multiclass_256x256.tflite", "hand_landmarker.task")
        into("models")
    }
    duplicatesStrategy = DuplicatesStrategy.INCLUDE
}

// ---------------------------------------------------------------------------------------------
// Cleartext for a LAN hub: res/xml/network_security_config.xml only allows plain http to 127.0.0.1 / localhost
// (hub over USB with `adb reverse tcp:8790 tcp:8790`). For a hub on a LAN IP build with -PseroHubHost=192.168.1.20
// (comma-separated for several): this generates a copy of the config with extra <domain> entries into a res dir that
// is added to the air3 + phone flavor source sets, which override main. Android has no CIDR / runtime domain-config.
// ---------------------------------------------------------------------------------------------
val seroHubHosts: List<String> = ((project.findProperty("seroHubHost") as String?) ?: "")
    .split(',').map { it.trim() }.filter { it.isNotEmpty() }
    .onEach { require(Regex("^[A-Za-z0-9.-]{1,253}$").matches(it)) { "-PseroHubHost: bad host '$it' (IP or host name, no scheme/port)" } }
val hubNetResDir = layout.buildDirectory.dir("generated/seroHubNetRes")
val seroNetworkSecurityConfig by tasks.registering {
    description = "Writes network_security_config.xml with cleartext allowed for -PseroHubHost (LAN Sero hub)."
    group = "sero"
    val src = file("src/main/res/xml/network_security_config.xml")
    inputs.file(src)
    inputs.property("hosts", seroHubHosts)
    outputs.dir(hubNetResDir)
    doLast {
        val xml = src.readText()
        val marker = "<domain includeSubdomains=\"false\">localhost</domain>"
        check(marker in xml) { "network_security_config.xml: marker '$marker' not found" }
        val extra = seroHubHosts.joinToString("") { "\n        <domain includeSubdomains=\"false\">$it</domain>" }
        val out = hubNetResDir.get().file("xml/network_security_config.xml").asFile
        out.parentFile.mkdirs()
        out.writeText(xml.replace(marker, marker + extra))
        logger.lifecycle("seroNetworkSecurityConfig: cleartext allowed for 127.0.0.1, localhost, ${seroHubHosts.joinToString()}")
    }
}

android {
    namespace = "com.serobro.coach"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.serobro.coach"
        minSdk = 29
        targetSdk = 35
        versionCode = 6
        versionName = "0.6.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    // DESIGN 11: `air3` (default) = INMO Air3 smartglasses, arm64-v8a ONLY (no x86 cores; halves MediaPipe/ML Kit natives).
    //            `phone` = phones + the x86_64 emulator for development.
    flavorDimensions += "target"
    productFlavors {
        create("air3") {
            dimension = "target"
            isDefault = true
            ndk { abiFilters += listOf("arm64-v8a") }
            buildConfigField("boolean", "AIR3_TARGET", "true")
        }
        create("phone") {
            dimension = "target"
            ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
            buildConfigField("boolean", "AIR3_TARGET", "false")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
        // LiteRT-LM 0.8.0 (on-device LLM) carries Kotlin 2.2 metadata; we only call its plain classes/enums, so the newer
        // metadata is safe to read with this Kotlin 2.0 compiler (upgrading the whole toolchain is the bigger risk).
        freeCompilerArgs += listOf("-Xskip-metadata-version-check")
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    sourceSets["main"].assets.srcDir(sharedAssetsDir)
    if (seroHubHosts.isNotEmpty()) {
        sourceSets["air3"].res.srcDir(hubNetResDir)
        sourceSets["phone"].res.srcDir(hubNetResDir)
    }
    androidResources {
        // REQUIRED for MediaPipe/LiteRT: models are memory-mapped straight from the APK
        noCompress += listOf("tflite", "task", "bin", "litertlm")
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
    packaging {
        resources.excludes += setOf("/META-INF/{AL2.0,LGPL2.1}", "/META-INF/versions/9/previous-compilation-data.bin")
    }
    lint {
        abortOnError = false
        checkReleaseBuilds = false
    }
}

// Wire the copy before anything that reads assets (mergeXxxAssets, lint, packaging).
tasks.named("preBuild") { dependsOn(copySharedAssets); if (seroHubHosts.isNotEmpty()) dependsOn(seroNetworkSecurityConfig) }
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("Assets") }.configureEach {
    dependsOn(copySharedAssets)
}
tasks.matching { it.name.contains("Lint", ignoreCase = true) }.configureEach {
    dependsOn(copySharedAssets)
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.service)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.foundation)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons)
    implementation(libs.androidx.navigation.compose)
    implementation(libs.androidx.camera.core)
    implementation(libs.androidx.camera.camera2)
    implementation(libs.androidx.camera.lifecycle)
    implementation(libs.androidx.security.crypto)
    implementation(libs.androidx.webkit)
    implementation(libs.mediapipe.tasks.vision)
    implementation(libs.mediapipe.tasks.audio)
    implementation(libs.litertlm.android)
    implementation(libs.mlkit.text.recognition)
    implementation(libs.mlkit.barcode.scanning)
    implementation(libs.okhttp)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)
    debugImplementation(libs.androidx.compose.ui.tooling)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
}


/** Minimal GLB rewriter: re-encodes every embedded image at <= maxSide px (PNG with alpha kept as PNG, else JPEG q0.9). */
object GlbTextureShrinker {
    private fun le32(b: ByteArray, o: Int) = (b[o].toInt() and 0xFF) or ((b[o + 1].toInt() and 0xFF) shl 8) or
        ((b[o + 2].toInt() and 0xFF) shl 16) or ((b[o + 3].toInt() and 0xFF) shl 24)

    private fun put32(out: ByteArrayOutputStream, v: Int) {
        out.write(v and 0xFF); out.write((v ushr 8) and 0xFF); out.write((v ushr 16) and 0xFF); out.write((v ushr 24) and 0xFF)
    }

    @Suppress("UNCHECKED_CAST")
    fun shrink(src: File, dst: File, maxSide: Int) {
        val b = src.readBytes()
        require(le32(b, 0) == 0x46546C67) { "not a GLB" }
        val jsonLen = le32(b, 12)
        val jsonText = String(b, 20, jsonLen, Charsets.UTF_8)
        val binStart = 20 + jsonLen + 8
        val binLen = le32(b, 20 + jsonLen)
        val root = groovy.json.JsonSlurper().parseText(jsonText) as MutableMap<String, Any?>
        val views = root["bufferViews"] as MutableList<MutableMap<String, Any?>>
        val images = (root["images"] as? List<MutableMap<String, Any?>>).orEmpty()
        val imageViews = images.mapNotNull { (it["bufferView"] as Number?)?.toInt() }.toSet()
        val newBin = ByteArrayOutputStream()
        val newData = HashMap<Int, ByteArray>()
        for (img in images) {
            val vi = (img["bufferView"] as Number?)?.toInt() ?: continue
            val v = views[vi]
            val off = binStart + ((v["byteOffset"] as Number?)?.toInt() ?: 0)
            val len = (v["byteLength"] as Number).toInt()
            val raw = b.copyOfRange(off, off + len)
            val im = ImageIO.read(ByteArrayInputStream(raw)) ?: continue
            val s = minOf(1.0, maxSide.toDouble() / maxOf(im.width, im.height))
            if (s >= 1.0) { newData[vi] = raw; continue }
            val w = maxOf(1, (im.width * s).toInt()); val h = maxOf(1, (im.height * s).toInt())
            val alpha = im.colorModel.hasAlpha()
            val scaled = BufferedImage(w, h, if (alpha) BufferedImage.TYPE_INT_ARGB else BufferedImage.TYPE_INT_RGB)
            val g = scaled.createGraphics()
            g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC)
            g.setRenderingHint(RenderingHints.KEY_RENDERING, RenderingHints.VALUE_RENDER_QUALITY)
            g.drawImage(im, 0, 0, w, h, null); g.dispose()
            val enc = ByteArrayOutputStream()
            val name = (img["name"] as String?).orEmpty().lowercase()
            if (alpha || name.contains("normal")) {
                // normal maps stay lossless
                ImageIO.write(scaled, "png", enc); img["mimeType"] = "image/png"
            } else {
                val wr = ImageIO.getImageWritersByFormatName("jpeg").next()
                val p = wr.defaultWriteParam.apply { compressionMode = ImageWriteParam.MODE_EXPLICIT; compressionQuality = 0.9f }
                ImageIO.createImageOutputStream(enc).use { ios -> wr.output = ios; wr.write(null, IIOImage(scaled, null, null), p) }
                wr.dispose(); img["mimeType"] = "image/jpeg"
            }
            newData[vi] = enc.toByteArray()
        }
        // rebuild the binary chunk: every bufferView in order, 4-byte aligned
        for ((i, v) in views.withIndex()) {
            val data = newData[i] ?: run {
                val off = binStart + ((v["byteOffset"] as Number?)?.toInt() ?: 0)
                b.copyOfRange(off, off + (v["byteLength"] as Number).toInt())
            }
            while (newBin.size() % 4 != 0) newBin.write(0)
            v["byteOffset"] = newBin.size(); v["byteLength"] = data.size
            if (i in imageViews) v.remove("byteStride")
            newBin.write(data)
        }
        while (newBin.size() % 4 != 0) newBin.write(0)
        (root["buffers"] as MutableList<MutableMap<String, Any?>>)[0]["byteLength"] = newBin.size()
        var js = groovy.json.JsonOutput.toJson(root).toByteArray(Charsets.UTF_8)
        val pad = (4 - js.size % 4) % 4
        js += ByteArray(pad) { 0x20 }
        val out = ByteArrayOutputStream()
        put32(out, 0x46546C67); put32(out, 2); put32(out, 12 + 8 + js.size + 8 + newBin.size())
        put32(out, js.size); put32(out, 0x4E4F534A); out.write(js)
        put32(out, newBin.size()); put32(out, 0x004E4942); newBin.writeTo(out)
        check(binLen > 0)
        dst.writeBytes(out.toByteArray())
    }
}
