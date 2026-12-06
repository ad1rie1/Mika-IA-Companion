package fr.qwartz.mika.ui.servers

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.ServerLimits
import fr.qwartz.mika.data.moi.servers.ServerShares
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultTransport
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ChoiceSeg
import fr.qwartz.mika.ui.components.PickField
import fr.qwartz.mika.ui.components.SetField
import fr.qwartz.mika.ui.components.SetSwitch
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.NoteBox
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.states
import fr.qwartz.mika.ui.vault.SECURE_SHEET
import fr.qwartz.mika.ui.vault.SecureWindow
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/*
 * Les feuilles de Serveurs (la maquette validée `ecrans/serveurs.js`) : générer une clé SSH et ce qui en sort (sa clé
 * publique, la commande qui la pose), importer une clé (refusée hors https), partager une machine, ajouter une commande
 * sensible. Une clé privée n'est jamais montrée : générée, elle reste sur le serveur ; importée, elle part dans le
 * corps de la requête puis s'efface de l'écran.
 */

/** Les sortes de clé qu'on génère (`kind` de `cles-ssh/generer`). */
internal object SshKinds {
    const val ED25519 = "ed25519"
    const val RSA = "rsa"
}

/**
 * Générer ou importer une clé SSH (ADR 0332) : la clé est rangée dans ton coffre, catégorie « Serveurs ». Ce qui en
 * sort ([made]) : l'entrée, sa clé publique et son empreinte. Un geste à la fois.
 */
class SshKeyViewModel(val deps: ServersDeps) : ViewModel() {
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()
    private val finished = Channel<Unit>(Channel.CONFLATED)
    /** Une clé importée : la feuille se ferme. */
    val done: Flow<Unit> = finished.receiveAsFlow()

    var busy by mutableStateOf(false)
        private set
    var made by mutableStateOf<VaultEntry?>(null)
        private set
    var nameError by mutableStateOf(false)
        private set

    fun generate(name: String, kind: String, passphrase: String, login: String) {
        if (busy) return
        if (name.isBlank()) {
            nameError = true
            return
        }
        nameError = false
        busy = true
        viewModelScope.launch {
            val got = deps.vault.generateSshKey(name.trim(), kind, passphrase, login.trim())
            busy = false
            when (got) {
                is MoiApi.Result.Ok -> made = got.value.entry
                is MoiApi.Result.Failed -> notices.trySend(insecureOr(got.error))
            }
        }
    }

    fun import(name: String, privateKey: String, passphrase: String, login: String) {
        if (busy) return
        if (name.isBlank()) {
            nameError = true
            return
        }
        if (privateKey.isBlank()) {
            notices.trySend(ServersSaid.Res(R.string.sv_import_empty))
            return
        }
        nameError = false
        busy = true
        viewModelScope.launch {
            val got = deps.vault.importSshKey(name.trim(), privateKey, passphrase, login.trim())
            busy = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    notices.trySend(ServersSaid.Res(R.string.sv_import_done, listOf(ServersWords.clean(got.value.entry?.name ?: name.trim()))))
                    finished.trySend(Unit)
                }
                is MoiApi.Result.Failed -> notices.trySend(insecureOr(got.error))
            }
        }
    }

    private fun insecureOr(e: MoiError): ServersSaid =
        if (VaultTransport.refusedBy(e)) ServersSaid.Res(R.string.sv_key_insecure_refused) else ServersSaid.of(e)

    /** La feuille refermée : ce qui en était sorti s'oublie. */
    fun reset() {
        made = null
        nameError = false
    }
}

@Composable
private fun rememberSshKeyModel(graph: AppGraph): SshKeyViewModel {
    val session = rememberSessionKey(graph)
    return viewModel(key = "servers.sshkey|$session") { SshKeyViewModel(ServersDeps(graph)) }
}

