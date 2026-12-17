package fr.qwartz.mika.avatar3d

import android.annotation.SuppressLint
import android.content.Context
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream
import java.util.zip.GZIPInputStream

private const val ORIGIN = "https://appassets.androidplatform.net"
internal const val AVATAR_PAGE = "$ORIGIN/avatar/index.html"
private const val SCRIPT = "$ORIGIN/avatar/mobile.js"
private const val MODEL = "$ORIGIN/ext/models/mika-libre.vrm"
private const val MOTIONS = "$ORIGIN/ext/motions/"
private val clip = Regex("[a-z][a-z0-9_]{0,63}\\.json\\.gz")

internal data class AvatarAsset(val path: String, val mime: String) {
    /** Le conditionnement Android peut avoir déjà décompressé le mouvement et enlevé son suffixe. */
    fun open(asset: (String) -> InputStream): InputStream {
        if (!path.endsWith(".json.gz")) return asset(path)
        val compressed = try {
            asset(path)
        } catch (_: FileNotFoundException) {
            return asset(path.removeSuffix(".gz"))
        }
        try {
            return GZIPInputStream(compressed)
        } catch (error: IOException) {
            compressed.close()
            throw error
        }
    }
}

/** Comparer l'adresse entière sans décoder de chemin. Seul le nom du clip est variable. */
internal fun avatarAsset(method: String, url: String, mainFrame: Boolean): AvatarAsset? {
    if (method != "GET" || mainFrame != (url == AVATAR_PAGE)) return null
    return when (url) {
        AVATAR_PAGE -> AvatarAsset("avatar3d/portable/index.html", "text/html")
        SCRIPT -> AvatarAsset("avatar3d/portable/mobile.js", "application/javascript")
        MODEL -> AvatarAsset("avatar3d/portable/mika-libre.vrm", "model/gltf-binary")
        "$ORIGIN/ext/animations/manifest.json" -> AvatarAsset("avatar3d/manifest.json", "application/json")
        else -> {
            if (!url.startsWith(MOTIONS)) return null
            val name = url.substring(MOTIONS.length)
            if (clip.matches(name)) AvatarAsset("avatar3d/motions/$name", "application/json") else null
        }
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Suppress("DEPRECATION")
internal fun WebSettings.avatarOnly() {
    javaScriptEnabled = true
    javaScriptCanOpenWindowsAutomatically = false
    allowContentAccess = false
    allowFileAccess = false
    allowFileAccessFromFileURLs = false
    allowUniversalAccessFromFileURLs = false
    blockNetworkLoads = true
    mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
    cacheMode = WebSettings.LOAD_NO_CACHE
    domStorageEnabled = false
    databaseEnabled = false
    setGeolocationEnabled(false)
    setSupportMultipleWindows(false)
    setSupportZoom(false)
    builtInZoomControls = false
    displayZoomControls = false
    mediaPlaybackRequiresUserGesture = true
    textZoom = 100
}

// Les textures intégrées au modèle passent par des URL blob: internes à Chromium.
private val headers = mapOf(
    "Cache-Control" to "no-store",
    "X-Content-Type-Options" to "nosniff",
    "Cross-Origin-Resource-Policy" to "same-origin",
    "Content-Security-Policy" to "default-src 'none'; script-src $SCRIPT; style-src 'unsafe-inline'; " +
        "connect-src 'self' blob:; img-src blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
)

/** La seule page du modèle animé, chargée depuis l'APK. Une réponse nulle autoriserait une requête réseau. */
internal class AvatarResources(
    context: Context,
    private val onLoaded: (WebView) -> Unit,
    private val onGone: () -> Unit,
) : WebViewClient() {
    private val assets = context.assets
    private var loaded = false
    private var gone = false

    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = true

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val asset = avatarAsset(request.method, request.url.toString(), request.isForMainFrame)
        if (asset != null) {
            try {
                val data = asset.open { assets.open(it) }
                val encoding = if (asset.mime == "model/gltf-binary") null else "utf-8"
                return WebResourceResponse(asset.mime, encoding, 200, "OK", headers, data)
            } catch (_: IOException) {
                // Une ressource absente reste locale. Le lecteur sait se passer d'un geste manquant.
            }
        }
        if (request.essential()) view.post { fail() }
        return WebResourceResponse("text/plain", "utf-8", 404, "Not Found", headers, "".byteInputStream())
    }

    override fun onPageFinished(view: WebView, url: String) {
        if (!loaded && !gone && url == AVATAR_PAGE && view.url == AVATAR_PAGE) {
            loaded = true
            onLoaded(view)
        }
    }

    override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
        if (request.essential()) fail()
    }

    override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
        fail()
        return true
    }

    private fun WebResourceRequest.essential() = isForMainFrame || url.toString() == SCRIPT || url.toString() == MODEL

    private fun fail() {
        if (gone) return
        gone = true
        onGone()
    }
}
