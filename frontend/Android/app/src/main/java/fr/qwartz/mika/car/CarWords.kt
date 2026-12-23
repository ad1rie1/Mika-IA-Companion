package fr.qwartz.mika.car

import fr.qwartz.mika.core.Language
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.guide.GuideStop
import fr.qwartz.mika.data.moi.carte.GOOGLE_LABEL
import fr.qwartz.mika.data.moi.carte.Itinerary
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.Place
import fr.qwartz.mika.data.moi.carte.PlaceFiche
import fr.qwartz.mika.data.moi.carte.Trip
import fr.qwartz.mika.data.moi.carte.TripDay
import fr.qwartz.mika.data.moi.carte.TripLeg
import fr.qwartz.mika.data.moi.carte.TripStop
import fr.qwartz.mika.data.moi.carte.TripSummary
import fr.qwartz.mika.data.moi.carte.countWords
import fr.qwartz.mika.data.moi.carte.duration
import fr.qwartz.mika.data.moi.carte.isoDay
import fr.qwartz.mika.data.moi.carte.km
import fr.qwartz.mika.data.moi.carte.legWords
import fr.qwartz.mika.data.moi.carte.meters
import fr.qwartz.mika.data.moi.carte.placeContacts
import fr.qwartz.mika.data.moi.carte.placeWhat
import fr.qwartz.mika.data.moi.carte.plural
import fr.qwartz.mika.data.moi.carte.ratingWords
import fr.qwartz.mika.data.moi.carte.validPoint
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.time.temporal.ChronoUnit
import java.util.Locale
import kotlin.math.roundToInt

/*
 * Les mots des écrans de la voiture (ADR 0383), sans Android : des lignes courtes, lues d'un coup d'œil. Ce que le
 * serveur ne sait pas d'un lieu n'a pas de ligne.
 */

/** De quelle couleur se dit un morceau de ligne : ouvert, fermé, ce qui vient d'elle. */
internal enum class CarTone { PLAIN, OK, NO, HERS }

internal data class Bit(val text: String, val tone: CarTone = CarTone.PLAIN)

/** Une ligne d'information (un volet) : ce qu'elle dit, et d'où elle le sait. */
internal data class CarFact(val icon: CarGlyph, val title: String, val text: Bit = Bit(""))

/** Des morceaux bout à bout, séparés d'un point médian ; les vides s'en vont. */
internal fun joined(vararg bits: Bit?): List<Bit> {
    val said = bits.filterNotNull().filter { it.text.isNotBlank() }
    return said.flatMapIndexed { i, bit -> if (i == 0) listOf(bit) else listOf(Bit(" · "), bit) }
}

private const val STAR = "★"
private val CLOCK = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT)

internal object CarWords {
    // ── Des lieux ───────────────────────────────────────────────────────

    /** Sous un lieu d'une liste : « 230 m · 4,6 ★ · Ouvert » ; sans note ni horaires, ce qu'il est. */
    fun placeLine(p: Place): List<Bit> {
        val rating = p.rating?.takeIf { it.isFinite() }?.let { Bit("${ratingWords(it)} $STAR") }
        val open = openBit(p)
        return joined(Bit(km(p.distanceM)), rating, open, if (rating == null && open == null) Bit(p.kindFr) else null)
    }

    private fun openBit(p: Place): Bit? = when (p.openState) {
        "open" -> Bit(either("Ouvert", "Open"), CarTone.OK)
        "closed" -> Bit(either("Fermé", "Closed"), CarTone.NO)
        else -> null
    }

    /** « À 7,3 km · Château » : un lieu qu'elle a trouvé. */
    fun hersLine(p: Place, here: LatLon?): String {
        val far = if (here != null && validPoint(p.lat, p.lon)) meters(here, LatLon(p.lat!!, p.lon!!)) else p.distanceM
        return listOf(away(far, capital = true), p.kindFr.ifBlank { p.town }).filter { it.isNotBlank() }.joinToString(" · ")
    }

    private fun away(meters: Double?, capital: Boolean = false): String {
        val text = km(meters).ifEmpty { return "" }
        return either("${if (capital) "À" else "à"} $text", "$text away")
    }

