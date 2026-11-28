package fr.qwartz.mika.data.moi.apps

import fr.qwartz.mika.core.MikaJson
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Le kit lu tel que le serveur le rend (ADR 0322) : chaque écran de la vitrine (`backend/examples/forge/vitrine/`),
 * rendu par ses vraies fonctions et décodé par le vrai kit du serveur (`test/resources/apps/`, refaits par
 * `frontend/Android/tools/kit_exemples.py`), se lit bloc par bloc, sans rien d'inconnu ; la variante en lecture seule
 * n'a aucun geste ; un bloc ou une cellule d'une sorte inconnue (un serveur plus récent) devient un cas « inconnu »,
 * le reste de l'écran intact ; rien de mal formé ne lève.
 */
class KitDecoderTest {
    private fun fixture(name: String): AppScreen {
        val text = requireNotNull(javaClass.classLoader?.getResource("apps/$name.json")) { "apps/$name.json" }.readText()
        return requireNotNull(KitDecoder.screen(MikaJson.parseToJsonElement(text)))
    }

    /** Chaque bloc de l'écran, à toutes profondeurs. */
    private fun all(blocks: List<Block>): List<Block> = blocks.flatMap { b ->
        listOf(b) + when (b) {
            is Block.Section -> all(b.items)
            is Block.Grid -> all(b.items)
            is Block.Split -> all(b.main + b.side)
            is Block.Tabs -> all(b.items.flatMap { it.items })
            is Block.Card -> all(b.items)
            else -> emptyList()
        }
    }

    /** Combien de chaque bloc, comme le résumé du serveur (`Screen.summary`). */
    private fun counts(s: AppScreen): Map<String, Int> = all(s.page.blocks).groupingBy { name(it) }.eachCount().toSortedMap()

    private fun name(b: Block): String = when (b) {
        is Block.Hero -> "hero"
        is Block.Section -> "section"
        is Block.Grid -> "grid"
        is Block.Split -> "split"
        is Block.Tabs -> "tabs"
        is Block.Card -> "card"
        is Block.Divider -> "divider"
        is Block.Text -> "text"
        is Block.Note -> "note"
        is Block.Stats -> "stats"
        is Block.Facts -> "facts"
        is Block.ListBlock -> "list"
        is Block.Table -> "table"
        is Block.Timeline -> "timeline"
        is Block.Tags -> "tags"
        is Block.Empty -> "empty"
        is Block.Chart -> "chart"
        is Block.Progress -> "progress"
        is Block.Calendar -> "calendar"
        is Block.Image -> "image"
        is Block.Gallery -> "gallery"
        is Block.Buttons -> "buttons"
        is Block.Form -> "form"
        is Block.Unknown -> "?" + b.type
    }

    @Test fun `les blocs que l'app sait dessiner sont ceux du kit du serveur, et ses cellules aussi`() {
        assertEquals(
            setOf(
                "hero", "section", "grid", "split", "tabs", "card", "divider", "text", "note", "stats", "facts", "list", "table",
                "timeline", "tags", "empty", "chart", "progress", "calendar", "image", "gallery", "buttons", "form",
            ),
            KitDecoder.BLOCKS,
        )
        assertEquals(setOf("text", "num", "mono", "muted", "badge", "meter", "when", "link", "icon", "avatar"), KitDecoder.CELLS)
        assertEquals(135, KitSets.ICONS.size)
        assertEquals(12, KitSets.COLORS.size)
        assertEquals(6, KitSets.TONES.size)
    }

