package fr.qwartz.mika.ui.vault

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.vault.VaultCategory
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultLevels
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultViews
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.servers.GenerateKeySheet
import fr.qwartz.mika.ui.servers.ImportKeySheet
import fr.qwartz.mika.ui.shell.BarMenu
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.CountPill
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.ListHead
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MenuEntry
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.states

/**
 * Le Coffre, la rubrique du tiroir après Contacts (ADR 0329, la maquette validée `ecrans/coffre.js`) : chercher ; Tout,
 * Favoris et chaque catégorie en puces, à sa couleur ; toucher le titre ouvre la feuille de tout le coffre (chaque
 * catégorie avec ce que Mika peut en faire et avec qui elle est partagée, Partagées avec moi, Que tu partages, À revoir) ;
 * en tête de Tout, À revoir et Partagées avec moi, chacune sa page ; ⋮ porte Générer, Importer, Nouvelle catégorie,
 * Trier ; le bouton flottant, Nouvelle entrée. Une ligne : la pastille de sa catégorie, le nom, l'identifiant ; au bout,
 * à revoir, code 2FA, partagée, et ce que Mika en fait quand ce n'est pas « Le connaît » (rose quand elle s'en sert).
 *
 * Toutes ses pages refusent les captures d'écran (FLAG_SECURE, la décision de l'utilisateur).
 */
