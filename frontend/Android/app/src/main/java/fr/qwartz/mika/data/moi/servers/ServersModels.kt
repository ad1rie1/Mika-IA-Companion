package fr.qwartz.mika.data.moi.servers

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull

/*
 * Les formes de Serveurs dans l'API par personne (`backend/docs/protocole-moi/serveurs.md`, § 17 ; code
 * `app/domains/bastion/api/`, ADR 0331–0334), comme le client web les lit (`frontend/Web/src/api/servers.ts`). Aucune
 * réponse ne porte un secret : un compte nomme son entrée du coffre, une commande et un écran sont rangés masqués.
 *
 * Chaque champ a son défaut : `MikaJson` ignore ce qu'il ne connaît pas, un champ absent ne casse rien. Les instants
 * sont en millisecondes ; les numéros, ceux de la base.
 */

/** Ce que Mika peut faire d'une machine : rien, la connaître, agir sur une carte, agir seule. */
object ServerLevels {
    const val INVISIBLE = "invisible"
    const val KNOWS = "connait"
    const val ASK = "accord"
    const val ALONE = "seule"
    val ALL = listOf(INVISIBLE, KNOWS, ASK, ALONE)
}

/** Ce qu'un partage donne : s'y connecter ; en plus, la régler. */
object ServerShares {
    const val CONNECT = "connecter"
    const val ADMIN = "administrer"
    const val OWNER = "proprietaire"
}

/** L'état d'une clé d'hôte. */
object HostKeyStates {
    const val TO_CONFIRM = "a_confirmer"
    const val CONFIRMED = "confirmee"
    const val CHANGED = "changee"
    const val REPLACED = "remplacee"
}

/** Qui : une personne (`key`, `name`), elle, une personne oubliée ; [me] : la personne connectée. */
@Serializable
data class Who(val kind: String = "", val key: String = "", val name: String = "", val me: Boolean = false) {
    val her: Boolean get() = kind == "mika"
}

/** `{key, name}` : qui a fermé une session, à qui est la clé d'hôte. */
@Serializable
data class KeyName(val key: String = "", val name: String = "")

@Serializable
data class IdName(val id: Int = 0, val name: String = "")

@Serializable
data class IdUser(val id: Int = 0, val user: String = "")

@Serializable
data class LevelLabel(val level: String = "", val label: String = "")

/** Une route : `serveur`, `rebond:<machine>` ([via] : la machine du rebond), `relais:<relais>` ([via] : le relais). */
@Serializable
data class RouteInfo(val route: String = "serveur", val kind: String = "serveur", val label: String = "", val via: IdName? = null)

/**
 * Un de tes relais (« Mika relaie », ADR 0392) : on ne fait que le choisir comme route, il se règle dans la console.
 * [seen] : son dernier branchement (0 : jamais) ; [networks] : les réseaux où il se trouve, d'après lui.
 */
@Serializable
data class Relay(
    val id: Int = 0,
    val name: String = "",
    val connected: Boolean = false,
    val seen: Long = 0,
    val networks: List<String> = emptyList(),
)

@Serializable
data class RelaysList(val items: List<Relay> = emptyList())

@Serializable
data class HostKey(
    val id: Int = 0,
    val algorithm: String = "",
    val fingerprint: String = "",
    val state: String = HostKeyStates.TO_CONFIRM,
    @SerialName("state_label") val stateLabel: String = "",
    val seen: Long = 0,
    @SerialName("last_seen") val lastSeen: Long = 0,
    @SerialName("decided_by") val decidedBy: Who? = null,
    @SerialName("decided_at") val decidedAt: Long = 0,
)

/** Ce que tu peux faire d'une machine (la route le refuse aussi). */
@Serializable
data class MachineCan(
    val connect: Boolean = false,
    val edit: Boolean = false,
    /** Son adresse, son port, ses routes : à son propriétaire seul. */
    val address: Boolean = false,
    val accounts: Boolean = false,
    /** « Réservé aux personnes » sur un compte : à son propriétaire seul. */
    @SerialName("people_only") val peopleOnly: Boolean = false,
    /** Confirmer ou oublier sa clé d'hôte : à son propriétaire seul. */
    @SerialName("host_key") val hostKey: Boolean = false,
    val procedures: Boolean = false,
    val delete: Boolean = false,
    val level: Boolean = false,
    val sensitive: Boolean = false,
    val share: Boolean = false,
    val validate: Boolean = false,
    @SerialName("sessions_all") val sessionsAll: Boolean = false,
    val decide: Boolean = false,
    @SerialName("close_sessions") val closeSessions: Boolean = false,
)

