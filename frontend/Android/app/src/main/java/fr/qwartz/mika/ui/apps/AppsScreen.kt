package fr.qwartz.mika.ui.apps

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.files.ComposerDraft
import fr.qwartz.mika.data.moi.apps.AppFoot
import fr.qwartz.mika.data.moi.apps.AppItem
import fr.qwartz.mika.data.moi.apps.AppsLive
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.shell.BarAction
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.FollowLive
import fr.qwartz.mika.ui.shell.LoadBox
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.MikaTopBar
import fr.qwartz.mika.ui.shell.SearchBar
import fr.qwartz.mika.ui.shell.SectionScaffold
import fr.qwartz.mika.ui.shell.rememberSessionKey
import fr.qwartz.mika.ui.theme.mika
import kotlinx.coroutines.launch

/** La liste des apps, partagée par la liste et la page d'une app (une lecture pour la session). */
@Composable
internal fun rememberCatalog(graph: AppGraph, deps: AppsDeps): AppsCatalogModel {
    val session = rememberSessionKey(graph)
    return viewModel(key = "apps.catalog|$session") { AppsCatalogModel(deps) }
}

/** Ouvrir le chat avec Mika, [text] dans son champ, rien d'envoyé. */
internal fun prefillChat(graph: AppGraph, open: (Route) -> Unit, text: String) {
    graph.scope.launch { graph.shareInbox.deposit(ComposerDraft(text = text)) }
    open(Route.Chat)
}

/**
 * Apps, la rubrique du tiroir après Projets (ADR 0322, la maquette validée `ecrans/apps.js`) : les apps que Mika a
 * écrites et qui ont des écrans — les tiennes, puis celles qu'on te partage —, chacune avec son icône, sa couleur, ce
 * qu'elle fait, son projet ou à qui elle est, et si elle est en panne. Toucher l'ouvre ; « Demander à Mika » ouvre le
 * chat, la phrase à compléter (c'est Mika qui fabrique une app). Tirer relit, et la liste suit le direct (`apps`).
 * [deps] : l'API (celle de la session ; le studio des apps, en débogage, en donne une fausse).
 */
@Composable
fun AppsScreen(graph: AppGraph, nav: BarNav, deps: AppsDeps = remember(graph) { AppsDeps(graph) }) {
    val shell = LocalShell.current
    val catalog = rememberCatalog(graph, deps)
    FollowLive(graph.live, AppsLive.TOPICS, catalog, onShown = { catalog.resume() }) { catalog.onLive(it) }
    var searching by rememberSaveable { mutableStateOf(false) }
    var query by rememberSaveable { mutableStateOf("") }
    val ask = stringResource(R.string.apps_ask_prefill)
    SectionScaffold(
        topBar = {
            if (searching) {
                SearchBar(query, stringResource(R.string.apps_search_hint), { query = it }) {
                    searching = false
                    query = ""
                }
            } else {
                MikaTopBar(stringResource(R.string.nav_apps), nav) {
                    BarAction(R.drawable.ic_m_search, stringResource(R.string.apps_search), { searching = true })
                }
            }
        },
        floatingActionButton = {
            ExtendedFloatingActionButton(
                onClick = { prefillChat(graph, shell.open, ask) },
                icon = { MIcon(R.drawable.ic_m_sparkle, null) },
                text = { Text(stringResource(R.string.apps_ask_mika)) },
                containerColor = mika.container,
                contentColor = mika.onContainer,
            )
        },
    ) { modifier ->
        PullToRefreshBox(isRefreshing = catalog.refreshing, onRefresh = catalog::pull, modifier = modifier) {
            LoadBox(catalog.listing, onRetry = catalog::retry) { all ->
                val items = AppsRules.search(all, query)
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = 16.dp)) {
                    if (items.isEmpty()) {
                        item(key = "empty") { EmptyList(query) }
                    }
                    val mine = items.filter { it.mine }
                    val shared = items.filter { !it.mine }
                    if (mine.isNotEmpty()) item(key = "h-mine") { Head(stringResource(R.string.apps_mine)) }
                    items(mine, key = { "m-" + it.name }) { a -> AppCard(a) { shell.navigate(Route.AppPage(a.name, a.first)) } }
                    if (shared.isNotEmpty()) item(key = "h-shared") { Head(stringResource(R.string.apps_shared)) }
                    items(shared, key = { "s-" + it.name }) { a -> AppCard(a) { shell.navigate(Route.AppPage(a.name, a.first)) } }
                    item(key = "end") { Spacer(Modifier.height(96.dp)) }
                }
            }
        }
    }
}

