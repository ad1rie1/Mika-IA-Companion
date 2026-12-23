package fr.qwartz.mika.car

import androidx.car.app.navigation.model.Maneuver
import fr.qwartz.mika.R
import fr.qwartz.mika.data.guide.Drives
import fr.qwartz.mika.data.guide.Follower
import fr.qwartz.mika.data.guide.GuideState
import fr.qwartz.mika.data.guide.Trouble
import fr.qwartz.mika.data.moi.carte.Step
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Les manœuvres telles que l'hôte les prend (ADR 0383), et ce qui fait redessiner l'écran. */
class CarManeuversTest {
    /** Celles de `backend/docs/protocole-moi/carte/guider.md`. */
    private val kinds = (
        "start arrive arrive_right arrive_left straight slight_right right sharp_right uturn_right uturn_left sharp_left left slight_left " +
            "ramp ramp_right ramp_left exit_right exit_left keep_straight keep_right keep_left merge merge_right merge_left roundabout roundabout_exit ferry ferry_exit"
        ).split(" ")

    @Test fun `chaque sorte du serveur a son dessin, et la gauche n'est pas la droite`() {
        val straight = setOf("start", "straight", "ramp", "keep_straight", "ferry_exit")
        for (kind in kinds) {
            val made = CarManeuver.of(Step(kind = kind))
            assertEquals(kind, kind in straight, made.icon == R.drawable.ic_v_tout_droit)
        }
        for (side in listOf("slight_", "", "sharp_", "uturn_", "exit_", "ramp_", "keep_")) {
            val left = CarManeuver.of(Step(kind = "${side}left"))
            val right = CarManeuver.of(Step(kind = "${side}right"))
            assertNotEquals(side, left.icon, right.icon)
            assertNotEquals(side, left.type, right.type)
        }
        assertEquals(Maneuver.TYPE_STRAIGHT, CarManeuver.of(Step(kind = "une_sorte_de_demain")).type)
    }

    @Test fun `un rond-point ne dit sa sortie que si on la sait`() {
        assertEquals(CarManeuver(R.drawable.ic_v_rondpoint, Maneuver.TYPE_ROUNDABOUT_ENTER_AND_EXIT_CCW, 3), CarManeuver.of(Step(kind = "roundabout", roundaboutExit = 3)))
        assertEquals(CarManeuver(R.drawable.ic_v_rondpoint, Maneuver.TYPE_ROUNDABOUT_ENTER_CCW), CarManeuver.of(Step(kind = "roundabout")))
    }

    @Test fun `ce que l'écran dit ne change que si cela se lit`() {
        val route = Drives.route(Drives.lake, 1)
        val follower = Follower(route)
        val states = Drives.along(route.track, 50.0, 0.0, 600.0).map { GuideState.Guiding(route, follower.advance(it), it.speedMps) }.toList()
        val noon = 43_200_000L
        fun sign(of: GuideState.Guiding, nowMs: Long = noon) = DriveSign.of(of, nowMs)
        val signs = states.map { sign(it) }
        assertTrue("trop de renvois : ${signs.distinct().size} pour ${states.size}", signs.distinct().size <= states.size)
        assertEquals(sign(states[3]), sign(states[3].copy(speedMps = 3.0)))
        assertNotEquals(sign(states[3]), sign(states[3].copy(muted = true)))
        assertNotEquals(sign(states[3]), sign(states[3].copy(trouble = Trouble.NO_NETWORK)))
        // arrêté dans un bouchon : l'heure d'arrivée recule avec l'horloge
        assertNotEquals(sign(states[3]), sign(states[3], noon + 60_000))
        val waiting = sign(GuideState.Guiding(route))
        assertEquals(false, waiting.located)
        assertEquals(null, waiting.maneuver)
    }
}
