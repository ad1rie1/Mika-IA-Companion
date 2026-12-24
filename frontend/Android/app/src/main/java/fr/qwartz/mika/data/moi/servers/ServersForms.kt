package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.Language
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.vault.VaultAccess
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.data.moi.vault.VaultLevels
import kotlinx.serialization.json.JsonObject
import java.text.Collator
import java.util.Locale

/*
 * Serveurs : ce que les formulaires calculent, pur (sans Android). Déclarer ou modifier une machine, comme le client
 * web (`frontend/Web/src/screens/serveurs/dialogs.ts::openMachineForm`) : une modification n'envoie que ce qui change ;
 * l'adresse, le port, les routes et « réservé aux personnes » restent à son propriétaire (`can.address`,
 * `can.people_only`, ADR 0331) — un compte neuf écrit par qui administre ne porte pas `people_only`.
 */

/**
 * Un compte du formulaire. [row] : sa place, stable (la clé de sa ligne) ; [id] : 0 pour un compte neuf. Son entrée du
 * coffre dit tout le compte (ADR 0342) : [user] est l'identifiant de l'entrée, montré seulement, jamais envoyé.
 */
data class AccountDraft(
    val row: Int,
    val id: Int = 0,
    val user: String = "",
    val entry: Int = 0,
    val entryName: String = "",
    val entryKind: String = "",
    val peopleOnly: Boolean = false,
    val note: String = "",
) {
    val filled: Boolean get() = entry > 0
}

/** Ce qu'on tape pour une machine. [port] : le texte du champ. */
data class MachineDraft(
    val name: String = "",
    val key: String = "",
    val host: String = "",
    val port: String = "22",
    val purpose: String = "",
    val tags: List<String> = emptyList(),
    val accounts: List<AccountDraft> = listOf(AccountDraft(row = 0)),
    val server: Boolean = true,
    val jump: Boolean = false,
    val jumpTo: Int = 0,
    val relay: Boolean = false,
    val relayTo: Int = 0,
    /** Le formulaire offre un relais (ADR 0392) ; faux : celui qu'elle a reste tel quel. */
    val relayShown: Boolean = false,
    val level: String = ServerLevels.KNOWS,
    /** Les routes qu'elle avait, celles que le formulaire ne montre pas comprises. */
    val had: List<RouteInfo> = emptyList(),
)

/** Ce qui manque ou ne va pas : le champ qu'il touche, la phrase. */
data class FormProblem(val field: String, val text: String)

/** Les comptes à écrire après la machine : retirés, neufs, changés (l'ancien, le nouveau). */
data class AccountPlan(
    val drop: List<ServerAccount> = emptyList(),
    val create: List<AccountDraft> = emptyList(),
    val edit: List<Pair<ServerAccount, AccountDraft>> = emptyList(),
) {
    val empty: Boolean get() = drop.isEmpty() && create.isEmpty() && edit.isEmpty()
}

object ServersForms {
    const val FIELD_NAME = "name"
    const val FIELD_HOST = "host"
    const val FIELD_PORT = "port"
    const val FIELD_ROUTES = "routes"
    const val FIELD_ACCOUNTS = "accounts"
    const val FIELD_STEPS = "steps"
    const val FIELD_HOUR = "hour"

    /** Au plus tant d'étiquettes, comme le web. */
    const val MAX_TAGS = 12
    const val TAG_MAX = 40
    const val USER_MAX = 64
    const val PORT_DEFAULT = 22

    /** Les routes, comme l'API les nomme. */
    const val ROUTE_SERVER = "serveur"
    const val ROUTE_JUMP = "rebond"

    const val ROUTE_RELAY = "relais"

    fun jumpRoute(machine: Int): String = "$ROUTE_JUMP:$machine"

    fun relayRoute(relay: Int): String = "$ROUTE_RELAY:$relay"

    /** Le relais d'une machine (sa première route qui en est un) ; `null` : aucun. */
    fun relayOf(m: MachineDetail?): RouteInfo? = m?.routes?.firstOrNull { it.kind == ROUTE_RELAY }

