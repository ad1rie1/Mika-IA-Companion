package fr.qwartz.mika.data.guide

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.data.moi.carte.Itinerary
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.Leg
import fr.qwartz.mika.data.moi.carte.Step
import kotlin.math.cos
import kotlin.random.Random

/** De vrais trajets de Valhalla, tels que notre serveur les rend (`tests/resources/guide`, le 2026-12-23), et de quoi les conduire. */
internal object Drives {
    private fun read(name: String): Itinerary =
        MikaJson.decodeFromString(Itinerary.serializer(), checkNotNull(javaClass.getResource("/guide/$name.json")).readText())

    /** Annecy → château de Menthon → Talloires → col de la Forclaz → Sévrier. */
    val lake: Itinerary by lazy { read("lac-annecy") }
    /** Lille → Annecy, 780 km d'autoroute. */
    val long: Itinerary by lazy { read("lille-annecy") }

    /** Ce trajet, prêt à suivre ; [legs] : ses premiers tronçons seulement. */
    fun route(of: Itinerary, legs: Int = of.legs.size): GuideRoute {
        val kept = of.legs.take(legs)
        val part = of.copy(legs = kept, distanceM = kept.sumOf { it.distanceM }, durationS = kept.sumOf { it.durationS })
        val stops = List(legs) { i ->
            val end = fr.qwartz.mika.data.moi.carte.safeDecode(kept[i].shape).last()
            GuideStop("Arrêt ${i + 1}", end.lat, end.lon)
        }
        return checkNotNull(GuideRoute.of(part, stops, RouteAsk(listOf(LatLon(45.9, 6.1)))))
    }

    /** Une seconde de route par mesure, à [kmh], de [fromM] à [toM] compris, avec un bruit de GPS de quelques mètres. */
    fun along(track: Track, kmh: Double, fromM: Double = 0.0, toM: Double = track.lengthM, noiseM: Double = 4.0, seed: Int = 7): Sequence<DriveFix> = sequence {
        val random = Random(seed)
        val speed = kmh / 3.6
        fun noise() = (random.nextDouble() * 2 - 1) * noiseM
        var at = fromM
        var t = 0L
        while (at < toM) {
            yield(fix(aside(track.pointAt(at), noise(), noise()), speed, track.bearingAt(at), t))
            at += speed
            t += 1_000
        }
        yield(fix(aside(track.pointAt(toM), noise(), noise()), speed, track.bearingAt(toM), t))
    }

    /** À l'arrêt, tant de secondes : une position qui tremble, sans vitesse ni cap. [afterMs] : l'heure de la dernière mesure. */
    fun still(at: LatLon, seconds: Int, afterMs: Long, noiseM: Double = 6.0, seed: Int = 7): List<DriveFix> {
        val random = Random(seed)
        fun noise() = (random.nextDouble() * 2 - 1) * noiseM
        return (1..seconds).map { DriveFix(aside(at, noise(), noise()), 8.0, 0.3, null, afterMs + it * 1_000L) }
    }

    /** Un trajet dessiné à la main, tronçon par tronçon, en mètres vers le nord et vers l'est d'Annecy. */
    fun drawn(vararg legs: List<Pair<Double, Double>>): GuideRoute {
        val zero = LatLon(45.9, 6.12)
        val lines = legs.map { leg -> leg.map { (north, east) -> aside(zero, north, east) } }
        val made = Itinerary(
            legs = lines.map { line -> Leg(distanceM = Track(line).lengthM, durationS = Track(line).lengthM / 14, shape = encoded(line), steps = listOf(Step(kind = "start", say = "Partez."), Step(kind = "arrive", say = "Vous êtes arrivé.", at = line.lastIndex))) },
            distanceM = lines.sumOf { Track(it).lengthM }, durationS = lines.sumOf { Track(it).lengthM / 14 },
        )
        val stops = lines.mapIndexed { i, line -> GuideStop("Arrêt ${i + 1}", line.last().lat, line.last().lon) }
        return checkNotNull(GuideRoute.of(made, stops, RouteAsk(listOf(zero))))
    }

    /** La forme d'un tracé, telle que le serveur l'envoie (polyligne à six décimales). */
    private fun encoded(points: List<LatLon>): String = buildString {
        var lat = 0L
        var lon = 0L
        for (p in points) {
            val a = Math.round(p.lat * 1e6)
            val b = Math.round(p.lon * 1e6)
            for (d in listOf(a - lat, b - lon)) {
                var v = if (d < 0) (d shl 1).inv() else d shl 1
                while (v >= 0x20) {
                    append(((0x20L or (v and 0x1f)) + 63).toInt().toChar())
                    v = v shr 5
                }
                append((v + 63).toInt().toChar())
            }
            lat = a
            lon = b
        }
    }

    fun fix(at: LatLon, speedMps: Double, bearing: Double, t: Long = 0) = DriveFix(at, 6.0, speedMps, bearing, t)

    /** Ce point, déplacé de tant de mètres vers le nord et vers l'est. */
    fun aside(p: LatLon, northM: Double, eastM: Double): LatLon =
        LatLon(p.lat + northM / 111_195.0, p.lon + eastM / (111_195.0 * cos(Math.toRadians(p.lat))))
}
