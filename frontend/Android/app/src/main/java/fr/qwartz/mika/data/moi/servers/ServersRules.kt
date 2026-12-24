package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.DateNames
import fr.qwartz.mika.core.Language
import fr.qwartz.mika.core.decimal
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.Tone
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZonedDateTime
import kotlin.math.floor
import kotlin.math.roundToInt
import kotlin.math.roundToLong

/*
 * Serveurs : les mots et les petits calculs, purs (sans Android). Les mêmes que le client web
 * (`frontend/Web/src/screens/serveurs/words.ts`, `view.ts`) ; la forme vient de la maquette Android validée
 * (`maquette/ecrans/serveurs.js`, `serveurs-terminal.js`, `serveurs-ailleurs.js`).
 */
object ServersWords {
    // ── Les niveaux de Mika ──

    data class LevelWords(val code: String, val label: String, val says: String)

    val LEVELS: List<LevelWords> = listOf(
        LevelWords(ServerLevels.INVISIBLE, "Invisible", either("Elle ignore que cette machine existe : ni son nom, ni ses procédures, ni ses sessions. Elle ne s'y connecte jamais.", "She doesn't know this machine exists: not its name, its procedures or its sessions. She never connects to it.")),
        LevelWords(ServerLevels.KNOWS, either("La connaît", "Knows it"), either("Le nom, à quoi elle sert, ses procédures, l'historique des sessions. Elle t'en parle ; elle ne s'y connecte pas.", "The name, what it's for, its procedures, the session history. She can talk to you about it; she doesn't connect to it.")),
        LevelWords(ServerLevels.ASK, either("Sur ton accord", "With your approval"), either("Chaque commande qu'elle voudrait lancer passe par une carte, dans le chat ou dans ton terminal ; tu peux lui accorder 30 min d'un coup.", "Each command she'd like to run goes through a card, in the chat or in your terminal; you can grant her 30 min at once.")),
        LevelWords(ServerLevels.ALONE, either("Seule", "On her own"), either("Elle lance ses commandes et tes procédures validées sans demander. Les commandes sensibles passent toujours par ta carte, et elle ne confirme jamais une clé d'hôte.", "She runs her commands and your validated procedures without asking. Sensitive commands always go through your card, and she never confirms a host key.")),
    )

    fun levelOf(code: String): LevelWords = LEVELS.firstOrNull { it.code == code } ?: LEVELS[0]

    /** Elle se connecte à la machine (« Sur ton accord » ou « Seule »). */
    fun connects(level: String): Boolean = level == ServerLevels.ASK || level == ServerLevels.ALONE

    /** Les niveaux d'un partage, et leurs mots. */
    val SHARE_LEVELS: List<Pair<String, String>> = listOf(ServerShares.CONNECT to either("Se connecter", "Connect"), ServerShares.ADMIN to either("Administrer", "Manage"))

    fun shareLabel(level: String): String = SHARE_LEVELS.firstOrNull { it.first == level }?.second ?: level

    // ── Le texte des autres ──

    private val CONTROL = Regex("[\\u0000-\\u001f\\u007f-\\u009f]")

    /**
     * Un texte écrit par quelqu'un d'autre (un nom de machine, un compte, une raison de fermeture) sans ses caractères
     * de contrôle : rien qui efface, réécrive ou déplace l'écran d'un terminal (une fausse « clé d'hôte vérifiée »), ni
     * qui casse une ligne de l'app.
     */
    fun clean(text: String): String = text.replace(CONTROL, "")

    // ── Qui ──

    fun firstName(full: String): String = full.trim().split(Regex("\\s+")).firstOrNull().orEmpty()

    /** « Toi », « Mika », « Léa », « Une personne oubliée ». */
    fun whoName(who: Who?, full: Boolean = false): String {
        if (who == null || who.kind.isEmpty()) return either("Personne", "No one")
        if (who.kind == "mika") return "Mika"
        if (who.kind == "oubliee") return either("Une personne oubliée", "A forgotten person")
        if (who.me) return either("Toi", "You")
        return clean(if (full) who.name else firstName(who.name)).ifBlank { clean(who.key) }
    }

    /** Au fil d'une phrase : « toi », « Léa ». */
    fun whoInline(who: Who?): String = if (who?.me == true && who.kind != "mika" && who.kind != "oubliee") either("toi", "you") else whoName(who)

