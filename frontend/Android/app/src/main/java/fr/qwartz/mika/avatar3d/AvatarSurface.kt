package fr.qwartz.mika.avatar3d

import android.content.Context
import android.os.Build
import android.view.Choreographer
import android.view.Surface
import android.view.TextureView
import com.google.android.filament.Camera
import com.google.android.filament.ColorGrading
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.Renderer
import com.google.android.filament.SwapChain
import com.google.android.filament.ToneMapper
import com.google.android.filament.View
import com.google.android.filament.Viewport
import com.google.android.filament.android.DisplayHelper
import com.google.android.filament.android.UiHelper
import com.google.android.filament.gltfio.AssetLoader
import com.google.android.filament.gltfio.FilamentAsset
import com.google.android.filament.gltfio.ResourceLoader
import com.google.android.filament.gltfio.UbershaderProvider
import com.google.android.filament.utils.Utils
import java.nio.ByteBuffer
import kotlin.math.tan

/**
 * Mika en 3D native : Filament rend le VRM dans une `TextureView` transparente, posée sur la lumière du fond
 * comme les portraits l'étaient. Un seul fil (le principal), [maxFps] images par seconde tant que la vue est
 * visible, aucune quand elle ne l'est pas ; [onFrame] pose le squelette et le visage juste avant.
 *
 * Elle ne dépend d'aucune vue : [attach] la pose dans une, [detach] l'en retire, le modèle restant chargé ([AvatarKeeper]).
 */
class AvatarSurface(context: Context) : Choreographer.FrameCallback {

    // Sans la mesure : un fil de plus, réveillé à chaque image pour chronométrer la carte graphique, et que rien ne lit ici.
    val engine: Engine = Engine.Builder().feature("engine.frame_info.disable_gpu_complete_metric", true).build()
    private val renderer: Renderer = engine.createRenderer()
    private val scene = engine.createScene()
    private val view: View = engine.createView()
    private val cameraEntity = EntityManager.get().create()
    private val camera: Camera = engine.createCamera(cameraEntity)
    private val uiHelper = UiHelper(UiHelper.ContextErrorPolicy.DONT_CHECK)
    private val displayHelper = DisplayHelper(context)
    private var swapChain: SwapChain? = null
    private var host: TextureView? = null
    private val materials = UbershaderProvider(engine)
    private val loader = AssetLoader(engine, materials, EntityManager.get())
    private val resources = ResourceLoader(engine)
    private val choreographer = Choreographer.getInstance()
    private var running = false
    private var loading = false
    private var loadStartedAt = 0L

    /** Le temps qu'a pris le chargement (ms), une fois prêt. */
    var loadMillis = 0L
        private set
    private var width = 1
    private var height = 1

    var asset: FilamentAsset? = null
        private set
    var vrm: VrmDocument? = null
        private set

    /**
     * Le plafond d'images par seconde ([Pace]). Entre deux images, rien ne se réveille : un écran à 120 Hz appellerait
     * sinon 120 fois par seconde pour n'en dessiner que 30, et ne pourrait pas ralentir lui-même.
     */
    var maxFps = Pace.FULL
        set(value) {
            if (field == value) return
            field = value
            tellScreen()
        }
    private var lastRenderNanos = 0L

    /** Ce que l'objectif cadre : de la tête à mi-cuisse (les studios), ou sa tête et ses épaules (sa fenêtre du chat). */
    var framing: Framing = Framing.FULL
        set(value) {
            field = value
            frame()
        }

    /** Appelé à chaque image, avant le rendu : l'animation pose les os et les morphoses ici. */
    var onFrame: ((frameTimeNanos: Long) -> Unit)? = null

    /** Le modèle est chargé, textures comprises. */
    var onReady: (() -> Unit)? = null

