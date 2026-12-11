package fr.qwartz.mika.avatar3d

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * La caresse (jumelle des tests de `petting.test.ts`) : ce que le capteur prend pour une caresse, comment elle la
 * prend selon son humeur, et ce que sa tête en fait — tangage > 0 baisse le menton, lacet > 0 tourne vers SA gauche,
 * roulis > 0 penche le haut vers sa droite. Puis ce que le téléphone a de plus : sa tête trouvée sur l'image, et le
 * doigt porté de l'écran à l'animation.
 */
class PettingTest {
    private val dt = 1f / 60f

    /** Une main qui suit `at(t)` pendant `seconds` ; rend ce que le capteur en dit à chaque image. */
    private fun follow(sensor: PetSensor, seconds: Float, at: (Float) -> Pair<Float, Float>?): List<PetTouch> {
        val seen = ArrayList<PetTouch>()
        var before: Pair<Float, Float>? = null
        repeat((seconds * 60).roundToInt()) { k ->
            val p = at(k * dt)
            val b = before
            val hand = p?.let { PetHand(it.first, it.second, if (b != null) hypot(it.first - b.first, it.second - b.second) else 0f) }
            before = p
            seen += sensor.update(dt, hand)
        }
        return seen
    }

    /** Elle va et vient sur sa tête : `hz` allers-retours par seconde, autour de `cx`. */
    private fun stroke(cx: Float = 0f, amp: Float = 0.7f, hz: Float = 2f, y: Float = 0f): (Float) -> Pair<Float, Float>? =
        { t -> (cx + amp * sin(2 * PI.toFloat() * hz * t)) to y }

    // ── Reconnaître une caresse (PetSensor) ─────────────────────────────

    @Test fun `la main qui va et vient sur sa tête la caresse, en moins d'une seconde`() {
        val seen = follow(PetSensor(), 1f, stroke())
        assertTrue(seen.last().active)
        assertTrue(seen.indexOfFirst { it.active } * dt > 0.2f)
    }

    @Test fun `une main qui traverse sa tête ne la caresse pas`() {
        // d'un bord à l'autre et au-delà, en ligne droite, vite ou lentement
        for (seconds in listOf(0.15f, 0.5f, 1.5f)) {
            val seen = follow(PetSensor(), seconds + 0.5f) { t -> (-1.6f + 3.2f * min(t, seconds) / seconds) to 0.1f }
            assertFalse("$seconds s", seen.any { it.active })
        }
    }

    @Test fun `une main posée sur sa tête, immobile, ne la caresse pas`() {
        assertFalse(follow(PetSensor(), 5f) { 0.2f to 0f }.any { it.active })
    }

    @Test fun `sa tête qui bouge sous une main immobile ne compte pas`() {
        // la position par rapport à la tête change, mais la main n'a rien parcouru
        val sensor = PetSensor()
        var active = false
        repeat(300) { k -> active = active || sensor.update(dt, PetHand(0.6f * sin(k * 0.3f), 0f, 0f)).active }
        assertFalse(active)
    }

    @Test fun `un saut de la main n'est pas un geste`() {
        val sensor = PetSensor()
        sensor.update(dt, PetHand(0f, 0f, 0f))
        assertFalse(sensor.update(dt, PetHand(0.5f, 0f, 40f)).active)
    }

    @Test fun `à côté de sa tête, on ne la caresse pas`() {
        assertFalse(follow(PetSensor(), 3f, stroke(y = 2.2f)).any { it.active })
        assertFalse(follow(PetSensor(), 3f, stroke(cx = 2.5f)).any { it.active })
    }

    @Test fun `la main s'arrête ou s'en va - la caresse cesse d'elle-même, sans attendre`() {
        val afters: List<(Float) -> Pair<Float, Float>?> = listOf({ 0.3f to 0f }, { null })
        for (after in afters) {
            val sensor = PetSensor()
            follow(sensor, 2f, stroke())
            val seen = follow(sensor, 2f, after)
            val stopped = seen.indexOfFirst { !it.active } * dt
            assertTrue("$stopped", stopped > 0.2f)
            assertTrue("$stopped", stopped < PetSensor.FORGET_S)
            assertFalse(seen.last().active)
        }
    }

