package fr.qwartz.mika.avatar3d

import kotlin.math.ceil
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Les cheveux et les vêtements qui bougent : les « ressorts » du VRM 0.x (`secondaryAnimation`), simulés comme
 * three-vrm le fait (`VRMSpringBoneJoint.update`) — chaque articulation garde la position de sa pointe ; à chaque
 * pas, l'inertie (amortie), le rappel vers sa forme de repos, la gravité, puis la longueur conservée et les
 * sphères du corps qu'elle ne traverse pas.
 *
 * Le modèle livre ses ressorts sans gravité (rigidité 1, gravité 0) : au repos les couettes gardent leur forme,
 * mais dès qu'elle bouge plus rien ne les retient, elles flottent comme dans l'eau. Les réglages par famille sont
 * donc ceux qu'Unity leur a rendus (`SpringTuning.cs` du client Unity, tag `avant-menage`), pour que
 * les deux clients aient les mêmes cheveux. Pur : testé sur la JVM.
 *
 * Écrit en nombres, pas en [Vec3] ni [Quat] : 198 articulations à 60 images par seconde faisaient 22 Mo d'objets par
 * seconde, et le ramasse-miettes tournait tant qu'elle était à l'écran.
 */
class SpringBones(private val doc: VrmDocument, private val rig: AvatarRig, tuning: Map<String, Tuning> = UNITY_TUNING) {

    /** Rigidité, gravité, amortissement d'une famille (le `comment` de son groupe dans le VRM). */
    data class Tuning(val stiffness: Float, val gravity: Float, val drag: Float)

    private class Settings(val stiffness: Float, val gravityPower: Float, val gravityDir: Vec3, val drag: Float, val hitRadius: Float)

    /** Les sphères d'un groupe, attachées à `node` : (x, y, z, rayon) bout à bout. */
    private class Spheres(val node: Int, val values: FloatArray)

    private class Joint(
        val node: Int,
        val parent: Int,
        val settings: Settings,
        val colliders: Array<Spheres>,
        val initialLocalRotation: Quat,
        val translation: Vec3,
        /** La pointe dans le repère de l'os : la position de son premier enfant (ou 7 cm dans son prolongement). */
        val childLocal: Vec3,
    ) {
        val boneAxis = childLocal.normalized()
        /** Le même, tel que [Quat.between] le renormalise. */
        val fromAxis = boneAxis.normalized()
        val length = childLocal.length()

        /** Sa pointe en monde, au pas d'avant et maintenant. */
        var px = 0f
        var py = 0f
        var pz = 0f
        var cx = 0f
        var cy = 0f
        var cz = 0f
        var localRotation = initialLocalRotation
    }

    private val joints: List<Joint>
    private val jointOf = arrayOfNulls<Joint>(doc.nodes.size)

    /** Par nœud : son orientation (x, y, z, w) puis sa position monde, valables si [seen] porte le pas en cours. */
    private val world = FloatArray(STRIDE * doc.nodes.size)
    private val seen = IntArray(doc.nodes.size)
    private var pass = 1
    private var initialized = false

    init {
        val list = ArrayList<Joint>()
        for (group in doc.springGroups) {
            val t = tuning[group.comment]
            val settings = Settings(
                stiffness = t?.stiffness ?: group.stiffness,
                gravityPower = t?.gravity ?: group.gravityPower,
                gravityDir = group.gravityDir,
                drag = t?.drag ?: group.dragForce,
                hitRadius = group.hitRadius,
            )
            val colliders = group.colliderGroups.mapNotNull { doc.colliderGroups.getOrNull(it) }.map { g ->
                Spheres(g.node, g.spheres.flatMap { (o, r) -> listOf(o.x, o.y, o.z, r) }.toFloatArray())
            }.toTypedArray()
            for (root in group.roots) {
                // Toute la descendance de la racine, parents d'abord (comme `root.traverse`).
                val stack = ArrayDeque(listOf(root))
                while (stack.isNotEmpty()) {
                    val n = stack.removeFirst()
                    val node = doc.nodes[n]
                    val parent = node.parent ?: continue
                    val child = doc.children[n]?.firstOrNull()
                    val childLocal = child?.let { doc.nodes[it].translation } ?: node.translation.normalized() * 0.07f
                    if (childLocal.length() > 1e-6f && jointOf[n] == null) {
                        val j = Joint(n, parent, settings, colliders, node.rotation, node.translation, childLocal)
                        jointOf[n] = j
                        list.add(j)
                    }
                    doc.children[n]?.let { stack.addAll(it) }
                }
            }
        }
        joints = list
    }

