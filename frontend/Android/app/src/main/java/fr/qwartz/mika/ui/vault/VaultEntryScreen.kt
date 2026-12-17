package fr.qwartz.mika.ui.vault

import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Badge
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.net.toUri
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.firstName
import fr.qwartz.mika.data.moi.ofName
import fr.qwartz.mika.data.moi.vault.EntryShares
import fr.qwartz.mika.data.moi.vault.HistoryLine
import fr.qwartz.mika.data.moi.vault.OpenPart
import fr.qwartz.mika.data.moi.vault.VaultAccess
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultField
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.data.moi.vault.WhoKinds
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ConfirmDialog
import fr.qwartz.mika.ui.components.SetDivider
import fr.qwartz.mika.ui.components.SetGroup
import fr.qwartz.mika.ui.components.SetHead
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.BarMenu
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MenuEntry
import fr.qwartz.mika.ui.shell.MikaFace
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.NoteBox
import fr.qwartz.mika.ui.shell.PersonAvatar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.Tag
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states

/**
 * Une entrée du Coffre, en page (la maquette validée `ecrans/coffre.js`) : son nom en haut, ☆, ✎ Modifier (si tu peux
 * la modifier), ⋮ (Faire passer, Déplacer, Versions précédentes, Supprimer) ; puis Fiche · Partages · Historique.
 *
 * La fiche : ce qui la marque (partagée, 2FA, à revoir) et l'alerte de santé avec son bouton ; l'identifiant ; la valeur
 * (Révéler 30 s, Copier — l'empreinte d'abord —, sa force, quand elle a changé, ses versions) ; le code 2FA et son
 * anneau ; les sites ; les champs en plus ; les notes. **Pour Mika** ne montre que les quatre niveaux et ce que celui
 * choisi veut dire (la décision de l'utilisateur) ; les apps et les services qui s'en servent sont dans Partages.
 */
