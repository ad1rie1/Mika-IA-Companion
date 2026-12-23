package fr.qwartz.mika.data.moi.agenda

import fr.qwartz.mika.core.either

/*
 * Créer et modifier un événement, pur (porté de `frontend/Web/src/screens/agenda/form.ts` et `model.ts`, la forme de la
 * maquette validée `agenda-edition.js`) : les valeurs de départ du formulaire (un événement nouveau, à un créneau
 * touché ; une modification ; une copie ; ce que Mika propose), la répétition (RFC 5545 : chaque jour, semaine, mois,
 * année, « Personnalisée »), les rappels du fournisseur, l'heure dans une liste de demi-heures, et ce qui part : tout
 * pour une création, seulement ce qui a changé pour une modification.
 */

/** Ce que le formulaire ouvre. */
object FormModes {
    const val NEW = "nouveau"
    const val EDIT = "modifier"
    const val COPY = "dupliquer"
    const val PROPOSAL = "proposition"
}

enum class RepeatChoice(val code: String) { NONE(""), DAILY("jour"), WEEKLY("semaine"), MONTHLY("mois"), YEARLY("an"), CUSTOM("perso") }

/** Une répétition « Personnalisée » : tous les [interval] [unit], ses jours (0 : dimanche… 6 : samedi), sa fin. */
data class CustomRule(
    val interval: Int = 1,
    /** `jours`, `semaines`, `mois`, `ans`. */
    val unit: String = "semaines",
    val days: List<Int> = emptyList(),
    /** `jamais`, `le` (une date), `apres` (tant de fois). */
    val ends: String = "jamais",
    val until: String = "",
    val count: Int = 10,
    val kept: KeptRule? = null,
)

/** Ce qu'une règle dit de plus, que les champs ne montrent pas (`BYDAY=3TU` : le 3e mardi du mois), lu avec cette unité,
 *  ce jour-là : il reste tant qu'ils ne changent pas. */
data class KeptRule(val unit: String, val day: String, val parts: String)

private val BYDAY = listOf("SU", "MO", "TU", "WE", "TH", "FR", "SA")

/** La règle RFC 5545 d'un choix du formulaire, au jour [day] ; « Ne se répète pas » : vide. */
fun ruleOf(choice: RepeatChoice, day: String, custom: CustomRule? = null): String = when (choice) {
    RepeatChoice.NONE -> ""
    RepeatChoice.DAILY -> "FREQ=DAILY"
    RepeatChoice.WEEKLY -> "FREQ=WEEKLY;BYDAY=${BYDAY[weekday(day)]}"
    RepeatChoice.MONTHLY -> "FREQ=MONTHLY;BYMONTHDAY=${partsOf(day).d}"
    RepeatChoice.YEARLY -> "FREQ=YEARLY"
    RepeatChoice.CUSTOM -> if (custom == null) "" else {
        val freq = mapOf("jours" to "DAILY", "semaines" to "WEEKLY", "mois" to "MONTHLY", "ans" to "YEARLY")[custom.unit] ?: "WEEKLY"
        val parts = mutableListOf("FREQ=$freq")
        if (custom.interval > 1) parts += "INTERVAL=${minOf(999, custom.interval)}"
        if (custom.unit == "semaines") {
            val days = if (custom.days.isEmpty()) listOf(weekday(day)) else custom.days.distinct().sortedBy { (it + 6) % 7 }
            parts += "BYDAY=${days.joinToString(",") { BYDAY[it] }}"
        }
        custom.kept?.takeIf { it.parts.isNotEmpty() && it.unit == custom.unit && (it.day == day || it.unit == "semaines") }?.let { parts += it.parts }
        if (custom.ends == "le" && isDay(custom.until)) parts += "UNTIL=${custom.until.replace("-", "")}"
        if (custom.ends == "apres" && custom.count > 0) parts += "COUNT=${minOf(9999, custom.count)}"
        parts.joinToString(";")
    }
}

