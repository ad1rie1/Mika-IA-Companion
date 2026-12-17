package fr.qwartz.mika.ui.vault

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.SendKey
import fr.qwartz.mika.data.moi.vault.CategoryShare
import fr.qwartz.mika.data.moi.vault.VaultAccess
import fr.qwartz.mika.data.moi.vault.VaultCategory
import fr.qwartz.mika.data.moi.vault.VaultForms
import fr.qwartz.mika.data.moi.vault.VaultGates
import fr.qwartz.mika.data.moi.vault.VaultLevels
import fr.qwartz.mika.data.moi.vault.VaultLimits
import fr.qwartz.mika.data.moi.vault.VaultPerson
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ConfirmDialog
import fr.qwartz.mika.ui.components.SetDivider
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.PersonAvatar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.rememberSessionKey
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/** Ce que la page d'une catégorie lit : la catégorie (aucune : une neuve) et les personnes à qui la partager. */
data class CategoryReady(val category: VaultCategory?, val people: List<VaultPerson>)

/**
 * Régler une catégorie, ou en créer une (`Route.VaultCategory`) : son nom, son icône, sa couleur, ce que Mika fait de
 * ses entrées par défaut, et le partage de toute la catégorie. Une catégorie déjà là se partage tout de suite ; une
 * neuve, à son enregistrement — un partage refusé alors se dit, et la page reste, sur la catégorie créée. Partager (un
 * niveau non vide) demande l'empreinte ([VaultGates]) ; retirer, non. La supprimer laisse ses entrées hors catégorie
 * (invisibles à Mika sans leur propre niveau) et retire ses partages.
 *
 * Porté par l'activité, comme le formulaire d'une entrée : la page quittée (pas une rotation) l'efface ([clear]), et une
 * « Nouvelle catégorie » repart d'une page vide — jamais du nom ni des partages de la précédente.
 */
class VaultCategoryViewModel(deps: VaultDeps) : ViewModel() {
    private val api = deps.api
    private val notices = Channel<VaultSaid>(Channel.BUFFERED)
    private val finished = Channel<Boolean>(Channel.CONFLATED)
    val said: Flow<VaultSaid> = notices.receiveAsFlow()
    /** Fini : `true` supprimée, `false` enregistrée. */
    val done: Flow<Boolean> = finished.receiveAsFlow()

    var ready by mutableStateOf<Load<CategoryReady>>(Load.Loading)
        private set
    var name by mutableStateOf("")
        private set
    var icon by mutableStateOf("folder")
        private set
    var color by mutableStateOf("indigo")
        private set
    var level by mutableStateOf(VaultLevels.KNOWS)
        private set
    /** Ses partages : ceux de la catégorie, ou ceux qu'une neuve prendra en naissant. */
    var shares by mutableStateOf<List<CategoryShare>>(emptyList())
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var busy by mutableStateOf(false)
        private set
    private var opened = -1
    private val createKey = SendKey()

    fun open(id: Int) {
        if (opened == id) return
        opened = id
        ready = Load.Loading
        viewModelScope.launch { read(id) }
    }

    fun retry() {
        val id = opened
        opened = -1
        open(id)
    }

    private suspend fun read(id: Int) {
        val s = when (val got = api.summary()) {
            is MoiApi.Result.Ok -> got.value
            is MoiApi.Result.Failed -> {
                ready = Load.Failed(got.error)
                return
            }
        }
        val c = s.categories.firstOrNull { it.id == id }
        val people = (api.people() as? MoiApi.Result.Ok)?.value?.items.orEmpty()
        name = c?.name.orEmpty()
        icon = c?.icon?.let(VaultWords::iconOf) ?: "folder"
        color = c?.color?.let(VaultWords::colorOf) ?: "indigo"
        level = c?.level ?: VaultLevels.KNOWS
        shares = c?.shares.orEmpty()
        ready = Load.Ready(CategoryReady(c, people))
    }

    fun onName(v: String) {
        name = v.take(VaultLimits.CATEGORY_NAME)
        error = null
    }

    fun onIcon(v: String) { icon = v }
    fun onColor(v: String) { color = v }
    fun onLevel(v: String) { level = v }

    /** Partager toute la catégorie à [person] (l'empreinte d'abord) ; [level] vide : retirer, sans elle. Déjà là : tout
     *  de suite ; neuve : en naissant. */
    fun share(person: String, name: String, level: String, gate: Gate) {
        if (busy) return
        if (!VaultGates.shareNeedsUnlock(level)) {
            shareNow(person, name, level)
            return
        }
        val at = opened
        viewModelScope.launch {
            if (passes(gate) && at == opened) shareNow(person, name, level)
        }
    }

