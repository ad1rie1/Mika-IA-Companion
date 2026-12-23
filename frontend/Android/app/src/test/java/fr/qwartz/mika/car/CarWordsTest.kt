package fr.qwartz.mika.car

import fr.qwartz.mika.data.guide.Drives
import fr.qwartz.mika.data.moi.carte.Fact
import fr.qwartz.mika.data.moi.carte.Itinerary
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.Leg
import fr.qwartz.mika.data.moi.carte.OsmPart
import fr.qwartz.mika.data.moi.carte.Place
import fr.qwartz.mika.data.moi.carte.PlaceFiche
import fr.qwartz.mika.data.moi.carte.ReviewsPart
import fr.qwartz.mika.data.moi.carte.Step
import fr.qwartz.mika.data.moi.carte.Trip
import fr.qwartz.mika.data.moi.carte.TripDay
import fr.qwartz.mika.data.moi.carte.TripLeg
import fr.qwartz.mika.data.moi.carte.TripStop
import fr.qwartz.mika.data.moi.carte.TripSummary
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

/** Les mots de la voiture (ADR 0383) : ceux de la maquette validée, et rien là où le serveur ne sait rien. */
class CarWordsTest {
    private val zone = ZoneId.of("Europe/Paris")
    private fun at(text: String) = LocalDateTime.parse(text).atZone(zone).toInstant().toEpochMilli()
    private val noon = at("2026-12-23T12:12:00")

    private fun said(bits: List<Bit>) = bits.joinToString("") { it.text }.plain()
    /** Les espaces insécables se lisent comme des espaces. */
    private fun String.plain() = replace(' ', ' ').replace(' ', ' ')

    private fun stop(id: String, lat: Double = 45.9, lon: Double = 6.1, by: String = "toi") = TripStop(id, "Arrêt $id", "Château", lat, lon, by = by)
    private val trip = Trip(
        "640", "Les Alpes en cinq jours", start = "2026-12-21",
        days = listOf(
            TripDay(1, "2026-12-21", listOf(stop("1"), stop("2"))),
            TripDay(2, "2026-12-22"),
            TripDay(3, "2026-12-23", listOf(stop("3", 45.86, 6.2, "mika"), stop("4", 45.84, 6.21), TripStop("5", "Sans coordonnées"), stop("6", 45.81, 6.25))),
        ),
    )

    @Test fun `sous un lieu, sa distance, sa note et s'il est ouvert`() {
        val p = Place(name = "La Table du Pâquier", kindFr = "Restaurant", distanceM = 232.0, rating = 4.6, openState = "open", openText = "Ouvert · ferme à 22:30")
        val bits = CarWords.placeLine(p)
        assertEquals("230 m · 4,6 ★ · Ouvert", said(bits))
        assertEquals(CarTone.OK, bits.last().tone)
        assertEquals("230 m · Restaurant", said(CarWords.placeLine(p.copy(rating = null, openState = "", openText = ""))))
        assertEquals("230 m · Restaurant", said(CarWords.placeLine(p.copy(rating = null, openState = "unknown"))))
    }

    @Test fun `une fiche dit ce que ses sources savent, en quatre lignes au plus`() {
        val p = Place(name = "La Table du Pâquier", kindFr = "Restaurant", town = "Annecy", cuisine = "Savoyarde", distanceM = 232.0, openState = "open", openText = "Ouvert · ferme à 22:30")
        val fiche = PlaceFiche(p, osm = OsmPart(address = "Avenue d'Albigny, Annecy", phone = "+33 4 50 00 00 00"), reviews = ReviewsPart(found = true, rating = 4.6, count = 312, price = "€€"))
        val hers = CarFact(CarGlyph.SPARKLE, "Trouvé par Mika", Bit("Ce matin", CarTone.HERS))
        val facts = CarWords.placeFacts(p, fiche, hers)
        assertEquals(
            listOf("4,6 sur 5 · €€" to "312 avis Google", "Horaires" to "Ouvert · ferme à 22:30", "Avenue d'Albigny, Annecy" to "Savoyarde · à 230 m", "Trouvé par Mika" to "Ce matin"),
            facts.map { it.title.plain() to it.text.text.plain() },
        )
        assertTrue(facts.size <= CarKit.PANE_ROWS)
        assertEquals("tel:+33450000000", CarWords.phoneOf(fiche))
    }

