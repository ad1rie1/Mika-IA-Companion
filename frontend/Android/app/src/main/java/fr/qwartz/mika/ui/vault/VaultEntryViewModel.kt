package fr.qwartz.mika.ui.vault

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.vault.EntryShares
import fr.qwartz.mika.data.moi.vault.HistoryLine
import fr.qwartz.mika.data.moi.vault.OpenActions
import fr.qwartz.mika.data.moi.vault.OpenPart
import fr.qwartz.mika.data.moi.vault.OpenedValue
import fr.qwartz.mika.data.moi.vault.ShownCode
import fr.qwartz.mika.data.moi.vault.ShownValues
import fr.qwartz.mika.data.moi.vault.TotpCode
import fr.qwartz.mika.data.moi.vault.TotpCodes
import fr.qwartz.mika.data.moi.vault.VaultDone
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultGates
import fr.qwartz.mika.data.moi.vault.VaultLimits
import fr.qwartz.mika.data.moi.vault.VaultPerson
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.secretKey
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/** Ce que l'historique montre : ses lignes lues (la première page et la suite), combien en tout, pour quel filtre. */
data class HistoryList(val filter: String = "", val items: List<HistoryLine> = emptyList(), val total: Int = 0, val more: Boolean = false)

/** L'invite qui garde une ouverture : l'empreinte ou le code du téléphone (`Unlock`), posée par l'écran. */
typealias Gate = suspend () -> UnlockResult

/**
 * Une entrée du Coffre (`Route.VaultEntry`) : sa fiche, ses partages, son historique ; ou une carte qu'on te tend
 * (`c<n>`), sa seule fiche. Aucune valeur n'est lue sans geste : révéler, copier, le code 2FA passent par l'empreinte
 * ([Gate]) puis par le `POST` de l'API, qui l'inscrit à l'historique ; une valeur révélée se masque d'elle-même après
 * `hide_after_s`, un code à la fin de sa période. Elles ne vivent qu'ici, en mémoire ([ShownValues], [TotpCodes]) — et
 * l'écran qu'on quitte les efface ([hideAll]) : une valeur dont la réponse arrive après n'est plus montrée.
 *
 * Ce qui la donne à quelqu'un d'autre (partager, tendre une carte) demande l'empreinte aussi ([VaultGates]) ; retirer,
 * non. En `http` hors de la maison, rien ne s'ouvre ([VaultDeps.insecure]).
 *
 * Un modèle pour toutes les entrées de la session (porté par l'activité) : un geste commencé sur une entrée ne dit rien
 * et ne ferme rien sur une autre ouverte avant sa réponse ([opening]).
 */
class VaultEntryViewModel(private val deps: VaultDeps) : ViewModel() {
    private val api = deps.api
    private val notices = Channel<VaultSaid>(Channel.BUFFERED)
    private val leaving = Channel<Unit>(Channel.CONFLATED)

    val said: Flow<VaultSaid> = notices.receiveAsFlow()

    /** L'entrée n'est plus là pour toi (supprimée, partage quitté, carte retirée) : l'écran revient en arrière. */
    val gone: Flow<Unit> = leaving.receiveAsFlow()

    var route by mutableStateOf<Route.VaultEntry?>(null)
        private set
    var entry by mutableStateOf<Load<VaultEntry>>(Load.Loading)
        private set
    var summary by mutableStateOf<VaultSummary?>(null)
        private set
    var shares by mutableStateOf<Load<EntryShares>>(Load.Loading)
        private set
    var history by mutableStateOf<Load<HistoryList>>(Load.Loading)
        private set
    var historyFilter by mutableStateOf("")
        private set
    var people by mutableStateOf<List<VaultPerson>>(emptyList())
        private set
    var busy by mutableStateOf(false)
        private set

    private val shown = ShownValues(deps.clock)
    private val codes = TotpCodes(deps.clock)
    /** Ce qui se montre a changé (une valeur révélée, masquée, un code) : l'écran se redessine. */
    var shownVersion by mutableIntStateOf(0)
        private set