/** Une session ouverte, tenue par un terminal. */
@Serializable
data class OpenedSession(
    val session: Int = 0,
    val who: Who = Who(),
    val user: String = "",
    val since: Long = 0,
    @SerialName("mika_cut") val mikaCut: Boolean = false,
)

@Serializable
data class ProcedureItem(
    val id: Int = 0,
    val name: String = "",
    val state: String = "",
    @SerialName("daily_at") val dailyAt: Int? = null,
    @SerialName("proposed_by") val proposedBy: Who? = null,
)

@Serializable
data class LocalReach(val open: Boolean = false, val by: Who? = null, val at: Long = 0)

@Serializable
data class LastSession(val id: Int = 0, val who: Who = Who(), val started: Long = 0, val ended: Long = 0, val origin: String = "")

@Serializable
data class MachineShare(
    val id: Int = 0,
    val person: Who = Who(),
    val level: String = "",
    @SerialName("level_label") val levelLabel: String = "",
    val account: IdUser? = null,
    val created: Long = 0,
    val by: Who? = null,
)

/** Une machine dans la liste. */
@Serializable
data class Machine(
    val id: Int = 0,
    val key: String = "",
    val name: String = "",
    val host: String = "",
    val port: Int = 22,
    val purpose: String = "",
    val system: String = "",
    val banner: String = "",
    val address: String = "",
    val tags: List<String> = emptyList(),
    val routes: List<RouteInfo> = emptyList(),
    val level: String = ServerLevels.INVISIBLE,
    @SerialName("level_label") val levelLabel: String = "",
    val owner: Who = Who(),
    val mine: Boolean = false,
    val access: String = "",
    @SerialName("access_label") val accessLabel: String = "",
    val can: MachineCan = MachineCan(),
    val local: LocalReach = LocalReach(),
    @SerialName("host_key") val hostKey: HostKey? = null,
    val created: Long = 0,
    val updated: Long = 0,
    val accounts: Int = 0,
    @SerialName("open_sessions") val openSessions: Int = 0,
    @SerialName("open_by") val openBy: List<Who> = emptyList(),
    val opened: List<OpenedSession> = emptyList(),
    @SerialName("last_session") val lastSession: LastSession? = null,
    val procedures: Int = 0,
    @SerialName("to_validate") val toValidate: Int = 0,
    @SerialName("procedure_items") val procedureItems: List<ProcedureItem> = emptyList(),
    val accords: Int = 0,
    val shares: List<MachineShare> = emptyList(),
    @SerialName("my_share") val myShare: Int = 0,
)

/** « À voir » : une clé d'hôte à confirmer, une procédure proposée, un accord qui attend. */
@Serializable
data class TodoItem(
    val kind: String = "",
    val machine: Int = 0,
    @SerialName("machine_name") val machineName: String = "",
    val id: Int = 0,
    val name: String = "",
    val state: String = "",
    val mine: Boolean = false,
    val at: Long = 0,
)

@Serializable
data class MyOpenSession(
    val session: Int = 0,
    val machine: IdName = IdName(),
    val user: String = "",
    val since: Long = 0,
    @SerialName("mika_cut") val mikaCut: Boolean = false,
)

/** `GET serveurs`. [secure] faux : en http hors du réseau local, le terminal sera refusé. */
@Serializable
data class ServersSummary(
    val machines: List<Machine> = emptyList(),
    val todo: List<TodoItem> = emptyList(),
    val open: List<MyOpenSession> = emptyList(),
    val levels: List<LevelLabel> = emptyList(),
    val shares: List<LevelLabel> = emptyList(),
    val secure: Boolean = true,
)

@Serializable
data class AccountEntry(
    val id: Int = 0,
    val name: String = "",
    val kind: String = "",
    val seen: Boolean = false,
    val missing: Boolean = false,
)

@Serializable
data class ServerAccount(
    val id: Int = 0,
    val user: String = "",
    /** Réservé aux personnes : jamais à Mika. */
    @SerialName("people_only") val peopleOnly: Boolean = false,
    val note: String = "",
    val entry: AccountEntry = AccountEntry(),
    val created: Long = 0,
    val used: Long = 0,
    /** Tu t'en sers au terminal. */
    val usable: Boolean = false,
)

