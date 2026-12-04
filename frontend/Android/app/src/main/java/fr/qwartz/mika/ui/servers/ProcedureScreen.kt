package fr.qwartz.mika.ui.servers

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.Procedure
import fr.qwartz.mika.data.moi.servers.ProcedureRun
import fr.qwartz.mika.data.moi.servers.ServerLimits
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.Who
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ConfirmDialog
import fr.qwartz.mika.ui.components.PickField
import fr.qwartz.mika.ui.components.SetField
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.BarMenu
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MenuEntry
import fr.qwartz.mika.ui.shell.MikaFace
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.Tag
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.vault.LockNote
import fr.qwartz.mika.ui.vault.findActivity

/** Une confirmation d'une procédure. */
private enum class ProcConfirm { REFUSE, DELETE }

/**
 * Une procédure, en page (la maquette validée `ecrans/serveurs.js::vueProcedure`) : pourquoi Mika la propose, ses
 * étapes telles qu'elles partiront et le compte, quand elle part, son historique (chaque lancement se rejoue). En bas :
 * Refuser · Valider · Valider et lancer (proposée), ou Modifier · Lancer (validée) ; ⋮ : la modifier, son heure,
 * retirer la validation, la supprimer.
 */
@Composable
fun ProcedureScreen(graph: AppGraph, route: Route.ServerProcedure) {
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: ProcedureViewModel = viewModel(key = "servers.procedure|$session|${route.id}") { ProcedureViewModel(ServersDeps(graph), route.id, route.machine) }
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) { vm.gone.collect { shell.back() } }
    FollowLive(graph.live, SERVERS_TOPICS, vm, onShown = { vm.resume() }) { vm.onLive(it) }
    var confirm by remember { mutableStateOf<ProcConfirm?>(null) }
    var hour by rememberSaveable { mutableStateOf(false) }
    val s = vm.shown.valueOrNull
    val p = s?.procedure
    val m = s?.machine
    SectionScaffold(
        topBar = {
            MikaTopBar(
                title = p?.let { ServersWords.clean(it.name) }.orEmpty(),
                nav = BarNav.BACK,
                subtitle = if (p != null && m != null) {
                    ServersWords.clean(m.key) + " · " + if (p.proposed) stringResource(R.string.sv_proc_sub_proposed, ServersWords.whoInline(p.proposedBy)) else stringResource(R.string.sv_validated)
                } else null,
                face = false,
            ) {
                if (p != null && m != null) {
                    val entries = buildList {
                        if (m.can.procedures) add(MenuEntry(stringResource(R.string.sv_edit), R.drawable.ic_m_pen) { shell.navigate(Route.ServerProcedureForm(m.id, p.id)) })
                        if (m.can.validate && !p.proposed) {
                            add(MenuEntry(stringResource(if (p.dailyAt != null) R.string.sv_proc_change_hour else R.string.sv_proc_set_hour), R.drawable.ic_m_clock) { hour = true })
                            add(MenuEntry(stringResource(R.string.sv_proc_withdraw), R.drawable.ic_m_x) { vm.withdraw() })
                        }
                        if (m.can.procedures) add(MenuEntry(stringResource(R.string.sv_delete), R.drawable.ic_m_trash) { confirm = ProcConfirm.DELETE })
                    }
                    if (entries.isNotEmpty()) BarMenu(entries)
                }
            }
        },
        bottomBar = { if (p != null && m != null) ProcedureActions(vm, m, p, onRefuse = { confirm = ProcConfirm.REFUSE }) },
    ) { modifier ->
        LoadBox(vm.shown, onRetry = vm::retry, modifier = modifier) { shown ->
            ProcedureBody(shown.machine, shown.procedure, shown.runs, modifier)
        }
    }
    if (p != null) {
        when (confirm) {
            ProcConfirm.REFUSE -> ConfirmDialog(
                title = stringResource(R.string.sv_proc_refuse_title, ServersWords.clean(p.name)),
                text = stringResource(if (p.proposedBy?.her == true) R.string.sv_proc_refuse_her else R.string.sv_proc_refuse_text),
                confirm = stringResource(R.string.sv_refuse),
                onConfirm = {
                    confirm = null
                    vm.delete()
                },
                onDismiss = { confirm = null },
                danger = true,
            )
            ProcConfirm.DELETE -> ConfirmDialog(
                title = stringResource(R.string.sv_proc_delete_title, ServersWords.clean(p.name)),
                text = stringResource(R.string.sv_proc_delete_text),
                confirm = stringResource(R.string.sv_delete),
                onConfirm = {
                    confirm = null
                    vm.delete()
                },
                onDismiss = { confirm = null },
                danger = true,
            )
            null -> Unit
        }
        if (hour) HourDialog(p, onSave = {
            hour = false
            vm.setHour(it)
        }, onDismiss = { hour = false })
    }
}

