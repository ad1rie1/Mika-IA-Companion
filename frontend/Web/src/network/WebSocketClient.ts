import type {
  ApprovalFrame,
  ChatFrame,
  ChatMode,
  VerdictFrame,
  StrandFrame,
  StrandHistoryFrame,
  ComposingFrame,
  GestureFrame,
  PresenceFrame,
  ServerMessageMap,
} from "../types";

export type MessageHandler = (data: any) => void;

/**
 * Close code the server uses when it refuses an unauthenticated socket, or
 * closes one whose session was revoked (`backend/…/adapters/web/hub.py`).
 * Permanent by nature — the session has to change before a retry can differ.
 */
export const WS_CLOSE_UNAUTHORIZED = 4401;

/** How often the client proves the socket is still carrying traffic. */
const HEARTBEAT_INTERVAL_MS = 20000;

/**
 * Silence after which the socket is presumed dead. Must clear the heartbeat
 * interval by a comfortable margin — a pong is due every 20s, so 50s means
 * two consecutive misses, not one slow round-trip on a bad connection.
 */
const HEARTBEAT_TIMEOUT_MS = 50000;

/**
 * Âge au-delà duquel un ping resté sans réponse condamne le socket.
 *
 * Le chien de garde juge sur le ping, pas sur le silence. Un onglet caché
 * depuis plus de 5 min ne voit plus ses minuteries réveillées qu'une fois par
 * minute (Chrome), et un onglet que personne ne regarde ne reçoit plus rien
 * de lui-même : son seul trafic entrant est le `pong`. Mesuré depuis la
 * dernière trame, chaque tick y trouvait ~60 s de silence et coupait un
 * socket sain, toutes les 2 à 3 minutes — et chaque réouverture redevenait
 * une présence côté serveur. Au premier plan rien ne change : le premier ping
 * sans réponse part au plus un intervalle après la dernière trame, donc
 * 30 s sans pong valent les 50 s de silence ci-dessus, deux pongs manqués.
 */
const PING_TIMEOUT_MS = HEARTBEAT_TIMEOUT_MS - HEARTBEAT_INTERVAL_MS;

/**
 * Taille sérialisée maximale d'un frame sortant.
 *
 * Au-delà, c'est le *transport* qui refuse : uvicorn ferme la connexion en
 * 1009 avant que le frame n'atteigne le consumer, donc sans `ack`, sans trace
 * applicative, et la bulle reste « en attente d'envoi » pour toujours. Le
 * seuil doit donc rester sous le `ws_max_size` déclaré dans run.py, lui-même
 * aligné sur MAX_ATTACHMENTS × MAX_FILE_SIZE (5 × 5 Mo, soit ~34,95 Mio une
 * fois encodés en base64) : un envoi légitime passe, un envoi impossible est
 * refusé ici, à voix haute.
 *
 * Compté en unités UTF-16 et non en octets : le terme dominant est du base64,
 * donc de l'ASCII, et la marge laissée par le seuil couvre largement l'écart
 * sur les 2000 caractères de légende que le consumer accepte.
 */
const MAX_FRAME_CHARS = 34 * 1024 * 1024;

/**
 * Budget mémoire de la file d'attente, en unités UTF-16 sérialisées.
 *
 * MAX_OUTBOX borne le *nombre* de frames, jamais leur taille : un frame de
 * chat porte jusqu'à MAX_ATTACHMENTS × MAX_FILE_SIZE en base64 (~35 Mio, cf.
 * l'écran du chat), donc vingt frames retenus font des centaines de Mo de chaînes
 * vivantes dans l'onglet — le navigateur tue la page avant la reconnexion et
 * emporte les messages que la file existait précisément pour sauver.
 *
 * 48 Mio laisse passer un envoi lourd plus sa suite immédiate, ou des
 * centaines de messages texte : la borne en nombre reste la contraignante
 * dans une conversation normale, celle-ci ne mord que sur les pièces jointes.
 */
const MAX_OUTBOX_CHARS = 48 * 1024 * 1024;

/**
 * Au plus tant de messages partis sans accusé (`backend/docs/protocole-chat.md`
 * §3 ; `MikaProtocol.MAX_IN_FLIGHT` côté Android) : le serveur refuse en
 * `overloaded` au-delà de 8 messages en attente sur une connexion, comptés à
 * la réception (`MAX_QUEUED_CHATS`, adapters/web/chat_session.py). Une file
 * rejouée d'un bloc au retour du réseau les dépassait, et les derniers
 * revenaient refusés alors que personne ne les avait envoyés trop vite. Chaque
 * accusé fait partir le suivant.
 */
const MAX_IN_FLIGHT = 4;

/**
 * Sans frappe depuis tant, la personne n'écrit plus (trame `composing`) :
 * la réponse à son message d'avant n'attend pas une suite qui ne vient pas.
 */
