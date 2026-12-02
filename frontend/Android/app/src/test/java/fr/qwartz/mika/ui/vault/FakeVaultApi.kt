package fr.qwartz.mika.ui.vault

import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.vault.CardsList
import fr.qwartz.mika.data.moi.vault.CategoryDone
import fr.qwartz.mika.data.moi.vault.EntriesPage
import fr.qwartz.mika.data.moi.vault.EntriesQuery
import fr.qwartz.mika.data.moi.vault.EntryShares
import fr.qwartz.mika.data.moi.vault.Generated
import fr.qwartz.mika.data.moi.vault.HistoryPage
import fr.qwartz.mika.data.moi.vault.ImportFile
import fr.qwartz.mika.data.moi.vault.ImportPreview
import fr.qwartz.mika.data.moi.vault.OpenPart
import fr.qwartz.mika.data.moi.vault.OpenedValue
import fr.qwartz.mika.data.moi.vault.Recipe
import fr.qwartz.mika.data.moi.vault.TotpCode
import fr.qwartz.mika.data.moi.vault.VaultApi
import fr.qwartz.mika.data.moi.vault.VaultCategory
import fr.qwartz.mika.data.moi.vault.VaultDone
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultPeople
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultViews
import kotlinx.coroutines.CompletableDeferred
import kotlinx.serialization.json.JsonObject
import okhttp3.OkHttpClient

/**
 * Une fausse API du Coffre pour les écrans : un petit coffre en mémoire (ses entrées, ce qu'elles valent, leurs codes),
 * les appels dans l'ordre (« reveal:4:secret:revelee »), un refus imposé par le test, et une réponse qui arrive tard
 * ([held]).
 */
class FakeVaultApi : VaultApi(MoiApi(OkHttpClient(), { null }, {})) {
    var summary = VaultSummary()
    val entries = LinkedHashMap<Int, VaultEntry>()
    val cards = HashMap<String, VaultEntry>()
    /** Ce que vaut chaque entrée (sa valeur), et chaque carte. */
    val values = HashMap<String, String>()
    var code = TotpCode("482913", 17, 30)
    var shares = EntryShares()
    var history = HistoryPage()
    var fail: MoiError? = null
    /** Les personnes à qui un partage de catégorie est refusé (un compte fermé). */
    val refuseShareTo = mutableSetOf<String>()
    val calls = mutableListOf<String>()
    /** Le prochain appel attend ce signal avant de répondre (une réponse qui arrive après un autre geste). */
    var held: CompletableDeferred<Unit>? = null

    private suspend fun <T> answer(call: String, value: () -> T): MoiApi.Result<T> {
        calls += call
        held?.let {
            held = null
            it.await()
        }
        val f = fail
        return if (f != null) MoiApi.Result.Failed(f) else MoiApi.Result.Ok(value())
    }

    override suspend fun summary() = answer("summary") { summary }

    override suspend fun entries(q: EntriesQuery): MoiApi.Result<EntriesPage> = answer("entries:${q.view}:${q.category}:${q.q}:${q.sort}:${q.offset}") {
        val items = entries.values.filter { x ->
            when (q.view) {
                VaultViews.FAVORITES -> x.favorite
                VaultViews.CATEGORY -> x.category == q.category
                VaultViews.RECEIVED -> !x.mine
                VaultViews.HEALTH -> x.health.isNotEmpty()
                else -> x.mine
            } && (q.q.isBlank() || x.name.contains(q.q.trim(), ignoreCase = true))
        }
        val page = items.drop(q.offset).take(q.limit)
        EntriesPage(q.view, page, items.size, q.offset, q.limit, q.offset + page.size < items.size)
    }

    override suspend fun entry(id: Int) = answer("entry:$id") { entries.getValue(id) }
    override suspend fun card(ref: String) = answer("card:$ref") { cards.getValue(ref) }
    override suspend fun shares(id: Int) = answer("shares:$id") { shares }
    override suspend fun history(id: Int, filter: String, offset: Int, limit: Int) = answer("history:$id:$filter:$offset") { history }
    override suspend fun cards() = answer("cards") { CardsList() }
    override suspend fun people() = answer("people") { VaultPeople() }
    override suspend fun generate(r: Recipe) = answer("generate:${r.kind}:${r.length}") { Generated("Tiré-par-le-serveur-42", "forte") }

    override suspend fun reveal(id: Int, part: OpenPart, action: String) =
        answer("reveal:$id:${part.part}${if (part.number > 0) ":${part.number}" else ""}:$action") { OpenedValue(values["$id"] ?: "", 30) }

    override suspend fun code(id: Int) = answer("code:$id") { code }

    override suspend fun revealCard(ref: String, part: OpenPart, action: String) =
        answer("revealCard:$ref:$action") { OpenedValue(values[ref] ?: "", 30) }

    override suspend fun cardCode(ref: String) = answer("cardCode:$ref") { code }

    override suspend fun create(draft: JsonObject, key: String?) = answer("create:$draft") { VaultDone(message = "Rangée.", entry = VaultEntry(id = 99)) }
    override suspend fun edit(id: Int, change: JsonObject, key: String?) = answer("edit:$id:$change") { VaultDone(message = "Enregistrée.") }
    override suspend fun delete(id: Int) = answer("delete:$id") { VaultDone(message = "Supprimée.") }
    override suspend fun favorite(id: Int, on: Boolean) = answer("favorite:$id:$on") { VaultDone(entry = entries.getValue(id).copy(favorite = on)) }
    override suspend fun level(id: Int, level: String) = answer("level:$id:$level") { VaultDone(entry = entries.getValue(id).copy(level = level, levelOwn = level)) }
    override suspend fun move(id: Int, category: Int) = answer("move:$id:$category") { VaultDone(message = "Déplacée.") }
    override suspend fun quitShare(share: Int) = answer("quit:$share") { VaultDone(message = "Tu ne la reçois plus.") }
    override suspend fun share(id: Int, person: String, level: String) = answer("share:$id:$person:$level") { VaultDone() }
    override suspend fun giveCard(id: Int, person: String, code: Boolean) = answer("card:$id:$person") { VaultDone(ref = "c9") }

    override suspend fun createCategory(draft: JsonObject, key: String?) =
        answer("createCategory:$draft") { CategoryDone(message = "Catégorie créée.", category = VaultCategory(id = 7, name = draft["name"].toString().trim('"'), icon = "folder", color = "indigo")) }

    override suspend fun editCategory(id: Int, draft: JsonObject) = answer("editCategory:$id:$draft") { CategoryDone(message = "Réglée.") }

    override suspend fun shareCategory(id: Int, person: String, level: String): MoiApi.Result<CategoryDone> {
        if (person in refuseShareTo) {
            calls += "shareCategory:$id:$person:$level"
            return MoiApi.Result.Failed(MoiError(400, "Un partage va à une personne qui a un compte (pas à toi)."))
        }
        return answer("shareCategory:$id:$person:$level") { CategoryDone(message = "Partagée.") }
    }

    override suspend fun importPreview(file: ImportFile, password: String) = answer("importPreview:${file.name}") { ImportPreview() }
}

/** Un presse-papier de test : ce qu'on y a copié, et pour combien de temps. */
class FakeClipboard : SecretClipboard {
    val copies = mutableListOf<Pair<String, Int>>()
    override fun copy(value: String, clearAfterS: Int) {
        copies += value to clearAfterS
    }
}