    // ── Les sessions ──

    /** Un agent à qui ses outils sont prêtés (ADR 0394) : `agent:claude-code`. */
    private const val AGENT = "agent:"

    private val ORIGIN_SHORT = mapOf(
        "terminal" to "terminal", "chat" to "chat", "pro" to either("mode pro", "pro mode"), "procedure" to either("procédure", "procedure"), "rebond" to either("rebond sur ta session", "jump through your session"),
    )

    /** D'où vient une session, en mots courts. */
    fun originWords(origin: String): String = when {
        origin.startsWith(AGENT) -> "agent " + clean(origin.removePrefix(AGENT))
        else -> ORIGIN_SHORT[origin] ?: origin
    }

    /** Par où elle passe : « par le serveur », « rebond via vps ». */
    fun routeWords(route: RouteInfo?): String {
        if (route == null) return either("par le serveur", "through the server")
        if (route.kind == "rebond") return either("rebond via ${clean(route.via?.name.orEmpty()).ifBlank { "une autre machine" }}", "jump through ${clean(route.via?.name.orEmpty()).ifBlank { "another machine" }}")
        return clean(route.label).ifBlank { either("par le serveur", "through the server") }
    }

    /** Par où passe un terminal ouvert : le rebond, sinon le relais (ADR 0392), sinon le serveur. */
    fun terminalWay(ready: TerminalIn.Ready): String {
        ready.via?.let { return either("par rebond via ${clean(it.name)}", "via ${clean(it.name)} as jump host") }
        ready.relay?.let { return either("par le relais « ${clean(it.name)} »", "through the relay “${clean(it.name)}”") }
        return either("par le serveur", "through the server")
    }

    /** La route d'une machine (sa première), comme l'en-tête de sa fiche la dit. */
    fun machineRoute(routes: List<RouteInfo>): String {
        val r = routes.firstOrNull() ?: return either("par le serveur", "through the server")
        return if (r.kind == "rebond") either("rebond par ${clean(r.via?.name.orEmpty()).ifBlank { "une autre machine" }}", "jump through ${clean(r.via?.name.orEmpty()).ifBlank { "another machine" }}") else clean(r.label).ifBlank { either("par le serveur", "through the server") }
    }

    /** Où elle est jointe : « vps.exemple.net (203.0.113.10):22 ». */
    fun addressWords(host: String, address: String, port: Int): String =
        "${clean(host)}${if (address.isNotBlank()) " (${clean(address)})" else ""}:$port"

    /** Un poids, en base 1024 : « 812 o », « 1,3 Ko », « 41 Mo ». */
    fun bytesWords(bytes: Long): String {
        if (bytes < 0) return ""
        val units = listOf(either("o", "B"), either("Ko", "KB"), either("Mo", "MB"), either("Go", "GB"))
        var value = bytes.toDouble()
        var unit = 0
        while (value >= 1024 && unit < units.size - 1) {
            value /= 1024
            unit++
        }
        val shown = if (unit == 0 || value >= 10) value.roundToLong().toString() else decimal(((value * 10).roundToLong() / 10.0).toString().removeSuffix(".0"))
        return "$shown ${units[unit]}"
    }

    /** Une durée : « 42 s », « 18 min », « 1 h 05 ». */
    fun durationWords(ms: Long): String {
        val s = (ms.coerceAtLeast(0) / 1000.0).roundToLong()
        if (s < 60) return "$s s"
        val m = (s / 60.0).roundToLong()
        if (m < 60) return "$m min"
        return "${m / 60} h ${(m % 60).toString().padStart(2, '0')}"
    }

    /** Le temps d'un lecteur : « 01:23 ». */
    fun mmss(t: Double): String {
        val s = floor(t.coerceAtLeast(0.0)).toLong()
        return "${(s / 60).toString().padStart(2, '0')}:${(s % 60).toString().padStart(2, '0')}"
    }

    private fun at(ms: Long, zone: ZoneId): ZonedDateTime = Instant.ofEpochMilli(ms).atZone(zone)

    /** L'heure d'un instant : « 14:02 ». */
    fun hhmm(ms: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val d = at(ms, zone)
        return "${d.hour.toString().padStart(2, '0')}:${d.minute.toString().padStart(2, '0')}"
    }