    private suspend fun passes(gate: Gate): Boolean = when (val r = gate()) {
        UnlockResult.Ok -> true
        UnlockResult.Canceled -> false
        UnlockResult.NoLock -> {
            notices.trySend(VaultSaid.NoLock)
            false
        }
        is UnlockResult.Failed -> {
            notices.trySend(VaultSaid.UnlockFailed(r.message))
            false
        }
    }

    private fun shareNow(person: String, name: String, level: String) {
        val c = ready.valueOrNull?.category
        if (c == null) {
            shares = shares.filter { it.person != person } + if (level.isNotEmpty()) listOf(CategoryShare(0, person, name, level)) else emptyList()
            return
        }
        busy = true
        viewModelScope.launch {
            when (val got = api.shareCategory(c.id, person, level)) {
                is MoiApi.Result.Ok -> {
                    shares = shares.filter { it.person != person } + if (level.isNotEmpty()) listOf(CategoryShare(0, person, name, level)) else emptyList()
                    notices.trySend(VaultSaid.Text(got.value.message))
                }
                is MoiApi.Result.Failed -> notices.trySend(VaultSaid.of(got.error))
            }
            busy = false
        }
    }

    fun save() {
        if (busy) return
        val r = ready.valueOrNull ?: return
        if (name.isBlank()) {
            error = NAME_REQUIRED
            return
        }
        val c = r.category
        val body = VaultForms.category(name, icon, color, level, c)
        if (c != null && body.isEmpty()) {
            finished.trySend(false)
            return
        }
        busy = true
        viewModelScope.launch {
            if (c != null) {
                when (val got = api.editCategory(c.id, body)) {
                    is MoiApi.Result.Ok -> {
                        notices.trySend(VaultSaid.Text(got.value.message))
                        opened = -1
                        finished.trySend(false)
                    }
                    is MoiApi.Result.Failed -> {
                        got.error.fields["name"]?.let { error = it }
                        notices.trySend(VaultSaid.of(got.error))
                    }
                }
            } else {
                val got = api.createCategory(body, createKey.of(body))
                createKey.settled(got is MoiApi.Result.Failed && got.error.network)
                when (got) {
                    is MoiApi.Result.Ok -> {
                        val made = got.value.category
                        // une catégorie neuve est partagée à son enregistrement ; un refus se dit, chacun lu
                        val kept = ArrayList<CategoryShare>()
                        var refused: MoiError? = null
                        if (made != null) {
                            for (s in shares) {
                                when (val shared = api.shareCategory(made.id, s.person, s.level)) {
                                    is MoiApi.Result.Ok -> kept += s
                                    is MoiApi.Result.Failed -> if (refused == null) refused = shared.error
                                }
                            }
                        }
                        notices.trySend(VaultSaid.Text(got.value.message))
                        val failed = refused
                        if (failed != null && made != null) {
                            // la catégorie est née : la page devient la sienne (enregistrer de nouveau n'en crée pas une
                            // autre), avec les partages qui ont pris ; le refus se dit, on reste
                            ready = Load.Ready(r.copy(category = made.copy(shares = kept)))
                            shares = kept
                            notices.trySend(VaultSaid.of(failed))
                        } else {
                            opened = -1
                            finished.trySend(false)
                        }
                    }
                    is MoiApi.Result.Failed -> {
                        got.error.fields["name"]?.let { error = it }
                        notices.trySend(VaultSaid.of(got.error))
                    }
                }
            }
            busy = false
        }
    }

    /** La page quittée (pas une rotation) : son nom, ses réglages, ses partages s'oublient ; la suivante relit. */
    fun clear() {
        opened = -1
        ready = Load.Loading
        name = ""
        icon = "folder"
        color = "indigo"
        level = VaultLevels.KNOWS
        shares = emptyList()
        error = null
    }

    fun delete() {
        val c = ready.valueOrNull?.category ?: return
        busy = true
        viewModelScope.launch {
            when (val got = api.deleteCategory(c.id)) {
                is MoiApi.Result.Ok -> {
                    notices.trySend(VaultSaid.Text(got.value.message))
                    finished.trySend(true)
                }
                is MoiApi.Result.Failed -> notices.trySend(VaultSaid.of(got.error))
            }
            busy = false
        }
    }