/**
 * « Générer une clé SSH » (`sv-generer`), puis ce qui en sort (`sv-generee`). [login] : le compte qui s'en servira
 * (prérempli) ; [onMade] : la clé rangée (le formulaire d'une machine la pose sur un compte).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun GenerateKeySheet(graph: AppGraph, secure: Boolean? = null, login: String = "", needsLogin: Boolean = false, onMade: ((VaultEntry) -> Unit)? = null, onDismiss: () -> Unit) {
    val shell = LocalShell.current
    val vm = rememberSshKeyModel(graph)
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    val made = vm.made
    LaunchedEffect(made?.id) { if (made != null) onMade?.invoke(made) }
    val close = {
        vm.reset()
        onDismiss()
    }
    val allowed = !VaultTransport.refused(graph.auth.credentials()?.base, secure)
    ModalBottomSheet(onDismissRequest = close, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(horizontal = 20.dp).padding(bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (made == null) {
                GenerateForm(vm, allowed, login, needsLogin)
            } else {
                Generated(made, onVault = {
                    close()
                    shell.navigate(Route.VaultEntry(id = made.id))
                }, onDone = close)
            }
        }
    }
}

@Composable
private fun GenerateForm(vm: SshKeyViewModel, secure: Boolean, initialLogin: String, needsLogin: Boolean) {
    var name by rememberSaveable { mutableStateOf("") }
    var login by rememberSaveable { mutableStateOf(initialLogin) }
    var kind by rememberSaveable { mutableStateOf(SshKinds.ED25519) }
    var withPass by rememberSaveable { mutableStateOf(false) }
    // jamais gardée au-delà de la feuille
    var pass by remember { mutableStateOf("") }
    Text(stringResource(R.string.sv_key_generate), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = 4.dp))
    SetField(
        stringResource(R.string.sv_key_name), name, { name = it }, placeholder = stringResource(R.string.sv_key_name_hint),
        error = if (vm.nameError) stringResource(R.string.sv_form_name_needed) else null, max = ServerLimits.NAME,
    )
    // pour un compte de machine, l'identifiant est requis : le compte le prend dans le coffre (ADR 0342)
    SetField(
        stringResource(R.string.sv_key_login), login, { login = it }, mono = true, max = 64,
        help = stringResource(if (needsLogin) R.string.sv_key_login_needed else R.string.sv_key_login_help),
    )
    ChoiceSeg(listOf(SshKinds.ED25519 to "Ed25519", SshKinds.RSA to "RSA 4096"), kind, { kind = it })
    Text(stringResource(R.string.sv_key_kind_help), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 14.dp))
    SetSwitch(
        stringResource(R.string.sv_key_passphrase), stringResource(if (secure) R.string.sv_key_passphrase_help else R.string.sv_key_insecure),
        withPass && secure, { withPass = it }, enabled = secure,
    )
    if (withPass && secure) SetField(stringResource(R.string.sv_key_passphrase_field), pass, { pass = it }, secret = true, max = 1024)
    Row(Modifier.padding(horizontal = 14.dp), verticalAlignment = Alignment.Top) {
        MIcon(R.drawable.ic_m_lock, null, size = 14.dp, tint = states.ok, modifier = Modifier.padding(top = 2.dp))
        Spacer(Modifier.width(8.dp))
        Text(stringResource(R.string.sv_key_generate_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    val loginOk = if (needsLogin) ServersForms.hasLogin(login) else login.none(Char::isWhitespace)
    Button(onClick = { vm.generate(name, kind, if (withPass && secure) pass else "", login.trim()) }, enabled = !vm.busy && loginOk, modifier = Modifier.fillMaxWidth()) {
        MIcon(R.drawable.ic_m_key, null, size = 18.dp)
        Spacer(Modifier.width(8.dp))
        Text(stringResource(R.string.sv_key_generate_go))
    }
}

/** Ce qui sort d'une clé générée : son nom, son empreinte, sa clé publique et la commande qui la pose. */
@Composable
private fun Generated(made: VaultEntry, onVault: () -> Unit, onDone: () -> Unit) {
    val copy = rememberCopy()
    val context = LocalContext.current
    val ssh = made.ssh
    val public = ssh?.publicKey.orEmpty()
    val line = ServersWords.authorizedKeysLine(public)
    val copiedKey = stringResource(R.string.sv_public_key_copied)
    val copiedLine = stringResource(R.string.sv_command_copied)
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
        MIcon(R.drawable.ic_m_check_circle, null, tint = states.ok)
        Spacer(Modifier.width(10.dp))
        Column {
            Text(stringResource(R.string.sv_key_made, ServersWords.clean(made.name)), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                listOf(ssh?.type.orEmpty(), ssh?.fingerprint.orEmpty()).filter { it.isNotBlank() }.joinToString(" · ") { ServersWords.clean(it) },
                fontFamily = FontFamily.Monospace, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
    Text(stringResource(R.string.sv_key_public_label), style = MaterialTheme.typography.labelLarge)
    CodeBlock(public)
    FilledTonalButton(onClick = { copy(public, copiedKey) }, modifier = Modifier.fillMaxWidth(), enabled = public.isNotBlank()) {
        MIcon(R.drawable.ic_m_copy, null, size = 18.dp)
        Spacer(Modifier.width(8.dp))
        Text(stringResource(R.string.sv_copy_public_key))
    }
    Text(stringResource(R.string.sv_key_pose_label), style = MaterialTheme.typography.labelLarge)
    CodeBlock(line, prompt = true)
    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        TextButton(onClick = { copy(line, copiedLine) }, enabled = public.isNotBlank()) {
            MIcon(R.drawable.ic_m_copy, null, size = 18.dp)
            Spacer(Modifier.width(6.dp))
            Text(stringResource(R.string.sv_copy_command))
        }
        TextButton(onClick = { sendText(context, public, made.name) }, enabled = public.isNotBlank()) {
            MIcon(R.drawable.ic_m_share, null, size = 18.dp)
            Spacer(Modifier.width(6.dp))
            Text(stringResource(R.string.sv_send))
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
        TextButton(onClick = onVault) {
            MIcon(R.drawable.ic_m_key, null, size = 18.dp)
            Spacer(Modifier.width(6.dp))
            Text(stringResource(R.string.sv_in_vault))
        }
        Spacer(Modifier.width(8.dp))
        Button(onClick = onDone) { Text(stringResource(R.string.sv_done)) }
    }
}

/** Envoyer un texte vers une autre app (une clé publique : rien de secret). */
private fun sendText(context: Context, text: String, title: String) {
    val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text).putExtra(Intent.EXTRA_SUBJECT, ServersWords.clean(title))
    try {
        context.startActivity(Intent.createChooser(send, null))
    } catch (_: ActivityNotFoundException) {
        // rien pour l'envoyer : la clé reste copiable
    }
}

/** Au plus tant d'octets lus d'un fichier de clé privée (une clé RSA 4096 en fait 3,4 Ko). */
private const val KEY_FILE_MAX = 64_000

/** « Importer une clé SSH » (`sv-importer`) : refusée hors https ; la clé collée ou lue s'efface de l'écran ensuite. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ImportKeySheet(graph: AppGraph, secure: Boolean, onDismiss: () -> Unit) {
    SecureWindow()
    val shell = LocalShell.current
    val vm = rememberSshKeyModel(graph)
    val words = rememberServersWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    var name by rememberSaveable { mutableStateOf("") }
    var login by rememberSaveable { mutableStateOf("") }
    // la clé et sa phrase : jamais gardées au-delà de la feuille, effacées en la quittant
    var key by remember { mutableStateOf("") }
    var withPass by remember { mutableStateOf(false) }
    var pass by remember { mutableStateOf("") }
    DisposableEffect(Unit) {
        onDispose {
            key = ""
            pass = ""
        }
    }
    LaunchedEffect(vm) {
        vm.done.collect {
            key = ""
            pass = ""
            onDismiss()
        }
    }
    val allowed = secure && !VaultTransport.refused(graph.auth.credentials()?.base, secure)
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val tooBig = stringResource(R.string.sv_import_too_big)
    val unreadable = stringResource(R.string.sv_import_unreadable)
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            when (val got = withContext(Dispatchers.IO) { readKeyFile(context, uri) }) {
                null -> shell.toast(unreadable)
                KEY_TOO_BIG -> shell.toast(tooBig)
                else -> key = got
            }
        }
    }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), properties = SECURE_SHEET) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(horizontal = 20.dp).padding(bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(stringResource(R.string.sv_key_import), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = 4.dp))
            if (!allowed) NoteBox(stringResource(R.string.sv_key_insecure), R.drawable.ic_m_alert, tone = Tone.WARN)
            SetField(
                stringResource(R.string.sv_key_name), name, { name = it }, placeholder = stringResource(R.string.sv_key_import_name_hint),
                error = if (vm.nameError) stringResource(R.string.sv_form_name_needed) else null, max = ServerLimits.NAME, enabled = allowed,
            )
            FilledTonalButton(onClick = { pick.launch(arrayOf("*/*")) }, enabled = allowed, modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp)) {
                MIcon(R.drawable.ic_m_upload, null, size = 18.dp)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_import_pick))
            }
            OutlinedTextField(
                value = key,
                onValueChange = { key = it.take(KEY_FILE_MAX) },
                label = { Text(stringResource(R.string.sv_import_paste)) },
                placeholder = { Text("-----BEGIN OPENSSH PRIVATE KEY-----", fontFamily = FontFamily.Monospace, fontSize = 12.sp) },
                minLines = 3,
                maxLines = 6,
                enabled = allowed,
                textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp),
            )
            SetSwitch(stringResource(R.string.sv_import_has_pass), stringResource(R.string.sv_import_has_pass_help), withPass, { withPass = it }, enabled = allowed)
            if (withPass && allowed) SetField(stringResource(R.string.sv_key_passphrase_field), pass, { pass = it }, secret = true, max = 1024)
            SetField(stringResource(R.string.sv_key_login), login, { login = it }, help = stringResource(R.string.sv_key_login_help), mono = true, max = 64, enabled = allowed)
            Row(Modifier.padding(horizontal = 14.dp), verticalAlignment = Alignment.Top) {
                MIcon(R.drawable.ic_m_lock, null, size = 14.dp, tint = states.ok, modifier = Modifier.padding(top = 2.dp))
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_import_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Button(onClick = { vm.import(name, key, if (withPass) pass else "", login) }, enabled = allowed && !vm.busy, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.sv_import_go))
            }
        }
    }
}

