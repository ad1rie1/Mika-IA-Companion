package fr.qwartz.mika.data.moi.apps

import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.fold
import fr.qwartz.mika.data.net.Topics
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import java.net.URLDecoder

/*
 * Les règles des écrans Apps (ADR 0322), pures et testées sur la JVM : ce que le téléphone fait quand la place manque
 * (`output/apps-forge/CONCEPTION.md` § 4 bis, la maquette validée `maquette/ecrans/apps.js` et le kit
 * `frontend/Web/maquette/ecrans/apps-kit.js`). C'est l'app Android qui s'arrange, jamais l'app de la Forge : elle rend
 * le même JSON à tous. Les écrans ne font que dessiner ce que ces règles décident.
 */

/** Le direct (ADR 0308, `protocole-moi.md` § 2 bis) : le sujet `apps`. */
object AppsLive {
    val TOPICS = setOf(Topics.APPS)

    /** La liste des apps se relit : le sujet sans clé (une version, une app allumée ou éteinte, ses accès). */
    fun listShows(s: LiveSignal): Boolean = s.names(Topics.APPS, null)

    /** L'écran ouvert de l'app [app] se relit : elle est nommée (elle a écrit dans sa base), ou tout le domaine. */
    fun screenShows(app: String, s: LiveSignal): Boolean = s.names(Topics.APPS, app)
}

/** La navigation d'une app sur un téléphone, pour l'écran ouvert. */
data class AppNav(
    val mode: Mode,
    /** Ses écrans de navigation (sans parent), dans l'ordre du manifeste. */
    val visible: List<AppScreenRef>,
    /** La barre du bas : cinq destinations au plus, sinon quatre et « Plus » ([more]). */
    val destinations: List<AppScreenRef>,
    val more: Boolean,
    /** L'écran de navigation allumé (celui de l'écran ouvert, ou d'où vient un écran de détail). */
    val root: AppScreenRef?,
    /** Un écran de détail : une page, la flèche remonte à [back]. */
    val detail: Boolean,
    val back: Href.Screen?,
    /** Le titre de la barre du haut (le nom de l'app ; le titre de la page pour un écran de détail). */
    val title: String,
    /** Sa seconde ligne : le sous-titre de l'écran (d'où l'on vient, pour un détail). */
    val subtitle: String,
) {
    enum class Mode { NONE, TABS, BAR, MENU }

    /** La barre du bas cache l'écran ouvert sous « Plus » : il est allumé là. */
    val moreOn: Boolean get() = more && root != null && root !in destinations
}

/** Une entrée d'un menu de gestes (⋮ de la barre, ⋯ d'une ligne) : son nom, son icône, ce qu'elle fait. */
data class GestureEntry(
    val label: String,
    val icon: String,
    val href: Href? = null,
    val action: String = "",
    val args: JsonObject = JsonObject(emptyMap()),
    val form: Boolean = false,
    val danger: Boolean = false,
)

/** Les gestes d'un écran : le principal en bouton flottant, tous les autres sous ⋮, en tête du menu. */
data class ScreenGestures(val fab: KitButton?, val menu: List<GestureEntry>)

/** Où mène un lien, vu de l'écran ouvert. */
sealed interface Go {
    /** Le même écran, d'autres paramètres (un filtre, une page) : il se relit sur place. */
    data class Same(val params: Map<String, String>) : Go
    /** Un écran de la navigation de l'app : il remplace ceux de l'app au sommet (la flèche sortira de l'app). */
    data class Nav(val screen: String, val params: Map<String, String>) : Go
    /** Un écran de détail : il s'empile (la flèche y ramène). */
    data class Detail(val screen: String, val params: Map<String, String>) : Go
    /** Le dehors, ouvert à part (http ou https seulement). */
    data class Outside(val url: String) : Go
    /** Le chat avec Mika, ce texte dans son champ, rien d'envoyé. */
    data class Chat(val text: String) : Go
    data object Nowhere : Go
}

