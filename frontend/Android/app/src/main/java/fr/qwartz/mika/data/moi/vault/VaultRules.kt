package fr.qwartz.mika.data.moi.vault

import fr.qwartz.mika.core.DateNames
import fr.qwartz.mika.core.either
import fr.qwartz.mika.core.labelled
import fr.qwartz.mika.core.quoted
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.firstName
import fr.qwartz.mika.data.moi.ofName
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.temporal.ChronoUnit

/*
 * Ce que le Coffre dit en mots et décide sans réseau (ADR 0329), porté de `frontend/Web/src/screens/coffre/words.ts`
 * et `view.ts` sans changer leurs règles : les quatre niveaux de Mika et leur phrase, la santé, la force, une ligne
 * d'historique, les dates, ce qu'une vue lit, ce qu'une entrée montre selon ce que tu en as. Pur : il se teste.
 */

// ── Les niveaux de Mika ─────────────────────────────────────────────────

/** Un niveau : son code, son libellé, ce qu'il veut dire (la phrase de « Pour Mika »). */
data class LevelWords(val code: String, val label: String, val says: String)

object VaultWords {
    /** Les quatre niveaux, dans leur ordre (ceux de la maquette validée, `coffre-donnees.js`). */
    val LEVELS: List<LevelWords> = listOf(
        LevelWords(VaultLevels.INVISIBLE, "Invisible", either("Elle ignore que cette entrée existe. Une app qui la demande reçoit « introuvable ».", "She doesn't know this entry exists. An app that asks for it gets “not found”.")),
        LevelWords(VaultLevels.KNOWS, either("Le connaît", "Knows it"), either("Elle voit le nom, les sites et l'identifiant, et peut te la faire passer. Elle ne s'en sert pas.", "She sees the name, the sites and the username, and can pass it on to you. She doesn't use it.")),
        LevelWords(VaultLevels.ASK, either("Sur ton accord", "With your approval"), either("Elle s'en sert après ton accord, à chaque fois : une carte dans le chat.", "She uses it with your approval, every time: a card in the chat.")),
        LevelWords(VaultLevels.ALONE, either("S'en sert seule", "Uses it on her own"), either("Elle s'en sert sans demander, par les apps que tu as acceptées et vers les sites de l'entrée seulement.", "She uses it without asking, only through the apps you've accepted and to the entry's sites.")),
    )

    /** Un niveau par son code ; un inconnu vaut « Invisible » (fermé par défaut, comme le serveur). */
    fun level(code: String): LevelWords = LEVELS.firstOrNull { it.code == code } ?: LEVELS[0]

    /** Ce que dit la tuile « Comme la catégorie » et sa phrase. */
    fun asCategory(category: VaultCategory?): String =
        if (category == null) either("Comme la catégorie", "Same as the category") else either("Comme la catégorie · ${level(category.level).label}", "Same as the category · ${level(category.level).label}")

    fun asCategorySays(category: VaultCategory?): String =
        if (category == null) level(VaultLevels.INVISIBLE).says
        else either("Comme la catégorie « ${category.name} » : ${level(category.level).says}", "Same as the category “${category.name}”: ${level(category.level).says}")

    // ── La santé, la force ──

    /** Ce que « À revoir » signale : libellé, ton, phrase — dans l'ordre de gravité du serveur. */
    data class Health(val code: String, val label: String, val tone: Tone, val says: String)

    val HEALTH: List<Health> = listOf(
        Health("faible", either("Faible", "Weak"), Tone.DANGER, either("Il se devine en quelques minutes.", "It can be guessed in a few minutes.")),
        Health("reutilise", either("Réutilisé", "Reused"), Tone.WARN, either("Le même mot de passe sert ailleurs dans ton coffre.", "The same password is used elsewhere in your vault.")),
        Health("ancien", either("Ancien", "Old"), Tone.WARN, either("Pas changé depuis plus d'un an.", "Not changed for over a year.")),
        Health("2fa", either("2FA possible", "2FA available"), Tone.INFO, either("Le site propose un code 2FA, et l'entrée n'en a pas.", "The site offers a 2FA code, and the entry doesn't have one.")),
        Health("doublon", either("Doublon", "Duplicate"), Tone.WARN, either("Un import l'a laissée à revoir : une entrée semblable était déjà dans ton coffre.", "An import left it to review: a similar entry was already in your vault.")),
    )

