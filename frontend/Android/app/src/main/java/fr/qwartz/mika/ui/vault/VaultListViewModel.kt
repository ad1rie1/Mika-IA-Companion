package fr.qwartz.mika.ui.vault

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.vault.EntriesQuery
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultLimits
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultViews
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/** Ce que la liste montre : la vue, la recherche et le tri lus, ses entrées (la première page et la suite), combien. */
data class VaultListing(
    val view: String = VaultViews.ALL,
    val q: String = "",
    val sort: String = VaultViews.SORT_NAME,
    val items: List<VaultEntry> = emptyList(),
    val total: Int = 0,
)

/**
 * La liste du Coffre (`Route.Vault`) : le résumé (tes catégories, les compteurs, la santé), une vue (Tout, Favoris, une
 * catégorie, À revoir, Partagées avec moi, Que tu partages), la recherche (le serveur cherche : le nom, la clé,
 * l'identifiant, un site), le tri, la suite en fin de liste. Rien d'une valeur : une liste n'en porte jamais. Le direct
 * (`coffre`) la relit sans bruit ; une relecture qui tombe garde ce qui était montré.
 */
class VaultListViewModel(val deps: VaultDeps) : ViewModel() {
    private val api = deps.api
    private val notices = Channel<VaultSaid>(Channel.BUFFERED)

    /** Le sort des gestes, une fois chacun. */
    val said: Flow<VaultSaid> = notices.receiveAsFlow()

    var view by mutableStateOf(VaultViews.ALL)
        private set
    var query by mutableStateOf("")
        private set
    var sort by mutableStateOf(VaultViews.SORT_NAME)
        private set
    var summary by mutableStateOf<Load<VaultSummary>>(Load.Loading)
        private set
    var listing by mutableStateOf<Load<VaultListing>>(Load.Loading)
        private set
    /** Ce qu'on te partage (pour « de Léa et Julien », en tête de Tout). */
    var received by mutableStateOf<List<VaultEntry>>(emptyList())
        private set
    var refreshing by mutableStateOf(false)
        private set
    var loadingMore by mutableStateOf(false)
        private set
    var moreError by mutableStateOf("")
        private set

    private var started = false
    private var generation = 0
    private var listJob: Job? = null
    private var searchJob: Job? = null

    private fun say(s: VaultSaid) {
        notices.trySend(s)
    }

    /** La vue que la route demande : une autre se lit de zéro. */
    fun show(v: String) {
        val k = VaultWords.known(v)
        if (k == view) return
        view = k
        if (started) load(keep = false, silent = false)
    }

    /** L'écran revient : tout lire la première fois, sinon relire sans bruit. */
    fun resume() {
        if (!started) {
            started = true
            load(keep = false, silent = false)
        } else {
            load(keep = true, silent = true)
        }
    }

    /** Le direct (ADR 0308) : son coffre a changé — le résumé et la liste se relisent sans bruit. */
    suspend fun onLive(signal: LiveSignal) {
        if (started && signal.touches(Topics.VAULT)) load(keep = true, silent = true).join()
    }

    fun pull() {
        refreshing = true
        viewModelScope.launch {
            load(keep = true, silent = false).join()
            refreshing = false
        }
    }

    fun retry() = load(keep = false, silent = false)

    fun search(text: String) {
        query = text.take(VaultLimits.SEARCH)
        searchJob?.cancel()
        searchJob = viewModelScope.launch {
            delay(SEARCH_DEBOUNCE_MS)
            load(keep = true, silent = false)
        }
    }

    fun sortBy(s: String) {
        if (s == sort) return
        sort = s
        load(keep = true, silent = false)
    }

    /**
     * Le résumé, puis la première page de la vue du moment. [keep] : ce qui est montré reste pendant la lecture (et la
     * suite déjà lue, la même vue relue sans changement devant) ; [silent] : un refus ne se dit pas.
     */
    private fun load(keep: Boolean, silent: Boolean): Job {
        listJob?.cancel()
        val gen = ++generation
        val v = view
        val q = query.trim()
        val s = sort
        if (!keep || listing !is Load.Ready) listing = Load.Loading
        loadingMore = false
        moreError = ""
        val job = viewModelScope.launch {
            when (val got = api.summary()) {
                is MoiApi.Result.Ok -> if (gen == generation) summary = Load.Ready(got.value)
                is MoiApi.Result.Failed -> if (gen == generation && summary !is Load.Ready) summary = Load.Failed(got.error)
            }
            val page = api.entries(VaultWords.queryOf(v, q, s))
            if (gen != generation) return@launch
            when (page) {
                is MoiApi.Result.Ok -> {
                    val fresh = page.value.items
                    val cur = listing.valueOrNull
                    val items = if (cur != null && cur.view == v && cur.q == q && cur.sort == s && cur.items.size > fresh.size && cur.items.take(fresh.size) == fresh) cur.items else fresh
                    listing = Load.Ready(VaultListing(v, q, s, items, page.value.total))
                }
                is MoiApi.Result.Failed -> if (keep && listing is Load.Ready) {
                    if (!silent) say(VaultSaid.of(page.error))
                } else {
                    listing = Load.Failed(page.error)
                }
            }
            // en tête de Tout : de qui vient ce qu'on te partage
            if (v == VaultViews.ALL && q.isEmpty() && (summary.valueOrNull?.counts?.received ?: 0) > 0) {
                val r = api.entries(EntriesQuery(VaultViews.RECEIVED, limit = 50))
                if (gen == generation && r is MoiApi.Result.Ok) received = r.value.items
            } else if (gen == generation && (summary.valueOrNull?.counts?.received ?: 0) == 0) {
                received = emptyList()
            }
        }
        listJob = job
        return job
    }

    /** La suite, en fin de liste (sans doubler une entrée déjà lue). */
    fun more() {
        val cur = listing.valueOrNull ?: return
        if (loadingMore || cur.items.size >= cur.total) return
        val gen = generation
        loadingMore = true
        moreError = ""
        viewModelScope.launch {
            val got = api.entries(VaultWords.queryOf(cur.view, cur.q, cur.sort).copy(offset = cur.items.size))
            if (gen != generation) return@launch
            loadingMore = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    val now = listing.valueOrNull ?: return@launch
                    val known = now.items.mapTo(HashSet()) { rowKey(it) }
                    val added = got.value.items.filter { rowKey(it) !in known }
                    val total = if (added.isEmpty()) now.items.size else got.value.total
                    listing = Load.Ready(now.copy(items = now.items + added, total = total))
                }
                is MoiApi.Result.Failed -> moreError = got.error.message
            }
        }
    }

    private companion object {
        const val SEARCH_DEBOUNCE_MS = 300L
    }
}

/** La clé d'une ligne : l'entrée, ou la carte qu'on te tend (deux cartes de la même entrée n'en font qu'une). */
internal fun rowKey(x: VaultEntry): String = x.card?.ref?.takeIf { it.isNotBlank() } ?: "e${x.id}"
