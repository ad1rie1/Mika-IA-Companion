package fr.qwartz.mika.ui.vault

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.ContextWrapper
import android.os.PersistableBundle
import android.view.Window
import android.view.WindowManager
import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.initials
import fr.qwartz.mika.data.moi.vault.ClipPolicy
import fr.qwartz.mika.data.moi.vault.SecureTable
import fr.qwartz.mika.data.moi.vault.VaultApi
import fr.qwartz.mika.data.moi.vault.VaultCategory
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.data.moi.vault.VaultLevels
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultTransport
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.data.moi.vault.vaultApi
import fr.qwartz.mika.data.net.ServerBase
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.NoteBox
import fr.qwartz.mika.ui.shell.toneColors
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/*
 * Ce que les écrans du Coffre partagent (ADR 0329, la maquette validée `ecrans/coffre.js`, `coffre.css`) : l'API, les
 * couleurs et les icônes des catégories, la pastille d'une entrée, les quatre niveaux de Mika en tuiles 2 × 2, la force,
 * l'anneau du code 2FA ; et ce qui protège une valeur : la fenêtre fermée aux captures (FLAG_SECURE), le presse-papier
 * vidé et marqué sensible, l'empreinte ou le code du téléphone avant d'ouvrir (`Unlock.kt`).
 */

/** Ce que suivent les écrans du Coffre : `coffre` (ses entrées nommées par leur numéro) — ADR 0308, § 2 bis. */
internal val VAULT_TOPICS = setOf(Topics.VAULT)

/**
 * Ce que les écrans du Coffre prennent de la session : l'API, l'horloge, le presse-papier, l'adresse du serveur. Un
 * test JVM les donne sans le graphe de l'app (une fausse API, une horloge, un presse-papier et une adresse à lui).
 */
class VaultDeps(val api: VaultApi, val clock: () -> Long, val clipboard: SecretClipboard, private val server: ServerOf) {
    constructor(api: VaultApi, clock: () -> Long, clipboard: SecretClipboard) : this(api, clock, clipboard, ServerOf { null })
    constructor(graph: AppGraph) : this(graph.vaultApi(), graph.clock::wallMs, AndroidClipboard(graph.context, graph.scope), ServerOf { graph.auth.credentials()?.base })

    /**
     * Une valeur passerait-elle en clair ici ([VaultTransport]) : ce que le serveur en dit dans son résumé
     * ([VaultSummary.secure], qui sait par où la requête est arrivée), sinon ce que dit son adresse. Vrai : aucune valeur
     * ne s'ouvre, ne se change ni ne s'importe.
     */
    fun insecure(summary: VaultSummary? = null): Boolean = VaultTransport.refused(server.base(), summary?.secure)
}

/** L'adresse du serveur de la session ; `null` : aucune. */
fun interface ServerOf {
    fun base(): ServerBase?
}

// ── Le presse-papier ────────────────────────────────────────────────────

/** Copier une valeur du Coffre : marquée sensible, et vidée après [clearAfterS] si elle y est encore. */
fun interface SecretClipboard {
    fun copy(value: String, clearAfterS: Int)
}

/**
 * Le presse-papier d'Android. La copie est marquée sensible (Android 13 et plus : l'aperçu du système ne montre pas la
 * valeur ; avant, la même clé est posée, que certains claviers lisent). Le vidage part dans la portée de l'app ([scope])
 * : quitter l'écran ne l'annule pas ; un processus tué avant, si (Android 13 vide de lui-même au bout d'une heure).
 * Au premier plan, il ne vide que si le presse-papier tient encore la copie du Coffre ; en arrière-plan, Android ne
 * laisse rien lire : il vide sans vérifier ([ClipPolicy]).
 */
class AndroidClipboard(private val context: Context, private val scope: CoroutineScope) : SecretClipboard {
    override fun copy(value: String, clearAfterS: Int) {
        val cm = context.getSystemService(ClipboardManager::class.java) ?: return
        val clip = ClipData.newPlainText(ClipPolicy.LABEL, value)
        clip.description.extras = PersistableBundle().apply {
            putBoolean(SENSITIVE, true)
        }
        cm.setPrimaryClip(clip)
        val stamp = ++copies
        scope.launch {
            delay(clearAfterS.coerceAtLeast(1) * 1000L)
            // l'étiquette de ce qu'il tient, quand Android la laisse lire (au premier plan) ; en arrière-plan, on vide sans
            // vérifier : une copie faite ailleurs entre-temps part aussi
            val label = try {
                cm.primaryClipDescription?.label?.toString()
            } catch (_: SecurityException) {
                null
            }
            if (ClipPolicy.shouldClear(stamp, copies, label)) cm.clearPrimaryClip()
        }
    }