    private var loading: Job? = null
    private var generation = 0
    /** L'entrée ouverte : change avec elle ; un geste la retient en commençant, et ne pose rien sur une autre. */
    private var opening = 0
    /** Ce qui se montre : change à chaque [hideAll] ; une valeur arrivée après ne se montre pas. */
    private var epoch = 0

    private val hideAfter: Int get() = summary?.hideAfterS ?: 30

    /** Le serveur est en `http` hors de la maison : la page le dit (rien ne s'y ouvre). */
    val insecure: Boolean get() = deps.insecure(summary)

    /** La carte qu'on ouvre (`c<n>`), sinon l'entrée. */
    private val cardRef: String get() = route?.card.orEmpty()
    private val id: Int get() = route?.id ?: 0
    /** La clé des valeurs montrées de cet écran. */
    private val ref: String get() = cardRef.ifBlank { "e$id" }

    /** Un mot, pour l'entrée où le geste a commencé ([from]) : rien sur une autre. */
    private fun say(s: VaultSaid, from: Int = opening) {
        if (from == opening) notices.trySend(s)
    }

    /** En `http` hors de la maison : rien ne s'ouvre ici, et l'écran le dit. */
    private fun refusedHere(): Boolean {
        if (!insecure) return false
        say(VaultSaid.Insecure)
        return true
    }

    /** Ouvrir une entrée (ou un de ses onglets) ; la même entrée garde ce qu'elle a lu. */
    fun open(r: Route.VaultEntry) {
        val before = route
        route = r
        if (before == null || before.id != r.id || before.card != r.card) {
            // une autre entrée : ce que la précédente avait à dire (ou son départ) ne la suit pas
            opening++
            while (notices.tryReceive().isSuccess) Unit
            while (leaving.tryReceive().isSuccess) Unit
            hideAll()
            entry = Load.Loading
            shares = Load.Loading
            history = Load.Loading
            historyFilter = ""
            load(silent = false)
        } else {
            loadTab(r.tab, silent = true)
        }
    }

    fun retry() = load(silent = false)

    /** L'écran revient : il relit sans bruit. */
    fun resume() {
        if (route != null && entry !is Load.Loading) load(silent = true)
    }

    /** Le direct : cette entrée nommée (ou tout le coffre) — elle et l'onglet ouvert se relisent. */
    suspend fun onLive(s: LiveSignal) {
        if (route == null) return
        if (s.names(Topics.VAULT, id.toString()) || (cardRef.isNotBlank() && s.touches(Topics.VAULT))) load(silent = true).join()
    }

    private fun load(silent: Boolean): Job {
        loading?.cancel()
        val gen = ++generation
        val r = route ?: return Job()
        val job = viewModelScope.launch {
            if (summary == null || silent) (api.summary() as? MoiApi.Result.Ok)?.let { if (gen == generation) summary = it.value }
            val got = if (r.card.isNotBlank()) api.card(r.card) else api.entry(r.id)
            if (gen != generation) return@launch
            when (got) {
                is MoiApi.Result.Ok -> entry = Load.Ready(got.value)
                is MoiApi.Result.Failed -> if (silent && entry is Load.Ready && !got.error.gone) say(VaultSaid.of(got.error)) else entry = Load.Failed(got.error)
            }
            val x = entry.valueOrNull ?: return@launch
            // la fiche dit à qui elle est partagée : ses partages se lisent aussi
            if (r.tab == TAB_SHARES || (r.tab == TAB_SHEET && x.mine && x.shared) || (!x.mine && x.can.quit)) readShares(gen)
            if (r.tab == TAB_HISTORY && x.can.history) readHistory(gen, append = false)
        }
        loading = job
        return job
    }

    private fun loadTab(tab: String, silent: Boolean) {
        val x = entry.valueOrNull ?: return
        viewModelScope.launch {
            val gen = generation
            if (tab == TAB_SHARES && (shares !is Load.Ready || silent)) readShares(gen)
            if (tab == TAB_HISTORY && x.can.history && history !is Load.Ready) readHistory(gen, append = false)
        }
    }

    private suspend fun readShares(gen: Int) {
        if (cardRef.isNotBlank()) return
        val got = api.shares(id)
        if (gen != generation) return
        when (got) {
            is MoiApi.Result.Ok -> shares = Load.Ready(got.value)
            is MoiApi.Result.Failed -> if (shares !is Load.Ready) shares = Load.Failed(got.error)
        }
    }

