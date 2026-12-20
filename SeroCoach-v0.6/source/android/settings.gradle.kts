pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "SeroCoach"
include(":app")
// Sero Phone Link: the phone companion (screen mirroring to the glasses + AccessibilityService control for the phone agent)
include(":phonelink")
