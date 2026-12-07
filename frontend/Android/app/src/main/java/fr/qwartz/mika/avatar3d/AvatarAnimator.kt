package fr.qwartz.mika.avatar3d

import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.max
import kotlin.math.min

/**
 * Le corps de Mika dans le temps : un mouvement en cours (une attente qui boucle, un geste) et, pendant un
 * changement, le précédent qui s'efface. Le fondu est une interpolation os par os des deux poses (jamais deux images
 * superposées) : une attente qui passe à une autre glisse, un geste démarre d'où le corps était. Deux règles tiennent
 * le corps sans à-coup :
 *  - un changement qui tombe pendant un fondu part de la pose affichée, figée, et non du seul clip qui arrivait :
 *    sinon le corps saute d'un coup de ce mélange au clip seul ;
 *  - un fondu s'allonge quand le chemin à faire est long : un geste qui lève le bras de 90° en 0,2 s claque.
 * Pur : testé sur la JVM. Jumeau d'`animator.ts` (client web).
 */
class AvatarAnimator(private val rig: AvatarRig) {
    val pose: Pose = rig.newPose()
    private val fromPose = rig.newPose()
    /** La pose affichée quand un changement a interrompu un fondu : le nouveau fondu part d'elle. */
    private val heldPose = rig.newPose()
    private var holding = false
    /** La première pose du clip qui arrive, pour mesurer le chemin du fondu. */
    private val targetPose = rig.newPose()
    private val limbs: IntArray = pose.bones.indices.filter { !FINGER.containsMatchIn(pose.bones[it]) }.toIntArray()

    private var current: MotionClip? = null
    private var currentTime = 0f
    private var currentLoop = true
    private var previous: MotionClip? = null
    private var previousTime = 0f
    private var previousLoop = true
    private var previousScale = 1f

    /** La vitesse de lecture du clip en cours (l'humeur la règle, ± le tirage de chaque choix). */
    var timeScale = 1f
    private var fade = 1f
    private var fadeDuration = 0.5f

    /** Le clip en cours, et s'il est fini (un geste joué une fois). */
    val clip: MotionClip? get() = current
    val finished: Boolean get() = current?.let { !currentLoop && currentTime >= it.duration } ?: true
    val time: Float get() = currentTime
    val duration: Float get() = current?.duration ?: 0f

    /** Le temps restant avant la fin du clip en cours, à la vitesse actuelle (l'infini s'il boucle). */
    val remaining: Float
        get() = current?.let { if (currentLoop) Float.POSITIVE_INFINITY else (it.duration - currentTime) / timeScale.coerceAtLeast(1e-4f) }
            ?: 0f

    /**
     * Joue `clip` depuis `at` (son début par défaut), en fondant depuis la pose actuelle sur `fadeSeconds` au moins :
     * plus, si le chemin d'un os jusqu'au clip est trop long pour être fait sans dépasser [FADE_MAX_SPEED].
     * `loop` impose de boucler ou non (un geste « tenu » comme réfléchir boucle, une attente aussi) ; par défaut,
     * ce que dit le mouvement.
     */
    fun play(clip: MotionClip, fadeSeconds: Float = 0.5f, at: Float = 0f, loop: Boolean = clip.loop, timeScale: Float = 1f) {
        if (current != null && fadeSeconds > 0f) {
            if (fade < 1f && (previous != null || holding)) {
                // Un fondu en cours : ce qui est affiché est un mélange, qu'aucun clip seul ne redonne.
                heldPose.copyFrom(pose)
                holding = true
                previous = null
            } else {
                holding = false
                previous = current
                previousTime = currentTime
                previousLoop = currentLoop
                previousScale = this.timeScale
            }
            fade = 0f
            fadeDuration = fadeFor(clip, at, loop, fadeSeconds)
        } else {
            previous = null
            holding = false
            fade = 1f
        }
        current = clip
        currentTime = at
        currentLoop = loop
        this.timeScale = timeScale
    }

    /** La durée du fondu vers `clip` : celle demandée, allongée tant que le plus long chemin d'un os l'exige. */
    private fun fadeFor(clip: MotionClip, at: Float, loop: Boolean, fadeSeconds: Float): Float {
        // Un os que le clip n'écrit pas reste où il est : il n'a pas de chemin à faire.
        targetPose.copyFrom(pose)
        clip.sample(at, targetPose, loop)
        var widest = 0f
        for (i in limbs) {
            val d = min(1f, abs(pose.rotations[i].dot(targetPose.rotations[i])))
            widest = max(widest, 2f * acos(d))
        }
        val needed = SMOOTHSTEP_PEAK * widest / FADE_MAX_SPEED
        return max(fadeSeconds, min(FADE_MAX_SECONDS, needed))
    }

    /** Avance de `dt` secondes et calcule [pose]. */
    fun update(dt: Float): Pose {
        val c = current ?: return pose
        currentTime += dt * timeScale
        c.sample(currentTime, pose, currentLoop)
        val p = previous
        if ((p != null || holding) && fade < 1f) {
            if (p != null) {
                previousTime += dt * previousScale
                p.sample(previousTime, fromPose, previousLoop)
            } else {
                fromPose.copyFrom(heldPose)
            }
            fade = min(1f, fade + dt / fadeDuration)
            // De l'ancienne pose vers la nouvelle, avec une courbe douce.
            val t = fade * fade * (3 - 2 * fade)
            fromPose.blendTowards(pose, t)
            pose.copyFrom(fromPose)
            if (fade >= 1f) {
                previous = null
                holding = false
            }
        }
        return pose
    }

    companion object {
        /** La vitesse de pointe qu'un fondu s'autorise sur un os du buste ou des bras (rad/s) : au-delà, il s'allonge. */
        const val FADE_MAX_SPEED = 6f
        /** Jusqu'où un fondu s'allonge pour s'y tenir (s) ; un fondu demandé plus long le reste. */
        const val FADE_MAX_SECONDS = 0.9f
        /** La pente de pointe de la courbe douce du fondu : une fois et demie sa pente moyenne. */
        private const val SMOOTHSTEP_PEAK = 1.5f
        /** Les doigts ne comptent pas : ils se plient vite, et un poing qui s'ouvre n'a pas à ralentir le bras. */
        private val FINGER = Regex("Thumb|Index|Middle|Ring|Little")
    }
}
