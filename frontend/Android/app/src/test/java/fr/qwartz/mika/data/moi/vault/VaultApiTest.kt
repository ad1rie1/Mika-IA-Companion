package fr.qwartz.mika.data.moi.vault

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
import kotlinx.serialization.json.jsonPrimitive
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
 * Le Coffre sur l'API par personne (`protocole-moi/coffre.md`, § 16) : les formes telles que `api/shapes.py` les écrit
 * (aucune valeur dans un `GET`), ce que chaque lecture demande, les ouvertures en `POST` sous le jeton (la part, l'action,
 * un champ ou une version en texte), les écritures et leur clé d'envoi, l'import en deux envois `multipart`, un refus en
 * mots ; et qu'une valeur ouverte ne se dit jamais par son `toString`.
 */
class VaultApiTest {
    private val server = MockWebServer()
    private val client = OkHttpClient.Builder().connectTimeout(2, TimeUnit.SECONDS).readTimeout(2, TimeUnit.SECONDS).build()
    private lateinit var api: VaultApi

    @Before fun start() {
        server.start()
        val base = (ServerBase.parse(server.url("/").toString()) as ServerBase.Parsed.Ok).base
        api = VaultApi(MoiApi(client, { Credentials(base, "mw_secret") }, {}, Dispatchers.IO))
    }

    @After fun stop() = server.close()

    private fun ok(body: String) = server.enqueue(MockResponse.Builder().body(body).build())

    private fun bodyOf(): JsonObject = MikaJson.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject

    @Test fun `le résumé se lit tel que le serveur l'écrit`() = runBlocking {
        ok(
            """{"plugged": true,
               "categories": [{"id": 2, "name": "Famille", "icon": "heart", "color": "orange", "level": "connait",
                               "level_label": "Le connaît", "position": 1, "count": 3,
                               "shares": [{"id": 5, "person": "user_2", "name": "Léa Moreau", "level": "utiliser",
                                           "level_label": "Utiliser", "category": {"id": 2, "name": "Famille"}, "created": 1}]}],
               "counts": {"all": 20, "favorites": 3, "uncategorized": 0, "received": 2, "sharing": 4, "review": 5},
               "health": {"faible": 1, "reutilise": 2, "ancien": 3, "2fa": 1, "doublon": 0},
               "levels": [{"code": "invisible", "label": "Invisible"}], "share_levels": [], "kinds": [],
               "sources": [{"code": "keepass", "label": "KeePass"}], "keepass": true,
               "generator": {"kinds": ["caracteres", "phrase"], "length": [8, 64], "words": [3, 10]},
               "hide_after_s": 30, "card_hours": 24, "reveals_per_h": 20, "secure": false, "history_days": 365}""",
        )
        val s = (api.summary() as MoiApi.Result.Ok).value
        assertEquals("le serveur dit d'avance si ce transport peut porter une valeur", false, s.secure)
        assertEquals(365, s.historyDays)
        assertEquals("/api/moi/coffre", server.takeRequest().url.encodedPath)
        assertEquals("Famille", s.categories.single().name)
        assertEquals("Léa Moreau", s.categories.single().shares.single().name)
        assertEquals(20, s.counts.all)
        assertEquals(2, s.health["reutilise"])
        assertTrue(s.keepass)
        assertEquals(listOf(8, 64), s.generator.length)
        assertEquals(30, s.hideAfterS)
        assertEquals(24, s.cardHours)
        assertEquals("un serveur qui ne le dit pas : on ne sait pas", null, VaultSummary().secure)
    }