    /** Ce qu'on dit d'un lieu avant d'y aller, en quatre lignes au plus. [hers] : comment elle y est mêlée. */
    fun placeFacts(p: Place, fiche: PlaceFiche?, hers: CarFact?): List<CarFact> = buildList {
        val reviews = fiche?.reviews?.takeIf { it.found && it.rating != null }
        val rating = (reviews?.rating ?: p.rating)?.takeIf { it.isFinite() }
        if (rating != null) {
            val price = reviews?.price?.ifBlank { null } ?: p.price
            val title = listOf(either("${ratingWords(rating)} sur 5", "${ratingWords(rating)} out of 5"), price).filter { it.isNotBlank() }.joinToString(" · ")
            val count = countWords(reviews?.count ?: p.reviews)
            add(CarFact(CarGlyph.STAR, title, Bit(if (count.isEmpty()) GOOGLE_LABEL else either("$count Google", "$count on Google"))))
        }
        if (p.openText.isNotBlank()) {
            // un titre n'a pas droit à la couleur dans la voiture : c'est la ligne dessous qui la porte
            val tone = when (p.openState) { "open" -> CarTone.OK; "closed" -> CarTone.NO; else -> CarTone.PLAIN }
            add(CarFact(CarGlyph.CLOCK, either("Horaires", "Opening hours"), Bit(p.openText.trim(), tone)))
        }
        val address = fiche?.osm?.address?.trim().orEmpty()
        val near = away(p.distanceM)
        if (address.isNotEmpty()) {
            add(CarFact(CarGlyph.PIN, address, Bit(listOf(p.cuisine.ifBlank { p.kindFr }, near).filter { it.isNotBlank() }.joinToString(" · "))))
        } else {
            val title = p.kindFr.ifBlank { placeWhat(p) }.ifBlank { p.town }.ifBlank { either("Un point de la carte", "A point on the map") }
            add(CarFact(CarGlyph.PIN, title, Bit(listOf(p.town.takeIf { it != title }.orEmpty(), near).filter { it.isNotBlank() }.joinToString(" · "))))
        }
        if (hers != null) add(hers)
    }

    fun phoneOf(fiche: PlaceFiche?): String? = placeContacts(fiche).tel

    // ── Sur la route ────────────────────────────────────────────────────

    /** « Dans 18,6 km · 3 min de détour » : un lieu devant soi, à [alongM] mètres du départ. Un petit détour se tait. */
    fun aheadLine(p: Place, alongM: Double): String {
        val left = km(p.alongM?.minus(alongM)?.coerceAtLeast(0.0))
        val detour = p.detourS?.takeIf { it >= DETOUR_SAID_S }?.let { either("${duration(it)} de détour", "${duration(it)} detour") }.orEmpty()
        val ahead = if (left.isEmpty()) "" else either("Dans $left", "In $left")
        val doubt = if (p.detourS == null) either("détour pas vérifié", "detour not checked") else ""
        return listOf(ahead, detour, doubt).filter { it.isNotEmpty() }.joinToString(" · ")
    }

    /** Un lieu qui s'appelle comme sa sorte (« Station-service ») se dit avec sa commune. */
    fun placeName(p: Place): String {
        val name = p.name.ifBlank { p.kindFr }.ifBlank { either("Sans nom", "Unnamed") }
        return if (p.town.isNotBlank() && !name.contains(p.town, ignoreCase = true) && (p.name.isBlank() || name.length <= SHORT_NAME)) "$name · ${p.town}" else name
    }

    // ── Des voyages ─────────────────────────────────────────────────────

    /** Le jour d'aujourd'hui dans un voyage daté (1 : le premier) ; hors de ses dates, ou sans date : `null`. */
    fun todayIn(start: String, days: Int, now: Long, zone: ZoneId = ZoneId.systemDefault()): Int? {
        val first = isoDay(start) ?: return null
        val n = ChronoUnit.DAYS.between(first, day(now, zone)).toInt() + 1
        return n.takeIf { it in 1..maxOf(1, days) }
    }

    /** Sous un voyage : « Aujourd'hui, jour 3 · préparé avec Mika », sinon « 2 jours · 7 arrêts ». */
    fun tripLine(t: TripSummary, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val today = todayIn(t.start, t.days, now, zone)
        val first = if (today != null) {
            either("Aujourd'hui, jour $today", "Today, day $today")
        } else {
            either(
                "${plural(t.days.toLong(), "jour")} · ${plural(t.stops.toLong(), "arrêt")}",
                "${plural(t.days.toLong(), "day")} · ${plural(t.stops.toLong(), "stop")}",
            )
        }
        return if (t.mika) either("$first · préparé avec Mika", "$first · planned with Mika") else first
    }

