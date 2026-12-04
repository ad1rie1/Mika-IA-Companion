package fr.qwartz.mika.ui.servers

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AssistChip
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.CastCursor
import fr.qwartz.mika.data.moi.servers.CastFiles
import fr.qwartz.mika.data.moi.servers.CastPlay
import fr.qwartz.mika.data.moi.servers.CastStep
import fr.qwartz.mika.data.moi.servers.Command
import fr.qwartz.mika.data.moi.servers.Keep
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.SessionSheet
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ConfirmDialog
import fr.qwartz.mika.ui.components.SetDivider
import fr.qwartz.mika.ui.components.SetGroup
import fr.qwartz.mika.ui.components.SetSwitch
import fr.qwartz.mika.ui.components.ChoiceSeg
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.BarMenu
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MenuEntry
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.Notice
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.Tag
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException

private const val SHEET_MARKS = "reperes"
private const val SHEET_INFOS = "infos"
private const val SHEET_READING = "lecture"

/**
 * Le lecteur d'une session (la maquette validée `ecrans/serveurs-terminal.js`, `vueLecteur`) : en haut qui, quelle
 * machine, quand, d'où, le compte ; ⓘ la fiche de la session ; l'écran rejoué (xterm.js en lecture seule, police réduite
 * pour tenir dans la largeur), le repère où l'on est (toucher : la liste), la frise, ⏮, lecture, le temps et la vitesse.
 * Sans écran gardé : ses commandes et leurs sorties, masquées. Une session encore ouverte se relit jusqu'à sa dernière
 * minute enregistrée ; « Actualiser » lit la suite, « Fermer sa session » est au propriétaire de la machine.
 */
