package fr.qwartz.mika.data.moi.apps

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/*
 * Le kit des écrans d'une app de la Forge (ADR 0322), tel que l'app Android le reçoit : un écran est un JSON de blocs
 * d'un vocabulaire fermé, vérifié et normalisé par le serveur (`backend/src/mika/plugins/forge/kit.py`, ses tables
 * `BLOCK_SHAPES`, `CELL_SHAPES`, `SHAPES`, `PAGE`), que l'app dessine en Compose (`ui/apps/`), sans une ligne propre à
 * une app. Le contrat : `backend/docs/protocole-moi/apps.md` et `backend/docs/moteur/plugins/forge/interface.md`.
 *
 * Les blocs et les cellules sont des classes scellées, chacune avec son cas « inconnu » : un serveur plus récent que
 * l'app (un bloc ajouté au kit) donne un encadré « mets l'app à jour », jamais un plantage. Chaque champ a son défaut :
 * un champ absent ne casse rien. Les instants sont en millisecondes depuis 1970.
 */

/** Les jeux fermés du kit (`backend/src/mika/ports/forge_kit.py`) : une app nomme, l'app Android dessine. */
object KitSets {
    /** Les douze couleurs qu'une app (ou un de ses blocs) peut prendre ; le rose de Mika n'en est pas. */
    val COLORS = listOf("indigo", "blue", "cyan", "teal", "green", "lime", "amber", "orange", "red", "fuchsia", "violet", "slate")

    /** Les six tons : « accent » est la couleur de l'app. */
    val TONES = listOf("accent", "info", "ok", "warn", "danger", "muted")

    /** La navigation d'une app sur un téléphone : des onglets (le défaut), une barre du bas, un tiroir à elle. */
    const val NAV_TABS = "tabs"
    const val NAV_BAR = "bar"
    const val NAV_MENU = "menu"

    /** Les icônes ajoutées pour les apps (81). */
    val KIT_ICONS = listOf(
        "apps", "home", "list", "list-check", "layout", "columns", "table", "layers", "cart", "bag", "package", "wallet",
        "card", "euro", "percent", "receipt", "chart-bar", "chart-line", "chart-pie", "trend-up", "trend-down", "arrow-up",
        "arrow-down", "arrow-right", "activity", "heart-pulse", "dumbbell", "footprints", "scale", "pill", "bed", "timer",
        "hourglass", "target", "trophy", "flame", "leaf", "droplet", "cloud", "cloud-rain", "thermometer", "mountain",
        "compass", "plane", "car", "bike", "building", "gift", "coffee", "utensils", "music", "film", "play", "tv",
        "gamepad", "camera", "headphones", "newspaper", "rss", "megaphone", "bulb", "wrench", "puzzle", "palette", "type",
        "sliders", "cursor", "form", "bookmark", "flag", "hash", "check-circle", "plus-circle", "x-circle", "circle", "paw",
        "tree", "grad-cap", "briefcase", "basket", "recycle",
    )

    /** Celles du cadre, qu'une app peut aussi nommer (54). */
    val FRAME_ICONS = listOf(
        "star", "heart", "bell", "calendar", "clock", "pin", "map", "user", "users", "tag", "folder", "file", "image",
        "link", "external", "search", "filter", "refresh", "download", "upload", "pen", "trash", "copy", "check", "x",
        "plus", "minus", "lock", "shield", "key", "globe", "server", "plug", "sparkle", "bolt", "book", "code", "terminal",
        "mail", "chat", "phone", "eye", "info", "alert", "smile", "sun", "moon", "archive", "inbox", "send", "video",
        "repeat", "settings", "tools",
    )

    /** Tout ce qu'une app peut nommer (135). */
    val ICONS: Set<String> = (KIT_ICONS + FRAME_ICONS).toSet()
}

/** La teinte d'un élément : un ton ou une des douze couleurs (le ton l'emporte, comme sur le web) ; rien : la couleur
 *  de l'app. */
data class Tint(val color: String = "", val tone: String = "") {
    val none: Boolean get() = color.isEmpty() && tone.isEmpty()

    companion object {
        val NONE = Tint()
    }
}

/** Un texte ou un nombre (la valeur d'un chiffre, d'une tête de ligne, un compte) : tel que l'app l'a écrit ([raw]),
 *  et le nombre s'il en est un. */
data class Scalar(val raw: String, val number: Double? = null)

/** Un lien : un autre écran de l'app (avec ses paramètres), une adresse du dehors (ouverte à part), ou le chat (son champ
 *  prérempli, rien n'est envoyé). */