/** La barre des filtres d'un téléphone : la recherche sur sa ligne, le reste en puces sur une rangée qui défile. */
data class FilterBar(val searches: List<ScreenParam>, val chips: List<ScreenParam>, val active: Int)

/** Une table devenue une fiche par ligne : la première cellule en titre, les pastilles à côté, le reste en paires. */
data class Fiche(val title: Cell, val badges: List<KitBadge>, val pairs: List<Pair<String, Cell>>, val tint: Tint)

/** Ce qu'une app montre dans la liste, sous sa description. */
sealed interface AppFoot {
    data class Broken(val repairing: Boolean) : AppFoot
    data object Off : AppFoot
    data object Held : AppFoot
    data class Shared(val owner: String, val act: Boolean) : AppFoot
    data class Project(val title: String) : AppFoot
    data object Nothing : AppFoot
}

object AppsRules {
    /** Plus de colonnes que cela ne tiennent pas sur un téléphone : une fiche par ligne. */
    const val TABLE_MAX_COLUMNS = 4

    /** Les destinations d'une barre du bas. */
    const val BAR_MAX = 5

    /** Les parties d'une adresse d'image : `/api/moi/apps/…`, rien d'autre. */
    private const val IMAGE_PREFIX = "/api/moi/apps/"
    private const val API_PREFIX = "/api/moi"

    // ── La navigation ───────────────────────────────────────────────────

    fun visible(item: AppItem): List<AppScreenRef> = item.screens.filter { !it.detail }

    /** La navigation de l'écran [screen] de [item], selon ce que sa page dit ([page] : `null` tant qu'elle se lit). */
    fun nav(item: AppItem, screen: String, page: KitPage?): AppNav {
        val visible = visible(item)
        val open = item.screen(screen) ?: visible.firstOrNull()
        val pageBack = page?.back
        val backTo = when {
            pageBack != null -> Href.Screen(pageBack.screen, pageBack.params)
            open != null && open.detail -> Href.Screen(open.parent)
            else -> null
        }
        val backScreen = backTo?.let { item.screen(it.screen) }
        val detail = backScreen != null
        var root = backScreen ?: open
        var guard = 0
        while (root != null && root.detail && guard++ < item.screens.size) root = item.screen(root.parent) ?: visible.firstOrNull()
        val many = !detail && visible.size > 1
        val mode = when {
            !many -> AppNav.Mode.NONE
            item.nav == KitSets.NAV_MENU -> AppNav.Mode.MENU
            item.nav == KitSets.NAV_BAR -> AppNav.Mode.BAR
            else -> AppNav.Mode.TABS
        }
        val destinations = if (visible.size > BAR_MAX) visible.take(BAR_MAX - 1) else visible
        val more = visible.size > BAR_MAX
        val saysScreen = mode == AppNav.Mode.BAR && root != null && root !in destinations
        val subtitle = if (detail) {
            pageBack?.label?.takeIf { it.isNotEmpty() } ?: backScreen?.label.orEmpty()
        } else {
            listOfNotNull(root?.label?.takeIf { saysScreen }, page?.subtitle?.takeIf { it.isNotEmpty() }).joinToString(" · ")
        }
        val title = if (detail && !page?.title.isNullOrEmpty()) page?.title.orEmpty() else item.title
        return AppNav(mode, visible, destinations, more, root, detail, if (detail) backTo else null, title, subtitle)
    }

    /** Les écrans du tiroir d'une app : ceux sans groupe d'abord, puis chaque groupe dans l'ordre où il paraît. */
    fun groups(visible: List<AppScreenRef>): List<Pair<String, List<AppScreenRef>>> {
        val names = visible.map { it.group }.distinct().sortedBy { if (it.isEmpty()) 0 else 1 }
        return names.map { g -> g to visible.filter { it.group == g } }
    }

