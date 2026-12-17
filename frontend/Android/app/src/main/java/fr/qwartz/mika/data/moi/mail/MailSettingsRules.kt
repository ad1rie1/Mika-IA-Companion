package fr.qwartz.mika.data.moi.mail

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.Levels
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.ago
import fr.qwartz.mika.data.moi.firstName
import fr.qwartz.mika.data.moi.ofName
import fr.qwartz.mika.data.moi.settings.changes
import fr.qwartz.mika.data.moi.settings.unseenOf
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject

/*
 * Les règles pures de Paramètres › Boîtes mail, portées du client web sans les réinventer
 * (`frontend/Web/src/screens/mail/words.ts` et `settings.ts`) : l'état d'une boîte, comment elle y écrit, une boîte
 * qu'on te partage, ses fournisseurs et leurs préréglages, une boîte nouvelle, ses dossiers, ce qu'un formulaire en
 * envoie, ses bornes, les secrets à redonner, les noms de ses champs. Les codes sont ceux du moteur
 * (`adapters/mail/config.py`, `app/domains/mail/account_settings.py`). Tout se teste sur la JVM.
 */

// ── Les boîtes ──────────────────────────────────────────────────────────

/** Son état : inactive, incomplète, en erreur, prête. */
fun boxState(enabled: Boolean, ready: Boolean, error: String): Pair<Tone, String> = when {
    !enabled -> Tone.NEUTRAL to "inactive"
    !ready -> Tone.WARN to either("incomplète", "incomplete")
    error.isNotBlank() -> Tone.DANGER to either("erreur", "error")
    else -> Tone.OK to either("prête", "ready")
}

fun boxState(b: MailBox): Pair<Tone, String> = boxState(b.enabled, b.ready, b.error)

/** Comment elle y écrit : en son nom, en assistante, à ta place. */
val VOICES: List<Pair<String, String>> = listOf(
    Voices.HER to either("En son nom", "In her own name"),
    Voices.ASSISTANT to either("En assistante", "As an assistant"),
    Voices.OWNER to either("À ta place", "In your place"),
)

fun voiceWords(voice: String): String = when (voice) {
    Voices.HER -> either("elle y écrit en son nom", "she writes in her own name")
    Voices.ASSISTANT -> either("elle y écrit en assistante", "she writes as an assistant")
    Voices.OWNER -> either("elle y écrit à ta place", "she writes in your place")
    else -> ""
}

fun authWords(auth: String): String =
    if (auth == Auths.MICROSOFT) either("Microsoft · OAuth2 (code d'appareil)", "Microsoft · OAuth2 (device code)") else either("IMAP/SMTP · mot de passe", "IMAP/SMTP · password")

/** Les deux connexions d'une boîte : par mot de passe, ou par un compte Microsoft. */
val AUTHS: List<Pair<String, String>> = listOf(
    Auths.PASSWORD to either("Par mot de passe", "With a password"),
    Auths.MICROSOFT to either("Par un compte Microsoft", "With a Microsoft account"),
)

val SMTP_SECURITY: List<Pair<String, String>> = listOf(
    "starttls" to "STARTTLS (587)",
    "ssl" to "SSL (465)",
    "none" to either("aucune (tests)", "none (tests)"),
)

/** Ce qu'en dit la liste : relevée quand, ses non-lus, ses brouillons ; ou sa dernière erreur. */
fun boxStatusLine(b: MailBox, now: Long): String {
    val polled = if (b.lastPoll > 0) either("relevée ${ago(b.lastPoll, now)}", "checked ${ago(b.lastPoll, now)}") else either("pas encore relevée", "not checked yet")
    if (b.error.isNotBlank()) {
        return either("${if (b.lastPoll > 0) "dernier relevé ${ago(b.lastPoll, now)}" else "pas encore relevée"} : ${b.error}", "${if (b.lastPoll > 0) "last checked ${ago(b.lastPoll, now)}" else "not checked yet"}: ${b.error}")
    }
    val parts = mutableListOf(polled)
    val unseen = unseenOf(b)
    if (unseen > 0) parts += either("$unseen non lu${if (unseen > 1) "s" else ""}", "$unseen unread")
    if (b.draftsWaiting > 0) parts += either("${b.draftsWaiting} brouillon${if (b.draftsWaiting > 1) "s" else ""} d'elle à relire", "${b.draftsWaiting} draft${if (b.draftsWaiting != 1) "s" else ""} from her to review")
    return parts.joinToString(" · ")
}

