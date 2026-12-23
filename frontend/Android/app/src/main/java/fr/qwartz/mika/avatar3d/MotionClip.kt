package fr.qwartz.mika.avatar3d

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.InputStream
import java.util.zip.GZIPInputStream
import kotlin.math.floor
import kotlin.math.sqrt

/**
 * La pose du corps : pour chaque os humanoïde, son changement d'orientation depuis la T-pose de repos, en repère
 * monde glTF ; plus la position des hanches. C'est la forme des mouvements de l'atelier, ramenée dans le repère du
 * VRM — et ce que les couches procédurales (souffle, regard, port de tête) modifient avant le squelette.
 */
class Pose(val bones: Array<String>) {
    val rotations: Array<Quat> = Array(bones.size) { Quat.IDENTITY }
    var hips: Vec3 = Vec3.ZERO
    private val index = bones.withIndex().associate { (i, b) -> b to i }

    fun indexOf(bone: String): Int = index[bone] ?: -1
    operator fun get(bone: String): Quat? = index[bone]?.let { rotations[it] }
    operator fun set(bone: String, q: Quat) {
        index[bone]?.let { rotations[it] = q }
    }

    /** Applique une rotation monde supplémentaire à `bone` (et à lui seul : le squelette fera suivre ses enfants). */
    fun rotateWorld(bone: String, q: Quat) {
        val i = index[bone] ?: return
        rotations[i] = (q * rotations[i]).normalized()
    }

    fun copyFrom(o: Pose) {
        for (i in bones.indices) rotations[i] = o.rotations[o.indexOf(bones[i])]
        hips = o.hips
    }

    /** Fond `o` dans cette pose, à la part `t` (0 : celle-ci, 1 : `o`). */
    fun blendTowards(o: Pose, t: Float) {
        for (i in bones.indices) {
            val j = o.indexOf(bones[i])
            if (j >= 0) rotations[i] = rotations[i].slerp(o.rotations[j], t)
        }
        hips = hips.lerp(o.hips, t)
    }
}

/**
 * Un mouvement de l'atelier (`frontend/Assets/atelier/motions/<nom>.json.gz`) :
 * pour chaque image, la position des hanches et l'orientation monde de chaque os humanoïde, en repère Blender
 * (Z en haut, le personnage regarde −Y), quaternions écrits (w, x, y, z).
 *
 * Le VRM a pour repos une T-pose aux rotations nulles : l'orientation d'un os dans le VRM est donc exactement son
 * changement depuis le repos de l'atelier, ramené en glTF par (x, y, z) → (−x, z, y) — vérifié sur les positions
 * de repos des os (hanches, tête, mains, pieds) à 0,1 mm près.
 *
 * Les images sont rangées bout à bout dans un seul tableau, que le jumeau en miroir partage : les 59 mouvements tiennent
 * en 9 Mo, lus sans passer par un arbre JSON ([MotionNumbers]).
 */
