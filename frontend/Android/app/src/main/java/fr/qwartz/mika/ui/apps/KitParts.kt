package fr.qwartz.mika.ui.apps

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.layout.layout
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.data.moi.apps.Check
import fr.qwartz.mika.data.moi.apps.Href
import fr.qwartz.mika.data.moi.apps.KitBadge
import fr.qwartz.mika.data.moi.apps.KitButton
import fr.qwartz.mika.data.moi.apps.KitMeter
import fr.qwartz.mika.data.moi.apps.KitText
import fr.qwartz.mika.data.moi.apps.ScreenAction
import fr.qwartz.mika.data.moi.apps.Tint
import fr.qwartz.mika.ui.theme.states
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import okhttp3.HttpUrl

/*
 * Les couleurs et les petites pièces du kit (ADR 0322), d'après la feuille de la maquette validée
 * (`frontend/Web/maquette/ecrans/apps-kit.css`, ses variables posées par `frontend/Android/maquette/ecrans/apps.css`) :
 * la couleur de l'app et les douze teintes, les tons, la tuile d'icône, la pastille, la jauge, le rond d'initiales,
 * l'anneau, le bouton. L'indigo du client (le `primary` de Material) reste aux gestes de la personne.
 */

/** Les douze teintes du kit, en clair puis en sombre (celles de la maquette). */
private val LIGHT = mapOf(
    "indigo" to 0xFF4F46E5, "blue" to 0xFF1F6FD0, "cyan" to 0xFF0A87A8, "teal" to 0xFF0F8B80, "green" to 0xFF178A43,
    "lime" to 0xFF5A8F0E, "amber" to 0xFFB46C04, "orange" to 0xFFD9601A, "red" to 0xFFD43A3A, "fuchsia" to 0xFFB832C8,
    "violet" to 0xFF7C4DDB, "slate" to 0xFF5B677A,
)
private val DARK = mapOf(
    "indigo" to 0xFFA3A0FF, "blue" to 0xFF62A8FF, "cyan" to 0xFF4CC9E6, "teal" to 0xFF3FCBBB, "green" to 0xFF55CF86,
    "lime" to 0xFFA5D94F, "amber" to 0xFFF0C04E, "orange" to 0xFFFF9A57, "red" to 0xFFFF7676, "fuchsia" to 0xFFE58CF0,
    "violet" to 0xFFB89DFF, "slate" to 0xFF9AA6B8,
)

/** Les couleurs que le kit lit (les variables `--k-*` de la maquette), pour l'app [app] ouverte. */
@Immutable
internal data class KitColors(
    val dark: Boolean,
    /** La couleur de l'app : l'en-tête, les icônes, les courbes, les boutons `soft`. */
    val app: Color,
    /** Le texte sur une couleur pleine. */
    val onC: Color,
    val info: Color,
    val ok: Color,
    val warn: Color,
    val danger: Color,
    val muted: Color,
    val text: Color,
    val text2: Color,
    val line: Color,
    val lineStrong: Color,
    /** Un fond léger (`--k-tint`). */
    val tint: Color,
    /** Le fond des cartes (`--k-card-bg`). */
    val card: Color,
    /** Le fond de la page (`--k-bg`). */
    val bg: Color,
    /** Ce que tu fais : le bouton principal, un lien (l'indigo du client). */
    val you: Color,
    val onYou: Color,
) {
    fun named(name: String): Color? = (if (dark) DARK else LIGHT)[name]?.let { Color(it) }

    /** La couleur d'un ton. */
    fun tone(name: String): Color? = when (name) {
        "accent" -> app
        "info" -> info
        "ok" -> ok
        "warn" -> warn
        "danger" -> danger
        "muted" -> muted
        else -> null
    }

    /** La couleur d'un élément : son ton, sinon sa teinte, sinon celle de l'app ([fallback]). */
    fun of(t: Tint?, fallback: Color = app): Color = t?.let { tone(it.tone) ?: named(it.color) } ?: fallback

    /** `color-mix(in srgb, c x%, fond)`. */
    fun mix(c: Color, part: Float, under: Color = bg): Color = lerp(under, c, part)
}

