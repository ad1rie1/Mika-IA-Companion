package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.vault.VaultAccess
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.data.moi.vault.VaultLevels
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

/**
 * Serveurs, les mots et les petits calculs (`ServersRules.kt`, `ServersForms.kt`) : le texte des autres sans caractère
 * de contrôle ; qui, quand, combien ; les demandes d'accord (où, quoi, « 30 min » jamais pour une sensible) ; la liste
 * et « À voir » ; un formulaire qui n'envoie que ce qui change et laisse l'adresse, le port, les routes et « réservé aux
 * personnes » au propriétaire ; les entrées du coffre d'un compte ; les repères de l'écran enregistré.
 */
class ServersRulesTest {
    private val zone = ZoneId.of("Europe/Paris")
    private val now = ZonedDateTime.of(2026, 12, 4, 15, 0, 0, 0, zone).toInstant().toEpochMilli()
    private fun at(day: Int, h: Int, m: Int) = ZonedDateTime.of(2026, 12, day, h, m, 0, 0, zone).toInstant().toEpochMilli()

    private val me = Who("personne", "user_1", "Adrien Martin", me = true)
    private val lea = Who("personne", "user_2", "Léa Moreau")
    private val mika = Who("mika")

    // ── Le texte des autres ──

    @Test fun `un nom venu d'ailleurs ne réécrit jamais un écran`() {
        assertEquals("vps[2J faux", ServersWords.clean("vps\u001b[2J\r\n faux".replace("\r\n ", " ")))
        assertEquals("ab", ServersWords.clean("a\u0007\u009bb"))
        assertEquals("Léa", ServersWords.whoName(Who("personne", "user_2", "Léa\u001b[31m Moreau")).take(3))
        val line = ServersWords.sysLine("vps\u001b]0;pwned\u0007 joint")
        assertFalse("seule la couleur de la ligne reste", line.removePrefix("\u001b[3;90m").removeSuffix("\u001b[0m\r\n").contains('\u001b'))
        assertFalse(ServersWords.authorizedKeysLine("ssh-ed25519 AAAA x'; rm -rf ~; echo '").contains("x'"))
    }

    @Test fun `qui - toi, Mika, une personne oubliée, un prénom`() {
        assertEquals("Toi", ServersWords.whoName(me))
        assertEquals("toi", ServersWords.whoInline(me))
        assertEquals("Mika", ServersWords.whoName(mika))
        assertEquals("Une personne oubliée", ServersWords.whoName(Who("oubliee")))
        assertEquals("Léa", ServersWords.whoName(lea))
        assertEquals("Léa Moreau", ServersWords.whoName(lea, full = true))
        assertEquals("Personne", ServersWords.whoName(null))
    }

    // ── Combien, quand ──

    @Test fun `d'où vient une session - un agent à qui ses outils sont prêtés se nomme`() {
        assertEquals("agent claude-code", ServersWords.originWords("agent:claude-code"))
        assertEquals("chat", ServersWords.originWords("chat"))
    }

    @Test fun `les durées, les poids, les jours`() {
        assertEquals("42 s", ServersWords.durationWords(42_000))
        assertEquals("18 min", ServersWords.durationWords(18 * 60_000L))
        assertEquals("1 h 05", ServersWords.durationWords(65 * 60_000L))
        assertEquals("812 o", ServersWords.bytesWords(812))
        assertEquals("1,3 Ko", ServersWords.bytesWords(1331))
        assertEquals("41 Mo", ServersWords.bytesWords(41L * 1024 * 1024))
        assertEquals("01:23", ServersWords.mmss(83.9))
        assertEquals("aujourd'hui", ServersWords.dayWords(at(4, 9, 0), now, zone))
        assertEquals("hier", ServersWords.dayWords(at(3, 23, 59), now, zone))
        assertEquals("1er déc.", ServersWords.dayWords(at(1, 8, 0), now, zone))
        assertEquals("14:02", ServersWords.whenWords(at(4, 14, 2), now, zone))
        assertEquals("hier 14:02", ServersWords.whenWords(at(3, 14, 2), now, zone))
        assertEquals("1 an", ServersWords.keepDays(365))
        assertEquals("90 jours", ServersWords.keepDays(90))
        assertEquals("214 sessions · 1 écran · 41 Mo", ServersWords.footprintWords(Footprint(sessions = 214, screens = 1, screensBytes = 40L * 1024 * 1024, rowsBytes = 1024 * 1024)))
        assertEquals("dans 4 min", ServersWords.remaining(now + 4 * 60_000 - 10, now))
        assertEquals("dans 1 h 52", ServersWords.remaining(now + 112 * 60_000, now))
        assertEquals("échue", ServersWords.remaining(now - 1, now))
    }