    @Test fun `une fois caressée, sa tête peut bouger un peu sous la main sans que la caresse cesse`() {
        val sensor = PetSensor()
        follow(sensor, 2f, stroke())
        // la main est passée juste au-delà du bord : la caresse tient
        assertTrue(follow(sensor, 1f, stroke(y = 1.2f)).last().active)
        // mais elle ne commence pas là
        assertFalse(follow(PetSensor(), 3f, stroke(y = 1.2f)).any { it.active })
    }

    @Test fun `elle dit de quel côté de sa tête est la main`() {
        assertTrue(follow(PetSensor(), 2f, stroke(cx = 0.6f, amp = 0.3f)).last().side > 0.3f)
        assertTrue(follow(PetSensor(), 2f, stroke(cx = -0.6f, amp = 0.3f)).last().side < -0.3f)
    }

    @Test fun `une caresse finie dit sa durée, une seule fois, à l'image où elle cesse (ADR 0369)`() {
        val sensor = PetSensor()
        val seen = follow(sensor, 3f, stroke()) + follow(sensor, 2f) { null }
        val ended = seen.filter { it.ended != null }
        assertEquals(1, ended.size)
        val at = seen.indexOf(ended[0])
        assertFalse(ended[0].active)
        assertTrue(seen[at - 1].active)
        // commencée en moins d'une seconde, tenue jusqu'au départ de la main, puis un peu après : entre deux et quatre
        val started = seen.indexOfFirst { it.active }
        assertEquals((at - started) * dt, ended[0].ended!!, 0.05f)
        assertTrue("${ended[0].ended}", ended[0].ended!! > 2f && ended[0].ended!! < 4f)
    }

    @Test fun `ni une main qui passe ni une main posée ne font une caresse finie`() {
        val passing = follow(PetSensor(), 2f) { t -> (-1f + t) to 0f }
        val resting = follow(PetSensor(), 2f) { 0.1f to 0f }
        assertFalse((passing + resting).any { it.ended != null })
    }

    @Test fun `un pas invalide ne casse rien`() {
        val sensor = PetSensor()
        for (step in listOf(0f, -1f, Float.NaN, Float.POSITIVE_INFINITY)) {
            val t = sensor.update(step, PetHand(0.1f, 0f, 0.5f))
            assertFalse(t.active)
            assertTrue(t.side.isFinite())
        }
    }

    // ── Comment elle la prend (PetMood) ─────────────────────────────────

    @Test fun `chacune des 29 émotions a sa réponse`() {
        for (emotion in FaceDriver.EMOTION_NAMES) {
            assertTrue(emotion, PetMood.of(emotion, 0.9f, "awake") in listOf(PetMood.ENJOYS, PetMood.SOOTHED, PetMood.REFUSES))
        }
        assertTrue((PetMood.REFUSING_EMOTIONS + PetMood.SOOTHED_EMOTIONS).all { it in FaceDriver.EMOTION_NAMES })
    }

    @Test fun `d'ordinaire elle aime ça - triste, seule ou inquiète, elle s'apaise`() {
        for (emotion in listOf("neutral", "happy", "love", "curious", "bored", "embarrassed")) {
            assertSame(emotion, PetMood.ENJOYS, PetMood.of(emotion, 0.7f, "awake"))
        }
        for (emotion in listOf("sad", "lonely", "anxious", "scared", "melancholic", "nostalgic")) {
            assertSame(emotion, PetMood.SOOTHED, PetMood.of(emotion, 0.7f, "awake"))
        }
    }