    private companion object {
        /** `ClipDescription.EXTRA_IS_SENSITIVE` (Android 13), par sa valeur : les versions d'avant ne la nomment pas. */
        const val SENSITIVE = "android.content.extra.IS_SENSITIVE"

        /** La dernière copie du Coffre : une copie plus récente garde le presse-papier. */
        @Volatile var copies = 0L
    }
}

// ── La fenêtre fermée aux captures ──────────────────────────────────────

internal fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

/** Les demandes de chaque fenêtre (une par activité) : la table ne retient aucune fenêtre (une activité recréée par
 *  une rotation n'y reste pas). */
private val holds = SecureTable<Window> { window, secure ->
    if (secure) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE) else window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
}

/**
 * Tant que [on] et que cet élément est à l'écran, la fenêtre de l'app refuse les captures et les enregistrements
 * d'écran (FLAG_SECURE), et l'aperçu des apps récentes est masqué. Ses feuilles et ses fenêtres le prennent d'elle
 * (`SecureFlagPolicy.Inherit`, le défaut de Compose). Plusieurs demandes se comptent : la dernière partie le retire.
 */
@Composable
internal fun SecureWindow(on: Boolean = true) {
    val window = LocalContext.current.findActivity()?.window ?: return
    DisposableEffect(window, on) {
        if (!on) return@DisposableEffect onDispose {}
        holds.acquire(window)
        onDispose { holds.release(window) }
    }
}

/** Le serveur est en `http` hors du réseau de la maison : la page dit pourquoi rien ne s'ouvre ni ne change ici. */
@Composable
internal fun InsecureNote(on: Boolean, modifier: Modifier = Modifier) {
    if (!on) return
    NoteBox(stringResource(R.string.vault_insecure), R.drawable.ic_m_alert, modifier.padding(horizontal = 16.dp, vertical = 8.dp), Tone.WARN)
}

// ── Les couleurs et les icônes ──────────────────────────────────────────

private val LIGHT = mapOf(
    "indigo" to 0xFF4F46E5, "bleu" to 0xFF1F6FD0, "sarcelle" to 0xFF0F8B80, "vert" to 0xFF1E9A4B,
    "ambre" to 0xFFC08406, "orange" to 0xFFE26A1B, "violet" to 0xFF8B5CF6, "ardoise" to 0xFF66748A,
)
private val DARK = mapOf(
    "indigo" to 0xFFA3A0FF, "bleu" to 0xFF62A8FF, "sarcelle" to 0xFF3FCBBB, "vert" to 0xFF55CF86,
    "ambre" to 0xFFF0C04E, "orange" to 0xFFFF9A57, "violet" to 0xFFB89DFF, "ardoise" to 0xFF9AA6B8,
)

/** La couleur d'une catégorie (`--cf-<couleur>` de la maquette), claire ou sombre ; une inconnue : l'ardoise. */
@Composable
internal fun vaultColor(name: String): Color {
    val dark = MaterialTheme.colorScheme.surface.luminance() < 0.5f
    return Color((if (dark) DARK else LIGHT).getValue(VaultWords.colorOf(name)))
}

/** Le fond d'une pastille : sa couleur à 14 % sur la surface (`color-mix(… 14%, var(--surface))`). */
@Composable
internal fun tintOf(c: Color): Color {
    val s = MaterialTheme.colorScheme.surface
    return Color(s.red + (c.red - s.red) * 0.14f, s.green + (c.green - s.green) * 0.14f, s.blue + (c.blue - s.blue) * 0.14f)
}

@DrawableRes
internal fun categoryIcon(icon: String): Int = when (VaultWords.iconOf(icon)) {
    "user" -> R.drawable.ic_m_user
    "heart" -> R.drawable.ic_m_heart
    "teams" -> R.drawable.ic_m_teams
    "shield" -> R.drawable.ic_m_shield
    "tag" -> R.drawable.ic_m_tag
    "at" -> R.drawable.ic_m_at
    "code" -> R.drawable.ic_m_code
    "wifi" -> R.drawable.ic_m_wifi
    "globe" -> R.drawable.ic_m_globe
    "server" -> R.drawable.ic_m_server
    "book" -> R.drawable.ic_m_book
    "star" -> R.drawable.ic_m_star
    else -> R.drawable.ic_m_folder
}