private const val KEY_TOO_BIG = "\u0000"

/** Le texte d'un fichier de clé ; `null` : illisible ; [KEY_TOO_BIG] : plus gros qu'une clé. */
private fun readKeyFile(context: Context, uri: Uri): String? = try {
    context.contentResolver.openInputStream(uri)?.use { input ->
        val out = java.io.ByteArrayOutputStream()
        val buf = ByteArray(8 * 1024)
        var total = 0
        var big = false
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            total += n
            if (total > KEY_FILE_MAX) {
                big = true
                break
            }
            out.write(buf, 0, n)
        }
        if (big) KEY_TOO_BIG else out.toString(Charsets.UTF_8.name())
    }
} catch (_: java.io.IOException) {
    null
} catch (_: SecurityException) {
    null
}

/** « Partager « NAS » » (`sv-partager`) : une personne qui a un compte, un compte (ou tous), Se connecter ou Administrer. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ShareMachineSheet(vm: MachineViewModel, m: MachineDetail, onDismiss: () -> Unit) {
    LaunchedEffect(vm) { vm.loadPeople() }
    var person by rememberSaveable { mutableStateOf("") }
    var account by rememberSaveable { mutableStateOf("0") }
    var level by rememberSaveable { mutableStateOf(ServerShares.CONNECT) }
    val already = m.shares.associateBy { it.person.key }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(stringResource(R.string.sv_share_title, ServersWords.clean(m.name)), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp))
            HeadWithCount(stringResource(R.string.sv_share_with))
            val people = vm.people
            if (people != null) {
                LoadBox(people, onRetry = vm::loadPeople) { list ->
                    Column {
                        if (list.isEmpty()) ServersNote(stringResource(R.string.sv_share_nobody), icon = null)
                        for (p in list) {
                            val shared = already[p.person]
                            Row(
                                Modifier.fillMaxWidth().clickable(enabled = shared == null) { person = p.person }.padding(horizontal = 16.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                fr.qwartz.mika.ui.shell.PersonAvatar(ServersWords.clean(p.name), p.person)
                                Spacer(Modifier.width(14.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(ServersWords.clean(p.name).ifBlank { p.person }, style = MaterialTheme.typography.bodyLarge)
                                    if (shared != null) {
                                        Text(stringResource(R.string.sv_share_already, ServersWords.shareLabel(shared.level)), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                }
                                RadioButton(selected = person == p.person, onClick = { person = p.person }, enabled = shared == null)
                            }
                        }
                    }
                }
            }
            ServersNote(stringResource(R.string.sv_share_accounts_only), icon = null)
            val accounts = listOf("0" to stringResource(R.string.sv_share_all_accounts_cap)) + m.accounts.map { it.id.toString() to ServersWords.clean(it.user) + if (it.peopleOnly) " · " + stringResource(R.string.sv_people_only) else "" }
            PickField(stringResource(R.string.sv_share_on_account), accounts, account, { account = it })
            Text(stringResource(R.string.sv_share_account_help), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 28.dp))
            ChoiceSeg(ServersWords.SHARE_LEVELS, level, { level = it })
            Text(stringResource(R.string.sv_share_level_help), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 28.dp))
            val name = vm.people?.valueOrNull?.firstOrNull { it.person == person }?.name.orEmpty()
            Button(
                onClick = {
                    vm.share(person, name.ifBlank { person }, level, account.toIntOrNull() ?: 0)
                    onDismiss()
                },
                enabled = person.isNotBlank() && !vm.busy,
                modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp),
            ) {
                MIcon(R.drawable.ic_m_user_plus, null, size = 18.dp)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_share))
            }
        }
    }
}

/** Une commande sensible de plus, pour cette machine : son motif, pourquoi. */
@Composable
internal fun SensitiveAddDialog(machineKey: String, onDismiss: () -> Unit, onAdd: (String, String) -> Unit) {
    var pattern by rememberSaveable { mutableStateOf("") }
    var why by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.sv_sensitive_add_title, machineKey)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(R.string.sv_sensitive_add_text), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedTextField(
                    value = pattern, onValueChange = { pattern = it.take(ServerLimits.PATTERN) },
                    label = { Text(stringResource(R.string.sv_sensitive_pattern)) },
                    placeholder = { Text("chown -R, DROP TABLE…") },
                    singleLine = true,
                    textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FontFamily.Monospace),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = why, onValueChange = { why = it.take(ServerLimits.REASON) },
                    label = { Text(stringResource(R.string.sv_sensitive_why)) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = { TextButton(onClick = { onAdd(pattern, why) }, enabled = pattern.isNotBlank()) { Text(stringResource(R.string.sv_add)) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}
