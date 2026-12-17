/**
 * Le Coffre dans le chat (ADR 0329 ; la maquette validée `maquette/ecrans/coffre-ailleurs.js`) :
 *
 * - **les notes `vault` et `vault_code`** d'une de ses paroles (`protocole-chat/serveur.md`, § `speech`) deviennent la
 *   carte « mot de passe » (l'identifiant, Révéler, Copier, « Dans le Coffre ») et la carte « code 2FA » (le code,
 *   l'anneau des secondes, Copier). La note ne porte que le nom de l'entrée et sa référence (`e<n>`, `c<n>`) : ce que la
 *   carte montre se lit par `GET /api/moi/coffre/cartes/<ref>`, à la session de qui l'ouvre, et une valeur ne sort que
 *   par un `POST` (révéler, copier, le code), inscrit à l'historique de l'entrée. Mika n'en voit rien ;
 * - **les cartes d'accord** du coffre (`vault.pass`, `vault.link`, `vault.use`) arrivent par la trame `approvals`
 *   comme toutes les autres, et se décident par leurs seuls boutons ; elles prennent ici la forme de la maquette.
 *
 * Les notes se gardent avec le message (le nom et la référence : jamais une valeur) ; les cartes lues ne vivent qu'en
 * mémoire, et le direct (`coffre`) les fait relire.
 */
