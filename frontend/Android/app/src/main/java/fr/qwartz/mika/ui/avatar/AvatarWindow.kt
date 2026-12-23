package fr.qwartz.mika.ui.avatar

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.VectorConverter
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.awaitLongPressOrCancellation
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.drag
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.changedToUp
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.util.VelocityTracker
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import fr.qwartz.mika.R
import fr.qwartz.mika.avatar3d.PetFinger
import fr.qwartz.mika.data.avatar.AvatarDirector.Aura
import fr.qwartz.mika.data.avatar.WindowPlace
import fr.qwartz.mika.ui.avatar.AvatarWindowLayout.LARGE_HEIGHT
import fr.qwartz.mika.ui.avatar.AvatarWindowLayout.LARGE_WIDTH
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

/**
 * Mika dans le chat (ADR 0340) : une petite fenêtre qui flotte sur le fil, dans la lumière de son humeur. On la glisse
 * (lâchée, elle va au coin le plus proche ; poussée contre un bord, elle s'y range), un toucher l'agrandit ou la
 * rapetisse, ou la ramène du bord. [place] est sa place retenue ; un geste la change aussitôt à l'écran et la dit à
 * [onPlace]. La géométrie est celle d'[AvatarWindowLayout].
 *
 * [content] est elle, cadrée sur sa tête et ses épaules : sa 3D ([fr.qwartz.mika.avatar3d.Framing.BUST]) ou son
 * portrait ([AvatarPortraitBust]). Il se dessine toujours à la grande taille, réduit à l'affichage : changer de taille
 * ne refait pas la surface de la 3D. La nuit, une ombre bleue passe sur elle et des « z » montent de sa tête.
 *
 * [finger] : de quoi la caresser (ADR 0354), quand elle est en 3D. Un appui tenu sur sa tête, puis le doigt qui va et
 * vient dessus : la fenêtre ne bouge pas, et le doigt levé ne change pas sa taille. Tout autre geste reste le sien.
 */
