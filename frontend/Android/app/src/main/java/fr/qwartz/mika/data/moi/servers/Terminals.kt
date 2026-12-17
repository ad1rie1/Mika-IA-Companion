package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.auth.Credentials
import fr.qwartz.mika.data.moi.MoiError
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener

/*
 * Les terminaux du téléphone (`backend/docs/protocole-moi/serveurs/terminal.md` ; ADR 0331, 0333, 0334) : un WebSocket
 * par terminal, sous le jeton du téléphone (`Authorization: Bearer`, sans `Origin`). Ils vivent ici, au niveau de
 * l'app, et pas dans un écran : tourner le téléphone, passer à la fiche puis revenir, ou ouvrir un deuxième terminal
 * ne ferme pas une session. L'écran les retrouve et rejoue ce qu'ils ont affiché ([TerminalLog]).
 *
 * L'app ne garde rien d'ouvert en arrière-plan (ADR 0077) : partie plus de [Terminals.BACKGROUND_GRACE_MS], ses
 * terminaux se ferment ; la déconnexion les ferme tous. Les frappes ne sont jamais gardées ; la valeur d'une injection
 * ne passe jamais par le téléphone.
 */

/** La socket d'un terminal : OkHttp en vrai, une fausse dans un test. */
interface TermSocket {
    fun send(text: String): Boolean
    fun close(code: Int, reason: String)
}

/** Ce que la socket dit, depuis son fil : la session le reprend dans le sien. */
interface TermSocketListener {
    fun onOpen()
    fun onText(text: String)
    fun onClosed(code: Int)
    /** Fermée sans fermeture propre : [status] la réponse HTTP (403 avant d'accepter), 0 sans réponse ; [reason] le `code`
     *  de son JSON (`insecure_transport`). */
    fun onFailure(status: Int, reason: String)
}

/** Ouvrir une socket de terminal ; `null` : aucune session ouverte sur le téléphone. */
fun interface TermConnector {
    fun connect(listener: TermSocketListener): TermSocket?
}

/** Le WebSocket du terminal par OkHttp, sous le jeton de la session, vers son seul serveur. */
class OkHttpTermConnector(
    private val client: OkHttpClient,
    private val credentials: () -> Credentials?,
    private val userAgent: String,
) : TermConnector {
    override fun connect(listener: TermSocketListener): TermSocket? {
        val c = credentials() ?: return null
        val request = Request.Builder()
            .url(wsUrl(c))
            .header("Authorization", "Bearer ${c.token}")
            .header("User-Agent", userAgent)
            .build()
        val ws = client.newWebSocket(
            request,
            object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) = listener.onOpen()
                override fun onMessage(webSocket: WebSocket, text: String) = listener.onText(text)
                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                    webSocket.close(1000, null)
                }
                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = listener.onClosed(code)
                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    val status = response?.code ?: 0
                    val reason = response?.let { refusalCode(it) }.orEmpty()
                    listener.onFailure(status, reason)
                }
            },
        )
        return object : TermSocket {
            override fun send(text: String): Boolean = ws.send(text)
            override fun close(code: Int, reason: String) {
                if (!ws.close(code, reason.ifBlank { null })) ws.cancel()
            }
        }
    }

    companion object {
        /** `ws://…/api/moi/serveurs/terminal`, ou `wss://` en https. */
        fun wsUrl(c: Credentials): String {
            val http = c.base.http(ServersApi.TERMINAL_PATH).toString()
            return if (c.base.isHttps) "wss" + http.removePrefix("https") else "ws" + http.removePrefix("http")
        }

        /** Le mot du refus (`{"error", "code"}`) d'une réponse qui n'a pas ouvert la socket. */
        private fun refusalCode(response: Response): String = try {
            val text = response.body.string()
            val o = MikaJson.parseToJsonElement(text) as? JsonObject
            (o?.get("code") as? JsonPrimitive)?.contentOrNull.orEmpty()
        } catch (_: java.io.IOException) {
            ""
        } catch (_: SerializationException) {
            ""
        } catch (_: IllegalArgumentException) {
            ""
        } catch (_: IllegalStateException) {
            ""
        }
    }
}

/** Où en est un terminal. */
enum class TerminalPhase { CONNECTING, HOST_KEY, READY, CLOSED, FAILED }

