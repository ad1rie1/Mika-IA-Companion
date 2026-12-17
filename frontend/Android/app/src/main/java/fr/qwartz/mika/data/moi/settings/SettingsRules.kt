package fr.qwartz.mika.data.moi.settings

import fr.qwartz.mika.core.clauses
import fr.qwartz.mika.core.either
import fr.qwartz.mika.core.labelled
import fr.qwartz.mika.data.moi.Levels
import fr.qwartz.mika.data.moi.firstName
import fr.qwartz.mika.data.moi.mail.MailBox
import fr.qwartz.mika.data.moi.servers.ServerShares
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.teams.TeamsAccount
import fr.qwartz.mika.data.moi.tools.Service
import fr.qwartz.mika.data.moi.tools.Services
import fr.qwartz.mika.data.moi.vault.VaultAccess
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/*
 * Les règles pures que les pages de Paramètres partagent, portées du client web sans les réinventer
 * (`frontend/Web/src/shared/sharing.ts`, `shared/settings.ts`, `shared/sendrules.ts`, `screens/parametres/account.ts`) :
 * les niveaux d'un partage et ce qu'ils ouvrent, ce qu'un formulaire a changé, les refus par champ, ton compte, la
 * règle d'envoi d'un compte (ADR 0207) et sa version, les lignes de la page racine. Celles d'un domaine sont dans son
 * paquet : `mail/MailSettingsRules.kt`, `teams/TeamsSettingsRules.kt`, `tools/ToolsSettingsRules.kt`,
 * `phone/PhoneSettingsRules.kt`. Les codes sont ceux du moteur (`vocab/access.py`, `app/me/`). Tout se teste sur la JVM.
 */

// ── Les partages (ADR 0188) ─────────────────────────────────────────────

/** Les niveaux d'un partage : lire ; lire et préparer ; s'en servir. */
val SHARE_LEVELS: List<Pair<String, String>> = listOf(
    Levels.READ to either("Lire", "Read"),
    Levels.PREPARE to either("Lire et préparer", "Read and draft"),
    Levels.USE to either("S'en servir", "Use"),
)

/** Les niveaux d'un partage du Coffre (les siens, `SHARES` du serveur) : la révéler et la copier ; en plus, la changer. */
val VAULT_SHARE_LEVELS: List<Pair<String, String>> = listOf(
    VaultAccess.USE to either("Utiliser", "Use"),
    VaultAccess.EDIT to either("Modifier", "Edit"),
)

/** Les niveaux d'une machine du bastion (ADR 0331) : s'y connecter sans voir aucun secret ; en plus, la régler. */
val MACHINE_SHARE_LEVELS: List<Pair<String, String>> = ServersWords.SHARE_LEVELS

/** Un service se partage pour lire ou pour s'en servir, jamais « préparer » (le serveur refuserait : 400) ; le Coffre
 *  et les machines ont les leurs. */
fun shareLevelsFor(kind: String): List<Pair<String, String>> = when (kind) {
    ShareKinds.VAULT -> VAULT_SHARE_LEVELS
    ShareKinds.SERVERS -> MACHINE_SHARE_LEVELS
    else -> SHARE_LEVELS.filter { (k, _) -> kind != ShareKinds.MCP || k != Levels.PREPARE }
}

/** « Lire », « Lire et préparer », « S'en servir », « Utiliser », « Modifier », « Se connecter », « Administrer » ;
 *  « Propriétaire » pour la sienne. */
fun shareWords(level: String): String =
    if (level == Levels.OWNER) either("Propriétaire", "Owner") else (SHARE_LEVELS + VAULT_SHARE_LEVELS + MACHINE_SHARE_LEVELS).firstOrNull { it.first == level }?.second ?: level

fun kindWords(kind: String): String = when (kind) {
    ShareKinds.TEAMS -> either("Compte Teams", "Teams account")
    ShareKinds.MCP -> "Service"
    ShareKinds.AGENDA -> either("Agenda", "Calendar")
    ShareKinds.VAULT -> either("Coffre", "Vault")
    ShareKinds.SERVERS -> "Machine"
    else -> either("Boîte", "Mailbox")
}

/** « Boîte « Pro » », « Service « meteo » », « Coffre « EDF » » ; une catégorie du Coffre (le serveur la nomme déjà
 *  « catégorie « Famille » ») : « Coffre · catégorie « Famille » ». */
