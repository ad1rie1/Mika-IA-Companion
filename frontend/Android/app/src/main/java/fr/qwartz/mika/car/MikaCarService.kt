package fr.qwartz.mika.car

import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.res.Configuration
import androidx.car.app.CarAppService
import androidx.car.app.CarContext
import androidx.car.app.HostException
import androidx.car.app.Screen
import androidx.car.app.ScreenManager
import androidx.car.app.Session
import androidx.car.app.SessionInfo
import androidx.car.app.navigation.NavigationManager
import androidx.car.app.navigation.NavigationManagerCallback
import androidx.car.app.navigation.model.Destination
import androidx.car.app.navigation.model.Trip
import androidx.car.app.validation.HostValidator
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.lifecycleScope
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.either
import fr.qwartz.mika.graph
import fr.qwartz.mika.data.guide.GeoTarget
import fr.qwartz.mika.data.guide.GuideState
import fr.qwartz.mika.data.guide.GuideStop
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/** La carte de Mika dans la voiture (ADR 0383) : Android Auto s'y branche, et n'y a pas d'autre entrée. */
class MikaCarService : CarAppService() {
    /** Seuls les hôtes connus de Google affichent l'app ; une version de développement accepte aussi l'hôte d'essai. */
    override fun createHostValidator(): HostValidator =
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) {
            HostValidator.ALLOW_ALL_HOSTS_VALIDATOR
        } else {
            HostValidator.Builder(applicationContext).addAllowedHosts(androidx.car.app.R.array.hosts_allowlist_sample).build()
        }

    override fun onCreateSession(sessionInfo: SessionInfo): Session = CarSession(graph)
}

/**
 * Un branchement à la voiture. Le guidage vit à côté, dans l'app : changer pour la musique ne l'arrête pas. Débranchée,
 * la voiture le suspend ; rebranchée dans les dix minutes (un câble qui bouge, un plein), il reprend où il en était.
 */
internal class CarSession(private val graph: AppGraph) : Session() {
    private var deck: CarDeck? = null
    private var wheel: CarWheel? = null
    private var voice: GuideVoice? = null

    init {
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) {
                deck?.shown(true)
            }

            override fun onStop(owner: LifecycleOwner) {
                deck?.shown(false)
            }

            override fun onDestroy(owner: LifecycleOwner) {
                graph.guide.interrupt()
                wheel?.close()
                voice?.close()
                deck?.close()
            }
        })
    }

    override fun onCreateScreen(intent: Intent): Screen {
        val deck = CarDeck(carContext, graph, lifecycleScope).also { this.deck = it }
        val voice = GuideVoice(graph, lifecycleScope) { deck.toast(it) }.also { this.voice = it }
        deck.start()
        voice.start()
        wheel = CarWheel(deck, carContext, lifecycleScope).also { it.start() }
        val home = HomePage(deck)
        val asked = target(intent)
        // pas tout de suite : la bibliothèque pose l'écran rendu ici par-dessus ceux qu'on aurait déjà ouverts
        lifecycleScope.launch(Dispatchers.Main) {
            if (asked != null) go(deck, asked) else graph.guide.resume()
            graph.guide.state.collect { follow(deck, it) }
        }
        if (asked != null || graph.driveLocation.permitted) return home
        carContext.getCarService(ScreenManager::class.java).push(home)
        return PermissionPage(deck)
    }

    override fun onNewIntent(intent: Intent) {
        val deck = deck ?: return
        val asked = target(intent) ?: return
        if (!deck.bounced(asked)) go(deck, asked)
    }

    override fun onCarConfigurationChanged(newConfiguration: Configuration) {
        deck?.restyle()
    }

    /** Où une autre appli, l'assistant ou une notification demande d'aller ; une ouverture ordinaire : `null`. */
    private fun target(intent: Intent): GeoTarget? =
        if (intent.action == CarContext.ACTION_NAVIGATE) GeoTarget.parse(intent.dataString) else null

    private fun go(deck: CarDeck, asked: GeoTarget) {
        val screens = carContext.getCarService(ScreenManager::class.java)
        // pendant un guidage, le sien reste dessous : sans lui, la position suivante refermerait ce qu'on ouvre ici
        val under = screens.screenStack.firstOrNull { it.marker == GuidingPage.MARK } as? CarPage ?: CarPage.root(screens)
        val at = asked.at
        under?.back(
            if (at != null) {
                DeparturePage(deck, GuideStop(asked.text.ifBlank { either("Destination demandée", "Requested destination") }, at.lat, at.lon))
            } else {
                SearchPage(deck, asked.text)
            },
        )
    }

    /** Le guidage mène les écrans : il commence, le sien s'ouvre ; il s'arrête ou arrive, on n'y reste pas. */
    private fun follow(deck: CarDeck, state: GuideState) {
        val screens = carContext.getCarService(ScreenManager::class.java)
        val open = screens.screenStack.firstNotNullOfOrNull { it.marker }
        when (state) {
            is GuideState.Guiding -> if (open != GuidingPage.MARK) {
                screens.popToRoot()
                screens.push(GuidingPage(deck))
                GuideService.start(graph)
            }
            is GuideState.Arrived -> if (open != ArrivalPage.MARK) {
                screens.popToRoot()
                screens.push(ArrivalPage(deck, state))
            }
            GuideState.Idle -> if (open != null) screens.popToRoot()
        }
    }
}

