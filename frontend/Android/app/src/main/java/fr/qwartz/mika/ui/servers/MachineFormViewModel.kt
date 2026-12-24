package fr.qwartz.mika.ui.servers

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.SendKey
import fr.qwartz.mika.data.moi.servers.AccountDraft
import fr.qwartz.mika.data.moi.servers.FormProblem
import fr.qwartz.mika.data.moi.servers.IdName
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.MachineDraft
import fr.qwartz.mika.data.moi.servers.Relay
import fr.qwartz.mika.data.moi.servers.ServersApi
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.vault.EntriesQuery
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultViews
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/** Ce que le formulaire lit avant de s'ouvrir : la machine qu'on modifie, par où rebondir, tes relais, le réseau local. */
data class MachineFormReady(
    val machine: MachineDetail?,
    val jumps: List<IdName>,
    /** Les relais à choisir (ADR 0392) ; vide : la ligne n'apparaît pas. */
    val relays: List<Relay>,
    /** Le réglage du réseau local (`reglages` → `local.mode`). */
    val localMode: String,
    /** Faux : en http hors du réseau local (pas de phrase de passe à une clé générée). */
    val secure: Boolean,
)

/**
 * Déclarer ou modifier une machine (`Route.ServerForm`), en plein écran comme le formulaire du Coffre : le nom, la clé
 * pour le code, l'adresse et le port, à quoi elle sert, les étiquettes, les comptes (un identifiant et une entrée du
 * coffre, jamais un secret tapé ici), les routes, ce que Mika peut y faire. Une modification n'envoie que ce qui change
 * ([ServersForms.changeBody]) ; l'adresse, le port, les routes et « réservé aux personnes » restent au propriétaire.
 * Une machine neuve porte sa clé d'envoi ([SendKey]) : un double appui ne la déclare qu'une fois.
 */
class MachineFormViewModel(val deps: ServersDeps) : ViewModel() {
    private val api: ServersApi = deps.api
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()
    private val finished = Channel<Int>(Channel.CONFLATED)

    /** Enregistrée : le numéro de la machine (déclarée : sa fiche remplace le formulaire). */
    val done: Flow<Int> = finished.receiveAsFlow()

    var ready by mutableStateOf<Load<MachineFormReady>>(Load.Loading)
        private set
    var draft by mutableStateOf(MachineDraft())
        private set
    var problem by mutableStateOf<FormProblem?>(null)
        private set
    var saving by mutableStateOf(false)
        private set
    /** Les entrées du coffre dont un compte peut se servir ; `null` : pas encore lues. */
    var entries by mutableStateOf<Load<List<VaultEntry>>?>(null)
        private set

    private var opened: Int? = null
    private var nextRow = 0
    private val createKey = SendKey()

    fun open(id: Int) {
        if (opened == id) return
        opened = id
        ready = Load.Loading
        problem = null
        entries = null
        viewModelScope.launch { read(id) }
    }

    fun retry() {
        val id = opened ?: return
        ready = Load.Loading
        viewModelScope.launch { read(id) }
    }

    /** Le formulaire quitté (pas un tour d'écran) : ce qu'on a tapé s'oublie. */
    fun clear() {
        opened = null
        draft = MachineDraft()
        problem = null
        entries = null
        ready = Load.Loading
    }