    init {
        view.scene = scene
        view.camera = camera
        // Transparente : la lumière de l'humeur, dessinée par Compose, passe derrière elle.
        view.blendMode = View.BlendMode.TRANSLUCENT
        renderer.clearOptions = renderer.clearOptions.apply {
            clear = true
            clearColor = doubleArrayOf(0.0, 0.0, 0.0, 0.0)
        }
        // Les matériaux du VRM sont « unlit » (toon) : ni tone mapping filmique ni exposition, les couleurs
        // de la texture telles quelles.
        view.colorGrading = ColorGrading.Builder().toneMapper(ToneMapper.Linear()).build(engine)
        camera.setExposure(1f)
        view.multiSampleAntiAliasingOptions = view.multiSampleAntiAliasingOptions.apply {
            enabled = true
            sampleCount = 4
        }
        uiHelper.isOpaque = false
        uiHelper.renderCallback = object : UiHelper.RendererCallback {
            override fun onNativeWindowChanged(surface: Surface) {
                swapChain?.let { engine.destroySwapChain(it) }
                swapChain = engine.createSwapChain(surface, uiHelper.swapChainFlags)
                host?.display?.let { displayHelper.attach(renderer, it) }
            }

            override fun onDetachedFromSurface() {
                displayHelper.detach()
                swapChain?.let {
                    engine.destroySwapChain(it)
                    engine.flushAndWait()
                }
                swapChain = null
            }

            override fun onResized(w: Int, h: Int) {
                width = w.coerceAtLeast(1)
                height = h.coerceAtLeast(1)
                view.viewport = Viewport(0, 0, width, height)
                frame()
            }
        }
    }

    /** Dessiner dans cette vue ; celle d'avant, s'il y en a une, est quittée. */
    fun attach(textureView: TextureView) {
        detach()
        host = textureView
        textureView.isOpaque = false
        uiHelper.attachTo(textureView)
        tellScreen()
    }