@Composable
fun VaultScreen(graph: AppGraph, route: Route.Vault, nav: BarNav) {
    SecureWindow()
    val shell = LocalShell.current
    val session = rememberSessionKey(graph)
    val page = route.view in VaultWords.PAGES
    val vm: VaultListViewModel = viewModel(key = "vault.list|${if (page) "page" else "main"}|$session") { VaultListViewModel(VaultDeps(graph)) }
    LaunchedEffect(vm, route.view) { vm.show(route.view) }
    val words = rememberVaultWords()
    LaunchedEffect(vm) { vm.said.collect { shell.toast(words(it)) } }
    FollowLive(graph.live, VAULT_TOPICS, vm, onShown = { vm.resume() }) { vm.onLive(it) }
    var sheet by rememberSaveable { mutableStateOf("") }
    val summary = vm.summary.valueOrNull
    val categories = summary?.categories.orEmpty()
    val title = VaultWords.viewTitle(vm.view, categories)
    val count = vm.listing.valueOrNull?.total ?: summary?.let { VaultWords.countOf(vm.view, it) } ?: 0
    val open = { v: String ->
        sheet = ""
        when {
            v in VaultWords.PAGES -> shell.navigate(Route.Vault(v))
            page -> shell.back()
            else -> shell.replace(Route.Vault(v))
        }
    }
    SectionScaffold(
        topBar = {
            if (page) {
                MikaTopBar(title = title, nav = BarNav.BACK, subtitle = VaultWords.entries(count))
            } else {
                MikaTopBar(
                    title = stringResource(R.string.nav_vault),
                    nav = nav,
                    subtitle = "$title · ${VaultWords.entries(count)}",
                    onTitle = { sheet = "vues" },
                    titleDescription = stringResource(R.string.vault_views_open),
                ) {
                    BarMenu(
                        listOf(
                            MenuEntry(stringResource(R.string.vault_menu_generate), R.drawable.ic_m_refresh) { sheet = "generer" },
                            MenuEntry(stringResource(R.string.vault_menu_import), R.drawable.ic_m_upload) { shell.navigate(Route.VaultImport) },
                            MenuEntry(stringResource(R.string.vault_menu_category), R.drawable.ic_m_folder) { shell.navigate(Route.VaultCategory(0)) },
                            // une clé SSH ne se tape pas (ADR 0332) : elle se génère ou s'importe
                            MenuEntry(stringResource(R.string.sv_key_generate), R.drawable.ic_m_terminal) { sheet = "ssh-generer" },
                            MenuEntry(stringResource(R.string.sv_key_import), R.drawable.ic_m_upload) { sheet = "ssh-importer" },
                            MenuEntry(
                                stringResource(if (vm.sort == VaultViews.SORT_NAME) R.string.vault_menu_sort_name else R.string.vault_menu_sort_date),
                                R.drawable.ic_m_sort,
                            ) { sheet = "tri" },
                        ),
                    )
                }
            }
        },
        floatingActionButton = {
            if (!page) {
                ExtendedFloatingActionButton(
                    onClick = { shell.navigate(Route.VaultForm(category = VaultWords.categoryOf(vm.view) ?: -1)) },
                    icon = { MIcon(R.drawable.ic_m_plus, null) },
                    text = { Text(stringResource(R.string.vault_new_entry)) },
                )
            }
        },
    ) { modifier ->
        Column(modifier) {
            InsecureNote(vm.deps.insecure(summary))
            VaultSearchField(vm.query, vm::search)
            if (!page && summary != null) ViewChips(vm.view, summary, open)
            // la catégorie « Serveurs » (ADR 0332) : sous ses puces, Générer une clé SSH et Importer
            val shownCategory = VaultWords.categoryOf(vm.view)?.let { id -> categories.firstOrNull { it.id == id } }
            if (!page && shownCategory != null && shownCategory.name.trim().equals(ServersForms.SERVERS_CATEGORY, ignoreCase = true)) {
                ServersCategoryKeys(secure = !vm.deps.insecure(summary), onGenerate = { sheet = "ssh-generer" }, onImport = { sheet = "ssh-importer" })
            }
            PullToRefreshBox(isRefreshing = vm.refreshing, onRefresh = vm::pull, modifier = Modifier.fillMaxSize()) {
                LoadBox(vm.listing, onRetry = vm::retry) { listing ->
                    VaultList(vm, listing, summary, page, onOpen = { x ->
                        val card = x.card?.ref.orEmpty()
                        shell.navigate(Route.VaultEntry(id = x.id, card = card, view = vm.view))
                    }, onPage = open, onCategory = { shell.navigate(Route.VaultCategory(it)) })
                }
            }
        }
    }
    when (sheet) {
        "vues" -> if (summary != null) ViewsSheet(summary, vm.view, onDismiss = { sheet = "" }, onOpen = open, onNewCategory = {
            sheet = ""
            shell.navigate(Route.VaultCategory(0))
        })
        "tri" -> SortSheet(vm.sort, onDismiss = { sheet = "" }) {
            vm.sortBy(it)
            sheet = ""
        }
        "generer" -> GeneratorSheet(vm.deps, summary, onUse = null, onDismiss = { sheet = "" })
        "ssh-generer" -> GenerateKeySheet(graph, secure = !vm.deps.insecure(summary), onDismiss = { sheet = "" })
        "ssh-importer" -> ImportKeySheet(graph, secure = !vm.deps.insecure(summary), onDismiss = { sheet = "" })
    }
}

/** Le champ de la recherche (`.cx-search`). */
@Composable
internal fun VaultSearchField(query: String, onQuery: (String) -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val label = stringResource(R.string.vault_search_label)
    Surface(
        shape = RoundedCornerShape(28.dp),
        color = scheme.surfaceContainerHigh,
        modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 2.dp).height(48.dp),
    ) {
        Row(Modifier.padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            MIcon(R.drawable.ic_m_search, null, size = 20.dp, tint = scheme.onSurfaceVariant)
            Spacer(Modifier.width(10.dp))
            BasicTextField(
                value = query,
                onValueChange = onQuery,
                singleLine = true,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                textStyle = TextStyle(color = scheme.onSurface, fontSize = 16.sp),
                cursorBrush = SolidColor(scheme.primary),
                modifier = Modifier.weight(1f).semantics { contentDescription = label },
                decorationBox = { inner ->
                    Box(contentAlignment = Alignment.CenterStart) {
                        if (query.isEmpty()) Text(stringResource(R.string.vault_search_hint), color = scheme.onSurfaceVariant, fontSize = 16.sp, maxLines = 1)
                        inner()
                    }
                },
            )
            if (query.isNotEmpty()) {
                IconButton(onClick = { onQuery("") }) { MIcon(R.drawable.ic_m_x, stringResource(R.string.vault_search_clear), size = 20.dp) }
            } else {
                Spacer(Modifier.width(12.dp))
            }
        }
    }
}

