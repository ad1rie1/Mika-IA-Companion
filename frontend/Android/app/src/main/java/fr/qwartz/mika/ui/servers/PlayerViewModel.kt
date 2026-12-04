package fr.qwartz.mika.ui.servers

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.servers.CastEvent
import fr.qwartz.mika.data.moi.servers.CastPlay
import fr.qwartz.mika.data.moi.servers.Keep
import fr.qwartz.mika.data.moi.servers.ScreenHeader
import fr.qwartz.mika.data.moi.servers.ServersApi
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.SessionSheet
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/** L'écran enregistré d'une session, lu page par page : son en-tête, ses événements, sa durée. */
data class Recording(
    val header: ScreenHeader = ScreenHeader(),
    val events: List<CastEvent> = emptyList(),
    val duration: Double = 0.0,
    /** Toutes ses pages ont été lues (au-delà de [CastPlay.MAX_PAGES], la fin n'est pas rejouée). */
    val complete: Boolean = true,
    /** Encore ouverte : on la relit jusqu'à sa dernière minute enregistrée. */
    val open: Boolean = false,
    /** Plus d'écran gardé (ou jamais eu) : ses commandes seulement. */
    val none: Boolean = false,
) {
    val marks: List<ServersWords.Mark> by lazy { ServersWords.marksOf(events) }
}

/**
 * Le lecteur d'une session (`Route.ServerSession`, ADR 0334) : sa fiche, son écran enregistré (asciicast) lu en entier
 * avant de jouer, et la lecture — le temps, la vitesse, sauter les silences. Une session encore ouverte se relit jusqu'à
 * sa dernière minute enregistrée, même celle d'une autre personne sur ta machine ; « Actualiser » lit la suite. Le temps
 * avance ici, en mémoire ([CastPlay.TICK_MS]) : rien n'est relu du serveur pendant la lecture.
 */
class PlayerViewModel(val deps: ServersDeps, val id: Int) : ViewModel() {
    private val api: ServersApi = deps.api
    private val notices = Channel<ServersSaid>(Channel.BUFFERED)
    val said: Flow<ServersSaid> = notices.receiveAsFlow()

    var sheet by mutableStateOf<Load<SessionSheet>>(Load.Loading)
        private set
    var rec by mutableStateOf<Recording?>(null)
        private set
    var loadingMore by mutableStateOf(false)
        private set
    var t by mutableDoubleStateOf(0.0)
        private set
    var playing by mutableStateOf(false)
        private set
    var speed by mutableDoubleStateOf(1.0)
        private set
    var skip by mutableStateOf(true)
        private set
    /** Combien de temps le serveur garde les écrans et les commandes (« Gardé ») ; `null` : pas lu. */
    var keep by mutableStateOf<Keep?>(null)
        private set
    var busy by mutableStateOf(false)
        private set

    private var started = false
    private var wantedAt: Double? = null
    private var wantedAtMs: Long? = null
    private var placed = false
    private var job: Job? = null
    private var play: Job? = null

    /** La première fois : le moment voulu (la seconde de la route, l'instant d'une commande trouvée), puis la lecture. */
    fun start(at: Double?, atMs: Long?) {
        if (started) return
        started = true
        wantedAt = at
        wantedAtMs = atMs
        load(more = false)
        viewModelScope.launch { (api.settings() as? MoiApi.Result.Ok)?.let { keep = it.value.keep } }
    }

    fun retry() {
        load(more = false)
    }

    /** « Actualiser » : la suite de ce qu'une session ouverte a enregistré depuis. */
    fun more() {
        if (loadingMore) return
        load(more = true)
    }

    /** Le direct : la session a pu se fermer (sa machine est nommée) ; sa fiche se relit, l'écran reste. */
    suspend fun onLive(signal: LiveSignal) {
        val s = sheet.valueOrNull ?: return
        if (!s.open || !signal.names(Topics.SERVERS, s.machine.id.toString())) return
        (api.session(id) as? MoiApi.Result.Ok)?.let { sheet = Load.Ready(it.value) }
    }