    private suspend fun read(id: Int) = coroutineScope {
        val settings = async { api.settings() }
        val mine = async { api.relays() }
        var m: MachineDetail? = null
        val jumps: List<IdName>
        var secure = true
        if (id > 0) {
            when (val got = api.machine(id)) {
                is MoiApi.Result.Ok -> m = got.value
                is MoiApi.Result.Failed -> {
                    settings.cancel()
                    mine.cancel()
                    ready = Load.Failed(got.error)
                    return@coroutineScope
                }
            }
            jumps = ServersForms.jumpsOf(m, emptyList())
        } else {
            when (val got = api.summary()) {
                is MoiApi.Result.Ok -> {
                    jumps = ServersForms.jumpsOf(null, got.value.machines)
                    secure = got.value.secure
                }
                is MoiApi.Result.Failed -> {
                    settings.cancel()
                    mine.cancel()
                    ready = Load.Failed(got.error)
                    return@coroutineScope
                }
            }
        }
        // le réglage du réseau local ne sert qu'à une phrase : une lecture qui tombe la tait
        val s = (settings.await() as? MoiApi.Result.Ok)?.value
        // des relais illisibles : la ligne n'apparaît pas, et celui qu'elle a reste
        val relays = ServersForms.relaysFor(m, (mine.await() as? MoiApi.Result.Ok)?.value?.items.orEmpty())
        val d = ServersForms.draftOf(m, relays)
        nextRow = d.accounts.size
        draft = d
        problem = null
        ready = Load.Ready(MachineFormReady(m, jumps, relays, s?.local?.mode ?: ServersForms.LOCAL_OPERATORS, s?.secure ?: secure))
    }

    fun edit(change: (MachineDraft) -> MachineDraft) {
        val before = draft
        draft = change(before)
        val p = problem ?: return
        val touched = when (p.field) {
            ServersForms.FIELD_NAME -> draft.name != before.name
            ServersForms.FIELD_HOST -> draft.host != before.host
            ServersForms.FIELD_PORT -> draft.port != before.port
            ServersForms.FIELD_ROUTES -> draft.server != before.server || draft.jump != before.jump || draft.jumpTo != before.jumpTo ||
                draft.relay != before.relay || draft.relayTo != before.relayTo
            else -> draft.accounts != before.accounts
        }
        if (touched) problem = null
    }

    fun addTags(typed: String) {
        if (typed.isBlank()) return
        edit { it.copy(tags = ServersForms.addTags(it.tags, typed)) }
    }

    fun dropTag(tag: String) {
        edit { it.copy(tags = it.tags - tag) }
    }

    fun addAccount() {
        val row = nextRow++
        edit { it.copy(accounts = it.accounts + AccountDraft(row = row)) }
    }

    fun dropAccount(row: Int) {
        edit { it.copy(accounts = it.accounts.filterNot { a -> a.row == row }) }
    }

    fun editAccount(row: Int, change: (AccountDraft) -> AccountDraft) {
        edit { it.copy(accounts = it.accounts.map { a -> if (a.row == row) change(a) else a }) }
    }

    /** Une entrée choisie pour un compte ; l'identifiant vide prend celui de l'entrée. */
    fun pickEntry(row: Int, e: VaultEntry) {
        editAccount(row) { a ->
            a.copy(entry = e.id, entryName = e.name, entryKind = e.kind, user = e.login.trim())
        }
    }

    /** Une clé générée depuis le formulaire : elle va au premier compte sans entrée, sinon à un compte de plus. */
    fun useMade(e: VaultEntry) {
        val list = entries?.valueOrNull
        if (list != null && list.none { it.id == e.id }) entries = Load.Ready(ServersForms.accountEntries(list + e, emptyList()))
        val empty = draft.accounts.firstOrNull { it.entry <= 0 }
        if (empty != null) {
            pickEntry(empty.row, e)
        } else {
            val row = nextRow++
            edit { it.copy(accounts = it.accounts + AccountDraft(row = row, user = e.login.trim(), entry = e.id, entryName = e.name, entryKind = e.kind)) }
        }
    }

    /** Les entrées du coffre (les tiennes et celles qu'on te partage), lues à la première feuille. */
    fun loadEntries(force: Boolean = false) {
        if (!force && (entries is Load.Ready || entries is Load.Loading)) return
        entries = Load.Loading
        viewModelScope.launch {
            val (mine, received) = coroutineScope {
                val a = async { deps.vault.entries(EntriesQuery(view = VaultViews.ALL, limit = ENTRIES_LIMIT)) }
                val b = async { deps.vault.entries(EntriesQuery(view = VaultViews.RECEIVED, limit = ENTRIES_LIMIT)) }
                a.await() to b.await()
            }
            entries = when {
                mine is MoiApi.Result.Failed && received is MoiApi.Result.Failed -> Load.Failed(mine.error)
                else -> Load.Ready(
                    ServersForms.accountEntries(
                        (mine as? MoiApi.Result.Ok)?.value?.items.orEmpty(),
                        (received as? MoiApi.Result.Ok)?.value?.items.orEmpty(),
                    ),
                )
            }
        }
    }

