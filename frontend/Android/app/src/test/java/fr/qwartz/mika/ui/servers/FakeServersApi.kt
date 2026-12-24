package fr.qwartz.mika.ui.servers

import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.servers.AccordsList
import fr.qwartz.mika.data.moi.servers.CommandsPage
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.MachineRef
import fr.qwartz.mika.data.moi.servers.RelaysList
import fr.qwartz.mika.data.moi.servers.ScreenPage
import fr.qwartz.mika.data.moi.servers.ServersApi
import fr.qwartz.mika.data.moi.servers.ServersDone
import fr.qwartz.mika.data.moi.servers.ServersSettings
import fr.qwartz.mika.data.moi.servers.ServersSummary
import fr.qwartz.mika.data.moi.servers.SessionSheet
import fr.qwartz.mika.data.moi.servers.SessionsPage
import kotlinx.serialization.json.JsonObject
import okhttp3.OkHttpClient

/**
 * Une fausse API de Serveurs pour les écrans : ce qu'elle rend (le résumé, les fiches, l'écran page par page), les
 * appels dans l'ordre (« edit:3:name », « decide:77:trente:d1 »), les corps envoyés, et un refus imposé par le test —
 * pour tous les appels ([fail]) ou pour une lecture précise ([failOn]).
 */
class FakeServersApi : ServersApi(MoiApi(OkHttpClient(), { null }, {})) {
    var summary = ServersSummary()
    val machines = HashMap<Int, MachineDetail>()
    var settings = ServersSettings()
    var relays = RelaysList()
    var sessions = SessionsPage()
    val sheets = HashMap<Int, SessionSheet>()
    /** L'écran d'une session, page par page (l'`offset` demandé est le numéro de l'événement). */
    val screens = HashMap<Int, List<ScreenPage>>()
    var commands = CommandsPage()
    var fail: MoiError? = null
    val failOn = HashMap<String, MoiError>()
    val calls = mutableListOf<String>()
    val bodies = mutableListOf<JsonObject>()
    var nextMachine = 40

    private fun <T> answer(call: String, value: () -> T): MoiApi.Result<T> {
        calls += call
        val f = failOn[call.substringBefore(':')] ?: fail
        return if (f != null) MoiApi.Result.Failed(f) else MoiApi.Result.Ok(value())
    }

    private fun done(call: String, body: JsonObject? = null, value: () -> ServersDone = { ServersDone() }): MoiApi.Result<ServersDone> {
        body?.let { bodies += it }
        return answer(call, value)
    }

    override suspend fun summary() = answer("summary") { summary }

    override suspend fun machine(id: Int) = answer("machine:$id") {
        machines[id] ?: throw IllegalStateException("machine $id")
    }

    override suspend fun sessions(machine: Int, openOnly: Boolean, offset: Int, limit: Int) = answer("sessions:$machine:$offset") { sessions }

    override suspend fun session(id: Int) = answer("session:$id") { sheets.getValue(id) }

    override suspend fun screen(id: Int, offset: Int): MoiApi.Result<ScreenPage> {
        val pages = screens[id].orEmpty()
        val page = pages.firstOrNull { it.offset == offset }
        if (page == null && failOn["screen"] == null && fail == null) {
            calls += "screen:$id:$offset"
            return MoiApi.Result.Failed(MoiError(404, "Plus d'écran."))
        }
        return answer("screen:$id:$offset") { page!! }
    }

    override suspend fun commands(q: String, machine: Int, offset: Int, limit: Int) = answer("commands:$q:$machine") { commands }

    override suspend fun accords(session: Int) = answer("accords:$session") { AccordsList() }

    override suspend fun settings() = answer("settings") { settings }

    override suspend fun relays() = answer("relays") { relays }

    override suspend fun createMachine(draft: JsonObject, key: String?) =
        done("create:$key", draft) { ServersDone(machine = MachineRef(id = nextMachine, key = "nas", name = "NAS")) }

    override suspend fun editMachine(id: Int, change: JsonObject) = done("edit:$id:${change.keys.sorted().joinToString(",")}", change)

    override suspend fun setLevel(id: Int, level: String) = done("level:$id:$level")

    override suspend fun deleteMachine(id: Int) = done("delete:$id")

    override suspend fun createAccount(machine: Int, draft: JsonObject, key: String?) = done("account:$machine", draft)

    override suspend fun editAccount(machine: Int, account: Int, change: JsonObject) = done("account-edit:$machine:$account", change)

    override suspend fun deleteAccount(machine: Int, account: Int) = done("account-delete:$machine:$account")

    override suspend fun forgetHostKey(machine: Int) = done("forget:$machine")

    override suspend fun addSensitive(machine: Int, pattern: String, why: String) = done("sensitive:$machine:$pattern")

    override suspend fun share(machine: Int, person: String, level: String, account: Int) = done("share:$machine:$person:$level:$account")

    override suspend fun quit(share: Int) = done("quit:$share")

    override suspend fun decide(id: Int, decision: String, seen: String) = done("decide:$id:$decision:$seen")

    override suspend fun closeSession(id: Int, reason: String) = done("close:$id:$reason")
}
