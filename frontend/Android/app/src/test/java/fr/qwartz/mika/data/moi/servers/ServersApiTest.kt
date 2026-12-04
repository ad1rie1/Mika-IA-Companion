package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.data.auth.Credentials
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.vault.VaultApi
import fr.qwartz.mika.data.net.ServerBase
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit

/**
 * Serveurs sur l'API par personne (`protocole-moi/serveurs.md`, ADR 0331–0334) : les formes telles que le serveur les
 * écrit (la liste, une fiche, les réglages et les clés SSH), ce que chaque lecture demande, les écritures — seuls les
 * champs donnés partent, une création porte sa clé d'envoi, accorder renvoie l'empreinte lue et refuser non —, un
 * refus en mots ; les clés SSH du coffre (générer, importer : jamais une phrase de passe vide).
 */
class ServersApiTest {
    private val server = MockWebServer()
    private val client = OkHttpClient.Builder().connectTimeout(2, TimeUnit.SECONDS).readTimeout(2, TimeUnit.SECONDS).build()
    private lateinit var moi: MoiApi
    private lateinit var api: ServersApi

    @Before fun start() {
        server.start()
        val base = (ServerBase.parse(server.url("/").toString()) as ServerBase.Parsed.Ok).base
        moi = MoiApi(client, { Credentials(base, "mw_secret") }, {}, Dispatchers.IO)
        api = ServersApi(moi)
    }

    @After fun stop() = server.close()

    private fun ok(body: String) = server.enqueue(MockResponse.Builder().body(body).build())

    private fun bodyOf(req: mockwebserver3.RecordedRequest): JsonObject = MikaJson.parseToJsonElement(req.body!!.utf8()).jsonObject

    @Test fun `la liste se lit telle que le serveur l'écrit`() = runBlocking {
        ok(
            """{"machines": [{"id": 3, "key": "vps", "name": "vps", "host": "vps.exemple.net", "port": 22, "purpose": "le site",
                 "tags": ["prod"], "routes": [{"route": "serveur", "kind": "serveur", "label": "Par le serveur"}],
                 "level": "accord", "level_label": "Sur ton accord", "owner": {"kind": "personne", "key": "user_1", "name": "Adrien", "me": true},
                 "mine": true, "access": "proprietaire", "can": {"connect": true, "address": true, "people_only": true, "host_key": true},
                 "local": {"open": false}, "host_key": {"algorithm": "ssh-ed25519", "fingerprint": "SHA256:abc", "state": "confirmee"},
                 "accounts": 2, "open_sessions": 1, "opened": [{"session": 41, "who": {"kind": "personne", "key": "user_1", "name": "Adrien", "me": true}, "user": "deploy", "since": 1000, "mika_cut": false}],
                 "last_session": {"id": 40, "who": {"kind": "mika"}, "started": 900, "ended": 950, "origin": "chat"},
                 "procedures": 1, "to_validate": 0, "accords": 0, "shares": [], "my_share": 0,
                 "system": "Debian 12", "banner": "SSH-2.0-OpenSSH_9.2p1", "address": "203.0.113.10"}],
               "todo": [{"kind": "procedure", "machine": 3, "machine_name": "vps", "id": 7, "name": "Mettre à jour"}],
               "open": [{"session": 41, "machine": {"id": 3, "name": "vps"}, "user": "deploy", "since": 1000}],
               "levels": [{"level": "invisible", "label": "Invisible"}], "shares": [], "secure": false}""",
        )
        val s = (api.summary() as MoiApi.Result.Ok).value
        assertEquals("/api/moi/serveurs", server.takeRequest().url.encodedPath)
        val m = s.machines.single()
        assertEquals("vps.exemple.net", m.host)
        assertEquals(ServerLevels.ASK, m.level)
        assertTrue(m.can.address)
        assertTrue(m.can.peopleOnly)
        assertFalse("ce que le serveur ne dit pas n'est pas permis", m.can.delete)
        assertEquals(HostKeyStates.CONFIRMED, m.hostKey?.state)
        assertEquals("deploy", m.opened.single().user)
        assertEquals("mika", m.lastSession?.who?.kind)
        assertEquals("Debian 12", m.system)
        assertEquals("203.0.113.10", m.address)
        assertEquals(7, s.todo.single().id)
        assertEquals(41, s.open.single().session)
        assertFalse("en http hors du réseau local, le terminal sera refusé", s.secure)
    }

