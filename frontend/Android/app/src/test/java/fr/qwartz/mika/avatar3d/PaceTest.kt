package fr.qwartz.mika.avatar3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.ceil

/** La cadence de Mika : toutes ses images quand elle bouge pour de bon, moins le reste du temps (la batterie). */
class PaceTest {
    private fun fps(lively: Boolean = false, asleep: Boolean = false, dimmed: Boolean = false, saving: Boolean = false) =
        Pace.fps(lively, asleep, dimmed, saving)

    @Test fun `vive, calme, endormie`() {
        assertEquals(60, fps(lively = true))
        assertEquals(30, fps())
        assertEquals(15, fps(asleep = true))
        assertEquals("un bâillement garde toutes ses images", 60, fps(lively = true, asleep = true))
    }

    @Test fun `rangée contre le bord, ou l'économiseur actif, elle ralentit`() {
        assertEquals(15, fps(lively = true, dimmed = true))
        assertEquals(30, fps(lively = true, saving = true))
        assertEquals(15, fps(saving = true))
    }

    /** L'attente tombe après le battement d'avant et avant le bon, sur les écrans courants. */
    @Test fun `l'attente mène au bon battement de l'écran`() {
        for (hz in listOf(60, 120)) for (fps in listOf(Pace.FULL, Pace.CALM, Pace.SLOW)) {
            val beat = 1_000f / hz
            val next = ceil(Pace.waitMs(fps) / beat) * beat
            assertEquals("$fps images/s à $hz Hz", 1_000f / fps, next, 0.1f)
            assertTrue("le battement se demande à l'avance", next - Pace.waitMs(fps) >= 4f)
        }
    }
}
