package fr.qwartz.mika.data.guide

import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.validPoint
import java.net.URLDecoder

/** Où une autre appli, ou l'assistant de la voiture, demande d'aller : un point (et son nom), ou un texte à chercher. */
data class GeoTarget(val at: LatLon?, val text: String) {
    companion object {
        private val PAIR = Regex("""^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*(?:\((.*)\))?\s*$""")

        /** `geo:45.9,6.1`, `geo:0,0?q=45.9,6.1(Gare)`, `geo:0,0?q=12 rue Royale`, `google.navigation:q=…` ; sinon `null`. */
        fun parse(uri: String?): GeoTarget? {
            val text = uri?.trim().orEmpty()
            val scheme = text.substringBefore(':').lowercase()
            if (scheme != "geo" && scheme != "google.navigation") return null
            val rest = text.substringAfter(':').removePrefix("//")
            val head = if (scheme == "geo") rest.substringBefore('?').substringBefore(';') else ""
            val query = if (scheme == "geo") rest.substringAfter('?', "") else rest.substringAfter('?', rest)
            val asked = query.split('&').firstOrNull { it.startsWith("q=") }?.removePrefix("q=")?.let(::decoded)?.trim().orEmpty()
            // ce qui est demandé en toutes lettres passe devant le point du début, qui n'est souvent que « près d'ici »
            if (asked.isNotEmpty()) return point(asked) ?: GeoTarget(null, asked.take(TEXT_MAX))
            return point(head)?.takeIf { it.at != LatLon(0.0, 0.0) }
        }

        private fun point(text: String): GeoTarget? {
            val (lat, lon, name) = PAIR.matchEntire(text)?.destructured ?: return null
            val at = LatLon(lat.toDouble(), lon.toDouble())
            return if (validPoint(at.lat, at.lon)) GeoTarget(at, name.trim().take(TEXT_MAX)) else null
        }

        private fun decoded(text: String): String = try {
            URLDecoder.decode(text, "UTF-8")
        } catch (_: IllegalArgumentException) {
            text
        }

        private const val TEXT_MAX = 120
    }
}
