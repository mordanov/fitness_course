plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.serialization")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "ru.fitstars.tv"
    compileSdk = 35

    defaultConfig {
        applicationId = "ru.miveralta.fitnesstv"
        minSdk = 28
        targetSdk = 35
        versionCode = providers.environmentVariable("FITSTARS_TV_VERSION_CODE").orNull?.toInt() ?: 1
        versionName = versionCode.toString()
        buildConfigField("String", "ORIGIN", "\"https://fitness.miveralta.ru\"")
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            val debugOrigin = providers.gradleProperty("fitstarsDebugOrigin").orNull
            if (debugOrigin != null) {
                require(Regex("http://(10\\.0\\.2\\.2|127\\.0\\.0\\.1):\\d{1,5}").matches(debugOrigin))
                buildConfigField("String", "ORIGIN", "\"$debugOrigin\"")
            }

            val signingPath = providers.environmentVariable("FITSTARS_TV_KEYSTORE").orNull
            if (signingPath != null) {
                signingConfigs.create("production") {
                    storeFile = file(signingPath)
                    storePassword = providers.environmentVariable("FITSTARS_TV_STORE_PASSWORD").get()
                    keyAlias = providers.environmentVariable("FITSTARS_TV_KEY_ALIAS").get()
                    keyPassword = providers.environmentVariable("FITSTARS_TV_KEY_PASSWORD").get()
                }
                buildTypes.getByName("release").signingConfig = signingConfigs.getByName("production")
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions {
        unitTests.all {
            it.systemProperty("tv.contract", rootProject.file("../server/tv_contract.json").absolutePath)
        }
    }
}

kotlin {
    jvmToolchain(17)
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.tv:tv-material:1.0.0")
    implementation("androidx.media3:media3-exoplayer:1.5.1")
    implementation("androidx.media3:media3-ui:1.5.1")
    implementation("androidx.media3:media3-datasource:1.5.1")
    implementation("androidx.media3:media3-database:1.5.1")
    implementation("androidx.security:security-crypto:1.1.0-alpha06")
    implementation("com.google.zxing:core:3.5.3")
    implementation("io.coil-kt:coil-compose:2.7.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    testImplementation("junit:junit:4.13.2")
}