    private suspend fun readHistory(gen: Int, append: Boolean) {
        if (cardRef.isNotBlank()) return
        val f = historyFilter
        val cur = history.valueOrNull?.takeIf { append && it.filter == f }
        val got = api.history(id, f, offset = cur?.items?.size ?: 0, limit = VaultLimits.HISTORY_PAGE)
        if (gen != generation || f != historyFilter) return
        when (got) {
            is MoiApi.Result.Ok -> {
                val items = (cur?.items.orEmpty()) + got.value.items
                history = Load.Ready(HistoryList(f, items, got.value.total, got.value.more))
            }
            is MoiApi.Result.Failed -> if (cur != null) say(VaultSaid.of(got.error)) else history = Load.Failed(got.error)
        }
    }

    fun filterHistory(f: String) {
        if (f == historyFilter) return
        historyFilter = f
        history = Load.Loading
        viewModelScope.launch { readHistory(generation, append = false) }
    }

    fun moreHistory() {
        viewModelScope.launch { readHistory(generation, append = true) }
    }

    fun retryTab(tab: String) {
        viewModelScope.launch {
            if (tab == TAB_SHARES) {
                shares = Load.Loading
                readShares(generation)
            } else {
                history = Load.Loading
                readHistory(generation, append = false)
            }
        }
    }

    // ── Ce qui se montre ──

    /** La valeur de [part] tant qu'elle se montre (`secret`, `notes`, `field:4`, `version:7`). */
    fun shownValue(part: String): String? {
        shownVersion // lu : l'écran se redessine quand elle change
        return shown.get(secretKey(ref, part))
    }

    /** Le code 2FA montré, ou `null`. Relu chaque seconde par l'écran pour son anneau. */
    fun shownCode(): ShownCode? {
        shownVersion
        return codes.get(ref)
    }

    /** Tout masquer (l'écran qu'on quitte) : une valeur demandée avant et arrivée après ne se montrera pas. */
    fun hideAll() {
        epoch++
        shown.hideAll()
        codes.clear()
        shownVersion++
    }

    /** Une échéance : quand elle passe, ce qui s'efface s'efface (une attente, pas une boucle). */
    private fun expireIn(ms: Long) {
        viewModelScope.launch {
            delay(ms + 50)
            if (shown.sweep() or codes.sweep()) shownVersion++
        }
    }

    private suspend fun passes(gate: Gate): Boolean = when (val r = gate()) {
        UnlockResult.Ok -> true
        UnlockResult.Canceled -> false
        UnlockResult.NoLock -> {
            say(VaultSaid.NoLock)
            false
        }
        is UnlockResult.Failed -> {
            say(VaultSaid.UnlockFailed(r.message))
            false
        }
    }

    /** Ce qu'on ouvre, retenu au geste : l'entrée (ou la carte) de ce moment-là, quoi qu'il s'ouvre ensuite. */
    private class Target(val card: String, val id: Int, val ref: String, val from: Int, val epoch: Int)

    private fun target(): Target = Target(cardRef, id, ref, opening, epoch)

    /** L'écran est-il encore celui du geste, sans avoir été masqué depuis ? */
    private fun stillShown(t: Target): Boolean = t.from == opening && t.epoch == epoch

    private suspend fun openValue(t: Target, part: OpenPart, action: String): MoiApi.Result<OpenedValue> =
        if (t.card.isNotBlank()) api.revealCard(t.card, part, action) else api.reveal(t.id, part, action)

    private suspend fun openCode(t: Target): MoiApi.Result<TotpCode> =
        if (t.card.isNotBlank()) api.cardCode(t.card) else api.code(t.id)

    private fun partKey(part: OpenPart): String = when (part.part) {
        OpenPart.FIELD -> "field:${part.number}"
        OpenPart.VERSION -> "version:${part.number}"
        else -> part.part
    }

