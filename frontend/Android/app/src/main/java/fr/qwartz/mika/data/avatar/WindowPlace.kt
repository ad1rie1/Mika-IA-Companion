package fr.qwartz.mika.data.avatar

/**
 * Où se tient sa fenêtre dans le chat (ADR 0340) : son coin, sa taille, et si elle est rangée contre le bord. Retenue
 * sur le téléphone, d'une ouverture à l'autre.
 */
data class WindowPlace(
    val corner: Corner = Corner.TOP_RIGHT,
    val large: Boolean = false,
    val tucked: Boolean = false,
) {
    /** Les coins de l'écran tel qu'on le voit (on la glisse à la main : ni début ni fin de ligne). */
    enum class Corner(val top: Boolean, val right: Boolean) {
        TOP_LEFT(true, false),
        TOP_RIGHT(true, true),
        BOTTOM_LEFT(false, false),
        BOTTOM_RIGHT(false, true),
        ;

        companion object {
            fun of(top: Boolean, right: Boolean): Corner = entries.first { it.top == top && it.right == right }
        }
    }
}
