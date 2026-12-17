package fr.qwartz.mika.ui.servers

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.clauses
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.ByMachine
import fr.qwartz.mika.data.moi.servers.ServersSettings
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.SshKeyLine
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.SetDivider
import fr.qwartz.mika.ui.components.SetGroup
import fr.qwartz.mika.ui.components.SetHead
import fr.qwartz.mika.ui.components.SetItem
import fr.qwartz.mika.ui.components.SetRow
import fr.qwartz.mika.ui.components.SettingsPages
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.components.settingsPage
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.Tag
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.vault.LockNote
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** Ce que Paramètres › Serveurs suit du direct : ses machines (`serveurs`), ses réglages et son coffre (`reglages`). */
private val SETTINGS_TOPICS = setOf(Topics.SERVERS, Topics.SETTINGS)

/**
 * Paramètres › Serveurs et sa page Commandes sensibles : ce que `GET /api/moi/serveurs/reglages` dit pour toutes tes
 * machines. La liste de départ des commandes sensibles et la garde sont **en lecture** : l'opérateur les règle dans la
 * console (ADR 0334) ; une machine ajoute ou retire ses commandes dans sa fiche › Accès.
 */
class ServersSettingsViewModel(val deps: ServersDeps) : ViewModel() {
    var settings by mutableStateOf<Load<ServersSettings>>(Load.Loading)
        private set

    private var started = false
    private var job: Job? = null

    fun resume() {
        load(keep = started)
        started = true
    }

    suspend fun onLive(signal: LiveSignal) {
        if (!started) return
        if (signal.touches(Topics.SERVERS) || signal.touches(Topics.SETTINGS)) load(keep = true).join()
    }

    fun retry() {
        load(keep = false)
    }

    private fun load(keep: Boolean): Job {
        job?.cancel()
        if (!keep || settings !is Load.Ready) settings = Load.Loading
        val j = viewModelScope.launch {
            when (val got = deps.api.settings()) {
                is MoiApi.Result.Ok -> settings = Load.Ready(got.value)
                is MoiApi.Result.Failed -> if (!(keep && settings is Load.Ready)) settings = Load.Failed(got.error)
            }
        }
        job = j
        return j
    }
}

@Composable
internal fun rememberServersSettings(graph: AppGraph): ServersSettingsViewModel {
    val session = rememberSessionKey(graph)
    val vm: ServersSettingsViewModel = viewModel(key = "servers.settings|$session") { ServersSettingsViewModel(ServersDeps(graph)) }
    FollowLive(graph.live, SETTINGS_TOPICS, vm, onShown = { vm.resume() }) { vm.onLive(it) }
    return vm
}

