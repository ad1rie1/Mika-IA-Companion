package fr.qwartz.mika.ui.apps

import android.content.ActivityNotFoundException
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.NavigationDrawerItem
import androidx.compose.material3.NavigationDrawerItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberDrawerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInParent
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.apps.AppItem
import fr.qwartz.mika.data.moi.apps.AppNav
import fr.qwartz.mika.data.moi.apps.AppScreen
import fr.qwartz.mika.data.moi.apps.AppsLive
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.data.moi.apps.AppStates
import fr.qwartz.mika.data.moi.apps.Go
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MikaFace
import fr.qwartz.mika.ui.shell.MikaFaceButton
import fr.qwartz.mika.ui.shell.Notice
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.shell.said
import fr.qwartz.mika.ui.theme.mika
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/*
 * Une app de la Forge en page (ADR 0322, la maquette validée `ecrans/apps.js`) : la barre du haut est à Mika, jamais à
 * l'app — sa flèche sort de l'app (ou remonte d'un écran de détail), son visage y reste ; tout ce qui est dessous est à
 * l'app : sa navigation (celle qu'elle déclare, `nav` : des onglets qui défilent, une barre du bas, ou un tiroir à elle
 * ouvert par sa ligne « ☰ <l'écran ouvert> »), ses filtres, ses blocs. Le geste principal de l'écran est le bouton
 * flottant ; les autres sont sous ⋮, en tête du menu. Un formulaire s'ouvre en feuille. Ce que montre l'écran suit le
 * direct (`apps`) ; une saisie en cours et le défilement tiennent.
 */

/** Un formulaire à ouvrir en feuille : l'action, ses arguments préparés, et les refus du serveur s'il y en a eu. */
private data class Ask(val action: String, val args: JsonObject, val errors: Map<String, String> = emptyMap())

/** Les écrans d'une app au sommet de la pile : ils forment un tout, dont la flèche sort. */
private fun inApp(app: String): (Route) -> Boolean = { it is Route.AppPage && it.app == app }

/** Un écran d'une app ([route]) ; [deps] : l'API (celle de la session ; le studio des apps en donne une fausse). */
@Composable
fun AppPageScreen(graph: AppGraph, route: Route.AppPage, deps: AppsDeps = remember(graph) { AppsDeps(graph) }) {
    val shell = LocalShell.current
    val catalog = rememberCatalog(graph, deps)
    val session = rememberSessionKey(graph)
    val item = catalog.item(route.app)
    val screenKey = route.screen.ifEmpty { item?.first.orEmpty() }
    val vm: AppScreenModel? = if (item != null && item.running && screenKey.isNotEmpty()) {
        viewModel(key = "apps.screen|${route.app}|$screenKey|${route.params}|$session") { AppScreenModel(deps, route.app, screenKey, route.params) }
    } else {
        null
    }
    FollowLive(graph.live, AppsLive.TOPICS, catalog, vm, onShown = { catalog.resume(); vm?.resume() }) {
        catalog.onLive(it)
        vm?.onLive(it)
    }
    val exit = { shell.within(inApp(route.app), { false }, null) }
    val gone = (catalog.listing is Load.Ready && (item == null || screenKey.isEmpty())) || (vm?.shown as? Load.Failed)?.error?.gone == true
    val goneText = stringResource(R.string.apps_gone)
    LaunchedEffect(gone) {
        if (gone) {
            // ce qui n'est plus à toi ramène à la liste, plutôt qu'une page « introuvable »
            shell.toast(goneText)
            catalog.refresh()
            exit()
        }
    }
    when {
        item == null -> {
            val listing = catalog.listing
            PlainPage(onBack = exit) {
                when (listing) {
                    is Load.Failed -> Notice(listing.error.said, action = stringResource(R.string.retry), onAction = catalog::retry)
                    else -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                }
            }
        }
        else -> AppPage(graph, deps, item, route, screenKey, vm, catalog)
    }
}

