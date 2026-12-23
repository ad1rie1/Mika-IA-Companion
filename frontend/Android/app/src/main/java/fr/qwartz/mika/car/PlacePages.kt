package fr.qwartz.mika.car

import androidx.car.app.model.Action
import androidx.car.app.model.ItemList
import androidx.car.app.model.Row
import androidx.car.app.model.SearchTemplate
import androidx.car.app.model.Template
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.guide.GuideState
import fr.qwartz.mika.data.guide.GuideStop
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.carte.Category
import fr.qwartz.mika.data.moi.carte.Place
import fr.qwartz.mika.data.moi.carte.PlaceFiche
import fr.qwartz.mika.data.moi.carte.PlaceFilters
import fr.qwartz.mika.data.moi.carte.PlacesQuery
import fr.qwartz.mika.data.moi.carte.addressWanted
import fr.qwartz.mika.data.moi.carte.ficheId
import fr.qwartz.mika.data.moi.carte.km
import fr.qwartz.mika.data.moi.carte.placeWhat
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Les plus proches d'une catégorie, numérotés comme leurs épingles. */
internal class ResultsPage(deck: CarDeck, private val category: Category, private var openOnly: Boolean = false) : CarPage(deck) {
    private var lines: List<CarLine>? = null
    private var empty = ""

    override fun opened() = read()

    private fun filter() = change({ ResultsPage(deck, category, !openOnly) }) {
        openOnly = !openOnly
        read()
    }

    private fun read() = load {
        val here = deck.whereAmI()
        val got = here?.let {
            deck.carte.list(PlacesQuery(cat = category.id, near = it, limit = deck.rows, filters = PlaceFilters(open = openOnly), here = true))
        }
        val places = (got as? MoiApi.Result.Ok)?.value?.places.orEmpty().filter { it.at != null }
        empty = when {
            here == null -> NOWHERE
            got is MoiApi.Result.Failed -> got.error.message
            openOnly -> either("Rien d'ouvert en ce moment autour de toi.", "Nothing open around you right now.")
            else -> either("Rien de tel autour de toi.", "Nothing like that around you.")
        }
        lines = places.mapIndexed { i, p -> CarLine(Chip(number = i + 1), CarWords.placeName(p), CarWords.placeLine(p)) { open(PlacePage(deck, p)) } }
        scene = CarScene(pins = places.mapIndexed { i, p -> pin(p.at!!, i + 1) }, view = if (places.isEmpty()) CarView.HERE else CarView.FIT)
    }

    override fun template(): Template {
        val filter = kit.button(CarGlyph.CLOCK, if (openOnly) either("Tous", "All") else either("Ouverts", "Open now"), ::filter)
        return onMap(kit.list(category.label, lines, empty), kit.strip(filter, kit.button(CarGlyph.SEARCH) { search() }))
    }
}

/** Un lieu : ce qu'on en sait en quatre lignes, et y aller. [hers] : comment elle y est mêlée. */
internal class PlacePage(deck: CarDeck, private val place: Place, private val hers: CarFact? = null) : CarPage(deck) {
    override val kind = StepKind.LAST
    private var fiche: PlaceFiche? = null
    private var read = false

    init {
        scene = CarScene(pins = listOfNotNull(place.at?.let { pin(it, hers = hers != null, selected = true) }), view = CarView.FIT)
    }

    override fun opened() = load {
        // sa fiche en dit plus (l'adresse, le téléphone) ; sans elle, ce que la liste savait suffit pour y aller
        fiche = ficheId(place)?.let { (deck.carte.place(it) as? MoiApi.Result.Ok)?.value }
        read = true
    }

    override fun template(): Template {
        val stop = stopOf(place)
        val tel = CarWords.phoneOf(fiche)
        val shown = fiche?.place?.takeIf { it.name.isNotBlank() }?.copy(distanceM = place.distanceM, rating = place.rating ?: fiche?.place?.rating) ?: place
        val facts = if (read) CarWords.placeFacts(shown, fiche, hers).map { Chip(it.icon, hers = it.text.tone == CarTone.HERS) to it } else null
        return onMap(
            kit.pane(
                CarWords.placeName(place), facts,
                listOfNotNull(
                    stop?.let { CarButton(either("Y aller", "Go there"), main = true, icon = CarGlyph.ROUTE) { open(DeparturePage(deck, it)) } },
                    tel?.let { CarButton(either("Appeler", "Call"), icon = CarGlyph.PHONE) { deck.dial(it) } },
                ),
            ),
        )
    }
}