@Composable
private fun ProcedureBody(m: MachineDetail, p: Procedure, runs: List<ProcedureRun>, modifier: Modifier) {
    val shell = LocalShell.current
    val now = rememberNow()
    LazyColumn(modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 24.dp)) {
        if (p.proposed && p.why.isNotBlank()) {
            item {
                if (p.proposedBy?.her == true) {
                    PinkBox(stringResource(R.string.sv_proc_why_her), lead = { MikaFace(28.dp) }) {
                        Text(ServersWords.clean(p.why), style = MaterialTheme.typography.bodyMedium)
                        Text(
                            stringResource(R.string.sv_proc_proposed_at, ServersWords.whenWords(p.updated, now)),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                } else {
                    Text(ServersWords.clean(p.why), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
                }
            }
        }
        if (!p.proposed && p.why.isNotBlank()) {
            item { Text(ServersWords.clean(p.why), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)) }
        }
        item {
            HeadWithCount(stringResource(R.string.sv_proc_steps)) {
                Text(
                    when {
                        p.account != null -> stringResource(R.string.sv_proc_account, ServersWords.clean(p.account.user))
                        p.runsAs != null -> stringResource(R.string.sv_proc_account_first, ServersWords.clean(p.runsAs.user))
                        else -> stringResource(R.string.sv_proc_no_account)
                    },
                    style = MaterialTheme.typography.labelMedium, fontFamily = FontFamily.Monospace, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(end = 8.dp),
                )
            }
        }
        itemsIndexed(p.steps, key = { i, _ -> "s$i" }) { i, c ->
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp), verticalAlignment = Alignment.Top) {
                Surface(shape = CircleShape, color = MaterialTheme.colorScheme.surfaceContainerHigh, modifier = Modifier.padding(top = 8.dp).size(24.dp)) {
                    Text("${i + 1}", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 3.dp), textAlign = TextAlign.Center)
                }
                Spacer(Modifier.width(10.dp))
                CodeBlock(c, Modifier.weight(1f), prompt = true)
            }
        }
        item {
            val note = when {
                p.proposed -> if (ServersWords.connects(m.level)) {
                    stringResource(R.string.sv_proc_note_proposed) + (p.dailyAt?.let { " " + stringResource(R.string.sv_proc_note_daily, ServersWords.dailyWords(it)) } ?: "")
                } else {
                    stringResource(R.string.sv_proc_note_level, ServersWords.levelOf(m.level).label)
                }
                else -> stringResource(R.string.sv_proc_note_validated, ServersWords.whenRuns(p.dailyAt).replaceFirstChar { it.uppercase() })
            }
            ServersNote(note)
        }
        if (!p.proposed && p.validatedAt > 0) {
            item {
                ServersNote(
                    stringResource(R.string.sv_proc_validated_by, ServersWords.whoInline(p.validatedBy), ServersWords.whenWords(p.validatedAt, now)),
                    icon = R.drawable.ic_m_check_circle,
                )
            }
        }
        item { HeadWithCount(stringResource(R.string.sv_proc_history), runs.size.takeIf { it > 0 }) }
        if (runs.isEmpty()) item { ServersNote(stringResource(R.string.sv_proc_never), icon = null) }
        itemsIndexed(runs, key = { i, r -> "r${r.proposal}-$i" }) { _, r -> RunLine(r, now, onClick = if (r.session > 0) ({ shell.navigate(Route.ServerSession(r.session)) }) else null) }
    }
}