/** Tout, Favoris, puis chaque catégorie à sa couleur (et Hors catégorie quand il y en a) : passer de l'une à l'autre
 *  au pouce. */
@Composable
private fun ViewChips(view: String, s: VaultSummary, onOpen: (String) -> Unit) {
    val views = buildList {
        add(Triple(VaultViews.ALL, either("Tout", "All"), null as VaultCategory?))
        add(Triple(VaultViews.FAVORITES, either("Favoris", "Favourites"), null))
        for (c in s.categories) add(Triple(VaultWords.viewOf(c.id), c.name, c))
        if (s.counts.uncategorized > 0) add(Triple(VaultWords.viewOf(0), either("Hors catégorie", "No category"), null))
    }
    // la puce choisie reste à l'écran (une catégorie ouverte depuis la feuille, loin à droite)
    val state = rememberLazyListState()
    val chosen = views.indexOfFirst { it.first == view }
    LaunchedEffect(chosen) { if (chosen > 0) state.animateScrollToItem(chosen) }
    LazyRow(
        Modifier.fillMaxWidth(),
        state = state,
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        items(views, key = { it.first }) { (v, label, c) ->
            val on = view == v
            FilterChip(
                selected = on,
                onClick = { onOpen(v) },
                label = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(label)
                        Spacer(Modifier.width(6.dp))
                        Text("${VaultWords.countOf(v, s)}", style = MaterialTheme.typography.labelSmall)
                    }
                },
                leadingIcon = when {
                    on -> {
                        { MIcon(R.drawable.ic_m_check, null, size = 18.dp) }
                    }
                    v == VaultViews.FAVORITES -> {
                        { MIcon(R.drawable.ic_m_star, null, size = 16.dp) }
                    }
                    c != null -> {
                        { CategoryDot(c.color) }
                    }
                    else -> null
                },
            )
        }
    }
}

@Composable
private fun VaultList(
    vm: VaultListViewModel,
    listing: VaultListing,
    summary: VaultSummary?,
    page: Boolean,
    onOpen: (VaultEntry) -> Unit,
    onPage: (String) -> Unit,
    onCategory: (Int) -> Unit,
) {
    LazyColumn(Modifier.fillMaxSize()) {
        val plain = listing.q.isBlank()
        if (listing.view == VaultViews.ALL && plain && summary != null) {
            item(key = "raccourcis") { Shortcuts(summary, vm.received, onPage) }
        }
        val cat = VaultWords.categoryOf(listing.view)
        if (cat != null && summary != null) {
            item(key = "bandeau") { CategoryStrip(summary.categories.firstOrNull { it.id == cat }, cat, onCategory) }
        }
        if (listing.view == VaultViews.HEALTH) {
            healthBody(listing.items, onOpen)
        } else {
            if (listing.view == VaultViews.ALL && plain && listing.items.isNotEmpty()) {
                item(key = "tete") {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        ListHead(stringResource(if (vm.sort == VaultViews.SORT_NAME) R.string.vault_list_by_name else R.string.vault_list_by_date))
                        CountPill(listing.total)
                    }
                }
            }
            if (listing.items.isEmpty()) item(key = "vide") { EmptyList(listing.q) }
            items(listing.items, key = { "r" + rowKey(it) }) { x -> EntryRow(x, VaultWords.subtitle(x)) { onOpen(x) } }
        }
        if (listing.items.size < listing.total) {
            item(key = "suite") {
                Box(Modifier.fillMaxWidth().padding(16.dp), contentAlignment = Alignment.Center) {
                    if (vm.moreError.isNotEmpty()) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Text(vm.moreError, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
                            Spacer(Modifier.height(8.dp))
                            FilledTonalButton(onClick = vm::more) { Text(stringResource(R.string.retry)) }
                        }
                    } else {
                        CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
                        LaunchedEffect(listing.items.size, listing.view, listing.q) { vm.more() }
                    }
                }
            }
        }
        item(key = "pied") { LockNote(stringResource(R.string.vault_list_foot)) }
        if (!page) item(key = "fin") { Spacer(Modifier.height(88.dp)) }
    }
}

