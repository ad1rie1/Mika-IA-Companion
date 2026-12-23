package fr.qwartz.mika.car

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Le compte des écrans, tel que l'hôte le tient : passé cinq, il ferme l'app. */
class TaskStepsTest {
    private val steps = TaskSteps()

    @Test
    fun `le plus long chemin tient, et pas un ecran de plus`() {
        // accueil, autour de moi, les restaurants, l'un d'eux, le départ
        val path = listOf(StepKind.LIST, StepKind.LIST, StepKind.LIST, StepKind.LAST, StepKind.LAST)
        var at = 0
        for (kind in path) {
            assertTrue("$kind après $at", TaskSteps.fits(at, kind))
            at = steps.first(kind)
        }
        assertEquals(5, at)
        assertFalse(TaskSteps.fits(at, StepKind.LAST))
    }

    @Test
    fun `une liste ne vient jamais en cinquieme`() {
        assertTrue(TaskSteps.fits(3, StepKind.LIST))
        assertFalse(TaskSteps.fits(4, StepKind.LIST))
        assertTrue(TaskSteps.fits(4, StepKind.LAST))
    }

    @Test
    fun `un GPS remet le compte a un, d'ou qu'on vienne`() {
        repeat(5) { steps.first(StepKind.LAST) }
        assertTrue(TaskSteps.fits(5, StepKind.DRIVE))
        assertEquals(1, steps.first(StepKind.DRIVE))
        assertEquals(2, steps.first(StepKind.LIST))
    }

    @Test
    fun `revenir a un ecran que l'hote a vu rend les crans d'apres`() {
        val home = steps.first(StepKind.LIST)
        steps.first(StepKind.LIST)
        steps.first(StepKind.LIST)
        steps.again(home)
        assertEquals(2, steps.first(StepKind.LIST))
    }

    @Test
    fun `un ecran jamais montre compte aussi pour celui qui est dessus`() {
        assertEquals(2, steps.first(StepKind.LAST, unseen = 1))
    }
}