@Composable
fun PlayerScreen(graph: AppGraph, route: Route.ServerSession) {
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: PlayerViewModel = viewModel(key = "servers.player|$session|${route.id}") { PlayerViewModel(ServersDeps(graph), route.id) }
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm, route) { vm.start(route.at.takeIf { it >= 0 }, route.atMs.takeIf { it > 0 }) }
    FollowLive(graph.live, SERVERS_TOPICS, vm, onShown = {}) { vm.onLive(it) }
    var sheet by rememberSaveable { mutableStateOf("") }
    var closing by rememberSaveable { mutableStateOf(false) }
    val s = vm.sheet.valueOrNull
    val r = vm.rec
    val now = rememberNow()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val savedWord = stringResource(R.string.sv_player_saved)
    val failedWord = stringResource(R.string.sv_player_save_failed)
    val download = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument(if (r?.none != false) CastFiles.TEXT_MIME else CastFiles.CAST_MIME)) { uri: Uri? ->
        val sh = vm.sheet.valueOrNull
        val rr = vm.rec
        if (uri == null || sh == null) return@rememberLauncherForActivityResult
        val text = if (rr == null || rr.none) CastFiles.commands(sh.commands) else CastFiles.cast(rr.header, rr.events, sh.started)
        scope.launch {
            val ok = withContext(Dispatchers.IO) {
                try {
                    context.contentResolver.openOutputStream(uri)?.use { it.write(text.toByteArray(Charsets.UTF_8)) } != null
                } catch (_: IOException) {
                    false
                } catch (_: SecurityException) {
                    false
                }
            }
            shell.toast(if (ok) savedWord else failedWord)
        }
    }
    val startDownload = {
        if (s != null) download.launch(if (r?.none != false) CastFiles.textName(s.id) else CastFiles.castName(s.id))
    }
    SectionScaffold(
        topBar = {
            MikaTopBar(
                title = s?.let {
                    listOf(ServersWords.whoName(it.who), ServersWords.clean(it.machine.key), if (it.open && !it.who.me) stringResource(R.string.sv_since, ServersWords.hhmm(it.started)) else ServersWords.dayWords(it.started, now) + " " + ServersWords.hhmm(it.started)).joinToString(" · ")
                }.orEmpty(),
                nav = BarNav.BACK,
                subtitle = s?.let {
                    listOf(fromWords(it), ServersWords.clean(it.user), if (it.open) stringResource(R.string.sv_running) else ServersWords.durationWords((it.ended - it.started).coerceAtLeast(0))).filter { x -> x.isNotBlank() }.joinToString(" · ")
                },
                face = false,
            ) {
                if (s != null) {
                    BarAction(R.drawable.ic_m_info, stringResource(R.string.sv_player_infos), { sheet = SHEET_INFOS })
                    BarMenu(
                        buildList {
                            add(MenuEntry(stringResource(if (r?.none != false) R.string.sv_player_download_text else R.string.sv_player_download), R.drawable.ic_m_download) { startDownload() })
                            add(MenuEntry(stringResource(R.string.sv_term_machine_menu), R.drawable.ic_m_server) { shell.navigate(Route.ServerMachine(s.machine.id)) })
                            add(MenuEntry(stringResource(R.string.sv_player_all_sessions), R.drawable.ic_m_history) { shell.navigate(Route.Servers(TAB_SESSIONS)) })
                            if (s.open && s.canClose && !s.who.me) add(MenuEntry(stringResource(R.string.sv_player_close_other), R.drawable.ic_m_x) { closing = true })
                        },
                    )
                }
            }
        },
    ) { modifier ->
        LoadBox(vm.sheet, onRetry = vm::retry, modifier = modifier) { sh ->
            Column(modifier.fillMaxSize()) {
                if (sh.open || r?.open == true) OpenBanner(sh, vm, onClose = { closing = true })
                val rec = r
                if (rec == null) {
                    Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) { Notice(stringResource(R.string.sv_loading)) }
                } else if (rec.none) {
                    Caption(R.drawable.ic_m_terminal, stringResource(R.string.sv_player_commands_only), "")
                    CommandsReplay(sh.commands, Modifier.weight(1f))
                } else {
                    Caption(
                        if (sh.origin == "terminal") R.drawable.ic_m_monitor else R.drawable.ic_m_terminal,
                        stringResource(if (sh.origin == "terminal") R.string.sv_player_screen else R.string.sv_player_her_screen),
                        ServersWords.hhmmss(sh.started + (vm.t * 1000).toLong()),
                    )
                    ReplayScreen(vm, rec, Modifier.weight(1f).fillMaxWidth())
                    MarkHere(rec, vm.t, sh.who.her) { sheet = SHEET_MARKS }
                    Frise(rec, vm.t, sh.who.her, onSeek = vm::seek)
                    Controls(vm, rec, sh, onSpeed = { sheet = SHEET_READING })
                }
            }
        }
    }
    val sh = s
    when (sheet) {
        SHEET_MARKS -> if (sh != null && r != null) MarksSheet(sh, r, vm.t, onGo = { at ->
            vm.seek(at + 0.05)
            sheet = ""
        }, onDismiss = { sheet = "" })
        SHEET_INFOS -> if (sh != null) InfosSheet(sh, r, vm.keep, now, onDownload = {
            sheet = ""
            startDownload()
        }, onDismiss = { sheet = "" })
        SHEET_READING -> ReadingSheet(vm, onDismiss = { sheet = "" })
    }
    if (closing && sh != null) {
        ConfirmDialog(
            title = stringResource(R.string.sv_player_close_q, ServersWords.whoName(sh.who)),
            text = stringResource(R.string.sv_player_close_q_text, ServersWords.clean(sh.machine.key), ServersWords.whoName(sh.who)),
            confirm = stringResource(R.string.sv_player_close_other),
            onConfirm = {
                closing = false
                vm.closeOther("")
            },
            onDismiss = { closing = false },
            danger = true,
        )
    }
}

/** D'où : le terminal, le mode pro, le chat, une procédure. */
@Composable
private fun fromWords(s: SessionSheet): String = when (s.origin) {
    "pro" -> stringResource(R.string.sv_origin_pro)
    "chat" -> stringResource(R.string.sv_origin_chat)
    else -> ServersWords.clean(s.originLabel.ifBlank { ServersWords.originWords(s.origin) })
}

@Composable
private fun OpenBanner(s: SessionSheet, vm: PlayerViewModel, onClose: () -> Unit) {
    val last = vm.rec?.let { s.started + (it.duration * 1000).toLong() } ?: s.started
    Surface(color = states.okContainer) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.Top) {
            MIcon(R.drawable.ic_m_history, null, size = 18.dp, tint = states.ok, modifier = Modifier.padding(top = 2.dp))
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.sv_player_open_title, ServersWords.hhmm(last)), style = MaterialTheme.typography.titleSmall)
                Text(
                    stringResource(if (s.who.me) R.string.sv_player_open_mine else R.string.sv_player_open_other),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Row {
                    TextButton(onClick = vm::more, enabled = !vm.loadingMore) {
                        MIcon(R.drawable.ic_m_refresh, null, size = 16.dp)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(R.string.sv_player_refresh))
                    }
                    if (s.canClose && !s.who.me && s.open) {
                        TextButton(onClick = onClose, enabled = !vm.busy) { Text(stringResource(R.string.sv_player_close_other), color = MaterialTheme.colorScheme.error) }
                    }
                }
            }
        }
    }
}