@Composable
private fun RunLine(r: ProcedureRun, now: Long, onClick: (() -> Unit)?) {
    val (tone, label) = ServersWords.runTag(r.ok, r.status, r.exitStatus)
    val who = if (r.how == "lancee" && r.by != null) stringResource(R.string.sv_proc_launched_by, ServersWords.whoInline(r.by)) else ServersWords.howWords(r.how)
    Row(
        Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier).padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        WhoAvatar(if (r.how == "lancee") r.by else Who(kind = "mika"), 32.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(ServersWords.whenWords(r.at, now), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
            Text(
                listOf(who, ServersWords.clean(r.why)).filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.width(8.dp))
        Tag(label, tone)
        if (onClick != null) {
            Spacer(Modifier.width(6.dp))
            MIcon(R.drawable.ic_m_play, stringResource(R.string.sv_replay), size = 18.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** Le pied : Refuser · Valider · Valider et lancer ; ou Modifier · Lancer ; ou à qui c'est de décider. */
@Composable
private fun ProcedureActions(vm: ProcedureViewModel, m: MachineDetail, p: Procedure, onRefuse: () -> Unit) {
    val shell = LocalShell.current
    val canLaunch = ServersWords.connects(m.level)
    Surface(color = MaterialTheme.colorScheme.surfaceContainer, tonalElevation = 2.dp) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (m.can.validate && !canLaunch) {
                Text(
                    stringResource(R.string.sv_proc_level_needed, ServersWords.levelOf(m.level).label),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End), verticalAlignment = Alignment.CenterVertically) {
                when {
                    m.can.validate && p.proposed -> {
                        TextButton(onClick = onRefuse, enabled = !vm.busy) { Text(stringResource(R.string.sv_refuse), color = MaterialTheme.colorScheme.error) }
                        Spacer(Modifier.weight(1f))
                        FilledTonalButton(onClick = { vm.validate(launch = false) }, enabled = !vm.busy) { Text(stringResource(R.string.sv_validate)) }
                        Button(onClick = { vm.validate(launch = true) }, enabled = !vm.busy && canLaunch) {
                            MIcon(R.drawable.ic_m_play, null, size = 16.dp)
                            Spacer(Modifier.width(6.dp))
                            Text(stringResource(R.string.sv_validate_launch), maxLines = 1)
                        }
                    }
                    m.can.validate -> {
                        if (m.can.procedures) {
                            OutlinedButton(onClick = { shell.navigate(Route.ServerProcedureForm(m.id, p.id)) }) {
                                MIcon(R.drawable.ic_m_pen, null, size = 16.dp)
                                Spacer(Modifier.width(6.dp))
                                Text(stringResource(R.string.sv_edit))
                            }
                        }
                        Button(onClick = vm::launch, enabled = !vm.busy && canLaunch) {
                            MIcon(R.drawable.ic_m_play, null, size = 16.dp)
                            Spacer(Modifier.width(6.dp))
                            Text(stringResource(R.string.sv_launch))
                        }
                    }
                    else -> {
                        Text(
                            stringResource(if (p.proposed) R.string.sv_proc_to_owner else R.string.sv_proc_owner_launches, ServersWords.whoName(m.owner)),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f),
                        )
                        if (m.can.procedures) {
                            OutlinedButton(onClick = { shell.navigate(Route.ServerProcedureForm(m.id, p.id)) }) {
                                MIcon(R.drawable.ic_m_pen, null, size = 16.dp)
                                Spacer(Modifier.width(6.dp))
                                Text(stringResource(R.string.sv_edit))
                            }
                        }
                    }
                }
            }
        }
    }
}

/** « Chaque jour à » : une heure comme 03:30, ou rien (à la demande seulement). */
@Composable
private fun HourDialog(p: Procedure, onSave: (Int?) -> Unit, onDismiss: () -> Unit) {
    var text by rememberSaveable { mutableStateOf(ServersWords.dailyWords(p.dailyAt)) }
    var bad by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.sv_proc_hour_title, ServersWords.clean(p.name))) },
        text = {
            OutlinedTextField(
                value = text,
                onValueChange = {
                    text = it.take(5)
                    bad = false
                },
                label = { Text(stringResource(R.string.sv_proc_hour_label)) },
                placeholder = { Text("03:30") },
                singleLine = true,
                isError = bad,
                supportingText = { Text(stringResource(if (bad) R.string.sv_proc_hour_bad else R.string.sv_proc_hour_help)) },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Monospace, fontSize = 16.sp),
            )
        },
        confirmButton = {
            TextButton(onClick = {
                when (val d = ServersWords.readDaily(text)) {
                    null -> bad = true
                    ServersWords.Daily.OnDemand -> onSave(null)
                    is ServersWords.Daily.At -> onSave(d.minutes)
                }
            }) { Text(stringResource(R.string.sv_save)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.sv_cancel)) } },
    )
}