    @Test fun `l'accueil de la vitrine - hero, chiffres, cartes, courbe, note`() {
        val s = fixture("vitrine-accueil")
        assertEquals(
            mapOf("card" to 3, "chart" to 1, "grid" to 1, "hero" to 1, "note" to 1, "progress" to 1, "split" to 1, "stats" to 1, "text" to 2),
            counts(s),
        )
        assertEquals("le potager de Adrien", s.page.subtitle)
        val fab = s.page.actions.single()
        assertEquals(KitButton("Arroser le basilic", "droplet", style = "primary", action = "arroser", args = obj("plant" to "Basilic")), fab)
        val hero = s.page.blocks[0] as Block.Hero
        assertEquals("band", hero.style)
        assertEquals(listOf(HeroStat(Scalar("4", 4.0), "plants"), HeroStat(Scalar("31 kg"), "récoltés")), hero.stats)
        assertEquals(HeroProgress(3.0, 4.0, "3/4", "arrosés"), hero.progress)
        assertEquals(Href.Screen("listes"), hero.actions.single().href)
        val stats = (s.page.blocks[1] as Block.Stats).items
        assertEquals(Delta("18 %", "up"), stats[0].delta)
        assertEquals(listOf(2.0, 4.0, 3.0, 6.0, 5.0, 8.0, 7.0, 9.0), stats[0].spark)
        assertEquals(Tint(color = "cyan"), stats[1].tint)
        assertEquals(0.75, stats[2].progress!!, 1e-9)
        assertEquals(Tint(tone = "warn"), stats[3].tint)
        val grid = s.page.blocks[2] as Block.Grid
        assertEquals(3, grid.columns)
        assertEquals(listOf("outline", "tint", "fill"), grid.items.map { (it as Block.Card).style })
        val split = s.page.blocks[3] as Block.Split
        val chart = split.main.single() as Block.Chart
        assertEquals("area", chart.kind)
        assertTrue(chart.series[1].dash)
        assertEquals("slate", chart.series[1].color)
        val note = split.side.single() as Block.Note
        assertEquals(Href.Chat("Comment pailler les fraisiers ?"), note.actions.single().href)
        assertEquals(setOf("arroser"), s.actions.keys)
        assertTrue(s.canAct)
    }

    @Test fun `les listes - onglets, cases, fil, table, chronologie, puces, filtres`() {
        val s = fixture("vitrine-listes")
        assertEquals(mapOf("buttons" to 1, "form" to 1, "list" to 3, "table" to 1, "tabs" to 1, "tags" to 1, "timeline" to 1), counts(s))
        assertEquals(
            listOf(
                ScreenParam("q", "Chercher un plant", "search", value = ""),
                ScreenParam("etat", "État", "select", listOf("à arroser" to "à arroser", "en fleurs" to "en fleurs", "à récolter" to "à récolter"), "", "à arroser"),
            ),
            s.params,
        )
        val tabs = s.page.blocks[0] as Block.Tabs
        assertEquals(listOf("plants", "taches", "fil"), tabs.items.map { it.key })
        val plant = (tabs.items[0].items.single() as Block.ListBlock).items.single()
        assertEquals(Lead(icon = "droplet", tint = Tint(color = "teal")), plant.lead)
        assertEquals(KitMeter(0.3, "30 %"), plant.meter)
        assertEquals(Href.Screen("plant", mapOf("nom" to "Basilic")), plant.href)
        val tasks = tabs.items[1].items
        assertEquals(Block.Form("noter", layout = "inline"), tasks[0])
        val checks = (tasks[1] as Block.ListBlock).items.map { it.check }
        assertEquals(listOf(Check("cocher", obj("id" to 1), false), Check("cocher", obj("id" to 2), true)), checks)
        val feed = tabs.items[2].items.single() as Block.ListBlock
        assertEquals("feed", feed.style)
        assertTrue(feed.items[0].lead!!.image.startsWith("/api/moi/apps/vitrine/image?"))
        assertEquals(Scalar("-3", -3.0), feed.items[1].lead!!.value)
        val table = s.page.blocks[1] as Block.Table
        assertEquals(listOf("Plant", "eau", "État", "Santé", "Vu", "Par"), table.columns.map { it.key })
        assertEquals("num", table.columns[1].align)
        val row = table.rows.single()
        assertEquals(Tint(tone = "danger"), row.tint)
        assertEquals(Cell.Plain("Basilic"), row.cells[0])
        assertEquals(Cell.Badge(KitBadge("à arroser", tint = Tint(tone = "danger"))), row.cells[2])
        assertEquals(Cell.When(1795778640000, true), row.cells[4])
        assertEquals(Cell.Avatar("Adrien"), row.cells[5])
        val timeline = s.page.blocks[2] as Block.Timeline
        assertEquals(1795821840000, timeline.items[0].at)
        val tags = s.page.blocks[3] as Block.Tags
        assertEquals(Href.Screen("listes", mapOf("etat" to "en fleurs")), tags.items[2].href)
        assertTrue(tags.items[1].on)
        val noter = s.actions.getValue("noter")
        assertEquals("Noter", noter.submit)
        assertEquals(ScreenField("texte", "text", "Tâche", required = true, maxLength = 80), noter.fields[0])
        assertEquals("date", noter.fields[1].type)
        assertEquals("Oublier les tâches faites ?", s.actions.getValue("oublier").confirm)
        assertTrue(s.actions.getValue("oublier").danger)
    }

