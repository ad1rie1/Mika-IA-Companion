package fr.qwartz.mika.ui.servers

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.R
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.Accord
import fr.qwartz.mika.data.moi.servers.AccordDecisions
import fr.qwartz.mika.data.moi.servers.HostKeyStates
import fr.qwartz.mika.data.moi.servers.InjectEntry
import fr.qwartz.mika.data.moi.servers.Machine
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.PanelLine
import fr.qwartz.mika.data.moi.servers.ServerAccount
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.TermKey
import fr.qwartz.mika.data.moi.servers.TerminalKeys
import fr.qwartz.mika.data.moi.servers.TermMods
import fr.qwartz.mika.data.moi.servers.TerminalIn
import fr.qwartz.mika.data.moi.servers.TerminalPhase
import fr.qwartz.mika.data.moi.servers.TerminalSession
import fr.qwartz.mika.data.moi.servers.TerminalState
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.shell.CountPill
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MikaFace
import fr.qwartz.mika.ui.shell.Tag
import fr.qwartz.mika.ui.shell.said
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states

/*
 * Les morceaux du terminal (la maquette validée `ecrans/serveurs-terminal.js`) : la barre de touches, la ligne et le
 * panneau de Mika, la carte d'une de ses demandes, la première connexion (la clé d'hôte), la ligne d'état, le pied
 * d'une session fermée, et les feuilles Injecter, Tes terminaux, Ouvrir avec le compte.
 */

// ── La barre de touches ─────────────────────────────────────────────────

/** Une touche de la barre : son libellé, ce qu'elle tape. */
private sealed interface BarKey {
    val label: String

    data class Special(override val label: String, val key: TermKey) : BarKey
    data class Text(override val label: String) : BarKey
    data object Ctrl : BarKey {
        override val label = "Ctrl"
    }
    data object Alt : BarKey {
        override val label = "Alt"
    }
    data object Keyboard : BarKey {
        override val label = ""
    }
}

private val ROW_1: List<BarKey> = listOf(
    BarKey.Special(either("Échap", "Esc"), TermKey.ESC), BarKey.Special("Tab", TermKey.TAB), BarKey.Ctrl, BarKey.Alt, BarKey.Text("~"),
    BarKey.Special("↑", TermKey.UP), BarKey.Keyboard,
)
private val ROW_2: List<BarKey> = listOf(
    BarKey.Text("|"), BarKey.Text("/"), BarKey.Text("-"), BarKey.Text(":"),
    BarKey.Special("←", TermKey.LEFT), BarKey.Special("↓", TermKey.DOWN), BarKey.Special("→", TermKey.RIGHT),
)

/**
 * Les touches que le clavier du téléphone n'a pas, comme Termux : deux rangées en portrait, une en paysage. Ctrl et Alt
 * restent appuyés pour la touche suivante ; un appui long sur une flèche donne Page préc., Page suiv., Début, Fin.
 */
