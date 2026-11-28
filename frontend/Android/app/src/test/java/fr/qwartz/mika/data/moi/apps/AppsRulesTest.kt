package fr.qwartz.mika.data.moi.apps

import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.net.Topics
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Ce que le téléphone fait quand la place manque (`output/apps-forge/CONCEPTION.md` § 4 bis, la maquette validée
 * `maquette/ecrans/apps.js`) : la navigation que l'app déclare (onglets, barre du bas à cinq destinations, tiroir à
 * groupes), un écran de détail et son retour, le geste principal en bouton flottant et les autres sous ⋮, les gestes
 * d'une ligne sous ⋯, une table large en fiches, les filtres en puces, les formulaires, les liens, les images de ce
 * serveur seulement, le direct.
 */
class AppsRulesTest {
    private fun screens(vararg s: AppScreenRef) = s.toList()

    /** « Rando Cassel » de la maquette : huit écrans, trois groupes, deux écrans de détail. */
    private val rando = AppItem(
        name = "rando", title = "Rando Cassel", nav = KitSets.NAV_MENU, first = "accueil",
        screens = screens(
            AppScreenRef("accueil", "Accueil", "home", group = "Le club"),
            AppScreenRef("sorties", "Sorties", "mountain", group = "Le club"),
            AppScreenRef("adherents", "Adhérents", "users", group = "Le bureau"),
            AppScreenRef("cotisations", "Cotisations", "euro", group = "Le bureau"),
            AppScreenRef("materiel", "Matériel", "package", group = "La vie du club"),
            AppScreenRef("covoiturage", "Covoiturage", "car", group = "La vie du club"),
            AppScreenRef("comptes", "Comptes rendus", "newspaper", group = "La vie du club"),
            AppScreenRef("reglages", "Réglages de l'association", "sliders", group = "Le bureau"),
            AppScreenRef("sortie", "Une sortie", parent = "sorties"),
            AppScreenRef("adherent", "Un adhérent", parent = "adherents"),
        ),
    )

    @Test fun `trois navigations, au choix de l'app - une seule page, aucune`() {
        val menu = AppsRules.nav(rando, "sorties", KitPage(subtitle = "5 à venir · 18 passées"))
        assertEquals(AppNav.Mode.MENU, menu.mode)
        assertEquals("sorties", menu.root?.key)
        assertEquals("Rando Cassel", menu.title)
        assertEquals("5 à venir · 18 passées", menu.subtitle)
        assertFalse(menu.detail)
        assertNull(menu.back)
        assertEquals(AppNav.Mode.TABS, AppsRules.nav(rando.copy(nav = "tabs"), "sorties", null).mode)
        // une navigation que l'app Android ne connaît pas : des onglets, le défaut
        assertEquals(AppNav.Mode.TABS, AppsRules.nav(rando.copy(nav = "carrousel"), "sorties", null).mode)
        val single = rando.copy(screens = screens(AppScreenRef("une", "Une")))
        assertEquals(AppNav.Mode.NONE, AppsRules.nav(single, "une", null).mode)
    }

    @Test fun `la barre du bas - cinq destinations au plus, sinon quatre et Plus, qui allume l'écran caché`() {
        val bar = rando.copy(nav = KitSets.NAV_BAR)
        val shown = AppsRules.nav(bar, "sorties", KitPage(subtitle = "5 à venir"))
        assertEquals(listOf("accueil", "sorties", "adherents", "cotisations"), shown.destinations.map { it.key })
        assertTrue(shown.more)
        assertFalse(shown.moreOn)
        assertEquals("5 à venir", shown.subtitle)
        // l'écran ouvert est sous « Plus » : la barre ne le montre pas, le sous-titre le dit d'abord
        val hidden = AppsRules.nav(bar, "materiel", KitPage(subtitle = "12 objets"))
        assertTrue(hidden.moreOn)
        assertEquals("Matériel · 12 objets", hidden.subtitle)
        val five = bar.copy(screens = bar.screens.take(5))
        assertEquals(5, AppsRules.nav(five, "accueil", null).destinations.size)
        assertFalse(AppsRules.nav(five, "accueil", null).more)
    }

