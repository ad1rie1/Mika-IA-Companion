package fr.qwartz.mika.data.moi.vault

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/*
 * Les formes du Coffre dans l'API par personne (`backend/docs/protocole-moi/coffre.md`, § 16 ; code
 * `app/domains/vault/api/`, ADR 0329). Aucune lecture (`GET`) ne porte une valeur : ni le mot de passe, ni les notes, ni
 * la graine du code 2FA, ni un champ scellé, ni une ancienne valeur. Une valeur ne sort que par un `POST`
 * ([OpenedValue], [TotpCode]) et ne vit qu'en mémoire, le temps de la montrer : ces deux formes, comme [Generated], ne
 * disent jamais leur valeur dans leur `toString` (un journal, un message d'erreur ne la recopient pas).
 *
 * Chaque champ a son défaut : `MikaJson` ignore ce qu'il ne connaît pas, et un champ absent ne casse rien. Les instants
 * sont en millisecondes ; les numéros, ceux de la base.
 */

/** Ce que Mika fait d'une entrée (ADR 0329) : rien, la connaître, s'en servir sur ton accord, s'en servir seule. */
object VaultLevels {
    const val INVISIBLE = "invisible"
    const val KNOWS = "connait"
    const val ASK = "accord"
    const val ALONE = "seule"
    val ALL = listOf(INVISIBLE, KNOWS, ASK, ALONE)
}

/** Les sortes d'entrée : un identifiant (et son mot de passe), une clé d'API, une note sécurisée. */
object VaultKinds {
    const val LOGIN = "login"
    const val KEY = "cle"
    const val NOTE = "note"
    /** Une clé SSH (ADR 0332) : générée ou importée, jamais tapée ; sa clé privée reste scellée sur le serveur. */
    const val SSH = "ssh"
    /** Celles qu'on tape (une clé SSH se génère ou s'importe). */
    val ALL = listOf(LOGIN, KEY, NOTE)
}

/** Une clé SSH : sa clé publique (une ligne d'`authorized_keys`), son empreinte (`SHA256:…`), sa sorte (`ssh-ed25519`…). */
@Serializable
data class VaultSsh(
    @SerialName("public_key") val publicKey: String = "",
    val fingerprint: String = "",
    @SerialName("has_passphrase") val hasPassphrase: Boolean = false,
    val type: String = "",
)

/** Ce que tu as d'une entrée : la tienne, un partage (s'en servir, la changer en plus), une carte qu'on te tend. */
object VaultAccess {
    const val OWNER = "proprietaire"
    const val USE = "utiliser"
    const val EDIT = "modifier"
    const val CARD = "carte"
}

/** Les vues de la liste (`vue`), et les tris (`tri`). */
object VaultViews {
    const val ALL = "tout"
    const val FAVORITES = "favoris"
    const val CATEGORY = "categorie"
    const val RECEIVED = "recus"
    const val SHARING = "partages"
    const val HEALTH = "sante"
    const val SORT_NAME = "nom"
    const val SORT_CHANGED = "change"
}

/** Les bornes que l'API applique (en caractères), comme le client web (`api/vault.ts::VAULT_LIMITS`). */
object VaultLimits {
    const val SEARCH = 120
    const val NAME = 200
    const val KEY = 60
    const val LOGIN = 400
    const val SECRET = 20_000
    const val SITES = 20
    const val SITE = 300
    const val FIELDS = 30
    const val FIELD_NAME = 100
    const val CATEGORY_NAME = 80
    const val TOTP = 2000
    const val PAGE = 200
    const val HISTORY_PAGE = 50
    /** Le mot de passe d'un fichier KeePass ; le fichier lui-même (le serveur refuse au-delà : 413). */
    const val IMPORT_PASSWORD = 1000
    const val IMPORT_FILE = 20L * 1024 * 1024
}

// ── Le résumé ───────────────────────────────────────────────────────────

@Serializable
data class CategoryShare(val id: Int = 0, val person: String = "", val name: String = "", val level: String = "")

@Serializable
data class VaultCategory(
    val id: Int = 0,
    val name: String = "",
    val icon: String = "",
    val color: String = "",
    /** Ce que Mika fait de ses entrées (celles qui n'ont pas leur propre niveau). */
    val level: String = VaultLevels.KNOWS,
    @SerialName("level_label") val levelLabel: String = "",
    val position: Int = 0,
    val count: Int = 0,
    val shares: List<CategoryShare> = emptyList(),
)