/** En tête de Tout : À revoir (comme le bilan du gestionnaire de Google) et Partagées avec moi, chacune sa page. */
@Composable
private fun Shortcuts(s: VaultSummary, received: List<VaultEntry>, onPage: (String) -> Unit) {
    val review = s.counts.review
    val detail = VaultWords.reviewDetail(s.health)
    Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceContainerLow, modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp)) {
        Column {
            ShortcutRow(
                R.drawable.ic_m_shield_check, true, stringResource(R.string.vault_view_health),
                if (review == 0) stringResource(R.string.vault_review_none) else listOf(VaultWords.entries(review), detail).filter { it.isNotBlank() }.joinToString(" · "),
            ) { onPage(VaultViews.HEALTH) }
            if (s.counts.received > 0) {
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
                ShortcutRow(
                    R.drawable.ic_m_users, false, stringResource(R.string.vault_view_received),
                    listOf(VaultWords.entries(s.counts.received), VaultWords.fromWhom(received)).filter { it.isNotBlank() }.joinToString(" · "),
                ) { onPage(VaultViews.RECEIVED) }
            }
        }
    }
}

@Composable
private fun ShortcutRow(icon: Int, warn: Boolean, title: String, sub: String, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 14.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(
            Modifier.size(40.dp).clip(RoundedCornerShape(12.dp)).background(if (warn) states.warnContainer else scheme.surfaceContainerHigh),
            contentAlignment = Alignment.Center,
        ) { MIcon(icon, null, size = 22.dp, tint = if (warn) states.warn else scheme.onSurfaceVariant) }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            Text(sub, style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        MIcon(R.drawable.ic_m_chev_right, null, size = 18.dp, tint = scheme.onSurfaceVariant)
    }
}

/** Une catégorie ouverte : son bandeau (ce que Mika en fait par défaut, avec qui elle est partagée, « Régler »). */
@Composable
private fun CategoryStrip(c: VaultCategory?, id: Int, onCategory: (Int) -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp).clip(RoundedCornerShape(16.dp)).background(scheme.surfaceContainerLow).padding(start = 12.dp, top = 10.dp, bottom = 10.dp, end = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        CategoryTile(c, 44.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(c?.name ?: stringResource(R.string.vault_uncategorized), style = MaterialTheme.typography.titleSmall)
            if (c != null) {
                val level = VaultWords.level(c.level)
                val shared = c.shares.takeIf { it.isNotEmpty() }?.let { s -> " · " + stringResource(R.string.vault_shared_with, s.joinToString(", ") { fr.qwartz.mika.data.moi.firstName(it.name).ifBlank { it.name } }) }.orEmpty()
                Text(stringResource(R.string.vault_mika_level, level.label) + shared, style = MaterialTheme.typography.bodySmall, color = levelColor(c.level).takeIf { c.level == VaultLevels.ASK || c.level == VaultLevels.ALONE } ?: scheme.onSurfaceVariant)
            } else {
                Text(stringResource(R.string.vault_uncategorized_says), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
            }
        }
        if (c != null) {
            FilledTonalButton(onClick = { onCategory(id) }) {
                MIcon(R.drawable.ic_m_settings, null, size = 16.dp)
                Spacer(Modifier.width(6.dp))
                Text(stringResource(R.string.vault_category_settle))
            }
        }
    }
}