    /** Les relais à choisir pour une machine : les tiens, sur la tienne ; aucun si le sien n'y est pas (il reste). */
    fun relaysFor(m: MachineDetail?, relays: List<Relay>): List<Relay> {
        if (m != null && !(m.mine && m.can.address)) return emptyList()
        val on = relayOf(m) ?: return relays
        return if (relays.any { it.id == on.via?.id }) relays else emptyList()
    }

    /**
     * Le formulaire d'une machine : la sienne, ou une machine neuve (un compte vide, par le serveur, « La connaît »).
     * [relays] : les relais qu'il offre ([relaysFor]).
     */
    fun draftOf(m: MachineDetail?, relays: List<Relay> = emptyList()): MachineDraft {
        val first = relays.firstOrNull()?.id ?: 0
        if (m == null) return MachineDraft(relayTo = first, relayShown = relays.isNotEmpty())
        val jump = m.routes.firstOrNull { it.kind == ROUTE_JUMP }
        val relay = relayOf(m)
        return MachineDraft(
            name = m.name,
            key = m.key,
            host = m.host,
            port = m.port.toString(),
            purpose = m.purpose,
            tags = m.tags,
            accounts = m.accounts.mapIndexed { i, a ->
                AccountDraft(row = i, id = a.id, user = a.user, entry = a.entry.id, entryName = a.entry.name, entryKind = a.entry.kind, peopleOnly = a.peopleOnly, note = a.note)
            },
            server = m.routes.any { it.kind == ROUTE_SERVER },
            jump = jump != null,
            jumpTo = jump?.via?.id ?: 0,
            relay = relay != null,
            relayTo = relay?.via?.id ?: first,
            relayShown = relays.isNotEmpty(),
            level = m.level,
            had = m.routes,
        )
    }

    /** Les machines par où rebondir : celles de la fiche (le serveur les donne), ou les tiennes pour une machine neuve. */
    fun jumpsOf(m: MachineDetail?, owned: List<Machine>): List<IdName> =
        (m?.jumps ?: owned.filter { it.mine }.map { IdName(it.id, it.name) }).filter { it.id != (m?.id ?: 0) }

    /** Les routes du formulaire, à enregistrer ([routesToSave]). */
    fun routesOf(d: MachineDraft): List<String> {
        val chosen = buildList {
            if (d.server) add(ROUTE_SERVER)
            if (d.jump && d.jumpTo > 0) add(jumpRoute(d.jumpTo))
            if (d.relayShown && d.relay && d.relayTo > 0) add(relayRoute(d.relayTo))
        }
        return routesToSave(d.had, chosen, d.relayShown)
    }

    /**
     * Les routes à enregistrer, comme le web (`words.ts::routesToSave`) : celles de la machine qui restent, dans leur
     * ordre (la première sert d'abord), puis les neuves. Un relais neuf (ADR 0392) passe devant le serveur : débranché, il
     * lui cède la place, l'inverse n'arrive jamais. Une route que l'écran ne montre pas reste, l'enregistrer ne la retire
     * jamais : un relais quand [relayShown] est faux, tout autre relais que le premier.
     */
    fun routesToSave(had: List<RouteInfo>, chosen: List<String>, relayShown: Boolean): List<String> {
        val shown = if (relayShown) had.firstOrNull { it.kind == ROUTE_RELAY }?.route else null
        val kept = had.filter { r -> !(r.kind == ROUTE_SERVER || r.kind == ROUTE_JUMP || r.route == shown) || r.route in chosen }.map { it.route }
        val (relays, others) = chosen.filter { it !in kept }.partition { it.startsWith("$ROUTE_RELAY:") }
        val out = kept + others
        val server = out.indexOf(ROUTE_SERVER).takeIf { it >= 0 } ?: out.size
        return out.take(server) + relays + out.drop(server)
    }