    @Test fun `une vue demande sa vue, sa catégorie, sa recherche, son tri et sa page`() = runBlocking {
        ok("""{"view": "categorie", "items": [], "total": 0, "offset": 0, "limit": 200, "more": false}""")
        api.entries(EntriesQuery(VaultViews.CATEGORY, category = 7, q = "  edf ", sort = VaultViews.SORT_CHANGED, offset = 200))
        val url = server.takeRequest().url
        assertEquals("/api/moi/coffre/entrees", url.encodedPath)
        assertEquals("categorie", url.queryParameter("vue"))
        assertEquals("7", url.queryParameter("categorie"))
        assertEquals("edf", url.queryParameter("q"))
        assertEquals("change", url.queryParameter("tri"))
        assertEquals("200", url.queryParameter("offset"))
        assertEquals("200", url.queryParameter("limit"))

        // par défaut : ni catégorie, ni recherche, ni tri, ni décalage
        ok("""{"items": []}""")
        api.entries(EntriesQuery())
        val bare = server.takeRequest().url
        assertEquals("tout", bare.queryParameter("vue"))
        assertNull(bare.queryParameter("categorie"))
        assertNull(bare.queryParameter("q"))
        assertNull(bare.queryParameter("tri"))
        assertNull(bare.queryParameter("offset"))
    }

    @Test fun `une fiche se lit sans aucune valeur, ses champs, ses versions, ce qu'on peut en faire`() = runBlocking {
        ok(
            """{"id": 4, "key": "edf", "kind": "login", "kind_label": "Identifiant", "name": "EDF", "category": 1,
               "category_name": "Personnel", "category_icon": "user", "category_color": "indigo",
               "login": "compte@outlook.example", "sites": ["edf.fr", "*.edf.fr"], "has_totp": false, "has_secret": true,
               "has_notes": true, "favorite": true, "level": "seule", "level_label": "S'en sert seule", "level_own": "seule",
               "strength": "forte", "created": 1, "updated": 2, "changed": 3, "revision": 4, "versions": 3,
               "health": ["reutilise"], "twin": null, "mine": true, "access": "proprietaire", "shared": false,
               "owner": "", "owner_name": "", "card": null,
               "fields": [{"id": 9, "name": "N° de client", "sealed": false, "value": "6012 345 678"},
                          {"id": 10, "name": "Code confidentiel", "sealed": true, "value": ""}],
               "versions_list": [{"id": 31, "number": 2, "set_at": 5, "replaced_at": 6}],
               "reused_with": [{"id": 8, "name": "Fnac"}],
               "can": {"reveal": true, "notes": true, "code": false, "edit": true, "delete": true, "favorite": true,
                       "move": true, "level": true, "share": true, "card": true, "versions": true, "restore": true,
                       "history": true, "quit": false},
               "counts": {"shares": 1, "history": 9}}""",
        )
        val x = (api.entry(4) as MoiApi.Result.Ok).value
        assertEquals("/api/moi/coffre/entrees/4", server.takeRequest().url.encodedPath)
        assertEquals("EDF", x.name)
        assertEquals(listOf("edf.fr", "*.edf.fr"), x.sites)
        assertEquals("6012 345 678", x.fields[0].value)
        assertTrue(x.fields[1].sealed)
        assertEquals("", x.fields[1].value)
        assertEquals(31, x.versionsList.single().id)
        assertEquals("Fnac", x.reusedWith.single().name)
        assertTrue(x.can.share && !x.can.quit)
        assertEquals(TabCounts(1, 9), x.counts)
    }

