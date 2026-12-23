package fr.qwartz.mika.car

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PointF
import android.graphics.RectF
import android.util.DisplayMetrics
import android.view.View
import android.widget.FrameLayout
import androidx.core.graphics.createBitmap
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.MapFond
import fr.qwartz.mika.data.moi.carte.Scene
import fr.qwartz.mika.data.moi.carte.SceneLine
import fr.qwartz.mika.data.moi.carte.ScenePin
import fr.qwartz.mika.data.moi.carte.boundsOf
import fr.qwartz.mika.data.moi.carte.widened
import fr.qwartz.mika.ui.map.MapColors
import fr.qwartz.mika.ui.map.PinImages
import fr.qwartz.mika.ui.map.linesJson
import fr.qwartz.mika.ui.map.pinsJson
import org.maplibre.android.camera.CameraPosition
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapLibreMapOptions
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.Property
import org.maplibre.android.style.layers.PropertyFactory
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.sources.GeoJsonSource
import kotlin.math.log2

/** Les couleurs que nous posons sur la carte de la voiture, de jour et de nuit : celles de la maquette validée. */
internal class CarInk(val map: MapColors, val old: Int, val card: Int, val ink: Int, val soft: Int, val over: Int) {
    companion object {
        private val DAY = CarInk(
            MapColors(0xFF4F46E5.toInt(), Color.WHITE, 0xFFDB3F76.toInt(), Color.WHITE, Color.WHITE, 0xFF1B1B22.toInt()),
            old = 0xFFA5A2B5.toInt(), card = 0xFFFBFAFF.toInt(), ink = 0xFF1B1B22.toInt(), soft = 0xFF55535F.toInt(), over = 0xFFBA1A1A.toInt(),
        )
        private val NIGHT = CarInk(
            MapColors(0xFFC1C1FF.toInt(), 0xFF22217A.toInt(), 0xFFFF76A5.toInt(), 0xFF3E001D.toInt(), 0xFF1B1B21.toInt(), 0xFFE5E1EA.toInt()),
            old = 0xFF6F6D80.toInt(), card = 0xFF1B1B21.toInt(), ink = 0xFFE9E6EF.toInt(), soft = 0xFFB4B1BE.toInt(), over = 0xFFFFB4AB.toInt(),
        )

        fun of(dark: Boolean): CarInk = if (dark) NIGHT else DAY
    }
}

/**
 * La carte de la voiture (ADR 0383) : une vue MapLibre sur le fond de ce serveur, ce que l'écran y pose ([show]), la
 * voiture ([move]) et ce que nous dessinons par-dessus ([CarHud]). Elle ne sait pas où elle est affichée : [CarSurface]
 * la pose sur la surface d'Android Auto, le studio de débogage sur l'écran du téléphone. Sur le fil principal seulement.
 */
internal class CarMap private constructor(context: Context, private val view: MapView, private val density: Float) {
    val root: FrameLayout = FrameLayout(context)
    private val hud = CarHud(context, density)

    private var map: MapLibreMap? = null
    private var style: Style? = null
    private var styleJson: String? = null
    private var ink = CarInk.of(false)
    private var scene = CarScene()
    private var puck: CarPuck? = null
    private var area = CarArea(0, 0, 0, 0)
    private var toManeuverM: Double? = null
    private val images = HashSet<String>()
    /** Les calques où se lisent les rues ([roadAt]), trouvés une fois par style. */
    private var roadLayers: Array<String>? = null

    /** La personne a bougé la carte : la caméra l'y laisse, jusqu'à ce qu'elle demande à se retrouver ([recenter]). */
    private var free = false
    /** Ce que ses boutons ont ajouté au zoom pendant qu'on suit la voiture. */
    private var zoomShift = 0.0