    /** Ceux d'aujourd'hui, puis les autres dans l'ordre du serveur (le dernier touché d'abord) ; sans arrêt, un voyage n'y est pas. */
    fun tripsInOrder(trips: List<TripSummary>, now: Long, zone: ZoneId = ZoneId.systemDefault()): List<TripSummary> =
        trips.filter { it.stops > 0 }.sortedBy { if (todayIn(it.start, it.days, now, zone) != null) 0 else 1 }

    /** Le jour à montrer : aujourd'hui s'il a des arrêts, sinon le premier où il en reste à voir, sinon le premier. */
    fun dayToShow(trip: Trip, passed: Set<String>, now: Long, zone: ZoneId = ZoneId.systemDefault()): TripDay? {
        val days = trip.days.filter { d -> d.stops.any(::placed) }
        val today = todayIn(trip.start, trip.days.maxOfOrNull { it.n } ?: 1, now, zone)
        return days.firstOrNull { it.n == today } ?: days.firstOrNull { nextIn(it, passed) != null } ?: days.firstOrNull()
    }

    private fun placed(s: TripStop) = validPoint(s.lat, s.lon)

    /** Le premier arrêt de ce jour où l'on n'est pas passé : après le dernier où l'on est passé, sinon le premier. */
    fun nextIn(day: TripDay, passed: Set<String>): TripStop? {
        val stops = day.stops.filter(::placed)
        val last = stops.indexOfLast { it.id in passed }
        return stops.getOrNull(last + 1)
    }

    /** L'arrêt d'après, ce jour-là ; le dernier : `null` (demain est un autre départ). */
    fun after(trip: Trip, stopId: String): TripStop? {
        val stops = trip.days.firstOrNull { d -> d.stops.any { it.id == stopId } }?.stops?.filter(::placed) ?: return null
        return stops.getOrNull(stops.indexOfFirst { it.id == stopId } + 1)
    }

    /** L'arrêt d'avant dans le voyage, la veille comprise ; le tout premier : `null`. */
    fun before(trip: Trip, stopId: String): TripStop? {
        val all = trip.days.flatMap { it.stops }
        return all.getOrNull(all.indexOfFirst { it.id == stopId } - 1)
    }

    /**
     * À combien est un arrêt : son tronçon (« 14,6 km · 40 min ») quand on est à l'arrêt d'avant, d'où il part ; sinon
     * la distance à vol d'oiseau (« à 12 km »), qui n'envoie notre position nulle part. Sans savoir où l'on est : rien,
     * le tronçon partirait d'ailleurs.
     */
    fun stopReach(stop: TripStop, before: TripStop?, leg: TripLeg?, here: LatLon?): String {
        val from = before?.takeIf(::placed)?.let { LatLon(it.lat!!, it.lon!!) }
        val there = LatLon(stop.lat!!, stop.lon!!)
        if (here == null) return ""
        val atBefore = from != null && meters(here, from) < AT_STOP_M
        if (leg != null && atBefore) return listOf(km(leg.distanceM), duration(leg.durationS)).filter { it.isNotBlank() }.joinToString(" · ")
        return away(meters(here, there))
    }

    /** Sous un arrêt de la liste d'un jour. [next] : le prochain ; les suivants disent leur tronçon (« puis 6,5 km · 21 min »). */
    fun stopLine(stop: TripStop, next: Boolean, passed: Boolean, before: TripStop?, leg: TripLeg?, here: LatLon?): String = when {
        passed -> either("Déjà passé", "Already visited")
        next -> capital(stopReach(stop, before, leg, here)).ifEmpty { stop.kind }
        leg != null -> legWords(leg).split(" · ").asReversed().joinToString(" · ").let { either("puis $it", "then $it") }
        else -> stop.kind
    }

    fun stopOf(trip: Trip, stop: TripStop): GuideStop = GuideStop(stop.name, stop.lat!!, stop.lon!!, trip.id, stop.id)

    // ── Un départ ───────────────────────────────────────────────────────

