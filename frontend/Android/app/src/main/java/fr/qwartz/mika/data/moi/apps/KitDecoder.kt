package fr.qwartz.mika.data.moi.apps

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull

/**
 * Un écran du kit lu dans son JSON (`backend/src/mika/plugins/forge/kit.py` le normalise : seuls les champs qu'il
 * déclare, aux noms de ses tables). La lecture est **tolérante** et ne lève jamais : un champ absent prend son défaut,
 * un champ inconnu se tait, un bloc ou une cellule d'une sorte inconnue (un serveur plus récent) devient
 * [Block.Unknown] / [Cell.Unknown] — l'écran montre alors « mets l'app à jour » à sa place, et le reste. Pur.
 */
object KitDecoder {
    /** Les blocs que cette version sait dessiner. */
    val BLOCKS = setOf(
        "hero", "section", "grid", "split", "tabs", "card", "divider", "text", "note", "stats", "facts", "list", "table",
        "timeline", "tags", "empty", "chart", "progress", "calendar", "image", "gallery", "buttons", "form",
    )

    /** Les sortes de cellule que cette version sait dessiner. */
    val CELLS = setOf("text", "num", "mono", "muted", "badge", "meter", "when", "link", "icon", "avatar")

    // ── L'écran et ce qui l'entoure ─────────────────────────────────────

    fun page(e: JsonElement?): KitPage {
        val o = e as? JsonObject ?: return KitPage()
        return KitPage(
            title = o.str("title"),
            subtitle = o.str("subtitle"),
            back = o.obj("back")?.let { b -> b.str("screen").takeIf { it.isNotEmpty() }?.let { Back(it, params(b["params"]), b.str("label")) } },
            actions = buttons(o["actions"]),
            blocks = blocks(o["blocks"]),
        )
    }