@Serializable
data class CodeLabel(val code: String = "", val label: String = "")

@Serializable
data class VaultCounts(
    val all: Int = 0,
    val favorites: Int = 0,
    val uncategorized: Int = 0,
    val received: Int = 0,
    val sharing: Int = 0,
    val review: Int = 0,
)

/** Les bornes du générateur : ses sortes, la longueur et le nombre de mots permis. */
@Serializable
data class GeneratorBounds(
    val kinds: List<String> = listOf(Recipe.CHARACTERS, Recipe.PASSPHRASE),
    val length: List<Int> = listOf(8, 64),
    val words: List<Int> = listOf(3, 10),
)

/** `GET /coffre` : tes catégories, les compteurs des vues, la santé, ce que les écrans proposent. */
@Serializable
data class VaultSummary(
    val plugged: Boolean = true,
    val categories: List<VaultCategory> = emptyList(),
    val counts: VaultCounts = VaultCounts(),
    /** Combien de `faible`, `reutilise`, `ancien`, `2fa`, `doublon`. */
    val health: Map<String, Int> = emptyMap(),
    val levels: List<CodeLabel> = emptyList(),
    @SerialName("share_levels") val shareLevels: List<CodeLabel> = emptyList(),
    val kinds: List<CodeLabel> = emptyList(),
    /** Les sources d'import que le serveur permet. */
    val sources: List<CodeLabel> = emptyList(),
    /** Le serveur lit un `.kdbx`. */
    val keepass: Boolean = false,
    val generator: GeneratorBounds = GeneratorBounds(),
    @SerialName("hide_after_s") val hideAfterS: Int = 30,
    @SerialName("card_hours") val cardHours: Int = 24,
    @SerialName("reveals_per_h") val revealsPerH: Int = 20,
    /** Ce transport peut-il porter une valeur (https, ou la maison) — `null` : un serveur qui ne le dit pas. */
    val secure: Boolean? = null,
    /** Ce que l'historique d'une entrée garde, en jours ; 0 : non dit (un an, ADR 0329). */
    @SerialName("history_days") val historyDays: Int = 0,
)

// ── Une entrée ──────────────────────────────────────────────────────────

/** Une carte qu'on te tend (`recus`) : sa référence, jusqu'à quand, si elle ne tend que le code 2FA. */
@Serializable
data class ReceivedCard(val ref: String = "", val expires: Long = 0, val code: Boolean = false)

/** Une entrée nommée (un doublon, une entrée de même valeur, une catégorie). */
@Serializable
data class NamedRef(val id: Int = 0, val name: String = "")

@Serializable
data class VaultField(
    val id: Int = 0,
    val name: String = "",
    val sealed: Boolean = false,
    /** La valeur des seuls champs non scellés ; vide pour un champ scellé. */
    val value: String = "",
)

@Serializable
data class VaultVersion(
    val id: Int = 0,
    val number: Int = 0,
    @SerialName("set_at") val setAt: Long = 0,
    @SerialName("replaced_at") val replacedAt: Long = 0,
)

/** Ce que tu peux faire d'une entrée : l'écran éteint le reste (la route le refuse aussi). */
@Serializable
data class VaultCan(
    val reveal: Boolean = false,
    val notes: Boolean = false,
    val code: Boolean = false,
    val edit: Boolean = false,
    val delete: Boolean = false,
    val favorite: Boolean = false,
    val move: Boolean = false,
    val level: Boolean = false,
    val share: Boolean = false,
    val card: Boolean = false,
    val versions: Boolean = false,
    val restore: Boolean = false,
    val history: Boolean = false,
    val quit: Boolean = false,
)

@Serializable
data class TabCounts(val shares: Int = 0, val history: Int = 0)

/**
 * Une entrée, sans aucune valeur. Une ligne de liste n'a que la première partie ; la fiche (`entrees/<n>`) et une carte
 * du chat (`cartes/<ref>`) ont aussi leurs champs, ce que tu peux en faire, et les compteurs de leurs onglets (leur
 * défaut : vides).
 */