@Composable
internal fun KeyBar(
    mods: TermMods,
    enabled: Boolean,
    keyboardOpen: Boolean,
    oneRow: Boolean,
    onMods: (TermMods) -> Unit,
    onKey: (TermKey) -> Unit,
    onText: (String) -> Unit,
    onKeyboard: () -> Unit,
) {
    val rows = if (oneRow) listOf(ROW_1 + ROW_2) else listOf(ROW_1, ROW_2)
    Column(Modifier.fillMaxWidth().background(TERM_BG).padding(horizontal = 4.dp, vertical = 3.dp)) {
        for (row in rows) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                for (k in row) KeyCap(k, mods, enabled, keyboardOpen, onMods, onKey, onText, onKeyboard)
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun RowScope.KeyCap(
    k: BarKey,
    mods: TermMods,
    enabled: Boolean,
    keyboardOpen: Boolean,
    onMods: (TermMods) -> Unit,
    onKey: (TermKey) -> Unit,
    onText: (String) -> Unit,
    onKeyboard: () -> Unit,
) {
    val on = when (k) {
        BarKey.Ctrl -> mods.ctrl
        BarKey.Alt -> mods.alt
        BarKey.Keyboard -> keyboardOpen
        else -> false
    }
    val described = when (k) {
        BarKey.Keyboard -> stringResource(if (keyboardOpen) R.string.sv_key_keyboard_close else R.string.sv_key_keyboard_open)
        else -> k.label
    }
    val live = enabled || k == BarKey.Keyboard
    Box(
        Modifier.weight(1f).heightIn(min = 38.dp).padding(vertical = 2.dp)
            .background(if (on) mika.fill.copy(alpha = 0.35f) else Color(0xFF1B1F2A), RoundedCornerShape(6.dp))
            .combinedClickable(
                enabled = live,
                role = Role.Button,
                onClickLabel = described,
                onLongClick = (k as? BarKey.Special)?.let { s -> TerminalKeys.long(s.key)?.let { l -> { onKey(l) } } },
                onClick = {
                    when (k) {
                        BarKey.Ctrl -> onMods(mods.copy(ctrl = !mods.ctrl))
                        BarKey.Alt -> onMods(mods.copy(alt = !mods.alt))
                        BarKey.Keyboard -> onKeyboard()
                        is BarKey.Special -> onKey(k.key)
                        is BarKey.Text -> onText(k.label)
                    }
                },
            )
            .semantics { contentDescription = described },
        contentAlignment = Alignment.Center,
    ) {
        if (k == BarKey.Keyboard) {
            MIcon(R.drawable.ic_m_keyboard, null, size = 18.dp, tint = if (on) mika.onContainer else TERM_FG)
        } else {
            Text(
                k.label, color = if (!live) TERM_DIM else if (on) Color.White else TERM_FG, fontFamily = FontFamily.Monospace, fontSize = 13.sp,
                fontWeight = if (on) FontWeight.Bold else FontWeight.Normal, maxLines = 1,
            )
        }
    }
}

// ── La ligne d'état, la première connexion, la fin ──────────────────────

/** Sous l'écran : l'adresse, la clé d'hôte vérifiée, la taille, « enregistré » (l'écran et les commandes, pas les frappes). */
@Composable
internal fun StatusLine(state: TerminalState, m: MachineDetail?, size: Pair<Int, Int>?) {
    val parts = when (state.phase) {
        TerminalPhase.HOST_KEY -> listOf(stringResource(R.string.sv_term_status_host_key), stringResource(R.string.sv_term_status_nothing_kept))
        TerminalPhase.READY -> listOfNotNull(
            m?.let { ServersWords.clean(it.address.ifBlank { it.host }) + ":" + it.port },
            state.ready?.hostKey?.algorithm?.takeIf { it.isNotBlank() }?.let { stringResource(R.string.sv_term_status_checked, ServersWords.sshTypeWords(ServersWords.clean(it))) },
            size?.let { "${it.first} × ${it.second}" },
            stringResource(R.string.sv_term_status_recorded),
        )
        TerminalPhase.CONNECTING -> listOf(stringResource(R.string.sv_term_status_connecting))
        else -> listOf(stringResource(R.string.sv_term_status_offline))
    }
    Text(
        parts.joinToString("  ·  "),
        color = TERM_DIM, fontFamily = FontFamily.Monospace, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
        modifier = Modifier.fillMaxWidth().background(TERM_BG).padding(horizontal = 10.dp, vertical = 3.dp),
    )
}

/**
 * La première connexion (ou une clé changée) : l'empreinte à comparer, la commande qui l'affiche sur la machine ;
 * « C'est la bonne, se connecter » au propriétaire seul — une personne à qui on la partage lit « à confirmer par … ».
 */
@Composable
internal fun HostKeySection(ask: TerminalIn.HostKeyAsk, name: String, onCancel: () -> Unit, onConfirm: () -> Unit) {
    val copy = rememberCopy()
    val copied = stringResource(R.string.sv_fingerprint_copied)
    val changed = ask.state == HostKeyStates.CHANGED
    Surface(color = if (changed) states.warnContainer else MaterialTheme.colorScheme.surfaceContainer) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                MIcon(R.drawable.ic_m_fingerprint, null, size = 20.dp, tint = if (changed) states.warn else MaterialTheme.colorScheme.primary)
                Spacer(Modifier.width(10.dp))
                Text(
                    stringResource(if (changed) R.string.sv_host_key_changed_title else R.string.sv_host_key_first_title, name),
                    style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                )
            }
            Text(
                stringResource(if (changed) R.string.sv_host_key_changed_text else R.string.sv_host_key_first_text),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(
                Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, RoundedCornerShape(10.dp)).padding(start = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Tag(ServersWords.sshTypeWords(ServersWords.clean(ask.algorithm)), Tone.NEUTRAL)
                Spacer(Modifier.width(8.dp))
                Text(ServersWords.clean(ask.fingerprint), fontFamily = FontFamily.Monospace, fontSize = 12.sp, modifier = Modifier.weight(1f))
                IconButton(onClick = { copy(ServersWords.clean(ask.fingerprint), copied) }) {
                    MIcon(R.drawable.ic_m_copy, stringResource(R.string.sv_copy_fingerprint), size = 18.dp)
                }
            }
            if (changed && ask.expected.isNotBlank()) {
                Text(
                    stringResource(R.string.sv_host_key_expected, ServersWords.clean(ask.expected)),
                    style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Row(verticalAlignment = Alignment.Top) {
                MIcon(R.drawable.ic_m_sparkle, null, size = 14.dp, tint = mika.accent, modifier = Modifier.padding(top = 2.dp))
                Spacer(Modifier.width(6.dp))
                Text(stringResource(R.string.sv_host_key_mika_never), style = MaterialTheme.typography.bodySmall, color = mika.accent)
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
                if (!ask.canConfirm) {
                    Text(
                        stringResource(R.string.sv_host_key_to_confirm_by, ServersWords.clean(ask.owner.name).ifBlank { stringResource(R.string.sv_its_owner) }),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f),
                    )
                }
                TextButton(onClick = onCancel) { Text(stringResource(R.string.sv_cancel)) }
                if (ask.canConfirm) {
                    Button(onClick = onConfirm) {
                        MIcon(R.drawable.ic_m_check, null, size = 16.dp)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(R.string.sv_host_key_confirm))
                    }
                }
            }
        }
    }
}

