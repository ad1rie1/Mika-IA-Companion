package fr.qwartz.mika.ui.servers

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.SendKey
import fr.qwartz.mika.data.moi.servers.FormProblem
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.Procedure
import fr.qwartz.mika.data.moi.servers.ProcedureRun
import fr.qwartz.mika.data.moi.servers.ServersApi
import fr.qwartz.mika.data.moi.servers.ServersDone
import fr.qwartz.mika.data.moi.servers.ServersForms
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/** Ce qu'une procédure montre : elle, ses derniers lancements, et sa machine (ce que tu peux y faire, ses comptes). */
data class ProcedureShown(val procedure: Procedure, val runs: List<ProcedureRun>, val machine: MachineDetail)

/**
 * Une procédure, en page (`Route.ServerProcedure`) : ses étapes, pourquoi, son historique ; et les décisions de son
 * propriétaire — Valider (sur l'empreinte de ce qu'on lit, `seen`, ADR 0333), Valider et lancer, Lancer, Refuser,
 * son heure, retirer la validation, la supprimer. Le direct (`serveurs`, sa machine nommée) la relit sans bruit.
 */
class ProcedureViewModel(val deps: ServersDeps, val id: Int, val machine: Int) : ViewModel() {
    private val api: ServersApi = deps.api
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()
    private val leaving = Channel<Unit>(Channel.CONFLATED)

    /** Refusée, supprimée, ou plus là : la page se ferme. */
    val gone: Flow<Unit> = leaving.receiveAsFlow()

    var shown by mutableStateOf<Load<ProcedureShown>>(Load.Loading)
        private set
    var busy by mutableStateOf(false)
        private set

    private var started = false
    private var generation = 0
    private var job: Job? = null
    private val launchKey = SendKey()

    fun resume() {
        if (!started) {
            started = true
            load(keep = false)
        } else {
            load(keep = true)
        }
    }

    suspend fun onLive(signal: LiveSignal) {
        if (!started || !signal.names(Topics.SERVERS, machine.toString())) return
        load(keep = true).join()
    }

    fun retry() {
        load(keep = false)
    }

    private fun load(keep: Boolean): Job {
        job?.cancel()
        val gen = ++generation
        if (!keep || shown !is Load.Ready) shown = Load.Loading
        val j = viewModelScope.launch {
            val (p, m) = coroutineScope {
                val a = async { api.procedure(id) }
                val b = async { api.machine(machine) }
                a.await() to b.await()
            }
            if (gen != generation) return@launch
            val failed = (p as? MoiApi.Result.Failed)?.error ?: (m as? MoiApi.Result.Failed)?.error
            if (failed != null) {
                if (failed.gone && shown is Load.Ready) {
                    leaving.trySend(Unit)
                } else if (!(keep && shown is Load.Ready)) {
                    shown = Load.Failed(failed)
                }
                return@launch
            }
            val reply = (p as MoiApi.Result.Ok).value
            shown = Load.Ready(ProcedureShown(reply.procedure, reply.runs, (m as MoiApi.Result.Ok).value))
        }
        job = j
        return j
    }

    private fun current(): ProcedureShown? = shown.valueOrNull

    private fun act(done: (ServersDone) -> ServersSaid?, leave: Boolean = false, call: suspend () -> MoiApi.Result<ServersDone>) {
        if (busy) return
        busy = true
        viewModelScope.launch {
            val got = call()
            busy = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    done(got.value)?.let { notices.trySend(it) }
                    if (leave) leaving.trySend(Unit) else load(keep = true)
                }
                is MoiApi.Result.Failed -> {
                    notices.trySend(ServersSaid.of(got.error))
                    load(keep = true)
                }
            }
        }
    }

    /** Valider ce qu'on lit (son empreinte), et la lancer tout de suite si [launch]. */
    fun validate(launch: Boolean) {
        val s = current() ?: return
        if (!s.machine.can.validate || !s.procedure.proposed) return
        if (launch && !ServersWords.connects(s.machine.level)) return
        val key = if (launch) launchKey.of("v${s.procedure.seen}") else null
        act({ ServersSaid.Res(if (launch) R.string.sv_said_validated_launched else R.string.sv_said_validated) }) {
            api.validate(id, s.procedure.seen, launch, key).also { launchKey.settled(it is MoiApi.Result.Failed && it.error.network) }
        }
    }

    fun launch() {
        val s = current() ?: return
        if (!s.machine.can.validate || s.procedure.proposed || !ServersWords.connects(s.machine.level)) return
        val key = launchKey.of("l${s.procedure.updated}|${s.runs.size}")
        act({ ServersSaid.Res(R.string.sv_said_launched, listOf(ServersWords.clean(s.procedure.name))) }) {
            api.launch(id, key).also { launchKey.settled(it is MoiApi.Result.Failed && it.error.network) }
        }
    }

    /** Refuser (une procédure proposée) ou supprimer : elle s'efface, la page se ferme. */
    fun delete() {
        val s = current() ?: return
        val refusing = s.procedure.proposed
        if (!(s.machine.can.procedures || (refusing && s.machine.can.validate))) return
        val her = s.procedure.proposedBy?.her == true
        act({
            ServersSaid.Res(
                when {
                    refusing && her -> R.string.sv_said_refused_her
                    else -> R.string.sv_said_procedure_deleted
                },
            )
        }, leave = true) { api.deleteProcedure(id) }
    }

    /** Son heure ; `null` : à la demande. */
    fun setHour(minutes: Int?) {
        val s = current() ?: return
        if (!s.machine.can.validate) return
        act({ if (minutes == null) ServersSaid.Res(R.string.sv_said_on_demand) else ServersSaid.Res(R.string.sv_said_daily, listOf(ServersWords.dailyWords(minutes))) }) {
            api.setHour(id, minutes)
        }
    }

    fun withdraw() {
        val s = current() ?: return
        if (!s.machine.can.validate || s.procedure.proposed) return
        act({ ServersSaid.Res(R.string.sv_said_withdrawn) }) { api.withdraw(id) }
    }
}

