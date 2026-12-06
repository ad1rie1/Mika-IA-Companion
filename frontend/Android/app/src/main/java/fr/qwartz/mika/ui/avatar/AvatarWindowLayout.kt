package fr.qwartz.mika.ui.avatar

import fr.qwartz.mika.data.avatar.WindowPlace
import kotlin.math.max
import kotlin.math.min

/**
 * La géométrie de sa fenêtre dans le chat (ADR 0340), en dp et sans Compose : sa taille, sa place dans la zone du fil,
 * où elle va quand on la lâche, ce que fait un toucher. La zone est celle du fil, entre la barre du haut et ce qui
 * attend au-dessus du champ ; l'origine est son coin en haut à gauche.
 */
object AvatarWindowLayout {
    /** Grande, sa tête et ses épaules ; petite, de quoi la voir sans cacher le fil. Le même rapport (3:4) pour les deux. */
    const val LARGE_WIDTH = 212f
    const val LARGE_HEIGHT = 284f
    const val SMALL_WIDTH = 112f

    /** Ce qui la sépare des bords de la zone, sur les côtés puis en haut et en bas. */
    const val MARGIN_X = 12f
    const val MARGIN_Y = 10f

    /** Rangée, ce qui dépasse encore du bord : de quoi la reprendre au doigt. */
    const val TAB = 30f

    /** Lâchée avec son centre à moins de ça d'un bord (son élan compris), elle s'y range. */
    const val TUCK_REACH = 36f

    /** Le temps d'élan qu'on prête à un lancer : la vitesse au lâcher, sur ce temps, s'ajoute à sa place. */
    const val FLING_SECONDS = 0.08f

    /** Quand la place manque (le clavier ouvert), elle rapetisse, jusque-là au plus. */
    const val MIN_SCALE = 0.5f

    /** Sa hauteur pour une largeur donnée. */
    fun height(width: Float): Float = width * LARGE_HEIGHT / LARGE_WIDTH

    /** Sa largeur dans une zone de [zoneWidth] × [zoneHeight] : celle de sa taille, réduite si elle n'y tient pas. */
    fun width(large: Boolean, zoneWidth: Float, zoneHeight: Float): Float {
        val w = if (large) LARGE_WIDTH else SMALL_WIDTH
        val fit = min((zoneWidth - 2 * MARGIN_X) / w, (zoneHeight - 2 * MARGIN_Y) / height(w))
        return w * min(1f, fit).coerceAtLeast(MIN_SCALE)
    }

    /** Son coin en haut à gauche, pour une place et une largeur : dans son coin, ou rangée contre son bord. */
    fun offset(place: WindowPlace, width: Float, zoneWidth: Float, zoneHeight: Float): Pair<Float, Float> {
        val right = place.corner.right
        val x = when {
            place.tucked -> if (right) zoneWidth - TAB else TAB - width
            right -> zoneWidth - MARGIN_X - width
            else -> MARGIN_X
        }
        val y = if (place.corner.top) MARGIN_Y else zoneHeight - MARGIN_Y - height(width)
        return x to max(0f, y)
    }

    /**
     * Où elle peut aller sous le doigt : dans la hauteur de la zone, et jamais tout à fait hors de sa largeur (on doit
     * pouvoir la pousser au-delà du bord pour l'y ranger).
     */
    fun drag(x: Float, y: Float, width: Float, zoneWidth: Float, zoneHeight: Float): Pair<Float, Float> =
        x.coerceIn(TAB - width, zoneWidth - TAB) to y.coerceIn(0f, max(0f, zoneHeight - height(width)))

    /**
     * Lâchée là ([x], [y] : son coin en haut à gauche ; [vx], [vy] : sa vitesse, en dp/s) : le coin le plus proche, ou
     * rangée si on l'a poussée contre un bord. Rangée, elle redevient petite.
     */
    fun settle(
        place: WindowPlace,
        x: Float,
        y: Float,
        width: Float,
        vx: Float,
        vy: Float,
        zoneWidth: Float,
        zoneHeight: Float,
    ): WindowPlace {
        val cx = x + width / 2 + vx * FLING_SECONDS
        val cy = y + height(width) / 2 + vy * FLING_SECONDS
        val tucked = cx < TUCK_REACH || cx > zoneWidth - TUCK_REACH
        return WindowPlace(
            corner = WindowPlace.Corner.of(top = cy < zoneHeight / 2, right = cx > zoneWidth / 2),
            large = place.large && !tucked,
            tucked = tucked,
        )
    }

    /** Un toucher : rangée, elle revient ; sinon elle s'agrandit ou rapetisse. */
    fun tap(place: WindowPlace): WindowPlace =
        if (place.tucked) place.copy(tucked = false) else place.copy(large = !place.large)
}
