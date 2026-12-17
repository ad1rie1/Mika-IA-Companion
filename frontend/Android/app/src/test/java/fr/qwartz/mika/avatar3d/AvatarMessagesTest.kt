package fr.qwartz.mika.avatar3d

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AvatarMessagesTest {
    @Test fun `la bouche reprend la bulle au bon caractère et se tait quand on la passe`() {
        val phrase = Utterance("1", "Bonjour\n\"Mika\"", 1_000_000_000L, 10f)
        fun text(now: Long, line: Utterance = phrase) =
            Json.parseToJsonElement(speechMessage(listOf(line), now)).jsonObject.getValue("value").jsonPrimitive.content
        assertEquals("", text(999_999_999L))
        assertEquals("jour\n\"Mika\"", text(1_300_000_000L))
        assertEquals("", text(1_400_000_000L, phrase.copy(skippedAtNanos = 1_350_000_000L)))
        assertEquals("", text(phrase.endNanos))
    }

    @Test fun `seuls les événements attendus et les coordonnées plausibles sont acceptés`() {
        assertEquals(AvatarEvent.Ready, AvatarEvent.read("""{"type":"ready"}"""))
        assertEquals(AvatarEvent.Head(PetHead(.4f, .5f, .2f)),
            AvatarEvent.read("""{"type":"head","x":0.4,"y":0.5,"radius":0.2}"""))
        assertEquals(AvatarEvent.Petted(1.25f), AvatarEvent.read("""{"type":"petted","seconds":1.25}"""))
        listOf("[]", "", "null", """{"type":"head","radius":0}""", """{"type":"petted","seconds":-1}""",
            """{"type":"petted","seconds":"0.4"}""", """{"type":"open"}""").forEach { assertNull(AvatarEvent.read(it)) }
    }

    @Test fun `le doigt suit les événements tactiles sans réveiller le téléphone au repos`() {
        val finger = PetFinger()
        finger.head = PetHead(.5f, .5f, .2f)
        val moves = mutableListOf<PetHand?>()
        finger.onTouch = { moves.add(finger.take()) }
        finger.press(.5f, .5f)
        finger.move(.6f, .5f)
        finger.release()
        assertEquals(3, moves.size)
        assertEquals(0f, moves[0]!!.moved, .001f)
        assertEquals(.5f, moves[1]!!.moved, .001f)
        assertNull(moves.last())
    }
}
