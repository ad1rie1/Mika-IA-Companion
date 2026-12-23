package fr.qwartz.mika.avatar3d

import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.webkit.WebMessage
import android.webkit.WebMessagePort
import android.webkit.WebView
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.LifecycleResumeEffect
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.put
import java.io.IOException

/** Le VRM libre suit l'atelier dans une WebView locale. La fenêtre, la saisie et l'horloge restent dans Compose. */
@Composable
internal fun PortableAvatar(
    profile: String?, state: Avatar3DState, wave: Boolean, nod: Boolean, typing: Int,
    speech: List<Utterance>, reading: ReadingCue?, dimmed: Boolean, framing: Framing,
    finger: PetFinger?, modifier: Modifier, onGone: () -> Unit,
) {
    var view by remember { mutableStateOf<WebView?>(null) }
    var port by remember { mutableStateOf<WebMessagePort?>(null) }
    var generation by remember { mutableIntStateOf(0) }
    var resumed by remember { mutableStateOf(false) }
    val touching by rememberUpdatedState(finger)
    val fail by rememberUpdatedState(onGone)
    fun send(text: String) {
        try {
            port?.postMessage(WebMessage(text))
        } catch (_: IllegalStateException) {
            fail()
        }
    }

    fun attach(web: WebView) {
        if (view !== web || port != null) return
        val channel = web.createWebMessageChannel()
        port = channel[0]
        channel[0].setWebMessageCallback(object : WebMessagePort.WebMessageCallback() {
            override fun onMessage(source: WebMessagePort, message: WebMessage) {
                if (port !== channel[0]) return
                when (val event = AvatarEvent.read(message.data)) {
                    AvatarEvent.Ready -> generation++
                    AvatarEvent.Failed -> fail()
                    is AvatarEvent.Head -> touching?.head = event.head
                    is AvatarEvent.Petted -> if (resumed) touching?.ended(event.seconds)
                    null -> Unit
                }
            }
        })
        web.postWebMessage(WebMessage("mika-avatar", arrayOf(channel[1])), Uri.parse(AVATAR_PAGE).buildUpon().path("").build())
    }
    Box(modifier, contentAlignment = Alignment.Center) {
        AndroidView<View>(
            factory = { context ->
                try {
                    object : WebView(context) {
                        // Les gestes restent à AvatarWindow, y compris les appuis longs et le glissement.
                        override fun dispatchTouchEvent(event: MotionEvent) = false
                    }.apply {
                        layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                        isFocusable = false
                        isFocusableInTouchMode = false
                        isLongClickable = false
                        isVerticalScrollBarEnabled = false
                        isHorizontalScrollBarEnabled = false
                        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                        setBackgroundColor(Color.TRANSPARENT)
                        settings.avatarOnly()
                        webViewClient = AvatarResources(context, ::attach) { if (view === this) fail() }
                        view = this
                        loadUrl(AVATAR_PAGE)
                    }
                } catch (_: RuntimeException) {
                    View(context).also { it.post { fail() } }
                }
            },
            onRelease = { widget ->
                if (widget is WebView) {
                    val previous = port
                    port = null
                    view = null
                    previous?.close()
                    touching?.head = null
                    widget.destroy()
                }
            },
            modifier = Modifier.fillMaxSize(),
        )
        if (generation == 0 && resumed) {
            CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
        }
    }
    LifecycleResumeEffect(view) {
        view?.onResume()
        resumed = true
        onPauseOrDispose {
            resumed = false
            send(avatarMessage("rate") { put("fps", 0) })
            view?.onPause()
        }
    }
    LaunchedEffect(port, profile, framing) {
        send(avatarMessage("profile") {
            put("value", profile)
            put("full", framing == Framing.FULL)
        })
    }
    LaunchedEffect(generation, resumed) {
        if (generation == 0 && resumed) {
            delay(25_000)
            fail()
        }
    }
    if (generation == 0 || !resumed) return

    val saving = rememberPowerSaving()
    val asleep = state.sleepPhase != "awake"
    // Ce lecteur, plus lourd, n'a jamais toutes ses images : elle n'y est jamais « vive » ([Pace]).
    LaunchedEffect(generation, asleep, dimmed, saving) {
        send(avatarMessage("rate") { put("fps", Pace.fps(lively = false, asleep, dimmed, saving)) })
    }
    LaunchedEffect(generation, state.sleepPhase, state.energy, state.replyPending) {
        send(avatarMessage("state") {
            put("sleep", state.sleepPhase)
            put("energy", state.energy)
            put("pending", state.replyPending)
        })
    }
    LaunchedEffect(generation, state.emotion, state.intensity, state.moodAtMs, state.blend) { send(moodMessage(state)) }
    LaunchedEffect(generation, wave || nod) {
        if (wave || nod) send(avatarMessage("greet") { put("value", if (wave) "wave" else "nod") })
    }
    LaunchedEffect(generation, typing) { if (typing > 0) send(avatarMessage("listen")) }
    LaunchedEffect(generation, reading) {
        if (reading != null) send(avatarMessage("read") { put("seconds", reading.seconds) })
    }
    LaunchedEffect(generation, speech) {
        // Une seule bulle à la fois sur le canal. Toucher la bulle annule immédiatement cette attente.
        while (isActive) {
            val now = System.nanoTime()
            send(speechMessage(speech, now))
            val next = speech.flatMap { listOf(it.startNanos, it.endNanos) }.filter { it > now }.minOrNull() ?: break
            delay((next - now) / 1_000_000 + 1)
        }
    }
    DisposableEffect(generation, finger) {
        if (finger != null) finger.onTouch = { send(handMessage(finger.take())) }
        onDispose {
            finger?.onTouch = null
            send(handMessage(null))
        }
    }
}

/** Sur un appareil sans WebGL et sans GLB privé, garder la miniature de la VRM libre. */
@Composable
internal fun PortablePortrait(modifier: Modifier) {
    val context = LocalContext.current
    val image by produceState<ImageBitmap?>(null, context) {
        value = withContext(Dispatchers.IO) {
            try {
                context.assets.open("avatar3d/portable/portrait").use {
                    BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = 4 })?.asImageBitmap()
                }
            } catch (_: IOException) {
                null
            }
        }
    }
    image?.let { Image(it, contentDescription = null, modifier = modifier, contentScale = ContentScale.Crop) }
}
