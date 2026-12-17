/**
 * Paramètres › Services MCP (ADR 0192) : les services qu'elle a branchés — distants, par une adresse https —, à elle
 * seule. En brancher un (il naît avec une seule ligne d'accès, la sienne), le tester, régler chacun de ses outils
 * (coupé, il lit, il agit : ADR 0129 — un outil nouveau ou changé attend son choix), le régler, le retirer ; ses lignes
 * d'accès, en lecture. Ceux qu'on lui partage (ADR 0188), en lecture : « Partagé avec toi ».
 */
import { clauses, many, tr, trc } from "../../lang/tr";
import {
  chooseTools,
  plugService,
  removeService,
  saveService,
  testService,
  type AccessLine,
  type ReceivedService,
  type Service,
  type ServiceValues,
  type ToolChoice,
} from "../../api/mcp";
import { fetchEntries, type VaultEntry } from "../../api/vault";
import { h } from "../../shell/dom";
import { closeModal, openMenu, openModal, toast, type MenuItem } from "../../shell/float";
import { ico } from "../../shell/icons";
import { area, backLink, readForm, row, savedFirst, section, seg, select, showFieldErrors, showRefusal, subTabs, text, toggle } from "../../shared/settings";
import { confirmModal, failureText, newNonce, toastFailure } from "../../shared/kit";
import type { FormValue, Host, Page } from "../../shared/settings";
import { ofName } from "../../shared/names";
import { openShareModal, shareWords } from "../../shared/sharing";
import * as store from "../../shared/store";
import { CHOICES, headersToRetype, managedVault, serviceNameProblem, servedOf, stateWords, urlProblem, VAULT_FIELDS, vaultChange, vaultFormOf, vaultToRetype } from "./words";

const TAB = "#parametres/mcp";
/** Les bornes de l'API pour brancher un service (`app/domains/tools/api.py`, en caractères) : au-delà, elle refuse. */
const MCP_LIMITS = { purpose: 1024, url: 500, headers: 8000 } as const;
const SUBS = [["service", tr("Le service")], ["outils", tr("Ses outils")], ["acces", tr("Accès")]] as const;
/** Un choix d'outil dans le formulaire : `tool:<son nom sur le serveur>`. */
const TOOL = "tool:";

function list(): Service[] {
  return store.services.value?.items ?? [];
}

/** Ceux qu'on lui partage. */
function received(): ReceivedService[] {
  return store.services.value?.received ?? [];
}

/** Qui une ligne désigne : « toi » pour la tienne — l'API le dit (`mine`), jamais un nom comparé (deux personnes
 *  peuvent porter le même, et le nom d'une identité n'est pas toujours celui du compte). */
export function whoWords(a: AccessLine): string {
  return a.mine ? tr("toi") : a.who || tr("tout le monde");
}

/** Avec qui il est partagé : ses lignes qui ne sont pas la tienne. */
export function sharedWith(s: Service): string {
  return s.access.filter((a) => a.who && !a.mine).map((a) => a.who).join(", ");
}

const LEVEL_CLS: Record<string, string> = { seule: "ok", carte: "warn", toi: "warn", non: "off" };

// ── La liste ─────────────────────────────────────────────────────────