// ── Écrire une procédure ────────────────────────────────────────────────

/** Écrire ou modifier une procédure (`Route.ServerProcedureForm`), en plein écran comme le formulaire d'une machine. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ProcedureFormScreen(graph: AppGraph, route: Route.ServerProcedureForm) {
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: ProcedureFormViewModel = viewModel(key = "servers.procform|$session|${route.machine}|${route.id}") { ProcedureFormViewModel(ServersDeps(graph)) }
    LaunchedEffect(vm, route) { vm.open(route.machine, route.id) }
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) {
        vm.done.collect { id ->
            if (route.id == 0 && id > 0) shell.replace(Route.ServerProcedure(id, route.machine)) else shell.back()
        }
    }
    val activity = LocalContext.current.findActivity()
    DisposableEffect(vm) { onDispose { if (activity?.isChangingConfigurations != true) vm.clear() } }
    val r = vm.ready.valueOrNull
    SectionScaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { BarAction(R.drawable.ic_m_x, stringResource(R.string.sv_form_close), shell.back) },
                title = {
                    Text(
                        r?.procedure?.let { stringResource(R.string.sv_proc_form_edit, ServersWords.clean(it.name)) }
                            ?: r?.machine?.let { stringResource(R.string.sv_proc_form_new, ServersWords.clean(it.name)) }.orEmpty(),
                        style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                },
                actions = {
                    Button(onClick = vm::save, enabled = !vm.saving && r != null, modifier = Modifier.padding(end = 8.dp)) { Text(stringResource(R.string.sv_save)) }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { modifier ->
        LoadBox(vm.ready, onRetry = vm::retry, modifier = modifier) { ready ->
            val d = vm.draft
            val e = vm.problem
            val accounts = ServersForms.procedureAccounts(ready.machine)
            Column(modifier.imePadding().verticalScroll(rememberScrollState()).padding(top = 6.dp, bottom = 32.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                SetField(
                    stringResource(R.string.sv_proc_form_name), d.name, { v -> vm.edit { it.copy(name = v) } },
                    placeholder = stringResource(R.string.sv_proc_form_name_hint), max = ServerLimits.NAME,
                    error = e?.takeIf { it.field == ServersForms.FIELD_NAME }?.text,
                )
                SetField(
                    stringResource(R.string.sv_proc_form_steps), d.steps, { v -> vm.edit { it.copy(steps = v) } },
                    placeholder = stringResource(R.string.sv_proc_form_steps_hint), help = stringResource(R.string.sv_proc_form_steps_help),
                    singleLine = false, minLines = 6, mono = true, keyboard = KeyboardType.Ascii,
                    error = e?.takeIf { it.field == ServersForms.FIELD_STEPS }?.text,
                )
                PickField(
                    stringResource(R.string.sv_proc_form_account),
                    listOf("0" to stringResource(R.string.sv_proc_form_account_first)) + accounts.map { it.id.toString() to ServersWords.clean(it.user) },
                    d.account.toString(),
                    { v -> vm.edit { it.copy(account = v.toIntOrNull() ?: 0) } },
                )
                Text(
                    stringResource(R.string.sv_proc_form_account_help), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 28.dp),
                )
                SetField(
                    stringResource(R.string.sv_proc_form_why), d.why, { v -> vm.edit { it.copy(why = v) } },
                    singleLine = false, minLines = 2, max = ServerLimits.REASON,
                )
                LockNote(
                    stringResource(if (ready.machine.mine) R.string.sv_proc_form_foot_mine else R.string.sv_proc_form_foot_other),
                    icon = R.drawable.ic_m_shield,
                )
            }
        }
    }
}
