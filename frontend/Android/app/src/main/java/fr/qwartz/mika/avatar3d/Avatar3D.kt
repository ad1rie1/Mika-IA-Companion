package fr.qwartz.mika.avatar3d

import android.content.Context
import android.view.TextureView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.LifecycleResumeEffect
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.channels.FileChannel

/** Où l'app range le VRM préparé (`frontend/Android/tools/vrm_mobile.py`), s'il a été construit avec. */
const val AVATAR_GLB = "avatar3d/mika.glb"

/**
 * Le GLB des assets, dans un tampon direct (ce que gltfio lit) ; `null` s'il n'y est pas. L'APK le garde tel quel
 * (`noCompress`, `app/build.gradle.kts`) : il se lit sur place, sans passer par la mémoire de l'app.
 */
fun readAvatarGlb(context: Context): ByteBuffer? = try {
    context.assets.openFd(AVATAR_GLB).use { fd ->
        fd.createInputStream().use { it.channel.map(FileChannel.MapMode.READ_ONLY, fd.startOffset, fd.length) }
    }
} catch (_: IOException) {
    copyAvatarGlb(context)
}

/** Une construction qui l'aurait compressé : recopié en mémoire. */
private fun copyAvatarGlb(context: Context): ByteBuffer? = try {
    context.assets.open(AVATAR_GLB).use { input ->
        val bytes = input.readBytes()
        ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).put(bytes).also { it.flip() }
    }
} catch (_: IOException) {
    null
}

/** La vue de [surface] : elle y dessine tant que l'écran est au premier plan (une vue cachée ne coûte rien). */
@Composable
fun Avatar3D(surface: AvatarSurface, modifier: Modifier = Modifier, framing: Framing = Framing.FULL) {
    AndroidView(
        factory = { ctx -> TextureView(ctx).also(surface::attach) },
        onRelease = { surface.detach() },
        modifier = modifier,
    )
    LaunchedEffect(surface, framing) { surface.framing = framing }
    LifecycleResumeEffect(surface) {
        surface.start()
        onPauseOrDispose { surface.stop() }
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
    // Elle, telle qu'on l'a quittée si c'était il y a un instant : revenir au chat ne la recharge pas.
    val body = remember { AvatarKeeper.take(context) }
    DisposableEffect(body) { onDispose { AvatarKeeper.leave(body) } }
    DisposableEffect(body, finger) {
        body.finger = finger
        onDispose {
            finger?.head = null
            body.finger = null
        }
    }
    Avatar3D(body.surface, modifier, framing)
    val c = body.controller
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
    LaunchedEffect(body, dimmed) { body.surface.maxFps = if (dimmed) DIMMED_FPS else 60 }
}

/** À peine visible, elle respire encore, mais à la moitié des images : la batterie d'une app qu'on garde ouverte. */
private const val DIMMED_FPS = 30