@Composable
private fun Caption(icon: Int, text: String, clock: String) {
    Row(Modifier.fillMaxWidth().background(TERM_BG).padding(horizontal = 12.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
        MIcon(icon, null, size = 13.dp, tint = TERM_DIM)
        Spacer(Modifier.width(6.dp))
        Text(text, color = TERM_DIM, fontSize = 12.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (clock.isNotEmpty()) Text(clock, color = TERM_DIM, fontSize = 12.sp, fontFamily = FontFamily.Monospace)
    }
}

/** L'écran rejoué : un xterm en lecture seule, écrit jusqu'au temps du lecteur ([CastCursor]). */
@Composable
private fun ReplayScreen(vm: PlayerViewModel, rec: Recording, modifier: Modifier) {
    val page = remember { TermPage() }
    var readyTick by remember { mutableIntStateOf(0) }
    var gone by remember { mutableStateOf(false) }
    val host = remember {
        object : TermHost {
            override fun onReady() {
                readyTick++
            }

            override fun onSize(cols: Int, rows: Int) = Unit
            override fun onModes(appCursor: Boolean) = Unit
            override fun onTap() = Unit
        }
    }
    // un écran neuf (recréé, ou l'enregistrement relu) prend un curseur neuf
    val cursor = remember(readyTick, rec) { CastCursor(rec.header) }
    LaunchedEffect(readyTick, rec, vm.t) {
        if (readyTick == 0) return@LaunchedEffect
        for (step in cursor.seek(rec.events, vm.t)) {
            when (step) {
                CastStep.Reset -> page.reset()
                is CastStep.Resize -> page.resize(step.cols, step.rows)
                is CastStep.Write -> page.write(step.text)
            }
        }
        page.bottom()
    }
    Box(modifier.background(TERM_BG)) {
        if (gone) {
            Notice(stringResource(R.string.sv_term_renderer_gone), Modifier.fillMaxSize(), action = stringResource(R.string.retry), onAction = {
                gone = false
                readyTick = 0
            })
        } else {
            TermWeb(page, host, replay = true, onGone = { gone = true }, modifier = Modifier.fillMaxSize())
        }
    }
}

/** Sans écran : ses commandes et leurs sorties (masquées par le serveur). */
@Composable
private fun CommandsReplay(commands: List<Command>, modifier: Modifier) {
    LazyColumn(modifier.fillMaxWidth().background(TERM_BG)) {
        if (commands.isEmpty()) item { Text(stringResource(R.string.sv_player_no_command), color = TERM_DIM, modifier = Modifier.padding(16.dp)) }
        items(commands, key = { "c${it.id}" }) { c ->
            Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(ServersWords.hhmmss(c.at), color = TERM_DIM, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
                    Spacer(Modifier.width(8.dp))
                    Text(ServersWords.clean(c.text), color = if (c.who.her) TERM_PINK else TERM_FG, fontFamily = FontFamily.Monospace, fontSize = 12.sp, modifier = Modifier.weight(1f), maxLines = 3, overflow = TextOverflow.Ellipsis)
                    if (c.grant == "trente") Tag(stringResource(R.string.sv_thirty_tag), Tone.MIKA)
                    c.exitStatus?.let {
                        Spacer(Modifier.width(4.dp))
                        Tag("$it", if (it != 0) Tone.DANGER else Tone.OK)
                    }
                }
                if (c.output.isNotBlank()) {
                    Text(
                        ServersWords.clean(c.output.replace("\n", " ")).replace(" ", "\n") + if (c.outputCut) "\n…" else "",
                        color = TERM_FG, fontFamily = FontFamily.Monospace, fontSize = 11.sp, modifier = Modifier.padding(top = 3.dp, start = 4.dp),
                    )
                }
            }
        }
    }
}

/** Le repère où l'on est (le dernier passé) : toucher ouvre la liste. */
@Composable
private fun MarkHere(rec: Recording, t: Double, her: Boolean, onOpen: () -> Unit) {
    val m = ServersWords.markAt(rec.marks, t) ?: return
    Row(
        Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceContainer).clickable(onClick = onOpen).padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        MarkIcon(m.kind, her)
        Spacer(Modifier.width(8.dp))
        Text(ServersWords.mmss(m.t), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.width(8.dp))
        Text(
            markWords(m), fontFamily = if (m.kind == 'i') null else FontFamily.Monospace, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        Text(pluralStringResource(R.plurals.sv_marks, rec.marks.size, rec.marks.size), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.width(4.dp))
        MIcon(R.drawable.ic_m_chev_up, null, size = 16.dp)
    }
}

@Composable
private fun markWords(m: ServersWords.Mark): String = if (m.kind == 'i') stringResource(R.string.sv_mark_injection, m.text) else m.text

@Composable
private fun MarkIcon(kind: Char, her: Boolean) {
    val (icon, tone) = when {
        kind == 'i' -> R.drawable.ic_m_key to Tone.WARN
        her || kind == 'k' -> R.drawable.ic_m_terminal to Tone.MIKA
        else -> R.drawable.ic_m_terminal to Tone.INFO
    }
    LeadIcon(icon, tone, size = 24.dp)
}

/** La frise : ce qui est joué, les repères (les tiens, les siens en rose, les injections en ambre), la tête ; toucher ou
 *  glisser va à ce moment. */
@Composable
private fun Frise(rec: Recording, t: Double, her: Boolean, onSeek: (Double) -> Unit) {
    val d = rec.duration
    val done = MaterialTheme.colorScheme.primary
    val track = MaterialTheme.colorScheme.surfaceContainerHighest
    val pink = mika.fill
    val amber = states.warn
    val mine = MaterialTheme.colorScheme.primary
    val described = stringResource(R.string.sv_player_frise)
    Canvas(
        Modifier.fillMaxWidth().height(34.dp).padding(horizontal = 16.dp)
            .semantics { contentDescription = described }
            .pointerInput(d) { detectTapGestures { o -> if (size.width > 0) onSeek(o.x / size.width * d) } }
            .pointerInput(d) { detectHorizontalDragGestures { change, _ -> if (size.width > 0) onSeek(change.position.x / size.width * d) } },
    ) {
        val y = size.height / 2
        val h = 4.dp.toPx()
        drawRoundRect(track, Offset(0f, y - h / 2), Size(size.width, h), CornerRadius(h / 2))
        val share = ServersWords.share(t, d)
        drawRoundRect(done, Offset(0f, y - h / 2), Size(size.width * share, h), CornerRadius(h / 2))
        val mh = 12.dp.toPx()
        val mw = 2.5.dp.toPx()
        for (m in rec.marks) {
            val x = size.width * ServersWords.share(m.t, d)
            val c = when {
                m.kind == 'i' -> amber
                her || m.kind == 'k' -> pink
                else -> mine
            }
            drawRect(c, Offset(x - mw / 2, y - mh / 2), Size(mw, mh))
        }
        drawCircle(done, radius = 7.dp.toPx(), center = Offset(size.width * share, y))
    }
}

@Composable
private fun Controls(vm: PlayerViewModel, rec: Recording, s: SessionSheet, onSpeed: () -> Unit) {
    Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 8.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = vm::toStart) { MIcon(R.drawable.ic_m_skip_back, stringResource(R.string.sv_player_start)) }
        FilledIconButton(onClick = vm::toggle, enabled = rec.duration > 0) {
            MIcon(if (vm.playing) R.drawable.ic_m_pause else R.drawable.ic_m_play, stringResource(R.string.sv_player_play))
        }
        Spacer(Modifier.width(10.dp))
        Text("${ServersWords.mmss(vm.t)} / ${ServersWords.mmss(rec.duration)}", fontFamily = FontFamily.Monospace, fontSize = 13.sp)
        if (s.open) {
            Spacer(Modifier.width(8.dp))
            Tag(stringResource(R.string.sv_running), Tone.OK)
        }
        Spacer(Modifier.weight(1f))
        AssistChip(onClick = onSpeed, label = { Text(CastPlay.speedWords(vm.speed)) }, trailingIcon = { MIcon(R.drawable.ic_m_chev_down, null, size = 14.dp) })
    }
}

