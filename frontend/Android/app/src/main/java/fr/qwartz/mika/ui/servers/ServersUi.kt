package fr.qwartz.mika.ui.servers

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.Command
import fr.qwartz.mika.data.moi.servers.ServerLevels
import fr.qwartz.mika.data.moi.servers.ServersApi
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.Session
import fr.qwartz.mika.data.moi.servers.Terminals
import fr.qwartz.mika.data.moi.servers.Who
import fr.qwartz.mika.data.moi.servers.serversApi
import fr.qwartz.mika.data.moi.vault.VaultApi
import fr.qwartz.mika.data.moi.vault.vaultApi
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.components.MikaAvatar
import fr.qwartz.mika.ui.components.copyText
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.PersonAvatar
import fr.qwartz.mika.ui.shell.Tag
import fr.qwartz.mika.ui.shell.said
import fr.qwartz.mika.ui.shell.toneColors
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states
import kotlinx.coroutines.launch

/*
 * Ce que les écrans de Serveurs partagent (ADR 0331–0334, la maquette validée `ecrans/serveurs*.js`, `serveurs.css`) :
 * l'API et ce qu'ils prennent de la session, ce qu'un geste dit, l'icône d'une machine, le visage de qui, le niveau de
 * Mika (en marque et en tuiles 2 × 2), les cadres d'alerte, un bloc de code, une ligne de session, de commande.
 */

/** Ce que suivent les écrans de Serveurs : `serveurs` (ses machines nommées par leur numéro) — ADR 0308, § 2 bis. */
internal val SERVERS_TOPICS = setOf(Topics.SERVERS)

/**
 * Ce que les écrans de Serveurs prennent de la session : l'API, celle du Coffre (les entrées d'un compte, générer ou
 * importer une clé SSH), l'horloge, les terminaux ouverts sur ce téléphone. Un test JVM les donne sans le graphe.
 */
class ServersDeps(val api: ServersApi, val vault: VaultApi, val clock: () -> Long, val terminals: Terminals? = null) {
    constructor(graph: AppGraph) : this(graph.serversApi(), graph.vaultApi(), graph.clock::wallMs, graph.terminals)
}

/** Ce qu'un geste de Serveurs dit, en toast : un mot du serveur, ou une phrase de `strings_serveurs.xml`. */
sealed interface ServersSaid {
    data class Text(val text: String) : ServersSaid
    data class Res(@param:StringRes val id: Int, val args: List<String> = emptyList()) : ServersSaid

    companion object {
        fun of(e: MoiError): ServersSaid = Text(e.said)
    }
}

@Composable
internal fun rememberServersWords(): (ServersSaid) -> String {
    val res = LocalResources.current
    return remember(res) {
        { s: ServersSaid ->
            when (s) {
                is ServersSaid.Text -> s.text
                is ServersSaid.Res -> if (s.args.isEmpty()) res.getString(s.id) else res.getString(s.id, *s.args.toTypedArray())
            }
        }
    }
}

// ── Les niveaux de Mika ─────────────────────────────────────────────────

@DrawableRes
internal fun serverLevelIcon(level: String): Int = when (level) {
    ServerLevels.KNOWS -> R.drawable.ic_m_eye
    ServerLevels.ASK -> R.drawable.ic_m_shield
    ServerLevels.ALONE -> R.drawable.ic_m_bolt
    else -> R.drawable.ic_m_eye_off
}