class MotionClip private constructor(
    val name: String,
    val fps: Float,
    val loop: Boolean,
    val bones: Array<String>,
    val frameCount: Int,
    /** Par image : hanches (3) puis, par os, le changement depuis le repos en glTF (x, y, z, w). */
    private val data: FloatArray,
    /** Le jumeau en miroir : de quel os de [data] chaque os prend sa rotation ; `null` : le mouvement tel quel. */
    private val twin: IntArray? = null,
) {
    val duration: Float get() = (frameCount - 1).coerceAtLeast(1) / fps

    /** Où va chaque os dans la dernière pose servie (toutes celles d'un squelette partagent leur liste d'os). */
    private var mappedTo: Array<String>? = null
    private var map = IntArray(0)

    private fun mapTo(out: Pose): IntArray {
        if (mappedTo !== out.bones) {
            map = IntArray(bones.size) { out.indexOf(bones[it]) }
            mappedTo = out.bones
        }
        return map
    }

    /**
     * La pose au temps `t` (secondes) : bouclée ou bornée, interpolée entre les deux images voisines. Une boucle dure
     * [duration] : l'atelier la ferme, sa dernière image redit la première (comme `atelierClip.ts`) — la rejouer
     * figeait la pose une image à chaque tour.
     */
    fun sample(t: Float, out: Pose, loop: Boolean = this.loop) {
        val n = frameCount
        var pos = t * fps
        if (loop) {
            val period = (n - 1).coerceAtLeast(1).toFloat()
            pos %= period
            if (pos < 0) pos += period
        } else {
            pos = pos.coerceIn(0f, (n - 1).toFloat())
        }
        val i = floor(pos).toInt().coerceIn(0, n - 1)
        val j = (i + 1).coerceAtMost(n - 1)
        val f = pos - i
        val stride = stride(bones.size)
        val a = i * stride
        val b = j * stride
        // Le miroir (le plan x = 0) : les hanches de l'autre côté, (x, y, z, w) → (x, −y, −z, w).
        val s = if (twin == null) 1f else -1f
        val d = data
        out.hips = Vec3(s * (d[a] + (d[b] - d[a]) * f), d[a + 1] + (d[b + 1] - d[a + 1]) * f, d[a + 2] + (d[b + 2] - d[a + 2]) * f)
        val to = mapTo(out)
        for (k in bones.indices) {
            val at = to[k]
            if (at < 0) continue
            val o = 3 + 4 * (if (twin == null) k else twin[k])
            val p = a + o
            val q = b + o
            out.rotations[at] = Quat.slerp(
                d[p], s * d[p + 1], s * d[p + 2], d[p + 3],
                d[q], s * d[q + 1], s * d[q + 2], d[q + 3], f,
            )
        }
    }

    /**
     * Le jumeau en miroir (gauche ↔ droite), comme `clipMirror.ts` le fait sur le web : un clip qui revient toujours du
     * même côté se reconnaît ; son miroir double chaque attente pour rien. Le plan de symétrie est x = 0 (sa droite
     * est +X) : une rotation (x, y, z, w) devient (x, −y, −z, w), l'os gauche prend la rotation de l'os droit, les
     * hanches passent de l'autre côté. Il relit les images de celui-ci : rien n'est recopié.
     */
    fun mirrored(): MotionClip {
        val other = if (twin != null) null else {
            IntArray(bones.size) { k -> bones.indexOf(mirrorBone(bones[k])).takeIf { it >= 0 } ?: k }
        }
        return MotionClip(name + MIRROR_SUFFIX, fps, loop, bones, frameCount, data, other)
    }

    companion object {
        private val JSON = Json { ignoreUnknownKeys = true }
        const val MIRROR_SUFFIX = "~m"

        /** Les nombres d'une image : les hanches, puis quatre par os. */
        private fun stride(bones: Int) = 3 + 4 * bones

        fun mirrorBone(bone: String): String = when {
            bone.startsWith("left") -> "right" + bone.removePrefix("left")
            bone.startsWith("right") -> "left" + bone.removePrefix("right")
            else -> bone
        }

        /** Le nom du clip du manifeste dont `name` est issu (lui-même, ou le jumeau en miroir). */
        fun baseName(name: String): String = name.removeSuffix(MIRROR_SUFFIX)

        fun read(input: InputStream, gzipped: Boolean = true): MotionClip =
            parse((if (gzipped) GZIPInputStream(input, 1 shl 16) else input).use { it.readBytes() })

        fun parse(text: String): MotionClip = parse(text.encodeToByteArray())

        /** Les images d'abord, lues sans arbre ; le reste du fichier (les os, leur repos) est court : le JSON ordinaire. */
        private fun parse(json: ByteArray): MotionClip {
            val numbers = MotionNumbers.read(json)
            val o = JSON.parseToJsonElement(numbers.rest).jsonObject
            val bones = o["bones"]!!.jsonArray.map { it.jsonPrimitive.content }.toTypedArray()
            val stride = stride(bones.size)
            require(numbers.rows == 0 || numbers.width == stride) { "un mouvement dont les images n'ont pas tous leurs os" }
            val rest = o["rest"]!!.jsonObject
            // Le repos de chaque os en Blender, inversé une fois.
            val restInv = Array(bones.size) { k ->
                val q = rest[bones[k]]!!.jsonObject["q"]!!.jsonArray.map { it.jsonPrimitive.double.toFloat() }
                Quat(q[1], q[2], q[3], q[0]).normalized().inverse()
            }
            for (row in 0 until numbers.rows) toGltf(numbers.values, row * stride, restInv)
            return MotionClip(
                name = o["name"]?.jsonPrimitive?.content.orEmpty(),
                fps = o["fps"]?.jsonPrimitive?.int?.toFloat() ?: 30f,
                loop = o["loop"]?.jsonPrimitive?.boolean ?: false,
                bones = bones,
                frameCount = numbers.rows,
                data = numbers.values,
            )
        }

        /**
         * Une image du fichier (Blender, quaternions (w, x, y, z), orientations monde) ramenée sur place en glTF
         * (x, y, z, w), depuis le repos. Blender (x, y, z) → glTF (−x, z, y) : une rotation propre, qui change aussi les
         * axes des quaternions. Écrit à plat : 2,2 millions de nombres, sans un objet par os et par image.
         */
        private fun toGltf(v: FloatArray, at: Int, restInv: Array<Quat>) {
            val hipsY = v[at + 1]
            v[at] = -v[at]
            v[at + 1] = v[at + 2]
            v[at + 2] = hipsY
            for (k in restInv.indices) {
                val s = at + 3 + 4 * k
                val w = v[s]
                val x = v[s + 1]
                val y = v[s + 2]
                val z = v[s + 3]
                val r = restInv[k]
                // monde × repos⁻¹
                val dx = w * r.x + x * r.w + y * r.z - z * r.y
                val dy = w * r.y - x * r.z + y * r.w + z * r.x
                val dz = w * r.z + x * r.y - y * r.x + z * r.w
                val dw = w * r.w - x * r.x - y * r.y - z * r.z
                val n = sqrt(dx * dx + dy * dy + dz * dz + dw * dw)
                val flat = n < 1e-9f
                v[s] = if (flat) 0f else -(dx / n)
                v[s + 1] = if (flat) 0f else dz / n
                v[s + 2] = if (flat) 0f else dy / n
                v[s + 3] = if (flat) 1f else dw / n
            }
        }
    }
}
