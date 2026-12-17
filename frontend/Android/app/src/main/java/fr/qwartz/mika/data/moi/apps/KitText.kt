package fr.qwartz.mika.data.moi.apps

import fr.qwartz.mika.core.DateNames
import fr.qwartz.mika.core.either
import java.math.BigDecimal
import java.math.RoundingMode
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToLong

/*
 * Ce que le kit écrit et mesure (ADR 0322), comme le rendu du web (`frontend/Web/maquette/ecrans/apps-kit.js`) : les
 * nombres à la façon de la langue, les instants (« il y a 3 min »), le Markdown réduit, les initiales, le mois d'un calendrier,
 * les bornes et les axes d'une courbe. Pur, testé sur la JVM ; l'écran ne fait que dessiner.
 */
object KitText {
    private val MONTHS = DateNames.MONTHS_SHORT
    private val MONTHS_LONG = DateNames.MONTHS

    /** L'espace fine insécable qui groupe les milliers en français. */
    const val THIN = ' '

    // ── Les nombres ─────────────────────────────────────────────────────

    /** Un nombre à la façon de la langue, deux décimales au plus : « 1 234 567,89 », « 2,5 », « -3 » ; “1,234,567.89”. */
    fun number(n: Double): String {
        if (!n.isFinite()) return n.toString()
        val rounded = BigDecimal(n.toString()).setScale(2, RoundingMode.HALF_UP).stripTrailingZeros()
        val negative = rounded.signum() < 0
        val plain = rounded.abs().toPlainString()
        val dot = plain.indexOf('.')
        val whole = if (dot < 0) plain else plain.substring(0, dot)
        val fraction = if (dot < 0) "" else plain.substring(dot + 1)
        val grouped = whole.reversed().chunked(3).joinToString(either(THIN.toString(), ",")).reversed()
        return (if (negative) "-" else "") + grouped + (if (fraction.isNotEmpty()) either(",", ".") + fraction else "")
    }

    /** Une valeur de chiffre (`stats`) : un nombre à la française, un texte tel quel. */
    fun shown(s: Scalar): String = s.number?.let { number(it) } ?: s.raw

    // ── Les instants ────────────────────────────────────────────────────

    /**
     * Un instant ([at], en ms) : depuis quand (« à l'instant », « il y a 5 min », « il y a 3 h », « il y a 2 j »), puis
     * la date au-delà d'une semaine (« 28 nov. ») ; un instant à venir, ou [relative] faux : la date et l'heure
     * (« 29 nov., 08:30 »).
     */
    fun whenText(at: Long, now: Long, relative: Boolean = true, zone: ZoneId = ZoneId.systemDefault()): String {
        val t = Instant.ofEpochMilli(at).atZone(zone)
        val day = "${t.dayOfMonth} ${MONTHS[t.monthValue - 1]}"
        val stamp = "$day, ${"%02d".format(t.hour)}:${"%02d".format(t.minute)}"
        if (!relative) return stamp
        val ms = now - at
        if (ms < -60_000) return stamp
        val minutes = Math.round(ms / 60_000.0)
        return when {
            minutes < 1 -> either("à l'instant", "just now")
            minutes < 60 -> either("il y a $minutes min", "$minutes min ago")
            minutes < 60 * 24 -> either("il y a ${Math.round(minutes / 60.0)} h", "${Math.round(minutes / 60.0)} h ago")
            minutes < 60 * 24 * 7 -> either("il y a ${Math.round(minutes / 1440.0)} j", "${Math.round(minutes / 1440.0)} d ago")
            else -> day
        }
    }

    // ── Les initiales ───────────────────────────────────────────────────

    /** Les initiales d'un nom (deux au plus, comme le web : « Julien Roux » → « JR »). */
    fun initials(name: String): String =
        name.split(Regex("""[\s.-]+""")).filter { it.isNotEmpty() }.take(2).joinToString("") {
            it.substring(0, it.offsetByCodePoints(0, 1)).uppercase()
        }

    /** La teinte d'un rond d'initiales (0 à 5), la même que sur le web pour le même nom. */
    fun avatarHue(name: String): Int {
        var x = 0L
        var i = 0
        while (i < name.length) {
            x = (x * 31 + name[i].code) and 0xFFFFFFFFL
            i = name.offsetByCodePoints(i, 1)
        }
        return (x % 6).toInt()
    }

    // ── Le Markdown réduit ──────────────────────────────────────────────

    /** Un morceau de texte et sa forme : gras, italique, code, lien (une adresse http(s)). */
    data class Span(val text: String, val bold: Boolean = false, val italic: Boolean = false, val code: Boolean = false, val url: String = "")

    /** Un paragraphe, ou une liste à tirets (un élément par ligne). */
    sealed interface Md {
        data class Para(val spans: List<Span>) : Md
        data class Bullets(val items: List<List<Span>>) : Md
    }