    @Test fun `un écran de détail - une page, son titre, d'où l'on vient, et sa flèche qui y remonte`() {
        val viaParent = AppsRules.nav(rando, "sortie", KitPage(title = "La boucle des Monts"))
        assertTrue(viaParent.detail)
        assertEquals(AppNav.Mode.NONE, viaParent.mode)
        assertEquals("La boucle des Monts", viaParent.title)
        assertEquals("Sorties", viaParent.subtitle)
        assertEquals(Href.Screen("sorties"), viaParent.back)
        assertEquals("sorties", viaParent.root?.key)
        // un autre retour que le parent : la sortie d'où vient l'adhérent, et ses paramètres
        val viaBack = AppsRules.nav(rando, "adherent", KitPage(title = "Julien Roux", back = Back("sortie", mapOf("id" to "monts"), "La boucle des Monts")))
        assertEquals(Href.Screen("sortie", mapOf("id" to "monts")), viaBack.back)
        assertEquals("La boucle des Monts", viaBack.subtitle)
        assertEquals("sorties", viaBack.root?.key)
        // sans titre de page, le nom de l'app
        assertEquals("Rando Cassel", AppsRules.nav(rando, "sortie", KitPage()).title)
    }

    @Test fun `le tiroir d'une app - ceux sans groupe d'abord, puis chaque groupe dans l'ordre où il paraît`() {
        val mixed = listOf(AppScreenRef("a", "A", group = "Un"), AppScreenRef("b", "B"), AppScreenRef("c", "C", group = "Deux"), AppScreenRef("d", "D", group = "Un"))
        assertEquals(listOf("" to listOf("b"), "Un" to listOf("a", "d"), "Deux" to listOf("c")), AppsRules.groups(mixed).map { (g, s) -> g to s.map { it.key } })
        assertEquals(listOf("Le club", "Le bureau", "La vie du club"), AppsRules.groups(AppsRules.visible(rando)).map { it.first })
    }

    private val actions = mapOf(
        "proposer" to ScreenAction("proposer", "Proposer une sortie", icon = "plus", fields = listOf(ScreenField("nom", required = true))),
        "importer" to ScreenAction("importer", "Importer", icon = "upload"),
        "archiver" to ScreenAction("archiver", "Archiver les passées", danger = true, confirm = "Archiver ?"),
    )

    @Test fun `le geste principal en bouton flottant, tous les autres sous ⋮, leur nom gardé`() {
        val page = KitPage(
            actions = listOf(
                KitButton("Importer", action = "importer"),
                KitButton(icon = "calendar", hint = "Le calendrier public", href = Href.Screen("calendrier")),
                KitButton(style = "primary", action = "proposer", form = true, label = "Proposer une sortie"),
                KitButton(action = "archiver", icon = "archive"),
            ),
        )
        val g = AppsRules.gestures(page, canAct = true, actions)
        assertEquals("proposer", g.fab?.action)
        assertEquals(listOf("Importer", "Le calendrier public", "Archiver les passées"), g.menu.map { it.label })
        assertEquals(listOf("upload", "calendar", "archive"), g.menu.map { it.icon })
        assertEquals(listOf(false, false, true), g.menu.map { it.danger })
        // qui ne peut que lire n'a que les liens
        val read = AppsRules.gestures(page, canAct = false, actions)
        assertNull(read.fab)
        assertEquals(listOf("Le calendrier public"), read.menu.map { it.label })
        // un « primary » qui n'est qu'un lien ne flotte pas
        assertNull(AppsRules.gestures(KitPage(actions = listOf(KitButton("Voir", style = "primary", href = Href.Screen("x")))), true, actions).fab)
        assertEquals("danger", AppsRules.style(KitButton(action = "archiver"), actions))
        assertEquals("soft", AppsRules.style(KitButton(action = "importer"), actions))
    }

    @Test fun `les gestes d'une ligne passent sous ⋯ dès qu'il y en a deux`() {
        val one = listOf(KitButton("Payer", action = "payer"))
        val two = one + KitButton("Relancer", action = "relancer")
        assertFalse(AppsRules.rowInMenu(one, true))
        assertTrue(AppsRules.rowInMenu(two, true))
        assertFalse(AppsRules.rowInMenu(two, false))
    }