fun whatLabel(kind: String, title: String): String =
    if (kind == ShareKinds.VAULT && title.startsWith(VAULT_CATEGORY_TITLE)) "${kindWords(kind)} · $title" else either("${kindWords(kind)} « $title »", "${kindWords(kind)} “$title”")

/** Le début du nom que le serveur donne au partage d'une catégorie du Coffre (`app/domains/vault/sharing.py`). */
private val VAULT_CATEGORY_TITLE = either("catégorie « ", "category “")

/** Ce que la personne pourra, dit en une phrase (la fenêtre « Partager »). */
fun sharePhrase(kind: String, title: String, person: String, level: String): String {
    val first = firstName(person).ifEmpty { person }
    if (kind == ShareKinds.VAULT) {
        val what = if (title.startsWith(VAULT_CATEGORY_TITLE)) either("toute la $title", "the whole $title") else either("« $title »", "“$title”")
        val more = if (level == VaultAccess.EDIT) either(", et en changer la valeur", ", and change the value") else ""
        return either("$first pourra révéler et copier $what dans son Coffre (« Partagées avec moi »)$more.", "$first will be able to reveal and copy $what in their Vault (“Shared with me”)$more.")
    }
    if (kind == ShareKinds.SERVERS) {
        val more = if (level == ServerShares.ADMIN) either(", et la régler : comptes, procédures", ", and configure it: accounts, procedures") else ""
        return either("$first verra « $title » dans ses Serveurs, pour s'y connecter sans jamais voir un secret$more. Ses sessions s'enregistrent.", "$first will see “$title” in their Servers and can connect without ever seeing a secret$more. Their sessions are recorded.")
    }
    val where = when (kind) {
        ShareKinds.MCP -> either("dans ses Outils", "in their Tools")
        ShareKinds.TEAMS -> either("dans son Teams", "in their Teams")
        ShareKinds.AGENDA -> either("dans son Agenda", "in their Calendar")
        else -> either("dans son Mail", "in their Mail")
    }
    val can = when (level) {
        Levels.READ -> if (kind == ShareKinds.MCP) {
            either("pour que Mika s'en serve pour lire, en tête-à-tête avec elle ou lui", "so that Mika can use it to read, one-to-one with them")
        } else {
            either("en lecture seule : ni répondre ni ranger", "read only: no replying or filing")
        }
        Levels.PREPARE -> either("en lecture, et Mika pourra lui préparer des réponses que tu approuveras", "to read, and Mika will be able to draft replies for them that you approve")
        else -> if (kind == ShareKinds.MCP) {
            either("pour que Mika s'en serve pour elle ou lui, sur son accord pour ce qui agit", "so that Mika can use it for them, with their approval for anything that acts")
        } else {
            either("pour que Mika s'en serve pour elle ou lui, en tête-à-tête, comme pour toi", "so that Mika can use it for them, one-to-one, as she does for you")
        }
    }
    return either("$first verra « $title » $where, $can.", "$first will see “$title” $where, $can.")
}

/** Ce qu'elle peut partager : ses boîtes, ses comptes Teams, ses services ; [common] : « à toi », déjà à chacune de ses
 *  propriétaires, qui ne se la partagent pas. */
data class Shareable(val kind: String, val key: String, val title: String, val sub: String, val common: Boolean = false)

fun shareables(boxes: List<MailBox>, accounts: List<TeamsAccount>, services: List<Service>): List<Shareable> =
    boxes.filter { it.own }.map { Shareable(ShareKinds.MAIL, it.key, it.name.ifBlank { it.key }, it.address, it.common) } +
        accounts.filter { it.own }.map {
            Shareable(ShareKinds.TEAMS, it.key, it.name.ifBlank { it.key }, if (it.selfName.isNotBlank()) either("ton nom dans Teams : ${it.selfName}", "your name in Teams: ${it.selfName}") else "", it.common)
        } +
        services.map { Shareable(ShareKinds.MCP, it.name, it.name, it.purpose) }

/** À qui partager : tout le monde, sauf, pour une ressource « à toi », ses propriétaires — elle est déjà à elles. */
fun sharePeople(common: Boolean, people: List<Person>): List<Person> = if (common) people.filterNot { it.owner } else people

