package fr.qwartz.mika.ui.servers

import android.annotation.SuppressLint
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.KeyCharacterMap
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.BaseInputConnection
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputConnection
import android.view.inputmethod.InputMethodManager
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.graphics.toColorInt
import fr.qwartz.mika.data.moi.servers.TermKey
import kotlinx.serialization.json.JsonPrimitive
import java.io.IOException

/*
 * L'écran d'un terminal : xterm.js dans une WebView fermée (`assets/terminal/`), et la saisie, native. La page ne prend
 * aucune frappe (xterm `disableStdin`) : [TermInputView] les reçoit du clavier du téléphone ou d'un clavier physique,
 * l'écran les envoie au serveur. La WebView ne charge que ses propres fichiers, servis par l'app sous une adresse https
 * fictive (le `'self'` de sa politique de contenu) ; tout le reste, réseau compris, lui est refusé, et elle ne navigue
 * jamais. xterm.js plutôt qu'un rendu natif : c'est l'émulateur du client web (les mêmes séquences, les mêmes couleurs),
 * et le seul qui rejoue fidèlement vim, htop ou une barre de progression.
 */

/** Ce que la page dit à l'app (sur le fil principal). */
internal interface TermHost {
    fun onReady()
    fun onSize(cols: Int, rows: Int)
    fun onModes(appCursor: Boolean)
    fun onTap()
}

/** Ce que l'app fait de la page : y écrire, la remettre à zéro, (le lecteur) lui donner la taille enregistrée. */
internal class TermPage {
    var view: WebView? = null

    /** La page est prête (son `ready`) : ce qu'on y écrit avant se perdrait. */
    var ready = false

    fun write(s: String) {
        val v = view ?: return
        if (s.isEmpty() || !ready) return
        var i = 0
        while (i < s.length) {
            var end = minOf(s.length, i + CHUNK)
            // jamais au milieu d'une paire de substitution
            if (end < s.length && Character.isHighSurrogate(s[end - 1])) end--
            v.evaluateJavascript("window.mika&&mika.write(${JsonPrimitive(s.substring(i, end))})", null)
            i = end
        }
    }

    fun reset() {
        if (ready) view?.evaluateJavascript("window.mika&&mika.reset()", null)
    }

    fun resize(cols: Int, rows: Int) {
        if (ready) view?.evaluateJavascript("window.mika&&mika.resize($cols,$rows)", null)
    }

    fun bottom() {
        if (ready) view?.evaluateJavascript("window.mika&&mika.bottom()", null)
    }

    companion object {
        /** Une écriture en morceaux de cette taille (un `evaluateJavascript` géant gèle la page). */
        const val CHUNK = 32_000
    }
}

/** L'adresse fictive sous laquelle l'app sert la page (aucune requête ne part). */
private const val ASSET_HOST = "appassets.androidplatform.net"
private const val ASSET_DIR = "terminal/"
internal const val TERM_PAGE = "https://$ASSET_HOST/${ASSET_DIR}terminal.html"

/**
 * La WebView du terminal. [replay] : l'écran d'une session enregistrée (`#lecteur`). [onGone] : son moteur de rendu est
 * tombé (l'écran le dit, l'app reste debout).
 */
@SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
@Composable
internal fun TermWeb(page: TermPage, host: TermHost, replay: Boolean, onGone: () -> Unit, modifier: Modifier = Modifier) {
    AndroidView(
        factory = { ctx ->
            try {
                WebView(ctx).apply {
                    layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                    setBackgroundColor("#0E1016".toColorInt())
                    isVerticalScrollBarEnabled = false
                    isHorizontalScrollBarEnabled = false
                    isFocusable = false
                    isFocusableInTouchMode = false
                    isLongClickable = false
                    setOnLongClickListener { true }
                    settings.closed()
                    webViewClient = TermClient(ctx, onGone)
                    addJavascriptInterface(Bridge(host, page), "MikaTerm")
                    page.view = this
                    page.ready = false
                    loadUrl(if (replay) "$TERM_PAGE#lecteur" else TERM_PAGE)
                }
            } catch (_: RuntimeException) {
                // pas de WebView sur l'appareil (mise à jour en cours, désactivée) : dit après la composition
                View(ctx).also { it.post(onGone) }
            }
        },
        onRelease = { v ->
            if (v is WebView) {
                if (page.view === v) {
                    page.view = null
                    page.ready = false
                }
                v.stopLoading()
                v.removeJavascriptInterface("MikaTerm")
                v.destroy()
            }
        },
        modifier = modifier,
    )
}

