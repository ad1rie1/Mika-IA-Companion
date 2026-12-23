package fr.qwartz.mika.data.guide

import fr.qwartz.mika.data.moi.carte.Step
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SpeedLimits
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

/** Suivre un vrai trajet, mesure après mesure (ADR 0383) : sa place, sa prochaine manœuvre, ce qui reste, l'arrivée, la sortie manquée. */
class FollowerTest {
    private val lake = Drives.route(Drives.lake)
    private val menthon = Drives.route(Drives.lake, legs = 1)

    @Test fun `le tracé et ses manœuvres sont ceux du serveur`() {
        assertEquals(4, lake.legEnds.size)
        assertEquals(Drives.lake.distanceM, lake.lengthM, Drives.lake.distanceM * 0.005) // à une poignée de mètres par kilomètre
        assertEquals(Drives.lake.durationS, lake.remainingS(0.0), 1.0)
        assertEquals(0.0, lake.remainingS(lake.lengthM), 1.0)
        assertTrue(lake.maneuvers.zipWithNext().all { (a, b) -> a.alongM <= b.alongM })
        // la longueur de chaque consigne va jusqu'à la suivante
        for ((a, b) in lake.maneuvers.zipWithNext()) assertEquals(a.step.distanceM, b.alongM - a.alongM, 30.0)
    }

    @Test fun `toute la route, malgré le bruit du GPS, sans jamais la croire quittée`() {
        for ((route, kmh) in listOf(lake to 45.0, Drives.route(Drives.long) to 125.0)) {
            val follower = Follower(route)
            var last = 0.0
            var seen = 0
            val reached = ArrayList<Int>()
            Drives.along(route.track, kmh).forEachIndexed { i, fix ->
                val p = follower.advance(fix)
                assertFalse("quitté à ${p.alongM}", p.off)
                assertTrue("recule de ${last - p.alongM} m à ${p.alongM}", p.alongM >= last - 1)
                assertEquals("à la seconde $i", i * kmh / 3.6, p.alongM, 45.0)
                p.next?.let { n ->
                    assertTrue("une manœuvre déjà faite revient ($n après $seen)", n >= seen)
                    seen = n
                }
                p.reached?.let { reached.add(it) }
                last = p.alongM
            }
            assertEquals(route.stops.indices.toList(), reached) // chaque arrêt, une fois, dans l'ordre
        }
    }

    @Test fun `dans un rond-point, il reste la manœuvre jusqu'à sa sortie`() {
        val i = menthon.maneuvers.indexOfFirst { it.kind == Follower.ROUNDABOUT }
        val into = menthon.maneuvers[i]
        val out = menthon.maneuvers[i + 1]
        val follower = Follower(menthon)
        val steps = Drives.along(menthon.track, 25.0, toM = out.alongM + 40, noiseM = 0.0).map { follower.advance(it) }.toList()
        val inside = steps.filter { it.alongM > into.alongM + 10 && it.alongM < out.alongM }
        assertTrue(inside.isNotEmpty() && inside.all { it.next == i && it.nextM <= out.alongM - into.alongM })
        assertEquals(3, into.step.roundaboutExit)
        assertTrue(steps.last().next!! > i + 1) // sorti : la suivante, sans « quittez le rond-point »
    }

    @Test fun `le panneau dit la sortie d'un rond-point et où elle mène, celle d'une autoroute et sa direction`() {
        val signs = (Drives.route(Drives.lake).maneuvers + Drives.route(Drives.long).maneuvers).map { it.step.kind to it.step.signs() }
        val rounds = signs.filter { it.first == Follower.ROUNDABOUT }.map { it.second }
        assertTrue(rounds.size > 3 && rounds.all { Regex("\\d+(re|e) sortie").matches(it.first) })
        assertTrue("$rounds", rounds.count { it.second.isBlank() } == 0)
        val exits = signs.filter { it.first.startsWith("exit") }.map { it.second }
        assertTrue("$exits", "Sortie A 26" to "Cambrai, Reims" in exits && "Sortie 13 · A 41" to "Annecy, Lausanne" in exits)
        assertTrue("$exits", "Sortie 16" to "Albertville, Seynod-centre" in exits && "Sortie A 4" to "" in exits)
        val ends = signs.filter { it.first.startsWith("arrive") }.map { it.second }
        assertTrue("$ends", ends.first().first == "Arrêt 1" && ends.all { it.second in setOf("", "Sur la droite", "Sur la gauche") })
        assertEquals("Route du Col de Bluffy" to "D 269", Step(kind = "right", roads = listOf("Route du Col de Bluffy", "D 269")).signs())
    }