    /** Dire à l'écran (Android 15 et plus) la cadence qu'elle demande : seule à bouger, il peut descendre jusque-là. */
    private fun tellScreen() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.VANILLA_ICE_CREAM) host?.requestedFrameRate = maxFps.toFloat()
    }

    /** Quitter la vue : plus aucune image, mais le modèle et l'animation restent prêts pour la suivante. */
    fun detach() {
        stop()
        val view = host ?: return
        host = null
        uiHelper.detach()
        // La vue quittée meurt après coup : elle ne doit plus rien dire de sa surface, qui n'est plus la nôtre.
        view.surfaceTextureListener = null
    }

    /**
     * La caméra, toujours à 2,2 m et à hauteur des yeux (1,19 m) : son regard vers toi est le même quel que soit le
     * cadrage. [framing] ne change que là où elle vise et l'ouverture. Le VRM 0.x regarde vers −Z : la caméra est de ce
     * côté.
     */
    private fun frame() {
        camera.setProjection(framing.fovDegrees, width.toDouble() / height, 0.05, 20.0, Camera.Fov.VERTICAL)
        camera.lookAt(0.0, EYE_HEIGHT, -DISTANCE, 0.0, framing.aim, 0.0, 0.0, 1.0, 0.0)
    }

    /**
     * Le dessus de sa tête sur l'image, là où on la caresse (ADR 0354), pour le milieu de ses yeux en monde ; `null`
     * si elle est hors du champ.
     */
    fun headOnScreen(eyes: Vec3): PetHead? = framing.head(eyes, width.toFloat() / height)

    /** Le fichier du modèle, tenu jusqu'à ce que gltfio en ait fini. */
    private var source: ByteBuffer? = null

    /** Charge le GLB ; [document] est le même fichier, déjà lu (hors du fil principal). */
    fun load(glb: ByteBuffer, document: VrmDocument) {
        loadStartedAt = System.nanoTime()
        val a = loader.createAsset(glb) ?: error("GLB illisible par gltfio")
        source = glb
        vrm = document
        // gltfio nomme ses entités comme les nœuds, uniques dans ce VRM
        entities = IntArray(document.nodes.size) { a.getFirstEntityByName(document.nodes[it].name) }
        morphs = document.morphNames.filterValues { it.isNotEmpty() }.map { (mesh, names) ->
            Morphs(document.nodesOfMesh(mesh).map { entities[it.index] }.filter { it != 0 }.toIntArray(), names)
        }
        resources.asyncBeginLoad(a)
        scene.addEntities(a.entities)
        asset = a
        loading = true
    }

    /** L'entité Filament de chaque nœud du glTF ; 0 : aucune. */
    private var entities = IntArray(0)
    private val matrix = FloatArray(16)

    /**
     * Pose des nœuds d'un seul tenant : sans la transaction, chaque os posé recalculerait aussitôt tout ce qu'il porte,
     * et les 392 nœuds se referaient des dizaines de fois par image.
     */
    inline fun pose(block: () -> Unit) {
        engine.transformManager.openLocalTransformTransaction()
        try {
            block()
        } finally {
            engine.transformManager.commitLocalTransformTransaction()
        }
    }

    /** Pose les transformations locales calculées par [AvatarRig.solve]. */
    fun applyLocals(locals: Array<AvatarRig.Local>) {
        for (l in locals) place(l.node, l.translation, l.rotation, l.scale)
    }

    /** Pose la transformation locale d'un nœud quelconque (les mèches que [SpringBones] simule). */
    fun applyNode(node: Int, translation: Vec3, rotation: Quat) = place(node, translation, rotation, Vec3.ONE)

    private fun place(node: Int, translation: Vec3, rotation: Quat, scale: Vec3) {
        val e = entities[node]
        if (e == 0) return
        val tm = engine.transformManager
        val inst = tm.getInstance(e)
        if (inst != 0) tm.setTransform(inst, trs(translation, rotation, scale, matrix))
    }

    /** Un maillage à morphoses : ses entités, le rang de chaque morphose, les poids à poser et ceux déjà posés. */
    private class Morphs(val entities: IntArray, names: List<String>) {
        val index: Map<String, Int> = names.withIndex().associate { (i, n) -> n to i }
        val values = FloatArray(names.size)
        val sent = FloatArray(names.size) { Float.NaN }
    }

    private var morphs: List<Morphs> = emptyList()

    /**
     * Les poids des morphoses, par nom (le visage est découpé par matériau : une même morphose vit dans plusieurs
     * maillages) ; une morphose absente de `weights` revient à zéro. Un maillage dont rien n'a changé n'est pas reposé.
     */
    fun setMorphs(weights: Map<String, Float>) {
        val rm = engine.renderableManager
        for (m in morphs) {
            m.values.fill(0f)
            for ((name, w) in weights) m.index[name]?.let { m.values[it] = w }
            if (m.values.contentEquals(m.sent)) continue
            m.values.copyInto(m.sent)
            for (e in m.entities) {
                val inst = rm.getInstance(e)
                if (inst != 0) rm.setMorphWeights(inst, m.values, 0)
            }
        }
    }

    /** La position de la caméra (en monde) : là où elle doit regarder pour regarder la personne. */
    fun cameraPosition(): Vec3 {
        val p = FloatArray(3)
        camera.getPosition(p)
        return Vec3(p[0], p[1], p[2])
    }

    fun start() {
        if (running) return
        running = true
        choreographer.postFrameCallback(this)
    }

    fun stop() {
        running = false
        choreographer.removeFrameCallback(this)
    }

    override fun doFrame(frameTimeNanos: Long) {
        if (!running) return
        // Une petite marge sous l'intervalle : un battement à 59,9 Hz n'est pas sauté.
        if (lastRenderNanos != 0L && frameTimeNanos - lastRenderNanos < 900_000_000L / maxFps) {
            choreographer.postFrameCallback(this)
            return
        }
        lastRenderNanos = frameTimeNanos
        val late = (System.nanoTime() - frameTimeNanos) / 1_000_000
        choreographer.postFrameCallbackDelayed(this, (Pace.waitMs(maxFps) - late).coerceAtLeast(0))
        val a = asset
        if (loading && a != null) {
            resources.asyncUpdateLoad()
            if (resources.asyncGetLoadProgress() >= 1f) {
                loading = false
                a.releaseSourceData()
                source = null
                loadMillis = (System.nanoTime() - loadStartedAt) / 1_000_000
                onReady?.invoke()
            }
        }
        if (!loading) onFrame?.invoke(frameTimeNanos)
        a?.instance?.animator?.updateBoneMatrices()
        val sc = swapChain ?: return
        if (uiHelper.isReadyToRender && renderer.beginFrame(sc, frameTimeNanos)) {
            renderer.render(view)
            renderer.endFrame()
        }
    }

    fun destroy() {
        detach()
        asset?.let {
            scene.removeEntities(it.entities)
            loader.destroyAsset(it)
        }
        asset = null
        materials.destroyMaterials()
        materials.destroy()
        resources.destroy()
        loader.destroy()
        engine.destroyRenderer(renderer)
        engine.destroyView(view)
        engine.destroyScene(scene)
        engine.destroyCameraComponent(cameraEntity)
        EntityManager.get().destroy(cameraEntity)
        engine.destroy()
    }

    companion object {
        init {
            Utils.init()
        }
    }
}

