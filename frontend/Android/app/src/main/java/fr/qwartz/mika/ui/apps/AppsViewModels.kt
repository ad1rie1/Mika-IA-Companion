package fr.qwartz.mika.ui.apps

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.SendKey
import fr.qwartz.mika.data.moi.apps.AppItem
import fr.qwartz.mika.data.moi.apps.AppScreen
import fr.qwartz.mika.data.moi.apps.AppsApi
import fr.qwartz.mika.data.moi.apps.AppsLive
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.data.moi.apps.Check
import fr.qwartz.mika.data.moi.apps.GestureDone
import fr.qwartz.mika.data.moi.apps.appsApi
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.said
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement

/*
 * Les modèles des écrans Apps (ADR 0322), testés sur la JVM contre une fausse API : la liste des apps (partagée par la
 * liste et la page d'une app : son nom, sa couleur, sa navigation, ce qu'on peut y faire) et un écran d'une app (sa
 * lecture, ses filtres, ses gestes). Rien ne se relit à intervalles : le direct (`apps`) et les gestes relisent.
 */

/** Ce que les écrans Apps prennent de la session : l'API. Un test JVM la donne sans le graphe de l'app. */
class AppsDeps(val api: AppsApi) {
    constructor(graph: AppGraph) : this(graph.appsApi())
}

/** Ce qu'un écran dit en passant : un texte, et s'il dit un échec ([danger]). */
data class AppsNotice(val text: String, val danger: Boolean = false)

/**
 * Les apps que tu peux ouvrir (`GET /api/moi/apps`), une seule lecture pour la session : la liste les montre, la page
 * d'une app y lit son nom, sa couleur, sa navigation et ce que tu peux y faire. Une relecture garde ce qui était montré.
 */
class AppsCatalogModel(deps: AppsDeps) : ViewModel() {
    private val api = deps.api

    var listing by mutableStateOf<Load<List<AppItem>>>(Load.Loading)
        private set
    var refreshing by mutableStateOf(false)
        private set
    private var started = false
    private var job: Job? = null
    private var generation = 0

    /** L'écran revient : tout lire la première fois, sinon relire sans bruit. */
    fun resume() {
        if (!started) {
            started = true
            load(keep = false)
        } else {
            load(keep = true)
        }
    }

    fun retry() = load(keep = false)

    /** Tirer pour relire (ce qui est montré reste). */
    fun pull() {
        refreshing = true
        viewModelScope.launch {
            load(keep = true).join()
            refreshing = false
        }
    }

    /** Relire sans bruit (un geste a changé l'état d'une app, un 409). Rend la lecture. */
    fun refresh(): Job = load(keep = true)

    /** Le direct : la liste a changé (le sujet `apps` sans clé). Rend la main quand c'est relu. */
    suspend fun onLive(signal: LiveSignal) {
        if (started && AppsLive.listShows(signal)) load(keep = true).join()
    }

    fun item(name: String): AppItem? = listing.valueOrNull?.firstOrNull { it.name == name }

    private fun load(keep: Boolean): Job {
        job?.cancel()
        val gen = ++generation
        if (!keep || listing !is Load.Ready) listing = Load.Loading
        val j = viewModelScope.launch {
            val got = api.list()
            if (gen != generation) return@launch
            when (got) {
                is MoiApi.Result.Ok -> listing = Load.Ready(got.value.items)
                is MoiApi.Result.Failed -> if (!(keep && listing is Load.Ready)) listing = Load.Failed(got.error)
            }
        }
        job = j
        return j
    }
}

/**
 * Un écran d'une app (`GET /api/moi/apps/<app>/<écran>`) : sa lecture, les paramètres qu'il porte (ceux qui l'ouvrent,
 * puis ses filtres changés sur place), ses gestes (`POST …/<action>`). Un geste ne part qu'une fois sur un double appui,
 * porte sa clé d'envoi, et rend l'écran relu, ou l'écran où l'app t'envoie ([went]). Une case se coche tout de suite, et
 * revient si le serveur refuse. Une relecture qui échoue garde ce qui était montré.
 */
class AppScreenModel(deps: AppsDeps, val app: String, val screen: String, opened: Map<String, String>) : ViewModel() {
    private val api = deps.api
    private val notices = Channel<AppsNotice>(Channel.BUFFERED)
    private val moves = Channel<GestureDone>(Channel.BUFFERED)

    /** Ce que les gestes disent, une fois chacun. */
    val said: Flow<AppsNotice> = notices.receiveAsFlow()

    /** Où l'app t'envoie après un geste (`go`). */
    val went: Flow<GestureDone> = moves.receiveAsFlow()

    var params by mutableStateOf(opened)
        private set
    var shown by mutableStateOf<Load<AppScreen>>(Load.Loading)
        private set
    /** Le numéro de la lecture montrée (une case revient à ce que le serveur dit à chaque relecture). */
    var version by mutableLongStateOf(0L)
        private set
    /** Les actions dont un geste est en vol. */
    var busy by mutableStateOf<Set<String>>(emptySet())
        private set
    var refreshing by mutableStateOf(false)
        private set