/** Paramètres › Serveurs (la maquette validée `ecrans/serveurs-ailleurs.js`, `pageServeurs`). */
@Composable
fun ServersSettingsPage(graph: AppGraph) {
    val shell = LocalShell.current
    val vm = rememberServersSettings(graph)
    val copy = rememberCopy()
    val res = LocalResources.current
    var sheet by rememberSaveable { mutableStateOf("") }
    val s = vm.settings.valueOrNull
    SectionScaffold(
        topBar = {
            MikaTopBar(stringResource(R.string.nav_servers), BarNav.BACK, subtitle = stringResource(R.string.sv_set_sub), face = false) {
                BarAction(R.drawable.ic_m_server, stringResource(R.string.sv_set_machines), { shell.open(Route.Servers()) })
            }
        },
    ) { modifier ->
        LoadBox(vm.settings, onRetry = vm::retry, modifier = modifier) { st ->
            val now = rememberNow()
            Column(modifier.verticalScroll(rememberScrollState()).padding(bottom = 28.dp)) {
                ServersNote(stringResource(R.string.sv_set_lede), icon = null)
                if (!st.secure) LockNote(stringResource(R.string.sv_key_insecure_note), Modifier.padding(horizontal = 16.dp))
                CountHead(stringResource(R.string.sv_set_keys), st.sshKeys.size)
                SetGroup {
                    if (st.sshKeys.isEmpty()) SetRow(stringResource(R.string.sv_set_no_key))
                    st.sshKeys.forEachIndexed { i, k ->
                        if (i > 0) SetDivider()
                        KeyLine(k, now, onOpen = { shell.navigate(Route.VaultEntry(id = k.entry)) }) {
                            copy(k.publicKey.trim(), res.getString(R.string.sv_set_key_copied, ServersWords.clean(k.name)))
                        }
                    }
                }
                Row(Modifier.padding(horizontal = 20.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilledTonalButton(onClick = { sheet = SHEET_GENERATE }) {
                        MIcon(R.drawable.ic_m_key, null, size = 18.dp)
                        Spacer(Modifier.width(8.dp))
                        Text(stringResource(R.string.sv_key_generate))
                    }
                    TextButton(onClick = { sheet = SHEET_IMPORT }, enabled = st.secure) {
                        MIcon(R.drawable.ic_m_upload, null, size = 18.dp)
                        Spacer(Modifier.width(8.dp))
                        Text(stringResource(R.string.sv_set_import))
                    }
                }
                ServersNote(stringResource(R.string.sv_set_keys_note), icon = R.drawable.ic_m_lock)

                SetHead(stringResource(R.string.sv_set_sensitive))
                SetGroup {
                    val added = st.byMachine.sumOf { it.added.size }
                    SetItem(
                        R.drawable.ic_m_shield,
                        stringResource(R.string.sv_set_sensitive_row),
                        stringResource(R.string.sv_set_sensitive_line, st.sensitive.size, added),
                        onClick = { shell.navigate(settingsPage(SettingsPages.SERVERS_SENSITIVE)) },
                        boxed = false,
                    ) { MIcon(R.drawable.ic_m_chev_right, null, size = 20.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant) }
                }

                SetHead(stringResource(R.string.sv_set_keep))
                SetGroup {
                    KeepRow(stringResource(R.string.sv_set_keep_sessions), stringResource(R.string.sv_set_keep_sessions_help), ServersWords.keepDays(st.keep.sessionsDays))
                    SetDivider()
                    KeepRow(stringResource(R.string.sv_set_keep_screens), stringResource(R.string.sv_set_keep_screens_help), ServersWords.keepDays(st.keep.screensDays))
                    SetDivider()
                    SetRow(stringResource(R.string.sv_set_today), ServersWords.footprintWords(st.footprint))
                    st.local?.let { l ->
                        SetDivider()
                        KeepRow(stringResource(R.string.sv_set_local), stringResource(R.string.sv_set_local_help), ServersWords.clean(l.label))
                    }
                }
                ServersNote(stringResource(R.string.sv_set_keep_operator), icon = R.drawable.ic_m_lock)
                PinkBox(stringResource(R.string.sv_set_never), Modifier.padding(top = 6.dp), lead = { MIcon(R.drawable.ic_m_eye_off, null, size = 18.dp) }) {
                    Text(stringResource(R.string.sv_set_never_text), style = MaterialTheme.typography.bodySmall)
                }
                ServersNote(stringResource(R.string.sv_set_later), icon = null)
            }
        }
    }
    when (sheet) {
        SHEET_GENERATE -> GenerateKeySheet(graph, s?.secure, onDismiss = { sheet = "" })
        SHEET_IMPORT -> ImportKeySheet(graph, secure = s?.secure ?: true, onDismiss = { sheet = "" })
    }
}

@Composable
private fun CountHead(text: String, n: Int) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        SetHead(text)
        Text("$n", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 12.dp))
    }
}