    @Test fun `les chiffres - quatre courbes, trois avancées, un calendrier`() {
        val s = fixture("vitrine-chiffres")
        assertEquals(mapOf("calendar" to 1, "chart" to 4, "grid" to 2, "progress" to 3, "stats" to 1), counts(s))
        assertEquals("inline", (s.page.blocks[0] as Block.Stats).style)
        val charts = all(s.page.blocks).filterIsInstance<Block.Chart>()
        assertEquals(listOf("line", "bars", "stack", "donut"), charts.map { it.kind })
        assertEquals(5, charts[1].mark)
        assertEquals("cultivés", charts[3].centerLabel)
        assertEquals(listOf(11.0), charts[3].series[0].values)
        val progress = all(s.page.blocks).filterIsInstance<Block.Progress>()
        assertEquals(listOf("bar", "ring", "steps"), progress.map { it.style })
        val cal = s.page.blocks.last() as Block.Calendar
        assertEquals("2026-11", cal.month)
        assertEquals("2026-11-28", cal.today)
        assertEquals(listOf("peu", "beaucoup"), cal.legend)
        assertEquals(CalendarDay(3, "9"), cal.days["2026-11-03"])
    }

    @Test fun `les textes et les images - le Markdown, six tons, une galerie de ce serveur`() {
        val s = fixture("vitrine-textes")
        assertEquals(mapOf("divider" to 1, "gallery" to 1, "image" to 1, "note" to 6, "split" to 1, "text" to 5), counts(s))
        val split = s.page.blocks[0] as Block.Split
        assertEquals(listOf("title", "lead", "body", "quote", "caption"), split.main.map { (it as Block.Text).style })
        assertEquals(listOf("info", "ok", "warn", "danger", "accent", "muted"), split.side.map { (it as Block.Note).tone })
        assertEquals(Block.Divider("les images"), s.page.blocks[1])
        val gallery = s.page.blocks[2] as Block.Gallery
        assertEquals(4, gallery.columns)
        assertEquals("square", gallery.ratio)
        assertTrue(gallery.items.all { it.src.startsWith("/api/moi/apps/vitrine/image?u=https") })
        assertEquals("banner", (s.page.blocks[3] as Block.Image).ratio)
    }