    @Test fun `un geste ouvre son formulaire - s'il le demande, s'il lui manque un champ requis, s'il faut confirmer`() {
        val proposer = actions.getValue("proposer")
        assertTrue(AppsRules.opensForm(proposer, JsonObject(emptyMap()), form = false))
        assertFalse(AppsRules.opensForm(proposer, JsonObject(mapOf("nom" to JsonPrimitive("Monts"))), form = false))
        assertTrue(AppsRules.opensForm(proposer, JsonObject(mapOf("nom" to JsonPrimitive("Monts"))), form = true))
        assertTrue(AppsRules.opensForm(proposer, JsonObject(mapOf("nom" to JsonPrimitive("  "))), form = false))
        assertTrue(AppsRules.opensForm(actions.getValue("archiver"), JsonObject(emptyMap()), form = false))
        assertFalse(AppsRules.opensForm(actions.getValue("importer"), JsonObject(emptyMap()), form = false))
    }

    @Test fun `une case envoie ses arguments, et son nouvel état si l'action déclare « on »`() {
        val c = Check("cocher", JsonObject(mapOf("id" to JsonPrimitive(1))), on = false)
        val withOn = ScreenAction("cocher", "Cocher", fields = listOf(ScreenField("id", "int"), ScreenField("on", "bool")))
        assertEquals(mapOf("id" to JsonPrimitive(1), "on" to JsonPrimitive(true)), AppsRules.checkValues(c, true, withOn))
        val without = ScreenAction("cocher", "Cocher", fields = listOf(ScreenField("id", "int")))
        assertEquals(mapOf("id" to JsonPrimitive(1)), AppsRules.checkValues(c, true, without))
    }

    private val params = listOf(
        ScreenParam("q", "Chercher une sortie", "search"),
        ScreenParam("niveau", "Niveau", "select", listOf("facile" to "Facile", "moyen" to "Moyen")),
        ScreenParam("places", "Avec des places", "bool"),
        ScreenParam("km", "Km", "int"),
        ScreenParam("etat", "État", "select", listOf("ouverte" to "Ouverte"), default = "ouverte", value = "ouverte"),
    )

    @Test fun `les filtres - la recherche sur sa ligne, le reste en puces, combien sont posés`() {
        val bar = AppsRules.filters(params, mapOf("niveau" to "moyen", "places" to "1"))
        assertEquals(listOf("q"), bar.searches.map { it.key })
        assertEquals(listOf("niveau", "places", "km", "etat"), bar.chips.map { it.key })
        // l'état à son défaut ne compte pas
        assertEquals(2, bar.active)
        assertEquals("Moyen", AppsRules.chipLabel(params[1], "moyen"))
        assertEquals("Niveau", AppsRules.chipLabel(params[1], ""))
        assertEquals("ouverte", AppsRules.current(params[4], emptyMap()))
    }

    @Test fun `un filtre changé - vide il s'enlève, la pagination repart du début`() {
        val now = mapOf("niveau" to "moyen", "page" to "3", "page_inscrits" to "2")
        assertEquals(mapOf("niveau" to "facile"), AppsRules.withParam(now, "niveau", "facile"))
        assertEquals(emptyMap<String, String>(), AppsRules.withParam(now, "niveau", ""))
        assertEquals(emptyMap<String, String>(), AppsRules.cleared())
    }

    @Test fun `un lien - le même écran se relit, un écran de navigation remplace, un détail s'empile`() {
        val p = mapOf("niveau" to "moyen")
        assertEquals(Go.Same(mapOf("etat" to "x")), AppsRules.go(Href.Screen("sorties", mapOf("etat" to "x")), rando, "sorties", p))
        assertEquals(Go.Same(mapOf("niveau" to "moyen", "page" to "2")), AppsRules.go(Href.Screen("", mapOf("page" to "2")), rando, "sorties", p, keep = true))
        assertEquals(Go.Nav("accueil", emptyMap()), AppsRules.go(Href.Screen("accueil"), rando, "sorties", p))
        assertEquals(Go.Detail("sortie", mapOf("id" to "monts")), AppsRules.go(Href.Screen("sortie", mapOf("id" to "monts")), rando, "sorties", p))
        assertEquals(Go.Chat("Comment pailler ?"), AppsRules.go(Href.Chat("Comment pailler ?"), rando, "sorties", p))
        assertEquals(Go.Nowhere, AppsRules.go(null, rando, "sorties", p))
    }