@Composable
@ReadOnlyComposable
internal fun kitColors(appColor: String): KitColors {
    val s = MaterialTheme.colorScheme
    val dark = s.surface.luminance() < 0.5f
    val st = states
    val palette = if (dark) DARK else LIGHT
    return KitColors(
        dark = dark,
        app = Color(palette[appColor] ?: palette.getValue("indigo")),
        onC = if (dark) Color(0xFF121218) else Color.White,
        info = if (dark) Color(0xFF6AA8FF) else Color(0xFF0B66D6),
        ok = st.ok,
        warn = st.warn,
        danger = s.error,
        muted = if (dark) Color(0xFF9895A1) else Color(0xFF6C6A75),
        text = s.onSurface,
        text2 = s.onSurfaceVariant,
        line = s.outlineVariant,
        lineStrong = s.outline,
        tint = s.surfaceContainer,
        card = s.surfaceContainerLow,
        bg = s.surface,
        you = s.primary,
        onYou = s.onPrimary,
    )
}

/** Ce que les blocs d'un écran reçoivent : ses couleurs, ses actions, ce que la personne peut faire, et les gestes. */
internal class KitScope(
    val colors: KitColors,
    val actions: Map<String, ScreenAction>,
    val canAct: Boolean,
    /** L'heure de l'écran (`rememberNow`), pour « il y a 3 min ». */
    val now: Long,
    /** L'adresse d'une image d'un écran (une adresse de ce serveur), `null` : un fond neutre. */
    val image: (String) -> HttpUrl?,
    /** Un lien ; [keep] garde les paramètres de l'écran (une page de plus). */
    val onLink: (href: Href, keep: Boolean) -> Unit,
    /** Un geste : une action de l'écran, ses arguments, son formulaire à ouvrir ([form]). */
    val onAct: (action: String, args: JsonObject, form: Boolean) -> Unit,
    /** Une case cochée ou décochée. */
    val onCheck: (check: Check, on: Boolean) -> Unit,
    /** Un formulaire posé dans l'écran, envoyé ; [errors] reçoit les refus du serveur champ par champ. */
    val onSubmit: (action: String, values: Map<String, JsonElement>, errors: (Map<String, String>) -> Unit, done: () -> Unit) -> Unit,
    /** Un geste de cette action est en vol (son bouton attend). */
    val busy: (action: String) -> Boolean,
    /** Le numéro de la lecture montrée : une case cochée revient à l'état que le serveur dit à chaque relecture. */
    val version: Long = 0,
)

internal val LocalKit = staticCompositionLocalOf<KitScope> { error("pas de kit : le bloc doit être dans un écran d'app") }

/** L'encre d'une zone : le texte ordinaire, ou celui d'une carte pleine (`fill`), ou d'une image (`cover`). */
internal enum class Ink { NORMAL, ON_FILL, ON_IMAGE }

internal val LocalInk = compositionLocalOf { Ink.NORMAL }

/** Dans une carte : pas de carte dans une carte — une liste, des chiffres en ligne, une courbe, un calendrier, un
 *  formulaire y perdent leur cadre (`.k-card .k-list`, `.k-card .k-chart`… de la maquette). */
internal val LocalInCard = compositionLocalOf { false }

/** Le cadre d'un bloc : celui des cartes, sauf dans une carte. */
@Composable
internal fun Modifier.blockFrame(k: KitColors): Modifier = if (LocalInCard.current) this else this.kitCard(k)