    fun health(code: String): Health? = HEALTH.firstOrNull { it.code == code }

    /** Les signaux connus d'une entrée, dans l'ordre de gravité. */
    fun healthOf(flags: List<String>): List<Health> = HEALTH.filter { it.code in flags }

    /** Ce qui touche la valeur elle-même (« Changer le mot de passe ») : faible, réutilisé, ancien. */
    val VALUE_FLAGS = setOf("faible", "reutilise", "ancien")

    data class Strength(val label: String, val tone: Tone, val percent: Int)

    fun strength(code: String): Strength? = when (code) {
        "forte" -> Strength(either("Fort", "Strong"), Tone.OK, 100)
        "moyenne" -> Strength(either("Moyen", "Medium"), Tone.WARN, 55)
        "faible" -> Strength(either("Faible", "Weak"), Tone.DANGER, 20)
        else -> null
    }

    // ── Les sortes ──

    fun kindLabel(kind: String): String = when (kind) {
        VaultKinds.KEY -> either("Clé d'API", "API key")
        VaultKinds.NOTE -> either("Note sécurisée", "Secure note")
        VaultKinds.SSH -> either("Clé SSH", "SSH key")
        else -> either("Identifiant", "Username")
    }

    /** Le libellé de la valeur d'une entrée : son mot de passe, sa clé, sa note. */
    fun valueLabel(kind: String): String = when (kind) {
        VaultKinds.KEY -> either("Clé", "Key")
        VaultKinds.SSH -> either("Clé privée", "Private key")
        VaultKinds.NOTE -> "Note"
        else -> either("Mot de passe", "Password")
    }

    /** La ligne sous le nom d'une entrée de la liste : son identifiant, « Clé d'API · site », « Note sécurisée » ; une
     *  entrée d'un autre dit de qui ; une carte du code 2FA le dit. */
    fun subtitle(x: VaultEntry): String {
        val base = when {
            x.card?.code == true -> either("Code 2FA", "2FA code")
            x.kind == VaultKinds.NOTE -> either("Note sécurisée", "Secure note")
            x.kind == VaultKinds.KEY -> listOfNotNull(either("Clé d'API", "API key"), x.sites.firstOrNull()).joinToString(" · ")
            x.kind == VaultKinds.SSH -> listOf(either("Clé SSH", "SSH key"), x.login).filter { it.isNotBlank() }.joinToString(" · ")
            else -> x.login.ifBlank { kindLabel(x.kind) }
        }
        if (x.mine) return base
        val who = firstName(x.ownerName)
        return if (who.isBlank()) base else "$base · ${ofName(who)}"
    }

    // ── Les vues ──

    /** Une vue de la liste : `tout`, `favoris`, `cat-<n>` (0 : hors catégorie), `recus`, `partages`, `sante`. */
    fun categoryOf(view: String): Int? = Regex("^cat-(\\d{1,9})$").find(view)?.groupValues?.get(1)?.toInt()

    fun viewOf(category: Int): String = "cat-$category"

    /** Les vues à part, chacune sa page (une flèche, pas de puce) : la maquette, `PAGES`. */
    val PAGES = setOf(VaultViews.RECEIVED, VaultViews.SHARING, VaultViews.HEALTH)

    /** Une vue connue, sinon « Tout ». */
    fun known(view: String): String =
        if (view in setOf(VaultViews.ALL, VaultViews.FAVORITES) || view in PAGES || categoryOf(view) != null) view else VaultViews.ALL