/**
 * Un partage qu'on change ne se change plus quand sa personne n'a plus de compte actif, ou quand elle est devenue une
 * des propriétaires de ce qui est « à toi » : il se retire seulement (un niveau vide).
 */
fun shareGone(share: GivenShare, people: List<Person>, common: Boolean): Boolean {
    val person = people.firstOrNull { it.person == share.person } ?: return true
    return common && person.owner
}

/** Ce qu'ouvre ce qu'on te partage : une boîte dans Mail, un compte dans Teams, un service sur sa page, un agenda dans
 *  l'Agenda, une entrée ou une catégorie dans le Coffre. */
enum class ShareOpens { MAIL, TEAMS, SERVICE, AGENDA, VAULT, SERVERS }

fun openOf(kind: String): ShareOpens = when (kind) {
    ShareKinds.TEAMS -> ShareOpens.TEAMS
    ShareKinds.MCP -> ShareOpens.SERVICE
    ShareKinds.AGENDA -> ShareOpens.AGENDA
    ShareKinds.VAULT -> ShareOpens.VAULT
    ShareKinds.SERVERS -> ShareOpens.SERVERS
    else -> ShareOpens.MAIL
}

/** La machine d'un partage du bastion (`machine:<n>`) ; `null` : une clé illisible. */
fun machineOfShare(key: String): Int? = key.removePrefix("machine:").takeIf { key.startsWith("machine:") }?.toIntOrNull()?.takeIf { it > 0 }

// ── Les formulaires ─────────────────────────────────────────────────────

/** Ce qui a changé d'un formulaire : les champs dont la valeur n'est plus celle de départ. */
fun changes(before: JsonObject, after: JsonObject): JsonObject = JsonObject(after.filter { (k, v) -> before[k] != v })

/** Les messages d'un refus, par champ : la dernière partie du chemin (`accounts.pro.imap_port` → `imap_port`). */
fun fieldErrors(fields: Map<String, String>): Map<String, String> {
    val out = linkedMapOf<String, String>()
    for ((path, message) in fields) {
        val name = path.substringAfterLast('.').ifEmpty { path }
        out[name] = out[name]?.let { clauses(listOf(it, message)) } ?: message
    }
    return out
}

/** Ce qu'un refus dit d'un champ que le formulaire ne montre pas : à dire à part (« Port IMAP : … »). */
fun unplaced(errors: Map<String, String>, shown: Set<String>, labels: Map<String, String>): List<String> =
    errors.filterKeys { it !in shown }.map { (k, v) -> labelled(labels[k] ?: k, v) }

/** Le toast d'un refus de formulaire : son message, et ce qui n'a pas trouvé sa place sous un champ. */
fun refusalToast(message: String, rest: List<String>): String = if (rest.isEmpty()) message else "$message (${clauses(rest)})"

// ── Le compte ───────────────────────────────────────────────────────────

val PASSWORD_HELP = either("8 caractères au moins, pas seulement des chiffres, sans ton identifiant dedans.", "At least 8 characters, not only digits, and without your username in it.")

/** La question que « Lui demander » pose dans le chat. */
val ASK_ME = either("Qu'est-ce que tu sais de moi ?", "What do you know about me?")

/** Ce que le serveur accepte d'un nom (au-delà : 400). */
const val NAME_MAX = 120

/** Ce que le serveur accepte d'un mot de passe (au-delà : 400, jamais coupé). */
const val PASSWORD_MAX = 200

fun nameProblem(name: String): String? = when {
    name.isBlank() -> either("un nom", "a name")
    name.trim().length > NAME_MAX -> either("$NAME_MAX caractères au plus", "$NAME_MAX characters at most")
    else -> null
}

/** Ce qui manque avant de changer son mot de passe, par champ. */
fun passwordProblems(current: String, password: String, again: String): Map<String, String> {
    val out = linkedMapOf<String, String>()
    if (current.isEmpty()) out["current"] = either("ton mot de passe actuel", "your current password")
    if (password.isEmpty()) out["password"] = either("le nouveau", "the new one") else if (password != again) out["again"] = either("les deux ne sont pas les mêmes", "the two don't match")
    return out
}

