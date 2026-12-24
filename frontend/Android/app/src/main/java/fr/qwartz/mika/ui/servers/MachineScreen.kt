package fr.qwartz.mika.ui.servers

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Badge
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryScrollableTabRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.labelled
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.HostKeyStates
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.MachineShare
import fr.qwartz.mika.data.moi.servers.OpenedSession
import fr.qwartz.mika.data.moi.servers.Relay
import fr.qwartz.mika.data.moi.servers.ServerShares
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.TerminalSession
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ConfirmDialog
import fr.qwartz.mika.ui.components.PickField
import fr.qwartz.mika.ui.components.SettingsPages
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.components.settingsPage
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.BarMenu
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MenuEntry
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.Shell
import fr.qwartz.mika.ui.shell.Tag
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.mika

/** Les onglets d'une fiche (`Route.ServerMachine.tab`). */
internal object MachineTabs {
    const val OVERVIEW = "apercu"
    const val SESSIONS = "sessions"
    const val PROCEDURES = "procedures"
    const val ACCESS = "acces"
    val ALL = listOf(OVERVIEW, SESSIONS, PROCEDURES, ACCESS)
}

/** Une confirmation de la fiche, et ce qu'elle confirme. */
private sealed interface Confirm {
    data object Delete : Confirm
    data object Forget : Confirm
    data object Quit : Confirm
    data class Unshare(val share: MachineShare) : Confirm
    data class Sensitive(val label: String, val key: String, val rule: Int) : Confirm
    data class CloseOther(val session: OpenedSession) : Confirm
}

/**
 * La fiche d'une machine, en page (la maquette validée `ecrans/serveurs.js`, `vueMachine`) : quatre onglets — Aperçu
 * (ce que Mika propose, la clé d'hôte, à quoi elle sert, son adresse, ses sessions, ce qui s'y passe), Sessions,
 * Procédures, Accès (comptes, routes, clé d'hôte, ce que Mika peut y faire et les commandes sensibles, partages). ✎ la
 * modifie ; ⋮ ouvre un terminal, partage, génère une clé, oublie la clé d'hôte, la retire (au propriétaire seul). Le
 * bouton flottant ouvre le terminal (« Ouvrir le terminal » quand ce téléphone en tient un, « Se connecter » sinon).
 */