    @Test fun `un virage manqué se voit en quelques secondes, un écart d'une mesure ne compte pas`() {
        val turn = menthon.maneuvers.first { it.kind == "right" && it.alongM > 8_000 }
        val follower = Follower(menthon)
        val before = Drives.along(menthon.track, 60.0, toM = turn.alongM, noiseM = 0.0).toList()
        before.forEachIndexed { i, fix ->
            val jumped = i > 10 && i % 25 == 0 // une mesure sautée à cent mètres
            val p = follower.advance(if (jumped) fix.copy(at = Drives.aside(fix.at, 100.0, 0.0)) else fix)
            assertFalse(p.off)
        }
        // tout droit au lieu de tourner
        val from = menthon.track.pointAt(turn.alongM)
        val heading = menthon.track.bearingAt(turn.alongM - 20)
        val north = Math.cos(Math.toRadians(heading)) * 16.7
        val east = Math.sin(Math.toRadians(heading)) * 16.7
        val seconds = (1..20).first { s -> follower.advance(Drives.fix(Drives.aside(from, north * s, east * s), 16.7, heading)).off }
        assertTrue("$seconds s", seconds in 4..9)
    }

    @Test fun `à contresens sur la bonne route, on a quitté le trajet`() {
        val follower = Follower(menthon)
        Drives.along(menthon.track, 50.0, toM = 6_000.0).forEach { follower.advance(it) }
        var off = false
        var at = 6_000.0
        while (at > 5_600 && !off) {
            off = follower.advance(Drives.fix(menthon.track.pointAt(at), 13.9, (menthon.track.bearingAt(at) + 180) % 360)).off
            at -= 13.9
        }
        assertTrue(off)
        assertTrue("$at", at > 5_850) // en une dizaine de secondes
    }

    @Test fun `au départ, une cour à côté de la route laisse le temps de la rejoindre`() {
        val follower = Follower(menthon)
        val start = menthon.track.pointAt(0.0)
        repeat(30) { s -> assertFalse(follower.advance(Drives.fix(Drives.aside(start, -70.0 + s * 2, 15.0), 2.0, 0.0)).off) }
        // parti pour de bon ailleurs : un autre trajet
        val away = (1..40).map { s -> follower.advance(Drives.fix(Drives.aside(start, 20.0 + s * 10, 60.0), 10.0, 0.0)).off }
        assertTrue(away.last())
    }

    @Test fun `un raccourci qui rejoint le trajet plus loin le reprend là`() {
        val follower = Follower(menthon)
        Drives.along(menthon.track, 50.0, toM = 3_000.0).forEach { follower.advance(it) }
        val p = Drives.along(menthon.track, 50.0, fromM = 5_000.0, toM = 5_100.0, noiseM = 0.0).map { follower.advance(it) }.last()
        assertEquals(5_100.0, p.alongM, 20.0)
        assertFalse(p.off)
    }

    @Test fun `garé un peu avant l'adresse, on est arrivé`() {
        val follower = Follower(menthon)
        val drive = Drives.along(menthon.track, 30.0, toM = menthon.lengthM - 45, noiseM = 0.0).toList()
        drive.forEach { assertNull(follower.advance(it).reached) }
        val still = Drives.still(menthon.track.pointAt(menthon.lengthM - 45), 30, drive.last().elapsedMs).map { follower.advance(it).reached }
        assertEquals(listOf(0), still.filterNotNull()) // une seule fois
        assertTrue("trop tôt : un feu rouge", still.indexOf(0) in 6..10)
    }

