package fr.qwartz.mika.data.moi.apps

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.data.auth.Credentials
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.net.ServerBase
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit

/**
 * Les apps sur l'API par personne (`protocole-moi/apps.md`, § 15) : les exemples du protocole lus tels quels, ce que
 * chaque appel demande (l'écran et ses paramètres dans l'adresse), le corps d'un geste sous le jeton avec sa clé
 * d'envoi (`values`, `params`, `confirmer`), un refus champ par champ, et l'adresse d'une image — de ce serveur seulement.
 */
class AppsApiTest {
    private val server = MockWebServer()
    private val client = OkHttpClient.Builder().connectTimeout(2, TimeUnit.SECONDS).readTimeout(2, TimeUnit.SECONDS).build()
    private lateinit var api: AppsApi

    @Before fun start() {
        server.start()
        val base = (ServerBase.parse(server.url("/").toString()) as ServerBase.Parsed.Ok).base
        api = AppsApi(MoiApi(client, { Credentials(base, "mw_secret") }, {}, Dispatchers.IO))
    }

    @After fun stop() = server.close()

    private fun ok(body: String) = server.enqueue(MockResponse.Builder().body(body).build())

    @Test fun `l'exemple de la liste se lit tel quel`() = runBlocking {
        ok(
            """{"items": [{"name": "courses", "title": "Courses", "description": "…", "icon": "cart", "color": "green",
                "nav": "tabs", "first": "liste", "screens": [{"key": "liste", "label": "Liste", "icon": "list-check"},
                {"key": "recette", "label": "Recette", "parent": "liste"}], "mine": true, "owner": "",
                "project": {"id": 12, "title": "Maison"}, "can": {"act": true}, "state": "ok", "why": "", "version": 4}]}""",
        )
        val a = (api.list() as MoiApi.Result.Ok).value.items.single()
        assertEquals("/api/moi/apps", server.takeRequest().url.encodedPath)
        assertEquals("courses", a.name)
        assertEquals("green", a.color)
        assertEquals(AppProject(12, "Maison"), a.project)
        assertTrue(a.can.act && a.mine && a.running)
        assertEquals(listOf(false, true), a.screens.map { it.detail })
        assertEquals("list-check", a.screen("liste")!!.icon)
    }

    @Test fun `l'exemple d'un écran se lit, ses paramètres partent dans l'adresse`() = runBlocking {
        ok(
            """{"app": "courses", "screen": "liste", "page": {"ui": 1, "subtitle": "12 à prendre", "actions": [], "blocks": []},
               "params": [{"key": "rayon", "label": "Rayon", "kind": "select", "choices": [["Frais", "Frais"]], "default": "",
                           "value": "Frais"}],
               "actions": {"ajouter": {"key": "ajouter", "label": "Ajouter", "icon": "plus", "submit": "Ajouter",
                                       "fields": [{"key": "nom", "type": "text", "label": "Article", "required": true}]}},
               "notes": [], "can": {"act": true}}""",
        )
        val s = (api.screen("courses", "liste", mapOf("rayon" to "Frais", "page" to "2", "vide" to "")) as MoiApi.Result.Ok).value
        val url = server.takeRequest().url
        assertEquals("/api/moi/apps/courses/liste", url.encodedPath)
        assertEquals("Frais", url.queryParameter("rayon"))
        assertEquals("2", url.queryParameter("page"))
        assertNull(url.queryParameter("vide"))
        assertEquals("12 à prendre", s.page.subtitle)
        assertEquals(listOf("Frais" to "Frais"), s.params.single().choices)
        assertEquals("Frais", s.params.single().value)
        assertEquals(ScreenField("nom", "text", "Article", required = true), s.actions.getValue("ajouter").fields.single())
        assertTrue(s.canAct)
    }