const COMPOSING_IDLE_MS = 6000;

interface OutboxEntry {
  frame: object;
  attempts: number;
  /** Taille sérialisée mesurée à la mise en file, pour tenir le cumul. */
  chars: number;
}

/** The ack key a chat frame carries, when it carries one. */
function clientMsgIdOf(frame: object): string | null {
  const cid = (frame as { client_msg_id?: unknown }).client_msg_id;
  return typeof cid === "string" && cid ? cid : null;
}

export class WebSocketClient {
  private ws: WebSocket | null = null;
  private url: string;
  private handlers: Map<string, MessageHandler[]> = new Map();
  private reconnectDelay = 1000;
  private maxReconnectDelay = 30000;
  private currentDelay: number;
  private personId: string | null = null;
  private displayName: string | null = null;
  // Frames typed while the socket is down. The chat UI paints the user's
  // bubble before send() is called, so dropping them made messages look
  // delivered when they never left the browser. Bornée deux fois — en nombre
  // de frames et en octets retenus — parce qu'une borne en nombre seule laisse
  // une coupure accumuler autant de mémoire que 20 × MAX_FRAME_CHARS.
  private outbox: OutboxEntry[] = [];
  private static readonly MAX_OUTBOX = 20;
  /** Cumul de `chars` sur la file, tenu à jour à chaque entrée/sortie. */
  private outboxChars = 0;
  /**
   * Réouvertures qu'un frame en file peut traverser sans réussir à partir —
   * ou sans que son `ack` revienne avant l'abandon du socket qui le portait.
   * Au-delà il est abandonné et signalé : le remettre en file indéfiniment
   * garde une bulle « en attente d'envoi » que plus rien ne fera avancer.
   */
  private static readonly MAX_OUTBOX_ATTEMPTS = 5;
  // Frames handed to a socket that said OPEN, and which the server has not
  // acknowledged yet. `readyState === OPEN` is not proof of delivery — the
  // keepalive block below exists precisely because a dead socket keeps
  // reading OPEN and swallows everything written to it. The `ack` is the
  // only real receipt, so a chat frame waits here until it arrives (whatever
  // its status) and is put back in the outbox when the socket is abandoned.
  // Entries carry the same `chars` as in the outbox: they are the *same*
  // frames, and they go back there — so they answer to the same two bounds.
  private unacked: Map<string, OutboxEntry> = new Map();
  /** Cumul de `chars` sur les frames en vol, tenu comme `outboxChars`. */
  private unackedChars = 0;

  // Keepalive state.
  private heartbeatTimer: number | null = null;
  private lastFrameAt = 0;
  /**
   * Dernier `bufferedAmount` relevé, et l'instant où on l'a vu baisser.
   * Un envoi lourd occupe le tampon pendant des dizaines de secondes, et les
   * `ping` attendent derrière lui : le serveur ne peut pas répondre avant de
   * l'avoir reçu en entier. Des octets qui sortent prouvent que le socket vit
   * aussi bien qu'une trame reçue (cf. `lastDrain`).
   */
  private lastBuffered = 0;
  private lastDrainAt = 0;
  /**
   * Départ du plus ancien ping qu'aucune trame n'a suivi, `null` sinon. Le
   * plus ancien et non le dernier : chaque tick repingue, et un horodatage
   * réécrit à chaque ping n'aurait jamais plus d'un intervalle d'âge.
   */
  private pingSentAt: number | null = null;
  private reconnectTimer: number | null = null;
  /** Terminal refusal (4401) — retrying cannot change the answer. */
  private stopped = false;
  /**
   * Highest server `Message.pk` the application has taken delivery of.
   * Supplied by the owner (the chat screen) because *it* knows what was
   * actually rendered; the transport must not guess, or a frame dropped by
   * a throwing handler would still advance the cursor and be lost forever.
   */
  private cursorProvider: (() => number) | null = null;
  /**
   * La saisie dite au socket ouvert (`composing`), et le délai qui la clôt
   * faute de frappe. Un socket neuf ne sait rien : la prochaine frappe la
   * redit.
   */
  private composing = false;
  private composingIdle: number | null = null;

  constructor(url: string = "ws://localhost:8001/ws") {
    this.url = url;
    this.currentDelay = this.reconnectDelay;
    this.installWakeListeners();
  }

  /**
   * Register the source of truth for "what have I already got?".
   * Called on every open, so a reconnect asks for exactly the gap.
   */
  setCursorProvider(fn: () => number) {
    this.cursorProvider = fn;
  }

  /** Ask the server for everything after the cursor, now. */
  requestSync() {
    const after = this.cursorProvider ? this.cursorProvider() : 0;
    this.sendNow({ type: "sync", after_id: after });
  }

