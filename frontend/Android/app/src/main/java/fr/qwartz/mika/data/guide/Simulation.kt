package fr.qwartz.mika.data.guide

import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlin.math.min

/**
 * Un trajet joué sans rouler (ADR 0383) : une mesure par seconde le long du tracé, à la vitesse que le serveur prévoit,
 * ralentie aux manœuvres. Google s'en sert pour examiner un GPS sans voiture ; nous aussi.
 */
object Simulation {
    const val EVERY_MS = 1_000L
    private const val TURN_MPS = 7.0
    private const val BRAKE_MPS2 = 1.2

    fun along(route: GuideRoute, fromM: Double = 0.0): Flow<DriveFix> = flow {
        var at = fromM
        var ms = 0L
        while (at < route.lengthM) {
            val speed = speedAt(route, at)
            emit(DriveFix(route.track.pointAt(at), accuracyM = 4.0, speedMps = speed, bearing = route.track.bearingAt(at), elapsedMs = ms))
            delay(EVERY_MS)
            ms += EVERY_MS
            at += speed
        }
        emit(DriveFix(route.track.pointAt(route.lengthM), accuracyM = 4.0, speedMps = 0.0, elapsedMs = ms))
    }

    /** La vitesse à [alongM] mètres du départ, en m/s : celle du serveur, et de quoi prendre la manœuvre d'après. */
    fun speedAt(route: GuideRoute, alongM: Double): Double {
        val i = route.maneuvers.indexOfLast { it.alongM <= alongM }.coerceAtLeast(0)
        val here = route.maneuvers.getOrNull(i) ?: return TURN_MPS
        val cruise = if (here.step.durationS > 0) here.step.distanceM / here.step.durationS else TURN_MPS
        val next = route.maneuvers.getOrNull(i + 1) ?: return cruise.coerceIn(2.0, 38.0)
        val braking = kotlin.math.sqrt(TURN_MPS * TURN_MPS + 2 * BRAKE_MPS2 * (next.alongM - alongM).coerceAtLeast(0.0))
        return min(cruise, braking).coerceIn(2.0, 38.0)
    }
}
