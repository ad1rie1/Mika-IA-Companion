package fr.qwartz.mika.ui.servers

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.servers.Accord
import fr.qwartz.mika.data.moi.servers.AccordDecisions
import fr.qwartz.mika.data.moi.servers.Machine
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/**
 * Ce que le terminal (`Route.ServerTerminal`) lit à côté de sa session : la fiche de la machine (son adresse, ses
 * comptes, le niveau de Mika, son propriétaire), tes machines (« Ouvrir un terminal ») ; et les décisions sur les
 * demandes de Mika que le panneau montre. La session elle-même est au registre de l'app ([ServersDeps.terminals]) : elle
 * survit à cet écran, à une rotation, au retour en arrière.
 */
class TerminalViewModel(val deps: ServersDeps, val machineId: Int) : ViewModel() {
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()

    var machine by mutableStateOf<Load<MachineDetail>>(Load.Loading)
        private set
    /** Tes machines, pour en ouvrir une autre ; `null` : pas encore lues. */
    var machines by mutableStateOf<Load<List<Machine>>?>(null)
        private set
    /** Les demandes en cours de décision (un seul geste à la fois par demande). */
    var deciding by mutableStateOf<Set<Int>>(emptySet())
        private set

    private var started = false
    private var job: Job? = null

    fun resume() {
        if (!started) {
            started = true
            load(keep = false)
        } else {
            load(keep = true)
        }
    }

    suspend fun onLive(signal: LiveSignal) {
        if (!started || !signal.names(Topics.SERVERS, machineId.toString())) return
        load(keep = true).join()
        if (machines != null) loadMachines(force = true)
    }

    fun retry() {
        load(keep = false)
    }

    private fun load(keep: Boolean): Job {
        job?.cancel()
        if (!keep || machine !is Load.Ready) machine = Load.Loading
        val j = viewModelScope.launch {
            when (val got = deps.api.machine(machineId)) {
                is MoiApi.Result.Ok -> machine = Load.Ready(got.value)
                is MoiApi.Result.Failed -> if (!(keep && machine is Load.Ready)) machine = Load.Failed(got.error)
            }
        }
        job = j
        return j
    }

    fun loadMachines(force: Boolean = false) {
        if (!force && machines is Load.Ready) return
        if (machines !is Load.Ready) machines = Load.Loading
        viewModelScope.launch {
            when (val got = deps.api.summary()) {
                is MoiApi.Result.Ok -> machines = Load.Ready(got.value.machines.filter { it.can.connect })
                is MoiApi.Result.Failed -> if (machines !is Load.Ready) machines = Load.Failed(got.error)
            }
        }
    }

    /** Décider d'une demande de Mika : telle qu'elle a été lue ([Accord.digest]) ; la réponse se dit. */
    fun decide(a: Accord, decision: String) {
        if (a.id in deciding || decision !in a.choices) return
        if (decision == AccordDecisions.THIRTY && !ServersWords.offersThirty(a.capability, a.choices)) return
        deciding = deciding + a.id
        viewModelScope.launch {
            val got = deps.api.decide(a.id, decision, a.digest)
            deciding = deciding - a.id
            when (got) {
                is MoiApi.Result.Ok -> notices.trySend(ServersSaid.Text(ServersWords.decidedWords(decision, a.machine.name, deps.clock())))
                is MoiApi.Result.Failed -> notices.trySend(ServersSaid.of(got.error))
            }
        }
    }
}