function listView(): string {
  const items = list();
  const plugged = store.services.value?.plugged !== false;
  const table = items.length
    ? `<table class="tbl"><thead><tr><th>${tr`Service`}</th><th>${tr`Adresse`}</th><th>${tr`Authentification`}</th><th>${tr`État`}</th><th>${tr`Outils servis`}</th><th>${tr`Partagé avec`}</th><th></th></tr></thead><tbody>${items
        .map((s) => {
          const [cls, state] = stateWords(s.state);
          const served = servedOf(s.tools);
          return `<tr><td><div class="row">${ico("server", "sm")}<div><b>${h(s.name)}</b>${s.purpose ? `<div class="tiny muted">${h(s.purpose)}</div>` : ""}</div></div></td>
            <td class="small mono">${h(s.url)}</td><td class="small">${s.headers ? tr("en-têtes secrets") : tr("aucune")}</td>
            <td><span class="tag ${cls}">${h(state)}</span></td>
            <td class="num nowrap">${served.served} / ${served.total}${served.review ? ` <span class="tag warn">${tr`${served.review} à regarder`}</span>` : ""}</td>
            <td class="small">${h(sharedWith(s) || "—")}</td>
            <td class="actions"><button class="btn xs" type="button" data-act="mcp-test" data-name="${h(s.name)}">${tr`Tester`}</button> <a class="btn xs" href="${TAB}/${encodeURIComponent(s.name)}">${tr`Régler`}</a></td></tr>`;
        })
        .join("")}</tbody></table>`
    : `<div class="empty-card">${ico("plug")}<div><b>${tr`Aucun service branché`}</b><p class="small muted">${tr`Un service MCP distant (une adresse https) donne à Mika des outils de plus : ils ne servent qu'à toi, et à qui tu les partages.`}</p></div>
        <button class="btn sm primary" type="button" data-act="mcp-plug">${ico("plus", "sm")}${tr`Brancher un service`}</button></div>`;
  return `<div class="set-page">
    <p class="lede">${tr`Les services MCP que tu as branchés. Mika s'en sert pour toi, et pour les personnes avec qui tu les partages ; chaque outil se choisit un par un.`}</p>
    ${plugged ? "" : `<div class="info-line small">${ico("info", "sm")}<span>${tr`Les services ne sont pas branchés sur ce serveur.`}</span></div>`}
    ${table}
    <p class="small muted tbl-help">${tr`Un service que tu branches ici est distant ; lancer un service sur la machine de Mika reste aux opérateurs, dans la console. Ceux de Mika (le web…) n'apparaissent pas ici : <a href="#outils/services">Outils › Services</a>.`}</p>
    ${receivedList()}
  </div>`;
}

// ── Partagé avec toi ─────────────────────────────────────────────────

/** Ce que son niveau lui ouvre, en une phrase. */
function receivedSentence(r: ReceivedService): string {
  const owner = r.owner_name || tr("Son propriétaire");
  const what = r.level === "servir"
    ? tr("Mika s'en sert pour toi : ses outils qui lisent, et ceux qui agissent.")
    : tr("Mika s'en sert pour toi, seulement ses outils qui lisent.");
  return tr`${owner} te l'a ouvert : ${shareWords(r.level).toLowerCase()}. ${what} Seul son propriétaire le règle.`;
}

function receivedCard(r: ReceivedService): string {
  const [cls, state] = stateWords(r.state);
  const tools = r.tools.length ? tr`${r.tools.length} outil${many(r.tools.length) ? "s" : ""} servi${many(r.tools.length) ? "s" : ""}` : tr("aucun outil servi");
  return `<div class="acc-card"><span class="acc-ico c7">${ico("lock")}</span>
    <div class="grow"><div class="row wrap"><b>${h(r.name)}</b><span class="muted">${h(ofName(r.owner_name || tr("son propriétaire")))}</span><span class="tag ${cls}">${h(state)}</span><span class="tag">${h(tools)}</span></div>
      ${r.purpose ? `<p class="small text-2">${h(r.purpose)}</p>` : ""}<p class="small muted">${h(receivedSentence(r))}</p></div>
    <a class="btn sm" href="${TAB}/${encodeURIComponent(r.name)}">${tr`Voir`}</a></div>`;
}

export function receivedList(items: readonly ReceivedService[] = received()): string {
  if (!items.length) return "";
  return `<h2 class="section-title shared-title">${tr`Partagé avec toi`} <span class="cnt">${items.length}</span></h2>
    <div class="acc-cards">${items.map(receivedCard).join("")}</div>`;
}

