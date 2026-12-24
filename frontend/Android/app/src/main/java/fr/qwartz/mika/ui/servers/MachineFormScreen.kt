package fr.qwartz.mika.ui.servers

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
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
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.servers.AccountDraft
import fr.qwartz.mika.data.moi.servers.ServerLimits
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.PickField
import fr.qwartz.mika.ui.components.SetDivider
import fr.qwartz.mika.ui.components.SetField
import fr.qwartz.mika.ui.components.SetGroup
import fr.qwartz.mika.ui.components.SetItem
import fr.qwartz.mika.ui.components.SetSwitch
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.said
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.vault.EntryAvatar
import fr.qwartz.mika.ui.vault.LockNote
import fr.qwartz.mika.ui.vault.findActivity

/*
 * Déclarer ou modifier une machine (`Route.ServerForm`), la page « Déclarer une machine » de la maquette validée
 * (`ecrans/serveurs.js::vueForm`) : la fenêtre du web en plein écran, comme le formulaire du Coffre — ✕ ferme sans rien
 * garder, le bouton en haut à droite enregistre.
 */

private const val SHEET_ENTRY = "entree"

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MachineFormScreen(graph: AppGraph, route: Route.ServerForm) {
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: MachineFormViewModel = viewModel(key = "servers.form|$session|${route.id}") { MachineFormViewModel(ServersDeps(graph)) }
    LaunchedEffect(vm, route.id) { vm.open(route.id) }
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) {
        vm.done.collect { id ->
            // une machine déclarée : sa fiche remplace le formulaire ; une modification revient à sa fiche
            if (route.id == 0 && id > 0) shell.replace(Route.ServerMachine(id)) else shell.back()
        }
    }
    val activity = LocalContext.current.findActivity()
    DisposableEffect(vm) { onDispose { if (activity?.isChangingConfigurations != true) vm.clear() } }
    val me by graph.me.me.collectAsStateWithLifecycle()
    var sheet by rememberSaveable { mutableStateOf("") }
    var sheetRow by rememberSaveable { mutableIntStateOf(-1) }
    val r = vm.ready.valueOrNull
    val m = r?.machine
    SectionScaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { BarAction(R.drawable.ic_m_x, stringResource(R.string.sv_form_close), shell.back) },
                title = {
                    Text(
                        if (m != null) stringResource(R.string.sv_form_edit, ServersWords.clean(m.name)) else stringResource(R.string.sv_form_new),
                        style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                },
                actions = {
                    Button(onClick = vm::save, enabled = !vm.saving && r != null, modifier = Modifier.padding(end = 8.dp)) {
                        Text(stringResource(if (route.id > 0) R.string.sv_form_save else R.string.sv_form_declare))
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { modifier ->
        LoadBox(vm.ready, onRetry = vm::retry, modifier = modifier) { ready ->
            FormBody(
                vm, ready, operator = me?.operator == true,
                onEntry = { row ->
                    sheetRow = row
                    sheet = SHEET_ENTRY
                    vm.loadEntries()
                },
                onGenerate = { sheet = SHEET_GENERATE },
                modifier = modifier,
            )
        }
    }
    val ready = r ?: return
    when (sheet) {
        SHEET_ENTRY -> EntrySheet(vm, vm.draft.accounts.firstOrNull { it.row == sheetRow }, onPick = { e ->
            vm.pickEntry(sheetRow, e)
            sheet = ""
        }, onGenerate = { sheet = SHEET_GENERATE }, onDismiss = { sheet = "" })
        SHEET_GENERATE -> GenerateKeySheet(
            graph, ready.secure,
            needsLogin = true,
            onMade = vm::useMade,
            onDismiss = { sheet = "" },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FormBody(vm: MachineFormViewModel, ready: MachineFormReady, operator: Boolean, onEntry: (Int) -> Unit, onGenerate: () -> Unit, modifier: Modifier) {
    val d = vm.draft
    val m = ready.machine
    val p = vm.problem
    val fixed = m != null && !m.can.address
    fun err(field: String): String? = p?.takeIf { it.field == field }?.text
    Column(modifier.imePadding().verticalScroll(rememberScrollState()).padding(top = 6.dp, bottom = 32.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        SetField(
            stringResource(R.string.sv_form_name), d.name, { v -> vm.edit { it.copy(name = v) } },
            placeholder = stringResource(R.string.sv_form_name_hint), error = err(ServersForms.FIELD_NAME), max = ServerLimits.NAME,
        )
        SetField(
            stringResource(R.string.sv_form_key), d.key, { v -> vm.edit { it.copy(key = v.replace(" ", "")) } },
            placeholder = stringResource(R.string.sv_form_key_hint), help = stringResource(R.string.sv_form_key_help), mono = true,
            keyboard = KeyboardType.Ascii, max = ServerLimits.KEY,
        )
        Row(verticalAlignment = Alignment.Top) {
            SetField(
                stringResource(R.string.sv_form_host), d.host, { v -> vm.edit { it.copy(host = v.trim()) } },
                modifier = Modifier.weight(1f), placeholder = stringResource(R.string.sv_form_host_hint), error = err(ServersForms.FIELD_HOST),
                mono = true, keyboard = KeyboardType.Uri, max = ServerLimits.HOST, enabled = !fixed,
            )
            SetField(
                stringResource(R.string.sv_form_port), d.port, { v -> vm.edit { it.copy(port = v.filter(Char::isDigit)) } },
                modifier = Modifier.width(118.dp), error = err(ServersForms.FIELD_PORT), mono = true, number = true, max = 5, enabled = !fixed,
            )
        }
        if (fixed) LockNote(stringResource(R.string.sv_form_fixed, ServersWords.whoName(m.owner, full = true)), icon = R.drawable.ic_m_lock)
        val local = ServersForms.localNote(d.host, operator, ready.localMode)
        if (local.isNotEmpty() && !fixed) ServersNote(local)
        PurposeField(d.purpose) { v -> vm.edit { it.copy(purpose = v) } }
        TagsField(d.tags, onAdd = vm::addTags, onDrop = vm::dropTag)

        HeadWithCount(stringResource(R.string.sv_form_accounts)) {
            if (m == null || m.can.accounts) {
                TextButton(onClick = vm::addAccount) {
                    MIcon(R.drawable.ic_m_plus, null, size = 18.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.sv_form_add_account))
                }
            }
        }
        val accountsOpen = m == null || m.can.accounts
        if (d.accounts.isEmpty()) ServersNote(stringResource(R.string.sv_form_no_account), icon = null)
        for (a in d.accounts) {
            AccountRow(
                a,
                enabled = accountsOpen,
                // « réservé aux personnes » : au propriétaire seul, un compte neuf compris (une machine neuve est à toi)
                canPeopleOnly = m == null || m.can.peopleOnly,
                ownerName = m?.let { ServersWords.whoName(it.owner, full = true) }.orEmpty(),
                onEntry = { onEntry(a.row) },
                onPeopleOnly = { v -> vm.editAccount(a.row) { it.copy(peopleOnly = v) } },
                onDrop = { vm.dropAccount(a.row) },
            )
        }
        err(ServersForms.FIELD_ACCOUNTS)?.let {
            Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = 24.dp))
        }
        if (accountsOpen) {
            FilledTonalButton(onClick = onGenerate, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
                MIcon(R.drawable.ic_m_key, null, size = 18.dp)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_key_generate))
            }
        }

        HeadWithCount(stringResource(R.string.sv_form_routes))
        SetGroup {
            RouteRow(stringResource(R.string.sv_route_server), "", d.server, enabled = !fixed) { v -> vm.edit { it.copy(server = v) } }
            if (ready.jumps.isNotEmpty() || d.jump) {
                SetDivider()
                val via = ready.jumps.firstOrNull { it.id == d.jumpTo }
                RouteRow(
                    stringResource(R.string.sv_form_route_jump),
                    if (d.jump && via != null) stringResource(R.string.sv_route_jump_by, ServersWords.clean(via.name)) else ready.jumps.joinToString(", ") { ServersWords.clean(it.name) },
                    d.jump, enabled = !fixed,
                ) { v -> vm.edit { it.copy(jump = v, jumpTo = if (v && it.jumpTo <= 0) ready.jumps.firstOrNull()?.id ?: 0 else it.jumpTo) } }
                if (d.jump && ready.jumps.size > 1) {
                    PickField(
                        stringResource(R.string.sv_route_jump_pick), ready.jumps.map { it.id.toString() to ServersWords.clean(it.name) }, d.jumpTo.toString(),
                        { v -> vm.edit { it.copy(jumpTo = v.toIntOrNull() ?: 0) } }, enabled = !fixed,
                    )
                }
            }
            if (ready.relays.isNotEmpty()) {
                SetDivider()
                RelayRows(ready.relays, d.relayTo, d.relay, enabled = !fixed) { relay, on -> vm.edit { it.copy(relay = on, relayTo = relay) } }
            }
        }
        err(ServersForms.FIELD_ROUTES)?.let {
            Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = 24.dp))
        }

        if (m == null || m.can.level) {
            PinkBox(stringResource(R.string.sv_mika_can)) {
                ServerLevelTiles(d.level, onPick = { l -> vm.edit { it.copy(level = l) } })
            }
        }
        LockNote(stringResource(if (m != null) R.string.sv_form_foot_edit else R.string.sv_form_foot_new))
    }
}