    fun save() {
        if (saving) return
        val r = ready.valueOrNull ?: return
        val d = draft
        val p = ServersForms.check(d)
        if (p != null) {
            problem = p
            notices.trySend(ServersSaid.Text(p.text))
            return
        }
        saving = true
        viewModelScope.launch {
            val m = r.machine
            if (m == null) create(d) else update(m, d)
            saving = false
        }
    }

    private fun fail(e: MoiError) {
        val field = e.fields.keys.firstOrNull { it in FIELDS }
        if (field != null) problem = FormProblem(field, e.fields.getValue(field))
        notices.trySend(ServersSaid.of(e))
    }

    private suspend fun create(d: MachineDraft) {
        val body = ServersForms.createBody(d)
        val key = createKey.of(body)
        val got = api.createMachine(body, key)
        createKey.settled(got is MoiApi.Result.Failed && got.error.network)
        val id = when (got) {
            is MoiApi.Result.Ok -> got.value.machine?.id ?: 0
            is MoiApi.Result.Failed -> {
                fail(got.error)
                return
            }
        }
        if (id <= 0) {
            notices.trySend(ServersSaid.Res(R.string.sv_form_unknown))
            return
        }
        // la machine est déclarée : un compte refusé se dit, la fiche s'ouvre quand même (on le reprend par ✎)
        for (a in ServersForms.filledAccounts(d)) {
            val made = api.createAccount(id, ServersForms.accountCreateBody(a, canPeopleOnly = true))
            if (made is MoiApi.Result.Failed) {
                notices.trySend(ServersSaid.Res(R.string.sv_form_account_refused, listOf(ServersWords.clean(a.user.trim()), made.error.message)))
                finished.trySend(id)
                return
            }
        }
        notices.trySend(ServersSaid.Res(R.string.sv_said_declared))
        finished.trySend(id)
    }

    private suspend fun update(m: MachineDetail, d: MachineDraft) {
        ServersForms.changeBody(m, d)?.let { change ->
            val got = api.editMachine(m.id, change)
            if (got is MoiApi.Result.Failed) {
                fail(got.error)
                return
            }
        }
        ServersForms.levelChange(m, d)?.let { level ->
            val got = api.setLevel(m.id, level)
            if (got is MoiApi.Result.Failed) {
                fail(got.error)
                return
            }
        }
        val plan = ServersForms.accountPlan(m, d)
        for (old in plan.drop) {
            val got = api.deleteAccount(m.id, old.id)
            if (got is MoiApi.Result.Failed) {
                fail(got.error)
                return
            }
        }
        for (a in plan.create) {
            val got = api.createAccount(m.id, ServersForms.accountCreateBody(a, m.can.peopleOnly))
            if (got is MoiApi.Result.Failed) {
                fail(got.error)
                return
            }
        }
        for ((old, a) in plan.edit) {
            val got = api.editAccount(m.id, old.id, ServersForms.accountEditBody(a, m.can.peopleOnly))
            if (got is MoiApi.Result.Failed) {
                fail(got.error)
                return
            }
        }
        notices.trySend(ServersSaid.Res(R.string.sv_said_saved, listOf(ServersWords.clean(d.name.trim()))))
        finished.trySend(m.id)
    }

    companion object {
        /** Au plus tant d'entrées lues par vue (comme le web). */
        const val ENTRIES_LIMIT = 200
        private val FIELDS = setOf(ServersForms.FIELD_NAME, ServersForms.FIELD_HOST, ServersForms.FIELD_PORT, ServersForms.FIELD_ROUTES)
    }
}