  /**
   * Reconnect on the events that mean "the socket you think you have is
   * probably a corpse": the tab coming back to the foreground (background
   * timers are throttled to the point where the heartbeat stops firing) and
   * the network coming back. Both are cases where `readyState` still reads
   * OPEN and every send vanishes.
   */
  private installWakeListeners() {
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", () => {
        // D'abord dire si l'on regarde : un retour qui trouve le socket mort
        // le redira à l'ouverture du suivant.
        this.sendPresence();
        if (!document.hidden) this.ensureAlive();
      });
    }
    if (typeof window !== "undefined") {
      window.addEventListener("online", () => this.ensureAlive());
      window.addEventListener("focus", () => this.ensureAlive());
    }
  }

  /**
   * Dire au serveur si quelqu'un regarde cet écran (ADR 0062 §3) : l'onglet
   * visible ou non, rien d'autre — ni clavier ni souris, comme sur Android.
   * Un onglet en arrière-plan reste connecté et reçoit ce qui lui est
   * adressé, mais ne compte plus comme une présence : la voix, les pensées à
   * voix haute, le visage et le panneau vont aux écrans regardés, et un
   * retour se remarque. Le serveur ne tient un départ pour acquis qu'après
   * sa grâce (20 s) : un aller-retour vers un autre onglet n'écrit rien.
   *
   * Jamais mise en file : elle ne vaut que pour l'instant où elle part, et
   * chaque ouverture redit une absence (la présence est le défaut du serveur).
   */
  private sendPresence() {
    if (typeof document === "undefined") return;
    const frame: PresenceFrame = { type: "presence", here: !document.hidden };
    this.sendNow(frame);
  }

  /**
   * La personne écrit dans le champ du chat (`text` : ce qu'il contient). Le
   * serveur n'apprend que le début et la fin d'une saisie, jamais une frappe :
   * un champ non vide l'ouvre (une fois) et relance son délai ; vidé, ou
   * sans frappe depuis COMPOSING_IDLE_MS, elle se clôt. L'envoi d'un message
   * la clôt de lui-même (`sendChat`). Tant qu'elle écrit, la réponse à son
   * message d'avant attend la suite — une seule réponse au tour entier.
   *
   * Jamais mise en file : une saisie ne vaut que pour l'instant où elle part.
   */
  noteComposing(text: string) {
    if (!text.trim()) {
      this.stopComposing(true);
      return;
    }
    if (this.composingIdle !== null) window.clearTimeout(this.composingIdle);
    this.composingIdle = window.setTimeout(() => this.stopComposing(true), COMPOSING_IDLE_MS);
    if (this.composing) return;
    const frame: ComposingFrame = { type: "composing", on: true };
    this.composing = this.sendNow(frame);
  }

  /** La saisie se clôt ; `tell` : le dire au serveur (un envoi la clôt de lui-même). */
  private stopComposing(tell: boolean) {
    if (this.composingIdle !== null) {
      window.clearTimeout(this.composingIdle);
      this.composingIdle = null;
    }
    if (!this.composing) return;
    this.composing = false;
    if (tell) {
      const frame: ComposingFrame = { type: "composing", on: false };
      this.sendNow(frame);
    }
  }

  /** Reconnect immediately if the socket isn't demonstrably usable. */
  private ensureAlive() {
    if (this.stopped) return;
    if (this.ws?.readyState === WebSocket.OPEN) {
      // Silent past the timeout *and* something we handed it was never
      // acknowledged: that is a corpse, not a quiet connection. Don't wait
      // for the watchdog's next tick — in a throttled tab that tick is
      // exactly what stopped firing, and a message is sitting in it.
      // Without an outstanding frame the same silence proves nothing (a
      // healthy idle socket receives nothing between two pings), so we poke
      // it and let the watchdog judge, as before.
      if (this.unacked.size && this.silentPastTimeout(this.ws)) {
        console.warn("WebSocket silent with a message in flight — reconnecting");
        this.reconnectNow();
        return;
      }
      this.ping();
      return;
    }
    if (this.ws?.readyState === WebSocket.CONNECTING) return;
    this.reconnectNow();
  }

  /**
   * Set the persistent identity used by all outgoing chat messages.
   * Must be called before `connect()` so the opening handshake carries it.
   */
  setIdentity(personId: string, displayName: string | null = null) {
    this.personId = personId;
    this.displayName = displayName;
  }

  connect() {
    if (this.stopped) return;
    try {
      this.ws = new WebSocket(this.url);

      this.ws.onopen = () => {
        console.log("WebSocket connected");
        this.currentDelay = this.reconnectDelay;
        this.lastFrameAt = Date.now();
        // Le tampon relevé appartenait à l'ancien socket : celui-ci part vide.
        this.lastBuffered = 0;
        this.lastDrainAt = 0;
        // Un ping laissé sur le socket précédent ne dit rien de celui-ci.
        this.pingSentAt = null;
        // Ni une saisie dite à l'ancien : sa fermeture l'a close côté serveur.
        this.composing = false;

        // Handshake: tell the backend who we are so the greeting and every
        // subsequent turn can be attached to a stable person_id.
        if (this.personId) {
          this.sendNow({
            type: "identify",
            person_id: this.personId,
            display_name: this.displayName,
          });
        }

        // Un onglet ouvert — ou restauré — en arrière-plan : une connexion à
        // cookie compte comme regardée tant qu'on ne dit pas le contraire, et
        // redire « là » à un serveur qui le tient déjà ne changerait rien.
        if (typeof document !== "undefined" && document.hidden) {
          this.sendPresence();
        }

        // Ask for the gap BEFORE replaying the outbox. The server answers a
        // sync with what it already holds; a queued message flushed first
        // would be persisted, come back in the same catch-up, and have to be
        // de-duplicated against a bubble the user is already looking at.
        this.requestSync();

        // After identify, so queued chat frames carry the bound identity.
        this.flushOutbox();

        this.startHeartbeat();
        this.emit("connection", { status: "connected" });
      };

      this.ws.onmessage = (event) => {
        // Any frame is proof of life, including one we fail to parse.
        this.lastFrameAt = Date.now();
        this.pingSentAt = null;
        // Le `try` ne couvre que le décodage : une exception applicative n'a
        // rien d'un défaut de transport, et la journaliser comme tel désigne
        // le mauvais coupable. La diffusion, elle, ne lève pas (cf. `emit`).
        let data: any;
        try {
          data = JSON.parse(event.data);
        } catch (e) {
          console.error("Failed to parse WebSocket message:", e);
          return;
        }
        if (!data || typeof data.type !== "string") return;
        // The receipt: the server has this message, whatever it decided to
        // do with it. Purged before the handlers run, so a throwing handler
        // can never make us re-send something already delivered.
        if (data.type === "ack" && typeof data.client_msg_id === "string") {
          this.forgetUnacked(data.client_msg_id);
          // Une place s'est libérée parmi les envois en vol : la file reprend.
          this.flushOutbox();
        }
        this.emit(data.type, data);
      };

      this.ws.onclose = (event) => {
        this.stopHeartbeat();
        // A closure the server will make again on every attempt is not a
        // network blip: retrying just produces a silent loop where the user
        // watches "reconnecting…" forever without being told the one thing
        // they could act on — that they need to sign in.
        if (event.code === WS_CLOSE_UNAUTHORIZED) {
          console.warn("WebSocket refused: authentication required");
          this.stopped = true;
          // Nothing will ever flush these — there is no next open. Held
          // frames would otherwise keep their bubbles looking queued, and
          // silently ride a *future* session if the page ever reconnects.
          this.outbox = [];
          this.outboxChars = 0;
          this.unacked.clear();
          this.unackedChars = 0;
          this.emit("connection", { status: "unauthorized" });
          return;
        }
        console.log("WebSocket disconnected, reconnecting...");
        // Armer le timer AVANT de prévenir : la relance ne doit dépendre
        // d'aucun abonné. `scheduleReconnect` ne touche pas à `currentDelay`
        // (l'incrément se fait dans son callback), donc le délai annoncé
        // reste bien celui du timer qui vient d'être armé.
        this.scheduleReconnect();
        // Whatever this socket swallowed is only recoverable on the next one.
        this.requeueUnacked();
        this.emit("connection", {
          status: "disconnected",
          retryInMs: this.currentDelay,
        });
      };

      this.ws.onerror = (error) => {
        console.error("WebSocket error:", error);
      };
    } catch (e) {
      console.error("Failed to connect:", e);
      this.scheduleReconnect();
    }
  }

  private scheduleReconnect() {
    if (this.stopped || this.reconnectTimer !== null) return;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.currentDelay = Math.min(
        this.currentDelay * 1.5,
        this.maxReconnectDelay
      );
      // Rouvrir d'abord, annoncer ensuite : même règle qu'à la fermeture.
      this.connect();
      this.emit("connection", { status: "reconnecting" });
    }, this.currentDelay);
  }

  /** Tear the socket down and reconnect without waiting out the backoff. */
  private reconnectNow() {
    if (this.stopped) return;
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.stopHeartbeat();
    // Same reason as in `onclose`: this socket may have accepted frames it
    // never carried anywhere. Idempotent, so both paths can call it.
    this.requeueUnacked();
    const dying = this.ws;
    this.ws = null;
    if (dying) {
      // Detach before closing: otherwise our own close() fires onclose,
      // which schedules a reconnect, and we connect twice — two sockets for
      // one client, two greetings, two of every frame.
      dying.onopen = null;
      dying.onmessage = null;
      dying.onclose = null;
      dying.onerror = null;
      try {
        dying.close();
      } catch {
        // Already closed / never opened — nothing to salvage.
      }
    }
    this.currentDelay = this.reconnectDelay;
    // Idem : l'ouverture du nouveau socket passe avant la notification. Elle
    // reste synchrone vis-à-vis de l'annonce, `onopen` ne pouvant se déclencher
    // que sur un tour de boucle ultérieur — « connected » suit donc toujours.
    this.connect();
    this.emit("connection", { status: "reconnecting" });
  }

  // ── Keepalive ─────────────────────────────────────────────────────
  //
  // A browser cannot send protocol-level ping frames, nor observe the ones
  // the server sends, so the only way to tell a live socket from a dead one
  // is to exchange application frames. This matters more than it sounds: a
  // socket killed by a sleeping laptop or a proxy reaping an idle connection
  // often never fires `onclose`. It sits at readyState OPEN and swallows
  // everything written to it — the client believes it is connected, the
  // server has long forgotten it, and every reply goes to a group with no
  // member. That is silent, and it lasts until the page is reloaded.

  private startHeartbeat() {
    this.stopHeartbeat();
    this.heartbeatTimer = window.setInterval(() => {
      if (this.ws?.readyState !== WebSocket.OPEN) return;
      if (this.pingUnansweredPastTimeout(this.ws)) {
        console.warn("WebSocket ping unanswered past timeout — forcing reconnect");
        this.reconnectNow();
        return;
      }
      this.ping();
    }, HEARTBEAT_INTERVAL_MS);
  }

  /**
   * Relève le tampon et rend l'instant de la dernière preuve de vie qu'il a
   * donnée.
   *
   * Les messages d'un WebSocket partent dans l'ordre : derrière une photo de
   * plusieurs Mo sur une liaison montante lente, les `ping` attendent leur
   * tour et aucun `pong` ne peut revenir avant que tout soit passé. Jugé sans
   * le tampon, ce silence-là coupait l'envoi en plein vol au bout d'une
   * minute, puis le renvoyait depuis zéro sur le socket suivant, qui mourait
   * de la même façon.
   *
   * Un tampon qui baisse depuis le relevé précédent prouve que des octets
   * sortent, donc que le socket vit. Le relevé où il atteint zéro compte
   * aussi : c'est là que le `ping` resté derrière est enfin parti, et le
   * délai de son `pong` se mesure à partir de là. Un socket mort, lui, ne
   * vide plus rien : son tampon stagne ou grossit des `ping` qu'on y ajoute,
   * et le délai reprend son cours depuis la dernière preuve de vie.
   */
  private lastDrain(ws: WebSocket): number {
    const buffered = ws.bufferedAmount;
    if (buffered < this.lastBuffered) this.lastDrainAt = Date.now();
    this.lastBuffered = buffered;
    return this.lastDrainAt;
  }

  /**
   * Le plus ancien ping sans réponse a-t-il dépassé son délai ?
   *
   * Le délai se compte depuis son départ, ou depuis le dernier relevé où le
   * tampon s'est vidé s'il est plus récent : un ping coincé derrière un envoi
   * lourd n'est vraiment parti qu'à ce moment-là (cf. `lastDrain`). Le tampon
   * se relève à chaque tick, ping en attente ou non, pour que ce relevé reste
   * à jour.
   */
  private pingUnansweredPastTimeout(ws: WebSocket): boolean {
    const drainedAt = this.lastDrain(ws);
    if (this.pingSentAt === null) return false;
    return Date.now() - Math.max(this.pingSentAt, drainedAt) > PING_TIMEOUT_MS;
  }

  /**
   * Le socket s'est-il tu au-delà du délai, depuis la dernière trame reçue ou
   * le dernier tampon vidé ? Sert au réveil (`ensureAlive`), qui juge sur le
   * silence quand un message attend son `ack`.
   */
  private silentPastTimeout(ws: WebSocket): boolean {
    const drainedAt = this.lastDrain(ws);
    return Date.now() - Math.max(this.lastFrameAt, drainedAt) > HEARTBEAT_TIMEOUT_MS;
  }

  private stopHeartbeat() {
    if (this.heartbeatTimer !== null) {
      window.clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  private ping() {
    const now = Date.now();
    if (this.sendNow({ type: "ping", t: now }) && this.pingSentAt === null) {
      this.pingSentAt = now;
    }
  }

  /**
   * Returns false when the frame was queued instead of sent — le socket
   * fermé, ou MAX_IN_FLIGHT messages qui attendent déjà leur accusé (il part
   * alors au premier qui revient, derrière ceux qui attendaient avant lui).
   */
  send(data: object): boolean {
    const payload = JSON.stringify(data);
    // Un frame que le transport refusera n'est pas un frame à mettre en file :
    // le mettre en attente le fait rejouer à chaque réouverture, et chaque
    // rejeu referme la connexion sans que rien ne le dise.
    if (payload.length > MAX_FRAME_CHARS) {
      this.refuseFrame(data, "frame_too_large");
      return false;
    }
    // Après un 4401 il n'y aura jamais de prochaine ouverture : la mise en
    // file laissait la bulle « en attente d'envoi » pour toujours — la purge
    // du 4401 ne couvrait que ce qui attendait *déjà*, pas ce qu'on tape
    // ensuite. Même refus à voix haute que le reste, avec sa raison.
    if (this.stopped) {
      this.refuseFrame(data, "unauthorized");
      return false;
    }
    const entry: OutboxEntry = {
      frame: data,
      attempts: 0,
      chars: payload.length,
    };
    if (
      this.ws?.readyState === WebSocket.OPEN &&
      !this.outbox.length &&
      this.unacked.size < MAX_IN_FLIGHT
    ) {
      this.ws.send(payload);
      this.holdUntilAck(entry);
      return true;
    }
    this.enqueue(entry);
    return false;
  }

  /**
   * Remember a frame that left the browser but has not been acknowledged.
   * Only frames carrying a `client_msg_id` can be tracked — the ack is keyed
   * on it, so without one there is nothing that could ever clear the entry.
   *
   * Bornée comme la file d'attente, en nombre et en octets, et pour la même
   * raison : ce sont les mêmes frames, pièces jointes comprises. Une éviction
   * ici ne passe pas par `refuseFrame` — le frame est *parti*, il a pu être
   * reçu, et l'annoncer refusé mentirait sur une bulle qu'un `ack` peut
   * encore résoudre. On renonce seulement à pouvoir le rejouer.
   */
  private holdUntilAck(entry: OutboxEntry) {
    const cid = clientMsgIdOf(entry.frame);
    if (!cid) return;
    this.forgetUnacked(cid);
    while (
      this.unacked.size &&
      (this.unacked.size >= WebSocketClient.MAX_OUTBOX ||
        this.unackedChars + entry.chars > MAX_OUTBOX_CHARS)
    ) {
      const oldest = this.unacked.keys().next();
      if (oldest.done) break;
      this.forgetUnacked(oldest.value);
    }
    this.unacked.set(cid, entry);
    this.unackedChars += entry.chars;
  }

  /** Stop tracking a frame in flight, en tenant le cumul à jour. */
  private forgetUnacked(cid: string) {
    const entry = this.unacked.get(cid);
    if (!entry) return;
    this.unacked.delete(cid);
    this.unackedChars -= entry.chars;
  }

  /**
   * Put unacknowledged frames back in the outbox, ahead of anything typed
   * since — they were handed over first.
   *
   * A frame the server actually received, but whose ack died with the same
   * socket, comes back twice. That is the deliberate trade: a duplicate is
   * visible and the user can see what happened, whereas the question that
   * vanishes leaves the bubble "en attente d'envoi" forever with nothing,
   * anywhere, to replay it — `sync` only ever asks for what the server
   * already holds.
   *
   * La remise en file repasse par `enqueue`, donc par les deux bornes et par
   * l'annonce des évictions : ce qui revient est de la file d'attente comme
   * le reste, et l'ordre — en vol d'abord, tapé ensuite — décide seulement
   * de qui est évincé en premier si le budget ne suffit pas.
   *
   * Chaque socket abandonné avant l'accusé compte une tentative, comme une
   * réouverture qui n'a pas réussi à faire partir le frame : sans cela un
   * envoi qui meurt toujours en vol (un mandataire qui coupe les envois
   * longs) repartait indéfiniment depuis zéro, des dizaines de Mo à chaque
   * fois, et MAX_OUTBOX_ATTEMPTS ne bornait rien. Si le serveur l'avait reçu
   * malgré tout, le fil rattrapé à l'ouverture suivante réadopte la bulle et
   * la repasse « envoyée » : le refus annoncé ici se corrige de lui-même.
   */
  private requeueUnacked() {
    if (!this.unacked.size) return;
    const pending = [...this.unacked.values()];
    this.unacked.clear();
    this.unackedChars = 0;
    const queued = this.outbox;
    this.outbox = [];
    this.outboxChars = 0;
    const retried = pending.filter((entry) => {
      entry.attempts += 1;
      if (entry.attempts <= WebSocketClient.MAX_OUTBOX_ATTEMPTS) return true;
      this.refuseFrame(entry.frame, "send_abandoned");
      return false;
    });
    for (const entry of [...retried, ...queued]) {
      this.enqueue(entry);
    }
  }

  /**
   * Mettre un frame en file en respectant les deux bornes.
   *
   * L'éviction se fait par la tête — le plus ancien part le premier — et passe
   * par `refuseFrame` : un frame évincé ne partira jamais, et le taire laisse
   * sa bulle « en attente d'envoi » sans issue. La garde sur `length` fait le
   * reste : un frame seul tient toujours (MAX_FRAME_CHARS < MAX_OUTBOX_CHARS),
   * et vider la file ne peut pas tourner en boucle si ce n'était pas le cas.
   */
  private enqueue(entry: OutboxEntry) {
    while (
      this.outbox.length &&
      (this.outbox.length >= WebSocketClient.MAX_OUTBOX ||
        this.outboxChars + entry.chars > MAX_OUTBOX_CHARS)
    ) {
      const evicted = this.outbox.shift()!;
      this.outboxChars -= evicted.chars;
      this.refuseFrame(evicted.frame, "send_abandoned");
    }
    this.outbox.push(entry);
    this.outboxChars += entry.chars;
  }

  /**
   * Refuser un frame à voix haute plutôt que de le laisser disparaître.
   *
   * Passe par le même `ack` que le serveur : c'est déjà ce que le chat écoute
   * pour faire passer une bulle de « en attente » à « refusé », avec sa
   * raison. Un frame sans `client_msg_id` n'a rien à corréler côté UI (les
   * frames de contrôle ne passent pas par la file), donc rien à annoncer.
   */
  private refuseFrame(frame: object, status: string) {
    const cid = (frame as { client_msg_id?: string }).client_msg_id;
    if (!cid) return;
    this.emit("ack", { type: "ack", client_msg_id: cid, status });
  }

  /**
   * Send if the socket is open, drop otherwise — never queue.
   *
   * For control frames (identify, sync, ping, presence) whose value is
   * entirely in being current. Replaying a stale `sync` after a reconnect
   * would ask for a gap that the fresh `sync` has already closed, and a
   * queued `ping` would answer a liveness question about a socket that no
   * longer exists.
   */
  private sendNow(data: object): boolean {
    if (this.ws?.readyState !== WebSocket.OPEN) return false;
    try {
      this.ws.send(JSON.stringify(data));
      return true;
    } catch {
      return false;
    }
  }

  /**
   * Flush queued frames after the identify handshake, puis à chaque accusé :
   * jamais plus de MAX_IN_FLIGHT partis sans accusé, le reste attend son tour
   * dans l'ordre (cf. MAX_IN_FLIGHT).
   */
  private flushOutbox() {
    if (!this.outbox.length) return;
    const pending = this.outbox;
    this.outbox = [];
    this.outboxChars = 0;
    for (const entry of pending) {
      if (this.ws?.readyState !== WebSocket.OPEN) {
        // Socket died again mid-flush — keep what's left for the next open,
        // mais pas éternellement : un frame que MAX_OUTBOX_ATTEMPTS
        // réouvertures n'ont pas réussi à faire partir ne partira pas, et le
        // garder en file laisse sa bulle « en attente » sans issue.
        entry.attempts += 1;
        if (entry.attempts > WebSocketClient.MAX_OUTBOX_ATTEMPTS) {
          this.refuseFrame(entry.frame, "send_abandoned");
          continue;
        }
        // Remise en file directe : on ne réévince pas ce que la file portait
        // déjà, et le cumul suit l'entrée conservée.
        this.outbox.push(entry);
        this.outboxChars += entry.chars;
        continue;
      }
      if (this.unacked.size >= MAX_IN_FLIGHT) {
        // Il n'a pas tenté de partir : aucune tentative ne lui est comptée.
        this.outbox.push(entry);
        this.outboxChars += entry.chars;
        continue;
      }
      this.ws.send(JSON.stringify(entry.frame));
      this.holdUntilAck(entry);
    }
  }

  private withIdentity<T extends object>(payload: T): T & { person_id?: string } {
    return this.personId
      ? { ...payload, person_id: this.personId }
      : payload;
  }

  /**
   * La trame d'un message. Le mode pro (ADR 0116) est porté par la trame
   * elle-même, pas relu à l'envoi : un message mis en file, puis rejoué à la
   * reconnexion, garde le mode qu'il avait quand on l'a tapé — même si
   * l'interrupteur a changé depuis. Ordinaire, la clé est absente.
   */
  private chatFrame(
    message: string,
    clientMsgId: string | undefined,
    mode: ChatMode,
    attachments?: ChatFrame["attachments"],
    strand?: string,
    terminal?: number
  ): ChatFrame & { person_id?: string } {
    const frame: ChatFrame = { type: "chat", message };
    if (attachments) frame.attachments = attachments;
    frame.client_msg_id = clientMsgId;
    if (mode === "pro") {
      frame.mode = "pro";
      // son fil de travail (ADR 0164) : porté par la trame, comme le mode
      if (strand) frame.strand = strand;
      // le terminal d'où part le message (ADR 0343) : seulement avec un fil
      if (strand && terminal) frame.terminal = terminal;
    }
    return this.withIdentity(frame);
  }

  /**
   * Send a chat turn. `clientMsgId` is echoed back on the `ack` and on the
   * resulting `speech`, which is what lets the UI move a bubble from
   * "queued" to "sent" and recognise its own message when the history
   * comes back — instead of painting it a second time. `mode` : `"pro"`
   * pour une demande de travail (ADR 0116), ordinaire sinon.
   *
   * Returns false when the frame was queued because the socket is down, or
   * behind MAX_IN_FLIGHT messages still waiting for their ack. `terminal` : la
   * session du terminal d'où part un message pro (le panneau d'un terminal,
   * ADR 0343).
   */
  sendChat(message: string, clientMsgId?: string, mode: ChatMode = "", strand?: string, terminal?: number): boolean {
    this.stopComposing(false); // le message clôt la saisie de lui-même
    return this.send(this.chatFrame(message, clientMsgId, mode, undefined, strand, terminal));
  }

  /**
   * Les pièces jointes sont projetées sur les trois champs du protocole.
   *
   * L'appelant passe ses propres objets, et TypeScript ne refuse les champs
   * en trop que sur un littéral : ceux de l'écran du chat portent en plus un
   * `preview`, data-URI complet donc *seconde copie base64* de l'image.
   * Sérialisé tel quel, il doublait le poids d'un envoi d'images pour un
   * champ que le consumer ne lit jamais (`MediaAttachment.from_ws_dict` ne
   * lit que name/type/data) — assez pour franchir MAX_FRAME_CHARS, et donc
   * pour faire refuser un envoi que MAX_ATTACHMENTS × MAX_FILE_SIZE
   * autorisent pourtant, alors que ce seuil et le `ws_max_size` de run.py
   * sont dimensionnés exactement dessus.
   */
  sendChatWithAttachments(
    message: string,
    attachments: Array<{ name: string; type: string; data: string }>,
    clientMsgId?: string,
    mode: ChatMode = "",
    strand?: string
  ): boolean {
    this.stopComposing(false);
    return this.send(
      this.chatFrame(
        message,
        clientMsgId,
        mode,
        attachments.map(({ name, type, data }) => ({ name, type, data })),
        strand
      )
    );
  }

  /**
   * Une carte d'accord décidée (backend, ADR 0064) : envoyée si la
   * connexion est ouverte, **jamais mise en file**. Une décision vaut pour ce
   * que l'écran montre maintenant ; rejouée à une reconnexion, peut-être des
   * minutes plus tard, elle parlerait d'une carte que la liste neuve a pu
   * effacer — ou que la personne a eu le temps de reconsidérer.
   *
   * Returns false when nothing left the browser.
   */
  sendApproval(frame: ApprovalFrame): boolean {
    return this.sendNow(frame);
  }

  /** Une de ses réponses jugée (ADR 0113) : jamais mise en file, comme une décision. */
  sendVerdict(frame: VerdictFrame): boolean {
    return this.sendNow(frame);
  }

  /** Une caresse sur sa tête vient de finir (ADR 0369) : jamais mise en file, perdue si la connexion est tombée. */
  sendGesture(frame: GestureFrame): boolean {
    return this.sendNow(frame);
  }

  /** Un fil de travail réglé (ADR 0164) : jamais mis en file — l'écran dit s'il est parti. */
  sendStrand(frame: StrandFrame): boolean {
    return this.sendNow(frame);
  }

  /** Les messages d'un fil de travail qu'on ouvre sans les avoir (ADR 0164). */
  requestStrandHistory(frame: StrandHistoryFrame): boolean {
    return this.sendNow(frame);
  }

  on<K extends keyof ServerMessageMap>(
    type: K,
    handler: (msg: ServerMessageMap[K]) => void
  ): void;
  on(type: string, handler: MessageHandler): void;
  on(type: string, handler: MessageHandler) {
    if (!this.handlers.has(type)) {
      this.handlers.set(type, []);
    }
    this.handlers.get(type)!.push(handler);
  }

  /**
   * Diffuser un frame à ses abonnés, chacun isolé du suivant.
   *
   * `emit` ne lève pas, par construction. C'est ce qui le rend appelable
   * depuis les chemins qui maintiennent la connexion en vie : un handler qui
   * touche au DOM ou au localStorage (l'écran du chat purge sa file d'attente sur
   * « disconnected ») transformait sinon une coupure réseau banale en état
   * hors-ligne définitif, aucun timer n'étant plus armé derrière lui.
   *
   * Et sur une réponse, un abonné qui lève ne doit pas emporter les suivants :
   * l'ordre d'inscription n'est qu'un détail de câblage de main.ts, il ne dit
   * rien sur qui a le droit de faire taire qui.
   */
  private emit(type: string, data: any) {
    const handlers = this.handlers.get(type);
    if (!handlers) return;
    for (const handler of handlers) {
      try {
        handler(data);
      } catch (e) {
        console.error(`WebSocket handler failed on "${type}":`, e);
      }
    }
  }
}