@Composable
fun MachineScreen(graph: AppGraph, route: Route.ServerMachine) {
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: MachineViewModel = viewModel(key = "servers.machine|$session|${route.id}") { MachineViewModel(ServersDeps(graph), route.id) }
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) { vm.gone.collect { shell.back() } }
    FollowLive(graph.live, SERVERS_TOPICS, vm, onShown = { vm.resume() }) { vm.onLive(it) }
    val tab = route.tab.takeIf { it in MachineTabs.ALL } ?: MachineTabs.OVERVIEW
    LaunchedEffect(vm, tab) { if (tab == MachineTabs.SESSIONS) vm.feed.start() }
    val terminals by graph.terminals.list.collectAsStateWithLifecycle()
    val termStates by graph.terminals.states.collectAsStateWithLifecycle()
    var sheet by rememberSaveable { mutableStateOf("") }
    var confirm by remember { mutableStateOf<Confirm?>(null) }
    val m = vm.machine.valueOrNull
    val pending = m != null && ServersWords.hostKeyPending(m.hostKey)
    val held = terminals.lastOrNull { it.machine == route.id && termStates[it.id]?.alive != false }
    SectionScaffold(
        topBar = {
            MikaTopBar(
                title = m?.let { ServersWords.clean(it.name) }.orEmpty(),
                nav = BarNav.BACK,
                subtitle = m?.let {
                    listOf(ServersWords.clean(it.key), ServersWords.clean(it.system), if (pending) stringResource(R.string.sv_host_key_to_confirm_low) else "").filter { s -> s.isNotBlank() }.joinToString(" · ")
                },
                face = false,
            ) {
                if (m != null) {
                    if (m.can.edit) BarAction(R.drawable.ic_m_pen, stringResource(R.string.sv_edit), { shell.navigate(Route.ServerForm(m.id)) })
                    BarMenu(
                        buildList {
                            if (m.can.connect) add(MenuEntry(stringResource(R.string.sv_open_terminal_menu), R.drawable.ic_m_terminal) { openTerminal(shell, m.id, held) })
                            if (m.can.share) add(MenuEntry(stringResource(R.string.sv_share), R.drawable.ic_m_user_plus) { sheet = SHEET_SHARE })
                            add(MenuEntry(stringResource(R.string.sv_key_generate), R.drawable.ic_m_key) { sheet = SHEET_GENERATE })
                            if (m.can.hostKey && m.hostKey?.state == HostKeyStates.CONFIRMED) add(MenuEntry(stringResource(R.string.sv_forget_host_key), R.drawable.ic_m_fingerprint) { confirm = Confirm.Forget })
                            if (m.myShare > 0) add(MenuEntry(stringResource(R.string.sv_quit), R.drawable.ic_m_x) { confirm = Confirm.Quit })
                            if (m.can.delete) add(MenuEntry(stringResource(R.string.sv_delete_machine), R.drawable.ic_m_trash) { confirm = Confirm.Delete })
                        },
                    )
                }
            }
        },
        floatingActionButton = {
            if (m != null && m.can.connect && (tab == MachineTabs.OVERVIEW || tab == MachineTabs.SESSIONS)) {
                ExtendedFloatingActionButton(
                    onClick = { openTerminal(shell, m.id, held) },
                    icon = { MIcon(if (pending) R.drawable.ic_m_fingerprint else R.drawable.ic_m_terminal, null) },
                    text = { Text(stringResource(if (held != null) R.string.sv_open_terminal else R.string.sv_connect)) },
                )
            }
        },
    ) { modifier ->
        Column(modifier) {
            val labels = listOf(R.string.sv_tab_overview, R.string.sv_tab_sessions, R.string.sv_tab_procedures, R.string.sv_tab_access)
            PrimaryScrollableTabRow(selectedTabIndex = MachineTabs.ALL.indexOf(tab), edgePadding = 8.dp) {
                MachineTabs.ALL.forEachIndexed { i, t ->
                    Tab(
                        selected = t == tab,
                        onClick = { if (t != tab) shell.replace(route.copy(tab = t)) },
                        text = {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(stringResource(labels[i]))
                                val n = if (t == MachineTabs.PROCEDURES) m?.toValidate ?: 0 else 0
                                if (n > 0) {
                                    Spacer(Modifier.width(6.dp))
                                    Badge(containerColor = mika.fill, contentColor = mika.onFill) { Text("$n") }
                                }
                            }
                        },
                    )
                }
            }
            LoadBox(vm.machine, onRetry = vm::retry) { machine ->
                when (tab) {
                    MachineTabs.SESSIONS -> SessionsPane(vm.feed, machine.id, ownerView = machine.can.sessionsAll, terminals = terminals, header = {
                        if (!machine.mine) item { ServersNote(stringResource(R.string.sv_sessions_not_owner, ServersWords.whoName(machine.owner))) }
                    }, footer = {})
                    MachineTabs.PROCEDURES -> ProceduresTab(machine)
                    MachineTabs.ACCESS -> AccessTab(vm, machine, held, onShare = { sheet = SHEET_SHARE }, onConfirm = { confirm = it }, onAddSensitive = { sheet = SHEET_SENSITIVE })
                    else -> OverviewTab(vm, machine, terminals, held, onConfirm = { confirm = it })
                }
            }
        }
    }
    when (sheet) {
        SHEET_SHARE -> if (m != null) ShareMachineSheet(vm, m, onDismiss = { sheet = "" })
        SHEET_GENERATE -> GenerateKeySheet(graph, onDismiss = { sheet = "" })
        SHEET_SENSITIVE -> if (m != null) SensitiveAddDialog(ServersWords.clean(m.key), onDismiss = { sheet = "" }) { p, why ->
            vm.addSensitive(p, why)
            sheet = ""
        }
    }
    val c = confirm
    if (c != null && m != null) {
        val name = ServersWords.clean(m.name)
        val closedReason = stringResource(R.string.sv_close_other_reason)
        val (title, text, button) = when (c) {
            Confirm.Delete -> Triple(stringResource(R.string.sv_delete_title, name), stringResource(R.string.sv_delete_text), stringResource(R.string.sv_delete_machine))
            Confirm.Forget -> Triple(stringResource(R.string.sv_forget_title), stringResource(R.string.sv_forget_text), stringResource(R.string.sv_forget_host_key))
            Confirm.Quit -> Triple(stringResource(R.string.sv_quit_title, name), stringResource(R.string.sv_quit_text, ServersWords.whoName(m.owner)), stringResource(R.string.sv_quit))
            is Confirm.Unshare -> Triple(stringResource(R.string.sv_unshare_title, ServersWords.whoName(c.share.person)), stringResource(R.string.sv_unshare_text), stringResource(R.string.sv_unshare))
            is Confirm.Sensitive -> Triple(
                stringResource(if (c.key.isNotEmpty()) R.string.sv_sensitive_remove_title else R.string.sv_sensitive_drop_title, c.label),
                stringResource(if (c.key.isNotEmpty()) R.string.sv_sensitive_remove_text else R.string.sv_sensitive_drop_text, ServersWords.clean(m.key)),
                stringResource(R.string.sv_remove),
            )
            is Confirm.CloseOther -> {
                val who = ServersWords.whoName(c.session.who)
                Triple(stringResource(R.string.sv_close_other_title, who), stringResource(R.string.sv_close_other_text, who), stringResource(R.string.sv_close_other))
            }
        }
        ConfirmDialog(title, text, button, danger = true, onDismiss = { confirm = null }, onConfirm = {
            confirm = null
            when (c) {
                Confirm.Delete -> vm.delete()
                Confirm.Forget -> vm.forgetHostKey()
                Confirm.Quit -> vm.quit()
                is Confirm.Unshare -> vm.unshare(c.share)
                is Confirm.Sensitive -> if (c.key.isNotEmpty()) vm.removeDefault(c.key) else vm.dropRule(c.rule)
                is Confirm.CloseOther -> vm.closeSession(c.session.session, closedReason)
            }
        })
    }
}