    @Test fun `ce que le serveur ne sait pas d'un lieu n'a pas de ligne`() {
        val facts = CarWords.placeFacts(Place(name = "Château", kindFr = "Château", town = "Menthon-Saint-Bernard", distanceM = 7_300.0), null, null)
        assertEquals(listOf("Château" to "Menthon-Saint-Bernard · à 7,3 km"), facts.map { it.title to it.text.text.plain() })
        assertEquals(listOf("Un point de la carte" to ""), CarWords.placeFacts(Place(name = "X"), PlaceFiche(), null).map { it.title to it.text.text })
        assertNull(CarWords.phoneOf(null))
        assertNull(CarWords.phoneOf(PlaceFiche(osm = OsmPart(website = "https://exemple.fr"))))
    }

    @Test fun `un lieu qui s'appelle comme sa sorte se dit avec sa commune`() {
        assertEquals("BP · Baralle", CarWords.placeName(Place(name = "BP", town = "Baralle")))
        assertEquals("Station-service · Baralle", CarWords.placeName(Place(kindFr = "Station-service", town = "Baralle")))
        assertEquals("Relais Total d'Urvillers", CarWords.placeName(Place(name = "Relais Total d'Urvillers", town = "Urvillers")))
        assertEquals("Sans nom", CarWords.placeName(Place()))
    }

    @Test fun `devant soi, la distance depuis la voiture et le vrai détour`() {
        assertEquals("Dans 19 km", CarWords.aheadLine(Place(alongM = 48_600.0, detourS = 20.0), 30_000.0).plain())
        assertEquals("Dans 19 km · 4 min de détour", CarWords.aheadLine(Place(alongM = 48_600.0, detourS = 240.0), 30_000.0).plain())
        assertEquals("Dans 19 km · détour pas vérifié", CarWords.aheadLine(Place(alongM = 48_600.0), 30_000.0).plain())
        assertEquals("Dans 0 m", CarWords.aheadLine(Place(alongM = 100.0, detourS = 0.0), 30_000.0).plain())
    }

    // ── Les voyages ─────────────────────────────────────────────────────

    @Test fun `le voyage d'aujourd'hui passe devant et dit son jour`() {
        val alps = TripSummary("1", "Alpes", start = "2026-12-21", days = 5, stops = 9, mika = true)
        val bruges = TripSummary("2", "Bruges", days = 2, stops = 7)
        assertEquals("Aujourd'hui, jour 3 · préparé avec Mika", CarWords.tripLine(alps, noon, zone))
        assertEquals("2 jours · 7 arrêts", CarWords.tripLine(bruges, noon, zone).plain())
        assertEquals(listOf(alps, bruges), CarWords.tripsInOrder(listOf(bruges, alps, TripSummary("3", "Vide", days = 1)), noon, zone))
        assertNull(CarWords.todayIn("2026-12-24", 5, noon, zone))
        assertNull(CarWords.todayIn("2026-12-18", 5, noon, zone))
        assertEquals(5, CarWords.todayIn("2026-12-19", 5, noon, zone))
        assertNull(CarWords.todayIn("", 5, noon, zone))
    }

    @Test fun `le prochain arrêt vient après le dernier où l'on est passé`() {
        val day = trip.days[2]
        assertEquals("3", CarWords.nextIn(day, emptySet())?.id)
        assertEquals("4", CarWords.nextIn(day, setOf("3"))?.id)
        assertEquals("6", CarWords.nextIn(day, setOf("4"))?.id) // le premier sauté ne revient pas
        assertNull(CarWords.nextIn(day, setOf("6")))
        assertEquals(3, CarWords.dayToShow(trip, emptySet(), noon, zone)?.n)
        assertEquals(3, CarWords.dayToShow(trip.copy(start = ""), setOf("1", "2"), noon, zone)?.n)
        assertEquals(1, CarWords.dayToShow(trip.copy(start = ""), setOf("1", "2", "6"), noon, zone)?.n)
        assertNull(CarWords.dayToShow(Trip(), emptySet(), noon, zone))
    }

    @Test fun `l'arrêt d'avant peut être la veille, celui d'après est du même jour`() {
        assertEquals("2", CarWords.before(trip, "3")?.id)
        assertNull(CarWords.before(trip, "1"))
        assertEquals("6", CarWords.after(trip, "4")?.id) // sans coordonnées, le 5 ne se rejoint pas
        assertNull(CarWords.after(trip, "2"))
        assertNull(CarWords.after(trip, "inconnu"))
    }