    @Test fun `fâchée, frustrée, dégoûtée ou jalouse, elle se dérobe - à peine agacée, elle se laisse apaiser`() {
        for (emotion in listOf("angry", "frustrated", "disgusted", "jealous")) {
            assertSame(emotion, PetMood.REFUSES, PetMood.of(emotion, 0.8f, "awake"))
            assertSame(emotion, PetMood.SOOTHED, PetMood.of(emotion, 0.3f, "awake"))
        }
    }

    @Test fun `endormie, elle ne se réveille pas - son visage n'en montre rien, quelle que soit son humeur`() {
        for (phase in listOf("light_sleep", "rem", "deep_sleep")) {
            for (emotion in listOf("happy", "angry", "sad")) {
                val mood = PetMood.of(emotion, 0.9f, phase)
                assertSame(PetMood.ASLEEP, mood)
                assertEquals(0f, mood.face)
                assertTrue(mood.lean > 0f)
            }
        }
    }

    // ── Ce que sa tête en fait (PetOverlay) ─────────────────────────────

    /** Fait vivre la couche `seconds` secondes. */
    private fun PetOverlay.hold(seconds: Float, touch: PetTouch, mood: PetMood): PetOverlay {
        repeat((seconds * 60).roundToInt()) { step(dt, touch, mood) }
        return this
    }

    @Test fun `caressée, sa tête s'enfonce, penche vers la main, ses épaules remontent`() {
        // la main à SA gauche
        val o = PetOverlay().hold(2f, PetTouch(true, 0.8f), PetMood.ENJOYS)
        assertTrue(o.pitch > 0.07f)
        assertTrue(o.roll < -0.03f)
        assertTrue(o.yaw > 0.02f)
        assertTrue(o.shrug > 0.02f)
        // la main de l'autre côté : elle penche de l'autre côté
        assertTrue(PetOverlay().hold(2f, PetTouch(true, -0.8f), PetMood.ENJOYS).roll > 0.03f)
        assertTrue(o.face > 0.95f)
        assertTrue(o.blush > 0.95f)
        assertTrue(o.absorbed > 0.95f)
        assertEquals(0f, o.lookAway, 1e-6f)
    }

    @Test fun `apaisée, elle se laisse faire sans le grand sourire`() {
        val o = PetOverlay().hold(2f, PetTouch(true, 0f), PetMood.SOOTHED)
        assertTrue(o.pitch > 0.07f)
        assertTrue(o.face > 0.5f && o.face < 0.8f)
        assertTrue(o.blush < 0.4f)
    }

    @Test fun `fâchée, elle retire sa tête et regarde ailleurs, à l'opposé de la main`() {
        val o = PetOverlay().hold(2f, PetTouch(true, 0.8f), PetMood.REFUSES)
        // la main à sa gauche : le visage tourne à sa droite, la tête s'écarte, le menton se lève
        assertTrue(o.yaw < -0.15f)
        assertTrue(o.roll > 0.03f)
        assertTrue(o.pitch < -0.02f)
        assertEquals(0f, o.shrug)
        assertEquals(0f, o.face)
        assertEquals(0f, o.blush)
        assertTrue(o.refusal > 0.95f)
        assertTrue(o.lookAway < -0.2f)
        // la main au milieu de sa tête : elle se dérobe quand même, d'un côté
        assertTrue(abs(PetOverlay().hold(2f, PetTouch(true, 0f), PetMood.REFUSES).yaw) > 0.15f)
    }

    @Test fun `endormie, sa tête se cale à peine contre la main`() {
        val o = PetOverlay().hold(3f, PetTouch(true, 0.5f), PetMood.ASLEEP)
        assertTrue(o.pitch > 0.01f && o.pitch < 0.05f)
        assertEquals(0f, o.face)
    }

