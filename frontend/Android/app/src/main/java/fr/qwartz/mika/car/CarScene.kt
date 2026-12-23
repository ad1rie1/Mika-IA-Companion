package fr.qwartz.mika.car

import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SceneLine
import fr.qwartz.mika.data.moi.carte.ScenePin
import kotlin.math.ln

/*
 * Ce que montre la carte de la voiture (ADR 0383), sans MapLibre ni Android : ce qu'un écran y pose, la voiture, et
 * comment la caméra la suit. Le gabarit (les listes, les boutons, les manœuvres) est à l'hôte ; la carte est à nous.
 */

/** Ce que la caméra tient : tout ce que l'écran a posé, l'endroit où l'on est (de loin, de près), ou la voiture qui roule. */
enum class CarView { FIT, HERE, NEAR, FOLLOW }

/** Ce qu'un écran pose sur la carte. [old] : un trajet qu'on vient de quitter, en gris ; [driving] : le fond pour conduire. */
data class CarScene(
    val pins: List<ScenePin> = emptyList(),
    val lines: List<SceneLine> = emptyList(),
    val old: List<LatLon> = emptyList(),
    val view: CarView = CarView.FIT,
    val driving: Boolean = false,
)

/** La voiture : où elle est, son cap (`null` : on ne le sait pas), sa vitesse, la limitation et la rue si on les sait. */
data class CarPuck(
    val at: LatLon,
    val bearing: Double? = null,
    val speedKmh: Int? = null,
    val limitKmh: Int? = null,
    val road: String = "",
    /** Ce qu'on vient de parcourir du trajet : il s'efface derrière la voiture. */
    val done: List<LatLon> = emptyList(),
)

/** Ce que l'hôte laisse voir de la carte, en pixels ; ses listes et ses boutons couvrent le reste. */
data class CarArea(val left: Int, val top: Int, val right: Int, val bottom: Int) {
    val width: Int get() = right - left
    val height: Int get() = bottom - top
    val centerX: Int get() = (left + right) / 2

    /** Où se pose la voiture qu'on suit : au milieu, plutôt bas, pour voir la route qui vient. */
    val anchorY: Int get() = top + (height * ANCHOR).toInt()

    /** Une part trop petite pour y cadrer quoi que ce soit (l'hôte en envoie une vide entre deux écrans). */
    fun usable(minPx: Int): Boolean = width >= minPx && height >= minPx

    private companion object {
        const val ANCHOR = 0.7
    }
}

/** Le zoom et l'inclinaison de la carte qui suit la voiture : plus elle va vite, plus on voit loin ; près d'une manœuvre, de près. */
object DriveCamera {
    const val TILT = 52.0
    private const val NEAREST = 17.2
    private const val FARTHEST = 14.4
    private const val SLOW_KMH = 25.0
    private const val FAST_KMH = 130.0

    fun zoom(speedKmh: Double, toManeuverM: Double?): Double {
        val v = speedKmh.coerceIn(SLOW_KMH, FAST_KMH)
        val far = NEAREST - (NEAREST - FARTHEST) * (ln(v / SLOW_KMH) / ln(FAST_KMH / SLOW_KMH))
        // une manœuvre approche : elle tient à l'écran, et l'on s'en rapproche avec elle
        val near = toManeuverM?.takeIf { it < CLOSE_M }?.let { far + (NEAREST - far) * (1 - it / CLOSE_M) * CLOSE_SHARE }
        return near ?: far
    }

    private const val CLOSE_M = 400.0
    private const val CLOSE_SHARE = 0.8
}
