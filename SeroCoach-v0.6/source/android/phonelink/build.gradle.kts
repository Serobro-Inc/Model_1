// Sero Phone Link (phone companion app). Plain Android views + platform APIs only: no Compose, no extra libraries.
//   - MediaProjection screen capture -> MJPEG stream for the glasses ("Phone mode")
//   - AccessibilityService: UI tree + actions (open app, tap, type, scroll, back/home) for the glasses' phone agent
//   - TLS server (key in the Android Keystore), pinned by the glasses through the pairing code, plus a token
plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
}

android {
    namespace = "com.serobro.phonelink"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.serobro.phonelink"
        minSdk = 29
        targetSdk = 35
        versionCode = 1
        versionName = "0.6.0"
    }
    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    testOptions { unitTests.isReturnDefaultValues = true }
    lint {
        abortOnError = false
        checkReleaseBuilds = false
    }
}

dependencies {
    testImplementation(libs.junit)
}
