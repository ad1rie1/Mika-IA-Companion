package fr.qwartz.mika.ui

import fr.qwartz.mika.core.DeepLinks
import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.data.moi.agenda.AgendaTarget
import fr.qwartz.mika.data.moi.agenda.HerDate
import fr.qwartz.mika.data.moi.carte.EventItem
import fr.qwartz.mika.data.moi.carte.Place
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer

/**
 * Les écrans d'une session ouverte. La connexion n'en fait pas partie : c'est la session qui la montre.
 *
 * Les rubriques du tiroir (ADR 0235, 0296, 0298, 0309, 0322, 0329, 0331) sont [isTopLevel] : le chat, Projets, Apps,
 * Mail, Teams, Agenda, Carte, Téléphone, Contacts, Coffre, Serveurs, Outils, Paramètres.
 * Les autres s'ouvrent par-dessus l'écran qui les montre (un mail, un fil, un voyage, une page de réglages).
 */
@Serializable
sealed interface Route {
    @Serializable @SerialName("chat")
    data object Chat : Route

    /** « Ce qu'elle fait » : son visage l'ouvre, sur chaque écran. */
    @Serializable @SerialName("mind")
    data object Mind : Route

    /** Paramètres : ton compte et ses accès, puis ce téléphone. */
    @Serializable @SerialName("settings")
    data object Settings : Route

    /** Une page de Paramètres ([page] : `compte`, `boites`, `notifications`…), et ce qu'elle règle ([key]). */
    @Serializable @SerialName("settings_page")
    data class SettingsPage(val page: String, val key: String = "") : Route

    /** Une image de Mika en plein écran : de quoi la recharger et l'enregistrer. */
    @Serializable @SerialName("viewer")
    data class Viewer(
        val fileId: String,
        val name: String,
        val url: String,
        val mime: String? = null,
        val size: Long? = null,
    ) : Route

    // ── Projets (ADR 0296) ──────────────────────────────────────────────
    /** [tab] : `a-faire` (ce qui t'attend dans tous tes projets) ou `projets`. */
    @Serializable @SerialName("projects")
    data class Projects(val tab: String = "a-faire") : Route

    /** Une attente d'« À faire », de quoi la lire et la décider : son projet, sa clé (`waitingKey`). */
    @Serializable @SerialName("project_todo")
    data class ProjectTodo(val project: Int, val key: String) : Route

    /** La fiche d'un projet ; [tab] : `vue`, `objectifs`, `tickets`, `code`, `documentation`, `activite`,
     *  `dependances`, `listes`. */
    @Serializable @SerialName("project")
    data class Project(val id: Int, val tab: String = "vue") : Route

    /** Un objectif (`o2`) ou une mission (`m5`) du projet [id]. */
    @Serializable @SerialName("project_goal")
    data class ProjectGoal(val id: Int, val key: String) : Route

    /** Un ticket du projet [id], par son numéro. */
    @Serializable @SerialName("project_ticket")
    data class ProjectTicket(val id: Int, val number: Int) : Route

    /**
     * Une page du code du projet [id] ; [kind] (`CodePages`) : `fichier` ([key] : son chemin, [ref] : sa branche ou son
     * commit), `commit` (son empreinte), `pull` (son numéro, ou `o<objectif>` ; [pane] : son volet), `branche` (son
     * nom), `issue` (son numéro), `ci` (l'empreinte du commit vérifié).
     */
    @Serializable @SerialName("project_code")
    data class ProjectCode(val id: Int, val kind: String, val key: String, val ref: String = "", val pane: String = "") : Route

    /**
     * Une page de détail des autres onglets du projet [id] ; [kind] (`SheetPages`) : `page` (une page de documentation,
     * [key] : son chemin), `ecrire` (l'écrire), `nouvelle` (une page nouvelle : [key] son chemin, [ref] son titre),
     * `decision` (son numéro), `execution` (son identifiant), `lien` (sa clé : `lit-3`, `luPar-3`), `element` ([ref] :
     * sa liste, [key] : sa clé), `reglages` ([key] : une section ; vide : ce qui se règle).
     */
    @Serializable @SerialName("project_page")
    data class ProjectPage(val id: Int, val kind: String, val key: String = "", val ref: String = "") : Route