/** Le choix du formulaire qui redit une règle au jour [day] (une autre : « Personnalisée »). */
fun choiceOf(rule: String, day: String): RepeatChoice {
    if (rule.isEmpty()) return RepeatChoice.NONE
    for (c in listOf(RepeatChoice.DAILY, RepeatChoice.WEEKLY, RepeatChoice.MONTHLY, RepeatChoice.YEARLY)) if (ruleOf(c, day) == rule) return c
    return RepeatChoice.CUSTOM
}

private fun parts(rule: String): Map<String, String> =
    rule.split(';').mapNotNull { p -> p.split('=', limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] } }.toMap()

/** Une règle lue dans les champs de « Personnalisée ». */
fun customOf(rule: String, day: String): CustomRule {
    val p = parts(rule)
    val unit = mapOf("DAILY" to "jours", "WEEKLY" to "semaines", "MONTHLY" to "mois", "YEARLY" to "ans")[p["FREQ"]] ?: "semaines"
    val days = p["BYDAY"].orEmpty().split(',').map { BYDAY.indexOf(it.replace(Regex("^[+-]?\\d+"), "")) }.filter { it >= 0 }
    val until = p["UNTIL"]?.takeIf { Regex("^\\d{8}").containsMatchIn(it) }?.let { "${it.substring(0, 4)}-${it.substring(4, 6)}-${it.substring(6, 8)}" }.orEmpty()
    val shown = setOf("FREQ", "INTERVAL", "COUNT", "UNTIL") + if (unit == "semaines") setOf("BYDAY") else emptySet()
    val more = rule.split(';').filter { it.isNotEmpty() && it.substringBefore('=') !in shown }.joinToString(";")
    return CustomRule(
        interval = p["INTERVAL"]?.toIntOrNull() ?: 1,
        unit = unit,
        days = days.ifEmpty { listOf(weekday(day)) },
        ends = if (until.isNotEmpty()) "le" else if (p["COUNT"] != null) "apres" else "jamais",
        until = until,
        count = p["COUNT"]?.toIntOrNull() ?: 10,
        kept = KeptRule(unit, day, more),
    )
}

/** « a », « a et b », « a, b et c ». */
private fun listed(w: List<String>): String =
    if (w.size < 2) w.firstOrNull().orEmpty() else either("${w.dropLast(1).joinToString(", ")} et ${w.last()}", "${w.dropLast(1).joinToString(", ")} and ${w.last()}")

/** « 1er », « 3e » (en anglais, « 1st », « 3rd »). */
private fun rank(n: Int): String {
    val end = if (n % 100 in 11..13) "th" else mapOf(1 to "st", 2 to "nd", 3 to "rd")[n % 10] ?: "th"
    return either(if (n == 1) "1er" else "${n}e", "$n$end")
}

/** « le 3e mardi », « le dernier vendredi » : le rang d'une règle, compté depuis la fin quand il est négatif. */
private fun ranked(n: Int, what: String): String = when {
    n > 0 -> either("le ${rank(n)} $what", "the ${rank(n)} $what")
    n == -1 -> either("le dernier $what", "the last $what")
    n == -2 -> either("l'avant-dernier $what", "the second-to-last $what")
    else -> either("le ${rank(-n)} dernier $what", "the ${rank(-n)}-to-last $what")
}

/** Où tombe une répétition par mois ou par an que sa règle ne place pas à la date du jour : « le 3e mardi » (Google :
 *  `BYDAY=3TU` ; Outlook : `BYDAY=TU;BYSETPOS=3`), « le dernier jour » (`BYMONTHDAY=-1`) ; vide : à cette date. */
