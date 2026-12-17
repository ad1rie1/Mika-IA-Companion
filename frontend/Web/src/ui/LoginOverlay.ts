import { tr } from "../lang/tr";
import {
  BOOTSTRAP_CLOSED,
  LoginRefusedError,
  bootstrap,
  login,
  whoami,
  type AuthState,
} from "../network/api";

/**
 * La création du premier compte a-t-elle été refusée parce qu'un compte
 * existe déjà ? Le statut fait foi (409) ; la phrase, accentuée ou non, ne
 * sert qu'à un serveur qui ne le donnerait pas. Chercher « existe deja » sans
 * accent avait figé la correction de la phrase côté serveur.
 */
export function bootstrapClosed(err: unknown): boolean {
  if (err instanceof LoginRefusedError && err.status === BOOTSTRAP_CLOSED) return true;
  const message = err instanceof Error ? err.message : String(err ?? "");
  return /existe d[ée]j[àa]|already exists/i.test(message);
}

// Full-screen auth gate. Resolves once the user is authenticated, so the app
// only connects the (authenticated) WebSocket afterwards.
//
// Two modes, chosen from what the backend reports:
//   - **login** — the normal case
//   - **bootstrap** — no account exists yet, so this creates the first one.
//     Without it a fresh clone is unusable until someone runs
//     `createsuperuser` in a terminal, which is a poor first five minutes for
//     a project you just cloned to look at an avatar.
//
// Authentication is what makes Mika *certain* who she is talking to: an
// anonymous browser tab is indistinguishable from any other, so nothing said
// in one can be attached to a person with confidence.
export class LoginOverlay {
  private root: HTMLDivElement;

  constructor() {
    this.root = document.createElement("div");
    this.root.id = "login-overlay";
    Object.assign(this.root.style, {
      position: "fixed",
      inset: "0",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      background: "rgba(26, 26, 46, 0.96)",
      zIndex: "1000",
      fontFamily: "'Segoe UI', Tahoma, sans-serif",
    } as CSSStyleDeclaration);
  }

  /** Resolve immediately if already authenticated, else show the right form. */
  async ensureAuthenticated(): Promise<AuthState> {
    let state: AuthState;
    try {
      state = await whoami();
    } catch (err) {
      // Backend injoignable : afficher *ça*, pas un formulaire de login. Le
      // formulaire n'aurait jamais pu aboutir, et chaque tentative se serait
      // soldée par un message parlant du mot de passe.
      await this.blockOnUnreachable(
        err instanceof Error ? err.message : String(err)
      );
      return this.ensureAuthenticated();
    }
    if (state.authenticated) return state;
    // Auth disabled server-side: let the app run anonymously as before.
    if (state.auth_required === false) return state;
    return this.prompt(Boolean(state.needs_bootstrap), Boolean(state.bootstrap_code_required));
  }

  /** Écran bloquant + bouton Réessayer ; résout quand on retente. */
  private blockOnUnreachable(message: string): Promise<void> {
    this.root.innerHTML = `
      <div style="
          display:flex; flex-direction:column; gap:12px; width:340px;
          padding:28px; background:#16213e; border-radius:12px;
          box-shadow:0 10px 40px rgba(0,0,0,.4);">
        <h2 style="color:#e2e8f0; font-size:18px;">${tr`Connexion au serveur impossible`}</h2>
        <p id="unreachable-msg" style="color:#f87171; font-size:13px; line-height:1.45;"></p>
        <button id="unreachable-retry" style="
          padding:10px; border:0; border-radius:8px; background:#6366f1; color:#fff;
          font-weight:600; cursor:pointer;">${tr`Réessayer`}</button>
      </div>`;
    // textContent, jamais innerHTML : le message cite location.origin.
    this.root.querySelector<HTMLParagraphElement>("#unreachable-msg")!.textContent =
      message;
    if (!this.root.isConnected) document.body.appendChild(this.root);

    return new Promise<void>((resolve) => {
      this.root
        .querySelector<HTMLButtonElement>("#unreachable-retry")!
        .addEventListener("click", () => resolve(), { once: true });
    });
  }