    @Test fun `le dehors - http ou https seulement, ouvert à part`() {
        assertEquals(Go.Outside("https://fr.wikipedia.org/wiki/Basilic"), AppsRules.go(Href.Url("https://fr.wikipedia.org/wiki/Basilic"), rando, "x", emptyMap()))
        assertEquals(Go.Outside("HTTP://exemple.org"), AppsRules.go(Href.Url("HTTP://exemple.org"), rando, "x", emptyMap()))
        for (bad in listOf("javascript:alert(1)", "intent://x#Intent;end", "file:///sdcard/x", "content://x", "https://", "mailto:a@b.c")) {
            assertEquals(bad, Go.Nowhere, AppsRules.go(Href.Url(bad), rando, "x", emptyMap()))
        }
    }

    private val fields = listOf(
        ScreenField("nom", "text", "Nom", required = true),
        ScreenField("n", "int", "Combien"),
        ScreenField("poids", "number", "Poids", unit = "kg", group = "La récolte"),
        ScreenField("belle", "bool", "Belle", required = true, group = "La récolte"),
        ScreenField("liste", "lines", "Liste", group = "Pour finir"),
        ScreenField("jour", "date", "Le", default = JsonPrimitive("2026-11-28"), group = "Pour finir"),
    )

    @Test fun `un formulaire prérempli - ce que l'écran prépare, sinon le défaut`() {
        val initial = JsonObject(mapOf("nom" to JsonPrimitive("Tomates"), "belle" to JsonPrimitive(true), "liste" to JsonArray(listOf(JsonPrimitive("a"), JsonPrimitive("b")))))
        val args = JsonObject(mapOf("nom" to JsonPrimitive("autre"), "n" to JsonPrimitive(3)))
        assertEquals("Tomates", AppsRules.initialText(fields[0], initial, args))
        assertEquals("3", AppsRules.initialText(fields[1], initial, args))
        assertEquals("1", AppsRules.initialText(fields[3], initial))
        assertEquals("a\nb", AppsRules.initialText(fields[4], initial))
        assertEquals("2026-11-28", AppsRules.initialText(fields[5]))
        assertEquals("", AppsRules.initialText(fields[2]))
    }

    @Test fun `ce qu'un formulaire envoie - chaque champ selon son type, la virgule française comprise`() {
        val texts = mapOf("nom" to "Lait", "n" to "4", "poids" to "2,5", "belle" to "1", "liste" to "a\n\n b \n", "jour" to "2026-11-29")
        val args = JsonObject(mapOf("id" to JsonPrimitive(7)))
        val v = AppsRules.formValues(fields, texts, args)
        assertEquals(JsonPrimitive(7), v["id"])
        assertEquals(JsonPrimitive("Lait"), v["nom"])
        assertEquals(JsonPrimitive(4L), v["n"])
        assertEquals(JsonPrimitive(2.5), v["poids"])
        assertEquals(JsonPrimitive(true), v["belle"])
        assertEquals(JsonArray(listOf(JsonPrimitive("a"), JsonPrimitive("b"))), v["liste"])
        assertEquals(JsonPrimitive("2026-11-29"), v["jour"])
        // un nombre illisible part tel quel : le serveur dit pourquoi, sous le champ
        assertEquals(JsonPrimitive("beaucoup"), AppsRules.formValues(fields, texts + ("n" to "beaucoup"))["n"])
        assertEquals(JsonPrimitive(3L), AppsRules.formValues(fields, texts + ("poids" to "3,0"))["poids"])
        assertEquals(JsonPrimitive(false), AppsRules.formValues(fields, texts - "belle")["belle"])
    }