sealed interface Href {
    data class Screen(val screen: String, val params: Map<String, String> = emptyMap()) : Href
    data class Url(val url: String) : Href
    data class Chat(val text: String) : Href
}

/** Un bouton : un lien, ou une action de cet écran ([form] : ouvrir son formulaire au lieu de l'exécuter). */
data class KitButton(
    val label: String = "",
    val icon: String = "",
    val hint: String = "",
    /** `primary` (l'indigo de l'app Android), `soft`, `plain`, `danger` ; vide : selon l'action. */
    val style: String = "",
    val size: String = "",
    val href: Href? = null,
    val action: String = "",
    val args: JsonObject = JsonObject(emptyMap()),
    val form: Boolean = false,
    val tint: Tint = Tint.NONE,
)

data class KitBadge(val text: String, val icon: String = "", val tint: Tint = Tint.NONE)

data class KitMeter(val ratio: Double, val text: String = "", val tint: Tint = Tint.NONE)

/** La tête d'une ligne : une seule de icon, emoji, avatar (un nom), image, number (un rang), value (+ label : un score). */
data class Lead(
    val icon: String = "",
    val emoji: String = "",
    val avatar: String = "",
    val image: String = "",
    val number: Int? = null,
    val value: Scalar? = null,
    val label: String = "",
    val tint: Tint = Tint.NONE,
)

/** Une case à cocher : son action (vide pour qui ne peut que lire : elle ne fait que montrer), ses arguments, son état. */
data class Check(val action: String = "", val args: JsonObject = JsonObject(emptyMap()), val on: Boolean = false)

data class RowItem(
    val title: String,
    val subtitle: String = "",
    val text: String = "",
    val lead: Lead? = null,
    val badges: List<KitBadge> = emptyList(),
    val meter: KitMeter? = null,
    val meta: String = "",
    val href: Href? = null,
    val actions: List<KitButton> = emptyList(),
    val check: Check? = null,
    val tint: Tint = Tint.NONE,
)

data class Delta(val text: String, val dir: String = "", val tone: String = "")

data class Stat(
    val label: String,
    val value: Scalar,
    val unit: String = "",
    val icon: String = "",
    val delta: Delta? = null,
    val sub: String = "",
    val progress: Double? = null,
    val spark: List<Double> = emptyList(),
    val href: Href? = null,
    val tint: Tint = Tint.NONE,
)

data class Fact(val label: String, val value: Cell, val icon: String = "", val hint: String = "")

data class Entry(
    val at: Long,
    val title: String,
    val text: String = "",
    val meta: String = "",
    val icon: String = "",
    val href: Href? = null,
    val tint: Tint = Tint.NONE,
)

data class Tag(
    val text: String,
    val icon: String = "",
    val count: Scalar? = null,
    val on: Boolean = false,
    val href: Href? = null,
    val action: String = "",
    val args: JsonObject = JsonObject(emptyMap()),
    val tint: Tint = Tint.NONE,
)

data class Series(val label: String, val values: List<Double>, val color: String = "", val dash: Boolean = false)

data class Shot(val src: String, val title: String = "", val subtitle: String = "", val badge: KitBadge? = null, val href: Href? = null)

data class KitTab(val key: String, val label: String, val items: List<Block>, val icon: String = "", val count: Scalar? = null)

data class HeroStat(val value: Scalar, val label: String)

data class HeroProgress(val value: Double, val max: Double? = null, val text: String = "", val label: String = "")

data class CalendarDay(val level: Int = 0, val label: String = "", val hint: String = "", val href: Href? = null, val tint: Tint = Tint.NONE)

data class TableColumn(val key: String, val label: String, val align: String = "")

data class TableRow(val cells: List<Cell>, val tint: Tint = Tint.NONE)

data class Pagination(val page: Long, val total: Long, val perPage: Int, val param: String = "")

/** Où revient un écran de détail quand ce n'est pas son parent. */
data class Back(val screen: String, val params: Map<String, String> = emptyMap(), val label: String = "")

/** Une cellule d'une table, ou la valeur d'un fait : un texte, un nombre, vrai/faux, rien, ou une sorte nommée. */
sealed interface Cell {
    data object Empty : Cell
    data class Bool(val on: Boolean) : Cell
    data class Number(val value: Scalar) : Cell
    data class Plain(val text: String) : Cell
    data class Text(val text: String, val emphasis: Boolean = false, val secondary: String = "", val tint: Tint = Tint.NONE) : Cell
    data class Num(val text: String, val tint: Tint = Tint.NONE) : Cell
    data class Mono(val text: String) : Cell
    data class Muted(val text: String) : Cell
    data class Badge(val badge: KitBadge) : Cell
    data class Meter(val meter: KitMeter) : Cell
    data class When(val at: Long, val relative: Boolean = true) : Cell
    data class Link(val text: String, val href: Href?) : Cell
    data class Icon(val icon: String, val text: String = "", val tint: Tint = Tint.NONE) : Cell
    data class Avatar(val text: String) : Cell

