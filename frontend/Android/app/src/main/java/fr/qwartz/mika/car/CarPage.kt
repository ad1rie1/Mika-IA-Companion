package fr.qwartz.mika.car

import androidx.car.app.Screen
import androidx.car.app.ScreenManager
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.Template
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.lifecycleScope
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.guide.GuideStop
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.Place
import fr.qwartz.mika.data.moi.carte.ScenePin
import fr.qwartz.mika.data.moi.carte.validPoint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Un écran de la voiture (ADR 0383) : un gabarit que l'hôte dessine, et ce que la carte montre derrière ([scene]).
 *
 * **Android Auto n'enchaîne que cinq gabarits** avant un guidage, et ferme l'app au sixième ([TaskSteps]). Un écran en
 * coûte donc un, jamais deux : il ne change de contenu qu'en sortant de sa lecture (« en cours », puis les lignes), ou
 * quand on y revient ; pour le reste, [change].
 *
 * **L'hôte compte aussi le rythme** : au-delà de quelques mises à jour rapprochées, il retarde la suivante de deux
 * secondes, et il perd celle qu'on demande avant qu'il ait posé la précédente. Un écran se lit donc avant de s'ouvrir
 * ([open]), et se redit par [refresh], jamais par `invalidate`.
 */
internal abstract class CarPage(protected val deck: CarDeck) : Screen(deck.car) {
    protected val kit: CarKit get() = deck.kit
    protected val pageScope: CoroutineScope get() = lifecycleScope

    /** Ce que la carte montre derrière cet écran. */
    protected var scene = CarScene(view = CarView.HERE)
        set(value) {
            field = value
            if (front) deck.show(value)
        }
    /** Il est à l'écran. */
    protected var front = false
        private set

    /** Ce qu'il est pour le compte de l'hôte. */
    protected open val kind = StepKind.LIST
    /** À quel cran l'hôte l'a compté ; zéro : pas encore montré. */
    private var step = 0

    private var asked = false
    private var reading: Job? = null
    /** Sa lecture est en cours. */
    protected val busy: Boolean get() = reading?.isActive == true
    private var opening: Job? = null
    private var saying: Job? = null
    private var insisting: Job? = null
    /** Quand l'hôte a pris le dernier gabarit ; `null` : il n'en a pas encore, le premier dira tout. */
    private val takenMs = MutableStateFlow<Long?>(null)