/** « À quoi elle sert » : en rose, c'est ce que Mika en lit. */
@Composable
private fun PurposeField(value: String, onValue: (String) -> Unit) {
    val pink = mika
    OutlinedTextField(
        value = value,
        onValueChange = { onValue(it.take(ServerLimits.PURPOSE)) },
        label = { Text(stringResource(R.string.sv_form_purpose), color = pink.accent) },
        placeholder = { Text(stringResource(R.string.sv_form_purpose_hint)) },
        minLines = 3,
        supportingText = { Text(stringResource(R.string.sv_form_purpose_help, ServerLimits.PURPOSE)) },
        colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = pink.fill, unfocusedBorderColor = pink.line, cursorColor = pink.accent),
        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 4.dp),
    )
}

/** Les étiquettes : des puces (✕ en retire une), et un champ qui en ajoute (virgule ou Entrée). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TagsField(tags: List<String>, onAdd: (String) -> Unit, onDrop: (String) -> Unit) {
    var typed by rememberSaveable { mutableStateOf("") }
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp)) {
        Text(stringResource(R.string.sv_form_tags), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (tags.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 4.dp)) {
                for (t in tags) {
                    InputChip(
                        selected = true,
                        onClick = { onDrop(t) },
                        label = { Text(ServersWords.clean(t)) },
                        trailingIcon = { MIcon(R.drawable.ic_m_x, stringResource(R.string.sv_form_tag_drop, ServersWords.clean(t)), size = 14.dp) },
                    )
                }
            }
        }
        if (tags.size < ServersForms.MAX_TAGS) {
            OutlinedTextField(
                value = typed,
                onValueChange = { v ->
                    if (v.contains(',')) {
                        onAdd(v)
                        typed = ""
                    } else {
                        typed = v.take(ServersForms.TAG_MAX)
                    }
                },
                placeholder = { Text(stringResource(R.string.sv_form_tags_hint)) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done, autoCorrectEnabled = false),
                keyboardActions = KeyboardActions(onDone = {
                    onAdd(typed)
                    typed = ""
                }),
                trailingIcon = {
                    IconButton(onClick = {
                        onAdd(typed)
                        typed = ""
                    }, enabled = typed.isNotBlank()) { MIcon(R.drawable.ic_m_plus, stringResource(R.string.sv_form_tag_add)) }
                },
                modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
            )
        }
    }
}

/** Un compte : son entrée du coffre (choisie dans une feuille), qui en dit l'identifiant (ADR 0342), « réservé aux
 *  personnes », ✕. */