/**
 * Ce que l'hôte sait du guidage hors de notre écran (l'écran derrière le volant, le tableau de bord), et ce qu'il nous
 * demande : se taire quand un autre GPS prend la route, ou jouer un trajet sans rouler.
 */
internal class CarWheel(private val deck: CarDeck, car: CarContext, private val scope: CoroutineScope) {
    private val manager = car.getCarService(NavigationManager::class.java)
    private val drive = DriveKit(deck.kit) { deck.now }
    private var guiding = false
    private var told: DriveSign? = null

    fun start() {
        manager.setNavigationManagerCallback(object : NavigationManagerCallback {
            override fun onStopNavigation() {
                guiding = false // l'hôte l'a déjà arrêté de son côté
                deck.guide.stop()
            }

            override fun onAutoDriveEnabled() {
                deck.simulating = true
                (deck.guide.state.value as? GuideState.Guiding)?.let { if (!it.simulated) deck.guide.start(it.route, simulated = true) }
            }
        })
        scope.launch { deck.guide.state.collect { tell(it) } }
    }

    private fun tell(state: GuideState) {
        if (state !is GuideState.Guiding) return end()
        try {
            if (!guiding) {
                manager.navigationStarted()
                guiding = true
                told = null
            }
            val sign = DriveSign.of(state, deck.now)
            if (sign == told) return
            told = sign
            manager.updateTrip(trip(state, sign))
        } catch (e: HostException) {
            deck.graph.logger.w(TAG, "l'hôte n'a pas pris le trajet", e)
        }
    }

    fun end() {
        if (!guiding) return
        guiding = false
        told = null
        try {
            manager.navigationEnded()
        } catch (e: HostException) {
            deck.graph.logger.w(TAG, "l'hôte n'a pas pris la fin du trajet", e)
        }
    }

    /** Débranchée : la bibliothèque croit alors le guidage arrêté, et le dirait — on ne pourrait plus le reprendre. */
    fun close() {
        end()
        manager.clearNavigationManagerCallback()
    }

    private fun trip(state: GuideState.Guiding, sign: DriveSign): Trip {
        val trip = Trip.Builder().addDestination(Destination.Builder().setName(state.destination.name.ifBlank { " " }).build(), drive.estimate(sign.left, sign.leftMin))
        val maneuver = sign.maneuver
        if (sign.trouble != null || !sign.located || maneuver == null) return trip.setLoading(true).build()
        val seconds = state.progress?.let { p -> p.nextM / maxOf(state.speedMps ?: 0.0, SLOWEST_MPS) } ?: 0.0
        trip.addStep(drive.step(maneuver), drive.estimate(sign.distance, (seconds / 60).toLong()))
        state.progress?.road?.takeIf { it.isNotBlank() }?.let(trip::setCurrentRoad)
        return trip.build()
    }

    private companion object {
        const val TAG = "CarWheel"
        const val SLOWEST_MPS = 5.0
    }
}
