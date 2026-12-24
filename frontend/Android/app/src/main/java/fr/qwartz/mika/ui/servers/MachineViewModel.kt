package fr.qwartz.mika.ui.servers

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.servers.Command
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.MachineShare
import fr.qwartz.mika.data.moi.servers.Relay
import fr.qwartz.mika.data.moi.servers.ServersApi
import fr.qwartz.mika.data.moi.servers.ServersDone
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.vault.VaultPerson
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/**
 * La fiche d'une machine (`Route.ServerMachine`) : la machine et ce que tu peux y faire (`can`), ce qui s'y passe (ses
 * dernières commandes), ses sessions ([feed]) ; et les gestes de ses onglets — le niveau de Mika, la clé d'hôte, les
 * commandes sensibles, les routes, les partages, la retirer. Chaque geste ne part qu'une fois à la fois ; un refus se
 * dit, la fiche se relit après chacun. Le direct (`serveurs`, cette machine nommée) la relit sans bruit.
 */
class MachineViewModel(val deps: ServersDeps, val id: Int) : ViewModel() {
    private val api: ServersApi = deps.api
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()
    private val leaving = Channel<Unit>(Channel.CONFLATED)

    /** La machine n'est plus là pour toi (retirée, ou tu ne la reçois plus) : la fiche se ferme. */
    val gone: Flow<Unit> = leaving.receiveAsFlow()

    var machine by mutableStateOf<Load<MachineDetail>>(Load.Loading)
        private set
    /** Ses dernières commandes ; `null` : en lecture. */
    var activity by mutableStateOf<List<Command>?>(null)
        private set
    /** Tes relais (ADR 0392), à choisir comme route ; vide : aucun, ou pas encore lus. */
    var relays by mutableStateOf<List<Relay>>(emptyList())
        private set
    var busy by mutableStateOf(false)
        private set
    /** Les personnes qui ont un compte (pour « Partager ») ; `null` : pas encore lues. */
    var people by mutableStateOf<Load<List<VaultPerson>>?>(null)
        private set

    val feed = SessionsFeed(api, viewModelScope, id) { say(it) }

    private var started = false
    private var generation = 0
    private var job: Job? = null

    private fun say(s: ServersSaid) {
        notices.trySend(s)
    }

    fun resume() {
        if (!started) {
            started = true
            load(keep = false, silent = false)
        } else {
            load(keep = true, silent = true)
            feed.refresh(silent = true)
        }
    }

    suspend fun onLive(signal: LiveSignal) {
        if (!started || !signal.names(Topics.SERVERS, id.toString())) return
        load(keep = true, silent = true).join()
        feed.refresh(silent = true)?.join()
    }

    fun retry() {
        load(keep = false, silent = false)
    }

    private fun load(keep: Boolean, silent: Boolean): Job {
        job?.cancel()
        val gen = ++generation
        if (!keep || machine !is Load.Ready) machine = Load.Loading
        val j = viewModelScope.launch {
            val got = api.machine(id)
            if (gen != generation) return@launch
            when (got) {
                is MoiApi.Result.Ok -> machine = Load.Ready(got.value)
                is MoiApi.Result.Failed -> {
                    if (got.error.code == 404 && machine is Load.Ready) {
                        // retirée, ou plus partagée avec toi : rien à montrer
                        leaving.trySend(Unit)
                        return@launch
                    }
                    if (keep && machine is Load.Ready) {
                        if (!silent) say(ServersSaid.of(got.error))
                    } else {
                        machine = Load.Failed(got.error)
                    }
                    return@launch
                }
            }
            // tes relais, pour ses routes : une lecture qui tombe garde ceux d'avant
            if (got.value.mine && got.value.can.address) (api.relays() as? MoiApi.Result.Ok)?.let { relays = it.value.items }
            if (gen != generation) return@launch
            val acts = api.commands("", machine = id, limit = ACTIVITY)
            if (gen != generation) return@launch
            when (acts) {
                is MoiApi.Result.Ok -> activity = acts.value.items
                is MoiApi.Result.Failed -> if (activity == null) activity = emptyList()
            }
        }
        job = j
        return j
    }