    @Test fun `arrêté avant une étape dont on repart par la même route, on reste à l'aller`() {
        for (leg in 0..2) for (left in listOf(65, 90, 120, 160, 190)) for (seed in 1..6) {
            val follower = Follower(lake)
            val at = lake.legEnds[leg] - left
            if (Track.span(lake.track.pointAt(at), lake.stops[leg].at) < 50) continue // si près, s'arrêter, c'est y être
            val drive = Drives.along(lake.track, 45.0, fromM = 0.0, toM = at, seed = seed).toList()
            drive.forEach { follower.advance(it) }
            for (fix in Drives.still(lake.track.pointAt(at), 40, drive.last().elapsedMs, seed = seed)) {
                val p = follower.advance(fix)
                assertEquals("tronçon ${leg + 1}, à $left m", leg, p.leg)
                assertEquals(at, p.alongM, 45.0)
                assertFalse(p.off)
                assertNull(p.reached)
            }
            val on = Drives.along(lake.track, 40.0, fromM = at, toM = lake.legEnds[leg] + 150, seed = seed).map { follower.advance(it) }.toList()
            assertEquals("tronçon ${leg + 1}, à $left m", listOf(leg), on.mapNotNull { it.reached })
            assertTrue(on.none { it.off })
        }
    }

    @Test fun `une bretelle en boucle ne se saute pas là où elle se croise`() {
        for (radius in listOf(30.0, 40.0, 50.0, 60.0)) for (kmh in listOf(35.0, 45.0, 60.0, 72.0)) for (seed in 1..12) {
            // vers le nord, puis trois quarts de tour à droite : on repasse au-dessus de sa propre route
            val loop = (0..27).map { i -> Math.toRadians(i * 10.0).let { a -> 300 + radius * Math.sin(a) to radius * (1 - Math.cos(a)) } }
            val route = Drives.drawn(listOf(0.0 to 0.0, 300.0 to 0.0) + loop.drop(1) + (loop.last().first to -600.0))
            val follower = Follower(route)
            Drives.along(route.track, kmh, seed = seed, noiseM = 7.0).forEachIndexed { i, fix ->
                val p = follower.advance(fix)
                assertEquals("rayon $radius, $kmh km/h, essai $seed, seconde $i", minOf(i * kmh / 3.6, route.lengthM), p.alongM, 45.0)
                assertFalse(p.off)
            }
        }
    }

    @Test fun `une étape faite, garé un peu avant, ne revient pas à faire`() {
        // l'étape au bout d'un aller-retour, puis une étape qu'on traverse
        val through = Drives.drawn(listOf(0.0 to 0.0, 1_000.0 to 0.0), listOf(1_000.0 to 0.0, 3_000.0 to 0.0))
        for (route in listOf(lake, through)) for (left in listOf(25, 30, 40, 48)) {
            val follower = Follower(route)
            val at = route.legEnds[0] - left
            val drive = Drives.along(route.track, 30.0, toM = at, noiseM = 1.0).toList()
            drive.forEach { assertNull(follower.advance(it).reached) }
            // une heure à table
            val parked = Drives.still(route.track.pointAt(at), 3_600, drive.last().elapsedMs).map { follower.advance(it) }
            assertEquals(listOf(0), parked.mapNotNull { it.reached })
            assertTrue("à $left m", parked.dropWhile { it.reached == null }.all { it.leg == 1 && !it.off && it.alongM < route.legEnds[0] + 80 })
            // reparti ailleurs : ce qui manque commence au second arrêt
            val from = route.track.pointAt(at)
            val gone = (1..30).map { s -> follower.advance(Drives.fix(Drives.aside(from, 0.0, -13.0 * s), 13.0, 270.0)) }
            assertTrue("à $left m", gone.any { it.off } && gone.all { it.leg == 1 })
        }
    }

    @Test fun `au feu, de l'autre côté de l'avenue, on n'est pas arrivé`() {
        // 400 m vers le nord, demi-tour, et 200 m en face : à 200 m du départ, l'adresse est à vingt mètres
        val route = Drives.drawn(listOf(0.0 to 0.0, 400.0 to 0.0, 400.0 to 20.0, 200.0 to 20.0))
        val follower = Follower(route)
        val drive = Drives.along(route.track, 40.0, toM = 200.0, noiseM = 2.0).toList()
        drive.forEach { follower.advance(it) }
        for (fix in Drives.still(route.track.pointAt(200.0), 90, drive.last().elapsedMs)) assertNull(follower.advance(fix).reached)
        val rest = Drives.along(route.track, 40.0, fromM = 200.0, noiseM = 2.0).map { follower.advance(it) }.toList()
        assertEquals(listOf(0), rest.mapNotNull { it.reached })
        assertTrue(rest.last().alongM > route.lengthM - 25)
    }

