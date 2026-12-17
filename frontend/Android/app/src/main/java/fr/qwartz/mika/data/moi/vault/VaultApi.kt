package fr.qwartz.mika.data.moi.vault

import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.decode
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.net.URLEncoder

/**
 * Le Coffre par l'API par personne (`backend/docs/protocole-moi/coffre.md`, § 16 ; ADR 0329), sous le jeton du
 * téléphone : le résumé, une vue de la liste, une entrée et ses onglets, ses cartes ; ouvrir une valeur (révéler,
 * copier, le code 2FA — la seule porte qui en rend une, un `POST` inscrit à l'historique de l'entrée avec `android`) ;
 * écrire, partager, importer. Ouverte : un test JVM des écrans la remplace par une fausse, qui répond quand il veut.
 *
 * Le téléphone ne demande l'empreinte qu'à l'écran (`ui/vault/Unlock.kt`) : l'API ne la voit pas, elle voit le jeton.
 */
open class VaultApi(private val api: MoiApi) {
    // ── Lire ──

    open suspend fun summary(): MoiApi.Result<VaultSummary> = api.get(PATH, reader = VaultSummary.serializer())

    open suspend fun entries(q: EntriesQuery): MoiApi.Result<EntriesPage> =
        api.get("$PATH/entrees", entriesQuery(q), EntriesPage.serializer())

    open suspend fun entry(id: Int): MoiApi.Result<VaultEntry> = api.get(entryPath(id), reader = VaultEntry.serializer())

    open suspend fun shares(id: Int): MoiApi.Result<EntryShares> =
        api.get("${entryPath(id)}/partages", reader = EntryShares.serializer())

    open suspend fun history(id: Int, filter: String, offset: Int = 0, limit: Int = VaultLimits.HISTORY_PAGE): MoiApi.Result<HistoryPage> =
        api.get(
            "${entryPath(id)}/historique",
            mapOf("filtre" to filter, "offset" to offset.takeIf { it > 0 }?.toString(), "limit" to limit.toString()),
            HistoryPage.serializer(),
        )

    open suspend fun cards(): MoiApi.Result<CardsList> = api.get("$PATH/cartes", reader = CardsList.serializer())

    /** Une carte du chat (`e<n>` : une entrée que tu as ; `c<n>` : une carte qu'on te tend), sans valeur. */
    open suspend fun card(ref: String): MoiApi.Result<VaultEntry> = api.get(cardPath(ref), reader = VaultEntry.serializer())

    /** Un mot de passe neuf, tiré par le serveur ; rien n'en est gardé. */
    open suspend fun generate(r: Recipe): MoiApi.Result<Generated> =
        api.get("$PATH/generer", recipeQuery(r), Generated.serializer())

    /** Les personnes qui ont un compte (à qui partager), sauf toi. */
    open suspend fun people(): MoiApi.Result<VaultPeople> = api.get("/people", reader = VaultPeople.serializer())

    // ── Ouvrir : la seule porte qui rend une valeur ──

    open suspend fun reveal(id: Int, part: OpenPart, action: String): MoiApi.Result<OpenedValue> =
        api.post("${entryPath(id)}/reveler", openBody(part, action)).decode(OpenedValue.serializer())

    open suspend fun code(id: Int): MoiApi.Result<TotpCode> =
        api.post("${entryPath(id)}/code").decode(TotpCode.serializer())

    open suspend fun revealCard(ref: String, part: OpenPart, action: String): MoiApi.Result<OpenedValue> =
        api.post("${cardPath(ref)}/reveler", openBody(part, action)).decode(OpenedValue.serializer())

    open suspend fun cardCode(ref: String): MoiApi.Result<TotpCode> =
        api.post("${cardPath(ref)}/code").decode(TotpCode.serializer())

    // ── Écrire ──

    /** Une entrée neuve ; [key] : la clé d'envoi (redite, elle ne refait rien). */
    open suspend fun create(draft: JsonObject, key: String? = MoiApi.newKey()): MoiApi.Result<VaultDone> =
        api.post("$PATH/entrees/creer", draft, key).decode(VaultDone.serializer())

    /** La modifier : seuls les champs présents changent (`entryChange`). */
    open suspend fun edit(id: Int, change: JsonObject, key: String? = MoiApi.newKey()): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/modifier", change, key).decode(VaultDone.serializer())

    /**
     * Une clé SSH neuve, générée par le serveur et rangée dans le coffre (« Serveurs » sans [category]) : la réponse a sa
     * clé publique (`entry.ssh`), jamais sa clé privée. [passphrase] (facultative) ne part qu'en https ou sur le réseau
     * local (403 `insecure_transport`) ; [kind] : `ed25519` ou `rsa` (4096 bits).
     */
    open suspend fun generateSshKey(name: String, kind: String, passphrase: String = "", login: String = "", key: String? = MoiApi.newKey()): MoiApi.Result<VaultDone> =
        api.post("$PATH/cles-ssh/generer", sshBody(name, login, "kind" to kind, "passphrase" to passphrase), key).decode(VaultDone.serializer())