    private fun load(more: Boolean) {
        job?.cancel()
        if (more) loadingMore = true else if (sheet !is Load.Ready) sheet = Load.Loading
        job = viewModelScope.launch {
            val s = when (val got = api.session(id)) {
                is MoiApi.Result.Ok -> got.value
                is MoiApi.Result.Failed -> {
                    loadingMore = false
                    if (sheet is Load.Ready) notices.trySend(ServersSaid.of(got.error)) else sheet = Load.Failed(got.error)
                    return@launch
                }
            }
            val before = rec?.takeIf { more }
            val next = if (s.screen) readScreen(before) else Recording(none = true)
            sheet = Load.Ready(s)
            if (next != null) rec = next
            loadingMore = false
            val now = rec
            when {
                !placed -> {
                    placed = true
                    t = CastPlay.place(wantedAt?.takeIf { it >= 0 }, wantedAtMs, s.started, now?.duration ?: 0.0)
                }
                more && before != null && now != null && now.duration > before.duration -> notices.trySend(ServersSaid.Res(R.string.sv_player_more_read))
                more -> notices.trySend(ServersSaid.Res(R.string.sv_player_nothing_new))
            }
        }
    }

    /** L'écran, page après page (à partir de la fin de [before], s'il est donné) ; `null` : la lecture a échoué (dit). */
    private suspend fun readScreen(before: Recording?): Recording? {
        val events = ArrayList(before?.events.orEmpty())
        var offset = before?.events?.size ?: 0
        var header = before?.header ?: ScreenHeader()
        var duration = before?.duration ?: 0.0
        var complete = true
        var open = false
        for (page in 0 until CastPlay.MAX_PAGES) {
            when (val got = api.screen(id, offset)) {
                is MoiApi.Result.Ok -> {
                    val p = got.value
                    header = p.header
                    val read = p.castEvents()
                    events += read
                    duration = p.duration
                    complete = p.complete
                    open = p.open
                    val n = p.next
                    if (n == null || p.events.isEmpty()) return Recording(header, events, duration, complete, open)
                    offset = n
                }
                is MoiApi.Result.Failed -> {
                    if (got.error.code == 404 && before == null) return Recording(none = true)
                    notices.trySend(ServersSaid.of(got.error))
                    return if (events.isEmpty()) null else Recording(header, events, duration, false, open)
                }
            }
        }
        return Recording(header, events, duration, false, open)
    }

    // ── La lecture ──

    fun toggle() {
        val r = rec ?: return
        if (playing) {
            pause()
            return
        }
        if (r.duration <= 0) return
        if (t >= r.duration - 0.01) t = 0.0
        playing = true
        play?.cancel()
        play = viewModelScope.launch {
            while (playing) {
                delay(CastPlay.TICK_MS)
                val cur = rec ?: break
                val (n, end) = CastPlay.next(t, speed, skip, cur.events, cur.duration)
                t = n
                if (end) playing = false
            }
        }
    }

    fun pause() {
        playing = false
        play?.cancel()
    }

    fun seek(to: Double) {
        val d = rec?.duration ?: return
        t = to.coerceIn(0.0, d)
    }

    fun toStart() {
        seek(0.0)
    }

    fun pickSpeed(v: Double) {
        if (v in CastPlay.SPEEDS) speed = v
    }

    fun pickSkip(on: Boolean) {
        skip = on
    }

    /** Fermer la session d'une autre personne (au propriétaire de la machine) : elle le verra. */
    fun closeOther(reason: String) {
        val s = sheet.valueOrNull ?: return
        if (!s.canClose || busy) return
        busy = true
        viewModelScope.launch {
            val got = api.closeSession(id, reason)
            busy = false
            when (got) {
                is MoiApi.Result.Ok -> {
                    notices.trySend(ServersSaid.Res(R.string.sv_said_session_closed))
                    load(more = true)
                }
                is MoiApi.Result.Failed -> notices.trySend(ServersSaid.of(got.error))
            }
        }
    }

    override fun onCleared() {
        playing = false
        super.onCleared()
    }
}