    val jointCount: Int get() = joints.size

    /** Les rotations locales calculées au dernier [update] : nœud → rotation. */
    fun forEachLocal(block: (node: Int, translation: Vec3, rotation: Quat) -> Unit) {
        for (j in joints) block(j.node, j.translation, j.localRotation)
    }

    /**
     * Avance la simulation de `dt` secondes, une fois le squelette posé ([AvatarRig.solve] déjà appelé pour cette
     * image). Par pas de 1/60 s au plus : un téléphone qui saute des images ne fait pas exploser les mèches.
     */
    fun update(dt: Float) {
        if (dt <= 0f) return
        if (!initialized) {
            reset()
            initialized = true
        }
        val steps = ceil(min(dt, MAX_DT) / STEP).toInt().coerceAtLeast(1)
        val h = min(dt, MAX_DT) / steps
        repeat(steps) {
            pass++
            for (i in joints.indices) step(joints[i], h)
        }
    }

    /** Remet chaque mèche dans sa forme de repos, à la pose actuelle (au chargement, après un saut de pose). */
    fun reset() {
        pass++
        for (j in joints) {
            j.localRotation = j.initialLocalRotation
            val at = locate(j.node)
            rotate(world[at], world[at + 1], world[at + 2], world[at + 3], j.childLocal.x, j.childLocal.y, j.childLocal.z) { x, y, z ->
                j.cx = world[at + 4] + x
                j.cy = world[at + 5] + y
                j.cz = world[at + 6] + z
            }
            j.px = j.cx
            j.py = j.cy
            j.pz = j.cz
        }
        pass++
    }