/** Ce que Mika peut y faire, en marque (`.sv-lvl`) : rose quand elle s'y connecte. */
@Composable
internal fun LevelBadge(level: String, label: String = "") {
    val text = label.ifBlank { ServersWords.levelOf(level).label }
    val her = ServersWords.connects(level)
    val fg = if (her) mika.onContainer else MaterialTheme.colorScheme.onSurfaceVariant
    val bg = if (her) mika.container else MaterialTheme.colorScheme.surfaceContainerHigh
    Row(
        Modifier.heightIn(min = 22.dp).clip(RoundedCornerShape(6.dp)).background(bg).padding(horizontal = 8.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        MIcon(serverLevelIcon(level), null, size = 13.dp, tint = fg)
        Spacer(Modifier.width(4.dp))
        Text(text, color = fg, style = MaterialTheme.typography.labelMedium, maxLines = 1)
    }
}

/** Au bout d'une ligne de machine (`.sv-niv`) : l'icône seule, rose quand elle s'y connecte. */
@Composable
internal fun LevelDot(level: String) {
    val her = ServersWords.connects(level)
    val label = ServersWords.levelOf(level).label
    val described = stringResource(R.string.sv_level_of, label)
    Box(
        Modifier.size(28.dp).clip(CircleShape).background(if (her) mika.container else MaterialTheme.colorScheme.surfaceContainerHigh)
            .semantics { contentDescription = described },
        contentAlignment = Alignment.Center,
    ) {
        MIcon(serverLevelIcon(level), null, size = 15.dp, tint = if (her) mika.accent else MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/**
 * Les quatre niveaux de Mika sur une machine en tuiles 2 × 2 (celles du Coffre, `.cf-niveaux`) ; la tuile choisie est
 * rose, et sa phrase est dessous.
 */
@Composable
internal fun ServerLevelTiles(current: String, onPick: (String) -> Unit, enabled: Boolean = true) {
    Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (row in ServersWords.LEVELS.chunked(2)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (l in row) {
                    LevelTile(serverLevelIcon(l.code), l.label, current == l.code, enabled, Modifier.weight(1f)) { onPick(l.code) }
                }
            }
        }
        Text(ServersWords.levelOf(current).says, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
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

// ── Les visages, les icônes ─────────────────────────────────────────────

/** Le visage de qui : Mika, une personne (ses initiales), une personne oubliée. */
@Composable
internal fun WhoAvatar(who: Who?, size: Dp = 40.dp) {
    if (who?.her == true) {
        MikaAvatar(size)
    } else {
        val name = ServersWords.clean(who?.name.orEmpty()).ifBlank { ServersWords.whoName(who) }
        PersonAvatar(name, who?.key.orEmpty().ifBlank { name }, size)
    }
}

/** L'icône d'une machine (`.sv-mico`) : un serveur, l'empreinte quand sa clé d'hôte attend, et une pastille verte
 *  quand une session y est ouverte. */
@Composable
internal fun MachineIcon(pending: Boolean, open: Boolean, size: Dp = 40.dp) {
    val scheme = MaterialTheme.colorScheme
    Box(Modifier.size(size)) {
        Box(
            Modifier.size(size).clip(RoundedCornerShape(size * 0.3f)).background(if (pending) states.warnContainer else scheme.surfaceContainerHigh),
            contentAlignment = Alignment.Center,
        ) {
            MIcon(if (pending) R.drawable.ic_m_fingerprint else R.drawable.ic_m_server, null, size = size * 0.5f, tint = if (pending) states.warn else scheme.onSurfaceVariant)
        }
        if (open) {
            Box(
                Modifier.align(Alignment.BottomEnd).size(size * 0.3f).border(2.dp, scheme.surface, CircleShape).background(states.ok, CircleShape),
            )
        }
    }
}

/** Une icône dans un carré (`.sv-lead`) : rose pour ce que fait Mika, ambre pour ce qui attend. */
@Composable
internal fun LeadIcon(@DrawableRes icon: Int, tone: Tone = Tone.NEUTRAL, size: Dp = 40.dp) {
    val (bg, fg) = when (tone) {
        Tone.MIKA -> mika.container to mika.accent
        Tone.WARN -> states.warnContainer to states.warn
        else -> MaterialTheme.colorScheme.surfaceContainerHigh to MaterialTheme.colorScheme.onSurfaceVariant
    }
    Box(Modifier.size(size).clip(RoundedCornerShape(size * 0.3f)).background(bg), contentAlignment = Alignment.Center) {
        MIcon(icon, null, size = size * 0.5f, tint = fg)
    }
}

/** Le petit rond vert de « en cours ». */
@Composable
internal fun LiveDot() {
    Box(Modifier.size(8.dp).clip(CircleShape).background(states.ok))
}

// ── Les cadres ─────────────────────────────────────────────────────────

/** Un cadre d'alerte (`.sv-alerte`) : rose pour ce que Mika propose, ambre pour ce qui attend ; ses gestes dessous. */
@Composable
internal fun AlertCard(
    @DrawableRes icon: Int,
    title: String,
    text: String,
    tone: Tone,
    modifier: Modifier = Modifier,
    actions: @Composable RowScope.() -> Unit = {},
) {
    val (bg, fg) = when (tone) {
        Tone.MIKA -> mika.soft to mika.accent
        else -> toneColors(tone)
    }
    val border = if (tone == Tone.MIKA) mika.line else fg.copy(alpha = 0.3f)
    Column(
        modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp).clip(RoundedCornerShape(16.dp)).background(bg)
            .border(1.dp, border, RoundedCornerShape(16.dp)).padding(14.dp),
    ) {
        Row(verticalAlignment = Alignment.Top) {
            MIcon(icon, null, size = 20.dp, tint = fg)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurface)
                if (text.isNotBlank()) {
                    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp))
                }
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically, content = actions)
    }
}

/** Le cadre rose de « Ce que Mika peut y faire » (`.cf-mika`) : son titre, puis ce qu'on y met. */
@Composable
internal fun PinkBox(title: String, modifier: Modifier = Modifier, lead: (@Composable () -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp).clip(RoundedCornerShape(16.dp)).background(mika.soft)
            .border(1.dp, mika.line, RoundedCornerShape(16.dp)).padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (lead != null) lead() else MIcon(R.drawable.ic_m_sparkle, null, size = 18.dp, tint = mika.accent)
            Spacer(Modifier.width(8.dp))
            Text(title, style = MaterialTheme.typography.titleSmall, color = mika.accent, modifier = Modifier.semantics { heading() })
        }
        content()
    }
}