internal const val SHEET_SHARE = "partager"
internal const val SHEET_SENSITIVE = "sensible"

/** Ouvrir le terminal d'une machine : celui que ce téléphone tient déjà, sinon un neuf. */
internal fun openTerminal(shell: Shell, machine: Int, held: TerminalSession?) {
    if (held != null) shell.navigate(Route.ServerTerminal(machine, terminal = held.id)) else shell.navigate(Route.ServerTerminal(machine))
}

// ── Aperçu ──────────────────────────────────────────────────────────────

@Composable
private fun OverviewTab(vm: MachineViewModel, m: MachineDetail, terminals: List<TerminalSession>, held: TerminalSession?, onConfirm: (Confirm) -> Unit) {
    val shell = LocalShell.current
    val now = rememberNow()
    val owner = ServersWords.whoName(m.owner)
    val activity = vm.activity
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = 8.dp, bottom = 96.dp)) {
        for (p in m.procedures.filter { it.proposed }) {
            item(key = "p${p.id}") {
                val her = p.proposedBy?.her == true
                AlertCard(
                    R.drawable.ic_m_sparkle,
                    stringResource(R.string.sv_proposes, ServersWords.whoName(p.proposedBy), ServersWords.clean(p.name)),
                    stringResource(
                        if (m.mine) R.string.sv_proposes_text_mine else R.string.sv_proposes_text_other,
                        ServersWords.whenWords(p.updated.takeIf { it > 0 } ?: p.created, now),
                        if (p.why.isNotBlank()) labelled("", ServersWords.clean(p.why)) else "",
                        owner,
                    ),
                    if (her) Tone.MIKA else Tone.INFO,
                ) {
                    if (her) TextButton(onClick = { shell.open(Route.Chat) }) { Text(stringResource(R.string.sv_her_message)) }
                    FilledTonalButton(onClick = { shell.navigate(Route.ServerProcedure(p.id, m.id)) }) { Text(stringResource(R.string.sv_see)) }
                }
            }
        }
        if (ServersWords.hostKeyPending(m.hostKey)) {
            item(key = "hk") { HostKeyAlert(m, held) }
        }
        item(key = "sert") { PurposeBox(m) }
        item(key = "id") {
            ServersGroup {
                InfoRow(stringResource(R.string.sv_address)) { Text(ServersWords.addressWords(m.host, m.address, m.port), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodyMedium) }
                HorizontalDivider()
                InfoRow(stringResource(R.string.sv_system)) { Text(ServersWords.clean(m.system).ifBlank { stringResource(R.string.sv_system_unknown) }, style = MaterialTheme.typography.bodyMedium) }
                HorizontalDivider()
                InfoRow(stringResource(R.string.sv_route)) { Text(ServersWords.machineRoute(m.routes), style = MaterialTheme.typography.bodyMedium) }
                HorizontalDivider()
                InfoRow(stringResource(R.string.sv_access)) { Text(ServersWords.accessWords(m.mine, m.owner, m.access, m.shares), style = MaterialTheme.typography.bodyMedium) }
                HorizontalDivider()
                InfoRow(stringResource(R.string.sv_mika_row)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        LevelBadge(m.level, m.levelLabel)
                        if (!m.mine) {
                            Spacer(Modifier.width(8.dp))
                            Text(stringResource(R.string.sv_set_by, owner), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
        }
        val open = m.openSessions
        val last = m.lastSession
        if (open.isNotEmpty() || last != null) {
            item(key = "sh") {
                HeadWithCount(stringResource(R.string.sv_tab_sessions)) {
                    if (open.isNotEmpty()) Tag(pluralStringResource(R.plurals.sv_open_n, open.size, open.size), Tone.OK)
                    TextButton(onClick = { shell.replace(Route.ServerMachine(m.id, MachineTabs.SESSIONS)) }) { Text(stringResource(R.string.sv_all)) }
                }
            }
            items(open, key = { "o${it.session}" }) { s -> OpenRow(m, s, terminals, onClose = { onConfirm(Confirm.CloseOther(s)) }) }
            if (last != null) {
                item(key = "last") {
                    Row(
                        Modifier.fillMaxWidth().clickable { shell.navigate(Route.ServerSession(last.id)) }
                            .background(if (last.who.her) mika.soft.copy(alpha = 0.5f) else Color.Transparent).padding(horizontal = 16.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        WhoAvatar(last.who)
                        Spacer(Modifier.width(14.dp))
                        Column(Modifier.weight(1f)) {
                            Text("${ServersWords.whoName(last.who)} · ${ServersWords.originWords(last.origin)}", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                            val end = if (last.ended > 0 && ServersWords.hhmm(last.ended) != ServersWords.hhmm(last.started)) "–" + ServersWords.hhmm(last.ended) else ""
                            Text(ServersWords.whenWords(last.started, now) + end, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Tag(stringResource(R.string.sv_last), Tone.NEUTRAL)
                        Spacer(Modifier.width(8.dp))
                        MIcon(R.drawable.ic_m_play, stringResource(R.string.sv_replay), size = 20.dp, tint = MaterialTheme.colorScheme.primary)
                    }
                }
            }
        }
        item(key = "ah") { HeadWithCount(stringResource(R.string.sv_activity)) }
        when {
            activity == null -> item(key = "al") { ServersNote(stringResource(R.string.sv_loading), icon = R.drawable.ic_m_history) }
            activity.isEmpty() -> item(key = "ae") {
                ServersNote(stringResource(if (open.isEmpty() && last == null) R.string.sv_activity_never else R.string.sv_activity_none), icon = R.drawable.ic_m_history)
            }
            else -> items(activity, key = { "a${it.id}" }) { c ->
                ActivityLine(c, now) { shell.navigate(Route.ServerSession(c.session, atMs = c.at)) }
            }
        }
    }
}

/** La clé d'hôte à confirmer, ou changée (`.sv-alerte.warn`). */
@Composable
private fun HostKeyAlert(m: MachineDetail, held: TerminalSession?) {
    val shell = LocalShell.current
    val changed = m.hostKey?.state == HostKeyStates.CHANGED
    val owner = ServersWords.whoName(m.owner)
    val text = when {
        changed && m.mine -> stringResource(R.string.sv_host_key_changed_mine)
        changed -> stringResource(R.string.sv_host_key_changed_other, owner)
        m.mine -> (if (m.lastSession == null) stringResource(R.string.sv_never_joined) + " " else "") + stringResource(R.string.sv_host_key_first_mine)
        else -> stringResource(R.string.sv_host_key_first_other, owner)
    }
    AlertCard(R.drawable.ic_m_fingerprint, stringResource(if (changed) R.string.sv_host_key_changed else R.string.sv_host_key_to_confirm), text, Tone.WARN) {
        if (m.can.connect) {
            FilledTonalButton(onClick = { openTerminal(shell, m.id, held) }) {
                MIcon(R.drawable.ic_m_terminal, null, size = 18.dp)
                Spacer(Modifier.width(6.dp))
                Text(stringResource(R.string.sv_connect))
            }
        }
    }
}

/** « À quoi elle sert · ce que Mika en lit » (`.sv-sert`). */
@Composable
private fun PurposeBox(m: MachineDetail) {
    val shell = LocalShell.current
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp).clip(RoundedCornerShape(16.dp)).background(mika.soft)
            .border(1.dp, mika.line, RoundedCornerShape(16.dp)).padding(start = 14.dp, end = 4.dp, top = 6.dp, bottom = 12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            MIcon(R.drawable.ic_m_sparkle, null, size = 16.dp, tint = mika.accent)
            Spacer(Modifier.width(6.dp))
            Text(stringResource(R.string.sv_purpose), style = MaterialTheme.typography.titleSmall, color = mika.accent)
            Text(" · " + stringResource(R.string.sv_purpose_reads), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
            if (m.can.edit) BarAction(R.drawable.ic_m_pen, stringResource(R.string.sv_edit), { shell.navigate(Route.ServerForm(m.id)) })
            else Spacer(Modifier.heightIn(min = 40.dp))
        }
        Text(
            ServersWords.clean(m.purpose).ifBlank { stringResource(R.string.sv_purpose_empty) },
            style = MaterialTheme.typography.bodyMedium,
            color = if (m.purpose.isBlank()) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.padding(end = 10.dp),
        )
    }
}

/** Une session ouverte (`.sv-open`) : la tienne s'ouvre ; celle d'un autre se relit, ou se ferme (au propriétaire). */
@Composable
private fun OpenRow(m: MachineDetail, s: OpenedSession, terminals: List<TerminalSession>, onClose: () -> Unit) {
    val shell = LocalShell.current
    val scheme = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        WhoAvatar(s.who)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(
                "${ServersWords.whoName(s.who)} · ${ServersWords.clean(s.user)} · ${stringResource(R.string.sv_since, ServersWords.hhmm(s.since))}",
                style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
            when {
                s.mikaCut -> Text(stringResource(R.string.sv_session_mika_cut), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
                !s.who.me -> Text(stringResource(R.string.sv_session_replay_until), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
            }
        }
        Spacer(Modifier.width(8.dp))
        if (s.who.me) {
            FilledTonalButton(onClick = {
                val held = terminals.firstOrNull { it.state.value.ready?.session == s.session && it.state.value.alive }
                if (held != null) shell.navigate(Route.ServerTerminal(m.id, terminal = held.id)) else shell.navigate(Route.ServerSession(s.session))
            }) { Text(stringResource(R.string.sv_open)) }
        } else {
            TextButton(onClick = { shell.navigate(Route.ServerSession(s.session)) }) { Text(stringResource(R.string.sv_reread)) }
            if (m.can.closeSessions && !s.who.her) {
                BarMenu(listOf(MenuEntry(stringResource(R.string.sv_close_other), R.drawable.ic_m_x, onClose)))
            }
        }
    }
}

// ── Procédures ──────────────────────────────────────────────────────────

@Composable
private fun ProceduresTab(m: MachineDetail) {
    val shell = LocalShell.current
    val list = m.procedures.filter { it.proposed } + m.procedures.filter { !it.proposed }
    if (list.isEmpty()) {
        Column(Modifier.fillMaxSize().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            LeadIcon(R.drawable.ic_m_list_check, size = 56.dp)
            Spacer(Modifier.heightIn(min = 12.dp))
            Text(stringResource(R.string.sv_procedures_none), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.sv_procedures_none_text), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
            if (m.can.procedures) {
                Spacer(Modifier.heightIn(min = 12.dp))
                FilledTonalButton(onClick = { shell.navigate(Route.ServerProcedureForm(m.id)) }) {
                    MIcon(R.drawable.ic_m_plus, null, size = 18.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.sv_procedure_new))
                }
            }
        }
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 32.dp)) {
        item {
            HeadWithCount(stringResource(R.string.sv_procedures_head), list.size) {
                if (m.can.procedures) TextButton(onClick = { shell.navigate(Route.ServerProcedureForm(m.id)) }) { Text(stringResource(R.string.sv_new)) }
            }
        }
        items(list, key = { "p${it.id}" }) { p ->
            Row(
                Modifier.fillMaxWidth().clickable { shell.navigate(Route.ServerProcedure(p.id, m.id)) }
                    .background(if (p.proposed && p.proposedBy?.her == true) mika.soft.copy(alpha = 0.5f) else Color.Transparent)
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                LeadIcon(if (p.proposed) R.drawable.ic_m_sparkle else R.drawable.ic_m_list_check, if (p.proposed) Tone.MIKA else Tone.NEUTRAL)
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(ServersWords.clean(p.name), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(
                        if (p.proposed) stringResource(R.string.sv_proposed_by, ServersWords.whoInline(p.proposedBy)) + (if (p.why.isNotBlank()) " · " + ServersWords.clean(p.why) else "")
                        else ServersWords.whenRuns(p.dailyAt).replaceFirstChar { it.uppercase() },
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis,
                    )
                }
                Spacer(Modifier.width(8.dp))
                Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (p.proposed) Tag(stringResource(R.string.sv_to_validate), Tone.MIKA) else Tag(stringResource(R.string.sv_validated), Tone.OK)
                    Text(pluralStringResource(R.plurals.sv_steps, p.steps.size, p.steps.size), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        item { ServersNote(stringResource(R.string.sv_procedures_foot)) }
    }
}

// ── Accès ───────────────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AccessTab(
    vm: MachineViewModel,
    m: MachineDetail,
    held: TerminalSession?,
    onShare: () -> Unit,
    onConfirm: (Confirm) -> Unit,
    onAddSensitive: () -> Unit,
) {
    val shell = LocalShell.current
    val copy = rememberCopy()
    val now = rememberNow()
    val owner = ServersWords.whoName(m.owner)
    val copiedFp = stringResource(R.string.sv_fingerprint_copied)
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 32.dp)) {
        // les comptes
        item {
            HeadWithCount(stringResource(R.string.sv_accounts), m.accounts.size) {
                if (m.can.accounts) TextButton(onClick = { shell.navigate(Route.ServerForm(m.id)) }) { Text(stringResource(R.string.sv_add)) }
            }
        }
        item {
            ServersGroup {
                if (m.accounts.isEmpty()) ServersNote(stringResource(R.string.sv_accounts_none), icon = null)
                m.accounts.forEachIndexed { i, a ->
                    if (i > 0) HorizontalDivider()
                    val entry = a.entry
                    val opens = entry.seen && entry.id > 0 && !entry.missing
                    Row(
                        Modifier.fillMaxWidth().then(if (opens) Modifier.clickable { shell.navigate(Route.VaultEntry(id = entry.id)) } else Modifier)
                            .padding(horizontal = 14.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        LeadIcon(if (entry.kind == VaultKinds.SSH) R.drawable.ic_m_terminal else R.drawable.ic_m_lock)
                        Spacer(Modifier.width(14.dp))
                        Column(Modifier.weight(1f)) {
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(ServersWords.clean(a.user), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                                if (a.peopleOnly) Tag(stringResource(R.string.sv_people_only), Tone.WARN, R.drawable.ic_m_user)
                                else if (ServersWords.connects(m.level)) Tag(stringResource(R.string.sv_mika_uses), Tone.MIKA)
                            }
                            Text(
                                when {
                                    entry.missing -> stringResource(R.string.sv_entry_missing)
                                    !entry.seen -> stringResource(R.string.sv_entry_unseen, owner)
                                    entry.kind == VaultKinds.SSH -> stringResource(R.string.sv_entry_ssh, ServersWords.clean(entry.name))
                                    else -> stringResource(R.string.sv_entry_password, ServersWords.clean(entry.name))
                                },
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                (if (a.note.isNotBlank()) ServersWords.clean(a.note) + " · " else "") +
                                    if (a.used > 0) stringResource(R.string.sv_last_used, ServersWords.whenWords(a.used, now)) else stringResource(R.string.sv_never_used),
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis,
                            )
                        }
                        if (opens) MIcon(R.drawable.ic_m_chev_right, null, size = 20.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
        item { ServersNote(if (m.mine) stringResource(R.string.sv_accounts_note_mine) else stringResource(R.string.sv_accounts_note_other, owner), icon = R.drawable.ic_m_lock) }
        // les routes
        item { HeadWithCount(stringResource(R.string.sv_routes)) }
        item { RoutesGroup(vm, m) }
        item { ServersNote(stringResource(R.string.sv_routes_note), icon = null) }
        // la clé d'hôte
        item { HeadWithCount(stringResource(R.string.sv_host_key)) }
        item {
            val hk = m.hostKey
            if (hk != null && hk.state == HostKeyStates.CONFIRMED) {
                ServersGroup {
                    Row(Modifier.fillMaxWidth().padding(start = 14.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Tag(ServersWords.clean(hk.algorithm), Tone.NEUTRAL)
                        Spacer(Modifier.width(8.dp))
                        Text(ServersWords.clean(hk.fingerprint), fontFamily = FontFamily.Monospace, fontSize = 13.sp, modifier = Modifier.weight(1f))
                        BarAction(R.drawable.ic_m_copy, stringResource(R.string.sv_copy_fingerprint), { copy(hk.fingerprint, copiedFp) })
                    }
                }
                val by = hk.decidedBy?.let { ServersWords.whoInline(it) }.orEmpty()
                Row(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp)) {
                    Column {
                        Text(
                            stringResource(
                                if (m.mine) R.string.sv_host_key_note_mine else R.string.sv_host_key_note_other,
                                ServersWords.whenWords(hk.decidedAt, now) + if (by.isNotBlank()) " " + stringResource(R.string.sv_by, by) else "",
                                owner,
                            ),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (m.can.hostKey) {
                            Text(
                                stringResource(R.string.sv_forget_this_key),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error,
                                textDecoration = TextDecoration.Underline,
                                modifier = Modifier.clickable { onConfirm(Confirm.Forget) }.padding(vertical = 6.dp),
                            )
                        }
                    }
                }
            } else {
                HostKeyAlert(m, held)
            }
        }
        // ce que Mika peut y faire, et les commandes sensibles
        item {
            PinkBox(stringResource(R.string.sv_mika_can)) {
                if (m.can.level) {
                    ServerLevelTiles(m.level, vm::setLevel, enabled = !vm.busy)
                } else {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(stringResource(R.string.sv_set_by_cap, owner) + " ", style = MaterialTheme.typography.bodyMedium)
                        LevelBadge(m.level, m.levelLabel)
                    }
                    Text(ServersWords.levelOf(m.level).says, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(stringResource(R.string.sv_owner_decides), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                HorizontalDivider(color = mika.line)
                Text(stringResource(R.string.sv_sensitive), style = MaterialTheme.typography.titleSmall)
                Text(
                    if (m.mine) stringResource(R.string.sv_sensitive_sub_mine) else stringResource(R.string.sv_sensitive_sub_other, owner),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (d in m.sensitive.defaults) {
                        SensitiveChip(ServersWords.clean(d.label.ifBlank { d.key }), here = false, removed = d.removed, onClick = if (!m.can.sensitive) null else {
                            { onConfirm(if (d.removed) Confirm.Sensitive(ServersWords.clean(d.label.ifBlank { d.key }), "", d.rule) else Confirm.Sensitive(ServersWords.clean(d.label.ifBlank { d.key }), d.key, 0)) }
                        })
                    }
                    for (a in m.sensitive.added) {
                        SensitiveChip(ServersWords.clean(a.pattern), here = true, removed = false, onClick = if (!m.can.sensitive) null else {
                            { onConfirm(Confirm.Sensitive(ServersWords.clean(a.pattern), "", a.id)) }
                        })
                    }
                    if (m.can.sensitive) {
                        SensitiveChip(stringResource(R.string.sv_add), here = false, removed = false, plus = true, onClick = onAddSensitive)
                    }
                }
                Text(
                    stringResource(if (m.mine) R.string.sv_sensitive_net_mine else R.string.sv_sensitive_net_other, owner),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    stringResource(R.string.sv_sensitive_defaults_link),
                    style = MaterialTheme.typography.bodySmall,
                    color = mika.accent,
                    textDecoration = TextDecoration.Underline,
                    modifier = Modifier.clickable { shell.navigate(settingsPage(SettingsPages.SERVERS_SENSITIVE)) },
                )
            }
        }
        // les partages
        sharesItems(vm, m, onShare, onConfirm)
    }
}

/** Une commande sensible (`.sv-sens-c`) : « ici » quand cette machine l'ajoute ; barrée quand elle la retire. */
@Composable
private fun SensitiveChip(label: String, here: Boolean, removed: Boolean, plus: Boolean = false, onClick: (() -> Unit)?) {
    val scheme = MaterialTheme.colorScheme
    Row(
        Modifier.clip(RoundedCornerShape(8.dp)).background(if (plus) Color.Transparent else scheme.surface)
            .border(1.dp, if (here) mika.fill else scheme.outlineVariant, RoundedCornerShape(8.dp))
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .heightIn(min = 32.dp).padding(horizontal = 10.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (plus) {
            MIcon(R.drawable.ic_m_plus, null, size = 14.dp, tint = mika.accent)
            Spacer(Modifier.width(4.dp))
            Text(label, style = MaterialTheme.typography.labelMedium, color = mika.accent)
        } else {
            Text(
                label,
                fontFamily = FontFamily.Monospace,
                fontSize = 12.sp,
                color = if (removed) scheme.outline else scheme.onSurface,
                textDecoration = if (removed) TextDecoration.LineThrough else null,
            )
            if (here) {
                Spacer(Modifier.width(4.dp))
                Text(stringResource(R.string.sv_here), style = MaterialTheme.typography.labelSmall, color = mika.accent)
            }
        }
    }
}

/** Les routes (`.sv-f-routes`) : par le serveur, par rebond ; au propriétaire seul de les changer. */
@Composable
private fun RoutesGroup(vm: MachineViewModel, m: MachineDetail) {
    val current = m.routes.map { it.route }.toSet()
    // les rebonds possibles (au propriétaire), et ceux déjà permis (nommés par la machine du rebond)
    val jumps = (m.jumps.map { "rebond:${it.id}" to ServersWords.clean(it.name) } +
        m.routes.filter { it.kind == "rebond" }.map { it.route to ServersWords.clean(it.via?.name.orEmpty()) }).distinctBy { it.first }
    ServersGroup {
        RouteRow(
            stringResource(R.string.sv_route_server),
            stringResource(R.string.sv_route_server_sub),
            on = "serveur" in current,
            enabled = m.can.address && !vm.busy,
        ) { vm.setRoute("serveur", it) }
        for ((route, name) in jumps) {
            HorizontalDivider()
            RouteRow(
                stringResource(R.string.sv_route_jump, name),
                stringResource(R.string.sv_route_jump_sub, name),
                on = route in current,
                enabled = m.can.address && !vm.busy,
            ) { vm.setRoute(route, it) }
        }
        val relays = ServersForms.relaysFor(m, vm.relays)
        val on = ServersForms.relayOf(m)
        if (relays.isNotEmpty()) {
            HorizontalDivider()
            RelayRows(relays, on?.via?.id ?: relays.first().id, on != null, enabled = m.can.address && !vm.busy) { relay, v -> vm.setRelay(relay, v) }
        } else if (on != null) {
            HorizontalDivider()
            RouteRow(stringResource(R.string.sv_route_relay_of, ServersWords.clean(on.via?.name.orEmpty())), "", on = true, enabled = false) {}
        }
    }
}

/**
 * La route par un relais (ADR 0392) : on choisit lequel des siens, rien d'autre — il se règle dans la console. En choisir
 * un, c'est vouloir passer par lui.
 */
@Composable
internal fun RelayRows(relays: List<Relay>, chosen: Int, on: Boolean, enabled: Boolean, onChange: (Int, Boolean) -> Unit) {
    val relay = relays.firstOrNull { it.id == chosen } ?: relays.first()
    val says = ServersWords.relayWords(relay, System.currentTimeMillis())
    RouteRow(
        stringResource(R.string.sv_route_relay),
        if (relays.size > 1) says else "${ServersWords.clean(relay.name)} · $says",
        on, enabled,
    ) { onChange(relay.id, it) }
    if (relays.size > 1) {
        PickField(
            stringResource(R.string.sv_route_relay_pick), relays.map { it.id.toString() to ServersWords.relayName(it) }, relay.id.toString(),
            { v -> v.toIntOrNull()?.let { onChange(it, true) } }, enabled = enabled,
        )
    }
}

@Composable
internal fun RouteRow(title: String, sub: String, on: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (sub.isNotBlank()) Text(sub, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Switch(checked = on, onCheckedChange = onChange, enabled = enabled)
    }
}

private fun LazyListScope.sharesItems(vm: MachineViewModel, m: MachineDetail, onShare: () -> Unit, onConfirm: (Confirm) -> Unit) {
    item {
        HeadWithCount(stringResource(R.string.sv_shares), m.shares.size.takeIf { m.mine }) {
            if (m.can.share) TextButton(onClick = onShare) {
                MIcon(R.drawable.ic_m_user_plus, null, size = 18.dp)
                Spacer(Modifier.width(6.dp))
                Text(stringResource(R.string.sv_share))
            }
        }
    }
    item {
        if (!m.mine) {
            ServersGroup {
                Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    WhoAvatar(m.owner)
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(ServersWords.whoName(m.owner, full = true), style = MaterialTheme.typography.bodyLarge)
                        Text(stringResource(R.string.sv_owner_shares), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Tag(ServersWords.shareLabel(m.access), Tone.INFO)
                }
            }
        } else if (m.shares.isEmpty()) {
            ServersNote(stringResource(R.string.sv_shares_none), icon = null)
        } else {
            ServersGroup {
                m.shares.forEachIndexed { i, s ->
                    if (i > 0) HorizontalDivider()
                    ShareRow(vm, m, s, onConfirm)
                }
            }
        }
    }
    item { ServersNote(stringResource(R.string.sv_shares_note), icon = null) }
}

@Composable
private fun ShareRow(vm: MachineViewModel, m: MachineDetail, s: MachineShare, onConfirm: (Confirm) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 4.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        WhoAvatar(s.person)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(ServersWords.whoName(s.person, full = true), style = MaterialTheme.typography.bodyLarge)
            Text(
                s.account?.let { stringResource(R.string.sv_share_account, ServersWords.clean(it.user)) } ?: stringResource(R.string.sv_share_all_accounts),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (m.can.share) {
            Box {
                TextButton(onClick = { open = true }, enabled = !vm.busy) {
                    Text(ServersWords.shareLabel(s.level))
                    MIcon(R.drawable.ic_m_chev_down, null, size = 16.dp)
                }
                DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                    DropdownMenuItem(
                        text = { Text(ServersWords.shareLabel(ServerShares.CONNECT)) },
                        leadingIcon = { MIcon(R.drawable.ic_m_terminal, null, size = 20.dp) },
                        onClick = {
                            open = false
                            vm.changeShare(s, ServerShares.CONNECT)
                        },
                    )
                    DropdownMenuItem(
                        text = { Text(ServersWords.shareLabel(ServerShares.ADMIN)) },
                        leadingIcon = { MIcon(R.drawable.ic_m_settings, null, size = 20.dp) },
                        onClick = {
                            open = false
                            vm.changeShare(s, ServerShares.ADMIN)
                        },
                    )
                    HorizontalDivider()
                    DropdownMenuItem(
                        text = { Text(stringResource(R.string.sv_unshare), color = MaterialTheme.colorScheme.error) },
                        leadingIcon = { MIcon(R.drawable.ic_m_x, null, size = 20.dp, tint = MaterialTheme.colorScheme.error) },
                        onClick = {
                            open = false
                            onConfirm(Confirm.Unshare(s))
                        },
                    )
                }
            }
        } else {
            Tag(ServersWords.shareLabel(s.level), Tone.INFO)
        }
    }
}
