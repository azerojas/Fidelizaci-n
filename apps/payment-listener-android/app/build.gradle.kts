plugins {
    id("com.android.application")
    id("com.google.devtools.ksp")
}

val gatewayUrl = providers.gradleProperty("gatewayUrl").getOrElse("https://configurar.invalid")

android {
    namespace = "pe.fidelizacion.cobros"
    compileSdk = 37

    defaultConfig {
        applicationId = "pe.fidelizacion.cobros"
        minSdk = 28
        targetSdk = 37
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("String", "GATEWAY_URL", "\"$gatewayUrl\"")
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    lint { abortOnError = true }
}

dependencies {
    implementation("androidx.room:room-runtime:2.8.5")
    ksp("androidx.room:room-compiler:2.8.5")
    implementation("androidx.work:work-runtime:2.12.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250517")
}