/** Le pied d'une session fermée (ou qui n'a pas abouti) : pourquoi, Rouvrir, Fermer. */
@Composable
internal fun ClosedBar(state: TerminalState, onReopen: () -> Unit, onForget: () -> Unit) {
    val closed = state.closed
    val text = when {
        state.phase == TerminalPhase.FAILED -> state.failure
        closed != null -> stringResource(R.string.sv_term_closed_reason, ServersWords.clean(closed.reason)) +
            (closed.by?.let { " (" + stringResource(R.string.sv_by_name, ServersWords.clean(it.name)) + ")" } ?: "") +
            (closed.exitStatus?.let { " · code $it" } ?: "")
        else -> stringResource(R.string.sv_term_closed)
    }
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                MIcon(if (state.phase == TerminalPhase.FAILED) R.drawable.ic_m_alert else R.drawable.ic_m_history, null, size = 18.dp,
                    tint = if (state.phase == TerminalPhase.FAILED) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.width(10.dp))
                Text(text, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            }
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.End) {
                TextButton(onClick = onForget) { Text(stringResource(R.string.sv_term_forget)) }
                Spacer(Modifier.width(8.dp))
                FilledTonalButton(onClick = onReopen) {
                    MIcon(R.drawable.ic_m_refresh, null, size = 16.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.sv_term_reopen))
                }
            }
        }
    }
}

// ── Mika : sa ligne, son panneau ────────────────────────────────────────

/** Ce que dit la ligne de Mika sous l'écran. */
@Composable
private fun stripWords(state: TerminalState): String {
    val m = state.mika
    val done = state.panel.size
    val waiting = state.accords.size
    return when {
        m.cut -> stringResource(R.string.sv_mika_strip_cut)
        !ServersWords.connects(m.level) || (done == 0 && waiting == 0) -> stringResource(R.string.sv_mika_strip_idle, ServersWords.levelOf(m.level).label)
        waiting > 0 -> pluralWords(R.plurals.sv_mika_commands, done) + " · " + pluralWords(R.plurals.sv_mika_waiting, waiting)
        else -> pluralWords(R.plurals.sv_mika_commands, done)
    }
}

@Composable
private fun pluralWords(id: Int, n: Int): String = pluralStringResource(id, n, n)

