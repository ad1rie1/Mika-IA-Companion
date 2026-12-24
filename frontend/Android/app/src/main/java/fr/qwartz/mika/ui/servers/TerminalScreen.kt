package fr.qwartz.mika.ui.servers

import android.content.pm.ActivityInfo
import android.content.res.Configuration
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.TermKey
import fr.qwartz.mika.data.moi.servers.TermMods
import fr.qwartz.mika.data.moi.servers.TerminalKeys
import fr.qwartz.mika.data.moi.servers.TerminalNotice
import fr.qwartz.mika.data.moi.servers.TerminalPhase
import fr.qwartz.mika.data.moi.servers.TerminalSession
import fr.qwartz.mika.data.moi.servers.TerminalState
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ConfirmDialog
import fr.qwartz.mika.ui.shell.BarMenu
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MenuEntry
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.Notice
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.Shell
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.shell.said
import fr.qwartz.mika.ui.vault.findActivity
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

private const val SHEET_INJECT = "injecter"
private const val SHEET_TERMINALS = "terminaux"
private const val SHEET_ACCOUNT = "compte"
private const val DIALOG_CUT = "couper"
private const val DIALOG_CLOSE = "fermer"
private const val ORIENT_LANDSCAPE = "paysage"
private const val ORIENT_PORTRAIT = "portrait"

/** L'état montré avant que la session existe : en train de s'ouvrir, ou perdue (l'app a été tuée entre-temps). */
private val OPENING: StateFlow<TerminalState> = MutableStateFlow(TerminalState())
private val LOST: StateFlow<TerminalState> = MutableStateFlow(TerminalState(phase = TerminalPhase.CLOSED))

