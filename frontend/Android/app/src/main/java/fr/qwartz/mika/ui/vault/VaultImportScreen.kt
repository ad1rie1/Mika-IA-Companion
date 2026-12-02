package fr.qwartz.mika.ui.vault

import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.SendKey
import fr.qwartz.mika.data.moi.vault.ImportFile
import fr.qwartz.mika.data.moi.vault.ImportGroup
import fr.qwartz.mika.data.moi.vault.ImportPreview
import fr.qwartz.mika.data.moi.vault.VaultForms
import fr.qwartz.mika.data.moi.vault.VaultLevels
import fr.qwartz.mika.data.moi.vault.VaultLimits
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultTransport
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.ui.components.SetDivider
import fr.qwartz.mika.ui.components.SetGroup
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.ListHead
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.states
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** D'où viennent les mots de passe : quatre familles (la maquette), et le mot de passe qu'un fichier KeePass demande.
 *  Le serveur reconnaît le fichier à son contenu : ce choix ne fait que guider. */
enum class ImportSource(val keepass: Boolean) { KEEPASS(true), BITWARDEN(false), BROWSER(false), OTHER(false) }

/**
 * Importer un export d'un autre gestionnaire, en deux pages (la maquette) : le fichier (choisi par le sélecteur de
 * fichiers d'Android) et le mot de passe d'un `.kdbx`, puis l'aperçu — ses groupes et la catégorie que chacun prendra,
 * les doublons, ce que Mika fait de ce qui arrive (Invisible par défaut). Deux envois du même fichier : le serveur ne
 * garde rien entre les deux. Le fichier et son mot de passe ne vivent qu'ici, en mémoire, et s'effacent en partant. En
 * `http` hors de la maison, rien ne part : tout l'export passerait en clair ([VaultDeps.insecure]).
 */
class VaultImportViewModel(private val deps: VaultDeps) : ViewModel() {
    private val api = deps.api
    private val notices = Channel<VaultSaid>(Channel.BUFFERED)
    private val finished = Channel<Unit>(Channel.CONFLATED)
    val said: Flow<VaultSaid> = notices.receiveAsFlow()
    val done: Flow<Unit> = finished.receiveAsFlow()

    var summary by mutableStateOf<Load<VaultSummary>>(Load.Loading)
        private set
    var source by mutableStateOf(ImportSource.KEEPASS)
        private set
    var file by mutableStateOf<ImportFile?>(null)
        private set
    var password by mutableStateOf("")
        private set
    var preview by mutableStateOf<ImportPreview?>(null)
        private set
    var choices by mutableStateOf<Map<String, String>>(emptyMap())
        private set
    var duplicates by mutableStateOf(VaultForms.DUPLICATES_SHOW)
        private set
    var level by mutableStateOf(VaultLevels.INVISIBLE)
        private set
    var busy by mutableStateOf(false)
        private set
    var error by mutableStateOf("")
        private set
    private val applyKey = SendKey()
    private var started = false

    /** Le serveur est en `http` hors de la maison : la page le dit, rien ne part. */
    val insecure: Boolean get() = deps.insecure(summary.valueOrNull)

    fun start() {
        if (started) return
        started = true
        viewModelScope.launch {
            summary = Load.of(api.summary())
        }
    }

    /** « Réessayer » : le résumé se relit (hors ligne à l'ouverture). */
    fun retry() {
        summary = Load.Loading
        started = true
        viewModelScope.launch {
            summary = Load.of(api.summary())
        }
    }

    /** En `http` hors de la maison : rien ne part, et la page dit pourquoi. */
    private fun refusedHere(): Boolean {
        if (!insecure) return false
        notices.trySend(VaultSaid.Insecure)
        return true
    }

    fun choose(s: ImportSource) { source = s }
    fun onPassword(v: String) { password = v.take(VaultLimits.IMPORT_PASSWORD); error = "" }

    fun picked(f: ImportFile?) {
        file = f
        error = ""
        preview = null
        if (f != null && f.name.endsWith(".kdbx", ignoreCase = true)) source = ImportSource.KEEPASS
    }

    fun fail(text: String) { error = text }

    /** Lire le fichier sur le serveur : l'aperçu. */
    fun read() {
        val f = file ?: return
        if (busy || refusedHere()) return
        busy = true
        error = ""
        viewModelScope.launch {
            when (val got = api.importPreview(f, password)) {
                is MoiApi.Result.Ok -> {
                    preview = got.value
                    choices = got.value.groups.associate { it.name to VaultForms.defaultChoice(it) }
                    duplicates = VaultForms.DUPLICATES_SHOW
                }
                is MoiApi.Result.Failed -> if (VaultTransport.refusedBy(got.error)) notices.trySend(VaultSaid.Insecure) else error = got.error.message
            }
            busy = false
        }
    }

