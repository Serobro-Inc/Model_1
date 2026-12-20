# kotlinx.serialization
-keepattributes *Annotation*, InnerClasses
-keepclassmembers class com.serobro.coach.** { *** Companion; }
-keepclasseswithmembers class com.serobro.coach.** { kotlinx.serialization.KSerializer serializer(...); }
-keepclassmembers class com.serobro.coach.hud.MascotWebView$NativeBridge { public *; }
