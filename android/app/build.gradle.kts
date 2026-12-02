plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val buildNumber = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()

android {
    namespace = "com.alok.viralens"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.alok.viralens"
        minSdk = 24
        targetSdk = 34
        versionCode = buildNumber
        versionName = "4.1.$buildNumber"
    }

    signingConfigs {
        create("release") {
            // keystore + password come only from the CI environment, never from the repo
            storeFile = file(System.getenv("VIRALENS_KEYSTORE") ?: "missing.keystore")
            storePassword = System.getenv("VIRALENS_KEY_PASS") ?: ""
            keyAlias = "viralens"
            keyPassword = System.getenv("VIRALENS_KEY_PASS") ?: ""
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.11.0")
}