/**
 * Le terminal (la maquette validée `ecrans/serveurs-terminal.js`), une page à lui : en haut le retour, la session
 * (toucher « clé · compte ▾ » : tes terminaux), Injecter et ⋮ (le compte, la fiche, le paysage, les sessions, fermer).
 * Dessous, l'écran (xterm.js, [TermWeb]) à la largeur du téléphone, la ligne d'état, la ligne de Mika et la barre de
 * touches ; le panneau de Mika se déplie en bas (à droite en paysage), à côté du shell et pas dedans.
 *
 * La session est au registre de l'app ([fr.qwartz.mika.data.moi.servers.Terminals]) : elle s'ouvre ici une fois l'écran
 * mesuré (sa taille part avec l'ouverture), puis la route porte son numéro — un retour, une rotation, une autre app la
 * retrouvent telle quelle. Une route qui nomme un terminal que l'app n'a plus (l'app tuée entre-temps) dit qu'il est
 * fermé et propose de le rouvrir.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TerminalScreen(graph: AppGraph, route: Route.ServerTerminal) {
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: TerminalViewModel = viewModel(key = "servers.terminal|$session|${route.machine}") { TerminalViewModel(ServersDeps(graph), route.machine) }
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    FollowLive(graph.live, SERVERS_TOPICS, vm, onShown = { vm.resume() }) { vm.onLive(it) }
    val list by graph.terminals.list.collectAsStateWithLifecycle()
    val termStates by graph.terminals.states.collectAsStateWithLifecycle()
    val t: TerminalSession? = list.firstOrNull { it.id == route.terminal }
    val state by remember(t, route.terminal) { t?.state ?: if (route.terminal > 0) LOST else OPENING }.collectAsStateWithLifecycle()
    val m = vm.machine.valueOrNull

    val page = remember { TermPage() }
    var readyTick by remember { mutableIntStateOf(0) }
    var size by remember { mutableStateOf<Pair<Int, Int>?>(null) }
    var appCursor by remember { mutableStateOf(false) }
    var mods by remember { mutableStateOf(TermMods.NONE) }
    var input by remember { mutableStateOf<TermInputView?>(null) }
    var rendererGone by remember { mutableStateOf(false) }
    var opening by remember { mutableStateOf(false) }
    var panelOpen by rememberSaveable { mutableStateOf(false) }
    var sheet by rememberSaveable { mutableStateOf("") }
    var dialog by rememberSaveable { mutableStateOf("") }
    /** L'orientation demandée par ⋮ : vide (celle du téléphone), [ORIENT_LANDSCAPE] ou [ORIENT_PORTRAIT]. */
    var orientation by rememberSaveable { mutableStateOf("") }
    val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    val imeOpen = WindowInsets.isImeVisible
    val activity = LocalContext.current.findActivity()
    val ready = state.phase == TerminalPhase.READY
    val tooMany = stringResource(R.string.sv_term_too_many)
    val cannot = stringResource(R.string.sv_term_cannot)

    // ── ouvrir la session : la machine lue, l'écran mesuré ──
    LaunchedEffect(route.terminal, m?.id, size) {
        if (route.terminal > 0 || opening) return@LaunchedEffect
        val mm = m ?: return@LaunchedEffect
        val (c, r) = size ?: return@LaunchedEffect
        if (!mm.can.connect) {
            shell.toast(cannot)
            shell.back()
            return@LaunchedEffect
        }
        opening = true
        val nt = graph.terminals.open(mm.id, route.account, firstRoute(mm), mm.name, mm.key, c, r)
        opening = false
        if (nt == null) {
            shell.toast(tooMany)
            shell.back()
        } else {
            shell.replace(route.copy(terminal = nt.id))
        }
    }

    // ── l'écran : tout ce que la session a reçu, puis la suite ──
    LaunchedEffect(t, readyTick) {
        if (t == null || readyTick == 0) return@LaunchedEffect
        page.reset()
        var pos = 0L
        t.log.version.collect {
            val slice = t.log.since(pos)
            if (slice.reset) page.reset()
            if (slice.text.isNotEmpty()) page.write(slice.text)
            pos = slice.end
        }
    }
    LaunchedEffect(t, size) { size?.let { (c, r) -> t?.resize(c, r) } }

    // ── ce que la session dit en passant ──
    val res = LocalResources.current
    LaunchedEffect(t) {
        t?.notices?.collect { n ->
            when (n) {
                is TerminalNotice.Injected -> shell.toast(res.getString(R.string.sv_injected, n.name))
                is TerminalNotice.Error -> shell.toast(n.message)
                TerminalNotice.HostKeyConfirmed -> shell.toast(res.getString(R.string.sv_host_key_confirmed))
            }
        }
    }

    // ── le paysage, demandé par ⋮ ; rendu au portrait en quittant le terminal ──
    LaunchedEffect(orientation) {
        activity?.requestedOrientation = when (orientation) {
            ORIENT_LANDSCAPE -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            ORIENT_PORTRAIT -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
            else -> ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
    }
    DisposableEffect(Unit) {
        onDispose {
            if (activity?.isChangingConfigurations != true) activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
    }

    // ── la saisie ──
    fun setAppCursor(on: Boolean) {
        appCursor = on
    }

    fun isReady(): Boolean = state.phase == TerminalPhase.READY

    fun typeText(s: String) {
        if (!ready) return
        t?.input(TerminalKeys.text(s, mods))
        if (mods.any) mods = TermMods.NONE
    }

    fun typeKey(k: TermKey, ctrl: Boolean = false, alt: Boolean = false) {
        if (!ready) return
        t?.input(TerminalKeys.key(k, TermMods(mods.ctrl || ctrl, mods.alt || alt), appCursor))
        if (mods.any) mods = TermMods.NONE
    }
    SideEffect {
        input?.let { v ->
            v.onText = { typeText(it) }
            v.onKey = { k, ctrl, alt -> typeKey(k, ctrl, alt) }
            v.onCtrlAlt = { s, ctrl, alt -> if (ready) t?.input(TerminalKeys.text(s, TermMods(ctrl || mods.ctrl, alt || mods.alt))).also { mods = TermMods.NONE } }
        }
    }
    val host = remember {
        object : TermHost {
            override fun onReady() {
                readyTick++
            }

            override fun onSize(cols: Int, rows: Int) {
                size = cols to rows
            }

            /** Le shell a demandé le curseur d'application (vim, less) : les flèches changent de séquence. */
            override fun onModes(appCursor: Boolean) {
                setAppCursor(appCursor)
            }

            override fun onTap() {
                if (isReady()) input?.showKeyboard()
            }
        }
    }

    val keyName = m?.let { ServersWords.clean(it.key) } ?: t?.key.orEmpty()
    val user = state.ready?.account?.user?.let(ServersWords::clean)
        ?: m?.accounts?.firstOrNull { it.id == route.account }?.user?.let(ServersWords::clean)
    SectionScaffold(
        topBar = {
            MikaTopBar(
                title = listOfNotNull(keyName.ifBlank { null }, user).joinToString(" · "),
                nav = BarNav.BACK,
                subtitle = listOfNotNull(
                    (m?.name ?: t?.name)?.let(ServersWords::clean),
                    state.ready?.let { r -> r.via?.let { stringResource(R.string.sv_route_via, ServersWords.clean(it.name)) } ?: r.relay?.let { stringResource(R.string.sv_route_by_relay, ServersWords.clean(it.name)) } ?: stringResource(R.string.sv_route_by_server) },
                ).joinToString(" · "),
                onTitle = {
                    vm.loadMachines()
                    sheet = SHEET_TERMINALS
                },
                titleDescription = stringResource(R.string.sv_terminals_title),
                face = false,
            ) {
                FilledTonalButton(
                    onClick = {
                        t?.askEntries()
                        sheet = SHEET_INJECT
                    },
                    enabled = ready,
                    modifier = Modifier.padding(end = 2.dp),
                ) {
                    MIcon(R.drawable.ic_m_key, null, size = 16.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.sv_inject))
                }
                BarMenu(
                    buildList {
                        if (m != null && m.accounts.count { it.usable } > 1) {
                            add(MenuEntry(stringResource(R.string.sv_term_account_menu, user.orEmpty()), R.drawable.ic_m_user) { sheet = SHEET_ACCOUNT })
                        }
                        add(MenuEntry(stringResource(R.string.sv_term_machine_menu), R.drawable.ic_m_server) { shell.navigate(Route.ServerMachine(route.machine)) })
                        add(
                            MenuEntry(stringResource(if (landscape) R.string.sv_term_portrait else R.string.sv_term_landscape), R.drawable.ic_m_rotate) {
                                orientation = if (landscape) ORIENT_PORTRAIT else ORIENT_LANDSCAPE
                            },
                        )
                        add(MenuEntry(stringResource(R.string.sv_term_sessions_menu), R.drawable.ic_m_history) { shell.navigate(Route.ServerMachine(route.machine, MachineTabs.SESSIONS)) })
                        if (state.alive) add(MenuEntry(stringResource(R.string.sv_term_close), R.drawable.ic_m_x) { dialog = DIALOG_CLOSE })
                    },
                )
            }
        },
    ) { modifier ->
        if (route.terminal == 0L && t == null && vm.machine is Load.Failed) {
            Notice((vm.machine as Load.Failed).error.said, modifier, action = stringResource(R.string.retry), onAction = vm::retry)
            return@SectionScaffold
        }
        val screen = @Composable { mod: Modifier ->
            Box(mod.background(TERM_BG)) {
                if (rendererGone) {
                    Notice(stringResource(R.string.sv_term_renderer_gone), Modifier.fillMaxSize(), action = stringResource(R.string.retry), onAction = {
                        rendererGone = false
                        readyTick = 0
                    })
                } else {
                    TermWeb(page, host, replay = false, onGone = { rendererGone = true }, modifier = Modifier.fillMaxSize())
                }
                // la saisie : invisible, elle tient le focus et le clavier
                TermInput(onCreated = { input = it }, modifier = Modifier.size(1.dp).align(Alignment.BottomStart))
            }
        }
        val below = @Composable {
            StatusLine(state, m, size)
            when {
                route.terminal > 0 && (t == null || !state.alive) -> ClosedBar(
                    state,
                    onReopen = { shell.replace(Route.ServerTerminal(route.machine, t?.account ?: route.account)) },
                    onForget = {
                        t?.let { graph.terminals.forget(it.id) }
                        shell.back()
                    },
                )
                else -> {
                    if (!panelOpen || landscape) MikaStrip(state) { panelOpen = true }
                    if (!panelOpen || landscape) {
                        KeyBar(
                            mods, enabled = ready, keyboardOpen = imeOpen, oneRow = landscape,
                            onMods = { mods = it },
                            onKey = { typeKey(it) },
                            onText = { typeText(it) },
                            onKeyboard = { if (imeOpen) input?.hideKeyboard() else input?.showKeyboard() },
                        )
                    }
                }
            }
        }
        val panel = @Composable { mod: Modifier ->
            if (t != null) {
                MikaPanel(
                    t, state, m, vm, landscape,
                    onClose = { panelOpen = false },
                    onCut = { dialog = DIALOG_CUT },
                    onLevel = { shell.navigate(Route.ServerMachine(route.machine, MachineTabs.ACCESS)) },
                    modifier = mod,
                )
            }
        }
        val hk = state.hostKey
        if (landscape) {
            Row(modifier.imePadding()) {
                Column(Modifier.weight(1f).fillMaxHeight()) {
                    if (state.phase == TerminalPhase.HOST_KEY && hk != null && t != null) HostKeySection(hk, ServersWords.clean(m?.name ?: t.name), onCancel = { cancel(graph, shell, t) }, onConfirm = t::confirmHostKey)
                    screen(Modifier.weight(1f).fillMaxWidth())
                    below()
                }
                if (panelOpen && t != null) {
                    VerticalDivider()
                    panel(Modifier.fillMaxHeight().width(300.dp))
                }
            }
        } else {
            Column(modifier.imePadding()) {
                if (state.phase == TerminalPhase.HOST_KEY && hk != null && t != null) HostKeySection(hk, ServersWords.clean(m?.name ?: t.name), onCancel = { cancel(graph, shell, t) }, onConfirm = t::confirmHostKey)
                screen(Modifier.weight(1f).fillMaxWidth())
                below()
                if (panelOpen && t != null && state.alive) panel(Modifier.fillMaxWidth().fillMaxHeight(0.5f))
            }
        }
    }

    val cur = t
    when (sheet) {
        SHEET_INJECT -> if (cur != null) InjectSheet(cur, state, m, onDismiss = { sheet = "" })
        SHEET_TERMINALS -> TerminalsSheet(
            list, termStates, route.terminal, vm.machines,
            onGo = { x ->
                sheet = ""
                if (x.id != route.terminal) shell.replace(Route.ServerTerminal(x.machine, x.account, x.id))
            },
            onForget = { x -> graph.terminals.forget(x.id) },
            onOpen = { mm ->
                sheet = ""
                shell.navigate(Route.ServerTerminal(mm.id))
            },
            onDismiss = { sheet = "" },
        )
        SHEET_ACCOUNT -> if (m != null) {
            val current = state.ready?.account?.id ?: route.account
            AccountSheet(m.accounts.filter { it.usable }, current, onPick = { a ->
                sheet = ""
                if (a.id != current) {
                    val held = graph.terminals.alive(m.id, a.id)
                    shell.navigate(Route.ServerTerminal(m.id, a.id, held?.id ?: 0L))
                }
            }, onDismiss = { sheet = "" })
        }
    }
    when (dialog) {
        DIALOG_CUT -> ConfirmDialog(
            title = stringResource(R.string.sv_mika_cut_q),
            text = stringResource(R.string.sv_mika_cut_q_text, keyName),
            confirm = stringResource(R.string.sv_mika_cut),
            onConfirm = {
                dialog = ""
                t?.cutMika(true)
            },
            onDismiss = { dialog = "" },
            danger = true,
        )
        DIALOG_CLOSE -> {
            val herOn = ServersWords.herActive(state.mika.cut, state.panel.size, state.accords.size)
            val closedWords = stringResource(R.string.sv_term_closed_toast, ServersWords.durationWords((graph.clock.wallMs() - state.readyAt).coerceAtLeast(0)))
            ConfirmDialog(
                title = stringResource(R.string.sv_term_close_q, keyName),
                text = stringResource(if (herOn) R.string.sv_term_close_q_mika else R.string.sv_term_close_q_text),
                confirm = stringResource(R.string.sv_close),
                onConfirm = {
                    dialog = ""
                    val x = t ?: return@ConfirmDialog
                    if (state.readyAt > 0) shell.toast(closedWords)
                    graph.terminals.forget(x.id)
                    shell.back()
                },
                onDismiss = { dialog = "" },
                danger = true,
            )
        }
    }
}

/** La route par où ouvrir : celle du serveur s'il la permet (vide : le serveur la prend), sinon la première permise. */
private fun firstRoute(m: MachineDetail): String =
    if (m.routes.isEmpty() || m.routes.any { it.kind == ServersForms.ROUTE_SERVER }) "" else m.routes.first().route

/** « Annuler » devant la clé d'hôte : ce terminal se ferme. */
private fun cancel(graph: AppGraph, shell: Shell, t: TerminalSession) {
    graph.terminals.forget(t.id)
    shell.back()
}