    init {
        view.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO // l'hôte lit ses propres gabarits
        root.addView(view, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        root.addView(hud, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        view.addOnStyleImageMissingListener { id ->
            val s = style ?: return@addOnStyleImageMissingListener
            if (id.isNotEmpty() && s.getImage(id) == null) s.addImage(id, PinImages.blank())
        }
        view.getMapAsync { m ->
            map = m
            m.uiSettings.apply {
                isCompassEnabled = false
                isLogoEnabled = false
                isAttributionEnabled = false // la mention est dessinée par nous, à sa place dans la voiture
                setAllGesturesEnabled(false) // les gestes viennent de l'hôte, pas d'un doigt sur cette vue
            }
            m.setMaxZoomPreference(MAX_ZOOM)
            styleJson?.let { apply(m, it) }
        }
    }

    // ── Sa vie ──────────────────────────────────────────────────────────

    fun start() {
        view.onStart()
        view.onResume()
    }

    fun destroy() {
        view.onPause()
        view.onStop()
        view.onDestroy()
        map = null
        style = null
    }

    // ── Ce qu'elle montre ───────────────────────────────────────────────

    /** Le style du fond, et le thème de ce que nous posons dessus. */
    fun setStyle(json: String, dark: Boolean, attribution: String) {
        ink = CarInk.of(dark)
        hud.ink = ink
        hud.attribution = attribution
        if (json == styleJson) return
        styleJson = json
        map?.let { apply(it, json) }
    }

    private fun apply(m: MapLibreMap, json: String) {
        style = null
        roadLayers = null
        images.clear()
        m.setStyle(Style.Builder().fromJson(json)) { s ->
            if (json != styleJson) return@setStyle // un autre est parti depuis
            style = s
            addOverlay(s)
            applyScene(s)
            applyPuck(s)
            aim(animate = false)
        }
    }

    /** Ce qu'un écran montre ; la caméra y revient, sauf si la même vue était déjà là et que la personne l'a bougée. */
    fun show(next: CarScene) {
        if (next == scene) return
        val reframed = next.view != scene.view || next.pins != scene.pins || (next.view == CarView.FIT && next.lines != scene.lines)
        if (reframed) {
            free = false
            if (next.view != scene.view) zoomShift = 0.0
        }
        scene = next
        style?.let {
            applyScene(it)
            applyPuck(it)
        }
        layoutHud()
        if (reframed) aim(animate = true)
    }

    /** La voiture a bougé ; [toManeuverM] : à combien est la prochaine manœuvre, [everyMs] : quand vient la mesure suivante. */
    fun move(next: CarPuck?, toManeuverM: Double? = null, everyMs: Long = 1_000) {
        val first = puck == null
        puck = next
        this.toManeuverM = toManeuverM
        style?.let { applyPuck(it) }
        layoutHud()
        if (free) return
        when (scene.view) {
            CarView.FOLLOW -> aim(animate = !first, ms = (everyMs * 1.1).toInt().coerceIn(200, 1_500), linear = true)
            CarView.HERE, CarView.NEAR -> if (first) aim(animate = false)
            CarView.FIT -> if (first) aim(animate = true)
        }
    }

    /** Ce que l'hôte laisse voir. */
    fun setArea(next: CarArea) {
        if (next == area) return
        area = next
        layoutHud()
        if (!free) aim(animate = false)
    }

    // ── Les gestes, tels que l'hôte les rend ────────────────────────────

    fun scroll(dx: Float, dy: Float) {
        val m = map ?: return
        free = true
        layoutHud()
        style?.let { applyPuck(it) }
        m.scrollBy(-dx, -dy)
    }

    fun scale(x: Float, y: Float, factor: Float) {
        val m = map ?: return
        if (factor <= 0f) return
        if (following()) {
            zoomShift = (zoomShift + log2(factor)).coerceIn(-MAX_SHIFT, MAX_SHIFT)
            aim(animate = false)
            return
        }
        free = true
        val at = if (x < 0 || y < 0) PointF(area.centerX.toFloat(), (area.top + area.bottom) / 2f) else PointF(x, y)
        m.setZoom(m.zoom + log2(factor), at, 0)
    }

    fun zoom(by: Double) {
        val m = map ?: return
        if (following()) {
            zoomShift = (zoomShift + by).coerceIn(-MAX_SHIFT, MAX_SHIFT)
            aim(animate = true)
            return
        }
        free = true
        m.setZoom(m.zoom + by, PointF(area.centerX.toFloat(), (area.top + area.bottom) / 2f), EASE_MS.toLong())
    }

    /** « Me retrouver » : la caméra revient à ce que l'écran montre. */
    fun recenter() {
        free = false
        zoomShift = 0.0
        style?.let { applyPuck(it) }
        layoutHud()
        aim(animate = true)
    }

    /** La personne a bougé la carte, et n'y est pas revenue. */
    val moved: Boolean get() = free

    /**
     * Le nom de la rue où l'on est, lu dans la carte elle-même : sans trajet, rien d'autre ne le dit, et le demander au
     * serveur lui donnerait notre position à chaque seconde. [last] : la rue d'avant, gardée tant qu'elle passe encore
     * ici — à un carrefour, le nom ne saute pas de l'une à l'autre. Rien de lisible : vide.
     */
    fun roadAt(at: LatLon, last: String): String {
        val m = map ?: return ""
        val s = style ?: return ""
        val roads = roadLayers ?: s.layers.filter { it is LineLayer && it.id.startsWith("roads_") && "casing" !in it.id && ROAD_NOT.none { n -> n in it.id } }
            .map { it.id }.toTypedArray().also { roadLayers = it }
        if (roads.isEmpty()) return ""
        val here = m.projection.toScreenLocation(LatLng(at.lat, at.lon))
        val r = ROAD_NEAR_DP * density
        val names = m.queryRenderedFeatures(RectF(here.x - r, here.y - r, here.x + r, here.y + r), *roads).mapNotNull { f ->
            listOf("name", "shield_text", "ref").firstNotNullOfOrNull { key -> if (f.hasNonNullValueForProperty(key)) f.getStringProperty(key)?.ifBlank { null } else null }
        }
        return if (last in names) last else names.groupingBy { it }.eachCount().maxByOrNull { it.value }?.key.orEmpty()
    }

    private fun following() = scene.view == CarView.FOLLOW && !free && puck != null

    // ── La caméra ───────────────────────────────────────────────────────

    private fun aim(animate: Boolean, ms: Int = EASE_MS, linear: Boolean = false) {
        val m = map ?: return
        if (style == null || view.width <= 0) return
        val seen = seen()
        val at = puck?.at
        val camera = when {
            scene.view == CarView.FOLLOW && at != null -> CameraPosition.Builder()
                .target(LatLng(at.lat, at.lon))
                .zoom((DriveCamera.zoom((puck?.speedKmh ?: 0).toDouble(), toManeuverM) + zoomShift).coerceAtMost(MAX_ZOOM))
                .bearing(puck?.bearing ?: m.cameraPosition.bearing)
                .tilt(DriveCamera.TILT)
                // le point visé tombe au milieu de ce que la marge laisse : là où la voiture est dessinée
                .padding(
                    seen.left.toDouble(),
                    (2 * seen.anchorY - view.height).coerceAtLeast(0).toDouble(),
                    (view.width - seen.right).toDouble(),
                    (view.height - 2 * seen.anchorY).coerceAtLeast(0).toDouble(),
                )
                .build()
            scene.view !in PLACES && fitted().isNotEmpty() -> fit(m, fitted(), seen) ?: return
            at != null -> flat(LatLng(at.lat, at.lon), if (scene.view == CarView.NEAR) NEAR_ZOOM else HERE_ZOOM, seen)
            else -> return
        }
        val update = CameraUpdateFactory.newCameraPosition(camera)
        if (animate) m.easeCamera(update, ms, !linear) else m.moveCamera(update)
    }

    /** Ce qu'un cadrage doit tenir : les épingles et les tracés, et la voiture si elle n'est pas à l'autre bout du pays. */
    private fun fitted(): List<LatLon> {
        val points = scene.pins.map { LatLon(it.lat, it.lon) } + scene.lines.flatMap { it.points }
        val at = puck?.at ?: return points
        val box = boundsOf(points) ?: return points
        val near = at.lat in (box.south - NEAR_DEG)..(box.north + NEAR_DEG) && at.lon in (box.west - NEAR_DEG)..(box.east + NEAR_DEG)
        return if (near) points + at else points
    }

    private fun fit(m: MapLibreMap, points: List<LatLon>, seen: CarArea): CameraPosition? {
        val b = widened(boundsOf(points) ?: return null, MIN_DEG)
        val pad = (FIT_PAD_DP * density).toInt()
        val got = m.getCameraForLatLngBounds(
            LatLngBounds.from(b.north, b.east, b.south, b.west),
            intArrayOf(seen.left + pad, seen.top + pad, view.width - seen.right + pad, view.height - seen.bottom + pad),
            0.0,
            0.0,
        ) ?: return null
        // le zoom vient de là ; la marge se repose elle-même, comme pour toute vue à plat
        return flat(got.target ?: return null, got.zoom.coerceAtMost(FIT_MAX_ZOOM), seen)
    }

    /** Une vue à plat, le nord en haut, [target] au milieu de ce que l'hôte laisse voir. */
    private fun flat(target: LatLng, zoom: Double, seen: CarArea): CameraPosition = CameraPosition.Builder()
        .target(target).zoom(zoom).bearing(0.0).tilt(0.0)
        .padding(seen.left.toDouble(), seen.top.toDouble(), (view.width - seen.right).toDouble(), (view.height - seen.bottom).toDouble())
        .build()

    /** Ce que l'hôte laisse voir ; avant qu'il l'ait dit, ou s'il ne laisse presque rien, toute la carte. */
    private fun seen(): CarArea = if (area.usable((MIN_SEEN_DP * density).toInt())) area else CarArea(0, 0, view.width, view.height)

    private fun layoutHud() {
        hud.area = area.takeIf { it.usable((MIN_SEEN_DP * density).toInt()) }
        hud.puck = puck.takeIf { scene.driving }
        hud.arrow = following()
        hud.invalidate()
    }

    // ── Ce qui se pose par-dessus le fond ───────────────────────────────

    private fun addOverlay(s: Style) {
        // de près, la route s'élargit : le tracé aussi
        fun wide(k: Float) = Expression.interpolate(
            Expression.exponential(1.4f), Expression.zoom(),
            Expression.stop(13f, ROUTE_DP * k), Expression.stop(17f, ROUTE_NEAR_DP * k),
        )
        fun line(id: String, source: String, color: Int, k: Float = 1f) = LineLayer(id, source).withProperties(
            PropertyFactory.lineCap(Property.LINE_CAP_ROUND),
            PropertyFactory.lineJoin(Property.LINE_JOIN_ROUND),
            PropertyFactory.lineColor(color),
            PropertyFactory.lineWidth(wide(k)),
        )
        s.addSource(GeoJsonSource(OLD, EMPTY))
        s.addSource(GeoJsonSource(LINES, EMPTY))
        s.addSource(GeoJsonSource(DONE, EMPTY))
        s.addSource(GeoJsonSource(PINS, EMPTY))
        s.addSource(GeoJsonSource(PUCK, EMPTY))
        // sous les noms des rues : le tracé ne les cache pas
        val names = s.layers.firstOrNull { it is SymbolLayer }?.id
        for (layer in listOf(
            line(OLD, OLD, ink.old),
            line(LINES_EDGE, LINES, ink.map.raised, k = 1.6f),
            line(LINES, LINES, ink.map.accent),
            line(DONE, DONE, ink.old),
        )) if (names != null) s.addLayerBelow(layer, names) else s.addLayer(layer)
        s.addLayer(
            SymbolLayer(PINS, PINS).withProperties(
                PropertyFactory.iconImage(Expression.get("icon")),
                PropertyFactory.iconAllowOverlap(true),
                PropertyFactory.iconIgnorePlacement(true),
                PropertyFactory.symbolSortKey(Expression.get("rank")),
            ),
        )
        s.addLayer(
            SymbolLayer(PUCK, PUCK).withProperties(
                PropertyFactory.iconImage(Expression.get("icon")),
                PropertyFactory.iconRotate(Expression.get("bearing")),
                PropertyFactory.iconRotationAlignment(Property.ICON_ROTATION_ALIGNMENT_MAP),
                PropertyFactory.iconAllowOverlap(true),
                PropertyFactory.iconIgnorePlacement(true),
            ),
        )
        s.addImage(ARROW, CarHud.arrowImage(ink, density).forCar())
        s.addImage(DOT, dotImage().forCar())
    }

    private fun applyScene(s: Style) {
        for (p in scene.pins) {
            val name = PinImages.name(p, ink.map)
            if (images.add(name)) s.addImage(name, PinImages.bitmap(p, ink.map, density * PIN_SCALE).forCar())
        }
        s.getSourceAs<GeoJsonSource>(LINES)?.setGeoJson(linesJson(Scene(lines = scene.lines)))
        s.getSourceAs<GeoJsonSource>(OLD)?.setGeoJson(linesJson(Scene(lines = listOf(SceneLine(scene.old)).filter { it.points.size > 1 })))
        s.getSourceAs<GeoJsonSource>(PINS)?.setGeoJson(pinsJson(Scene(pins = scene.pins), ink.map))
    }

    private fun applyPuck(s: Style) {
        val p = puck
        s.getSourceAs<GeoJsonSource>(DONE)?.setGeoJson(linesJson(Scene(lines = listOf(SceneLine(p?.done.orEmpty())).filter { it.points.size > 1 })))
        // suivie, la flèche est dessinée par-dessus, à une place fixe : la carte glisse sous elle sans à-coups
        s.getSourceAs<GeoJsonSource>(PUCK)?.setGeoJson(
            if (p == null || following()) EMPTY else puckJson(p.at, p.bearing ?: 0.0, if (p.bearing != null && scene.driving) ARROW else DOT),
        )
    }

    private fun puckJson(at: LatLon, bearing: Double, icon: String): String =
        """{"type":"Feature","properties":{"icon":"$icon","bearing":$bearing},"geometry":{"type":"Point","coordinates":[${at.lon},${at.lat}]}}"""

    /** MapLibre mesure une image à sa densité, et une image neuve prend celle du téléphone : ici, celle de la voiture. */
    private fun Bitmap.forCar(): Bitmap = apply { density = (DisplayMetrics.DENSITY_DEFAULT * this@CarMap.density).toInt() }

    /** « Je suis là » : un rond indigo dans son halo. */
    private fun dotImage(): Bitmap {
        val size = (52 * density).toInt()
        val bitmap = createBitmap(size, size)
        val c = size / 2f
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        val canvas = Canvas(bitmap)
        fun disc(radius: Float, color: Int, alpha: Int = 0xFF) {
            paint.color = color
            paint.alpha = alpha
            canvas.drawCircle(c, c, radius * density, paint)
        }
        disc(25f, ink.map.accent, alpha = 0x33)
        disc(15f, ink.map.raised)
        disc(11f, ink.map.accent)
        return bitmap
    }

    companion object {
        private const val EMPTY = """{"type":"FeatureCollection","features":[]}"""
        private const val OLD = "mika-ancien"
        private const val LINES = "mika-trajet"
        private const val LINES_EDGE = "mika-trajet-bord"
        private const val DONE = "mika-fait"
        private const val PINS = "mika-epingles"
        private const val PUCK = "mika-voiture"
        private const val ARROW = "mika-fleche"
        private const val DOT = "mika-ici"

        private const val MAX_ZOOM = 19.0
        private const val HERE_ZOOM = 13.0
        private const val NEAR_ZOOM = 16.0
        private val PLACES = setOf(CarView.HERE, CarView.NEAR)
        private const val FIT_MAX_ZOOM = 15.6
        /** La zone la plus petite qu'on cadre, en degrés (~400 m). */
        private const val MIN_DEG = 0.004
        /** La voiture entre dans un cadrage si elle est à moins de tant de degrés de ce qu'il tient (~50 km). */
        private const val NEAR_DEG = 0.5
        private const val FIT_PAD_DP = 44
        private const val MIN_SEEN_DP = 120
        private const val MAX_SHIFT = 3.0
        private const val EASE_MS = 600
        private const val ROUTE_DP = 9f
        private const val ROUTE_NEAR_DP = 17f
        /** À cette distance de la voiture, une rue est celle où l'on roule. */
        private const val ROAD_NEAR_DP = 14f
        private val ROAD_NOT = listOf("rail", "pier", "runway", "taxiway")
        /** Une épingle se lit d'un coup d'œil, à un bras de distance : plus grande que sur le téléphone. */
        private const val PIN_SCALE = 1.7f

        /** Une carte pour la voiture ; MapLibre qui ne se charge pas : `null`, l'écran garde ses listes sur un fond uni. */
        fun create(context: Context, fond: MapFond?): CarMap? {
            val zone = fond?.zone
            val start = CameraPosition.Builder()
                .target(if (zone != null) LatLng((zone.south + zone.north) / 2, (zone.west + zone.east) / 2) else LatLng(46.6, 2.35))
                .zoom(5.0).build()
            // une vue de texture : elle se compose avec ce que nous dessinons par-dessus, sur l'écran d'un autre
            val options = MapLibreMapOptions.createFromAttributes(context)
                .textureMode(true).compassEnabled(false).logoEnabled(false).attributionEnabled(false)
                .maxZoomPreference(MAX_ZOOM).camera(start)
            return try {
                val view = MapView(context, options).also { it.onCreate(null) }
                CarMap(context, view, context.resources.displayMetrics.density)
            } catch (_: LinkageError) {
                null
            } catch (_: RuntimeException) {
                null
            }
        }
    }
}

/**
 * Ce que nous dessinons par-dessus la carte en conduisant : la flèche de la voiture, sa vitesse et la limitation, le nom
 * de la rue, et d'où vient la carte. Rien d'autre : Google n'admet là que ce qui sert à conduire.
 */
@SuppressLint("ViewConstructor") // créée par le code seulement
internal class CarHud(context: Context, private val density: Float) : View(context) {
    var ink: CarInk = CarInk.of(false)
        set(value) { field = value; arrowBitmap = null; invalidate() }
    var attribution: String = ""
    var area: CarArea? = null
    var puck: CarPuck? = null
    var arrow: Boolean = false

    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private var arrowBitmap: Bitmap? = null
    private fun dp(v: Float) = v * density

    init {
        setWillNotDraw(false)
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    override fun onDraw(canvas: Canvas) {
        val a = area ?: CarArea(0, 0, width, height)
        if (attribution.isNotEmpty()) mention(canvas, a)
        val p = puck ?: return
        if (arrow) {
            val b = arrowBitmap ?: arrowImage(ink, density).also { arrowBitmap = it }
            canvas.drawBitmap(b, a.centerX - b.width / 2f, a.anchorY - b.height / 2f, null)
        }
        val speedRight = p.speedKmh?.let { speed(canvas, a, it, p.limitKmh) } ?: a.left.toFloat()
        if (p.road.isNotEmpty() && arrow) road(canvas, a, p.road, speedRight)
    }

    /** La vitesse, dans son cartouche, avec le panneau de la limitation s'il est connu ; rend où il finit. */
    private fun speed(canvas: Canvas, a: CarArea, kmh: Int, limit: Int?): Float {
        val left = a.left + dp(20f)
        val bottom = a.bottom - dp(16f)
        val height = dp(88f)
        val number = "$kmh"
        paint.typeface = BOLD
        paint.textAlign = Paint.Align.LEFT
        paint.textSize = dp(36f)
        val numberWidth = maxOf(paint.measureText(number), paint.measureText("88"))
        paint.textSize = dp(18f)
        val textWidth = maxOf(numberWidth, paint.measureText(UNIT))
        val textLeft = left + if (limit != null) dp(8f + 72f + 16f) else dp(28f)
        val right = textLeft + textWidth + dp(28f)
        card(canvas, left, bottom - height, right, bottom)
        val middle = bottom - height / 2
        if (limit != null) {
            val c = left + dp(8f + 36f)
            paint.color = LIMIT_RED
            canvas.drawCircle(c, middle, dp(36f), paint)
            paint.color = Color.WHITE
            canvas.drawCircle(c, middle, dp(27f), paint)
            paint.color = Color.BLACK
            paint.textAlign = Paint.Align.CENTER
            paint.textSize = dp(if (limit >= 100) 24f else 29f)
            canvas.drawText("$limit", c, middle - (paint.descent() + paint.ascent()) / 2, paint)
        }
        paint.textAlign = Paint.Align.LEFT
        paint.textSize = dp(36f)
        paint.color = if (limit != null && kmh > limit) ink.over else ink.ink
        canvas.drawText(number, textLeft, middle + dp(8f), paint)
        paint.typeface = REGULAR
        paint.textSize = dp(18f)
        paint.color = ink.soft
        canvas.drawText(UNIT, textLeft, middle + dp(29f), paint)
        return right
    }

    /** Le nom de la rue, sous la voiture ; trop long, il s'abrège, et ne passe jamais sur la vitesse. */
    private fun road(canvas: Canvas, a: CarArea, name: String, speedRight: Float) {
        paint.typeface = MEDIUM
        paint.textSize = dp(24f)
        paint.textAlign = Paint.Align.CENTER
        val top = minOf(a.anchorY + dp(48f), a.bottom - dp(16f + 44f))
        val beside = top + dp(44f) > a.bottom - dp(16f + 88f) // à la hauteur de la vitesse
        val half = minOf(a.centerX - if (beside) speedRight + dp(12f) else a.left + dp(12f), a.right - a.centerX - dp(12f))
        val room = 2 * (half - dp(22f))
        if (room < dp(60f)) return
        var text = name
        if (paint.measureText(text) > room) {
            text = name.take(paint.breakText(name, true, room - paint.measureText("…"), null)).trimEnd() + "…"
        }
        val w = paint.measureText(text) / 2 + dp(22f)
        card(canvas, a.centerX - w, top, a.centerX + w, top + dp(44f))
        paint.color = ink.ink
        canvas.drawText(text, a.centerX.toFloat(), top + dp(22f) - (paint.descent() + paint.ascent()) / 2, paint)
    }

    private fun mention(canvas: Canvas, a: CarArea) {
        paint.typeface = REGULAR
        paint.textSize = dp(13f)
        paint.textAlign = Paint.Align.RIGHT
        val right = a.right - dp(12f)
        val bottom = a.bottom - dp(6f)
        val w = paint.measureText(attribution)
        paint.color = ink.card
        paint.alpha = 0xB0
        canvas.drawRoundRect(right - w - dp(6f), bottom - dp(18f), right + dp(6f), bottom, dp(4f), dp(4f), paint)
        paint.color = ink.soft
        canvas.drawText(attribution, right, bottom - dp(5f), paint)
    }

    private fun card(canvas: Canvas, left: Float, top: Float, right: Float, bottom: Float) {
        paint.color = ink.card
        paint.setShadowLayer(dp(8f), 0f, dp(2f), 0x44000000)
        val r = minOf(dp(44f), (bottom - top) / 2)
        canvas.drawRoundRect(left, top, right, bottom, r, r, paint)
        paint.clearShadowLayer()
    }

    companion object {
        private val BOLD = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.BOLD)
        private val MEDIUM = android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL)
        private val REGULAR = android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.NORMAL)
        private const val UNIT = "km/h"
        private val LIMIT_RED = 0xFFD3202A.toInt()

        /** La flèche de la voiture : celle de la maquette, son bord dans la couleur du fond. */
        fun arrowImage(ink: CarInk, density: Float): Bitmap {
            val size = (74 * density).toInt().coerceAtLeast(8)
            val bitmap = createBitmap(size, size)
            val k = size / 48f
            val path = Path().apply {
                moveTo(24 * k, 5 * k)
                lineTo(40 * k, 41 * k)
                lineTo(24 * k, 33 * k)
                lineTo(8 * k, 41 * k)
                close()
            }
            val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                strokeJoin = Paint.Join.ROUND
                strokeWidth = 3.5f * k
            }
            Canvas(bitmap).run {
                paint.style = Paint.Style.FILL
                paint.color = ink.map.accent
                paint.setShadowLayer(2.5f * k, 0f, 1.5f * k, 0x66000000)
                drawPath(path, paint)
                paint.clearShadowLayer()
                paint.style = Paint.Style.STROKE
                paint.color = ink.map.raised
                drawPath(path, paint)
            }
            return bitmap
        }
    }
}