    @Test fun `ce qu'un geste fixe ne se redemande pas et part tel quel`() {
        // « S'inscrire » sur une sortie : le bouton fixe la sortie, le formulaire ne demande que le reste
        val args = JsonObject(mapOf("nom" to JsonPrimitive("Monts"), "n" to JsonNull))
        val shown = AppsRules.asked(fields, args)
        assertEquals(listOf("n", "poids", "belle", "liste", "jour"), shown.map { it.key })
        val v = AppsRules.formValues(shown, mapOf("n" to "2"), args)
        assertEquals(JsonPrimitive("Monts"), v["nom"]) // jamais réécrit par un champ
        assertEquals(JsonPrimitive(2L), v["n"])
    }

    @Test fun `un champ requis vide manque, un vrai-faux jamais - les groupes ont leur intertitre une fois`() {
        assertEquals(setOf("nom"), AppsRules.missing(fields, mapOf("nom" to "  ")))
        assertEquals(emptySet<String>(), AppsRules.missing(fields, mapOf("nom" to "x")))
        assertEquals(listOf("", "", "La récolte", "", "Pour finir", ""), AppsRules.grouped(fields).map { it.first })
        assertTrue(AppsRules.segmented(ScreenField("n", "select", choices = List(4) { "$it" to "$it" })))
        assertFalse(AppsRules.segmented(ScreenField("n", "select", choices = List(5) { "$it" to "$it" })))
        assertEquals("29/11/2026", AppsRules.dayShown("2026-11-29"))
        assertEquals("", AppsRules.dayShown(""))
    }

    @Test fun `une table de plus de quatre colonnes devient une fiche par ligne`() {
        val cols = listOf("Nom", "Niveau", "Ville", "Cotisation", "Depuis").map { TableColumn(it, it) }
        assertTrue(AppsRules.asFiches(cols))
        assertFalse(AppsRules.asFiches(cols.take(4)))
        val badge = KitBadge("Facile", tint = Tint(tone = "ok"))
        val row = TableRow(listOf(Cell.Link("Julien Roux", Href.Screen("adherent")), Cell.Badge(badge), Cell.Plain("Lille"), Cell.Badge(KitBadge("à jour")), Cell.Number(Scalar("2015", 2015.0))), Tint(tone = "danger"))
        val f = AppsRules.fiche(cols, row)
        assertEquals(Cell.Link("Julien Roux", Href.Screen("adherent")), f.title)
        assertEquals(listOf(badge, KitBadge("à jour")), f.badges)
        assertEquals(listOf("Ville" to Cell.Plain("Lille"), "Depuis" to Cell.Number(Scalar("2015", 2015.0))), f.pairs)
        assertEquals(Tint(tone = "danger"), f.tint)
        // une ligne plus courte que ses colonnes : des cases vides, rien ne lève
        assertEquals(Cell.Empty, AppsRules.fiche(cols, TableRow(listOf(Cell.Plain("x")))).pairs.last().second)
    }

    @Test fun `les colonnes se replient selon la place - une sur un téléphone, deux tuiles de chiffres, deux images`() {
        assertEquals(1, AppsRules.gridColumns(3, "md", 390))
        assertEquals(2, AppsRules.gridColumns(0, "sm", 390))
        assertEquals(1, AppsRules.gridColumns(0, "lg", 390))
        assertEquals(2, AppsRules.gridColumns(4, "md", 900))
        assertEquals(4, AppsRules.gridColumns(4, "md", 1200))
        assertEquals(2, AppsRules.statColumns(0, 4, 390))
        assertEquals(1, AppsRules.statColumns(1, 4, 390))
        assertEquals(2, AppsRules.galleryColumns(4, "md", 390))
        assertEquals(1, AppsRules.cardColumns("md", 390))
        assertEquals(1, AppsRules.factColumns(2, 390))
        assertTrue(AppsRules.splitStacked(390))
        assertFalse(AppsRules.splitStacked(1200))
    }