    /** Le port tapé ; vide : 22 ; `null` : pas un port. */
    fun portOf(text: String): Int? {
        val t = text.trim()
        if (t.isEmpty()) return PORT_DEFAULT
        val n = t.toIntOrNull() ?: return null
        return n.takeIf { it in 1..65535 }
    }

    /** Les comptes remplis (une ligne vide ne compte pas). */
    fun filledAccounts(d: MachineDraft): List<AccountDraft> = d.accounts.filter { it.filled }

    /** Ce qui empêche d'enregistrer, dans l'ordre du formulaire ; `null` : rien. */
    fun check(d: MachineDraft): FormProblem? {
        if (d.name.isBlank()) return FormProblem(FIELD_NAME, either("Donne-lui un nom.", "Give it a name."))
        if (d.host.isBlank()) return FormProblem(FIELD_HOST, either("Son adresse manque.", "Its address is missing."))
        if (portOf(d.port) == null) return FormProblem(FIELD_PORT, either("Le port est un nombre de 1 à 65535.", "The port is a number from 1 to 65535."))
        if (routesOf(d).isEmpty()) return FormProblem(FIELD_ROUTES, either("Choisis au moins une route.", "Choose at least one route."))
        val bad = filledAccounts(d).firstOrNull { !hasLogin(it.user) }
        if (bad != null) {
            val named = ServersWords.clean(bad.entryName.ifBlank { "#${bad.entry}" })
            return FormProblem(FIELD_ACCOUNTS, either("« $named » n'a pas d'identifiant : ajoute-le dans le coffre, le compte le prend là.", "“$named” has no username: add it in the vault, that's where the account takes it."))
        }
        return null
    }

    /** Une machine neuve, telle qu'elle part (`machines/creer`). */
    fun createBody(d: MachineDraft): JsonObject = ServersApi.machineBody(
        name = d.name.trim(),
        key = d.key.trim(),
        host = d.host.trim(),
        port = portOf(d.port) ?: PORT_DEFAULT,
        purpose = d.purpose.trim(),
        tags = d.tags,
        routes = routesOf(d),
        level = d.level,
    )

    /**
     * Ce qui change d'une machine (`machines/<n>/modifier`) ; `null` : rien. L'adresse, le port et les routes ne partent
     * qu'au propriétaire (`can.address`) ; une clé vide ne l'efface pas. Le niveau de Mika part à part (`niveau`).
     */
    fun changeBody(m: MachineDetail, d: MachineDraft): JsonObject? {
        val name = d.name.trim()
        val key = d.key.trim()
        val host = d.host.trim()
        val port = portOf(d.port) ?: m.port
        val purpose = d.purpose.trim()
        val routes = routesOf(d)
        val body = ServersApi.machineBody(
            name = name.takeIf { it != m.name },
            key = key.takeIf { it.isNotEmpty() && it != m.key },
            host = host.takeIf { m.can.address && it != m.host },
            port = port.takeIf { m.can.address && it != m.port },
            purpose = purpose.takeIf { it != m.purpose },
            tags = d.tags.takeIf { it != m.tags },
            routes = routes.takeIf { m.can.address && it != m.routes.map { r -> r.route } },
        )
        return body.takeIf { it.isNotEmpty() }
    }

    /** Le niveau de Mika à écrire ; `null` : le même, ou pas à toi de le changer. */
    fun levelChange(m: MachineDetail, d: MachineDraft): String? = d.level.takeIf { m.can.level && it != m.level }

    /** Les comptes à retirer, à créer, à changer (`can.accounts`). */
    fun accountPlan(m: MachineDetail, d: MachineDraft): AccountPlan {
        if (!m.can.accounts) return AccountPlan()
        val rows = filledAccounts(d)
        val drop = m.accounts.filter { old -> rows.none { it.id == old.id } }
        val create = rows.filter { a -> a.id == 0 || m.accounts.none { it.id == a.id } }
        val edit = rows.mapNotNull { a ->
            val old = m.accounts.firstOrNull { it.id == a.id && a.id > 0 } ?: return@mapNotNull null
            val changed = old.entry.id != a.entry || (m.can.peopleOnly && old.peopleOnly != a.peopleOnly)
            if (changed) old to a else null
        }
        return AccountPlan(drop, create, edit)
    }

