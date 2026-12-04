package fr.qwartz.mika.ui.vault

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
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
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.vault.LEVEL_AS_CATEGORY
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.data.moi.vault.VaultLimits
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ChoiceSeg
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.mika

/**
 * Créer ou modifier une entrée, en plein écran (la maquette validée : la fenêtre du web en page, comme le formulaire de
 * l'Agenda) : ✕ ferme sans rien garder, « Enregistrer » en haut à droite. Identifiant · Clé d'API · Note en tête (en
 * créant) ; la catégorie dans une feuille ; la valeur, 👁 pour la voir, ↻ ouvre le générateur ; le code 2FA collé ; les
 * champs en plus ; puis, en rose, « Pour Mika » (comme la catégorie, ou un des quatre niveaux) et sa clé dans le code,
 * qui ne vit que dans ce formulaire.
 *
 * Le QR code d'un code 2FA ne se lit pas ici : il faudrait une bibliothèque de plus (le scanner de Google ou ZXing),
 * à décider ; on colle la clé, ou l'adresse `otpauth://`.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VaultFormScreen(graph: AppGraph, route: Route.VaultForm) {
    SecureWindow()
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: VaultFormViewModel = viewModel(key = "vault.form|$session|$route") { VaultFormViewModel(VaultDeps(graph)) }
    LaunchedEffect(vm, route) { vm.open(route) }
    val words = rememberVaultWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) {
        vm.done.collect { id ->
            // une entrée créée : sa fiche remplace le formulaire ; une modification revient à sa fiche
            if (route.id == 0 && id > 0) shell.replace(Route.VaultEntry(id = id)) else shell.back()
        }
    }
    val activity = LocalContext.current.findActivity()
    DisposableEffect(vm) { onDispose { if (activity?.isChangingConfigurations != true) vm.clear() } }
    var sheet by remember { mutableStateOf("") }
    val r = vm.ready.valueOrNull
    val x = r?.entry
    // ranger une entrée déjà là dans une catégorie partagée : l'empreinte d'abord
    val unlock = rememberUnlock()
    val giveTitle = stringResource(R.string.vault_unlock_give_title)
    val res = LocalResources.current
    val gate: Gate = {
        val into = r?.summary?.categories?.firstOrNull { it.id == vm.form.category }?.name.orEmpty()
        unlock.ask(giveTitle, res.getString(R.string.vault_unlock_move, x?.name.orEmpty(), into))
    }
    SectionScaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { BarAction(R.drawable.ic_m_x, stringResource(R.string.vault_form_close), shell.back) },
                title = {
                    Text(
                        if (x != null) stringResource(R.string.vault_form_edit, x.name) else stringResource(R.string.vault_new_entry),
                        style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                },
                actions = {
                    Button(onClick = { vm.save(gate) }, enabled = !vm.saving && r != null, modifier = Modifier.padding(end = 8.dp)) { Text(stringResource(R.string.vault_save)) }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { modifier ->
        LoadBox(vm.ready, onRetry = vm::retry, modifier = modifier) { ready ->
            Column(modifier) {
                InsecureNote(vm.insecure)
                FormBody(vm, ready, route, onSheet = { sheet = it }, modifier = Modifier)
            }
        }
    }
    val ready = r ?: return
    when (sheet) {
        "categorie" -> CategorySheet(ready.summary.categories, vm.form.category, onDismiss = { sheet = "" }) {
            vm.edit { f -> f.copy(category = it) }
            sheet = ""
        }
        "generer" -> GeneratorSheet(vm.deps, ready.summary, onUse = {
            vm.use(it)
            sheet = ""
        }, onDismiss = { sheet = "" })
    }
}

@Composable
private fun FormBody(vm: VaultFormViewModel, ready: FormReady, route: Route.VaultForm, onSheet: (String) -> Unit, modifier: Modifier) {
    val f = vm.form
    val x = ready.entry
    val owner = x == null || x.mine
    val e = vm.errors
    val cat = ready.summary.categories.firstOrNull { it.id == f.category }
    var see by remember { mutableStateOf(false) }
    val totpFocus = remember { FocusRequester() }
    LaunchedEffect(route.totp, ready) { if (route.totp) runCatching { totpFocus.requestFocus() } }
    val keep = stringResource(R.string.vault_form_keep)
    Column(
        modifier.imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(top = 6.dp, bottom = 32.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (x == null) {
            ChoiceSeg(
                listOf(VaultKinds.LOGIN to stringResource(R.string.vault_kind_login), VaultKinds.KEY to stringResource(R.string.vault_kind_key), VaultKinds.NOTE to stringResource(R.string.vault_kind_note)),
                f.kind,
                { k -> vm.edit { it.copy(kind = k) } },
                Modifier.padding(horizontal = 0.dp),
            )
        }
        Field(stringResource(R.string.vault_form_name), f.name, { v -> vm.edit { it.copy(name = v.take(VaultLimits.NAME)) } }, error = e["name"], placeholder = stringResource(R.string.vault_form_name_hint))
        if (owner) {
            Surface(
                onClick = { onSheet("categorie") },
                shape = RoundedCornerShape(6.dp),
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(Modifier.padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(stringResource(R.string.vault_form_category), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            CategoryTile(cat, 26.dp)
                            Spacer(Modifier.width(10.dp))
                            Text(cat?.name ?: stringResource(R.string.vault_uncategorized), style = MaterialTheme.typography.bodyLarge)
                        }
                    }
                    MIcon(R.drawable.ic_m_chev_down, null, size = 20.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        if (f.kind == VaultKinds.LOGIN) {
            Field(stringResource(R.string.vault_login), f.login, { v -> vm.edit { it.copy(login = v.take(VaultLimits.LOGIN)) } }, error = e["login"], placeholder = stringResource(R.string.vault_form_login_hint))
        }
        // une clé SSH ne se tape pas (ADR 0332) : ni sa clé privée ni ses sites ici, seulement son nom, sa catégorie,
        // ses notes
        if (f.kind == VaultKinds.SSH) LockNote(stringResource(R.string.vault_form_ssh_sealed))
        if (f.kind != VaultKinds.NOTE && f.kind != VaultKinds.SSH) {
            val shown = see || vm.drawn
            OutlinedTextField(
                value = f.secret,
                onValueChange = { v -> vm.edit { it.copy(secret = v.take(VaultLimits.SECRET)) } },
                label = { Text(VaultWords.valueLabel(f.kind)) },
                placeholder = if (x != null && x.hasSecret) ({ Text(keep) }) else null,
                singleLine = true,
                isError = e["secret"] != null,
                supportingText = when {
                    e["secret"] != null -> ({ Text(e.getValue("secret")) })
                    vm.drawn && route.generate -> ({ Text(stringResource(R.string.vault_form_drawn)) })
                    x != null && x.hasSecret && f.secret.isEmpty() -> ({ Text(keep) })
                    else -> null
                },
                visualTransformation = if (shown) VisualTransformation.None else PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Monospace, fontSize = 15.sp),
                trailingIcon = {
                    Row {
                        IconButton(onClick = { see = !see }) { MIcon(if (shown) R.drawable.ic_m_eye_off else R.drawable.ic_m_eye, stringResource(R.string.vault_form_see)) }
                        IconButton(onClick = { onSheet("generer") }) { MIcon(R.drawable.ic_m_refresh, stringResource(R.string.vault_menu_generate)) }
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            )
            if (owner) {
                Field(
                    stringResource(R.string.vault_sites), f.sites, { v -> vm.edit { it.copy(sites = v) } }, error = e["sites"], mono = true,
                    placeholder = "edf.fr, *.edf.fr", help = stringResource(R.string.vault_form_sites_help), keyboard = KeyboardType.Uri,
                )
            }
        }
        if (f.kind == VaultKinds.LOGIN) {
            Column {
                OutlinedTextField(
                    value = f.totp,
                    onValueChange = { v -> vm.edit { it.copy(totp = v.take(VaultLimits.TOTP)) } },
                    label = { Text(stringResource(R.string.vault_totp)) },
                    placeholder = { Text(if (x?.hasTotp == true) stringResource(R.string.vault_form_keep_sealed) else stringResource(R.string.vault_form_totp_hint)) },
                    singleLine = true,
                    enabled = !f.dropTotp,
                    isError = e["totp"] != null,
                    supportingText = {
                        Text(e["totp"] ?: if (x?.hasTotp == true && f.totp.isEmpty() && !f.dropTotp) stringResource(R.string.vault_form_keep_sealed) else stringResource(R.string.vault_form_totp_help))
                    },
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                    textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Monospace, fontSize = 15.sp),
                    modifier = Modifier.fillMaxWidth().focusRequester(totpFocus),
                )
                if (x?.hasTotp == true) SwitchLine(stringResource(R.string.vault_form_drop_totp), f.dropTotp) { v -> vm.edit { it.copy(dropTotp = v) } }
            }
        }
        if (f.kind == VaultKinds.NOTE) {
            // le texte d'une note sécurisée est scellé : le clavier ne l'apprend ni ne le corrige
            Field(
                stringResource(R.string.vault_note), f.secret, { v -> vm.edit { it.copy(secret = v.take(VaultLimits.SECRET)) } }, error = e["secret"],
                placeholder = if (x != null && x.hasSecret) stringResource(R.string.vault_form_keep_note) else stringResource(R.string.vault_form_note_hint), lines = 5,
                help = if (x != null && x.hasSecret && f.secret.isEmpty()) stringResource(R.string.vault_form_keep_note) else "",
                sealed = true,
            )
        } else {
            Column {
                // les notes sont scellées : même clavier
                Field(
                    stringResource(R.string.vault_notes), f.notes, { v -> vm.edit { it.copy(notes = v.take(VaultLimits.SECRET)) } },
                    placeholder = if (x?.hasNotes == true) stringResource(R.string.vault_form_keep_notes) else stringResource(R.string.vault_form_notes_hint), lines = 2,
                    enabled = !f.dropNotes,
                    help = if (x?.hasNotes == true && f.notes.isEmpty() && !f.dropNotes) stringResource(R.string.vault_form_keep_notes) else "",
                    sealed = true,
                )
                if (x?.hasNotes == true) SwitchLine(stringResource(R.string.vault_form_drop_notes), f.dropNotes) { v -> vm.edit { it.copy(dropNotes = v) } }
            }
            ExtraFields(vm)
        }
        if (owner) {
            MikaBox(stringResource(R.string.vault_for_mika)) {
                LevelTiles(f.level, onPick = { l -> vm.edit { it.copy(level = l) } }, asCategory = VaultWords.asCategory(cat))
                Text(if (f.level == LEVEL_AS_CATEGORY) VaultWords.asCategorySays(cat) else VaultWords.level(f.level).says, style = MaterialTheme.typography.bodyMedium)
                OutlinedTextField(
                    value = f.key,
                    onValueChange = { v -> vm.edit { it.copy(key = v.take(VaultLimits.KEY)) } },
                    label = { Text(stringResource(R.string.vault_form_key), color = mika.accent) },
                    placeholder = { Text(stringResource(R.string.vault_form_key_hint), fontFamily = FontFamily.Monospace) },
                    singleLine = true,
                    isError = e["key"] != null,
                    supportingText = {
                        Column {
                            // la clé telle qu'une app de la Forge l'écrit
                            Text("api.password(\"${f.key.trim().lowercase().ifBlank { "…" }}\")", fontFamily = FontFamily.Monospace, color = mika.accent)
                            Text(e["key"] ?: stringResource(R.string.vault_form_key_help))
                        }
                    },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, autoCorrectEnabled = false),
                    textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Monospace, fontSize = 15.sp),
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
        LockNote(stringResource(if (x != null) R.string.vault_form_foot_edit else R.string.vault_form_foot_new), Modifier.padding(horizontal = 0.dp))
    }
}

/**
 * Le clavier d'un champ du formulaire. Un champ scellé tapé en clair (le texte d'une note sécurisée, les notes) prend
 * celui d'un mot de passe, sans correction : un clavier (Gboard…) n'apprend ni ne propose les mots d'un champ
 * `password`, alors qu'il garde ceux d'un texte ordinaire dans son dictionnaire, qui survit à l'app et peut se
 * synchroniser. Le texte reste lisible (pas de points) et multiligne.
 */
