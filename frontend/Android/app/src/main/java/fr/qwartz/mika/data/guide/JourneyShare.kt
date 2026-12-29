package fr.qwartz.mika.data.guide

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Un accord en mémoire pour un seul guidage réel. Tous les changements se font sur le fil du guidage.
 * La seule donnée envoyée est un état, jamais la mesure, la vitesse, le trajet ou sa destination. */
class JourneyShare(
    private val scope: CoroutineScope,
    private val elapsedMs: () -> Long,
    private val bind: () -> Sender?,
) {
    fun interface Sender {
        suspend fun send(status: String): Boolean
    }

    enum class State { OFF, ENABLED, ARRIVED }

    private val _state = MutableStateFlow(State.OFF)
    val state = _state.asStateFlow()
    private var sender: Sender? = null
    private var lastSent: Long? = null
    private var forget: Job? = null
    private val sending = Mutex()

    fun set(enabled: Boolean) {
        scope.launch {
            if (!enabled) {
                withdraw()
            } else if (_state.value != State.ENABLED) {
                stopSharing()
                sender = bind() ?: return@launch
                _state.value = State.ENABLED
            }
        }
    }

    /** Un appel lent ne retarde ni une consigne ni l'arrivée. L'arrêt attend le dernier envoi déjà parti. */
    private fun report(status: String) {
        val bound = sender ?: return
        val now = elapsedMs()
        lastSent = now
        scope.launch {
            suspend fun sendIfCurrent(): Boolean = sending.withLock {
                if (sender !== bound || elapsedMs() - now !in 0..MAX_AGE_MS) return@withLock false
                if (status == "guiding" && _state.value != State.ENABLED) return@withLock false
                bound.send(status)
            }
            if (!sendIfCurrent() && status == "arrived" && sender === bound) {
                // Un seul nouvel essai. Pendant ce délai, un retrait peut partir et annule l'essai.
                delay(3_000)
                sendIfCurrent()
            }
        }
    }

    /** Seulement quand le téléphone reçoit effectivement des mesures récentes. */
    internal fun progress(fix: DriveFix) {
        if (_state.value != State.ENABLED || !recent(fix)) return
        if (lastSent?.let { elapsedMs() - it < 60_000L } != true) report("guiding")
    }

    internal fun finish(arrival: DriveFix?) {
        if (_state.value != State.ENABLED) return
        if (arrival == null || !recent(arrival)) {
            stopSharing()
            return
        }
        _state.value = State.ARRIVED
        report("arrived")
        // On peut encore retirer l'arrivée, mais ce consentement ne couvre jamais un autre trajet.
        forget = scope.launch {
            delay(3 * 60 * 60_000L)
            clear()
        }
    }

    private fun recent(fix: DriveFix) =
        elapsedMs() - fix.elapsedMs in 0..MAX_AGE_MS && fix.accuracyM in 0.1..75.0

    /** Couper l'accord immédiatement, même si le réseau tarde. L'ancien envoi ne peut pas suivre le retrait. */
    private fun stopSharing(): Job? {
        val bound = sender.takeIf { lastSent != null }
        clear()
        return bound?.let { scope.launch { sending.withLock { it.send("off") } } }
    }

    suspend fun withdraw() {
        stopSharing()?.join()
    }

    private fun clear() {
        forget?.cancel()
        forget = null
        sender = null
        lastSent = null
        _state.value = State.OFF
    }

    private companion object {
        const val MAX_AGE_MS = 30_000L
    }
}
