package fr.qwartz.mika.avatar3d

import android.app.ActivityManager
import android.content.ComponentCallbacks2
import android.content.Context
import android.content.res.Configuration
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.async
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Mika en 3D, entière : sa surface Filament, son modèle, ses mouvements et ce qui l'anime. Elle se charge une fois ;
 * l'écran qui la montre l'emprunte ([AvatarKeeper]). Ce qui se calcule (le VRM, les mouvements, le squelette) se fait hors
 * du fil principal ; Filament, lui, veut toujours le même fil.
 */
class AvatarBody internal constructor(context: Context) {
    val surface = AvatarSurface(context)

    /** Ce qui l'anime, une fois tout chargé. */
    var controller by mutableStateOf<AvatarController?>(null)
        private set

    /** Le doigt de l'écran qui la montre (ADR 0354) ; `null` : personne ne la touche. */
    internal var finger: PetFinger? = null

    /** On ne la voit qu'à peine ; l'économiseur de batterie est actif : ce qui, avec ses gestes, règle sa cadence ([Pace]). */
    internal var dimmed = false
    internal var saving = false

    private val scope: CoroutineScope = MainScope()

    init {
        val library = MotionLibrary(context)
        // Les mouvements pendant que le modèle se charge : elle s'anime dès qu'il est là.
        val motions = scope.async {
            library.manifest()?.let { it to library.loadAll(it) }
        }
        surface.onReady = {
            scope.launch {
                val (manifest, clips) = motions.await() ?: return@launch
                val vrm = surface.vrm ?: return@launch
                animate(withContext(Dispatchers.Default) { AvatarController(AvatarRig(vrm), manifest, clips) })
            }
        }
        scope.launch {
            val (glb, vrm) = withContext(Dispatchers.IO) {
                readAvatarGlb(context)?.let { it to VrmDocument.fromGlb(it) }
            } ?: return@launch
            surface.load(glb, vrm)
        }
    }

    private fun animate(c: AvatarController) {
        c.onPetted { seconds -> finger?.ended(seconds) }
        c.start()
        var last = 0L
        surface.onFrame = { now ->
            val dt = if (last == 0L) 0f else ((now - last) / 1e9f).coerceIn(0f, 0.1f)
            last = now
            c.setViewer(surface.cameraPosition())
            // Le doigt est mesuré depuis sa tête telle que l'image d'avant l'a posée, puis sa tête est redite.
            c.setHand(finger?.take())
            c.frame(dt, now)
            finger?.head = c.eyes()?.let(surface::headOnScreen)
            surface.pose {
                surface.applyLocals(c.rigLocals())
                c.springs.forEachLocal(surface::applyNode)
            }
            surface.setMorphs(c.morphs())
            surface.maxFps = Pace.fps(c.lively, c.asleep, dimmed, saving)
        }
        controller = c
    }

    internal fun destroy() {
        scope.cancel()
        surface.onFrame = null
        surface.destroy()
    }
}

/**
 * Mika en 3D, gardée un moment après que le chat a quitté l'écran. La recharger coûte une seconde ou plus, et gèle
 * l'écran : passer du chat à Mail puis revenir, ou tourner le téléphone, ne doit pas la refaire. Mais elle pèse (ses
 * textures) : elle part au bout de [KEEP_MS], aussitôt que l'app quitte l'écran ou qu'Android manque de mémoire, et un
 * téléphone modeste ne la garde pas. Tout se passe sur le fil principal.
 */
internal object AvatarKeeper {
    private var kept: AvatarBody? = null
    private var farewell: Job? = null
    private val scope = MainScope()
    private var listening = false
    private var roomy = true

    /** Elle, telle qu'on l'a quittée, ou neuve. À rendre par [leave]. */
    fun take(context: Context): AvatarBody {
        val app = context.applicationContext
        listen(app)
        farewell?.cancel()
        val back = kept
        kept = null
        return back ?: AvatarBody(app)
    }

    fun leave(body: AvatarBody) {
        body.surface.detach()
        // deux écrans à la fois (une rotation) : la dernière quittée reste, une seule
        forget()
        if (!roomy) {
            body.destroy()
            return
        }
        kept = body
        farewell = scope.launch {
            delay(KEEP_MS)
            forget()
        }
    }

    private fun forget() {
        farewell?.cancel()
        kept?.destroy()
        kept = null
    }

    private fun listen(app: Context) {
        if (listening) return
        listening = true
        roomy = app.getSystemService(ActivityManager::class.java)?.isLowRamDevice != true
        app.registerComponentCallbacks(object : ComponentCallbacks2 {
            override fun onTrimMemory(level: Int) = forget()
            override fun onConfigurationChanged(newConfig: Configuration) = Unit

            @Deprecated("Android ne l'appelle plus que sur de vieux téléphones")
            override fun onLowMemory() = forget()
        })
    }

    /** Le temps d'un détour : lire un mail, regarder la carte. */
    private const val KEEP_MS = 2 * 60_000L
}