/** Une page sans app encore lue (la liste se lit) : la flèche, et ce qui se passe. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PlainPage(onBack: () -> Unit, content: @Composable () -> Unit) {
    BackHandler { onBack() }
    Scaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { BarAction(R.drawable.ic_m_back, stringResource(R.string.shell_back), onBack) },
                title = {},
                actions = { MikaFaceButton() },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { padding -> Box(Modifier.padding(padding).fillMaxSize()) { content() } }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AppPage(graph: AppGraph, deps: AppsDeps, item: AppItem, route: Route.AppPage, screenKey: String, vm: AppScreenModel?, catalog: AppsCatalogModel) {
    val shell = LocalShell.current
    val uri = LocalUriHandler.current
    val api = deps.api
    val scope = rememberCoroutineScope()
    val k = kitColors(item.color)
    val shown = vm?.shown
    val screen: AppScreen? = shown?.valueOrNull
    val page = screen?.page
    val nav = AppsRules.nav(item, screenKey, page)
    val canAct = screen?.canAct ?: item.can.act
    val actions = screen?.actions.orEmpty()
    val gestures = AppsRules.gestures(page, canAct, actions)
    val drawer = rememberDrawerState(DrawerValue.Closed)
    var ask by remember { mutableStateOf<Ask?>(null) }
    var screensSheet by rememberSaveable { mutableStateOf(false) }
    var about by rememberSaveable { mutableStateOf(false) }
    val inside = inApp(item.name)
    val modifyText = stringResource(R.string.apps_modify_prefill, item.title)

    fun goTo(go: Go) {
        when (go) {
            is Go.Same -> vm?.open(go.params)
            is Go.Nav -> shell.within(
                inside,
                { r -> r is Route.AppPage && r.app == item.name && r.screen == go.screen && (go.params.isEmpty() || r.params == go.params) },
                Route.AppPage(item.name, go.screen, go.params),
            )
            is Go.Detail -> shell.navigate(Route.AppPage(item.name, go.screen, go.params))
            is Go.Outside -> try {
                uri.openUri(go.url)
            } catch (_: ActivityNotFoundException) {
                shell.toast(go.url)
            }
            is Go.Chat -> prefillChat(graph, shell.open, go.text)
            Go.Nowhere -> Unit
        }
    }

    fun onBack() {
        val back = nav.back
        if (back == null) {
            shell.within(inside, { false }, null)
        } else {
            shell.within(
                inside,
                { r -> r is Route.AppPage && r.app == item.name && r.screen == back.screen && (back.params.isEmpty() || r.params == back.params) && r != route },
                Route.AppPage(item.name, back.screen, back.params),
            )
        }
    }

    fun gesture(action: String, args: JsonObject, form: Boolean) {
        val m = vm ?: return
        val def = actions[action] ?: return
        if (AppsRules.opensForm(def, args, form)) {
            ask = Ask(action, args)
        } else {
            m.act(action, args, refused = { e -> if (e.fields.isNotEmpty()) ask = Ask(action, args, e.fields) })
        }
    }

    if (vm != null) {
        LaunchedEffect(vm) { vm.said.collect { shell.toast(it.text) } }
        LaunchedEffect(vm) { vm.went.collect { d -> goTo(AppsRules.go(d.go, item, screenKey, vm.params)) } }
    }
    // une app arrêtée entre-temps (409) : la liste se relit, l'écran dira pourquoi
    val stopped = (shown as? Load.Failed)?.error?.conflict == true
    LaunchedEffect(stopped) { if (stopped) catalog.refresh() }
    BackHandler(enabled = !drawer.isOpen) { onBack() }
    BackHandler(enabled = drawer.isOpen) { scope.launch { drawer.close() } }

    val now = rememberNow()
    val kit = KitScope(
        colors = k,
        actions = actions,
        canAct = canAct,
        now = now,
        image = api::image,
        onLink = { href, keep -> goTo(AppsRules.go(href, item, screenKey, vm?.params.orEmpty(), keep)) },
        onAct = ::gesture,
        onCheck = { c, on -> vm?.check(c, on) },
        onSubmit = { a, values, errors, done -> vm?.act(a, values, refused = { e -> errors(e.fields) }, done = done) },
        busy = { a -> vm?.busy?.contains(a) == true },
        version = vm?.version ?: 0L,
    )
    val menu = buildList {
        addAll(gestures.menu.map { e -> MenuItem(e.label, e.icon, e.danger) { runEntry(kit, e) } })
        if (isNotEmpty()) add(null)
        val upToDate = stringResource(R.string.apps_up_to_date)
        add(MenuItem(stringResource(R.string.apps_menu_refresh), "refresh") {
            catalog.refresh()
            vm?.refresh { ok -> if (ok) shell.toast(upToDate) }
        })
        if (nav.visible.size > 1) {
            add(MenuItem(stringResource(R.string.apps_menu_screens), "apps") {
                if (nav.mode == AppNav.Mode.MENU) scope.launch { drawer.open() } else screensSheet = true
            })
        }
        val project = item.project
        if (item.mine && project != null) {
            add(MenuItem(stringResource(R.string.apps_menu_access), "users") { shell.navigate(Route.ProjectPage(project.id, "reglages", "accords")) })
        }
        add(MenuItem(stringResource(R.string.apps_menu_modify), "sparkle") { prefillChat(graph, shell.open, modifyText) })
        add(null)
        add(MenuItem(stringResource(R.string.apps_menu_about), "info") { about = true })
    }

    CompositionLocalProvider(LocalKit provides kit) {
        ModalNavigationDrawer(
            drawerState = drawer,
            gesturesEnabled = drawer.isOpen,
            drawerContent = {
                AppDrawer(item, nav, k, onScreen = { key ->
                    scope.launch { drawer.close() }
                    goTo(Go.Nav(key, emptyMap()))
                })
            },
        ) {
            Scaffold(
                topBar = {
                    Column(Modifier.background(MaterialTheme.colorScheme.surface)) {
                        AppTopBar(item, nav, k, menu, onBack = ::onBack, onTitle = if (nav.mode == AppNav.Mode.TABS) ({ screensSheet = true }) else null)
                        when (nav.mode) {
                            AppNav.Mode.TABS -> AppTabs(nav, item, k) { goTo(Go.Nav(it, emptyMap())) }
                            AppNav.Mode.MENU -> MenuLine(nav, k) { scope.launch { drawer.open() } }
                            else -> Unit
                        }
                        if (!item.mine) SharedBand(item, canAct)
                    }
                },
                bottomBar = {
                    if (nav.mode == AppNav.Mode.BAR) AppBottomBar(nav, item, k, onScreen = { goTo(Go.Nav(it, emptyMap())) }, onMore = { screensSheet = true })
                },
                floatingActionButton = {
                    val fab = gestures.fab
                    if (fab != null && item.running && screen != null) {
                        ExtendedFloatingActionButton(
                            onClick = { gesture(fab.action, fab.args, fab.form) },
                            icon = { KIcon(fab.icon.ifEmpty { "plus" }, 24.dp, MaterialTheme.colorScheme.onPrimaryContainer) },
                            text = { Text(fab.label.ifEmpty { actions[fab.action]?.label.orEmpty() }) },
                        )
                    }
                },
                snackbarHost = { SnackbarHost(shell.snackbar) },
            ) { padding ->
                Box(Modifier.padding(padding).fillMaxSize()) {
                    when {
                        !item.running -> Stopped(graph, item)
                        shown == null || shown is Load.Loading -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                        shown is Load.Failed -> Notice(shown.error.said, action = stringResource(R.string.retry), onAction = { vm?.retry() })
                        screen != null -> Body(screen, nav, vm, hasFab = gestures.fab != null)
                    }
                }
            }
        }
        if (screensSheet) ScreensSheet(item, nav, k, onDismiss = { screensSheet = false }) { key ->
            screensSheet = false
            goTo(Go.Nav(key, emptyMap()))
        }
        if (about) AboutSheet(item, canAct) { about = false }
        ask?.let { a ->
            val def = actions[a.action]
            if (def == null || vm == null) {
                ask = null
            } else {
                ActionSheet(a, def, vm.busy.contains(a.action), onDismiss = { ask = null }) { values, confirm, errors, done ->
                    vm.act(a.action, values, confirm, refused = { e -> errors(e.fields) }, done = done)
                }
            }
        }
    }
}

/** Ce qui est sous la barre : les notes du serveur (un filtre corrigé), les filtres, puis les blocs de l'écran. */
@Composable
private fun Body(screen: AppScreen, nav: AppNav, vm: AppScreenModel?, hasFab: Boolean) {
    val k = LocalKit.current.colors
    val list = rememberLazyListState()
    // le contenu d'une app un peu plus grand que le cadre, au doigt (`.apps-pad { zoom: 1.06 }` de la maquette)
    val density = LocalDensity.current
    CompositionLocalProvider(LocalDensity provides Density(density.density * CONTENT_ZOOM, density.fontScale)) {
        Content(screen, nav, vm, hasFab, k, list)
    }
}