    @Test fun `les sessions ouvertes d'abord, puis par jour, les plus récentes en tête`() {
        val open = Session(id = 3, open = true, started = at(4, 14, 0))
        val old = Session(id = 1, started = at(3, 10, 0))
        val recent = Session(id = 2, started = at(4, 9, 0))
        val groups = ServersWords.sessionGroups(listOf(old, open, recent), now, zone)
        assertEquals(listOf(ServersWords.OPEN_NOW, "Aujourd'hui", "Hier"), groups.map { it.first })
        assertEquals(listOf(listOf(3), listOf(2), listOf(1)), groups.map { g -> g.second.map { it.id } })
        assertNull("une session ouverte n'a pas encore de code", ServersWords.exitOf(true, listOf(0)))
        assertEquals(2, ServersWords.exitOf(false, listOf(0, 2)))
    }

    @Test fun `les puces qui - au propriétaire chaque personne vue et Mika, sinon toutes et les tiennes`() {
        val s = listOf(Session(who = me), Session(who = lea), Session(who = Who("mika")), Session(who = lea))
        assertEquals(listOf("tous", "moi", "user_2", "mika"), ServersWords.whoChoices(s, ownerView = true).map { it.first })
        assertEquals(listOf("tous", "moi"), ServersWords.whoChoices(s, ownerView = false).map { it.first })
        assertTrue(ServersWords.whoMatches(lea, "user_2"))
        assertFalse(ServersWords.whoMatches(me, "user_2"))
        assertTrue(ServersWords.whoMatches(Who("mika"), ServersWords.WHO_MIKA))
    }

    // ── Les demandes d'accord ──

    @Test fun `une demande - où et sous quel compte, puis ce qui partirait, ligne à ligne`() {
        val (head, body) = ServersWords.accordParts("Sur « vps », compte deploy, elle lancera :\nsudo apt update\nsudo apt upgrade -y\n")
        assertEquals("Sur « vps », compte deploy, elle lancera", head)
        assertEquals("sudo apt update\nsudo apt upgrade -y", body)
        val (noHead, all) = ServersWords.accordParts("uptime")
        assertEquals("", noHead)
        assertEquals("uptime", all)
        val (_, clean) = ServersWords.accordParts("Sur « vps », compte root, elle lancera :\necho \u001b[2Jfaux")
        assertEquals("aucun caractère de contrôle, même dans la commande", "echo [2Jfaux", clean)
        assertEquals("sudo apt update", ServersWords.accordCommand("Sur « vps », compte deploy, elle lancera :\nsudo apt update"))
    }

    @Test fun `accorder 30 min - seulement si la carte le propose, jamais pour une commande sensible`() {
        val all = listOf(AccordDecisions.ACCEPT, AccordDecisions.THIRTY, AccordDecisions.REFUSE)
        assertTrue(ServersWords.offersThirty(BASTION_RUN, all))
        assertFalse(ServersWords.offersThirty(BASTION_SENSITIVE, all))
        assertFalse(ServersWords.offersThirty(BASTION_RUN, listOf(AccordDecisions.ACCEPT, AccordDecisions.REFUSE)))
        assertTrue(ServersWords.decidedWords(AccordDecisions.THIRTY, "vps", at(4, 15, 0), zone).contains("jusqu'à 15:30"))
        assertEquals("Refusé : rien n'est parti", ServersWords.decidedWords(AccordDecisions.REFUSE, "vps", now, zone))
    }

