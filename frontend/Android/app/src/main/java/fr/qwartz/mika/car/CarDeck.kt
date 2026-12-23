package fr.qwartz.mika.car

import android.content.Intent
import androidx.car.app.AppManager
import androidx.car.app.CarContext
import androidx.car.app.CarToast
import androidx.car.app.HostException
import androidx.car.app.ScreenManager
import androidx.car.app.constraints.ConstraintManager
import androidx.core.net.toUri
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.auth.Session
import fr.qwartz.mika.data.db.Kv
import fr.qwartz.mika.data.guide.DriveFix
import fr.qwartz.mika.data.guide.GeoTarget
import fr.qwartz.mika.data.guide.Guide
import fr.qwartz.mika.data.guide.GuideRoute
import fr.qwartz.mika.data.guide.GuideState
import fr.qwartz.mika.data.guide.GuideStop
import fr.qwartz.mika.data.guide.RouteAsk
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.carte.CarteApi
import fr.qwartz.mika.data.moi.carte.CarteInfo
import fr.qwartz.mika.data.moi.carte.CarteStyle
import fr.qwartz.mika.data.moi.carte.DriveStyle
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.MODES
import fr.qwartz.mika.data.moi.carte.MapFond
import fr.qwartz.mika.data.moi.carte.TripsApi
import fr.qwartz.mika.ui.map.MapKit
import fr.qwartz.mika.ui.map.StyleAssets
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.SerializationException
import kotlin.math.roundToInt

/**
 * Ce que partagent les écrans de la voiture (ADR 0383) : la carte et ce qu'elle montre, où l'on est, les appels au
 * serveur, le guidage. Un par branchement à la voiture ; [scope] est le sien, sur le fil principal. L'écran au premier
 * plan pose sa scène ([show]) ; la voiture, elle, ne vient que d'ici.
 */
internal class CarDeck(val car: CarContext, val graph: AppGraph, private val scope: CoroutineScope) {
    val kit = CarKit(car)
    val carte = CarteApi(graph.moi)
    val trips = TripsApi(graph.moi)
    val guide: Guide get() = graph.guide
    val now: Long get() = graph.clock.wallMs()
    val steps = TaskSteps()

    /** Android Auto a demandé de jouer les trajets sans rouler (l'essai que Google fait passer à un GPS). */
    var simulating = false

    private var fond: MapFond? = null
    private var scene = CarScene()
    private val surface = CarSurface(graph.context) { context -> if (MapKit.install(graph.context, graph)) CarMap.create(context, fond) else null }
    val map: CarMap? get() = surface.map

    private var styling: Job? = null
    private var locating: Job? = null
    private var fix: DriveFix? = null
    /** Le dernier cap su : à l'arrêt, un GPS n'en a plus, et la carte ne se met pas à tourner. */
    private var bearing: Double? = null
    private var road = ""
    private var info: CarteInfo? = null

    // ── Sa vie ──────────────────────────────────────────────────────────

    fun start() {
        surface.onMap = {
            restyle()
            it.show(scene)
            place(first = true)
        }
        car.getCarService(AppManager::class.java).setSurfaceCallback(surface)
        scope.launch { guide.state.collect { place() } }
        scope.launch {
            graph.ready.await()
            graph.store.kvGet(Kv.CAR_FOND)?.let(::decoded)?.let { useFond(it) }
            readFond()
        }
    }

    /** L'écran de la voiture nous montre : on suit la position ; caché, on ne l'écoute plus (le guidage a la sienne). */
    fun shown(on: Boolean) {
        locating?.cancel()
        locating = if (on) scope.launch { graph.driveLocation.fixes.collect { onFix(it) } } else null
        if (!on) { // rouverte dans une heure, elle ne partira pas de là
            fix = null
            bearing = null
        }
    }

    fun close() = surface.close()

    // ── La carte ────────────────────────────────────────────────────────

    /** Ce que l'écran au premier plan pose sur la carte. */
    fun show(next: CarScene) {
        val other = next.driving != scene.driving
        scene = next
        if (other) restyle()
        map?.show(next)
        place()
    }