private fun placeWords(p: Map<String, String>): String {
    fun numbers(text: String?) = text.orEmpty().split(',').mapNotNull { it.toIntOrNull() }.filter { it != 0 }
    val days = p["BYDAY"].orEmpty().split(',').map { (it.dropLast(2).toIntOrNull() ?: 0) to BYDAY.indexOf(it.takeLast(2)) }.filter { it.second >= 0 }
    val ranks = numbers(p["BYSETPOS"])
    if (days.isNotEmpty() && ranks.isNotEmpty()) {
        val set = days.map { it.second }.toSet()
        val names = listed(days.map { JOURS[it.second] })
        val what = when {
            days.size == 1 -> names
            set == (0..6).toSet() -> either("jour", "day")
            set == (1..5).toSet() -> either("jour de semaine", "weekday")
            else -> either("jour parmi $names", "day among $names")
        }
        return listed(ranks.map { ranked(it, what) })
    }
    if (days.isNotEmpty()) return listed(days.map { (n, d) -> if (n != 0) ranked(n, JOURS[d]) else either("chaque ${JOURS[d]}", "every ${JOURS[d]}") })
    val dates = numbers(p["BYMONTHDAY"])
    if (dates.size < 2 && dates.none { it < 0 }) return ""
    return listed(dates.map { if (it > 0) either("le ${if (it == 1) "1er" else it}", "day $it") else ranked(it, either("jour", "day")) })
}

/** « de novembre », « d'avril », « de mars et septembre » ; vide pour une règle qui ne dit pas ses mois. */
private fun monthsWords(byMonth: String?): String {
    val months = listed(byMonth.orEmpty().split(',').mapNotNull { m -> m.toIntOrNull()?.let { MOIS.getOrNull(it - 1) } })
    if (months.isEmpty()) return ""
    return if (months.first() in "ao") either("d'$months", "of $months") else either("de $months", "of $months")
}

/** Une règle en mots : « Chaque lundi », « Chaque mois, le 3e mardi », « Chaque année, le 28 novembre », « Toutes les
 *  2 semaines, le lundi et jeudi », « jusqu'au … », « 5 fois ». */
fun ruleWords(rule: String, day: String, today: String): String {
    if (rule.isEmpty()) return ""
    val c = customOf(rule, day)
    val p = parts(rule)
    fun names(days: List<Int>): String = listed(days.map { JOURS[it] })
    val place = if (c.unit == "mois" || c.unit == "ans") placeWords(p) else ""
    var base = if (place.isNotEmpty()) {
        val every = if (c.unit == "mois") {
            if (c.interval > 1) either("Tous les ${c.interval} mois", "Every ${c.interval} months") else either("Chaque mois", "Every month")
        } else {
            if (c.interval > 1) either("Tous les ${c.interval} ans", "Every ${c.interval} years") else either("Chaque année", "Every year")
        }
        val where = listOf(place, if (c.unit == "ans") monthsWords(p["BYMONTH"]) else "").filter { it.isNotEmpty() }.joinToString(" ")
        either("$every, $where", "$every, on $where")
    } else when (c.unit) {
        "jours" -> if (c.interval > 1) either("Tous les ${c.interval} jours", "Every ${c.interval} days") else either("Chaque jour", "Every day")
        "semaines" -> if (c.interval > 1) either("Toutes les ${c.interval} semaines, le ${names(c.days)}", "Every ${c.interval} weeks, on ${names(c.days)}") else either("Chaque ${names(c.days)}", "Every ${names(c.days)}")
        "mois" -> either("${if (c.interval > 1) "Tous les ${c.interval} mois" else "Chaque mois"}, le ${p["BYMONTHDAY"]?.let { if (it == "1") "1er" else it } ?: dayNumber(day)}", "${if (c.interval > 1) "Every ${c.interval} months" else "Every month"}, on day ${p["BYMONTHDAY"] ?: dayNumber(day)}")
        else -> either("${if (c.interval > 1) "Tous les ${c.interval} ans" else "Chaque année"}, le ${dayNumber(day)} ${MOIS[partsOf(day).m - 1]}", "${if (c.interval > 1) "Every ${c.interval} years" else "Every year"}, on ${dayNumber(day)} ${MOIS[partsOf(day).m - 1]}")
    }
    if (c.ends == "le" && c.until.isNotEmpty()) base += either(", jusqu'au ${dayWords(c.until, today)}", ", until ${dayWords(c.until, today)}")
    if (c.ends == "apres" && p["COUNT"] != null) base += either(", ${p["COUNT"]} fois", ", ${p["COUNT"]} times")
    return base
}