    // ── La liste, « À voir » ──

    @Test fun `une machine à toi jamais jointe attend sa clé d'hôte, sans doublon avec ce que le serveur dit`() {
        val fresh = Machine(id = 1, name = "nas", can = MachineCan(hostKey = true), created = 5)
        val listed = Machine(id = 2, name = "vps", can = MachineCan(hostKey = true))
        val shared = Machine(id = 3, name = "pi", can = MachineCan(hostKey = false))
        val summary = ServersSummary(
            machines = listOf(fresh, listed, shared),
            todo = listOf(TodoItem(kind = ServersWords.TODO_HOST_KEY, machine = 2), TodoItem(kind = ServersWords.TODO_ACCORD, machine = 2, id = 77)),
        )
        val todo = ServersWords.todoList(summary)
        assertEquals(listOf(2 to "cle_hote", 2 to "accord", 1 to "cle_hote"), todo.map { it.machine to it.kind })
        val line = ServersWords.liveLine(fresh, now, zone)
        assertEquals(ServersWords.LiveLine.WARN, line.state)
        assertEquals("clé d'hôte à confirmer · jamais jointe", line.text)
        val busy = Machine(id = 2, hostKey = HostKey(state = HostKeyStates.CONFIRMED), opened = listOf(OpenedSession(who = me, since = at(4, 14, 2))))
        assertEquals("Toi depuis 14:02", ServersWords.liveLine(busy, now, zone).text)
    }

    @Test fun `à qui elle est, ce qu'on t'en donne`() {
        assertEquals("à toi", ServersWords.accessWords(true, me, ServerShares.OWNER, emptyList()))
        assertEquals(
            "à toi · partagée à Léa (Administrer)",
            ServersWords.accessWords(true, me, ServerShares.OWNER, listOf(MachineShare(person = lea, level = ServerShares.ADMIN))),
        )
        assertEquals("à Léa · tu t'y connectes", ServersWords.accessWords(false, lea, ServerShares.CONNECT, emptyList()))
    }

    // ── Le formulaire d'une machine ──

    private val vps = MachineDetail(
        id = 3, key = "vps", name = "vps", host = "vps.exemple.net", port = 22, tags = listOf("prod"),
        routes = listOf(RouteInfo("serveur", "serveur")), level = ServerLevels.KNOWS,
        accounts = listOf(ServerAccount(id = 8, user = "deploy", entry = AccountEntry(12, "vps deploy", "ssh"), peopleOnly = false)),
        can = MachineCan(edit = true, address = true, accounts = true, peopleOnly = true, level = true),
    )

    @Test fun `une modification n'envoie que ce qui change`() {
        val d = ServersForms.draftOf(vps)
        assertNull(ServersForms.changeBody(vps, d))
        assertNull(ServersForms.levelChange(vps, d))
        assertTrue(ServersForms.accountPlan(vps, d).empty)
        val changed = d.copy(name = "vps prod", host = "203.0.113.10", port = "2222", jump = true, jumpTo = 5, level = ServerLevels.ASK)
        val body = ServersForms.changeBody(vps, changed)!!
        assertEquals(setOf("name", "host", "port", "routes"), body.keys)
        assertEquals(listOf("serveur", "rebond:5"), (body["routes"] as JsonArray).map { it.jsonPrimitive.content })
        assertEquals(ServerLevels.ASK, ServersForms.levelChange(vps, changed))
    }

