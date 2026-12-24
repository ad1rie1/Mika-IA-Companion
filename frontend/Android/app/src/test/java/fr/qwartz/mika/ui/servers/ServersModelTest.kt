package fr.qwartz.mika.ui.servers

import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.servers.AccordDecisions
import fr.qwartz.mika.data.moi.servers.Accord
import fr.qwartz.mika.data.moi.servers.AccountDraft
import fr.qwartz.mika.data.moi.servers.AccountEntry
import fr.qwartz.mika.data.moi.servers.BASTION_RUN
import fr.qwartz.mika.data.moi.servers.BASTION_SENSITIVE
import fr.qwartz.mika.data.moi.servers.CastPlay
import fr.qwartz.mika.data.moi.servers.IdName
import fr.qwartz.mika.data.moi.servers.Machine
import fr.qwartz.mika.data.moi.servers.MachineCan
import fr.qwartz.mika.data.moi.servers.MachineDetail
import fr.qwartz.mika.data.moi.servers.Relay
import fr.qwartz.mika.data.moi.servers.RelaysList
import fr.qwartz.mika.data.moi.servers.RouteInfo
import fr.qwartz.mika.data.moi.servers.ScreenHeader
import fr.qwartz.mika.data.moi.servers.ScreenPage
import fr.qwartz.mika.data.moi.servers.ServerAccount
import fr.qwartz.mika.data.moi.servers.ServerLevels
import fr.qwartz.mika.data.moi.servers.ServersSummary
import fr.qwartz.mika.data.moi.servers.SessionMachine
import fr.qwartz.mika.data.moi.servers.SessionSheet
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.mail.MainDispatcherRule
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.vault.FakeVaultApi
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/**
 * Les écrans de Serveurs contre une fausse API : la liste et son direct (une relecture qui tombe garde ce qui était
 * montré) ; la fiche — ce qui n'est qu'au propriétaire ne part jamais d'un administrateur, une machine qui n'est plus là
 * ferme la fiche ; le formulaire n'envoie que ce qui change, et une machine neuve se déclare une seule fois ; le lecteur
 * lit l'écran page après page, joue, saute les silences, s'arrête au bout ; une demande de Mika se décide telle qu'elle a
 * été lue, et « 30 min » seulement là où la carte le propose.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class ServersModelTest {
    @get:Rule val main = MainDispatcherRule()

    private val api = FakeServersApi()

    private fun TestScope.deps() = ServersDeps(api, FakeVaultApi(), { testScheduler.currentTime })

    private val live = LiveSignal(mapOf(Topics.SERVERS to setOf("3")))

    private val vps = MachineDetail(
        id = 3, key = "vps", name = "vps", host = "vps.exemple.net", port = 22,
        routes = listOf(RouteInfo("serveur", "serveur")), level = ServerLevels.KNOWS,
        accounts = listOf(ServerAccount(id = 8, user = "deploy", entry = AccountEntry(12, "vps deploy", "ssh"))),
        jumps = listOf(IdName(5, "bastion")),
        can = MachineCan(connect = true, edit = true, address = true, accounts = true, peopleOnly = true, level = true, share = true, delete = true),
    )
    private val adminOnly = MachineCan(connect = true, edit = true, accounts = true, share = false)

    // ── La liste ──

    @Test fun `la liste se lit, son direct la relit sans bruit, une relecture qui tombe garde ce qui était montré`() = runTest {
        api.summary = ServersSummary(machines = listOf(Machine(id = 3, name = "vps")))
        val vm = main.model { ServersListViewModel(deps()) }
        vm.resume()
        advanceUntilIdle()
        assertEquals(listOf(3), (vm.summary as Load.Ready).value.machines.map { it.id })
        api.calls.clear()
        vm.onLive(LiveSignal(mapOf(Topics.VAULT to null)))
        assertTrue("un autre sujet ne relit rien", api.calls.isEmpty())
        api.failOn["summary"] = MoiError(0, MoiError.NETWORK)
        vm.onLive(live)
        assertTrue(vm.summary is Load.Ready)
        assertNull("une relecture du direct ne dit rien", withTimeoutOrNull(10) { vm.said.first() })
        api.failOn.clear()
        api.summary = ServersSummary(machines = listOf(Machine(id = 3, name = "vps"), Machine(id = 4, name = "nas")))
        vm.onLive(live)
        assertEquals(listOf(3, 4), (vm.summary as Load.Ready).value.machines.map { it.id })
    }

    // ── La fiche ──

    @Test fun `les routes sont au propriétaire, et une au moins reste`() = runTest {
        api.machines[3] = vps.copy(can = adminOnly)
        val admin = main.model { MachineViewModel(deps(), 3) }
        admin.resume()
        advanceUntilIdle()
        api.calls.clear()
        admin.setRoute("rebond:5", on = true)
        admin.setLevel(ServerLevels.ALONE)
        admin.share("user_2", "Léa", "connecter", 0)
        advanceUntilIdle()
        assertTrue("rien ne part d'un administrateur : ${api.calls}", api.calls.isEmpty())

        api.machines[3] = vps
        val owner = main.model { MachineViewModel(deps(), 3) }
        owner.resume()
        advanceUntilIdle()
        api.calls.clear()
        owner.setRoute("serveur", on = false)
        assertEquals(ServersSaid.Res(R.string.sv_form_route_needed), withTimeoutOrNull(100) { owner.said.first() })
        assertTrue(api.calls.isEmpty())
        owner.setRoute("rebond:5", on = true)
        advanceUntilIdle()
        assertEquals("edit:3:routes", api.calls.first())
        assertEquals(listOf("serveur", "rebond:5"), (api.bodies.last()["routes"] as JsonArray).map { it.jsonPrimitive.content })
        assertEquals("la fiche se relit après le geste", "machine:3", api.calls[1])
    }

    @Test fun `un relais se choisit parmi les siens, et passe devant le serveur`() = runTest {
        api.relays = RelaysList(listOf(Relay(id = 3, name = "Le bureau", connected = true), Relay(id = 5, name = "VPS")))
        api.machines[3] = vps.copy(mine = true)
        val vm = main.model { MachineViewModel(deps(), 3) }
        vm.resume()
        advanceUntilIdle()
        assertEquals(listOf(3, 5), vm.relays.map { it.id })
        vm.setRelay(3, on = true)
        advanceUntilIdle()
        assertEquals(listOf("relais:3", "serveur"), (api.bodies.last()["routes"] as JsonArray).map { it.jsonPrimitive.content })
        // elle passe par lui : un autre prend sa place, l'éteindre ne laisse que le serveur
        api.machines[3] = vps.copy(mine = true, routes = listOf(RouteInfo("relais:3", "relais", via = IdName(3, "Le bureau"))) + vps.routes)
        vm.retry()
        advanceUntilIdle()
        vm.setRelay(5, on = true)
        advanceUntilIdle()
        assertEquals(listOf("relais:5", "serveur"), (api.bodies.last()["routes"] as JsonArray).map { it.jsonPrimitive.content })
        vm.setRelay(3, on = false)
        advanceUntilIdle()
        assertEquals(listOf("serveur"), (api.bodies.last()["routes"] as JsonArray).map { it.jsonPrimitive.content })
        // reçue d'une autre personne : ses relais ne se lisent même pas
        api.machines[3] = vps.copy(mine = false, can = adminOnly)
        api.calls.clear()
        val admin = main.model { MachineViewModel(deps(), 3) }
        admin.resume()
        advanceUntilIdle()
        assertTrue("relays" !in api.calls)
    }

    @Test fun `le formulaire offre ses relais, et illisibles il s'ouvre sans eux`() = runTest {
        api.relays = RelaysList(listOf(Relay(id = 3, name = "Le bureau")))
        api.machines[3] = vps.copy(mine = true)
        val vm = main.model { MachineFormViewModel(deps()) }
        vm.open(3)
        advanceUntilIdle()
        assertEquals(1, vm.ready.valueOrNull!!.relays.size)
        vm.edit { it.copy(relay = true) }
        vm.save()
        advanceUntilIdle()
        assertEquals(listOf("relais:3", "serveur"), (api.bodies.last()["routes"] as JsonArray).map { it.jsonPrimitive.content })
        api.failOn["relays"] = MoiError(500, "illisible")
        val other = main.model { MachineFormViewModel(deps()) }
        other.open(3)
        advanceUntilIdle()
        assertTrue(other.ready.valueOrNull!!.relays.isEmpty())
    }

    @Test fun `une machine retirée ou plus partagée ferme sa fiche`() = runTest {
        api.machines[3] = vps
        val vm = main.model { MachineViewModel(deps(), 3) }
        vm.resume()
        advanceUntilIdle()
        api.failOn["machine"] = MoiError(404, "Introuvable.")
        vm.onLive(live)
        assertNotNull(withTimeoutOrNull(100) { vm.gone.first() })
        assertTrue("ce qui était montré reste le temps de partir", vm.machine is Load.Ready)
    }

    @Test fun `la retirer, puis la fiche se ferme`() = runTest {
        api.machines[3] = vps
        val vm = main.model { MachineViewModel(deps(), 3) }
        vm.resume()
        advanceUntilIdle()
        vm.delete()
        advanceUntilIdle()
        assertTrue("delete:3" in api.calls)
        assertEquals(ServersSaid.Res(R.string.sv_said_deleted, listOf("vps")), withTimeoutOrNull(100) { vm.said.first() })
        assertNotNull(withTimeoutOrNull(100) { vm.gone.first() })
    }

    // ── Le formulaire ──

    @Test fun `un administrateur ne change que ce qui est à lui`() = runTest {
        api.machines[3] = vps.copy(can = adminOnly)
        val vm = main.model { MachineFormViewModel(deps()) }
        vm.open(3)
        advanceUntilIdle()
        vm.edit { it.copy(name = "vps 2", host = "ailleurs.net", port = "2222", level = ServerLevels.ALONE) }
        vm.edit { d -> d.copy(accounts = d.accounts.map { it.copy(peopleOnly = true) }) }
        api.calls.clear()
        vm.save()
        advanceUntilIdle()
        assertEquals(listOf("edit:3:name"), api.calls)
        assertEquals(3, withTimeoutOrNull(100) { vm.done.first() })
    }

    @Test fun `une machine neuve se déclare une fois, même redite après une coupure, puis ses comptes`() = runTest {
        api.summary = ServersSummary(machines = listOf(Machine(id = 5, name = "bastion", mine = true)), secure = true)
        val vm = main.model { MachineFormViewModel(deps()) }
        vm.open(0)
        advanceUntilIdle()
        assertEquals(listOf(5), (vm.ready as Load.Ready).value.jumps.map { it.id })
        vm.edit { it.copy(name = "NAS", host = "192.168.1.20", accounts = listOf(AccountDraft(row = 0, user = "root", entry = 12, peopleOnly = true))) }
        api.failOn["create"] = MoiError(0, MoiError.NETWORK)
        vm.save()
        advanceUntilIdle()
        api.failOn.clear()
        vm.save()
        advanceUntilIdle()
        val creates = api.calls.filter { it.startsWith("create:") }
        assertEquals(2, creates.size)
        assertEquals("la même clé d'envoi", creates[0], creates[1])
        assertEquals("account:40", api.calls.last())
        assertEquals(JsonPrimitive(true), api.bodies.last()["people_only"])
        assertEquals(40, withTimeoutOrNull(100) { vm.done.first() })
    }

    // ── Le lecteur ──

    private val sheet = SessionSheet(id = 41, machine = SessionMachine(3, "vps", "vps"), started = 1_000, screen = true, canClose = false)

    private fun page(offset: Int, next: Int?, vararg events: Triple<Double, String, String>) = ScreenPage(
        header = ScreenHeader(100, 30),
        events = events.map { (t, k, d) -> JsonArray(listOf(JsonPrimitive(t), JsonPrimitive(k), JsonPrimitive(d))) },
        offset = offset, next = next, duration = 5.0,
    )

    @Test fun `le lecteur lit l'écran page après page, s'ouvre à la fin, joue et saute les silences`() = runTest {
        api.sheets[41] = sheet
        api.screens[41] = listOf(page(0, 1, Triple(0.5, "o", "$ ")), page(1, null, Triple(4.0, "o", "fin")))
        val vm = main.model { PlayerViewModel(deps(), 41) }
        vm.start(null, null)
        advanceUntilIdle()
        assertEquals(listOf("screen:41:0", "screen:41:1"), api.calls.filter { it.startsWith("screen") })
        val rec = vm.rec!!
        assertEquals(2, rec.events.size)
        assertEquals("sans moment demandé, la fin", 5.0, vm.t, 1e-9)

        vm.toggle()
        assertTrue(vm.playing)
        assertEquals("arrivé au bout, il repart du début", 0.0, vm.t, 1e-9)
        advanceTimeBy(ticks(5) + 1)
        assertEquals(0.5, vm.t, 1e-6)
        advanceTimeBy(ticks(1))
        assertEquals("un silence de 3,5 s se saute jusqu'à 1,5 s avant la suite", 2.5, vm.t, 1e-6)
        vm.pickSpeed(4.0)
        vm.pickSkip(false)
        advanceTimeBy(ticks(10))
        assertFalse(vm.playing)
        assertEquals(5.0, vm.t, 1e-9)
        vm.pickSpeed(3.0)
        assertEquals("une vitesse qui n'est pas proposée ne se prend pas", 4.0, vm.speed, 0.0)
    }

    @Test fun `une session sans écran gardé se relit par ses commandes`() = runTest {
        api.sheets[41] = sheet
        val vm = main.model { PlayerViewModel(deps(), 41) }
        vm.start(2.0, null)
        advanceUntilIdle()
        assertTrue(vm.rec!!.none)
        assertTrue(vm.sheet is Load.Ready)
    }

    private fun ticks(n: Int): Long = n * CastPlay.TICK_MS

    // ── Les demandes de Mika ──

    @Test fun `une demande se décide telle qu'elle a été lue, 30 min seulement où la carte le propose`() = runTest {
        api.machines[3] = vps
        val vm = main.model { TerminalViewModel(deps(), 3) }
        val run = Accord(id = 77, capability = BASTION_RUN, machine = IdName(3, "vps"), digest = "d1", choices = listOf(AccordDecisions.ACCEPT, AccordDecisions.REFUSE))
        vm.decide(run, AccordDecisions.THIRTY)
        val sensitive = Accord(id = 78, capability = BASTION_SENSITIVE, digest = "d2", choices = listOf(AccordDecisions.ACCEPT, AccordDecisions.THIRTY, AccordDecisions.REFUSE))
        vm.decide(sensitive, AccordDecisions.THIRTY)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        vm.decide(run.copy(choices = run.choices + AccordDecisions.THIRTY), AccordDecisions.THIRTY)
        vm.decide(sensitive, AccordDecisions.ACCEPT)
        advanceUntilIdle()
        assertEquals(listOf("decide:77:trente:d1", "decide:78:accept:d2"), api.calls)
        assertTrue(vm.deciding.isEmpty())
    }
}