    // ── Apps (ADR 0322) ─────────────────────────────────────────────────
    /** Les apps de la Forge que tu peux ouvrir : les tiennes, puis celles qu'on t'ouvre. */
    @Serializable @SerialName("apps")
    data object Apps : Route

    /**
     * Un écran d'une app ([screen] vide : celui qui s'ouvre), et les paramètres qui l'ouvrent (ceux d'un lien ; un filtre
     * changé sur place ne s'y écrit pas). Les écrans d'une app au sommet de la pile forment un tout : sa flèche en sort
     * ([BackStack.within]).
     */
    @Serializable @SerialName("app_page")
    data class AppPage(val app: String, val screen: String = "", val params: Map<String, String> = emptyMap()) : Route

    // ── Mail ────────────────────────────────────────────────────────────
    @Serializable @SerialName("mail")
    data object Mail : Route

    /** Un mail, par sa référence (`boîte:Message-ID`). */
    @Serializable @SerialName("mail_message")
    data class MailMessage(val ref: String) : Route

    /** Ses brouillons, toutes boîtes. */
    @Serializable @SerialName("mail_drafts")
    data object MailDrafts : Route

    /** Un de ses brouillons : exactement ce qui partira. */
    @Serializable @SerialName("mail_draft")
    data class MailDraft(val id: String) : Route

    /** Écrire : [mode] `new`, `reply`, `reply_all`, `forward` ou `edit` (retoucher son brouillon [draft]). Un mail
     *  nouveau peut naître à quelqu'un ([to], son adresse, et [toName] : « Écrire » depuis sa fiche de Contacts), ou de
     *  ce que propose un lien `mailto:` d'un mail ([to] et [cc] : des adresses en en-tête, [subject], [body]). */
    @Serializable @SerialName("mail_compose")
    data class MailCompose(
        val mode: String = "new",
        val ref: String = "",
        val draft: String = "",
        val to: String = "",
        val toName: String = "",
        val cc: String = "",
        val subject: String = "",
        val body: String = "",
    ) : Route

    // ── Teams ───────────────────────────────────────────────────────────
    @Serializable @SerialName("teams")
    data object Teams : Route

    /** Une conversation, par sa clé (`<compte>~<identifiant>`). */
    @Serializable @SerialName("teams_thread")
    data class TeamsThread(val key: String) : Route

    /** Ses réponses dans tes comptes Teams. */
    @Serializable @SerialName("teams_replies")
    data object TeamsReplies : Route

    // ── Agenda (ADR 0309) ───────────────────────────────────────────────
    /** Ses agendas, dans la dernière vue choisie (Planning · Jour · 3 jours · Semaine · Mois). */
    @Serializable @SerialName("agenda")
    data object Agenda : Route

    /** La fiche d'un événement (une occurrence d'une série, par sa clé). */
    @Serializable @SerialName("agenda_event")
    data class AgendaEvent(val event: Int, val occurrence: String = "") : Route

    /** Ce que Mika propose d'ajouter, par son numéro (celui de sa carte d'accord). */
    @Serializable @SerialName("agenda_proposal")
    data class AgendaProposal(val id: Int) : Route

    /** Une date de « L'agenda de Mika » : sa mémoire, telle que la période l'a lue. */
    @Serializable @SerialName("agenda_her")
    data class AgendaHer(val date: HerDate) : Route

    /**
     * Le formulaire en plein écran : [mode] `nouveau` (à [day], à [minute] si un créneau a été touché), `modifier`,
     * `dupliquer` (l'occurrence [event]/[occurrence]), `proposition` (ce que Mika propose, [proposal]).
     */
    @Serializable @SerialName("agenda_form")
    data class AgendaForm(
        val mode: String,
        val event: Int = 0,
        val occurrence: String = "",
        val proposal: Int = 0,
        val day: String = "",
        val minute: Int = -1,
    ) : Route