/**
 * Chercher : on dicte, ou on reprend un endroit récent (Android Auto ferme le clavier en roulant). Un résultat mène au
 * départ ; pendant un guidage, il devient une étape. [asked] : ce qu'une autre appli, ou l'assistant, a demandé — où
 * aller, donc un départ, même pendant un guidage.
 */
internal class SearchPage(deck: CarDeck, private val asked: String = "") : CarPage(deck) {
    private var typed = asked
    private var rows: List<Triple<CarGlyph, GuideStop, String>>? = null
    private var empty = ""
    private var job: Job? = null

    override fun opened() = look(asked, wait = false)

    private fun look(text: String, wait: Boolean) {
        typed = text
        job?.cancel()
        job = pageScope.launch {
            if (text.isBlank()) {
                rows = deck.graph.carMemory.recents().take(deck.rows).map { r -> Triple(CarGlyph.HISTORY, r.stop, CarWords.capital(CarWords.since(r.at, deck.now))) }
                empty = either("Dis une ville, une adresse, un lieu.", "Say a city, an address, a place.")
                refresh()
                return@launch
            }
            if (wait) delay(TYPE_MS)
            // l'ancienne liste reste le temps d'une réponse rapide ; lente, l'écran dit qu'il cherche
            val slow = launch {
                delay(SLOW_MS)
                rows = null
                refresh()
            }
            val near = deck.here
            val found = deck.carte.places(text, near = near, limit = deck.rows)
            val places = (found as? MoiApi.Result.Ok)?.value.orEmpty()
            val ready = (deck.info() as? MoiApi.Result.Ok)?.value?.addresses?.ready == true
            val streets = if (addressWanted(text, places.isNotEmpty(), ready)) deck.carte.addresses(text) else null
            val addresses = (streets as? MoiApi.Result.Ok)?.value.orEmpty()
            // un numéro de rue cherché : son adresse avant les lieux qui lui ressemblent
            val all = if (text.any(Char::isDigit)) addresses + places else places + addresses
            rows = all.mapNotNull { p -> stopOf(p)?.let { Triple(if (p.category == ADDRESS) CarGlyph.PIN else CarGlyph.SEARCH, it, said(p)) } }.take(deck.rows)
            empty = listOf(found, streets).firstNotNullOfOrNull { (it as? MoiApi.Result.Failed)?.error?.message }
                ?: either("Rien trouvé pour « $text ».", "Nothing found for “$text”.")
            slow.cancel()
            refresh()
        }
    }

    private fun said(p: Place): String = listOf(km(p.distanceM), placeWhat(p)).filter { it.isNotBlank() }.joinToString(" · ")

    private fun choose(stop: GuideStop) {
        val guiding = deck.guide.state.value as? GuideState.Guiding
        if (guiding != null && asked.isBlank()) deck.addStop(stop, guiding.progress?.alongM) else open(DeparturePage(deck, stop))
    }

    override fun template(): Template {
        val builder = SearchTemplate.Builder(object : SearchTemplate.SearchCallback {
            override fun onSearchTextChanged(searchText: String) = look(searchText.trim(), wait = true)
            override fun onSearchSubmitted(searchText: String) = look(searchText.trim(), wait = false)
        })
            .setHeaderAction(Action.BACK)
            .setSearchHint(either("Une ville, une adresse, un lieu", "A city, an address, a place"))
            .setShowKeyboardByDefault(false)
        if (typed.isNotEmpty()) builder.setInitialSearchText(typed)
        val shown = rows ?: return builder.setLoading(true).build()
        val list = ItemList.Builder()
        if (shown.isEmpty()) list.setNoItemsMessage(empty)
        for ((glyph, stop, text) in shown) {
            list.addItem(
                Row.Builder().setTitle(stop.name).setImage(kit.icon(glyph.res), Row.IMAGE_TYPE_ICON).setBrowsable(true).setOnClickListener { choose(stop) }
                    .apply { if (text.isNotBlank()) addText(text) }.build(),
            )
        }
        return builder.setItemList(list.build()).build()
    }

    private companion object {
        /** La dictée arrive d'un coup, la frappe par lettres. */
        const val TYPE_MS = 500L
        const val SLOW_MS = 700L
        const val ADDRESS = "adresse"
    }
}