    @Test fun `une seule mesure lente ou sans vitesse près du bout n'est pas une arrivée`() {
        val follower = Follower(menthon)
        val drive = Drives.along(menthon.track, 40.0, toM = menthon.lengthM - 48, noiseM = 0.0).toList()
        drive.forEach { follower.advance(it) }
        val t = drive.last().elapsedMs
        assertNull(follower.advance(DriveFix(menthon.track.pointAt(menthon.lengthM - 45), 6.0, null, null, t + 1_000)).reached)
        assertNull(follower.advance(DriveFix(menthon.track.pointAt(menthon.lengthM - 35), 6.0, 1.0, null, t + 2_000)).reached)
    }

    @Test fun `une étape passée vite, ou entre deux mesures espacées, est une étape faite`() {
        for (kmh in listOf(50.0, 90.0, 110.0, 130.0)) for (shift in 0..11) for (every in listOf(1, 2, 3)) {
            val follower = Follower(lake)
            val from = lake.legEnds[1] - 1_000 + shift * 3
            val before = Drives.along(lake.track, 60.0, toM = from).toList()
            before.forEach { follower.advance(it) }
            val steps = Drives.along(lake.track, kmh, fromM = from, toM = lake.legEnds[1] + 500, seed = shift).filterIndexed { i, _ -> i % every == 0 }.map { follower.advance(it) }.toList()
            assertEquals("$kmh km/h, une mesure toutes les $every s", listOf(1), steps.mapNotNull { it.reached })
            assertTrue(steps.none { it.off })
        }
    }

    @Test fun `dans les lacets, un cap en retard de deux secondes ne perd personne`() {
        val follower = Follower(lake)
        val speed = 40 / 3.6
        Drives.along(lake.track, 40.0).forEachIndexed { i, fix ->
            val p = follower.advance(fix.copy(bearing = lake.track.bearingAt((i - 2).coerceAtLeast(0) * speed)))
            assertEquals("à la seconde $i", minOf(i * speed, lake.lengthM), p.alongM, 45.0)
            assertFalse("quitté à ${p.alongM}", p.off)
        }
    }

    @Test fun `une mesure trop vague ne change rien`() {
        val follower = Follower(menthon)
        val p = Drives.along(menthon.track, 50.0, toM = 2_000.0).map { follower.advance(it) }.last()
        repeat(10) {
            val vague = follower.advance(DriveFix(LatLon(45.0, 6.0), accuracyM = 900.0, speedMps = 14.0, bearing = 10.0))
            assertEquals(p.alongM, vague.alongM, 0.01)
            assertFalse(vague.off)
        }
    }

    @Test fun `la route où l'on roule porte le nom que le panneau lui donne`() {
        val follower = Follower(Drives.route(Drives.long))
        val names = Drives.along(Drives.route(Drives.long).track, 120.0, noiseM = 0.0).map { follower.advance(it).road }.distinct().toList()
        assertTrue("$names", "A 1" in names && "A 26" in names)
    }

    @Test fun `les limitations viennent portion après portion, et ce qu'on ne sait pas se tait`() {
        val book = LimitBook(lake)
        assertEquals(0 to 0, book.next)
        assertTrue(book.wants(0.0))
        assertNull(book.at(10.0))
        book.add(SpeedLimits(leg = 0, from = 0, until = 400, limits = listOf(listOf(0, 50), listOf(100, 0), listOf(200, 70))))
        assertEquals(50, book.at(lake.alongOf(0, 50)))
        assertNull(book.at(lake.alongOf(0, 150)))
        assertEquals(70, book.at(lake.alongOf(0, 399)))
        assertNull(book.at(lake.alongOf(0, 401))) // pas encore demandée
        assertEquals(0 to 400, book.next)
        book.add(SpeedLimits(leg = 1, from = 0, until = 10, limits = listOf(listOf(0, 30)))) // pas celle qu'on attend
        assertEquals(0 to 400, book.next)
        val last = fr.qwartz.mika.data.moi.carte.safeDecode(Drives.lake.legs[0].shape).lastIndex
        book.add(SpeedLimits(leg = 0, from = 400, until = last))
        assertEquals(1 to 0, book.next) // le tronçon suivant
        assertNull(book.at(lake.alongOf(0, 500)))
        assertNotNull(book.next)
        assertTrue(abs(lake.alongOf(1, 0) - lake.legEnds[0]) < 0.01)
    }
}
