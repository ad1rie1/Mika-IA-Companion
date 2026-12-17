package fr.qwartz.mika.avatar3d

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.floatOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

/** Le port local de l'avatar ne reçoit ni jeton ni adresse. Les chaînes restent des données JSON. */
internal fun avatarMessage(type: String, fields: JsonObjectBuilder.() -> Unit = {}): String = buildJsonObject {
    put("type", type)
    fields()
}.toString()

internal fun moodMessage(state: Avatar3DState) = avatarMessage("mood") {
    put("reply", state.reply)
    putJsonObject("value") {
        put("emotion", state.emotion)
        put("intensity", state.intensity.coerceIn(0f, 1f))
        putJsonArray("blend") {
            for ((name, weight) in state.blend) add(buildJsonObject {
                put("emotion", name)
                put("weight", weight.coerceIn(0f, 1f))
            })
        }
    }
}

/** À l'arrivée du rendu ou au retour à l'écran, ne jamais répéter ce qui a déjà été dit. */
internal fun speechMessage(speech: List<Utterance>, now: Long): String {
    val line = speech.lastOrNull { it.started(now) && !it.finished(now) }
    return avatarMessage("speech") {
        put("value", line?.let { it.text.drop(it.cursorAt(now)).take(8192) }.orEmpty())
        put("cps", line?.charsPerSecond ?: Utterance.SPEAKING_CPS)
    }
}

internal fun handMessage(hand: PetHand?) = avatarMessage("hand") {
    if (hand == null) put("value", JsonPrimitive(null))
    else putJsonObject("value") {
        put("x", hand.x)
        put("y", hand.y)
        put("moved", hand.moved)
    }
}

internal sealed interface AvatarEvent {
    data object Ready : AvatarEvent
    data object Failed : AvatarEvent
    data class Head(val head: PetHead) : AvatarEvent
    data class Petted(val seconds: Float) : AvatarEvent

    companion object {
        fun read(data: String?): AvatarEvent? {
            if (data == null || data.length > 512) return null
            val obj = try {
                Json.parseToJsonElement(data).jsonObject
            } catch (_: IllegalArgumentException) {
                return null
            }
            fun number(key: String, low: Float, high: Float) =
                (obj[key] as? JsonPrimitive)?.takeUnless { it.isString }?.floatOrNull?.takeIf { it in low..high }
            return when ((obj["type"] as? JsonPrimitive)?.content) {
                "ready" -> Ready
                "failed" -> Failed
                "head" -> Head(PetHead(
                    number("x", -1f, 2f) ?: return null,
                    number("y", -1f, 3f) ?: return null,
                    number("radius", 0.001f, 1f) ?: return null,
                ))
                "petted" -> Petted(number("seconds", 0f, 3600f) ?: return null)
                else -> null
            }
        }
    }
}