    /** Ce qu'une vue demande à l'API. */
    fun queryOf(view: String, q: String = "", sort: String = VaultViews.SORT_NAME): EntriesQuery {
        val cat = categoryOf(view)
        return if (cat != null) EntriesQuery(VaultViews.CATEGORY, cat, q, sort) else EntriesQuery(known(view), 0, q, sort)
    }

    fun viewTitle(view: String, categories: List<VaultCategory>): String {
        val cat = categoryOf(view)
        if (cat != null) return if (cat == 0) either("Hors catégorie", "No category") else categories.firstOrNull { it.id == cat }?.name ?: either("Une catégorie", "A category")
        return when (view) {
            VaultViews.FAVORITES -> either("Favoris", "Favourites")
            VaultViews.RECEIVED -> either("Partagées avec moi", "Shared with me")
            VaultViews.SHARING -> either("Que tu partages", "Shared by you")
            VaultViews.HEALTH -> either("À revoir", "To review")
            else -> either("Tout", "All")
        }
    }

    /** Combien une vue en compte, d'après le résumé (sans la recherche). */
    fun countOf(view: String, s: VaultSummary): Int {
        val cat = categoryOf(view)
        if (cat != null) return if (cat == 0) s.counts.uncategorized else s.categories.firstOrNull { it.id == cat }?.count ?: 0
        return when (view) {
            VaultViews.FAVORITES -> s.counts.favorites
            VaultViews.RECEIVED -> s.counts.received
            VaultViews.SHARING -> s.counts.sharing
            VaultViews.HEALTH -> s.counts.review
            else -> s.counts.all
        }
    }

    /** « 1 entrée », « 20 entrées ». */
    fun entries(n: Int): String = either("$n ${if (n > 1) "entrées" else "entrée"}", "$n ${if (n == 1) "entry" else "entries"}")

    /** Le détail d'« À revoir » : « 1 faible, 2 réutilisés, 3 anciens » (les trois qui touchent la valeur). */
    fun reviewDetail(health: Map<String, Int>): String = listOf("faible" to either("faible", "weak"), "reutilise" to either("réutilisé", "reused"), "ancien" to either("ancien", "old"))
        .mapNotNull { (code, word) -> health[code]?.takeIf { it > 0 }?.let { n -> "$n $word" + if (n > 1) either("s", "") else "" } }
        .joinToString(", ")

    /** « de Léa et Julien » : qui te partage ce que tu reçois (leurs prénoms, sans doublon). */
    fun fromWhom(received: List<VaultEntry>): String {
        val names = received.map { firstName(it.ownerName) }.filter { it.isNotBlank() }.distinct()
        if (names.isEmpty()) return ""
        val list = if (names.size == 1) names[0] else names.dropLast(1).joinToString(", ") + either(" et ", " and ") + names.last()
        return ofName(list)
    }

    // ── Les couleurs et les icônes des catégories, gardées ──

    /** Les couleurs d'une catégorie (celles de la maquette, `--cf-<couleur>`). */
    val COLORS = listOf("indigo", "bleu", "sarcelle", "vert", "ambre", "orange", "violet", "ardoise")

    /** Les icônes qu'on choisit pour une catégorie. */
    val CATEGORY_ICONS = listOf("user", "heart", "teams", "shield", "tag", "at", "code", "wifi", "globe", "server", "book", "star")

    /** Une couleur venue du serveur, gardée : une inconnue devient l'ardoise. */
    fun colorOf(color: String?): String = if (color in COLORS) color!! else "ardoise"

    /** Une icône venue du serveur, gardée : une inconnue devient le dossier. */
    fun iconOf(icon: String?): String = if (icon in CATEGORY_ICONS) icon!! else "folder"