@Composable
fun VaultEntryScreen(graph: AppGraph, route: Route.VaultEntry) {
    SecureWindow()
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val vm: VaultEntryViewModel = viewModel(key = "vault.entry|$session") { VaultEntryViewModel(VaultDeps(graph)) }
    LaunchedEffect(vm, route) { vm.open(route) }
    val words = rememberVaultWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    LaunchedEffect(vm) { vm.gone.collect { shell.back() } }
    FollowLive(graph.live, VAULT_TOPICS, vm, route.id, route.card, onShown = { first -> if (!first) vm.resume() }) { vm.onLive(it) }
    // quitter l'écran masque ce qui se montrait
    DisposableEffect(vm) { onDispose { vm.hideAll() } }
    val unlock = rememberUnlock()
    val unlockTitle = stringResource(R.string.vault_unlock_title)
    val giveTitle = stringResource(R.string.vault_unlock_give_title)
    val res = LocalResources.current
    var sheet by rememberSaveable { mutableStateOf("") }
    val x = vm.entry.valueOrNull
    val gate: Gate = { unlock.ask(unlockTitle, x?.name.orEmpty()) }
    // donner la valeur à quelqu'un d'autre (partager, tendre une carte) : l'empreinte aussi
    val giveGate: (Boolean) -> Gate = { pass -> { unlock.ask(giveTitle, res.getString(if (pass) R.string.vault_unlock_pass else R.string.vault_unlock_share, x?.name.orEmpty())) } }
    val tab = if (route.card.isNotBlank()) VaultEntryViewModel.TAB_SHEET else route.tab
    SectionScaffold(
        topBar = {
            val sub = x?.let {
                listOf(if (it.mine) it.categoryName.ifBlank { stringResource(R.string.vault_uncategorized) } else ofName(firstName(it.ownerName)), VaultWords.kindLabel(it.kind)).filter { s -> s.isNotBlank() }.joinToString(" · ")
            }
            MikaTopBar(title = x?.name ?: "…", nav = BarNav.BACK, subtitle = sub, face = false) {
                if (x != null) {
                    if (x.can.favorite) {
                        BarAction(
                            if (x.favorite) R.drawable.ic_m_star_fill else R.drawable.ic_m_star,
                            stringResource(if (x.favorite) R.string.vault_unfavorite else R.string.vault_favorite_set),
                            vm::favorite,
                            tint = if (x.favorite) states.warn else null,
                        )
                    }
                    if (x.can.edit && route.card.isBlank()) BarAction(R.drawable.ic_m_pen, stringResource(R.string.vault_edit), { shell.navigate(Route.VaultForm(id = x.id)) })
                    BarMenu(entryMenu(x, route, onSheet = { sheet = it }, onTab = { shell.replace(route.copy(tab = it)) }, onDropCard = { vm.dropCard(route.card) }))
                }
            }
        },
        floatingActionButton = {
            if (x != null && tab == VaultEntryViewModel.TAB_SHARES && x.can.share) {
                ExtendedFloatingActionButton(
                    onClick = {
                        vm.loadPeople()
                        sheet = "partager"
                    },
                    icon = { MIcon(R.drawable.ic_m_user_plus, null) },
                    text = { Text(stringResource(R.string.vault_share)) },
                )
            }
        },
    ) { modifier ->
        Column(modifier) {
            InsecureNote(vm.insecure)
            if (route.card.isBlank()) {
                val counts = x?.counts
                val tabs = listOf(
                    VaultEntryViewModel.TAB_SHEET to (stringResource(R.string.vault_tab_sheet) to 0),
                    VaultEntryViewModel.TAB_SHARES to (stringResource(R.string.vault_tab_shares) to (counts?.shares ?: 0)),
                    VaultEntryViewModel.TAB_HISTORY to (stringResource(R.string.vault_tab_history) to (counts?.history ?: 0)),
                )
                PrimaryTabRow(selectedTabIndex = tabs.indexOfFirst { it.first == tab }.coerceAtLeast(0)) {
                    for ((k, v) in tabs) {
                        val (label, n) = v
                        Tab(
                            selected = k == tab,
                            onClick = { if (k != tab) shell.replace(route.copy(tab = k)) },
                            selectedContentColor = MaterialTheme.colorScheme.primary,
                            unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                            text = {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(label, maxLines = 1)
                                if (n > 0) {
                                    Spacer(Modifier.width(6.dp))
                                    Badge(containerColor = MaterialTheme.colorScheme.secondaryContainer, contentColor = MaterialTheme.colorScheme.onSecondaryContainer) { Text("$n") }
                                }
                            }
                        })
                    }
                }
            }
            LoadBox(vm.entry, onRetry = vm::retry) { e ->
                when (tab) {
                    VaultEntryViewModel.TAB_SHARES -> SharesTab(vm, e, giveGate(false), onCategory = { shell.navigate(Route.VaultCategory(it)) })
                    VaultEntryViewModel.TAB_HISTORY -> HistoryTab(vm, e)
                    else -> SheetTab(vm, e, route, gate, onSheet = { sheet = it }, onTab = { shell.replace(route.copy(tab = it)) })
                }
            }
        }
    }
    val e = x ?: return
    val s = vm.summary
    when (sheet) {
        "versions" -> VersionsSheet(vm, e, gate, onDismiss = { sheet = "" })
        "deplacer" -> if (s != null) MoveSheet(s, e.category, onDismiss = { sheet = "" }) { id ->
            val into = s.categories.firstOrNull { it.id == id }?.name.orEmpty()
            vm.move(id) { unlock.ask(giveTitle, res.getString(R.string.vault_unlock_move, e.name, into)) }
            sheet = ""
        }
        "partager", "passer" -> ShareSheet(e.name, vm.people, s?.cardHours ?: 24, pass = sheet == "passer", onDismiss = { sheet = "" }) { person, how ->
            vm.share(person, how, giveGate(how == HOW_CARD))
            sheet = ""
        }
        "supprimer" -> ConfirmDialog(
            title = stringResource(R.string.vault_delete_title, e.name),
            text = stringResource(R.string.vault_delete_text),
            confirm = stringResource(R.string.vault_delete),
            danger = true,
            onConfirm = {
                sheet = ""
                vm.delete()
            },
            onDismiss = { sheet = "" },
        )
    }
    LaunchedEffect(sheet) { if (sheet == "passer") vm.loadPeople() }
}

/** ⋮ d'une entrée : ce que tu peux en faire ; une entrée reçue mène à ses partages (« Ne plus la recevoir ») ; une carte
 *  se retire. */
@Composable
private fun entryMenu(x: VaultEntry, route: Route.VaultEntry, onSheet: (String) -> Unit, onTab: (String) -> Unit, onDropCard: () -> Unit): List<MenuEntry> = buildList {
    if (route.card.isNotBlank()) {
        add(MenuEntry(stringResource(R.string.vault_card_drop), R.drawable.ic_m_x, onDropCard))
        return@buildList
    }
    if (x.can.card) add(MenuEntry(stringResource(R.string.vault_menu_pass), R.drawable.ic_m_send) { onSheet("passer") })
    if (x.can.move) add(MenuEntry(stringResource(R.string.vault_menu_move), R.drawable.ic_m_folder) { onSheet("deplacer") })
    if (x.can.versions) add(MenuEntry(stringResource(R.string.vault_menu_versions), R.drawable.ic_m_history) { onSheet("versions") })
    if (x.can.delete) add(MenuEntry(stringResource(R.string.vault_menu_delete), R.drawable.ic_m_trash) { onSheet("supprimer") })
    if (!x.mine && x.can.quit) add(MenuEntry(stringResource(R.string.vault_quit), R.drawable.ic_m_x) { onTab(VaultEntryViewModel.TAB_SHARES) })
}