/** Les couleurs d'un écran de terminal (celles du client web et de la maquette). */
internal val TERM_BG = Color(0xFF0E1016)
internal val TERM_FG = Color(0xFFD9DCE6)
internal val TERM_DIM = Color(0xFF6D7387)
internal val TERM_GREEN = Color(0xFF7FDCA6)
internal val TERM_PINK = Color(0xFFFF8DB4)

private val CONTROL_BUT_NEWLINE = Regex("[\\u0000-\\u0009\\u000b-\\u001f\\u007f-\\u009f]")

/** Un bloc de code (`.sv-code`), sombre comme un terminal ; [prompt] : « $ » devant. */
@Composable
internal fun CodeBlock(text: String, modifier: Modifier = Modifier, prompt: Boolean = false, maxLines: Int = Int.MAX_VALUE) {
    val shown = remember(text, prompt) {
        buildAnnotatedString {
            if (prompt) {
                pushStyle(SpanStyle(color = TERM_DIM))
                append("$ ")
                pop()
            }
            // ses lignes gardées, rien d'autre de ce qui commande un écran
            append(text.replace(CONTROL_BUT_NEWLINE, ""))
        }
    }
    Box(
        modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(TERM_BG).horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp, vertical = 10.dp),
    ) {
        Text(shown, color = TERM_FG, fontFamily = FontFamily.Monospace, fontSize = 13.sp, lineHeight = 18.sp, maxLines = maxLines, softWrap = false)
    }
}

/** Un texte en police à chasse fixe, surligné là où il répond à la recherche. */
@Composable
internal fun highlighted(text: String, q: String): AnnotatedString {
    val mark = MaterialTheme.colorScheme.tertiaryContainer
    val clean = ServersWords.clean(text)
    return remember(clean, q, mark) {
        buildAnnotatedString {
            append(clean)
            for (r in ServersWords.highlights(clean, q)) {
                if (r.first >= 0 && r.last < clean.length) addStyle(SpanStyle(background = mark), r.first, r.last + 1)
            }
        }
    }
}

/** Une ligne de libellé et de valeur (`.sv-r`). */
@Composable
internal fun InfoRow(label: String, value: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 9.dp)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        value()
    }
}

/** Un groupe de lignes, bordé (`.set-group`), dans une page en liste. */
@Composable
internal fun ServersGroup(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceContainerLow, modifier = modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp)) {
        Column(content = content)
    }
}