    private var started = false
    private var job: Job? = null
    private var typing: Job? = null
    private var generation = 0
    private val keys = HashMap<String, SendKey>()

    fun resume() {
        if (!started) {
            started = true
            load(keep = false)
        } else {
            load(keep = true)
        }
    }

    fun retry() = load(keep = false)

    /** « Actualiser » : relire, ce qui est montré reste ; [done] quand c'est relu. */
    fun refresh(done: (Boolean) -> Unit = {}) {
        refreshing = true
        viewModelScope.launch {
            val ok = load(keep = true).let { it.join(); shown is Load.Ready }
            refreshing = false
            done(ok)
        }
    }

    /** Le direct : l'app a écrit dans sa base (elle est nommée), ou tout le domaine. Rend la main quand c'est relu. */
    suspend fun onLive(signal: LiveSignal) {
        if (started && AppsLive.screenShows(app, signal)) load(keep = true).join()
    }

    /** D'autres paramètres pour le même écran (une page, un filtre posé par un lien) : il se relit sur place. */
    fun open(next: Map<String, String>) {
        if (next == params) return
        params = next
        typing?.cancel()
        load(keep = true)
    }

    /** Un filtre changé ; [typed] : une recherche qu'on tape, relue après une pause. */
    fun filter(key: String, value: String, typed: Boolean) {
        val next = AppsRules.withParam(params, key, value)
        typing?.cancel()
        if (!typed) {
            open(next)
            return
        }
        typing = viewModelScope.launch {
            delay(SEARCH_PAUSE_MS)
            open(next)
        }
    }

    fun clear() = open(AppsRules.cleared())

    private fun load(keep: Boolean): Job {
        job?.cancel()
        val gen = ++generation
        val asked = params
        if (!keep || shown !is Load.Ready) shown = Load.Loading
        val j = viewModelScope.launch {
            val got = api.screen(app, screen, asked)
            if (gen != generation) return@launch
            when (got) {
                is MoiApi.Result.Ok -> show(got.value)
                is MoiApi.Result.Failed -> if (keep && shown is Load.Ready && !got.error.gone) {
                    if (!got.error.network) notices.trySend(AppsNotice(got.error.said, danger = true))
                } else {
                    shown = Load.Failed(got.error)
                }
            }
        }
        job = j
        return j
    }

    private fun show(s: AppScreen) {
        shown = Load.Ready(s)
        version++
    }

    /**
     * Un geste : l'action [action] et ses champs ([values]). [confirm] : la personne a accepté la confirmation. Un
     * refus champ par champ (400, `fields` ; `confirmer` : la confirmation manque) passe à [refused], qui le montre sous
     * ses champs ; un autre refus se dit. [done] : le geste a abouti (la feuille se ferme).
     */
    fun act(
        action: String,
        values: Map<String, JsonElement>,
        confirm: Boolean = false,
        refused: (MoiError) -> Unit = {},
        done: () -> Unit = {},
    ) {
        if (action in busy) return
        busy = busy + action
        val key = keys.getOrPut(action) { SendKey() }
        val sending = listOf(values, params, confirm)
        val gen = generation
        viewModelScope.launch {
            val got = api.act(app, screen, action, values, params, confirm, key.of(sending))
            busy = busy - action
            when (got) {
                is MoiApi.Result.Ok -> {
                    key.settled(networkFailure = false)
                    val d = got.value
                    if (d.message.isNotBlank()) notices.trySend(AppsNotice(d.message, danger = d.tone == "danger"))
                    done()
                    when {
                        d.go != null -> moves.trySend(d)
                        d.screen != null && gen == generation -> show(d.screen)
                        else -> load(keep = true)
                    }
                }
                is MoiApi.Result.Failed -> {
                    key.settled(networkFailure = got.error.network)
                    // un refus champ par champ se montre sous ses champs ; les autres se disent
                    if (got.error.code != 400 || got.error.fields.isEmpty()) notices.trySend(AppsNotice(got.error.said, danger = true))
                    refused(got.error)
                    // ce qui est montré revient à ce que le serveur dit (une case cochée trop tôt)
                    if (!got.error.network) load(keep = true) else version++
                }
            }
        }
    }

    /** Une case cochée ou décochée : son action, ses arguments, son nouvel état si l'action le déclare. */
    fun check(c: Check, on: Boolean) {
        val s = shown.valueOrNull ?: return
        if (c.action.isEmpty() || !s.canAct) return
        act(c.action, AppsRules.checkValues(c, on, s.actions[c.action]))
    }

    companion object {
        /** La pause après une lettre tapée dans une recherche, avant de relire. */
        const val SEARCH_PAUSE_MS = 400L
    }
}