// ── Les feuilles ────────────────────────────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MarksSheet(s: SessionSheet, rec: Recording, t: Double, onGo: (Double) -> Unit, onDismiss: () -> Unit) {
    val passed = rec.marks.count { it.t <= t + 0.01 }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        LazyColumn(Modifier.navigationBarsPadding()) {
            item {
                Text(stringResource(R.string.sv_marks_title, rec.marks.size), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            }
            itemsIndexed(rec.marks) { i, m ->
                Row(
                    Modifier.fillMaxWidth().background(if (i == passed - 1) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.surface)
                        .clickable { onGo(m.t) }.padding(horizontal = 20.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    MarkIcon(m.kind, s.who.her)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(ServersWords.hhmmss(s.started + (m.t * 1000).toLong()), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(markWords(m), fontFamily = if (m.kind == 'i') null else FontFamily.Monospace, fontSize = 13.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
            item {
                Text(
                    stringResource(if (s.origin == "terminal") R.string.sv_marks_note_terminal else R.string.sv_marks_note_her),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 24.dp, vertical = 10.dp),
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun InfosSheet(s: SessionSheet, rec: Recording?, keep: Keep?, now: Long, onDownload: () -> Unit, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Row(Modifier.padding(horizontal = 24.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                WhoAvatar(s.who, 48.dp)
                Spacer(Modifier.width(14.dp))
                Column {
                    Text(ServersWords.whoName(s.who, full = true), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text(
                        fromWords(s) + (s.forWho?.let { f -> if (!f.me) " · " + stringResource(R.string.sv_for_who, ServersWords.whoName(f)) else if (s.who.her) " · " + stringResource(R.string.sv_at_your_request) else "" } ?: ""),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            SetGroup {
                InfoRow(stringResource(R.string.sv_info_machine)) { Text(ServersWords.clean(s.machine.name) + " · " + ServersWords.clean(s.machine.key)) }
                SetDivider()
                InfoRow(stringResource(R.string.sv_info_account)) { Text(ServersWords.clean(s.user), fontFamily = FontFamily.Monospace) }
                SetDivider()
                InfoRow(stringResource(R.string.sv_info_route)) { Text(ServersWords.routeWords(s.route)) }
                SetDivider()
                InfoRow(stringResource(R.string.sv_info_when)) {
                    val end = if (s.ended > 0) s.ended else s.started + ((rec?.duration ?: 0.0) * 1000).toLong()
                    Text(
                        if (s.open) stringResource(R.string.sv_info_when_open, ServersWords.dayWords(s.started, now), ServersWords.hhmm(s.started), ServersWords.hhmm(end))
                        else stringResource(R.string.sv_info_when_closed, ServersWords.dayWords(s.started, now), ServersWords.hhmm(s.started), ServersWords.hhmm(end), ServersWords.durationWords(end - s.started)),
                    )
                }
                SetDivider()
                InfoRow(stringResource(R.string.sv_info_kept)) {
                    Text(
                        when {
                            rec == null || rec.none -> stringResource(R.string.sv_info_kept_commands)
                            keep != null && keep.screensDays > 0 -> stringResource(R.string.sv_info_kept_screen, ServersWords.dayWords(s.started + keep.screensDays * 86_400_000L, now), ServersWords.keepDays(keep.sessionsDays))
                            else -> stringResource(R.string.sv_info_kept_both)
                        },
                    )
                }
                s.closedBy?.takeIf { !it.me }?.let { by ->
                    SetDivider()
                    InfoRow(stringResource(R.string.sv_info_closed_by)) { Text(ServersWords.whoName(by) + if (s.reason.isNotBlank()) " · " + ServersWords.clean(s.reason) else "") }
                }
            }
            FilledTonalButton(onClick = onDownload, modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 12.dp)) {
                MIcon(R.drawable.ic_m_download, null, size = 18.dp)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(if (rec == null || rec.none) R.string.sv_player_download_text else R.string.sv_player_download))
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ReadingSheet(vm: PlayerViewModel, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.navigationBarsPadding().padding(bottom = 16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(stringResource(R.string.sv_reading_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp))
            Text(stringResource(R.string.sv_reading_speed), style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            ChoiceSeg(CastPlay.SPEEDS.map { it.toString() to CastPlay.speedWords(it) }, vm.speed.toString(), { v -> v.toDoubleOrNull()?.let(vm::pickSpeed) }, Modifier.padding(horizontal = 10.dp))
            SetSwitch(stringResource(R.string.sv_reading_skip), stringResource(R.string.sv_reading_skip_help), vm.skip, vm::pickSkip)
            Spacer(Modifier.size(4.dp))
        }
    }
}