/** La fiche d'un service qu'on lui partage, en lecture : ses outils servis, et ce que Mika en fait pour elle. */
export function receivedFiche(r: ReceivedService): string {
  const [cls, state] = stateWords(r.state);
  const forYou = (choice: string) => (choice === "action" ? r.line.act_words : r.line.read_words) || tr("non");
  const rows = r.tools
    .map((t) => `<tr><td class="mono small">${h(t.remote)}</td><td class="small">${h(t.description || "—")}</td>
      <td><span class="tag accent">${h(CHOICES.find(([k]) => k === t.choice)?.[1] ?? t.choice)}</span></td><td class="small">${h(forYou(t.choice))}</td></tr>`)
    .join("");
  const table = rows
    ? `<table class="tbl"><thead><tr><th>${tr`Outil`}</th><th>${tr`Ce qu'il fait`}</th><th>${tr`Il`}</th><th>${tr`Pour toi, elle`}</th></tr></thead><tbody>${rows}</tbody></table>`
    : `<p class="small muted">${tr`Son propriétaire n'en sert encore aucun outil.`}</p>`;
  return `<div class="set-page">${backLink(TAB, tr("Services MCP"))}
    <div class="fiche-head"><span class="acc-ico c7">${ico("lock")}</span><div class="grow"><h2>${h(r.name)}</h2><p class="muted">${h(trc("service partagé", "Service {0}", ofName(r.owner_name || tr("son propriétaire"))))}</p></div><span class="tag ${cls}">${h(state)}</span></div>
    ${r.purpose ? `<p class="lede">${h(r.purpose)}</p>` : ""}
    <div class="info-line small">${ico("info", "sm")}<span>${tr`${h(receivedSentence(r))} Ce qu'elle en lit, elle le garde : ${h(r.line.keep_words || tr("rien"))}.`}</span></div>
    ${section(tr("Ses outils servis"), `<div class="set-row full">${table}</div>`, { single: true })}</div>`;
}

// ── La fiche ─────────────────────────────────────────────────────────

/**
 * Ses outils, chacun réglable ici : coupé, il lit, ou il agit (ADR 0129). Un outil déjà choisi montre son choix ; un
 * outil nouveau ou changé (suspendu tant qu'on ne l'a pas regardé) n'en montre pas — le choisir, même comme avant, le
 * décide. N'en part que ce qui a bougé (`splitChanges`).
 */
export function toolsTable(s: Service): string {
  if (!s.tools.length) {
    return `<div class="set-row full"><p class="small muted">${s.state === "connecte" ? tr("Ce service ne propose aucun outil.") : tr("Ses outils se lisent quand il répond : teste-le.")}</p></div>`;
  }
  const rows = s.tools
    .map((t) => {
      const waiting = t.new || t.changed;
      const before = CHOICES.find(([k]) => k === t.choice)?.[1];
      const state = t.new
        ? `<span class="tag info">${tr`nouveau`}</span>`
        : t.changed
          ? `<span class="tag warn">${tr`changé`}</span>${before ? `<div class="tiny muted">${tr`avant : ${h(before.toLowerCase())}`}</div>` : ""}`
          : t.choice === "non"
            ? `<span class="tag">${tr`coupé`}</span>`
            : `<span class="tag ok">${tr`servi`}</span>`;
      const choice = seg(`${TOOL}${t.remote}`, CHOICES, waiting ? "" : t.choice);
      return `<tr><td class="mono small">${h(t.remote)}${t.name ? `<div class="tiny muted">${h(t.name)}</div>` : ""}</td><td class="small">${h(t.description || "—")}</td><td>${state}</td><td>${choice}</td></tr>`;
    })
    .join("");
  return `<div class="set-row full"><table class="tbl"><thead><tr><th>${tr`Outil`}</th><th>${tr`Ce qu'il fait`}</th><th>${tr`État`}</th><th>${tr`Ton choix`}</th></tr></thead><tbody>${rows}</tbody></table>
    <p class="small muted tbl-help">${tr`Chaque outil se règle ici : coupé, il lit, ou il agit (ce qu'il change ailleurs, Mika te le demande d'abord). Un outil nouveau ou changé ne sert pas tant que tu ne l'as pas choisi.`}</p></div>`;
}

function accessTable(s: Service): string {
  const lv = (code: string, words: string) => `<span class="lv ${LEVEL_CLS[code] ?? "off"}">${h(words)}</span>`;
  const rows = s.access
    .map((a, i) => `<tr><td class="muted">${i + 1}</td><td>${h(whoWords(a))}${a.who && !a.mine ? ` <span class="tag accent">${tr`partage`}</span>` : ""}</td><td class="small">${h(a.when || tr("toujours"))}</td>
      <td>${lv(a.read, a.read_words)}</td><td>${lv(a.act, a.act_words)}</td><td class="small">${h(a.keep_words)}</td></tr>`)
    .join("");
  const d = s.default;
  const closed = !d || (d.read === "non" && d.act === "non");
  const def = `<tr class="def"><td class="muted">—</td><td><b>${tr`Par défaut`}</b></td><td colspan="4" class="small">${closed ? tr("fermé : personne d'autre") : h(tr`il lit : ${d!.read_words} · il agit : ${d!.act_words} · ${d!.keep_words}`)}</td></tr>`;
  return `<div class="set-row full"><p class="small text-2">${tr`Ses lignes d'accès, lues de haut en bas. Un service que tu branches n'a que la tienne ; le partager ajoute une ligne pour la personne.`}</p>
    <table class="tbl"><thead><tr><th>#</th><th>${tr`Qui`}</th><th>${tr`Quand`}</th><th>${tr`Il lit`}</th><th>${tr`Il agit`}</th><th>${tr`Ce qu'elle en garde`}</th></tr></thead><tbody>${rows}${def}</tbody></table>
    <div class="row tbl-help"><button class="btn xs" type="button" data-act="mcp-share" data-name="${h(s.name)}">${ico("user-plus", "xs")}${tr`Partager avec quelqu'un`}</button><a class="btn xs ghost" href="#parametres/partages">${tr`Gérer les partages`}</a></div></div>`;
}

/**
 * « Pris dans le Coffre » (ADR 0329 ; la maquette `maquette/ecrans/coffre-ailleurs.js`) : le jeton (`Authorization:
 * Bearer …`) ou un en-tête nommé, pris dans une entrée de ton coffre au lieu d'être collé. L'entrée se choisit dans ton
 * coffre (les tiennes, avec une valeur) ; le service la lit à chaque connexion, quel que soit le réglage de Mika.
 */
function vaultRows(s: Service): string {
  const v = vaultFormOf(s.vault);
  const others = (s.vault ?? []).length - (managedVault(s.vault) >= 0 ? 1 : 0);
  const chosen = v.entry
    ? `<span class="grow"><b data-vault-name>${h(v.name || tr`Entrée n° ${v.entry}`)}</b>${v.ok ? "" : ` <span class="tag warn">${tr`ne l'accepte plus`}</span>`}</span>
       <a class="btn xs ghost" href="#coffre/tout/${v.entry}" data-vault-open>${tr`Ouvrir`}</a>`
    : `<span class="grow muted" data-vault-name>${tr`Aucune entrée choisie`}</span>`;
  return row(tr("Authentification"), tr("Collée ici, ou prise dans une entrée de ton Coffre : la changer là-bas suffit. Le service la lit à chaque connexion, quel que soit le réglage de Mika (c'est toi qui l'as branché) ; chaque connexion s'inscrit à son historique."),
    `<div class="mcp-vault">${seg("vault_src", [["colle", tr("Collé ici")], ["coffre", tr("Pris dans le Coffre")]], v.src)}</div>`) +
    row(tr("Ce qu'elle remplit"), tr("Le jeton, ou l'en-tête nommé que le service attend."),
      `<div class="mcp-vault-kind">${select("vault_kind", [["bearer", tr("Le jeton (Authorization: Bearer …)")], ["header", tr("Un en-tête nommé")]], v.kind)}
       <span data-only="vault_kind:header">${text("vault_header", v.header, `class="mono" spellcheck="false" maxlength="64" placeholder="${tr`X-Api-Key`}" aria-label="${tr`Le nom de l'en-tête`}"`)}</span></div>`,
      { only: "vault_src:coffre" }) +
    row(tr("L'entrée"), others ? tr`Et ${others} autre${many(others) ? "s" : ""} réglé${many(others) ? "s" : ""} depuis la console, qui reste${many(others) ? "nt" : ""}.` : tr("Une entrée de ton Coffre, avec une valeur."),
      `<div class="mcp-vault-entry">${chosen}<button class="btn xs" type="button" data-act="mcp-vault-pick" data-name="${h(s.name)}">${ico("key", "xs")}${v.entry ? tr("Changer") : tr("Choisir")}</button>
       <input type="hidden" name="vault_entry" value="${v.entry || ""}"><input type="hidden" name="vault_pick" value="0"></div>`, { only: "vault_src:coffre" });
}

/** Choisir l'entrée : les tiennes, avec une valeur (ni une note, ni une entrée qu'on te partage). */
async function pickVaultEntry(name: string, anchor: HTMLElement): Promise<void> {
  const form = serviceForm(name);
  if (!form) return;
  let items: VaultEntry[];
  try {
    items = (await fetchEntries({ view: "tout", limit: 200 })).items.filter((e) => e.mine && e.has_secret && e.kind !== "note");
  } catch (err) {
    toastFailure(err);
    return;
  }
  const current = Number(form.querySelector<HTMLInputElement>('[name="vault_entry"]')?.value || 0);
  const choose = (e: VaultEntry) => {
    const entry = form.querySelector<HTMLInputElement>('[name="vault_entry"]');
    const pick = form.querySelector<HTMLInputElement>('[name="vault_pick"]');
    if (!entry || !pick) return;
    entry.value = String(e.id);
    pick.value = String(Number(pick.value || 0) + 1);  // un choix redonné compte, même la même entrée (une adresse changée)
    const said = form.querySelector<HTMLElement>("[data-vault-name]");
    if (said) said.outerHTML = `<b data-vault-name>${h(e.name)}</b>`;
    const open = form.querySelector<HTMLAnchorElement>("[data-vault-open]");
    if (open) open.href = `#coffre/tout/${e.id}`;
    entry.dispatchEvent(new Event("input", { bubbles: true }));
  };
  openMenu(anchor, items.length
    ? [{ header: tr("Une entrée de ton Coffre") }, ...items.slice(0, 40).map((e): MenuItem => ({
      label: e.name, icon: e.kind === "cle" ? "key" : "user", checked: e.id === current || undefined, action: () => choose(e) }))]
    : [{ html: `<div class="mh">${tr`Ton Coffre n'a aucune entrée avec une valeur : ranges-en une d'abord.`}</div>` }]);
}

function ficheView(name: string, host: Host): string {
  const s = list().find((x) => x.name === name);
  if (!s) {
    const shared = received().find((x) => x.name === name);
    if (shared) return receivedFiche(shared);
    return `<div class="set-page">${backLink(TAB, tr("Services MCP"))}<div class="empty">${ico("server")}<b>${tr`Service introuvable`}</b><p>${tr`Il n'est pas parmi les tiens, ni parmi ceux qu'on te partage.`}</p></div></div>`;
  }
  const [cls, state] = stateWords(s.state);
  const active = host.sub("mcp", "service");
  const sub = (id: string) => ({ sub: id, hidden: active !== id });
  const problem = s.state === "erreur" || s.state === "panne" || s.state === "incomplet";
  const service = section(
    tr("Le service"),
    row(tr("À quoi il lui sert"), tr("Ce qu'elle lit pour savoir quand s'en servir."), text("purpose", s.purpose, `maxlength="${MCP_LIMITS.purpose}"`)) +
      row(tr("Quand y penser"), tr("Facultatif : quand elle devrait y penser d'elle-même."), area("when_to_use", s.when_to_use, 2, `maxlength="${MCP_LIMITS.purpose}"`)) +
      row(tr("Adresse"), tr("L'adresse MCP « streamable HTTP » du service, en https."), text("url", s.url, `class="mono" spellcheck="false" maxlength="${MCP_LIMITS.url}"`)) +
      row(tr("En-têtes secrets"), s.headers ? tr("Gardés, jamais réaffichés : laisse vide pour ne pas les changer. Une adresse qui mène à un autre serveur les redemande : ils ne le suivent pas.") : tr("Un par ligne (Authorization: Bearer …), s'il en demande."), area("secret_headers", "", 2, `class="mono" spellcheck="false" maxlength="${MCP_LIMITS.headers}" placeholder="${s.headers ? tr("gardés — vide : inchangés") : tr("Authorization: Bearer …")}"`)) +
      (s.headers ? row(tr("Retirer ses en-têtes"), tr("Coché : ils sont effacés à l'enregistrement, rien ne partira plus."), toggle("clear_headers", false)) : "") +
      (s.vault ? vaultRows(s) : "") +
      row(tr("Actif"), tr("Décoché : plus joint ni offert ; ses réglages restent."), toggle("enabled", s.enabled)) +
      row(tr("Retirer ce service"), tr("Il n'est plus joint ni offert ; ce qu'elle y a lu reste dans sa vie."), `<button class="btn sm danger" type="button" data-act="mcp-remove" data-name="${h(s.name)}">${ico("trash", "sm")}${tr`Retirer`}</button>`),
    sub("service"),
  );
  return `<form class="set-page" data-form="mcp" data-name="${h(s.name)}" autocomplete="off">${backLink(TAB, tr("Services MCP"))}
    <div class="fiche-head"><span class="acc-ico c0">${ico("server")}</span><div class="grow"><h2>${h(s.name)}</h2><p class="muted mono small">${h(s.url)}</p></div><span class="tag ${cls}">${h(state)}</span></div>
    ${problem && s.detail ? `<div class="rd-block">${ico("alert", "sm")}${h(s.detail)}</div>` : ""}
    ${subTabs("mcp", SUBS, active)}${service}
    ${section(tr("Ses outils"), toolsTable(s), { ...sub("outils"), single: true })}
    ${section(tr("Accès"), accessTable(s), { ...sub("acces"), single: true })}</form>`;
}

// ── Les gestes ───────────────────────────────────────────────────────

/** La fiche de ce service, si elle est à l'écran. */
function serviceForm(name: string): HTMLElement | null {
  return document.querySelector<HTMLElement>(`[data-form="mcp"][data-name="${CSS.escape(name)}"]`);
}

async function test(name: string, host: Host): Promise<void> {
  toast(tr("Essai du service…"), { ico: "refresh", duration: 1600 });
  try {
    const got = await testService(name);
    toast(got.message || (got.ok ? tr("Il répond.") : tr("Il ne répond pas.")), { ico: got.ok ? "check" : "alert", duration: 5200 });
  } catch (err) {
    toastFailure(err);
  }
  await host.reload(store.services, store.rights);
}

async function remove(name: string, host: Host): Promise<void> {
  const yes = await confirmModal({
    title: tr("Retirer ce service"),
    text: tr`Retirer « ${name} » ? Il ne sera plus joint ni offert, à toi comme à qui tu l'as partagé ; ce qu'elle y a lu reste dans sa vie.`,
    ok: tr("Retirer"),
    danger: true,
  });
  if (!yes) return;
  try {
    const done = await removeService(name);
    toast(done.message || tr("Service retiré."), { ico: "trash" });
    host.go(TAB);
    await host.reload(store.services, store.shares, store.rights);
  } catch (err) {
    toastFailure(err);
  }
}

function plugModal(host: Host): void {
  const el = openModal({
    title: tr("Brancher un service MCP"),
    size: "wide",
    body: `<form class="set-grid" data-plug autocomplete="off">
      ${row(tr("Son nom"), tr("Court : des minuscules, chiffres et _ (il entre dans le nom de ses outils)."), text("name", "", `class="mono" placeholder="${tr`agenda_club`}" spellcheck="false" maxlength="24"`))}
      ${row(tr("À quoi il lui sert"), tr("Elle le lit pour savoir quand s'en servir."), text("purpose", "", `placeholder="${tr`Les sorties et les inscriptions de l'association`}" maxlength="${MCP_LIMITS.purpose}"`))}
      ${row(tr("Adresse"), tr("Un serveur MCP distant, en https (« streamable HTTP »)."), text("url", "", `class="mono" placeholder="${tr`https://…/mcp`}" spellcheck="false" maxlength="${MCP_LIMITS.url}"`))}
      ${row(tr("En-têtes secrets"), tr("Facultatif : un par ligne, gardés scellés, jamais réaffichés."), area("headers", "", 2, `class="mono" placeholder="${tr`Authorization: Bearer …`}" spellcheck="false" maxlength="${MCP_LIMITS.headers}"`))}
      ${row(tr("Quand y penser"), tr("Facultatif."), text("when_to_use", "", `maxlength="${MCP_LIMITS.purpose}"`))}</form>
      <div class="info-line small">${ico("info", "sm")}<span>${tr`Il sera à toi : une seule ligne d'accès, la tienne. Ses outils arrivent coupés : tu les choisis un par un. Pour qu'un autre s'en serve, partage-le.`}</span></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-ok>${ico("plug", "sm")}${tr`Brancher et tester`}</button>`,
  });
  const form = el.querySelector<HTMLFormElement>("[data-plug]")!;
  const ok = el.querySelector<HTMLButtonElement>("[data-ok]")!;
  const nonce = newNonce();
  const submit = async () => {
    const v = readForm(form);
    const name = String(v.name ?? "").trim().toLowerCase();
    const url = String(v.url ?? "").trim();
    const errors: Record<string, string> = {};
    const bad = serviceNameProblem(name);
    if (bad) errors.name = bad;
    const badUrl = urlProblem(url);
    if (badUrl) errors.url = badUrl;
    if (Object.keys(errors).length) {
      showFieldErrors(form, errors);
      return;
    }
    ok.disabled = true;
    try {
      const done = await plugService({ name, url, purpose: String(v.purpose ?? "").trim(), headers: String(v.headers ?? ""), when_to_use: String(v.when_to_use ?? "") }, nonce);
      closeModal(el);
      const tested = await testService(done.name).catch((err: unknown) => ({ ok: false, message: failureText(err) }));
      toast(tested.ok ? `${done.message} ${tested.message}` : tr`Branché, mais il ne répond pas encore : ${tested.message}`, { ico: tested.ok ? "check" : "alert", duration: 5200 });
      host.setSub("mcp", "outils");
      host.go(`${TAB}/${encodeURIComponent(done.name)}`);
      await host.reload(store.services, store.rights);
    } catch (err) {
      ok.disabled = false;
      showRefusal(form, err);
    }
  };
  ok.addEventListener("click", () => void submit());
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    void submit();
  });
}