/** Les choix du formulaire, dits pour le jour [day]. */
fun repeatChoices(day: String): List<Pair<RepeatChoice, String>> = listOf(
    RepeatChoice.NONE to either("Ne se répète pas", "Doesn't repeat"),
    RepeatChoice.DAILY to either("Chaque jour", "Every day"),
    RepeatChoice.WEEKLY to either("Chaque semaine, le ${JOURS[weekday(day)]}", "Every week, on ${JOURS[weekday(day)]}"),
    RepeatChoice.MONTHLY to either("Chaque mois, le ${dayNumber(day)}", "Every month, on day ${dayNumber(day)}"),
    RepeatChoice.YEARLY to either("Chaque année, le ${dayNumber(day)} ${MOIS[partsOf(day).m - 1]}", "Every year, on ${dayNumber(day)} ${MOIS[partsOf(day).m - 1]}"),
    RepeatChoice.CUSTOM to either("Personnalisée…", "Custom…"),
)

/** Les fuseaux qu'on choisit d'ici (celui du serveur d'abord). */
val ZONES = listOf("Europe/Paris", "Europe/London", "Europe/Brussels", "Europe/Berlin", "America/New_York", "America/Montreal", "Asia/Tokyo", "UTC")

fun zoneChoices(current: String): List<String> = if (current in ZONES || current.isEmpty()) ZONES else listOf(current) + ZONES

fun zoneLabel(zone: String): String = zone.replace('_', ' ').replaceFirst("/", " · ")

/** Une heure du formulaire : sa minute, ses mots, et pour la fin sa durée (« 1 h 30 »). */
data class HourChoice(val minute: Int, val label: String, val duration: String)

/** Les heures d'une liste de demi-heures : le début, toute la journée ; la fin, après le début, avec sa durée. */
fun hourChoices(end: Boolean, from: Int): List<HourChoice> {
    val out = ArrayList<HourChoice>()
    var m = if (end) from + 30 else 0
    while (m < 1440) {
        out += HourChoice(m, hm(m), if (end) durationShort(m - from) else "")
        m += 30
    }
    return out
}

/** Une personne invitée. */
data class Guest(val name: String, val address: String)

/** Ce que le formulaire tient. Les jours sont `AAAA-MM-JJ`, les heures des minutes depuis minuit. */
data class FormValues(
    val calendar: String = "",
    val title: String = "",
    val d1: String = "",
    val h1: Int = 600,
    val d2: String = "",
    val h2: Int = 660,
    val allDay: Boolean = false,
    val zone: String = "",
    val repeat: RepeatChoice = RepeatChoice.NONE,
    val custom: CustomRule = CustomRule(),
    val location: String = "",
    val conference: String = "",
    /** « Coller un lien… » choisi (le champ du lien se montre). */
    val visio: Boolean = false,
    val description: String = "",
    val invite: List<Guest> = emptyList(),
    val reminders: List<Alert> = emptyList(),
    /** Les rappels du fournisseur ont été touchés (sinon ils ne partent pas : ceux de l'agenda chez lui, ou tels quels). */
    val remindersTouched: Boolean = false,
    /** Ceux de l'événement qu'on copie, dans son agenda, quand il a les siens : la copie part avec (ce que l'écran
     *  montre est ce qui s'enregistre). */
    val remindersCopied: Boolean = false,
    /** « Mika te le rappelle » (vide : le choix de l'agenda). */
    val remind: String = "",
    val free: Boolean = false,
    val private: Boolean = false,
)

/**
 * Les valeurs de départ : une occurrence ([o], son événement [item] ou ce que Mika propose [proposal]) ; un événement
 * nouveau ([slot] : un créneau touché dans la grille, sinon le jour [day] de la vue — aujourd'hui, la demi-heure qui
 * vient ; un autre jour, 10:00).
 */