/** Ce que la WebView permet : ses scripts à elle (xterm.js, servi par l'app), rien d'autre (ni fichiers, ni stockage,
 *  ni fenêtres) ; elle ne charge que ses propres fichiers, sans réseau ni navigation. */
@SuppressLint("SetJavaScriptEnabled")
private fun WebSettings.closed() {
    javaScriptEnabled = true
    javaScriptCanOpenWindowsAutomatically = false
    allowFileAccess = false
    allowContentAccess = false
    domStorageEnabled = false
    databaseEnabled = false
    setGeolocationEnabled(false)
    setSupportMultipleWindows(false)
    setSupportZoom(false)
    builtInZoomControls = false
    displayZoomControls = false
    mediaPlaybackRequiresUserGesture = true
    cacheMode = WebSettings.LOAD_NO_CACHE
    textZoom = 100
}

/** Le pont : la page l'appelle sur son fil à elle ; tout repasse sur le fil principal. */
private class Bridge(private val host: TermHost, private val page: TermPage) {
    private val main = Handler(Looper.getMainLooper())

    @JavascriptInterface
    fun ready() {
        main.post {
            page.ready = true
            host.onReady()
        }
    }

    @JavascriptInterface
    fun size(cols: Int, rows: Int) {
        main.post { host.onSize(cols, rows) }
    }

    @JavascriptInterface
    fun modes(appCursor: Boolean) {
        main.post { host.onModes(appCursor) }
    }

    @JavascriptInterface
    fun tap() {
        main.post { host.onTap() }
    }
}

/** Sert les fichiers de la page depuis l'app ; refuse tout le reste ; ne navigue jamais. */
private class TermClient(private val context: Context, private val onGone: () -> Unit) : WebViewClient() {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val url = request.url
        val path = url.path.orEmpty().removePrefix("/")
        if (url.scheme == "https" && url.host == ASSET_HOST && path.startsWith(ASSET_DIR) && !path.contains("..")) {
            val name = path.removePrefix(ASSET_DIR)
            if (name.matches(Regex("[A-Za-z0-9._-]+"))) {
                try {
                    return WebResourceResponse(mimeOf(name), "utf-8", context.assets.open(ASSET_DIR + name))
                } catch (_: IOException) {
                    // pas là : refusé comme le reste
                }
            }
        }
        return WebResourceResponse("text/plain", "utf-8", 404, "Not Found", emptyMap(), null)
    }

    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = true

    override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
        onGone()
        return true
    }

    private fun mimeOf(name: String): String = when (name.substringAfterLast('.')) {
        "html" -> "text/html"
        "js" -> "application/javascript"
        "css" -> "text/css"
        else -> "text/plain"
    }
}

// ── La saisie ───────────────────────────────────────────────────────────

/**
 * Ce qu'on tape au terminal, du clavier du téléphone ou d'un clavier physique : du texte ([onText]) ou une touche
 * spéciale ([onKey]). Le clavier du téléphone est celui d'un mot de passe visible : ni suggestions, ni correction, ni
 * apprentissage des mots (une commande tapée n'entre pas dans son dictionnaire). Un clavier qui compose quand même
 * (certains le font) est suivi : ce qu'il réécrit part en effacements puis en texte, comme dans un vrai terminal.
 */
internal class TermInputView(context: Context) : View(context) {
    var onText: (String) -> Unit = {}
    var onKey: (TermKey, ctrl: Boolean, alt: Boolean) -> Unit = { _, _, _ -> }

    init {
        isFocusable = true
        isFocusableInTouchMode = true
    }

    override fun onCheckIsTextEditor(): Boolean = true

    override fun onCreateInputConnection(out: EditorInfo): InputConnection {
        out.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        out.imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI or EditorInfo.IME_FLAG_NO_FULLSCREEN or EditorInfo.IME_ACTION_NONE or
            EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
        out.initialSelStart = 0
        out.initialSelEnd = 0
        return Connection()
    }