    /** Une clé existante : le texte de son fichier (et sa phrase de passe), dans le corps seul ; refusée hors https et
     *  hors du réseau local (403 `insecure_transport`). L'écran efface ensuite ce qu'il a tenu. */
    open suspend fun importSshKey(name: String, privateKey: String, passphrase: String = "", login: String = "", key: String? = MoiApi.newKey()): MoiApi.Result<VaultDone> =
        api.post("$PATH/cles-ssh/importer", sshBody(name, login, "private_key" to privateKey, "passphrase" to passphrase), key).decode(VaultDone.serializer())

    open suspend fun delete(id: Int): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/supprimer").decode(VaultDone.serializer())

    open suspend fun favorite(id: Int, on: Boolean): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/favori", body("favorite" to JsonPrimitive(on))).decode(VaultDone.serializer())

    /** Dans une autre de tes catégories ; 0 : hors catégorie. */
    open suspend fun move(id: Int, category: Int): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/deplacer", body("category" to JsonPrimitive(category.toString()))).decode(VaultDone.serializer())

    /** Ce que Mika en fait ; vide : celui de sa catégorie. */
    open suspend fun level(id: Int, level: String): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/niveau", body("level" to JsonPrimitive(level))).decode(VaultDone.serializer())

    open suspend fun restore(id: Int, version: Int): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/restaurer", body("version" to JsonPrimitive(version.toString()))).decode(VaultDone.serializer())

    // ── Partager ──

    /** Partager une entrée (`utiliser`, `modifier`) ; un niveau vide retire le partage. */
    open suspend fun share(id: Int, person: String, level: String): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/partager", body("person" to JsonPrimitive(person), "level" to JsonPrimitive(level))).decode(VaultDone.serializer())

    /** La tendre à quelqu'un pour `card_hours`, sans partage durable ; [code] : son seul code 2FA. */
    open suspend fun giveCard(id: Int, person: String, code: Boolean = false): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/carte", body("person" to JsonPrimitive(person), "code" to JsonPrimitive(code))).decode(VaultDone.serializer())

    open suspend fun dropLink(id: Int, link: Int): MoiApi.Result<VaultDone> =
        api.post("${entryPath(id)}/liens/$link/retirer").decode(VaultDone.serializer())

    open suspend fun dropCard(ref: String): MoiApi.Result<VaultDone> =
        api.post("${cardPath(ref)}/retirer").decode(VaultDone.serializer())

    /** « Ne plus la recevoir » : le partage (d'une entrée, ou de sa catégorie) qui te la donne. */
    open suspend fun quitShare(share: Int): MoiApi.Result<VaultDone> =
        api.post("$PATH/partages/$share/quitter").decode(VaultDone.serializer())

    // ── Les catégories ──

    open suspend fun createCategory(draft: JsonObject, key: String? = MoiApi.newKey()): MoiApi.Result<CategoryDone> =
        api.post("$PATH/categories/creer", draft, key).decode(CategoryDone.serializer())

    open suspend fun editCategory(id: Int, draft: JsonObject): MoiApi.Result<CategoryDone> =
        api.post("$PATH/categories/$id/regler", draft).decode(CategoryDone.serializer())

    open suspend fun deleteCategory(id: Int): MoiApi.Result<CategoryDone> =
        api.post("$PATH/categories/$id/supprimer").decode(CategoryDone.serializer())

    open suspend fun shareCategory(id: Int, person: String, level: String): MoiApi.Result<CategoryDone> =
        api.post("$PATH/categories/$id/partager", body("person" to JsonPrimitive(person), "level" to JsonPrimitive(level))).decode(CategoryDone.serializer())

    // ── Importer : deux envois du même fichier ──

    open suspend fun importPreview(file: ImportFile, password: String): MoiApi.Result<ImportPreview> =
        api.postForm("$PATH/import/apercu", importForm(file, password, null)).decode(ImportPreview.serializer())

    open suspend fun importApply(file: ImportFile, password: String, plan: JsonObject, key: String? = MoiApi.newKey()): MoiApi.Result<ImportDone> =
        api.postForm("$PATH/import/appliquer", importForm(file, password, plan), key).decode(ImportDone.serializer())