/** Ton rôle, en une phrase. */
fun roleHelp(owner: Boolean, operator: Boolean): String = when {
    operator -> either("Un opérateur parle avec elle et ouvre aussi la console : tout ce qu'elle vit, sa configuration, les approbations et les apps.", "An operator talks with her and can also open the console: everything she goes through, her configuration, approvals and apps.")
    owner -> either("Une de ses propriétaires : ce qui est « à toi » est à toi.", "One of her owners: what is “yours” is yours.")
    else -> either("Une personne qui a un compte : ce que tu branches ici est à toi seule.", "Someone with an account: what you connect here is yours alone.")
}

// ── Comment part ce qu'elle prépare (ADR 0207) ──────────────────────────

enum class RulesKind { MAIL, TEAMS }

/** Ce qu'on règle d'une ligne : préparer d'elle-même, comment ça part. */
data class RuleEdit(val prepare: Boolean, val reply: String)

val RuleLine.edit: RuleEdit get() = RuleEdit(prepare, reply)

/** Comment ça part, dans les mots du moteur (`vocab.access.REPLY_WORDS`). */
private val SENDS = listOf(
    Replies.ASK to either("ton accord", "your approval"),
    Replies.ALONE to either("seule", "on her own"),
    Replies.DRAFT to either("brouillon — c'est toi qui l'envoies", "draft — you send it yourself"),
    Replies.NO to either("non", "no"),
)

/** Les choix d'une ligne : le courrier n'a pas de brouillon que tu envoies toi-même — sauf sur une ligne qui l'a déjà,
 *  qu'on montre telle qu'elle est. */
fun sendChoices(kind: RulesKind, current: String): List<Pair<String, String>> =
    SENDS.filter { (k, _) -> k != Replies.DRAFT || kind == RulesKind.TEAMS || current == Replies.DRAFT }

fun replyWords(reply: String): String = SENDS.firstOrNull { it.first == reply }?.second ?: reply

/** Qui (et quand) une ligne désigne : « Tout le monde » sans qui ; « toujours » ne se dit pas. */
fun ruleWho(line: RuleLine): String =
    listOf(line.who.ifBlank { either("Tout le monde", "Everyone") }, line.whenWords.takeIf { it.isNotBlank() && it != either("toujours", "always") }.orEmpty())
        .filter { it.isNotBlank() }.joinToString(" · ")

/** Ce que dit une ligne une fois réglée : « préparer : oui · envoi : ton accord ». */
fun ruleSummary(edit: RuleEdit): String = either("préparer : ${if (edit.prepare) "oui" else "non"} · envoi : ${replyWords(edit.reply)}", "prepare: ${if (edit.prepare) "yes" else "no"} · sending: ${replyWords(edit.reply)}")

/** Une case de la règle a bougé. */
fun ruleChanged(rules: SendRules, lines: List<RuleEdit>, default: RuleEdit): Boolean =
    rules.lines.map { it.edit } != lines || rules.default.edit != default

/**
 * Ce qui part au serveur quand la règle a bougé : toute la règle, avec l'empreinte de celle qu'on a lue. `null` quand
 * les choix ne sont pas ceux de cette règle (pas une entrée par ligne) : rien ne part, l'écran le dit en mots — jamais
 * une exception qui ferait tomber l'app.
 */
fun ruleBody(rules: SendRules, lines: List<RuleEdit>, default: RuleEdit): JsonObject? {
    if (lines.size != rules.lines.size) return null
    fun choice(e: RuleEdit) = JsonObject(mapOf("prepare" to JsonPrimitive(e.prepare), "reply" to JsonPrimitive(e.reply)))
    return JsonObject(
        mapOf(
            "canal" to JsonPrimitive(rules.canal),
            "version" to JsonPrimitive(rules.version),
            "lines" to JsonArray(lines.map(::choice)),
            "default" to choice(default),
        ),
    )
}