    /** Le jeu fermé des icônes d'une entrée (ADR 0330), celui du web (`screens/coffre/words.ts`, `ENTRY_ICONS`) : on
     *  les choisit sur le web, l'app les montre. */
    val ENTRY_ICONS = listOf(
        "globe", "at", "mail", "chat", "user", "users", "key", "lock", "shield", "link", "cloud", "wifi",
        "wallet", "card", "euro", "receipt", "chart-line", "cart", "bag", "basket", "package", "gift", "tag",
        "briefcase", "building", "teams", "grad-cap", "book", "calendar", "file", "newspaper", "phone", "video",
        "home", "heart", "paw", "tree", "bulb", "bolt", "heart-pulse", "pill", "bed", "utensils", "coffee",
        "plane", "car", "bike", "compass", "pin", "film", "tv", "music", "gamepad", "camera", "trophy", "dumbbell",
        "code", "terminal", "server", "monitor", "plug", "wrench", "puzzle", "qr", "rss", "mic", "star", "sparkle",
    )

    /** L'icône d'une entrée, gardée : un nom du jeu, sinon `null` (ses initiales). */
    fun entryIconOf(icon: String?): String? = icon?.takeIf { it in ENTRY_ICONS }

    // ── Les sites ──

    /** Les sites tapés (« edf.fr, *.edf.fr ») : séparés par des virgules ou des espaces, sans doublon. */
    fun parseSites(raw: String): List<String> = raw.split(Regex("[\\s,;]+")).map { it.trim() }.filter { it.isNotEmpty() }.distinct()

    /** Un site, sans son joker, à ouvrir dans le navigateur (`https://edf.fr`). */
    fun siteUrl(site: String): String = "https://" + site.removePrefix("*.").trim()

    // ── Les dates ──

    private val MONTHS = DateNames.MONTHS_SHORT

    private fun day(ms: Long, zone: ZoneId): LocalDate = Instant.ofEpochMilli(ms).atZone(zone).toLocalDate()

    private fun hhmm(ms: Long, zone: ZoneId): String {
        val t = Instant.ofEpochMilli(ms).atZone(zone)
        return "%02d:%02d".format(t.hour, t.minute)
    }

    /** « 14 mars 2025 », « 10 nov. » (cette année). */
    /**
     * Combien de temps l'historique garde ce qui s'y inscrit (`history_days` du résumé), en mots : « un an »,
     * « 2 ans », « 6 mois », « 90 jours »… ; non dit (0) : un an, ce que dit l'ADR 0329.
     */
    fun keptFor(days: Int): String = when {
        days <= 0 -> either("un an", "one year")
        days % 365 == 0 -> (days / 365).let { if (it == 1) either("un an", "one year") else either("$it ans", "$it years") }
        days == 366 -> either("un an", "one year")
        days < 365 && days % 30 == 0 -> (days / 30).let { if (it == 1) either("un mois", "one month") else either("$it mois", "$it months") }
        days == 1 -> either("un jour", "one day")
        days % 7 == 0 && days < 30 -> (days / 7).let { if (it == 1) either("une semaine", "one week") else either("$it semaines", "$it weeks") }
        else -> either("$days jours", "$days days")
    }

    fun shortDate(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return ""
        val d = day(ms, zone)
        val label = "${d.dayOfMonth} ${MONTHS[d.monthValue - 1]}"
        return if (d.year == day(now, zone).year) label else "$label ${d.year}"
    }

    /** Quand, dans l'historique : « Aujourd'hui 06:00 », « Hier 06:00 », « 28 nov. 21:14 », « 14 mars 2025 ». */
    fun historyWhen(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return ""
        val days = ChronoUnit.DAYS.between(day(ms, zone), day(now, zone))
        return when {
            days <= 0 -> either("Aujourd'hui ${hhmm(ms, zone)}", "Today ${hhmm(ms, zone)}")
            days == 1L -> either("Hier ${hhmm(ms, zone)}", "Yesterday ${hhmm(ms, zone)}")
            day(ms, zone).year == day(now, zone).year -> "${shortDate(ms, now, zone)} ${hhmm(ms, zone)}"
            else -> shortDate(ms, now, zone)
        }
    }