    companion object {
        const val PATH = "/coffre"

        internal fun entryPath(id: Int) = "$PATH/entrees/$id"

        /** Une référence de carte va dans le chemin, échappée (`e12`, `c3`). */
        internal fun cardPath(ref: String) = "$PATH/cartes/${URLEncoder.encode(ref, "UTF-8")}"

        private fun body(vararg fields: Pair<String, JsonElement>): JsonObject = JsonObject(mapOf(*fields))

        /** Le corps d'une clé SSH : son nom, le compte qui s'en sert (et le commentaire de sa clé publique), puis ce qui
         *  n'est pas vide de [more] (une phrase de passe vide ne part pas). */
        fun sshBody(name: String, login: String, vararg more: Pair<String, String>): JsonObject {
            val m = linkedMapOf<String, JsonElement>("name" to JsonPrimitive(name.trim().take(VaultLimits.NAME)))
            val who = login.trim()
            if (who.isNotEmpty()) {
                m["login"] = JsonPrimitive(who)
                m["comment"] = JsonPrimitive(either("$who (serveur de Mika)", "$who (Mika's server)"))
            }
            for ((k, v) in more) if (v.isNotEmpty()) m[k] = JsonPrimitive(v)
            return JsonObject(m)
        }

        /** Les paramètres d'une vue de la liste : la vue (et sa catégorie), la recherche, le tri, la page. */
        fun entriesQuery(q: EntriesQuery): Map<String, String?> = mapOf(
            "vue" to q.view,
            "categorie" to if (q.view == VaultViews.CATEGORY) q.category.toString() else null,
            "q" to q.q.trim().take(VaultLimits.SEARCH).takeIf { it.isNotEmpty() },
            "tri" to q.sort.takeIf { it != VaultViews.SORT_NAME },
            "offset" to q.offset.takeIf { it > 0 }?.toString(),
            "limit" to q.limit.toString(),
        )

        /** Le corps d'une ouverture : la part (et son champ ou sa version), l'action (`revelee`, `copiee`). */
        fun openBody(part: OpenPart, action: String): JsonObject {
            val m = linkedMapOf<String, JsonElement>("part" to JsonPrimitive(part.part), "action" to JsonPrimitive(action))
            if (part.part == OpenPart.FIELD) m["field"] = JsonPrimitive(part.number.toString())
            if (part.part == OpenPart.VERSION) m["version"] = JsonPrimitive(part.number.toString())
            return JsonObject(m)
        }

        /** Une recette en paramètres (`length`, `words` selon la sorte ; les cases en `1`/`0`). */
        fun recipeQuery(r: Recipe): Map<String, String?> {
            fun flag(b: Boolean) = if (b) "1" else "0"
            val chars = r.kind == Recipe.CHARACTERS
            return mapOf(
                "kind" to r.kind,
                "length" to if (chars) r.length.toString() else null,
                "upper" to flag(r.upper),
                "digits" to flag(r.digits),
                "symbols" to if (chars) flag(r.symbols) else null,
                "words" to if (!chars) r.words.toString() else null,
                "separator" to if (!chars) r.separator else null,
            )
        }

        internal fun importForm(file: ImportFile, password: String, plan: JsonObject?): MultipartBody {
            val b = MultipartBody.Builder().setType(MultipartBody.FORM)
            if (password.isNotEmpty()) b.addFormDataPart("password", password)
            if (plan != null) b.addFormDataPart("plan", plan.toString())
            b.addFormDataPart("file", file.name, file.bytes.toRequestBody(file.mime.toMediaTypeOrNull()))
            return b.build()
        }
    }
}

/** Une vue de la liste. [category] : son numéro pour `categorie` (0 : hors catégorie). */
data class EntriesQuery(
    val view: String = VaultViews.ALL,
    val category: Int = 0,
    val q: String = "",
    val sort: String = VaultViews.SORT_NAME,
    val offset: Int = 0,
    val limit: Int = VaultLimits.PAGE,
)

/** La part d'une entrée qu'on ouvre : sa valeur, ses notes, un champ en plus ([number] : son numéro), une ancienne
 *  version ([number] : son numéro). */
data class OpenPart(val part: String, val number: Int = 0) {
    companion object {
        const val SECRET = "secret"
        const val NOTES = "notes"
        const val FIELD = "field"
        const val VERSION = "version"
        val Secret = OpenPart(SECRET)
        val Notes = OpenPart(NOTES)
        fun field(id: Int) = OpenPart(FIELD, id)
        fun version(id: Int) = OpenPart(VERSION, id)
    }
}

/** Ce qu'on fait d'une valeur ouverte : la montrer, la copier (l'historique le dit). */
object OpenActions {
    const val REVEALED = "revelee"
    const val COPIED = "copiee"
}

/** Un export à importer : son nom, sa sorte, ses octets — en mémoire le temps de l'import, jamais écrit. */
class ImportFile(val name: String, val mime: String, val bytes: ByteArray) {
    override fun toString(): String = "ImportFile($name, ${bytes.size} o)"
}

/** Le Coffre sur l'API du téléphone. */
internal fun AppGraph.vaultApi(): VaultApi = VaultApi(moi)
