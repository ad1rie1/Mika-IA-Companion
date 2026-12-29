package fr.qwartz.mika.data.guide

import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.carte.Itinerary
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SpeedLimits
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Le guidage de bout en bout (ADR 0383), sur un vrai trajet et un faux serveur : la voix, le recalcul, les étapes, l'arrivée. */
@OptIn(ExperimentalCoroutinesApi::class)
class GuideTest {
    private val menthon = Drives.route(Drives.lake, legs = 1)

    private class Server : GuideSource {
        val asked = ArrayList<RouteAsk>()
        val limitsAsked = ArrayList<Pair<Int, Int>>()
        var answer: suspend (RouteAsk) -> MoiApi.Result<Itinerary> = { MoiApi.Result.Failed(MoiError(0, "pas de réseau")) }
        var limits: MoiApi.Result<SpeedLimits>? = null

        override suspend fun route(ask: RouteAsk): MoiApi.Result<Itinerary> {
            asked.add(ask)
            return answer(ask)
        }

        override suspend fun limits(ask: RouteAsk, leg: Int, at: Int): MoiApi.Result<SpeedLimits> {
            limitsAsked.add(leg to at)
            return limits ?: MoiApi.Result.Failed(MoiError(503, "pas prêtes"))
        }
    }

    private class Car(scope: TestScope) {
        val server = Server()
        val fixes = MutableSharedFlow<DriveFix>(extraBufferCapacity = 1)
        val said = ArrayList<String>()
        val reached = ArrayList<GuideStop>()
        private val time = scope
        val online = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
        val statuses = mutableListOf<String>()
        val share = JourneyShare(scope.backgroundScope, { scope.testScheduler.currentTime }) {
            JourneyShare.Sender { statuses.add(it) }
        }
        val guide = Guide(server, { fixes }, scope.backgroundScope, { scope.testScheduler.currentTime },
            { reached.add(it) }, online, share)

        init {
            scope.backgroundScope.launch { guide.spoken.collect { said.add(it) } }
            scope.runCurrent()
        }

        val now: GuideState.Guiding get() = guide.state.value as GuideState.Guiding

        /** Une mesure, une seconde plus tard. */
        fun at(fix: DriveFix) {
            time.advanceTimeBy(1_000)
            fixes.tryEmit(fix.copy(elapsedMs = time.testScheduler.currentTime))
            time.runCurrent()
        }

        fun drive(route: GuideRoute, fromM: Double, toM: Double, kmh: Double = 50.0) =
            Drives.along(route.track, kmh, fromM, toM, noiseM = 0.0).forEach { at(it) }
    }

    /** Tout droit dans les champs, à partir d'un point du trajet. */
    private fun astray(route: GuideRoute, fromM: Double, seconds: Int): List<DriveFix> {
        val from = route.track.pointAt(fromM)
        val way = (route.track.bearingAt(fromM) + 90) % 360
        return (1..seconds).map { s ->
            Drives.fix(Drives.aside(from, 14.0 * s * Math.cos(Math.toRadians(way)), 14.0 * s * Math.sin(Math.toRadians(way))), 14.0, way)
        }
    }

    @Test fun `on part, la voix dit la première consigne, la limitation vient d'une seule demande`() = runTest {
        val car = Car(this)
        car.server.limits = MoiApi.Result.Ok(SpeedLimits(0, 0, 100_000, listOf(listOf(0, 30), listOf(40, 50))))
        car.guide.start(menthon)
        runCurrent()
        assertNull(car.now.progress) // pas encore de position
        assertEquals(listOf(menthon.maneuvers.first().step.say), car.said)
        car.drive(menthon, 0.0, 60.0, 30.0)
        assertEquals(30, car.now.limitKmh)
        assertEquals("Arrêt 1", car.now.destination.name)
        assertEquals(listOf(0 to 0), car.server.limitsAsked.distinct())
        assertTrue(car.server.asked.isEmpty())
    }

    @Test fun `des limitations refusées ne se redemandent pas à chaque mesure`() = runTest {
        for ((code, asked) in listOf(400 to 1, 503 to 3)) { // refusées ; pas prêtes : trente secondes après, puis une minute
            val car = Car(this)
            car.server.limits = MoiApi.Result.Failed(MoiError(code, "non"))
            car.guide.start(menthon)
            car.drive(menthon, 0.0, 1_500.0)
            assertEquals(asked, car.server.limitsAsked.size)
            assertNull(car.now.limitKmh)
            car.guide.stop()
        }
    }

