package fr.qwartz.mika.car

import androidx.activity.OnBackPressedCallback
import androidx.car.app.model.DateTimeWithZone
import androidx.car.app.model.Distance
import androidx.car.app.model.Template
import androidx.car.app.navigation.model.MessageInfo
import androidx.car.app.navigation.model.NavigationTemplate
import androidx.car.app.navigation.model.RoutingInfo
import androidx.car.app.navigation.model.Step
import androidx.car.app.navigation.model.TravelEstimate
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.guide.GuideManeuver
import fr.qwartz.mika.data.guide.GuideRoute
import fr.qwartz.mika.data.guide.GuideState
import fr.qwartz.mika.data.guide.GuideStop
import fr.qwartz.mika.data.guide.Trouble
import fr.qwartz.mika.data.guide.signs
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SceneLine
import fr.qwartz.mika.data.moi.carte.TripStop
import fr.qwartz.mika.data.moi.carte.legWords
import fr.qwartz.mika.data.moi.carte.legsByStop
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import java.util.TimeZone
import kotlin.math.roundToLong

/** Avant de partir : combien de temps, par où, et qui guide — Mika, ou un autre GPS (son trafic compte parfois). */
internal class DeparturePage(deck: CarDeck, private val stop: GuideStop, private val avoid: List<String> = emptyList()) : CarPage(deck) {
    override val kind = StepKind.LAST
    private var route: GuideRoute? = null
    private var facts: List<CarFact>? = null
    private var failed: String? = null

    init {
        scene = CarScene(pins = listOf(pin(stop.at, selected = true)), view = CarView.FIT)
    }

    override fun opened() = read()

    private fun read() = load {
        deck.graph.carMemory.chose(stop)
        when (val got = deck.routeTo(stop, avoid)) {
            null -> failed = NOWHERE
            is MoiApi.Result.Failed -> failed = got.error.message
            is MoiApi.Result.Ok -> {
                failed = null
                route = got.value
                facts = CarWords.departure(got.value.itinerary, deck.now)
                scene = scene.copy(lines = listOf(SceneLine(got.value.track.points)))
            }
        }
    }

    override fun template(): Template {
        val other = CarButton(either("Autre GPS", "Other GPS")) { deck.handOver(stop) }
        failed?.let { text ->
            // un volet de deux lignes, comme celui qu'on attendait : autrement, le trajet retrouvé serait un écran de plus
            val said = listOf(
                CarFact(CarGlyph.ROUTE, either("Pas de trajet", "No route"), Bit(text)),
                CarFact(CarGlyph.COMPASS, either("Un autre GPS peut t'y mener", "Another GPS can take you there")),
            )
            val again = CarButton(CarKit.RETRY, main = true, icon = CarGlyph.REFRESH) { change({ DeparturePage(deck, stop, avoid) }, ::read) }
            return onMap(kit.pane(stop.name, said.map { Chip(it.icon) to it }, listOf(again, other)))
        }
        val go = CarButton(either("Démarrer", "Start"), main = true, icon = CarGlyph.ROUTE) { route?.let(deck::depart) }
        return onMap(kit.pane(stop.name, facts?.map { Chip(it.icon) to it }, listOf(go, other)))
    }
}

/** Le mode GPS sans destination : la carte tourne avec la voiture, sa vitesse et la rue s'y lisent. */
internal class FreePage(deck: CarDeck) : CarPage(deck) {
    override val kind = StepKind.DRIVE

    init {
        scene = CarScene(view = CarView.FOLLOW, driving = true)
    }

    override fun template(): Template = NavigationTemplate.Builder()
        .setActionStrip(
            kit.strip(
                kit.button(CarGlyph.PIN) { open(AroundPage(deck)) },
                kit.button(CarGlyph.SEARCH) { search() },
                kit.button(CarGlyph.CLOSE, either("Quitter", "Exit")) { screenManager.popToRoot() },
            ),
        )
        .setMapActionStrip(kit.mapStrip(CarGlyph.LOCATE, { deck.map?.recenter() }, deck::zoom))
        .build()
}

