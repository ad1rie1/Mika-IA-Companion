package fr.qwartz.mika.data.guide

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Ce que la voix dit en conduisant un vrai trajet (ADR 0383) : chaque manœuvre annoncée, à temps, sans bavarder. */
class HeraldTest {
    private class Said(val alongM: Double, val text: String)

    private fun drive(route: GuideRoute, kmh: Double, fromM: Double = 0.0, toM: Double = route.lengthM): List<Said> {
        val follower = Follower(route)
        val herald = Herald(route)
        return Drives.along(route.track, kmh, fromM, toM).mapNotNull { fix ->
            val p = follower.advance(fix)
            herald.next(p, fix.speedMps!!)?.let { Said(p.alongM, it) }
        }.toList()
    }

    @Test fun `en ville, chaque manœuvre se dit au moment de la faire, avant d'y être`() {
        val route = Drives.route(Drives.lake, legs = 1)
        val said = drive(route, 40.0)
        for ((i, m) in route.maneuvers.withIndex()) {
            if (m.starts || m.kind == Follower.EXIT) continue
            val at = said.filter { it.text == m.step.say && it.alongM <= m.alongM + 10 && it.alongM > m.alongM - 120 }
            assertTrue("manœuvre $i (${m.step.say}) à ${m.alongM}", at.isNotEmpty())
        }
        assertFalse(said.any { it.text.startsWith("Quittez le rond-point") }) // déjà dit en y entrant
        // une phrase met deux ou trois secondes : jamais une par seconde
        val close = said.zipWithNext().count { (a, b) -> b.alongM - a.alongM < 15 }
        assertTrue("$close phrases qui se courent après", close <= 2)
        assertTrue("${said.size} phrases pour ${route.maneuvers.size} manœuvres", said.size < route.maneuvers.size * 2)
    }

    @Test fun `sur l'autoroute, on prévient à deux kilomètres, puis de près, puis à la sortie`() {
        val route = Drives.route(Drives.long)
        val m = route.maneuvers.first { it.kind == "exit_right" && it.step.branch == "A 26" }
        val said = drive(route, 125.0, toM = m.alongM + 50).filter { "A 26" in it.text }
        assertEquals(said.joinToString { it.text }, 3, said.size)
        assertEquals(2_000.0, m.alongM - said[0].alongM, 60.0)
        assertTrue(said[0].text, said[0].text.startsWith("Dans 2 kilomètres, prenez la sortie"))
        assertTrue(said[1].text, said[1].text.startsWith("Dans 800 mètres, prenez la sortie"))
        assertEquals(m.step.say, said[2].text)
        assertTrue(m.alongM - said[2].alongM in 150.0..220.0) // six secondes avant
    }

    @Test fun `une longue ligne droite se dit une fois`() {
        val route = Drives.route(Drives.long)
        val said = drive(route, 125.0).filter { it.text.startsWith("Continuez pendant") && it.text.endsWith("kilomètres.") }
        assertTrue("${said.size}", said.size in 3..route.maneuvers.size)
        assertEquals(said.size, said.map { it.text to it.alongM.toInt() / 1000 }.distinct().size)
    }

    @Test fun `l'arrivée se dit au bout`() {
        val route = Drives.route(Drives.lake, legs = 1)
        val said = drive(route, 30.0)
        assertEquals("Votre destination est sur la droite.", said.last().text)
        assertTrue(route.lengthM - said.last().alongM < 40)
        assertTrue(said.any { it.text.startsWith("Dans ") && it.text.endsWith("votre destination sera sur la droite.") })
        assertEquals(route.maneuvers.first().step.say, Herald(route).opening())
    }

    @Test fun `les distances comme on les dit`() {
        assertEquals(
            listOf("50 mètres", "150 mètres", "300 mètres", "700 mètres", "1 kilomètre", "1,5 kilomètre", "2 kilomètres", "12 kilomètres"),
            listOf(20.0, 160.0, 310.0, 690.0, 1_020.0, 1_480.0, 2_100.0, 12_300.0).map { Herald.spoken(it) },
        )
    }
}
