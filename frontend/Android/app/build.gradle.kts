import com.android.build.api.variant.ResValue
import groovy.json.JsonSlurper

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
    alias(libs.plugins.room)
}

android {
    namespace = "fr.qwartz.mika"
    compileSdk = 37

    defaultConfig {
        applicationId = "fr.qwartz.mika"
        minSdk = 29
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // Filament et la carte embarquent leurs bibliothèques par architecture : celle des téléphones suffit.
        // L'émulateur (x86_64) a la sienne en débogage, et en release avec `-Pemulateur`.
        ndk { abiFilters += "arm64-v8a" }
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            ndk { abiFilters += "x86_64" }
            resValue("string", "app_name", "Mika (dev)")
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            resValue("string", "app_name", "Mika")
            // Signée avec la clé de débogage : installable directement, rien n'est publié.
            signingConfig = signingConfigs.getByName("debug")
            if (providers.gradleProperty("emulateur").isPresent) ndk { abiFilters += "x86_64" }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
        resValues = true
    }

    androidResources {
        // Le modèle 3D reste tel quel dans l'APK : il se lit sur place, sans copie en mémoire (`readAvatarGlb`).
        noCompress += "glb"
        // Les textes des bibliothèques dans les deux langues de l'app (ADR 0381), pas dans quatre-vingts.
        localeFilters += listOf("fr", "en")
    }

    // l'app choisit sa langue (celle du serveur, ADR 0381) : un paquet découpé par langue n'embarquerait que celle du téléphone
    bundle { language { enableSplit = false } }
    lint {
        // Timber n'arrive qu'avec MapLibre (sa dépendance) : l'app écrit par `core/Logger`, la remarque n'a pas d'objet.
        disable += "LogNotTimber"
    }

    testOptions {
        unitTests {
            // Le cœur est du Kotlin pur ; ce filet évite qu'un Log oublié fasse échouer un test JVM.
            isReturnDefaultValues = true
            all {
                it.maxParallelForks = 1
                it.maxHeapSize = "768m"
            }
        }
    }
}

room {
    schemaDirectory("$projectDir/schemas")
}

// Les mouvements de l'atelier (os seuls, versionnés) et le manifeste des animations, tous deux dans frontend/Assets,
// copiés dans les assets de l'app à chaque construction — jamais une seconde copie à tenir à jour.
val avatarMotions = layout.buildDirectory.dir("generated/avatarMotions")
val copyAvatarMotions by tasks.registering(Copy::class) {
    into(avatarMotions.map { it.dir("avatar3d") })
    from(rootProject.file("../Assets/atelier/motions")) {
        include("*.json.gz")
        into("motions")
    }
    // Le manifeste des animations : poids, durées, humeur des clips — une seule source.
    from(rootProject.file("../Assets/animations/manifest.json"))
}
android.sourceSets.getByName("main").assets.srcDir(avatarMotions.get().asFile)

// Lecteur hors ligne du VRM 1.0, composé uniquement du code de rendu et du modèle libre.
// Les deux lecteurs (Filament et WebGL) partagent les mêmes fichiers de mouvements.
val portableAvatar = layout.buildDirectory.dir("generated/portableAvatar")
val buildPortableAvatar by tasks.registering(Exec::class) {
    val web = rootProject.file("../Web")
    val dest = portableAvatar.get().dir("avatar3d/portable").asFile
    inputs.files(fileTree(web.resolve("src")) {
        include("mika/**/*.ts", "appearance/**/*.ts")
        exclude("**/*.test.ts")
    })
    inputs.files(web.resolve("tools/buildMobileAvatar.mjs"), web.resolve("package-lock.json"),
        rootProject.file("../Assets/models/mika-libre.vrm"))
    outputs.dir(dest)
    workingDir(web)
    commandLine("node", "tools/buildMobileAvatar.mjs", dest.absolutePath)
    doFirst {
        check(web.resolve("node_modules/vite/package.json").isFile) {
            "Exécute npm ci dans frontend/Web pour préparer le lecteur d’apparence."
        }
    }
}
android.sourceSets.getByName("main").assets.srcDir(portableAvatar.get().asFile)
tasks.named("preBuild") { dependsOn(copyAvatarMotions, buildPortableAvatar) }

