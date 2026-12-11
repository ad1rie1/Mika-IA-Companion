/**
 * Le démarrage : le thème, ses portraits, `whoami()` → la connexion ou l'application. L'application, c'est le
 * cadre (shell/), Mika (mika/) et les écrans (screens/), sur une connexion `/ws` du compte. Une fermeture en
 * 4401 (session révoquée, déconnexion, droits changés) ramène à la connexion, comme le veut le protocole :
 * `whoami` d'abord, et seulement si la session ne vaut plus, l'écran de connexion. Le direct (`live/`, ADR 0308) se
 * branche sur chaque client de cette connexion : ce qui change est poussé aux écrans, rien ne se relit à intervalles.
 */
import "./styles/base.css";
import "./styles/chat.css";
import "./styles/ecrans/projets.css";
import "./styles/ecrans/outils.css";
import "./styles/ecrans/mail.css";
import "./styles/ecrans/teams.css";
import "./styles/ecrans/telephone.css";
import "./styles/ecrans/contacts.css";
import "./styles/ecrans/carte.css";
import "./styles/ecrans/parametres.css";
import "./styles/ecrans/agenda.css";
import "./styles/ecrans/apps.css";
import "./styles/ecrans/coffre.css";
import "./styles/ecrans/serveurs.css";
import "./styles/ecrans/serveurs-chat.css";
import "./styles/app.css";

import { API_BASE, logout, whoami, WS_URL, type AuthState } from "./network/api";
import { WebSocketClient } from "./network/WebSocketClient";
import { consoleHref } from "./ui/chatSync";
import { live } from "./live/live";
import { ensureSession } from "./login/login";
import { setManifest } from "./mika/face";
import { loadManifest } from "./mika/portraits";
import { MikaStore } from "./mika/store";
import { watchGreetings } from "./mika/greeting";
import { startVrmWhenShown } from "./mika/view";
import { followChanges } from "./shared/store";
import { agendaScreen } from "./screens/agenda";
import { appsScreen } from "./screens/apps";
import { carteScreen } from "./screens/carte";
import { coffreScreen } from "./screens/coffre";
import { serveursScreen } from "./screens/serveurs";
import { ChatScreen } from "./screens/chat/chat";
import { contactsScreen } from "./screens/contacts";
import { mailScreen } from "./screens/mail";
import { outilsScreen } from "./screens/outils";
import { parametresScreen } from "./screens/parametres";
import { projetsScreen } from "./screens/projets";
import { teamsScreen } from "./screens/teams";
import { telephoneScreen } from "./screens/telephone";
import { startCounts } from "./shell/counts";
import { keepInitialsOnBrokenPhotos, MOBILE_QUERY } from "./shell/dom";
import { injectSprite } from "./shell/icons";
import { Shell, type Account } from "./shell/shell";
import { applyTheme, currentChoice, followSystem } from "./shell/theme";

/** Au-delà de tant de reconnexions refusées d'affilée, on cesse de croire `whoami` et on redemande le compte. */
const MAX_QUICK_RETRIES = 3;
/** Une connexion restée ouverte si longtemps n'était pas un refus en boucle. */
const STABLE_MS = 10_000;

function accountOf(state: AuthState): Account {
  const username = state.username ?? "";
  return {
    username,
    displayName: state.display_name || username || "Invité",
    operator: state.operator === true,
    personId: state.person_id ?? "",
  };
}

async function boot(): Promise<void> {
  injectSprite();
  keepInitialsOnBrokenPhotos();
  applyTheme(currentChoice(), false);
  followSystem();
  const loginRoot = document.getElementById("login")!;
  const appRoot = document.getElementById("app")!;
  setManifest(await loadManifest());
  const state = await ensureSession(loginRoot);
  startApp(state, loginRoot, appRoot);
}

