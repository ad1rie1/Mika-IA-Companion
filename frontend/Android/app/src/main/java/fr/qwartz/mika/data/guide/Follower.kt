package fr.qwartz.mika.data.guide

import fr.qwartz.mika.data.moi.carte.LatLon
import kotlin.math.max
import kotlin.math.min

/** Une mesure de position en route : [speedMps] et [bearing] manquent à l'arrêt ; [elapsedMs] : l'horloge qui ne recule pas. */
data class DriveFix(
    val at: LatLon,
    val accuracyM: Double = 10.0,
    val speedMps: Double? = null,
    val bearing: Double? = null,
    val elapsedMs: Long = 0,
)

/** Où l'on en est d'un trajet, après une mesure. */
data class Progress(
    /** Où l'on est sur le trajet, en mètres depuis le départ. */
    val alongM: Double,
    /** Où dessiner la voiture : posée sur la route tant qu'on la suit, là où elle est sinon. */
    val at: LatLon,
    val bearing: Double,
    /** Le tronçon à faire : celui où l'on est, ou le suivant quand son arrêt vient d'être atteint. */
    val leg: Int,
    /** La prochaine manœuvre (son rang dans le trajet) et à combien elle est ; sa suivante, si elle vient aussitôt. */
    val next: Int?,
    val nextM: Double,
    val then: Int?,
    /** Ce qui reste jusqu'au bout. */
    val leftM: Double,
    val leftS: Double,
    /** La route où l'on roule, telle que la dernière manœuvre l'a nommée. */
    val road: String,
    /** On roule dessus ; ni [on] ni [off] : on ne sait pas encore. */
    val on: Boolean = false,
    /** On a quitté le trajet : il en faut un autre. */
    val off: Boolean = false,
    /** L'arrêt qu'on vient d'atteindre (le rang de son tronçon), une seule fois. */
    val reached: Int? = null,
)

/**
 * Suivre un trajet (ADR 0383), mesure après mesure, sans Android ni réseau : où l'on est dessus, la prochaine manœuvre,
 * ce qui reste, l'arrêt atteint, et si on l'a quitté. Une mesure à côté ne suffit pas à le dire (un GPS saute) : il en
 * faut plusieurs de suite, et avoir roulé. [startM] : on reprend un trajet déjà commencé. Pas pour deux fils à la fois.
 *
 * **Un trajet repasse souvent au même endroit** (l'aller et le retour d'une étape, une bretelle en boucle). La place se
 * cherche donc près de là où l'on devrait en être, et jamais au-delà d'une étape qui n'est pas atteinte, ni avant une
 * étape faite : une place prise trop loin ferait sauter des consignes, et perdre l'étape.
 */
class Follower(val route: GuideRoute, startM: Double = 0.0) {
    private var alongM = startM
    /** On a rejoint le trajet ; à une étape on s'est garé quelque part : il se rejoint de nouveau. */
    private var joined = false
    private var reachedLeg = route.legEnds.indexOfLast { it <= startM }

    /** La dernière mesure posée sur le trajet : de là, on sait à peu près ce qu'on a roulé (au moins la ligne droite). */
    private var anchor: LatLon? = null

    // les mesures de suite hors du trajet, et d'où la première l'a quitté
    private var strays = 0
    private var strayFrom: LatLon? = null

    // d'où l'on n'a guère bougé, et depuis quand
    private var stillFrom: LatLon? = null
    private var stillMs = 0L