@Serializable
data class VaultEntry(
    val id: Int = 0,
    val key: String = "",
    val kind: String = VaultKinds.LOGIN,
    @SerialName("kind_label") val kindLabel: String = "",
    val name: String = "",
    /** Le nom de son icône (ADR 0330) ; vide, ou un nom que l'app ne connaît pas : ses initiales. */
    val icon: String = "",
    /** 0 pour une entrée d'un autre (sa catégorie n'est pas à toi). */
    val category: Int = 0,
    @SerialName("category_name") val categoryName: String = "",
    @SerialName("category_icon") val categoryIcon: String = "",
    @SerialName("category_color") val categoryColor: String = "",
    val login: String = "",
    val sites: List<String> = emptyList(),
    @SerialName("has_totp") val hasTotp: Boolean = false,
    @SerialName("has_secret") val hasSecret: Boolean = false,
    @SerialName("has_notes") val hasNotes: Boolean = false,
    val favorite: Boolean = false,
    /** Ce que Mika en fait (celui de son propriétaire, même pour toi). */
    val level: String = VaultLevels.INVISIBLE,
    @SerialName("level_label") val levelLabel: String = "",
    /** Son niveau à elle ; vide : celui de sa catégorie. */
    @SerialName("level_own") val levelOwn: String = "",
    val strength: String = "",
    val created: Long = 0,
    val updated: Long = 0,
    /** Quand sa valeur a changé. */
    val changed: Long = 0,
    val revision: Int = 0,
    val versions: Int = 0,
    val health: List<String> = emptyList(),
    val twin: NamedRef? = null,
    val mine: Boolean = true,
    val access: String = VaultAccess.OWNER,
    /** Tu la partages, ou une carte est en cours. */
    val shared: Boolean = false,
    val owner: String = "",
    @SerialName("owner_name") val ownerName: String = "",
    val card: ReceivedCard? = null,
    // la fiche et la carte du chat
    val ref: String = "",
    val fields: List<VaultField> = emptyList(),
    @SerialName("versions_list") val versionsList: List<VaultVersion> = emptyList(),
    @SerialName("reused_with") val reusedWith: List<NamedRef> = emptyList(),
    val can: VaultCan = VaultCan(),
    val counts: TabCounts = TabCounts(),
    /** Une clé SSH : sa clé publique et son empreinte ; `null` sinon. */
    val ssh: VaultSsh? = null,
)

@Serializable
data class EntriesPage(
    val view: String = VaultViews.ALL,
    val items: List<VaultEntry> = emptyList(),
    val total: Int = 0,
    val offset: Int = 0,
    val limit: Int = 0,
    val more: Boolean = false,
)

// ── L'onglet Partages ───────────────────────────────────────────────────

@Serializable
data class EntryShare(
    val id: Int = 0,
    val person: String = "",
    val name: String = "",
    val level: String = VaultAccess.USE,
    @SerialName("level_label") val levelLabel: String = "",
    /** Le partage vient de sa catégorie. */
    val category: NamedRef? = null,
    val created: Long = 0,
)

@Serializable
data class GivenCard(
    val ref: String = "",
    val id: Int = 0,
    val entry: Int = 0,
    @SerialName("entry_name") val entryName: String = "",
    val person: String = "",
    val name: String = "",
    val expires: Long = 0,
    val created: Long = 0,
    val code: Boolean = false,
)

/** Une app de la Forge (`app`) ou un service MCP (`mcp`) qui s'en sert : combien de fois sa valeur est partie, la
 *  dernière (0 : jamais). */
@Serializable
data class EntryLink(
    val id: Int = 0,
    val kind: String = "",
    val name: String = "",
    val created: Long = 0,
    val uses: Int = 0,
    val used: Long = 0,
)

@Serializable
data class ReceivedShare(
    val id: Int = 0,
    val level: String = VaultAccess.USE,
    @SerialName("level_label") val levelLabel: String = "",
    val category: NamedRef? = null,
)

@Serializable
data class EntryOwner(val person: String = "", val name: String = "")

/** `…/partages` : la tienne (à qui, ses cartes, ses apps et services), ou ce qui te la donne. */
@Serializable
data class EntryShares(
    val mine: Boolean = true,
    val owner: EntryOwner? = null,
    val level: String = VaultAccess.OWNER,
    @SerialName("level_label") val levelLabel: String = "",
    val received: List<ReceivedShare> = emptyList(),
    val shares: List<EntryShare> = emptyList(),
    val cards: List<GivenCard> = emptyList(),
    val links: List<EntryLink> = emptyList(),
)

// ── L'historique ────────────────────────────────────────────────────────