/** Déborder de [h] de chaque côté (une liste dans une carte va jusqu'à ses bords). */
internal fun Modifier.bleed(h: Dp): Modifier = this.layout { m, c ->
    if (!c.hasBoundedWidth) return@layout m.measure(c).let { p -> layout(p.width, p.height) { p.place(0, 0) } }
    val side = h.roundToPx()
    val p = m.measure(c.copy(minWidth = c.minWidth + side * 2, maxWidth = c.maxWidth + side * 2))
    layout(p.width - side * 2, p.height) { p.place(-side, 0) }
}

/** Les couleurs du texte d'une zone, selon son encre. */
@Composable
internal fun inkText(): Color = when (LocalInk.current) {
    Ink.NORMAL -> LocalKit.current.colors.text
    Ink.ON_FILL -> LocalKit.current.colors.onC
    Ink.ON_IMAGE -> Color.White
}

@Composable
internal fun inkText2(): Color = when (LocalInk.current) {
    Ink.NORMAL -> LocalKit.current.colors.text2
    Ink.ON_FILL -> LocalKit.current.colors.onC.copy(alpha = 0.86f)
    Ink.ON_IMAGE -> Color.White.copy(alpha = 0.86f)
}

@Composable
internal fun inkMuted(): Color = when (LocalInk.current) {
    Ink.NORMAL -> LocalKit.current.colors.muted
    Ink.ON_FILL -> LocalKit.current.colors.onC.copy(alpha = 0.74f)
    Ink.ON_IMAGE -> Color.White.copy(alpha = 0.78f)
}

/** Un texte du kit (la police du client, une taille de la maquette). */
@Composable
internal fun KText(
    text: String,
    size: TextUnit,
    modifier: Modifier = Modifier,
    color: Color = inkText(),
    weight: FontWeight = FontWeight.Normal,
    maxLines: Int = Int.MAX_VALUE,
    lineHeight: TextUnit = TextUnit.Unspecified,
) {
    Text(
        text,
        modifier = modifier,
        color = color,
        fontSize = size,
        fontWeight = weight,
        maxLines = maxLines,
        overflow = if (maxLines == Int.MAX_VALUE) TextOverflow.Clip else TextOverflow.Ellipsis,
        lineHeight = lineHeight,
    )
}

/** Une icône du jeu du kit, par son nom ; un nom inconnu (un serveur plus récent) : rien. */
@Composable
internal fun KIcon(name: String, size: Dp, tint: Color, modifier: Modifier = Modifier) {
    val id = AppIcons.of(name) ?: return
    Icon(painterResource(id), null, modifier.size(size), tint = tint)
}

/** La tuile d'une icône (`.k-tile`) : sur fond léger de sa couleur, ou pleine ([solid]). */
@Composable
internal fun Tile(icon: String, color: Color, size: Dp = 36.dp, solid: Boolean = false, radius: Dp = size * 0.28f, glow: Boolean = true) {
    val k = LocalKit.current.colors
    if (solid) {
        SolidTile(icon, color, k.onC, size, radius, glow)
        return
    }
    val onFill = LocalInk.current == Ink.ON_FILL
    val bg = if (onFill) k.onC.copy(alpha = 0.2f) else color.copy(alpha = 0.13f)
    val fg = if (onFill) k.onC else color
    Box(Modifier.size(size).clip(RoundedCornerShape(radius)).background(bg), contentAlignment = Alignment.Center) { KIcon(icon, size * 0.5f, fg) }
}

/** La tuile pleine d'une app (son icône, sa couleur), avec son halo : la liste, la barre du haut, son tiroir. */
@Composable
internal fun SolidTile(icon: String, color: Color, onColor: Color, size: Dp, radius: Dp, glow: Boolean = true) {
    val shape = RoundedCornerShape(radius)
    Box(
        Modifier.size(size).then(if (glow) Modifier.shadow(8.dp, shape, ambientColor = color, spotColor = color) else Modifier).clip(shape).background(color),
        contentAlignment = Alignment.Center,
    ) { KIcon(icon, size * 0.5f, onColor) }
}