    private fun step(j: Joint, dt: Float) {
        val w = world
        val p = locate(j.parent)
        val qx = w[p]
        val qy = w[p + 1]
        val qz = w[p + 2]
        val qw = w[p + 3]
        var ox = w[p + 4]
        var oy = w[p + 5]
        var oz = w[p + 6]
        rotate(qx, qy, qz, qw, j.translation.x, j.translation.y, j.translation.z) { x, y, z ->
            ox += x
            oy += y
            oz += z
        }
        // sa forme de repos, sous son parent : l'orientation de l'os, et son axe
        val i = j.initialLocalRotation
        val rx = qw * i.x + qx * i.w + qy * i.z - qz * i.y
        val ry = qw * i.y - qx * i.z + qy * i.w + qz * i.x
        val rz = qw * i.z + qx * i.y - qy * i.x + qz * i.w
        val rw = qw * i.w - qx * i.x - qy * i.y - qz * i.z
        val s = j.settings
        val keep = 1f - s.drag
        val pull = s.stiffness * dt
        val weight = s.gravityPower * dt
        var nx = 0f
        var ny = 0f
        var nz = 0f
        rotate(rx, ry, rz, rw, j.boneAxis.x, j.boneAxis.y, j.boneAxis.z) { x, y, z ->
            nx = j.cx + (j.cx - j.px) * keep + x * pull + s.gravityDir.x * weight
            ny = j.cy + (j.cy - j.py) * keep + y * pull + s.gravityDir.y * weight
            nz = j.cz + (j.cz - j.pz) * keep + z * pull + s.gravityDir.z * weight
        }
        // la longueur conservée : la pointe revient sur sa sphère
        direction(nx - ox, ny - oy, nz - oz) { x, y, z ->
            nx = ox + x * j.length
            ny = oy + y * j.length
            nz = oz + z * j.length
        }
        // Les sphères du corps : la pointe ne les traverse pas.
        for (g in j.colliders) {
            val c = locate(g.node)
            val v = g.values
            var k = 0
            while (k < v.size) {
                rotate(w[c], w[c + 1], w[c + 2], w[c + 3], v[k], v[k + 1], v[k + 2]) { x, y, z ->
                    val dx = nx - (w[c + 4] + x)
                    val dy = ny - (w[c + 5] + y)
                    val dz = nz - (w[c + 6] + z)
                    val dist = sqrt(dx * dx + dy * dy + dz * dz) - (v[k + 3] + s.hitRadius)
                    if (dist < 0f) {
                        direction(dx, dy, dz) { ax, ay, az ->
                            nx += ax * -dist
                            ny += ay * -dist
                            nz += az * -dist
                        }
                        direction(nx - ox, ny - oy, nz - oz) { ax, ay, az ->
                            nx = ox + ax * j.length
                            ny = oy + ay * j.length
                            nz = oz + az * j.length
                        }
                    }
                }
                k += SPHERE
            }
        }
        j.px = j.cx
        j.py = j.cy
        j.pz = j.cz
        j.cx = nx
        j.cy = ny
        j.cz = nz
        // La rotation qui amène l'axe de repos sur la nouvelle pointe, exprimée dans le repère de repos de l'os.
        rotate(-rx, -ry, -rz, rw, nx - ox, ny - oy, nz - oz) { x, y, z ->
            direction(x, y, z) { tx, ty, tz -> j.localRotation = bend(j, tx, ty, tz) }
        }
        val l = j.localRotation
        val at = STRIDE * j.node
        w[at] = qw * l.x + qx * l.w + qy * l.z - qz * l.y
        w[at + 1] = qw * l.y - qx * l.z + qy * l.w + qz * l.x
        w[at + 2] = qw * l.z + qx * l.y - qy * l.x + qz * l.w
        w[at + 3] = qw * l.w - qx * l.x - qy * l.y - qz * l.z
        w[at + 4] = ox
        w[at + 5] = oy
        w[at + 6] = oz
        seen[j.node] = pass
    }

    /** `repos · entre(axe de repos, direction)`, normalisé : [Quat.between] écrit à plat, hors de ses deux cas limites. */
    private fun bend(j: Joint, toX: Float, toY: Float, toZ: Float): Quat {
        val i = j.initialLocalRotation
        val a = j.fromAxis
        var bend = Quat.IDENTITY
        direction(toX, toY, toZ) { bx, by, bz ->
            val d = a.x * bx + a.y * by + a.z * bz
            if (d < -0.999999f) {
                bend = (i * Quat.between(j.boneAxis, Vec3(toX, toY, toZ))).normalized()
            } else {
                var x = 0f
                var y = 0f
                var z = 0f
                var w = 1f
                if (d <= 0.999999f) {
                    x = a.y * bz - a.z * by
                    y = a.z * bx - a.x * bz
                    z = a.x * by - a.y * bx
                    w = 1f + d
                    val n = sqrt(x * x + y * y + z * z + w * w)
                    x /= n
                    y /= n
                    z /= n
                    w /= n
                }
                val mx = i.w * x + i.x * w + i.y * z - i.z * y
                val my = i.w * y - i.x * z + i.y * w + i.z * x
                val mz = i.w * z + i.x * y - i.y * x + i.z * w
                val mw = i.w * w - i.x * x - i.y * y - i.z * z
                val n = sqrt(mx * mx + my * my + mz * mz + mw * mw)
                bend = if (n < 1e-9f) Quat.IDENTITY else Quat(mx / n, my / n, mz / n, mw / n)
            }
        }
        return bend
    }