/** Le grossissement du contenu d'une app sur un téléphone (celui de la maquette). */
private const val CONTENT_ZOOM = 1.06f

@Composable
private fun Content(screen: AppScreen, nav: AppNav, vm: AppScreenModel?, hasFab: Boolean, k: KitColors, list: androidx.compose.foundation.lazy.LazyListState) {
    LazyColumn(
        Modifier.fillMaxSize(),
        state = list,
        contentPadding = PaddingValues(top = 14.dp, bottom = if (hasFab) 96.dp else 18.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        if (screen.notes.isNotEmpty()) {
            item(key = "notes") {
                Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    for (n in screen.notes) {
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                            KIcon("info", 14.dp, k.muted)
                            KText(n, 12.5.sp, color = k.muted)
                        }
                    }
                }
            }
        }
        if (!nav.detail && screen.params.isNotEmpty() && vm != null) {
            item(key = "filters") {
                FilterBarView(screen.params, vm.params, onChange = { key, value, typed -> vm.filter(key, value, typed) }, onClear = vm::clear)
            }
        }
        itemsIndexed(screen.page.blocks, key = { i, b -> "b$i-${b::class.simpleName}" }) { _, b ->
            Box(Modifier.padding(horizontal = 16.dp)) { KitBlock(b) }
        }
    }
}