    @Test fun `un geste - son corps sous le jeton, sa clé d'envoi, l'écran relu`() = runBlocking {
        ok("""{"ok": true, "message": "Lait par adrien", "tone": "", "deduped": false, "go": null,
               "screen": {"app": "courses", "screen": "liste", "page": {"ui": 1, "blocks": [{"type": "text", "text": "Lait"}]}, "can": {"act": true}}}""")
        val done = (
            api.act("courses", "liste", "ajouter", mapOf("nom" to JsonPrimitive("Lait"), "n" to JsonPrimitive(2)), mapOf("tri" to "date"), confirm = false, key = "cle-1")
                as MoiApi.Result.Ok
            ).value
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/api/moi/apps/courses/liste/ajouter", req.url.encodedPath)
        assertEquals("cle-1", req.headers["Idempotency-Key"])
        assertEquals("Bearer mw_secret", req.headers["Authorization"])
        assertNull(req.headers["Origin"])
        val body = MikaJson.parseToJsonElement(req.body!!.utf8()).jsonObject
        assertEquals(JsonObject(mapOf("nom" to JsonPrimitive("Lait"), "n" to JsonPrimitive(2))), body["values"])
        assertEquals(JsonObject(mapOf("tri" to JsonPrimitive("date"))), body["params"])
        assertFalse("confirmer" in body)
        assertEquals("Lait par adrien", done.message)
        assertEquals(Block.Text("Lait"), done.screen!!.page.blocks.single())
    }

    @Test fun `une action à confirmer porte « confirmer » - l'app peut envoyer ailleurs`() = runBlocking {
        ok("""{"ok": true, "message": "vidé", "tone": "", "deduped": false, "go": {"screen": "article", "params": {"nom": "rien"}}, "screen": null}""")
        val done = (api.act("liste", "liste", "vider", emptyMap(), emptyMap(), confirm = true, key = "k") as MoiApi.Result.Ok).value
        val body = MikaJson.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
        assertEquals(JsonPrimitive(true), body["confirmer"])
        assertEquals(Href.Screen("article", mapOf("nom" to "rien")), done.go)
        assertNull(done.screen)
    }

    @Test fun `un refus champ par champ, une confirmation manquante, une lecture seule`() = runBlocking {
        server.enqueue(MockResponse.Builder().code(400).body("""{"error": "Un champ est refusé.", "fields": {"nom": "valeur requise"}}""").build())
        val refused = api.act("liste", "liste", "ajouter", mapOf("nom" to JsonPrimitive("")), emptyMap(), false, "a") as MoiApi.Result.Failed
        assertEquals(400, refused.error.code)
        assertEquals(mapOf("nom" to "valeur requise"), refused.error.fields)
        server.enqueue(MockResponse.Builder().code(400).body("""{"error": "Confirme d'abord.", "fields": {"confirmer": "à confirmer"}}""").build())
        val unconfirmed = api.act("liste", "liste", "vider", emptyMap(), emptyMap(), false, "b") as MoiApi.Result.Failed
        assertTrue("confirmer" in unconfirmed.error.fields)
        server.enqueue(MockResponse.Builder().code(403).body("""{"error": "Cette app ne t'est ouverte qu'en lecture : ce geste reste à son propriétaire."}""").build())
        val read = api.act("liste", "liste", "vider", emptyMap(), emptyMap(), false, "c") as MoiApi.Result.Failed
        assertTrue(read.error.message.startsWith("Cette app ne t'est ouverte qu'en lecture"))
    }

    @Test fun `une liste de textes part en liste`() = runBlocking {
        ok("""{"ok": true, "message": ""}""")
        api.act("a", "b", "c", mapOf("lignes" to JsonArray(listOf(JsonPrimitive("x")))), emptyMap(), false, "k")
        val body = MikaJson.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
        assertEquals(JsonArray(listOf(JsonPrimitive("x"))), body["values"]!!.jsonObject["lignes"])
    }

    @Test fun `une image - l'adresse signée de ce serveur, sa requête refaite à l'identique - un tiers, rien`() {
        val src = "/api/moi/apps/vitrine/image?u=https%3A%2F%2Fpicsum.photos%2Fseed%2Ftomates%2F640%2F400&s=c2lnbmF0dXJl"
        val url = api.image(src)!!
        assertEquals(server.url("/").host, url.host)
        assertEquals(server.url("/").port, url.port)
        assertEquals("/api/moi/apps/vitrine/image", url.encodedPath)
        assertEquals("https://picsum.photos/seed/tomates/640/400", url.queryParameter("u"))
        assertEquals("c2lnbmF0dXJl", url.queryParameter("s"))
        assertNull(api.image("https://picsum.photos/seed/tomates/640/400"))
        assertNull(api.image("/api/moi/mail/frame?ref=x"))
    }
}