    /** Depuis quand : « à l'instant », « il y a 3 semaines », « il y a 8 mois », « il y a 2 ans ». */
    fun since(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return ""
        val minutes = (now - ms) / 60_000
        if (minutes < 1) return either("à l'instant", "just now")
        if (minutes < 60) return either("il y a $minutes min", "$minutes min ago")
        val days = ChronoUnit.DAYS.between(day(ms, zone), day(now, zone))
        return when {
            days <= 0 -> either("il y a ${minutes / 60} h", "${minutes / 60} h ago")
            days == 1L -> either("hier", "yesterday")
            days < 14 -> either("il y a $days jours", "$days days ago")
            days < 60 -> either("il y a ${days / 7} semaines", "${days / 7} weeks ago")
            days < 365 -> either("il y a ${(days / 30.44).toInt()} mois", "${(days / 30.44).toInt()} months ago")
            else -> (days / 365.25).toInt().let { either("il y a $it an${if (it > 1) "s" else ""}", "$it year${if (it != 1) "s" else ""} ago") }
        }
    }

    /** Jusqu'à quand vaut une carte : « expire dans 23 h », « expire dans 12 min », « échue ». */
    fun expiresWords(until: Long, now: Long): String {
        val left = until - now
        if (left <= 0) return either("échue", "expired")
        val minutes = (left + 59_999) / 60_000
        if (minutes < 60) return either("expire dans $minutes min", "expires in $minutes min")
        return either("expire dans ${minutes / 60} h", "expires in ${minutes / 60} h")
    }

    // ── L'historique ──

    /** Les filtres de l'historique : la valeur de l'API (vide : tout) et son libellé. */
    val HISTORY_FILTERS: List<Pair<String, String>> = listOf(
        "" to either("Tout", "All"),
        "elle" to either("Mika et les services", "Mika and services"),
        "personnes" to either("Personnes", "People"),
        "changements" to either("Changements", "Changes"),
    )

    /** L'issue d'un usage : son ton et son mot ; vide : rien à dire. */
    fun outcome(code: String): Pair<Tone, String>? = when (code) {
        "ok" -> Tone.OK to either("fait", "done")
        "refuse" -> Tone.DANGER to either("refusé", "refused")
        "attente" -> Tone.WARN to either("accord demandé", "approval requested")
        else -> null
    }

    private val PARTS = mapOf(
        "nom" to either("le nom", "the name"), "name" to either("le nom", "the name"), "cle" to either("la clé pour le code", "the key used in code"), "key" to either("la clé pour le code", "the key used in code"),
        "identifiant" to either("l'identifiant", "the username"), "login" to either("l'identifiant", "the username"), "sites" to either("les sites", "the sites"), "notes" to either("les notes", "the notes"),
        "code2fa" to either("le code 2FA", "the 2FA code"), "totp" to either("le code 2FA", "the 2FA code"), "champs" to either("les champs en plus", "the extra fields"),
        "categorie" to either("la catégorie", "the category"), "favori" to either("le favori", "the favourite"), "icone" to either("l'icône", "the icon"),
    )

    /** Ce qu'une app ou un service est, d'après `app:<nom>` ou `mcp:<nom>`. */
    private fun linkWords(raw: String): String = when {
        raw.startsWith("app:") -> either("l'app ${quoted(raw.removePrefix("app:"))}", "the ${quoted(raw.removePrefix("app:"))} app")
        raw.startsWith("mcp:") -> either("le service ${quoted(raw.removePrefix("mcp:"))}", "the ${quoted(raw.removePrefix("mcp:"))} service")
        raw.isNotBlank() -> quoted(raw)
        else -> either("une app", "an app")
    }

