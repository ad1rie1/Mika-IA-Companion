package fr.qwartz.mika.car

import android.Manifest
import androidx.car.app.model.Template
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.guide.GuideState
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.carte.Category
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.ScenePin
import fr.qwartz.mika.data.moi.carte.TripSummary
import fr.qwartz.mika.data.moi.carte.legsByStop
import fr.qwartz.mika.data.net.MessageNote
import fr.qwartz.mika.data.net.MikaProtocol
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/** Le nom de la carte dans la voiture. */
private val TITLE: String get() = either("Carte de Mika", "Mika's map")

/** Ce que l'accueil a lu : ses lignes, ou pourquoi il n'en a pas ([network] : le serveur ne répondait pas). */
internal sealed interface Welcome {
    data class Refused(val text: String, val network: Boolean = false) : Welcome
    data class Lines(val lines: List<CarLine>, val scene: CarScene) : Welcome {
        /** Ce qui s'en lit : deux accueils qui disent la même chose sont le même. */
        val said: List<String> get() = lines.map { line -> line.title + "\n" + line.text.joinToString("") { it.text } }

        /** Ses titres : tant qu'ils ne changent pas, l'hôte prend le nouvel accueil pour le même, et ne compte rien. */
        val titles: List<String> get() = lines.map { it.title }
    }
}

/**
 * L'accueil : le prochain arrêt d'un voyage en cours, puis où chercher. Sans session ou sans serveur, [RefusedPage] le
 * dit par-dessus. Il se relit à l'arrivée, et quand on y revient après un moment ([FRESH_MS]) : un arrêt a pu être passé,
 * elle a pu chercher autre chose. Pas à chaque retour : la voiture ferait passer sa relecture avant l'écran qu'on touche.
 *
 * Il est sous tous les autres : un cran qu'il prendrait en changeant de lignes manquerait à tous les chemins. Y revenir
 * n'en coûte aucun, quoi qu'il montre alors ; lues à l'écran, de nouvelles lignes attendent donc ce retour ([next]).
 */
internal class HomePage(deck: CarDeck) : CarPage(deck) {
    private var content: Welcome.Lines? = null
    private var next: Welcome.Lines? = null
    private var fresh = true
    private var readMs = 0L

    override fun opened() {
        look {
            again()
            // la carte n'attend pas le GPS ; quand il répond, le prochain arrêt dit à combien il est
            if (content != null && deck.here == null && deck.whereAmI() != null) again()
        }
        pageScope.launch { deck.guide.state.collect { if (it is GuideState.Arrived) look { again() } } }
    }

    override fun shown() {
        // il a pu se lire sous un autre écran, et n'avoir rien à montrer
        val ready = fresh && (busy || content != null)
        fresh = false
        if (ready) return
        next?.let(::set)
        if (content == null || deck.graph.clock.elapsedMs() - readMs > FRESH_MS) look { again() }
    }

    private suspend fun again() {
        val was = content?.said
        take(read())
        // vidé, il attend sous le refus : il ne se redit pas
        if (content != null && content?.said != was) refresh()
    }

    /** Ce qu'il montrera, relu par [RefusedPage] ; rend pourquoi il n'a toujours rien, ou `null`. */
    suspend fun retry(): String? = when (val got = read()) {
        is Welcome.Lines -> { set(got); null }
        is Welcome.Refused -> got.text
    }

    private fun set(lines: Welcome.Lines) {
        content = lines
        next = null
        readMs = deck.graph.clock.elapsedMs()
        scene = lines.scene
    }

    private fun take(got: Welcome) {
        val was = content
        when {
            got is Welcome.Lines -> if (!front || was == null || deck.lenient || got.titles == was.titles) set(got) else next = got
            // ses lignes restent bonnes le temps d'une coupure ; sans session, elles ne sont plus à personne
            got is Welcome.Refused && (was == null || !got.network) -> {
                content = null
                next = null
                if (front) open(RefusedPage(deck, this, got.text))
            }
        }
    }

    private suspend fun read(): Welcome {
        if (!deck.signedIn()) return Welcome.Refused(either("Connecte-toi d'abord sur ton téléphone.", "Sign in on your phone first."))
        (deck.info() as? MoiApi.Result.Failed)?.let { return refused(it) }
        return coroutineScope {
            // chacun à son rythme, mais pas plus que ce qu'on attend devant un écran : en retard, sa ligne manque
            val listed = async { withTimeoutOrNull(LINE_WAIT_MS) { deck.trips.list() } }
            val trips = async { (listed.await() as? MoiApi.Result.Ok)?.value.orEmpty() }
            val next = async { withTimeoutOrNull(LINE_WAIT_MS) { nextStop(trips.await()) } }
            val found = async { withTimeoutOrNull(LINE_WAIT_MS) { deck.found(1).firstOrNull() } }
            // le serveur répondait en se branchant ; plus maintenant
            (listed.await() as? MoiApi.Result.Failed)?.takeIf { it.error.network }?.let { return@coroutineScope refused(it) }
            val mine = CarWords.tripsInOrder(trips.await(), deck.now)
            val stop = next.await()
            Welcome.Lines(
                listOfNotNull(
                    stop?.first,
                    CarLine(Chip(CarGlyph.LOCATE), either("Autour de moi", "Around me"), listOf(Bit(either("Manger, dormir, faire le plein…", "Eat, sleep, fill up…")))) { open(AroundPage(deck)) },
                    found.await()?.let(::foundLine),
                    mine.firstOrNull()?.let { first ->
                        val more = if (mine.size > 1) "…" else ""
                        CarLine(Chip(CarGlyph.ROUTE), either("Mes voyages", "My trips"), listOf(Bit("${first.title}$more"))) { open(TripsPage(deck)) }
                    },
                ),
                CarScene(pins = listOfNotNull(stop?.second), view = CarView.HERE),
            )
        }
    }

