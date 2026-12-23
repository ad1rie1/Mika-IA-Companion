package fr.qwartz.mika.car

import androidx.car.app.model.Template
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SceneLine
import fr.qwartz.mika.data.moi.carte.Trip
import fr.qwartz.mika.data.moi.carte.TripDay
import fr.qwartz.mika.data.moi.carte.TripRoute
import fr.qwartz.mika.data.moi.carte.TripStop
import fr.qwartz.mika.data.moi.carte.legsByStop
import fr.qwartz.mika.data.moi.carte.safeDecode
import fr.qwartz.mika.data.moi.carte.validPoint

/** Les voyages, celui d'aujourd'hui d'abord : ils se préparent ailleurs, ici on les suit. */
internal class TripsPage(deck: CarDeck) : CarPage(deck) {
    private var lines: List<CarLine>? = null
    private var empty = ""

    override fun opened() = load {
        val got = deck.trips.list()
        empty = (got as? MoiApi.Result.Failed)?.error?.message
            ?: either("Aucun voyage encore : prépare-le avec Mika, ou sur la carte du téléphone.", "No trips yet: plan one with Mika, or on your phone's map.")
        lines = CarWords.tripsInOrder((got as? MoiApi.Result.Ok)?.value.orEmpty(), deck.now).take(deck.rows).map { t ->
            CarLine(Chip(CarGlyph.ROUTE), t.title, listOf(Bit(CarWords.tripLine(t, deck.now)))) { open(TripPage(deck, t.id, t.title)) }
        }
    }

    override fun template(): Template =
        onMap(kit.list(either("Mes voyages", "My trips"), lines, empty), kit.strip(kit.button(CarGlyph.SEARCH) { search() }))
}

/**
 * Un jour d'un voyage : ses arrêts dans l'ordre, numérotés comme leurs épingles ; toucher un arrêt y mène, « Arrêt
 * suivant » prend le premier où l'on n'est pas passé. [dayN] : ce jour-là (0 : celui qu'on suit). [route] : son trajet,
 * déjà lu quand on change de jour.
 */
internal class TripPage(
    deck: CarDeck,
    private val tripId: String,
    private val title: String,
    private var dayN: Int = 0,
    private var trip: Trip? = null,
    private var route: TripRoute? = null,
) : CarPage(deck) {
    private var day: TripDay? = null
    private var passed = emptySet<String>()
    private var lines: List<CarLine>? = null
    private var failed = ""

    override fun opened() = read()

    /** Le titre reste celui du voyage : une liste qui changerait de titre serait un écran de plus. Le bouton dit le jour. */
    private fun turn(n: Int) = change({ TripPage(deck, tripId, title, n, trip, route) }) {
        dayN = n
        read()
    }

    private fun read() = load {
        val got = trip ?: when (val r = deck.trips.read(tripId)) {
            is MoiApi.Result.Ok -> r.value
            is MoiApi.Result.Failed -> { failed = r.error.message; lines = emptyList(); return@load }
        }
        trip = got
        if (route == null) route = (deck.trips.route(tripId) as? MoiApi.Result.Ok)?.value
        passed = deck.graph.carMemory.passed(tripId)
        val shown = got.days.firstOrNull { it.n == dayN } ?: CarWords.dayToShow(got, passed, deck.now)
        day = shown
        failed = either("Ce voyage n'a pas encore d'arrêt.", "This trip has no stops yet.")
        lines = shown?.let { linesOf(got, it) }.orEmpty()
        scene = sceneOf(shown)
    }

    private fun stopsOf(day: TripDay): List<TripStop> = day.stops.filter { validPoint(it.lat, it.lon) }

    private fun linesOf(trip: Trip, day: TripDay): List<CarLine> {
        val stops = stopsOf(day)
        val legs = legsByStop(route)
        val next = CarWords.nextIn(day, passed)
        val all = stops.mapIndexed { i, s ->
            val text = CarWords.stopLine(s, next = s.id == next?.id, passed = s.id in passed, before = CarWords.before(trip, s.id), leg = legs[s.id], here = deck.here)
            CarLine(Chip(number = i + 1, hers = s.hers), s.name, listOf(Bit(text))) { go(trip, s) }
        }
        // trop d'arrêts pour cette voiture : ceux qui viennent, pas ceux qu'on a passés
        val from = if (all.size <= deck.rows) 0 else stops.indexOfFirst { it.id == next?.id }.coerceIn(0, all.size - deck.rows)
        return all.drop(from).take(deck.rows)
    }

    private fun sceneOf(day: TripDay?): CarScene {
        val stops = day?.let(::stopsOf).orEmpty()
        if (stops.isEmpty()) return CarScene(view = CarView.HERE)
        val legs = route?.days?.firstOrNull { it.n == day?.n }?.legs.orEmpty().filter { leg -> stops.any { it.id == leg.to } && stops.any { it.id == leg.from } }
        return CarScene(
            pins = stops.mapIndexed { i, s -> pin(LatLon(s.lat!!, s.lon!!), i + 1, hers = s.hers) },
            lines = legs.map { SceneLine(safeDecode(it.shape)) }.filter { it.points.size > 1 },
            view = CarView.FIT,
        )
    }

    private fun go(trip: Trip, stop: TripStop) = open(DeparturePage(deck, CarWords.stopOf(trip, stop), trip.avoid))

    override fun template(): Template {
        val trip = trip
        val day = day
        val next = day?.let { CarWords.nextIn(it, passed) }
        val more = trip?.days?.filter { stopsOf(it).isNotEmpty() }.orEmpty()
        val after = more.getOrNull(more.indexOfFirst { it.n == day?.n } + 1) ?: more.firstOrNull()
        val strip = listOfNotNull(
            if (trip != null && next != null) kit.button(CarGlyph.FLAG, either("Arrêt suivant", "Next stop")) { go(trip, next) } else null,
            // les autres jours, l'un après l'autre (le premier revient après le dernier)
            if (day != null && after != null && after.n != day.n) kit.button(CarGlyph.ROUTE, "${dayName(day.n)}/${more.size}") { turn(after.n) } else null,
        )
        return onMap(kit.list(title, lines, failed), if (strip.isEmpty()) null else kit.strip(*strip.toTypedArray()))
    }

    private fun dayName(n: Int) = either("Jour $n", "Day $n")
}
