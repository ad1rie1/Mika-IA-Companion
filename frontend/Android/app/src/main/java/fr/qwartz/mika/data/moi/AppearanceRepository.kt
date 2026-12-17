package fr.qwartz.mika.data.moi

import fr.qwartz.mika.data.net.Topics
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * L'apparence de Mika pour la session (protocole-moi § 2). Seul le JSON du profil actif est remis au rendu.
 * Il reste en mémoire. Une panne conserve le dernier profil lu, une désactivation rétablit le modèle habituel.
 */
class AppearanceRepository(api: MoiApi, scope: CoroutineScope) {
    val topics = setOf(Topics.SETTINGS)
    private val current = MutableStateFlow<String?>(null)
    val active = current.asStateFlow()
    private val guard = Any()
    private var generation = 0L

    private val reading = OneAtATime(scope) {
        val asked = synchronized(guard) { generation }
        val answer = api.read("/apparence", shape = ::readProfile)
        synchronized(guard) {
            if (asked == generation) when (answer) {
                is MoiApi.Result.Ok -> current.value = answer.value
                is MoiApi.Result.Failed -> if (answer.error.gone) current.value = null // serveur antérieur à l'atelier
            }
        }
    }

    fun refresh() = reading.run()

    /** Une lecture lancée avant la fermeture du compte ne doit pas revenir dans la session suivante. */
    fun clear() {
        synchronized(guard) {
            generation++
            current.value = null
        }
    }
}

/** La structure du message est vérifiée ici. Le lecteur du modèle contrôle les valeurs de chaque réglage. */
private fun readProfile(document: JsonObject): MoiApi.Result<String?> {
    val invalid = MoiApi.Result.Failed(MoiError(-1, "Format d’apparence incompatible."))
    if (document["version"] != JsonPrimitive(1)) return invalid
    val active = document["active"]
    if (active == JsonNull) return MoiApi.Result.Ok(null)
    if (active !is JsonObject || active["aspect"] !is JsonObject) return invalid
    val tissues = active["tissus"] as? JsonArray ?: return invalid
    if (tissues.size != 117 || tissues.any { it !is JsonObject }) return invalid
    val json = active.toString()
    return if (json.length <= 128 * 1024) MoiApi.Result.Ok(json) else invalid
}