    @Test fun `la main partie, tout revient au repos`() {
        val o = PetOverlay().hold(2f, PetTouch(true, 0.5f), PetMood.ENJOYS)
        o.hold(4f, PetTouch(false, 0.5f), PetMood.ENJOYS)
        assertTrue(o.level < 0.01f)
        assertTrue(abs(o.pitch) < 0.002f)
        // et sans main, elle ne demande rien
        val idle = PetOverlay().hold(1f, PetTouch(false, 0f), PetMood.ENJOYS)
        assertEquals(0f, abs(idle.pitch) + abs(idle.yaw) + abs(idle.roll) + idle.shrug)
    }

    @Test fun `la caresse suivante part de l'humeur du moment, pas du souvenir de la précédente`() {
        val o = PetOverlay().hold(2f, PetTouch(true, 0.5f), PetMood.REFUSES)
        o.hold(6f, PetTouch(false, 0.5f), PetMood.REFUSES)
        o.hold(0.2f, PetTouch(true, 0.5f), PetMood.ENJOYS)
        assertEquals(0f, o.refusal)
        assertTrue(o.face > 0f)
    }

    @Test fun `elle reste discrète et ne saute pas, même si son humeur bascule sous la main`() {
        val o = PetOverlay()
        val head = 1 - PetOverlay.NECK_SHARE
        var before: Triple<Float, Float, Float>? = null
        var fastest = 0f
        repeat(12 * 60) { k ->
            val t = k * dt
            o.step(dt, PetTouch(t < 9f, sin(t * 9f)), if (t > 3f && t < 6f) PetMood.REFUSES else PetMood.ENJOYS)
            val now = Triple(o.pitch * head, o.yaw * head, o.roll * head)
            assertTrue(norm(now.first, now.second, now.third) < 0.25f)
            assertTrue(o.shrug < 0.25f)
            before?.let { b -> fastest = max(fastest, norm(now.first - b.first, now.second - b.second, now.third - b.third) * 60) }
            before = now
        }
        // une tête qui se dérobe est son mouvement le plus vif : bien en deçà d'un geste
        assertTrue("$fastest rad/s", fastest < 1.5f)
    }

    private fun norm(a: Float, b: Float, c: Float) = sqrt(a * a + b * b + c * c)

    // ── Sa tête sur l'image (PetHead, Framing) ──────────────────────────

    @Test fun `la main se mesure depuis sa tête, en rayons - sa gauche à droite de l'image, le haut vers le haut`() {
        val head = PetHead(0.5f, 0.4f, 0.25f)
        assertEquals(PetHand(0f, 0f, 0f), head.hand(0.5f, 0.4f, 0f))
        // un rayon à droite de l'image : à SA gauche ; son chemin compté en rayons lui aussi
        val left = head.hand(0.75f, 0.4f, 0.5f)
        assertEquals(1f, left.x, 1e-6f)
        assertEquals(2f, left.moved, 1e-6f)
        // l'ellipse est plus courte en hauteur : son bord du haut est à un rayon aplati
        assertEquals(1f, head.hand(0.5f, 0.4f - 0.25f * PetHead.FLAT, 0f).y, 1e-6f)
        assertTrue(head.covers(0.6f, 0.38f))
        assertFalse(head.covers(0.9f, 0.4f))
    }

    @Test fun `toucher ses yeux, ce n'est pas toucher sa tête`() {
        for (framing in Framing.entries) {
            val eyes = Vec3(0f, 1.2f, 0f)
            val head = framing.head(eyes, ASPECT)!!
            val at = framing.project(eyes, ASPECT)!!
            assertFalse("$framing", head.covers(at.x, at.y))
            // le dessus de sa tête, au-dessus de ses yeux, si
            val crown = framing.project(eyes + Vec3(0f, PetHead.CROWN_UP, 0f), ASPECT)!!
            assertTrue("$framing", head.covers(crown.x, crown.y))
            assertTrue(crown.y < at.y)
        }
    }

