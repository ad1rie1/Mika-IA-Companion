package fr.qwartz.mika.data.moi.tools

import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.Levels
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.settings.shareWords
import fr.qwartz.mika.data.moi.settings.text
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.net.URI
import java.net.URISyntaxException

/*
 * Les règles pures de Paramètres › Services MCP, portées du client web (`frontend/Web/src/screens/outils/words.ts` et
 * `settings.ts`) : l'état d'un service et de ses outils (ADR 0129), les choix qui partent, ce qu'un service réglé envoie
 * et les en-têtes à redonner (ADR 0236), son nom et son adresse, ses lignes d'accès, ce qu'on te partage. Les mots du
 * serveur sont ceux de `app/domains/tools/api.py`. Tout se teste sur la JVM.
 */

// ── Les services MCP (ADR 0192) ─────────────────────────────────────────

fun stateWords(state: String): Pair<Tone, String> = when (state) {
    "connecte" -> Tone.OK to either("connecté", "connected")
    "jamais" -> Tone.NEUTRAL to either("jamais joint", "never reached")
    "erreur" -> Tone.DANGER to either("erreur", "error")
    "panne" -> Tone.DANGER to either("en panne", "down")
    "incomplet" -> Tone.WARN to either("incomplet", "incomplete")
    "inactif" -> Tone.NEUTRAL to either("inactif", "off")
    else -> Tone.NEUTRAL to state
}

/** Un état qui dit une panne : son détail se montre. */
fun serviceTrouble(state: String): Boolean = state == "erreur" || state == "panne" || state == "incomplet"

/** Ses outils servis (il lit ou il agit), sur combien, et combien attendent qu'on les regarde (jamais choisis, changés). */
data class Served(val served: Int, val total: Int, val review: Int)

fun servedOf(tools: List<ServiceTool>): Served = Served(
    served = tools.count { it.choice == ToolChoices.READ || it.choice == ToolChoices.ACT },
    total = tools.size,
    review = tools.count { it.choice.isEmpty() || it.waiting },
)

val CHOICES: List<Pair<String, String>> = listOf(
    ToolChoices.OFF to either("Coupé", "Off"),
    ToolChoices.READ to either("Il lit", "It reads"),
    ToolChoices.ACT to either("Il agit", "It acts"),
)

fun choiceWords(choice: String): String = CHOICES.firstOrNull { it.first == choice }?.second ?: choice

/** L'état d'un outil : nouveau, changé, coupé, servi. */
fun toolState(t: ServiceTool): Pair<Tone, String> = when {
    t.new -> Tone.INFO to either("nouveau", "new")
    t.changed -> Tone.WARN to either("changé", "changed")
    t.choice == ToolChoices.OFF -> Tone.NEUTRAL to either("coupé", "off")
    else -> Tone.OK to either("servi", "used")
}

/** Le choix qu'un outil montre : aucun s'il attend (nouveau, changé) — le choisir, même comme avant, le décide. */
fun shownChoice(t: ServiceTool): String = if (t.waiting) "" else t.choice

/** Les choix d'outils qui partent : ceux qui ne sont plus ceux que l'outil montrait. */
fun toolChoiceChanges(tools: List<ServiceTool>, picked: Map<String, String>): Map<String, String> =
    tools.mapNotNull { t ->
        val p = picked[t.remote] ?: return@mapNotNull null
        if (p in ToolChoices.ALL && p != shownChoice(t)) t.remote to p else null
    }.toMap()

/**
 * Ce qui part d'un service réglé : ce qui a changé ; des en-têtes seulement s'ils sont tapés (vides : gardés) ;
 * [clearHeaders] : les retirer (ADR 0236), sauf si d'autres sont tapés à leur place.
 */
fun serviceChanges(
    before: Service,
    purpose: String,
    whenToUse: String,
    url: String,
    enabled: Boolean,
    headers: String,
    clearHeaders: Boolean = false,
    vault: List<ServiceVault>? = null,
): JsonObject {
    val out = linkedMapOf<String, JsonElement>()
    if (purpose != before.purpose) out["purpose"] = JsonPrimitive(purpose)
    if (whenToUse != before.whenToUse) out["when_to_use"] = JsonPrimitive(whenToUse)
    if (url.trim() != before.url) out["url"] = JsonPrimitive(url.trim())
    if (enabled != before.enabled) out["enabled"] = JsonPrimitive(enabled)
    if (headers.isNotBlank()) out["secret_headers"] = JsonPrimitive(headers)
    else if (clearHeaders && before.headers) out["clear_headers"] = JsonPrimitive(true)
    if (vault != null) out["vault"] = vaultJson(vault)
    return JsonObject(out)
}