/** Une pastille (`.k-badge`) : sa couleur en léger, ou neutre. */
@Composable
internal fun Badge(b: KitBadge, onImage: Boolean = false) {
    val k = LocalKit.current.colors
    val colored = !b.tint.none
    val c = k.of(b.tint)
    val (bg, fg) = when {
        onImage -> Color.White.copy(alpha = 0.92f) to Color(0xFF1B1B22)
        colored -> c.copy(alpha = 0.13f) to c
        else -> MaterialTheme.colorScheme.surfaceContainerHighest to k.text2
    }
    Row(
        Modifier.height(20.dp).clip(RoundedCornerShape(10.dp)).background(bg).padding(horizontal = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        if (b.icon.isNotEmpty()) KIcon(b.icon, 12.dp, fg)
        KText(b.text, 11.5.sp, color = fg, weight = FontWeight.SemiBold, maxLines = 1)
    }
}

/** Une jauge (`.k-meter`) : une barre et son texte. [wide] : toute la largeur ; [big] : plus épaisse. */
@Composable
internal fun Meter(m: KitMeter, modifier: Modifier = Modifier, wide: Boolean = false, big: Boolean = false, barWidth: Dp? = null) {
    val k = LocalKit.current.colors
    val onFill = LocalInk.current == Ink.ON_FILL
    val c = if (onFill) k.onC else k.of(m.tint)
    val track = if (onFill) k.onC.copy(alpha = 0.26f) else c.copy(alpha = 0.16f)
    val h = if (big) 8.dp else 6.dp
    Row(modifier.then(if (wide) Modifier.fillMaxWidth() else Modifier.widthIn(min = 96.dp)), verticalAlignment = Alignment.CenterVertically) {
        val bar = if (barWidth != null) Modifier.width(barWidth) else Modifier.weight(1f).widthIn(min = 56.dp)
        Box(bar.height(h).clip(RoundedCornerShape(h / 2)).background(track)) {
            Box(Modifier.fillMaxWidth(m.ratio.toFloat().coerceIn(0f, 1f)).height(h).clip(RoundedCornerShape(h / 2)).background(c))
        }
        if (m.text.isNotEmpty()) {
            KText(m.text, 12.sp, Modifier.padding(start = 8.dp), color = inkText2(), maxLines = 1)
        }
    }
}

private val AVATAR_HUES = listOf("indigo", "teal", "orange", "violet", "blue", "green")

/** Un rond d'initiales (`.k-av`), d'une teinte stable pour le nom. */
@Composable
internal fun Avatar(name: String, size: Dp = 36.dp) {
    val k = LocalKit.current.colors
    val c = k.named(AVATAR_HUES[KitText.avatarHue(name)]) ?: k.app
    Box(Modifier.size(size).clip(CircleShape).background(c.copy(alpha = 0.15f)), contentAlignment = Alignment.Center) {
        KText(KitText.initials(name), (size.value * 0.35f).sp, color = c, weight = FontWeight.SemiBold, maxLines = 1)
    }
}

/** Un anneau (`.k-ring`) : une part [ratio], et ce qui est dedans. */
@Composable
internal fun Ring(ratio: Double, size: Dp, color: Color, content: @Composable () -> Unit) {
    val track = color.copy(alpha = 0.16f)
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(size)) {
            val stroke = this.size.minDimension * (3.4f / 42f)
            val r = this.size.minDimension * (17f / 42f)
            val topLeft = Offset(center.x - r, center.y - r)
            drawArc(track, 0f, 360f, false, topLeft, Size(r * 2, r * 2), style = Stroke(stroke))
            drawArc(color, -90f, 360f * ratio.toFloat().coerceIn(0f, 1f), false, topLeft, Size(r * 2, r * 2), style = Stroke(stroke, cap = StrokeCap.Round))
        }
        content()
    }
}

