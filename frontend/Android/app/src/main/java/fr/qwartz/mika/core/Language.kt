package fr.qwartz.mika.core

import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import java.util.Locale
import kotlin.system.exitProcess

/**
 * La langue de l'app : celle que l'installation a choisie (`MIKA_LANGUAGE`, ADR 0380 et 0381), dite par
 * `/auth/whoami`, jamais celle du téléphone. Avant la première connexion, on ne la sait pas encore : celle du téléphone
 * en tient lieu.
 *
 * Elle se lit une fois, avant tout le reste ([load], dès `attachBaseContext` de l'app) : beaucoup de libellés sont des
 * constantes, calculées au chargement de leur classe. Une autre langue apprise du serveur se retient, et l'app redémarre
 * d'elle-même ([learn]).
 *
 * Les textes : ceux d'Android dans `res/values/` (le français) et `res/values-en/` ; ceux du Kotlin en deux langues côte à
 * côte, par [either]. `TranslationsTest` garde les deux.
 */
object Language {
    const val FRENCH = "fr"
    const val ENGLISH = "en"
    private const val FILE = "language"
    private const val KEY = "installation"

    @Volatile
    var current: String = FRENCH
        private set

    val english: Boolean get() = current == ENGLISH

    /** Dates, nombres, pluriels : en anglais, ceux du Royaume-Uni, comme le serveur et le client web. */
    val locale: Locale get() = localeOf(current)

    /** Le mot de la langue de l'installation ; une langue que l'app n'a pas se lit en français. */
    fun known(code: String?): String = if (code?.trim()?.lowercase(Locale.ROOT) == ENGLISH) ENGLISH else FRENCH

    /** La langue d'avant toute connexion : le français pour un téléphone en français, l'anglais sinon. */
    fun guessed(phone: Locale): String = if (phone.language == FRENCH) FRENCH else ENGLISH

    fun load(context: Context) {
        val kept = context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(KEY, null)
        set(if (kept != null) known(kept) else guessed(context.resources.configuration.locales[0]))
    }

    internal fun set(code: String) {
        current = known(code)
        Locale.setDefault(locale)
    }

    /** Ce que le serveur dit de sa langue : retenu ; vrai si l'app en parlait une autre, et doit redémarrer. Un serveur
     *  d'avant ne la dit pas (`null`) : rien ne change. */
    fun learn(context: Context, said: String?): Boolean {
        if (said.isNullOrBlank()) return false
        val code = known(said)
        // pas retenue (un disque plein) : redémarrer la redemanderait sans fin
        val kept = context.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putString(KEY, code).commit()
        return kept && code != current
    }

    /** Ce que cette langue change à une configuration d'Android, et rien d'autre (`fontScale` nul : celui du téléphone). */
    fun override(): Configuration = Configuration().apply {
        fontScale = 0f
        setLocale(this@Language.locale)
    }

    /** Un contexte dont les textes sont dans cette langue (l'app, un service) ; une activité passe par [override]. */
    fun wrap(base: Context): Context = base.createConfigurationContext(override())

    /** Rouvre l'app dans la langue apprise : les constantes déjà calculées ne se refont pas. */
    fun restart(context: Context) {
        val open = context.packageManager.getLaunchIntentForPackage(context.packageName)?.component ?: return
        context.startActivity(Intent.makeRestartActivityTask(open))
        exitProcess(0)
    }

    private fun localeOf(code: String): Locale = if (code == ENGLISH) Locale.UK else Locale.FRANCE
}

/** Un texte du Kotlin, dans la langue de l'installation : `either("Réessayer", "Try again")`. */
fun either(french: String, english: String): String = if (Language.english) english else french

/** Une citation, à la façon de la langue : « Vitrine », “Vitrine”. */
fun quoted(text: String): String = either("« $text »", "“$text”")

/** Plusieurs ? En français, zéro est au singulier ; en anglais, tout sauf un est au pluriel. Ne sert qu'à accorder un mot :
 *  une vraie condition (« au moins deux points ») s'écrit `n > 1`. */
fun many(n: Long): Boolean = if (Language.english) n != 1L else n > 1L

fun many(n: Int): Boolean = many(n.toLong())

/** Un nombre décimal déjà écrit avec un point (« 4.8 »), avec le signe de la langue. */
fun decimal(text: String): String = if (Language.english) text else text.replace('.', ',')

/** Un nombre entier, ses milliers séparés : l'espace [space] en français, une virgule en anglais. */
fun thousands(n: Long, space: String): String {
    val digits = n.toString().removePrefix("-").reversed().chunked(3).joinToString(either(space, ",")).reversed()
    return if (n < 0) "-$digits" else digits
}

/** Une part, en pour cent : « 60 % », “60%”. */
fun percent(n: Long): String = either("$n %", "$n%")

fun percent(n: Int): String = percent(n.toLong())

/** Un poids en octets, sous un kibioctet : « 812 o », “812 B”. */
fun octets(n: Long): String = either("$n o", "$n B")

/** Un mot et ce qu'il annonce : « Étape : en cours », “Step: in progress”. */
fun labelled(label: String, text: String): String = either("$label : $text", "$label: $text")

/** Plusieurs propositions en une phrase, au point-virgule. */
fun clauses(parts: List<String>): String = parts.joinToString(either(" ; ", "; "))

/** Un mot mis au milieu d'une phrase : sans sa capitale, sauf un jour de la semaine anglais (“today”, “Monday 2 November”). */
fun inSentence(day: String): String =
    if (Language.english && DateNames.DAYS.any { day.startsWith(it) }) day else day.replaceFirstChar { it.lowercase() }
