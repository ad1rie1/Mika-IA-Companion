package fr.qwartz.mika.avatar3d

import fr.qwartz.mika.avatar3d.BodyMath.addRotation
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min

/*
 * La caresse — jumelle de `petting.ts` (web) : les deux doivent rester d'accord (ADR 0354). La main (le doigt sur le
 * téléphone, le pointeur sur le web) qui passe et repasse sur le dessus de sa tête, et ce qu'elle en fait sur le
 * moment : sa tête s'incline sous la main, ses yeux se ferment, ses joues rosissent — ou elle se dérobe, fâchée. Le
 * client réagit seul, sur le moment ; la caresse finie, sa durée part au serveur, et elle le sait (ADR 0369).
 *
 * Quatre morceaux, purs : [PetHead] mesure la main depuis sa tête ; [PetSensor] reconnaît la caresse ; [PetMood] dit
 * comment elle la prend, d'après l'humeur que montre son visage ; [PetOverlay] en fait un port de tête et dit au
 * visage et au regard ce qu'ils doivent en montrer. [PetFinger] porte le doigt de l'écran jusqu'à l'animation.
 */

/**
 * La main, mesurée depuis le milieu du dessus de sa tête, en rayons de tête : [x] > 0 vers SA gauche, [y] > 0 vers le
 * haut ; [moved], ce que la main a parcouru depuis l'image d'avant — son chemin à elle, pas celui de la tête dessous.
 */
data class PetHand(val x: Float, val y: Float, val moved: Float)

/**
 * Ce que le capteur rend : est-elle caressée, de quel côté de sa tête est la main (−1 … 1, > 0 à SA gauche), et, à
 * l'image où une caresse cesse, combien de temps elle a duré (s) : ce qui part au serveur (ADR 0369).
 */
data class PetTouch(val active: Boolean, val side: Float, val ended: Float? = null)

/**
 * Le dessus de sa tête sur son image, là où on la caresse : une ellipse, des sourcils au sommet des cheveux. [x], [y] :
 * son milieu ; [radius] : son demi-axe de côté — dans l'unité de qui mesure (des largeurs d'image ici, des pixels sur
 * le web), x vers la droite, y vers le bas.
 */
data class PetHead(val x: Float, val y: Float, val radius: Float) {
    /** La main en ([px], [py]), qui a parcouru [moved] depuis l'image d'avant. À l'écran, sa gauche est à droite. */
    fun hand(px: Float, py: Float, moved: Float): PetHand =
        PetHand((px - x) / radius, (y - py) / (radius * FLAT), moved / radius)

    /** Le point est-il sur sa tête ? */
    fun covers(px: Float, py: Float): Boolean = hand(px, py, 0f).let { hypot(it.x, it.y) <= PetSensor.REACH }

    companion object {
        /** Le milieu de l'ellipse, au-dessus du milieu de ses yeux (m), et son demi-axe de côté (m). */
        const val CROWN_UP = 0.095f
        const val RADIUS = 0.105f

        /** Ce qu'en vaut le demi-axe en hauteur : plus bas, on toucherait ses yeux. */
        const val FLAT = 0.6f
    }
}

/** Reconnaît une caresse : la main qui va et vient sur sa tête, pas celle qui la traverse ni celle qui s'y pose. */
class PetSensor {
    private var travel = 0f
    private var active = false
    private var side = 0f

    /** Depuis quand (s) elle est caressée. */
    private var held = 0f

    /** Une image : `hand`, la main sur son image, ou `null` (ailleurs, ou pas de main). */
    fun update(dt: Float, hand: PetHand?): PetTouch {
        val step = if (dt > 0f && dt.isFinite()) dt else 0f
        val reach = if (active) KEEP_REACH else REACH
        val over = hand != null && hypot(hand.x, hand.y) <= reach
        val moved = if (hand != null && over && hand.moved > 0f) min(MAX_STEP, hand.moved) else 0f
        travel = if (step > 0f && moved / step >= STILL) min(FULL, travel + moved) else max(0f, travel - step * FULL / FORGET_S)
        var ended: Float? = null
        if (!active && travel >= START) {
            active = true
            held = 0f
        } else if (active && travel < STOP) {
            active = false
            ended = held
        } else if (active) {
            held += step
        }
        if (hand != null && over) side += (hand.x.coerceIn(-1f, 1f) - side) * (1 - exp(-step / SIDE_TAU))
        return PetTouch(active, side, ended)
    }

    companion object {
        /** La main est sur sa tête en deçà d'un rayon ; une fois la caresse commencée, la tête bouge dessous : un peu plus. */
        const val REACH = 1f
        const val KEEP_REACH = 1.4f

        /**
         * Le chemin fait sur sa tête (rayons) à partir duquel c'est une caresse : une traversée en ligne droite en fait
         * au plus deux, il faut donc revenir sur ses pas. Sous [STOP], elle cesse ; [FULL] est ce qu'on en retient au plus.
         */
        const val START = 3f
        const val STOP = 1.5f
        const val FULL = 4.5f

        /** La main immobile, ou partie : tout le chemin retenu s'oublie en ce temps (s). */
        const val FORGET_S = 0.9f

        /** En dessous (rayons/s), la main ne bouge pas : posée sur sa tête, elle ne la caresse pas. */
        const val STILL = 0.4f

        /** Au-delà en une image, la main a sauté : ce n'est pas un geste. */
        const val MAX_STEP = 1.5f

        /** Le côté de la main, adouci (s). */
        private const val SIDE_TAU = 0.12f
    }
}

