package fr.qwartz.mika.service

import fr.qwartz.mika.core.Clock
import fr.qwartz.mika.core.Logger
import fr.qwartz.mika.core.NetworkStatus
import fr.qwartz.mika.data.approvals.ApprovalsRepository
import fr.qwartz.mika.data.auth.AuthRepository
import fr.qwartz.mika.data.auth.Session
import fr.qwartz.mika.data.chat.ChatEngine
import fr.qwartz.mika.data.location.WhereShare
import fr.qwartz.mika.data.mind.MindStateRepository
import fr.qwartz.mika.data.moi.Live
import fr.qwartz.mika.data.net.ApprovalDecision
import fr.qwartz.mika.data.net.LinkState
import fr.qwartz.mika.data.net.MikaProtocol
import fr.qwartz.mika.data.net.MikaSocket
import fr.qwartz.mika.data.net.ServerFrame
import fr.qwartz.mika.data.net.WsTransport
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/**
 * Qui veut la connexion, et ce qu'elle porte. La socket est voulue quand une session existe et qu'un
 * détenteur la demande : l'écran ([Holder.UI], gardé 30 s après le départ au second plan) ou une réponse
 * partie d'une notification ([Holder.REPLY]). App fermée, rien n'est ouvert : ses messages arrivent par
 * Firebase (ADR 0077) — une socket gardée en arrière-plan vidait la batterie (un battement toutes les 20 s,
 * et sans fin des essais vers un serveur de la maison injoignable en 4G).
 *
 * La présence suit le premier plan : en-tête à la connexion, puis trame `presence` à chaque passage —
 * une app quittée depuis peu ne fait pas croire à Mika qu'on est devant l'écran. Ce qui
 * a été lu suit [reads] (trame `read`), seulement si la personne le permet ; où elle est suit [wheres] (trame
 * `where`, ADR 0119), seulement app au premier plan.
 *
 * Les trames reçues sont traitées une à une, jusqu'au bout (base écrite), dans le contexte sérialisé.
 * L'ouverture d'une socket passe par la même file : ce qui dépend de la socket (les cartes d'accord, le direct)
 * repart de zéro après les trames de la précédente, avant celles de la nouvelle. Les trames `changed` vont au direct
 * ([Live], ADR 0308), qui réveille les écrans abonnés.
 */
