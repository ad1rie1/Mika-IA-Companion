package fr.qwartz.mika.ui.servers

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.servers.Command
import fr.qwartz.mika.data.moi.servers.ServerLimits
import fr.qwartz.mika.data.moi.servers.ServersApi
import fr.qwartz.mika.data.moi.servers.ServersSummary
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.Session
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/**
 * Les sessions (toutes, ou celles d'une machine : [machine]) et la recherche dans leurs commandes, partagées par
 * l'onglet Sessions de la rubrique et celui d'une fiche : la première page puis la suite, la puce « qui », la
 * recherche (le serveur cherche dans les commandes, jamais dans le texte des écrans). Une relecture qui tombe garde ce
 * qui était montré.
 */
class SessionsFeed(private val api: ServersApi, private val scope: CoroutineScope, private val machine: Int, private val say: (ServersSaid) -> Unit) {
    var sessions by mutableStateOf<Load<List<Session>>>(Load.Loading)
        private set
    var more by mutableStateOf(false)
        private set
    var loadingMore by mutableStateOf(false)
        private set
    var who by mutableStateOf(ServersWords.WHO_ALL)
        private set
    var query by mutableStateOf("")
        private set
    /** Les commandes trouvées ; `null` : aucune recherche. */
    var found by mutableStateOf<Load<List<Command>>?>(null)
        private set
    var foundMore by mutableStateOf(false)
        private set

    private var started = false
    private var generation = 0
    private var searchGeneration = 0
    private var job: Job? = null
    private var searchJob: Job? = null

    /** La première fois qu'on les montre. */
    fun start() {
        if (started) return
        started = true
        load(keep = false, silent = false)
    }

    /** Relire (le direct, tirer pour relire) ; rien tant qu'elles n'ont jamais été montrées. */
    fun refresh(silent: Boolean): Job? {
        if (!started) return null
        if (query.isNotBlank()) runSearch(keep = true)
        return load(keep = true, silent = silent)
    }

    fun retry() {
        load(keep = false, silent = false)
    }

    private fun load(keep: Boolean, silent: Boolean): Job {
        job?.cancel()
        val gen = ++generation
        if (!keep || sessions !is Load.Ready) sessions = Load.Loading
        val j = scope.launch {
            val got = api.sessions(machine = machine, limit = ServerLimits.PAGE)
            if (gen != generation) return@launch
            when (got) {
                is MoiApi.Result.Ok -> {
                    val fresh = got.value.items
                    val cur = sessions.valueOrNull
                    // la suite déjà lue reste, si le début n'a pas bougé
                    sessions = Load.Ready(if (cur != null && cur.size > fresh.size && cur.take(fresh.size) == fresh) cur else fresh)
                    if (cur == null || cur.size <= fresh.size) more = got.value.more
                }
                is MoiApi.Result.Failed -> if (keep && sessions is Load.Ready) {
                    if (!silent) say(ServersSaid.of(got.error))
                } else {
                    sessions = Load.Failed(got.error)
                }
            }
        }
        job = j
        return j
    }

    /** La suite, en fin de liste (sans doubler une session déjà lue). */
    fun loadMore() {
        val cur = sessions.valueOrNull ?: return
        if (loadingMore || !more) return
        val gen = generation
        loadingMore = true
        scope.launch {
            val got = api.sessions(machine = machine, offset = cur.size, limit = ServerLimits.PAGE)
            loadingMore = false
            if (gen != generation) return@launch
            when (got) {
                is MoiApi.Result.Ok -> {
                    val now = sessions.valueOrNull ?: return@launch
                    val known = now.mapTo(HashSet()) { it.id }
                    val added = got.value.items.filter { it.id !in known }
                    sessions = Load.Ready(now + added)
                    more = got.value.more && added.isNotEmpty()
                }
                is MoiApi.Result.Failed -> say(ServersSaid.of(got.error))
            }
        }
    }

    fun pickWho(w: String) {
        who = w
    }

