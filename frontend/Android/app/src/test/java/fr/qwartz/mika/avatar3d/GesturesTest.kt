package fr.qwartz.mika.avatar3d

import fr.qwartz.mika.avatar3d.Gestures.Decision
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** L'ordre des portes de `gestures.ts`, à l'identique. */
class GesturesTest {
    private fun decide(
        emotion: String,
        intensity: Float = 0.9f,
        blend: List<Pair<String, Float>> = emptyList(),
        persona: String? = null,
        sleep: String = "awake",
        last: Float? = null,
        ambient: Boolean = false,
        active: String? = null,
    ) = Gestures.decide(Gestures.Input(emotion, intensity, blend, persona, sleep, nowSeconds = 100f, lastOneshotAt = last, ambient = ambient, activeVariant = active))

    @Test fun `les 29 émotions ont leur ligne`() {
        assertEquals(29, Gestures.EMOTION_GESTURE.size)
    }

    @Test fun `chaque geste de la table est au manifeste et a son mouvement dans l'atelier`() {
        val manifest = ClipManifest.parse(File("../../Assets/animations/manifest.json").readText())
        val clips = Gestures.EMOTION_GESTURE.values.mapNotNull { it.clip } + Gestures.CUE_GESTURE.values.filterNotNull()
        for (name in clips) {
            assertTrue(name, name in manifest.clips)
            val file = File("../../Assets/atelier/motions/$name.json.gz")
            assertTrue(name, file.isFile)
            assertTrue(name, file.inputStream().use { MotionClip.read(it) }.duration > 1f)
        }
    }

    @Test fun `les dix émotions qui n'avaient aucun mouvement du corps ont leur geste`() {
        val born = listOf("love", "scared", "jealous", "dreamy", "determined", "curious", "proud", "hopeful", "nostalgic", "mischievous")
        for (emotion in born) {
            assertEquals(emotion, Decision.Oneshot("gesture_$emotion"), decide(emotion))
            // un geste, pas une posture : l'humeur qui dérive seule ne le rejoue pas
            assertEquals(emotion, Decision.None("ambient_drift"), decide(emotion, ambient = true))
        }
        // il ne reste sans mouvement que le calme
        assertEquals(listOf("neutral"), Gestures.EMOTION_GESTURE.filterValues { it.kind == Gestures.Kind.NONE }.keys.toList())
        assertEquals(Decision.None("unmapped"), decide("neutral"))
    }

    @Test fun `endormie, une pensée murmurée ou une ambivalence ne font aucun geste`() {
        assertEquals(Decision.None("asleep"), decide("excited", sleep = "rem"))
        assertEquals(Decision.None("inner_persona"), decide("excited", persona = "inner"))
        assertEquals(Decision.None("ambivalent"), decide("excited", blend = listOf("excited" to 0.5f, "sad" to 0.45f)))
    }

    @Test fun `la dérive change la posture, jamais un geste`() {
        assertEquals(Decision.None("ambient_drift"), decide("excited", ambient = true))
        assertEquals(Decision.IdleVariant("idle_sad"), decide("sad", intensity = 0.7f, ambient = true))
    }

    @Test fun `le seuil, son hystérésis pour une posture tenue, et le délai entre deux gestes`() {
        assertEquals(Decision.None("below_threshold"), decide("sad", intensity = 0.55f))
        assertEquals(Decision.IdleVariant("idle_sad"), decide("sad", intensity = 0.55f, active = "idle_sad"))
        assertEquals(Decision.None("cooldown"), decide("excited", last = 95f))
        assertTrue(decide("excited", last = 80f) is Decision.Oneshot)
    }
}
