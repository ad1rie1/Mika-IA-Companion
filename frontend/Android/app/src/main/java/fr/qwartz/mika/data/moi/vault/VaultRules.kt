package fr.qwartz.mika.data.moi.vault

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
        LevelWords(VaultLevels.INVISIBLE, "Invisible", "Elle ignore que cette entrée existe. Une app qui la demande reçoit « introuvable »."),
        LevelWords(VaultLevels.KNOWS, "Le connaît", "Elle voit le nom, les sites et l'identifiant, et peut te la faire passer. Elle ne s'en sert pas."),
        LevelWords(VaultLevels.ASK, "Sur ton accord", "Elle s'en sert après ton accord, à chaque fois : une carte dans le chat."),
        LevelWords(VaultLevels.ALONE, "S'en sert seule", "Elle s'en sert sans demander, par les apps que tu as acceptées et vers les sites de l'entrée seulement."),
    )

    /** Un niveau par son code ; un inconnu vaut « Invisible » (fermé par défaut, comme le serveur). */
    fun level(code: String): LevelWords = LEVELS.firstOrNull { it.code == code } ?: LEVELS[0]

    /** Ce que dit la tuile « Comme la catégorie » et sa phrase. */
    fun asCategory(category: VaultCategory?): String =
        if (category == null) "Comme la catégorie" else "Comme la catégorie · ${level(category.level).label}"

    fun asCategorySays(category: VaultCategory?): String =
        if (category == null) level(VaultLevels.INVISIBLE).says
        else "Comme la catégorie « ${category.name} » : ${level(category.level).says}"

    // ── La santé, la force ──

    /** Ce que « À revoir » signale : libellé, ton, phrase — dans l'ordre de gravité du serveur. */
    data class Health(val code: String, val label: String, val tone: Tone, val says: String)

    val HEALTH: List<Health> = listOf(
        Health("faible", "Faible", Tone.DANGER, "Il se devine en quelques minutes."),
        Health("reutilise", "Réutilisé", Tone.WARN, "Le même mot de passe sert ailleurs dans ton coffre."),
        Health("ancien", "Ancien", Tone.WARN, "Pas changé depuis plus d'un an."),
        Health("2fa", "2FA possible", Tone.INFO, "Le site propose un code 2FA, et l'entrée n'en a pas."),
        Health("doublon", "Doublon", Tone.WARN, "Un import l'a laissée à revoir : une entrée semblable était déjà dans ton coffre."),
    )

    fun health(code: String): Health? = HEALTH.firstOrNull { it.code == code }

    /** Les signaux connus d'une entrée, dans l'ordre de gravité. */
    fun healthOf(flags: List<String>): List<Health> = HEALTH.filter { it.code in flags }

    /** Ce qui touche la valeur elle-même (« Changer le mot de passe ») : faible, réutilisé, ancien. */
    val VALUE_FLAGS = setOf("faible", "reutilise", "ancien")

    data class Strength(val label: String, val tone: Tone, val percent: Int)

    fun strength(code: String): Strength? = when (code) {
        "forte" -> Strength("Fort", Tone.OK, 100)
        "moyenne" -> Strength("Moyen", Tone.WARN, 55)
        "faible" -> Strength("Faible", Tone.DANGER, 20)
        else -> null
    }

    // ── Les sortes ──

    fun kindLabel(kind: String): String = when (kind) {
        VaultKinds.KEY -> "Clé d'API"
        VaultKinds.NOTE -> "Note sécurisée"
        VaultKinds.SSH -> "Clé SSH"
        else -> "Identifiant"
    }

    /** Le libellé de la valeur d'une entrée : son mot de passe, sa clé, sa note. */
    fun valueLabel(kind: String): String = when (kind) {
        VaultKinds.KEY -> "Clé"
        VaultKinds.SSH -> "Clé privée"
        VaultKinds.NOTE -> "Note"
        else -> "Mot de passe"
    }

    /** La ligne sous le nom d'une entrée de la liste : son identifiant, « Clé d'API · site », « Note sécurisée » ; une
     *  entrée d'un autre dit de qui ; une carte du code 2FA le dit. */
    fun subtitle(x: VaultEntry): String {
        val base = when {
            x.card?.code == true -> "Code 2FA"
            x.kind == VaultKinds.NOTE -> "Note sécurisée"
            x.kind == VaultKinds.KEY -> listOfNotNull("Clé d'API", x.sites.firstOrNull()).joinToString(" · ")
            x.kind == VaultKinds.SSH -> listOf("Clé SSH", x.login).filter { it.isNotBlank() }.joinToString(" · ")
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
        if (cat != null) return if (cat == 0) "Hors catégorie" else categories.firstOrNull { it.id == cat }?.name ?: "Une catégorie"
        return when (view) {
            VaultViews.FAVORITES -> "Favoris"
            VaultViews.RECEIVED -> "Partagées avec moi"
            VaultViews.SHARING -> "Que tu partages"
            VaultViews.HEALTH -> "À revoir"
            else -> "Tout"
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
    fun entries(n: Int): String = if (n > 1) "$n entrées" else "$n entrée"

    /** Le détail d'« À revoir » : « 1 faible, 2 réutilisés, 3 anciens » (les trois qui touchent la valeur). */
    fun reviewDetail(health: Map<String, Int>): String = listOf("faible" to "faible", "reutilise" to "réutilisé", "ancien" to "ancien")
        .mapNotNull { (code, word) -> health[code]?.takeIf { it > 0 }?.let { n -> "$n $word${if (n > 1) "s" else ""}" } }
        .joinToString(", ")

    /** « de Léa et Julien » : qui te partage ce que tu reçois (leurs prénoms, sans doublon). */
    fun fromWhom(received: List<VaultEntry>): String {
        val names = received.map { firstName(it.ownerName) }.filter { it.isNotBlank() }.distinct()
        if (names.isEmpty()) return ""
        val list = if (names.size == 1) names[0] else names.dropLast(1).joinToString(", ") + " et " + names.last()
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

    private val MONTHS = listOf("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")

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
        days <= 0 -> "un an"
        days % 365 == 0 -> (days / 365).let { if (it == 1) "un an" else "$it ans" }
        days == 366 -> "un an"
        days < 365 && days % 30 == 0 -> (days / 30).let { if (it == 1) "un mois" else "$it mois" }
        days == 1 -> "un jour"
        days % 7 == 0 && days < 30 -> (days / 7).let { if (it == 1) "une semaine" else "$it semaines" }
        else -> "$days jours"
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
            days <= 0 -> "Aujourd'hui ${hhmm(ms, zone)}"
            days == 1L -> "Hier ${hhmm(ms, zone)}"
            day(ms, zone).year == day(now, zone).year -> "${shortDate(ms, now, zone)} ${hhmm(ms, zone)}"
            else -> shortDate(ms, now, zone)
        }
    }

    /** Depuis quand : « à l'instant », « il y a 3 semaines », « il y a 8 mois », « il y a 2 ans ». */
    fun since(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return ""
        val minutes = (now - ms) / 60_000
        if (minutes < 1) return "à l'instant"
        if (minutes < 60) return "il y a $minutes min"
        val days = ChronoUnit.DAYS.between(day(ms, zone), day(now, zone))
        return when {
            days <= 0 -> "il y a ${minutes / 60} h"
            days == 1L -> "hier"
            days < 14 -> "il y a $days jours"
            days < 60 -> "il y a ${days / 7} semaines"
            days < 365 -> "il y a ${(days / 30.44).toInt()} mois"
            else -> (days / 365.25).toInt().let { "il y a $it an${if (it > 1) "s" else ""}" }
        }
    }

    /** Jusqu'à quand vaut une carte : « expire dans 23 h », « expire dans 12 min », « échue ». */
    fun expiresWords(until: Long, now: Long): String {
        val left = until - now
        if (left <= 0) return "échue"
        val minutes = (left + 59_999) / 60_000
        if (minutes < 60) return "expire dans $minutes min"
        return "expire dans ${minutes / 60} h"
    }

    // ── L'historique ──

    /** Les filtres de l'historique : la valeur de l'API (vide : tout) et son libellé. */
    val HISTORY_FILTERS: List<Pair<String, String>> = listOf(
        "" to "Tout",
        "elle" to "Mika et les services",
        "personnes" to "Personnes",
        "changements" to "Changements",
    )

    /** L'issue d'un usage : son ton et son mot ; vide : rien à dire. */
    fun outcome(code: String): Pair<Tone, String>? = when (code) {
        "ok" -> Tone.OK to "fait"
        "refuse" -> Tone.DANGER to "refusé"
        "attente" -> Tone.WARN to "accord demandé"
        else -> null
    }

    private val PARTS = mapOf(
        "nom" to "le nom", "name" to "le nom", "cle" to "la clé pour le code", "key" to "la clé pour le code",
        "identifiant" to "l'identifiant", "login" to "l'identifiant", "sites" to "les sites", "notes" to "les notes",
        "code2fa" to "le code 2FA", "totp" to "le code 2FA", "champs" to "les champs en plus",
        "categorie" to "la catégorie", "favori" to "le favori", "icone" to "l'icône",
    )

    private fun quoted(name: String) = "« $name »"

    /** Ce qu'une app ou un service est, d'après `app:<nom>` ou `mcp:<nom>`. */
    private fun linkWords(raw: String): String = when {
        raw.startsWith("app:") -> "l'app ${quoted(raw.removePrefix("app:"))}"
        raw.startsWith("mcp:") -> "le service ${quoted(raw.removePrefix("mcp:"))}"
        raw.isNotBlank() -> quoted(raw)
        else -> "une app"
    }

    /** La part ouverte dite par le `detail` d'une ouverture : la valeur (vide), les notes, une version, un champ. */
    private fun openedWhat(detail: String, verb: String): String {
        if (detail.isBlank()) return verb
        if (detail == "notes") return "Notes : ${verb.lowercase()}"
        Regex("^version (\\d+)$").find(detail)?.let { return "Version ${it.groupValues[1]} : ${verb.lowercase()}" }
        return "${quoted(detail)} : ${verb.lowercase()}"
    }

    /** Ce qui s'est passé, en mots (jamais une valeur : le serveur n'en met aucune dans une ligne). */
    fun historyText(line: HistoryLine, kind: String = VaultKinds.LOGIN): String {
        val app = line.app.ifBlank { if (line.via.startsWith("app:")) line.via.removePrefix("app:") else "" }
        val by = when {
            app.isNotBlank() -> " par l'app ${quoted(app)}"
            line.via.startsWith("mcp:") -> " par le service ${quoted(line.via.removePrefix("mcp:"))}"
            else -> ""
        }
        val about = line.about.ifBlank { line.detail.split(" ").firstOrNull().orEmpty() }
        val value = when (kind) {
            VaultKinds.KEY -> "Clé changée"
            VaultKinds.NOTE -> "Note changée"
            else -> "Mot de passe changé"
        }
        val version = Regex("version (\\d+)").find(line.detail)?.groupValues?.get(1)
        return when (line.action) {
            "creee" -> "Créée"
            "importee" -> if (line.detail.isNotBlank()) "Importée (${line.detail})" else "Importée"
            "modifiee" -> line.detail.split(",").mapNotNull { PARTS[it.trim()] }.let { if (it.isEmpty()) "Modifiée" else "Modifiée : ${it.joinToString(", ")}" }
            "valeur" -> if (version != null) "$value (version $version)" else value
            "restauree" -> if (version != null) "Version $version restaurée" else "Ancienne version restaurée"
            "niveau" -> if (line.detail.isNotBlank() && line.detail != "categorie") "Pour Mika : ${level(line.detail).label}" else "Pour Mika : comme sa catégorie"
            "partagee" -> {
                val lv = line.detail.split(" ").getOrNull(1)
                "Partagée avec $about" + when (lv) {
                    VaultAccess.EDIT -> " (Modifier)"
                    VaultAccess.USE -> " (Utiliser)"
                    else -> ""
                }
            }
            "partage_retire" -> "Partage retiré : $about"
            "carte" -> if (line.detail.endsWith(" code2fa")) "Carte du code 2FA tendue à $about" else "Carte à usage limité tendue à $about"
            "carte_retiree" -> "Carte retirée : $about"
            "lien" -> "Accepté : ${linkWords(line.detail)} peut s'en servir"
            "lien_retire" -> "Retiré : ${linkWords(line.detail)} ne peut plus s'en servir"
            "revelee" -> openedWhat(line.detail, "Révélé")
            "copiee" -> openedWhat(line.detail, "Copié")
            "code" -> "Code 2FA montré"
            "envoyee" -> if (line.outcome == "refuse") {
                "Refusé" + (if (by.isNotEmpty()) " : envoyé$by" else "") + (if (line.detail.isNotBlank()) " (${line.detail})" else "")
            } else {
                "Envoyé$by"
            }
            "passee" -> "${if (line.detail.endsWith(" code")) "Code 2FA passé" else "Passé"} par Mika"
            "accord_demande" -> when (line.outcome) {
                "refuse" -> "Accord refusé" + (if (by.isNotEmpty()) " pour ${by.removePrefix(" par ")}" else "")
                "ok" -> "Accepté cette fois$by"
                else -> "Accord demandé" + (if (by.isNotEmpty()) " pour ${by.removePrefix(" par ")}" else "")
            }
            "remplie" -> "Rempli par l'extension"
            else -> line.action
        }
    }

    /** Qui l'a fait : « Toi », « Mika », « Léa Moreau », « Service « Factures » ». */
    fun whoWords(line: HistoryLine): String = when (line.whoKind) {
        WhoKinds.ME -> "Toi"
        WhoKinds.HER -> "Mika"
        WhoKinds.SERVICE -> "Service ${quoted(line.whoName)}"
        else -> line.whoName.ifBlank { line.who }
    }

    private val VIA = mapOf("web" to "web", "android" to "Android", "chat" to "carte du chat", "import" to "import", "console" to "console")

    /** Par où, vers quoi : « web », « Android », « vers espace-client.edf.fr ». */
    fun viaWords(line: HistoryLine): String {
        val parts = mutableListOf<String>()
        if (line.via.isNotBlank() && !line.via.startsWith("app:") && !line.via.startsWith("mcp:")) parts += VIA[line.via] ?: line.via
        if (line.host.isNotBlank()) parts += "vers ${line.host}"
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

    fun shareLevelLabel(level: String): String = if (level == VaultAccess.EDIT) "Modifier" else "Utiliser"

    /** Ce qu'un partage permet, dit à qui le reçoit (l'onglet Partages d'une entrée reçue). */
    fun shareSays(level: String): String =
        if (level == VaultAccess.EDIT) "la révéler, la copier, et changer sa valeur" else "la révéler et la copier"

    /** « Partagée avec Léa, Julien (24 h) » : à qui elle va, sa catégorie comprise, et ses cartes en cours. */
    fun sharedWith(s: EntryShares?, cardHours: Int): String {
        if (s == null) return ""
        val names = s.shares.map { firstName(it.name).ifBlank { it.name } } + s.cards.map { "${firstName(it.name).ifBlank { it.name }} ($cardHours h)" }
        return names.distinct().joinToString(", ")
    }

    /** Une app ou un service qui s'en sert : sa sorte, depuis quand, combien d'envois, le dernier. */
    fun linkSays(l: EntryLink, now: Long): String {
        val what = if (l.kind == "mcp") "service MCP" else "app de la Forge"
        val parts = mutableListOf(what)
        if (l.created > 0) parts += "acceptée le ${shortDate(l.created, now)}"
        parts += when (l.uses) {
            0 -> "jamais servie"
            1 -> "1 envoi"
            else -> "${l.uses} envois"
        }
        if (l.used > 0) parts += "le dernier ${since(l.used, now)}"
        return parts.joinToString(" · ")
    }

    /** Ce qu'on peut faire d'une entrée qu'on reçoit, dit dans l'onglet Partages. */
    fun receivedSays(owner: String, level: String): String {
        val who = firstName(owner).ifBlank { "Son propriétaire" }
        return "Tu peux ${shareSays(level)}. $who voit dans son historique quand tu t'en sers."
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
        val name = note.text.ifBlank { "une entrée" }
        val what = if (note.code) "le code 2FA de « $name »" else "« $name » du Coffre"
        return "Mika t'a passé $what" + if (note.ref.isEmpty()) " · la carte n'est plus valable" else ""
    }
}
