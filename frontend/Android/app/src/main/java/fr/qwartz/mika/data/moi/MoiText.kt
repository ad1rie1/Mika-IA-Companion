package fr.qwartz.mika.data.moi

import fr.qwartz.mika.core.DateNames
import fr.qwartz.mika.core.either
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.util.Locale

/*
 * Ce que les domaines de l'API par personne écrivent d'un instant et d'une personne : en français, comme le client web
 * (`frontend/Web/src/screens/chat/markup.ts`, `shell/dom.ts`), pur et testé sur la JVM.
 */

object MoiDates {
    private val WEEKDAYS = DateNames.DAYS_SHORT
    private val MONTHS = DateNames.MONTHS_SHORT
    private val MONTH_NAMES = DateNames.MONTHS.map { it.replaceFirstChar(Char::uppercase) }

    private fun day(ms: Long, zone: ZoneId): LocalDate = Instant.ofEpochMilli(ms).atZone(zone).toLocalDate()

    /** Combien de jours avant aujourd'hui (0 : aujourd'hui ; négatif : demain ou plus tard). */
    private fun daysAgo(ms: Long, now: Long, zone: ZoneId): Long = ChronoUnit.DAYS.between(day(ms, zone), day(now, zone))

    /** « 14:05 ». */
    fun clock(ms: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return ""
        val t = Instant.ofEpochMilli(ms).atZone(zone)
        return String.format(Locale.ROOT, "%02d:%02d", t.hour, t.minute)
    }

    /** Quand, en court, comme une liste de messagerie : « 13:31 », « hier », « lun. », « 28 oct. », « 28 oct. 2025 ». */
    fun short(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return ""
        val days = daysAgo(ms, now, zone)
        if (days <= 0) return clock(ms, zone)
        if (days == 1L) return either("hier", "yesterday")
        val d = day(ms, zone)
        if (days < 7) return WEEKDAYS[d.dayOfWeek.value - 1]
        val label = "${d.dayOfMonth} ${MONTHS[d.monthValue - 1]}"
        return if (d.year == day(now, zone).year) label else "$label ${d.year}"
    }

    /** « aujourd'hui 14:05 », « hier 21:41 », « lun. 08:12 », « 28 oct. 13:31 ». */
    fun dayAndClock(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val d = short(ms, now, zone)
        if (d.isEmpty()) return ""
        val time = clock(ms, zone)
        return if (d == time) either("aujourd'hui $time", "today $time") else "$d $time"
    }

    private val DAY_NAMES = DateNames.DAYS
    private val MONTHS_LONG = DateNames.MONTHS

    /** Le repère de jour d'un fil : « Aujourd'hui », « Hier », sinon « lundi 2 novembre » (l'année si ce n'est pas
     *  celle-ci, « 1er » le premier). */
    fun dayLabel(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val d = day(ms, zone)
        val today = day(now, zone)
        if (d == today) return either("Aujourd'hui", "Today")
        if (d == today.minusDays(1)) return either("Hier", "Yesterday")
        val n = DateNames.number(d.dayOfMonth)
        val label = "${DAY_NAMES[d.dayOfWeek.value - 1]} $n ${MONTHS_LONG[d.monthValue - 1]}"
        return if (d.year == today.year) label else "$label ${d.year}"
    }

    /** Le groupe d'une ligne dans la liste : « Aujourd'hui », « Hier », « Cette semaine », puis le mois (et l'année si
     *  ce n'est pas celle-ci). Un instant inconnu : « Plus ancien ». */
    fun group(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return either("Plus ancien", "Older")
        val days = daysAgo(ms, now, zone)
        return when {
            days <= 0 -> either("Aujourd'hui", "Today")
            days == 1L -> either("Hier", "Yesterday")
            days < 7 -> either("Cette semaine", "This week")
            else -> {
                val d = day(ms, zone)
                val month = MONTH_NAMES[d.monthValue - 1]
                if (d.year == day(now, zone).year) month else "$month ${d.year}"
            }
        }
    }
}

/** Les initiales d'un nom : « Claire Dubois » → « CD », « noreply@x.fr » → « NF » ; « ? » sans lettre. */
fun initials(name: String): String {
    val cleaned = name.replace(Regex("""[^\p{L}\p{N}\s._-]"""), "")
    val words = cleaned.split(Regex("""[\s._-]+""")).filter { it.isNotEmpty() }.take(2)
    return words.joinToString("") { it.substring(0, it.offsetByCodePoints(0, 1)).uppercase() }.ifEmpty { "?" }
}

/** Une teinte d'avatar stable (0 à 7) pour un nom, la même que celle du client web. */
fun hue(key: String): Int {
    var x = 0L
    var i = 0
    while (i < key.length) {
        x = (x * 31 + key[i].code) and 0xFFFFFFFFL
        i = key.offsetByCodePoints(i, 1)
    }
    return (x % 8).toInt()
}

/** Depuis quand, en mots : « à l'instant », « il y a 5 min », « il y a 3 h », « il y a 2 j » ; « jamais » pour 0. */
fun ago(ms: Long, now: Long): String {
    if (ms <= 0) return either("jamais", "never")
    val s = Math.round(maxOf(0L, now - ms) / 1000.0)
    if (s < 45) return either("à l'instant", "just now")
    val min = Math.round(s / 60.0)
    if (min < 60) return either("il y a $min min", "$min min ago")
    val hours = Math.round(min / 60.0)
    if (hours < 24) return either("il y a $hours h", "$hours h ago")
    return either("il y a ${Math.round(hours / 24.0)} j", "${Math.round(hours / 24.0)} d ago")
}
