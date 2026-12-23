package fr.qwartz.mika.data.guide

import fr.qwartz.mika.core.decimal
import fr.qwartz.mika.core.either
import java.util.Locale
import kotlin.math.max
import kotlin.math.roundToInt

/**
 * Ce que la voix dit, et quand (ADR 0383) : une manœuvre s'annonce de loin sur une voie rapide, puis de près, puis au
 * moment de la faire, chaque fois une seule fois ; deux manœuvres qui se suivent se disent ensemble (la phrase du
 * serveur les enchaîne : « Ensuite… »). Les phrases sont celles du serveur d'itinéraires, dans la langue de
 * l'installation ; les distances sont dites d'ici. Un `Herald` par trajet.
 */
class Herald(private val route: GuideRoute) {
    /** Les étapes déjà dites de chaque manœuvre. */
    private val told = HashMap<Int, Stage>()
    private val carried = HashSet<Int>()

    private enum class Stage { FAR, NEAR, NOW }

    /** Au départ : la première consigne. */
    fun opening(): String = route.maneuvers.firstOrNull()?.takeIf { it.starts }?.step?.let { it.say.ifBlank { it.text } }.orEmpty()

    /** Ce qu'il y a à dire à ce point du trajet ; rien : `null`. */
    fun next(progress: Progress, speedMps: Double): String? {
        val n = progress.next ?: return null
        val m = route.maneuvers[n]
        val d = progress.nextM
        val nowM = if (m.arrives) ARRIVE_M else max(NOW_M, speedMps * NOW_S).coerceAtMost(NOW_MAX_M)
        val (nearM, farM) = when {
            speedMps >= FAST_MPS -> 800.0 to 2_000.0
            speedMps >= ROAD_MPS -> 400.0 to 1_000.0
            else -> 200.0 to 0.0
        }
        val stage = when {
            d <= nowM -> Stage.NOW
            d <= nearM -> Stage.NEAR
            d <= farM -> Stage.FAR
            else -> null
        }
        val before = told[n]
        if (stage == null) {
            // une longue ligne droite : dire qu'il n'y a rien à faire
            if (before == null && d >= LONG_M && carried.add(n)) return either("Continuez pendant ${spoken(d)}.", "Continue for ${spoken(d)}.")
            return null
        }
        if (before != null && before >= stage) return null
        if (stage != Stage.NOW) {
            // elle vient aussitôt après la précédente, dont la phrase l'a déjà annoncée
            val gap = m.alongM - (route.maneuvers.getOrNull(n - 1)?.takeIf { !it.starts }?.alongM ?: -LONG_M)
            if (gap <= CHAINED_M) return null
            // presque à l'étape suivante : elle seule se dit, pas deux phrases qui se courent après
            if (d <= (if (stage == Stage.FAR) nearM else nowM) * 1.25) return null
        }
        told[n] = stage
        if (stage == Stage.NOW) return atOnce(m)
        val step = m.step
        val what = stopName(m)?.let { either("étape : $it.", "your stop: $it.") }
            ?: step.alert.ifBlank { step.say }.ifBlank { step.text }.ifBlank { return null }
        return either("Dans ${spoken(d)}, ", "In ${spoken(d)}, ") + what.replaceFirstChar { it.lowercase() }
    }

    /** Arrivé avant que la voix l'ait dit (garé un peu avant) : elle le dit quand même ; déjà dit : `null`. */
    fun arrived(leg: Int): String? {
        val n = route.maneuvers.indexOfFirst { it.arrives && it.leg == leg }
        if (n < 0 || told[n] == Stage.NOW) return null
        told[n] = Stage.NOW
        return atOnce(route.maneuvers[n])
    }

    private fun atOnce(m: GuideManeuver): String? =
        stopName(m)?.let { either("Vous arrivez à votre étape : $it.", "You are arriving at your stop: $it.") }
            ?: m.step.say.ifBlank { m.step.text }.ifBlank { null }

    /** Le nom d'une étape où l'on arrive ; la dernière est la destination, que le serveur annonce lui-même. */
    private fun stopName(m: GuideManeuver): String? =
        if (m.arrives && m.leg < route.stops.lastIndex) route.stops[m.leg].name.ifBlank { null } else null

    companion object {
        private const val FAST_MPS = 24.0
        private const val ROAD_MPS = 15.0
        private const val NOW_M = 35.0
        private const val NOW_S = 6.0
        private const val NOW_MAX_M = 220.0
        private const val ARRIVE_M = 35.0
        private const val CHAINED_M = 120.0
        private const val LONG_M = 5_000.0

        /** Une distance comme on la dit : « 300 mètres », « 1,5 kilomètre », « 12 kilomètres ». */
        fun spoken(meters: Double): String {
            if (meters < 950) {
                val step = if (meters < 450) 50 else 100
                val m = max(50, (meters / step).roundToInt() * step)
                return either("$m mètres", "$m metres")
            }
            if (meters < 9_750) {
                val half = (meters / 500).roundToInt() / 2.0
                val text = decimal(String.format(Locale.ROOT, "%.1f", half).removeSuffix(".0"))
                return either("$text ${if (half < 2) "kilomètre" else "kilomètres"}", "$text ${if (half == 1.0) "kilometre" else "kilometres"}")
            }
            val km = (meters / 1000).roundToInt()
            return either("$km kilomètres", "$km kilometres")
        }
    }
}