/** À revoir : une note, puis les entrées rangées par leur premier souci, chaque groupe disant pourquoi. */
private fun LazyListScope.healthBody(items: List<VaultEntry>, onOpen: (VaultEntry) -> Unit) {
    item(key = "lede") {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)) {
            fr.qwartz.mika.ui.shell.NoteBox(stringResource(R.string.vault_health_lede, VaultWords.entries(items.size)), R.drawable.ic_m_info)
        }
    }
    for (h in VaultWords.HEALTH) {
        val group = items.filter { x -> VaultWords.healthOf(x.health).firstOrNull()?.code == h.code }
        if (group.isEmpty()) continue
        item(key = "h-${h.code}") {
            Column {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val tone = h.tone
                    Text(
                        h.label,
                        style = MaterialTheme.typography.titleSmall,
                        color = when (tone) {
                            Tone.DANGER -> MaterialTheme.colorScheme.error
                            Tone.WARN -> states.warn
                            else -> MaterialTheme.colorScheme.primary
                        },
                        modifier = Modifier.padding(start = 16.dp, top = 16.dp, bottom = 2.dp, end = 8.dp),
                    )
                    Box(Modifier.padding(top = 14.dp)) { CountPill(group.size) }
                }
                Text(h.says, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp))
            }
        }
        items(group, key = { "s" + rowKey(it) }) { x -> EntryRow(x, VaultWords.healthOf(x.health).joinToString(" · ") { it.label }) { onOpen(x) } }
    }
}