/** Ce que l'hôte montre d'une manœuvre et de l'arrivée, tel qu'il se lit : tant que rien n'en change, rien ne se renvoie. */
internal data class DriveSign(
    val maneuver: GuideManeuver?,
    val then: GuideManeuver?,
    val distance: Pair<Double, CarWords.CarUnit>,
    val left: Pair<Double, CarWords.CarUnit>,
    val leftMin: Long,
    /** L'heure d'arrivée, à la minute : dans un bouchon, elle seule change. */
    val arrival: Long,
    val trouble: Trouble?,
    val muted: Boolean,
    val located: Boolean,
    /** Le trajet entier à l'écran, ou la carte bougée : son bouton ramène à la voiture. */
    val away: Boolean = false,
) {
    companion object {
        fun of(s: GuideState.Guiding, nowMs: Long, away: Boolean = false): DriveSign {
            val p = s.progress
            val all = s.route.maneuvers
            val leftS = p?.leftS ?: s.route.itinerary.durationS
            return DriveSign(
                maneuver = p?.next?.let(all::getOrNull),
                then = p?.then?.let(all::getOrNull),
                distance = CarWords.distance(p?.nextM ?: 0.0),
                left = CarWords.distance(p?.leftM ?: s.route.lengthM),
                leftMin = (leftS / 60).roundToLong(),
                arrival = (nowMs + (leftS * 1000).toLong()) / 60_000,
                trouble = s.trouble,
                muted = s.muted,
                located = p != null,
                away = away,
            )
        }
    }
}

/** Ce que l'hôte prend d'un guidage : l'écran, le tableau de bord et la notification en font chacun leur dessin. */
internal class DriveKit(private val kit: CarKit, private val now: () -> Long) {
    fun distance(d: Pair<Double, CarWords.CarUnit>): Distance = Distance.create(
        d.first,
        when (d.second) {
            CarWords.CarUnit.M -> Distance.UNIT_METERS
            CarWords.CarUnit.KM -> Distance.UNIT_KILOMETERS
            CarWords.CarUnit.KM_TENTH -> Distance.UNIT_KILOMETERS_P1
        },
    )

    /** La manœuvre : son dessin, et où elle mène en deux lignes. */
    fun step(m: GuideManeuver): Step {
        val made = CarManeuver.of(m.step)
        val (main, more) = m.step.signs()
        val cue = listOf(main, more).filter { it.isNotBlank() }.joinToString("\n").ifBlank { m.step.text.trimEnd('.') }
        return Step.Builder(cue.ifBlank { " " }).setManeuver(made.build(kit.icon(made.icon, CarKit.ON_SIGN)))
            .apply { m.step.roads.firstOrNull()?.let(::setRoad) }.build()
    }

    /** La suivante, quand elle vient aussitôt : « Puis Avenue du Rhône ». */
    fun nextStep(m: GuideManeuver): Step {
        val made = CarManeuver.of(m.step)
        val where = m.step.signs().first.ifBlank { m.step.text.trimEnd('.').replaceFirstChar(Char::lowercase) }
        return Step.Builder(either("Puis $where", "Then $where")).setManeuver(made.build(kit.icon(made.icon, CarKit.ON_SIGN))).build()
    }

    fun estimate(left: Pair<Double, CarWords.CarUnit>, minutes: Long): TravelEstimate = TravelEstimate.Builder(
        distance(left), DateTimeWithZone.create(now() + minutes * 60_000, TimeZone.getDefault()),
    ).setRemainingTimeSeconds(minutes * 60).build()
}

/**
 * Le guidage : la manœuvre, l'arrivée, la voiture suivie. L'écran ne part que si on l'arrête ou qu'on arrive — le bouton
 * retour de la voiture ne perd pas le trajet.
 */
internal class GuidingPage(deck: CarDeck) : CarPage(deck) {
    override val kind = StepKind.DRIVE
    private var state = deck.guide.state.value as? GuideState.Guiding
    private var overview = false
    private var sign: DriveSign? = null
    private val drive = DriveKit(kit) { deck.now }

    init {
        marker = MARK
        scene = sceneOf()
    }