function startApp(state: AuthState, loginRoot: HTMLElement, appRoot: HTMLElement): void {
  const account = accountOf(state);
  loginRoot.hidden = true;
  loginRoot.innerHTML = "";
  // les copies partagées suivent le direct avant que les écrans ne s'y abonnent : ce qu'ils relisent repart du serveur
  followChanges(live);
  const store = new MikaStore();
  let leaving = false;
  const page = consoleHref("/admin/");
  const shell = new Shell(appRoot, store, account, {
    console: page ? `${API_BASE}${page}` : undefined,
    logout: async () => {
      leaving = true;
      chat.forget();
      try {
        await logout();
      } catch {
        // le serveur ne répond pas : la session tombera d'elle-même ; on repart quand même de la connexion
      }
      history.replaceState(null, "", location.pathname + location.search);
      location.reload();
    },
  });
  const chat = new ChatScreen(shell, store, account);
  shell.register(chat.screen());
  // le téléphone, les contacts, la carte et les apps : « Lui en parler dans le chat », « Lui présenter quelqu'un »,
  // « Demander à Mika » ouvrent le chat avec une phrase préremplie
  const ask = (text: string) => chat.prefill(text);
  // dans l'ordre de la barre du haut, celui de la maquette : les apps entre Projets et Outils (ADR 0322)
  shell.register(projetsScreen(shell));
  shell.register(appsScreen(shell, { ask }));
  for (const make of [outilsScreen, mailScreen, teamsScreen]) {
    shell.register(make(shell));
  }
  shell.register(telephoneScreen(shell, { ask }));
  shell.register(agendaScreen(shell, { ask }));
  shell.register(contactsScreen(shell, { ask }));
  // le Coffre, après Contacts (ADR 0329) ; sur un téléphone, sous « Plus »
  shell.register(coffreScreen(shell));
  // Serveurs, après le Coffre (ADR 0331) ; sur un téléphone, sous « Plus ». Le fil de chaque machine passe par la
  // connexion du chat, et « Ouvrir dans le Chat » y mène (ADR 0343)
  const serveurs = serveursScreen(shell, { openStrand: (id) => chat.openStrand(id) });
  shell.register(serveurs.def);
  shell.register(carteScreen(shell, { ask }));
  shell.register(parametresScreen(shell));
  shell.start();
  // les pastilles, et le nom du compte relu avec elles : renommé ailleurs (un autre appareil, la console), le menu suit
  startCounts(
    () => shell.updateCounts(),
    (me) => {
      if (me.name && me.name !== shell.user.displayName) shell.setAccount({ ...shell.user, displayName: me.name });
    },
  );

  // Les reconnexions refusées d'affilée : une connexion restée ouverte un moment remet le compte à zéro, pas
  // une ouverture suivie d'un refus aussitôt (sinon un serveur qui accepte puis refuse ferait tourner en rond).
  let quickRetries = 0;
  let openedAt = 0;
  const connect = () => {
    const ws = new WebSocketClient(WS_URL);
    ws.on("emotion_update", (d) => store.mood(d));
    ws.on("inner_state_update", (d) => store.innerState(d.inner_state));
    ws.on("connection", (d) => {
      if (d.status === "connected") openedAt = Date.now();
      if (d.status === "unauthorized" && !leaving) void unauthorized();
    });
    chat.bind(ws);
    serveurs.bind(ws);
    // le direct (ADR 0308) : `changed`, et chaque ouverture, la première comprise, fait tout relire
    live.bind(ws);
    ws.connect();
  };

  /** Fermée en 4401 : la session vaut-elle encore ? Oui, on se reconnecte ; non, on redemande le compte. */
  const unauthorized = async () => {
    if (openedAt && Date.now() - openedAt > STABLE_MS) quickRetries = 0;
    let still: AuthState | null = null;
    try {
      still = await whoami();
    } catch {
      still = null;
    }
    if (still?.authenticated && still.person_id === account.personId && quickRetries < MAX_QUICK_RETRIES) {
      quickRetries += 1;
      connect();
      return;
    }
    appRoot.hidden = true;
    const again = await ensureSession(loginRoot, "Ta session a expiré : reconnecte-toi.");
    if (again.person_id !== account.personId) {
      // quelqu'un d'autre : rien de la personne d'avant ne reste dans la page
      location.reload();
      return;
    }
    loginRoot.hidden = true;
    loginRoot.innerHTML = "";
    appRoot.hidden = false;
    quickRetries = 0;
    connect();
  };

  connect();

  // Ses retrouvailles : un coucou ou un hochement, à la mesure de l'absence et de son humeur (greeting.ts)
  watchGreetings(`mika:vue:${account.personId}`, () => store.current.state, (greeting) => store.cue({ kind: "greet", greeting }));

  // Sa VRM, à part : three et three-vrm ne retardent pas l'écran ; ?vrm=0 la coupe (portrait seul). Sur un téléphone,
  // son coin est masqué (son portrait seul) : ni three ni le modèle (~100 Mo) ne se chargent, sauf si la fenêtre
  // s'élargit. Une caresse sur sa tête, finie, part par le chat (ADR 0369).
  startVrmWhenShown(location.search, matchMedia(MOBILE_QUERY), () => {
    import("./mika/vrm")
      .then((m) => m.startVrm(shell.corner, store, (seconds) => chat.petted(seconds)))
      .catch((err) => console.warn("VRM indisponible, le portrait reste :", err));
  });
}

void boot();
