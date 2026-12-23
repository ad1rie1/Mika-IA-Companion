package fr.qwartz.mika.car

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.PixelFormat
import android.media.ImageReader
import android.os.SystemClock
import androidx.car.app.SurfaceContainer
import androidx.core.graphics.get
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SceneLine
import fr.qwartz.mika.data.moi.carte.ScenePin
import fr.qwartz.mika.ui.map.MapKit
import fr.qwartz.mika.MikaApp
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.abs

/**
 * La carte de la voiture se dessine-t-elle vraiment sur une surface prêtée par un autre (ADR 0383) ? Une surface comme
 * celle d'Android Auto (1280 × 720, 160 ppp), lue pixel à pixel : le fond, le tracé, une épingle, la voiture et le
 * panneau de limitation. Aucun réseau : le style n'est qu'une couleur. Les images restent dans les fichiers de l'app.
 */
@RunWith(AndroidJUnit4::class)
class CarSurfaceTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val app = instrumentation.targetContext.applicationContext as MikaApp
    private val reader = ImageReader.newInstance(WIDTH, HEIGHT, PixelFormat.RGBA_8888, 3)
    private lateinit var surface: CarSurface

    @After fun close() {
        if (::surface.isInitialized) instrumentation.runOnMainSync { surface.close() }
        reader.close()
    }

    /** La dernière image de la surface. */
    private fun frame(): Bitmap? = reader.acquireLatestImage()?.use { image ->
        val plane = image.planes[0]
        val wide = Bitmap.createBitmap(plane.rowStride / plane.pixelStride, HEIGHT, Bitmap.Config.ARGB_8888)
        wide.copyPixelsFromBuffer(plane.buffer)
        Bitmap.createBitmap(wide, 0, 0, WIDTH, HEIGHT)
    }

    private fun close(a: Int, b: Int) =
        abs(Color.red(a) - Color.red(b)) < 12 && abs(Color.green(a) - Color.green(b)) < 12 && abs(Color.blue(a) - Color.blue(b)) < 12

    private fun Bitmap.count(color: Int): Int {
        var n = 0
        for (y in 0 until height step 2) for (x in 0 until width step 2) if (close(this[x, y], color)) n++
        return n
    }

    /** Attendre une image qui contente [ok], dix secondes au plus ; la dernière vue reste dans [name]. */
    private fun await(name: String, ok: (Bitmap) -> Boolean): Bitmap {
        val until = SystemClock.elapsedRealtime() + 10_000
        var last: Bitmap? = null
        while (SystemClock.elapsedRealtime() < until) {
            val got = frame()
            if (got != null) {
                last = got
                if (ok(got)) break
            }
            SystemClock.sleep(50)
        }
        val seen = checkNotNull(last) { "aucune image n'est arrivée sur la surface" }
        File(app.filesDir, "voiture-$name.png").outputStream().use { seen.compress(Bitmap.CompressFormat.PNG, 100, it) }
        assertTrue("$name : l'image attendue n'est pas venue", ok(seen))
        return seen
    }

    private fun open() {
        instrumentation.runOnMainSync {
            assertTrue(MapKit.install(app, app.graph))
            surface = CarSurface(app) { CarMap.create(it, null) }
            surface.onStableAreaChanged(android.graphics.Rect(480, 0, 1180, HEIGHT))
            surface.open(reader.surface, WIDTH, HEIGHT, 160)
            checkNotNull(surface.map).setStyle(style("#d9e8d0"), dark = false, attribution = "© OpenStreetMap")
        }
    }

    private fun style(color: String) =
        """{"version":8,"sources":{},"layers":[{"id":"background","type":"background","paint":{"background-color":"$color"}}]}"""

    @Test fun la_carte_le_trajet_et_une_epingle_se_dessinent_dans_ce_que_l_hote_laisse_voir() {
        open()
        val road = listOf(LatLon(45.89, 6.12), LatLon(45.86, 6.16), LatLon(45.84, 6.21))
        instrumentation.runOnMainSync {
            surface.map!!.show(CarScene(pins = listOf(ScenePin("1", 45.84, 6.21, "1", mika = true)), lines = listOf(SceneLine(road))))
        }
        val seen = await("trajet") { it.count(ACCENT) > 500 && it.count(ROSE) > 100 }
        assertTrue("le fond", close(seen[700, 20], Color.parseColor("#d9e8d0")))
        for (y in 0 until HEIGHT step 4) for (x in 0 until 470 step 4) assertTrue("le trajet passe sous les listes ($x, $y)", !close(seen[x, y], ACCENT))
    }

    @Test fun la_voiture_suivie_sa_vitesse_et_la_limitation() {
        open()
        val road = listOf(LatLon(45.89, 6.12), LatLon(45.88, 6.12), LatLon(45.87, 6.13))
        instrumentation.runOnMainSync {
            surface.map!!.show(CarScene(lines = listOf(SceneLine(road)), view = CarView.FOLLOW, driving = true))
            surface.map!!.move(CarPuck(LatLon(45.885, 6.12), 180.0, speedKmh = 54, limitKmh = 50, road = "Route de Thônes"))
        }
        val seen = await("suivie") { it.count(LIMIT) > 60 && it.count(ACCENT) > 300 }
        // la voiture au milieu de ce qui reste visible, plutôt bas ; la route devant elle, droite, au-dessus
        assertTrue("la flèche", close(seen[830, 500], ACCENT))
        assertTrue("la route devant", close(seen[830, 330], ACCENT))
        assertTrue("trop vite : la vitesse en rouge", seen.count(OVER) > 20)
    }

    @Test fun une_surface_rendue_puis_reprise_se_redessine() {
        open()
        await("premiere") { close(it[700, 20], Color.parseColor("#d9e8d0")) }
        instrumentation.runOnMainSync {
            surface.onSurfaceDestroyed(SurfaceContainer(null, 0, 0, 0))
            lend(160)
            surface.map!!.setStyle(style("#1b2b3b"), dark = true, attribution = "© OpenStreetMap")
        }
        await("reprise") { close(it[700, 20], Color.parseColor("#1b2b3b")) }
    }

    /** L'hôte la reprête sans l'avoir reprise : la même carte à la même taille, une neuve à une autre. */
    @Test fun la_meme_surface_pretee_encore_garde_la_carte_ou_la_refait_a_sa_taille() {
        open()
        await("pretee") { close(it[700, 20], Color.parseColor("#d9e8d0")) }
        val first = surface.map
        instrumentation.runOnMainSync {
            lend(160)
            assertTrue("la même taille garde la carte", surface.map === first)
            surface.map!!.setStyle(style("#1b2b3b"), dark = true, attribution = "")
        }
        await("encore") { close(it[700, 20], Color.parseColor("#1b2b3b")) }
        instrumentation.runOnMainSync {
            lend(240)
            assertTrue("une autre densité en fait une neuve", surface.map !== first)
            surface.map!!.setStyle(style("#c03020"), dark = false, attribution = "")
        }
        await("agrandie") { close(it[700, 20], Color.parseColor("#c03020")) }
    }

    private fun lend(dpi: Int) = surface.onSurfaceAvailable(SurfaceContainer(reader.surface, WIDTH, HEIGHT, dpi))

    private companion object {
        const val WIDTH = 1280
        const val HEIGHT = 720
        val ACCENT = Color.parseColor("#4f46e5")
        val ROSE = Color.parseColor("#db3f76")
        val LIMIT = Color.parseColor("#d3202a")
        val OVER = Color.parseColor("#ba1a1a")
    }
}