    /** À la seconde : « 14:02:31 ». */
    fun hhmmss(ms: Long, zone: ZoneId = ZoneId.systemDefault()): String =
        "${hhmm(ms, zone)}:${at(ms, zone).second.toString().padStart(2, '0')}"

    private val MONTHS = DateNames.MONTHS_SHORT

    /** Le jour d'un instant : « aujourd'hui », « hier », « 28 nov. » (« 28 nov. 2025 » une autre année). */
    fun dayWords(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val d = at(ms, zone).toLocalDate()
        val today = at(now, zone).toLocalDate()
        return when (d) {
            today -> either("aujourd'hui", "today")
            today.minusDays(1) -> either("hier", "yesterday")
            else -> "${DateNames.number(d.dayOfMonth)} ${MONTHS[d.monthValue - 1]}${if (d.year != today.year) " ${d.year}" else ""}"
        }
    }

    /** En tête de groupe : « Aujourd'hui », « Hier », « 28 nov. ». */
    fun dayHead(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String =
        dayWords(ms, now, zone).replaceFirstChar { it.titlecase(Language.locale) }

    /** Dans une ligne : « 14:02 » aujourd'hui, sinon « hier 14:02 », « 28 nov. 13:31 ». */
    fun whenWords(ms: Long, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (ms <= 0) return ""
        val today = at(ms, zone).toLocalDate() == at(now, zone).toLocalDate()
        return if (today) hhmm(ms, zone) else "${dayWords(ms, now, zone)} ${hhmm(ms, zone)}"
    }

    /** Où en est un relais : branché, sur quels réseaux ; sinon depuis quand on ne l'a pas vu. */
    fun relayWords(r: Relay, now: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        if (r.connected) {
            val nets = r.networks.take(3).joinToString(", ") { clean(it) }
            return if (nets.isEmpty()) either("branché", "online") else either("branché, sur $nets", "online, on $nets")
        }
        if (r.seen <= 0) return either("jamais branché : rien ne passe par lui d'ici là", "never online: nothing goes through it until then")
        val seen = "${dayWords(r.seen, now, zone)} ${hhmm(r.seen, zone)}"
        return either("débranché, vu $seen : rien ne passe par lui tant qu'il n'est pas revenu", "offline, last seen $seen: nothing goes through it until it is back")
    }

    /** Un relais dans une liste à choisir. */
    fun relayName(r: Relay): String = clean(r.name).let { if (r.connected) it else either("$it (débranché)", "$it (offline)") }

    /** Le dernier code de sortie d'une session fermée. */
    fun exitOf(open: Boolean, exits: List<Int>): Int? = if (open || exits.isEmpty()) null else exits.last()

    /** Les sessions en groupes : celles ouvertes en ce moment, puis par jour (les plus récentes d'abord). */
    fun sessionGroups(items: List<Session>, now: Long, zone: ZoneId = ZoneId.systemDefault()): List<Pair<String, List<Session>>> {
        val out = ArrayList<Pair<String, List<Session>>>()
        val open = items.filter { it.open }
        if (open.isNotEmpty()) out += OPEN_NOW to open
        val byDay = LinkedHashMap<LocalDate, MutableList<Session>>()
        for (s in items.filter { !it.open }.sortedByDescending { it.started }) {
            byDay.getOrPut(at(s.started, zone).toLocalDate()) { ArrayList() } += s
        }
        for ((_, g) in byDay) out += dayHead(g.first().started, now, zone) to g
        return out
    }

    val OPEN_NOW = either("Ouvertes en ce moment", "Open right now")

    // ── Qui, dans les puces des sessions ──

    /** Une puce : tout le monde, toi, une personne (sa clé), Mika. */
    const val WHO_ALL = "tous"
    const val WHO_ME = "moi"
    const val WHO_MIKA = "mika"

    /** Les puces des sessions : [ownerView] (tu vois toutes les sessions de la machine) ajoute chaque personne vue et
     *  Mika ; sinon, toutes et les tiennes. */
    fun whoChoices(sessions: List<Session>, ownerView: Boolean): List<Pair<String, String>> {
        if (!ownerView) return listOf(WHO_ALL to either("Toutes", "All"), WHO_ME to either("Toi", "You"))
        val out = mutableListOf(WHO_ALL to either("Tout le monde", "Everyone"), WHO_ME to either("Toi", "You"))
        for (s in sessions) {
            val w = s.who
            if (w.kind == "personne" && !w.me && out.none { it.first == w.key }) out += w.key to whoName(w)
        }
        if (sessions.any { it.who.her }) out += WHO_MIKA to "Mika"
        return out
    }

    fun whoMatches(who: Who, filter: String): Boolean = when (filter) {
        WHO_ALL -> true
        WHO_ME -> who.me
        WHO_MIKA -> who.her
        else -> who.key == filter && !who.me
    }

    // ── Les procédures ──

    /** Une heure de procédure (minutes après minuit) : « 03:30 » ; vide : à la demande. */
    fun dailyWords(minutes: Int?): String {
        if (minutes == null || minutes < 0) return ""
        return "${(minutes / 60).toString().padStart(2, '0')}:${(minutes % 60).toString().padStart(2, '0')}"
    }

    /** Quand elle part : « chaque jour à 03:00 », « à la demande ». */
    fun whenRuns(dailyAt: Int?): String = if (dailyAt == null || dailyAt < 0) either("à la demande", "on demand") else either("chaque jour à ${dailyWords(dailyAt)}", "every day at ${dailyWords(dailyAt)}")

    /** Une heure lue : « 03:30 » → 210 ; vide → [Daily.OnDemand] ; illisible → `null`. */
    sealed interface Daily {
        data object OnDemand : Daily
        data class At(val minutes: Int) : Daily
    }

    fun readDaily(text: String): Daily? {
        val t = text.trim()
        if (t.isEmpty()) return Daily.OnDemand
        val m = Regex("^(\\d{1,2})[:h](\\d{2})$").find(t) ?: return null
        val hours = m.groupValues[1].toInt()
        val minutes = m.groupValues[2].toInt()
        if (hours > 23 || minutes > 59) return null
        return Daily.At(hours * 60 + minutes)
    }

    /** Les commandes d'une procédure, telles qu'on les écrit : une par ligne, sans les lignes vides. */
    fun stepsOf(text: String): List<String> = text.split('\n').map { it.trimEnd() }.filter { it.isNotBlank() }

    /** Les étiquettes saisies : séparées par des virgules, sans doublon. */
    fun tagsOf(text: String): List<String> = text.split(',').map { it.trim() }.filter { it.isNotEmpty() }.distinct()

    /** L'issue d'un lancement de procédure : son ton, son mot. */
    fun runTag(ok: Boolean, status: String, exit: Int?): Pair<Tone, String> = when {
        status == "attend" -> Tone.WARN to either("attend un accord", "awaiting an approval")
        status == "acceptée" -> Tone.INFO to either("en cours", "in progress")
        ok -> Tone.OK to "code ${exit ?: 0}"
        status == "refusée" -> Tone.DANGER to either("refusée", "refused")
        status == "expirée" -> Tone.NEUTRAL to either("sans réponse", "no reply")
        else -> Tone.DANGER to (exit?.let { "code $it" } ?: either("échec", "failed"))
    }

    private val HOW = mapOf("heure" to either("À son heure", "At its set time"), "lancee" to either("Lancée", "Started"), "carte" to either("Demandée par Mika, accordée", "Requested by Mika, granted"), "seule" to either("Lancée par Mika, seule", "Started by Mika, on her own"))

    fun howWords(how: String): String = HOW[how] ?: how

    // ── Le terminal ──

    /**
     * Une ligne du serveur de Mika dans l'écran du terminal, en gris (ou jaune, ou rouge). Ses textes viennent d'autres
     * personnes : aucun caractère de contrôle n'y passe ([clean]).
     */
    fun sysLine(text: String, tone: SysTone = SysTone.SYS): String {
        val color = when (tone) {
            SysTone.WARN -> "33"
            SysTone.BAD -> "31"
            SysTone.SYS -> "90"
        }
        return "\u001b[3;${color}m${clean(text)}\u001b[0m\r\n"
    }

    enum class SysTone { SYS, WARN, BAD }

    /** La commande qui pose une clé publique sur la machine. */
    fun authorizedKeysLine(publicKey: String): String {
        val safe = clean(publicKey).replace("'", "")
        return "mkdir -p ~/.ssh && echo '$safe' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
    }

    /** La taille d'un terminal, bornée comme le serveur la borne (500 × 300). */
    fun boundedSize(cols: Int, rows: Int): Pair<Int, Int> = cols.coerceIn(2, 500) to rows.coerceIn(2, 300)

    /** Pourquoi la connexion du terminal s'est fermée avant d'ouvrir quoi que ce soit (son code de fermeture). */
    fun goneWords(code: Int, insecure: Boolean): String = when {
        code == 4401 -> either("Ta session a expiré : reconnecte-toi.", "Your session has expired: sign in again.")
        code == 1008 -> either("Le serveur a refusé ce terminal (origine).", "The server refused this terminal (origin).")
        code == 4403 || insecure -> either("Le terminal est refusé sur cette connexion : le serveur ne l'ouvre qu'en https, ou depuis le réseau local.", "The terminal is refused on this connection: the server only opens it over https, or from the local network.")
        code == 0 -> either("Le serveur ne répond pas. Vérifie ta connexion, puis réessaie.", "The server isn't responding. Check your connection, then try again.")
        else -> either("Le serveur n'a pas ouvert le terminal (code $code).", "The server didn't open the terminal (code $code).")
    }

    // ── L'écran enregistré ──

    /** Un repère de l'enregistrement : une commande repérée (`c`), de Mika en rebond (`k`), une injection (`i`), autre
     *  chose (`x`). */
    data class Mark(val t: Double, val kind: Char, val text: String)

    private val SPOTTED = Regex("^commande repérée : ([\\s\\S]*)$")
    private val INJECTED = Regex("^injection de ([\\s\\S]*)$")
    private val REBOUND = Regex("^(?:[^:]*\\(rebond\\)|rebond) : ([\\s\\S]*)$")

    /** Ce que dit un repère (`adapters/ssh/recorder.py`). */
    fun markOf(t: Double, data: String): Mark {
        SPOTTED.find(data)?.let { return Mark(t, 'c', clean(it.groupValues[1])) }
        INJECTED.find(data)?.let { return Mark(t, 'i', clean(it.groupValues[1])) }
        REBOUND.find(data)?.let { return Mark(t, 'k', clean(it.groupValues[1])) }
        return Mark(t, 'x', clean(data))
    }

    /** Ce que repère la frise : une commande `exit` ne compte pas. */
    fun marksOf(events: List<CastEvent>): List<Mark> =
        events.filter { it.kind == "m" }.map { markOf(it.t, it.data) }.filterNot { it.kind == 'c' && it.text.trim() == "exit" }

    /** Le prochain moment où l'écran change, après [t] ; `null` : plus rien. */
    fun nextEventAfter(events: List<CastEvent>, t: Double): Double? = events.firstOrNull { it.t > t + 0.01 }?.t

    /** Un lecteur qui saute les silences : au-delà de 2 s sans rien, il va 1,5 s avant la suite. */
    fun skipSilence(events: List<CastEvent>, t: Double): Double {
        val next = nextEventAfter(events, t) ?: return t
        return if (next - t > 2) next - 1.5 else t
    }

    /** Le dernier repère passé à [t] (le premier, avant lui). */
    fun markAt(marks: List<Mark>, t: Double): Mark? = marks.lastOrNull { it.t <= t + 0.01 } ?: marks.firstOrNull()

    /** La part de la frise d'un instant (0–1). */
    fun share(t: Double, duration: Double): Float = if (duration <= 0) 1f else (t / duration).coerceIn(0.0, 1.0).toFloat()

    // ── Les demandes d'accord ──

    /** La commande d'une demande : la ligne qui suit « elle lancera : », sinon la première. */
    fun accordCommand(text: String): String {
        val lines = text.split('\n').map { it.trim() }.filter { it.isNotEmpty() }
        return (if (lines.size > 1) lines[1] else lines.firstOrNull()).orEmpty()
    }

    /**
     * Une demande coupée en deux pour la carte du chat : la ligne qui dit où et sous quel compte (« Sur « vps », compte
     * deploy, elle lancera : », sans ses deux-points), et ce qui partirait, ligne à ligne. Chaque ligne sans ses
     * caractères de contrôle ; sans cette première ligne, tout est le corps.
     */
    fun accordParts(text: String): Pair<String, String> {
        val lines = text.split('\n').map { clean(it).trimEnd() }.dropWhile { it.isBlank() }.dropLastWhile { it.isBlank() }
        val first = lines.firstOrNull().orEmpty().trim()
        if (lines.size < 2 || !first.endsWith(":")) return "" to lines.joinToString("\n").trim()
        return first.trimEnd(':', ' ', ' ') to lines.drop(1).joinToString("\n").trim('\n')
    }

    /** Ce que Mika voudrait faire, d'après l'opération de sa demande. */
    fun accordVerb(op: String): String = when (op) {
        "lire" -> either("Mika voudrait lire", "Mika would like to read")
        "ecrire" -> either("Mika voudrait écrire", "Mika would like to write")
        "procedure" -> either("Mika voudrait lancer la procédure", "Mika would like to start the procedure")
        else -> either("Mika voudrait lancer", "Mika would like to run")
    }

    /** Jusqu'à quand, depuis maintenant : « dans 1 h 52 », « dans 4 min », « échue ». */
    fun remaining(until: Long, now: Long): String {
        val minutes = Math.ceil((until - now) / 60_000.0).toLong()
        if (until <= 0 || minutes <= 0) return either("échue", "expired")
        if (minutes < 60) return either("dans $minutes min", "in $minutes min")
        val hours = minutes / 60
        val rest = minutes % 60
        return if (rest > 0) either("dans $hours h ${rest.toString().padStart(2, '0')}", "in $hours h ${rest.toString().padStart(2, '0')}") else either("dans $hours h", "in $hours h")
    }

    /** La sorte d'une clé, telle qu'on la dit : « Ed25519 », « RSA », « ECDSA ». */
    fun sshTypeWords(type: String): String = when {
        type == "ssh-ed25519" -> "Ed25519"
        type == "ssh-rsa" -> "RSA"
        type.startsWith("ecdsa-") -> "ECDSA"
        else -> type
    }

    /** Elle passe par cette session : elle n'est pas coupée, et elle y a fait ou demandé quelque chose. */
    fun herActive(cut: Boolean, panel: Int, accords: Int): Boolean = !cut && (panel > 0 || accords > 0)

    /** « Accorder 30 min » : seulement s'il est proposé, et jamais pour une commande sensible. */
    fun offersThirty(capability: String, choices: List<String>): Boolean =
        capability != BASTION_SENSITIVE && AccordDecisions.THIRTY in choices

    /** Ce qu'une décision dit, une fois prise. */
    fun decidedWords(decision: String, machine: String, now: Long, zone: ZoneId = ZoneId.systemDefault()): String = when (decision) {
        AccordDecisions.THIRTY -> either("Accordé pour 30 min sur ${clean(machine)}, jusqu'à ${hhmm(now + THIRTY_MS, zone)} (sauf les commandes sensibles)", "Granted for 30 min on ${clean(machine)}, until ${hhmm(now + THIRTY_MS, zone)} (except sensitive commands)")
        AccordDecisions.REFUSE -> either("Refusé : rien n'est parti", "Refused: nothing was run")
        else -> either("Accordé : la commande part sur son canal", "Granted: the command is running on her channel")
    }

    const val THIRTY_MS = 30 * 60_000L

    // ── La liste des machines ──

    /** La clé d'hôte n'est pas (ou plus) confirmée : à confirmer, ou changée. */
    fun hostKeyPending(key: HostKey?): Boolean =
        key == null || key.state == HostKeyStates.TO_CONFIRM || key.state == HostKeyStates.CHANGED

    /** Les puces de la liste : toutes, les tiennes, celles qu'on te partage. */
    const val FILTER_ALL = "toutes"
    const val FILTER_MINE = "miennes"
    const val FILTER_SHARED = "partagees"

    fun filterMachines(list: List<Machine>, filter: String): List<Machine> = when (filter) {
        FILTER_MINE -> list.filter { it.mine }
        FILTER_SHARED -> list.filter { !it.mine }
        else -> list
    }

    /**
     * Ce qui attend de toi : ce que le serveur dit (`todo`), et chaque machine à toi jamais jointe — sa clé d'hôte sera à
     * confirmer avant que Mika puisse la joindre.
     */
    fun todoList(summary: ServersSummary): List<TodoItem> {
        val listed = summary.todo.filter { it.kind == TODO_HOST_KEY }.mapTo(HashSet()) { it.machine }
        val never = summary.machines
            .filter { it.hostKey == null && it.can.hostKey && it.id !in listed }
            .map { TodoItem(kind = TODO_HOST_KEY, machine = it.id, machineName = it.name, state = HostKeyStates.TO_CONFIRM, at = it.created) }
        return summary.todo + never
    }

    const val TODO_HOST_KEY = "cle_hote"
    const val TODO_PROCEDURE = "procedure"
    const val TODO_ACCORD = "accord"

    /** Tes sessions ouvertes sur cette machine (un terminal que tu tiens, d'ici ou du web). */
    fun mineOpen(summary: ServersSummary, machine: Int): Boolean = summary.open.any { it.machine.id == machine }

    /** La ligne d'état d'une machine dans la liste. */
    fun liveLine(m: Machine, now: Long, zone: ZoneId = ZoneId.systemDefault()): LiveLine {
        if (hostKeyPending(m.hostKey) && m.opened.isEmpty() && m.lastSession == null) {
            val changed = m.hostKey?.state == HostKeyStates.CHANGED
            return LiveLine(if (changed) either("clé d'hôte changée", "host key changed") else either("clé d'hôte à confirmer · jamais jointe", "host key to confirm · never reached"), LiveLine.WARN)
        }
        if (m.opened.isNotEmpty()) {
            val who = m.opened.joinToString(" · ") { either("${whoInline(it.who)} depuis ${hhmm(it.since, zone)}", "${whoInline(it.who)} since ${hhmm(it.since, zone)}") }
            return LiveLine(who.replaceFirstChar { it.titlecase(Language.locale) }, LiveLine.ON)
        }
        val last = m.lastSession ?: return LiveLine("", LiveLine.NONE)
        return LiveLine(either("dernière : ${whenWords(last.started, now, zone)} · ${whoInline(last.who)}", "last: ${whenWords(last.started, now, zone)} · ${whoInline(last.who)}"), LiveLine.NONE)
    }

    data class LiveLine(val text: String, val state: Int) {
        companion object {
            const val NONE = 0
            const val ON = 1
            const val WARN = 2
        }
    }

    /** « à toi · partagée à Léa (Administrer) », « à Léa · tu l'administres ». */
    fun accessWords(mine: Boolean, owner: Who, access: String, shares: List<MachineShare>): String {
        if (!mine) return either("à ${whoName(owner)} · ${if (access == ServerShares.ADMIN) "tu l'administres" else "tu t'y connectes"}", "${whoName(owner)}'s · ${if (access == ServerShares.ADMIN) "you manage it" else "you connect to it"}")
        val shared = shares.joinToString(", ") { "${whoName(it.person)} (${shareLabel(it.level)})" }
        return if (shared.isEmpty()) either("à toi", "yours") else either("à toi · partagée à $shared", "yours · shared with $shared")
    }

    // ── La recherche ──

    /** Les passages d'un texte à surligner : chaque mot cherché, sans casse ni accents. */
    fun highlights(text: String, q: String): List<IntRange> {
        val words = q.lowercase(Language.locale).split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (words.isEmpty()) return emptyList()
        val lower = text.lowercase(Language.locale)
        val out = ArrayList<IntRange>()
        for (w in words) {
            var from = 0
            while (true) {
                val i = lower.indexOf(w, from)
                if (i < 0) break
                out += i until i + w.length
                from = i + w.length
            }
        }
        return out.sortedBy { it.first }
    }

    /** Les puces « Essaie : … » d'une recherche vide. */
    val TRIES = listOf("apt upgrade", "restart", "rm -rf", "journalctl")

    // ── Ce que le bastion garde ──

    fun keepDays(days: Int): String = when {
        days <= 0 -> "—"
        days % 365 == 0 -> if (days == 365) either("1 an", "1 year") else either("${days / 365} ans", "${days / 365} years")
        else -> either("$days jours", "$days days")
    }

    /** « 214 sessions · 38 écrans · 41 Mo ». */
    fun footprintWords(f: Footprint): String =
        either("${f.sessions} session${if (f.sessions > 1) "s" else ""} · ${f.screens} écran${if (f.screens > 1) "s" else ""} · ${bytesWords(f.screensBytes + f.rowsBytes)}", "${f.sessions} session${if (f.sessions != 1) "s" else ""} · ${f.screens} screen${if (f.screens != 1) "s" else ""} · ${bytesWords(f.screensBytes + f.rowsBytes)}")

    /** Un pourcentage arrondi (la place qui reste). */
    fun percent(part: Double): Int = (part * 100).roundToInt()
}