/** Une entrée du menu ⋮ (`null` : un filet). */
private class MenuItem(val label: String, val icon: String, val danger: Boolean = false, val onClick: () -> Unit)

/**
 * La barre du haut, à Mika : la flèche (sortir de l'app, ou remonter d'un écran de détail), la tuile de l'app, son nom
 * et le sous-titre de l'écran sur deux lignes, chacun coupé par « … » ; ⋮ ; son visage. [onTitle] : toucher le nom
 * montre tous les écrans (la navigation en onglets).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AppTopBar(item: AppItem, nav: AppNav, k: KitColors, menu: List<MenuItem?>, onBack: () -> Unit, onTitle: (() -> Unit)?) {
    val screensLabel = stringResource(R.string.apps_screens)
    TopAppBar(
        navigationIcon = { BarAction(R.drawable.ic_m_back, stringResource(R.string.shell_back), onBack) },
        title = {
            Row(
                Modifier.then(if (onTitle != null) Modifier.clickable(onClick = onTitle).semantics { contentDescription = screensLabel } else Modifier).padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                SolidTile(item.icon, k.app, k.onC, 36.dp, 11.dp, glow = false)
                Spacer(Modifier.size(12.dp))
                Column(Modifier.weight(1f, fill = false)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            nav.title, fontSize = 19.sp, lineHeight = 24.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f, fill = false).semantics { heading() },
                        )
                        if (onTitle != null) {
                            Spacer(Modifier.size(6.dp))
                            MIcon(R.drawable.ic_m_chev_down, null, size = 14.dp, tint = k.muted)
                        }
                    }
                    if (nav.subtitle.isNotEmpty()) {
                        Text(nav.subtitle, fontSize = 13.sp, lineHeight = 17.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        },
        actions = {
            var open by remember { mutableStateOf(false) }
            Box {
                BarAction(R.drawable.ic_m_more, stringResource(R.string.shell_more), { open = true })
                DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                    for (e in menu) {
                        if (e == null) {
                            HorizontalDivider()
                            continue
                        }
                        DropdownMenuItem(
                            text = { Text(e.label, color = if (e.danger) k.danger else MaterialTheme.colorScheme.onSurface) },
                            leadingIcon = if (e.icon.isNotEmpty()) {
                                { KIcon(e.icon, 20.dp, if (e.danger) k.danger else MaterialTheme.colorScheme.onSurfaceVariant) }
                            } else {
                                null
                            },
                            onClick = {
                                open = false
                                e.onClick()
                            },
                        )
                    }
                }
            }
            MikaFaceButton()
        },
        colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
    )
}

/** Ses écrans en onglets qui défilent (`nav: tabs`), l'onglet ouvert souligné de la couleur de l'app ; la rangée
 *  s'estompe à droite, pour qu'un onglet coupé ne passe pas pour un défaut. */