/**
 * Comment elle prend une caresse. [lean] : 1, sa tête va vers la main ; −1, elle s'en écarte. [face] : ce que son
 * visage en montre, les yeux qui se ferment, un sourire doux (0 … 1). [blush] : ce qui lui monte aux joues (0 … 1).
 */
data class PetMood(val lean: Float, val face: Float, val blush: Float) {
    companion object {
        /** Elle aime ça. */
        val ENJOYS = PetMood(1f, 1f, 1f)

        /** Triste, seule, inquiète : elle se laisse faire et s'apaise, sans le grand sourire. */
        val SOOTHED = PetMood(1f, 0.7f, 0.3f)

        /** Fâchée : elle retire sa tête et regarde ailleurs. */
        val REFUSES = PetMood(-1f, 0f, 0f)

        /** Endormie : elle ne se réveille pas ; sa tête se cale à peine contre la main. */
        val ASLEEP = PetMood(0.3f, 0f, 0f)

        /** Les humeurs où elle ne veut pas qu'on la touche, passé [REFUSE_FROM] d'intensité ; en dessous, elle s'apaise. */
        val REFUSING_EMOTIONS: Set<String> = setOf("angry", "frustrated", "disgusted", "jealous")
        const val REFUSE_FROM = 0.45f

        /** Les humeurs qu'une caresse console. */
        val SOOTHED_EMOTIONS: Set<String> = setOf("sad", "lonely", "anxious", "scared", "melancholic", "nostalgic")

        /** Comment elle prend une caresse, d'après l'humeur que montre son visage et son sommeil. */
        fun of(emotion: String, intensity: Float, sleepPhase: String): PetMood = when {
            sleepPhase != BodyContext.AWAKE -> ASLEEP
            emotion in REFUSING_EMOTIONS -> if (intensity >= REFUSE_FROM) REFUSES else SOOTHED
            emotion in SOOTHED_EMOTIONS -> SOOTHED
            else -> ENJOYS
        }
    }
}

/**
 * Ce que la caresse fait de son corps, posé sur le mouvement comme le souffle et la vie : des deltas, jamais un
 * absolu. Tangage > 0 baisse le menton, lacet > 0 tourne vers SA gauche, roulis > 0 penche le haut vers sa droite (les
 * angles du web, que [BodyMath.addRotation] convertit). Les cibles passent par des ressorts : la tête part et se pose,
 * elle ne saute pas.
 */
class PetOverlay {
    private var value = 0f
    private var lean = 1f
    private var faceShare = 1f
    private var blushShare = 1f
    private var dir = 1f
    private val pitchSpring = DampedSpring(9f, 0.8f)
    private val yawSpring = DampedSpring(8f, 0.8f)
    private val rollSpring = DampedSpring(8f, 0.8f)

    /** Le port de tête de l'image (rad), à partager entre la nuque et la tête, et le lever de ses épaules. */
    var pitch = 0f
        private set
    var yaw = 0f
        private set
    var roll = 0f
        private set
    var shrug = 0f
        private set

    /** Combien elle est caressée, adouci (0 … 1). */
    val level: Float get() = value

    /** Ce que son visage en montre (0 … 1) : les yeux fermés, le sourire. */
    val face: Float get() = value * faceShare

    /** Ce qui lui monte aux joues (0 … 1). */
    val blush: Float get() = value * blushShare

    /** Combien elle se dérobe (0 … 1). */
    val refusal: Float get() = value * max(0f, -lean)

    /** Combien elle cesse de suivre la personne des yeux (0 … 1) : ils sont fermés, ou détournés. */
    val absorbed: Float get() = max(face, refusal)

    /** Où partent ses yeux quand elle se dérobe (rad, lacet > 0 vers sa gauche). */
    val lookAway: Float get() = -dir * AWAY_GAZE * refusal