    /** Une mesure de plus ; trop vague pour dire quoi que ce soit (plus de 100 m) : comme si l'on n'avait pas bougé. */
    fun advance(fix: DriveFix): Progress {
        if (fix.accuracyM > VAGUE_M) return progress(null, fix, off = false, reached = null)
        val from = anchor ?: fix.at.also { anchor = it }
        val roved = Track.span(from, fix.at)
        val speed = fix.speedMps ?: 0.0
        val heading = fix.bearing?.takeIf { speed > HEADING_FROM_MPS }
        val tolerance = (fix.accuracyM * 1.5).coerceIn(NEAR_M, NEAR_MAX_M)
        val ahead = maxOf(WINDOW_M, speed * WINDOW_S, roved * 1.5)
        val leg = route.legAt(alongM)
        val endM = route.legEnds[leg]
        val doneM = if (reachedLeg >= 0) route.legEnds[reachedLeg] else 0.0
        val track = route.track
        var passed = false
        var found = track.project(fix.at, max(doneM, alongM - BACK_M), min(endM, alongM + ahead), heading, alongM + roved)
        if (found == null || found.offM > tolerance) {
            // coupé par un raccourci, ou un bout du trajet déjà fait : plus loin dans le même tronçon, sûr de lui
            track.project(fix.at, alongM, endM, heading)
                ?.takeIf { it.offM <= NEAR_M && heading != null && turnBetween(it.bearing, heading) < SAME_WAY_DEG }
                ?.let { found = it }
        }
        if ((found == null || found!!.offM > tolerance) && joined && leg < route.legEnds.lastIndex && roved >= endM - alongM) {
            // on a roulé jusqu'à l'étape et au-delà entre deux mesures (un tunnel, un GPS lent)
            track.project(fix.at, endM, endM + ahead, heading, alongM + roved)
                ?.takeIf { it.offM <= tolerance && heading != null && turnBetween(it.bearing, heading) < WRONG_WAY_DEG }
                ?.let {
                    found = it
                    passed = true
                }
        }
        val here = found
        val wrongWay = here != null && heading != null && speed > WRONG_WAY_FROM_MPS &&
            turnBetween(here.bearing, heading) > WRONG_WAY_DEG
        val on = here != null && here.offM <= tolerance && !wrongWay
        if (on) {
            joined = true
            strays = 0
            strayFrom = null
            anchor = fix.at
            // le bruit du GPS recule de quelques mètres : la distance affichée, elle, ne recule pas
            val back = alongM - here.alongM
            if (back !in 0.0..NOISE_M) alongM = here.alongM
        } else {
            if (strays == 0) strayFrom = fix.at
            strays++
        }
        val moved = strayFrom?.let { Track.span(it, fix.at) } ?: 0.0
        val far = here == null || here.offM > if (joined) tolerance else FAR_START_M
        val off = !on && (far || wrongWay) && strays >= STRAYS && moved > if (joined) STRAY_M else STRAY_START_M
        val reached = leg.takeIf { passed || atStop(leg, fix) }
        return progress(here.takeIf { on }, fix, off && reached == null, reached)
    }

    /** L'arrêt de [leg] est-il atteint : tout près de lui, ou garé un peu avant (on se gare où l'on peut) ? */
    private fun atStop(leg: Int, fix: DriveFix): Boolean {
        val still = stillMs(fix)
        if (leg <= reachedLeg || !joined) return false
        val leftM = route.legEnds[leg] - alongM
        if (leftM <= ARRIVED_M) return true
        // un feu rouge n'est pas une arrivée : la destination demande d'y rester plus longtemps qu'une étape
        if (still < if (leg == route.legEnds.lastIndex) PARKED_MS else PARKED_STOP_MS) return false
        // tout près à vol d'oiseau ne suffit pas : de l'autre côté d'une avenue, le demi-tour reste à faire
        return leftM <= PARKED_M || (leftM <= PARKED_LEFT_M && Track.span(fix.at, route.stops[leg].at) <= PARKED_NEAR_M)
    }

    /** Depuis combien de temps l'on n'a guère bougé. La vitesse seule ne le dit pas : il arrive qu'une mesure n'en ait pas. */
    private fun stillMs(fix: DriveFix): Long {
        val from = stillFrom
        if (from == null || (fix.speedMps ?: 0.0) >= SLOW_MPS || Track.span(from, fix.at) > STILL_M) {
            stillFrom = fix.at
            stillMs = fix.elapsedMs
        }
        return fix.elapsedMs - stillMs
    }