@Composable
private fun AppTabs(nav: AppNav, item: AppItem, k: KitColors, onScreen: (String) -> Unit) {
    val scroll = rememberScrollState()
    val positions = remember { HashMap<String, Int>() }
    LaunchedEffect(nav.root?.key) { positions[nav.root?.key]?.let { scroll.animateScrollTo((it - 32).coerceAtLeast(0)) } }
    Column {
        Row(
            Modifier.fillMaxWidth().fadeEnd().horizontalScroll(scroll).padding(start = 8.dp, end = 28.dp),
        ) {
            for (e in nav.visible) {
                val on = e.key == nav.root?.key
                Column(
                    Modifier.recordX { positions[e.key] = it }.clickable { onScreen(e.key) }.height(48.dp).width(IntrinsicSize.Max),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Row(Modifier.weight(1f).padding(horizontal = 14.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        if (e.icon.isNotEmpty()) KIcon(e.icon, 16.dp, if (on) k.app else MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(e.label, fontSize = 14.sp, fontWeight = FontWeight.Medium, maxLines = 1, color = if (on) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Box(
                        Modifier.padding(horizontal = 12.dp).height(3.dp).fillMaxWidth()
                            .clip(RoundedCornerShape(topStart = 3.dp, topEnd = 3.dp)).background(if (on) k.app else Color.Transparent),
                    )
                }
            }
        }
        HorizontalDivider(color = k.line)
    }
}

/** La ligne de l'app (`nav: menu`) : l'écran ouvert et sa famille ; elle ouvre le tiroir de l'app. */
@Composable
private fun MenuLine(nav: AppNav, k: KitColors, onOpen: () -> Unit) {
    val label = stringResource(R.string.apps_menu_line)
    Column {
        Row(
            Modifier.fillMaxWidth().height(52.dp).clickable(onClick = onOpen).semantics { contentDescription = label }.padding(start = 18.dp, end = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            MIcon(R.drawable.ic_m_menu, null, tint = k.app)
            Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(nav.root?.label.orEmpty(), fontSize = 15.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                val group = nav.root?.group.orEmpty()
                if (group.isNotEmpty()) Text(group, fontSize = 12.5.sp, color = k.muted, maxLines = 1)
            }
            MIcon(R.drawable.ic_m_chev_down, null, size = 20.dp, tint = k.muted)
        }
        HorizontalDivider(color = k.line)
    }
}

/** La barre du bas d'une app (`nav: bar`) : cinq destinations au plus, sinon quatre et « Plus ». */
@Composable
private fun AppBottomBar(nav: AppNav, item: AppItem, k: KitColors, onScreen: (String) -> Unit, onMore: () -> Unit) {
    NavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainer) {
        val colors = NavigationBarItemDefaults.colors(
            indicatorColor = k.app.copy(alpha = 0.20f),
            selectedIconColor = k.app,
            selectedTextColor = MaterialTheme.colorScheme.onSurface,
        )
        for (e in nav.destinations) {
            val on = e.key == nav.root?.key
            NavigationBarItem(
                selected = on,
                onClick = { onScreen(e.key) },
                icon = { KIcon(e.icon.ifEmpty { item.icon }, 24.dp, if (on) k.app else MaterialTheme.colorScheme.onSurfaceVariant) },
                label = { Text(e.label, maxLines = 1, overflow = TextOverflow.Ellipsis, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Medium) },
                colors = colors,
            )
        }
        if (nav.more) {
            NavigationBarItem(
                selected = nav.moreOn,
                onClick = onMore,
                icon = { MIcon(R.drawable.ic_m_more, null, tint = if (nav.moreOn) k.app else MaterialTheme.colorScheme.onSurfaceVariant) },
                label = { Text(stringResource(R.string.shell_more)) },
                colors = colors,
            )
        }
    }
}

/** Une app d'une autre personne le dit sous ses onglets : à qui elle est, et ce que tu peux y faire. */
@Composable
private fun SharedBand(item: AppItem, canAct: Boolean) {
    val scheme = MaterialTheme.colorScheme
    val text = when {
        canAct && item.owner.isNotEmpty() -> stringResource(R.string.apps_shared_by, item.owner)
        canAct -> stringResource(R.string.apps_foot_anon_act)
        item.owner.isNotEmpty() -> stringResource(R.string.apps_read_only, item.owner)
        else -> stringResource(R.string.apps_read_only_anon)
    }
    Row(
        Modifier.fillMaxWidth().background(scheme.surfaceContainer).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        MIcon(if (canAct) R.drawable.ic_m_users else R.drawable.ic_m_eye, null, size = 16.dp, tint = scheme.onSurfaceVariant)
        Text(text, fontSize = 13.sp, color = scheme.onSurfaceVariant)
    }
}

/** Une app arrêtée, éteinte ou en panne : elle le dit, et « Demander à Mika » ouvre le chat, la question posée. */
@Composable
private fun Stopped(graph: AppGraph, item: AppItem) {
    val shell = LocalShell.current
    val k = LocalKit.current.colors
    val ask = stringResource(R.string.apps_broken_prefill, item.title)
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 40.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(Modifier.padding(bottom = 6.dp).size(52.dp).clip(CircleShape).background(k.danger.copy(alpha = 0.11f)), contentAlignment = Alignment.Center) {
            KIcon("alert", 24.dp, k.danger)
        }
        KText(
            stringResource(
                when (item.state) {
                    AppStates.DISABLED -> R.string.apps_off_title
                    AppStates.HELD -> R.string.apps_held_title
                    else -> R.string.apps_broken_title
                },
                item.title,
            ),
            15.sp, weight = FontWeight.SemiBold,
        )
        if (item.why.isNotEmpty()) Text(item.why, color = k.muted, fontSize = 13.sp, textAlign = TextAlign.Center)
        if (item.state == AppStates.BROKEN) {
            FilledTonalButton(
                onClick = { prefillChat(graph, shell.open, ask) },
                modifier = Modifier.padding(top = 12.dp),
                colors = androidx.compose.material3.ButtonDefaults.filledTonalButtonColors(containerColor = mika.container, contentColor = mika.onContainer),
            ) {
                MIcon(R.drawable.ic_m_sparkle, null, size = 18.dp, tint = mika.onContainer)
                Spacer(Modifier.size(8.dp))
                Text(stringResource(R.string.apps_ask_mika))
            }
        }
    }
}

/**
 * Le tiroir d'une app (`nav: menu`) : son icône, son nom, à qui elle est ; ses écrans par groupes (ceux sans groupe
 * d'abord) ; puis comment en sortir — « Toutes les apps », « Retour au chat avec Mika ».
 */
@Composable
private fun AppDrawer(item: AppItem, nav: AppNav, k: KitColors, onScreen: (String) -> Unit) {
    val shell = LocalShell.current
    val scheme = MaterialTheme.colorScheme
    val colors = NavigationDrawerItemDefaults.colors(
        selectedContainerColor = k.app.copy(alpha = 0.16f),
        selectedTextColor = scheme.onSurface,
    )
    ModalDrawerSheet {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 12.dp, vertical = 12.dp)) {
            Row(Modifier.padding(start = 12.dp, end = 12.dp, top = 6.dp, bottom = 14.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                SolidTile(item.icon, k.app, k.onC, 48.dp, 14.dp)
                Column(Modifier.weight(1f)) {
                    Text(item.title, fontSize = 18.sp, lineHeight = 24.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    val who = when {
                        !item.mine && item.owner.isNotEmpty() -> stringResource(R.string.apps_drawer_of, item.owner)
                        item.project != null && item.project.title.isNotEmpty() -> item.project.title
                        else -> stringResource(R.string.apps_drawer_yours)
                    }
                    Text(who, fontSize = 12.5.sp, color = k.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            for ((group, screens) in AppsRules.groups(nav.visible)) {
                if (group.isNotEmpty()) DrawerHead(group)
                for (e in screens) {
                    val on = e.key == nav.root?.key
                    NavigationDrawerItem(
                        label = { Text(e.label, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal) },
                        icon = { KIcon(e.icon.ifEmpty { item.icon }, 24.dp, if (on) k.app else scheme.onSurfaceVariant) },
                        selected = on,
                        onClick = { onScreen(e.key) },
                        colors = colors,
                        modifier = Modifier.height(50.dp),
                    )
                }
            }
            HorizontalDivider(Modifier.padding(start = 16.dp, end = 16.dp, top = 10.dp))
            DrawerHead(stringResource(R.string.apps_drawer_exit))
            NavigationDrawerItem(
                label = { Text(stringResource(R.string.apps_drawer_all)) },
                icon = { MIcon(R.drawable.ic_m_apps, null, tint = scheme.onSurfaceVariant) },
                selected = false,
                onClick = { shell.open(Route.Apps) },
                modifier = Modifier.height(50.dp),
            )
            NavigationDrawerItem(
                label = { Text(stringResource(R.string.apps_drawer_chat)) },
                icon = { MikaFace(26.dp) },
                selected = false,
                onClick = { shell.open(Route.Chat) },
                modifier = Modifier.height(50.dp),
            )
        }
    }
}

@Composable
private fun DrawerHead(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.titleSmall,
        fontWeight = FontWeight.Normal,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 4.dp),
    )
}

/** Tous les écrans de l'app, en feuille : on y arrive en touchant son nom (les onglets défilent, la feuille les montre
 *  tous) ou par « Plus » de la barre du bas. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ScreensSheet(item: AppItem, nav: AppNav, k: KitColors, onDismiss: () -> Unit, onScreen: (String) -> Unit) {
    val scheme = MaterialTheme.colorScheme
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Text(item.title, style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = 24.dp, end = 24.dp, bottom = 12.dp))
        Column(Modifier.padding(start = 20.dp, end = 20.dp, top = 4.dp, bottom = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (pair in nav.visible.chunked(2)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (e in pair) {
                        val on = e.key == nav.root?.key
                        androidx.compose.material3.Surface(
                            onClick = { onScreen(e.key) },
                            shape = RoundedCornerShape(16.dp),
                            color = if (on) k.mix(k.app, 0.14f, scheme.surface) else scheme.surface,
                            modifier = Modifier.weight(1f),
                        ) {
                            Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                if (on) SolidTile(e.icon.ifEmpty { item.icon }, k.app, k.onC, 36.dp, 10.dp, glow = false) else Tile(e.icon.ifEmpty { item.icon }, k.app, 36.dp, radius = 10.dp)
                                Text(e.label, fontSize = 14.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium)
                            }
                        }
                    }
                    if (pair.size == 1) Spacer(Modifier.weight(1f))
                }
            }
        }
    }
}

/** À propos de cette app : ce qu'elle fait, qui l'a écrite, son projet, à qui elle est, ce que tu peux y faire. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AboutSheet(item: AppItem, canAct: Boolean, onDismiss: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(start = 24.dp, end = 24.dp, top = 4.dp, bottom = 24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text(item.title, style = MaterialTheme.typography.titleLarge)
            if (item.description.isNotBlank()) Text(item.description, style = MaterialTheme.typography.bodyMedium)
            Column {
                val rows = listOf(
                    stringResource(R.string.apps_about_by) to stringResource(R.string.apps_about_by_value),
                    stringResource(R.string.apps_about_project) to (item.project?.title?.takeIf { it.isNotEmpty() } ?: stringResource(R.string.apps_about_project_none)),
                    stringResource(R.string.apps_about_to) to (if (item.mine) stringResource(R.string.apps_about_to_you) else item.owner.ifEmpty { "—" }),
                    stringResource(R.string.apps_about_can) to stringResource(if (canAct) R.string.apps_about_can_act else R.string.apps_about_can_read),
                    stringResource(R.string.apps_about_data) to stringResource(R.string.apps_about_data_value),
                )
                for ((label, value) in rows) {
                    HorizontalDivider(color = scheme.outlineVariant)
                    Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                        Text(label, fontSize = 14.sp, color = scheme.onSurfaceVariant)
                        Text(value, fontSize = 14.sp, textAlign = TextAlign.End, modifier = Modifier.weight(1f))
                    }
                }
            }
        }
    }
}

/**
 * Le formulaire d'une action en feuille : son nom, ce qu'elle fait, ses champs et leurs groupes, sa confirmation, puis
 * « Annuler » et son bouton. Un long formulaire défile dans la feuille. Les refus du serveur s'écrivent sous leurs champs.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ActionSheet(
    ask: Ask,
    def: fr.qwartz.mika.data.moi.apps.ScreenAction,
    busy: Boolean,
    onDismiss: () -> Unit,
    onSend: (values: Map<String, kotlinx.serialization.json.JsonElement>, confirm: Boolean, errors: (Map<String, String>) -> Unit, done: () -> Unit) -> Unit,
) {
    val k = LocalKit.current.colors
    val shown = AppsRules.asked(def.fields, ask.args) // ce que le geste fixe ne se redemande pas
    val state = rememberForm("sheet|${ask.action}|${ask.args}", shown)
    var confirmed by rememberSaveable(ask.action) { mutableStateOf(false) }
    var confirmError by remember { mutableStateOf(false) }
    val required = stringResource(R.string.kit_required)
    LaunchedEffect(ask.errors) {
        state.errors.putAll(ask.errors.filterKeys { it != CONFIRM })
        if (CONFIRM in ask.errors) confirmError = true
    }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(
            Modifier.verticalScroll(rememberScrollState()).padding(start = 24.dp, end = 24.dp, top = 4.dp, bottom = 12.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(def.label, style = MaterialTheme.typography.headlineSmall)
            if (def.description.isNotEmpty()) Text(def.description, fontSize = 15.sp, color = k.muted)
            FormFields(shown, state)
            if (def.confirm.isNotEmpty()) ConfirmBox(def.confirm, confirmed, confirmError) { confirmed = it; confirmError = false }
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End)) {
                CancelButton(onDismiss)
                SubmitButton(def, def.submit.ifEmpty { def.label }, busy) {
                    val missing = AppsRules.missing(shown, state.texts)
                    for (m in missing) state.errors[m] = required
                    if (def.confirm.isNotEmpty() && !confirmed) confirmError = true
                    if (missing.isEmpty() && (def.confirm.isEmpty() || confirmed)) {
                        onSend(
                            AppsRules.formValues(shown, state.texts, ask.args),
                            def.confirm.isNotEmpty(),
                            { refused ->
                                state.errors.putAll(refused.filterKeys { it != CONFIRM })
                                if (CONFIRM in refused) confirmError = true
                            },
                            onDismiss,
                        )
                    }
                }
            }
        }
    }
}

/** Le champ que le serveur nomme quand la confirmation manque. */
private const val CONFIRM = "confirmer"

/** La rangée des onglets s'estompe à droite (`mask-image` de la maquette). */
private fun Modifier.fadeEnd(): Modifier = this.graphicsLayer(compositingStrategy = CompositingStrategy.Offscreen).drawWithContent {
    drawContent()
    val edge = (1f - 36.dp.toPx() / size.width).coerceIn(0f, 1f)
    drawRect(Brush.horizontalGradient(0f to Color.Black, edge to Color.Black, 1f to Color.Transparent), blendMode = BlendMode.DstIn)
}

/** Où commence un onglet dans sa rangée (pour l'y faire défiler). */
private fun Modifier.recordX(f: (Int) -> Unit): Modifier = this.onGloballyPositioned { f(it.positionInParent().x.toInt()) }