/** Une boîte qu'on te partage, en une phrase : ce que son niveau t'ouvre. */
fun sharedBoxSentence(b: MailBox): String {
    val owner = b.ownerName.ifBlank { either("Son propriétaire", "Its owner") }
    return when (b.level) {
        Levels.PREPARE -> either("$owner te l'a ouverte en lecture et préparation : tu la lis dans Mail, et Mika peut t'y préparer des réponses que $owner approuve.", "$owner opened it to you for reading and drafting: you read it in Mail, and Mika can draft replies for you there, which $owner approves.")
        Levels.USE -> either("$owner te l'a ouverte pour t'en servir : Mika s'en sert pour toi, en tête-à-tête, comme pour $owner.", "$owner opened it to you to use: Mika uses it for you, one-to-one, as she does for $owner.")
        else -> either("$owner te l'a ouverte en lecture : tu la lis dans Mail ; tu ne peux ni répondre ni ranger.", "$owner opened it to you for reading: you read it in Mail; you can't reply or file.")
    }
}

/** Le nom d'une boîte partagée : « Boîte de Léa ». */
fun sharedBoxTitle(b: MailBox): String =
    if (b.ownerName.isNotBlank()) either("Boîte ${ofName(firstName(b.ownerName))}", "${ofName(firstName(b.ownerName))} mailbox") else b.name.ifBlank { b.key }

/** Les fournisseurs d'« Ajouter une boîte ». */
enum class Provider(val title: String, val description: String) {
    MICROSOFT("Microsoft", either("Outlook.com, Hotmail, Live : tu te connectes chez Microsoft, par un code", "Outlook.com, Hotmail, Live: you sign in at Microsoft, with a code")),
    DAVMAIL(either("Exchange pro", "Work Exchange"), either("Ta boîte de travail par la passerelle DavMail (O365Graph) sur la machine de Mika", "Your work mailbox through the DavMail gateway (O365Graph) on Mika's machine")),
    GMAIL("Gmail", either("Avec un mot de passe d'application", "With an app password")),
    IMAP(either("Autre", "Other"), either("N'importe quelle boîte IMAP et SMTP, par mot de passe", "Any IMAP and SMTP mailbox, with a password")),
}

/** Ce qu'on peut proposer : la passerelle DavMail vit sur la machine de Mika, qu'une personne qui n'est pas opératrice
 *  ne fait pas joindre (l'API refuse la boucle locale et le réseau privé). Pas encore su : tout. */
fun providersFor(operator: Boolean?): List<Provider> =
    if (operator == false) Provider.entries.filter { it != Provider.DAVMAIL } else Provider.entries