@DrawableRes
internal fun levelIcon(level: String): Int = when (level) {
    VaultLevels.KNOWS -> R.drawable.ic_m_eye
    VaultLevels.ASK -> R.drawable.ic_m_shield
    VaultLevels.ALONE -> R.drawable.ic_m_bolt
    else -> R.drawable.ic_m_eye_off
}

/** Ce que Mika fait d'une entrée, en rose quand elle s'en sert. */
@Composable
internal fun levelColor(level: String): Color = when (level) {
    VaultLevels.ASK, VaultLevels.ALONE -> mika.accent
    VaultLevels.KNOWS -> MaterialTheme.colorScheme.onSurfaceVariant
    else -> MaterialTheme.colorScheme.outline
}

/** La tuile d'une catégorie (`.cf-tile`) : son icône, à sa couleur. */
@Composable
internal fun CategoryTile(c: VaultCategory?, size: Dp = 40.dp) {
    val color = vaultColor(c?.color ?: "ardoise")
    Box(Modifier.size(size).clip(RoundedCornerShape(size * 0.3f)).background(tintOf(color)), contentAlignment = Alignment.Center) {
        MIcon(categoryIcon(c?.icon ?: "folder"), null, size = size * 0.5f, tint = color)
    }
}

/** Le petit rond de couleur d'une catégorie (`.cf-dot`), dans ses puces. */
@Composable
internal fun CategoryDot(color: String) {
    Box(Modifier.size(10.dp).clip(CircleShape).background(vaultColor(color)))
}

/** Les vecteurs du jeu d'icônes d'une entrée (ADR 0330, `VaultWords.ENTRY_ICONS`), par leur nom. */
private val ENTRY_ICON_DRAWABLES: Map<String, Int> = mapOf(
    "globe" to R.drawable.ic_m_globe, "at" to R.drawable.ic_m_at, "mail" to R.drawable.ic_m_mail,
    "chat" to R.drawable.ic_m_chat, "user" to R.drawable.ic_m_user, "users" to R.drawable.ic_m_users,
    "key" to R.drawable.ic_m_key, "lock" to R.drawable.ic_m_lock, "shield" to R.drawable.ic_m_shield,
    "link" to R.drawable.ic_m_link, "cloud" to R.drawable.ic_m_cloud, "wifi" to R.drawable.ic_m_wifi,
    "wallet" to R.drawable.ic_m_wallet, "card" to R.drawable.ic_m_card, "euro" to R.drawable.ic_m_euro,
    "receipt" to R.drawable.ic_m_receipt, "chart-line" to R.drawable.ic_m_chart_line, "cart" to R.drawable.ic_m_cart,
    "bag" to R.drawable.ic_m_bag, "basket" to R.drawable.ic_m_basket, "package" to R.drawable.ic_m_package,
    "gift" to R.drawable.ic_m_gift, "tag" to R.drawable.ic_m_tag, "briefcase" to R.drawable.ic_m_briefcase,
    "building" to R.drawable.ic_m_building, "teams" to R.drawable.ic_m_teams, "grad-cap" to R.drawable.ic_m_grad_cap,
    "book" to R.drawable.ic_m_book, "calendar" to R.drawable.ic_m_calendar, "file" to R.drawable.ic_m_file,
    "newspaper" to R.drawable.ic_m_newspaper, "phone" to R.drawable.ic_m_phone, "video" to R.drawable.ic_m_video,
    "home" to R.drawable.ic_m_home, "heart" to R.drawable.ic_m_heart, "paw" to R.drawable.ic_m_paw,
    "tree" to R.drawable.ic_m_tree, "bulb" to R.drawable.ic_m_bulb, "bolt" to R.drawable.ic_m_bolt,
    "heart-pulse" to R.drawable.ic_m_heart_pulse, "pill" to R.drawable.ic_m_pill, "bed" to R.drawable.ic_m_bed,
    "utensils" to R.drawable.ic_m_utensils, "coffee" to R.drawable.ic_m_coffee, "plane" to R.drawable.ic_m_plane,
    "car" to R.drawable.ic_m_car, "bike" to R.drawable.ic_m_bike, "compass" to R.drawable.ic_m_compass,
    "pin" to R.drawable.ic_m_pin, "film" to R.drawable.ic_m_film, "tv" to R.drawable.ic_m_tv,
    "music" to R.drawable.ic_m_music, "gamepad" to R.drawable.ic_m_gamepad, "camera" to R.drawable.ic_m_camera,
    "trophy" to R.drawable.ic_m_trophy, "dumbbell" to R.drawable.ic_m_dumbbell, "code" to R.drawable.ic_m_code,
    "terminal" to R.drawable.ic_m_terminal, "server" to R.drawable.ic_m_server, "monitor" to R.drawable.ic_m_monitor,
    "plug" to R.drawable.ic_m_plug, "wrench" to R.drawable.ic_m_wrench, "puzzle" to R.drawable.ic_m_puzzle,
    "qr" to R.drawable.ic_m_qr, "rss" to R.drawable.ic_m_rss, "mic" to R.drawable.ic_m_mic,
    "star" to R.drawable.ic_m_star, "sparkle" to R.drawable.ic_m_sparkle,
)

