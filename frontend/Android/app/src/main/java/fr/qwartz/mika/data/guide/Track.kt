package fr.qwartz.mika.data.guide

import fr.qwartz.mika.data.moi.carte.LatLon
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min

/*
 * Un tracé qu'on suit (ADR 0383), sans Android ni réseau : ses points, où chacun est depuis le départ, et la projection
 * d'une mesure de position dessus. Les distances se comptent sur un plan local (la Terre y est plate à quelques mètres
 * près sur la longueur d'un segment).
 */

/** Des mètres par degré de latitude. */
private const val M_PER_DEG = 111_195.08

/** Où une mesure tombe sur un tracé : à [alongM] mètres du départ, à [offM] mètres de lui, sur le segment [index], dont le cap est [bearing]. */
data class Projection(val alongM: Double, val offM: Double, val index: Int, val bearing: Double, val at: LatLon)

/** L'écart entre deux caps, de 0 (le même) à 180 (l'inverse). */
fun turnBetween(a: Double, b: Double): Double = abs(((a - b) % 360 + 540) % 360 - 180)

class Track(val points: List<LatLon>) {
    /** Où est chaque point, en mètres depuis le départ. */
    val walked: DoubleArray = DoubleArray(points.size)

    init {
        for (i in 1 until points.size) walked[i] = walked[i - 1] + span(points[i - 1], points[i])
    }

    val lengthM: Double get() = if (walked.isEmpty()) 0.0 else walked.last()

    /** Le dernier point à [alongM] ou avant (le début d'un segment). */
    fun indexAt(alongM: Double): Int {
        var low = 0
        var high = max(0, points.size - 2)
        while (low < high) {
            val mid = (low + high + 1) / 2
            if (walked[mid] <= alongM) low = mid else high = mid - 1
        }
        return low
    }

    /** Le point du tracé à [alongM] mètres du départ. */
    fun pointAt(alongM: Double): LatLon {
        val i = indexAt(alongM)
        if (i + 1 >= points.size) return points[i]
        val length = walked[i + 1] - walked[i]
        val t = if (length <= 0) 0.0 else ((alongM - walked[i]) / length).coerceIn(0.0, 1.0)
        return between(points[i], points[i + 1], t)
    }

    /** Le cap du tracé à [alongM] mètres du départ (0 : le nord). */
    fun bearingAt(alongM: Double): Double {
        var i = indexAt(alongM)
        while (i + 2 < points.size && walked[i + 1] - walked[i] < 0.5) i++
        return if (i + 1 < points.size) bearing(points[i], points[i + 1]) else 0.0
    }

    /**
     * Où tombe [p] entre [fromM] et [toM] mètres du départ : le segment le plus proche. Il compte plus loin qu'il n'est
     * s'il va ailleurs que [heading] (l'autre sens d'une rue, la branche qu'on croise), et s'il est loin de [expectedM],
     * là où l'on devrait en être : un trajet repasse souvent par la même route. Rien dans cette part : `null`.
     */
    fun project(p: LatLon, fromM: Double, toM: Double, heading: Double? = null, expectedM: Double? = null): Projection? {
        if (points.size < 2) return null
        val cos = cos(Math.toRadians(p.lat))
        val first = indexAt(max(0.0, fromM))
        var best: Projection? = null
        var bestCost = Double.MAX_VALUE
        var i = first
        while (i + 1 < points.size && (i == first || walked[i] < toM)) {
            val a = points[i]
            val b = points[i + 1]
            val ax = (a.lon - p.lon) * M_PER_DEG * cos
            val ay = (a.lat - p.lat) * M_PER_DEG
            val vx = (b.lon - a.lon) * M_PER_DEG * cos
            val vy = (b.lat - a.lat) * M_PER_DEG
            val size = vx * vx + vy * vy
            if (size > 0) {
                val t = (-(ax * vx + ay * vy) / size).coerceIn(0.0, 1.0)
                val off = hypot(ax + t * vx, ay + t * vy)
                val way = Math.toDegrees(atan2(vx, vy)).let { if (it < 0) it + 360 else it }
                val along = walked[i] + t * (walked[i + 1] - walked[i])
                val astray = if (heading == null) 0.0 else WAY_MAX_M * ((turnBetween(way, heading) - SAME_WAY_DEG) / (WRONG_WAY_DEG - SAME_WAY_DEG)).coerceIn(0.0, 1.0)
                val jump = if (expectedM == null) 0.0 else (JUMP_COST * (abs(along - expectedM) - JUMP_FREE_M)).coerceIn(0.0, JUMP_MAX_M)
                val cost = off + astray + jump
                if (cost < bestCost) {
                    bestCost = cost
                    best = Projection(along, off, i, way, between(a, b, t))
                }
            }
            i++
        }
        return best
    }

    /** La part du tracé entre deux distances, ses bouts compris (ce qui reste à faire, ce qui est fait). */
    fun slice(fromM: Double, toM: Double): List<LatLon> {
        if (points.size < 2 || toM <= fromM) return emptyList()
        val a = max(0.0, fromM)
        val b = min(lengthM, toM)
        val out = ArrayList<LatLon>()
        out.add(pointAt(a))
        for (i in indexAt(a) + 1 until points.size) {
            if (walked[i] >= b) break
            if (walked[i] > a) out.add(points[i])
        }
        out.add(pointAt(b))
        return out
    }

    companion object {
        /** Jusqu'à cet écart de cap, on roule dans ce sens ; au-delà du second, sûrement pas. Ce que cela coûte, en mètres. */
        private const val SAME_WAY_DEG = 40.0
        private const val WRONG_WAY_DEG = 100.0
        private const val WAY_MAX_M = 40.0
        /** Ce que coûte un saut le long du trajet : rien pour quelques mètres, puis tant par mètre, jusqu'à un plafond. */
        private const val JUMP_FREE_M = 15.0
        private const val JUMP_COST = 0.2
        private const val JUMP_MAX_M = 60.0

        private fun between(a: LatLon, b: LatLon, t: Double) = LatLon(a.lat + (b.lat - a.lat) * t, a.lon + (b.lon - a.lon) * t)

        /** La distance entre deux points voisins, en mètres. */
        fun span(a: LatLon, b: LatLon): Double {
            val cos = cos(Math.toRadians((a.lat + b.lat) / 2))
            return hypot((b.lon - a.lon) * M_PER_DEG * cos, (b.lat - a.lat) * M_PER_DEG)
        }

        /** Le cap de [a] vers [b], de 0 (le nord) à 360. */
        fun bearing(a: LatLon, b: LatLon): Double {
            val cos = cos(Math.toRadians((a.lat + b.lat) / 2))
            val deg = Math.toDegrees(atan2((b.lon - a.lon) * cos, b.lat - a.lat))
            return if (deg < 0) deg + 360 else deg
        }
    }
}