    @Test fun `l'objectif vise le milieu de l'image, sa gauche tombe à droite`() {
        for (framing in Framing.entries) {
            val centre = framing.project(Vec3(0f, framing.aim.toFloat(), 0f), ASPECT)!!
            assertEquals(0.5f, centre.x, 1e-4f)
            assertEquals(0.5f / ASPECT, centre.y, 1e-4f)
            // sa gauche est en x < 0
            assertTrue(framing.project(Vec3(-0.1f, framing.aim.toFloat(), 0f), ASPECT)!!.x > 0.5f)
            assertTrue(framing.project(Vec3(0f, framing.aim.toFloat() + 0.1f, 0f), ASPECT)!!.y < centre.y)
            // derrière l'objectif : nulle part
            assertNull(framing.project(Vec3(0f, 1.2f, -3f), ASPECT))
        }
    }

    @Test fun `le buste cadre de 1,38 m à 0,85 m, comme son objectif le dit`() {
        val top = Framing.BUST.project(Vec3(0f, 1.38f, 0f), ASPECT)!!
        val bottom = Framing.BUST.project(Vec3(0f, 0.85f, 0f), ASPECT)!!
        assertEquals(0f, top.y, 0.02f)
        assertEquals(1f / ASPECT, bottom.y, 0.02f)
        // sa tête, dans sa fenêtre, y tient : le quart de la largeur de chaque côté
        val head = Framing.BUST.head(Vec3(0f, 1.2f, 0f), ASPECT)!!
        assertTrue("${head.radius}", head.radius > 0.2f && head.radius < 0.32f)
        assertTrue(head.y - head.radius * PetHead.FLAT > 0f)
    }

    // ── Le doigt, de l'écran à l'animation (PetFinger) ──────────────────

    @Test fun `sans sa tête à l'image, ni appui dessus ni main`() {
        val finger = PetFinger()
        assertFalse(finger.onHead(0.5f, 0.3f))
        finger.press(0.5f, 0.3f)
        assertNull(finger.take())
    }

    @Test fun `le doigt rend à l'écran la caresse finie, avec sa durée (ADR 0369)`() {
        val told = ArrayList<Float>()
        PetFinger { told += it }.ended(3.5f)
        assertEquals(listOf(3.5f), told)
    }

    @Test fun `le doigt posé puis glissé donne la main de chaque image, son chemin compté une fois`() {
        val finger = PetFinger()
        finger.head = PetHead(0.5f, 0.3f, 0.25f)
        assertTrue(finger.onHead(0.55f, 0.3f))
        assertFalse(finger.onHead(0.5f, 0.9f))
        assertNull(finger.take())
        finger.press(0.5f, 0.3f)
        assertTrue(finger.pressed)
        assertEquals(PetHand(0f, 0f, 0f), finger.take())
        finger.move(0.6f, 0.3f)
        finger.move(0.5f, 0.3f)
        val hand = finger.take()!!
        assertEquals(0f, hand.x, 1e-6f)
        assertEquals(0.8f, hand.moved, 1e-5f)
        assertEquals(0f, finger.take()!!.moved)
        finger.release()
        assertFalse(finger.pressed)
        assertNull(finger.take())
        // un glissé sans appui n'est pas une main
        finger.move(0.7f, 0.3f)
        assertNull(finger.take())
    }

    @Test fun `le doigt qui va et vient sur sa tête, vu par l'objectif, est une caresse`() {
        val finger = PetFinger()
        finger.head = Framing.BUST.head(Vec3(0f, 1.2f, 0f), ASPECT)
        val head = finger.head!!
        val sensor = PetSensor()
        finger.press(head.x, head.y)
        var touch = PetTouch(false, 0f)
        repeat(90) { k ->
            finger.move(head.x + 0.6f * head.radius * sin(2 * PI.toFloat() * 2f * k * dt), head.y)
            touch = sensor.update(dt, finger.take())
        }
        assertTrue(touch.active)
        finger.release()
        repeat(90) { touch = sensor.update(dt, finger.take()) }
        assertFalse(touch.active)
    }

    private companion object {
        /** Le rapport de sa fenêtre du chat (212 × 284). */
        const val ASPECT = 212f / 284f
    }
}