import { locale, tr } from "../../lang/tr";
import { ApiError } from "../../api/moi";
import { cardCode, fetchCard, revealCard, type VaultCardSheet } from "../../api/vault";
import { live } from "../../live/live";
import { h, on } from "../../shell/dom";
import { toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { CachedMap, toastFailure } from "../../shared/kit";
import { firstName } from "../../shared/people";
import type { ApprovalCard } from "../../types";
import { acceptRefusal, cardControls, expiryLabel, isExpired, type ApprovalsState } from "../../ui/approvals";
import { Codes, copyPlain, copySecret, Shown, tick } from "./secrets";
import { codeMarkup, colored, DOTS, entryAvatar } from "./view";
import { coffreHash, shortDate } from "./words";

export type VaultNoteKind = "vault" | "vault_code";

/** Une note du coffre d'une de ses paroles : le nom de l'entrée, quand, et ce qu'elle ouvre (`""` : une carte échue,
 *  une entrée oubliée). */
export interface VaultNote {
  kind: VaultNoteKind;
  text: string;
  at: number;
  ref: string;
}

const KINDS: ReadonlySet<string> = new Set<VaultNoteKind>(["vault", "vault_code"]);
/** `e<n>` (une entrée, à qui l'a), `c<n>` ou `<n>` (une carte donnée). */
const REF = /^[ce]?[1-9]\d{0,17}$/;
const MAX_NOTES = 6;
const MAX_TEXT = 200;

/** Les notes du coffre d'un message, validées : les deux sortes, un nom ; une référence illisible ne s'ouvre pas. Une
 *  liste illisible vaut une liste vide (le message, lui, ne se perd jamais). Pur. */
export function vaultNotes(raw: unknown): VaultNote[] {
  if (!Array.isArray(raw)) return [];
  const out: VaultNote[] = [];
  for (const item of raw as Array<Record<string, unknown> | null>) {
    if (!item || typeof item !== "object" || typeof item.kind !== "string" || !KINDS.has(item.kind)) continue;
    const text = typeof item.text === "string" ? item.text.slice(0, MAX_TEXT).replace(/\s+/g, " ").trim() : "";
    const raw = typeof item.ref === "string" ? item.ref.trim() : typeof item.ref === "number" ? String(item.ref) : "";
    const ref = REF.test(raw) ? raw : "";
    const at = typeof item.at === "number" && Number.isFinite(item.at) && item.at > 0 ? item.at : 0;
    if (out.some((n) => n.kind === item.kind && n.ref === ref && n.text === text)) continue;
    out.push({ kind: item.kind as VaultNoteKind, text, at, ref });
    if (out.length >= MAX_NOTES) break;
  }
  return out;
}

export function sameVaultNotes(a: readonly VaultNote[] | undefined, b: readonly VaultNote[] | undefined): boolean {
  const x = a ?? [];
  const y = b ?? [];
  return x.length === y.length && x.every((n, i) => n.kind === y[i].kind && n.ref === y[i].ref && n.text === y[i].text && n.at === y[i].at);
}

/** Où mène « Dans le Coffre » : la sienne, son entrée ; une entrée qu'on lui partage, « Partagées avec moi » ; une
 *  carte, elle-même. */
export function cardRoute(x: Pick<VaultCardSheet, "id" | "mine" | "card">, ref: string): string {
  if (x.mine) return coffreHash("tout", x.id);
  if (x.card || ref.startsWith("c") || /^\d/.test(ref)) return coffreHash("recus", ref.startsWith("c") ? ref : `c${ref}`);
  return coffreHash("recus", x.id);
}

/** La ligne au-dessus de sa bulle : ce qu'elle t'a passé. */
export function noteLineMarkup(note: VaultNote, x: VaultCardSheet | null): string {
  const name = note.text || tr("une entrée");
  const what = note.kind === "vault_code" ? tr`le code 2FA de « ${name} »` : tr`« ${name} » du Coffre`;
  const href = x && note.ref ? cardRoute(x, note.ref) : "#coffre";
  return `<a class="msg-note" href="${h(href)}">${ico("key", "xs")}${tr`Mika t'a passé ${h(what)}${note.ref ? "" : tr(" · la carte n'est plus valable")}`}</a>`;
}

const rowOf = (label: string, value: string, act = "") =>
  `<div class="cf-row"><span class="cf-lab">${h(label)}</span><span class="cf-val">${value}</span><span class="cf-act">${act}</span></div>`;

/** Ce que montre la carte d'une note : un mot de passe (ou une clé, une note), ou le code 2FA. Pur. */
export function vaultCardMarkup(
  note: VaultNote,
  x: VaultCardSheet | null,
  state: { error?: unknown; shown?: string; code?: { code: string; remaining: number; period: number } | null; now: number },
): string {
  if (!note.ref) return "";
  const ref = h(note.ref);
  const code = note.kind === "vault_code";
  if (!x) {
    const gone = state.error instanceof ApiError && (state.error.status === 404 || state.error.status === 403);
    const msg = state.error ? (gone ? tr("Cette carte n'est plus valable : elle a expiré, ou on te l'a retirée.") : tr("La carte ne se lit pas pour l'instant.")) : tr("Lecture de la carte…");
    return `<div class="cf-carte"><div class="cf-carte-head">${ico("key", "sm")}<div class="grow"><b>${h(note.text || tr("Une entrée du Coffre"))}${code ? tr(" · code 2FA") : ""}</b><small>${tr`passé par Mika`}</small></div></div><p class="cf-carte-msg">${h(msg)}</p></div>`;
  }
  const whose = x.mine ? (x.category_name || x.kind_label) : `${firstName(x.owner_name) ? tr`de ${firstName(x.owner_name)}` : tr("partagée")}${x.card ? tr` · jusqu'au ${shortDate(x.card.expires, state.now)} ${new Date(x.card.expires).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })}` : ""}`;
  const copy = (what: string, label: string) => `<button class="btn xs icon ghost" type="button" data-cfc-copy="${h(what)}" data-ref="${ref}" title="${tr`Copier ${h(label)}`}" aria-label="${tr`Copier ${h(label)}`}">${ico("copy", "xs")}</button>`;
  const rows: string[] = [];
  if (code) {
    rows.push(rowOf(tr("Code"), `<span class="cf-carte-code" data-cfc-codebox="${ref}">${codeMarkup(state.code ?? null, note.ref, `data-cfc-code data-ref="${ref}"`)}</span>`, x.can.code ? copy("code", tr("le code")) : ""));
  } else {
    if (x.kind === "login" && x.login) rows.push(rowOf(tr("Identifiant"), `<span class="cf-login">${h(x.login)}</span>`, copy("login", tr("l'identifiant"))));
    if (x.has_secret && x.can.reveal) {
      const shown = state.shown;
      const label = x.kind === "cle" ? tr("Clé") : x.kind === "note" ? tr("Note") : tr("Mot de passe");
      rows.push(rowOf(label, shown !== undefined ? `<span class="mono cf-secret on">${colored(shown)}</span>` : `<span class="mono cf-secret">${DOTS}</span>`,
        `<button class="btn xs icon ghost" type="button" data-cfc-reveal data-ref="${ref}" title="${shown !== undefined ? tr("Masquer") : tr("Révéler (30 s)")}" aria-label="${shown !== undefined ? tr("Masquer") : tr("Révéler")}">${ico(shown !== undefined ? "eye-off" : "eye", "xs")}</button>${copy("secret", label.toLowerCase())}`));
    }
  }
  const foot = code ? tr("Calculé par le serveur pour toi. Mika ne l'a pas vu.") : tr("Toi seul peux l'ouvrir. Mika n'en a rien vu.");
  return `<div class="cf-carte" data-cfc="${ref}"><div class="cf-carte-head">${entryAvatar(x)}<div class="grow"><b>${h(x.name)}${code ? tr(" · code 2FA") : ""}</b><small>${tr`${h(code && x.login ? x.login : whose)} · passé par Mika`}</small></div></div>
    ${rows.join("")}
    <div class="cf-carte-foot">${ico("lock", "xs")}<span>${foot}</span><a href="${h(cardRoute(x, note.ref))}">${tr`Dans le Coffre`}</a></div></div>`;
}

// ── Les cartes d'accord du coffre ─────────────────────────────────────

const VAULT_CAPABILITIES = ["vault.pass", "vault.link", "vault.use", "vault.store"];

export function isVaultCapability(capability: string | undefined): boolean {
  return !!capability && VAULT_CAPABILITIES.includes(capability);
}

/**
 * Une carte d'accord du coffre, dans la forme de la maquette : l'icône de la clé (d'une app pour `vault.link`), le
 * titre que le serveur écrit, ses boutons. Faire passer : « Faire passer · 24 h » accepte ; « Partager durablement »
 * envoie la décision `share` (la trame `approval`, `protocole-chat/client.md`) quand la carte la propose (`choices`),
 * aux mêmes conditions qu'accepter. Seuls ces boutons décident.
 */
export function vaultApprovalCard(state: ApprovalsState, card: ApprovalCard, now: number, open: boolean, capability: string, cardHours = 24,
  choices: readonly string[] = []): string {
  const controls = cardControls(state, card, now);
  const refusal = acceptRefusal(card, now);
  const expiry = isExpired(card, now) ? "" : expiryLabel(card, now);
  const meta = [
    capability === "vault.link" ? tr("Première fois") : tr("Mika demande ton accord"),
    ...(expiry ? [`<span class="ap-exp">${h(expiry)}</span>`] : []),
    ...(controls.sending ? [tr("envoyé…")] : []),
  ].join(" · ");
  const accept = capability === "vault.pass" ? tr`${ico("clock", "sm")}Faire passer · ${cardHours} h` : capability === "vault.use" ? tr`${ico("check", "sm")}Accepter cette fois` : tr`${ico("check", "sm")}Accepter`;
  const share = capability === "vault.pass" && choices.includes("share")
    ? `<button class="btn sm" type="button" data-ap="share" data-id="${card.id}"${controls.accept ? "" : " disabled"} title="${tr`L'entrée va dans son coffre (pour s'en servir), jusqu'à ce que tu retires le partage.`}">${tr`Partager durablement`}</button>`
    : "";
  const summary = capability === "vault.link" ? tr("Ce que ça veut dire") : tr("Ce qui partira");
  return `<div class="approval cf-ap${refusal ? " blocked" : ""}" data-card="${card.id}">
    <div class="ap-line">${ico(capability === "vault.link" ? "apps" : "key")}<div class="ap-main"><b>${h(card.title)}</b><span class="ap-meta">${meta}</span>${refusal ? `<span class="ap-meta ap-ko">${h(refusal)}</span>` : ""}</div>
      <button class="btn sm" type="button" data-ap="refuse" data-id="${card.id}"${controls.refuse ? "" : " disabled"}>${tr`Refuser`}</button>${share}
      <button class="btn sm primary" type="button" data-ap="accept" data-id="${card.id}"${controls.accept ? "" : " disabled"}${refusal ? ` title="${h(refusal)}"` : ""}>${accept}</button></div>
    <details class="ap-more" data-ap-more="${card.id}"${open ? " open" : ""}><summary>${ico("chev-right", "xs")}${summary}</summary>
      <pre class="ap-raw">${h(card.text || tr("(rien à montrer)"))}</pre>
      <p class="ap-help">${tr`Seuls ces boutons décident : un « oui » tapé dans la conversation ne vaut pas accord.`}</p></details></div>`;
}