    /** Un geste : une fois à la fois ; son mot dit, puis la fiche relue. */
    private fun act(done: (ServersDone) -> ServersSaid?, call: suspend () -> MoiApi.Result<ServersDone>) {
        if (busy) return
        busy = true
        viewModelScope.launch {
            val got = call()
            busy = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    done(got.value)?.let(::say)
                    load(keep = true, silent = true)
                }
                is MoiApi.Result.Failed -> {
                    say(ServersSaid.of(got.error))
                    load(keep = true, silent = true)
                }
            }
        }
    }

    private fun current(): MachineDetail? = machine.valueOrNull

    // ── Ce que Mika peut y faire ──

    fun setLevel(level: String) {
        val m = current() ?: return
        if (!m.can.level || level == m.level) return
        act({ ServersSaid.Res(R.string.sv_said_level, listOf(ServersWords.levelOf(level).label, ServersWords.clean(m.key))) }) { api.setLevel(id, level) }
    }

    fun addSensitive(pattern: String, why: String) {
        val m = current() ?: return
        val p = pattern.trim()
        if (p.isEmpty() || !m.can.sensitive) return
        act({ ServersSaid.Res(R.string.sv_said_sensitive_added, listOf(p, ServersWords.clean(m.key))) }) { api.addSensitive(id, p, why.trim()) }
    }

    /** Une commande de la liste de départ qui ne vaut plus sur cette machine. */
    fun removeDefault(key: String) {
        val m = current() ?: return
        if (!m.can.sensitive) return
        act({ ServersSaid.Res(R.string.sv_said_sensitive_removed) }) { api.removeSensitive(id, key) }
    }

    /** Un ajout retiré, ou une commande de la liste de départ rendue à cette machine. */
    fun dropRule(rule: Int) {
        val m = current() ?: return
        if (!m.can.sensitive || rule <= 0) return
        act({ ServersSaid.Res(R.string.sv_said_sensitive_dropped) }) { api.dropSensitive(id, rule) }
    }

    // ── La clé d'hôte, les routes ──

    fun forgetHostKey() {
        val m = current() ?: return
        if (!m.can.hostKey) return
        act({ ServersSaid.Res(R.string.sv_said_host_key_forgotten) }) { api.forgetHostKey(id) }
    }

    /** Une route allumée ou éteinte (au propriétaire seul) ; au moins une reste. */
    fun setRoute(route: String, on: Boolean) {
        val m = current() ?: return
        if (!m.can.address) return
        val now = m.routes.map { it.route }
        saveRoutes(now, if (on) (now + route).distinct() else now - route)
    }

    /** Le relais par où passer (ADR 0392), à la place de celui qu'elle avait ; [on] faux : plus aucun. */
    fun setRelay(relay: Int, on: Boolean) {
        val m = current() ?: return
        if (!m.can.address) return
        val now = m.routes.map { it.route }
        val others = m.routes.filter { it.kind != ServersForms.ROUTE_RELAY }.map { it.route }
        saveRoutes(now, ServersForms.routesToSave(m.routes, if (on) others + ServersForms.relayRoute(relay) else others, relayShown = true))
    }

    private fun saveRoutes(now: List<String>, next: List<String>) {
        if (next.isEmpty()) {
            say(ServersSaid.Res(R.string.sv_form_route_needed))
            return
        }
        if (next.toSet() == now.toSet()) return
        act({ ServersSaid.Res(R.string.sv_said_routes) }) { api.editMachine(id, ServersApi.machineBody(routes = next)) }
    }

    // ── Les partages ──

    fun loadPeople() {
        if (people is Load.Ready) return
        people = Load.Loading
        viewModelScope.launch {
            people = when (val got = deps.vault.people()) {
                is MoiApi.Result.Ok -> Load.Ready(got.value.items)
                is MoiApi.Result.Failed -> Load.Failed(got.error)
            }
        }
    }

    fun share(person: String, name: String, level: String, account: Int) {
        val m = current() ?: return
        if (!m.can.share || person.isBlank()) return
        act({ ServersSaid.Res(R.string.sv_said_shared, listOf(ServersWords.clean(name))) }) { api.share(id, person, level, account) }
    }

    /** Changer ce qu'un partage donne : le même partage, l'autre niveau. */
    fun changeShare(s: MachineShare, level: String) {
        val m = current() ?: return
        if (!m.can.share || level == s.level) return
        act({ ServersSaid.Res(R.string.sv_said_share_level, listOf(ServersWords.whoName(s.person), ServersWords.shareLabel(level))) }) {
            api.share(id, s.person.key, level, s.account?.id ?: 0)
        }
    }

    fun unshare(s: MachineShare) {
        val m = current() ?: return
        if (!m.can.share) return
        act({ ServersSaid.Res(R.string.sv_said_unshared, listOf(ServersWords.whoName(s.person))) }) { api.unshare(id, s.id) }
    }

    /** « Ne plus la recevoir » : la fiche se ferme. */
    fun quit() {
        val m = current() ?: return
        if (m.myShare <= 0 || busy) return
        busy = true
        viewModelScope.launch {
            val got = api.quit(m.myShare)
            busy = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    say(ServersSaid.Res(R.string.sv_said_quit, listOf(ServersWords.clean(m.name))))
                    leaving.trySend(Unit)
                }
                is MoiApi.Result.Failed -> say(ServersSaid.of(got.error))
            }
        }
    }

    // ── La machine ──

    fun delete() {
        val m = current() ?: return
        if (!m.can.delete || busy) return
        busy = true
        viewModelScope.launch {
            val got = api.deleteMachine(id)
            busy = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    say(ServersSaid.Res(R.string.sv_said_deleted, listOf(ServersWords.clean(m.name))))
                    leaving.trySend(Unit)
                }
                is MoiApi.Result.Failed -> say(ServersSaid.of(got.error))
            }
        }
    }

    fun deleteAccount(account: Int, user: String) {
        val m = current() ?: return
        if (!m.can.accounts) return
        act({ ServersSaid.Res(R.string.sv_said_account_deleted, listOf(ServersWords.clean(user))) }) { api.deleteAccount(id, account) }
    }

    /** Fermer la session d'une autre personne (au propriétaire) : son terminal se ferme et le lui dit. */
    fun closeSession(session: Int, reason: String) {
        val m = current() ?: return
        if (!m.can.closeSessions) return
        act({ ServersSaid.Res(R.string.sv_said_session_closed) }) { api.closeSession(session, reason) }
    }

    companion object {
        /** « Ce qui s'y passe » : ses dernières commandes. */
        const val ACTIVITY = 20
    }
}