    /** Le jour, la nuit : l'hôte le dit. */
    fun restyle() {
        styling?.cancel()
        styling = scope.launch {
            val fond = fond?.takeIf { it.ready }
            val dark = car.isDarkMode
            val base = graph.auth.credentials()?.base?.canonical
            val layers = StyleAssets.load(graph.context, dark)
            val drawn = if (fond != null && base != null) CarteStyle.build(fond, base, if (scene.driving) layers?.let { DriveStyle.of(it, dark) } else layers) else null
            // sans fond, un aplat : la voiture, le trajet et les listes s'y lisent encore
            map?.setStyle(drawn ?: plain(dark), dark, if (drawn != null) fond?.attribution.orEmpty() else "")
        }
    }

    private suspend fun readFond() {
        val got = (carte.fond() as? MoiApi.Result.Ok)?.value ?: return
        if (!got.ready) return
        useFond(got)
        graph.store.kvPut(Kv.CAR_FOND, MikaJson.encodeToString(MapFond.serializer(), got))
    }

    private fun useFond(next: MapFond) {
        if (next == fond) return
        fond = next
        restyle()
    }

    private fun decoded(text: String): MapFond? = try {
        MikaJson.decodeFromString(MapFond.serializer(), text)
    } catch (_: SerializationException) {
        null
    }

    private fun plain(dark: Boolean) =
        """{"version":8,"sources":{},"layers":[{"id":"fond","type":"background","paint":{"background-color":"${if (dark) "#1b1b21" else "#e8e6ef"}"}}]}"""

    fun zoom(by: Double) {
        map?.zoom(by)
    }

    // ── Où l'on est ─────────────────────────────────────────────────────

    val here: LatLon? get() = fix?.at

    /** Où l'on est, en attendant un peu que le GPS le dise ; `null` : il ne le dit pas. */
    suspend fun whereAmI(): LatLon? = when {
        here != null -> here
        !graph.driveLocation.permitted -> null
        else -> withTimeoutOrNull(FIX_WAIT_MS) { graph.driveLocation.fixes.first() }?.at
    }

    /** Le sens où l'on roule, si l'on roule. */
    private fun heading(): Int? = bearing?.takeIf { (fix?.speedMps ?: 0.0) > MOVING_MPS }?.let { Math.floorMod(it.roundToInt(), 360) }

    private fun onFix(next: DriveFix) {
        fix = next
        if ((next.speedMps ?: 0.0) > MOVING_MPS) next.bearing?.let { bearing = it }
        if (guide.state.value !is GuideState.Guiding) place()
    }

    /** Poser la voiture sur la carte : sur le trajet quand on guide, là où le GPS la dit sinon. */
    private fun place(first: Boolean = false) {
        val map = map ?: return
        val guiding = guide.state.value as? GuideState.Guiding
        val progress = guiding?.progress
        if (guiding != null && progress != null) {
            val from = if (scene.view == CarView.FOLLOW) progress.alongM - DONE_M else 0.0
            val puck = CarPuck(
                at = progress.at,
                bearing = progress.bearing,
                speedKmh = kmh(guiding.speedMps),
                limitKmh = guiding.limitKmh,
                road = if (progress.off) "" else progress.road,
                done = if (progress.off || !scene.driving) emptyList() else guiding.route.track.slice(from, progress.alongM),
            )
            map.move(puck, progress.nextM.takeIf { progress.next != null && !progress.off })
            return
        }
        val at = fix ?: return
        if (scene.driving && !first) road = map.roadAt(at.at, road)
        map.move(CarPuck(at.at, bearing, kmh(at.speedMps), road = if (scene.driving) road else ""))
    }

    // ── Le serveur ──────────────────────────────────────────────────────

    /** Une session est-elle ouverte sur ce téléphone ? */
    suspend fun signedIn(): Boolean {
        graph.ready.await()
        return graph.auth.session.value is Session.LoggedIn
    }

    /** Ce qui est branché sur le serveur : lu une fois par branchement. */
    suspend fun info(): MoiApi.Result<CarteInfo> {
        info?.let { return MoiApi.Result.Ok(it) }
        return carte.info().also { if (it is MoiApi.Result.Ok) info = it.value }
    }

    /**
     * Cette voiture espace les écrans que personne n'a demandés (dix secondes après un retour) au lieu de compter ce qui
     * change sous un même titre. Les autres comptent tout, et ferment l'app au sixième.
     */
    val lenient: Boolean by lazy {
        try {
            car.getCarService(ConstraintManager::class.java).isAppDrivenRefreshEnabled
        } catch (_: HostException) {
            false
        }
    }