/** Qui a fait un geste : toi, une personne, elle, un service. */
object WhoKinds {
    const val ME = "moi"
    const val PERSON = "personne"
    const val HER = "elle"
    const val SERVICE = "service"
}

@Serializable
data class HistoryLine(
    val id: Int = 0,
    val at: Long = 0,
    val who: String = "",
    @SerialName("who_kind") val whoKind: String = WhoKinds.ME,
    @SerialName("who_name") val whoName: String = "",
    val via: String = "",
    /** L'app, quand le geste passe par une app de la Forge (`via` = `app:<nom>`). */
    val app: String = "",
    val action: String = "",
    val host: String = "",
    /** `ok`, `refuse`, `attente`, ou vide. */
    val outcome: String = "",
    val detail: String = "",
    val group: String = "",
    /** La personne dont parle un partage ou une carte, par son nom. */
    val about: String = "",
)

@Serializable
data class HistoryPage(
    val items: List<HistoryLine> = emptyList(),
    val total: Int = 0,
    val offset: Int = 0,
    val limit: Int = 0,
    val more: Boolean = false,
)

@Serializable
data class CardsList(val given: List<GivenCard> = emptyList(), val received: List<VaultEntry> = emptyList())

// ── Ce qui porte une valeur : en mémoire seulement, jamais dit par `toString` ──

/** Une valeur ouverte (`…/reveler`) : à ne garder que le temps de la montrer ([hideAfterS]). */
@Serializable
class OpenedValue(val value: String = "", @SerialName("hide_after_s") val hideAfterS: Int = 30) {
    override fun toString(): String = "OpenedValue(•••, ${hideAfterS}s)"
}

/** Le code 2FA du moment, et les secondes qui lui restent. */
@Serializable
class TotpCode(val code: String = "", val remaining: Int = 0, val period: Int = 30) {
    override fun toString(): String = "TotpCode(•••, ${remaining}s/$period)"
}

/** Un mot de passe neuf, tiré par le serveur (`GET …/generer`) ; rien n'en est gardé. */
@Serializable
class Generated(val value: String = "", val strength: String = "") {
    override fun toString(): String = "Generated(•••, $strength)"
}

// ── Les écritures ───────────────────────────────────────────────────────

@Serializable
data class VaultDone(
    val ok: Boolean = true,
    val message: String = "",
    val entry: VaultEntry? = null,
    /** Une carte tendue : sa référence (`c<n>`). */
    val ref: String = "",
)

@Serializable
data class CategoryDone(val ok: Boolean = true, val message: String = "", val category: VaultCategory? = null)

/** Une recette du générateur : des caractères (longueur, majuscules, chiffres, symboles), ou une phrase de passe. */
data class Recipe(
    val kind: String = CHARACTERS,
    val length: Int = 20,
    val upper: Boolean = true,
    val digits: Boolean = true,
    val symbols: Boolean = true,
    val words: Int = 5,
    val separator: String = "-",
) {
    companion object {
        const val CHARACTERS = "caracteres"
        const val PASSPHRASE = "phrase"
    }
}

// ── L'import ────────────────────────────────────────────────────────────

/** Ce que le serveur suggère pour un groupe : une de tes catégories au même nom ([category] > 0), hors catégorie
 *  ([category] 0 sans [create]), ou une neuve ([create]). */
@Serializable
data class ImportSuggestion(val category: Int = 0, val create: String? = null)

@Serializable
data class ImportGroup(
    val name: String = "",
    val count: Int = 0,
    val totp: Int = 0,
    val suggestion: ImportSuggestion = ImportSuggestion(),
)

@Serializable
data class ImportDuplicate(val index: Int = 0, val entry: Int = 0, val name: String = "", val imported: String = "")

@Serializable
data class ImportPreview(
    val source: String = "",
    @SerialName("source_label") val sourceLabel: String = "",
    val total: Int = 0,
    val groups: List<ImportGroup> = emptyList(),
    val duplicates: List<ImportDuplicate> = emptyList(),
    val totp: Int = 0,
    val skipped: Int = 0,
)

@Serializable
data class ImportDone(
    val ok: Boolean = true,
    val message: String = "",
    val created: Int = 0,
    val categories: List<Int> = emptyList(),
    val duplicates: Int = 0,
    val skipped: Int = 0,
)

/** Une personne qui a un compte (à qui partager). */
@Serializable
data class VaultPerson(val person: String = "", val name: String = "")

@Serializable
data class VaultPeople(val items: List<VaultPerson> = emptyList())