// Les notifications app fermée passent par Firebase (ADR 0077). Le fichier google-services.json du projet Firebase
// (non versionné, à poser dans app/) donne à chaque variante ses identifiants, en ressources que FirebaseInitProvider
// lit au démarrage — ce que fait le greffon com.google.gms.google-services, sans lui. Sans le fichier, ou sans
// l'identifiant de la variante (fr.qwartz.mika, fr.qwartz.mika.debug), l'app se construit et marche : elle ne reçoit
// simplement que ce qu'elle trouve en s'ouvrant, et le dit dans ses paramètres.
val googleServices: File = file("google-services.json")

@Suppress("UNCHECKED_CAST")
fun firebaseValues(json: File, applicationId: String): Map<String, String>? {
    if (!json.isFile) return null
    val root = JsonSlurper().parse(json) as Map<String, Any?>
    val project = root["project_info"] as? Map<String, Any?> ?: return null
    val client = (root["client"] as? List<Map<String, Any?>>).orEmpty().firstOrNull { c ->
        val info = c["client_info"] as? Map<String, Any?>
        (info?.get("android_client_info") as? Map<String, Any?>)?.get("package_name") == applicationId
    } ?: return null
    val appId = (client["client_info"] as Map<String, Any?>)["mobilesdk_app_id"] as? String ?: return null
    val apiKey = (client["api_key"] as? List<Map<String, Any?>>)?.firstOrNull()?.get("current_key") as? String
        ?: return null
    return listOfNotNull(
        "google_app_id" to appId,
        "google_api_key" to apiKey,
        "gcm_defaultSenderId" to (project["project_number"] as? String ?: return null),
        "project_id" to (project["project_id"] as? String ?: return null),
        (project["storage_bucket"] as? String)?.let { "google_storage_bucket" to it },
    ).toMap()
}

androidComponents {
    onVariants { variant ->
        val values = firebaseValues(googleServices, variant.applicationId.get())
        if (values == null) {
            logger.lifecycle("Firebase : pas d'identifiants pour ${variant.applicationId.get()} (app/google-services.json) " +
                "— construite sans notifications app fermée.")
        }
        values?.forEach { (name, value) ->
            variant.resValues.put(variant.makeResValueKey("string", name), ResValue(value, "Firebase (ADR 0077)"))
        }
    }
}

dependencies {
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.foundation)
    implementation(libs.compose.material3)
    implementation(libs.compose.ui.tooling.preview)
    debugImplementation(libs.compose.ui.tooling)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.process)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.okhttp)
    implementation(libs.filament.android)
    implementation(libs.filament.gltfio)
    implementation(libs.filament.utils)
    implementation(libs.room.runtime)
    implementation(libs.room.ktx)
    ksp(libs.room.compiler)
    implementation(libs.datastore.preferences)
    // Les vignettes et la visionneuse des images de Mika, avec le client HTTP authentifié de l'app.
    implementation(libs.coil.compose)
    implementation(libs.coil.network.okhttp)
    // Les notifications app fermée (ADR 0077) : des messages de données Firebase, chiffrés par le serveur.
    implementation(platform(libs.firebase.bom))
    implementation(libs.firebase.messaging)
    // La vraie carte (ADR 0193, 0235) : MapLibre Native sur le fond, les polices et les icônes de ce serveur seul (le
    // client HTTP de l'app, `MapKit` dans `ui/map/MapBase.kt`) ; sans télémétrie, sans tuiles par défaut.
    implementation(libs.maplibre.android)
    // La carte dans la voiture (ADR 0383) : les gabarits d'Android Auto (`car/`), projetés depuis ce téléphone.
    implementation(libs.androidx.car.app)
    implementation(libs.androidx.car.app.projected)
    // Pour voir ces gabarits sur un émulateur de voiture, dans le vrai hôte de Google (`docs/voiture.md`).
    debugImplementation(libs.androidx.car.app.automotive)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.okhttp.mockwebserver3)

    // Instrumentés (émulateur) : Room en mémoire et écrans Compose.
    androidTestImplementation(platform(libs.compose.bom))
    androidTestImplementation(libs.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.ext.junit)
    androidTestImplementation(libs.kotlinx.coroutines.test)
    debugImplementation(libs.compose.ui.test.manifest)
}