    @Test fun `un virage manqué, un autre trajet part d'où l'on est et dans le sens où l'on roule`() = runTest {
        val car = Car(this)
        val answer = CompletableDeferred<MoiApi.Result<Itinerary>>()
        car.server.answer = { answer.await() }
        car.guide.start(menthon)
        car.drive(menthon, 0.0, 3_000.0)
        val away = astray(menthon, 3_000.0, 12)
        away.forEach { car.at(it) }
        assertEquals(Trouble.RECALCULATING, car.now.trouble)
        assertTrue(car.now.route === menthon) // l'ancien reste, en gris
        assertNull(car.now.limitKmh)
        val ask = car.server.asked.single() // une seule demande, même si l'on roule encore
        assertEquals(menthon.stops.single().at, ask.points.last())
        assertTrue(Track.span(ask.points.first(), menthon.track.pointAt(3_000.0)) in 30.0..150.0)
        assertEquals(away.first().bearing!!.toInt(), ask.heading!!, 1)
        answer.complete(MoiApi.Result.Ok(Drives.lake.copy(legs = Drives.lake.legs.take(1))))
        runCurrent()
        assertNull(car.now.trouble)
        assertEquals(ask, car.now.route.ask)
    }

    @Test fun `sans réseau, l'ancien trajet reste, on redemande de moins en moins souvent, et y revenir suffit`() = runTest {
        val car = Car(this)
        car.guide.start(menthon)
        car.drive(menthon, 0.0, 3_000.0)
        astray(menthon, 3_000.0, 40).forEach { car.at(it) }
        assertEquals(Trouble.NO_NETWORK, car.now.trouble)
        assertEquals(3, car.server.asked.size) // tout de suite, dix secondes après, puis vingt
        car.said.clear()
        car.drive(menthon, 3_050.0, 3_200.0)
        assertNull(car.now.trouble)
        val asked = car.server.asked.size
        car.drive(menthon, 3_200.0, 3_900.0)
        assertEquals(asked, car.server.asked.size)
        // quitté de nouveau : on le dit et on redemande aussitôt, sans finir l'attente d'avant
        astray(menthon, 3_900.0, 8).forEach { car.at(it) }
        assertEquals(Trouble.NO_NETWORK, car.now.trouble)
        assertEquals(asked + 1, car.server.asked.size)
    }

    @Test fun `le réseau revient, le trajet se redemande à la mesure suivante`() = runTest {
        val car = Car(this)
        car.guide.start(menthon)
        car.drive(menthon, 0.0, 3_000.0)
        val away = astray(menthon, 3_000.0, 60)
        away.take(32).forEach { car.at(it) }
        val asked = car.server.asked.size
        car.online.tryEmit(Unit)
        runCurrent()
        car.at(away[32])
        assertEquals(asked + 1, car.server.asked.size)
        assertEquals(Trouble.NO_NETWORK, car.now.trouble)
    }

    @Test fun `un serveur occupé n'est pas une route qui manque`() = runTest {
        for ((code, trouble) in listOf(503 to Trouble.BUSY, 429 to Trouble.BUSY, 0 to Trouble.NO_NETWORK, 404 to Trouble.NO_ROUTE)) {
            val car = Car(this)
            car.server.answer = { MoiApi.Result.Failed(MoiError(code, "non")) }
            car.guide.start(menthon)
            car.drive(menthon, 0.0, 1_000.0)
            astray(menthon, 1_000.0, 8).forEach { car.at(it) }
            assertEquals("$code", trouble, car.now.trouble)
            car.guide.stop()
        }
    }

    @Test fun `sur une route que la carte ne connaît pas, les trajets se redemandent de moins en moins souvent`() = runTest {
        val car = Car(this)
        car.server.answer = { MoiApi.Result.Ok(Drives.long) } // il part toujours de loin
        car.guide.start(menthon)
        car.drive(menthon, 0.0, 3_000.0)
        astray(menthon, 3_000.0, 300).forEach { car.at(it) }
        assertTrue("${car.server.asked.size} demandes en cinq minutes", car.server.asked.size in 6..8)
        assertEquals(Trouble.NO_ROUTE, car.now.trouble)
    }