    @Test fun `une fiche, ses comptes, ses clés d'hôte, ses commandes sensibles, ses rebonds`() = runBlocking {
        ok(
            """{"id": 3, "name": "vps", "host": "vps.exemple.net", "port": 2222,
               "routes": [{"route": "rebond:5", "kind": "rebond", "via": {"id": 5, "name": "bastion"}}],
               "accounts": [{"id": 8, "user": "deploy", "people_only": true, "note": "", "usable": true,
                             "entry": {"id": 12, "name": "vps deploy", "kind": "ssh", "seen": true}}],
               "host_keys": [{"id": 1, "fingerprint": "SHA256:abc", "state": "changee", "decided_by": {"kind": "personne", "name": "Adrien"}}],
               "sensitive": {"defaults": [{"key": "rm-rf", "label": "rm -rf", "why": "efface", "removed": true, "rule": 4}],
                             "added": [{"id": 9, "pattern": "systemctl stop", "why": "coupe le site"}]},
               "procedures": [{"id": 7, "name": "Mettre à jour", "steps": ["apt update", "apt upgrade -y"], "state": "proposee",
                               "runs_as": {"id": 8, "user": "deploy"}, "seen": "f00d", "daily_at": 210}],
               "jumps": [{"id": 5, "name": "bastion"}], "can": {"accounts": true}}""",
        )
        val m = (api.machine(3) as MoiApi.Result.Ok).value
        assertEquals("/api/moi/serveurs/machines/3", server.takeRequest().url.encodedPath)
        assertEquals(2222, m.port)
        assertEquals("bastion", m.routes.single().via?.name)
        val a = m.accounts.single()
        assertTrue(a.peopleOnly)
        assertEquals("ssh", a.entry.kind)
        assertEquals(HostKeyStates.CHANGED, m.hostKeys.single().state)
        assertTrue(m.sensitive.defaults.single().removed)
        assertEquals(4, m.sensitive.defaults.single().rule)
        assertEquals("systemctl stop", m.sensitive.added.single().pattern)
        val p = m.procedures.single()
        assertTrue(p.proposed)
        assertEquals(210, p.dailyAt)
        assertEquals("f00d", p.seen)
        assertEquals("deploy", p.runsAs?.user)
        assertEquals(listOf(5), m.jumps.map { it.id })
    }

    @Test fun `les réglages - les clés SSH et les machines qui s'en servent, la garde, la place`() = runBlocking {
        ok(
            """{"sensitive": [{"key": "rm-rf", "label": "rm -rf", "why": "efface"}, {"key": "shutdown", "label": "shutdown"}],
               "by_machine": [{"machine": {"id": 3, "name": "vps", "key": "vps"}, "added": [{"id": 9, "pattern": "systemctl stop", "why": ""}], "removed": []}],
               "keep": {"sessions_days": 365, "screens_days": 90},
               "footprint": {"sessions": 214, "commands": 3000, "screens": 38, "screens_bytes": 40000000, "rows_bytes": 3000000},
               "local": {"mode": "operateurs", "label": "Réservé aux opérateurs"},
               "ssh_keys": [{"entry": 12, "name": "vps deploy", "fingerprint": "SHA256:abc", "public_key": "ssh-ed25519 AAAA deploy",
                             "has_passphrase": true, "created": 5, "used_by": [{"machine": {"id": 3, "name": "vps"}, "account": {"id": 8, "user": "deploy"}}]}],
               "secure": true}""",
        )
        val s = (api.settings() as MoiApi.Result.Ok).value
        assertEquals("/api/moi/serveurs/reglages", server.takeRequest().url.encodedPath)
        assertEquals(2, s.sensitive.size)
        assertEquals("", s.sensitive[1].why)
        assertEquals(90, s.keep.screensDays)
        assertEquals(43_000_000L, s.footprint.screensBytes + s.footprint.rowsBytes)
        assertEquals(ServersForms.LOCAL_OPERATORS, s.local?.mode)
        val k = s.sshKeys.single()
        assertTrue(k.hasPassphrase)
        assertEquals(3, k.usedBy.single().machine.id)
        assertEquals("deploy", k.usedBy.single().account.user)
    }