@Serializable
data class SensitiveDefault(val key: String = "", val label: String = "", val why: String = "", val removed: Boolean = false, val rule: Int = 0)

@Serializable
data class SensitiveAdded(val id: Int = 0, val pattern: String = "", val why: String = "", val created: Long = 0, val by: Who? = null)

@Serializable
data class SensitiveList(val defaults: List<SensitiveDefault> = emptyList(), val added: List<SensitiveAdded> = emptyList())

@Serializable
data class Procedure(
    val id: Int = 0,
    val machine: Int = 0,
    val name: String = "",
    val steps: List<String> = emptyList(),
    val state: String = "",
    val account: IdUser? = null,
    /** Le compte sur lequel elle partirait. */
    @SerialName("runs_as") val runsAs: IdUser? = null,
    /** L'empreinte de ce qu'on lit, à renvoyer pour la valider. */
    val seen: String = "",
    @SerialName("proposed_by") val proposedBy: Who? = null,
    @SerialName("validated_by") val validatedBy: Who? = null,
    @SerialName("validated_at") val validatedAt: Long = 0,
    /** Minutes après minuit ; `null` : à la demande. */
    @SerialName("daily_at") val dailyAt: Int? = null,
    val why: String = "",
    val created: Long = 0,
    val updated: Long = 0,
) {
    val proposed: Boolean get() = state == PROPOSED

    companion object {
        const val PROPOSED = "proposee"
        const val VALIDATED = "validee"
    }
}

/** La fiche d'une machine (`GET machines/<n>`) : la même forme, ses comptes, ses procédures et ses sessions en listes. */
@Serializable
data class MachineDetail(
    val id: Int = 0,
    val key: String = "",
    val name: String = "",
    val host: String = "",
    val port: Int = 22,
    val purpose: String = "",
    val system: String = "",
    val banner: String = "",
    val address: String = "",
    val tags: List<String> = emptyList(),
    val routes: List<RouteInfo> = emptyList(),
    val level: String = ServerLevels.INVISIBLE,
    @SerialName("level_label") val levelLabel: String = "",
    val owner: Who = Who(),
    val mine: Boolean = false,
    val access: String = "",
    @SerialName("access_label") val accessLabel: String = "",
    val can: MachineCan = MachineCan(),
    val local: LocalReach = LocalReach(),
    @SerialName("host_key") val hostKey: HostKey? = null,
    val created: Long = 0,
    val updated: Long = 0,
    val accounts: List<ServerAccount> = emptyList(),
    @SerialName("host_keys") val hostKeys: List<HostKey> = emptyList(),
    val sensitive: SensitiveList = SensitiveList(),
    val procedures: List<Procedure> = emptyList(),
    @SerialName("open_sessions") val openSessions: List<OpenedSession> = emptyList(),
    @SerialName("last_session") val lastSession: LastSession? = null,
    @SerialName("to_validate") val toValidate: Int = 0,
    val accords: Int = 0,
    val shares: List<MachineShare> = emptyList(),
    @SerialName("my_share") val myShare: Int = 0,
    val jumps: List<IdName> = emptyList(),
)

@Serializable
data class ProcedureRun(
    val proposal: Int = 0,
    val at: Long = 0,
    @SerialName("done_at") val doneAt: Long = 0,
    /** À son heure, lancée par son propriétaire, sur une carte, par elle seule. */
    val how: String = "",
    val by: Who? = null,
    val status: String = "",
    @SerialName("status_label") val statusLabel: String = "",
    val ok: Boolean = false,
    val why: String = "",
    /** 0 : tu ne la relis pas. */
    val session: Int = 0,
    @SerialName("exit_status") val exitStatus: Int? = null,
)

@Serializable
data class ProcedureReply(val procedure: Procedure = Procedure(), val runs: List<ProcedureRun> = emptyList())

@Serializable
data class SessionMachine(val id: Int = 0, val name: String = "", val key: String = "")