/** Les réglages de départ d'une boîte, selon son fournisseur. */
fun providerPreset(p: Provider): BoxValues = when (p) {
    Provider.MICROSOFT -> BoxValues(
        auth = Auths.MICROSOFT, imapHost = "outlook.office365.com", imapPort = 993, imapSsl = true,
        smtpHost = "smtp-mail.outlook.com", smtpPort = 587, smtpSecurity = "starttls", oauthTenant = "consumers",
        // Outlook et Microsoft 365 rangent eux-mêmes ce qui part dans « Envoyés » : le copier le doublerait
        saveSent = false,
    )
    Provider.GMAIL -> BoxValues(
        auth = Auths.PASSWORD, imapHost = "imap.gmail.com", imapPort = 993, imapSsl = true, smtpHost = "smtp.gmail.com",
        smtpPort = 587, smtpSecurity = "starttls", saveSent = false,
    )
    Provider.DAVMAIL -> BoxValues(
        auth = Auths.PASSWORD, imapHost = "127.0.0.1", imapPort = 1143, imapSsl = false, smtpHost = "127.0.0.1",
        smtpPort = 1025, smtpSecurity = "none", saveSent = false,
    )
    Provider.IMAP -> BoxValues(auth = Auths.PASSWORD, imapPort = 993, imapSsl = true, smtpPort = 587, smtpSecurity = "starttls")
}

/** La sécurité SMTP que son port appelle (465 : SSL ; 587 : STARTTLS), sinon celle qu'on avait. */
fun securityFor(port: Int, current: String): String = when (port) {
    465 -> "ssl"
    587 -> "starttls"
    else -> current
}

/** Ce qu'on tape pour une boîte nouvelle (les ports en texte : le champ peut être vide ou faux). */
data class NewBox(
    val address: String = "",
    val label: String = "",
    val user: String = "",
    val password: String = "",
    val imapHost: String = "",
    val imapPort: String = "",
    val smtpHost: String = "",
    val smtpPort: String = "",
    val oauthClientId: String = "",
    val oauthTenant: String = "",
) {
    companion object {
        /** Le formulaire tel qu'il s'ouvre pour ce fournisseur : ses serveurs et ses ports déjà remplis. */
        fun of(p: Provider): NewBox {
            val preset = providerPreset(p)
            return NewBox(
                imapHost = preset.imapHost, imapPort = preset.imapPort.toString(), smtpHost = preset.smtpHost,
                smtpPort = preset.smtpPort.toString(), oauthTenant = preset.oauthTenant,
            )
        }
    }
}

/** Ce qu'il manque ou ne va pas avant d'envoyer une boîte nouvelle, par champ. */
fun newBoxProblems(p: Provider, typed: NewBox): Map<String, String> {
    val out = linkedMapOf<String, String>()
    if (typed.address.isBlank()) out["address"] = either("son adresse", "its address")
    if (p != Provider.MICROSOFT) {
        out += rangeProblems(mapOf("imap_port" to typed.imapPort.trim(), "smtp_port" to typed.smtpPort.trim()).filterValues { it.isNotEmpty() })
    }
    return out
}

/** Les valeurs d'une boîte nouvelle : le préréglage du fournisseur, ce qui est tapé, l'adresse pour utilisateur. */
fun newBoxValues(p: Provider, typed: NewBox): JsonObject {
    val preset = providerPreset(p)
    val address = typed.address.trim()
    val label = typed.label.trim().ifEmpty { address.substringBefore('@') }
    val base = linkedMapOf<String, JsonElement>(
        "auth" to JsonPrimitive(preset.auth),
        "address" to JsonPrimitive(address),
        "label" to JsonPrimitive(label),
    )
    if (p == Provider.MICROSOFT) {
        base += mapOf(
            "imap_host" to JsonPrimitive(preset.imapHost), "imap_port" to JsonPrimitive(preset.imapPort),
            "imap_ssl" to JsonPrimitive(preset.imapSsl), "smtp_host" to JsonPrimitive(preset.smtpHost),
            "smtp_port" to JsonPrimitive(preset.smtpPort), "smtp_security" to JsonPrimitive(preset.smtpSecurity),
            "user" to JsonPrimitive(address), "oauth_client_id" to JsonPrimitive(typed.oauthClientId.trim()),
            "oauth_tenant" to JsonPrimitive(typed.oauthTenant.trim().ifEmpty { "consumers" }),
        )
        if (!preset.saveSent) base["save_sent"] = JsonPrimitive(false)
        return JsonObject(base)
    }
    val imapPort = typed.imapPort.trim().toIntOrNull()?.takeIf { it > 0 } ?: preset.imapPort
    val smtpPort = typed.smtpPort.trim().toIntOrNull()?.takeIf { it > 0 } ?: preset.smtpPort
    base += mapOf(
        "imap_ssl" to JsonPrimitive(preset.imapSsl),
        "user" to JsonPrimitive(typed.user.trim().ifEmpty { address }),
        "password" to JsonPrimitive(typed.password),
        "imap_host" to JsonPrimitive(typed.imapHost.trim()),
        "imap_port" to JsonPrimitive(imapPort),
        "smtp_host" to JsonPrimitive(typed.smtpHost.trim()),
        "smtp_port" to JsonPrimitive(smtpPort),
        "smtp_security" to JsonPrimitive(securityFor(smtpPort, preset.smtpSecurity)),
    )
    if (!preset.saveSent) base["save_sent"] = JsonPrimitive(false)
    return JsonObject(base)
}