    /** Révéler [part] (l'empreinte d'abord), ou la masquer si elle se montre. */
    fun reveal(part: OpenPart, gate: Gate) {
        val key = secretKey(ref, partKey(part))
        if (shown.has(key)) {
            shown.hide(key)
            shownVersion++
            return
        }
        if (refusedHere()) return
        val t = target()
        viewModelScope.launch {
            if (!passes(gate)) return@launch
            when (val got = openValue(t, part, OpenActions.REVEALED)) {
                is MoiApi.Result.Ok -> {
                    // l'écran quitté (ou une autre entrée ouverte) avant la réponse : rien ne se remontre au retour
                    if (!stillShown(t)) return@launch
                    val s = got.value.hideAfterS.takeIf { it > 0 } ?: hideAfter
                    shown.show(key, got.value.value, s)
                    shownVersion++
                    expireIn(s * 1000L)
                    say(VaultSaid.Revealed(s), t.from)
                }
                is MoiApi.Result.Failed -> say(VaultSaid.of(got.error), t.from)
            }
        }
    }

    /** Copier [part] (l'empreinte d'abord) : le presse-papier la tient [hideAfter] secondes, marquée sensible. */
    fun copy(part: OpenPart, gate: Gate) {
        if (refusedHere()) return
        val t = target()
        viewModelScope.launch {
            if (!passes(gate)) return@launch
            when (val got = openValue(t, part, OpenActions.COPIED)) {
                is MoiApi.Result.Ok -> {
                    val s = got.value.hideAfterS.takeIf { it > 0 } ?: hideAfter
                    deps.clipboard.copy(got.value.value, s)
                    say(VaultSaid.Copied(s), t.from)
                }
                is MoiApi.Result.Failed -> say(VaultSaid.of(got.error), t.from)
            }
        }
    }

    /** L'identifiant, ou un champ en clair : ils sont dans la fiche, pas de quoi demander l'empreinte. */
    fun copyPlain(text: String) {
        if (text.isEmpty()) return
        deps.clipboard.copy(text, hideAfter)
        say(VaultSaid.LoginCopied(hideAfter))
    }

    /** Le code 2FA du moment (l'empreinte d'abord), montré jusqu'à la fin de sa période. */
    fun showCode(gate: Gate) {
        if (refusedHere()) return
        val t = target()
        viewModelScope.launch {
            if (!passes(gate)) return@launch
            when (val got = openCode(t)) {
                is MoiApi.Result.Ok -> {
                    if (!stillShown(t)) return@launch
                    codes.set(t.ref, got.value)
                    shownVersion++
                    expireIn(got.value.remaining * 1000L)
                }
                is MoiApi.Result.Failed -> say(VaultSaid.of(got.error), t.from)
            }
        }
    }

    fun copyCode(gate: Gate) {
        if (refusedHere()) return
        val t = target()
        viewModelScope.launch {
            if (!passes(gate)) return@launch
            when (val got = openCode(t)) {
                is MoiApi.Result.Ok -> {
                    if (stillShown(t)) {
                        codes.set(t.ref, got.value)
                        shownVersion++
                        expireIn(got.value.remaining * 1000L)
                    }
                    deps.clipboard.copy(got.value.code, hideAfter)
                    say(VaultSaid.CodeCopied(hideAfter), t.from)
                }
                is MoiApi.Result.Failed -> say(VaultSaid.of(got.error), t.from)
            }
        }
    }

    // ── Les gestes ──

    /**
     * Un geste qui rend l'entrée : elle remplace celle montrée, son mot se dit ; [then] après. Une autre entrée ouverte
     * avant la réponse n'en reçoit rien : ni la ligne, ni le mot, ni [then] (un départ, une relecture).
     */
    private fun write(call: suspend () -> MoiApi.Result<VaultDone>, then: (suspend () -> Unit)? = null) {
        if (busy) return
        busy = true
        val from = opening
        viewModelScope.launch {
            when (val got = call()) {
                is MoiApi.Result.Ok -> if (from == opening) {
                    got.value.entry?.let { e ->
                        val cur = entry.valueOrNull
                        // une ligne rendue n'a ni champs ni onglets : on garde ceux de la fiche, la relecture suit
                        entry = Load.Ready(if (cur != null) e.copy(fields = cur.fields, versionsList = cur.versionsList, reusedWith = cur.reusedWith, can = cur.can, counts = cur.counts) else e)
                    }
                    if (got.value.message.isNotBlank()) say(VaultSaid.Text(got.value.message), from)
                    then?.invoke()
                    load(silent = true)
                }
                is MoiApi.Result.Failed -> say(VaultSaid.of(got.error), from)
            }
            busy = false
        }
    }