    /**
     * Où lire dans [world] l'orientation et la position d'un nœud, calculées au besoin pour ce pas : le squelette, une
     * mèche déjà simulée, ou le repos sous son parent.
     */
    private fun locate(node: Int): Int {
        val at = STRIDE * node
        if (seen[node] == pass) return at
        seen[node] = pass
        val w = world
        val rigRot = rig.nodeRotation(node)
        val rigPos = rig.nodePosition(node)
        if (rigRot != null && rigPos != null) {
            put(at, rigRot, rigPos)
            return at
        }
        val n = doc.nodes[node]
        val l = jointOf[node]?.localRotation ?: n.rotation
        if (n.parent == null) {
            put(at, l, n.translation)
            return at
        }
        val p = locate(n.parent)
        val qx = w[p]
        val qy = w[p + 1]
        val qz = w[p + 2]
        val qw = w[p + 3]
        w[at] = qw * l.x + qx * l.w + qy * l.z - qz * l.y
        w[at + 1] = qw * l.y - qx * l.z + qy * l.w + qz * l.x
        w[at + 2] = qw * l.z + qx * l.y - qy * l.x + qz * l.w
        w[at + 3] = qw * l.w - qx * l.x - qy * l.y - qz * l.z
        rotate(qx, qy, qz, qw, n.translation.x, n.translation.y, n.translation.z) { x, y, z ->
            w[at + 4] = w[p + 4] + x
            w[at + 5] = w[p + 5] + y
            w[at + 6] = w[p + 6] + z
        }
        return at
    }

    private fun put(at: Int, r: Quat, p: Vec3) {
        world[at] = r.x
        world[at + 1] = r.y
        world[at + 2] = r.z
        world[at + 3] = r.w
        world[at + 4] = p.x
        world[at + 5] = p.y
        world[at + 6] = p.z
    }

    /** [Quat.rotate], sans objet. */
    private inline fun rotate(
        qx: Float, qy: Float, qz: Float, qw: Float, x: Float, y: Float, z: Float,
        out: (Float, Float, Float) -> Unit,
    ) {
        val tx = (qy * z - qz * y) * 2f
        val ty = (qz * x - qx * z) * 2f
        val tz = (qx * y - qy * x) * 2f
        out(
            x + tx * qw + (qy * tz - qz * ty),
            y + ty * qw + (qz * tx - qx * tz),
            z + tz * qw + (qx * ty - qy * tx),
        )
    }

    /** [Vec3.normalized], sans objet. */
    private inline fun direction(x: Float, y: Float, z: Float, out: (Float, Float, Float) -> Unit) {
        val l = sqrt(x * x + y * y + z * z)
        if (l < 1e-9f) out(x, y, z) else (1f / l).let { out(x * it, y * it, z * it) }
    }

    companion object {
        const val STEP = 1f / 60f
        const val MAX_DT = 0.1f

        /** Les nombres d'un nœud dans [world], et d'une sphère dans un groupe. */
        private const val STRIDE = 7
        private const val SPHERE = 4

        /** `SpringTuning.cs` (Unity) : rigidité, gravité, amortissement par famille. */
        val UNITY_TUNING: Map<String, Tuning> = mapOf(
            "HairTail" to Tuning(1.6f, 0.6f, 0.85f),
            "HairFront" to Tuning(2.2f, 0.12f, 0.8f),
            "HairSide" to Tuning(1.8f, 0.3f, 0.82f),
            "HairOthers" to Tuning(2.0f, 0.1f, 0.75f),
            "HairRibbon" to Tuning(1.6f, 0.15f, 0.72f),
            "Generated by VRMSkirtTool 1.1.2" to Tuning(1.4f, 0.15f, 0.65f),
            "Cloth" to Tuning(1.3f, 0.2f, 0.65f),
            "Cable" to Tuning(1.2f, 0.25f, 0.7f),
        )
    }
}
