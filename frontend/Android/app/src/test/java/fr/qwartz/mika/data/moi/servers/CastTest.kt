package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.MikaJson
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

/**
 * L'écran enregistré d'une session (ADR 0334, `Cast.kt`) : aller plus loin écrit la suite, revenir repart d'un écran
 * vide ; une taille change l'écran entre deux écritures ; le pas de la lecture, la vitesse, sauter un silence ; le
 * moment d'ouverture ; le fichier téléchargé, en asciicast v2 ou, sans écran, en texte.
 */
class CastTest {
    private val header = ScreenHeader(width = 120, height = 40, timestamp = 1_790_000_000)
    private val events = listOf(
        CastEvent(0.2, "o", "$ "),
        CastEvent(1.0, "o", "ls\r\n"),
        CastEvent(1.0, "r", "100x30"),
        CastEvent(1.5, "o", "a  b\r\n"),
        CastEvent(2.0, "m", "commande repérée : ls"),
        CastEvent(9.0, "o", "$ exit\r\n"),
    )

    @Test fun `aller plus loin écrit la suite, revenir repart du début`() {
        val c = CastCursor(header)
        assertEquals(listOf(CastStep.Resize(120, 40), CastStep.Write("$ ")), c.seek(events, 0.5))
        assertEquals(
            "une taille change l'écran entre deux écritures",
            listOf(CastStep.Write("ls\r\n"), CastStep.Resize(100, 30), CastStep.Write("a  b\r\n")),
            c.seek(events, 1.6),
        )
        assertEquals("un repère n'écrit rien", emptyList<CastStep>(), c.seek(events, 3.0))
        assertEquals(listOf(CastStep.Reset, CastStep.Resize(120, 40), CastStep.Write("$ ")), c.seek(events, 0.3))
        assertEquals(listOf(CastStep.Write("ls\r\n"), CastStep.Resize(100, 30), CastStep.Write("a  b\r\n$ exit\r\n")), c.seek(events, 99.0))
    }

    @Test fun `une taille illisible s'écarte, un en-tête sans taille vaut 80 sur 24`() {
        assertEquals(null, CastCursor.resizeOf("grand"))
        assertEquals(CastStep.Resize(2, 2), CastCursor.resizeOf("0x1"))
        assertEquals(CastStep.Resize(80, 24), CastCursor(ScreenHeader(width = 0, height = 0)).seek(emptyList(), 0.0).single())
    }

    @Test fun `le pas de la lecture, à sa vitesse, saute un silence, s'arrête au bout`() {
        val (t, end) = CastPlay.next(2.0, 2.0, skip = false, events = events, duration = 9.0)
        assertEquals(2.2, t, 1e-9)
        assertFalse(end)
        assertEquals(7.5, CastPlay.next(2.0, 1.0, skip = true, events = events, duration = 9.0).first, 1e-9)
        assertEquals(9.0 to true, CastPlay.next(8.95, 1.0, skip = false, events = events, duration = 9.0))
        assertEquals(listOf("0,5×", "1×", "2×", "4×"), CastPlay.SPEEDS.map(CastPlay::speedWords))
    }

    @Test fun `où s'ouvrir - la seconde demandée, une seconde avant la commande trouvée, sinon la fin`() {
        assertEquals(3.0, CastPlay.place(3.0, null, 1_000, 9.0), 0.0)
        assertEquals(4.0, CastPlay.place(null, 6_000, 1_000, 9.0), 0.0)
        assertEquals(9.0, CastPlay.place(null, null, 1_000, 9.0), 0.0)
        assertEquals("jamais au-delà de la fin", 9.0, CastPlay.place(40.0, null, 0, 9.0), 0.0)
        assertEquals(0.0, CastPlay.place(null, 500, 1_000, 9.0), 0.0)
    }

    @Test fun `Télécharger écrit un asciicast v2, ou les commandes en texte`() {
        val text = CastFiles.cast(header.copy(title = "vps"), events.take(2), started = 5_000)
        val lines = text.trimEnd('\n').split('\n')
        assertEquals(3, lines.size)
        val head = MikaJson.parseToJsonElement(lines[0]).jsonObject
        assertEquals(2, head["version"]!!.jsonPrimitive.content.toInt())
        assertEquals(120, head["width"]!!.jsonPrimitive.content.toInt())
        assertEquals(1_790_000_000L, head["timestamp"]!!.jsonPrimitive.content.toLong())
        assertEquals("vps", head["title"]!!.jsonPrimitive.content)
        val e = MikaJson.parseToJsonElement(lines[2]) as JsonArray
        assertEquals(listOf("1.0", "o", "ls\r\n"), e.map { it.jsonPrimitive.content })
        val noStamp = MikaJson.parseToJsonElement(CastFiles.cast(ScreenHeader(), emptyList(), started = 7_000).trim()).jsonObject
        assertEquals("sans horodatage, le début de la session", 7L, noStamp["timestamp"]!!.jsonPrimitive.content.toLong())

        val zone = ZoneId.of("Europe/Paris")
        val cmds = CastFiles.commands(
            listOf(Command(at = 0, who = Who("mika"), text = "uptime", exitStatus = 0, output = " 15:00 up 3 days", outputCut = true)),
            zone,
        )
        assertTrue(cmds, cmds.startsWith("# 01:00:00 · Mika · code 0\n$ uptime\n 15:00 up 3 days\n…"))
        assertEquals("session-41.cast", CastFiles.castName(41))
        assertEquals("session-41.txt", CastFiles.textName(41))
    }
}