    @Test fun `un relais que le formulaire ne montre pas reste, à sa place`() {
        val relay = RouteInfo(route = "relais:3", kind = "relais", label = "par le relais « La maison »", via = IdName(3, "La maison"))
        val behind = vps.copy(routes = listOf(relay) + vps.routes)
        val d = ServersForms.draftOf(behind)
        assertNull("rien n'a changé : rien ne part", ServersForms.changeBody(behind, d))
        assertEquals(listOf("relais:3", "serveur", "rebond:5"), ServersForms.routesOf(d.copy(jump = true, jumpTo = 5)))
        assertEquals("décocher le serveur n'enlève que lui", listOf("relais:3"), ServersForms.routesOf(d.copy(server = false)))
        assertEquals("par le relais « La maison »", ServersWords.machineRoute(behind.routes))
    }

    @Test fun `un relais choisi passe devant le serveur, un autre prend sa place, éteint il part`() {
        val bureau = Relay(id = 3, name = "Le bureau", connected = true, networks = listOf("10.4.0.0/22"))
        val away = Relay(id = 5, name = "VPS")
        val d = ServersForms.draftOf(vps, listOf(bureau, away))
        assertNull("offert, pas choisi : rien ne part", ServersForms.changeBody(vps, d))
        assertEquals(listOf("relais:3", "serveur"), ServersForms.routesOf(d.copy(relay = true)))
        val behind = vps.copy(routes = listOf(RouteInfo(route = "relais:3", kind = "relais", via = IdName(3, "Le bureau"))) + vps.routes)
        val e = ServersForms.draftOf(behind, listOf(bureau, away))
        assertTrue(e.relay && e.relayTo == 3)
        assertNull(ServersForms.changeBody(behind, e))
        assertEquals(listOf("relais:5", "serveur"), ServersForms.routesOf(e.copy(relayTo = 5)))
        assertEquals(listOf("serveur"), ServersForms.routesOf(e.copy(relay = false)))
        // une machine neuve : par le serveur, un relais offert
        assertEquals(listOf("serveur"), ServersForms.routesOf(ServersForms.draftOf(null, listOf(bureau))))
        assertEquals(listOf("relais:3"), ServersForms.routesOf(ServersForms.draftOf(null, listOf(bureau)).copy(server = false, relay = true)))
    }

    @Test fun `les relais ne s'offrent qu'à son propriétaire, et quand le sien y est`() {
        val bureau = Relay(id = 3, name = "Le bureau")
        val owned = vps.copy(mine = true, can = MachineCan(address = true))
        assertEquals(listOf(bureau), ServersForms.relaysFor(owned, listOf(bureau)))
        assertEquals(listOf(bureau), ServersForms.relaysFor(null, listOf(bureau)))
        assertTrue(ServersForms.relaysFor(owned.copy(mine = false), listOf(bureau)).isEmpty())
        assertTrue(ServersForms.relaysFor(owned.copy(routes = listOf(RouteInfo("relais:9", "relais", via = IdName(9, "Parti")))), listOf(bureau)).isEmpty())
    }

    @Test fun `où en est un relais, et par où passe un terminal`() {
        val now = 1_766_500_000_000L
        assertEquals("branché, sur 10.4.0.0/22", ServersWords.relayWords(Relay(connected = true, networks = listOf("10.4.0.0/22")), now))
        assertEquals("jamais branché : rien ne passe par lui d'ici là", ServersWords.relayWords(Relay(), now))
        assertTrue(ServersWords.relayWords(Relay(seen = now - 86_400_000L), now).startsWith("débranché, vu hier "))
        assertEquals("VPS (débranché)", ServersWords.relayName(Relay(name = "VPS")))
        assertEquals("par le serveur", ServersWords.terminalWay(TerminalIn.Ready()))
        assertEquals("par le relais « Le bureau »", ServersWords.terminalWay(TerminalIn.Ready(relay = IdName(3, "Le bureau"))))
        assertEquals("par rebond via nas", ServersWords.terminalWay(TerminalIn.Ready(via = IdName(5, "nas"))))
    }

