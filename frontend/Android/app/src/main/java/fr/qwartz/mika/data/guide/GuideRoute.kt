package fr.qwartz.mika.data.guide

import fr.qwartz.mika.data.moi.carte.Itinerary
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SpeedLimits
import fr.qwartz.mika.data.moi.carte.Step
import fr.qwartz.mika.data.moi.carte.safeDecode
import kotlinx.serialization.Serializable

/** Où l'on va : un nom, un point ; [trip] et [stop], quand c'est l'arrêt d'un voyage. */
@Serializable
data class GuideStop(val name: String, val lat: Double, val lon: Double, val trip: String = "", val stop: String = "") {
    val at: LatLon get() = LatLon(lat, lon)
}

/** Une manœuvre du trajet, à [alongM] mètres du départ ; [timeS] secondes l'en séparent, hors trafic. */
data class GuideManeuver(val step: Step, val alongM: Double, val timeS: Double, val leg: Int) {
    val kind: String get() = step.kind
    val arrives: Boolean get() = kind.startsWith("arrive")
    val starts: Boolean get() = kind == "start"
}

/** Comment ce trajet a été demandé : les limitations et « devant soi » se redemandent avec les mêmes mots. */
data class RouteAsk(val points: List<LatLon>, val avoid: List<String> = emptyList(), val heading: Int? = null)

/**
 * Un trajet qu'on peut suivre (ADR 0383) : ses tronçons bout à bout en un seul tracé, ses manœuvres à leur place, ses
 * arrêts ([stops], un par tronçon), et le temps qui reste à tout moment. `null` ([of]) : un trajet sans tracé lisible.
 */
class GuideRoute private constructor(
    val ask: RouteAsk,
    val stops: List<GuideStop>,
    val track: Track,
    val maneuvers: List<GuideManeuver>,
    private val legStart: IntArray,
    val itinerary: Itinerary,
) {
    val lengthM: Double get() = track.lengthM

    /** Où finit chaque tronçon, en mètres depuis le départ : là où est son arrêt. */
    val legEnds: List<Double> = List(stops.size) { i -> if (i + 1 < legStart.size) track.walked[legStart[i + 1]] else track.lengthM }

    /** Le tronçon où l'on est, à [alongM] mètres du départ. */
    fun legAt(alongM: Double): Int = legEnds.indexOfFirst { alongM < it }.let { if (it < 0) legEnds.lastIndex else it }

    /** Le temps qui reste depuis [alongM], en secondes, d'après les durées du serveur (hors trafic). */
    fun remainingS(alongM: Double): Double {
        val total = itinerary.durationS
        val i = maneuvers.indexOfLast { it.alongM <= alongM }
        if (i < 0) return total
        val here = maneuvers[i]
        val next = maneuvers.getOrNull(i + 1)
        val endM = next?.alongM ?: lengthM
        val endS = next?.timeS ?: total
        val share = if (endM > here.alongM) ((alongM - here.alongM) / (endM - here.alongM)).coerceIn(0.0, 1.0) else 1.0
        return (total - (here.timeS + (endS - here.timeS) * share)).coerceAtLeast(0.0)
    }

    /** Un point d'un tronçon (son indice dans le tracé du tronçon), en mètres depuis le départ. */
    fun alongOf(leg: Int, index: Int): Double {
        val at = legStart.getOrElse(leg) { return lengthM } + index
        return track.walked[at.coerceIn(0, track.walked.lastIndex)]
    }

    companion object {
        fun of(itinerary: Itinerary, stops: List<GuideStop>, ask: RouteAsk): GuideRoute? {
            if (itinerary.legs.isEmpty() || itinerary.legs.size != stops.size) return null
            val points = ArrayList<LatLon>()
            val legStart = IntArray(itinerary.legs.size)
            val sizes = IntArray(itinerary.legs.size)
            itinerary.legs.forEachIndexed { i, leg ->
                val shape = safeDecode(leg.shape)
                if (shape.size < 2) return null
                // le premier point d'un tronçon est le dernier du précédent : il ne s'ajoute pas deux fois
                legStart[i] = if (i == 0) 0 else points.size - 1
                sizes[i] = shape.size
                points.addAll(if (i == 0) shape else shape.drop(1))
            }
            val track = Track(points)
            val maneuvers = ArrayList<GuideManeuver>()
            var time = 0.0
            itinerary.legs.forEachIndexed { i, leg ->
                leg.steps.forEachIndexed { k, read ->
                    val step = read.withExit(leg.steps.getOrNull(k + 1)).withStop(stops.getOrNull(i))
                    val at = legStart[i] + step.at.coerceIn(0, sizes[i] - 1)
                    // jamais en arrière : une place abîmée se range après la précédente
                    val along = maxOf(track.walked[at], maneuvers.lastOrNull()?.alongM ?: 0.0)
                    maneuvers.add(GuideManeuver(step, along, time, i))
                    time += step.durationS
                }
            }
            return GuideRoute(ask, stops, track, maneuvers, legStart, itinerary)
        }

        /** Une arrivée dit le nom de l'arrêt : le serveur, lui, ne connaît qu'un point. */
        private fun Step.withStop(stop: GuideStop?): Step = if (kind.startsWith("arrive") && stop != null) copy(branch = stop.name) else this

        /** L'entrée d'un rond-point ne sait que le rang de sa sortie ; où elle mène, c'est la sortie ([after]) qui le dit. */
        private fun Step.withExit(after: Step?): Step =
            if (kind != "roundabout" || after?.kind != "roundabout_exit" || roads.isNotEmpty() || toward.isNotEmpty() || branch.isNotEmpty()) this
            else copy(roads = after.roads, toward = after.toward, branch = after.branch)
    }
}

/** Les limitations connues d'un trajet : des portions, demandées l'une après l'autre en s'en approchant. */
class LimitBook(private val route: GuideRoute) {
    /** Où chaque limitation commence, en mètres depuis le départ, et ce qu'elle vaut (0 : inconnue). */
    private val marks = ArrayList<Pair<Double, Int>>()

    /** La portion à demander ensuite (son tronçon, son point) ; `null` : on les a toutes. */
    var next: Pair<Int, Int>? = 0 to 0
        private set

    fun add(got: SpeedLimits) {
        if (next != got.leg to got.from) return
        for (mark in got.limits) {
            val index = mark.getOrNull(0) ?: continue
            marks.add(route.alongOf(got.leg, index) to (mark.getOrNull(1) ?: 0))
        }
        if (got.limits.isEmpty()) marks.add(route.alongOf(got.leg, got.from) to 0)
        val endM = route.alongOf(got.leg, got.until)
        next = when {
            got.until > got.from && endM < route.legEnds[got.leg] -> got.leg to got.until
            got.leg + 1 < route.stops.size -> got.leg + 1 to 0
            else -> null
        }
    }

    /** Faut-il demander la suite, à [alongM] mètres du départ ? Un peu avant d'en avoir besoin. */
    fun wants(alongM: Double): Boolean = next?.let { (leg, at) -> alongM > route.alongOf(leg, at) - AHEAD_M } ?: false

    /** La limitation à [alongM] mètres du départ, en km/h ; `null` : on ne la sait pas. */
    fun at(alongM: Double): Int? {
        val end = next?.let { (leg, at) -> route.alongOf(leg, at) } ?: Double.MAX_VALUE
        if (alongM >= end) return null
        return marks.lastOrNull { it.first <= alongM }?.second?.takeIf { it > 0 }
    }

    private companion object {
        const val AHEAD_M = 8_000.0
    }
}