@Composable
fun AvatarWindow(
    place: WindowPlace,
    onPlace: (WindowPlace) -> Unit,
    aura: Aura,
    asleep: Boolean,
    modifier: Modifier = Modifier,
    finger: PetFinger? = null,
    content: @Composable () -> Unit,
) {
    val motion = !rememberReducedMotion()
    val haptic = LocalHapticFeedback.current
    val scheme = MaterialTheme.colorScheme
    val dark = scheme.surface.luminance() < 0.5f
    val tint by animateColorAsState(auraColor(aura, dark, scheme.primaryContainer), tween(if (motion) 1_200 else 0), label = "aura")
    val night by animateFloatAsState(if (asleep) 1f else 0f, tween(if (motion) 1_800 else 0), label = "night")
    val save by rememberUpdatedState(onPlace)
    val scope = rememberCoroutineScope()
    val screen = LocalDensity.current

    // Sa place à l'écran : celle d'un geste tout de suite, puis celle que le téléphone a retenue.
    var shown by remember { mutableStateOf(place) }
    LaunchedEffect(place) { shown = place }
    fun go(next: WindowPlace) {
        shown = next
        save(next)
    }

    BoxWithConstraints(modifier.fillMaxSize()) {
        val zoneW = maxWidth.value
        val zoneH = maxHeight.value
        val width = remember { Animatable(AvatarWindowLayout.width(shown.large, zoneW, zoneH)) }
        val pos = remember {
            val (x, y) = AvatarWindowLayout.offset(shown, width.value, zoneW, zoneH)
            Animatable(Offset(x, y), Offset.VectorConverter)
        }
        var dragging by remember { mutableStateOf(false) }
        // chaque lâcher : elle repart vers sa place, même inchangée
        var releases by remember { mutableIntStateOf(0) }
        val went = remember { Went() }
        LaunchedEffect(shown, zoneW, zoneH, releases) {
            if (dragging) return@LaunchedEffect
            val w = AvatarWindowLayout.width(shown.large, zoneW, zoneH)
            val (x, y) = AvatarWindowLayout.offset(shown, w, zoneW, zoneH)
            // un geste, elle y va ; la zone qui change (le clavier), elle suit sans traîner
            val moved = went.place != null && (went.place != shown || went.releases != releases)
            went.place = shown
            went.releases = releases
            if (moved && motion) {
                // la taille et la place sur le même pas : le coin où elle se tient ne bouge pas
                coroutineScope {
                    launch { width.animateTo(w, tween(MOVE_MS, easing = FastOutSlowInEasing)) }
                    pos.animateTo(Offset(x, y), tween(MOVE_MS, easing = FastOutSlowInEasing))
                }
            } else {
                width.snapTo(w)
                pos.snapTo(Offset(x, y))
            }
        }

        val right = shown.corner.right
        val shape = when {
            !shown.tucked -> RoundedCornerShape(CORNER)
            right -> RoundedCornerShape(topStart = CORNER, bottomStart = CORNER)
            else -> RoundedCornerShape(topEnd = CORNER, bottomEnd = CORNER)
        }
        val label = stringResource(R.string.avatar_window)
        val tapLabel = stringResource(
            when {
                shown.tucked -> R.string.avatar_window_untuck
                shown.large -> R.string.avatar_window_shrink
                else -> R.string.avatar_window_grow
            },
        )
        val cornerLabels = WindowPlace.Corner.entries.associateWith { stringResource(cornerLabel(it)) }
        val tuckLabel = stringResource(R.string.avatar_window_tuck)

        Box(
            Modifier
                .offset { IntOffset((pos.value.x * screen.density).roundToInt(), (pos.value.y * screen.density).roundToInt()) }
                .layout { measurable, _ ->
                    val w = width.value.dp.roundToPx()
                    val h = AvatarWindowLayout.height(width.value).dp.roundToPx()
                    val placeable = measurable.measure(Constraints.fixed(w, h))
                    layout(w, h) { placeable.place(0, 0) }
                }
                .shadow(if (dragging) 14.dp else 8.dp, shape)
                .clip(shape)
                .border(1.dp, scheme.onSurface.copy(alpha = 0.1f), shape)
                .pointerInput(zoneW, zoneH) {
                    val tracker = VelocityTracker()
                    // où le doigt l'a menée (en dp), et son chemin à lui (en px) pour lire sa vitesse
                    var at = Offset.Zero
                    var travelled = Offset.Zero
                    detectDragGestures(
                        onDragStart = {
                            dragging = true
                            tracker.resetTracking()
                            travelled = Offset.Zero
                            at = pos.value
                            scope.launch(start = CoroutineStart.UNDISPATCHED) {
                                pos.stop()
                                width.stop()
                            }
                        },
                        onDragEnd = {
                            dragging = false
                            val v = tracker.calculateVelocity()
                            go(AvatarWindowLayout.settle(shown, at.x, at.y, width.value, v.x / density, v.y / density, zoneW, zoneH))
                            releases++
                        },
                        onDragCancel = {
                            dragging = false
                            releases++
                        },
                    ) { change, amount ->
                        change.consume()
                        // la vitesse se lit sur le chemin du doigt : sous lui, la fenêtre bouge avec
                        travelled += amount
                        tracker.addPosition(change.uptimeMillis, travelled)
                        val (x, y) = AvatarWindowLayout.drag(at.x + amount.x / density, at.y + amount.y / density, width.value, zoneW, zoneH)
                        at = Offset(x, y)
                        scope.launch(start = CoroutineStart.UNDISPATCHED) { pos.snapTo(at) }
                    }
                }
                .clickable(remember { MutableInteractionSource() }, indication = null, onClickLabel = tapLabel) {
                    go(AvatarWindowLayout.tap(shown))
                }
                .semantics {
                    contentDescription = label
                    customActions = buildList {
                        for ((corner, text) in cornerLabels) {
                            if (shown.tucked || corner != shown.corner) {
                                add(CustomAccessibilityAction(text) { go(WindowPlace(corner, shown.large && !shown.tucked)); true })
                            }
                        }
                        if (!shown.tucked) add(CustomAccessibilityAction(tuckLabel) { go(shown.copy(large = false, tucked = true)); true })
                    }
                }
                // La caresse, posée en dernier : elle voit le doigt avant le toucher et le glisser de la fenêtre, et
                // ne leur prend que ce qui suit un appui tenu sur sa tête.
                .pointerInput(finger) {
                    val pet = finger ?: return@pointerInput
                    awaitEachGesture {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        // en largeurs de fenêtre : celles de son image, qu'elle remplit
                        fun x(at: Offset) = at.x / size.width
                        fun y(at: Offset) = at.y / size.width
                        if (shown.tucked || !pet.onHead(x(down.position), y(down.position))) return@awaitEachGesture
                        // le doigt qui part avant (la fenêtre glisse) ou se lève (un toucher) : ce n'est pas pour elle
                        val held = awaitLongPressOrCancellation(down.id) ?: return@awaitEachGesture
                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        pet.press(x(held.position), y(held.position))
                        try {
                            drag(held.id) { change ->
                                pet.move(x(change.position), y(change.position))
                                change.consume()
                            }
                            currentEvent.changes.forEach { if (it.changedToUp()) it.consume() }
                        } finally {
                            pet.release()
                        }
                    }
                },
        ) {
            // Elle à sa grande taille, réduite à celle de la fenêtre.
            Box(
                Modifier
                    .wrapContentSize(Alignment.TopStart, unbounded = true)
                    .requiredSize(LARGE_WIDTH.dp, LARGE_HEIGHT.dp)
                    .graphicsLayer {
                        val s = width.value / LARGE_WIDTH
                        scaleX = s
                        scaleY = s
                        transformOrigin = TransformOrigin(0f, 0f)
                    },
            ) {
                Box(Modifier.fillMaxSize().background(lerp(scheme.surface, tint, 0.35f)))
                with(screen) {
                    Aura(
                        tint,
                        Offset((LARGE_WIDTH / 2).dp.toPx(), (LARGE_HEIGHT * BUST_EYES).dp.toPx()),
                        (LARGE_WIDTH * LIGHT_SPREAD).dp.toPx(),
                        night,
                        dark,
                        motion,
                    )
                }
                Box(
                    Modifier
                        .fillMaxSize()
                        // une couche à part pour l'ombre de la nuit seulement : de jour, elle se dessine droit à l'écran
                        .graphicsLayer {
                            compositingStrategy = if (night > 0f) CompositingStrategy.Offscreen else CompositingStrategy.Auto
                        }
                        .drawWithContent {
                            drawContent()
                            if (night > 0f) drawRect(NIGHT_SHADE.copy(alpha = 0.32f * night), blendMode = BlendMode.SrcAtop)
                        },
                ) { content() }
                if (asleep && motion) SleepZ(SLEEP_FACE_X, BUST_EYES - 0.02f, dark)
            }
        }
    }
}

/** Ce que l'écran se rappelle de son dernier mouvement : y aller en glissant, ou y être aussitôt. */
private class Went {
    var place: WindowPlace? = null
    var releases = 0
}

private fun cornerLabel(corner: WindowPlace.Corner): Int = when (corner) {
    WindowPlace.Corner.TOP_LEFT -> R.string.avatar_window_top_left
    WindowPlace.Corner.TOP_RIGHT -> R.string.avatar_window_top_right
    WindowPlace.Corner.BOTTOM_LEFT -> R.string.avatar_window_bottom_left
    WindowPlace.Corner.BOTTOM_RIGHT -> R.string.avatar_window_bottom_right
}

/** Le pas d'un changement de place ou de taille. */
private const val MOVE_MS = 280

private val CORNER = 22.dp

/** La lumière ronde derrière sa tête, en largeurs de fenêtre. */
private const val LIGHT_SPREAD = 1.25f

/** Les « z » partent du côté de sa tête : grossie dans la fenêtre, elle est plus large que dans un portrait en pied. */
private const val SLEEP_FACE_X = 0.58f