/** Une note discrète (`.note`), son icône devant. */
@Composable
internal fun ServersNote(text: String, modifier: Modifier = Modifier, @DrawableRes icon: Int? = R.drawable.ic_m_info) {
    Row(modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp), verticalAlignment = Alignment.Top) {
        if (icon != null) {
            MIcon(icon, null, size = 14.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp))
            Spacer(Modifier.width(8.dp))
        }
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Le champ de la recherche des commandes (`.cx-search`). */
@Composable
internal fun ServersSearchField(query: String, hint: String, onQuery: (String) -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val label = stringResource(R.string.sv_search_label)
    Surface(
        shape = RoundedCornerShape(28.dp),
        color = scheme.surfaceContainerHigh,
        modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 6.dp).heightIn(min = 48.dp),
    ) {
        Row(Modifier.padding(start = 16.dp, end = 12.dp, top = 12.dp, bottom = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            MIcon(R.drawable.ic_m_search, null, size = 20.dp, tint = scheme.onSurfaceVariant)
            Spacer(Modifier.width(10.dp))
            Box(Modifier.weight(1f)) {
                if (query.isEmpty()) Text(hint, style = MaterialTheme.typography.bodyLarge, color = scheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                BasicTextField(
                    value = query,
                    onValueChange = onQuery,
                    singleLine = true,
                    textStyle = TextStyle(color = scheme.onSurface, fontSize = 16.sp, fontFamily = FontFamily.Monospace),
                    cursorBrush = SolidColor(scheme.primary),
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, autoCorrectEnabled = false, imeAction = ImeAction.Search),
                    modifier = Modifier.fillMaxWidth().semantics { contentDescription = label },
                )
            }
            if (query.isNotEmpty()) {
                MIcon(R.drawable.ic_m_x, stringResource(R.string.sv_search_clear), size = 20.dp, tint = scheme.onSurfaceVariant, modifier = Modifier.clickable { onQuery("") })
            }
        }
    }
}

/** Des puces de choix (`.chips`), la choisie cochée. */
@Composable
internal fun ChoiceChips(options: List<Pair<String, String>>, selected: String, onPick: (String) -> Unit, counts: Map<String, Int> = emptyMap(), pinkKey: String? = null) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((k, label) in options) {
            val n = counts[k]
            FilterChip(
                selected = k == selected,
                onClick = { onPick(k) },
                label = { Text(if (n != null) "$label  $n" else label, color = if (k == pinkKey) mika.accent else Color.Unspecified) },
                leadingIcon = if (k == selected) ({ MIcon(R.drawable.ic_m_check, null, size = 16.dp) }) else null,
            )
        }
    }
}

/** Copier un texte qui n'a rien de secret (une clé publique, une empreinte, une commande), et le dire. */
@Composable
internal fun rememberCopy(): (String, String) -> Unit {
    val clipboard = LocalClipboard.current
    val scope = rememberCoroutineScope()
    val shell = LocalShell.current
    return remember(clipboard, scope, shell) {
        { text: String, said: String ->
            scope.launch {
                copyText(clipboard, text)
                shell.toast(said)
            }
        }
    }
}

// ── Les lignes ─────────────────────────────────────────────────────────

/** Une session (`.sv-sli`) : qui, quelle machine ou quel compte, d'où, par où ; l'heure et son issue au bout. */
@Composable
internal fun SessionLine(s: Session, withMachine: Boolean, now: Long, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val her = s.who.her
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).background(if (her) mika.soft.copy(alpha = 0.5f) else Color.Transparent)
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        WhoAvatar(s.who)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            val what = if (withMachine) ServersWords.clean(s.machine.key) else ServersWords.clean(s.user)
            Text("${ServersWords.whoName(s.who)} · $what", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            val parts = buildList {
                add(ServersWords.originWords(s.origin))
                if (withMachine) add(ServersWords.clean(s.user))
                add(ServersWords.routeWords(s.route))
            }
            Text(parts.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (s.forWho != null && her) {
                Text(stringResource(R.string.sv_session_for, ServersWords.whoInline(s.forWho)), style = MaterialTheme.typography.bodySmall, color = mika.accent, maxLines = 1)
            }
            if (s.open && !s.who.me) {
                Text(stringResource(R.string.sv_session_replay_until), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 2)
            }
            if (s.mikaCut) Text(stringResource(R.string.sv_session_mika_cut), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
        }
        Spacer(Modifier.width(8.dp))
        Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(4.dp)) {
            val start = ServersWords.hhmm(s.started)
            val shown = when {
                s.open -> stringResource(R.string.sv_since, start)
                s.ended > 0 && ServersWords.hhmm(s.ended) != start -> "$start–${ServersWords.hhmm(s.ended)}"
                else -> start
            }
            Text(shown, style = MaterialTheme.typography.labelMedium, color = scheme.onSurfaceVariant)
            when {
                s.open -> Tag(stringResource(R.string.sv_running), Tone.OK)
                else -> {
                    val exit = ServersWords.exitOf(s.open, s.exits)
                    if (exit != null && exit != 0) Tag(stringResource(R.string.sv_exit_code, exit.toString()), Tone.DANGER)
                    else if (s.ended > s.started) Text(ServersWords.durationWords(s.ended - s.started), style = MaterialTheme.typography.labelSmall, color = scheme.onSurfaceVariant)
                }
            }
        }
    }
}