    /** L'identifiant d'une entrée peut faire un compte : un mot, comme le veut une machine (ADR 0342). */
    fun hasLogin(login: String): Boolean = login.trim().let { it.isNotEmpty() && it.length <= USER_MAX && it.none(Char::isWhitespace) }

    /** Un compte neuf : son entrée (l'identifiant est le sien) ; `people_only` seulement pour son propriétaire. */
    fun accountCreateBody(a: AccountDraft, canPeopleOnly: Boolean): JsonObject =
        ServersApi.accountBody(entry = a.entry, peopleOnly = if (canPeopleOnly) a.peopleOnly else null)

    /** Un compte changé : son entrée, et « réservé aux personnes » pour son propriétaire. */
    fun accountEditBody(a: AccountDraft, canPeopleOnly: Boolean): JsonObject =
        ServersApi.accountBody(entry = a.entry, peopleOnly = if (canPeopleOnly) a.peopleOnly else null)

    /** Les étiquettes tapées ajoutées à celles déjà là (sans doublon, [MAX_TAGS] au plus). */
    fun addTags(tags: List<String>, typed: String): List<String> {
        val out = tags.toMutableList()
        for (t in ServersWords.tagsOf(typed)) if (t !in out && out.size < MAX_TAGS) out += t.take(TAG_MAX)
        return out
    }

    // ── Le réseau local (ADR 0331) ──

    private val V4 = Regex("^(\\d{1,3})\\.(\\d{1,3})\\.\\d{1,3}\\.\\d{1,3}$")

    /** Une adresse privée ou locale (IPv4, IPv6, `localhost`, `.local`) : ce que le serveur ne joint par sa route que
     *  pour un opérateur, sauf réglage contraire. */
    fun looksLocal(host: String): Boolean {
        val x = host.trim().lowercase(Locale.ROOT).removePrefix("[").removeSuffix("]")
        if (x.isEmpty()) return false
        if (x == "localhost" || x.endsWith(".local") || x.endsWith(".lan") || x.endsWith(".home")) return true
        val v4 = V4.find(x)
        if (v4 != null) {
            val a = v4.groupValues[1].toInt()
            val b = v4.groupValues[2].toInt()
            return a == 10 || a == 127 || (a == 192 && b == 168) || (a == 172 && b in 16..31) || (a == 169 && b == 254) || (a == 100 && b in 64..127)
        }
        return x == "::1" || x.startsWith("fe80:") || x.startsWith("fc") || x.startsWith("fd")
    }

    const val LOCAL_OPERATORS = "operateurs"
    const val LOCAL_ALL = "tous"
    const val LOCAL_CLOSED = "ferme"

    /** Ce que dit le formulaire d'une adresse locale par la route « serveur » ; vide : rien à dire. */
    fun localNote(host: String, operator: Boolean, mode: String): String {
        if (!looksLocal(host)) return ""
        return when {
            mode == LOCAL_CLOSED -> either("Une adresse locale par la route « serveur » est fermée à tous sur ce serveur : passe par un rebond.", "A local address through the “server” route is closed to everyone on this server: use a jump host.")
            operator -> either("Une adresse locale (192.168…, 10…) par la route « serveur » est réservée aux opérateurs : tu l'es.", "A local address (192.168…, 10…) through the “server” route is reserved for operators: you are one.")
            mode == LOCAL_ALL -> either("Une adresse locale par la route « serveur » est ouverte à tous les comptes sur ce serveur (le serveur lui-même excepté).", "A local address through the “server” route is open to every account on this server (except the server itself).")
            else -> either("Une adresse locale (192.168…, 10…) par la route « serveur » est réservée aux opérateurs : un opérateur peut l'ouvrir, sinon passe par un rebond.", "A local address (192.168…, 10…) through the “server” route is reserved for operators: an operator can open it, otherwise use a jump host.")
        }
    }