    @Test fun `la pagination - rien sur une page, « 13–24 sur 86 » ensuite`() {
        assertNull(AppsRules.pages(Pagination(1, 12, 12)))
        val p = Pagination(2, 86, 12, "page_inscrits")
        assertEquals(8L, AppsRules.pages(p))
        assertEquals("13–24 sur 86", AppsRules.pageSpan(p))
        assertEquals("page_inscrits", AppsRules.pageParam(p))
        assertEquals("page", AppsRules.pageParam(Pagination(1, 86, 12)))
        assertEquals("85–86 sur 86", AppsRules.pageSpan(Pagination(8, 86, 12)))
    }

    @Test fun `une image - seulement une adresse de ce serveur sous apps, jamais un tiers`() {
        val src = "/api/moi/apps/vitrine/image?u=https%3A%2F%2Fpicsum.photos%2Fseed%2Ftomates%2F640%2F400&s=c2lnbmF0dXJl"
        assertEquals("/apps/vitrine/image" to mapOf("u" to "https://picsum.photos/seed/tomates/640/400", "s" to "c2lnbmF0dXJl"), AppsRules.imagePath(src))
        // « .. » dans l'adresse de l'image (sa requête) n'est pas un chemin qui remonte : elle se charge
        val dots = "/api/moi/apps/vitrine/image?u=https%3A%2F%2Fcdn.exemple.org%2Fa%2F..%2Fx..png&s=c2ln"
        assertEquals("/apps/vitrine/image" to mapOf("u" to "https://cdn.exemple.org/a/../x..png", "s" to "c2ln"), AppsRules.imagePath(dots))
        assertNull(AppsRules.imagePath("/api/moi/apps/../moi/image?u=x&s=y"))
        for (bad in listOf(
            "https://picsum.photos/seed/x/640/400", "//evil.example/api/moi/apps/x/image", "/api/moi/apps/../mail/frame?x=1",
            "/api/moi/mail/frame?ref=1", "/api/moi/apps/", "javascript:alert(1)", "/api/moi/apps/x/image?u=%ZZ",
        )) {
            assertNull(bad, AppsRules.imagePath(bad))
        }
    }

    @Test fun `ce que la liste dit d'une app - en panne, éteinte, de qui, son projet`() {
        val mine = AppItem(name = "a", mine = true, project = AppProject(4, "Maison"))
        assertEquals(AppFoot.Project("Maison"), AppsRules.foot(mine))
        assertEquals(AppFoot.Broken(repairing = true), AppsRules.foot(mine.copy(state = AppStates.BROKEN)))
        assertEquals(AppFoot.Broken(repairing = false), AppsRules.foot(mine.copy(state = AppStates.BROKEN, project = null)))
        assertEquals(AppFoot.Off, AppsRules.foot(mine.copy(state = AppStates.DISABLED)))
        assertEquals(AppFoot.Held, AppsRules.foot(mine.copy(state = AppStates.HELD)))
        assertEquals(AppFoot.Shared("Léa", act = false), AppsRules.foot(AppItem(name = "b", owner = "Léa")))
        assertEquals(AppFoot.Nothing, AppsRules.foot(mine.copy(project = null)))
    }

    @Test fun `chercher une app - par son nom ou ce qu'elle fait, sans accents ni casse`() {
        val items = listOf(AppItem(name = "a", title = "Météo du jardin"), AppItem(name = "b", title = "Courses", description = "La liste de la maison"))
        assertEquals(listOf("a"), AppsRules.search(items, "METEO").map { it.name })
        assertEquals(listOf("b"), AppsRules.search(items, "maison").map { it.name })
        assertEquals(items, AppsRules.search(items, "  "))
    }

    @Test fun `le direct - une app nommée relit son écran, sans clé la liste`() {
        val named = LiveSignal.of(Topics.APPS to setOf("liste"))
        assertTrue(AppsLive.screenShows("liste", named))
        assertFalse(AppsLive.screenShows("courses", named))
        assertFalse(AppsLive.listShows(named))
        val all = LiveSignal.of(Topics.APPS to null)
        assertTrue(AppsLive.listShows(all))
        assertTrue(AppsLive.screenShows("courses", all))
        assertTrue(AppsLive.listShows(LiveSignal.RESYNC))
        assertFalse(AppsLive.screenShows("liste", LiveSignal.of(Topics.PROJECTS to null)))
    }
}