/** Ce que le formulaire d'une procédure lit : sa machine (ses comptes, à qui elle est), la procédure qu'on modifie. */
data class ProcedureFormReady(val machine: MachineDetail, val procedure: Procedure?)

/** Ce qu'on tape d'une procédure. [account] : 0, le premier compte dont Mika peut se servir. */
data class ProcedureDraft(val name: String = "", val steps: String = "", val account: Int = 0, val why: String = "")

/**
 * Écrire ou modifier une procédure (`Route.ServerProcedureForm`), en plein écran : son nom, ses commandes (une par ligne),
 * le compte (jamais un compte réservé aux personnes), pourquoi. Écrite ou changée, elle attend la validation de son
 * propriétaire : rien ne part avant.
 */
class ProcedureFormViewModel(val deps: ServersDeps) : ViewModel() {
    private val api: ServersApi = deps.api
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()
    private val finished = Channel<Int>(Channel.CONFLATED)

    /** Enregistrée : son numéro. */
    val done: Flow<Int> = finished.receiveAsFlow()

    var ready by mutableStateOf<Load<ProcedureFormReady>>(Load.Loading)
        private set
    var draft by mutableStateOf(ProcedureDraft())
        private set
    var problem by mutableStateOf<FormProblem?>(null)
        private set
    var saving by mutableStateOf(false)
        private set

    private var opened: Pair<Int, Int>? = null
    private val createKey = SendKey()

    fun open(machine: Int, id: Int) {
        if (opened == machine to id) return
        opened = machine to id
        ready = Load.Loading
        problem = null
        viewModelScope.launch { read(machine, id) }
    }

    fun retry() {
        val (machine, id) = opened ?: return
        ready = Load.Loading
        viewModelScope.launch { read(machine, id) }
    }

    fun clear() {
        opened = null
        draft = ProcedureDraft()
        problem = null
        ready = Load.Loading
    }

    private suspend fun read(machine: Int, id: Int) {
        val m = when (val got = api.machine(machine)) {
            is MoiApi.Result.Ok -> got.value
            is MoiApi.Result.Failed -> {
                ready = Load.Failed(got.error)
                return
            }
        }
        var p: Procedure? = null
        if (id > 0) {
            when (val got = api.procedure(id)) {
                is MoiApi.Result.Ok -> p = got.value.procedure
                is MoiApi.Result.Failed -> {
                    ready = Load.Failed(got.error)
                    return
                }
            }
        }
        draft = if (p == null) ProcedureDraft() else ProcedureDraft(p.name, p.steps.joinToString("\n"), p.account?.id ?: 0, p.why)
        ready = Load.Ready(ProcedureFormReady(m, p))
    }

    fun edit(change: (ProcedureDraft) -> ProcedureDraft) {
        val before = draft
        draft = change(before)
        val p = problem ?: return
        if ((p.field == ServersForms.FIELD_NAME && draft.name != before.name) || (p.field == ServersForms.FIELD_STEPS && draft.steps != before.steps)) problem = null
    }

    fun save() {
        if (saving) return
        val r = ready.valueOrNull ?: return
        val d = draft
        val steps = ServersWords.stepsOf(d.steps)
        ServersForms.checkProcedure(d.name, steps)?.let {
            problem = it
            notices.trySend(ServersSaid.Text(it.text))
            return
        }
        val account = d.account.takeIf { a -> ServersForms.procedureAccounts(r.machine).any { it.id == a } } ?: 0
        val body = ServersApi.procedureBody(name = d.name, steps = steps, account = account, why = d.why)
        saving = true
        viewModelScope.launch {
            val p = r.procedure
            val got = if (p == null) {
                val key = createKey.of(body)
                api.createProcedure(r.machine.id, body, key).also { createKey.settled(it is MoiApi.Result.Failed && it.error.network) }
            } else {
                api.editProcedure(p.id, body)
            }
            saving = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    val made = got.value.procedure
                    val waiting = made == null || made.proposed
                    notices.trySend(
                        ServersSaid.Res(
                            when {
                                !waiting -> R.string.sv_said_procedure_saved
                                r.machine.mine -> R.string.sv_said_procedure_waits_you
                                else -> R.string.sv_said_procedure_waits_owner
                            },
                        ),
                    )
                    finished.trySend(made?.id ?: p?.id ?: 0)
                }
                is MoiApi.Result.Failed -> notices.trySend(ServersSaid.of(got.error))
            }
        }
    }
}