/** Le vecteur de l'icône d'une entrée ; `null` : ses initiales (pas d'icône, ou un nom inconnu). */
@DrawableRes
internal fun entryIcon(icon: String): Int? = VaultWords.entryIconOf(icon)?.let { ENTRY_ICON_DRAWABLES[it] }

/** La pastille d'une entrée (`.cf-av`) : l'icône qu'on lui a choisie sur le web (ADR 0330), sinon ses initiales, une
 *  clé pour une clé d'API, une feuille pour une note ; à la couleur de sa catégorie (l'ardoise pour celle d'un autre). */
@Composable
internal fun EntryAvatar(x: VaultEntry, size: Dp = 40.dp) {
    val color = vaultColor(if (x.mine) x.categoryColor else "ardoise")
    val chosen = entryIcon(x.icon)
    Box(Modifier.size(size).clip(RoundedCornerShape(size * 0.3f)).background(tintOf(color)), contentAlignment = Alignment.Center) {
        when {
            chosen != null -> MIcon(chosen, null, size = size * 0.5f, tint = color)
            x.kind == VaultKinds.NOTE -> MIcon(R.drawable.ic_m_file, null, size = size * 0.5f, tint = color)
            x.kind == VaultKinds.KEY -> MIcon(R.drawable.ic_m_key, null, size = size * 0.5f, tint = color)
            // une clé SSH porte un terminal (la maquette validée `ecrans/serveurs-ailleurs.js`)
            x.kind == VaultKinds.SSH -> MIcon(R.drawable.ic_m_terminal, null, size = size * 0.5f, tint = color)
            else -> Text(initials(x.name.replace(Regex("[·.]"), " ")).take(2), color = color, fontWeight = FontWeight.SemiBold, fontSize = (size.value * 0.35f).sp, maxLines = 1)
        }
    }
}

/** Une valeur révélée, ses chiffres en indigo et ses symboles en ambre (`.cf-secret.on`), pour la lire sans erreur. */
@Composable
internal fun colored(value: String): AnnotatedString {
    val digit = MaterialTheme.colorScheme.primary
    val symbol = states.warn
    return buildAnnotatedString {
        for (ch in value) {
            when {
                ch.isDigit() -> withStyle(SpanStyle(color = digit)) { append(ch) }
                !ch.isLetterOrDigit() && !ch.isWhitespace() -> withStyle(SpanStyle(color = symbol)) { append(ch) }
                else -> append(ch)
            }
        }
    }
}

/** Des points en nombre fixe : l'écran ne trahit pas la longueur de la valeur (l'API ne la dit pas). */
internal const val DOTS = "••••••••••••"

/** La barre de force (`.cf-bar`). */
@Composable
internal fun StrengthBar(tone: Tone, percent: Int) {
    val fg = toneColors(tone).second.let { if (tone == Tone.OK) states.ok else if (tone == Tone.WARN) states.warn else it }
    Box(Modifier.width(44.dp).height(4.dp).clip(RoundedCornerShape(2.dp)).background(MaterialTheme.colorScheme.surfaceContainerHighest)) {
        Box(Modifier.fillMaxWidth(percent / 100f).height(4.dp).background(if (tone == Tone.DANGER) MaterialTheme.colorScheme.error else fg))
    }
}

