package fr.qwartz.mika.ui.avatar

import fr.qwartz.mika.data.avatar.WindowPlace
import fr.qwartz.mika.data.avatar.WindowPlace.Corner
import fr.qwartz.mika.ui.avatar.AvatarWindowLayout.LARGE_WIDTH
import fr.qwartz.mika.ui.avatar.AvatarWindowLayout.MARGIN_X
import fr.qwartz.mika.ui.avatar.AvatarWindowLayout.MARGIN_Y
import fr.qwartz.mika.ui.avatar.AvatarWindowLayout.SMALL_WIDTH
import fr.qwartz.mika.ui.avatar.AvatarWindowLayout.TAB
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Sa fenêtre dans le chat (ADR 0340) : sa taille, ses coins, rangée, lâchée, touchée. Une zone de fil de S25 : 412 × 560. */
class AvatarWindowLayoutTest {
    private val w = 412f
    private val h = 560f

    @Test fun `petite et grande gardent le même rapport, et tiennent dans la zone sans rapetisser`() {
        assertEquals(SMALL_WIDTH, AvatarWindowLayout.width(large = false, w, h), 0f)
        assertEquals(LARGE_WIDTH, AvatarWindowLayout.width(large = true, w, h), 0f)
        assertEquals(150f, AvatarWindowLayout.height(SMALL_WIDTH), 0.1f)
        assertEquals(284f, AvatarWindowLayout.height(LARGE_WIDTH), 0.01f)
    }

    @Test fun `le clavier ouvert, elle rapetisse pour tenir, jamais sous la moitié`() {
        val short = 200f
        val large = AvatarWindowLayout.width(large = true, w, short)
        assertEquals(short - 2 * MARGIN_Y, AvatarWindowLayout.height(large), 0.01f)
        assertEquals(LARGE_WIDTH / 2, AvatarWindowLayout.width(large = true, w, 40f), 0f)
    }

    @Test fun `chaque coin la pose contre ses deux bords`() {
        val small = SMALL_WIDTH
        val sh = AvatarWindowLayout.height(small)
        assertEquals(w - MARGIN_X - small to MARGIN_Y, AvatarWindowLayout.offset(WindowPlace(Corner.TOP_RIGHT), small, w, h))
        assertEquals(MARGIN_X to MARGIN_Y, AvatarWindowLayout.offset(WindowPlace(Corner.TOP_LEFT), small, w, h))
        assertEquals(MARGIN_X to h - MARGIN_Y - sh, AvatarWindowLayout.offset(WindowPlace(Corner.BOTTOM_LEFT), small, w, h))
        assertEquals(w - MARGIN_X - small to h - MARGIN_Y - sh, AvatarWindowLayout.offset(WindowPlace(Corner.BOTTOM_RIGHT), small, w, h))
    }

    @Test fun `rangée, il ne dépasse du bord qu'une languette`() {
        val small = SMALL_WIDTH
        val (xr, _) = AvatarWindowLayout.offset(WindowPlace(Corner.TOP_RIGHT, tucked = true), small, w, h)
        assertEquals(TAB, w - xr, 0f)
        val (xl, _) = AvatarWindowLayout.offset(WindowPlace(Corner.BOTTOM_LEFT, tucked = true), small, w, h)
        assertEquals(TAB, xl + small, 0f)
    }

    @Test fun `en grandissant, son coin ne bouge pas`() {
        for (corner in Corner.entries) {
            val place = WindowPlace(corner)
            val (xs, ys) = AvatarWindowLayout.offset(place, SMALL_WIDTH, w, h)
            val (xl, yl) = AvatarWindowLayout.offset(place.copy(large = true), LARGE_WIDTH, w, h)
            val pinnedX = if (corner.right) (xs + SMALL_WIDTH) to (xl + LARGE_WIDTH) else xs to xl
            val pinnedY = if (corner.top) ys to yl else (ys + AvatarWindowLayout.height(SMALL_WIDTH)) to (yl + AvatarWindowLayout.height(LARGE_WIDTH))
            assertEquals(pinnedX.first, pinnedX.second, 0.01f)
            assertEquals(pinnedY.first, pinnedY.second, 0.01f)
        }
    }

    @Test fun `lâchée, elle va au coin le plus proche et garde sa taille`() {
        val start = WindowPlace(Corner.TOP_RIGHT, large = true)
        val bottomLeft = AvatarWindowLayout.settle(start, 60f, 300f, LARGE_WIDTH, 0f, 0f, w, h)
        assertEquals(WindowPlace(Corner.BOTTOM_LEFT, large = true), bottomLeft)
        val topRight = AvatarWindowLayout.settle(start, 180f, 20f, LARGE_WIDTH, 0f, 0f, w, h)
        assertEquals(start, topRight)
    }

    @Test fun `poussée contre un bord, elle s'y range et redevient petite`() {
        val start = WindowPlace(Corner.TOP_LEFT, large = true)
        // son centre à 20 dp du bord droit
        val placed = AvatarWindowLayout.settle(start, w - 20f - LARGE_WIDTH / 2, 400f, LARGE_WIDTH, 0f, 0f, w, h)
        assertEquals(WindowPlace(Corner.BOTTOM_RIGHT, large = false, tucked = true), placed)
    }

    @Test fun `lancée vers un bord, son élan compte, lancée doucement, elle va au coin`() {
        val start = WindowPlace(Corner.TOP_LEFT)
        val x = 250f
        assertFalse(AvatarWindowLayout.settle(start, x, 10f, SMALL_WIDTH, 0f, 0f, w, h).tucked)
        assertTrue(AvatarWindowLayout.settle(start, x, 10f, SMALL_WIDTH, 1_500f, 0f, w, h).tucked)
    }

    @Test fun `sous le doigt, elle reste dans la hauteur de la zone et ne quitte jamais tout à fait sa largeur`() {
        val small = SMALL_WIDTH
        assertEquals(TAB - small to 0f, AvatarWindowLayout.drag(-500f, -80f, small, w, h))
        assertEquals(w - TAB to h - AvatarWindowLayout.height(small), AvatarWindowLayout.drag(900f, 900f, small, w, h))
    }

    @Test fun `un toucher l'agrandit ou la rapetisse, rangée, il la ramène`() {
        assertEquals(WindowPlace(large = true), AvatarWindowLayout.tap(WindowPlace()))
        assertEquals(WindowPlace(large = false), AvatarWindowLayout.tap(WindowPlace(large = true)))
        assertEquals(WindowPlace(Corner.BOTTOM_LEFT), AvatarWindowLayout.tap(WindowPlace(Corner.BOTTOM_LEFT, tucked = true)))
    }
}