    private val BULLET = Regex("""^\s*[-•]\s+(.*)$""")
    private val INLINE = Regex("""\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)]\((https?://[^\s)]+)\)|(?<![*])\*([^*]+)\*""")

    /** Un texte du kit : gras (`**`), italique (`*`), code (`` ` ``), lien `[texte](https://…)`, listes à tirets.
     *  Rien d'autre n'est interprété ; une ligne vide sépare deux paragraphes, comme sur le web. */
    fun markdown(src: String): List<Md> {
        val out = mutableListOf<Md>()
        var bullets: MutableList<List<Span>>? = null
        for (line in src.split('\n')) {
            val m = BULLET.find(line)
            if (m != null) {
                (bullets ?: mutableListOf<List<Span>>().also { bullets = it }).add(inline(m.groupValues[1]))
                continue
            }
            bullets?.let { out += Md.Bullets(it); bullets = null }
            if (line.isNotBlank()) out += Md.Para(inline(line))
        }
        bullets?.let { out += Md.Bullets(it) }
        return out
    }

    fun inline(text: String): List<Span> {
        val out = mutableListOf<Span>()
        var at = 0
        for (m in INLINE.findAll(text)) {
            if (m.range.first > at) out += Span(text.substring(at, m.range.first))
            val g = m.groups
            out += when {
                g[1] != null -> Span(g[1]!!.value, bold = true)
                g[2] != null -> Span(g[2]!!.value, code = true)
                g[3] != null -> Span(g[3]!!.value, url = g[4]!!.value)
                else -> Span(g[5]!!.value, italic = true)
            }
            at = m.range.last + 1
        }
        if (at < text.length) out += Span(text.substring(at))
        return out
    }

    // ── Le calendrier ───────────────────────────────────────────────────

    /** Un mois `AAAA-MM` : combien de cases vides avant le 1er (la semaine commence le lundi), combien de jours, son
     *  nom (« Novembre 2026 ») ; `null` s'il ne se lit pas. */
    data class Month(val blanks: Int, val days: Int, val name: String)

    fun month(month: String): Month? {
        val m = Regex("""^(\d{4})-(\d{2})$""").find(month) ?: return null
        val y = m.groupValues[1].toInt()
        val mo = m.groupValues[2].toInt()
        if (mo !in 1..12) return null
        val first = LocalDate.of(y, mo, 1)
        val name = MONTHS_LONG[mo - 1].replaceFirstChar { it.uppercase() } + " " + y
        return Month(first.dayOfWeek.value - 1, first.lengthOfMonth(), name)
    }

    /** La clé d'un jour du mois (`2026-11-05`). */
    fun dayKey(month: String, day: Int): String = "$month-${"%02d".format(day)}"

    // ── Les courbes ─────────────────────────────────────────────────────

    /** Les bornes de l'axe vertical : celles que l'app donne ([y]), sinon arrondies au demi-ordre de grandeur, le zéro
     *  compris sauf si [zero] est faux. */
    fun bounds(values: List<Double>, zero: Boolean?, y: List<Double>): Pair<Double, Double> {
        if (y.size == 2) return y[0] to y[1]
        if (values.isEmpty()) return 0.0 to 1.0
        var lo = values.min()
        var hi = values.max()
        if (zero != false) lo = min(0.0, lo)
        if (hi == lo) hi = lo + 1
        val step = 10.0.pow(floor(log10(hi - lo))) / 2
        return floor(lo / step) * step to ceil(hi / step) * step
    }

    /** Les sommes de chaque colonne d'une courbe empilée. */
    fun sums(series: List<Series>): List<Double> {
        val n = series.maxOfOrNull { it.values.size } ?: 0
        return List(n) { i -> series.sumOf { it.values.getOrElse(i) { 0.0 } } }
    }

    /** Les abscisses qu'on écrit : une sur [step] (huit au plus), et la dernière. */
    fun xShown(labels: List<String>): List<Int> {
        if (labels.isEmpty()) return emptyList()
        val step = max(1, ceil(labels.size / 8.0).toInt())
        return labels.indices.filter { it % step == 0 || it == labels.lastIndex }
    }

    /** Une valeur d'axe et son unité (« 15 °C »). */
    fun axis(v: Double, unit: String): String = number(v) + if (unit.isNotEmpty()) " $unit" else ""

    /** La part d'une valeur dans un total, en pour cent arrondi. */
    fun percent(v: Double, total: Double): Long = if (total == 0.0) 0 else (v / total * 100).roundToLong()

    /** Une avancée de 0 à 1 (`value / max`, `max` 1 par défaut). */
    fun ratio(value: Double, max: Double?): Double {
        val m = if (max == null || max == 0.0) 1.0 else max
        return (value / m).coerceIn(0.0, 1.0)
    }
}