    /** Une sorte que cette version de l'app ne connaît pas (un serveur plus récent). */
    data class Unknown(val kind: String) : Cell
}

/** Un bloc d'un écran. [span] : la part qu'il prend d'une grille (0 : une colonne). */
sealed interface Block {
    val span: Int

    data class Hero(
        val title: String,
        val text: String = "",
        val kicker: String = "",
        val icon: String = "",
        /** `band` (le défaut), `cover` (sur une image), `plain`. */
        val style: String = "band",
        val image: String = "",
        val stats: List<HeroStat> = emptyList(),
        val actions: List<KitButton> = emptyList(),
        val progress: HeroProgress? = null,
        val tint: Tint = Tint.NONE,
        override val span: Int = 0,
    ) : Block

    data class Section(
        val title: String,
        val items: List<Block>,
        val description: String = "",
        val icon: String = "",
        val count: Scalar? = null,
        val actions: List<KitButton> = emptyList(),
        val collapsible: Boolean = false,
        val open: Boolean = true,
        val tint: Tint = Tint.NONE,
        override val span: Int = 0,
    ) : Block

    data class Grid(val items: List<Block>, val columns: Int = 0, val min: String = "md", override val span: Int = 0) : Block

    data class Split(
        val main: List<Block>,
        val side: List<Block>,
        val sideWidth: String = "md",
        val sideFirst: Boolean = false,
        override val span: Int = 0,
    ) : Block

    data class Tabs(val items: List<KitTab>, val style: String = "line", val active: String = "", override val span: Int = 0) : Block

    data class Card(
        val items: List<Block> = emptyList(),
        val title: String = "",
        val subtitle: String = "",
        val icon: String = "",
        val image: String = "",
        val badge: KitBadge? = null,
        /** `outline` (le défaut), `tint`, `fill`. */
        val style: String = "outline",
        val href: Href? = null,
        val actions: List<KitButton> = emptyList(),
        val tint: Tint = Tint.NONE,
        override val span: Int = 0,
    ) : Block

    data class Divider(val label: String = "", override val span: Int = 0) : Block

    /** Un texte en Markdown réduit ; [style] : `title`, `lead`, `body` (le défaut), `caption`, `quote`. */
    data class Text(val text: String, val style: String = "body", val icon: String = "", override val span: Int = 0) : Block

    data class Note(
        val text: String,
        val tone: String = "",
        val title: String = "",
        val icon: String = "",
        val actions: List<KitButton> = emptyList(),
        override val span: Int = 0,
    ) : Block

    data class Stats(val items: List<Stat>, val columns: Int = 0, val style: String = "tiles", override val span: Int = 0) : Block

    data class Facts(val items: List<Fact>, val columns: Int = 1, val title: String = "", override val span: Int = 0) : Block

    /** Une liste ; [style] : `rows` (le défaut), `cards`, `compact`, `feed`. */
    data class ListBlock(
        val items: List<RowItem>,
        val style: String = "rows",
        val min: String = "md",
        val title: String = "",
        val empty: String = "",
        val pagination: Pagination? = null,
        override val span: Int = 0,
    ) : Block

    data class Table(
        val columns: List<TableColumn>,
        val rows: List<TableRow>,
        val title: String = "",
        val empty: String = "",
        val dense: Boolean = false,
        val pagination: Pagination? = null,
        override val span: Int = 0,
    ) : Block

    data class Timeline(val items: List<Entry>, val title: String = "", val empty: String = "", override val span: Int = 0) : Block

    data class Tags(val items: List<Tag>, val title: String = "", override val span: Int = 0) : Block

    data class Empty(val title: String, val text: String = "", val icon: String = "", val action: KitButton? = null, override val span: Int = 0) : Block

    /** Une courbe ; [kind] : `line` (le défaut), `area`, `bars`, `stack`, `donut`, `spark`. */
    data class Chart(
        val series: List<Series>,
        val kind: String = "line",
        val x: List<String> = emptyList(),
        val unit: String = "",
        val title: String = "",
        val height: String = "",
        val y: List<Double> = emptyList(),
        val zero: Boolean? = null,
        val mark: Int? = null,
        val center: String = "",
        val centerLabel: String = "",
        val legend: Boolean = false,
        override val span: Int = 0,
    ) : Block