    /** Ses invitations qui attendent sa réponse. */
    @Serializable @SerialName("agenda_invitations")
    data object AgendaInvitations : Route

    @Serializable @SerialName("agenda_search")
    data object AgendaSearch : Route

    /** Outils › Droits : le tableau de droits d'un de ses agendas. */
    @Serializable @SerialName("calendar_rights")
    data class CalendarRights(val calendar: String) : Route

    // ── Carte ───────────────────────────────────────────────────────────
    /**
     * [tab] : `explorer`, `evenements`, `itineraire`, `voyages` ; [look] : ce qu'elle a cherché ou montré
     * (`regards/<seq>`) ; [to] : l'arrivée qu'« Itinéraire jusqu'ici » demande à Itinéraire (un lieu d'Explorer, d'une
     * fiche), que l'onglet prend une fois.
     */
    @Serializable @SerialName("carte")
    data class Carte(val tab: String = "explorer", val look: String = "", val to: Place? = null) : Route

    @Serializable @SerialName("trip")
    data class Trip(val id: String) : Route

    /**
     * La fiche d'un lieu (ADR 0259) : [id] `l<n>`, son objet d'OpenStreetMap `n123`/`w45`/`r6`, ou `t:<uuid>` ; [hint] :
     * sa ligne de la liste (ce qu'on montre pendant la lecture, sa distance) ; [mika] : Mika te l'a proposé (rose).
     */
    @Serializable @SerialName("place_fiche")
    data class PlaceFiche(val id: String, val hint: Place? = null, val mika: Boolean = false) : Route

    /** La fiche d'un événement (`e:<uuid>`) ; [hint] : sa ligne de la liste ; [mika] : Mika l'a trouvé pour toi. */
    @Serializable @SerialName("event_fiche")
    data class EventFiche(val id: String, val hint: EventItem? = null, val mika: Boolean = false) : Route

    // ── Téléphone ───────────────────────────────────────────────────────
    /** [tab] : `messages` ou `position`. */
    @Serializable @SerialName("phone")
    data class Phone(val tab: String = "messages") : Route

    /** Une conversation lue sur le téléphone (`<appli>|<fil>`). */
    @Serializable @SerialName("phone_thread")
    data class PhoneThread(val key: String) : Route

    // ── Contacts (ADR 0298) ─────────────────────────────────────────────
    /** Tous ceux qu'elle connaît pour toi, et leurs organisations. */
    @Serializable @SerialName("contacts")
    data object Contacts : Route

    /** La fiche d'un contact, par son numéro. */
    @Serializable @SerialName("contact")
    data class Contact(val id: Int) : Route

    // ── Coffre (ADR 0329) ───────────────────────────────────────────────
    /**
     * Le coffre, dans une vue : `tout`, `favoris`, `cat-<n>` (0 : hors catégorie) — des puces, au même endroit — ou
     * `recus`, `partages`, `sante`, chacune sa page par-dessus. Aucune valeur ne passe par une route : elle se garde.
     */
    @Serializable @SerialName("vault")
    data class Vault(val view: String = "tout") : Route

    /**
     * Une entrée ([id]) ou une carte qu'on te tend ([card] : `c<n>`, sa seule Fiche), ouverte depuis la vue [view] ;
     * [tab] : `fiche`, `partages`, `historique`.
     */
    @Serializable @SerialName("vault_entry")
    data class VaultEntry(val id: Int = 0, val card: String = "", val view: String = "tout", val tab: String = "fiche") : Route

    /** Créer une entrée ([id] 0, dans la catégorie [category]), ou modifier l'entrée [id] ; [generate] : un mot de
     *  passe neuf déjà tiré (« Changer le mot de passe »), [totp] : le champ du code 2FA en avant. */
    @Serializable @SerialName("vault_form")
    data class VaultForm(val id: Int = 0, val category: Int = -1, val generate: Boolean = false, val totp: Boolean = false) : Route

    /** Régler une catégorie ([id]) ou en créer une (0). */
    @Serializable @SerialName("vault_category")
    data class VaultCategory(val id: Int = 0) : Route

    /** Importer un export d'un autre gestionnaire, en deux temps. */
    @Serializable @SerialName("vault_import")
    data object VaultImport : Route