/** Une clé SSH : son nom, son type, son empreinte, qui s'en sert ; l'ouvrir au coffre, copier sa clé publique. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun KeyLine(k: SshKeyLine, now: Long, onOpen: () -> Unit, onCopy: () -> Unit) {
    val type = ServersWords.sshTypeWords(k.publicKey.trim().substringBefore(' '))
    SetItem(
        icon = null,
        title = ServersWords.clean(k.name),
        onClick = onOpen,
        lead = { LeadIcon(R.drawable.ic_m_terminal, Tone.NEUTRAL) },
        below = {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 2.dp)) {
                if (type.isNotEmpty()) Tag(type, Tone.NEUTRAL)
                if (k.hasPassphrase) Tag(stringResource(R.string.sv_set_key_passphrase), Tone.NEUTRAL)
            }
            Text(k.fingerprint, fontFamily = FontFamily.Monospace, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                if (k.usedBy.isEmpty()) stringResource(R.string.sv_set_key_unused)
                else clauses(k.usedBy.map { "${ServersWords.clean(it.machine.name)} · ${ServersWords.clean(it.account.user)}" }),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (k.created > 0) Text(stringResource(R.string.sv_set_key_created, ServersWords.dayWords(k.created, now)), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        },
    ) {
        IconButton(onClick = onCopy) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.sv_set_key_copy)) }
    }
}

/** Une durée gardée, réglée par l'opérateur : en lecture. */
@Composable
private fun KeepRow(title: String, help: String, value: String) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            Text(help, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.width(10.dp))
        Tag(value, Tone.NEUTRAL)
    }
}

/** Paramètres › Serveurs › Commandes sensibles (la maquette validée, `pageSensibles`) : en lecture. */
@Composable
fun ServersSensitivePage(graph: AppGraph) {
    val shell = LocalShell.current
    val vm = rememberServersSettings(graph)
    SectionScaffold(
        topBar = { MikaTopBar(stringResource(R.string.sv_sens_title), BarNav.BACK, subtitle = stringResource(R.string.sv_sens_sub), face = false) },
    ) { modifier ->
        LoadBox(vm.settings, onRetry = vm::retry, modifier = modifier) { st ->
            Column(modifier.verticalScroll(rememberScrollState()).padding(bottom = 28.dp)) {
                PinkBox(stringResource(R.string.sv_set_sensitive_row), Modifier.padding(top = 6.dp), lead = { MIcon(R.drawable.ic_m_shield, null, size = 18.dp) }) {
                    Text(stringResource(R.string.sv_sens_lede), style = MaterialTheme.typography.bodySmall)
                }
                CountHead(stringResource(R.string.sv_sens_defaults), st.sensitive.size)
                SetGroup {
                    if (st.sensitive.isEmpty()) SetRow(stringResource(R.string.sv_sens_empty))
                    st.sensitive.forEachIndexed { i, r ->
                        if (i > 0) SetDivider()
                        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp)) {
                            Text(ServersWords.clean(r.label), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodyMedium)
                            if (r.why.isNotBlank()) Text(ServersWords.clean(r.why), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                ServersNote(stringResource(R.string.sv_sens_operator), icon = R.drawable.ic_m_lock)
                SetHead(stringResource(R.string.sv_sens_by_machine))
                SetGroup {
                    if (st.byMachine.isEmpty()) SetRow(stringResource(R.string.sv_sens_by_machine_none))
                    st.byMachine.forEachIndexed { i, b ->
                        if (i > 0) SetDivider()
                        ByMachineLine(b) { shell.navigate(Route.ServerMachine(b.machine.id, MachineTabs.ACCESS)) }
                    }
                }
                ServersNote(stringResource(R.string.sv_sens_foot), icon = null)
            }
        }
    }
}

@Composable
private fun ByMachineLine(b: ByMachine, onClick: () -> Unit) {
    SetItem(
        R.drawable.ic_m_server,
        ServersWords.clean(b.machine.name).ifBlank { ServersWords.clean(b.machine.key) },
        onClick = onClick,
        boxed = false,
        below = {
            for (a in b.added) {
                Text(
                    ServersWords.clean(a.pattern) + " · " + ServersWords.clean(a.why).ifBlank { stringResource(R.string.sv_sens_added) },
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            for (r in b.removed) {
                Text(
                    ServersWords.clean(r.label) + " · " + stringResource(R.string.sv_sens_removed_here),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
    ) { MIcon(R.drawable.ic_m_chev_right, null, size = 20.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant) }
}