/** La ligne rose de Mika, sous l'écran : son canal sur ta session, ce qui attend ton accord. Touchée : le panneau. */
@Composable
internal fun MikaStrip(state: TerminalState, onOpen: () -> Unit) {
    val active = ServersWords.herActive(state.mika.cut, state.panel.size, state.accords.size)
    Row(
        Modifier.fillMaxWidth().background(if (active) mika.soft else MaterialTheme.colorScheme.surfaceContainer).clickable(onClick = onOpen)
            .padding(horizontal = 12.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        MikaFace(24.dp)
        Spacer(Modifier.width(10.dp))
        Text(
            buildString {
                append("Mika · ")
                append(stripWords(state))
            },
            style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
        )
        if (state.accords.isNotEmpty()) {
            CountPill(state.accords.size, pink = true)
            Spacer(Modifier.width(6.dp))
        }
        MIcon(R.drawable.ic_m_chev_up, stringResource(R.string.sv_mika_panel_open), size = 18.dp)
    }
}

/**
 * Le panneau de Mika, à côté du shell et pas dedans : son niveau, ses commandes et leurs sorties, ses demandes
 * (Refuser · Accorder 30 min · Accorder), « Couper Mika » ; coupée : « Lui rendre ta session ».
 */
@Composable
internal fun MikaPanel(
    t: TerminalSession,
    state: TerminalState,
    m: MachineDetail?,
    vm: TerminalViewModel,
    landscape: Boolean,
    onClose: () -> Unit,
    onCut: () -> Unit,
    onLevel: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val mk = state.mika
    val active = ServersWords.herActive(mk.cut, state.panel.size, state.accords.size)
    val ready = state.phase == TerminalPhase.READY
    Column(modifier.background(MaterialTheme.colorScheme.surface)) {
        Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 4.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            MikaFace(32.dp)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.sv_mika_row), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Text(
                    when {
                        mk.cut -> stringResource(R.string.sv_mika_panel_cut_sub)
                        active -> stringResource(R.string.sv_mika_panel_active_sub)
                        else -> stringResource(R.string.sv_mika_panel_level_sub, t.key, mk.levelLabel.ifBlank { ServersWords.levelOf(mk.level).label })
                    },
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
            IconButton(onClick = onClose) { MIcon(if (landscape) R.drawable.ic_m_chev_right else R.drawable.ic_m_chev_down, stringResource(R.string.sv_mika_panel_close)) }
        }
        HorizontalDivider()
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(vertical = 6.dp)) {
            if (ready && mk.level.isNotBlank()) {
                Row(Modifier.padding(horizontal = 14.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(stringResource(R.string.sv_mika_level_on, t.key), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.width(6.dp))
                    LevelBadge(mk.level, mk.levelLabel.ifBlank { ServersWords.levelOf(mk.level).label })
                    if (m?.can?.level == true) TextButton(onClick = onLevel) { Text(stringResource(R.string.sv_set)) }
                }
            }
            val lines = state.panel
            when {
                state.phase == TerminalPhase.CLOSED || state.phase == TerminalPhase.FAILED -> PanelEmpty(
                    R.drawable.ic_m_history,
                    stringResource(if (state.phase == TerminalPhase.CLOSED) R.string.sv_mika_panel_closed else R.string.sv_mika_panel_no_session),
                    stringResource(if (state.phase == TerminalPhase.CLOSED) R.string.sv_mika_panel_closed_text else R.string.sv_mika_panel_no_session_text),
                )
                !ready -> PanelEmpty(R.drawable.ic_m_terminal, stringResource(R.string.sv_mika_panel_not_yet), stringResource(R.string.sv_mika_panel_not_yet_text))
                !ServersWords.connects(mk.level) -> PanelEmpty(
                    R.drawable.ic_m_eye,
                    stringResource(R.string.sv_mika_panel_not_here),
                    stringResource(R.string.sv_mika_panel_not_here_text, mk.levelLabel.ifBlank { ServersWords.levelOf(mk.level).label }, ServersWords.levelOf(mk.level).says),
                ) {
                    if (m?.can?.level == true) FilledTonalButton(onClick = onLevel) { Text(stringResource(R.string.sv_mika_set_level)) }
                }
                lines.isEmpty() && state.accords.isEmpty() && !mk.cut -> PanelEmpty(
                    R.drawable.ic_m_terminal,
                    stringResource(R.string.sv_mika_panel_nothing),
                    stringResource(R.string.sv_mika_panel_nothing_text, mk.levelLabel.ifBlank { ServersWords.levelOf(mk.level).label }, t.key),
                )
                else -> Unit
            }
            for (l in lines) PanelCommand(l)
            if (mk.cut && ready) {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp).background(MaterialTheme.colorScheme.surfaceContainer, RoundedCornerShape(12.dp)).padding(12.dp),
                    verticalAlignment = Alignment.Top,
                ) {
                    MIcon(R.drawable.ic_m_scissors, null, size = 18.dp)
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(stringResource(R.string.sv_mika_cut_title), style = MaterialTheme.typography.titleSmall)
                        Text(stringResource(R.string.sv_mika_cut_text), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        FilledTonalButton(onClick = { t.cutMika(false) }, modifier = Modifier.padding(top = 6.dp)) { Text(stringResource(R.string.sv_mika_give_back)) }
                    }
                }
            } else if (ready) {
                for (a in state.accords) {
                    AccordCard(a, busy = a.id in vm.deciding, where = AccordPlace.TERMINAL, onDecide = { vm.decide(a, it) }, modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp))
                }
            }
        }
        if (ready && ServersWords.connects(mk.level) && !mk.cut) {
            HorizontalDivider()
            Column(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp)) {
                OutlinedButton(onClick = onCut) {
                    MIcon(R.drawable.ic_m_scissors, null, size = 16.dp, tint = MaterialTheme.colorScheme.error)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.sv_mika_cut), color = MaterialTheme.colorScheme.error)
                }
                Text(stringResource(R.string.sv_mika_cut_help), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun PanelEmpty(icon: Int, title: String, text: String, action: @Composable ColumnScope.() -> Unit = {}) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 14.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        MIcon(icon, null, size = 24.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(title, style = MaterialTheme.typography.titleSmall)
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        action()
    }
}