    @Test fun `les partages, l'historique et une carte se lisent`() = runBlocking {
        ok(
            """{"mine": true, "owner": null, "level": "proprietaire", "level_label": "", "received": [],
               "shares": [{"id": 5, "person": "user_2", "name": "Léa Moreau", "level": "utiliser", "level_label": "Utiliser",
                           "category": {"id": 2, "name": "Famille"}, "created": 1}],
               "cards": [{"ref": "c3", "id": 3, "entry": 4, "entry_name": "Wi-Fi", "person": "user_3", "name": "Julien Roux",
                          "expires": 99, "created": 1, "code": false}],
               "links": [{"id": 1, "kind": "app", "name": "Relevés EDF", "created": 1, "uses": 12, "used": 7}]}""",
        )
        val s = (api.shares(4) as MoiApi.Result.Ok).value
        assertEquals("/api/moi/coffre/entrees/4/partages", server.takeRequest().url.encodedPath)
        assertEquals("Famille", s.shares.single().category?.name)
        assertEquals("c3", s.cards.single().ref)
        assertEquals(12, s.links.single().uses)

        ok("""{"items": [{"id": 1, "at": 5, "who": "elle", "who_kind": "elle", "who_name": "", "via": "app:releves",
                         "app": "releves", "action": "envoyee", "host": "edf.fr", "outcome": "ok", "detail": "",
                         "group": "elle", "about": ""}], "total": 1, "offset": 0, "limit": 50, "more": false}""")
        val h = (api.history(4, "elle") as MoiApi.Result.Ok).value
        val url = server.takeRequest().url
        assertEquals("/api/moi/coffre/entrees/4/historique", url.encodedPath)
        assertEquals("elle", url.queryParameter("filtre"))
        assertEquals("envoyee", h.items.single().action)

        ok("""{"id": 4, "name": "Wi-Fi maison", "kind": "login", "login": "Freebox-3F2A", "mine": false, "access": "carte",
               "owner": "user_1", "owner_name": "Adrien Moreau", "card": {"ref": "c3", "expires": 99, "code": false},
               "ref": "c3", "fields": [], "can": {"reveal": true, "code": false, "history": false}}""")
        val c = (api.card("c3") as MoiApi.Result.Ok).value
        assertEquals("/api/moi/coffre/cartes/c3", server.takeRequest().url.encodedPath)
        assertEquals(VaultAccess.CARD, c.access)
        assertEquals("c3", c.card?.ref)
        assertFalse(c.can.history)
    }

    @Test fun `ouvrir est un POST sous le jeton, la part et l'action dans le corps, un champ ou une version en texte`() = runBlocking {
        ok("""{"value": "s3cr3t!", "hide_after_s": 30}""")
        val got = (api.reveal(4, OpenPart.Secret, OpenActions.REVEALED) as MoiApi.Result.Ok).value
        assertEquals("s3cr3t!", got.value)
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/api/moi/coffre/entrees/4/reveler", req.url.encodedPath)
        assertEquals("Bearer mw_secret", req.headers["Authorization"])
        assertNull("jamais d'Origin, jamais de CSRF", req.headers["Origin"])
        val body = MikaJson.parseToJsonElement(req.body!!.utf8()).jsonObject
        assertEquals("secret", body["part"]!!.jsonPrimitive.content)
        assertEquals("revelee", body["action"]!!.jsonPrimitive.content)

        ok("""{"value": "1234", "hide_after_s": 30}""")
        api.reveal(4, OpenPart.field(10), OpenActions.COPIED)
        val field = bodyOf()
        assertEquals("field", field["part"]!!.jsonPrimitive.content)
        assertEquals("10", field["field"]!!.jsonPrimitive.content)
        assertEquals("copiee", field["action"]!!.jsonPrimitive.content)

        ok("""{"value": "ancien", "hide_after_s": 30}""")
        api.reveal(4, OpenPart.version(31), OpenActions.REVEALED)
        assertEquals("31", bodyOf()["version"]!!.jsonPrimitive.content)

        ok("""{"code": "482913", "remaining": 17, "period": 30}""")
        val code = (api.code(4) as MoiApi.Result.Ok).value
        assertEquals("/api/moi/coffre/entrees/4/code", server.takeRequest().url.encodedPath)
        assertEquals(17, code.remaining)

        ok("""{"value": "wifi-pass", "hide_after_s": 30}""")
        api.revealCard("c3", OpenPart.Secret, OpenActions.REVEALED)
        assertEquals("/api/moi/coffre/cartes/c3/reveler", server.takeRequest().url.encodedPath)

        ok("""{"code": "000111", "remaining": 3, "period": 30}""")
        api.cardCode("e17")
        assertEquals("/api/moi/coffre/cartes/e17/code", server.takeRequest().url.encodedPath)
    }

    @Test fun `une valeur ouverte ne se dit pas par son toString`() {
        assertFalse(OpenedValue("s3cr3t!", 30).toString().contains("s3cr3t"))
        assertFalse(TotpCode("482913", 17, 30).toString().contains("482913"))
        assertFalse(Generated("tirée-au-sort", "forte").toString().contains("tirée"))
        assertFalse(FieldRow(1, "PIN", "9876", true).toString().contains("9876"))
        assertFalse(EntryForm(secret = "motdepasse", notes = "note", totp = "JBSW").toString().let { "motdepasse" in it || "JBSW" in it })
    }