@Composable
private fun AccountRow(
    a: AccountDraft,
    enabled: Boolean,
    canPeopleOnly: Boolean,
    ownerName: String,
    onEntry: () -> Unit,
    onPeopleOnly: (Boolean) -> Unit,
    onDrop: () -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
    ) {
        Column(Modifier.padding(vertical = 6.dp)) {
            Surface(
                onClick = onEntry,
                enabled = enabled,
                shape = RoundedCornerShape(6.dp),
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 4.dp),
            ) {
                Row(Modifier.padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    MIcon(if (a.entryKind == VaultKinds.SSH) R.drawable.ic_m_terminal else R.drawable.ic_m_lock, null, size = 18.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(stringResource(R.string.sv_form_secret), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(
                            if (a.entry > 0) ServersWords.clean(a.entryName.ifBlank { "#${a.entry}" }) else stringResource(R.string.sv_form_secret_pick),
                            style = MaterialTheme.typography.bodyLarge, fontWeight = if (a.entry > 0) FontWeight.Medium else null, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        )
                        if (a.entry > 0) {
                            val ok = ServersForms.hasLogin(a.user)
                            Text(
                                if (ok) ServersWords.clean(a.user.trim()) else stringResource(R.string.sv_form_no_login),
                                fontFamily = if (ok) FontFamily.Monospace else null, style = MaterialTheme.typography.bodySmall,
                                color = if (ok) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.error,
                                maxLines = 1, overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                    MIcon(R.drawable.ic_m_chev_down, null, size = 18.dp)
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    SetSwitch(
                        stringResource(R.string.sv_form_people_only),
                        if (canPeopleOnly) stringResource(R.string.sv_form_people_only_help) else stringResource(R.string.sv_form_people_only_owner, ownerName),
                        a.peopleOnly, onPeopleOnly, enabled = enabled && canPeopleOnly,
                    )
                }
                if (enabled) {
                    IconButton(onClick = onDrop, modifier = Modifier.padding(end = 4.dp)) { MIcon(R.drawable.ic_m_x, stringResource(R.string.sv_form_drop_account)) }
                }
            }
        }
    }
}

/** « Une entrée de ton coffre » (`sv-f-secret`) : la catégorie « Serveurs » d'abord ; le secret reste au coffre. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun EntrySheet(vm: MachineFormViewModel, account: AccountDraft?, onPick: (VaultEntry) -> Unit, onGenerate: () -> Unit, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.sv_entry_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp))
            Text(
                stringResource(R.string.sv_entry_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 24.dp, vertical = 6.dp),
            )
            when (val e = vm.entries) {
                null, Load.Loading -> Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                is Load.Failed -> Row(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(e.error.said, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error, modifier = Modifier.weight(1f))
                    TextButton(onClick = { vm.loadEntries(force = true) }) { Text(stringResource(R.string.retry)) }
                }
                is Load.Ready -> {
                    if (e.value.isEmpty()) ServersNote(stringResource(R.string.sv_entry_none), icon = null)
                    for (x in e.value) {
                        val on = account?.entry == x.id
                        val ok = ServersForms.hasLogin(x.login)  // sans identifiant, elle ne fait pas de compte (ADR 0342)
                        SetItem(
                            icon = null,
                            title = ServersWords.clean(x.name),
                            subtitle = listOfNotNull(
                                if (ok) ServersWords.clean(x.login.trim()) else stringResource(R.string.sv_form_no_login),
                                ServersForms.entryKindWords(x.kind),
                                if (!x.mine) stringResource(R.string.sv_entry_of, ServersWords.firstName(x.ownerName)) else null,
                            ).joinToString(" · "),
                            onClick = if (ok) ({ onPick(x) }) else null,
                            lead = { EntryAvatar(x, 36.dp) },
                            trailing = { if (on) MIcon(R.drawable.ic_m_check, stringResource(R.string.sv_chosen), tint = MaterialTheme.colorScheme.primary) },
                        )
                    }
                }
            }
            FilledTonalButton(onClick = onGenerate, modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp)) {
                MIcon(R.drawable.ic_m_key, null, size = 18.dp)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_key_generate))
            }
        }
    }
}