    @Test fun `l'adresse, le port, les routes et le niveau restent à son propriétaire`() {
        val admin = vps.copy(can = MachineCan(edit = true, accounts = true))
        val d = ServersForms.draftOf(admin).copy(name = "vps 2", host = "ailleurs.net", port = "2222", server = false, jump = true, jumpTo = 5, level = ServerLevels.ALONE)
        assertEquals(setOf("name"), ServersForms.changeBody(admin, d)!!.keys)
        assertNull(ServersForms.levelChange(admin, d))
        // « réservé aux personnes » : seul le propriétaire le change, l'administrateur ne l'envoie pas
        val rows = d.accounts.map { it.copy(peopleOnly = true) }
        assertTrue("rien d'autre n'a changé du compte", ServersForms.accountPlan(admin, d.copy(accounts = rows)).empty)
        assertNull(ServersForms.accountEditBody(rows.single(), canPeopleOnly = false)["people_only"])
        val owner = ServersForms.accountPlan(vps, ServersForms.draftOf(vps).copy(accounts = rows))
        assertEquals(listOf(8), owner.edit.map { it.first.id })
        assertEquals(true, ServersForms.accountEditBody(rows.single(), canPeopleOnly = true)["people_only"]!!.jsonPrimitive.content.toBoolean())
    }

    @Test fun `les comptes - retirer, créer, changer, une ligne vide ne compte pas`() {
        val d = ServersForms.draftOf(vps)
        val plan = ServersForms.accountPlan(
            vps,
            d.copy(accounts = listOf(AccountDraft(row = 1, user = "root", entry = 13), AccountDraft(row = 2))),
        )
        assertEquals(listOf(8), plan.drop.map { it.id })
        assertEquals(listOf("root"), plan.create.map { it.user })
        assertTrue(plan.edit.isEmpty())
        assertEquals(setOf("entry"), ServersForms.accountCreateBody(plan.create.single(), canPeopleOnly = false).keys)  // jamais « user »
        // une entrée sans identifiant ne fait pas de compte (ADR 0342) ; un identifiant tapé sans entrée ne compte pas
        assertEquals(ServersForms.FIELD_ACCOUNTS, ServersForms.check(d.copy(accounts = listOf(AccountDraft(row = 0, entry = 14, entryName = "clé sans identifiant"))))?.field)
        assertNull(ServersForms.check(d.copy(accounts = listOf(AccountDraft(row = 0, user = "root")))))
        assertEquals(ServersForms.FIELD_PORT, ServersForms.check(d.copy(port = "70000"))?.field)
        assertEquals(ServersForms.FIELD_ROUTES, ServersForms.check(d.copy(server = false, jump = true, jumpTo = 0))?.field)
        assertNull(ServersForms.check(d))
        assertEquals(listOf("prod", "web"), ServersForms.addTags(listOf("prod"), "web, prod , "))
    }

    @Test fun `une adresse locale par la route serveur se dit, selon le réglage`() {
        assertTrue(ServersForms.looksLocal("192.168.1.20"))
        assertTrue(ServersForms.looksLocal("nas.local"))
        assertTrue(ServersForms.looksLocal("[fd00::1]"))
        assertTrue(ServersForms.looksLocal("172.20.0.4"))
        assertFalse(ServersForms.looksLocal("172.40.0.4"))
        assertFalse(ServersForms.looksLocal("vps.exemple.net"))
        assertEquals("", ServersForms.localNote("vps.exemple.net", operator = false, mode = ServersForms.LOCAL_OPERATORS))
        assertTrue(ServersForms.localNote("10.0.0.2", operator = false, mode = ServersForms.LOCAL_CLOSED).contains("fermée à tous"))
        assertTrue(ServersForms.localNote("10.0.0.2", operator = true, mode = ServersForms.LOCAL_OPERATORS).contains("tu l'es"))
    }

