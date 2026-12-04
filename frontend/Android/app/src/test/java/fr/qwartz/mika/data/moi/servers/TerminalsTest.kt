package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.data.moi.MoiError
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Le terminal du téléphone (`serveurs/terminal.md`, ADR 0333) : les touches en séquences xterm, les trames dans les deux
 * sens (une trame illisible s'écarte), ce qu'il garde pour le rejouer (borné), et une session de bout en bout contre une
 * fausse socket — ouvrir, confirmer la clé d'hôte (au propriétaire seul), taper, le panneau de Mika, fermer ; pourquoi
 * rien ne s'est ouvert ; au plus huit ; l'arrière-plan et la déconnexion ferment tout.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class TerminalsTest {
    private val esc = "\u001b"

    // ── Les touches ──

    @Test fun `les touches de la barre et d'un clavier, avec Ctrl et Alt`() {
        assertEquals("$esc[A", TerminalKeys.key(TermKey.UP))
        assertEquals("le mode curseur d'application (vim, less)", "${esc}OA", TerminalKeys.key(TermKey.UP, appCursor = true))
        assertEquals("$esc[1;5A", TerminalKeys.key(TermKey.UP, TermMods(ctrl = true)))
        assertEquals("$esc[5;3~", TerminalKeys.key(TermKey.PAGE_UP, TermMods(alt = true)))
        assertEquals("$esc[6~", TerminalKeys.key(TermKey.PAGE_DOWN))
        assertEquals("$esc\t", TerminalKeys.key(TermKey.TAB, TermMods(alt = true)))
        assertEquals("\u007f", TerminalKeys.key(TermKey.BACKSPACE))
        assertEquals("\u0003", TerminalKeys.text("c", TermMods(ctrl = true)))
        assertEquals("Ctrl ne vaut que pour la première", "\u0003c", TerminalKeys.text("Cc", TermMods(ctrl = true)))
        assertEquals("${esc}x", TerminalKeys.text("x", TermMods(alt = true)))
        assertEquals("ab\rc\r", TerminalKeys.text("ab\nc\r\n"))
        assertEquals("é", TerminalKeys.text("é", TermMods(ctrl = true)))
        assertEquals(TermKey.PAGE_UP, TerminalKeys.long(TermKey.UP))
        assertEquals(TermKey.END, TerminalKeys.long(TermKey.RIGHT))
        assertNull(TerminalKeys.long(TermKey.TAB))
    }

    // ── Les trames ──

    private fun json(s: String): JsonObject = MikaJson.parseToJsonElement(s).jsonObject

    @Test fun `ce que le téléphone envoie`() {
        val open = json(TerminalOut.open(3, 0, "", 900, 1))
        assertEquals("open", open["type"]!!.jsonPrimitive.content)
        assertNull("0 : le seul compte", open["account"])
        assertNull("vide : la route serveur", open["route"])
        assertEquals(500, open["cols"]!!.jsonPrimitive.content.toInt())
        assertEquals(2, open["rows"]!!.jsonPrimitive.content.toInt())
        val jump = json(TerminalOut.open(3, 8, "rebond:5", 80, 24))
        assertEquals(8, jump["account"]!!.jsonPrimitive.content.toInt())
        assertEquals("rebond:5", jump["route"]!!.jsonPrimitive.content)
        assertEquals("SHA256:abc", json(TerminalOut.hostKey(3, "SHA256:abc"))["fingerprint"]!!.jsonPrimitive.content)
        assertEquals(12, json(TerminalOut.inject(12))["entry"]!!.jsonPrimitive.content.toInt())
        assertEquals("true", json(TerminalOut.mika(true))["cut"]!!.jsonPrimitive.content)
        assertEquals("ls\r", json(TerminalOut.input("ls\r"))["data"]!!.jsonPrimitive.content)
    }

    @Test fun `ce que le serveur envoie, et une trame illisible qui s'écarte`() {
        val ready = TerminalIn.parse(READY) as TerminalIn.Ready
        assertEquals(41, ready.session)
        assertEquals("deploy", ready.account.user)
        assertEquals("accord", ready.mika.level)
        assertEquals("$esc[31mrouge", (TerminalIn.parse("""{"type":"output","data":"\u001b[31mrouge"}""") as TerminalIn.Output).data)
        val accords = TerminalIn.parse("""{"type":"accords","items":[{"id":77,"capability":"bastion.sensitive","text":"rm -rf /srv/old","choices":["accept","refuse"]}]}""") as TerminalIn.Accords
        assertTrue(accords.items.single().sensitive)
        val closed = TerminalIn.parse("""{"type":"closed","session":41,"reason":"fermée par son propriétaire","by":{"key":"user_1","name":"Adrien"},"exit_status":130}""") as TerminalIn.Closed
        assertEquals(130, closed.exitStatus)
        assertNull(TerminalIn.parse("pas du json"))
        assertNull(TerminalIn.parse("""{"type":"inconnue"}"""))
        assertNull(TerminalIn.parse("""{"type":"output"}"""))
        assertNull(TerminalIn.parse("""{"type":"ready","session":"quarante"}"""))
        assertNull(TerminalIn.parse("[1, 2]"))
    }

    // ── Ce qu'il garde ──

    @Test fun `ce qu'il a affiché se rejoue, borné, une partie perdue fait repartir l'écran`() {
        val log = TerminalLog(max = 10)
        log.add("12345")
        log.add("67890")
        assertEquals(2L, log.version.value)
        assertEquals(TerminalLog.Slice(2, "1234567890", false), log.since(0))
        log.add("abc")
        assertEquals(TerminalLog.Slice(3, "67890abc", false), log.since(1))
        log.add("defghij")
        assertEquals(TerminalLog.Slice(4, "abcdefghij", true), log.since(1))
        assertEquals(TerminalLog.Slice(4, "", false), log.since(4))
        log.add("")
        assertEquals("rien d'ajouté, rien de changé", 4L, log.version.value)
    }

    // ── Une session ──

    private class FakeSocket : TermSocket {
        val sent = mutableListOf<String>()
        var closed: Int? = null
        override fun send(text: String): Boolean {
            sent += text
            return true
        }
        override fun close(code: Int, reason: String) {
            closed = code
        }
        fun types(): List<String> = sent.map { MikaJson.parseToJsonElement(it).jsonObject["type"]!!.jsonPrimitive.content }
        fun last(): JsonObject = MikaJson.parseToJsonElement(sent.last()).jsonObject
    }

    private class FakeConnector(var signedIn: Boolean = true) : TermConnector {
        val listeners = mutableListOf<TermSocketListener>()
        val sockets = mutableListOf<FakeSocket>()
        override fun connect(listener: TermSocketListener): TermSocket? {
            if (!signedIn) return null
            listeners += listener
            return FakeSocket().also { sockets += it }
        }
    }

    private fun TestScope.terminals(c: FakeConnector) = Terminals(c, backgroundScope, { testScheduler.currentTime })

    @Test fun `ouvrir, confirmer la clé d'hôte, taper, le panneau de Mika, fermer`() = runTest {
        val c = FakeConnector()
        val terms = terminals(c)
        val t = terms.open(3, 8, "", "vps\u001b[2J", "vps", 100, 30)!!
        assertEquals("son nom sans caractère de contrôle", "vps[2J", t.name)
        runCurrent()
        val socket = c.sockets.single()
        val l = c.listeners.single()
        l.onOpen()
        runCurrent()
        assertEquals(listOf("open"), socket.types())
        assertEquals(100, socket.last()["cols"]!!.jsonPrimitive.content.toInt())

        l.onText("""{"type":"host_key","machine":3,"state":"a_confirmer","algorithm":"ssh-ed25519","fingerprint":"SHA256:abc","can_confirm":true}""")
        runCurrent()
        assertEquals(TerminalPhase.HOST_KEY, t.state.value.phase)
        assertTrue(t.log.since(0).text.contains("SHA256:abc"))
        t.input("rien avant ready")
        runCurrent()
        assertEquals("rien ne se tape avant l'ouverture", listOf("open"), socket.types())
        t.confirmHostKey()
        runCurrent()
        assertEquals("SHA256:abc", socket.last()["fingerprint"]!!.jsonPrimitive.content)
        assertEquals(TerminalPhase.CONNECTING, t.state.value.phase)

        l.onText(READY)
        runCurrent()
        assertEquals(TerminalPhase.READY, t.state.value.phase)
        assertEquals("il demande les entrées et dit sa taille", listOf("open", "host_key", "entries", "resize"), socket.types())
        assertEquals(terms.alive(3, 8), t)

        t.input("ls\r")
        t.resize(100, 30)
        t.resize(120, 30)
        runCurrent()
        assertEquals("la même taille ne se redit pas", listOf("input", "resize"), socket.types().drop(4))

        l.onText("""{"type":"panel","line":{"command":5,"text":"uptime","done":false}}""")
        l.onText("""{"type":"panel","line":{"command":5,"text":"uptime","done":true,"exit_status":0,"grant":"trente"}}""")
        l.onText("""{"type":"error","code":"x","message":"Entrée introuvable."}""")
        runCurrent()
        val line = t.state.value.panel.single()
        assertTrue(line.done)
        assertEquals("trente", line.grant)
        assertEquals("une erreur après l'ouverture ne ferme rien", TerminalPhase.READY, t.state.value.phase)

        t.close()
        runCurrent()
        assertEquals("close", socket.types().last())
        l.onText("""{"type":"closed","session":41,"reason":"fermée par toi","exit_status":0}""")
        runCurrent()
        assertEquals(TerminalPhase.CLOSED, t.state.value.phase)
        assertTrue(t.log.since(0).text.contains("Session fermée : fermée par toi · code 0"))
        advanceTimeBy(TerminalSession.CLOSE_GRACE_MS + 1)
        assertEquals(1000, socket.closed)
        assertNull(terms.alive(3))
    }

    @Test fun `seul son propriétaire confirme une clé d'hôte`() = runTest {
        val c = FakeConnector()
        val t = terminals(c).open(3, 0, "", "vps", "vps", 80, 24)!!
        runCurrent()
        c.listeners.single().onText("""{"type":"host_key","machine":3,"state":"changee","fingerprint":"SHA256:new","can_confirm":false,"owner":{"key":"user_2","name":"Léa"}}""")
        runCurrent()
        t.confirmHostKey()
        runCurrent()
        assertTrue(c.sockets.single().sent.isEmpty())
        assertEquals(TerminalPhase.HOST_KEY, t.state.value.phase)
        assertTrue(t.log.since(0).text.contains("Seul·e Léa, son propriétaire, peut la confirmer."))
    }

    @Test fun `pourquoi rien ne s'est ouvert`() = runTest {
        val c = FakeConnector()
        val terms = terminals(c)
        val insecure = terms.open(3, 0, "", "vps", "vps", 80, 24)!!
        runCurrent()
        c.listeners.last().onFailure(403, TerminalSession.INSECURE)
        runCurrent()
        assertEquals(TerminalPhase.FAILED, insecure.state.value.phase)
        assertTrue(insecure.state.value.failure.contains("https"))

        val refused = terms.open(3, 0, "", "vps", "vps", 80, 24)!!
        runCurrent()
        c.listeners.last().onText("""{"type":"error","code":"cle_inconnue","message":"Le compte n'a pas d'entrée."}""")
        runCurrent()
        assertEquals("cle_inconnue", refused.state.value.failureCode)

        c.signedIn = false
        val out = terms.open(3, 0, "", "vps", "vps", 80, 24)!!
        runCurrent()
        assertEquals(MoiError.SIGNED_OUT, out.state.value.failure)
    }

    @Test fun `au plus huit, l'arrière-plan puis la déconnexion ferment tout`() = runTest {
        val c = FakeConnector()
        val terms = terminals(c)
        repeat(Terminals.MAX) { assertNotNull(terms.open(it + 1, 0, "", "m$it", "m$it", 80, 24)) }
        assertNull(terms.open(99, 0, "", "trop", "trop", 80, 24))
        runCurrent()
        assertEquals("l'état de chacun, suivi pour les écrans", Terminals.MAX, terms.states.value.count { it.value.alive })
        val visible = MutableStateFlow(true)
        terms.follow(visible)
        runCurrent()
        visible.value = false
        runCurrent()
        advanceTimeBy(Terminals.BACKGROUND_GRACE_MS - 1_000)
        runCurrent()
        assertTrue("un passage par une autre app ne coupe rien", terms.list.value.all { it.state.value.alive })
        visible.value = true
        runCurrent()
        visible.value = false
        runCurrent()
        advanceTimeBy(Terminals.BACKGROUND_GRACE_MS + 1)
        runCurrent()
        assertTrue(terms.list.value.none { it.state.value.alive })
        assertEquals(Terminals.BACKGROUND, terms.list.value.first().state.value.closed?.reason)
        assertTrue(terms.states.value.values.none { it.alive })
        assertFalse("un terminal fermé reste lisible", terms.list.value.isEmpty())
        terms.wipe()
        assertTrue(terms.list.value.isEmpty())
    }

    private companion object {
        const val READY = """{"type":"ready","session":41,"machine":3,"account":{"id":8,"user":"deploy"},"route":"serveur","cols":80,"rows":24,"mika":{"level":"accord","level_label":"Sur ton accord","cut":false}}"""
    }
}