/** Une commande de Mika sur ta session, et ce qui en est sorti. */
@Composable
private fun PanelCommand(l: PanelLine) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                ServersWords.clean(l.text), fontFamily = FontFamily.Monospace, fontSize = 12.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            if (l.grant == "trente") {
                Spacer(Modifier.width(4.dp))
                Tag(stringResource(R.string.sv_thirty_tag), Tone.MIKA)
            }
            Spacer(Modifier.width(4.dp))
            if (!l.done) Tag(stringResource(R.string.sv_running), Tone.INFO) else Tag("${l.exitStatus ?: 0}", if ((l.exitStatus ?: 0) != 0) Tone.DANGER else Tone.OK)
        }
        if (l.output.isNotBlank()) CodeBlock(l.output, Modifier.padding(top = 4.dp), maxLines = 12)
    }
}

/** Où est la carte d'une demande : le terminal, ou le chat (la même carte est à l'autre endroit). */
internal enum class AccordPlace { TERMINAL, CHAT }

/**
 * La carte d'une demande de Mika (`bastion.run`, `bastion.sensitive`) : ce qu'elle voudrait faire, la commande exacte,
 * Refuser · Accorder 30 min (jamais pour une commande sensible) · Accorder — au propriétaire seul.
 */
@Composable
internal fun AccordCard(a: Accord, busy: Boolean, where: AccordPlace, onDecide: (String) -> Unit, modifier: Modifier = Modifier) {
    val now = rememberNow()
    var more by rememberSaveable(a.id) { mutableStateOf(false) }
    val thirty = ServersWords.offersThirty(a.capability, a.choices)
    Column(
        modifier.fillMaxWidth().border(1.dp, mika.line, RoundedCornerShape(14.dp)).background(mika.soft, RoundedCornerShape(14.dp)).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(verticalAlignment = Alignment.Top) {
            MIcon(R.drawable.ic_m_shield, null, size = 18.dp, tint = mika.accent)
            Spacer(Modifier.width(8.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    ServersWords.accordVerb(a.op) + " " + stringResource(R.string.sv_on_machine, ServersWords.clean(a.machine.name)),
                    style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                )
                Text(
                    listOfNotNull(
                        if (a.sensitive) stringResource(R.string.sv_accord_sensitive) else null,
                        if (a.expires > 0) stringResource(R.string.sv_accord_expires, ServersWords.remaining(a.expires, now)) else null,
                        if (busy) stringResource(R.string.sv_sending) else null,
                    ).joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        CodeBlock(ServersWords.accordCommand(a.text).ifBlank { a.text }, prompt = true, maxLines = 6)
        Row(
            Modifier.clickable { more = !more }.padding(vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            MIcon(if (more) R.drawable.ic_m_chev_up else R.drawable.ic_m_chev_down, null, size = 14.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.width(4.dp))
            Text(stringResource(R.string.sv_accord_more), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (more) {
            CodeBlock(a.text.ifBlank { stringResource(R.string.sv_nothing_to_show) })
            Text(
                (if (a.sensitive) stringResource(R.string.sv_accord_help_sensitive) else stringResource(R.string.sv_accord_help_run) + if (thirty) " " + stringResource(R.string.sv_accord_help_thirty, ServersWords.clean(a.machine.name)) else "") +
                    " " + stringResource(if (where == AccordPlace.TERMINAL) R.string.sv_accord_also_chat else R.string.sv_accord_also_terminal),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (a.blocked.isNotBlank()) {
            Text(ServersWords.clean(a.blocked), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        }
        if (a.choices.isEmpty() || !a.mine) {
            Text(
                stringResource(R.string.sv_accord_owner_decides, ServersWords.whoName(a.owner, full = true)),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp, Alignment.End), verticalAlignment = Alignment.CenterVertically) {
                if (AccordDecisions.REFUSE in a.choices) TextButton(onClick = { onDecide(AccordDecisions.REFUSE) }, enabled = !busy) { Text(stringResource(R.string.sv_refuse)) }
                if (thirty) {
                    TextButton(onClick = { onDecide(AccordDecisions.THIRTY) }, enabled = !busy) {
                        MIcon(R.drawable.ic_m_clock, null, size = 16.dp)
                        Spacer(Modifier.width(4.dp))
                        Text(stringResource(R.string.sv_accord_thirty))
                    }
                }
                if (AccordDecisions.ACCEPT in a.choices) {
                    Button(onClick = { onDecide(AccordDecisions.ACCEPT) }, enabled = !busy && a.blocked.isBlank()) {
                        MIcon(R.drawable.ic_m_check, null, size = 16.dp)
                        Spacer(Modifier.width(4.dp))
                        Text(stringResource(R.string.sv_accord_accept))
                    }
                }
            }
        }
    }
}

// ── Les feuilles ────────────────────────────────────────────────────────

/**
 * « Injecter dans … » : tes entrées du coffre, celles des comptes de la machine d'abord. Le serveur tape la valeur dans
 * la session ; le téléphone ne la reçoit jamais, l'enregistrement note seulement le nom de l'entrée.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun InjectSheet(t: TerminalSession, state: TerminalState, m: MachineDetail?, onDismiss: () -> Unit) {
    var q by rememberSaveable { mutableStateOf("") }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.sv_inject_title, t.key), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp))
            Row(Modifier.padding(horizontal = 24.dp, vertical = 6.dp), verticalAlignment = Alignment.Top) {
                MIcon(R.drawable.ic_m_lock, null, size = 14.dp, tint = states.ok, modifier = Modifier.padding(top = 2.dp))
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_inject_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            OutlinedTextField(
                value = q, onValueChange = { q = it.take(80) }, singleLine = true,
                placeholder = { Text(stringResource(R.string.sv_inject_search)) },
                leadingIcon = { MIcon(R.drawable.ic_m_search, null, size = 18.dp) },
                modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 4.dp),
            )
            val all = state.entries
            Column(Modifier.verticalScroll(rememberScrollState())) {
                if (all == null) {
                    Text(stringResource(R.string.sv_loading), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(24.dp))
                } else {
                    val shown = all.filter { e -> q.isBlank() || e.name.contains(q.trim(), ignoreCase = true) || e.login.contains(q.trim(), ignoreCase = true) }
                    val forHere = m?.accounts?.map { it.entry.id }?.toSet().orEmpty()
                    val (here, elsewhere) = shown.partition { it.id in forHere }
                    if (shown.isEmpty()) Text(stringResource(R.string.sv_inject_none), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(24.dp))
                    if (here.isNotEmpty()) {
                        HeadWithCount(stringResource(R.string.sv_inject_for, t.key))
                        for (e in here) InjectLine(e) {
                            t.inject(e.id)
                            onDismiss()
                        }
                    }
                    if (elsewhere.isNotEmpty()) {
                        HeadWithCount(stringResource(R.string.sv_inject_elsewhere))
                        for (e in elsewhere) InjectLine(e) {
                            t.inject(e.id)
                            onDismiss()
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun InjectLine(e: InjectEntry, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 20.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        LeadIcon(if (e.kind == VaultKinds.SSH) R.drawable.ic_m_terminal else R.drawable.ic_m_key, size = 36.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(ServersWords.clean(e.name), style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                listOf(ServersWords.clean(e.kindLabel), ServersWords.clean(e.login), if (!e.mine && e.owner.isNotBlank()) stringResource(R.string.sv_entry_of, ServersWords.clean(e.owner)) else "")
                    .filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

/** « Tes terminaux » : ceux ouverts sur ce téléphone (toucher : y aller ; ✕ : oublier un fermé), puis en ouvrir un autre. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TerminalsSheet(
    list: List<TerminalSession>,
    states: Map<Long, TerminalState>,
    current: Long,
    machines: Load<List<Machine>>?,
    onGo: (TerminalSession) -> Unit,
    onForget: (TerminalSession) -> Unit,
    onOpen: (Machine) -> Unit,
    onDismiss: () -> Unit,
) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.sv_terminals_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            for (x in list) {
                val st = states[x.id] ?: TerminalState()
                val sub = when (st.phase) {
                    TerminalPhase.HOST_KEY -> stringResource(R.string.sv_host_key_to_confirm_low)
                    TerminalPhase.READY -> listOfNotNull(
                        st.ready?.account?.user?.let(ServersWords::clean),
                        stringResource(R.string.sv_since, ServersWords.hhmm(st.readyAt)),
                        if (st.mika.cut) stringResource(R.string.sv_mika_cut_short) else if (ServersWords.herActive(false, st.panel.size, st.accords.size)) stringResource(R.string.sv_mika_jumps_short) else null,
                    ).joinToString(" · ")
                    TerminalPhase.CONNECTING -> stringResource(R.string.sv_term_status_connecting)
                    else -> stringResource(R.string.sv_term_closed)
                }
                Row(
                    Modifier.fillMaxWidth().clickable { onGo(x) }.padding(horizontal = 20.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    LeadIcon(if (st.phase == TerminalPhase.HOST_KEY) R.drawable.ic_m_fingerprint else R.drawable.ic_m_terminal, size = 36.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(x.name, style = MaterialTheme.typography.bodyLarge, fontWeight = if (x.id == current) FontWeight.SemiBold else null, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text("${x.key} · $sub", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    if (x.id == current) MIcon(R.drawable.ic_m_check, stringResource(R.string.sv_chosen), tint = MaterialTheme.colorScheme.primary)
                    if (!st.alive) IconButton(onClick = { onForget(x) }) { MIcon(R.drawable.ic_m_x, stringResource(R.string.sv_term_forget)) }
                }
            }
            HeadWithCount(stringResource(R.string.sv_terminals_open))
            when (machines) {
                null, Load.Loading -> Text(stringResource(R.string.sv_loading), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
                is Load.Failed -> Text(machines.error.said, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
                is Load.Ready -> {
                    val held = list.filter { states[it.id]?.alive != false }.map { it.machine }.toSet()
                    for (mm in machines.value.filter { it.id !in held }) {
                        Row(Modifier.fillMaxWidth().clickable { onOpen(mm) }.padding(horizontal = 20.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                            LeadIcon(R.drawable.ic_m_server, size = 36.dp)
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f)) {
                                Text(ServersWords.clean(mm.name), style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(
                                    ServersWords.clean(mm.key) + " · " + ServersWords.machineRoute(mm.routes),
                                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
            }
            Text(
                stringResource(R.string.sv_terminals_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp),
            )
            Spacer(Modifier.height(4.dp))
        }
    }
}

/** « Ouvrir avec le compte » : un autre compte ouvre une autre session ; celle-ci reste ouverte. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun AccountSheet(accounts: List<ServerAccount>, current: Int, onPick: (ServerAccount) -> Unit, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.sv_account_sheet_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            for (a in accounts) {
                Row(Modifier.fillMaxWidth().clickable { onPick(a) }.padding(horizontal = 20.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    LeadIcon(if (a.entry.kind == VaultKinds.SSH) R.drawable.ic_m_key else R.drawable.ic_m_lock, size = 36.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(ServersWords.clean(a.user), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodyLarge)
                        Text(
                            listOf(ServersWords.clean(a.entry.name), if (a.peopleOnly) stringResource(R.string.sv_people_only_low) else "").filter { it.isNotBlank() }.joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    if (a.id == current) MIcon(R.drawable.ic_m_check, stringResource(R.string.sv_chosen), tint = MaterialTheme.colorScheme.primary)
                }
            }
        }
    }
}