    @Test fun `un tronçon ne se dit que si l'on part de l'arrêt d'avant`() {
        val leg = TripLeg("3", "4", 6_500.0, 1_260.0)
        val from = trip.days[2].stops[0]
        val to = trip.days[2].stops[1]
        assertEquals("6,5 km · 21 min", CarWords.stopReach(to, from, leg, LatLon(45.8602, 6.2001)).plain())
        assertEquals("", CarWords.stopReach(to, from, leg, null)) // d'où partirait-il ?
        assertTrue(CarWords.stopReach(to, from, leg, LatLon(45.9, 6.1)).startsWith("à 1"))
        assertEquals("", CarWords.stopReach(to, from, null, null))
        assertEquals("puis 6,5 km · 21 min", CarWords.stopLine(to, next = false, passed = false, before = from, leg = leg, here = null).plain())
        assertEquals("Déjà passé", CarWords.stopLine(to, next = false, passed = true, before = from, leg = leg, here = null))
        assertEquals("Château", CarWords.stopLine(to, next = true, passed = false, before = null, leg = null, here = null))
    }

    // ── Partir ──────────────────────────────────────────────────────────

    @Test fun `avant de partir, la durée, l'arrivée hors trafic, la route et le péage`() {
        val part = Drives.lake.let { it.copy(legs = it.legs.take(1), distanceM = it.legs[0].distanceM, durationS = it.legs[0].durationS) }
        val (time, road) = CarWords.departure(part, noon, zone)
        assertTrue(time.title.plain(), Regex("""\d+ min · 1\d km""").matches(time.title.plain()))
        assertTrue(time.text.text, Regex("Arrivée 12:\\d\\d, hors trafic").matches(time.text.text))
        assertEquals("Par la D 909", road.title.substringBefore(" et").plain())
        assertEquals("Sans péage", road.text.text)
        assertEquals("Avec péage · en bac", CarWords.departure(part.copy(hasToll = true, hasFerry = true), noon, zone)[1].text.text)
        assertEquals("Sans péage", CarWords.departure(Itinerary(1_000.0, 60.0), noon, zone)[1].title)
    }

    @Test fun `les routes où l'on roule le plus, avec leur article`() {
        fun of(vararg steps: Pair<String, Double>) = Itinerary(steps.sumOf { it.second }, 60.0, listOf(Leg(steps = steps.map { (r, m) -> Step(roads = listOf(r), distanceM = m) })))
        assertEquals(listOf("A 26", "A 5"), CarWords.mainRoads(of("A 26" to 60_000.0, "A 5" to 50_000.0, "D 1" to 2_000.0)))
        assertEquals(listOf("A 26"), CarWords.mainRoads(of("A 26" to 60_000.0, "D 1" to 2_000.0)))
        assertEquals("Par l'A 26 et l'A 5", CarWords.byRoads(listOf("A 26", "A 5")))
        assertEquals("Par la D 909", CarWords.byRoads(listOf("D 909")))
        assertEquals("Par Route de Thônes", CarWords.byRoads(listOf("Route de Thônes")))
        assertEquals(emptyList<String>(), CarWords.mainRoads(Itinerary(legs = listOf(Leg(steps = listOf(Step()))))))
    }

    @Test fun `quand elle a cherché`() {
        assertEquals("ce matin", CarWords.since(at("2026-12-23T08:00:00"), noon, zone))
        assertEquals("cet après-midi", CarWords.since(at("2026-12-23T12:05:00"), noon, zone))
        assertEquals("hier", CarWords.since(at("2026-12-22T23:50:00"), noon, zone))
        assertEquals("lundi", CarWords.since(at("2026-12-21T10:00:00"), noon, zone))
        assertEquals("12 nov.", CarWords.since(at("2026-11-12T10:00:00"), noon, zone).plain())
        assertEquals("ce matin", CarWords.since(at("2026-12-24T01:00:00"), noon, zone)) // une horloge en avance
    }

    @Test fun `une distance se lit en conduisant`() {
        assertEquals(80.0 to CarWords.CarUnit.M, CarWords.distance(83.0))
        assertEquals(300.0 to CarWords.CarUnit.M, CarWords.distance(311.0))
        assertEquals(950.0 to CarWords.CarUnit.M, CarWords.distance(970.0))
        assertEquals(1.0 to CarWords.CarUnit.KM_TENTH, CarWords.distance(980.0))
        assertEquals(1.5 to CarWords.CarUnit.KM_TENTH, CarWords.distance(1_480.0))
        assertEquals(10.0 to CarWords.CarUnit.KM, CarWords.distance(9_980.0))
        assertEquals(76.0 to CarWords.CarUnit.KM, CarWords.distance(76_200.0))
        assertEquals(0.0 to CarWords.CarUnit.M, CarWords.distance(-4.0))
    }

    @Test fun `un numéro d'office de tourisme se compose aussi`() {
        assertEquals("tel:0450000000", CarWords.phoneOf(PlaceFiche(tourism = fr.qwartz.mika.data.moi.carte.TourismPart(contacts = listOf(Fact("Téléphone", "04 50 00 00 00"))))))
    }
}