    @Test fun `les sessions, l'écran, les commandes et les accords demandent ce qu'il faut`() = runBlocking {
        ok("""{"items": [], "more": false}""")
        api.sessions()
        val all = server.takeRequest()
        assertEquals("/api/moi/serveurs/sessions", all.url.encodedPath)
        assertNull(all.url.queryParameter("ouvertes"))
        assertEquals("50", all.url.queryParameter("limit"))
        ok("""{"items": [], "more": false}""")
        api.sessions(machine = 3, openOnly = true, offset = 50)
        val one = server.takeRequest()
        assertEquals("/api/moi/serveurs/machines/3/sessions", one.url.encodedPath)
        assertEquals("1", one.url.queryParameter("ouvertes"))
        assertEquals("50", one.url.queryParameter("offset"))

        ok("""{"header": {"width": 120, "height": 40}, "events": [[0.5, "o", "$ "], [1.0, "r", "100x30"], [1.2, "m", "commande repérée : ls"], ["x"]], "next": 3, "total": 3, "duration": 12.5, "complete": true, "open": false}""")
        val page = (api.screen(41, offset = 0) as MoiApi.Result.Ok).value
        val screen = server.takeRequest()
        assertEquals("/api/moi/serveurs/sessions/41/ecran", screen.url.encodedPath)
        assertNull("la première page ne dit pas d'offset", screen.url.queryParameter("offset"))
        assertEquals(120, page.header.width)
        assertEquals("un événement mal formé s'écarte", listOf("o", "r", "m"), page.castEvents().map { it.kind })
        assertEquals(12.5, page.duration, 0.0)

        ok("""{"items": [{"id": 1, "session": 41, "machine": 3, "text": "rm -rf /tmp/x", "sensitive": ["rm -rf"], "grant": "trente", "exit_status": 0}], "more": true}""")
        val found = (api.commands("  rm -rf  ", machine = 3) as MoiApi.Result.Ok).value
        val q = server.takeRequest()
        assertEquals("/api/moi/serveurs/commandes", q.url.encodedPath)
        assertEquals("rm -rf", q.url.queryParameter("q"))
        assertEquals("3", q.url.queryParameter("machine"))
        assertEquals("trente", found.items.single().grant)
        assertTrue(found.more)

        ok("""{"items": [{"id": 77, "capability": "bastion.run", "machine": {"id": 3, "name": "vps"}, "text": "Sur « vps », compte deploy, elle lancera :\nuptime", "digest": "d1", "choices": ["accept", "trente", "refuse"]}]}""")
        val accords = (api.accords(session = 41) as MoiApi.Result.Ok).value
        assertEquals("41", server.takeRequest().url.queryParameter("session"))
        val a = accords.items.single()
        assertFalse(a.sensitive)
        assertTrue(ServersWords.offersThirty(a.capability, a.choices))
    }

    @Test fun `déclarer une machine porte sa clé d'envoi, ses comptes partent ensuite`() = runBlocking {
        ok("""{"ok": true, "message": "Machine déclarée.", "machine": {"id": 9, "key": "nas", "name": "NAS"}}""")
        val draft = MachineDraft(name = " NAS ", host = " 192.168.1.20 ", port = "", tags = listOf("maison"), level = ServerLevels.KNOWS)
        val done = (api.createMachine(ServersForms.createBody(draft), "cle-1") as MoiApi.Result.Ok).value
        val req = server.takeRequest()
        assertEquals("/api/moi/serveurs/machines/creer", req.url.encodedPath)
        assertEquals("POST", req.method)
        assertEquals("cle-1", req.headers["Idempotency-Key"])
        val body = bodyOf(req)
        assertEquals("NAS", body["name"]!!.jsonPrimitive.content)
        assertEquals("192.168.1.20", body["host"]!!.jsonPrimitive.content)
        assertEquals("un port vide : 22", 22, body["port"]!!.jsonPrimitive.content.toInt())
        assertEquals(listOf("serveur"), (body["routes"] as JsonArray).map { it.jsonPrimitive.content })
        assertEquals("connait", body["level"]!!.jsonPrimitive.content)
        assertEquals(9, done.machine?.id)
    }

    @Test fun `accorder renvoie l'empreinte lue, refuser n'en envoie pas, 30 min se dit trente`() = runBlocking {
        ok("""{"ok": true, "status": "approved"}""")
        api.decide(77, AccordDecisions.THIRTY, "d1")
        val thirty = server.takeRequest()
        assertEquals("/api/moi/serveurs/accords/77/decider", thirty.url.encodedPath)
        assertEquals("accord-77-trente", thirty.headers["Idempotency-Key"])
        val b = bodyOf(thirty)
        assertEquals("trente", b["decision"]!!.jsonPrimitive.content)
        assertEquals("d1", b["seen"]!!.jsonPrimitive.content)
        ok("""{"ok": true, "status": "rejected"}""")
        api.decide(77, AccordDecisions.REFUSE, "d1")
        val refuse = bodyOf(server.takeRequest())
        assertEquals(setOf("decision"), refuse.keys)
    }