// ── La fiche ────────────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SheetTab(vm: VaultEntryViewModel, x: VaultEntry, route: Route.VaultEntry, gate: Gate, onSheet: (String) -> Unit, onTab: (String) -> Unit) {
    val shell = LocalShell.current
    val now = rememberNow(1_000L)
    val summary = vm.summary
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) {
        // ce qui la marque
        val tags = sheetTags(x, vm.shares.valueOrNull, summary, now)
        if (tags.isNotEmpty()) {
            FlowRow(Modifier.padding(start = 16.dp, end = 16.dp, top = 14.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                for (t in tags) {
                    Box(if (t.shares) Modifier.clip(RoundedCornerShape(6.dp)).clickable { onTab(VaultEntryViewModel.TAB_SHARES) } else Modifier) { Tag(t.text, t.tone, t.icon) }
                }
            }
        }
        Alerts(x, vm, onEdit = { generate, totp -> shell.navigate(Route.VaultForm(id = x.id, generate = generate, totp = totp)) }, onOpen = { shell.navigate(Route.VaultEntry(id = it, view = route.view)) })
        Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceContainerLow, modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp)) {
            Column {
                var first = true
                fun sep(): Boolean = !first.also { first = false }
                if (x.kind == VaultKinds.LOGIN && x.login.isNotBlank()) {
                    if (sep()) SetDivider()
                    // l'identifiant est dans la fiche, en clair : le copier ne demande pas l'empreinte
                    ValueRow(stringResource(R.string.vault_login), actions = {
                        IconButton(onClick = { vm.copyPlain(x.login) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_login)) }
                    }) {
                        Text(x.login, style = MaterialTheme.typography.bodyLarge)
                    }
                }
                if (x.kind == VaultKinds.SSH) {
                    if (sep()) SetDivider()
                    SshKeyRows(x)
                }
                if (x.hasSecret && x.kind != VaultKinds.NOTE && x.kind != VaultKinds.SSH && x.can.reveal) {
                    if (sep()) SetDivider()
                    SecretRow(VaultWords.valueLabel(x.kind), vm.shownValue(OpenPart.SECRET), onReveal = { vm.reveal(OpenPart.Secret, gate) }, onCopy = { vm.copy(OpenPart.Secret, gate) }) {
                        Strength(x, now, onVersions = if (x.can.versions) ({ onSheet("versions") }) else null)
                    }
                }
                if (x.hasTotp && x.can.code) {
                    if (sep()) SetDivider()
                    CodeRow(vm.shownCode(), onShow = { vm.showCode(gate) }, onCopy = { vm.copyCode(gate) })
                }
                // une entrée de « Serveurs » sert des machines, pas des sites : sa ligne de sites seulement si elle en a
                if (x.kind != VaultKinds.NOTE && x.kind != VaultKinds.SSH && x.card?.code != true && (x.sites.isNotEmpty() || !ServersForms.inServers(x))) {
                    if (sep()) SetDivider()
                    SitesRow(x.sites)
                }
                for (f in x.fields) {
                    if (sep()) SetDivider()
                    FieldRowView(f, vm, gate)
                }
                if (x.kind == VaultKinds.NOTE && x.hasSecret && x.can.reveal) {
                    if (sep()) SetDivider()
                    NoteRow(stringResource(R.string.vault_note), vm.shownValue(OpenPart.SECRET), sealedHint = DOTS, onReveal = { vm.reveal(OpenPart.Secret, gate) }, onCopy = { vm.copy(OpenPart.Secret, gate) })
                } else if (x.hasNotes && x.can.notes) {
                    if (sep()) SetDivider()
                    NoteRow(stringResource(R.string.vault_notes), vm.shownValue(OpenPart.NOTES), sealedHint = stringResource(R.string.vault_notes_sealed), onReveal = { vm.reveal(OpenPart.Notes, gate) }, onCopy = null)
                }
            }
        }
        Spacer(Modifier.padding(top = 16.dp))
        MikaBox(stringResource(R.string.vault_for_mika), Modifier.padding(horizontal = 16.dp)) {
            val l = VaultWords.level(x.level)
            val servers = ServersForms.inServers(x)
            if (x.mine) {
                LevelTiles(x.level, onPick = vm::level, enabled = x.can.level && !vm.busy)
                // « Serveurs » (ADR 0332) : son niveau ne règle qu'une référence ⟦coffre:…⟧ qu'elle écrirait
                Text(if (servers) ServersForms.refSays(x.level) else l.says, style = MaterialTheme.typography.bodyMedium)
                if (servers) Text(stringResource(R.string.vault_servers_level_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            } else {
                val who = firstName(x.ownerName).ifBlank { stringResource(R.string.vault_owner) }
                Text(stringResource(R.string.vault_level_by, who, l.label) + " " + l.says, style = MaterialTheme.typography.bodyMedium)
                Text(stringResource(R.string.vault_level_by_note, who), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Text(
            if (x.mine) stringResource(R.string.vault_meta, VaultWords.shortDate(x.created, now), VaultWords.shortDate(x.updated, now)) else stringResource(R.string.vault_meta_other, VaultWords.shortDate(x.updated, now)),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 28.dp, vertical = 12.dp),
        )
    }
}

internal data class SheetTagView(val text: String, val tone: Tone, val icon: Int?, val shares: Boolean = false)

/** Ce qui marque une entrée : de qui elle vient (un partage, une carte), à qui tu la partages, 2FA, sa santé. */
@Composable
private fun sheetTags(x: VaultEntry, shares: EntryShares?, s: VaultSummary?, now: Long): List<SheetTagView> = buildList {
    if (!x.mine) {
        val who = firstName(x.ownerName).ifBlank { stringResource(R.string.vault_someone) }
        val card = x.card
        if (card != null) {
            add(SheetTagView(stringResource(if (card.code) R.string.vault_tag_card_code else R.string.vault_tag_card, ofName(who), VaultWords.expiresWords(card.expires, now)), Tone.WARN, R.drawable.ic_m_clock))
        } else {
            add(SheetTagView("${ofName(who)} · ${VaultWords.shareLevelLabel(x.access)}", Tone.INFO, R.drawable.ic_m_users))
        }
    }
    if (x.mine && x.shared) {
        val names = VaultWords.sharedWith(shares, s?.cardHours ?: 24)
        add(SheetTagView(if (names.isNotBlank()) stringResource(R.string.vault_tag_shared_with, names) else stringResource(R.string.vault_tag_shared), Tone.INFO, R.drawable.ic_m_users, shares = true))
    }
    if (x.hasTotp) add(SheetTagView("2FA", Tone.NEUTRAL, R.drawable.ic_m_shield_check))
    for (h in VaultWords.healthOf(x.health)) add(SheetTagView(h.label, if (h.tone == Tone.INFO) Tone.NEUTRAL else h.tone, null))
}

/** Les alertes de santé : la valeur (faible, réutilisée, ancienne) et « Changer le mot de passe » ; le code 2FA possible
 *  et « Ajouter le code 2FA » ; le doublon laissé par un import et « Garder les deux ». */
@Composable
private fun Alerts(x: VaultEntry, vm: VaultEntryViewModel, onEdit: (generate: Boolean, totp: Boolean) -> Unit, onOpen: (Int) -> Unit) {
    if (!x.mine) return
    val flags = VaultWords.healthOf(x.health)
    val value = flags.filter { it.code in VaultWords.VALUE_FLAGS }
    if (value.isNotEmpty()) {
        val danger = value.any { it.code == "faible" }
        AlertBox(if (danger) Tone.DANGER else Tone.WARN, R.drawable.ic_m_alert) {
            for (h in value) {
                val also = if (h.code == "reutilise" && x.reusedWith.isNotEmpty()) " " + stringResource(R.string.vault_also, x.reusedWith.joinToString(", ") { either("« ${it.name} »", "“${it.name}”") }) else ""
                Text("${h.label}. ${h.says}$also", style = MaterialTheme.typography.bodyMedium)
            }
            if (x.can.edit) {
                TextButton(onClick = { onEdit(true, false) }) {
                    MIcon(R.drawable.ic_m_refresh, null, size = 16.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.vault_change_password))
                }
            }
        }
    }
    if (flags.any { it.code == "2fa" }) {
        AlertBox(Tone.INFO, R.drawable.ic_m_shield_check) {
            val h = VaultWords.health("2fa")!!
            Text("${h.label}. ${h.says}", style = MaterialTheme.typography.bodyMedium)
            if (x.can.edit) {
                TextButton(onClick = { onEdit(false, true) }) {
                    MIcon(R.drawable.ic_m_plus, null, size = 16.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.vault_add_totp))
                }
            }
        }
    }
    val twin = x.twin
    if (flags.any { it.code == "doublon" } && twin != null) {
        AlertBox(Tone.WARN, R.drawable.ic_m_copy) {
            Text(stringResource(R.string.vault_twin, twin.name), style = MaterialTheme.typography.bodyMedium)
            Row {
                TextButton(onClick = { onOpen(twin.id) }) { Text(stringResource(R.string.vault_twin_open)) }
                TextButton(onClick = vm::keepTwin) { Text(stringResource(R.string.vault_twin_keep)) }
            }
        }
    }
}