class ConnectionManager(
    private val scope: CoroutineScope,
    private val engineContext: CoroutineDispatcher,
    private val auth: AuthRepository,
    private val chat: ChatEngine,
    private val mind: MindStateRepository,
    private val approvals: ApprovalsRepository,
    private val foreground: StateFlow<Boolean>,
    private val network: StateFlow<NetworkStatus>,
    clock: Clock,
    transport: WsTransport,
    private val userAgent: String,
    private val logger: Logger = Logger.NONE,
    /** Jusqu'où la personne a lu, si elle permet de le dire (« Lui dire quand j'ai lu ») ; `null` : rien ne part. */
    private val reads: Flow<Long?> = emptyFlow(),
    /**
     * Où est la personne (« Lui dire où je suis », ADR 0119) : sa position, `Off` pour l'effacer, `null` hors du
     * premier plan (rien ne part, même la socket ouverte).
     */
    private val wheres: Flow<WhereShare?> = emptyFlow(),
    /**
     * Le direct (ADR 0308) : chaque trame `changed`, et chaque ouverture de socket, la première comprise — les écrans
     * relisent ce qu'ils montrent (rien de ce qui a changé avant qu'elle écoute, ni pendant une coupure, n'est rattrapé).
     */
    private val live: Live = Live(),
) : MikaSocket.Listener {

    enum class Holder { UI, REPLY }

    val socket = MikaSocket(transport, scope, clock, this, cursor = { chat.cursor }, logger = logger)

    /** L'état du lien, pour la ligne d'état, le bandeau et la notification du service. */
    val link: StateFlow<LinkState> = socket.state

    private val holders = mutableSetOf<Holder>()
    private var uiRelease: Job? = null
    private var lastNetworkId: Long? = null
    private var networkSeen = false

    /** Une trame, ou `null` : une socket vient de s'ouvrir. */
    private class Tagged(val epoch: Int, val frame: ServerFrame?)

    private val frames = Channel<Tagged>(Channel.UNLIMITED)
    private val frameLock = Mutex()
    /** Change à chaque fin de session : une trame d'avant n'écrit plus rien après l'effacement. */
    @Volatile private var epoch = 0
    /** La dernière valeur de [wheres] : redonnée à la socket repartie de zéro (« Effacer les messages »). */
    private var latestWhere: WhereShare? = null

    /** À appeler une fois, après la restauration de la session. */
    fun start() {
        scope.launch {
            for (t in frames) {
                frameLock.withLock {
                    if (t.epoch == epoch) {
                        val frame = t.frame
                        if (frame == null) {
                            approvals.onOpened()
                            live.onOpened()
                        } else {
                            route(frame)
                        }
                    }
                }
            }
        }
        scope.launch { foreground.collect { onForeground(it) } }
        scope.launch { network.collect { onNetwork(it) } }
        scope.launch { reads.collect { socket.setReadUpTo(it) } }
        scope.launch {
            wheres.collect {
                latestWhere = it
                socket.setWhere(it)
            }
        }
        scope.launch { auth.session.collect { reconcile() } }
    }

    fun acquire(holder: Holder) {
        scope.launch {
            if (holder == Holder.UI) {
                uiRelease?.cancel()
                uiRelease = null
            }
            holders += holder
            reconcile()
        }
    }

    fun release(holder: Holder) {
        scope.launch {
            holders -= holder
            reconcile()
        }
    }

    /** « Réessayer » du bandeau de connexion refusée. */
    fun retry() {
        scope.launch { socket.retry() }
    }

    /**
     * La personne écrit un message, ou plus (trame `composing`) : tant qu'elle écrit, la réponse à son message
     * d'avant attend la suite. La socket ne le dit que sur une transition, et jamais en file.
     */
    fun composing(on: Boolean) {
        scope.launch { socket.setComposing(on) }
    }

    /**
     * Une caresse sur sa tête vient de finir, qui a duré [seconds] (trame `gesture`, ADR 0369) : le serveur la lui fait
     * savoir, et elle peut y répondre. Partie seulement si la socket est ouverte, jamais en file.
     */
    fun petted(seconds: Float) {
        scope.launch { socket.sendGesture(MikaProtocol.GESTURE_PET, seconds) }
    }

    /**
     * Décider d'une carte d'accord, maintenant ou pas du tout : `false` si la socket n'est pas ouverte
     * (rien ne part, rien n'est mis en file). Partie, la décision attend sa réponse (`approval_result`).
     */
    suspend fun decide(id: Long, decision: ApprovalDecision, digest: String): Boolean = withContext(engineContext) {
        val sent = socket.sendApproval(id, decision, digest)
        if (sent) approvals.onSent(id, decision)
        sent
    }

    /**
     * Juger une de ses réponses (ADR 0113), maintenant ou pas du tout : `false` si la socket n'est pas
     * ouverte. Parti, l'avis s'affiche et attend sa réponse (`verdict_result`).
     */
    suspend fun judge(messageId: Long, verdict: String, comment: String): Boolean = withContext(engineContext) {
        val sent = socket.sendVerdict(messageId, verdict, comment)
        if (sent) chat.onVerdictSent(messageId, verdict, comment) else chat.onVerdictNotSent(messageId)
        sent
    }

    /**
     * Régler un fil de travail (ADR 0164) : le réglage entier, maintenant ou pas du tout. `false` : rien n'est parti
     * (l'écran le dit).
     */
    suspend fun setStrand(id: String, title: String, description: String, archived: Boolean): Boolean =
        withContext(engineContext) {
            val sent = socket.sendStrand(id, title, description, archived)
            if (!sent) chat.onStrandNotSent()
            sent
        }

    /** Demander les messages d'un fil de travail qu'on n'a pas ici (ADR 0164) ; hors ligne, rien. */
    suspend fun requestStrandHistory(id: String): Boolean =
        withContext(engineContext) { socket.requestStrandHistory(id) }

    /** Fin de session : plus rien ne part ni n'arrive, et une trame en cours de traitement finit d'abord. */
    suspend fun shutdown() = withContext(engineContext) {
        epoch++
        // Sa position ne survit pas à la session (ADR 0119) : effacée chez Mika si la socket l'entend encore.
        socket.withdrawWhere()
        socket.reset()
        frameLock.withLock { }
        chat.reset()
        mind.reset()
        approvals.reset()
    }

    /**
     * « Effacer les messages de ce téléphone » sans fermer la session : la socket repart de zéro
     * (sa file d'envoi oubliée avec les bulles), [wipe] efface, puis on se reconnecte — le serveur
     * renvoie le fil récent, que rien ici ne notifiera (curseur à zéro).
     */
    suspend fun clearThread(wipe: suspend () -> Unit) = withContext(engineContext) {
        epoch++
        socket.reset()
        // La session continue : où elle est, si elle le dit, repart avec la prochaine socket.
        socket.setWhere(latestWhere)
        frameLock.withLock { }
        wipe()
        chat.reset()
        reconcile()
    }

    private fun reconcile() {
        val creds = auth.credentials()
        if (creds != null && auth.session.value is Session.LoggedIn && holders.isNotEmpty()) {
            socket.start(MikaSocket.Endpoint(creds.base.ws(), creds.token, userAgent))
        } else {
            socket.stop()
        }
    }

    private fun onForeground(visible: Boolean) {
        chat.foreground = visible
        socket.setPresence(visible)
        if (visible) {
            uiRelease?.cancel()
            uiRelease = null
            holders += Holder.UI
            reconcile()
            // Revenue au premier plan : une socket qui dort ouverte est peut-être un cadavre.
            socket.ensureAlive()
        } else {
            // Les pensées à voix haute ne survivent pas au départ de l'écran.
            chat.clearEphemeral()
            if (Holder.UI in holders && uiRelease == null) {
                uiRelease = scope.launch {
                    delay(UI_GRACE_MS)
                    uiRelease = null
                    holders -= Holder.UI
                    reconcile()
                }
            }
        }
    }

    private fun onNetwork(status: NetworkStatus) {
        val first = !networkSeen
        val previous = lastNetworkId
        networkSeen = true
        lastNetworkId = status.networkId
        if (first) {
            // Le réseau connu au démarrage n'est pas un changement.
            socket.setNetworkAvailable(status.available)
            return
        }
        if (!status.available) {
            socket.onNetworkChanged(false)
            return
        }
        // Un autre réseau (Wi-Fi → données), ou son retour : la socket d'avant est à abandonner.
        if (previous != status.networkId) socket.onNetworkChanged(true)
    }

    override fun onFrame(frame: ServerFrame) {
        frames.trySend(Tagged(epoch, frame))
    }

    override fun onStatus(status: MikaSocket.ConnectionStatus) {
        // Le serveur n'envoie les cartes d'accord à l'ouverture que s'il y en a : la nouvelle socket
        // part d'une liste vide, dans l'ordre des trames.
        if (status is MikaSocket.ConnectionStatus.Connected) frames.trySend(Tagged(epoch, null))
        if (status is MikaSocket.ConnectionStatus.Unauthorized) scope.launch { verifySession() }
    }

    /** Un 4401 : `whoami` tranche — session finie (écran de connexion) ou autre chose (on reprend). */
    private suspend fun verifySession() {
        when (auth.checkAfterUnauthorized()) {
            AuthRepository.Check.VALID -> socket.retry()
            AuthRepository.Check.EXPIRED -> Unit // la session est fermée, `reconcile` arrête tout
            AuthRepository.Check.UNKNOWN -> {
                delay(VERIFY_RETRY_MS)
                if (socket.isTerminal && auth.session.value is Session.LoggedIn) socket.retry()
            }
        }
    }

    private suspend fun route(frame: ServerFrame) {
        try {
            when (frame) {
                is ServerFrame.Speech -> {
                    chat.onSpeech(frame)
                    mind.onSpeech(frame)
                }
                is ServerFrame.History -> chat.onHistory(frame)
                is ServerFrame.Ack -> chat.onAck(frame)
                is ServerFrame.EmotionUpdate -> mind.onEmotion(frame)
                is ServerFrame.InnerStateUpdate -> mind.onInnerState(frame.state)
                is ServerFrame.Approvals -> approvals.onApprovals(frame)
                is ServerFrame.ApprovalResult -> approvals.onResult(frame)
                is ServerFrame.VerdictResult -> chat.onVerdictResult(frame)
                is ServerFrame.Tool -> chat.onTool(frame)
                is ServerFrame.Strands -> chat.onStrands(frame)
                is ServerFrame.StrandResult -> chat.onStrandResult(frame)
                is ServerFrame.Changed -> live.onChanged(frame.changes)
                is ServerFrame.Pong, is ServerFrame.Unknown -> Unit
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // Un gestionnaire qui lève n'arrête rien : la trame suivante passera.
            logger.e(TAG, "trame ${frame.javaClass.simpleName} non appliquée", e)
        }
    }

    private companion object {
        const val TAG = "Connection"
        const val UI_GRACE_MS = 30_000L
        const val VERIFY_RETRY_MS = 30_000L
    }
}