    /** La part ouverte dite par le `detail` d'une ouverture : la valeur (vide), les notes, une version, un champ. */
    private fun openedWhat(detail: String, verb: String): String {
        if (detail.isBlank()) return verb
        if (detail == "notes") return either("Notes : ${verb.lowercase()}", "Notes: ${verb.lowercase()}")
        Regex("^version (\\d+)$").find(detail)?.let { return either("Version ${it.groupValues[1]} : ${verb.lowercase()}", "Version ${it.groupValues[1]}: ${verb.lowercase()}") }
        return labelled(quoted(detail), verb.lowercase())
    }

    /** Ce qui s'est passé, en mots (jamais une valeur : le serveur n'en met aucune dans une ligne). */
    fun historyText(line: HistoryLine, kind: String = VaultKinds.LOGIN): String {
        val app = line.app.ifBlank { if (line.via.startsWith("app:")) line.via.removePrefix("app:") else "" }
        val by = when {
            app.isNotBlank() -> either(" par l'app ${quoted(app)}", " by the ${quoted(app)} app")
            line.via.startsWith("mcp:") -> either(" par le service ${quoted(line.via.removePrefix("mcp:"))}", " by the ${quoted(line.via.removePrefix("mcp:"))} service")
            else -> ""
        }
        val about = line.about.ifBlank { line.detail.split(" ").firstOrNull().orEmpty() }
        val value = when (kind) {
            VaultKinds.KEY -> either("Clé changée", "Key changed")
            VaultKinds.NOTE -> either("Note changée", "Note changed")
            else -> either("Mot de passe changé", "Password changed")
        }
        val version = Regex("version (\\d+)").find(line.detail)?.groupValues?.get(1)
        return when (line.action) {
            "creee" -> either("Créée", "Created")
            "importee" -> if (line.detail.isNotBlank()) either("Importée (${line.detail})", "Imported (${line.detail})") else either("Importée", "Imported")
            "modifiee" -> line.detail.split(",").mapNotNull { PARTS[it.trim()] }.let { if (it.isEmpty()) either("Modifiée", "Edited") else either("Modifiée : ${it.joinToString(", ")}", "Edited: ${it.joinToString(", ")}") }
            "valeur" -> if (version != null) "$value (version $version)" else value
            "restauree" -> if (version != null) either("Version $version restaurée", "Version $version restored") else either("Ancienne version restaurée", "Old version restored")
            "niveau" -> if (line.detail.isNotBlank() && line.detail != "categorie") either("Pour Mika : ${level(line.detail).label}", "For Mika: ${level(line.detail).label}") else either("Pour Mika : comme sa catégorie", "For Mika: same as its category")
            "partagee" -> {
                val lv = line.detail.split(" ").getOrNull(1)
                either("Partagée avec $about", "Shared with $about") + when (lv) {
                    VaultAccess.EDIT -> either(" (Modifier)", " (Edit)")
                    VaultAccess.USE -> either(" (Utiliser)", " (Use)")
                    else -> ""
                }
            }
            "partage_retire" -> either("Partage retiré : $about", "Share removed: $about")
            "carte" -> if (line.detail.endsWith(" code2fa")) either("Carte du code 2FA tendue à $about", "2FA code card handed to $about") else either("Carte à usage limité tendue à $about", "Limited-use card handed to $about")
            "carte_retiree" -> either("Carte retirée : $about", "Card removed: $about")
            "lien" -> either("Accepté : ${linkWords(line.detail)} peut s'en servir", "Accepted: ${linkWords(line.detail)} can use it")
            "lien_retire" -> either("Retiré : ${linkWords(line.detail)} ne peut plus s'en servir", "Removed: ${linkWords(line.detail)} can no longer use it")
            "revelee" -> openedWhat(line.detail, either("Révélé", "Revealed"))
            "copiee" -> openedWhat(line.detail, either("Copié", "Copied"))
            "code" -> either("Code 2FA montré", "2FA code shown")
            "envoyee" -> if (line.outcome == "refuse") {
                either("Refusé", "Refused") + (if (by.isNotEmpty()) either(" : envoyé$by", ": sent$by") else "") + (if (line.detail.isNotBlank()) " (${line.detail})" else "")
            } else {
                either("Envoyé$by", "Sent$by")
            }
            "passee" -> either("${if (line.detail.endsWith(" code")) "Code 2FA passé" else "Passé"} par Mika", "${if (line.detail.endsWith(" code")) "2FA code passed on" else "Passed on"} by Mika")
            "accord_demande" -> when (line.outcome) {
                "refuse" -> either("Accord refusé", "Approval refused") + (if (by.isNotEmpty()) either(" pour ${by.removePrefix(" par ")}", " for ${by.removePrefix(" by ")}") else "")
                "ok" -> either("Accepté cette fois$by", "Accepted this time$by")
                else -> either("Accord demandé", "Approval requested") + (if (by.isNotEmpty()) either(" pour ${by.removePrefix(" par ")}", " for ${by.removePrefix(" by ")}") else "")
            }
            "remplie" -> either("Rempli par l'extension", "Filled in by the extension")
            else -> line.action
        }
    }