    /** Où mène [href], vu de l'écran [current] (ses paramètres : [params]) ; [keep] garde ceux-ci (une page de plus). */
    fun go(href: Href?, item: AppItem?, current: String, params: Map<String, String>, keep: Boolean = false): Go = when (href) {
        null -> Go.Nowhere
        is Href.Url -> if (isWeb(href.url)) Go.Outside(href.url) else Go.Nowhere
        is Href.Chat -> Go.Chat(href.text)
        is Href.Screen -> {
            val target = href.screen.ifEmpty { current }
            val next = if (keep) params + href.params else href.params
            when {
                target == current -> Go.Same(next)
                item?.screen(target)?.detail == true -> Go.Detail(target, next)
                else -> Go.Nav(target, next)
            }
        }
    }

    /** Une adresse du dehors qu'on peut ouvrir : http ou https, rien d'autre. */
    fun isWeb(url: String): Boolean {
        val u = url.trim().lowercase()
        return (u.startsWith("https://") || u.startsWith("http://")) && u.length > u.indexOf("//") + 2
    }

    // ── Les gestes ──────────────────────────────────────────────────────

    /** Un bouton offert : un lien toujours ; une action, seulement à qui peut agir (le serveur les retire déjà). */
    fun offered(b: KitButton, canAct: Boolean): Boolean = b.action.isEmpty() || canAct

    /** Le style d'un bouton : le sien, sinon `danger` pour une action dangereuse, sinon `soft`. */
    fun style(b: KitButton, actions: Map<String, ScreenAction>): String =
        b.style.ifEmpty { if (actions[b.action]?.danger == true) "danger" else "soft" }

    /** Des boutons en entrées de menu : chacune garde son nom (celui du bouton, sinon celui de l'action). */
    fun entries(buttons: List<KitButton>, canAct: Boolean, actions: Map<String, ScreenAction>): List<GestureEntry> =
        buttons.filter { offered(it, canAct) }.map { b ->
            val def = actions[b.action]
            GestureEntry(
                label = b.label.ifEmpty { b.hint.ifEmpty { def?.label.orEmpty() } },
                icon = b.icon.ifEmpty { def?.icon.orEmpty() },
                href = b.href,
                action = b.action,
                args = b.args,
                form = b.form,
                danger = b.style == "danger" || def?.danger == true,
            )
        }

    /** Les gestes de l'écran : le premier `primary` qui est une action en bouton flottant, les autres sous ⋮. */
    fun gestures(page: KitPage?, canAct: Boolean, actions: Map<String, ScreenAction>): ScreenGestures {
        val offered = page?.actions.orEmpty().filter { offered(it, canAct) }
        val fab = offered.firstOrNull { it.style == "primary" && it.action.isNotEmpty() }
        return ScreenGestures(fab, entries(offered.filter { it !== fab }, canAct, actions))
    }

    /** Les gestes d'une ligne sous un menu ⋯ dès qu'il y en a deux. */
    fun rowInMenu(buttons: List<KitButton>, canAct: Boolean): Boolean = buttons.count { offered(it, canAct) } >= 2

    /**
     * Un geste part-il tout de suite ? Non s'il demande son formulaire ([form]), s'il manque un champ requis à ses
     * arguments, ou s'il demande une confirmation : son formulaire s'ouvre alors en feuille.
     */
    fun opensForm(def: ScreenAction, args: JsonObject, form: Boolean): Boolean =
        form || def.confirm.isNotEmpty() || def.fields.any { f -> f.required && blank(args[f.key]) }

    private fun blank(e: JsonElement?): Boolean = when (e) {
        null, is JsonNull -> true
        is JsonPrimitive -> e.isString && e.content.isBlank()
        is JsonArray -> e.isEmpty()
        else -> false
    }

    /** Ce qu'une case cochée envoie : ses arguments, et son nouvel état si l'action déclare un champ `on`. */
    fun checkValues(check: Check, on: Boolean, def: ScreenAction?): Map<String, JsonElement> {
        val out = LinkedHashMap<String, JsonElement>(check.args)
        if (def?.fields?.any { it.key == "on" } == true) out["on"] = JsonPrimitive(on)
        return out
    }

    // ── Les filtres ─────────────────────────────────────────────────────