/**
 * Un bouton du kit (`.k-btn`), en pilule de Material : `primary` (l'indigo du client), `soft` (la couleur de l'app en
 * léger), `plain` (un filet), `danger` ; sans libellé, un bouton carré. Un lien mène ([Href]) ; une action part par le
 * cadre (son formulaire, sa confirmation). Pour qui ne peut que lire, une action n'est pas offerte.
 */
@Composable
internal fun KitBtn(b: KitButton, small: Boolean = false, modifier: Modifier = Modifier) {
    val kit = LocalKit.current
    if (!AppsRules.offered(b, kit.canAct)) return
    val k = kit.colors
    val ink = LocalInk.current
    val style = AppsRules.style(b, kit.actions)
    val c = k.of(b.tint)
    val sm = small || b.size == "sm"
    val iconOnly = b.label.isEmpty()
    val h = if (sm) 36.dp else 40.dp
    val (bg, fg, border) = when (style) {
        "primary" -> Triple(k.you, k.onYou, null)
        "plain" -> when {
            ink == Ink.ON_IMAGE -> Triple(Color.Transparent, Color.White, Color.White.copy(alpha = 0.45f))
            iconOnly -> Triple(Color.Transparent, k.text2, null)
            else -> Triple(Color.Transparent, k.you, k.lineStrong)
        }
        "danger" -> Triple(Color.Transparent, k.danger, k.mix(k.danger, 0.35f, k.line))
        else -> when (ink) {
            Ink.ON_IMAGE -> Triple(Color.White.copy(alpha = 0.2f), Color.White, null)
            Ink.ON_FILL -> Triple(k.onC.copy(alpha = 0.2f), k.onC, null)
            Ink.NORMAL -> Triple(c.copy(alpha = 0.12f), c, null)
        }
    }
    val label = b.label.ifEmpty { b.hint.ifEmpty { kit.actions[b.action]?.label.orEmpty() } }
    val busy = b.action.isNotEmpty() && kit.busy(b.action)
    Surface(
        onClick = {
            val href = b.href
            if (href != null) kit.onLink(href, false) else if (b.action.isNotEmpty()) kit.onAct(b.action, b.args, b.form)
        },
        enabled = !busy,
        shape = RoundedCornerShape(h / 2),
        color = bg,
        contentColor = fg,
        border = border?.let { BorderStroke(1.dp, it) },
        modifier = modifier.heightIn(min = h).then(if (iconOnly) Modifier.size(h).semantics { contentDescription = label } else Modifier),
    ) {
        Row(
            Modifier.padding(horizontal = if (iconOnly) 0.dp else if (sm) 12.dp else 15.dp).height(h),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally),
        ) {
            if (b.icon.isNotEmpty()) KIcon(b.icon, 16.dp, fg)
            if (!iconOnly) KText(b.label, if (sm) 13.sp else 13.5.sp, color = fg, weight = FontWeight.Medium, maxLines = 1)
            if (b.href is Href.Url) KIcon("external", 12.dp, fg.copy(alpha = 0.7f))
        }
    }
}

/** Une zone dont le texte est celui d'une encre ([ink]). */
@Composable
internal fun WithInk(ink: Ink, content: @Composable () -> Unit) = CompositionLocalProvider(LocalInk provides ink, content = content)

/** Un cadre de carte du kit : le fond des cartes, des coins de 16, sans filet (Material). */
internal fun Modifier.kitCard(k: KitColors): Modifier = this.clip(RoundedCornerShape(16.dp)).background(k.card)

/** Un filet pointillé, pour un écran vide (`.k-empty`). */
internal fun Modifier.dashed(color: Color, radius: Dp = 16.dp): Modifier = this.drawBehind {
    val w = 1.dp.toPx()
    drawRoundRect(
        color,
        topLeft = Offset(w / 2, w / 2),
        size = Size(size.width - w, size.height - w),
        cornerRadius = CornerRadius(radius.toPx()),
        style = Stroke(w, pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))),
    )
}