/** Un titre de groupe de la liste (`.list-head`). */
@Composable
private fun Head(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.titleSmall,
        fontWeight = FontWeight.Medium,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(start = 4.dp, end = 4.dp, top = 14.dp, bottom = 8.dp),
    )
}

@Composable
private fun EmptyList(query: String) {
    val scheme = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 56.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        MIcon(R.drawable.ic_m_apps, null, size = 32.dp, tint = scheme.onSurfaceVariant)
        Spacer(Modifier.height(6.dp))
        if (query.isNotBlank()) {
            Text(stringResource(R.string.apps_search_empty, query.trim()), style = MaterialTheme.typography.bodyMedium, color = scheme.onSurfaceVariant, textAlign = TextAlign.Center)
        } else {
            Text(stringResource(R.string.apps_empty_title), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
            Spacer(Modifier.height(4.dp))
            Text(stringResource(R.string.apps_empty_text), style = MaterialTheme.typography.bodyMedium, color = scheme.onSurfaceVariant, textAlign = TextAlign.Center)
        }
    }
}

/** Une app de la liste (`.app-carte`) : sa tuile, son nom, ce qu'elle fait, et ce qu'on en dit dessous. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AppCard(a: AppItem, onOpen: () -> Unit) {
    val k = kitColors(a.color)
    val scheme = MaterialTheme.colorScheme
    val glow = k.mix(k.app, 0.13f, scheme.surfaceContainerLow)
    Surface(
        onClick = onOpen,
        shape = RoundedCornerShape(20.dp),
        color = scheme.surfaceContainerLow,
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
    ) {
        Row(
            Modifier.drawBehind {
                drawRect(Brush.radialGradient(0f to glow, 0.62f to scheme.surfaceContainerLow, center = Offset.Zero, radius = maxOf(size.width, size.height) * 1.3f))
            }.padding(14.dp),
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            SolidTile(a.icon, k.app, k.onC, 52.dp, 16.dp)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(a.title, fontSize = 16.sp, lineHeight = 22.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (a.description.isNotBlank()) {
                    Text(a.description, fontSize = 13.sp, lineHeight = 18.sp, color = scheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                FlowRow(Modifier.padding(top = 5.dp), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Foot(a, k)
                }
            }
        }
    }
}

@Composable
private fun Foot(a: AppItem, k: KitColors) {
    when (val f = AppsRules.foot(a)) {
        is AppFoot.Broken -> {
            FootBit(R.drawable.ic_m_alert, stringResource(R.string.apps_foot_broken), k.danger, strong = true)
            if (f.repairing) FootBit(R.drawable.ic_m_sparkle, stringResource(R.string.apps_foot_repairing), mika.accent, strong = true)
        }
        AppFoot.Off -> FootBit(R.drawable.ic_m_pause, stringResource(R.string.apps_foot_off), k.muted)
        AppFoot.Held -> FootBit(R.drawable.ic_m_archive, stringResource(R.string.apps_foot_held), k.muted)
        is AppFoot.Shared -> FootBit(
            if (f.act) R.drawable.ic_m_users else R.drawable.ic_m_eye,
            when {
                f.owner.isEmpty() && f.act -> stringResource(R.string.apps_foot_anon_act)
                f.owner.isEmpty() -> stringResource(R.string.apps_foot_anon_read)
                f.act -> stringResource(R.string.apps_foot_shared_act, f.owner)
                else -> stringResource(R.string.apps_foot_shared_read, f.owner)
            },
            k.muted,
        )
        is AppFoot.Project -> FootBit(R.drawable.ic_m_flag, f.title, k.muted)
        AppFoot.Nothing -> Unit
    }
}

@Composable
private fun FootBit(icon: Int, text: String, color: Color, strong: Boolean = false) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        MIcon(icon, null, size = 14.dp, tint = color)
        Text(text, fontSize = 12.sp, lineHeight = 16.sp, color = color, fontWeight = if (strong) FontWeight.Medium else FontWeight.Normal, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}
