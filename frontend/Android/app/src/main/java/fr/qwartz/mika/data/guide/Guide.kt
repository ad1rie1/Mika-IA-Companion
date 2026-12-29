package fr.qwartz.mika.data.guide

import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.carte.CarteApi
import fr.qwartz.mika.data.moi.carte.Itinerary
import fr.qwartz.mika.data.moi.carte.LatLon
import fr.qwartz.mika.data.moi.carte.SpeedLimits
import fr.qwartz.mika.data.moi.carte.Step
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

/** Ce que le guidage demande au serveur. */
interface GuideSource {
    suspend fun route(ask: RouteAsk): MoiApi.Result<Itinerary>
    suspend fun limits(ask: RouteAsk, leg: Int, at: Int): MoiApi.Result<SpeedLimits>
}

/** Le vrai : l'API de la Carte, en voiture. */
class CarteGuideSource(private val api: CarteApi) : GuideSource {
    override suspend fun route(ask: RouteAsk) = api.route(ask.points, MODE, ask.avoid, ask.heading)
    override suspend fun limits(ask: RouteAsk, leg: Int, at: Int) = api.limits(ask.points, ask.avoid, ask.heading, leg, at)

    private companion object {
        const val MODE = "voiture"
    }
}

/** De quel côté est l'arrivée. */
enum class Side {
    LEFT, RIGHT, UNKNOWN;

    val text: String
        get() = when (this) {
            LEFT -> either("Sur la gauche", "On the left")
            RIGHT -> either("Sur la droite", "On the right")
            UNKNOWN -> ""
        }

    companion object {
        /** De quel côté est l'arrivée, d'après la sorte de sa consigne. */
        fun of(kind: String?): Side = when (kind) {
            "arrive_left" -> LEFT
            "arrive_right" -> RIGHT
            else -> UNKNOWN
        }
    }
}

/** Pourquoi l'on n'est plus guidé pour l'instant. */
enum class Trouble { RECALCULATING, NO_NETWORK, BUSY, NO_ROUTE }

sealed interface GuideState {
    data object Idle : GuideState

    /** On guide. [progress] `null` : pas encore de position. [trouble] : on a quitté le trajet ([route] est l'ancien). */
    data class Guiding(
        val route: GuideRoute,
        val progress: Progress? = null,
        val speedMps: Double? = null,
        val limitKmh: Int? = null,
        val trouble: Trouble? = null,
        val muted: Boolean = false,
        val simulated: Boolean = false,
    ) : GuideState {
        val destination: GuideStop get() = route.stops.last()
    }

    data class Arrived(val stop: GuideStop, val side: Side, val at: LatLon) : GuideState
}

/**
 * Le guidage (ADR 0383) : il suit la voiture sur son trajet, en redemande un quand elle le quitte, dit quoi faire et
 * sait la limitation du moment. Ce sont les mesures de position ([fixes]) qui le font avancer : aucune minuterie, rien
 * qui interroge le serveur à intervalles. La position ne quitte le téléphone qu'en tête d'un trajet redemandé.
 *
 * Tout son état ne se touche que sur le fil de [scope] (un seul à la fois).
 */