    @Test fun `le générateur demande sa recette en paramètres`() = runBlocking {
        ok("""{"value": "abc", "strength": "forte"}""")
        api.generate(Recipe(length = 24, symbols = false))
        val url = server.takeRequest().url
        assertEquals("/api/moi/coffre/generer", url.encodedPath)
        assertEquals("caracteres", url.queryParameter("kind"))
        assertEquals("24", url.queryParameter("length"))
        assertEquals("0", url.queryParameter("symbols"))
        assertNull(url.queryParameter("words"))

        ok("""{"value": "falaise-Ortie-cobalt-42", "strength": "forte"}""")
        api.generate(Recipe(kind = Recipe.PASSPHRASE, words = 4))
        val phrase = server.takeRequest().url
        assertEquals("phrase", phrase.queryParameter("kind"))
        assertEquals("4", phrase.queryParameter("words"))
        assertEquals("-", phrase.queryParameter("separator"))
        assertNull(phrase.queryParameter("length"))
    }

    @Test fun `écrire - une entrée neuve avec sa clé d'envoi, une modification, un partage, une carte, quitter`() = runBlocking {
        ok("""{"ok": true, "message": "« EDF » est rangée dans ton coffre.", "entry": {"id": 21, "name": "EDF"}}""")
        val made = (api.create(JsonObject(mapOf("kind" to JsonPrimitive("login"), "name" to JsonPrimitive("EDF"))), key = "cle-1") as MoiApi.Result.Ok).value
        assertEquals(21, made.entry?.id)
        val req = server.takeRequest()
        assertEquals("/api/moi/coffre/entrees/creer", req.url.encodedPath)
        assertEquals("cle-1", req.headers["Idempotency-Key"])

        ok("""{"ok": true, "message": "Enregistrée."}""")
        api.edit(4, JsonObject(mapOf("twin" to JsonPrimitive(0))))
        assertEquals("/api/moi/coffre/entrees/4/modifier", server.takeRequest().url.encodedPath)

        ok("""{"ok": true, "message": "Déplacée."}""")
        api.move(4, 0)
        assertEquals("0", bodyOf()["category"]!!.jsonPrimitive.content)

        ok("""{"ok": true, "message": "Niveau enregistré."}""")
        api.level(4, "")
        assertEquals("", bodyOf()["level"]!!.jsonPrimitive.content)

        ok("""{"ok": true, "message": "« EDF » partagée avec Léa Moreau (utiliser)."}""")
        api.share(4, "user_2", VaultAccess.USE)
        val share = bodyOf()
        assertEquals("user_2", share["person"]!!.jsonPrimitive.content)
        assertEquals("utiliser", share["level"]!!.jsonPrimitive.content)

        ok("""{"ok": true, "message": "« EDF » tendue à Julien Roux.", "ref": "c9"}""")
        assertEquals("c9", (api.giveCard(4, "user_3") as MoiApi.Result.Ok).value.ref)
        assertEquals("false", bodyOf()["code"]!!.jsonPrimitive.content)

        ok("""{"ok": true, "message": "Tu ne la reçois plus."}""")
        api.quitShare(5)
        assertEquals("/api/moi/coffre/partages/5/quitter", server.takeRequest().url.encodedPath)

        ok("""{"ok": true, "message": "« Relevés EDF » ne peut plus s'en servir."}""")
        api.dropLink(4, 1)
        assertEquals("/api/moi/coffre/entrees/4/liens/1/retirer", server.takeRequest().url.encodedPath)
    }