internal object VaultKeyboards {
    val SEALED = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false)

    fun of(sealed: Boolean, keyboard: KeyboardType = KeyboardType.Text, correct: Boolean = true): KeyboardOptions =
        if (sealed) SEALED else KeyboardOptions(keyboardType = keyboard, autoCorrectEnabled = correct)
}

@Composable
private fun Field(
    label: String,
    value: String,
    onValue: (String) -> Unit,
    error: String? = null,
    placeholder: String = "",
    help: String = "",
    mono: Boolean = false,
    lines: Int = 1,
    enabled: Boolean = true,
    keyboard: KeyboardType = KeyboardType.Text,
    sealed: Boolean = false,
) {
    OutlinedTextField(
        value = value,
        onValueChange = onValue,
        label = { Text(label) },
        placeholder = if (placeholder.isNotEmpty()) ({ Text(placeholder, fontFamily = if (mono) FontFamily.Monospace else null) }) else null,
        singleLine = lines == 1,
        minLines = lines,
        enabled = enabled,
        isError = error != null,
        supportingText = when {
            error != null -> ({ Text(error) })
            help.isNotBlank() -> ({ Text(help) })
            else -> null
        },
        keyboardOptions = VaultKeyboards.of(sealed, keyboard, correct = !mono),
        textStyle = if (mono) MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Monospace, fontSize = 15.sp) else MaterialTheme.typography.bodyLarge,
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun SwitchLine(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

/** Les champs en plus : chacun son nom, sa valeur, scellé ou non ; ✕ le retire. Un champ scellé déjà là garde sa
 *  valeur tant qu'on n'en tape pas une autre. */
@Composable
private fun ExtraFields(vm: VaultFormViewModel) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.vault_form_fields), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary, modifier = Modifier.weight(1f).padding(start = 4.dp))
            TextButton(onClick = vm::addField, enabled = vm.form.fields.size < VaultLimits.FIELDS) {
                MIcon(R.drawable.ic_m_plus, null, size = 18.dp)
                Spacer(Modifier.width(6.dp))
                Text(stringResource(R.string.vault_form_field_add))
            }
        }
        if (vm.form.fields.isEmpty()) {
            Text(stringResource(R.string.vault_form_fields_hint), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 4.dp))
        }
        vm.form.fields.forEachIndexed { i, row ->
            Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceContainerLow) {
                Column(Modifier.padding(start = 12.dp, end = 4.dp, top = 8.dp, bottom = 4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(
                            value = row.name,
                            onValueChange = { v -> vm.editField(i) { it.copy(name = v.take(VaultLimits.FIELD_NAME)) } },
                            label = { Text(stringResource(R.string.vault_form_field_name)) },
                            singleLine = true,
                            modifier = Modifier.weight(1f),
                        )
                        IconButton(onClick = { vm.dropField(i) }) { MIcon(R.drawable.ic_m_x, stringResource(R.string.vault_form_field_drop)) }
                    }
                    OutlinedTextField(
                        value = row.value.orEmpty(),
                        onValueChange = { v -> vm.editField(i) { it.copy(value = v.take(VaultLimits.SECRET)) } },
                        label = { Text(stringResource(R.string.vault_form_field_value)) },
                        placeholder = if (row.value == null) ({ Text(stringResource(R.string.vault_form_keep_sealed)) }) else null,
                        supportingText = if (row.value == null) ({ Text(stringResource(R.string.vault_form_keep_sealed)) }) else null,
                        singleLine = true,
                        visualTransformation = if (row.sealed) PasswordVisualTransformation() else VisualTransformation.None,
                        keyboardOptions = KeyboardOptions(keyboardType = if (row.sealed) KeyboardType.Password else KeyboardType.Text, autoCorrectEnabled = false),
                        textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Monospace, fontSize = 15.sp),
                        modifier = Modifier.fillMaxWidth().padding(end = 8.dp),
                    )
                    SwitchLine(stringResource(R.string.vault_form_field_sealed), row.sealed) { v -> vm.editField(i) { it.copy(sealed = v) } }
                }
            }
        }
    }
}

/** La catégorie d'une entrée : une de tes catégories (ce que Mika en fait), ou hors catégorie. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CategorySheet(categories: List<fr.qwartz.mika.data.moi.vault.VaultCategory>, current: Int, onDismiss: () -> Unit, onPick: (Int) -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.vault_form_category), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            for (c in categories) CategoryLine(c, c.id == current) { onPick(c.id) }
            CategoryLine(null, current == 0) { onPick(0) }
        }
    }
}