/** Ce qu'un terminal montre, hors de son écran : sa phase, sa clé d'hôte à confirmer, sa session, le panneau de Mika. */
data class TerminalState(
    val phase: TerminalPhase = TerminalPhase.CONNECTING,
    val hostKey: TerminalIn.HostKeyAsk? = null,
    val ready: TerminalIn.Ready? = null,
    val readyAt: Long = 0,
    val mika: MikaOnSession = MikaOnSession(),
    /** Ce que Mika fait sur cette session, commande par commande (dans l'ordre où elles sont arrivées). */
    val panel: List<PanelLine> = emptyList(),
    /** Ses demandes d'accord qui passent par cette session. */
    val accords: List<Accord> = emptyList(),
    /** Les entrées qu'on peut injecter ; `null` : pas encore demandées. */
    val entries: List<InjectEntry>? = null,
    val closed: TerminalIn.Closed? = null,
    /** Avant `ready` : pourquoi rien ne s'est ouvert, et le code du serveur (`cle_inconnue`…). */
    val failure: String = "",
    val failureCode: String = "",
) {
    val alive: Boolean get() = phase == TerminalPhase.CONNECTING || phase == TerminalPhase.HOST_KEY || phase == TerminalPhase.READY
}

/** Ce qu'un terminal dit une fois (en toast, par l'écran). */
sealed interface TerminalNotice {
    data class Injected(val name: String) : TerminalNotice
    data class Error(val message: String) : TerminalNotice
    data object HostKeyConfirmed : TerminalNotice
}

/**
 * Ce qu'un terminal a affiché, gardé pour le rejouer à un écran qui le retrouve (une rotation, un retour), borné : au-delà
 * de [max] caractères, le plus ancien part. [version] avance à chaque ajout ; [since] rend ce qui est venu depuis une
 * position. Écrit depuis le fil du terminal, lu depuis l'écran.
 */
class TerminalLog(private val max: Int = 256 * 1024) {
    private val lock = Any()
    private val parts = ArrayDeque<String>()
    private var first = 0L
    private var size = 0
    private val _version = MutableStateFlow(0L)
    val version: StateFlow<Long> = _version.asStateFlow()

    fun add(s: String) {
        if (s.isEmpty()) return
        synchronized(lock) {
            parts.addLast(s)
            size += s.length
            while (size > max && parts.size > 1) {
                size -= parts.removeFirst().length
                first++
            }
            _version.value = first + parts.size
        }
    }

    /** Ce qui est venu depuis [from] (une position rendue avant ; 0 au début) : la nouvelle position, le texte, et
     *  [Slice.reset] si une partie s'est perdue entre-temps (l'écran repart de zéro avec tout ce qui reste). */
    fun since(from: Long): Slice = synchronized(lock) {
        val end = first + parts.size
        if (from >= end) return Slice(end, "", false)
        val reset = from in 1 until first
        val start = maxOf(from, first)
        val text = StringBuilder()
        var i = 0L
        for (p in parts) {
            if (first + i >= start) text.append(p)
            i++
        }
        Slice(end, text.toString(), reset)
    }

    data class Slice(val end: Long, val text: String, val reset: Boolean)
}

/**
 * Un terminal : sa socket, ce qu'il affiche ([log]), son état ([state]). Tout ce qui le change passe par [scope], un
 * fil à la fois (celui du moteur de l'app) : les rappels de la socket n'y font que poster.
 */