    /** Qui l'a fait : « Toi », « Mika », « Léa Moreau », « Service « Factures » ». */
    fun whoWords(line: HistoryLine): String = when (line.whoKind) {
        WhoKinds.ME -> either("Toi", "You")
        WhoKinds.HER -> "Mika"
        WhoKinds.SERVICE -> either("Service ${quoted(line.whoName)}", "The ${quoted(line.whoName)} service")
        else -> line.whoName.ifBlank { line.who }
    }

    private val VIA = mapOf("web" to "web", "android" to "Android", "chat" to either("carte du chat", "chat card"), "import" to "import", "console" to "console")

    /** Par où, vers quoi : « web », « Android », « vers espace-client.edf.fr ». */
    fun viaWords(line: HistoryLine): String {
        val parts = mutableListOf<String>()
        if (line.via.isNotBlank() && !line.via.startsWith("app:") && !line.via.startsWith("mcp:")) parts += VIA[line.via] ?: line.via
        if (line.host.isNotBlank()) parts += either("vers ${line.host}", "to ${line.host}")
        return parts.joinToString(" · ")
    }

    // ── Le code 2FA ──

    /** Un code 2FA en deux groupes de chiffres : « 482 913 », « 1234 5678 ». */
    fun codeWords(code: String): String {
        val c = code.replace(Regex("\\s+"), "")
        return when (c.length) {
            6 -> "${c.take(3)} ${c.drop(3)}"
            8 -> "${c.take(4)} ${c.drop(4)}"
            else -> c
        }
    }

    // ── Les partages ──

    fun shareLevelLabel(level: String): String = if (level == VaultAccess.EDIT) either("Modifier", "Edit") else either("Utiliser", "Use")

    /** Ce qu'un partage permet, dit à qui le reçoit (l'onglet Partages d'une entrée reçue). */
    fun shareSays(level: String): String =
        if (level == VaultAccess.EDIT) either("la révéler, la copier, et changer sa valeur", "reveal it, copy it, and change its value") else either("la révéler et la copier", "reveal and copy it")

    /** « Partagée avec Léa, Julien (24 h) » : à qui elle va, sa catégorie comprise, et ses cartes en cours. */
    fun sharedWith(s: EntryShares?, cardHours: Int): String {
        if (s == null) return ""
        val names = s.shares.map { firstName(it.name).ifBlank { it.name } } + s.cards.map { "${firstName(it.name).ifBlank { it.name }} ($cardHours h)" }
        return names.distinct().joinToString(", ")
    }

    /** Une app ou un service qui s'en sert : sa sorte, depuis quand, combien d'envois, le dernier. */
    fun linkSays(l: EntryLink, now: Long): String {
        val what = if (l.kind == "mcp") either("service MCP", "MCP service") else either("app de la Forge", "Forge app")
        val parts = mutableListOf(what)
        if (l.created > 0) parts += either("acceptée le ${shortDate(l.created, now)}", "accepted on ${shortDate(l.created, now)}")
        parts += when (l.uses) {
            0 -> either("jamais servie", "never used")
            1 -> either("1 envoi", "sent once")
            else -> either("${l.uses} envois", "sent ${l.uses} times")
        }
        if (l.used > 0) parts += either("le dernier ${since(l.used, now)}", "the last one ${since(l.used, now)}")
        return parts.joinToString(" · ")
    }