    @Test fun `importer - deux envois multipart du même fichier, le plan en texte au second`() = runBlocking {
        val file = ImportFile("chrome.csv", "text/csv", "name,url,username,password\n".toByteArray())
        ok("""{"source": "chrome", "source_label": "Chrome ou Edge", "total": 4, "groups": [{"name": "", "count": 4, "totp": 0,
               "suggestion": {"category": 0}}], "duplicates": [], "totp": 0, "skipped": 0}""")
        val p = (api.importPreview(file, "") as MoiApi.Result.Ok).value
        assertEquals(4, p.total)
        val first = server.takeRequest()
        assertEquals("/api/moi/coffre/import/apercu", first.url.encodedPath)
        val text = first.body!!.utf8()
        assertTrue(first.headers["Content-Type"]!!.startsWith("multipart/form-data"))
        assertTrue(text.contains("filename=\"chrome.csv\""))
        assertFalse("pas de mot de passe vide", text.contains("name=\"password\""))

        ok("""{"ok": true, "message": "4 entrées importées.", "created": 4, "categories": [], "duplicates": 0, "skipped": 0}""")
        val plan = VaultForms.importPlan(p, emptyMap(), VaultForms.DUPLICATES_SHOW, VaultLevels.INVISIBLE)
        assertEquals(4, (api.importApply(file, "", plan) as MoiApi.Result.Ok).value.created)
        val second = server.takeRequest().body!!.utf8()
        assertTrue(second.contains("name=\"plan\""))
        assertTrue(second.contains("\"duplicates\":\"montrer\""))
    }

    @Test fun `un refus se dit avec les mots du serveur, la cadence aussi`() = runBlocking {
        server.enqueue(MockResponse.Builder().code(429).body("""{"error": "Trop de valeurs ouvertes cette heure-ci : attends un peu avant de recommencer."}""").build())
        val got = api.reveal(4, OpenPart.Secret, OpenActions.REVEALED) as MoiApi.Result.Failed
        assertEquals(429, got.error.code)
        assertTrue(got.error.message.startsWith("Trop de valeurs ouvertes"))

        server.enqueue(MockResponse.Builder().code(400).body("""{"error": "Cette clé est déjà prise.", "fields": {"key": "déjà prise"}}""").build())
        val refused = api.create(JsonObject(mapOf("name" to JsonPrimitive("x")))) as MoiApi.Result.Failed
        assertEquals("déjà prise", refused.error.fields["key"])
        assertEquals("", refused.error.reason)
    }

    @Test fun `le refus en http hors de la maison se reconnaît - 403 et son code insecure_transport`() = runBlocking {
        server.enqueue(MockResponse.Builder().code(403).body("""{"error": "Le coffre ne s'ouvre pas en http hors du réseau local.", "code": "insecure_transport"}""").build())
        val got = api.reveal(4, OpenPart.Secret, OpenActions.REVEALED) as MoiApi.Result.Failed
        assertEquals("insecure_transport", got.error.reason)
        assertTrue(VaultTransport.refusedBy(got.error))
        // un autre 403 (ce que ton partage n'ouvre pas) n'est pas ce refus-là ; un `code` qui n'est pas un mot non plus
        server.enqueue(MockResponse.Builder().code(403).body("""{"error": "Ce n'est pas ouvert pour toi."}""").build())
        assertFalse(VaultTransport.refusedBy((api.reveal(4, OpenPart.Secret, OpenActions.REVEALED) as MoiApi.Result.Failed).error))
        server.enqueue(MockResponse.Builder().code(403).body("""{"error": "Non.", "code": 7}""").build())
        assertEquals("", (api.reveal(4, OpenPart.Secret, OpenActions.REVEALED) as MoiApi.Result.Failed).error.reason)
    }

    @Test fun `une liste de champs part avec ses numéros, un champ scellé inchangé sans valeur`() {
        val before = VaultEntry(
            id = 4, kind = VaultKinds.LOGIN, name = "EDF",
            fields = listOf(VaultField(9, "N° de client", false, "6012"), VaultField(10, "Code", true, "")),
        )
        val form = EntryForm.of(before).let { it.copy(fields = it.fields + FieldRow(0, "Question", "chat", true)) }
        val change = VaultForms.change(before, form, owner = true)
        val fields = change["fields"] as JsonArray
        assertEquals(3, fields.size)
        assertEquals(10, fields[1].jsonObject["id"]!!.jsonPrimitive.content.toInt())
        assertNull("le scellé gardé ne renvoie pas de valeur", fields[1].jsonObject["value"])
        assertEquals("chat", fields[2].jsonObject["value"]!!.jsonPrimitive.content)
    }
}