    // ── Les entrées du coffre d'un compte ──

    /** Les sortes d'entrée qu'un compte prend : un mot de passe, une clé, une clé SSH. */
    val ACCOUNT_KINDS = setOf(VaultKinds.LOGIN, VaultKinds.KEY, VaultKinds.SSH)

    /** La catégorie que la feuille montre d'abord. */
    val SERVERS_CATEGORY = either("Serveurs", "Servers")

    /** La même, quelle que soit la langue qui l'a nommée. */
    private val SERVERS_CATEGORIES = listOf("Serveurs", "Servers")

    /**
     * Les entrées dont un compte peut se servir : les tiennes et celles qu'on te partage (une carte ne suffit pas), d'une
     * sorte qui s'authentifie, sans doublon ; la catégorie « Serveurs » d'abord, puis par nom.
     */
    fun accountEntries(mine: List<VaultEntry>, received: List<VaultEntry>): List<VaultEntry> {
        val seen = HashSet<Int>()
        val out = (mine + received).filter { it.access != VaultAccess.CARD && it.kind in ACCOUNT_KINDS && seen.add(it.id) }
        val collator = Collator.getInstance(Language.locale).apply { strength = Collator.PRIMARY }
        return out.sortedWith(compareBy<VaultEntry> { if (inServers(it)) 0 else 1 }.thenComparator { a, b -> collator.compare(a.name, b.name) })
    }

    fun inServers(e: VaultEntry): Boolean = e.mine && SERVERS_CATEGORIES.any { e.categoryName.trim().equals(it, ignoreCase = true) }

    /**
     * Pour une entrée de « Serveurs », ce que règle son niveau pour Mika (ADR 0332) : seulement une référence
     * ⟦coffre:…⟧ qu'elle écrirait dans une commande ; la connexion suit son niveau sur chaque machine.
     */
    fun refSays(level: String): String = when (level) {
        VaultLevels.KNOWS -> either("Elle voit le nom et l'identifiant, sans pouvoir faire injecter le secret dans une commande.", "She sees the name and the username, but can't have the secret injected into a command.")
        VaultLevels.ASK -> either("Elle peut faire injecter le secret dans une commande, après ton accord, à chaque fois.", "She can have the secret injected into a command, with your approval, every time.")
        VaultLevels.ALONE -> either("Elle peut faire injecter le secret dans une commande sans demander.", "She can have the secret injected into a command without asking.")
        else -> either("Elle ignore que cette entrée existe : une référence à elle dans une commande serait refusée.", "She doesn't know this entry exists: a reference to it in a command would be refused.")
    }

    /** « clé SSH », « clé d'API », « mot de passe ». */
    fun entryKindWords(kind: String): String = when (kind) {
        VaultKinds.SSH -> either("clé SSH", "SSH key")
        VaultKinds.KEY -> either("clé d'API", "API key")
        else -> either("mot de passe", "password")
    }

    // ── Les procédures ──

    /** Ce qui empêche d'enregistrer une procédure ; `null` : rien. */
    fun checkProcedure(name: String, steps: List<String>): FormProblem? = when {
        name.isBlank() -> FormProblem(FIELD_NAME, either("Donne-lui un nom.", "Give it a name."))
        steps.isEmpty() -> FormProblem(FIELD_STEPS, either("Écris au moins une commande.", "Write at least one command."))
        steps.any { it.length > ServerLimits.COMMAND } -> FormProblem(FIELD_STEPS, either("Une commande est trop longue.", "One command is too long."))
        else -> null
    }

    /** Les comptes qu'une procédure peut prendre : jamais un compte réservé aux personnes (elle part par Mika). */
    fun procedureAccounts(m: MachineDetail): List<ServerAccount> = m.accounts.filter { !it.peopleOnly }
}