    /** Une avancée ; [style] : `bar` (le défaut), `ring`, `steps`. */
    data class Progress(
        val value: Double,
        val max: Double? = null,
        val label: String = "",
        val text: String = "",
        val hint: String = "",
        val style: String = "bar",
        val tint: Tint = Tint.NONE,
        override val span: Int = 0,
    ) : Block

    data class Calendar(
        val month: String,
        val days: Map<String, CalendarDay> = emptyMap(),
        val today: String = "",
        val legend: List<String> = emptyList(),
        val title: String = "",
        val tint: Tint = Tint.NONE,
        override val span: Int = 0,
    ) : Block

    data class Image(
        val src: String,
        val alt: String = "",
        val caption: String = "",
        val ratio: String = "wide",
        val fit: String = "cover",
        val href: Href? = null,
        override val span: Int = 0,
    ) : Block

    data class Gallery(val items: List<Shot>, val columns: Int = 0, val min: String = "md", val ratio: String = "wide", override val span: Int = 0) : Block

    data class Buttons(val items: List<KitButton>, val align: String = "start", override val span: Int = 0) : Block

    /** Le formulaire d'une action de cet écran, posé dans l'écran. */
    data class Form(
        val action: String,
        val initial: JsonObject = JsonObject(emptyMap()),
        val args: JsonObject = JsonObject(emptyMap()),
        val title: String = "",
        val layout: String = "stack",
        val submit: String = "",
        override val span: Int = 0,
    ) : Block

    /** Un bloc que cette version de l'app ne connaît pas (un serveur plus récent) : un encadré, jamais un plantage. */
    data class Unknown(val type: String, override val span: Int = 0) : Block
}

/** Un écran rendu : sa barre (titre d'un écran de détail, sous-titre, retour), ses gestes, ses blocs. */
data class KitPage(
    val title: String = "",
    val subtitle: String = "",
    val back: Back? = null,
    val actions: List<KitButton> = emptyList(),
    val blocks: List<Block> = emptyList(),
)

// ── Ce que les routes rendent autour d'un écran ────────────────────────────

/** Un paramètre que l'écran déclare (un filtre) : `search`, `select`, `int`, `bool` ; [value] : sa valeur vérifiée, en
 *  texte (vrai : « 1 », faux ou rien : vide). */
data class ScreenParam(
    val key: String,
    val label: String,
    val kind: String = "search",
    val choices: List<Pair<String, String>> = emptyList(),
    val default: String = "",
    val value: String = "",
)

/** Un champ d'une action, tel que l'app le montre : `text`, `textarea`, `int`, `number`, `bool`, `select`, `email`,
 *  `url`, `lines`, `date`. */
data class ScreenField(
    val key: String,
    val type: String = "text",
    val label: String = "",
    val description: String = "",
    val required: Boolean = false,
    val default: JsonElement? = null,
    val min: Double? = null,
    val max: Double? = null,
    val maxLength: Int = 0,
    val choices: List<Pair<String, String>> = emptyList(),
    val unit: String = "",
    val group: String = "",
    val placeholder: String = "",
    val wide: Boolean = false,
)

/** Une action de l'écran : son nom, ses champs, sa confirmation (le texte à accepter), si elle est dangereuse. */
data class ScreenAction(
    val key: String,
    val label: String,
    val description: String = "",
    val confirm: String = "",
    val danger: Boolean = false,
    val icon: String = "",
    val submit: String = "",
    val fields: List<ScreenField> = emptyList(),
)

/** `GET /api/moi/apps/<app>/<écran>` : l'écran rendu pour toi, ses paramètres, ses actions (vides pour qui ne peut que
 *  lire). */
data class AppScreen(
    val app: String,
    val screen: String,
    val page: KitPage,
    val params: List<ScreenParam> = emptyList(),
    val actions: Map<String, ScreenAction> = emptyMap(),
    val notes: List<String> = emptyList(),
    val canAct: Boolean = false,
)

/** Ce qu'un geste a donné : son message et son ton, `go` (l'écran où l'app t'envoie), sinon l'écran relu. */
data class GestureDone(
    val ok: Boolean = true,
    val message: String = "",
    val tone: String = "",
    val deduped: Boolean = false,
    val go: Href.Screen? = null,
    val screen: AppScreen? = null,
)