    /** La barre des filtres : la recherche (tout ce qui n'est ni un choix, ni vrai/faux, ni un nombre) sur sa ligne, le
     *  reste en puces ; combien sont posés (autre chose que leur défaut). */
    fun filters(params: List<ScreenParam>, values: Map<String, String>): FilterBar {
        val searches = params.filter { it.kind != "select" && it.kind != "bool" && it.kind != "int" }
        val chips = params.filter { it !in searches }
        val active = params.count { p -> current(p, values).let { it.isNotEmpty() && it != p.default } }
        return FilterBar(searches, chips, active)
    }

    /** La valeur d'un filtre : celle que l'écran porte (ses paramètres), sinon celle que le serveur a vérifiée. */
    fun current(p: ScreenParam, values: Map<String, String>): String = values[p.key] ?: p.value

    /** Le libellé d'une puce de choix : le choix posé, sinon le nom du filtre. */
    fun chipLabel(p: ScreenParam, value: String): String =
        p.choices.firstOrNull { it.first == value }?.second?.takeIf { value.isNotEmpty() } ?: p.label

    /** Les paramètres après un filtre changé : vide, il s'enlève ; la pagination repart du début. */
    fun withParam(params: Map<String, String>, key: String, value: String): Map<String, String> {
        val out = LinkedHashMap(params.filterKeys { !isPage(it) })
        if (value.isEmpty()) out.remove(key) else out[key] = value
        return out
    }

    /** « Effacer » : aucun filtre, la première page. */
    fun cleared(): Map<String, String> = emptyMap()

    private fun isPage(key: String): Boolean = key == "page" || key.startsWith("page_")

    // ── Les formulaires ─────────────────────────────────────────────────

    /** Ce qu'un champ montre d'abord : la valeur préparée par l'écran ([given] : `initial`, puis les arguments du
     *  bouton), sinon son défaut. Un vrai/faux : « 1 » ou vide ; une liste : une ligne par élément. */
    fun initialText(f: ScreenField, vararg given: JsonObject): String {
        val e = given.firstNotNullOfOrNull { it[f.key]?.takeIf { v -> v !is JsonNull } } ?: f.default
        return asText(e)
    }

    private fun asText(e: JsonElement?): String = when (e) {
        null, is JsonNull -> ""
        is JsonArray -> e.joinToString("\n") { asText(it) }
        is JsonPrimitive -> if (!e.isString && e.booleanOrNull != null) (if (e.booleanOrNull == true) "1" else "") else KitDecoder.scalar(e)?.raw ?: e.content
        is JsonObject -> ""
    }

    /**
     * Les champs qu'un formulaire demande : ceux que le geste ne fixe pas. Les arguments d'un bouton, d'une case ou
     * d'un bloc `form` sont fixés — jamais montrés, jamais réécrits ; `initial` (un bloc `form`) préremplit ce qui se
     * montre (ADR 0322, `forge_help interface`).
     */
    fun asked(fields: List<ScreenField>, args: JsonObject): List<ScreenField> =
        fields.filter { f -> args[f.key].let { it == null || it is JsonNull } }

    /** Les champs requis laissés vides (un vrai/faux ne manque jamais). */
    fun missing(fields: List<ScreenField>, texts: Map<String, String>): Set<String> =
        fields.filter { it.required && it.type != "bool" && texts[it.key].orEmpty().isBlank() }.map { it.key }.toSet()