    @Test fun `garé pendant que le trajet se recalcule, on est arrivé quand il vient`() = runTest {
        val car = Car(this)
        val answer = CompletableDeferred<MoiApi.Result<Itinerary>>()
        car.server.answer = { answer.await() }
        car.guide.start(menthon)
        car.drive(menthon, 0.0, 3_000.0)
        astray(menthon, 3_000.0, 8).forEach { car.at(it) }
        assertEquals(Trouble.RECALCULATING, car.now.trouble)
        car.at(DriveFix(LatLon(45.9, 6.12), 6.0, 0.0, null))
        answer.complete(MoiApi.Result.Ok(Drives.drawn(listOf(0.0 to 0.0, 15.0 to 0.0)).itinerary))
        runCurrent()
        assertEquals("Arrêt 1", (car.guide.state.value as GuideState.Arrived).stop.name)
        assertEquals(listOf("Arrêt 1"), car.reached.map { it.name })
        assertEquals(0, car.fixes.subscriptionCount.value)
    }

    @Test fun `garé un peu avant une étape puis reparti ailleurs, l'étape faite n'est plus demandée`() = runTest {
        val car = Car(this)
        val two = Drives.route(Drives.lake, legs = 2)
        car.guide.start(two)
        car.drive(two, 0.0, two.legEnds[0] - 40, 30.0)
        val pump = two.track.pointAt(two.legEnds[0] - 40)
        Drives.still(pump, 120, 0).forEach { car.at(it) }
        assertEquals(listOf("Arrêt 1"), car.reached.map { it.name })
        assertEquals(1, car.said.count { it == "Vous arrivez à votre étape : Arrêt 1." })
        (1..30).forEach { s -> car.at(Drives.fix(Drives.aside(pump, 0.0, -13.0 * s), 13.0, 270.0)) }
        assertEquals(listOf(two.stops[1].at), car.server.asked.first().points.drop(1))
    }

    @Test fun `sans accord et en simulation aucun état ne part, même avec une arrivée`() = runTest {
        val car = Car(this)
        car.guide.start(menthon)
        car.drive(menthon, 0.0, menthon.lengthM)
        assertTrue(car.guide.state.value is GuideState.Arrived)
        car.share.set(true)
        car.guide.start(menthon, simulated = true)
        advanceTimeBy(30_000)
        assertTrue(car.statuses.isEmpty())
        // Une vraie navigation après l'essai lit bien le téléphone, jamais le flux de simulation.
        car.guide.start(menthon)
        runCurrent()
        assertEquals(1, car.fixes.subscriptionCount.value)
        car.drive(menthon, 0.0, 100.0)
        car.guide.stop()
        runCurrent()
        assertEquals(listOf("guiding", "off"), car.statuses)
    }

    @Test fun `un accord ne couvre qu'un trajet, seule la dernière étape signale une arrivée`() = runTest {
        val car = Car(this)
        val two = Drives.route(Drives.lake, legs = 2)
        car.share.set(true)
        car.guide.start(two)
        car.drive(two, 0.0, two.legEnds[0] + 200)
        assertTrue(car.statuses.isNotEmpty() && car.statuses.all { it == "guiding" })
        assertTrue(car.statuses.size <= testScheduler.currentTime / 60_000L + 1)
        car.drive(two, two.legEnds[0] + 200, two.lengthM)
        assertEquals("arrived", car.statuses.last())
        assertEquals(JourneyShare.State.ARRIVED, car.share.state.value)
        val before = car.statuses.toList()
        car.guide.dismiss()
        car.guide.start(menthon)
        car.drive(menthon, 0.0, menthon.lengthM)
        assertEquals(before, car.statuses)
        car.share.set(false)
        runCurrent()
        assertEquals("off", car.statuses.last())
    }

    @Test fun `mesure périmée ou trop incertaine, retrait en route`() = runTest {
        val car = Car(this)
        car.share.set(true)
        car.guide.start(menthon)
        advanceTimeBy(60_000)
        val old = DriveFix(menthon.track.pointAt(0.0))
        car.share.progress(old)
        car.share.progress(old.copy(elapsedMs = testScheduler.currentTime, accuracyM = 500.0))
        assertTrue(car.statuses.isEmpty())
        car.drive(menthon, 0.0, 100.0)
        car.share.set(false)
        car.drive(menthon, 100.0, menthon.lengthM)
        assertEquals(listOf("guiding", "off"), car.statuses)
    }