    @Test fun `valider une procédure telle qu'on l'a lue, fixer son heure, fermer une session`() = runBlocking {
        ok("""{"ok": true, "message": "Validée."}""")
        api.validate(7, "f00d", launch = true, key = "k")
        val v = server.takeRequest()
        assertEquals("/api/moi/serveurs/procedures/7/valider", v.url.encodedPath)
        assertEquals("f00d", bodyOf(v)["seen"]!!.jsonPrimitive.content)
        ok("""{"ok": true}""")
        api.setHour(7, null)
        assertEquals("à la demande : -1", -1, bodyOf(server.takeRequest())["daily_at"]!!.jsonPrimitive.content.toInt())
        ok("""{"ok": true}""")
        api.closeSession(41)
        val c = server.takeRequest()
        assertEquals("/api/moi/serveurs/sessions/41/fermer", c.url.encodedPath)
        assertTrue("sans raison, un corps vide", bodyOf(c).isEmpty())
        ok("""{"ok": true}""")
        api.closeSession(41, "x".repeat(400))
        assertEquals(ServerLimits.REASON, bodyOf(server.takeRequest())["reason"]!!.jsonPrimitive.content.length)
    }

    @Test fun `partager une machine, la quitter, un refus en mots`() = runBlocking {
        ok("""{"ok": true}""")
        api.share(3, "user_2", ServerShares.ADMIN, account = 8)
        val s = server.takeRequest()
        assertEquals("/api/moi/serveurs/machines/3/partager", s.url.encodedPath)
        val b = bodyOf(s)
        assertEquals("user_2", b["person"]!!.jsonPrimitive.content)
        assertEquals("administrer", b["level"]!!.jsonPrimitive.content)
        assertEquals(8, b["account"]!!.jsonPrimitive.content.toInt())
        ok("""{"ok": true}""")
        api.quit(15)
        assertEquals("/api/moi/serveurs/partages/15/quitter", server.takeRequest().url.encodedPath)
        server.enqueue(MockResponse.Builder().code(400).body("""{"error": "Cette clé est déjà prise.", "fields": {"key": "déjà prise"}}""").build())
        val e = (api.editMachine(3, ServersApi.machineBody(key = "nas")) as MoiApi.Result.Failed).error
        assertEquals("Cette clé est déjà prise.", e.message)
        assertEquals("déjà prise", e.fields["key"])
    }

    @Test fun `une clé SSH se génère ou s'importe au coffre, sans phrase de passe vide`() = runBlocking {
        val vault = VaultApi(moi)
        ok("""{"ok": true, "entry": {"id": 12, "kind": "ssh", "name": "vps deploy", "ssh": {"public_key": "ssh-ed25519 AAAA", "fingerprint": "SHA256:abc", "type": "ssh-ed25519"}}}""")
        vault.generateSshKey("vps deploy", "ed25519", passphrase = "", login = "deploy", key = "g1")
        val g = server.takeRequest()
        assertEquals("/api/moi/coffre/cles-ssh/generer", g.url.encodedPath)
        assertEquals("g1", g.headers["Idempotency-Key"])
        val gb = bodyOf(g)
        assertEquals("ed25519", gb["kind"]!!.jsonPrimitive.content)
        assertEquals("deploy", gb["login"]!!.jsonPrimitive.content)
        assertNull("une phrase de passe vide ne part pas", gb["passphrase"])
        ok("""{"ok": true}""")
        vault.importSshKey("ancienne", "-----BEGIN OPENSSH PRIVATE KEY-----\n…", passphrase = "phrase")
        val i = bodyOf(server.takeRequest())
        assertTrue(i["private_key"]!!.jsonPrimitive.content.startsWith("-----BEGIN"))
        assertEquals("phrase", i["passphrase"]!!.jsonPrimitive.content)
        assertNull("sans compte, ni login ni commentaire", i["comment"])
    }

    @Test fun `le WebSocket du terminal est sous api moi`() {
        assertEquals("/api/moi/serveurs/terminal", ServersApi.TERMINAL_PATH)
        val base = (ServerBase.parse(server.url("/").toString()) as ServerBase.Parsed.Ok).base
        val url = OkHttpTermConnector.wsUrl(Credentials(base, "t"))
        assertTrue(url, url.startsWith("ws://") && url.endsWith("/api/moi/serveurs/terminal"))
    }
}