// ── Un en-tête pris dans le coffre (ADR 0329) ───────────────────────────

/** Le jeton d'un service : l'en-tête `Authorization`, précédé de `Bearer `. */
const val VAULT_TOKEN_HEADER = "Authorization"
const val VAULT_BEARER = "Bearer "

/** La cible d'un en-tête nommé (`entete:<Nom>`), et son nom. */
fun vaultHeaderTarget(name: String): String = "entete:${name.trim()}"

fun vaultHeaderOf(target: String): String = target.removePrefix("entete:")

private val HEADER_NAME = Regex("^[A-Za-z0-9-]{1,64}$")

/** Un nom d'en-tête que le serveur accepte (des lettres, des chiffres, des tirets) ; sinon le refus en mots. */
fun vaultHeaderProblem(name: String): String =
    if (HEADER_NAME.matches(name.trim())) "" else either("Un nom d'en-tête : des lettres, des chiffres et des tirets (X-Api-Key).", "A header name: letters, digits and hyphens (X-Api-Key).")

/** La liste entière que `save` reçoit : `[{target, entry, prefix}]` (`[]` : n'en prendre plus aucun). */
fun vaultJson(refs: List<ServiceVault>): JsonArray = JsonArray(
    refs.map { v ->
        JsonObject(
            buildMap {
                put("target", JsonPrimitive(v.target))
                put("entry", JsonPrimitive(v.entry))
                if (v.prefix.isNotEmpty()) put("prefix", JsonPrimitive(v.prefix))
            },
        )
    },
)

/** Ce qu'il prend dans le coffre a-t-il changé (la cible, l'entrée, le préfixe) ? */
fun vaultChanged(before: List<ServiceVault>, now: List<ServiceVault>): Boolean =
    before.map { Triple(it.target, it.entry, it.prefix) } != now.map { Triple(it.target, it.entry, it.prefix) }

/** Ce que dit le choix d'une entrée quand l'adresse mène ailleurs (le serveur refuse tant qu'on ne la redonne pas). */
val VAULT_TO_RETYPE = either("à redonner : l'adresse a changé — choisis de nouveau l'entrée (ou retire-la)", "to give again: the address has changed — choose the entry again (or remove it)")

/**
 * Ce qu'il prend dans le coffre, à redonner avant d'envoyer [changes] : son adresse mène ailleurs et l'entrée n'a pas été
 * choisie de nouveau ([picked]) — la liste ne part pas, ou part sans ce choix (changer le type d'en-tête la fait partir
 * telle quelle, et le serveur y verrait l'entrée redonnée). Une valeur ne suit pas une adresse qui change d'hôte sans
 * qu'on la redonne (ADR 0236) ; n'en prendre plus aucune (`[]`) passe.
 */
fun vaultToRetype(before: Service, changes: JsonObject, picked: Boolean): Map<String, String> {
    if (before.vault.isEmpty() || "url" !in changes) return emptyMap()
    if (urlOrigin(changes.text("url").orEmpty()) == urlOrigin(before.url)) return emptyMap()
    val sent = changes["vault"] as? JsonArray ?: return mapOf("vault" to VAULT_TO_RETYPE)
    return if (picked || sent.isEmpty()) emptyMap() else mapOf("vault" to VAULT_TO_RETYPE)
}

/** Où une adresse mène : son schéma, son hôte, son port (celui du schéma s'il n'en dit pas). Illisible : elle-même. */
fun urlOrigin(url: String): String = try {
    val u = URI(url.trim())
    val scheme = u.scheme?.lowercase().orEmpty()
    val host = (u.host ?: u.rawAuthority?.substringAfterLast('@')?.substringBefore(':')).orEmpty().lowercase()
    val port = if (u.port >= 0) u.port else DEFAULT_PORTS[scheme] ?: -1
    "$scheme://$host:$port"
} catch (_: URISyntaxException) {
    url.trim().lowercase()
}

private val DEFAULT_PORTS = mapOf("https" to 443, "http" to 80)

/** Ce que dit le champ des en-têtes quand l'adresse mène ailleurs (les mots du serveur, `app/domains/tools/api.py`). */
val HEADERS_TO_RETYPE = either("à redonner : l'adresse a changé (ou à retirer)", "to give again: the address has changed (or remove it)")