    private fun refused(failed: MoiApi.Result.Failed) = Welcome.Refused(
        if (failed.error.network) either("Le serveur de Mika ne répond pas. Vérifie le réseau, puis réessaie.", "Mika's server isn't responding. Check the network, then try again.") else failed.error.message,
        failed.error.network,
    )

    private fun foundLine(note: MessageNote): CarLine {
        val text = note.text.trim().trimEnd('.')
        val since = CarWords.since(note.at, deck.now)
        val said = if (text.isEmpty()) CarWords.capital(since) else "$text, $since"
        return CarLine(Chip(CarGlyph.SPARKLE, hers = true), either("Trouvé par Mika", "Found by Mika"), listOf(Bit(said, CarTone.HERS))) { open(FoundPage(deck)) }
    }

    /** Le premier arrêt d'aujourd'hui où l'on n'est pas passé, et son épingle. */
    private suspend fun nextStop(trips: List<TripSummary>): Pair<CarLine, ScenePin>? {
        for (summary in trips) {
            val today = CarWords.todayIn(summary.start, summary.days, deck.now) ?: continue
            val trip = (deck.trips.read(summary.id) as? MoiApi.Result.Ok)?.value ?: continue
            val day = trip.days.firstOrNull { it.n == today } ?: continue
            val stop = CarWords.nextIn(day, deck.graph.carMemory.passed(trip.id)) ?: continue
            val leg = (deck.trips.route(trip.id) as? MoiApi.Result.Ok)?.value?.let { legsByStop(it)[stop.id] }
            val reach = CarWords.stopReach(stop, CarWords.before(trip, stop.id), leg, deck.here)
            val said = listOf(either("Prochain arrêt", "Next stop"), reach).filter { it.isNotEmpty() }.joinToString(" · ")
            val line = CarLine(Chip(CarGlyph.FLAG), stop.name, listOf(Bit(said))) { open(TripPage(deck, trip.id, trip.title)) }
            return line to pin(LatLon(stop.lat!!, stop.lon!!), hers = stop.hers, selected = true)
        }
        return null
    }

    override fun template(): Template {
        val free = kit.button(CarGlyph.COMPASS, "GPS") { open(FreePage(deck)) }
        return onMap(kit.list(TITLE, content?.lines?.take(deck.rows), root = true), kit.strip(free, kit.button(CarGlyph.SEARCH) { search() }))
    }

    private companion object {
        const val LINE_WAIT_MS = 7_000L
        /** Ce que l'accueil dit vaut encore. */
        const val FRESH_MS = 120_000L
    }
}

/** Pourquoi l'accueil n'a rien à montrer. « Réessayer » le relit, et n'y revient que s'il a des lignes. */
internal class RefusedPage(deck: CarDeck, private val home: HomePage, private val text: String) : CarPage(deck) {
    override val kind = StepKind.LAST

    private fun retry() {
        if (busy) return
        deck.toast(either("Je réessaie…", "Trying again…"))
        // la réponse se dit en passant : un autre message à l'écran serait un écran de plus
        load { home.retry()?.let(deck::toast) ?: finish() }
    }

    override fun template(): Template = onMap(
        kit.message(TITLE, text, listOf(CarButton(CarKit.RETRY, main = true, icon = CarGlyph.REFRESH, onTap = ::retry)), root = true),
        kit.strip(kit.button(CarGlyph.COMPASS, "GPS") { open(FreePage(deck)) }),
    )
}

/** Ce qu'elle a cherché ou montré, la dernière fois d'abord : ses notes, gardées avec la conversation sur ce téléphone. */
internal suspend fun CarDeck.found(limit: Int): List<MessageNote> = graph.store.recentNotes(NOTED_MESSAGES)
    .filter { it.ref.isNotBlank() && (it.kind == MikaProtocol.NOTE_LOOK || it.kind == MikaProtocol.NOTE_MAP) }
    .distinctBy { it.ref }
    .take(limit)

private const val NOTED_MESSAGES = 60