    /**
     * Ce qu'un formulaire envoie : les arguments posés par l'écran ([args]), puis chaque champ selon son type — un
     * vrai/faux, un nombre (la virgule française lue comme un point), une liste (une ligne par élément), un texte. Un
     * nombre illisible part tel quel : le serveur dit pourquoi, sous le champ.
     */
    fun formValues(fields: List<ScreenField>, texts: Map<String, String>, args: JsonObject = JsonObject(emptyMap())): Map<String, JsonElement> {
        val out = LinkedHashMap<String, JsonElement>(args)
        for (f in fields) {
            val t = texts[f.key].orEmpty()
            out[f.key] = when (f.type) {
                "bool" -> JsonPrimitive(t == "1")
                "int" -> t.trim().toLongOrNull()?.let { JsonPrimitive(it) } ?: JsonPrimitive(t.trim())
                "number" -> t.trim().replace(',', '.').toDoubleOrNull()?.takeIf { it.isFinite() }?.let { d ->
                    if (d == Math.floor(d) && Math.abs(d) < 1e15) JsonPrimitive(d.toLong()) else JsonPrimitive(d)
                } ?: JsonPrimitive(t.trim())
                "lines" -> JsonArray(t.lines().map { it.trim() }.filter { it.isNotEmpty() }.map { JsonPrimitive(it) })
                else -> JsonPrimitive(t)
            }
        }
        return out
    }

    /** Les champs d'un formulaire avec l'intertitre de leur groupe, posé au premier champ de chaque groupe. */
    fun grouped(fields: List<ScreenField>): List<Pair<String, ScreenField>> {
        var group = ""
        return fields.map { f ->
            val head = if (f.group.isNotEmpty() && f.group != group) f.group else ""
            if (f.group.isNotEmpty()) group = f.group
            head to f
        }
    }

    /** Un choix se montre en segments (quatre au plus), sinon en liste déroulante. */
    fun segmented(f: ScreenField): Boolean = f.type == "select" && f.choices.size <= 4

    /** Un jour `AAAA-MM-JJ` tel qu'on le lit : `JJ/MM/AAAA` (vide : rien). */
    fun dayShown(day: String): String {
        val m = Regex("""^(\d{4})-(\d{2})-(\d{2})$""").find(day.trim()) ?: return day
        val (y, mo, d) = m.destructured
        return "$d/$mo/$y"
    }

    // ── La place qui manque ─────────────────────────────────────────────

    /** Une table de plus de quatre colonnes devient une fiche par ligne. */
    fun asFiches(columns: List<TableColumn>): Boolean = columns.size > TABLE_MAX_COLUMNS

    fun fiche(columns: List<TableColumn>, row: TableRow): Fiche {
        val rest = columns.drop(1).mapIndexed { i, c -> c.label to (row.cells.getOrNull(i + 1) ?: Cell.Empty) }
        val badges = rest.mapNotNull { (it.second as? Cell.Badge)?.badge }
        return Fiche(row.cells.firstOrNull() ?: Cell.Empty, badges, rest.filter { it.second !is Cell.Badge }, row.tint)
    }

    /** La largeur minimale d'une colonne (`sm`, `md`, `lg`), en dp. */
    private fun minWidth(min: String): Int = when (min) {
        "sm" -> 190
        "lg" -> 380
        else -> 270
    }

    private fun autoFill(width: Int, min: String): Int = (width / minWidth(min)).coerceAtLeast(1)

    /** Les colonnes d'une grille dans [width] dp : une seule sous 700 (deux pour `min: sm`), deux pour 3 ou 4 sous 1 100. */
    fun gridColumns(columns: Int, min: String, width: Int): Int = when {
        width <= 700 -> if (columns == 0 && min == "sm") 2 else 1
        columns > 0 -> if (width <= 1100 && columns >= 3) 2 else columns.coerceIn(1, 4)
        else -> autoFill(width, min)
    }

    /** Une galerie : deux colonnes sur un téléphone. */
    fun galleryColumns(columns: Int, min: String, width: Int): Int = when {
        width <= 700 -> 2
        columns > 0 -> if (width <= 1100 && columns >= 5) 4 else columns.coerceIn(1, 6)
        else -> autoFill(width, min)
    }

    /** Des tuiles de chiffres : deux par rangée sur un téléphone (une seule si l'app en veut une). */
    fun statColumns(columns: Int, count: Int, width: Int): Int = when {
        width <= 700 -> if (columns == 1) 1 else 2
        columns > 0 -> if (width <= 1100 && columns >= 4) 3 else columns.coerceIn(1, 6)
        else -> (width / 188).coerceIn(1, count.coerceAtLeast(1))
    }

