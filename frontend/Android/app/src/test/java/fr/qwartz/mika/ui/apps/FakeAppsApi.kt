package fr.qwartz.mika.ui.apps

import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.apps.AppItem
import fr.qwartz.mika.data.moi.apps.AppScreen
import fr.qwartz.mika.data.moi.apps.AppsApi
import fr.qwartz.mika.data.moi.apps.AppsList
import fr.qwartz.mika.data.moi.apps.GestureDone
import kotlinx.coroutines.CompletableDeferred
import kotlinx.serialization.json.JsonElement
import okhttp3.OkHttpClient

/**
 * Une fausse API des apps pour les écrans : une liste, un écran rendu par une fonction du test, des gestes qui rendent
 * ce que le test veut, et des barrières — un appel retenu ne répond que quand le test le lâche.
 */
class FakeAppsApi : AppsApi(MoiApi(OkHttpClient(), { null }, {})) {
    var apps: List<AppItem> = emptyList()
    var listFail: MoiError? = null

    /** L'écran rendu pour ces paramètres. */
    var render: (screen: String, params: Map<String, String>) -> MoiApi.Result<AppScreen> = { s, _ -> MoiApi.Result.Ok(AppScreen("app", s, fr.qwartz.mika.data.moi.apps.KitPage())) }

    /** Ce qu'un geste rend. */
    var gesture: (action: String, values: Map<String, JsonElement>, confirm: Boolean) -> MoiApi.Result<GestureDone> = { _, _, _ -> MoiApi.Result.Ok(GestureDone()) }

    /** Les appels, dans l'ordre (« list », « screen:liste:tri=nom », « act:ajouter:<clé> »). */
    val calls = mutableListOf<String>()
    val keys = mutableListOf<String?>()

    private val gates = HashMap<String, CompletableDeferred<Unit>>()

    fun hold(name: String) {
        gates[name] = CompletableDeferred()
    }

    fun release(name: String) {
        gates.remove(name)?.complete(Unit)
    }

    private suspend fun <T> answer(name: String, value: T): T {
        gates[name]?.await()
        return value
    }

    override suspend fun list(): MoiApi.Result<AppsList> {
        calls += "list"
        return answer("list", listFail?.let { MoiApi.Result.Failed(it) } ?: MoiApi.Result.Ok(AppsList(apps)))
    }

    override suspend fun screen(app: String, screen: String, params: Map<String, String>): MoiApi.Result<AppScreen> {
        calls += "screen:$screen:" + params.entries.joinToString("&") { "${it.key}=${it.value}" }
        return answer("screen", render(screen, params))
    }

    override suspend fun act(
        app: String,
        screen: String,
        action: String,
        values: Map<String, JsonElement>,
        params: Map<String, String>,
        confirm: Boolean,
        key: String?,
    ): MoiApi.Result<GestureDone> {
        calls += "act:$action"
        keys += key
        return answer("act", gesture(action, values, confirm))
    }
}