class Guide(
    private val source: GuideSource,
    private val fixes: () -> Flow<DriveFix>,
    private val scope: CoroutineScope,
    private val elapsedMs: () -> Long,
    /** Un arrêt atteint (une étape, ou la destination). */
    private val onReached: suspend (GuideStop) -> Unit = {},
    /** Le réseau revient : un trajet qui l'attendait se redemande aussitôt. */
    private val online: Flow<Unit> = emptyFlow(),
    private val sharing: JourneyShare? = null,
) {
    private val _state = MutableStateFlow<GuideState>(GuideState.Idle)
    val state: StateFlow<GuideState> = _state.asStateFlow()

    private val _spoken = MutableSharedFlow<String>(extraBufferCapacity = 4, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    /** Ce que la voix doit dire, au moment de le dire ; rien quand elle est coupée. */
    val spoken: SharedFlow<String> = _spoken.asSharedFlow()

    /** Tout ce qui ne vaut que pour un trajet. */
    private class Drive(val route: GuideRoute, val simulated: Boolean, startM: Double) {
        val follower = Follower(route, startM)
        val herald = Herald(route)
        val book = LimitBook(route)
        var progress: Progress? = null
        var trouble: Trouble? = null
        /** Un autre trajet, demandé. */
        var asking: Job? = null
        var limits: Job? = null
        var limitsFromMs = 0L
        var limitsWaitMs = LIMITS_WAIT_MS

        fun drop() {
            asking?.cancel()
            limits?.cancel()
        }
    }

    /**
     * Quand redemander un trajet : tout de suite si l'on roulait sur le dernier, de plus en plus tard sinon — refusé, sans
     * réseau, ou rendu mais jamais rejoint (une route que la carte ne connaît pas). Il passe d'un trajet au suivant.
     */
    private class Pace {
        var fromMs = 0L
            private set
        /** Pourquoi l'on attend. */
        var why = Trouble.NO_ROUTE
            private set
        private var waitMs = ASK_WAIT_MS

        fun later(now: Long, why: Trouble) {
            this.why = why
            // une panne passe d'un coup : on ne s'endort pas dessus
            val most = if (why == Trouble.NO_ROUTE) ASK_WAIT_MAX_MS else ASK_PASSING_MAX_MS
            fromMs = now + waitMs.coerceAtMost(most)
            waitMs = (waitMs * 2).coerceAtMost(most)
        }

        fun now() {
            fromMs = 0
            waitMs = ASK_WAIT_MS
        }
    }

    private class Broken(val route: GuideRoute, val alongM: Double, val muted: Boolean, val atMs: Long)

    private var drive: Drive? = null
    private var feed: Job? = null
    private var last: DriveFix? = null
    private var muted = false
    private var broken: Broken? = null
    private val pace = Pace()

    init {
        scope.launch { online.collect { if (pace.why == Trouble.NO_NETWORK) pace.now() } }
    }

    /** Guider sur ce trajet. [simulated] : le jouer sans rouler (ce qu'Android Auto demande pour essayer un GPS). */
    fun start(route: GuideRoute, simulated: Boolean = false) = act {
        if (drive?.simulated == false) sharing?.finish(null)
        broken = null
        muted = false
        last = null
        pace.now()
        begin(route, simulated)
        say(checkNotNull(drive).herald.opening())
    }

    fun stop() = act {
        broken = null
        end(GuideState.Idle)
    }

    /** L'arrivée a été vue : plus rien à montrer. */
    fun dismiss() = act { if (_state.value is GuideState.Arrived) _state.value = GuideState.Idle }

    fun mute(on: Boolean) = act {
        muted = on
        publish()
    }

    /** La voiture s'est débranchée : on se tait, et l'on retient où l'on en était ([resume]). */
    fun interrupt() = act {
        val d = drive
        if (d != null && !d.simulated) broken = Broken(d.route, d.progress?.alongM ?: 0.0, muted, elapsedMs())
        end(GuideState.Idle)
    }

    /** La voiture est de retour : si c'était il y a peu (un câble qui bouge, un plein), le guidage reprend. */
    fun resume() = act {
        val was = broken ?: return@act
        broken = null
        if (drive != null || elapsedMs() - was.atMs > RESUME_MS) return@act
        muted = was.muted
        last = null
        begin(was.route, simulated = false, startM = was.alongM)
    }

    /**
     * Passer d'abord par [stop], à [alongM] mètres du départ du trajet [seen] : un nouveau trajet part d'où l'on est.
     * Pendant qu'il se calcule, l'ancien guide encore ; s'il est refusé, il reste, et le refus est rendu en mots.
     */
    suspend fun addStop(stop: GuideStop, alongM: Double?, seen: GuideRoute? = null): String? = withContext(scope.coroutineContext.minusJob()) {
        val d = drive ?: return@withContext null
        val from = last?.at ?: d.route.track.pointAt(0.0)
        val leg = d.progress?.leg ?: 0
        val stops = d.route.stops.drop(leg).toMutableList()
        // le trajet a changé depuis que [seen] s'est lu : cette distance ne veut plus rien dire, l'étape passe d'abord
        val there = alongM?.takeIf { seen == null || seen === d.route } ?: 0.0
        stops.add((d.route.legAt(there) - leg).coerceIn(0, stops.lastIndex), stop)
        val ask = RouteAsk(listOf(from) + stops.map { it.at }, d.route.ask.avoid, headingNow())
        when (val got = source.route(ask)) {
            is MoiApi.Result.Failed -> got.error.message
            is MoiApi.Result.Ok -> {
                val route = GuideRoute.of(got.value, stops, ask)
                when {
                    drive == null -> null // arrêté entre-temps
                    drive !== d -> either("Le trajet vient de changer : ajoute l'étape de nouveau.", "The route just changed: add the stop again.")
                    route == null -> either("Pas de trajet par là : l'étape n'est pas ajoutée.", "No route that way: the stop wasn't added.")
                    else -> {
                        begin(route, d.simulated)
                        null
                    }
                }
            }
        }
    }

    // ── Sur le fil du guidage ───────────────────────────────────────────

    private fun act(block: () -> Unit) {
        scope.launch { block() }
    }

    private fun begin(route: GuideRoute, simulated: Boolean, startM: Double = 0.0) {
        val switchSource = drive?.simulated != simulated
        drive?.drop()
        val d = Drive(route, simulated, startM)
        drive = d
        if (switchSource || simulated || feed?.isActive != true) {
            feed?.cancel()
            feed = scope.launch { (if (simulated) Simulation.along(route) else fixes()).collect { onFix(it) } }
        }
        // un trajet recalculé en roulant : où l'on en est se sait déjà
        val p = last?.takeIf { !simulated }?.let(d.follower::advance)
        d.progress = p?.takeIf { !it.off }
        publish()
        p?.reached?.let { reached(d, it, p) } // garé le temps qu'il se calcule : on y est
    }

    private fun end(next: GuideState) {
        if (drive?.simulated == false) sharing?.finish(last.takeIf { next is GuideState.Arrived })
        drive?.drop()
        drive = null
        feed?.cancel()
        feed = null
        last = null
        _state.value = next
    }

    private fun onFix(fix: DriveFix) {
        val d = drive ?: return
        last = fix
        val now = elapsedMs()
        val p = d.follower.advance(fix)
        if (!d.simulated && p.reached != d.route.stops.lastIndex) sharing?.progress(fix)
        d.progress = p
        if (p.on) pace.now()
        if (p.off) {
            reroute(d, fix, p, now)
        } else if (d.trouble != null && p.on) {
            // revenu de lui-même sur le trajet : l'autre n'a plus d'objet
            d.asking?.cancel()
            d.asking = null
            d.trouble = null
        }
        if (d.trouble == null) {
            d.herald.next(p, fix.speedMps ?: 0.0)?.let(::say)
            if (d.book.wants(p.alongM)) askLimits(d, now)
        }
        publish()
        p.reached?.let { reached(d, it, p) }
    }

    private fun reached(d: Drive, leg: Int, p: Progress) {
        val stop = d.route.stops[leg]
        d.herald.arrived(leg)?.let(::say)
        if (leg == d.route.stops.lastIndex) {
            end(GuideState.Arrived(stop, Side.of(d.route.maneuvers.lastOrNull { it.arrives }?.kind), p.at))
        }
        scope.launch { onReached(stop) } // à part : à l'arrivée, la tâche qui suit la voiture vient de s'arrêter
    }

    /** On a quitté le trajet : un autre, d'où l'on est et dans le sens où l'on roule, par les arrêts qui restent. */
    private fun reroute(d: Drive, fix: DriveFix, p: Progress, now: Long) {
        if (d.asking?.isActive == true) return
        if (now < pace.fromMs) {
            if (d.trouble == null) d.trouble = pace.why
            return
        }
        val stops = d.route.stops.drop(p.leg)
        val ask = RouteAsk(listOf(fix.at) + stops.map { it.at }, d.route.ask.avoid, headingNow())
        if (d.trouble == null) d.trouble = Trouble.RECALCULATING
        d.asking = scope.launch {
            val got = source.route(ask)
            if (drive !== d) return@launch
            val route = (got as? MoiApi.Result.Ok)?.let { GuideRoute.of(it.value, stops, ask) }
            if (route != null) {
                d.asking = null // c'est cette tâche-ci : la laisser finir
                pace.later(elapsedMs(), Trouble.NO_ROUTE) // rejoint, il remettra l'attente à zéro
                begin(route, d.simulated)
                return@launch
            }
            // refusé ou sans réseau : l'ancien trajet reste à l'écran, et l'on redemande plus tard, en roulant
            val error = (got as? MoiApi.Result.Failed)?.error
            val why = if (error?.network == true) Trouble.NO_NETWORK else if (error?.passing == true) Trouble.BUSY else Trouble.NO_ROUTE
            d.trouble = why
            pace.later(elapsedMs(), why)
            publish()
        }
    }

    private fun askLimits(d: Drive, now: Long) {
        if (d.limits?.isActive == true || now < d.limitsFromMs) return
        val (leg, at) = d.book.next ?: return
        d.limits = scope.launch {
            when (val got = source.limits(d.route.ask, leg, at)) {
                is MoiApi.Result.Ok -> {
                    d.book.add(got.value)
                    d.limitsWaitMs = LIMITS_WAIT_MS
                }
                // sans elles on guide quand même : on n'insiste pas
                is MoiApi.Result.Failed -> {
                    d.limitsFromMs = elapsedMs() + if (got.error.passing) d.limitsWaitMs else LIMITS_WAIT_MAX_MS
                    d.limitsWaitMs = (d.limitsWaitMs * 2).coerceAtMost(LIMITS_WAIT_MAX_MS)
                }
            }
            if (drive === d) publish()
        }
    }

    private fun headingNow(): Int? =
        last?.takeIf { (it.speedMps ?: 0.0) > HEADING_FROM_MPS }?.bearing?.let { Math.floorMod(it.roundToInt(), 360) }

    private fun publish() {
        val d = drive ?: return
        _state.value = GuideState.Guiding(
            route = d.route,
            progress = d.progress,
            speedMps = last?.speedMps,
            limitKmh = d.progress?.takeIf { d.trouble == null }?.let { d.book.at(it.alongM) },
            trouble = d.trouble,
            muted = muted,
            simulated = d.simulated,
        )
    }

    private fun say(text: String) {
        if (!muted && text.isNotBlank()) _spoken.tryEmit(text)
    }

    /** Une panne qui passe (pas de réseau, un serveur occupé ou muet), pas un refus. */
    private val MoiError.passing: Boolean get() = network || code == TOO_MANY || code >= SERVER_DOWN

    private companion object {
        /** Sans réponse, un trajet se redemande dix secondes plus tard, puis de moins en moins souvent. */
        const val ASK_WAIT_MS = 10_000L
        const val ASK_WAIT_MAX_MS = 60_000L
        const val ASK_PASSING_MAX_MS = 15_000L
        const val LIMITS_WAIT_MS = 30_000L
        const val LIMITS_WAIT_MAX_MS = 5 * 60_000L
        const val TOO_MANY = 429
        const val SERVER_DOWN = 500
        const val RESUME_MS = 10 * 60_000L
        const val HEADING_FROM_MPS = 2.0
    }
}

/** Le contexte d'un `scope`, sans sa tâche : ce qui y travaille reste annulé par qui l'a demandé. */
private fun kotlin.coroutines.CoroutineContext.minusJob() = minusKey(Job)

/**
 * Ce que la voiture montre d'une manœuvre : où elle mène, en deux lignes courtes (« Sortie 13 · A 41 », « Annecy,
 * Lausanne »). À un rond-point, la sortie d'abord : « 3e sortie », « Albertville » ; à l'arrivée, l'arrêt et son côté.
 */
fun Step.signs(): Pair<String, String> {
    val road = roads.firstOrNull().orEmpty()
    val main = branch.ifBlank { road }
    val direction = toward.take(2).joinToString(", ")
    if (kind == "roundabout") {
        val exit = if (roundaboutExit > 0) either("${roundaboutExit}${if (roundaboutExit == 1) "re" else "e"} sortie", "Exit $roundaboutExit") else either("Rond-point", "Roundabout")
        return exit to direction.ifBlank { main }
    }
    if (kind.startsWith("arrive")) return branch to Side.of(kind).text
    if (kind.startsWith("exit")) {
        val named = listOf(exitNumber, branch).filter { it.isNotBlank() }.joinToString(" · ")
        if (named.isNotEmpty()) return either("Sortie $named", "Exit $named") to direction.ifBlank { road.takeIf { it != branch }.orEmpty() }
    }
    return if (main.isBlank()) direction to "" else main to direction.ifBlank { if (branch.isBlank()) roads.getOrNull(1).orEmpty() else road }
}