@Serializable
data class Command(
    val id: Int = 0,
    val session: Int = 0,
    val machine: Int = 0,
    @SerialName("machine_name") val machineName: String = "",
    @SerialName("machine_key") val machineKey: String = "",
    val user: String = "",
    val who: Who = Who(),
    val at: Long = 0,
    val text: String = "",
    /** `ecrite` : elle l'a écrite ; `reperee` : vue à l'écran d'un terminal. */
    val source: String = "",
    @SerialName("exit_status") val exitStatus: Int? = null,
    @SerialName("duration_ms") val durationMs: Long = 0,
    val output: String = "",
    @SerialName("output_cut") val outputCut: Boolean = false,
    val sensitive: List<String> = emptyList(),
    @SerialName("granted_by") val grantedBy: Who? = null,
    /** `carte`, `procedure`, `trente` ; vide : sans accord. */
    val grant: String = "",
)

/** Une session (une ligne de liste, ou sa fiche : [commands] et [canClose] n'y sont qu'alors). */
@Serializable
data class Session(
    val id: Int = 0,
    val machine: SessionMachine = SessionMachine(),
    val who: Who = Who(),
    @SerialName("for") val forWho: Who? = null,
    val account: Int = 0,
    val user: String = "",
    val route: RouteInfo = RouteInfo(),
    val origin: String = "",
    @SerialName("origin_label") val originLabel: String = "",
    @SerialName("via_session") val viaSession: Int = 0,
    val started: Long = 0,
    val ended: Long = 0,
    val open: Boolean = false,
    val held: Boolean = false,
    @SerialName("mika_cut") val mikaCut: Boolean = false,
    val exits: List<Int> = emptyList(),
    val screen: Boolean = false,
    @SerialName("closed_by") val closedBy: Who? = null,
    val reason: String = "",
)

@Serializable
data class SessionSheet(
    val id: Int = 0,
    val machine: SessionMachine = SessionMachine(),
    val who: Who = Who(),
    @SerialName("for") val forWho: Who? = null,
    val account: Int = 0,
    val user: String = "",
    val route: RouteInfo = RouteInfo(),
    val origin: String = "",
    @SerialName("origin_label") val originLabel: String = "",
    @SerialName("via_session") val viaSession: Int = 0,
    val started: Long = 0,
    val ended: Long = 0,
    val open: Boolean = false,
    val held: Boolean = false,
    @SerialName("mika_cut") val mikaCut: Boolean = false,
    val exits: List<Int> = emptyList(),
    val screen: Boolean = false,
    @SerialName("closed_by") val closedBy: Who? = null,
    val reason: String = "",
    val commands: List<Command> = emptyList(),
    @SerialName("can_close") val canClose: Boolean = false,
)

@Serializable
data class SessionsPage(val items: List<Session> = emptyList(), val more: Boolean = false, val offset: Int = 0)

@Serializable
data class CommandsPage(val items: List<Command> = emptyList(), val more: Boolean = false, val offset: Int = 0, val q: String = "")

/** Un événement de l'écran : `[secondes, sorte, données]` — `o` ce qu'elle a affiché, `r` une taille, `m` un repère. */
data class CastEvent(val t: Double, val kind: String, val data: String)

@Serializable
data class ScreenHeader(val width: Int = 80, val height: Int = 24, val timestamp: Long? = null, val title: String? = null)