    init {
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onCreate(owner: LifecycleOwner) = begin()

            override fun onStart(owner: LifecycleOwner) {
                front = true
                deck.show(scene)
                shown()
                insist(deck.graph.clock.elapsedMs())
            }

            override fun onStop(owner: LifecycleOwner) {
                front = false
            }
        })
    }

    private fun begin() {
        if (asked) return
        asked = true
        opened()
    }

    /** Il va s'ouvrir, ou vient de le faire : lire ce qu'il montre. */
    protected open fun opened() = Unit

    /** Il est à l'écran : à l'ouverture, et au retour d'un autre. */
    protected open fun shown() = Unit

    /** Ce qu'il montre, tel qu'il est maintenant. */
    protected abstract fun template(): Template

    final override fun onGetTemplate(): Template {
        count()
        takenMs.value = deck.graph.clock.elapsedMs()
        return template()
    }

    private fun count() {
        val below = screenManager.screenStack.dropWhile { it !== this }.drop(1)
        when {
            // la bibliothèque le lit sous un autre, pour dire à l'hôte ce qu'il y a dessous
            screenManager.top !== this -> if (step == 0) step = below.size + 1
            step == 0 -> step = deck.steps.first(kind, below.count { (it as? CarPage)?.step == 0 })
            else -> deck.steps.again(step)
        }
    }

    /** Redire l'écran à l'hôte, sans lui en demander deux coup sur coup. */
    protected fun refresh() {
        val since = deck.graph.clock.elapsedMs() - (takenMs.value ?: return)
        saying?.cancel()
        saying = pageScope.launch {
            delay(SETTLE_MS - since)
            val from = deck.graph.clock.elapsedMs()
            invalidate()
            insist(from)
        }
    }

    /** L'hôte perd parfois une demande, et la voiture resterait sur l'écran d'avant : on redemande jusqu'à ce qu'il le prenne. */
    private fun insist(from: Long) {
        insisting?.cancel()
        insisting = pageScope.launch {
            repeat(INSIST_TIMES) {
                if (withTimeoutOrNull(INSIST_MS) { takenMs.first { it != null && it >= from } } != null || !front) return@launch
                invalidate()
            }
        }
    }

    /** Le lire, et l'attendre un peu : au-delà, il s'ouvre en disant qu'il lit encore. */
    private suspend fun ready() {
        begin()
        withTimeoutOrNull(READY_MS) { reading?.join() }
    }

    /** Aller à [page]. Un second toucher pendant qu'elle se lit ne compte pas. */
    protected fun open(page: CarPage) = go(page) { put(page) }

    /**
     * Montrer autre chose sous le même titre. Une voiture tolérante ([CarDeck.lenient]) l'admet sur place ([here]) ; une
     * stricte y verrait un écran de plus, et [instead] prend la place de celui-ci en repassant par celui du dessous.
     */
    protected fun change(instead: () -> CarPage, here: () -> Unit) {
        if (deck.lenient) return here()
        val page = instead()
        go(page) {
            val under = screenManager.screenStack.drop(1).firstOrNull() as? CarPage ?: return@go put(page)
            under.back(page)
        }
    }

    private fun put(page: CarPage) {
        if (deck.lenient || TaskSteps.fits(step, page.kind)) return screenManager.push(page)
        // le chemin est trop long (cela n'arrive pas par nos boutons ordinaires) : on repart de l'accueil
        deck.graph.logger.w(TAG, "${page.javaClass.simpleName} après le cran $step : par l'accueil")
        root(screenManager)?.back(page)
    }

    /**
     * Revenir à cet écran, puis ouvrir [page] par-dessus. Une voiture stricte doit l'avoir revu entre les deux, sinon
     * elle ne rend aucun cran ; une tolérante ferait alors attendre [page] dix secondes, et n'en a pas besoin.
     */
    fun back(page: CarPage) {
        val since = deck.graph.clock.elapsedMs()
        val seen = screenManager.top === this
        while (screenManager.top !== this && screenManager.stackSize > 1) screenManager.pop()
        if (seen || deck.lenient) return screenManager.push(page)
        opening?.cancel()
        opening = pageScope.launch {
            withTimeoutOrNull(TAKEN_MS) {
                takenMs.first { it != null && it >= since }
                delay(SETTLE_MS)
            }
            if (screenManager.top === this@CarPage) screenManager.push(page)
        }
    }

    private fun go(page: CarPage, then: () -> Unit) {
        if (opening?.isActive == true) return
        opening = pageScope.launch {
            page.ready()
            if (front) then()
        }
    }

    /** Lire, puis montrer. */
    protected fun load(block: suspend CoroutineScope.() -> Unit) = look {
        block()
        refresh()
    }

    /** Lire, sans rien redire. */
    protected fun look(block: suspend CoroutineScope.() -> Unit) {
        reading?.cancel()
        reading = pageScope.launch(block = block)
    }

    /** Un gabarit sur la carte, avec les boutons qu'elle a partout. */
    protected fun onMap(content: Template, strip: ActionStrip? = null): Template =
        kit.onMap(content, kit.mapStrip(CarGlyph.LOCATE, { deck.map?.recenter() }, deck::zoom), strip)

    protected fun search() = open(SearchPage(deck))

    companion object {
        private const val TAG = "CarPage"
        /** Ce qu'on attend un écran avant de l'ouvrir. */
        private const val READY_MS = 900L
        /** Le temps qu'il faut à l'hôte pour poser un gabarit. */
        private const val SETTLE_MS = 500L
        /** Il a perdu la demande s'il n'a rien pris au bout de ce temps. */
        private const val INSIST_MS = 1_200L
        private const val INSIST_TIMES = 5
        /** Ce qu'on attend l'hôte avant d'ouvrir quand même. */
        private const val TAKEN_MS = 4_000L

        /** L'accueil, tout en bas. */
        fun root(manager: ScreenManager): CarPage? = manager.screenStack.lastOrNull() as? CarPage

        /** L'hôte coupe un message à deux lignes quand il a des boutons : le nôtre tient dedans. */
        val NOWHERE: String
            get() = either(
                "Je ne sais pas encore où tu es. Réessaie dans un instant.",
                "I don't know where you are yet. Try again in a moment.",
            )

        fun pin(at: LatLon, n: Int = 0, hers: Boolean = false, selected: Boolean = false, id: String = "$n"): ScenePin =
            ScenePin(id, at.lat, at.lon, label = if (n > 0) "$n" else "", mika = hers, selected = selected)

        fun stopOf(p: Place): GuideStop? = if (validPoint(p.lat, p.lon)) GuideStop(CarWords.placeName(p), p.lat!!, p.lon!!) else null
    }
}