    @Test fun `les gestes - boutons, formulaire posé, écran vide et son geste`() {
        val s = fixture("vitrine-gestes")
        assertEquals(mapOf("buttons" to 1, "empty" to 1, "form" to 1, "section" to 1), counts(s))
        val buttons = (s.page.blocks[0] as Block.Buttons).items
        assertEquals(listOf("primary", "", "plain", "danger", "plain"), buttons.map { it.style })
        assertEquals("Actualiser", buttons[4].hint)
        assertTrue(buttons[0].form)
        val empty = s.page.blocks[2] as Block.Empty
        assertEquals("recolter", empty.action!!.action)
        val fields = s.actions.getValue("recolter").fields
        assertEquals(listOf("La récolte", "La récolte", "La récolte", "Pour finir", "Pour finir"), fields.map { it.group })
        assertEquals("kg", fields[1].unit)
        assertEquals(0.0, fields[1].min!!, 0.0)
        assertEquals(50.0, fields[1].max!!, 0.0)
        assertTrue(fields[4].wide)
        assertEquals(listOf("Tomates" to "Tomates", "Courgettes" to "Courgettes", "Basilic" to "Basilic"), fields[0].choices)
    }

    @Test fun `une fiche de détail - son retour, ses faits, un lien du dehors`() {
        val s = fixture("vitrine-plant")
        assertEquals("Basilic", s.page.title)
        assertEquals(Back("listes", label = "Les plants"), s.page.back)
        assertEquals("cover", (s.page.blocks[0] as Block.Hero).style)
        val facts = (s.page.blocks[1] as Block.Facts).items
        assertEquals(Cell.Meter(KitMeter(0.3)), facts[2].value)
        assertEquals(Cell.Link("en savoir plus", Href.Url("https://fr.wikipedia.org/wiki/Basilic")), facts[3].value)
    }

    @Test fun `en lecture seule, aucun geste - ni bouton d'action, ni case, ni formulaire`() {
        for (name in listOf("accueil", "listes", "gestes")) {
            val s = fixture("vitrine-$name-lecture")
            assertFalse(s.canAct)
            assertTrue(s.actions.isEmpty())
            val blocks = all(s.page.blocks)
            assertTrue(name, blocks.none { it is Block.Form })
            val buttons = s.page.actions + blocks.flatMap { b ->
                when (b) {
                    is Block.Hero -> b.actions
                    is Block.Card -> b.actions
                    is Block.Note -> b.actions
                    is Block.Buttons -> b.items
                    is Block.Section -> b.actions
                    is Block.Empty -> listOfNotNull(b.action)
                    is Block.ListBlock -> b.items.flatMap { it.actions }
                    else -> emptyList()
                }
            }
            assertTrue(name, buttons.none { it.action.isNotEmpty() })
            // une case reste, sans son action : elle montre seulement
            for (b in blocks.filterIsInstance<Block.ListBlock>()) for (it in b.items) it.check?.let { c -> assertEquals("", c.action) }
        }
        val tasks = all(fixture("vitrine-listes-lecture").page.blocks).filterIsInstance<Block.ListBlock>().first { it.style == "compact" }
        assertEquals(listOf(false, true), tasks.items.map { it.check!!.on })
    }

    @Test fun `un bloc inconnu - un cas à part, le reste de l'écran intact`() {
        val s = screen(
            """{"ui": 1, "blocks": [{"type": "map", "lat": 50.7, "span": 2}, {"type": "text", "text": "après"},
               {"type": "card", "items": [{"type": "hologram"}]}]}""",
        )
        assertEquals(Block.Unknown("map", span = 2), s.page.blocks[0])
        assertEquals(Block.Text("après"), s.page.blocks[1])
        assertEquals(Block.Unknown("hologram"), (s.page.blocks[2] as Block.Card).items.single())
    }