/** L'anneau des secondes du code 2FA (`.cf-ring`) : [share] de 1 (neuf) à 0, et les secondes au milieu. */
@Composable
internal fun TotpRing(share: Float, seconds: Int, size: Dp = 32.dp) {
    val track = MaterialTheme.colorScheme.surfaceContainerHighest
    val fill = MaterialTheme.colorScheme.primary
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(size)) {
            val w = 3.dp.toPx()
            val inset = w / 2
            val arc = Size(this.size.width - w, this.size.height - w)
            drawArc(track, 0f, 360f, false, Offset(inset, inset), arc, style = Stroke(w))
            drawArc(fill, -90f, 360f * share, false, Offset(inset, inset), arc, style = Stroke(w))
        }
        Text("$seconds", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Un code 2FA en gros chiffres (`.cf-totp`). */
@Composable
internal fun TotpText(code: String, big: Boolean = true) {
    Text(
        VaultWords.codeWords(code),
        fontFamily = FontFamily.Monospace,
        fontWeight = FontWeight.Medium,
        fontSize = if (big) 26.sp else 22.sp,
        letterSpacing = 1.5.sp,
    )
}

// ── Les quatre niveaux de Mika, en tuiles deux par deux ─────────────────

/**
 * « Pour Mika » (`.cf-niveaux`) : les quatre niveaux en tuiles 2 × 2 — leurs libellés ne tiennent pas sur une rangée de
 * téléphone —, et, dans un formulaire, une tuile « Comme la catégorie » en tête ([asCategory] : son libellé). La tuile
 * choisie est rose. Rien d'autre (la décision de l'utilisateur : ni la clé pour le code, ni « Qui s'en sert »).
 */
@Composable
internal fun LevelTiles(current: String, onPick: (String) -> Unit, enabled: Boolean = true, asCategory: String? = null) {
    Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (asCategory != null) {
            LevelTile(R.drawable.ic_m_folder, asCategory, current == fr.qwartz.mika.data.moi.vault.LEVEL_AS_CATEGORY, enabled, Modifier.fillMaxWidth()) {
                onPick(fr.qwartz.mika.data.moi.vault.LEVEL_AS_CATEGORY)
            }
        }
        for (row in VaultWords.LEVELS.chunked(2)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (l in row) {
                    LevelTile(levelIcon(l.code), l.label, current == l.code, enabled, Modifier.weight(1f)) { onPick(l.code) }
                }
            }
        }
    }
}

@Composable
private fun LevelTile(@DrawableRes icon: Int, label: String, on: Boolean, enabled: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val pink = mika
    val scheme = MaterialTheme.colorScheme
    Surface(
        shape = RoundedCornerShape(12.dp),
        color = if (on) pink.container else scheme.surface,
        border = BorderStroke(1.dp, if (on) pink.fill else pink.line),
        modifier = modifier.heightIn(min = 44.dp).selectable(selected = on, enabled = enabled, role = Role.RadioButton, onClick = onClick),
    ) {
        Row(Modifier.padding(horizontal = 10.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            MIcon(icon, null, size = 18.dp, tint = if (on) pink.onContainer else scheme.onSurfaceVariant)
            Spacer(Modifier.width(8.dp))
            Text(label, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Medium, color = if (on) pink.onContainer else scheme.onSurfaceVariant, maxLines = 2)
        }
    }
}

/** Un groupe de lignes (`.set-group`) dans une page déjà bordée : sans la marge de `SetGroup`. */
@Composable
internal fun FlatGroup(content: @Composable ColumnScope.() -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceContainerLow, modifier = Modifier.fillMaxWidth()) {
        Column(content = content)
    }
}

/** Le cadre rose de « Pour Mika » (`.cf-mika`) : son titre, puis ce qu'on y met. */
@Composable
internal fun MikaBox(title: String, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    val pink = mika
    Column(
        modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(pink.soft).border(1.dp, pink.line, RoundedCornerShape(16.dp)).padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            MIcon(R.drawable.ic_m_sparkle, null, size = 18.dp, tint = pink.accent)
            Spacer(Modifier.width(8.dp))
            Text(title, style = MaterialTheme.typography.titleSmall, color = pink.accent, modifier = Modifier.semantics { heading() })
        }
        content()
    }
}

/** Le pied d'une page du Coffre (`.cf-pied`) : un cadenas vert et une phrase. */
@Composable
internal fun LockNote(text: String, modifier: Modifier = Modifier, @DrawableRes icon: Int = R.drawable.ic_m_lock) {
    Row(modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 12.dp), verticalAlignment = Alignment.Top) {
        MIcon(icon, null, size = 14.dp, tint = states.ok, modifier = Modifier.padding(top = 2.dp))
        Spacer(Modifier.width(8.dp))
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Une puce ronde cliquable (un site : `.cf-site`). */
@Composable
internal fun OutlineChip(text: String, @DrawableRes icon: Int?, onClick: (() -> Unit)?) {
    val scheme = MaterialTheme.colorScheme
    Row(
        Modifier.clip(RoundedCornerShape(8.dp)).border(1.dp, scheme.outline, RoundedCornerShape(8.dp))
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .heightIn(min = 30.dp).padding(horizontal = 11.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            MIcon(icon, null, size = 13.dp, tint = scheme.onSurfaceVariant)
            Spacer(Modifier.width(5.dp))
        }
        Text(text, style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
    }
}