private const val EYE_HEIGHT = 1.19
private const val DISTANCE = 2.2

/**
 * Ce que l'objectif cadre, de la place fixe de la caméra : où il vise (une hauteur, en mètres) et son ouverture
 * verticale (en degrés).
 */
enum class Framing(val aim: Double, val fovDegrees: Double) {
    /** Le cadrage des portraits : un 85 mm visant un peu plus bas que les yeux, de la tête (1,42 m) à mi-cuisse. */
    FULL(0.957, 23.9),

    /**
     * Sa tête et ses épaules, de 1,38 m à 0,85 m, les yeux au tiers haut : sa fenêtre du chat (ADR 0340). Le recadrage
     * du portrait que la maquette a validé (`frontend/Android/maquette/ecrans/chat-portrait.js`).
     */
    BUST(1.116, 13.9),
    ;

    /**
     * Où tombe un point du monde sur l'image, en largeurs d'image depuis son coin en haut à gauche (x vers la droite,
     * y vers le bas), et ce qu'un mètre y mesure à cette profondeur ; `null` derrière l'objectif. [aspect] : la
     * largeur de l'image sur sa hauteur. La caméra est celle d'[AvatarSurface] : devant elle, donc sa gauche à droite.
     */
    fun project(point: Vec3, aspect: Float): ScreenPoint? {
        val eye = Vec3(0f, EYE_HEIGHT.toFloat(), -DISTANCE.toFloat())
        val forward = (Vec3(0f, aim.toFloat(), 0f) - eye).normalized()
        val right = forward.cross(CharacterFrame.UP).normalized()
        val up = right.cross(forward)
        val d = point - eye
        val depth = d.dot(forward)
        if (!(depth > 0.05f) || !(aspect > 0f)) return null
        // la demi-hauteur du champ à cette profondeur (m) ; l'image fait 1 / aspect largeurs de haut
        val half = depth * tan(Math.toRadians(fovDegrees) / 2).toFloat()
        val perMetre = 1f / (2 * half * aspect)
        return ScreenPoint(0.5f + d.dot(right) * perMetre, 0.5f / aspect - d.dot(up) * perMetre, perMetre)
    }

    /** Le dessus de sa tête sur l'image ([PetHead], en largeurs d'image), pour le milieu de ses yeux en monde. */
    fun head(eyes: Vec3, aspect: Float): PetHead? {
        val crown = project(eyes + CharacterFrame.UP * PetHead.CROWN_UP, aspect) ?: return null
        return PetHead(crown.x, crown.y, PetHead.RADIUS * crown.perMetre)
    }
}

/** Un point de l'image, en largeurs d'image depuis son coin en haut à gauche, et l'échelle à sa profondeur (largeurs par mètre). */
data class ScreenPoint(val x: Float, val y: Float, val perMetre: Float)