    override fun opened() {
        carContext.onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() = follow()
        })
        pageScope.launch {
            deck.guide.state.collect { next ->
                state = next as? GuideState.Guiding ?: return@collect
                val drawn = sceneOf()
                if (drawn != scene) scene = drawn
                redraw()
            }
        }
    }

    private fun redraw() {
        val now = state?.let { DriveSign.of(it, deck.now, away()) }
        if (now != sign) refresh()
    }

    private fun away() = overview || deck.map?.moved == true

    /** Quitté, l'ancien tracé passe en gris le temps du nouveau. */
    private fun sceneOf(): CarScene {
        val s = state ?: return CarScene(view = CarView.FOLLOW, driving = true)
        val points = s.route.track.points
        val leg = s.progress?.leg ?: 0
        return CarScene(
            pins = s.route.stops.drop(leg).mapIndexed { i, stop -> pin(stop.at, selected = i == s.route.stops.size - leg - 1, id = "arret-$i") },
            lines = if (s.trouble == null) listOf(SceneLine(points)) else emptyList(),
            old = if (s.trouble == null) emptyList() else points,
            view = if (overview) CarView.FIT else CarView.FOLLOW,
            driving = true,
        )
    }

    private fun follow() {
        overview = false
        scene = sceneOf()
        deck.map?.recenter()
        redraw()
    }

    private fun lookOver() {
        if (away()) return follow()
        overview = true
        scene = sceneOf()
        redraw()
    }

    override fun template(): Template {
        val s = state
        val shown = s?.let { DriveSign.of(it, deck.now, away()) }
        sign = shown
        val muted = s?.muted == true
        val builder = NavigationTemplate.Builder()
            .setBackgroundColor(CarKit.SIGN)
            .setActionStrip(
                kit.strip(
                    kit.button(if (muted) CarGlyph.MUTED else CarGlyph.SOUND) { deck.guide.mute(!muted) },
                    kit.button(CarGlyph.SEARCH) { open(AlongPage(deck)) },
                    kit.button(CarGlyph.CLOSE, either("Arrêter", "Stop")) { deck.guide.stop() },
                ),
            )
            .setMapActionStrip(kit.mapStrip(if (shown?.away == true) CarGlyph.LOCATE else CarGlyph.OVERVIEW, ::lookOver, deck::zoom))
        if (shown == null) return builder.build()
        val maneuver = shown.maneuver
        when {
            shown.trouble == Trouble.NO_NETWORK -> builder.setNavigationInfo(
                MessageInfo.Builder(either("Pas de réseau", "No network"))
                    .setText(either("Nouveau trajet dès son retour.", "New route as soon as it's back.")).build(),
            )
            shown.trouble == Trouble.BUSY -> builder.setNavigationInfo(
                MessageInfo.Builder(either("Mika ne répond pas", "Mika isn't answering"))
                    .setText(either("Je redemande un trajet.", "Asking for a route again.")).build(),
            )
            shown.trouble == Trouble.NO_ROUTE -> builder.setNavigationInfo(
                MessageInfo.Builder(either("Pas de trajet d'ici", "No route from here"))
                    .setText(either("Je réessaie en roulant.", "I'll try again as you drive.")).build(),
            )
            // « Nouveau trajet… », ou le premier point du GPS qu'on attend
            shown.trouble == Trouble.RECALCULATING || !shown.located || maneuver == null -> builder.setNavigationInfo(RoutingInfo.Builder().setLoading(true).build())
            else -> builder.setNavigationInfo(
                RoutingInfo.Builder().setCurrentStep(drive.step(maneuver), drive.distance(shown.distance))
                    .apply { shown.then?.let { setNextStep(drive.nextStep(it)) } }.build(),
            )
        }
        if (shown.trouble == null) builder.setDestinationTravelEstimate(drive.estimate(shown.left, shown.leftMin))
        return builder.build()
    }

    companion object {
        const val MARK = "guidage"
    }
}

/** Ce qu'on cherche devant soi : de quoi rouler, de quoi manger. */
internal enum class Ahead(val glyph: CarGlyph, val cat: String, val kinds: List<String>) {
    FUEL(CarGlyph.CAR, "", listOf("fuel")),
    FOOD(CarGlyph.FOOD, "manger", emptyList()),
    CHARGE(CarGlyph.BOLT, "", listOf("charging_station")),
    ;

    val title: String
        get() = when (this) {
            FUEL -> either("Stations sur la route", "Petrol on the way")
            FOOD -> either("Manger sur la route", "Food on the way")
            CHARGE -> either("Bornes sur la route", "Chargers on the way")
        }

    val label: String
        get() = when (this) {
            FUEL -> either("Stations-service", "Petrol stations")
            FOOD -> either("Manger", "Food")
            CHARGE -> either("Bornes de recharge", "Charging stations")
        }
}

/**
 * Chercher en étant guidé : quoi, devant soi, ou ailleurs. Une liste et non des boutons sur la carte : pendant un guidage,
 * l'hôte les retire tous de cet écran pour y montrer la prochaine manœuvre.
 */
internal class AlongPage(deck: CarDeck) : CarPage(deck) {
    init {
        scene = scene.copy(lines = remaining(deck), view = CarView.FIT, driving = true)
    }

    override fun template(): Template = onMap(
        kit.list(
            either("Sur la route", "On the way"),
            Ahead.entries.map { what -> CarLine(Chip(what.glyph), what.label, emptyList()) { open(AheadPage(deck, what)) } } +
                CarLine(Chip(CarGlyph.SEARCH), either("Un autre lieu, une adresse", "Another place, an address"), emptyList()) { search() },
        ),
    )

    companion object {
        /** Ce qui reste du trajet suivi. */
        fun remaining(deck: CarDeck): List<SceneLine> {
            val s = deck.guide.state.value as? GuideState.Guiding ?: return emptyList()
            return listOf(SceneLine(s.route.track.slice(s.progress?.alongM ?: 0.0, s.route.lengthM)))
        }
    }
}

