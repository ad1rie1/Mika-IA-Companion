package fr.qwartz.mika.ui.apps

import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.apps.AppItem
import fr.qwartz.mika.data.moi.apps.AppScreen
import fr.qwartz.mika.data.moi.apps.Block
import fr.qwartz.mika.data.moi.apps.Check
import fr.qwartz.mika.data.moi.apps.GestureDone
import fr.qwartz.mika.data.moi.apps.Href
import fr.qwartz.mika.data.moi.apps.KitPage
import fr.qwartz.mika.data.moi.apps.ScreenAction
import fr.qwartz.mika.data.moi.apps.ScreenField
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.mail.MainDispatcherRule
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/**
 * Les écrans Apps contre une fausse API : un écran se lit avec ses paramètres, une recherche part après la pause de
 * frappe, un geste ne part qu'une fois et rend l'écran relu (ou l'écran où l'app envoie), un refus champ par champ va à
 * son formulaire, une coupure garde la clé d'envoi, une relecture en panne garde ce qui était montré, le direct relit
 * l'écran de l'app nommée seulement, et la liste des apps quand le sujet vient sans clé.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class AppsModelTest {
    @get:Rule val main = MainDispatcherRule()

    private val api = FakeAppsApi()

    private val actions = mapOf(
        "ajouter" to ScreenAction("ajouter", "Ajouter", fields = listOf(ScreenField("nom", required = true))),
        "cocher" to ScreenAction("cocher", "Cocher", fields = listOf(ScreenField("id", "int"), ScreenField("on", "bool"))),
    )
    private var items = listOf("Pain")

    private fun page(): AppScreen = AppScreen(
        "liste", "liste", KitPage(blocks = listOf(Block.ListBlock(items.map { fr.qwartz.mika.data.moi.apps.RowItem(it) }))), actions = actions, canAct = true,
    )

    private val model by lazy {
        api.render = { _, _ -> MoiApi.Result.Ok(page()) }
        main.model { AppScreenModel(AppsDeps(api), "liste", "liste", mapOf("tri" to "nom")) }
    }
    private val catalog by lazy { main.model { AppsCatalogModel(AppsDeps(api)) } }

    private suspend fun <T> Flow<T>.next(): T? = withTimeoutOrNull(200) { first() }

    private fun titles(): List<String> = ((model.shown as Load.Ready).value.page.blocks.single() as Block.ListBlock).items.map { it.title }

    @Test fun `un écran se lit avec les paramètres qui l'ouvrent, puis se relit sans repasser en chargement`() = runTest {
        model.resume()
        advanceUntilIdle()
        assertEquals(listOf("screen:liste:tri=nom"), api.calls)
        assertEquals(listOf("Pain"), titles())
        api.hold("screen")
        model.resume()
        assertTrue(model.shown is Load.Ready)
        api.release("screen")
        advanceUntilIdle()
        assertEquals(2, api.calls.size)
    }

    @Test fun `une recherche part après la pause de frappe, la dernière seulement - un choix part tout de suite`() = runTest {
        model.resume()
        advanceUntilIdle()
        api.calls.clear()
        model.filter("q", "p", typed = true)
        model.filter("q", "pa", typed = true)
        advanceTimeBy(AppScreenModel.SEARCH_PAUSE_MS - 10)
        assertTrue(api.calls.isEmpty())
        advanceUntilIdle()
        assertEquals(listOf("screen:liste:tri=nom&q=pa"), api.calls)
        model.open(model.params + ("page" to "3"))
        advanceUntilIdle()
        model.filter("tri", "date", typed = false)
        advanceUntilIdle()
        // un filtre changé : la pagination repart du début
        assertEquals("screen:liste:tri=date&q=pa", api.calls.last())
        model.clear()
        advanceUntilIdle()
        assertEquals("screen:liste:", api.calls.last())
    }

    @Test fun `un geste ne part qu'une fois sur un double appui, et rend l'écran relu`() = runTest {
        model.resume()
        advanceUntilIdle()
        api.hold("act")
        api.gesture = { _, values, _ ->
            items = items + (values["nom"] as JsonPrimitive).content
            MoiApi.Result.Ok(GestureDone(message = "Lait ajouté.", screen = page()))
        }
        val before = model.version
        model.act("ajouter", mapOf("nom" to JsonPrimitive("Lait")))
        model.act("ajouter", mapOf("nom" to JsonPrimitive("Lait")))
        assertTrue("ajouter" in model.busy)
        api.release("act")
        advanceUntilIdle()
        assertEquals(1, api.calls.count { it == "act:ajouter" })
        assertEquals(listOf("Pain", "Lait"), titles())
        assertTrue(model.version > before)
        assertFalse("ajouter" in model.busy)
        assertEquals(AppsNotice("Lait ajouté."), model.said.next())
        // l'écran relu est venu avec le geste : aucune lecture de plus
        assertEquals(1, api.calls.count { it.startsWith("screen:") })
    }

    @Test fun `l'app envoie ailleurs après un geste - l'écran ne se relit pas ici`() = runTest {
        model.resume()
        advanceUntilIdle()
        api.gesture = { _, _, confirm -> MoiApi.Result.Ok(GestureDone(message = "", go = Href.Screen("article", mapOf("nom" to "rien")))).also { assertTrue(confirm) } }
        var closed = false
        model.act("vider", emptyMap(), confirm = true, done = { closed = true })
        advanceUntilIdle()
        assertTrue(closed)
        assertEquals(Href.Screen("article", mapOf("nom" to "rien")), model.went.next()?.go)
        assertNull(model.said.next())
    }

    @Test fun `un refus champ par champ va à son formulaire - un autre se dit, et l'écran revient à ce que le serveur dit`() = runTest {
        model.resume()
        advanceUntilIdle()
        api.gesture = { _, _, _ -> MoiApi.Result.Failed(MoiError(400, "Un champ est refusé.", mapOf("nom" to "valeur requise"))) }
        var refused: MoiError? = null
        model.act("ajouter", mapOf("nom" to JsonPrimitive("")), refused = { refused = it })
        advanceUntilIdle()
        assertEquals(mapOf("nom" to "valeur requise"), refused?.fields)
        assertNull(model.said.next())
        api.gesture = { _, _, _ -> MoiApi.Result.Failed(MoiError(409, "Cette app ne tourne pas en ce moment : elle est arrêtée.")) }
        val reads = api.calls.count { it.startsWith("screen:") }
        model.act("ajouter", mapOf("nom" to JsonPrimitive("x")))
        advanceUntilIdle()
        assertEquals(AppsNotice("Cette app ne tourne pas en ce moment : elle est arrêtée.", danger = true), model.said.next())
        assertTrue(api.calls.count { it.startsWith("screen:") } > reads)
    }

    @Test fun `une coupure garde la clé d'envoi du même geste - une réponse en donne une neuve`() = runTest {
        model.resume()
        advanceUntilIdle()
        api.gesture = { _, _, _ -> MoiApi.Result.Failed(MoiError(0, MoiError.NETWORK)) }
        model.act("ajouter", mapOf("nom" to JsonPrimitive("Lait")))
        advanceUntilIdle()
        api.gesture = { _, _, _ -> MoiApi.Result.Ok(GestureDone()) }
        model.act("ajouter", mapOf("nom" to JsonPrimitive("Lait")))
        advanceUntilIdle()
        model.act("ajouter", mapOf("nom" to JsonPrimitive("Lait")))
        advanceUntilIdle()
        assertEquals(api.keys[0], api.keys[1])
        assertTrue(api.keys[2] != api.keys[1])
    }

    @Test fun `une case envoie son nouvel état si l'action le déclare`() = runTest {
        model.resume()
        advanceUntilIdle()
        var sent: Map<String, kotlinx.serialization.json.JsonElement>? = null
        api.gesture = { _, values, _ -> sent = values; MoiApi.Result.Ok(GestureDone()) }
        model.check(Check("cocher", JsonObject(mapOf("id" to JsonPrimitive(2)))), on = true)
        advanceUntilIdle()
        assertEquals(mapOf("id" to JsonPrimitive(2), "on" to JsonPrimitive(true)), sent)
        // une case sans action (lecture seule) ne fait rien
        model.check(Check("", JsonObject(emptyMap()), false), on = true)
        advanceUntilIdle()
        assertEquals(1, api.calls.count { it.startsWith("act:") })
    }

    @Test fun `le direct relit l'écran de l'app nommée seulement - une relecture en panne garde ce qui était montré`() = runTest {
        model.resume()
        advanceUntilIdle()
        api.calls.clear()
        model.onLive(LiveSignal.of(Topics.APPS to setOf("courses")))
        assertTrue(api.calls.isEmpty())
        model.onLive(LiveSignal.of(Topics.PROJECTS to null))
        assertTrue(api.calls.isEmpty())
        items = listOf("Pain", "Œufs")
        model.onLive(LiveSignal.of(Topics.APPS to setOf("liste")))
        assertEquals(listOf("Pain", "Œufs"), titles())
        api.render = { _, _ -> MoiApi.Result.Failed(MoiError(0, MoiError.NETWORK)) }
        model.onLive(LiveSignal.RESYNC)
        assertEquals(listOf("Pain", "Œufs"), titles())
    }

    @Test fun `la liste des apps - le direct sans clé la relit, une app nommée non - une panne garde ce qui était montré`() = runTest {
        api.apps = listOf(AppItem(name = "liste", title = "Liste"))
        catalog.resume()
        advanceUntilIdle()
        assertEquals("Liste", catalog.item("liste")?.title)
        api.calls.clear()
        catalog.onLive(LiveSignal.of(Topics.APPS to setOf("liste")))
        assertTrue(api.calls.isEmpty())
        api.apps = emptyList()
        catalog.onLive(LiveSignal.of(Topics.APPS to null))
        assertNull(catalog.item("liste"))
        api.apps = listOf(AppItem(name = "b"))
        catalog.refresh()
        advanceUntilIdle()
        api.listFail = MoiError(0, MoiError.NETWORK)
        catalog.refresh()
        advanceUntilIdle()
        assertEquals("b", (catalog.listing as Load.Ready).value.single().name)
    }
}
