package fr.qwartz.mika.core

/**
 * Les noms des jours (du lundi au dimanche) et des mois, dans la langue de l'installation ([Language]). L'anglais est celui
 * du Royaume-Uni : comme en français, le jour se dit avant le mois (« 12 mars », « 12 March »).
 */
object DateNames {
    val DAYS = words("lundi mardi mercredi jeudi vendredi samedi dimanche", "Monday Tuesday Wednesday Thursday Friday Saturday Sunday")
    val DAYS_SHORT = words("lun. mar. mer. jeu. ven. sam. dim.", "Mon Tue Wed Thu Fri Sat Sun")

    /** En tête d'une colonne étroite. */
    val DAY_LETTERS = words("L M M J V S D", "M T W T F S S")
    val MONTHS = words(
        "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
        "January February March April May June July August September October November December",
    )
    val MONTHS_SHORT = words(
        "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.",
        "Jan Feb Mar Apr May Jun Jul Aug Sept Oct Nov Dec",
    )

    /** Le jour du mois : « 1er » le premier, en français seulement. */
    fun number(day: Int): String = if (day == 1) either("1er", "1") else day.toString()

    private fun words(french: String, english: String): List<String> = either(french, english).split(' ')
}
