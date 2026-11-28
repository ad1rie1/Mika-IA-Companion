package fr.qwartz.mika.studio

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.apps.AppItem
import fr.qwartz.mika.data.moi.apps.AppProject
import fr.qwartz.mika.data.moi.apps.AppScreen
import fr.qwartz.mika.data.moi.apps.AppStates
import fr.qwartz.mika.data.moi.apps.AppsApi
import fr.qwartz.mika.data.moi.apps.AppsList
import fr.qwartz.mika.data.moi.apps.GestureDone
import fr.qwartz.mika.data.moi.apps.KitDecoder
import fr.qwartz.mika.data.settings.ThemeMode
import fr.qwartz.mika.graph
import fr.qwartz.mika.ui.BackStack
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.apps.AppPageScreen
import fr.qwartz.mika.ui.apps.AppsDeps
import fr.qwartz.mika.ui.apps.AppsScreen
import fr.qwartz.mika.ui.shell.BarNav
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.Shell
import fr.qwartz.mika.ui.theme.MikaTheme
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement
import okhttp3.HttpUrl
import okhttp3.OkHttpClient

/**
 * Le studio des apps (versions de débogage) : la vraie rubrique Apps et le vrai rendu du kit, sans serveur ni compte,
 * sur les écrans de la vitrine tels que le vrai serveur les rend (`assets/apps/`, refaits avec ceux des tests par
 * `frontend/Android/tools/kit_exemples.py`). La vitrine y est en trois exemplaires — en onglets (la sienne), en barre
 * du bas, en tiroir à groupes —, une copie partagée en lecture seule, et une app en panne. Les images ne se chargent pas
 * (un fond neutre) : elles ne viennent que du serveur.
 * `adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.AppsStudioActivity [--es app vitrine] [--es screen listes] [--ez dark true]`
 */
class AppsStudioActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val dark = intent.getBooleanExtra("dark", false)
        val app = intent.getStringExtra("app").orEmpty()
        val screen = intent.getStringExtra("screen").orEmpty()
        val start = if (app.isEmpty()) BackStack(listOf(Route.Chat, Route.Apps)) else BackStack(listOf(Route.Chat, Route.Apps, Route.AppPage(app, screen)))
        setContent {
            MikaTheme(if (dark) ThemeMode.DARK else ThemeMode.LIGHT, dynamicColor = false) {
                Surface(Modifier.fillMaxSize()) { Studio(start) }
            }
        }
    }

    @Composable
    private fun Studio(start: BackStack) {
        val graph = applicationContext.graph
        val scope = rememberCoroutineScope()
        var stack by remember { mutableStateOf(start) }
        val snackbar = remember { SnackbarHostState() }
        val deps = remember { AppsDeps(StudioAppsApi(applicationContext)) }
        val shell = remember {
            Shell(
                graph = graph,
                navigate = { stack = stack.push(it) },
                open = { stack = stack.open(it) },
                replace = { stack = stack.replaceTop(it) },
                back = { stack.pop()?.let { stack = it } },
                openDrawer = {},
                snackbar = snackbar,
                toast = { text -> scope.launch { snackbar.currentSnackbarData?.dismiss(); snackbar.showSnackbar(text) } },
                within = { inside, target, fallback -> stack = stack.within(inside, target, fallback) },
            )
        }
        CompositionLocalProvider(LocalShell provides shell) {
            BackHandler(enabled = stack.canPop) { stack.pop()?.let { stack = it } }
            when (val top = stack.top) {
                Route.Apps -> AppsScreen(graph, BarNav.BACK, deps)
                is Route.AppPage -> AppPageScreen(graph, top, deps)
                else -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text("Le chat (hors du studio)") }
            }
        }
    }
}

/** Une fausse API des apps : la vitrine du serveur, ses écrans tels qu'il les rend, des gestes qui répondent. */
private class StudioAppsApi(private val context: Context) : AppsApi(MoiApi(OkHttpClient(), { null }, {})) {
    private fun asset(name: String): String? = runCatching { context.assets.open("apps/$name.json").bufferedReader().readText() }.getOrNull()

    private val vitrine: AppItem by lazy {
        MikaJson.decodeFromString(AppsList.serializer(), asset("vitrine-liste")!!).items.single()
    }

    private fun apps(): List<AppItem> {
        val groups = mapOf("accueil" to "Le potager", "listes" to "Le potager", "chiffres" to "Les pages", "textes" to "Les pages", "gestes" to "Les gestes")
        return listOf(
            vitrine.copy(project = AppProject(4, "Le jardin")),
            vitrine.copy(name = "barre", title = "Vitrine en barre du bas", nav = "bar", color = "orange", icon = "footprints"),
            vitrine.copy(
                name = "tiroir", title = "Vitrine en tiroir", nav = "menu", color = "teal", icon = "mountain", project = AppProject(5, "Association Rando Cassel"),
                screens = vitrine.screens.map { it.copy(group = groups[it.key].orEmpty()) },
            ),
            vitrine.copy(name = "meteo", title = "Météo du jardin", description = "La pluie, le gel et quand arroser, d'après la station du jardin.", icon = "cloud-rain", color = "cyan", state = AppStates.BROKEN, why = "Son service de relevés ne répond plus depuis ce matin.", project = AppProject(4, "Le jardin")),
            vitrine.copy(name = "lea", title = "Budget du foyer", description = "Les enveloppes du mois et où part l'argent commun.", icon = "wallet", color = "violet", mine = false, owner = "Léa", can = vitrine.can.copy(act = false)),
        )
    }

    override suspend fun list(): MoiApi.Result<AppsList> = MoiApi.Result.Ok(AppsList(apps()))

    override suspend fun screen(app: String, screen: String, params: Map<String, String>): MoiApi.Result<AppScreen> {
        val text = asset("vitrine-$screen" + if (app == "lea") "-lecture" else "") ?: return MoiApi.Result.Failed(MoiError(404, "Introuvable : ce n'est plus là."))
        val s = KitDecoder.screen(MikaJson.parseToJsonElement(text)) ?: return MoiApi.Result.Failed(MoiError(-1, "illisible"))
        return MoiApi.Result.Ok(s.copy(app = app, params = s.params.map { p -> params[p.key]?.let { p.copy(value = it) } ?: p }))
    }

    override suspend fun act(
        app: String,
        screen: String,
        action: String,
        values: Map<String, JsonElement>,
        params: Map<String, String>,
        confirm: Boolean,
        key: String?,
    ): MoiApi.Result<GestureDone> {
        val again = (screen(app, screen, params) as? MoiApi.Result.Ok)?.value
        return MoiApi.Result.Ok(GestureDone(message = "« $action » : c'est fait (studio).", screen = again))
    }

    override fun image(src: String): HttpUrl? = null
}
