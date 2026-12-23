package fr.qwartz.mika.car

import android.app.Presentation
import android.content.Context
import android.graphics.Color
import android.graphics.Rect
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.view.Display
import android.view.Surface
import android.view.ViewGroup
import android.view.WindowManager
import androidx.car.app.SurfaceCallback
import androidx.car.app.SurfaceContainer
import androidx.core.graphics.drawable.toDrawable

/**
 * Notre carte sur la surface d'Android Auto (ADR 0383) : l'hôte prête une `Surface`, un écran virtuel s'y projette, et
 * une fenêtre y tient la vue MapLibre — la façon que Google documente pour y mettre des vues. [make] fabrique la carte
 * avec le contexte de cet écran-là (sa densité est celle de la voiture) ; elle est refaite quand la taille change, et
 * rendue avec la surface. Tout se passe sur le fil principal.
 *
 * **Un seul écran virtuel, du début à la fin** : l'hôte reprête parfois la même surface, et Android met un moment à la
 * libérer. Un écran neuf ne pourrait pas s'y brancher, et la carte resterait blanche : on passe la surface au même.
 */
internal class CarSurface(private val context: Context, private val make: (Context) -> CarMap?) : SurfaceCallback {
    private var display: VirtualDisplay? = null
    private var size: Triple<Int, Int, Int>? = null
    private var window: Presentation? = null
    private var stable: CarArea? = null
    private var visible: CarArea? = null

    /** La carte à l'écran ; `null` : pas de surface, ou MapLibre qui ne se charge pas. */
    var map: CarMap? = null
        private set

    /** Une carte neuve est à l'écran : ce qu'elle montrait est à reposer. */
    var onMap: ((CarMap) -> Unit)? = null

    override fun onSurfaceAvailable(surfaceContainer: SurfaceContainer) {
        val surface = surfaceContainer.surface ?: return
        open(surface, surfaceContainer.width, surfaceContainer.height, surfaceContainer.dpi)
    }

    override fun onSurfaceDestroyed(surfaceContainer: SurfaceContainer) {
        blank()
        display?.surface = null
    }

    /** Projeter la carte sur [surface] ; une taille ou une densité absurde (un hôte qui se referme) : rien. */
    fun open(surface: Surface, width: Int, height: Int, dpi: Int) {
        if (width <= 0 || height <= 0 || dpi <= 0 || !surface.isValid) {
            blank()
            return
        }
        val screen = screen(surface, width, height, dpi) ?: return
        if (map != null) return // la même taille : la carte est déjà dessus
        val shown = Presentation(context, screen)
        val made = make(shown.context) ?: return
        shown.window?.apply {
            setBackgroundDrawable(Color.TRANSPARENT.toDrawable())
            addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED)
        }
        shown.setContentView(made.root, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        try {
            shown.show()
        } catch (_: WindowManager.InvalidDisplayException) {
            made.destroy() // la surface est partie entre-temps
            return
        }
        window = shown
        map = made
        made.start()
        area()?.let(made::setArea)
        onMap?.invoke(made)
    }

    /** L'écran virtuel, branché sur [surface] à la bonne taille ; une taille neuve efface la carte d'avant. */
    private fun screen(surface: Surface, width: Int, height: Int, dpi: Int): Display? {
        val next = Triple(width, height, dpi)
        val known = display
        if (known != null) {
            if (next != size) {
                blank()
                known.resize(width, height, dpi)
            }
            known.surface = surface
        } else {
            val manager = context.getSystemService(DisplayManager::class.java) ?: return null
            // privé (aucun drapeau) : lui seul s'y affiche, et il reste allumé quand l'écran du téléphone s'éteint
            display = manager.createVirtualDisplay("Mika", width, height, dpi, surface, 0) ?: return null
        }
        size = next
        return display?.display
    }

    /** Plus rien dessus. */
    private fun blank() {
        map?.destroy()
        map = null
        window?.dismiss()
        window = null
    }

    fun close() {
        blank()
        display?.release()
        display = null
    }

    // Ce que l'hôte laisse voir : la part stable (celle que ses boutons ne couvrent jamais), dans ce qui est visible.
    override fun onStableAreaChanged(stableArea: Rect) {
        stable = stableArea.area()
        area()?.let { map?.setArea(it) }
    }

    override fun onVisibleAreaChanged(visibleArea: Rect) {
        visible = visibleArea.area()
        area()?.let { map?.setArea(it) }
    }

    private fun area(): CarArea? = stable ?: visible

    private fun Rect.area(): CarArea? = if (isEmpty) null else CarArea(left, top, right, bottom)

    override fun onScroll(distanceX: Float, distanceY: Float) {
        map?.scroll(distanceX, distanceY)
    }

    override fun onScale(focusX: Float, focusY: Float, scaleFactor: Float) {
        map?.scale(focusX, focusY, scaleFactor)
    }
}
