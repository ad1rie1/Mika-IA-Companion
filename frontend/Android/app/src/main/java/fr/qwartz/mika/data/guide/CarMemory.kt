package fr.qwartz.mika.data.guide

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.data.db.Kv
import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.builtins.ListSerializer

/** Un endroit choisi dans la voiture, et quand (heure murale, ms). */
@Serializable
data class Recent(val stop: GuideStop, val at: Long)

/** Un arrêt d'un voyage où l'on est passé, et quand. */
@Serializable
data class Passed(val trip: String, val stop: String, val at: Long)

/**
 * Ce que la voiture retient, sur ce téléphone seulement (ADR 0383) : les derniers endroits choisis, qu'on retrouve sans
 * clavier, et les arrêts déjà passés d'un voyage. Dans la table `kv`, vidée à la déconnexion. Rien n'en part.
 */
class CarMemory(private val get: suspend (String) -> String?, private val put: suspend (String, String?) -> Unit, private val now: () -> Long) {
    suspend fun recents(): List<Recent> = read(Kv.CAR_RECENTS, Recent.serializer())

    /** Un endroit choisi : le premier de la liste ; le même endroit n'y est qu'une fois. */
    suspend fun chose(stop: GuideStop) {
        val kept = recents().filter { Track.span(it.stop.at, stop.at) > SAME_M }
        write(Kv.CAR_RECENTS, Recent.serializer(), (listOf(Recent(stop, now())) + kept).take(RECENTS_MAX))
    }

    /** Les arrêts de ce voyage où l'on est passé, ces derniers temps. */
    suspend fun passed(trip: String): Set<String> =
        read(Kv.CAR_PASSED, Passed.serializer()).filter { it.trip == trip && it.at > now() - PASSED_MS }.map { it.stop }.toSet()

    suspend fun passedBy(stop: GuideStop) {
        if (stop.trip.isEmpty() || stop.stop.isEmpty()) return
        val kept = read(Kv.CAR_PASSED, Passed.serializer()).filter { it.at > now() - PASSED_MS && (it.trip != stop.trip || it.stop != stop.stop) }
        write(Kv.CAR_PASSED, Passed.serializer(), (kept + Passed(stop.trip, stop.stop, now())).takeLast(PASSED_MAX))
    }

    private suspend fun <T> read(key: String, one: KSerializer<T>): List<T> = try {
        get(key)?.let { MikaJson.decodeFromString(ListSerializer(one), it) }.orEmpty()
    } catch (_: SerializationException) {
        emptyList() // écrit par une autre version : on repart de rien
    }

    private suspend fun <T> write(key: String, one: KSerializer<T>, list: List<T>) = put(key, MikaJson.encodeToString(ListSerializer(one), list))

    private companion object {
        const val RECENTS_MAX = 12
        const val SAME_M = 40.0
        const val PASSED_MAX = 200
        const val PASSED_MS = 30L * 24 * 3_600_000
    }
}