    // ── Serveurs (ADR 0331–0334) ────────────────────────────────────────
    /** La rubrique : [tab] `machines` (et « À voir ») ou `sessions` (et la recherche dans les commandes). */
    @Serializable @SerialName("servers")
    data class Servers(val tab: String = "machines") : Route

    /** La fiche d'une machine ; [tab] : `apercu`, `sessions`, `procedures`, `acces`. */
    @Serializable @SerialName("server_machine")
    data class ServerMachine(val id: Int, val tab: String = "apercu") : Route

    /** Déclarer une machine ([id] 0) ou modifier la machine [id]. */
    @Serializable @SerialName("server_form")
    data class ServerForm(val id: Int = 0) : Route

    /** Une procédure [id] de la machine [machine]. */
    @Serializable @SerialName("server_procedure")
    data class ServerProcedure(val id: Int, val machine: Int) : Route

    /** Écrire une procédure ([id] 0) ou la modifier, sur la machine [machine]. */
    @Serializable @SerialName("server_procedure_form")
    data class ServerProcedureForm(val machine: Int, val id: Int = 0) : Route

    /**
     * Le terminal d'une machine, avec son compte [account] (0 : le premier) ; [terminal] : la session déjà ouverte par
     * l'app qu'il montre (0 : en ouvrir une). Aucune valeur ni aucune clé ne passe par une route.
     */
    @Serializable @SerialName("server_terminal")
    data class ServerTerminal(val machine: Int, val account: Int = 0, val terminal: Long = 0) : Route

    /** Le lecteur d'une session ; [at] : la seconde où se placer (-1 : au début), [atMs] : l'instant d'une commande. */
    @Serializable @SerialName("server_session")
    data class ServerSession(val id: Int, val at: Double = -1.0, val atMs: Long = 0) : Route

    // ── Outils, recherche, fichiers ─────────────────────────────────────
    /** [tab] : `droits`, `services`, `accords`. */
    @Serializable @SerialName("tools")
    data class Tools(val tab: String = "droits") : Route

    /** Rechercher : [scope] `all`, ou `chat` (depuis la loupe du chat : la conversation d'abord). */
    @Serializable @SerialName("search")
    data class Search(val scope: String = "all") : Route

    @Serializable @SerialName("files")
    data object Files : Route
}

/** Une rubrique du tiroir : on y arrive depuis le chat, et « retour » y ramène. */
val Route.isTopLevel: Boolean
    get() = this == Route.Chat || this is Route.Projects || this == Route.Apps || this == Route.Mail || this == Route.Teams || this == Route.Agenda ||
        this is Route.Carte || this is Route.Phone || this == Route.Contacts || this is Route.Vault || this is Route.Servers || this is Route.Tools ||
        this == Route.Settings

/**
 * La pile d'écrans — une petite pile plutôt que navigation-compose. Immuable : chaque geste rend une nouvelle pile, que
 * Compose observe et que `rememberSaveable` garde (en JSON) au-delà d'une rotation ou d'une mort du processus.
 *
 * Règles : la conversation est toujours au fond ; une rubrique du tiroir s'ouvre juste au-dessus d'elle ([open]) ;
 * revenir à un écran déjà ouvert dépile jusqu'à lui (jamais deux fois le même écran) ; une image remplace l'image
 * ouverte ; changer d'onglet dans une rubrique ([replaceTop]) ne s'empile pas.
 */
data class BackStack(val routes: List<Route> = listOf(Route.Chat)) {
    init {
        require(routes.firstOrNull() == Route.Chat) { "la conversation est toujours au fond de la pile" }
    }

    val top: Route get() = routes.last()
    val canPop: Boolean get() = routes.size > 1

    /** La rubrique ouverte : la dernière rubrique du tiroir de la pile (le chat au pire). */
    val section: Route get() = routes.last { it.isTopLevel }

    /**
     * La conversation est au sommet : ses bulles sont à l'écran (et s'y marquent lues). « Ce qu'elle fait », une image,
     * la recherche ou les fichiers ouverts par-dessus ne la montrent pas : une réponse qui arrive là se notifie.
     */
    val showsChat: Boolean get() = top == Route.Chat