    /** « 40 min · 14,6 km », « Arrivée 12:52, hors trafic » ; « Par la D 909 », « Sans péage ». */
    fun departure(route: Itinerary, now: Long, zone: ZoneId = ZoneId.systemDefault()): List<CarFact> {
        val at = clock(now + (route.durationS * 1000).toLong(), zone)
        val roads = mainRoads(route)
        val toll = if (route.hasToll) either("Avec péage", "Tolls") else either("Sans péage", "No tolls")
        val ferry = if (route.hasFerry) either("en bac", "by ferry") else ""
        val facts = listOf(toll, ferry).filter { it.isNotEmpty() }.joinToString(" · ")
        return listOf(
            CarFact(CarGlyph.CLOCK, "${duration(route.durationS)} · ${km(route.distanceM)}", Bit(either("Arrivée $at, hors trafic", "Arrival $at, without traffic"))),
            if (roads.isEmpty()) CarFact(CarGlyph.ROUTE, facts) else CarFact(CarGlyph.ROUTE, byRoads(roads), Bit(facts)),
        )
    }

    fun clock(at: Long, zone: ZoneId = ZoneId.systemDefault()): String = Instant.ofEpochMilli(at).atZone(zone).format(CLOCK)

    /** Les routes où l'on roule le plus : une, deux si la seconde compte aussi. */
    fun mainRoads(route: Itinerary): List<String> {
        val lengths = LinkedHashMap<String, Double>()
        for (leg in route.legs) for (step in leg.steps) {
            val road = step.roads.lastOrNull { ROAD_NUMBER.matches(it) } ?: step.roads.firstOrNull() ?: continue
            lengths.merge(road, step.distanceM, Double::plus)
        }
        val ranked = lengths.entries.sortedByDescending { it.value }
        val first = ranked.firstOrNull() ?: return emptyList()
        val second = ranked.getOrNull(1)?.takeIf { it.value > route.distanceM * SECOND_ROAD }
        return listOfNotNull(first.key, second?.key)
    }

    /** « Par la D 909 », « Par l'A 26 et l'A 5 », « Par Route de Thônes ». */
    fun byRoads(roads: List<String>): String {
        val said = roads.map { road ->
            when {
                !ROAD_NUMBER.matches(road) -> road
                road.first() in "AE" -> either("l'$road", "the $road")
                else -> either("la $road", "the $road")
            }
        }
        return either("Par ${said.joinToString(" et ")}", "Via ${said.joinToString(" and ")}")
    }

    // ── Quand ───────────────────────────────────────────────────────────

    /** « ce matin », « hier », « lundi », « 12 nov. » : quand elle a cherché. */
    fun since(at: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val then = Instant.ofEpochMilli(at).atZone(zone)
        val days = ChronoUnit.DAYS.between(then.toLocalDate(), day(now, zone))
        val locale = Language.locale
        return when {
            days <= 0L -> when (then.hour) {
                in 0..11 -> either("ce matin", "this morning")
                in 12..17 -> either("cet après-midi", "this afternoon")
                else -> either("ce soir", "this evening")
            }
            days == 1L -> either("hier", "yesterday")
            days < 7L -> then.dayOfWeek.getDisplayName(TextStyle.FULL, locale)
            else -> then.format(DateTimeFormatter.ofPattern("d MMM", locale))
        }
    }

    fun capital(text: String): String = text.replaceFirstChar { it.titlecase(Language.locale) }

    private fun day(now: Long, zone: ZoneId): LocalDate = Instant.ofEpochMilli(now).atZone(zone).toLocalDate()

    // ── Des distances pour l'hôte ───────────────────────────────────────

    enum class CarUnit { M, KM, KM_TENTH }

    /**
     * Une distance comme on la lit en conduisant : « 80 m », « 300 m », « 1,5 km », « 76 km ». L'hôte la met en mots :
     * il lui faut le nombre et l'unité.
     */
    fun distance(meters: Double): Pair<Double, CarUnit> {
        val m = meters.coerceAtLeast(0.0)
        val step = if (m < 250) 10 else 50
        val near = (m / step).roundToInt() * step
        if (near < 1000) return near.toDouble() to CarUnit.M
        val tenths = (m / 100).roundToInt() / 10.0
        return if (tenths < 10) tenths to CarUnit.KM_TENTH else (m / 1000).roundToInt().toDouble() to CarUnit.KM
    }

    private val ROAD_NUMBER = Regex("""^[A-Z]{1,2} ?\d{1,4}[A-Z]?$""")
    private const val SECOND_ROAD = 0.25
    private const val DETOUR_SAID_S = 60.0
    private const val SHORT_NAME = 22
    private const val AT_STOP_M = 1_500.0
}