class TerminalSession internal constructor(
    val id: Long,
    val machine: Int,
    val account: Int,
    val route: String,
    machineName: String,
    machineKey: String,
    private val connector: TermConnector,
    private val scope: CoroutineScope,
    private val clock: () -> Long,
) {
    /** Son nom et sa clé, sans caractère de contrôle (ils viennent d'autres personnes). */
    val name: String = ServersWords.clean(machineName)
    val key: String = ServersWords.clean(machineKey)

    val log = TerminalLog()
    private val _state = MutableStateFlow(TerminalState())
    val state: StateFlow<TerminalState> = _state.asStateFlow()
    private val _notices = MutableSharedFlow<TerminalNotice>(extraBufferCapacity = 8, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    val notices: SharedFlow<TerminalNotice> = _notices.asSharedFlow()

    private var socket: TermSocket? = null
    private var cols = 80
    private var rows = 24
    private var ending = false

    internal fun start(cols: Int, rows: Int) {
        log.add(ServersWords.sysLine(either("Connexion à ${name.ifBlank { key }}…", "Connecting to ${name.ifBlank { key }}…")))
        scope.launch {
            val (c, r) = ServersWords.boundedSize(cols, rows)
            this@TerminalSession.cols = c
            this@TerminalSession.rows = r
            val s = connector.connect(Listener())
            if (s == null) fail(MoiError.SIGNED_OUT, "") else socket = s
        }
    }

    private inner class Listener : TermSocketListener {
        override fun onOpen() {
            scope.launch { socket?.send(TerminalOut.open(machine, account, route, cols, rows)) }
        }

        override fun onText(text: String) {
            scope.launch { TerminalIn.parse(text)?.let(::frame) }
        }

        override fun onClosed(code: Int) {
            scope.launch { gone(code, 0, "") }
        }

        override fun onFailure(status: Int, reason: String) {
            scope.launch { gone(if (status == 403 && reason == INSECURE) 4403 else 0, status, reason) }
        }
    }

    /** Une trame du serveur. */
    internal fun frame(f: TerminalIn) {
        when (f) {
            is TerminalIn.Output -> log.add(f.data)
            is TerminalIn.HostKeyAsk -> {
                val changed = f.state == HostKeyStates.CHANGED
                log.add(
                    ServersWords.sysLine(
                        if (changed) either("La clé d'hôte de cette machine a changé depuis celle que tu avais confirmée.", "This machine's host key has changed since the one you confirmed.")
                        else either("La clé d'hôte de cette machine est inconnue du serveur : c'est la première connexion.", "This machine's host key is unknown to the server: this is the first connection."),
                        if (changed) ServersWords.SysTone.BAD else ServersWords.SysTone.SYS,
                    ),
                )
                log.add("${ServersWords.clean(f.algorithm)} key fingerprint is \u001b[33m${ServersWords.clean(f.fingerprint)}\u001b[0m.\r\n")
                val owner = ServersWords.clean(f.owner.name).ifBlank { either("son propriétaire", "its owner") }
                log.add(ServersWords.sysLine(if (f.canConfirm) either("En attente de ta confirmation…", "Waiting for your confirmation…") else either("Seul·e $owner, son propriétaire, peut la confirmer.", "Only $owner, its owner, can confirm it.")))
                _state.update { it.copy(phase = TerminalPhase.HOST_KEY, hostKey = f) }
            }
            is TerminalIn.Ready -> {
                val via = f.via?.let { either("par rebond via ${ServersWords.clean(it.name)}", "via ${ServersWords.clean(it.name)} as jump host") } ?: either("par le serveur", "through the server")
                log.add(ServersWords.sysLine(either("Connecté $via · clé d'hôte vérifiée · compte ${ServersWords.clean(f.account.user)}", "Connected $via · host key verified · account ${ServersWords.clean(f.account.user)}")))
                _state.update { it.copy(phase = TerminalPhase.READY, ready = f, readyAt = clock(), mika = f.mika, hostKey = null) }
                socket?.send(TerminalOut.entries())
                socket?.send(TerminalOut.resize(cols, rows))
            }
            is TerminalIn.Entries -> _state.update { it.copy(entries = f.items) }
            is TerminalIn.Injected -> _notices.tryEmit(TerminalNotice.Injected(ServersWords.clean(f.name)))
            is TerminalIn.Panel -> _state.update { s ->
                val i = s.panel.indexOfFirst { it.command == f.line.command }
                s.copy(panel = if (i < 0) s.panel + f.line else s.panel.toMutableList().also { it[i] = f.line })
            }
            is TerminalIn.Accords -> _state.update { it.copy(accords = f.items) }
            is TerminalIn.Mika -> _state.update { it.copy(mika = MikaOnSession(f.level, f.levelLabel, f.cut)) }
            is TerminalIn.Error -> {
                if (_state.value.phase == TerminalPhase.READY) _notices.tryEmit(TerminalNotice.Error(ServersWords.clean(f.message)))
                else fail(ServersWords.clean(f.message).ifBlank { either("Le serveur n'a pas ouvert le terminal.", "The server didn't open the terminal.") }, f.code)
            }
            is TerminalIn.Closed -> {
                val by = f.by?.let { either(" (par ${ServersWords.clean(it.name)})", " (by ${ServersWords.clean(it.name)})") }.orEmpty()
                val exit = f.exitStatus?.let { " · code $it" }.orEmpty()
                log.add("\r\n" + ServersWords.sysLine(either("Session fermée : ${ServersWords.clean(f.reason)}$by$exit", "Session closed: ${ServersWords.clean(f.reason)}$by$exit")))
                _state.update { it.copy(phase = TerminalPhase.CLOSED, closed = f) }
            }
        }
    }

    private fun fail(message: String, code: String) {
        log.add(ServersWords.sysLine(message, ServersWords.SysTone.BAD))
        _state.update { it.copy(phase = TerminalPhase.FAILED, failure = message, failureCode = code, hostKey = null) }
    }

    /** La socket est tombée : avant `ready`, dire pourquoi ; après, que la session s'est fermée. */
    private fun gone(code: Int, status: Int, reason: String) {
        socket = null
        val s = _state.value
        when {
            !s.alive -> return
            // fermé d'ici (« Annuler » devant la clé d'hôte, « Fermer la session ») : rien à expliquer
            ending -> _state.update { it.copy(phase = TerminalPhase.CLOSED, closed = it.closed ?: TerminalIn.Closed(reason = CLOSED_HERE), hostKey = null) }
            s.phase == TerminalPhase.READY -> {
                log.add("\r\n" + ServersWords.sysLine(either("La connexion au serveur est tombée : la session s'est fermée.", "The connection to the server dropped: the session closed."), ServersWords.SysTone.WARN))
                _state.update { it.copy(phase = TerminalPhase.CLOSED, closed = it.closed ?: TerminalIn.Closed(reason = DROPPED)) }
            }
            else -> fail(ServersWords.goneWords(code, status == 403 && reason == INSECURE), reason)
        }
    }

    // ── Les gestes ──

    /** Ce qu'on tape, tel quel (jamais gardé ici). */
    fun input(data: String) {
        if (data.isEmpty()) return
        scope.launch { if (_state.value.phase == TerminalPhase.READY) socket?.send(TerminalOut.input(data)) }
    }

    /** La taille de l'écran (en colonnes et en lignes), dite au shell si elle change. */
    fun resize(cols: Int, rows: Int) {
        val (c, r) = ServersWords.boundedSize(cols, rows)
        scope.launch {
            if (c == this@TerminalSession.cols && r == this@TerminalSession.rows) return@launch
            this@TerminalSession.cols = c
            this@TerminalSession.rows = r
            if (_state.value.phase == TerminalPhase.READY) socket?.send(TerminalOut.resize(c, r))
        }
    }

    /** Confirmer la clé d'hôte montrée, telle quelle : au propriétaire seul ([TerminalIn.HostKeyAsk.canConfirm]). */
    fun confirmHostKey() {
        scope.launch {
            val hk = _state.value.hostKey ?: return@launch
            if (!hk.canConfirm) return@launch
            socket?.send(TerminalOut.hostKey(machine, hk.fingerprint)) ?: return@launch
            log.add(ServersWords.sysLine(either("Clé d'hôte confirmée par toi : gardée pour les prochaines connexions.", "Host key confirmed by you: kept for future connections.")))
            _state.update { it.copy(phase = TerminalPhase.CONNECTING, hostKey = null) }
            _notices.tryEmit(TerminalNotice.HostKeyConfirmed)
        }
    }

    /** Les entrées qu'on peut injecter (relues à chaque ouverture de la feuille). */
    fun askEntries() {
        scope.launch { if (_state.value.phase == TerminalPhase.READY) socket?.send(TerminalOut.entries()) }
    }

    /** Le serveur tape la valeur de [entry] dans la session : elle ne passe jamais par le téléphone. */
    fun inject(entry: Int) {
        scope.launch { if (_state.value.phase == TerminalPhase.READY) socket?.send(TerminalOut.inject(entry)) }
    }

    /** « Couper Mika » ([cut]), ou la lui rendre. */
    fun cutMika(cut: Boolean) {
        scope.launch { if (_state.value.phase == TerminalPhase.READY) socket?.send(TerminalOut.mika(cut)) }
    }

    /** Fermer la session : le serveur la ferme et le dit (`closed`), puis la socket se ferme. */
    fun close() {
        scope.launch {
            val s = socket ?: return@launch
            ending = true
            if (_state.value.phase == TerminalPhase.READY || _state.value.phase == TerminalPhase.HOST_KEY) s.send(TerminalOut.close())
            else s.close(1000, "")
            delay(CLOSE_GRACE_MS)
            socket?.close(1000, "")
        }
    }

    /** Fermer d'ici, sans attendre le serveur (l'app en arrière-plan, la déconnexion) : [reason] le dit à l'écran. */
    internal fun drop(reason: String) {
        scope.launch {
            val s = socket
            socket = null
            if (!_state.value.alive) return@launch
            ending = true
            s?.send(TerminalOut.close())
            s?.close(1000, "")
            log.add("\r\n" + ServersWords.sysLine(either("Session fermée : $reason", "Session closed: $reason"), ServersWords.SysTone.WARN))
            _state.update { it.copy(phase = TerminalPhase.CLOSED, closed = TerminalIn.Closed(reason = reason), hostKey = null) }
        }
    }

    companion object {
        const val INSECURE = "insecure_transport"
        /** Après `close`, le temps laissé au serveur pour le dire avant de fermer la socket. */
        const val CLOSE_GRACE_MS = 1_500L
        val CLOSED_HERE = either("terminal fermé", "terminal closed")
        val DROPPED = either("la connexion au serveur est tombée", "the connection to the server was lost")
    }
}

/**
 * Les terminaux ouverts sur ce téléphone, au niveau de l'app. Au plus [MAX] (le serveur en permet huit par personne,
 * le web compris) ; un terminal fermé reste dans la liste, son écran lisible, jusqu'à ce qu'on l'oublie.
 */
class Terminals(
    private val connector: TermConnector,
    private val scope: CoroutineScope,
    private val clock: () -> Long,
) {
    private val _list = MutableStateFlow<List<TerminalSession>>(emptyList())
    val list: StateFlow<List<TerminalSession>> = _list.asStateFlow()
    private var next = 0L

    /**
     * L'état de chaque terminal de la liste, par son numéro, tenu à jour : ce qu'un écran suit pour savoir lesquels
     * vivent encore (il ne lit pas l'état de chaque session pendant qu'il se dessine). Un terminal tout juste ouvert peut
     * y manquer un instant.
     */
    @OptIn(ExperimentalCoroutinesApi::class)
    val states: StateFlow<Map<Long, TerminalState>> = _list
        .flatMapLatest { l ->
            if (l.isEmpty()) flowOf(emptyMap()) else combine(l.map { t -> t.state.map { t.id to it } }) { it.toMap() }
        }
        .stateIn(scope, SharingStarted.Eagerly, emptyMap())

    fun find(id: Long): TerminalSession? = _list.value.firstOrNull { it.id == id }

    /** Un terminal encore vivant sur [machine] (et sur [account], s'il est dit). */
    fun alive(machine: Int, account: Int = 0): TerminalSession? =
        _list.value.lastOrNull { it.machine == machine && it.state.value.alive && (account == 0 || it.account == account || it.state.value.ready?.account?.id == account) }

    /** Ouvrir un terminal neuf ; `null` : trop de terminaux déjà ouverts ici. */
    fun open(machine: Int, account: Int, route: String, name: String, key: String, cols: Int, rows: Int): TerminalSession? {
        if (_list.value.count { it.state.value.alive } >= MAX) return null
        val t = TerminalSession(++next, machine, account, route, name, key, connector, scope, clock)
        _list.update { it + t }
        t.start(cols, rows)
        return t
    }

    /** Ne plus le montrer (il est fermé, ou on le ferme). */
    fun forget(id: Long) {
        val t = find(id) ?: return
        if (t.state.value.alive) t.close()
        _list.update { l -> l.filterNot { it.id == id } }
    }

    /** Tout fermer d'ici : la déconnexion, l'app partie en arrière-plan. */
    fun closeAll(reason: String) {
        for (t in _list.value) t.drop(reason)
    }

    /** La déconnexion : tout part, l'écran de chacun compris. */
    fun wipe() {
        closeAll(SIGNED_OUT)
        _list.value = emptyList()
    }

    /** Partie en arrière-plan plus de [BACKGROUND_GRACE_MS], l'app ferme ses terminaux (ADR 0077). */
    fun follow(visible: Flow<Boolean>) {
        scope.launch {
            visible.collectLatest { shown ->
                if (shown || _list.value.none { it.state.value.alive }) return@collectLatest
                delay(BACKGROUND_GRACE_MS)
                closeAll(BACKGROUND)
            }
        }
    }

    companion object {
        const val MAX = 8
        /** Un passage par une autre app (copier une commande, un code) ne coupe rien ; au-delà, tout se ferme. */
        const val BACKGROUND_GRACE_MS = 120_000L
        val BACKGROUND = either("l'app est restée en arrière-plan", "the app stayed in the background")
        val SIGNED_OUT = either("compte déconnecté", "account signed out")
    }
}