    /** La réponse de `GET …/apps/<app>/<écran>` (et le `screen` d'un geste). */
    fun screen(e: JsonElement?): AppScreen? {
        val o = e as? JsonObject ?: return null
        val actions = LinkedHashMap<String, ScreenAction>()
        o.obj("actions")?.forEach { (key, v) -> (v as? JsonObject)?.let { actions[key] = action(key, it) } }
        return AppScreen(
            app = o.str("app"),
            screen = o.str("screen"),
            page = page(o["page"]),
            params = o.arr("params").mapNotNull { (it as? JsonObject)?.let(::param) },
            actions = actions,
            notes = o.arr("notes").mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content },
            canAct = o.obj("can")?.bool("act") ?: false,
        )
    }

    /** La réponse d'un geste (`POST …/apps/<app>/<écran>/<action>`). */
    fun done(o: JsonObject): GestureDone = GestureDone(
        ok = o.bool("ok", true),
        message = o.str("message"),
        tone = o.str("tone"),
        deduped = o.bool("deduped"),
        go = o.obj("go")?.let { g -> g.str("screen").takeIf { it.isNotEmpty() }?.let { Href.Screen(it, params(g["params"])) } },
        screen = screen(o["screen"]),
    )

    private fun param(o: JsonObject): ScreenParam = ScreenParam(
        key = o.str("key"),
        label = o.str("label").ifEmpty { o.str("key") },
        kind = o.str("kind").ifEmpty { "search" },
        choices = pairs(o["choices"]),
        default = o.str("default"),
        value = paramText(o["value"]),
    )

    /** La valeur d'un paramètre en texte : un nombre tel quel, vrai « 1 », faux ou rien : vide. */
    internal fun paramText(e: JsonElement?): String {
        val p = e as? JsonPrimitive ?: return ""
        if (p is JsonNull) return ""
        if (p.isString) return p.content
        p.booleanOrNull?.let { return if (it) "1" else "" }
        return p.content
    }

    private fun action(key: String, o: JsonObject): ScreenAction = ScreenAction(
        key = o.str("key").ifEmpty { key },
        label = o.str("label").ifEmpty { key },
        description = o.str("description"),
        confirm = o.str("confirm"),
        danger = o.bool("danger"),
        icon = o.str("icon"),
        submit = o.str("submit"),
        fields = o.arr("fields").mapNotNull { (it as? JsonObject)?.let(::field) },
    )

    private fun field(o: JsonObject): ScreenField = ScreenField(
        key = o.str("key"),
        type = o.str("type").ifEmpty { "text" },
        label = o.str("label").ifEmpty { o.str("key") },
        description = o.str("description"),
        required = o.bool("required"),
        default = o["default"]?.takeIf { it !is JsonNull },
        min = o.num("min"),
        max = o.num("max"),
        maxLength = o.num("max_length")?.toInt() ?: 0,
        choices = pairs(o["choices"]),
        unit = o.str("unit"),
        group = o.str("group"),
        placeholder = o.str("placeholder"),
        wide = o.bool("wide"),
    )

    /** Des choix `[[valeur, libellé]]` (ou de simples valeurs). */
    private fun pairs(e: JsonElement?): List<Pair<String, String>> = (e as? JsonArray).orEmpty().mapNotNull { c ->
        when (c) {
            is JsonArray -> {
                val v = text(c.getOrNull(0)) ?: return@mapNotNull null
                v to (text(c.getOrNull(1)) ?: v)
            }
            is JsonPrimitive -> text(c)?.let { it to it }
            else -> null
        }
    }

    // ── Les blocs ───────────────────────────────────────────────────────

    fun blocks(e: JsonElement?): List<Block> = (e as? JsonArray).orEmpty().mapNotNull { block(it) }

    fun block(e: JsonElement?): Block? {
        val o = e as? JsonObject ?: return null
        val type = o.str("type")
        val span = o.num("span")?.toInt() ?: 0
        return when (type) {
            "hero" -> Block.Hero(
                title = o.str("title"),
                text = o.str("text"),
                kicker = o.str("kicker"),
                icon = o.str("icon"),
                style = o.str("style").ifEmpty { "band" },
                image = o.str("image"),
                stats = o.arr("stats").mapNotNull { s -> (s as? JsonObject)?.let { HeroStat(scalar(it["value"]) ?: Scalar(""), it.str("label")) } },
                actions = buttons(o["actions"]),
                progress = o.obj("progress")?.let { p -> HeroProgress(p.num("value") ?: 0.0, p.num("max"), p.str("text"), p.str("label")) },
                tint = tint(o),
                span = span,
            )
            "section" -> Block.Section(
                title = o.str("title"),
                items = blocks(o["items"]),
                description = o.str("description"),
                icon = o.str("icon"),
                count = scalar(o["count"]),
                actions = buttons(o["actions"]),
                collapsible = o.bool("collapsible"),
                open = o.bool("open", true),
                tint = tint(o),
                span = span,
            )
            "grid" -> Block.Grid(blocks(o["items"]), o.num("columns")?.toInt() ?: 0, o.str("min").ifEmpty { "md" }, span)
            "split" -> Block.Split(blocks(o["main"]), blocks(o["side"]), o.str("side_width").ifEmpty { "md" }, o.bool("side_first"), span)
            "tabs" -> Block.Tabs(
                items = o.arr("items").mapNotNull { t ->
                    (t as? JsonObject)?.let { KitTab(it.str("key"), it.str("label"), blocks(it["items"]), it.str("icon"), scalar(it["count"])) }
                },
                style = o.str("style").ifEmpty { "line" },
                active = o.str("active"),
                span = span,
            )
            "card" -> Block.Card(
                items = blocks(o["items"]),
                title = o.str("title"),
                subtitle = o.str("subtitle"),
                icon = o.str("icon"),
                image = o.str("image"),
                badge = o.obj("badge")?.let(::badge),
                style = o.str("style").ifEmpty { "outline" },
                href = href(o["href"]),
                actions = buttons(o["actions"]),
                tint = tint(o),
                span = span,
            )
            "divider" -> Block.Divider(o.str("label"), span)
            "text" -> Block.Text(o.str("text"), o.str("style").ifEmpty { "body" }, o.str("icon"), span)
            "note" -> Block.Note(o.str("text"), o.str("tone"), o.str("title"), o.str("icon"), buttons(o["actions"]), span)
            "stats" -> Block.Stats(o.arr("items").mapNotNull { (it as? JsonObject)?.let(::stat) }, o.num("columns")?.toInt() ?: 0, o.str("style").ifEmpty { "tiles" }, span)
            "facts" -> Block.Facts(
                items = o.arr("items").mapNotNull { f -> (f as? JsonObject)?.let { Fact(it.str("label"), cell(it["value"]), it.str("icon"), it.str("hint")) } },
                columns = o.num("columns")?.toInt() ?: 1,
                title = o.str("title"),
                span = span,
            )
            "list" -> Block.ListBlock(
                items = o.arr("items").mapNotNull { (it as? JsonObject)?.let(::row) },
                style = o.str("style").ifEmpty { "rows" },
                min = o.str("min").ifEmpty { "md" },
                title = o.str("title"),
                empty = o.str("empty"),
                pagination = o.obj("pagination")?.let(::pagination),
                span = span,
            )
            "table" -> Block.Table(
                columns = o.arr("columns").mapNotNull { c ->
                    when (c) {
                        is JsonObject -> TableColumn(c.str("key"), c.str("label"), c.str("align"))
                        is JsonPrimitive -> text(c)?.let { TableColumn(it, it) }
                        else -> null
                    }
                },
                rows = o.arr("rows").mapNotNull { r ->
                    when (r) {
                        is JsonArray -> TableRow(r.map(::cell))
                        is JsonObject -> TableRow(r.arr("cells").map(::cell), tint(r))
                        else -> null
                    }
                },
                title = o.str("title"),
                empty = o.str("empty"),
                dense = o.bool("dense"),
                pagination = o.obj("pagination")?.let(::pagination),
                span = span,
            )
            "timeline" -> Block.Timeline(o.arr("items").mapNotNull { (it as? JsonObject)?.let(::entry) }, o.str("title"), o.str("empty"), span)
            "tags" -> Block.Tags(o.arr("items").mapNotNull { (it as? JsonObject)?.let(::tag) }, o.str("title"), span)
            "empty" -> Block.Empty(o.str("title"), o.str("text"), o.str("icon"), o.obj("action")?.let(::button), span)
            "chart" -> Block.Chart(
                series = o.arr("series").mapNotNull { s ->
                    (s as? JsonObject)?.let { Series(it.str("label"), numbers(it["values"]), it.str("color"), it.bool("dash")) }
                },
                kind = o.str("kind").ifEmpty { "line" },
                x = o.arr("x").map { text(it).orEmpty() },
                unit = o.str("unit"),
                title = o.str("title"),
                height = o.str("height"),
                y = numbers(o["y"]),
                zero = (o["zero"] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull,
                mark = o.num("mark")?.toInt(),
                center = o.str("center"),
                centerLabel = o.str("center_label"),
                legend = o.bool("legend"),
                span = span,
            )
            "progress" -> Block.Progress(
                value = o.num("value") ?: 0.0,
                max = o.num("max"),
                label = o.str("label"),
                text = o.str("text"),
                hint = o.str("hint"),
                style = o.str("style").ifEmpty { "bar" },
                tint = tint(o),
                span = span,
            )
            "calendar" -> Block.Calendar(
                month = o.str("month"),
                days = o.obj("days")?.mapNotNull { (day, v) ->
                    (v as? JsonObject)?.let { d -> day to CalendarDay(d.num("level")?.toInt() ?: 0, d.str("label"), d.str("hint"), href(d["href"]), tint(d)) }
                }?.toMap().orEmpty(),
                today = o.str("today"),
                legend = o.arr("legend").mapNotNull { text(it) },
                title = o.str("title"),
                tint = tint(o),
                span = span,
            )
            "image" -> Block.Image(
                src = o.str("src"),
                alt = o.str("alt"),
                caption = o.str("caption"),
                ratio = o.str("ratio").ifEmpty { "wide" },
                fit = o.str("fit").ifEmpty { "cover" },
                href = href(o["href"]),
                span = span,
            )
            "gallery" -> Block.Gallery(
                items = o.arr("items").mapNotNull { g ->
                    (g as? JsonObject)?.let { Shot(it.str("src"), it.str("title"), it.str("subtitle"), it.obj("badge")?.let(::badge), href(it["href"])) }
                },
                columns = o.num("columns")?.toInt() ?: 0,
                min = o.str("min").ifEmpty { "md" },
                ratio = o.str("ratio").ifEmpty { "wide" },
                span = span,
            )
            "buttons" -> Block.Buttons(buttons(o["items"]), o.str("align").ifEmpty { "start" }, span)
            "form" -> Block.Form(
                action = o.str("action"),
                initial = o.obj("initial") ?: EMPTY,
                args = o.obj("args") ?: EMPTY,
                title = o.str("title"),
                layout = o.str("layout").ifEmpty { "stack" },
                submit = o.str("submit"),
                span = span,
            )
            else -> Block.Unknown(type, span)
        }
    }

    // ── Les pièces ──────────────────────────────────────────────────────

    private val EMPTY = JsonObject(emptyMap())

    fun href(e: JsonElement?): Href? {
        val o = e as? JsonObject ?: return null
        o.str("screen").takeIf { it.isNotEmpty() }?.let { return Href.Screen(it, params(o["params"])) }
        o.str("url").takeIf { it.isNotEmpty() }?.let { return Href.Url(it) }
        if ("chat" in o) return Href.Chat(o.str("chat"))
        return null
    }

    /** Les paramètres d'un lien (le serveur les rend en textes) : un nombre ou vrai/faux y deviennent un texte. */
    private fun params(e: JsonElement?): Map<String, String> {
        val o = e as? JsonObject ?: return emptyMap()
        val out = LinkedHashMap<String, String>()
        for ((k, v) in o) out[k] = paramText(v)
        return out
    }

    fun buttons(e: JsonElement?): List<KitButton> = (e as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.let(::button) }

    fun button(o: JsonObject): KitButton = KitButton(
        label = o.str("label"),
        icon = o.str("icon"),
        hint = o.str("hint"),
        style = o.str("style"),
        size = o.str("size"),
        href = href(o["href"]),
        action = o.str("action"),
        args = o.obj("args") ?: EMPTY,
        form = o.bool("form"),
        tint = tint(o),
    )

    private fun badge(o: JsonObject): KitBadge = KitBadge(o.str("text"), o.str("icon"), tint(o))

    private fun meter(o: JsonObject): KitMeter = KitMeter((o.num("ratio") ?: 0.0).coerceIn(0.0, 1.0), o.str("text"), tint(o))

    private fun row(o: JsonObject): RowItem = RowItem(
        title = o.str("title"),
        subtitle = o.str("subtitle"),
        text = o.str("text"),
        lead = o.obj("lead")?.let { l ->
            Lead(l.str("icon"), l.str("emoji"), l.str("avatar"), l.str("image"), l.num("number")?.toInt(), scalar(l["value"]), l.str("label"), tint(l))
        },
        badges = o.arr("badges").mapNotNull { (it as? JsonObject)?.let(::badge) },
        meter = o.obj("meter")?.let(::meter),
        meta = o.str("meta"),
        href = href(o["href"]),
        actions = buttons(o["actions"]),
        check = o.obj("check")?.let { c -> Check(c.str("action"), c.obj("args") ?: EMPTY, c.bool("on")) },
        tint = tint(o),
    )

    private fun stat(o: JsonObject): Stat = Stat(
        label = o.str("label"),
        value = scalar(o["value"]) ?: Scalar(""),
        unit = o.str("unit"),
        icon = o.str("icon"),
        delta = o.obj("delta")?.let { Delta(it.str("text"), it.str("dir"), it.str("tone")) },
        sub = o.str("sub"),
        progress = o.num("progress"),
        spark = numbers(o["spark"]),
        href = href(o["href"]),
        tint = tint(o),
    )

    private fun entry(o: JsonObject): Entry = Entry(
        at = o.num("at")?.toLong() ?: 0L,
        title = o.str("title"),
        text = o.str("text"),
        meta = o.str("meta"),
        icon = o.str("icon"),
        href = href(o["href"]),
        tint = tint(o),
    )

    private fun tag(o: JsonObject): Tag = Tag(
        text = o.str("text"),
        icon = o.str("icon"),
        count = scalar(o["count"]),
        on = o.bool("on"),
        href = href(o["href"]),
        action = o.str("action"),
        args = o.obj("args") ?: EMPTY,
        tint = tint(o),
    )

    private fun pagination(o: JsonObject): Pagination =
        Pagination(o.num("page")?.toLong() ?: 1L, o.num("total")?.toLong() ?: 0L, o.num("per_page")?.toInt()?.coerceAtLeast(1) ?: 1, o.str("param"))

    /** Une cellule : rien, vrai/faux, un nombre, un texte, ou un objet `{kind, …}`. */
    fun cell(e: JsonElement?): Cell {
        when (e) {
            null, is JsonNull -> return Cell.Empty
            is JsonPrimitive -> {
                if (e.isString) return if (e.content.isEmpty()) Cell.Empty else Cell.Plain(e.content)
                e.booleanOrNull?.let { return Cell.Bool(it) }
                return scalar(e)?.let { Cell.Number(it) } ?: Cell.Empty
            }
            is JsonArray -> return Cell.Unknown("")
            is JsonObject -> {
                val o = e
                return when (val kind = o.str("kind")) {
                    "text" -> Cell.Text(o.str("text"), o.bool("emphasis"), o.str("secondary"), tint(o))
                    "num" -> Cell.Num(o.str("text"), tint(o))
                    "mono" -> Cell.Mono(o.str("text"))
                    "muted" -> Cell.Muted(o.str("text"))
                    "badge" -> Cell.Badge(badge(o))
                    "meter" -> Cell.Meter(meter(o))
                    "when" -> Cell.When(o.num("at")?.toLong() ?: 0L, o.bool("relative", true))
                    "link" -> Cell.Link(o.str("text"), href(o["href"]))
                    "icon" -> Cell.Icon(o.str("icon"), o.str("text"), tint(o))
                    "avatar" -> Cell.Avatar(o.str("text"))
                    else -> Cell.Unknown(kind)
                }
            }
        }
    }

    // ── Les primitives ──────────────────────────────────────────────────

    private fun tint(o: JsonObject): Tint = Tint(o.str("color"), o.str("tone"))

    /** Un texte ou un nombre ; rien d'autre (`null`). */
    fun scalar(e: JsonElement?): Scalar? {
        val p = e as? JsonPrimitive ?: return null
        if (p is JsonNull) return null
        if (p.isString) return Scalar(p.content)
        if (p.booleanOrNull != null) return null
        val d = p.doubleOrNull?.takeIf { it.isFinite() } ?: return null
        // comme le web l'écrirait (`String(n)`) : un entier sans « .0 »
        val raw = p.longOrNull?.toString() ?: if (d == Math.floor(d) && Math.abs(d) < 1e15) d.toLong().toString() else p.content
        return Scalar(raw, d)
    }

    private fun numbers(e: JsonElement?): List<Double> =
        (e as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> !p.isString }?.doubleOrNull }

    private fun text(e: JsonElement?): String? = (e as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content

    private fun JsonObject.str(key: String): String = (this[key] as? JsonPrimitive)?.takeIf { it.isString }?.content.orEmpty()

    private fun JsonObject.bool(key: String, default: Boolean = false): Boolean =
        (this[key] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull ?: default

    private fun JsonObject.num(key: String): Double? =
        (this[key] as? JsonPrimitive)?.takeIf { !it.isString && it !is JsonNull }?.doubleOrNull?.takeIf { it.isFinite() }

    private fun JsonObject.obj(key: String): JsonObject? = this[key] as? JsonObject

    private fun JsonObject.arr(key: String): JsonArray = this[key] as? JsonArray ?: JsonArray(emptyList())
}