fun initialValues(
    mode: String,
    calendar: String,
    zone: String,
    today: String,
    nowMinute: Int,
    calendars: List<AgendaCalendar>,
    o: Occ? = null,
    day: String = "",
    slotMinute: Int = -1,
): FormValues {
    val item = o?.item
    val draft = o?.proposal?.draft
    val z = (item?.takeIf { !it.allDay }?.zone?.ifBlank { null }) ?: draft?.zone?.ifBlank { null } ?: zone
    var d1: String
    var h1: Int
    var d2: String
    var h2: Int
    var allDay = false
    if (o != null) {
        allDay = o.allDay && (item?.allDay ?: draft?.allDay ?: false)
        if (allDay) {
            d1 = o.day
            d2 = o.last
            h1 = 540
            h2 = 600
        } else {
            val a = localOf(o.startMs, z)
            val b = localOf(o.endMs, z)
            d1 = a.day
            h1 = a.minute
            d2 = b.day
            h2 = b.minute
        }
    } else {
        val start0 = if (slotMinute >= 0) slotMinute else if (day.isEmpty() || day == today) minOf(23 * 60, ((nowMinute + 1 + 29) / 30) * 30) else 600
        d1 = day.ifEmpty { today }
        h1 = start0.coerceIn(0, 1410)
        d2 = if (h1 + 60 >= 1440) addDays(d1, 1) else d1
        h2 = (h1 + 60) % 1440
    }
    val rule = item?.rule?.ifBlank { null } ?: draft?.rule.orEmpty()
    val cal = calendars.firstOrNull { it.key == calendar }
    val invite = item?.participants?.filter { !it.me && it.address.isNotBlank() }?.map { Guest(it.name, it.address) }
        ?: draft?.invite.orEmpty().map { Guest("", it) }
    val copy = mode == FormModes.COPY
    // une copie dans un autre agenda prend les rappels de celui-là : ceux de l'original sont à son fournisseur
    val sameCalendar = item != null && item.calendar == calendar
    // une copie d'un « Occupé » (le privé d'une autre) ou d'un événement oublié prend le mot qu'il montre, comme le web :
    // un titre vide serait refusé à l'enregistrement
    val title = (if (copy) item?.title?.ifBlank { null } else item?.title) ?: draft?.title ?: o?.title.orEmpty()
    return FormValues(
        calendar = calendar,
        title = if (copy) either("$title${if (calendar == item?.calendar) " (copie)" else ""}", "$title${if (calendar == item?.calendar) " (copy)" else ""}") else title,
        d1 = d1, h1 = h1, d2 = d2, h2 = h2, allDay = allDay, zone = z,
        repeat = choiceOf(rule, d1),
        custom = customOf(rule.ifEmpty { ruleOf(RepeatChoice.WEEKLY, d1) }, d1),
        location = item?.location ?: draft?.location.orEmpty(),
        conference = item?.conference.orEmpty(),
        visio = !item?.conference.isNullOrBlank(),
        description = item?.description ?: draft?.description.orEmpty(),
        invite = if (copy) emptyList() else invite,
        reminders = if (item != null && sameCalendar) item.reminders else cal?.providerReminders?.defaults.orEmpty(),
        remindersCopied = copy && item != null && sameCalendar && !item.remindersDefault && (cal?.providerReminders?.max ?: 0) > 0,
        remind = if (copy) "" else item?.remind ?: o?.proposal?.remind.orEmpty(),
        free = item?.let { !it.busy } ?: false,
        private = item?.private ?: false,
    )
}

/** La date de début changée : la fin suit (la même durée en jours). */
fun withStartDay(v: FormValues, day: String): FormValues {
    val shift = daysFrom(v.d1, day)
    return v.copy(d1 = day, d2 = addDays(v.d2.ifEmpty { v.d1 }, shift))
}

/** L'heure de début changée : la fin suit (la même durée, une demi-heure au moins), le jour de la fin aussi — un
 *  rendez-vous qui passe minuit ou dure plusieurs jours garde sa longueur. */
fun withStartMinute(v: FormValues, minute: Int): FormValues {
    val dur = maxOf(30, daysFrom(v.d1, v.d2.ifEmpty { v.d1 }) * 1440 + v.h2 - v.h1)
    val end = minute + dur
    return v.copy(h1 = minute, h2 = end % 1440, d2 = addDays(v.d1, end / 1440))
}

