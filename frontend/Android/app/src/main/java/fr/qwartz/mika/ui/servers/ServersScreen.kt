package fr.qwartz.mika.ui.servers

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.HostKeyStates
import fr.qwartz.mika.data.moi.servers.Machine
import fr.qwartz.mika.data.moi.servers.ServersSummary
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.Session
import fr.qwartz.mika.data.moi.servers.TerminalSession
import fr.qwartz.mika.data.moi.servers.TodoItem
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.SettingsPages
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.components.settingsPage
import fr.qwartz.mika.ui.shell.BarMenu
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MenuEntry
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.PersonAvatar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.Shell
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states

/**
 * Serveurs, la rubrique du tiroir après le Coffre (ADR 0331–0334, la maquette validée `ecrans/serveurs.js`) : deux
 * onglets, Machines (« À voir » en tête, puis une ligne par machine, les puces Toutes · À toi · Partagées) et Sessions
 * (toutes, la recherche dans leurs commandes, une puce par personne) ; ⋮ porte Générer et Importer une clé SSH et les
 * réglages ; le bouton flottant, Déclarer une machine. La première fois : ce que fait la rubrique, en trois étapes.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ServersScreen(graph: AppGraph, route: Route.Servers, nav: BarNav) {
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: ServersListViewModel = viewModel(key = "servers.list|$session") { ServersListViewModel(ServersDeps(graph)) }
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    FollowLive(graph.live, SERVERS_TOPICS, vm, onShown = { vm.resume() }) { vm.onLive(it) }
    val sessionsTab = route.tab == TAB_SESSIONS
    LaunchedEffect(vm, sessionsTab) { if (sessionsTab) vm.feed.start() }
    val terminals by graph.terminals.list.collectAsStateWithLifecycle()
    val termStates by graph.terminals.states.collectAsStateWithLifecycle()
    // ceux qui vivent encore, suivis (un terminal tout juste ouvert l'est d'office)
    val alive = terminals.filter { termStates[it.id]?.alive != false }
    var sheet by rememberSaveable { mutableStateOf("") }
    val summary = vm.summary.valueOrNull
    val openCount = summary?.machines?.sumOf { it.opened.size } ?: 0
    SectionScaffold(
        topBar = {
            MikaTopBar(
                title = stringResource(R.string.nav_servers),
                nav = nav,
                subtitle = summary?.let {
                    if (it.machines.isEmpty()) stringResource(R.string.sv_no_machine_sub)
                    else pluralStringResource(R.plurals.sv_machines, it.machines.size, it.machines.size) + " · " + pluralStringResource(R.plurals.sv_open_sessions, openCount, openCount)
                },
            ) {
                BarMenu(
                    listOf(
                        MenuEntry(stringResource(R.string.sv_key_generate), R.drawable.ic_m_key) { sheet = SHEET_GENERATE },
                        MenuEntry(stringResource(R.string.sv_key_import), R.drawable.ic_m_upload) { sheet = SHEET_IMPORT },
                        MenuEntry(stringResource(R.string.sv_menu_settings), R.drawable.ic_m_settings) { shell.navigate(settingsPage(SettingsPages.SERVERS)) },
                    ),
                )
            }
        },
        floatingActionButton = {
            if (!sessionsTab && !summary?.machines.isNullOrEmpty()) {
                ExtendedFloatingActionButton(
                    onClick = { shell.navigate(Route.ServerForm()) },
                    icon = { MIcon(R.drawable.ic_m_plus, null) },
                    text = { Text(stringResource(R.string.sv_declare)) },
                )
            }
        },
    ) { modifier ->
        Column(modifier) {
            if (summary == null || summary.machines.isNotEmpty() || sessionsTab) {
                PrimaryTabRow(selectedTabIndex = if (sessionsTab) 1 else 0) {
                    Tab(selected = !sessionsTab, onClick = { if (sessionsTab) shell.replace(Route.Servers(TAB_MACHINES)) }, text = { Text(stringResource(R.string.sv_tab_machines)) })
                    Tab(
                        selected = sessionsTab,
                        onClick = { if (!sessionsTab) shell.replace(Route.Servers(TAB_SESSIONS)) },
                        text = { Text(if (openCount > 0) stringResource(R.string.sv_tab_sessions_n, openCount) else stringResource(R.string.sv_tab_sessions)) },
                    )
                }
            }
            PullToRefreshBox(isRefreshing = vm.refreshing, onRefresh = vm::pull, modifier = Modifier.fillMaxSize()) {
                if (sessionsTab) {
                    SessionsPane(vm.feed, machine = 0, ownerView = true, terminals = terminals, header = {}, footer = {
                        item { ServersNote(stringResource(R.string.sv_sessions_foot), icon = R.drawable.ic_m_info) }
                    })
                } else {
                    LoadBox(vm.summary, onRetry = vm::retry) { s ->
                        if (s.machines.isEmpty()) EmptyServers(onDeclare = { shell.navigate(Route.ServerForm()) }, onGenerate = { sheet = SHEET_GENERATE })
                        else MachinesPane(vm, s, alive)
                    }
                }
            }
        }
    }
    when (sheet) {
        SHEET_GENERATE -> GenerateKeySheet(graph, summary?.secure, onDismiss = { sheet = "" })
        SHEET_IMPORT -> ImportKeySheet(graph, secure = summary?.secure ?: true, onDismiss = { sheet = "" })
    }
}

internal const val TAB_MACHINES = "machines"
internal const val TAB_SESSIONS = "sessions"
internal const val SHEET_GENERATE = "generer"
internal const val SHEET_IMPORT = "importer"

@Composable
private fun MachinesPane(vm: ServersListViewModel, s: ServersSummary, alive: List<TerminalSession>) {
    val shell = LocalShell.current
    val now = rememberNow()
    val filters = listOf(
        ServersWords.FILTER_ALL to stringResource(R.string.sv_filter_all),
        ServersWords.FILTER_MINE to stringResource(R.string.sv_filter_mine),
        ServersWords.FILTER_SHARED to stringResource(R.string.sv_filter_shared),
    )
    val counts = filters.associate { (k, _) -> k to ServersWords.filterMachines(s.machines, k).size }
    val shown = ServersWords.filterMachines(s.machines, vm.filter)
    val todo = if (vm.filter == ServersWords.FILTER_ALL) ServersWords.todoList(s) else emptyList()
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 96.dp)) {
        item { ChoiceChips(filters, vm.filter, vm::pickFilter, counts) }
        if (todo.isNotEmpty()) {
            item { HeadWithCount(stringResource(R.string.sv_todo), todo.size) }
            item {
                ServersGroup {
                    for (t in todo) TodoLine(t, s, alive)
                }
            }
        }
        item {
            HeadWithCount(
                stringResource(
                    when (vm.filter) {
                        ServersWords.FILTER_MINE -> R.string.sv_head_mine
                        ServersWords.FILTER_SHARED -> R.string.sv_head_shared
                        else -> R.string.sv_head_all
                    },
                ),
                shown.size,
            )
        }
        items(shown, key = { "m${it.id}" }) { m ->
            MachineLine(m, now) { shell.navigate(Route.ServerMachine(m.id)) }
        }
        if (shown.isEmpty()) item { ServersNote(stringResource(R.string.sv_filter_empty)) }
        item { ServersNote(stringResource(R.string.sv_list_foot), icon = R.drawable.ic_m_lock) }
    }
}

/** Une ligne de « À voir » : l'accord que Mika attend, la procédure qu'elle propose, une clé d'hôte à confirmer. */
@Composable
private fun TodoLine(t: TodoItem, s: ServersSummary, alive: List<TerminalSession>) {
    val shell = LocalShell.current
    val machine = ServersWords.clean(t.machineName.ifBlank { s.machines.firstOrNull { it.id == t.machine }?.name.orEmpty() })
    val (icon, tone, title, sub) = when (t.kind) {
        ServersWords.TODO_ACCORD -> Todo(R.drawable.ic_m_shield, Tone.MIKA, stringResource(R.string.sv_todo_accord), stringResource(R.string.sv_todo_accord_sub, ServersWords.clean(t.name), machine))
        ServersWords.TODO_PROCEDURE -> Todo(R.drawable.ic_m_sparkle, Tone.MIKA, stringResource(R.string.sv_todo_procedure), stringResource(R.string.sv_todo_procedure_sub, ServersWords.clean(t.name), machine))
        else -> Todo(
            R.drawable.ic_m_fingerprint, Tone.WARN,
            stringResource(if (t.state == HostKeyStates.CHANGED) R.string.sv_host_key_changed else R.string.sv_host_key_to_confirm),
            stringResource(R.string.sv_todo_host_key_sub, machine),
        )
    }
    Row(
        Modifier.fillMaxWidth().clickable {
            when (t.kind) {
                ServersWords.TODO_PROCEDURE -> shell.navigate(Route.ServerProcedure(t.id, t.machine))
                // la carte est dans le terminal qui la porte, sinon dans le chat
                ServersWords.TODO_ACCORD -> {
                    val held = alive.lastOrNull { it.machine == t.machine }
                    if (held != null) shell.navigate(Route.ServerTerminal(t.machine, terminal = held.id)) else shell.open(Route.Chat)
                }
                else -> shell.navigate(Route.ServerTerminal(t.machine))
            }
        }.padding(horizontal = 14.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        LeadIcon(icon, tone)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
            Text(sub, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        MIcon(R.drawable.ic_m_chev_right, null, size = 20.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

private data class Todo(val icon: Int, val tone: Tone, val title: String, val sub: String)

/** Une machine (`.sv-mli`) : son nom, sa clé, son adresse, son système ; qui y est connecté ; ce que Mika peut y faire. */
@Composable
internal fun MachineLine(m: Machine, now: Long, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val live = ServersWords.liveLine(m, now)
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        MachineIcon(pending = ServersWords.hostKeyPending(m.hostKey), open = m.opened.isNotEmpty())
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(ServersWords.clean(m.name), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(ServersWords.clean(m.key), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall, color = scheme.primary)
                Text(
                    " " + listOf(ServersWords.clean(m.host), ServersWords.clean(m.system)).filter { it.isNotBlank() }.joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
            if (live.text.isNotBlank()) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    when (live.state) {
                        ServersWords.LiveLine.ON -> {
                            LiveDot()
                            Spacer(Modifier.width(6.dp))
                        }
                        ServersWords.LiveLine.WARN -> {
                            MIcon(R.drawable.ic_m_fingerprint, null, size = 13.dp, tint = states.warn)
                            Spacer(Modifier.width(4.dp))
                        }
                    }
                    Text(
                        live.text,
                        style = MaterialTheme.typography.bodySmall,
                        color = when (live.state) {
                            ServersWords.LiveLine.ON -> states.ok
                            ServersWords.LiveLine.WARN -> states.warn
                            else -> scheme.onSurfaceVariant
                        },
                        maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
        Spacer(Modifier.width(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            if (m.toValidate > 0) {
                Box(Modifier.size(28.dp).clip(CircleShape), contentAlignment = Alignment.Center) {
                    MIcon(R.drawable.ic_m_sparkle, stringResource(R.string.sv_to_validate_one), size = 16.dp, tint = mika.accent)
                }
            }
            if (!m.mine) PersonAvatar(ServersWords.clean(m.owner.name), m.owner.key, 24.dp)
            LevelDot(m.level)
        }
    }
}

/** La première fois (`.sv-vide`) : ce que fait la rubrique, les trois étapes, Déclarer et Générer. */
@Composable
private fun EmptyServers(onDeclare: () -> Unit, onGenerate: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 28.dp, vertical = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        LeadIcon(R.drawable.ic_m_server, size = 64.dp)
        Spacer(Modifier.height(16.dp))
        Text(stringResource(R.string.sv_empty_title), style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Spacer(Modifier.height(8.dp))
        Text(stringResource(R.string.sv_empty_text), style = MaterialTheme.typography.bodyMedium, color = scheme.onSurfaceVariant, textAlign = TextAlign.Center)
        Spacer(Modifier.height(16.dp))
        for ((i, step) in listOf(R.string.sv_empty_step1, R.string.sv_empty_step2, R.string.sv_empty_step3).withIndex()) {
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.Top) {
                Box(Modifier.size(24.dp).clip(CircleShape).padding(0.dp), contentAlignment = Alignment.Center) {
                    Text("${i + 1}", style = MaterialTheme.typography.labelLarge, color = scheme.primary, fontWeight = FontWeight.SemiBold)
                }
                Spacer(Modifier.width(10.dp))
                Text(stringResource(step), style = MaterialTheme.typography.bodyMedium)
            }
        }
        Spacer(Modifier.height(16.dp))
        Button(onClick = onDeclare, modifier = Modifier.fillMaxWidth()) {
            MIcon(R.drawable.ic_m_plus, null, size = 18.dp)
            Spacer(Modifier.width(8.dp))
            Text(stringResource(R.string.sv_declare_machine))
        }
        FilledTonalButton(onClick = onGenerate, modifier = Modifier.fillMaxWidth()) {
            MIcon(R.drawable.ic_m_key, null, size = 18.dp)
            Spacer(Modifier.width(8.dp))
            Text(stringResource(R.string.sv_key_generate))
        }
        Spacer(Modifier.height(12.dp))
        Text(stringResource(R.string.sv_empty_shared), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, textAlign = TextAlign.Center)
    }
}

/**
 * Les sessions et la recherche dans leurs commandes (`.sv-sli`, `.sv-fli`), dans la rubrique ([machine] 0) ou dans
 * une fiche. Toucher une session la rejoue ; la tienne, encore tenue par un terminal de ce téléphone, le rouvre.
 */
@Composable
internal fun SessionsPane(
    feed: SessionsFeed,
    machine: Int,
    ownerView: Boolean,
    terminals: List<TerminalSession>,
    header: LazyListScope.() -> Unit,
    footer: LazyListScope.() -> Unit,
) {
    val shell = LocalShell.current
    val now = rememberNow()
    val all = feed.sessions.valueOrNull.orEmpty()
    val choices = ServersWords.whoChoices(all, ownerView)
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 96.dp)) {
        header()
        item { ServersSearchField(feed.query, stringResource(R.string.sv_search_hint), feed::search) }
        item { ChoiceChips(choices, feed.who, feed::pickWho, pinkKey = ServersWords.WHO_MIKA) }
        val found = feed.found
        if (found != null) {
            when (found) {
                Load.Loading -> item { ServersNote(stringResource(R.string.sv_searching), icon = R.drawable.ic_m_search) }
                is Load.Failed -> item { ServersNote(found.error.message, icon = R.drawable.ic_m_alert) }
                is Load.Ready -> {
                    val hits = feed.shownFound()
                    val q = feed.query.trim()
                    item {
                        ServersNote(
                            if (hits.isEmpty()) stringResource(if (machine > 0) R.string.sv_found_none_here else R.string.sv_found_none, q)
                            else pluralStringResource(R.plurals.sv_found, hits.size, hits.size, q),
                            icon = R.drawable.ic_m_search,
                        )
                    }
                    items(hits, key = { "c${it.id}" }) { c ->
                        CommandHit(c, q, now) { shell.navigate(Route.ServerSession(c.session, atMs = c.at)) }
                    }
                    if (feed.foundMore) item { ServersNote(stringResource(R.string.sv_found_more)) }
                }
            }
        } else {
            item { TriesLine(feed::tryWords) }
            when (val load = feed.sessions) {
                Load.Loading -> item { ServersNote(stringResource(R.string.sv_loading), icon = R.drawable.ic_m_history) }
                is Load.Failed -> item {
                    Column(Modifier.fillMaxWidth().padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(load.error.message, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
                        TextButton(onClick = feed::retry) { Text(stringResource(R.string.retry)) }
                    }
                }
                is Load.Ready -> {
                    val groups = ServersWords.sessionGroups(feed.shown(), now)
                    if (groups.isEmpty()) item { ServersNote(stringResource(R.string.sv_sessions_none), icon = R.drawable.ic_m_history) }
                    for ((head, list) in groups) {
                        item(key = "h$head") { HeadWithCount(head, list.size) }
                        items(list, key = { "s${it.id}" }) { s ->
                            SessionLine(s, withMachine = machine == 0, now = now) { openSession(shell, s, terminals) }
                        }
                    }
                    if (feed.more) {
                        item {
                            Box(Modifier.fillMaxWidth().padding(8.dp), contentAlignment = Alignment.Center) {
                                TextButton(onClick = feed::loadMore, enabled = !feed.loadingMore) { Text(stringResource(R.string.sv_more)) }
                            }
                        }
                    }
                }
            }
        }
        footer()
    }
}

/** Ouvrir une session : la tienne, tenue par un terminal de ce téléphone, le rouvre ; sinon le lecteur. */
internal fun openSession(shell: Shell, s: Session, terminals: List<TerminalSession>) {
    val held = terminals.firstOrNull { it.state.value.ready?.session == s.id && it.state.value.alive }
    if (held != null) shell.navigate(Route.ServerTerminal(held.machine, terminal = held.id))
    else shell.navigate(Route.ServerSession(s.id))
}

/** « Essaie : apt upgrade · restart · rm -rf · journalctl ». */
@Composable
private fun TriesLine(onTry: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(stringResource(R.string.sv_tries), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        for ((i, t) in ServersWords.TRIES.withIndex()) {
            if (i > 0) Text(" · ", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(
                t,
                style = MaterialTheme.typography.bodySmall,
                fontFamily = FontFamily.Monospace,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.clickable { onTry(t) }.padding(vertical = 6.dp),
            )
        }
    }
}