/** `…/ecran` : une page d'événements ([events] lus par [castEvents]). */
@Serializable
data class ScreenPage(
    val header: ScreenHeader = ScreenHeader(),
    val events: List<JsonElement> = emptyList(),
    val offset: Int = 0,
    val next: Int? = null,
    val total: Int = 0,
    val duration: Double = 0.0,
    val complete: Boolean = true,
    val open: Boolean = false,
) {
    /** Ses événements lisibles ; un événement mal formé s'écarte. */
    fun castEvents(): List<CastEvent> = events.mapNotNull { e ->
        val a = e as? JsonArray ?: return@mapNotNull null
        if (a.size < 3) return@mapNotNull null
        val t = (a[0] as? JsonPrimitive)?.doubleOrNull ?: return@mapNotNull null
        val kind = (a[1] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull ?: return@mapNotNull null
        val data = (a[2] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull ?: return@mapNotNull null
        CastEvent(t, kind, data)
    }
}

/** Une demande d'accord de Mika. */
@Serializable
data class Accord(
    val id: Int = 0,
    val capability: String = "",
    val label: String = "",
    val op: String = "",
    val machine: IdName = IdName(),
    val owner: Who = Who(),
    @SerialName("for") val forWho: Who? = null,
    /** Exactement ce qui partirait. */
    val text: String = "",
    /** À renvoyer pour l'accepter telle qu'elle a été lue. */
    val digest: String = "",
    val blocked: String = "",
    @SerialName("via_session") val viaSession: Int = 0,
    val at: Long = 0,
    val expires: Long = 0,
    val mine: Boolean = false,
    /** Au propriétaire : `accept`, `trente` (jamais pour une commande sensible), `refuse`. */
    val choices: List<String> = emptyList(),
) {
    val sensitive: Boolean get() = capability == BASTION_SENSITIVE
}

/** Les capacités des cartes d'accord du bastion (`bastion.run`, `bastion.sensitive`). */
const val BASTION_RUN = "bastion.run"
const val BASTION_SENSITIVE = "bastion.sensitive"
val BASTION_CAPABILITIES: Set<String> = setOf(BASTION_RUN, BASTION_SENSITIVE)

@Serializable
data class AccordsList(val items: List<Accord> = emptyList())

/** Ce qu'on décide d'une demande : accorder, accorder 30 min, refuser. */
object AccordDecisions {
    const val ACCEPT = "accept"
    const val THIRTY = "trente"
    const val REFUSE = "refuse"
}

@Serializable
data class SshKeyUse(val machine: IdName = IdName(), val account: IdUser = IdUser())

@Serializable
data class SshKeyLine(
    val entry: Int = 0,
    val name: String = "",
    val fingerprint: String = "",
    @SerialName("public_key") val publicKey: String = "",
    @SerialName("has_passphrase") val hasPassphrase: Boolean = false,
    val created: Long = 0,
    @SerialName("used_by") val usedBy: List<SshKeyUse> = emptyList(),
)

@Serializable
data class SensitiveRule(val key: String = "", val label: String = "", val why: String = "")

@Serializable
data class ByMachineAdded(val id: Int = 0, val pattern: String = "", val why: String = "")

@Serializable
data class ByMachineRemoved(val id: Int = 0, val key: String = "", val label: String = "", val why: String = "")

@Serializable
data class ByMachine(
    val machine: SessionMachine = SessionMachine(),
    val added: List<ByMachineAdded> = emptyList(),
    val removed: List<ByMachineRemoved> = emptyList(),
)

@Serializable
data class Keep(@SerialName("sessions_days") val sessionsDays: Int = 0, @SerialName("screens_days") val screensDays: Int = 0)

@Serializable
data class Footprint(
    val sessions: Int = 0,
    val commands: Int = 0,
    val screens: Int = 0,
    @SerialName("screens_bytes") val screensBytes: Long = 0,
    @SerialName("rows_bytes") val rowsBytes: Long = 0,
)

@Serializable
data class LocalMode(val mode: String = "", val label: String = "")

@Serializable
data class OriginLabel(val origin: String = "", val label: String = "")

/** `GET reglages`. [secure] faux : ni clé privée ni phrase de passe ne partent de l'écran. */
@Serializable
data class ServersSettings(
    val sensitive: List<SensitiveRule> = emptyList(),
    @SerialName("by_machine") val byMachine: List<ByMachine> = emptyList(),
    val keep: Keep = Keep(),
    val footprint: Footprint = Footprint(),
    val local: LocalMode? = null,
    @SerialName("ssh_keys") val sshKeys: List<SshKeyLine> = emptyList(),
    val origins: List<OriginLabel> = emptyList(),
    val secure: Boolean = true,
)

@Serializable
data class MachineRef(val id: Int = 0, val key: String = "", val name: String = "")

/** Le sort d'une écriture (`{"ok", "message"}` et ce qu'elle rend). */
@Serializable
data class ServersDone(
    val ok: Boolean = true,
    val message: String = "",
    /** La machine écrite (sa forme de liste ou sa fiche : seuls son numéro, sa clé et son nom servent ici). */
    val machine: MachineRef? = null,
    val account: Int = 0,
    val procedure: Procedure? = null,
    val proposal: Int = 0,
    val status: String = "",
    @SerialName("host_key") val hostKey: HostKey? = null,
    val rule: Int = 0,
)

/** Les bornes que l'API applique (`app/domains/bastion/api/`, en caractères), comme le web (`SERVER_LIMITS`). */
object ServerLimits {
    const val NAME = 120
    const val HOST = 300
    const val PURPOSE = 300
    const val SEARCH = 200
    const val REASON = 300
    const val NOTE = 300
    const val PATTERN = 200
    const val COMMAND = 4000
    const val KEY = 40
    const val PAGE = 50
}