  private render(isBootstrap: boolean, codeRequired = false): void {
    const title = isBootstrap ? tr("Bienvenue") : tr("Connexion");
    const hint = isBootstrap
      ? `<p style="color:#94a3b8; font-size:13px; line-height:1.45;">
           ${tr`Aucun compte n'existe encore. Crée le tien : c'est lui qui permet à
           Mika de savoir que c'est bien toi.`}
         </p>`
      : "";
    const action = isBootstrap ? tr("Créer mon compte") : tr("Se connecter");
    const autocomplete = isBootstrap ? "new-password" : "current-password";
    // Depuis une autre machine que celle du serveur, le premier compte demande
    // le code écrit dans le journal du serveur au démarrage (audit 2026-10-26).
    const codeField =
      isBootstrap && codeRequired
        ? `<input id="login-code" type="text" placeholder="${tr`Code de premier démarrage (journal du serveur)`}"
          autocomplete="one-time-code"
          style="padding:10px; border-radius:8px; border:1px solid #2d3a5e; background:#0f1830; color:#e2e8f0;" />`
        : "";

    this.root.innerHTML = `
      <form id="login-form" style="
          display:flex; flex-direction:column; gap:12px; width:300px;
          padding:28px; background:#16213e; border-radius:12px;
          box-shadow:0 10px 40px rgba(0,0,0,.4);">
        <h2 style="color:#e2e8f0; font-size:18px;">${title}</h2>
        ${hint}
        ${codeField}
        <input id="login-user" type="text" placeholder="${tr`Identifiant`}" autocomplete="username"
          style="padding:10px; border-radius:8px; border:1px solid #2d3a5e; background:#0f1830; color:#e2e8f0;" />
        <input id="login-pass" type="password" placeholder="${tr`Mot de passe`}" autocomplete="${autocomplete}"
          style="padding:10px; border-radius:8px; border:1px solid #2d3a5e; background:#0f1830; color:#e2e8f0;" />
        <button type="submit" style="
          padding:10px; border:0; border-radius:8px; background:#6366f1; color:#fff;
          font-weight:600; cursor:pointer;">${action}</button>
        <div id="login-error" style="color:#f87171; font-size:13px; min-height:16px;"></div>
      </form>`;
  }

  private prompt(isBootstrap: boolean, codeRequired = false): Promise<AuthState> {
    this.render(isBootstrap, codeRequired);
    document.body.appendChild(this.root);

    const form = this.root.querySelector<HTMLFormElement>("#login-form")!;
    const errorEl = this.root.querySelector<HTMLDivElement>("#login-error")!;
    const userEl = this.root.querySelector<HTMLInputElement>("#login-user")!;
    const passEl = this.root.querySelector<HTMLInputElement>("#login-pass")!;
    const codeEl = this.root.querySelector<HTMLInputElement>("#login-code");
    (codeEl ?? userEl).focus();

    return new Promise<AuthState>((resolve) => {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        errorEl.textContent = "";
        const username = userEl.value.trim();
        const password = passEl.value;
        if (!username || !password) {
          errorEl.textContent = tr("Identifiant et mot de passe requis.");
          return;
        }
        const code = codeEl ? codeEl.value.trim() : "";
        if (isBootstrap && codeRequired && !code) {
          errorEl.textContent = tr("Le code de premier démarrage est dans le journal du serveur.");
          return;
        }
        try {
          const state = isBootstrap
            ? await bootstrap(username, password, code)
            : await login(username, password);
          this.root.remove();
          resolve(state);
        } catch (err) {
          // The bootstrap window can close between page load and submit (a
          // second tab got there first). Fall back to the login form rather
          // than leaving the user staring at a form that can't succeed.
          const message =
            err instanceof Error ? err.message : tr("Identifiants invalides.");
          if (isBootstrap && bootstrapClosed(err)) {
            this.root.remove();
            resolve(await this.prompt(false));
            return;
          }
          // Ne pas réécrire le message : `login()` distingue déjà le 401 (le
          // seul cas où le mot de passe est en cause) d'une panne de
          // transport ou d'un rejet CSRF. Écraser les trois par
          // « Identifiants invalides. » envoyait chercher un problème de mot
          // de passe là où le backend était simplement injoignable.
          errorEl.textContent = message;
          passEl.value = "";
          passEl.focus();
        }
      });
    });
  }
}