/** « Trouvé par Mika » : les lieux de sa dernière recherche, puis ceux d'avant tant qu'il y a de la place. */
internal class FoundPage(deck: CarDeck) : CarPage(deck) {
    private var parts: List<Pair<String, List<CarLine>>>? = null
    private var failed = ""

    override fun opened() = load {
        val got = coroutineScope { deck.found(LOOKS).map { note -> async { note to deck.carte.regard(note.ref) } }.awaitAll() }
        failed = got.firstNotNullOfOrNull { (_, r) -> (r as? MoiApi.Result.Failed)?.error?.takeIf { !it.gone }?.message }.orEmpty()
        val pins = ArrayList<ScenePin>()
        var n = 0
        parts = got.mapNotNull { (note, r) ->
            val regard = (r as? MoiApi.Result.Ok)?.value ?: return@mapNotNull null
            val since = CarWords.since(note.at, deck.now)
            val lines = regard.places.filter { it.at != null }.take((deck.rows - n).coerceAtLeast(0)).map { place ->
                n++
                pins.add(pin(place.at!!, n, hers = true))
                CarLine(Chip(number = n, hers = true), CarWords.placeName(place), listOf(Bit(CarWords.hersLine(place, deck.here)))) {
                    open(PlacePage(deck, place, CarFact(CarGlyph.SPARKLE, either("Trouvé par Mika", "Found by Mika"), Bit(CarWords.capital(since), CarTone.HERS))))
                }
            }
            "${regard.title.ifBlank { note.text }} · $since".trim(' ', '·') to lines
        }
        scene = CarScene(pins = pins, view = if (pins.isEmpty()) CarView.HERE else CarView.FIT)
    }

    override fun template(): Template = onMap(
        kit.sections(
            either("Trouvé par Mika", "Found by Mika"),
            parts,
            failed.ifEmpty { either("Rien à montrer ici : demande-lui un endroit avant de partir.", "Nothing to show here: ask her for a place before you leave.") },
        ),
        kit.strip(kit.button(CarGlyph.SEARCH) { search() }),
    )

    private companion object {
        const val LOOKS = 3
    }
}

/** « Autour de moi » : les catégories du serveur, celles qui servent sur la route d'abord. */
internal class AroundPage(deck: CarDeck) : CarPage(deck) {
    private var lines: List<CarLine>? = null
    private var failed = ""

    override fun opened() = load {
        when (val got = deck.info()) {
            is MoiApi.Result.Failed -> { failed = got.error.message; lines = emptyList() }
            is MoiApi.Result.Ok -> lines = inOrder(got.value.categories).take(deck.rows).map { cat ->
                val more = if (cat.id == "route") listOf(Bit(either("Stations, bornes, aires, parkings", "Petrol, chargers, rest areas, parking"))) else emptyList()
                CarLine(Chip(GLYPHS[cat.id] ?: CarGlyph.PIN), cat.label, more) { open(ResultsPage(deck, cat)) }
            }
        }
    }

    override fun template(): Template =
        onMap(kit.list(either("Autour de moi", "Around me"), lines, failed), kit.strip(kit.button(CarGlyph.SEARCH) { search() }))

    companion object {
        private val GLYPHS = linkedMapOf(
            "manger" to CarGlyph.FOOD, "route" to CarGlyph.CAR, "dormir" to CarGlyph.BED, "voir" to CarGlyph.EYE,
            "courses" to CarGlyph.CART, "sante" to CarGlyph.HEALTH, "nature" to CarGlyph.TREE,
        )

        /** Celles qui servent en voiture, puis les autres dans l'ordre du serveur ; les villes se cherchent par leur nom. */
        fun inOrder(all: List<Category>): List<Category> {
            val first = GLYPHS.keys.mapNotNull { id -> all.firstOrNull { it.id == id } }
            return first + all.filter { it !in first && it.id != "villes" }
        }
    }
}

/**
 * La position précise, demandée sur le téléphone à la première fois : sans elle, la carte ne sait pas où l'on est et
 * Mika ne guide pas. Google n'ouvre cette demande qu'à l'arrêt.
 */
internal class PermissionPage(deck: CarDeck) : CarPage(deck) {
    override val kind = StepKind.LAST

    override fun template(): Template = onMap(
        kit.message(
            either("Où es-tu ?", "Where are you?"),
            either(
                "Pour te guider, autorise la position précise sur ton téléphone.",
                "To guide you, allow precise location on your phone.",
            ),
            listOf(
                CarButton(either("Autoriser", "Allow"), main = true, parked = true) { ask() },
                CarButton(either("Plus tard", "Later")) { finish() },
            ),
        ),
    )

    private fun ask() = carContext.requestPermissions(listOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)) { _, _ ->
        deck.graph.driveLocation.permissionChanged()
        if (deck.graph.driveLocation.permitted) finish() else deck.toast(either("La position précise n'est pas autorisée.", "Precise location isn't allowed."))
    }
}