// ── Les cartes lues, leurs gestes ─────────────────────────────────────

/**
 * Les cartes du coffre du chat : lues à la demande (une par référence), relues quand le direct dit `coffre`, et leurs
 * gestes — révéler (30 s), copier (le presse-papier se vide), le code 2FA (le temps qui lui reste). `repaint` : le fil
 * se redessine.
 */
export class VaultChat {
  private readonly cards = new CachedMap<VaultCardSheet>((ref) => fetchCard(ref), 60_000);
  private readonly shown = new Shown(() => this.repaint());
  private readonly codes = new Codes();
  private hideAfter = 30;

  constructor(private readonly repaint: () => void) {
    live.onChange("coffre", () => {
      this.cards.invalidate();
      this.reloadKnown();
    });
  }

  private readonly known = new Set<string>();

  private reloadKnown(): void {
    for (const ref of this.known) void this.load(ref, true);
  }

  private async load(ref: string, force = false): Promise<void> {
    const c = this.cards.get(ref);
    const before = c.version;
    await c.load(force);
    if (c.version !== before) this.repaint();
  }

  /** La ligne de ses notes au-dessus de sa bulle. */
  notesLine(notes: readonly VaultNote[]): string {
    return notes.map((n) => noteLineMarkup(n, n.ref ? this.cards.get(n.ref).value : null)).join("");
  }