/** Ce qui part au serveur : les choix d'outils d'un côté, les réglages du service de l'autre. */
export function splitChanges(changes: Record<string, FormValue>): { choices: Record<string, ToolChoice>; values: Partial<ServiceValues> } {
  const choices: Record<string, ToolChoice> = {};
  const values: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(changes)) {
    if ((VAULT_FIELDS as readonly string[]).includes(k)) continue;  // `vaultChange` les réunit en `vault`
    if (k.startsWith(TOOL)) {
      if (v === "non" || v === "lecture" || v === "action") choices[k.slice(TOOL.length)] = v;
    } else if (k === "secret_headers" && !v) continue;
    else values[k] = v;
  }
  return { choices, values: values as Partial<ServiceValues> };
}

export const mcpPage: Page = {
  id: "mcp",
  needs: () => [store.services],
  view(item, host) {
    return item ? ficheView(item, host) : listView();
  },
  actions(item) {
    if (item && list().some((s) => s.name === item)) {
      return `<button class="btn" type="button" data-act="mcp-test" data-name="${h(item)}">${ico("refresh", "sm")}<span class="lbl">${tr`Tester`}</span></button>`;
    }
    return `<button class="btn primary" type="button" data-act="mcp-plug">${ico("plus", "sm")}<span class="lbl">${tr`Brancher un service`}</span></button>`;
  },
  act(name, el, item, host) {
    const service = el.dataset.name ?? item ?? "";
    if (name === "mcp-plug") plugModal(host);
    // un service dont on vient de changer l'adresse se teste à sa nouvelle adresse : enregistrée d'abord
    else if (name === "mcp-test") void (async () => {
      if (await savedFirst(serviceForm(service), host.bar)) await test(service, host);
    })();
    else if (name === "mcp-remove") void remove(service, host);
    else if (name === "mcp-share") void openShareModal(host, { kind: "mcp", key: service });
    else if (name === "mcp-vault-pick") void pickVaultEntry(service, el);
  },
  async save(form, changes, all, item, host) {
    const name = form.dataset.name ?? item ?? "";
    const { choices, values } = splitChanges(changes);
    // une adresse qui mène ailleurs : ses en-têtes gardés se redonnent ou se retirent, ce qu'il prend dans le coffre se
    // choisit de nouveau (le serveur refuserait sinon)
    const before = list().find((x) => x.name === name);
    const retype = before ? { ...headersToRetype(changes, before.headers, before.url), ...vaultToRetype(changes, before.vault, before.url) } : {};
    const vault = before ? vaultChange(before.vault, changes, all) : null;
    if (vault && "errors" in vault) {
      const rest = showFieldErrors(form, vault.errors);
      toast(rest.length ? clauses(rest) : tr("Ce qu'il prend dans ton Coffre n'est pas complet."), { ico: "alert", duration: 5200 });
      return false;
    }
    if (vault) values.vault = vault.vault;
    if (Object.keys(retype).length) {
      const rest = showFieldErrors(form, retype);
      toast(rest.length ? tr`L'adresse a changé : ${clauses(rest)}` : tr("L'adresse a changé : redonne ses en-têtes secrets, ou retire-les (ils ne partent pas vers un autre serveur)."), { ico: "alert", duration: 5200 });
      return false;
    }
    try {
      const said: string[] = [];
      if (Object.keys(values).length) said.push((await saveService(name, values)).message);
      if (Object.keys(choices).length) said.push((await chooseTools(name, choices)).message);
      toast(said.filter(Boolean).join(" ") || tr("Enregistré."), { ico: "check" });
      await host.reload(store.services, store.rights);
      return true;
    } catch (err) {
      showRefusal(form, err);
      return false;
    }
  },
  search() {
    return [...list(), ...received()].map((s) => ({ group: tr("Paramètres"), title: tr`Service « ${s.name} »`, sub: s.purpose, icon: "server" as const, route: `${TAB}/${encodeURIComponent(s.name)}` }));
  },
};
