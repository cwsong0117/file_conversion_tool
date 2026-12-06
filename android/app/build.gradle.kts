import com.android.build.api.variant.BuildConfigField
import java.util.Properties
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Release signing: android/keystore.properties (not in version control) points at the keystore.
val keystoreProps = Properties().apply {
    val f = rootProject.file("keystore.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}

fun String.asBuildConfigString() = "\"${replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r")}\""

val testAdPublisher = "ca-app-pub-3940256099942544"
val adsTestMode = providers.gradleProperty("ADS_TEST_MODE").orElse("false").get().toBoolean()
val adMobAppId = providers.gradleProperty("ADMOB_APP_ID").orElse("").get().trim()
val adMobBannerId = providers.gradleProperty("ADMOB_BANNER_ID").orElse("").get().trim()
val adMobPublisher = adMobAppId.substringBefore('~')
val hasProductionIds = adMobAppId.matches(Regex("ca-app-pub-\\d{16}~\\d{10}")) &&
    adMobBannerId.matches(Regex("ca-app-pub-\\d{16}/\\d{10}")) &&
    adMobBannerId.substringBefore('/') == adMobPublisher && adMobPublisher != testAdPublisher

// WEBSITE_ADDRESS (gradle.properties) is the website the Play edition reads its sponsor message, privacy
// policy and ad-report page from; a -P value for one of the three URLs overrides that page.
val websiteAddress = providers.gradleProperty("WEBSITE_ADDRESS").orElse("").get().trim()
    .removePrefix("https://").removePrefix("http://").trimEnd('/')
val websitePages = linkedMapOf(
    "SPONSOR_CONFIG_URL" to "sponsor.json",
    "PRIVACY_POLICY_URL" to "privacy.html",
    "AD_REPORT_URL" to "report-ad.html",
)

android {
    namespace = "com.fileconversiontool.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.fileconversiontool.app"
        minSdk = 29
        targetSdk = 36
        versionCode = 8
        versionName = "1.6.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (keystoreProps.getProperty("storeFile") != null) {
            create("release") {
                storeFile = rootProject.file(keystoreProps.getProperty("storeFile"))
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
        }
    }

    flavorDimensions += "distribution"
    productFlavors {
        create("offline") {
            dimension = "distribution"
            signingConfig = signingConfigs.getByName("debug")
        }
        create("play") {
            dimension = "distribution"
            for ((key, page) in websitePages) {
                val value = providers.gradleProperty(key).orElse("").get().trim()
                    .ifEmpty { if (websiteAddress.isEmpty()) "" else "https://$websiteAddress/$page" }
                buildConfigField("String", key, value.asBuildConfigString())
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        resources {
            excludes += setOf("/META-INF/{AL2.0,LGPL2.1}", "/META-INF/*.kotlin_module")
        }
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

androidComponents {
    onVariants(selector().withFlavor("distribution" to "play")) { variant ->
        val useTestAds = variant.buildType == "debug" && adsTestMode
        val useProductionAds = variant.buildType == "release" && hasProductionIds
        val appId = when {
            useTestAds -> "$testAdPublisher~3347511713"
            useProductionAds -> adMobAppId
            else -> ""
        }
        val bannerId = when {
            useTestAds -> "$testAdPublisher/9214589741"
            useProductionAds -> adMobBannerId
            else -> ""
        }
        variant.manifestPlaceholders.put("admobAppId", appId)
        // buildConfigFields is only null when buildFeatures.buildConfig is off; it is on above
        val fields = checkNotNull(variant.buildConfigFields) { "buildConfig must stay enabled for the play flavor" }
        fields.put("ADMOB_APP_ID", BuildConfigField("String", appId.asBuildConfigString(), null))
        fields.put("ADMOB_BANNER_ID", BuildConfigField("String", bannerId.asBuildConfigString(), null))
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    add("playImplementation", "com.google.android.libraries.ads.mobile.sdk:ads-mobile-sdk:1.7.0")
    add("playImplementation", "com.google.android.ump:user-messaging-platform:4.0.0")

    val composeBom = platform("androidx.compose:compose-bom:2025.10.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.11.0")
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.4")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.4")
    implementation("androidx.exifinterface:exifinterface:1.4.2")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")

    // PDF editor: load / annotate / stamp / save PDFs (Apache-2.0). Pages are shown by Android's own PdfRenderer.
    implementation("com.tom-roush:pdfbox-android:2.0.27.0")

    // Camera document / ID scanning with automatic edge detection (runs inside Google Play services)
    implementation("com.google.android.gms:play-services-mlkit-document-scanner:16.0.0")

    // Audio / video conversion with the device's hardware codecs
    implementation("androidx.media3:media3-transformer:1.8.0")
    implementation("androidx.media3:media3-common:1.8.0")

    debugImplementation("androidx.compose.ui:ui-tooling")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303") // real org.json for JVM tests (the Android one is a stub there)
    androidTestImplementation("junit:junit:4.13.2")
    androidTestImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test:core:1.7.0")
    // Compose UI tests: real touch gestures (pinch zoom, page swipes, dragging objects) on the editor's page view
    androidTestImplementation(composeBom)
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.espresso:espresso-core:3.7.0") // older Espresso fails on Android 16+
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