    @Test fun `le retrait annule aussi le nouvel essai après une arrivée hors réseau`() = runTest {
        val statuses = mutableListOf<String>()
        val sharing = JourneyShare(backgroundScope, { testScheduler.currentTime }) {
            JourneyShare.Sender { statuses.add(it); false }
        }
        sharing.set(true)
        runCurrent()
        sharing.finish(DriveFix(menthon.track.pointAt(menthon.lengthM)))
        runCurrent()
        assertEquals(listOf("arrived"), statuses)
        sharing.withdraw()
        advanceTimeBy(10_000)
        assertEquals(listOf("arrived", "off"), statuses)
        assertEquals(JourneyShare.State.OFF, sharing.state.value)
    }

    @Test fun `une arrivée incertaine coupe le partage sans signaler de destination atteinte`() = runTest {
        val car = Car(this)
        car.share.set(true)
        runCurrent()
        val fix = DriveFix(menthon.track.pointAt(0.0))
        car.share.progress(fix)
        runCurrent()
        advanceTimeBy(40_000)
        car.share.finish(fix)
        assertEquals(JourneyShare.State.OFF, car.share.state.value)
        runCurrent()
        assertEquals(listOf("guiding", "off"), car.statuses)
    }

    @Test fun `une étape se dit et se retient, l'arrivée finit le guidage`() = runTest {
        val car = Car(this)
        val two = Drives.route(Drives.lake, legs = 2)
        car.guide.start(two)
        car.drive(two, 0.0, two.legEnds[0] + 200)
        assertTrue("${car.said}", "Vous arrivez à votre étape : Arrêt 1." in car.said)
        assertEquals(listOf("Arrêt 1"), car.reached.map { it.name })
        assertEquals(1, car.now.progress!!.leg)
        car.drive(two, two.legEnds[0] + 200, two.lengthM)
        val end = car.guide.state.value as GuideState.Arrived
        assertEquals("Arrêt 2", end.stop.name)
        assertEquals(listOf("Arrêt 1", "Arrêt 2"), car.reached.map { it.name })
        assertEquals(1, car.said.count { it == two.maneuvers.last().step.say })
        assertEquals(0, car.fixes.subscriptionCount.value) // le GPS n'est plus lu
        car.guide.dismiss()
        runCurrent()
        assertEquals(GuideState.Idle, car.guide.state.value)
    }

    @Test fun `garé un peu avant l'adresse, la voix dit quand même qu'on est arrivé`() = runTest {
        val car = Car(this)
        car.guide.start(menthon)
        car.drive(menthon, 0.0, menthon.lengthM - 45, 30.0)
        car.said.clear()
        repeat(12) { if (car.guide.state.value is GuideState.Guiding) car.at(Drives.fix(menthon.track.pointAt(menthon.lengthM - 45), 0.0, 0.0)) }
        assertEquals(listOf(menthon.maneuvers.last().step.say), car.said)
        assertEquals(Side.RIGHT, (car.guide.state.value as GuideState.Arrived).side)
    }

    @Test fun `une station sur la route passe avant la suite, un refus laisse le trajet`() = runTest {
        val car = Car(this)
        val two = Drives.route(Drives.lake, legs = 2)
        car.guide.start(two)
        car.drive(two, 0.0, 1_000.0)
        val fuel = GuideStop("Station", 45.88, 6.15)
        car.server.answer = { MoiApi.Result.Failed(MoiError(503, "Le serveur d'itinéraires ne répond pas.")) }
        assertEquals("Le serveur d'itinéraires ne répond pas.", car.guide.addStop(fuel, 4_000.0))
        assertTrue(car.now.route === two)
        car.server.answer = { ask -> MoiApi.Result.Ok(Drives.lake.copy(legs = List(ask.points.size - 1) { Drives.lake.legs[it % 4] })) }
        assertNull(car.guide.addStop(fuel, 4_000.0))
        runCurrent()
        assertEquals(listOf("Station", "Arrêt 1", "Arrêt 2"), car.now.route.stops.map { it.name })
        assertEquals(4, car.server.asked.last().points.size)
        // au-delà de la première étape : après elle
        assertNull(car.guide.addStop(GuideStop("Aire", 45.83, 6.2), car.now.route.legEnds[0] + 10))
        assertEquals(listOf("Station", "Aire", "Arrêt 1", "Arrêt 2"), car.now.route.stops.map { it.name })
        assertEquals(LatLon(45.83, 6.2), car.server.asked.last().points[2])
        // la liste s'était lue sur un autre trajet : sa distance ne vaut plus rien, l'étape passe d'abord
        assertNull(car.guide.addStop(GuideStop("Borne", 45.87, 6.16), 9_000_000.0, seen = two))
        assertEquals(LatLon(45.87, 6.16), car.server.asked.last().points[1])
    }