    @Test fun `une cellule inconnue, et les cellules simples`() {
        val s = screen(
            """{"ui": 1, "blocks": [{"type": "table", "columns": ["a", "b", "c", "d", "e", "f"],
               "rows": [["x", 3, true, null, {"kind": "sparkline", "v": [1]}, {"kind": "mono", "text": "ab"}],
                        {"cells": [{"kind": "num", "text": "12 €", "tone": "ok"}, {"kind": "muted", "text": "—"}, {"kind": "icon", "icon": "star", "text": "top"},
                                   {"kind": "text", "text": "T", "emphasis": true, "secondary": "s"}, {"kind": "link", "text": "voir", "href": {"screen": "x"}}, ""],
                         "color": "red"}]}]}""",
        )
        val t = s.page.blocks.single() as Block.Table
        assertEquals(listOf(Cell.Plain("x"), Cell.Number(Scalar("3", 3.0)), Cell.Bool(true), Cell.Empty, Cell.Unknown("sparkline"), Cell.Mono("ab")), t.rows[0].cells)
        assertEquals(Cell.Num("12 €", Tint(tone = "ok")), t.rows[1].cells[0])
        assertEquals(Cell.Icon("star", "top"), t.rows[1].cells[2])
        assertEquals(Cell.Text("T", emphasis = true, secondary = "s"), t.rows[1].cells[3])
        assertEquals(Cell.Link("voir", Href.Screen("x")), t.rows[1].cells[4])
        assertEquals(Cell.Empty, t.rows[1].cells[5])
        assertEquals(Tint(color = "red"), t.rows[1].tint)
    }

    @Test fun `ce qui est mal formé ne lève pas`() {
        assertNull(KitDecoder.screen(JsonPrimitive("écran")))
        val s = screen("""{"page": {"blocks": "pas une liste", "actions": [1, {"label": "ok"}]}, "params": [3], "actions": {"a": 2}}""")
        assertTrue(s.page.blocks.isEmpty())
        assertEquals(listOf(KitButton(label = "ok")), s.page.actions)
        assertTrue(s.params.isEmpty() && s.actions.isEmpty())
        val odd = screen("""{"ui": 1, "blocks": ["texte", 4, {"type": "list", "items": "non"}, {"type": "chart", "series": [{"label": "a", "values": [1, "deux", 3]}]}, {"title": "sans type"}]}""")
        assertEquals(Block.ListBlock(emptyList()), odd.page.blocks[0])
        assertEquals(listOf(1.0, 3.0), (odd.page.blocks[1] as Block.Chart).series.single().values)
        assertEquals(Block.Unknown(""), odd.page.blocks[2])
    }

    @Test fun `la valeur d'un filtre se lit en texte - un nombre tel quel, vrai « 1 », rien vide`() {
        val s = MikaJson.parseToJsonElement(
            """{"page": {"blocks": []}, "params": [{"key": "n", "kind": "int", "value": 3}, {"key": "b", "kind": "bool", "value": true},
               {"key": "f", "kind": "bool", "value": false}, {"key": "z", "kind": "int", "value": null}]}""",
        ).let { KitDecoder.screen(it)!! }
        assertEquals(listOf("3", "1", "", ""), s.params.map { it.value })
    }

    @Test fun `ce qu'un geste rend - où aller, ou l'écran relu`() {
        val went = KitDecoder.done(obj("""{"ok": true, "message": "vidé", "tone": "", "deduped": false, "go": {"screen": "article", "params": {"nom": "rien"}}, "screen": null}"""))
        assertEquals(GestureDone(message = "vidé", go = Href.Screen("article", mapOf("nom" to "rien"))), went)
        val again = KitDecoder.done(obj("""{"ok": true, "message": "Lait par adrien", "deduped": true, "go": null, "screen": {"app": "liste", "screen": "liste", "page": {"ui": 1, "blocks": []}, "can": {"act": true}}}"""))
        assertTrue(again.deduped)
        assertNull(again.go)
        assertNotNull(again.screen)
        assertTrue(again.screen!!.canAct)
    }

    private fun screen(json: String): AppScreen {
        val o = MikaJson.parseToJsonElement(json).jsonObject
        return requireNotNull(KitDecoder.screen(if ("page" in o) o else JsonObject(mapOf("page" to o))))
    }

    private fun obj(json: String): JsonObject = MikaJson.parseToJsonElement(json).jsonObject

    private fun obj(vararg pairs: Pair<String, Any>): JsonObject = JsonObject(
        pairs.associate { (k, v) -> k to if (v is Number) JsonPrimitive(v) else JsonPrimitive(v.toString()) },
    )
}