    companion object {
        val NAME_REQUIRED = either("Un nom, pour la retrouver.", "A name, to find it again.")
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun VaultCategoryScreen(graph: AppGraph, route: Route.VaultCategory) {
    SecureWindow()
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: VaultCategoryViewModel = viewModel(key = "vault.category|$session|${route.id}") { VaultCategoryViewModel(VaultDeps(graph)) }
    LaunchedEffect(vm, route.id) { vm.open(route.id) }
    val words = rememberVaultWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) {
        vm.done.collect { deleted ->
            // supprimée : la vue de la catégorie n'a plus lieu d'être, on revient à Tout
            if (deleted) shell.open(Route.Vault()) else shell.back()
        }
    }
    val activity = LocalContext.current.findActivity()
    val res = LocalResources.current
    // la page quittée (pas une rotation) : ses réglages et ses partages s'oublient
    DisposableEffect(vm) { onDispose { if (activity?.isChangingConfigurations != true) vm.clear() } }
    val unlock = rememberUnlock()
    val giveTitle = stringResource(R.string.vault_unlock_give_title)
    var sheet by remember { mutableStateOf("") }
    val r = vm.ready.valueOrNull
    val c = r?.category
    val gate: Gate = { unlock.ask(giveTitle, res.getString(R.string.vault_unlock_category, vm.name.ifBlank { c?.name.orEmpty() })) }
    SectionScaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { BarAction(R.drawable.ic_m_x, stringResource(R.string.vault_form_close), shell.back) },
                title = {
                    Text(
                        if (c != null) stringResource(R.string.vault_category_title, c.name) else stringResource(R.string.vault_category_new),
                        style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                },
                actions = { Button(onClick = vm::save, enabled = !vm.busy && r != null, modifier = Modifier.padding(end = 8.dp)) { Text(stringResource(R.string.vault_save)) } },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { modifier ->
        LoadBox(vm.ready, onRetry = vm::retry, modifier = modifier) { ready ->
            Column(modifier.imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(top = 6.dp, bottom = 32.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                OutlinedTextField(
                    value = vm.name,
                    onValueChange = vm::onName,
                    label = { Text(stringResource(R.string.vault_form_name)) },
                    placeholder = { Text(stringResource(R.string.vault_category_name_hint)) },
                    singleLine = true,
                    isError = vm.error != null,
                    supportingText = vm.error?.let { e -> { Text(e) } },
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(stringResource(R.string.vault_category_icon), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (i in VaultWords.CATEGORY_ICONS) {
                        val on = vm.icon == i
                        Box(
                            Modifier.size(44.dp).clip(RoundedCornerShape(12.dp))
                                .background(if (on) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow)
                                .border(if (on) 2.dp else 1.dp, if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant, RoundedCornerShape(12.dp))
                                .clickable { vm.onIcon(i) }
                                .semantics { contentDescription = i },
                            contentAlignment = Alignment.Center,
                        ) { MIcon(categoryIcon(i), null, size = 20.dp, tint = if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant) }
                    }
                }
                Text(stringResource(R.string.vault_category_color), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (k in VaultWords.COLORS) {
                        val on = vm.color == k
                        val col = vaultColor(k)
                        Box(
                            Modifier.size(40.dp).clip(CircleShape)
                                .border(if (on) 3.dp else 0.dp, if (on) col else androidx.compose.ui.graphics.Color.Transparent, CircleShape)
                                .padding(if (on) 5.dp else 2.dp).clip(CircleShape).background(col)
                                .clickable { vm.onColor(k) }
                                .semantics { contentDescription = k },
                        )
                    }
                }
                MikaBox(stringResource(R.string.vault_category_mika)) {
                    LevelTiles(vm.level, onPick = vm::onLevel)
                    Text(VaultWords.level(vm.level).says, style = MaterialTheme.typography.bodyMedium)
                    Text(stringResource(R.string.vault_category_own_level), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Text(stringResource(R.string.vault_category_share), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary)
                FlatGroup {
                    vm.shares.forEachIndexed { i, s ->
                        if (i > 0) SetDivider()
                        Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 6.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                            PersonAvatar(s.name, s.person, 32.dp)
                            Spacer(Modifier.width(14.dp))
                            Text(s.name, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
                            CategoryShareMenu(s.level, enabled = !vm.busy) { vm.share(s.person, s.name, it, gate) }
                        }
                    }
                    if (vm.shares.isNotEmpty()) SetDivider()
                    val free = ready.people.filter { p -> vm.shares.none { it.person == p.person } }
                    Row(
                        Modifier.fillMaxWidth().clickable(enabled = free.isNotEmpty()) { sheet = "partager" }.padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        MIcon(R.drawable.ic_m_user_plus, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.width(16.dp))
                        Column {
                            Text(stringResource(R.string.vault_category_share_add), style = MaterialTheme.typography.bodyLarge)
                            Text(
                                if (ready.people.isEmpty()) stringResource(R.string.vault_share_nobody) else stringResource(R.string.vault_share_only_accounts),
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
                Text(stringResource(R.string.vault_category_share_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (c != null) {
                    OutlinedButton(onClick = { sheet = "supprimer" }, enabled = !vm.busy, border = BorderStroke(1.dp, MaterialTheme.colorScheme.error), modifier = Modifier.fillMaxWidth().padding(top = 12.dp)) {
                        MIcon(R.drawable.ic_m_trash, null, size = 18.dp, tint = MaterialTheme.colorScheme.error)
                        Spacer(Modifier.width(8.dp))
                        Text(stringResource(R.string.vault_category_delete), color = MaterialTheme.colorScheme.error)
                    }
                }
            }
        }
    }
    val ready = r ?: return
    when (sheet) {
        "partager" -> PersonLevelSheet(ready.people.filter { p -> vm.shares.none { it.person == p.person } }, onDismiss = { sheet = "" }) { p, l ->
            vm.share(p.person, p.name, l, gate)
            sheet = ""
        }
        "supprimer" -> if (c != null) ConfirmDialog(
            title = stringResource(R.string.vault_category_delete_title, c.name),
            text = stringResource(R.string.vault_category_delete_text),
            confirm = stringResource(R.string.vault_delete),
            danger = true,
            onConfirm = {
                sheet = ""
                vm.delete()
            },
            onDismiss = { sheet = "" },
        )
    }
}

@Composable
private fun CategoryShareMenu(level: String, enabled: Boolean, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        TextButton(onClick = { open = true }, enabled = enabled) {
            Text(VaultWords.shareLevelLabel(level))
            MIcon(R.drawable.ic_m_chev_down, null, size = 16.dp)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            DropdownMenuItem(text = { Text(stringResource(R.string.vault_share_use)) }, onClick = { open = false; onPick(VaultAccess.USE) })
            DropdownMenuItem(text = { Text(stringResource(R.string.vault_share_edit)) }, onClick = { open = false; onPick(VaultAccess.EDIT) })
            HorizontalDivider()
            DropdownMenuItem(text = { Text(stringResource(R.string.vault_remove), color = MaterialTheme.colorScheme.error) }, onClick = { open = false; onPick("") })
        }
    }
}

/** Partager toute une catégorie : avec qui, et comment (Utiliser, Modifier) — pas de carte pour une catégorie. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PersonLevelSheet(people: List<VaultPerson>, onDismiss: () -> Unit, onShare: (VaultPerson, String) -> Unit) {
    var who by remember { mutableStateOf(people.firstOrNull()) }
    var level by remember { mutableStateOf(VaultAccess.USE) }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.vault_category_share_add), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp))
            fr.qwartz.mika.ui.shell.ListHead(stringResource(R.string.vault_share_with))
            for (p in people) RadioLine(who?.person == p.person, { who = p }, lead = { PersonAvatar(p.name, p.person) }, title = p.name, sub = stringResource(R.string.vault_share_has_account))
            fr.qwartz.mika.ui.shell.ListHead(stringResource(R.string.vault_share_how))
            RadioLine(level == VaultAccess.USE, { level = VaultAccess.USE }, lead = { MIcon(R.drawable.ic_m_users, null) }, title = stringResource(R.string.vault_share_use), sub = stringResource(R.string.vault_share_use_sub))
            RadioLine(level == VaultAccess.EDIT, { level = VaultAccess.EDIT }, lead = { MIcon(R.drawable.ic_m_pen, null) }, title = stringResource(R.string.vault_share_edit), sub = stringResource(R.string.vault_share_edit_sub))
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.End) {
                TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) }
                Spacer(Modifier.width(8.dp))
                Button(onClick = { who?.let { onShare(it, level) } }, enabled = who != null) { Text(stringResource(R.string.vault_share_go)) }
            }
        }
    }
}