    @Test fun `une étape demandée ne remplace pas un guidage lancé entre-temps`() = runTest {
        val car = Car(this)
        val answer = CompletableDeferred<MoiApi.Result<Itinerary>>()
        car.server.answer = { answer.await() }
        car.guide.start(menthon)
        car.drive(menthon, 0.0, 1_000.0)
        var said: String? = null
        backgroundScope.launch { said = car.guide.addStop(GuideStop("Station", 45.88, 6.15), 4_000.0) }
        runCurrent()
        val other = Drives.route(Drives.lake, legs = 3)
        car.guide.start(other)
        runCurrent()
        answer.complete(MoiApi.Result.Ok(Drives.lake.copy(legs = Drives.lake.legs.take(2))))
        runCurrent()
        assertTrue(car.now.route === other)
        assertNotNull(said)
    }

    @Test fun `le câble débranché puis rebranché, le guidage reprend où il en était, mais pas une heure plus tard`() = runTest {
        val car = Car(this)
        car.guide.start(menthon)
        car.drive(menthon, 0.0, 4_000.0)
        car.guide.interrupt()
        runCurrent()
        assertEquals(GuideState.Idle, car.guide.state.value)
        advanceTimeBy(60_000)
        car.guide.resume()
        runCurrent()
        car.said.clear()
        car.drive(menthon, 4_020.0, 4_200.0)
        assertEquals(4_200.0, car.now.progress!!.alongM, 20.0)
        assertTrue(car.server.asked.isEmpty())
        car.guide.interrupt()
        runCurrent()
        advanceTimeBy(11 * 60_000)
        car.guide.resume()
        runCurrent()
        assertEquals(GuideState.Idle, car.guide.state.value)
        // arrêté exprès : rien à reprendre
        car.guide.start(menthon)
        car.guide.stop()
        car.guide.interrupt()
        car.guide.resume()
        runCurrent()
        assertEquals(GuideState.Idle, car.guide.state.value)
    }

    @Test fun `la voix coupée se tait, et revient au trajet d'après`() = runTest {
        val car = Car(this)
        car.guide.start(menthon)
        runCurrent()
        car.guide.mute(true)
        car.said.clear()
        car.drive(menthon, 0.0, 2_000.0)
        assertTrue(car.said.isEmpty() && car.now.muted)
        car.guide.start(menthon)
        runCurrent()
        assertFalse(car.now.muted)
        assertEquals(1, car.said.size)
    }

    @Test fun `un trajet joué sans rouler va jusqu'au bout sans se perdre`() = runTest {
        val car = Car(this)
        val route = Drives.route(Drives.lake, legs = 2)
        car.guide.start(route, simulated = true)
        runCurrent()
        assertTrue(car.now.simulated)
        var lost = 0
        while (car.guide.state.value is GuideState.Guiding && testScheduler.currentTime < 3 * 3_600_000) {
            advanceTimeBy(1_000)
            runCurrent()
            if ((car.guide.state.value as? GuideState.Guiding)?.trouble != null) lost++
        }
        assertNotNull(car.guide.state.value as? GuideState.Arrived)
        assertEquals(0, lost)
        val planned = (Drives.lake.legs[0].durationS + Drives.lake.legs[1].durationS)
        assertEquals(planned, testScheduler.currentTime / 1000.0, planned * 0.35)
        advanceUntilIdle()
    }

    private fun assertEquals(expected: Int, actual: Int, delta: Int) = assertTrue("$actual, attendu $expected", Math.abs(expected - actual) <= delta)
}
