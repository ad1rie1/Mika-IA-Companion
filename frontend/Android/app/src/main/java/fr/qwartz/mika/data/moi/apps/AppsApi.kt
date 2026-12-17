package fr.qwartz.mika.data.moi.apps

import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.HttpUrl

/**
 * Les apps de la Forge par l'API par personne (`backend/docs/protocole-moi/apps.md`, § 15, ADR 0322), sous le jeton du
 * téléphone : celles que tu peux ouvrir, l'écran d'une app rendu pour toi, un geste depuis cet écran, et l'adresse d'une
 * image qu'un écran nomme. Ouverte : un test JVM des écrans la remplace par une fausse, qui répond quand il veut.
 */
open class AppsApi(private val api: MoiApi) {
    open suspend fun list(): MoiApi.Result<AppsList> = api.get(ROOT, emptyMap(), AppsList.serializer())

    /** Un écran, ses paramètres dans l'adresse (ceux qu'il déclare, plus `page` et `page_<nom>`). */
    open suspend fun screen(app: String, screen: String, params: Map<String, String> = emptyMap()): MoiApi.Result<AppScreen> =
        api.read("$ROOT/${seg(app)}/${seg(screen)}", params) { o ->
            KitDecoder.screen(o)?.let { MoiApi.Result.Ok(it) } ?: MoiApi.Result.Failed(MoiError(-1, UNREADABLE))
        }

    /**
     * Un geste : l'action [action] de l'écran ouvert, ses champs ([values]), les paramètres de l'écran pour le relire
     * ([params]) et, si l'action demande une confirmation, l'accord de la personne ([confirm]). [key] : sa clé d'envoi
     * (`Idempotency-Key`) — la même redite ne refait rien (`deduped`). Un champ refusé : 400 et ses `fields`
     * (`confirmer` : la confirmation manque) ; lecture seule : 403 ; app arrêtée : 409.
     */
    open suspend fun act(
        app: String,
        screen: String,
        action: String,
        values: Map<String, JsonElement>,
        params: Map<String, String>,
        confirm: Boolean,
        key: String? = MoiApi.newKey(),
    ): MoiApi.Result<GestureDone> {
        val body = LinkedHashMap<String, JsonElement>()
        body["values"] = JsonObject(values)
        body["params"] = JsonObject(params.mapValues { JsonPrimitive(it.value) })
        if (confirm) body["confirmer"] = JsonPrimitive(true)
        return when (val got = api.post("$ROOT/${seg(app)}/${seg(screen)}/${seg(action)}", JsonObject(body), key)) {
            is MoiApi.Result.Ok -> MoiApi.Result.Ok(KitDecoder.done(got.value))
            is MoiApi.Result.Failed -> got
        }
    }

    /**
     * L'adresse d'une image qu'un écran nomme : toujours une adresse de **ce** serveur (`/api/moi/apps/<app>/image?u=…&s=…`,
     * signée par lui), chargée sous le jeton (le chargeur d'images de l'app ne le pose que vers son serveur). Toute autre
     * adresse — un tiers, un autre chemin — ne se charge pas (`null` : un fond neutre) : l'app ne joint jamais un tiers.
     */
    open fun image(src: String): HttpUrl? {
        val (path, query) = AppsRules.imagePath(src) ?: return null
        return api.url(path, query)
    }

    /** `x/y` d'une clé tapée par une app (ses clés sont des identifiants ; un `/` ne doit pas changer la route). */
    private fun seg(s: String): String = s.replace("/", "%2F")

    companion object {
        const val ROOT = "/apps"
        private val UNREADABLE = either("La réponse du serveur ne se lit pas : mets l'application à jour.", "The server's reply can't be read: update the app.")
    }
}

/** Les apps sur l'API du téléphone. */
internal fun AppGraph.appsApi(): AppsApi = AppsApi(moi)