    fun showKeyboard() {
        requestFocus()
        context.getSystemService(InputMethodManager::class.java)?.showSoftInput(this, 0)
    }

    fun hideKeyboard() {
        context.getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(windowToken, 0)
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean = key(event) || super.onKeyDown(keyCode, event)

    /** Une touche : une spéciale, sinon son caractère. */
    private fun key(event: KeyEvent): Boolean {
        val special = when (event.keyCode) {
            KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER -> TermKey.ENTER
            KeyEvent.KEYCODE_DEL -> TermKey.BACKSPACE
            KeyEvent.KEYCODE_FORWARD_DEL -> TermKey.DELETE
            KeyEvent.KEYCODE_TAB -> TermKey.TAB
            KeyEvent.KEYCODE_ESCAPE -> TermKey.ESC
            KeyEvent.KEYCODE_DPAD_UP -> TermKey.UP
            KeyEvent.KEYCODE_DPAD_DOWN -> TermKey.DOWN
            KeyEvent.KEYCODE_DPAD_LEFT -> TermKey.LEFT
            KeyEvent.KEYCODE_DPAD_RIGHT -> TermKey.RIGHT
            KeyEvent.KEYCODE_MOVE_HOME -> TermKey.HOME
            KeyEvent.KEYCODE_MOVE_END -> TermKey.END
            KeyEvent.KEYCODE_PAGE_UP -> TermKey.PAGE_UP
            KeyEvent.KEYCODE_PAGE_DOWN -> TermKey.PAGE_DOWN
            KeyEvent.KEYCODE_INSERT -> TermKey.INSERT
            else -> null
        }
        if (special != null) {
            onKey(special, event.isCtrlPressed, event.isAltPressed)
            return true
        }
        val ch = event.getUnicodeChar(event.metaState and (KeyEvent.META_CTRL_MASK or KeyEvent.META_ALT_MASK).inv())
        if (ch == 0 || ch and COMBINING != 0) return false
        val s = String(Character.toChars(ch))
        when {
            event.isCtrlPressed || event.isAltPressed -> onCtrlAlt(s, event.isCtrlPressed, event.isAltPressed)
            else -> onText(s)
        }
        return true
    }

    /** Ctrl ou Alt d'un clavier physique, sur un caractère. */
    var onCtrlAlt: (String, ctrl: Boolean, alt: Boolean) -> Unit = { s, _, _ -> onText(s) }

    private inner class Connection : BaseInputConnection(this, false) {
        /** Ce que le clavier compose encore (déjà envoyé au shell). */
        private var composing = ""

        private fun replace(next: String) {
            val keep = composing.commonPrefixWith(next).length
            repeat(composing.length - keep) { onKey(TermKey.BACKSPACE, false, false) }
            val added = next.substring(keep)
            if (added.isNotEmpty()) onText(added)
            composing = next
        }

        override fun commitText(text: CharSequence?, newCursorPosition: Int): Boolean {
            replace(text?.toString().orEmpty())
            composing = ""
            return true
        }

        override fun setComposingText(text: CharSequence?, newCursorPosition: Int): Boolean {
            replace(text?.toString().orEmpty())
            return true
        }

        override fun finishComposingText(): Boolean {
            composing = ""
            return true
        }

        override fun deleteSurroundingText(beforeLength: Int, afterLength: Int): Boolean {
            repeat(beforeLength.coerceIn(0, MAX_DELETE)) { onKey(TermKey.BACKSPACE, false, false) }
            repeat(afterLength.coerceIn(0, MAX_DELETE)) { onKey(TermKey.DELETE, false, false) }
            return true
        }

        override fun sendKeyEvent(event: KeyEvent): Boolean {
            if (event.action == KeyEvent.ACTION_DOWN) key(event)
            return true
        }
    }

    private companion object {
        /** Un effacement demandé d'un coup, borné (un clavier qui effacerait « tout »). */
        const val MAX_DELETE = 256
        const val COMBINING = KeyCharacterMap.COMBINING_ACCENT
    }
}

/** Le champ invisible qui tient la saisie (il prend le focus, pas la place). */
@Composable
internal fun TermInput(onCreated: (TermInputView) -> Unit, modifier: Modifier = Modifier) {
    AndroidView(factory = { ctx -> TermInputView(ctx).also(onCreated) }, modifier = modifier)
}