    /** Ce qu'on tape : le serveur cherche après un court silence ; vide, la liste revient. */
    fun search(text: String) {
        query = text.take(ServerLimits.SEARCH)
        searchJob?.cancel()
        if (query.isBlank()) {
            searchGeneration++
            found = null
            foundMore = false
            return
        }
        searchJob = scope.launch {
            delay(SEARCH_DEBOUNCE_MS)
            runSearch(keep = true).join()
        }
    }

    /** « Essaie : … » : chercher tout de suite. */
    fun tryWords(text: String) {
        query = text.take(ServerLimits.SEARCH)
        searchJob?.cancel()
        searchJob = runSearch(keep = false)
    }

    private fun runSearch(keep: Boolean): Job {
        val gen = ++searchGeneration
        val q = query.trim()
        if (!keep || found !is Load.Ready) found = Load.Loading
        return scope.launch {
            val got = api.commands(q, machine = machine, limit = SEARCH_LIMIT)
            if (gen != searchGeneration) return@launch
            when (got) {
                is MoiApi.Result.Ok -> {
                    found = Load.Ready(got.value.items)
                    foundMore = got.value.more
                }
                is MoiApi.Result.Failed -> if (found is Load.Ready) say(ServersSaid.of(got.error)) else found = Load.Failed(got.error)
            }
        }
    }

    /** Les sessions que la puce « qui » laisse voir. */
    fun shown(): List<Session> = sessions.valueOrNull.orEmpty().filter { ServersWords.whoMatches(it.who, who) }

    /** Les commandes trouvées que la puce « qui » laisse voir. */
    fun shownFound(): List<Command> = found?.valueOrNull.orEmpty().filter { ServersWords.whoMatches(it.who, who) }

    companion object {
        const val SEARCH_DEBOUNCE_MS = 350L
        const val SEARCH_LIMIT = 100
    }
}

/**
 * La rubrique Serveurs (`Route.Servers`) : le résumé (tes machines, celles qu'on te partage, « À voir », tes sessions
 * ouvertes), la puce Toutes · À toi · Partagées, et l'onglet Sessions ([feed]). Le direct (`serveurs`) relit sans
 * bruit ; une relecture qui tombe garde ce qui était montré.
 */
class ServersListViewModel(val deps: ServersDeps) : ViewModel() {
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()

    var summary by mutableStateOf<Load<ServersSummary>>(Load.Loading)
        private set
    var filter by mutableStateOf(ServersWords.FILTER_ALL)
        private set
    var refreshing by mutableStateOf(false)
        private set

    val feed = SessionsFeed(deps.api, viewModelScope, 0) { notices.trySend(it) }

    private var started = false
    private var generation = 0
    private var job: Job? = null

    fun resume() {
        if (!started) {
            started = true
            load(keep = false, silent = false)
        } else {
            load(keep = true, silent = true)
            feed.refresh(silent = true)
        }
    }

    /** Le direct (ADR 0308) : une de tes machines a changé, ou une qu'on te partage. */
    suspend fun onLive(signal: LiveSignal) {
        if (!started || !signal.touches(Topics.SERVERS)) return
        load(keep = true, silent = true).join()
        feed.refresh(silent = true)?.join()
    }

    fun pull() {
        refreshing = true
        viewModelScope.launch {
            load(keep = true, silent = false).join()
            feed.refresh(silent = false)?.join()
            refreshing = false
        }
    }

    fun retry() {
        load(keep = false, silent = false)
    }

    fun pickFilter(f: String) {
        filter = f
    }

    private fun load(keep: Boolean, silent: Boolean): Job {
        job?.cancel()
        val gen = ++generation
        if (!keep || summary !is Load.Ready) summary = Load.Loading
        val j = viewModelScope.launch {
            val got = deps.api.summary()
            if (gen != generation) return@launch
            when (got) {
                is MoiApi.Result.Ok -> summary = Load.Ready(got.value)
                is MoiApi.Result.Failed -> if (keep && summary is Load.Ready) {
                    if (!silent) notices.trySend(ServersSaid.of(got.error))
                } else {
                    summary = Load.Failed(got.error)
                }
            }
        }
        job = j
        return j
    }
}