/**
 * Les en-têtes gardés d'un service à redonner avant d'envoyer [changes] (ADR 0236) : son adresse mène ailleurs — un
 * autre hôte, schéma ou port — et ni de nouveaux en-têtes ni leur retrait ne partent ; le serveur refuserait (400). Un
 * autre chemin sur le même serveur, ou un service sans en-têtes gardés, ne redemande rien.
 */
fun headersToRetype(before: Service, changes: JsonObject): Map<String, String> {
    if (!before.headers || "url" !in changes || "secret_headers" in changes || "clear_headers" in changes) return emptyMap()
    return if (urlOrigin(changes.text("url").orEmpty()) == urlOrigin(before.url)) emptyMap() else mapOf("secret_headers" to HEADERS_TO_RETYPE)
}

/** Les bornes de l'API pour brancher un service (en caractères) : au-delà, elle refuse. */
object McpLimits {
    const val NAME = 24
    const val PURPOSE = 1024
    const val URL = 500
    const val HEADERS = 8000
}

private val SERVICE_NAME = Regex("^[a-z][a-z0-9_]{0,23}$")

/** Le nom d'un service : il entre dans le nom de ses outils (`mcp_<nom>_<outil>`). */
fun serviceNameProblem(name: String): String = when {
    name.isEmpty() -> either("Un nom court.", "A short name.")
    SERVICE_NAME.matches(name) -> ""
    else -> either("Des minuscules, chiffres et _, en commençant par une lettre (24 au plus).", "Lowercase letters, digits and _, starting with a letter (24 at most).")
}

fun urlProblem(url: String): String = when {
    url.isBlank() -> either("Son adresse.", "Its address.")
    Regex("""^https://\S+$""", RegexOption.IGNORE_CASE).matches(url.trim()) -> ""
    else -> either("Une adresse https://… (l'adresse MCP « streamable HTTP » du service).", "An https://… address (the service's “streamable HTTP” MCP address).")
}

/** Qui une ligne désigne : « toi » pour la tienne — l'API le dit (`mine`), jamais un nom comparé. */
fun whoWords(a: AccessLine): String = if (a.mine) either("toi", "you") else a.who.ifBlank { either("tout le monde", "everyone") }

/** Avec qui il est partagé : ses lignes qui ne sont pas la tienne. */
fun sharedWith(s: Service): String = s.access.filter { it.who.isNotBlank() && !it.mine }.joinToString(", ") { it.who }

/** La ligne par défaut d'un service : fermée (personne d'autre), ou ce qu'elle ouvre. */
fun defaultWords(d: AccessLine?): String =
    if (d == null || (d.read == "non" && d.act == "non")) either("fermé : personne d'autre", "closed: no one else")
    else either("il lit : ${d.readWords} · il agit : ${d.actWords} · ${d.keepWords}", "it reads: ${d.readWords} · it acts: ${d.actWords} · ${d.keepWords}")

/** Ce que son niveau lui ouvre d'un service qu'on lui partage, en une phrase. */
fun receivedSentence(r: ReceivedService): String {
    val owner = r.ownerName.ifBlank { either("Son propriétaire", "Its owner") }
    val what = if (r.level == Levels.USE) {
        either("Mika s'en sert pour toi : ses outils qui lisent, et ceux qui agissent.", "Mika uses it for you: its tools that read, and those that act.")
    } else {
        either("Mika s'en sert pour toi, seulement ses outils qui lisent.", "Mika uses it for you, only its tools that read.")
    }
    return either("$owner te l'a ouvert : ${shareWords(r.level).lowercase()}. $what Seul son propriétaire le règle.", "$owner opened it to you: ${shareWords(r.level).lowercase()}. $what Only its owner can configure it.")
}

/** Pour toi, ce qu'elle fait d'un outil servi d'un service partagé : ce que dit ta ligne. */
fun forYou(r: ReceivedService, choice: String): String =
    (if (choice == ToolChoices.ACT) r.line.actWords else r.line.readWords).ifBlank { either("non", "no") }

// ── Ses formulaires ─────────────────────────────────────────────────────

val SERVICE_LABELS: Map<String, String> = mapOf(
    "name" to either("Son nom", "Its name"), "purpose" to either("À quoi il lui sert", "What she uses it for"), "when_to_use" to either("Quand y penser", "When to think of it"), "url" to either("Adresse", "Address"),
    "headers" to either("En-têtes secrets", "Secret headers"), "secret_headers" to either("En-têtes secrets", "Secret headers"), "enabled" to either("Actif", "Active"),
    "vault" to either("Pris dans le Coffre", "Taken from the Vault"),
)
