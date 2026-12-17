package fr.qwartz.mika.avatar3d

import android.content.Context
import android.view.TextureView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.LifecycleResumeEffect
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Où l'app range le VRM préparé (`frontend/Android/tools/vrm_mobile.py`), s'il a été construit avec. */
const val AVATAR_GLB = "avatar3d/mika.glb"

/** Le GLB des assets, dans un tampon direct (ce que gltfio lit) ; `null` s'il n'y est pas. */
fun readAvatarGlb(context: Context): ByteBuffer? = try {
    context.assets.open(AVATAR_GLB).use { input ->
        val bytes = input.readBytes()
        ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).put(bytes).also { it.flip() }
    }
} catch (_: IOException) {
    null
}

/**
 * La vue 3D de Mika. Le modèle se charge hors du fil principal ; l'image ne tourne que quand l'écran est au premier
 * plan (une vue cachée ne coûte rien). [onSurface] reçoit la surface une fois créée, pour y brancher l'animation ;
 * [framing] : ce que l'objectif cadre.
 */
@Composable
fun Avatar3D(modifier: Modifier = Modifier, framing: Framing = Framing.FULL, onSurface: (AvatarSurface) -> Unit = {}) {
    var surface by remember { mutableStateOf<AvatarSurface?>(null) }
    val scope = rememberCoroutineScope()
    AndroidView(
        factory = { ctx ->
            TextureView(ctx).also { tv ->
                val s = AvatarSurface(ctx, tv)
                surface = s
                onSurface(s)
                scope.launch {
                    val glb = withContext(Dispatchers.IO) { readAvatarGlb(ctx) } ?: return@launch
                    s.load(glb)
                }
            }
        },
        modifier = modifier,
    )
    LaunchedEffect(surface, framing) { surface?.framing = framing }
    LifecycleResumeEffect(surface) {
        surface?.start()
        onPauseOrDispose { surface?.stop() }
    }
    DisposableEffect(Unit) {
        onDispose { surface?.destroy() }
    }
}

/** La personne vient d'envoyer un message : elle le lit, `seconds` le temps qu'il faut, puis hoche la tête. */
data class ReadingCue(val key: String, val seconds: Float)

/**
 * Mika vivante : la vue 3D, ses mouvements chargés une fois, et ce qu'elle ressent appliqué à chaque changement de
 * [state]. Une nouvelle parole (même à la même émotion) peut déclencher un geste ; une humeur qui dérive ne change
 * que la posture. `wave` / `nod` : le salut de retrouvailles. `userTyping` augmente à chaque frappe de la personne.
 * `speech` : les répliques qu'elle dit (le texte de ses bulles qui s'écrit) ; `reading` : le dernier message qu'elle
 * lit ; `dimmed` : on ne la voit qu'à peine (sa fenêtre rangée contre le bord) — moins d'images par seconde.
 * `framing` : ce que l'objectif cadre (sa tête et ses épaules dans sa fenêtre du chat). `finger` : le doigt que l'écran
 * pose sur son image pour la caresser (ADR 0354) ; elle y publie où est sa tête.
 */
@Composable
fun LiveAvatar3D(
    state: Avatar3DState,
    wave: Boolean = false,
    nod: Boolean = false,
    userTyping: Int = 0,
    speech: List<Utterance> = emptyList(),
    reading: ReadingCue? = null,
    dimmed: Boolean = false,
    framing: Framing = Framing.FULL,
    finger: PetFinger? = null,
    modifier: Modifier = Modifier,
    appearance: String? = null,
) {
    val context = LocalContext.current
    val native = remember(context) { Avatar3DState.hasNative(context) }
    val portable = remember(context) { Avatar3DState.hasPortable(context) }
    var failed by remember(appearance) { mutableStateOf(false) }
    if ((appearance != null || !native) && portable && !failed) {
        PortableAvatar(
            appearance, state, wave, nod, userTyping, speech, reading, dimmed, framing, finger, modifier,
            onGone = { failed = true },
        )
        return
    }
    if (!native) {
        PortablePortrait(modifier)
        return
    }
    val touching by rememberUpdatedState(finger)
    val library = remember { MotionLibrary(context) }
    var controller by remember { mutableStateOf<AvatarController?>(null) }
    val scope = rememberCoroutineScope()
    var surfaceRef by remember { mutableStateOf<AvatarSurface?>(null) }
    Avatar3D(modifier, framing) { surface ->
        surfaceRef = surface
        surface.onReady = {
            scope.launch {
                val manifest = library.manifest() ?: return@launch
                val clips = library.loadAll(manifest)
                val c = AvatarController(AvatarRig(surface.vrm ?: return@launch), manifest, clips)
                c.onPetted { seconds -> touching?.ended(seconds) }
                c.start()
                var last = 0L
                surface.onFrame = { now ->
                    val dt = if (last == 0L) 0f else ((now - last) / 1e9f).coerceIn(0f, 0.1f)
                    last = now
                    c.setViewer(surface.cameraPosition())
                    // Le doigt est mesuré depuis sa tête telle que l'image d'avant l'a posée, puis sa tête est redite.
                    c.setHand(touching?.take())
                    c.frame(dt, now)
                    touching?.head = c.eyes()?.let(surface::headOnScreen)
                    surface.applyLocals(c.rigLocals())
                    c.springs.forEachLocal { n, t, r -> surface.applyNode(n, t, r) }
                    surface.setMorphs(c.morphs())
                }
                controller = c
            }
        }
    }
    val c = controller
    LaunchedEffect(c, state.emotion, state.moodAtMs, state.intensity) {
        c?.setEmotion(state.emotion, state.intensity, state.blend, ambient = !state.reply)
    }
    LaunchedEffect(c, state.sleepPhase) { c?.setSleepPhase(state.sleepPhase) }
    LaunchedEffect(c, state.energy) { c?.setEnergy(state.energy) }
    LaunchedEffect(c, state.replyPending) { c?.setReplyPending(state.replyPending) }
    // Un seul geste par retrouvailles, celui du moment où elles commencent : une humeur fraîche arrivée pendant le
    // salut change son visage, pas son geste.
    LaunchedEffect(c, wave || nod) { if (wave) c?.wave() else if (nod) c?.nod() }
    // Chaque frappe dans la barre de saisie : elle se sait écoutée, son regard se pose sur la personne.
    LaunchedEffect(c, userTyping) { if (userTyping > 0) c?.noteUserTyping() }
    LaunchedEffect(c, speech) { c?.setUtterances(speech) }
    LaunchedEffect(c, reading) { reading?.let { c?.noteUserMessage(it.seconds) } }
    LaunchedEffect(surfaceRef, dimmed) { surfaceRef?.maxFps = if (dimmed) DIMMED_FPS else 60 }
}

/** À peine visible, elle respire encore, mais à la moitié des images : la batterie d'une app qu'on garde ouverte. */
private const val DIMMED_FPS = 30