    private fun progress(here: Projection?, fix: DriveFix, off: Boolean, reached: Int?): Progress {
        val list = route.maneuvers
        // passée de quelques mètres, une manœuvre est faite ; le départ n'en est pas une
        var next = list.indexOfFirst { !it.starts && it.alongM >= alongM - DONE_M }.takeIf { it >= 0 }
        val nextM = next?.let { (list[it].alongM - alongM).coerceAtLeast(0.0) } ?: 0.0
        // dans le rond-point : encore lui, jusqu'à sa sortie
        if (next != null && list[next].kind == EXIT && next > 0 && list[next - 1].kind == ROUNDABOUT) next--
        val then = next?.let { n ->
            var k = n + 1
            if (list[n].kind == ROUNDABOUT && list.getOrNull(k)?.kind == EXIT) k++
            k.takeIf { it <= list.lastIndex && list[it].alongM - list[n].alongM < THEN_M && !list[it].starts }
        }
        if (reached != null) {
            reachedLeg = reached
            if (reached < route.legEnds.lastIndex) {
                alongM = max(alongM, route.legEnds[reached]) // l'étape est faite : le tronçon suivant commence
                joined = here != null && here.alongM >= route.legEnds[reached]
            }
        }
        return Progress(
            alongM = alongM,
            at = here?.at ?: fix.at,
            bearing = here?.bearing ?: fix.bearing ?: route.track.bearingAt(alongM),
            leg = route.legAt(alongM),
            next = next,
            nextM = nextM,
            then = then,
            leftM = (route.lengthM - alongM).coerceAtLeast(0.0),
            leftS = route.remainingS(alongM),
            road = list.lastOrNull { it.alongM <= alongM + DONE_M && it.step.roads.isNotEmpty() }?.step?.roads?.first().orEmpty(),
            on = here != null,
            off = off,
            reached = reached,
        )
    }

    companion object {
        const val ROUNDABOUT = "roundabout"
        const val EXIT = "roundabout_exit"

        /** Une mesure plus vague que cela ne dit rien d'une rue. */
        const val VAGUE_M = 100.0
        /** Sur le trajet : à moins de tant de lui, plus si le GPS est vague. */
        private const val NEAR_M = 35.0
        private const val NEAR_MAX_M = 80.0
        /** Où l'on cherche la suite : un peu derrière, et ce qu'on a pu faire depuis. */
        private const val BACK_M = 60.0
        private const val WINDOW_M = 400.0
        private const val WINDOW_S = 20.0
        private const val NOISE_M = 25.0
        /** Le cap d'une voiture presque arrêtée ne veut rien dire ; à contresens, il faut rouler pour de bon. */
        private const val HEADING_FROM_MPS = 2.0
        private const val WRONG_WAY_FROM_MPS = 4.0
        private const val WRONG_WAY_DEG = 120.0
        private const val SAME_WAY_DEG = 45.0
        /** Hors du trajet : tant de mesures de suite, et tant de mètres depuis la première. */
        private const val STRAYS = 4
        private const val STRAY_M = 30.0
        /** Au départ (un parking, une cour), on n'est pas encore sur le trajet : on laisse le temps de le rejoindre. */
        private const val FAR_START_M = 120.0
        private const val STRAY_START_M = 80.0
        private const val DONE_M = 8.0
        /** « Puis… » : la manœuvre d'après, si elle vient à moins de tant. */
        private const val THEN_M = 800.0
        /** Arrivé : tout près du bout. */
        private const val ARRIVED_M = 20.0
        /** Garé : à moins de tant du bout par la route, ou tout près de l'arrêt et presque au bout. */
        private const val PARKED_M = 50.0
        private const val PARKED_LEFT_M = 120.0
        private const val PARKED_NEAR_M = 35.0
        private const val PARKED_MS = 8_000L
        private const val PARKED_STOP_MS = 3_000L
        /** Ne pas bouger : rester dans tant de mètres, sans dépasser le pas. */
        private const val STILL_M = 15.0
        private const val SLOW_MPS = 1.5
    }
}