    /** Une image, en nombres seuls : ce que la caresse demande à sa tête et à ses épaules. */
    fun step(dt: Float, touch: PetTouch, mood: PetMood) {
        val step = if (dt > 0f && dt.isFinite()) dt else 0f
        if (value < 0.01f) {
            // au repos, ou à peine commencée : une caresse part de l'humeur du moment, pas du souvenir de la précédente
            lean = mood.lean
            faceShare = mood.face
            blushShare = mood.blush
        } else {
            val k = 1 - exp(-step / MOOD_TAU)
            lean += (mood.lean - lean) * k
            faceShare += (mood.face - faceShare) * k
            blushShare += (mood.blush - blushShare) * k
        }
        val target = if (touch.active) 1f else 0f
        value += (target - value) * (1 - exp(-step / (if (target > value) RISE_S else FALL_S)))
        if (value < 1e-4f && !touch.active) value = 0f

        // de quel côté elle se dérobe : à l'opposé de la main, sans hésiter quand la main est au milieu
        if (touch.side > 0.15f) dir = 1f else if (touch.side < -0.15f) dir = -1f
        val toward = max(0f, lean)
        val away = max(0f, -lean)
        pitch = pitchSpring.step(step, value * (toward * DIP + away * AWAY_LIFT))
        yaw = yawSpring.step(step, value * (toward * TURN * touch.side - away * AWAY_TURN * dir))
        roll = rollSpring.step(step, value * (-toward * TILT * touch.side + away * AWAY_TILT * dir))
        shrug = value * toward * SHRUG
    }

    /** Une image : avance ([step]) et pose le port de tête sur `pose`, déjà écrite par le clip et les couches d'avant. */
    fun update(dt: Float, touch: PetTouch, mood: PetMood, rig: AvatarRig, pose: Pose) {
        step(dt, touch, mood)
        if (abs(pitch) + abs(yaw) + abs(roll) < 1e-5f) return
        // sans nuque (facultative dans la norme VRM), la tête porte tout
        val neck = if (pose["neck"] != null) NECK_SHARE else 0f
        if (neck > 0f) addRotation(rig, pose, "neck", pitch * neck, yaw * neck, roll * neck)
        addRotation(rig, pose, "head", pitch * (1 - neck), yaw * (1 - neck), roll * (1 - neck))
        if (shrug > 1e-5f) {
            addRotation(rig, pose, "leftShoulder", 0f, 0f, shrug)
            addRotation(rig, pose, "rightShoulder", 0f, 0f, -shrug)
        }
    }

    companion object {
        /** La caresse arrive et s'en va (s). */
        const val RISE_S = 0.35f
        const val FALL_S = 0.55f

        /** Son humeur change sous la main : la réaction suit, sans sauter (s). */
        private const val MOOD_TAU = 0.4f

        /** Sa tête sous la main (rad) : elle s'enfonce, penche vers la main, et son visage la suit un peu. */
        const val DIP = 0.1f
        const val TILT = 0.07f
        const val TURN = 0.05f

        /** Ses épaules remontent un peu. */
        const val SHRUG = 0.03f

        /** Elle se dérobe (rad) : le visage tourné à l'opposé de la main, la tête écartée, le menton levé. */
        const val AWAY_TURN = 0.26f
        const val AWAY_TILT = 0.06f
        const val AWAY_LIFT = -0.04f

        /** Ses yeux partent alors plus loin que sa tête (rad). */
        const val AWAY_GAZE = 0.3f

        /** Le partage du port de tête entre la nuque et la tête. */
        const val NECK_SHARE = 0.4f
    }
}

/**
 * Le doigt sur son image, de l'écran à l'animation. L'écran le pose ([press], [move], [release]) ; l'animation le lit
 * à chaque image ([take]) et y publie où est sa tête ([head]), pour que l'écran sache si un appui tombe dessus
 * ([onHead]). Les positions sont en largeurs d'image depuis son coin en haut à gauche, x vers la droite, y vers le bas.
 * Un seul fil : le principal, celui des gestes et de l'image.
 */
class PetFinger(
    /** La caresse finie, sa durée (s) : l'écran du chat la dit au serveur (ADR 0369). */
    private val petted: (Float) -> Unit = {},
) {
    /** Sa tête sur son image, telle que la dernière image l'a posée ; `null` tant qu'elle n'est pas là. */
    var head: PetHead? = null

    /** Le lecteur embarqué reçoit les gestes à leur arrivée. Filament les consomme à chaque image. */
    internal var onTouch: (() -> Unit)? = null

    private var at: Pair<Float, Float>? = null
    private var travel = 0f

    /** Le doigt est-il posé pour la caresser ? */
    val pressed: Boolean get() = at != null

    /** Un appui en ([x], [y]) tombe-t-il sur sa tête ? */
    fun onHead(x: Float, y: Float): Boolean = head?.covers(x, y) ?: false

    fun press(x: Float, y: Float) {
        at = x to y
        travel = 0f
        onTouch?.invoke()
    }

    fun move(x: Float, y: Float) {
        val from = at ?: return
        travel += hypot(x - from.first, y - from.second)
        at = x to y
        onTouch?.invoke()
    }

    fun release() {
        at = null
        travel = 0f
        onTouch?.invoke()
    }

    /** L'animation a vu une caresse finir, qui a duré [seconds] : une fois par caresse. */
    fun ended(seconds: Float) = petted(seconds)

    /** La main de cette image, mesurée depuis sa tête ; `null` sans doigt ou sans tête. Son chemin est consommé. */
    fun take(): PetHand? {
        val p = at ?: return null
        val moved = travel
        travel = 0f
        val h = head ?: return null
        if (!(h.radius > 0f)) return null
        return h.hand(p.first, p.second, moved)
    }
}