/** Des noms de dossiers tapés à la main (avant la première relève) : séparés par des virgules ou des retours. */
fun foldersOf(text: String): List<String> = text.split(',', '\n').map { it.trim() }.filter { it.isNotEmpty() }

/** Les dossiers à cocher : ceux que le serveur connaît, puis ceux qu'on a choisis et qu'il ne connaît pas (encore). */
fun folderChoices(box: MailBox?, chosen: List<String>): List<Pair<String, String>> {
    val known = box?.folders.orEmpty().map { it.name to it.shown }
    return known + chosen.filter { n -> known.none { it.first == n } }.map { it to it }
}

// ── Ses formulaires ─────────────────────────────────────────────────────

private fun json(values: BoxValues): JsonObject = MikaJson.encodeToJsonElement(BoxValues.serializer(), values).jsonObject

/** Ce qui part au serveur d'une boîte réglée : ce qui a changé, et un secret seulement s'il est tapé (vide : gardé). */
fun boxChanges(before: BoxValues, after: BoxValues, password: String = "", smtpPassword: String = ""): JsonObject {
    val out = changes(json(before), json(after)).toMutableMap()
    if (password.isNotEmpty()) out["password"] = JsonPrimitive(password)
    if (smtpPassword.isNotEmpty()) out["smtp_password"] = JsonPrimitive(smtpPassword)
    return JsonObject(out)
}

/** Les bornes que le serveur ne vérifie pas d'avance : un port, la fenêtre de relève. */
private val RANGES = mapOf(
    "imap_port" to Triple(1, 65_535, either("un port entre 1 et 65535", "a port between 1 and 65535")),
    "smtp_port" to Triple(1, 65_535, either("un port entre 1 et 65535", "a port between 1 and 65535")),
    "since_days" to Triple(1, 60, either("entre 1 et 60 jours", "between 1 and 60 days")),
)

/** Ce qui sort de ses bornes, par champ ; [values] : la valeur telle que tapée. */
fun rangeProblems(values: Map<String, String>): Map<String, String> {
    val out = linkedMapOf<String, String>()
    for ((name, bound) in RANGES) {
        val raw = values[name] ?: continue
        val n = raw.trim().toIntOrNull()
        if (n == null || n < bound.first || n > bound.second) out[name] = bound.third
    }
    return out
}

/** La connexion de chaque secret : quand l'une de ces valeurs change, le secret gardé se redonne
 *  (`app/domains/mail/account_settings.py`, `IMAP_CONNECTION` et `SMTP_CONNECTION`). */
val CONNECTION: Map<String, List<String>> = mapOf(
    "password" to listOf("auth", "imap_host", "imap_port", "imap_ssl", "user", "oauth_client_id", "oauth_tenant"),
    "smtp_password" to listOf("smtp_host", "smtp_port", "smtp_security", "smtp_user"),
)