    /** Une liste en cartes : une colonne sur un téléphone. */
    fun cardColumns(min: String, width: Int): Int = if (width <= 700) 1 else autoFill(width, min)

    /** Des faits en colonnes : une seule sur un téléphone. */
    fun factColumns(columns: Int, width: Int): Int = if (width <= 700) 1 else columns.coerceIn(1, 3)

    /** Une colonne de côté passe dessous sous 1 100 dp. */
    fun splitStacked(width: Int): Boolean = width <= 1100

    /** La largeur de la colonne de côté (`sm`, `md`, `lg`), en dp. */
    fun sideWidth(w: String): Int = when (w) {
        "sm" -> 260
        "lg" -> 440
        else -> 340
    }

    // ── La pagination ───────────────────────────────────────────────────

    /** Combien de pages (`null` : tout tient sur une, rien à montrer). */
    fun pages(p: Pagination?): Long? {
        if (p == null || p.total <= p.perPage) return null
        return (p.total + p.perPage - 1) / p.perPage
    }

    /** « 1–12 sur 86 ». */
    fun pageSpan(p: Pagination): String =
        either("${(p.page - 1) * p.perPage + 1}–${minOf(p.total, p.page * p.perPage)} sur ${KitText.number(p.total.toDouble())}", "${(p.page - 1) * p.perPage + 1}–${minOf(p.total, p.page * p.perPage)} of ${KitText.number(p.total.toDouble())}")

    /** Le paramètre de la pagination (`page` ou `page_<nom>`). */
    fun pageParam(p: Pagination): String = p.param.ifEmpty { "page" }

    // ── Les images ──────────────────────────────────────────────────────

    /**
     * Une adresse d'image d'un écran, découpée pour l'API (`/apps/<app>/image`, ses paramètres) : seulement une adresse
     * de ce serveur sous `/api/moi/apps/` ; tout le reste (un tiers, un autre chemin, `..`) : `null`, rien ne se charge.
     */
    fun imagePath(src: String): Pair<String, Map<String, String>>? {
        if (!src.startsWith(IMAGE_PREFIX)) return null
        val q = src.indexOf('?')
        val path = if (q < 0) src else src.substring(0, q)
        // le chemin seul : l'adresse de l'image, dans la requête, peut porter « .. » (« x..png », « a/../b.png »)
        if (path.length <= IMAGE_PREFIX.length || path.contains("..") || path.contains("//") || path.contains('\\')) return null
        val query = LinkedHashMap<String, String>()
        if (q >= 0) {
            for (part in src.substring(q + 1).split('&')) {
                if (part.isEmpty()) continue
                val eq = part.indexOf('=')
                val k = if (eq < 0) part else part.substring(0, eq)
                val v = if (eq < 0) "" else part.substring(eq + 1)
                try {
                    query[URLDecoder.decode(k, "UTF-8")] = URLDecoder.decode(v, "UTF-8")
                } catch (_: IllegalArgumentException) {
                    return null
                }
            }
        }
        return path.removePrefix(API_PREFIX) to query
    }

    // ── La liste ────────────────────────────────────────────────────────

    /** Ce que la ligne d'une app dit sous sa description. */
    fun foot(item: AppItem): AppFoot = when {
        item.state == AppStates.BROKEN -> AppFoot.Broken(repairing = item.project != null)
        item.state == AppStates.DISABLED -> AppFoot.Off
        item.state == AppStates.HELD -> AppFoot.Held
        !item.mine -> AppFoot.Shared(item.owner, item.can.act)
        item.project != null && item.project.title.isNotEmpty() -> AppFoot.Project(item.project.title)
        else -> AppFoot.Nothing
    }

    /** Chercher une app par son nom ou ce qu'elle fait (sans accents ni casse). */
    fun search(items: List<AppItem>, q: String): List<AppItem> {
        val f = fold(q.trim())
        if (f.isEmpty()) return items
        return items.filter { fold(it.title).contains(f) || fold(it.description).contains(f) }
    }
}