/** Ce qui part : tout pour une création ; pour une modification, ce qui a changé depuis le départ ([start]).
 *  [owner] : « Mika te le rappelle » est à son propriétaire. */
fun fieldsOf(mode: String, v: FormValues, start: FormValues, owner: Boolean): EventFields {
    val all = allFields(v, owner)
    if (mode != FormModes.EDIT) {
        return if (v.remindersCopied && v.calendar == start.calendar) all.copy(reminders = v.reminders) else all
    }
    val before = allFields(start, owner)
    val whenChanged = all.start != before.start || all.end != before.end || all.allDay != before.allDay || all.zone != before.zone
    return EventFields(
        title = all.title.takeIf { it != before.title },
        start = all.start.takeIf { whenChanged },
        end = all.end.takeIf { whenChanged },
        allDay = all.allDay.takeIf { whenChanged },
        zone = if (whenChanged && !v.allDay) v.zone else null,
        location = all.location.takeIf { it != before.location },
        description = all.description.takeIf { it != before.description },
        conference = all.conference.takeIf { it != before.conference },
        rule = all.rule.takeIf { it != before.rule },
        invite = all.invite.takeIf { it != before.invite },
        free = all.free.takeIf { it != before.free },
        private = all.private.takeIf { it != before.private },
        remind = if (owner && all.remind != before.remind) all.remind else null,
        reminders = if (v.remindersTouched) v.reminders else null,
    )
}

private fun allFields(v: FormValues, owner: Boolean): EventFields {
    val rule = ruleOf(v.repeat, v.d1, v.custom)
    return EventFields(
        title = v.title.trim(),
        start = if (v.allDay) v.d1 else "${v.d1}T${hm(v.h1)}",
        end = if (v.allDay) (if (v.d2 < v.d1) v.d1 else v.d2) else "${v.d2}T${hm(v.h2)}",
        allDay = v.allDay,
        zone = if (v.allDay) null else v.zone,
        location = v.location.trim(),
        description = v.description,
        conference = if (v.visio) v.conference.trim() else "",
        rule = rule,
        invite = v.invite.map { it.address },
        free = v.free,
        private = v.private,
        remind = if (owner) v.remind else null,
        reminders = if (v.remindersTouched) v.reminders else null,
    )
}

/**
 * Les rappels du fournisseur qu'un agenda sait porter — ce que l'écran montre, et rien d'autre ne part : aucun là où il
 * n'en écrit pas (l'agenda du système, dont Mika se charge ; un abonnement), une notification là où il n'envoie pas
 * d'e-mail, [ProviderReminders.max] au plus, les plus tôt d'abord (ce que le serveur garderait d'une liste plus longue).
 */
fun fitAlerts(alerts: List<Alert>, can: ProviderReminders): List<Alert> {
    if (can.max <= 0) return emptyList()
    val adapted = alerts.map { if (it.method == Alert.EMAIL && !can.email) it.copy(method = Alert.NOTIFICATION) else it }.distinct()
    return if (adapted.size <= can.max) adapted else adapted.sortedByDescending { it.minutes }.take(can.max)
}

/** Ce qu'on ne peut pas enregistrer tel quel : la fin avant le début. */
fun formProblem(v: FormValues): String? = when {
    v.d2 < v.d1 -> either("La fin est avant le début.", "The end is before the start.")
    !v.allDay && v.d2 == v.d1 && v.h2 <= v.h1 -> either("La fin est avant le début.", "The end is before the start.")
    else -> null
}

/** Le pied du formulaire : où il part. */
fun formFoot(cal: AgendaCalendar?): String = if (cal == null) "" else either("Enregistré dans « ${cal.name} », il part tout de suite ${whereWords(cal.kind)}.", "Saved in “${cal.name}”, it goes out right away ${whereWords(cal.kind)}.")

/** Les portées d'une écriture sur une série : cet événement, celui-ci et les suivants, tous. */
val SCOPES = listOf("un" to either("Cet événement", "This event"), "suivants" to either("Celui-ci et les suivants", "This one and the following ones"), "tous" to either("Tous les événements", "All events"))