    fun back() { preview = null }
    fun setChoice(group: String, choice: String) { choices = choices + (group to choice) }
    fun chooseDuplicates(d: String) { duplicates = d }
    fun chooseLevel(l: String) { level = l }

    val count: Int get() = preview?.let { VaultForms.importCount(it, choices, duplicates) } ?: 0

    /** Importer, d'après le plan : le même fichier, renvoyé. */
    fun apply() {
        val f = file ?: return
        val p = preview ?: return
        if (busy || refusedHere()) return
        val plan = VaultForms.importPlan(p, choices, duplicates, level)
        busy = true
        viewModelScope.launch {
            val got = api.importApply(f, password, plan, applyKey.of(plan))
            applyKey.settled(got is MoiApi.Result.Failed && got.error.network)
            when (got) {
                is MoiApi.Result.Ok -> {
                    notices.trySend(VaultSaid.Text(got.value.message))
                    clear()
                    finished.trySend(Unit)
                }
                is MoiApi.Result.Failed -> notices.trySend(VaultSaid.of(got.error))
            }
            busy = false
        }
    }

    /** Partir : le fichier, son mot de passe et l'aperçu s'effacent de la mémoire. */
    fun clear() {
        file = null
        password = ""
        preview = null
        choices = emptyMap()
        started = false
    }