/** L'aide sous la règle : dans quel ordre elle se lit, ce qui se règle ici, d'où elle vient. */
fun rulesHelp(rules: SendRules, kind: RulesKind): String {
    val where = if (kind == RulesKind.TEAMS) "Teams" else "Mail"
    val origin = when {
        rules.set -> ""
        rules.common -> either(" Ce compte suit la règle de tout ${if (kind == RulesKind.TEAMS) "Teams" else "le courrier"}, réglée dans la console : l'enregistrer ici lui en donne une à lui.", " This account follows the rule for all ${if (kind == RulesKind.TEAMS) "Teams" else "mail"}, set in the console: saving here gives it one of its own.")
        else -> either(" Elle n'a jamais été réglée : c'est sa règle de départ.", " It has never been set: this is its initial rule.")
    }
    val mail = if (kind == RulesKind.MAIL) either(" Le courrier n'a pas de brouillon que tu envoies toi-même : « ton accord » en tient lieu.", " Mail has no drafts that you send yourself: “your approval” takes their place.") else ""
    return either("Lue de haut en bas : la première ligne qui correspond décide. Tu règles ici ce qu'elle prépare d'elle-même et comment ça part ; ", "Read from top to bottom: the first matching line decides. Here you set what she prepares on her own and how it goes out; ") +
        either("qui écrit et l'ordre des lignes se règlent dans la console.$mail Ce qu'elle prépare se relit dans $where, dans « Ses brouillons ».$origin", "who writes and the order of the lines are set in the console.$mail What she prepares is reviewed in $where, under “Her drafts”.$origin")
}

// ── Une boîte dans la liste de Paramètres ───────────────────────────────

/**
 * Le non-lu de la réception d'une boîte. Il reste ici, pas avec les autres règles d'une boîte (`mail/MailSettingsRules.kt`,
 * qui l'importe d'ici) : Mail a déjà un `unseenOf` de même signature (`mail/MailRules.kt`, le premier dossier de
 * réception), quand celui-ci additionne tous les dossiers de réception.
 */
fun unseenOf(b: MailBox): Int = b.folders.filter { it.role == "inbox" || it.name == "INBOX" }.sumOf { it.unseen }

// ── La page racine ──────────────────────────────────────────────────────

/** « 3 à toi · 1 partagée avec toi » ; « aucune boîte ». */
fun boxesSummary(boxes: List<MailBox>): String {
    val own = boxes.count { it.own }
    val shared = boxes.size - own
    return listOfNotNull(
        if (own > 0) either("$own à toi", "$own of yours") else null,
        if (shared > 0) either("$shared partagée${if (shared > 1) "s" else ""} avec toi", "$shared shared with you") else null,
    ).joinToString(" · ").ifEmpty { either("aucune boîte", "no mailboxes") }
}

/** Les noms de tes comptes, et combien on t'en partage ; « aucun compte ». */
fun teamsSummary(accounts: List<TeamsAccount>): String {
    val own = accounts.filter { it.own }.map { it.name.ifBlank { it.key } }
    val shared = accounts.count { !it.own }
    return listOfNotNull(
        own.takeIf { it.isNotEmpty() }?.joinToString(", "),
        if (shared > 0) either("$shared partagé${if (shared > 1) "s" else ""} avec toi", "$shared shared with you") else null,
    ).joinToString(" · ").ifEmpty { either("aucun compte", "no accounts") }
}

/** « Rando Cassel → Julien · Météo → Léa », deux au plus puis combien d'autres ; ce qu'on te partage ; « rien ». */
fun sharesSummary(shares: Shares): String {
    val given = shares.given.map { "${it.title} → ${firstName(it.name).ifEmpty { it.name }}" }
    val shown = given.take(2) + (if (given.size > 2) listOf("+${given.size - 2}") else emptyList())
    val received = shares.received.size
    return listOfNotNull(
        shown.takeIf { it.isNotEmpty() }?.joinToString(" · "),
        if (received > 0) either("$received partagé${if (received > 1) "s" else ""} avec toi", "$received shared with you") else null,
    ).joinToString(" · ").ifEmpty { either("rien de partagé", "nothing shared") }
}

/** Les noms de tes services, et combien on t'en partage ; « aucun service ». */
fun servicesSummary(services: Services): String = listOfNotNull(
    services.items.map { it.name }.takeIf { it.isNotEmpty() }?.joinToString(", "),
    services.received.size.takeIf { it > 0 }?.let { either("$it partagé${if (it > 1) "s" else ""} avec toi", "$it shared with you") },
).joinToString(" · ").ifEmpty { either("aucun service", "no services") }

/** Le texte d'une réponse sans corps (un `ok` muet) : son message, sinon [fallback]. */
fun doneText(message: String, fallback: String): String = message.ifBlank { fallback }

/** La valeur d'un champ texte d'un objet JSON (pour les tests et les toasts). */
internal fun JsonObject.text(key: String): String? = (this[key] as? JsonPrimitive)?.contentOrNull