    @Test fun `les entrées d'un compte - celles qui s'authentifient, jamais une carte, « Serveurs » d'abord`() {
        val ssh = VaultEntry(id = 1, name = "vps deploy", kind = VaultKinds.SSH, mine = true, categoryName = "Serveurs")
        val login = VaultEntry(id = 2, name = "Abri", kind = VaultKinds.LOGIN, mine = true)
        val note = VaultEntry(id = 3, name = "Note", kind = VaultKinds.NOTE, mine = true)
        val card = VaultEntry(id = 4, name = "Carte", kind = VaultKinds.LOGIN, access = VaultAccess.CARD)
        val shared = VaultEntry(id = 5, name = "box", kind = VaultKinds.KEY, access = VaultAccess.USE)
        assertEquals(listOf(1, 2, 5), ServersForms.accountEntries(listOf(ssh, login, note), listOf(card, shared, login)).map { it.id })
        assertTrue(ServersForms.refSays(VaultLevels.INVISIBLE).contains("refusée"))
        assertTrue(ServersForms.refSays(VaultLevels.ASK).contains("après ton accord"))
        assertEquals("clé SSH", ServersForms.entryKindWords(VaultKinds.SSH))
    }

    @Test fun `une procédure - un nom, une commande au moins, jamais un compte réservé aux personnes`() {
        assertEquals(ServersForms.FIELD_NAME, ServersForms.checkProcedure(" ", listOf("ls"))?.field)
        assertEquals(ServersForms.FIELD_STEPS, ServersForms.checkProcedure("Sauver", emptyList())?.field)
        assertNull(ServersForms.checkProcedure("Sauver", ServersWords.stepsOf("tar czf x.tgz /srv\n\n  \nrsync x.tgz nas:")))
        val m = vps.copy(accounts = vps.accounts + ServerAccount(id = 9, user = "root", peopleOnly = true))
        assertEquals(listOf(8), ServersForms.procedureAccounts(m).map { it.id })
        assertEquals(ServersWords.Daily.At(210), ServersWords.readDaily("3h30"))
        assertEquals(ServersWords.Daily.OnDemand, ServersWords.readDaily(" "))
        assertNull(ServersWords.readDaily("25:00"))
        assertEquals("chaque jour à 03:30", ServersWords.whenRuns(210))
        assertEquals(Tone.WARN to "attend un accord", ServersWords.runTag(false, "attend", null))
        assertEquals(Tone.DANGER to "code 2", ServersWords.runTag(false, "", 2))
    }

    // ── Le terminal, l'écran enregistré ──

    @Test fun `pourquoi le terminal ne s'est pas ouvert, sa taille bornée`() {
        assertTrue(ServersWords.goneWords(4401, false).contains("reconnecte-toi"))
        assertTrue(ServersWords.goneWords(0, true).contains("https"))
        assertTrue(ServersWords.goneWords(0, false).contains("ne répond pas"))
        assertEquals(500 to 2, ServersWords.boundedSize(900, 1))
    }

    @Test fun `les repères - une commande repérée, un rebond de Mika, une injection, exit ne compte pas`() {
        val events = listOf(
            CastEvent(1.0, "m", "commande repérée : ls -la"),
            CastEvent(2.0, "o", "…"),
            CastEvent(3.0, "m", "Mika (rebond) : uptime"),
            CastEvent(4.0, "m", "injection de vps deploy"),
            CastEvent(9.0, "m", "commande repérée : exit"),
            CastEvent(20.0, "o", "fin"),
        )
        val marks = ServersWords.marksOf(events)
        assertEquals(listOf('c', 'k', 'i'), marks.map { it.kind })
        assertEquals("ls -la", marks[0].text)
        assertEquals("uptime", marks[1].text)
        assertEquals(marks[1], ServersWords.markAt(marks, 3.5))
        assertEquals("un silence de plus de 2 s se saute jusqu'à 1,5 s avant la suite", 18.5, ServersWords.skipSilence(events, 9.0), 1e-9)
        assertEquals("un court silence se joue", 3.0, ServersWords.skipSilence(events, 3.0), 1e-9)
        assertEquals(0.5f, ServersWords.share(10.0, 20.0), 0f)
        assertEquals(listOf(0..1, 7..8), ServersWords.highlights("rm -rf RM", "rm"))
    }
}