    /** Combien de lignes cette voiture admet dans une liste (six au moins). */
    val rows: Int by lazy {
        try {
            car.getCarService(ConstraintManager::class.java).getContentLimit(ConstraintManager.CONTENT_LIMIT_TYPE_LIST)
        } catch (_: HostException) {
            CarKit.LIST_ROWS
        }.coerceIn(CarKit.LIST_ROWS, ROWS_MAX)
    }

    // ── Partir ──────────────────────────────────────────────────────────

    /** Le trajet d'ici à [stop] : il part dans le sens où l'on roule. */
    suspend fun routeTo(stop: GuideStop, avoid: List<String>): MoiApi.Result<GuideRoute>? {
        val from = whereAmI() ?: return null
        val ask = RouteAsk(listOf(from, stop.at), avoid, heading())
        return when (val got = carte.route(ask.points, MODES.first(), ask.avoid, ask.heading)) {
            is MoiApi.Result.Failed -> got
            is MoiApi.Result.Ok -> GuideRoute.of(got.value, listOf(stop), ask)?.let { MoiApi.Result.Ok(it) }
        }
    }

    /** Mika guide sur [route] ; si elle guidait déjà, on revient à son écran, qui suit le nouveau trajet. */
    fun depart(route: GuideRoute) {
        if (guide.state.value is GuideState.Guiding) car.getCarService(ScreenManager::class.java).popTo(GuidingPage.MARK)
        guide.start(route, simulating)
    }

    /** Passer la main à un autre GPS, la destination déjà posée. */
    fun handOver(stop: GuideStop) {
        handed = stop.at to graph.clock.elapsedMs()
        // « geo:lat,lon » : la seule forme d'un point que l'hôte promette à tout GPS
        val sent = open(Intent(CarContext.ACTION_NAVIGATE, "geo:${stop.lat},${stop.lon}".toUri()))
        if (!sent) toast(either("Aucun autre GPS n'a répondu.", "No other navigation app answered."))
    }

    private var handed: Pair<LatLon, Long>? = null

    /** On nous rend ce qu'on vient de passer : Mika est le GPS choisi dans la voiture, l'autre ne s'ouvrira pas ainsi. */
    fun bounced(target: GeoTarget): Boolean {
        val (at, since) = handed ?: return false
        handed = null
        if (target.at == null || graph.clock.elapsedMs() - since > BOUNCE_MS || !same(target.at, at)) return false
        toast(either("Mika est ton GPS dans la voiture : ouvre l'autre depuis le menu.", "Mika is your car's navigation app: open the other one from the menu."))
        return true
    }

    private fun same(a: LatLon, b: LatLon) = kotlin.math.abs(a.lat - b.lat) < 1e-4 && kotlin.math.abs(a.lon - b.lon) < 1e-4

    /** Le composeur de la voiture, sans lancer l'appel. */
    fun dial(tel: String) {
        if (!open(Intent(Intent.ACTION_DIAL, tel.toUri()))) toast(either("La voiture n'ouvre pas le téléphone.", "The car won't open the phone."))
    }

    private fun open(intent: Intent): Boolean = try {
        car.startCarApp(intent)
        true
    } catch (e: HostException) {
        graph.logger.w(TAG, "l'hôte n'ouvre pas ${intent.action}", e)
        false
    } catch (e: SecurityException) {
        graph.logger.w(TAG, "ouverture refusée : ${intent.action}", e)
        false
    }

    /** Une étape de plus sur le trajet suivi : on revient au guidage tout de suite, le nouveau trajet arrive derrière. */
    fun addStop(stop: GuideStop, alongM: Double?, seen: GuideRoute? = null) {
        car.getCarService(ScreenManager::class.java).popTo(GuidingPage.MARK)
        toast(either("J'ajoute ${stop.name}…", "Adding ${stop.name}…"))
        scope.launch {
            graph.carMemory.chose(stop)
            guide.addStop(stop, alongM, seen)?.let(::toast)
        }
    }

    fun toast(text: String) = CarToast.makeText(car, text, CarToast.LENGTH_LONG).show()

    companion object {
        private const val TAG = "CarDeck"
        private const val FIX_WAIT_MS = 6_000L
        private const val MOVING_MPS = 1.5
        private const val ROWS_MAX = 20
        /** Ce qu'on garde du chemin parcouru derrière la voiture. */
        private const val DONE_M = 3_000.0
        private const val BOUNCE_MS = 6_000L

        fun kmh(mps: Double?): Int? = mps?.let { (it * 3.6).roundToInt() }
    }
}