/** Ce qu'on trouve devant soi sur le trajet suivi ; en toucher un l'ajoute comme étape, et le guidage reprend. */
internal class AheadPage(deck: CarDeck, private val what: Ahead) : CarPage(deck) {
    private var lines: List<CarLine>? = null
    private var empty = ""

    override fun opened() = load {
        val s = deck.guide.state.value as? GuideState.Guiding
        val at = s?.progress?.alongM ?: 0.0
        val got = s?.route?.ask?.let { ask -> deck.carte.ahead(ask.points, ask.avoid, ask.heading, at, what.cat, what.kinds) }
        val places = (got as? MoiApi.Result.Ok)?.value.orEmpty().filter { it.at != null }.take(deck.rows)
        empty = (got as? MoiApi.Result.Failed)?.error?.message ?: if ((s?.route?.lengthM ?: 0.0) - at > AHEAD_M) {
            either("Rien de tel devant toi, sur les 150 prochains kilomètres.", "Nothing like that ahead, in the next 150 kilometres.")
        } else {
            either("Rien de tel d'ici l'arrivée.", "Nothing like that before you arrive.")
        }
        lines = places.mapIndexed { i, p ->
            CarLine(Chip(number = i + 1), CarWords.placeName(p), listOf(Bit(CarWords.aheadLine(p, at)))) { stopOf(p)?.let { deck.addStop(it, p.alongM, s?.route) } }
        }
        scene = CarScene(
            pins = places.mapIndexed { i, p -> pin(p.at!!, i + 1) },
            lines = AlongPage.remaining(deck), view = CarView.FIT, driving = true,
        )
    }

    override fun template(): Template = onMap(kit.list(what.title, lines, empty))

    private companion object {
        /** Jusqu'où le serveur cherche devant soi (`…/itineraire/devant`). */
        const val AHEAD_M = 150_000.0
    }
}

/** On est arrivé : de quel côté c'est, et l'arrêt d'après si c'était un voyage. */
internal class ArrivalPage(deck: CarDeck, private val arrived: GuideState.Arrived) : CarPage(deck) {
    override val kind = StepKind.LAST

    private class Next(val stop: TripStop, val number: Int, val go: GuideStop, val avoid: List<String>, val text: String)

    private var next: Next? = null

    /** L'arrêt suivant se cherche encore : sa ligne, venue après coup, serait un écran de plus. */
    private var looking = arrived.stop.trip.isNotEmpty()

    init {
        marker = MARK
        scene = CarScene(pins = listOf(pin(arrived.stop.at, selected = true)), view = CarView.NEAR)
    }

    override fun opened() {
        if (!looking) return
        load {
            val found = withTimeoutOrNull(NEXT_WAIT_MS) { nextStop() }
            next = found
            looking = false
            if (found != null) scene = scene.copy(pins = scene.pins + pin(LatLon(found.stop.lat!!, found.stop.lon!!), found.number, hers = found.stop.hers))
        }
    }

    private suspend fun nextStop(): Next? {
        val trip = (deck.trips.read(arrived.stop.trip) as? MoiApi.Result.Ok)?.value ?: return null
        val stop = CarWords.after(trip, arrived.stop.stop) ?: return null
        val day = trip.days.first { d -> d.stops.any { it.id == stop.id } }
        val leg = (deck.trips.route(trip.id) as? MoiApi.Result.Ok)?.value?.let { legsByStop(it)[stop.id] }
        val reach = leg?.let { legWords(it).split(" · ").asReversed().joinToString(" · ") }.orEmpty()
        val text = listOf(either("Arrêt suivant", "Next stop"), reach).filter { it.isNotEmpty() }.joinToString(" · ")
        return Next(stop, day.stops.indexOfFirst { it.id == stop.id } + 1, CarWords.stopOf(trip, stop), trip.avoid, text)
    }

    override fun template(): Template {
        val facts = listOfNotNull(
            Chip(CarGlyph.FLAG) to CarFact(CarGlyph.FLAG, arrived.stop.name, Bit(arrived.side.text)),
            next?.let { Chip(number = it.number, hers = it.stop.hers) to CarFact(CarGlyph.FLAG, it.stop.name, Bit(it.text)) },
        )
        val n = next
        val end = CarButton(either("Terminer", "Done"), main = n == null) { deck.guide.dismiss() }
        val go = n?.let { CarButton(either("Arrêt suivant", "Next stop"), main = true, icon = CarGlyph.ROUTE) { open(DeparturePage(deck, it.go, it.avoid)) } }
        return onMap(kit.pane(either("Tu es arrivé", "You have arrived"), facts.takeUnless { looking }, listOfNotNull(go, end), root = true))
    }

    companion object {
        const val MARK = "arrivee"
        /** Sans réponse du serveur, on est arrivé quand même. */
        private const val NEXT_WAIT_MS = 3_000L
    }
}