    /** Un geste qui donne la valeur à quelqu'un d'autre : l'empreinte d'abord ([VaultGates]), puis [write]. */
    private fun give(needsUnlock: Boolean, gate: Gate, call: suspend () -> MoiApi.Result<VaultDone>, then: (suspend () -> Unit)? = null) {
        if (busy) return
        if (!needsUnlock) {
            write(call, then)
            return
        }
        val from = opening
        viewModelScope.launch {
            if (passes(gate) && from == opening) write(call, then)
        }
    }

    fun favorite() {
        val x = entry.valueOrNull ?: return
        write({ api.favorite(x.id, !x.favorite) })
    }

    /**
     * Ce que Mika en fait : choisir un niveau le pose sur l'entrée (la fiche n'a pas de tuile « Comme la catégorie » ;
     * le formulaire, si). La tuile déjà allumée ne change rien — un niveau hérité de sa catégorie le reste, il ne se
     * fige pas en silence.
     */
    fun level(level: String) {
        val x = entry.valueOrNull ?: return
        if (level == x.level) return
        write({ api.level(x.id, level) })
    }

    /** Déplacer vers [category] ; une catégorie partagée la donne à ses personnes : l'empreinte d'abord. */
    fun move(category: Int, gate: Gate) {
        val x = entry.valueOrNull ?: return
        if (category == x.category) return
        val target = summary?.categories?.firstOrNull { it.id == category }
        give(VaultGates.moveNeedsUnlock(target), gate, { api.move(x.id, category) })
    }

    fun keepTwin() {
        val x = entry.valueOrNull ?: return
        write({ api.edit(x.id, kotlinx.serialization.json.JsonObject(mapOf("twin" to kotlinx.serialization.json.JsonPrimitive(0)))) })
    }

    fun restore(version: Int) {
        val x = entry.valueOrNull ?: return
        write({ api.restore(x.id, version) }) { hideAll() }
    }

    fun delete() {
        val x = entry.valueOrNull ?: return
        write({ api.delete(x.id) }) {
            hideAll()
            leaving.trySend(Unit)
        }
    }

    fun loadPeople() {
        viewModelScope.launch {
            (api.people() as? MoiApi.Result.Ok)?.let { people = it.value.items }
        }
    }

    /** Partager (`utiliser`, `modifier`) ou faire passer (une carte, [how] = `carte`) : l'empreinte d'abord. */
    fun share(person: String, how: String, gate: Gate) {
        val x = entry.valueOrNull ?: return
        give(VaultGates.shareNeedsUnlock(how), gate, { if (how == HOW_CARD) api.giveCard(x.id, person) else api.share(x.id, person, how) }) { readShares(generation) }
    }

    /** Le niveau d'un partage direct (l'empreinte d'abord) ; vide : le retirer, sans elle. */
    fun setShare(person: String, level: String, gate: Gate) {
        val x = entry.valueOrNull ?: return
        give(VaultGates.shareNeedsUnlock(level), gate, { api.share(x.id, person, level) }) { readShares(generation) }
    }

    fun dropCard(ref: String) {
        write({ api.dropCard(ref) }) {
            if (cardRef.isNotBlank()) leaving.trySend(Unit) else readShares(generation)
        }
    }

    fun dropLink(link: Int) {
        val x = entry.valueOrNull ?: return
        write({ api.dropLink(x.id, link) }) { readShares(generation) }
    }

    /** « Ne plus la recevoir » : le partage [share] (de l'entrée, ou de sa catégorie). */
    fun quit(share: Int) {
        write({ api.quitShare(share) }) {
            hideAll()
            leaving.trySend(Unit)
        }
    }

    override fun onCleared() {
        shown.hideAll()
        codes.clear()
    }

    companion object {
        const val TAB_SHEET = "fiche"
        const val TAB_SHARES = "partages"
        const val TAB_HISTORY = "historique"
    }
}
