package com.serobro.coach.device

/**
 * Hardware target profile (DESIGN section 11). Detection is pure (unit tested); [current] reads android.os.Build.
 *
 * INMO Air3: Build.MODEL "IMA301", manufacturer/brand "INMO", Android 14, 1920x1080 binocular waveguide, 36 deg FOV,
 * 30 px rounded corners, right-temple touchpad (KEY_ENTER / DPAD / BACK / HOME), one world camera, no eye tracker,
 * no HR / fNIRS, 660 mAh. Anything else is treated as a generic phone/glasses.
 */
data class DeviceProfile(
    val id: Kind,
    val displayName: String,
    /** Display size the HUD is laid out for (landscape). 0 = use whatever the window reports. */
    val hudWidthPx: Int,
    val hudHeightPx: Int,
    /** Rounded-corner inset of the waveguide in px; UI is kept inside it. */
    val cornerInsetPx: Int,
    val horizontalFovDeg: Float,
    /** Display density the profile was measured at (Air3: 240 dpi -> 1 dp = 1.5 px). */
    val densityDpi: Int,
    /** DESIGN 11: body >= 20 sp, key line ~32-36 sp. */
    val bodySp: Float,
    val keyLineSp: Float,
    val smallSp: Float,
    val hasEyeTracker: Boolean,
    val hasTouchpad: Boolean,
    /** Avatar render cap (WebGL in the WebView). */
    val avatarFpsCap: Int,
    val maxAvatars: Int,
    /** Perception frame size for CameraX ImageAnalysis. */
    val analysisWidth: Int,
    val analysisHeight: Int,
    /** GPU delegate for MediaPipe vision models: off on the Air3 (the GPU drives the waveguide). */
    val visionGpuDefault: Boolean,
    val batteryMah: Int,
) {
    enum class Kind { INMO_AIR3, GENERIC }

    val isAir3: Boolean get() = id == Kind.INMO_AIR3

    companion object {
        val AIR3 = DeviceProfile(
            id = Kind.INMO_AIR3, displayName = "INMO Air3", hudWidthPx = 1920, hudHeightPx = 1080, cornerInsetPx = 30,
            horizontalFovDeg = 36f, densityDpi = 240, bodySp = 20f, keyLineSp = 34f, smallSp = 16f,
            hasEyeTracker = false, hasTouchpad = true, avatarFpsCap = 30, maxAvatars = 1,
            analysisWidth = 1280, analysisHeight = 720, visionGpuDefault = false, batteryMah = 660,
        )

        val GENERIC = DeviceProfile(
            id = Kind.GENERIC, displayName = "Generic Android", hudWidthPx = 0, hudHeightPx = 0, cornerInsetPx = 0,
            horizontalFovDeg = 40f, densityDpi = 0, bodySp = 15f, keyLineSp = 18f, smallSp = 11f,
            hasEyeTracker = false, hasTouchpad = false, avatarFpsCap = 60, maxAvatars = 2,
            analysisWidth = 1280, analysisHeight = 720, visionGpuDefault = false, batteryMah = 0,
        )

        /** Pure detection from Build fields. */
        fun detect(model: String?, manufacturer: String?, brand: String? = null, device: String? = null): DeviceProfile {
            val m = model.orEmpty().trim().uppercase()
            val makers = listOf(manufacturer, brand).map { it.orEmpty().trim().uppercase() }
            val inmo = makers.any { it.startsWith("INMO") }
            val air3Model = m == "IMA301" || m.startsWith("IMA301") || m.contains("AIR3") || m.contains("AIR 3")
            val air3Device = device.orEmpty().uppercase().let { it == "IMA301" || it.contains("AIR3") }
            return if (air3Model || (inmo && air3Device) || (inmo && m.startsWith("IMA3"))) AIR3 else GENERIC
        }

        /**
         * Effective profile: [forceAir3] = true/false from the "Air3 mode" setting overrides detection (null = auto).
         * The `air3` product flavor defaults to auto, which still falls back to GENERIC on a phone.
         */
        fun resolve(detected: DeviceProfile, forceAir3: Boolean?): DeviceProfile = when (forceAir3) {
            true -> AIR3
            false -> GENERIC
            null -> detected
        }

        fun current(): DeviceProfile = detect(android.os.Build.MODEL, android.os.Build.MANUFACTURER, android.os.Build.BRAND, android.os.Build.DEVICE)
    }
}