    /** Ce qu'on peut faire d'une entrée qu'on reçoit, dit dans l'onglet Partages. */
    fun receivedSays(owner: String, level: String): String {
        val who = firstName(owner).ifBlank { either("Son propriétaire", "Its owner") }
        return either("Tu peux ${shareSays(level)}. $who voit dans son historique quand tu t'en sers.", "You can ${shareSays(level)}. $who sees in their history when you use it.")
    }
}

// ── Les notes du coffre dans le chat ────────────────────────────────────

/** Une note du coffre d'une de ses paroles : le nom de l'entrée, quand, et ce qu'elle ouvre (`""` : une carte échue,
 *  une entrée oubliée). [code] : la carte du code 2FA (`vault_code`). */
data class VaultNote(val kind: String, val text: String, val at: Long, val ref: String) {
    val code: Boolean get() = kind == KIND_CODE

    companion object {
        const val KIND = "vault"
        const val KIND_CODE = "vault_code"
        val KINDS = setOf(KIND, KIND_CODE)
    }
}

/** Où mène « Coffre » d'une carte du chat : son entrée (la tienne ou qu'on te partage), ou la carte elle-même. */
sealed interface VaultTarget {
    data class Entry(val id: Int) : VaultTarget
    data class Card(val ref: String) : VaultTarget
}

object VaultNotes {
    /** `e<n>` (une entrée, à qui l'a), `c<n>` ou `<n>` (une carte donnée). */
    private val REF = Regex("^[ce]?[1-9]\\d{0,17}$")
    const val MAX = 6
    private const val MAX_TEXT = 200

    /**
     * Les notes du coffre d'un message, validées (portées de `screens/coffre/chat.ts::vaultNotes`) : les deux sortes, un
     * nom sur une ligne ; une référence illisible ne s'ouvre pas (`""`) ; sans doublon ; six au plus.
     */
    fun read(notes: List<fr.qwartz.mika.data.net.MessageNote>?): List<VaultNote> {
        if (notes.isNullOrEmpty()) return emptyList()
        val out = ArrayList<VaultNote>()
        for (n in notes) {
            if (n.kind !in VaultNote.KINDS) continue
            val text = n.text.take(MAX_TEXT).replace(Regex("\\s+"), " ").trim()
            val ref = n.ref.trim().takeIf { REF.matches(it) }.orEmpty()
            if (out.any { it.kind == n.kind && it.ref == ref && it.text == text }) continue
            out += VaultNote(n.kind, text, n.at.coerceAtLeast(0), ref)
            if (out.size >= MAX) break
        }
        return out
    }

    /** Où mène la carte : une entrée que tu as (la tienne, ou qu'on te partage), sinon la carte elle-même. */
    fun target(x: VaultEntry, ref: String): VaultTarget = when {
        x.card != null || ref.startsWith("c") || ref.firstOrNull()?.isDigit() == true ->
            VaultTarget.Card(if (ref.startsWith("c")) ref else "c${ref.removePrefix("e")}")
        else -> VaultTarget.Entry(x.id)
    }

    /** La ligne au-dessus de sa bulle : ce qu'elle t'a passé. */
    fun line(note: VaultNote): String {
        val name = note.text.ifBlank { either("une entrée", "an entry") }
        val what = if (note.code) either("le code 2FA de « $name »", "the 2FA code for “$name”") else either("« $name » du Coffre", "“$name” from the Vault")
        return either("Mika t'a passé $what", "Mika passed you $what") + if (note.ref.isEmpty()) either(" · la carte n'est plus valable", " · the card is no longer valid") else ""
    }
}