  /** Les cartes de ses notes, sous sa bulle. */
  cardsMarkup(notes: readonly VaultNote[]): string {
    const now = Date.now();
    return notes.map((n) => {
      if (!n.ref) return "";
      this.known.add(n.ref);
      const c = this.cards.get(n.ref);
      if (!c.settled) void this.load(n.ref);
      return vaultCardMarkup(n, c.value, { error: c.error, shown: this.shown.get(`${n.ref}|secret`), code: this.codes.get(n.ref, now), now });
    }).join("");
  }

  mount(section: HTMLElement): void {
    on(section, "[data-cfc-reveal]", "click", (_e, b) => void this.reveal(b.dataset.ref ?? ""));
    on(section, "[data-cfc-copy]", "click", (_e, b) => void this.copy(b.dataset.ref ?? "", b.dataset.cfcCopy ?? ""));
    on(section, "[data-cfc-code]", "click", (_e, b) => void this.code(b.dataset.ref ?? ""));
  }

  private async reveal(ref: string): Promise<void> {
    const key = `${ref}|secret`;
    if (!ref) return;
    if (this.shown.has(key)) {
      this.shown.hide(key);
      this.repaint();
      return;
    }
    try {
      const got = await revealCard(ref, { part: "secret" }, "revelee");
      this.hideAfter = got.hide_after_s || this.hideAfter;
      this.shown.show(key, got.value, this.hideAfter);
      toast(tr`Révélé · masqué de nouveau dans ${this.hideAfter} s`, { ico: "eye" });
      this.repaint();
    } catch (err) {
      toastFailure(err);
    }
  }

  private async code(ref: string): Promise<void> {
    if (!ref) return;
    try {
      this.codes.set(ref, await cardCode(ref), Date.now());
      this.watch();
      this.repaint();
    } catch (err) {
      toastFailure(err);
    }
  }

  private async copy(ref: string, what: string): Promise<void> {
    const x = this.cards.get(ref).value;
    if (!ref || !x) return;
    try {
      if (what === "login") {
        const ok = await copyPlain(x.login);
        toast(ok ? tr("Identifiant copié") : tr("Le navigateur n'a pas permis de copier."), { ico: ok ? "copy" : "alert" });
        return;
      }
      const value = what === "code"
        ? cardCode(ref).then((c) => {
          this.codes.set(ref, c, Date.now());
          return c.code;
        })
        : revealCard(ref, { part: "secret" }, "copiee").then((got) => got.value);
      const ok = await copySecret(value, this.hideAfter);
      if (what === "code") {
        this.watch();
        this.repaint();
      }
      toast(ok ? tr`Copié · le presse-papier se vide dans ${this.hideAfter} s` : tr("Le navigateur n'a pas permis de copier."), { ico: ok ? "copy" : "alert" });
    } catch (err) {
      toastFailure(err);
    }
  }

  /** L'anneau bat chaque seconde tant qu'un code se montre ; un code échu disparaît (on le redemande d'un geste). */
  private watch(): void {
    tick(() => {
      const now = Date.now();
      if (this.codes.sweep(now)) this.repaint();
      for (const ring of Array.from(document.querySelectorAll<HTMLElement>(".cf-carte [data-cf-ring]"))) {
        const c = this.codes.get(ring.dataset.cfRing ?? "", now);
        if (!c) continue;
        ring.style.setProperty("--p", (c.remaining / c.period).toFixed(3));
        const b = ring.querySelector("b");
        if (b) b.textContent = String(c.remaining);
      }
      return this.codes.size > 0;
    });
  }
}