@Composable
private fun AlertBox(tone: Tone, icon: Int, content: @Composable () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val (bg, fg) = when (tone) {
        Tone.DANGER -> scheme.errorContainer to scheme.error
        Tone.WARN -> states.warnContainer to states.warn
        else -> scheme.surfaceContainerLow to scheme.primary
    }
    Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 10.dp).clip(RoundedCornerShape(16.dp)).background(bg).padding(start = 14.dp, end = 12.dp, top = 12.dp, bottom = 4.dp)) {
        MIcon(icon, null, size = 20.dp, tint = fg)
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) { content() }
    }
}

/** Une rangée de la fiche (`.cf-r`) : le libellé au-dessus de la valeur, les gestes au bout, comme Google. */
@Composable
internal fun ValueRow(label: String, actions: @Composable () -> Unit = {}, value: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).padding(start = 16.dp, end = 2.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            value()
        }
        Row(verticalAlignment = Alignment.CenterVertically) { actions() }
    }
}

@Composable
private fun SecretRow(label: String, shown: String?, onReveal: () -> Unit, onCopy: () -> Unit, under: @Composable () -> Unit) {
    ValueRow(label, actions = {
        IconButton(onClick = onReveal) { MIcon(if (shown != null) R.drawable.ic_m_eye_off else R.drawable.ic_m_eye, stringResource(if (shown != null) R.string.vault_hide else R.string.vault_reveal)) }
        IconButton(onClick = onCopy) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_value, label.lowercase())) }
    }) {
        if (shown != null) {
            Text(colored(shown), fontFamily = FontFamily.Monospace, fontSize = 15.sp)
        } else {
            Text(DOTS, fontFamily = FontFamily.Monospace, fontSize = 15.sp, letterSpacing = 2.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        under()
    }
}

/** Sa force, quand elle a changé, ses versions précédentes (un lien vers leur feuille). */
@Composable
private fun Strength(x: VaultEntry, now: Long, onVersions: (() -> Unit)?) {
    val st = VaultWords.strength(x.strength)
    Row(Modifier.padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        if (st != null) {
            StrengthBar(st.tone, st.percent)
            Spacer(Modifier.width(8.dp))
        }
        Column {
            val changed = listOfNotNull(st?.label, x.changed.takeIf { it > 0 }?.let { stringResource(R.string.vault_changed, VaultWords.since(it, now)) }).joinToString(" · ")
            if (changed.isNotBlank()) Text(changed, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (x.versions > 0 && onVersions != null) {
                Text(
                    androidx.compose.ui.res.pluralStringResource(R.plurals.vault_versions, x.versions, x.versions),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.Medium,
                    modifier = Modifier.clickable(onClick = onVersions),
                )
            }
        }
    }
}

/** Le code 2FA : « Afficher le code » (une ouverture comptée et inscrite), puis le code et son anneau jusqu'à la fin de
 *  sa période ; Copier. */
@Composable
private fun CodeRow(code: fr.qwartz.mika.data.moi.vault.ShownCode?, onShow: () -> Unit, onCopy: () -> Unit) {
    ValueRow(stringResource(R.string.vault_totp), actions = {
        if (code != null) TotpRing(code.share, code.remaining)
        IconButton(onClick = onCopy) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_code)) }
    }) {
        if (code != null) {
            TotpText(code.code)
        } else {
            FilledTonalButton(onClick = onShow, modifier = Modifier.padding(top = 2.dp)) {
                MIcon(R.drawable.ic_m_shield_check, null, size = 16.dp)
                Spacer(Modifier.width(6.dp))
                Text(stringResource(R.string.vault_show_code))
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SitesRow(sites: List<String>) {
    val context = LocalContext.current
    ValueRow(stringResource(R.string.vault_sites)) {
        if (sites.isEmpty()) {
            Text(stringResource(R.string.vault_sites_none), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            FlowRow(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                for (s in sites) {
                    OutlineChip(s, R.drawable.ic_m_globe) {
                        try {
                            context.startActivity(Intent(Intent.ACTION_VIEW, VaultWords.siteUrl(s).toUri()))
                        } catch (_: android.content.ActivityNotFoundException) {
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FieldRowView(f: VaultField, vm: VaultEntryViewModel, gate: Gate) {
    if (!f.sealed) {
        ValueRow(f.name, actions = {
            IconButton(onClick = { vm.copyPlain(f.value) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_value, f.name)) }
        }) { Text(f.value, fontFamily = FontFamily.Monospace, fontSize = 15.sp) }
        return
    }
    val part = OpenPart.field(f.id)
    val shown = vm.shownValue("field:${f.id}")
    ValueRow(f.name, actions = {
        IconButton(onClick = { vm.reveal(part, gate) }) { MIcon(if (shown != null) R.drawable.ic_m_eye_off else R.drawable.ic_m_eye, stringResource(if (shown != null) R.string.vault_hide else R.string.vault_reveal)) }
        IconButton(onClick = { vm.copy(part, gate) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_value, f.name)) }
    }) {
        if (shown != null) Text(colored(shown), fontFamily = FontFamily.Monospace, fontSize = 15.sp)
        else Text("••••", fontFamily = FontFamily.Monospace, fontSize = 15.sp, letterSpacing = 2.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun NoteRow(label: String, shown: String?, sealedHint: String, onReveal: () -> Unit, onCopy: (() -> Unit)?) {
    ValueRow(label, actions = {
        IconButton(onClick = onReveal) { MIcon(if (shown != null) R.drawable.ic_m_eye_off else R.drawable.ic_m_eye, stringResource(if (shown != null) R.string.vault_hide else R.string.vault_reveal)) }
        if (onCopy != null) IconButton(onClick = onCopy) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_value, label.lowercase())) }
    }) {
        if (shown != null) Text(shown, style = MaterialTheme.typography.bodyLarge)
        else Text(sealedHint, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

// ── Les partages ────────────────────────────────────────────────────────

@Composable
private fun SharesTab(vm: VaultEntryViewModel, x: VaultEntry, gate: Gate, onCategory: (Int) -> Unit) {
    LoadBox(vm.shares, onRetry = { vm.retryTab(VaultEntryViewModel.TAB_SHARES) }) { s ->
        val now = rememberNow()
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 96.dp)) {
            if (!s.mine) {
                ReceivedShares(vm, s, x)
                return@Column
            }
            SetHead(stringResource(R.string.vault_shared_with_head))
            if (s.shares.isEmpty()) {
                Muted(stringResource(R.string.vault_shared_nobody))
            } else {
                SetGroup {
                    s.shares.forEachIndexed { i, sh ->
                        if (i > 0) SetDivider()
                        PersonLine(sh.name, sh.person, if (sh.category != null) stringResource(R.string.vault_share_via_category, VaultWords.shareLevelLabel(sh.level), sh.category.name) else stringResource(R.string.vault_share_direct, VaultWords.shareLevelLabel(sh.level))) {
                            if (sh.category != null) {
                                TextButton(onClick = { onCategory(sh.category.id) }) { Text(stringResource(R.string.vault_category_settle)) }
                            } else {
                                ShareLevelMenu(sh.level, enabled = !vm.busy) { vm.setShare(sh.person, it, gate) }
                            }
                        }
                    }
                }
            }
            SetHead(stringResource(R.string.vault_cards_head))
            if (s.cards.isEmpty()) {
                Muted(stringResource(R.string.vault_cards_none))
            } else {
                SetGroup {
                    s.cards.forEachIndexed { i, c ->
                        if (i > 0) SetDivider()
                        PersonLine(c.name, c.person, listOfNotNull(
                            c.created.takeIf { it > 0 }?.let { stringResource(R.string.vault_card_given, VaultWords.shortDate(it, now)) },
                            if (c.code) stringResource(R.string.vault_card_code_only) else null,
                            VaultWords.expiresWords(c.expires, now),
                        ).joinToString(" · ")) {
                            TextButton(onClick = { vm.dropCard(c.ref) }, enabled = !vm.busy) { Text(stringResource(R.string.vault_remove), color = MaterialTheme.colorScheme.error) }
                        }
                    }
                }
            }
            if (s.links.isNotEmpty()) {
                SetHead(stringResource(R.string.vault_links_head))
                SetGroup {
                    s.links.forEachIndexed { i, l ->
                        if (i > 0) SetDivider()
                        Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                            Box(Modifier.size(40.dp).clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh), contentAlignment = Alignment.Center) {
                                MIcon(if (l.kind == "mcp") R.drawable.ic_m_server else R.drawable.ic_m_apps, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Spacer(Modifier.width(16.dp))
                            Column(Modifier.weight(1f)) {
                                Text(l.name, style = MaterialTheme.typography.bodyLarge)
                                Text(VaultWords.linkSays(l, now), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            TextButton(onClick = { vm.dropLink(l.id) }, enabled = !vm.busy) { Text(stringResource(R.string.vault_remove), color = MaterialTheme.colorScheme.error) }
                        }
                    }
                }
            }
            Column(Modifier.padding(horizontal = 16.dp, vertical = 18.dp)) {
                NoteBox(stringResource(R.string.vault_shares_help, vm.summary?.cardHours ?: 24), R.drawable.ic_m_info)
            }
        }
    }
}

@Composable
private fun ReceivedShares(vm: VaultEntryViewModel, s: EntryShares, x: VaultEntry) {
    SetHead(stringResource(R.string.vault_shared_with_you))
    val owner = s.owner
    SetGroup {
        PersonLine(owner?.name ?: x.ownerName, owner?.person ?: x.owner, stringResource(R.string.vault_owner_shares)) {
            Tag(VaultWords.shareLevelLabel(s.level), Tone.INFO)
        }
    }
    Muted(VaultWords.receivedSays(owner?.name ?: x.ownerName, s.level))
    for (r in s.received) {
        Box(Modifier.padding(horizontal = 16.dp, vertical = 6.dp)) {
            OutlinedButton(onClick = { vm.quit(r.id) }, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
                MIcon(R.drawable.ic_m_x, null, size = 18.dp, tint = MaterialTheme.colorScheme.error)
                Spacer(Modifier.width(8.dp))
                Text(
                    if (r.category != null) stringResource(R.string.vault_quit_category, r.category.name) else stringResource(R.string.vault_quit),
                    color = MaterialTheme.colorScheme.error,
                )
            }
        }
    }
}

@Composable
private fun Muted(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 28.dp, vertical = 4.dp))
}

@Composable
private fun PersonLine(name: String, key: String, sub: String, trailing: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 6.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        PersonAvatar(name, key)
        Spacer(Modifier.width(16.dp))
        Column(Modifier.weight(1f)) {
            Text(name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(sub, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        trailing()
    }
}

/** Le niveau d'un partage direct : Utiliser ▾ — Utiliser, Modifier, Retirer. */
@Composable
private fun ShareLevelMenu(level: String, enabled: Boolean, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        TextButton(onClick = { open = true }, enabled = enabled) {
            Text(VaultWords.shareLevelLabel(level))
            MIcon(R.drawable.ic_m_chev_down, null, size = 16.dp)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            DropdownMenuItem(text = { Text(stringResource(R.string.vault_share_use)) }, leadingIcon = { MIcon(R.drawable.ic_m_users, null, size = 20.dp) }, onClick = { open = false; onPick(VaultAccess.USE) })
            DropdownMenuItem(text = { Text(stringResource(R.string.vault_share_edit)) }, leadingIcon = { MIcon(R.drawable.ic_m_pen, null, size = 20.dp) }, onClick = { open = false; onPick(VaultAccess.EDIT) })
            HorizontalDivider()
            DropdownMenuItem(text = { Text(stringResource(R.string.vault_remove), color = MaterialTheme.colorScheme.error) }, leadingIcon = { MIcon(R.drawable.ic_m_x, null, size = 20.dp, tint = MaterialTheme.colorScheme.error) }, onClick = { open = false; onPick("") })
        }
    }
}

// ── L'historique ────────────────────────────────────────────────────────

@Composable
private fun HistoryTab(vm: VaultEntryViewModel, x: VaultEntry) {
    val now = rememberNow()
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((code, label) in VaultWords.HISTORY_FILTERS) {
                val on = vm.historyFilter == code
                val pink = code == "elle"
                FilterChip(
                    selected = on,
                    onClick = { vm.filterHistory(code) },
                    label = { Text(label, color = if (pink && !on) mika.accent else androidx.compose.ui.graphics.Color.Unspecified) },
                    leadingIcon = if (on) ({ MIcon(R.drawable.ic_m_check, null, size = 18.dp) }) else null,
                    border = if (pink && !on) FilterChipDefaults.filterChipBorder(enabled = true, selected = false, borderColor = mika.line) else FilterChipDefaults.filterChipBorder(enabled = true, selected = on),
                )
            }
        }
        LoadBox(vm.history, onRetry = { vm.retryTab(VaultEntryViewModel.TAB_HISTORY) }) { h ->
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) {
                if (h.items.isEmpty()) {
                    Column(Modifier.fillMaxWidth().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                        MIcon(R.drawable.ic_m_history, null, size = 32.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(stringResource(R.string.vault_history_empty_title), style = MaterialTheme.typography.titleMedium)
                        Text(stringResource(R.string.vault_history_empty), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                for (line in h.items) HistoryRow(line, x.kind, now)
                if (h.more) {
                    TextButton(onClick = vm::moreHistory, modifier = Modifier.padding(horizontal = 16.dp)) { Text(stringResource(R.string.vault_history_more, h.total - h.items.size)) }
                }
                LockNote(stringResource(R.string.vault_history_foot, VaultWords.keptFor(vm.summary?.historyDays ?: 0)), icon = R.drawable.ic_m_clock)
            }
        }
    }
}

@Composable
private fun HistoryRow(line: HistoryLine, kind: String, now: Long) {
    val scheme = MaterialTheme.colorScheme
    val her = line.whoKind == WhoKinds.HER || line.whoKind == WhoKinds.SERVICE
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.Top) {
        Box(Modifier.padding(top = 2.dp).size(32.dp), contentAlignment = Alignment.Center) {
            when (line.whoKind) {
                WhoKinds.HER -> MikaFace(32.dp)
                WhoKinds.SERVICE -> Box(Modifier.size(32.dp).clip(RoundedCornerShape(16.dp)).background(scheme.surfaceContainerHigh), contentAlignment = Alignment.Center) {
                    MIcon(R.drawable.ic_m_server, null, size = 18.dp, tint = scheme.onSurfaceVariant)
                }
                else -> PersonAvatar(line.whoName.ifBlank { line.who }, line.who, 32.dp)
            }
        }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(VaultWords.historyWhen(line.at, now), style = MaterialTheme.typography.labelSmall, color = scheme.onSurfaceVariant)
            Text(VaultWords.historyText(line, kind), style = MaterialTheme.typography.bodyLarge)
            val who = listOf(VaultWords.whoWords(line), VaultWords.viaWords(line), line.detail.takeIf { line.outcome == "refuse" && line.action != "envoyee" }.orEmpty()).filter { it.isNotBlank() }.joinToString(" · ")
            Text(who, style = MaterialTheme.typography.bodySmall, color = if (her) mika.accent else scheme.onSurfaceVariant)
        }
        VaultWords.outcome(line.outcome)?.let { (tone, word) ->
            Spacer(Modifier.width(8.dp))
            Box(Modifier.padding(top = 18.dp)) { Tag(word, tone) }
        }
    }
}

// ── Les feuilles ────────────────────────────────────────────────────────

/** Les versions précédentes : chacune se révèle (l'empreinte d'abord) ou se restaure. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun VersionsSheet(vm: VaultEntryViewModel, x: VaultEntry, gate: Gate, onDismiss: () -> Unit) {
    val now = rememberNow()
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), properties = SECURE_SHEET) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.vault_versions_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp))
            Text(stringResource(R.string.vault_versions_lede, x.name), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 24.dp, vertical = 6.dp))
            for (v in x.versionsList) {
                val shown = vm.shownValue("version:${v.id}")
                Row(Modifier.fillMaxWidth().padding(start = 24.dp, end = 8.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(40.dp).clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh), contentAlignment = Alignment.Center) {
                        MIcon(R.drawable.ic_m_history, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(stringResource(R.string.vault_version_n, v.number), style = MaterialTheme.typography.bodyLarge)
                        Text(stringResource(R.string.vault_version_replaced, VaultWords.shortDate(v.replacedAt, now)), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (shown != null) Text(colored(shown), fontFamily = FontFamily.Monospace, fontSize = 14.sp)
                    }
                    IconButton(onClick = { vm.reveal(OpenPart.version(v.id), gate) }) {
                        MIcon(if (shown != null) R.drawable.ic_m_eye_off else R.drawable.ic_m_eye, stringResource(if (shown != null) R.string.vault_hide else R.string.vault_reveal))
                    }
                    if (x.can.restore) TextButton(onClick = {
                        vm.restore(v.id)
                        onDismiss()
                    }, enabled = !vm.busy) { Text(stringResource(R.string.vault_restore)) }
                }
            }
            Text(stringResource(R.string.vault_versions_foot), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
        }
    }
}

/** Déplacer vers… une de tes catégories (ce que Mika en fait), ou hors catégorie. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MoveSheet(s: VaultSummary, current: Int, onDismiss: () -> Unit, onPick: (Int) -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.vault_move_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            for (c in s.categories) {
                CategoryLine(c, c.id == current) { onPick(c.id) }
            }
            CategoryLine(null, current == 0) { onPick(0) }
        }
    }
}

@Composable
internal fun CategoryLine(c: fr.qwartz.mika.data.moi.vault.VaultCategory?, selected: Boolean, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Surface(onClick = onClick, color = if (selected) scheme.secondaryContainer else androidx.compose.ui.graphics.Color.Transparent, modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(horizontal = 24.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            CategoryTile(c, 36.dp)
            Spacer(Modifier.width(16.dp))
            Column(Modifier.weight(1f)) {
                Text(c?.name ?: stringResource(R.string.vault_uncategorized), style = MaterialTheme.typography.bodyLarge)
                Text(
                    if (c != null) stringResource(R.string.vault_mika_level, VaultWords.level(c.level).label) else stringResource(R.string.vault_uncategorized_says),
                    style = MaterialTheme.typography.bodySmall,
                    color = scheme.onSurfaceVariant,
                )
            }
            if (selected) MIcon(R.drawable.ic_m_check, null, tint = scheme.primary)
        }
    }
}