    fun push(route: Route): BackStack {
        if (route == top) return this
        if (route == Route.Chat) return BackStack()
        val existing = if (route is Route.Viewer) {
            routes.indexOfLast { it is Route.Viewer }
        } else {
            routes.indexOf(route)
        }
        if (existing > 0) return BackStack(routes.subList(0, existing) + route)
        return BackStack(routes + route)
    }

    /** Une rubrique du tiroir : seule au-dessus du chat ; un autre écran s'empile ([push]). */
    fun open(route: Route): BackStack = when {
        route == Route.Chat -> BackStack()
        route.isTopLevel -> BackStack(listOf(Route.Chat, route))
        else -> push(route)
    }

    /** Le même écran sous une autre forme (un autre onglet) : il remplace le sommet sans s'empiler. */
    fun replaceTop(route: Route): BackStack =
        if (!canPop || route == Route.Chat) open(route) else BackStack(routes.dropLast(1) + route)

    /**
     * Dans l'ensemble d'écrans au sommet que [inside] reconnaît (ceux d'une app de la Forge) : revenir au dernier qui
     * vérifie [target] s'il y en a un ; sinon remplacer tout l'ensemble par [fallback] — `null` : en sortir, vers ce qui
     * y menait. Un onglet de l'app, un retour d'écran de détail, la flèche qui sort de l'app.
     */
    fun within(inside: (Route) -> Boolean, target: (Route) -> Boolean, fallback: Route?): BackStack {
        var start = routes.size
        while (start > 1 && inside(routes[start - 1])) start--
        for (i in routes.indices.reversed()) {
            if (i < start) break
            if (target(routes[i])) return BackStack(routes.subList(0, i + 1))
        }
        val base = BackStack(routes.subList(0, start))
        return if (fallback == null) base else base.push(fallback)
    }

    /** Un cran en arrière ; `null` à la racine (le geste « retour » sort alors de l'app). */
    fun pop(): BackStack? = if (canPop) BackStack(routes.dropLast(1)) else null

    fun encode(): String = MikaJson.encodeToString(ROUTES, routes)

    companion object {
        private val ROUTES = ListSerializer(Route.serializer())

        /** Relire une pile gardée ; illisible ou incohérente → la conversation seule. */
        fun decode(raw: String?): BackStack {
            if (raw.isNullOrBlank()) return BackStack()
            return try {
                val routes = MikaJson.decodeFromString(ROUTES, raw)
                if (routes.firstOrNull() == Route.Chat) BackStack(routes) else BackStack()
            } catch (_: IllegalArgumentException) {
                BackStack()
            }
        }

        /** Ce qu'ouvre une notification : la conversation, ou un écran par-dessus. */
        fun forDeepLink(target: String?): BackStack = when (target) {
            DeepLinks.SETTINGS -> BackStack(listOf(Route.Chat, Route.Settings))
            DeepLinks.MIND -> BackStack(listOf(Route.Chat, Route.Mind))
            DeepLinks.MAIL_DRAFTS -> BackStack(listOf(Route.Chat, Route.Mail, Route.MailDrafts))
            DeepLinks.TEAMS_REPLIES -> BackStack(listOf(Route.Chat, Route.Teams, Route.TeamsReplies))
            DeepLinks.PHONE -> BackStack(listOf(Route.Chat, Route.Phone()))
            DeepLinks.AGENDA -> BackStack(listOf(Route.Chat, Route.Agenda))
            else -> when (val t = AgendaTarget.decode(target)) {
                // une notification du canal « Agenda » : l'invitation ou ce que Mika propose, par-dessus l'Agenda
                is AgendaTarget.Event -> BackStack(listOf(Route.Chat, Route.Agenda, Route.AgendaEvent(t.event, t.occurrence)))
                is AgendaTarget.Ask -> BackStack(listOf(Route.Chat, Route.Agenda, Route.AgendaProposal(t.proposal)))
                null -> BackStack()
            }
        }
    }
}