    override fun onCleared() = clear()
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VaultImportScreen(graph: AppGraph) {
    SecureWindow()
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: VaultImportViewModel = viewModel(key = "vault.import|$session") { VaultImportViewModel(VaultDeps(graph)) }
    LaunchedEffect(vm) { vm.start() }
    val words = rememberVaultWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) { vm.done.collect { shell.back() } }
    val context = LocalContext.current
    val activity = context.findActivity()
    DisposableEffect(vm) { onDispose { if (activity?.isChangingConfigurations != true) vm.clear() } }
    val scope = rememberCoroutineScope()
    val tooBig = stringResource(R.string.vault_import_too_big)
    val unreadable = stringResource(R.string.vault_import_unreadable)
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            when (val got = withContext(Dispatchers.IO) { readImport(context, uri) }) {
                null -> vm.fail(unreadable)
                TOO_BIG -> vm.fail(tooBig)
                else -> vm.picked(got)
            }
        }
    }
    // le groupe dont la feuille est ouverte ; `null` : aucune (un groupe à la racine a un nom vide)
    var sheet by remember { mutableStateOf<String?>(null) }
    val p = vm.preview
    SectionScaffold(
        topBar = {
            TopAppBar(
                navigationIcon = {
                    if (p != null) BarAction(R.drawable.ic_m_back, stringResource(R.string.vault_import_back), vm::back)
                    else BarAction(R.drawable.ic_m_x, stringResource(R.string.vault_form_close), shell.back)
                },
                title = {
                    Column {
                        Text(stringResource(if (p != null) R.string.vault_import_preview else R.string.vault_menu_import), style = MaterialTheme.typography.titleMedium)
                        Text(
                            if (p != null) vm.file?.name.orEmpty() else stringResource(R.string.vault_import_step1),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        )
                    }
                },
                actions = {
                    if (p != null) {
                        Button(onClick = vm::apply, enabled = !vm.busy && vm.count > 0, modifier = Modifier.padding(end = 8.dp)) { Text(stringResource(R.string.vault_import_go, vm.count)) }
                    } else {
                        Button(onClick = vm::read, enabled = !vm.busy && vm.file != null, modifier = Modifier.padding(end = 8.dp)) { Text(stringResource(R.string.vault_import_read)) }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { modifier ->
        LoadBox(vm.summary, onRetry = vm::retry, modifier = modifier) { s ->
            Column(modifier) {
                InsecureNote(vm.insecure)
                if (p == null) StepOne(vm, s, Modifier, onPick = { pick.launch(arrayOf("*/*")) }) else StepTwo(vm, p, s, Modifier, onGroup = { sheet = it })
            }
        }
    }
    val s = vm.summary.valueOrNull
    val group = p?.groups?.firstOrNull { it.name == sheet }
    if (group != null && s != null) {
        GroupSheet(group, s, vm.choices[group.name] ?: VaultForms.defaultChoice(group), onDismiss = { sheet = null }) {
            vm.setChoice(group.name, it)
            sheet = null
        }
    }
}

/** Un fichier plus gros que ce que le serveur accepte (413) : il ne se lit pas en entier. */
private val TOO_BIG = ImportFile("", "", ByteArray(0))

/** Le fichier choisi, lu en mémoire (jamais copié sur le disque) : son nom, sa sorte, ses octets ; [TOO_BIG] au-delà
 *  de la borne ; `null` illisible. */
private fun readImport(context: android.content.Context, uri: Uri): ImportFile? = try {
    val resolver = context.contentResolver
    val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
        if (c.moveToFirst()) c.getString(0) else null
    } ?: uri.lastPathSegment ?: "export"
    val mime = resolver.getType(uri) ?: "application/octet-stream"
    val bytes = resolver.openInputStream(uri)?.use { input ->
        // borné : un fichier plus gros que ce que le serveur accepte ne se lit pas en entier
        val out = java.io.ByteArrayOutputStream()
        val buf = ByteArray(64 * 1024)
        var total = 0L
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            total += n
            if (total > VaultLimits.IMPORT_FILE) return TOO_BIG
            out.write(buf, 0, n)
        }
        out.toByteArray()
    }
    bytes?.let { ImportFile(name, mime, it) }
} catch (_: java.io.IOException) {
    null
} catch (_: SecurityException) {
    null
}

@Composable
private fun StepOne(vm: VaultImportViewModel, s: VaultSummary, modifier: Modifier, onPick: () -> Unit) {
    Column(modifier.imePadding().verticalScroll(rememberScrollState()).padding(bottom = 32.dp)) {
        ListHead(stringResource(R.string.vault_import_from))
        SetGroup {
            val sources = listOf(
                ImportSource.KEEPASS to (stringResource(R.string.vault_import_keepass) to stringResource(R.string.vault_import_keepass_sub)),
                ImportSource.BITWARDEN to (stringResource(R.string.vault_import_bitwarden) to stringResource(R.string.vault_import_bitwarden_sub)),
                ImportSource.BROWSER to (stringResource(R.string.vault_import_browser) to stringResource(R.string.vault_import_browser_sub)),
                ImportSource.OTHER to (stringResource(R.string.vault_import_other) to stringResource(R.string.vault_import_other_sub)),
            ).filter { (k, _) -> k != ImportSource.KEEPASS || s.keepass }
            sources.forEachIndexed { i, (k, v) ->
                if (i > 0) SetDivider()
                RadioLine(vm.source == k, { vm.choose(k) }, lead = {
                    MIcon(
                        when (k) {
                            ImportSource.BROWSER -> R.drawable.ic_m_globe
                            ImportSource.OTHER -> R.drawable.ic_m_file
                            else -> R.drawable.ic_m_key
                        },
                        null, tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }, title = v.first, sub = v.second)
            }
        }
        Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceContainerLow, modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)) {
            Row(Modifier.padding(start = 14.dp, end = 6.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                MIcon(R.drawable.ic_m_file, null, tint = MaterialTheme.colorScheme.error)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    val f = vm.file
                    Text(f?.name ?: stringResource(R.string.vault_import_no_file), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    if (f != null) Text(stringResource(R.string.vault_import_size, (f.bytes.size + 1023) / 1024), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                TextButton(onClick = onPick) { Text(stringResource(if (vm.file == null) R.string.vault_import_choose else R.string.vault_import_change)) }
            }
        }
        if (vm.source.keepass) {
            OutlinedTextField(
                value = vm.password,
                onValueChange = vm::onPassword,
                label = { Text(stringResource(R.string.vault_import_password)) },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
            )
        }
        if (vm.error.isNotBlank()) {
            fr.qwartz.mika.ui.shell.NoteBox(vm.error, R.drawable.ic_m_alert, Modifier.padding(16.dp), fr.qwartz.mika.data.moi.Tone.DANGER)
        }
        LockNote(stringResource(R.string.vault_import_foot))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StepTwo(vm: VaultImportViewModel, p: ImportPreview, s: VaultSummary, modifier: Modifier, onGroup: (String) -> Unit) {
    Column(modifier.verticalScroll(rememberScrollState()).padding(bottom = 32.dp)) {
        FlowRow(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Fact(p.total, stringResource(R.string.vault_import_fact_entries))
            Fact(p.groups.size, stringResource(R.string.vault_import_fact_groups))
            if (p.totp > 0) Fact(p.totp, stringResource(R.string.vault_import_fact_totp))
            if (p.duplicates.isNotEmpty()) Fact(p.duplicates.size, stringResource(R.string.vault_import_fact_twins), warn = true)
            if (p.skipped > 0) Fact(p.skipped, stringResource(R.string.vault_import_fact_skipped))
        }
        if (p.groups.isNotEmpty()) {
            ListHead(stringResource(R.string.vault_import_groups))
            SetGroup {
                p.groups.forEachIndexed { i, g ->
                    if (i > 0) SetDivider()
                    Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 4.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(g.name.ifBlank { stringResource(R.string.vault_import_root) }, style = MaterialTheme.typography.bodyLarge)
                            Text(VaultWords.entries(g.count), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        TextButton(onClick = { onGroup(g.name) }, modifier = Modifier.widthIn(max = 220.dp)) {
                            MIcon(R.drawable.ic_m_arrow_right, null, size = 16.dp)
                            Spacer(Modifier.width(4.dp))
                            Text(choiceWords(g, vm.choices[g.name] ?: VaultForms.defaultChoice(g), s), maxLines = 1, overflow = TextOverflow.Ellipsis)
                            MIcon(R.drawable.ic_m_chev_down, null, size = 16.dp)
                        }
                    }
                }
            }
        }
        if (p.duplicates.isNotEmpty()) {
            ListHead(stringResource(R.string.vault_import_twins, p.duplicates.size))
            SetGroup {
                for ((i, d) in listOf(
                    Triple(VaultForms.DUPLICATES_SHOW, R.string.vault_import_twins_show, R.string.vault_import_twins_show_sub),
                    Triple(VaultForms.DUPLICATES_IGNORE, R.string.vault_import_twins_ignore, R.string.vault_import_twins_ignore_sub),
                    Triple(VaultForms.DUPLICATES_KEEP, R.string.vault_import_twins_keep, R.string.vault_import_twins_keep_sub),
                ).withIndex()) {
                    if (i > 0) SetDivider()
                    RadioLine(vm.duplicates == d.first, { vm.chooseDuplicates(d.first) }, lead = { MIcon(R.drawable.ic_m_copy, null, tint = MaterialTheme.colorScheme.onSurfaceVariant) }, title = stringResource(d.second), sub = stringResource(d.third))
                }
            }
        }
        MikaBox(stringResource(R.string.vault_import_mika), Modifier.padding(16.dp)) {
            LevelTiles(vm.level, onPick = vm::chooseLevel)
            Text(VaultWords.level(vm.level).says, style = MaterialTheme.typography.bodyMedium)
            Text(stringResource(R.string.vault_import_mika_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun Fact(n: Int, label: String, warn: Boolean = false) {
    Text(
        buildAnnotatedString {
            withStyle(SpanStyle(fontWeight = FontWeight.SemiBold, color = if (warn) states.warn else MaterialTheme.colorScheme.onSurface)) { append("$n") }
            append(" $label")
        },
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.clip(RoundedCornerShape(10.dp)).background(if (warn) states.warnContainer else MaterialTheme.colorScheme.surfaceContainerLow).padding(horizontal = 10.dp, vertical = 6.dp),
    )
}

/** Où va un groupe, en mots : une de tes catégories, une neuve, hors catégorie, rien. */
@Composable
private fun choiceWords(g: ImportGroup, choice: String, s: VaultSummary): String {
    val cat = VaultForms.GroupChoice.categoryOf(choice)
    return when {
        choice == VaultForms.GroupChoice.SKIP -> stringResource(R.string.vault_import_skip)
        choice == VaultForms.GroupChoice.NEW -> stringResource(R.string.vault_import_new, VaultForms.newCategoryName(g))
        cat != null -> s.categories.firstOrNull { it.id == cat }?.name ?: stringResource(R.string.vault_uncategorized)
        else -> stringResource(R.string.vault_uncategorized)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun GroupSheet(g: ImportGroup, s: VaultSummary, current: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.vault_import_group_goes, g.name.ifBlank { stringResource(R.string.vault_import_root) }), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            for (c in s.categories) CategoryLine(c, current == VaultForms.GroupChoice.category(c.id)) { onPick(VaultForms.GroupChoice.category(c.id)) }
            // une catégorie neuve prend le nom du groupe : un groupe sans nom (la racine) n'en propose pas
            if (VaultForms.newCategoryName(g).isNotBlank()) {
                RadioLine(current == VaultForms.GroupChoice.NEW, { onPick(VaultForms.GroupChoice.NEW) }, lead = { MIcon(R.drawable.ic_m_plus, null) }, title = stringResource(R.string.vault_import_new, VaultForms.newCategoryName(g)))
            }
            CategoryLine(null, current == VaultForms.GroupChoice.NONE) { onPick(VaultForms.GroupChoice.NONE) }
            RadioLine(current == VaultForms.GroupChoice.SKIP, { onPick(VaultForms.GroupChoice.SKIP) }, lead = { MIcon(R.drawable.ic_m_x, null) }, title = stringResource(R.string.vault_import_skip))
        }
    }
}