/** Une commande trouvée (`.sv-fli`) : quand, qui, où, la commande surlignée ; ▶ la rejoue à ce moment. */
@Composable
internal fun CommandHit(c: Command, q: String, now: Long, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val her = c.who.her
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).background(if (her) mika.soft.copy(alpha = 0.5f) else Color.Transparent)
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        WhoAvatar(c.who, 32.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(
                listOf(ServersWords.whenWords(c.at, now), ServersWords.whoName(c.who), ServersWords.clean(c.machineKey), ServersWords.clean(c.user)).filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
            Text(highlighted(c.text, q), fontFamily = FontFamily.Monospace, fontSize = 14.sp, maxLines = 3, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.width(8.dp))
        MIcon(R.drawable.ic_m_play, stringResource(R.string.sv_replay_here), size = 20.dp, tint = scheme.primary)
    }
}

/** Ce qui s'y passe, une commande (`.sv-ali`) : quand, qui, comment ; la commande, sa dernière ligne de sortie, son issue. */
@Composable
internal fun ActivityLine(c: Command, now: Long, onClick: (() -> Unit)?) {
    val scheme = MaterialTheme.colorScheme
    val her = c.who.her
    val how = when {
        c.source == "reperee" -> stringResource(R.string.sv_act_spotted)
        c.grantedBy != null -> if (c.grant == "trente") stringResource(R.string.sv_act_granted_30, ServersWords.whoInline(c.grantedBy)) else stringResource(R.string.sv_act_granted, ServersWords.whoInline(c.grantedBy))
        c.grant == "procedure" -> stringResource(R.string.sv_act_procedure)
        else -> stringResource(R.string.sv_act_channel)
    }
    Row(
        Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .background(if (her) mika.soft.copy(alpha = 0.5f) else Color.Transparent).padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.Top,
    ) {
        WhoAvatar(c.who, 32.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text("${ServersWords.whenWords(c.at, now)} · ${ServersWords.whoName(c.who)} · $how", style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(ServersWords.clean(c.text), fontFamily = FontFamily.Monospace, fontSize = 14.sp, maxLines = 3, overflow = TextOverflow.Ellipsis)
            val out = c.output.split('\n').map { it.trim() }.lastOrNull { it.isNotEmpty() }.orEmpty()
            if (out.isNotEmpty()) Text(ServersWords.clean(out).take(160), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.width(8.dp))
        when {
            c.sensitive.isNotEmpty() -> Tag(stringResource(R.string.sv_act_sensitive), Tone.WARN, R.drawable.ic_m_shield)
            c.exitStatus == null -> Unit
            c.exitStatus == 0 -> Tag(stringResource(R.string.sv_act_done), Tone.OK, R.drawable.ic_m_check)
            else -> Tag(stringResource(R.string.sv_exit_code, c.exitStatus.toString()), Tone.DANGER, R.drawable.ic_m_x)
        }
    }
}

/** Un titre de groupe et son compte (`.list-head` + `.sv-lh-n`), avec un geste au bout. */
@Composable
internal fun HeadWithCount(text: String, count: Int? = null, pink: Boolean = false, trailing: @Composable RowScope.() -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 14.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(
            text,
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.Medium,
            color = if (pink) mika.accent else MaterialTheme.colorScheme.primary,
            modifier = Modifier.semantics { heading() },
        )
        if (count != null) {
            Spacer(Modifier.width(8.dp))
            Text(count.toString(), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.weight(1f))
        trailing()
    }
}