@Composable
private fun EmptyList(q: String) {
    val scheme = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().padding(horizontal = 32.dp, vertical = 48.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        MIcon(if (q.isNotBlank()) R.drawable.ic_m_search else R.drawable.ic_m_key, null, size = 32.dp, tint = scheme.onSurfaceVariant)
        Spacer(Modifier.height(6.dp))
        Text(stringResource(R.string.vault_empty_title), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
        Spacer(Modifier.height(4.dp))
        Text(
            if (q.isNotBlank()) stringResource(R.string.vault_empty_search, q.trim()) else stringResource(R.string.vault_empty),
            style = MaterialTheme.typography.bodyMedium, color = scheme.onSurfaceVariant, textAlign = TextAlign.Center,
        )
    }
}

/** Une ligne (`.cf-li`) : la pastille, le nom (★ en favori), la ligne sous lui ; au bout, ses marques. */
@Composable
internal fun EntryRow(x: VaultEntry, sub: String, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        EntryAvatar(x)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(x.name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                if (x.favorite) {
                    Spacer(Modifier.width(5.dp))
                    MIcon(R.drawable.ic_m_star_fill, stringResource(R.string.vault_favorite), size = 12.dp, tint = states.warn)
                }
            }
            if (sub.isNotBlank()) Text(sub, style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.width(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
            if (x.health.isNotEmpty()) MIcon(R.drawable.ic_m_alert, stringResource(R.string.vault_mark_review), size = 16.dp, tint = states.warn)
            if (x.hasTotp) MIcon(R.drawable.ic_m_shield_check, stringResource(R.string.vault_mark_totp), size = 16.dp, tint = scheme.onSurfaceVariant)
            if (x.shared || x.card != null || !x.mine) MIcon(R.drawable.ic_m_users, stringResource(R.string.vault_mark_shared), size = 16.dp, tint = scheme.onSurfaceVariant)
            if (x.level != VaultLevels.KNOWS) {
                MIcon(levelIcon(x.level), stringResource(R.string.vault_mika_level, VaultWords.level(x.level).label), size = 16.dp, tint = levelColor(x.level))
            }
        }
    }
}

/** La feuille du titre : la colonne du web — chaque vue, chaque catégorie avec ce que Mika peut en faire. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ViewsSheet(s: VaultSummary, current: String, onDismiss: () -> Unit, onOpen: (String) -> Unit, onNewCategory: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Row(Modifier.fillMaxWidth().padding(start = 24.dp, end = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.vault_views_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                TextButton(onClick = onNewCategory) {
                    MIcon(R.drawable.ic_m_plus, null, size = 18.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.vault_category_add))
                }
            }
            ViewLine(R.drawable.ic_m_key, null, either("Tout", "All"), "", s.counts.all, current == VaultViews.ALL) { onOpen(VaultViews.ALL) }
            ViewLine(R.drawable.ic_m_star, null, either("Favoris", "Favourites"), "", s.counts.favorites, current == VaultViews.FAVORITES) { onOpen(VaultViews.FAVORITES) }
            ListHead(stringResource(R.string.vault_views_categories))
            for (c in s.categories) {
                val v = VaultWords.viewOf(c.id)
                val shared = c.shares.takeIf { it.isNotEmpty() }?.let { sh -> " · " + stringResource(R.string.vault_shared_with, sh.joinToString(", ") { fr.qwartz.mika.data.moi.firstName(it.name).ifBlank { it.name } }) }.orEmpty()
                ViewLine(null, c, c.name, stringResource(R.string.vault_mika_level, VaultWords.level(c.level).label) + shared, c.count, current == v, pinkSub = c.level == VaultLevels.ASK || c.level == VaultLevels.ALONE) { onOpen(v) }
            }
            if (s.counts.uncategorized > 0) {
                val v = VaultWords.viewOf(0)
                ViewLine(R.drawable.ic_m_folder, null, stringResource(R.string.vault_uncategorized), stringResource(R.string.vault_uncategorized_says), s.counts.uncategorized, current == v) { onOpen(v) }
            }
            ListHead(stringResource(R.string.vault_views_sharing))
            ViewLine(R.drawable.ic_m_users, null, stringResource(R.string.vault_view_received), "", s.counts.received, current == VaultViews.RECEIVED) { onOpen(VaultViews.RECEIVED) }
            ViewLine(R.drawable.ic_m_user_plus, null, stringResource(R.string.vault_view_sharing), "", s.counts.sharing, current == VaultViews.SHARING) { onOpen(VaultViews.SHARING) }
            ListHead(stringResource(R.string.vault_views_health))
            ViewLine(R.drawable.ic_m_shield_check, null, stringResource(R.string.vault_view_health), "", s.counts.review, current == VaultViews.HEALTH, warn = true) { onOpen(VaultViews.HEALTH) }
            LockNote(stringResource(R.string.vault_views_foot))
        }
    }
}

@Composable
private fun ViewLine(icon: Int?, c: VaultCategory?, title: String, sub: String, count: Int?, selected: Boolean, warn: Boolean = false, pinkSub: Boolean = false, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Surface(
        onClick = onClick,
        color = if (selected) scheme.secondaryContainer else androidx.compose.ui.graphics.Color.Transparent,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(Modifier.padding(horizontal = 24.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(36.dp), contentAlignment = Alignment.Center) {
                if (c != null) CategoryTile(c, 36.dp) else if (icon != null) MIcon(icon, null, tint = if (warn) states.warn else scheme.onSurfaceVariant)
            }
            Spacer(Modifier.width(16.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (sub.isNotBlank()) Text(sub, style = MaterialTheme.typography.bodySmall, color = if (pinkSub) fr.qwartz.mika.ui.theme.mika.accent else scheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            if (count != null) Text("$count", style = MaterialTheme.typography.labelMedium, color = scheme.onSurfaceVariant)
            else if (selected) MIcon(R.drawable.ic_m_check, null, size = 20.dp, tint = scheme.primary)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SortSheet(current: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(Modifier.navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.vault_sort_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = 24.dp, bottom = 8.dp))
            for ((k, title, sub) in listOf(
                Triple(VaultViews.SORT_NAME, stringResource(R.string.vault_sort_name), stringResource(R.string.vault_sort_name_sub)),
                Triple(VaultViews.SORT_CHANGED, stringResource(R.string.vault_sort_date), stringResource(R.string.vault_sort_date_sub)),
            )) {
                ViewLine(R.drawable.ic_m_sort, null, title, sub, null, current == k) { onPick(k) }
            }
        }
    }
}