/**
 * Les secrets gardés qu'un enregistrement doit redonner : sa connexion change et rien n'est tapé à sa place — le serveur
 * le refuserait (400, `_kept_secrets`). L'envoi sans mot de passe à lui se sert de celui de la lecture : changer le
 * serveur d'envoi le redemande aussi, sauf s'il est redonné pour lire dans le même envoi. Une connexion dont le serveur
 * est vidé ne redemande rien ; une boîte qui entre par Microsoft n'a aucun mot de passe. [imapHost], [smtpHost] : ses
 * serveurs tels que le formulaire les montre.
 */
fun secretsToRetype(changes: JsonObject, kept: BoxSecrets, auth: String, imapHost: String, smtpHost: String): Map<String, String> {
    val out = linkedMapOf<String, String>()
    if (auth == Auths.MICROSOFT) return out
    for (secret in listOf("password", "smtp_password")) {
        if (changes.containsKey(secret)) continue
        val host = if (secret == "password") imapHost else smtpHost
        if (host.isBlank()) continue // la connexion est retirée : rien ne part
        val outgoing = (if (secret == "password") kept.password else kept.smtpPassword) ||
            (secret == "smtp_password" && kept.password && !changes.containsKey("password"))
        if (!outgoing || CONNECTION.getValue(secret).none { changes.containsKey(it) }) continue
        out[secret] = either("à redonner : la connexion a changé, il ne part pas vers un autre serveur", "enter it again: the connection has changed, it won't go to another server")
    }
    return out
}

/** Les noms des champs d'une boîte, tels que le formulaire les montre. */
val BOX_LABELS: Map<String, String> = mapOf(
    "label" to either("Nom court", "Short name"), "address" to either("Adresse", "Address"), "enabled" to "Active", "auth" to either("Connexion", "Sign-in"),
    "imap_host" to either("Serveur IMAP", "IMAP server"), "imap_port" to either("Port IMAP", "IMAP port"), "imap_ssl" to "SSL", "user" to either("Utilisateur", "Username"),
    "password" to either("Mot de passe", "Password"), "folders" to either("Dossiers relevés", "Checked folders"), "sync_all" to either("Synchroniser tous les dossiers", "Sync all folders"),
    "keep_all" to either("Tout garder en local", "Keep everything locally"),
    "since_days" to either("Fenêtre de relève", "Check window"), "triage_instructions" to either("Consignes de tri", "Triage instructions"),
    "oauth_client_id" to either("Application Microsoft", "Microsoft application"), "oauth_tenant" to either("Annuaire Microsoft", "Microsoft directory"),
    "smtp_host" to either("Serveur SMTP", "SMTP server"), "smtp_port" to either("Port SMTP", "SMTP port"), "smtp_security" to either("Sécurité SMTP", "SMTP security"),
    "smtp_user" to either("Utilisateur SMTP", "SMTP username"), "smtp_password" to either("Mot de passe SMTP", "SMTP password"), "save_sent" to either("Copier les envois", "Copy sent mail"),
    "voice" to either("Elle écrit", "She writes"), "display_name" to either("Ton nom", "Your name"), "sender_name" to either("Son nom d'expéditrice", "Her sender name"), "tone" to either("Son ton", "Her tone"),
    "instructions" to either("Consignes", "Instructions"), "signature" to "Signature",
)

/** Les champs que le formulaire d'une boîte montre pour ces valeurs (certains ne valent que pour un choix). */
fun boxShownFields(v: BoxValues): Set<String> {
    val hidden = buildSet {
        if (v.auth == Auths.MICROSOFT) addAll(listOf("password", "smtp_password")) else addAll(listOf("oauth_client_id", "oauth_tenant"))
        // « Ton nom » vaut quelle que soit sa voix (ce que tu écris part sous ce nom) ; son nom d'expéditrice, en son nom
        if (v.voice != Voices.HER) add("sender_name")
    }
    return BOX_LABELS.keys - hidden
}
