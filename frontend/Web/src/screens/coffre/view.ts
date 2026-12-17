/**
 * Le rendu du Coffre, celui de la maquette validée (`maquette/ecrans/coffre.js`, `coffre.css`), nourri par l'API par
 * personne (`protocole-moi/coffre.md`, § 16) : la colonne des catégories, la liste, la fiche d'une entrée et ses
 * onglets Fiche · Partages · Historique. Pur : des chaînes HTML, tout texte venu du serveur échappé par `h()`.
 *
 * Aucune valeur n'arrive ici par une lecture : une valeur révélée vient de `Shown` (ce que l'écran a ouvert par un
 * `POST`, le temps de la montrer), un code 2FA de `Codes`. Ce que l'API ne permet pas (`can`) ne s'offre pas.
 */
import { many, quoted, tr, trc } from "../../lang/tr";
import type {
  EntriesPage,
  EntryShares,
  HistoryFilter,
  HistoryLine,
  HistoryPage,
  VaultCardSheet,
  VaultCategory,
  VaultEntry,
  VaultRecipient,
  VaultSheet,
  VaultSummary,
} from "../../api/vault";
import { mikaAvatar } from "../../mika/face";
import { h, initials } from "../../shell/dom";
import { ico, type IconName } from "../../shell/icons";
import { errorBlock, loadingBlock, personAvatar } from "../../shared/kit";
import { ofName } from "../../shared/names";
import { firstName } from "../../shared/people";
import {
  categoryOfFilter,
  codeWords,
  coffreHash,
  colorOf,
  ENTRY_ICONS,
  entryIconOf,
  expiresWords,
  HEALTH,
  healthOf,
  HISTORY_FILTERS,
  historyText,
  historyWhen,
  iconOf,
  keptWords,
  levelOf,
  LEVELS,
  OUTCOMES,
  shortDate,
  since,
  STRENGTH,
  viaWords,
  whoWords,
  type CoffreRoute,
  type Filter,
  type Tab,
} from "./words";

/** Ce que la fiche montre d'une valeur : révélée (sa valeur), ou rien. */
export type ShownOf = (part: string) => string | undefined;
/** Le code 2FA montré, ou `null`. */
export type CodeOf = () => { code: string; remaining: number; period: number } | null;

// ── Les petites pièces ────────────────────────────────────────────────

/** Le rond d'une entrée : la couleur de sa catégorie (une entrée d'un autre : l'ardoise), l'icône qu'on lui a choisie
 *  (ADR 0330), sinon ses initiales ou l'icône de sa sorte. */
export function entryAvatar(x: Pick<VaultEntry, "kind" | "name" | "category_color" | "mine" | "icon">, size = ""): string {
  const color = x.mine ? colorOf(x.category_color) : "ardoise";
  const icon = entryIconOf(x.icon);
  // ses initiales, des lettres et des chiffres seulement : « GitHub (copie) » fait GC, jamais « G( »
  const inside = icon ? ico(icon, "sm") : x.kind === "note" ? ico("file", "sm") : x.kind === "cle" ? ico("key", "sm") : x.kind === "ssh" ? ico("terminal", "sm") : h(initials(x.name.replace(/[^\p{L}\p{N}]+/gu, " ")).slice(0, 2));
  return `<span class="cf-av${size ? ` ${size}` : ""}" style="--c:var(--cf-${colorOf(color)})">${inside}</span>`;
}

/** Le choix de l'icône d'une entrée : « Aucune » (ses initiales), puis le jeu par thème, dans la couleur de sa
 *  catégorie ; `chosen` : celle qu'elle a. */
export function iconPicker(x: Pick<VaultEntry, "kind" | "name" | "category_color" | "mine">, chosen: string): string {
  const color = x.mine ? colorOf(x.category_color) : "ardoise";
  const current = entryIconOf(chosen);
  return `<div class="cf-icones" style="--c:var(--cf-${color})" data-cf-icones>
    <button type="button" class="cf-ico-sans${current ? "" : " on"}" data-pick-ico="" title="${tr`Aucune : ses initiales`}" aria-pressed="${!current}">${entryAvatar({ ...x, icon: "" })}<span>${tr`Aucune`}</span></button>
    ${ENTRY_ICONS.map(([group, list]) => `<div class="cf-ico-g"><span class="cf-ico-gl">${h(group)}</span><div class="cf-ico-grille" role="group" aria-label="${h(group)}">${list.map(([name, words]) =>
      `<button type="button" class="${name === current ? "on" : ""}" data-pick-ico="${name}" title="${h(words)}" aria-label="${h(words)}" aria-pressed="${name === current}">${ico(name)}</button>`).join("")}</div></div>`).join("")}</div>`;
}

function levelMark(code: string): string {
  const l = levelOf(code);
  return `<span class="cf-niv n-${l.code}" title="${tr`Mika : ${h(l.label)}`}">${ico(l.icon, "xs")}</span>`;
}

function categoryDot(c: Pick<VaultCategory, "icon" | "color">, size = ""): string {
  return `<span class="cf-dot${size ? ` ${size}` : ""}" style="--c:var(--cf-${colorOf(c.color)})">${size === "sm" ? "" : ico(iconOf(c.icon), size === "lg" ? "sm" : "xs")}</span>`;
}

/** Une valeur révélée, ses chiffres et ses symboles teintés (comme la maquette). */
export function colored(value: string): string {
  return [...value].map((ch) => (/\d/.test(ch) ? `<i class="d">${h(ch)}</i>` : /[^\p{L}\d]/u.test(ch) ? `<i class="s">${h(ch)}</i>` : h(ch))).join("");
}

/** Des points à la place d'une valeur (10 à 16, sans rien dire de sa longueur réelle). */
export const DOTS = "••••••••••••";

/** Ce qu'une entrée est, sous son nom : l'identifiant, « Clé d'API · son site », « Note sécurisée ». */
export function subtitle(x: Pick<VaultEntry, "kind" | "login" | "sites" | "card">): string {
  if (x.card?.code) return tr("Code 2FA");
  if (x.kind === "note") return tr("Note sécurisée");
  if (x.kind === "cle") return tr`Clé d'API${x.sites[0] ? ` · ${x.sites[0]}` : ""}`;
  if (x.kind === "ssh") return tr`Clé SSH${x.login ? ` · ${x.login}` : ""}`;
  return x.login;
}

/** À qui elle est partagée, en court : « Léa, Julien (24 h) ». */
export function sharedWith(shares: EntryShares | null, recipients?: readonly VaultRecipient[]): string {
  if (recipients?.length) return recipients.map((r) => (r.card ? tr`${firstName(r.name)} (carte)` : firstName(r.name))).join(", ");
  if (!shares) return "";
  return [...shares.shares.map((s) => firstName(s.name)), ...shares.cards.map((c) => tr`${firstName(c.name)} (carte)`)].join(", ");
}

// ── La colonne des catégories ─────────────────────────────────────────

export function filterLabel(filter: Filter, summary: VaultSummary | null): string {
  const cat = categoryOfFilter(filter);
  if (cat !== null) return cat === 0 ? tr("Hors catégorie") : summary?.categories.find((c) => c.id === cat)?.name ?? tr("Catégorie");
  return { tout: tr("Tout"), favoris: tr("Favoris"), recus: tr("Partagées avec moi"), partages: tr("Que tu partages"), sante: tr("À revoir") }[filter as string] ?? tr("Tout");
}

export function navMarkup(summary: VaultSummary | null, filter: Filter): string {
  const n = summary?.counts;
  // data-cf-target : où l'on dépose une entrée qu'on glisse (une catégorie, 0 : hors catégorie, « favoris ») ;
  // data-cf-cat : une catégorie qu'on glisse entre les autres pour les ranger (ADR 0330)
  const item = (f: Filter, label: string, icon: string, count: number | undefined, extra = "", attrs = "") =>
    `<a href="${coffreHash(f)}"${filter === f ? ' aria-current="page"' : ""}${attrs}>${icon}<span class="ellipsis">${h(label)}</span>${extra}<span class="cnt">${count ?? ""}</span></a>`;
  const cats = (summary?.categories ?? []).map((c) => {
    const shared = c.shares.length
      ? `<span class="cf-shared" title="${tr`Partagée avec ${h(c.shares.map((s) => firstName(s.name)).join(", "))}`}">${ico("users", "xs")}</span>`
      : "";
    return item(`cat-${c.id}`, c.name, categoryDot(c), c.count, `${shared}${levelMark(c.level)}`, ` data-cf-target="${c.id}" data-cf-cat="${c.id}" draggable="true"`);
  });
  // hors catégorie : toujours une cible ; vide, elle ne se montre que pendant qu'on glisse
  cats.push(item("cat-0", tr("Hors catégorie"), `<span class="cf-dot" style="--c:var(--cf-ardoise)">${ico("folder", "xs")}</span>`, n?.uncategorized || undefined, levelMark("invisible"),
    ` data-cf-target="0"${n?.uncategorized ? "" : ' class="cf-hors"'}`));
  return `<div class="pane-scroll"><nav class="nav-list" aria-label="${tr`Catégories`}">
      ${item("tout", tr("Tout"), ico("key"), n?.all)}${item("favoris", tr("Favoris"), ico("star"), n?.favorites, "", ' data-cf-target="favoris"')}</nav>
    <div class="group-label">${tr`Catégories`}<button class="btn xs icon ghost" type="button" data-cf-cat-new title="${tr`Nouvelle catégorie`}">${ico("plus", "xs")}</button></div>
    <nav class="nav-list" data-cf-cats>${cats.join("")}</nav>
    <div class="group-label">${tr`Partage`}</div>
    <nav class="nav-list">${item("recus", tr("Partagées avec moi"), ico("users"), n?.received)}${item("partages", tr("Que tu partages"), ico("user-plus"), n?.sharing)}</nav>
    <div class="group-label">${tr`Santé`}</div>
    <nav class="nav-list">${item("sante", tr("À revoir"), ico("shield-check"), n?.review)}</nav></div>
    <div class="pane-foot cf-foot">${ico("lock", "sm")}<span>${tr`Chiffré par la clé du serveur. Mika n'en voit jamais une valeur.`}</span></div>
    <div class="pane-foot cf-depot" data-cf-depot aria-live="polite"></div>`;
}

// ── Glisser une entrée (ADR 0330) ─────────────────────────────────────

/** Où l'on dépose une entrée : une catégorie (0 : hors catégorie), ou les favoris. */
export type DropTarget = number | "favoris";

export function dropTargetOf(raw: string | undefined): DropTarget | null {
  if (raw === "favoris") return "favoris";
  return raw !== undefined && /^\d+$/.test(raw) ? Number(raw) : null;
}

/** Le nom d'une cible, en mots. */
export function targetName(target: DropTarget, summary: VaultSummary | null): string {
  if (target === "favoris") return tr("Favoris");
  return target === 0 ? tr("Hors catégorie") : summary?.categories.find((c) => c.id === target)?.name ?? tr("Catégorie");
}

/** Rien ne change à la déposer là : sa catégorie, ou les favoris d'une entrée qui y est. */
export function dropIsIdle(x: Pick<VaultEntry, "category" | "favorite">, target: DropTarget): boolean {
  return target === "favoris" ? x.favorite : target === x.category;
}

const lineOf = (cls: string, icon: IconName, html: string) => `<span${cls ? ` class="${cls}"` : ""}>${ico(icon, "xs")}<span>${html}</span></span>`;

/**
 * Ce que dit le pied de la colonne pendant qu'on glisse : rien de visé, ou ce que la déposer sur `target` change — ce
 * que Mika en fera (son niveau à elle reste ; sinon celui de la catégorie, invisible hors catégorie), qui la verra et qui
 * ne la verra plus (les partages des deux catégories). `direct` : à qui elle est partagée directement (ils la gardent),
 * `null` si on ne le sait pas encore.
 */
export function dropWords(x: Pick<VaultEntry, "name" | "category" | "favorite" | "level_own">, target: DropTarget | null, summary: VaultSummary | null,
  direct: readonly string[] | null): string {
  if (target === null) return `<b>${tr`Dépose-la sur une catégorie`}</b>${lineOf("", "info", tr("Ou sur Favoris. Échap pour annuler."))}`;
  if (target === "favoris") {
    return x.favorite ? `<b>${tr`Déjà dans tes favoris.`}</b>` : `<b>${tr`Mettre « ${h(x.name)} » en favori`}</b>${lineOf("", "star", tr("Sa catégorie ne change pas."))}`;
  }
  if (target === x.category) return `<b>${tr`Elle y est déjà.`}</b>`;
  const cat = (id: number) => (id ? summary?.categories.find((c) => c.id === id) ?? null : null);
  const before = cat(x.category);
  const after = cat(target);
  const levelOfCat = (c: VaultCategory | null) => (c ? c.level : "invisible");
  const lines: string[] = [];
  if (x.level_own) {
    const l = levelOf(x.level_own);
    lines.push(lineOf("", "sparkle", `${tr`Mika : garde son niveau à elle, <b class="cf-niv-txt n-${l.code}">${h(l.label)}</b>`}`));
  } else {
    const was = levelOf(levelOfCat(before));
    const will = levelOf(levelOfCat(after));
    lines.push(was.code === will.code
      ? lineOf("", "sparkle", `${tr`Mika : toujours <b class="cf-niv-txt n-${will.code}">${h(will.label)}</b>`}`)
      : lineOf("cf-dep-mika", "sparkle", `${tr`Mika :`} <s>${h(was.label)}</s> → <b class="cf-niv-txt n-${will.code}">${h(will.label)}</b>`));
  }
  const keep = new Set(direct ?? []);
  const sharedBefore = new Set((before?.shares ?? []).map((s) => s.person));
  const sharedAfter = new Set((after?.shares ?? []).map((s) => s.person));
  for (const s of after?.shares ?? []) {
    if (!sharedBefore.has(s.person) && !keep.has(s.person)) lines.push(lineOf("cf-dep-plus", "user-plus", tr`${h(firstName(s.name))} la verra (${s.level === "modifier" ? tr("Modifier") : tr("Utiliser")})`));
  }
  for (const s of before?.shares ?? []) {
    if (!sharedAfter.has(s.person) && !keep.has(s.person)) lines.push(lineOf("cf-dep-moins", "x", tr`${h(firstName(s.name))} ne la verra plus`));
  }
  return `<b>${tr`Ranger « ${h(x.name)} » dans « ${h(targetName(target, summary))} »`}</b>${lines.join("")}`;
}

// ── La liste ──────────────────────────────────────────────────────────

export interface ListView {
  summary: VaultSummary | null;
  route: CoffreRoute;
  page: EntriesPage | null;
  items: VaultEntry[];
  /** L'entrée ouverte (sa clé de route : un numéro, ou `c<n>`). */
  selected: string | null;
  loading: boolean;
  error: unknown;
  q: string;
  now: number;
}

/** La clé de route d'une entrée de la liste : son numéro, ou la référence de la carte qui te la tend. */
export function rowKey(x: Pick<VaultEntry, "id" | "card">): string {
  return x.card ? x.card.ref : String(x.id);
}

/** La tête de la liste (dessinée une fois : la saisie reste) : le menu des vues, la recherche, le tri. */
export function listHead(v: Pick<ListView, "summary" | "route" | "q">): string {
  return `<div class="pane-head">
      <button class="btn sm cf-filtres" type="button" data-cf-filters>${ico("menu", "sm")}<span data-cf-filter-label>${h(filterLabel(v.route.filter, v.summary))}</span>${ico("chev-down", "xs")}</button>
      <label class="search grow">${ico("search", "sm")}<input type="search" placeholder="${tr`Un nom, un site, un identifiant…`}" data-cf-q value="${h(v.q)}" maxlength="120" autocomplete="off" aria-label="${tr`Chercher dans le coffre`}"></label>
      <button class="btn icon ghost sm" type="button" data-cf-sort title="${tr`Trier`}">${ico("sort", "sm")}</button></div>`;
}

/** Ce que dit l'écran quand ce transport ne porte aucune valeur (http hors du réseau local) : avant qu'on essaie. */
export const INSECURE_SAID = tr("Connexion non chiffrée : révéler, copier, le code 2FA, créer ou changer un mot de passe et "
  + "importer sont coupés ici. Ouvre ton serveur par son adresse en https, ou depuis ton réseau local.");

/** Le bandeau du transport : seulement quand le serveur dit que celui-ci ne porte aucune valeur. */
export function insecureStrip(summary: VaultSummary | null): string {
  return summary?.secure === false
    ? `<div class="cf-alerte warn cf-insecure" role="status">${ico("lock", "sm")}<span>${h(INSECURE_SAID)}</span></div>`
    : "";
}

/** Le bandeau d'une catégorie : ce que Mika fait de ses entrées, avec qui elle est partagée, « Régler ». */
export function listStrip(v: Pick<ListView, "summary" | "route">): string {
  return insecureStrip(v.summary) + categoryStrip(v);
}

function categoryStrip(v: Pick<ListView, "summary" | "route">): string {
  const id = categoryOfFilter(v.route.filter);
  if (id === null) return "";
  if (id === 0) {
    return `<div class="cf-strip"><span class="cf-dot lg" style="--c:var(--cf-ardoise)">${ico("folder", "sm")}</span>
      <div class="grow"><b>${tr`Hors catégorie`}</b><span class="small muted">${tr`Mika :`} <span class="cf-niv-txt n-invisible">${h(levelOf("invisible").label)}</span>${tr`, sauf leur propre niveau`}</span></div></div>`;
  }
  const c = v.summary?.categories.find((x) => x.id === id);
  if (!c) return "";
  const l = levelOf(c.level);
  return `<div class="cf-strip">${categoryDot(c, "lg")}
    <div class="grow"><b>${h(c.name)}</b><span class="small muted">${tr`Mika :`} <span class="cf-niv-txt n-${l.code}">${h(l.label)}</span>${c.shares.length ? tr` · partagée avec ${h(c.shares.map((s) => firstName(s.name)).join(", "))}` : ""}</span></div>
    <button class="btn xs" type="button" data-cf-cat-set="${c.id}">${ico("settings", "xs")}${tr`Régler`}</button></div>`;
}

export function rowMarkup(x: VaultEntry, route: CoffreRoute, selected: string | null): string {
  const flags = healthOf(x.health);
  const key = rowKey(x);
  const snippet = route.filter === "sante"
    ? flags.map((k) => HEALTH[k][0]).join(" · ")
    : `${subtitle(x)}${!x.mine && x.owner_name ? ` · ${ofName(firstName(x.owner_name))}` : ""}${x.card ? ` · ${x.card.code ? tr("carte du code") : trc("accès limité", "carte")}` : ""}`;
  const marks = [
    flags.length ? `<span class="cf-warn" title="${h(flags.map((k) => HEALTH[k][0]).join(", "))}">${ico("alert", "xs")}</span>` : "",
    x.has_totp ? `<span title="${tr`Code 2FA`}">${ico("shield-check", "xs")}</span>` : "",
    x.shared ? `<span title="${h(x.recipients?.length ? tr`Partagée avec ${sharedWith(null, x.recipients)}` : tr("Partagée"))}">${ico("users", "xs")}</span>` : "",
    x.card ? `<span title="${tr`Carte à usage limité`}">${ico("clock", "xs")}</span>` : "",
    x.level !== "connait" ? levelMark(x.level) : "",
  ].join("");
  // la sienne se glisse sur une catégorie (ADR 0330) ; celle d'un autre, non (sa catégorie est à son propriétaire)
  const drag = x.mine && !x.card ? ` draggable="true" data-cf-drag="${x.id}"` : ' draggable="false"';
  return `<a class="li cf-li" href="${coffreHash(route.filter, key, route.tab)}" data-cf-row="${h(key)}" aria-selected="${key === selected}"${drag}>${entryAvatar(x)}
    <span class="li-main"><span class="li-top"><span class="li-title">${h(x.name)}</span>${x.favorite ? `<span class="cf-fav">${ico("star", "xs")}</span>` : ""}</span>
    <span class="li-snip">${h(snippet)}</span></span>
    <span class="cf-marks">${marks}</span></a>`;
}

export function listBody(v: ListView): string {
  if (v.error && !v.items.length) return errorBlock(v.error, tr("Impossible de lire ton coffre"));
  if (!v.page) return loadingBlock();
  let body: string;
  if (v.route.filter === "sante") {
    const first = (x: VaultEntry) => healthOf(x.health)[0];
    const groups = (Object.keys(HEALTH) as (keyof typeof HEALTH)[]).map((k) => {
      const g = v.items.filter((x) => first(x) === k);
      return g.length ? `<div class="group-label">${h(HEALTH[k][0])}<span class="cnt">${g.length}</span></div>${g.map((x) => rowMarkup(x, v.route, v.selected)).join("")}` : "";
    }).join("");
    body = `<p class="cf-sante-lede small">${ico("info", "sm")}<span>${tr`Calculé sur le serveur, sans rien envoyer dehors. ${v.page.total} entrée${many(v.page.total) ? "s" : ""} à revoir.`}</span></p>${groups}`;
    if (!v.items.length) body += `<div class="empty">${ico("shield-check")}<b>${tr`Rien à revoir`}</b><p>${tr`Aucun mot de passe faible, réutilisé ou ancien.`}</p></div>`;
  } else if (v.items.length) {
    body = v.items.map((x) => rowMarkup(x, v.route, v.selected)).join("");
  } else {
    const empty = v.q
      ? tr`Aucune entrée ne correspond à « ${h(v.q)} ».`
      : v.route.filter === "recus" ? tr("Personne ne te partage d'entrée pour l'instant.")
        : v.route.filter === "partages" ? tr("Tu ne partages aucune entrée.") : tr("Cette vue est vide.");
    body = `<div class="empty">${ico("search")}<b>${tr`Rien ici`}</b><p>${empty}</p></div>`;
  }
  if (v.page.more) body += `<div class="cf-more"><button class="btn sm" type="button" data-cf-more-items${v.loading ? " disabled" : ""}>${v.loading ? tr("Lecture…") : tr`Afficher les suivantes (${v.page.total - v.items.length})`}</button></div>`;
  return body;
}

// ── La fiche ──────────────────────────────────────────────────────────

/** Un site de l'entrée : un lien qui s'ouvre dans un autre onglet, sans référent ; `*.edf.fr` n'est qu'un motif. */
export function siteChip(site: string): string {
  const host = site.replace(/^\*\./, "");
  if (site.startsWith("*.") || !/^[a-z0-9.-]+(:\d+)?$/i.test(host)) return `<span class="cf-site">${ico("globe", "xs")}${h(site)}</span>`;
  return `<a class="cf-site" href="https://${h(host)}" target="_blank" rel="noopener noreferrer">${ico("globe", "xs")}${h(site)}</a>`;
}

const rowOf = (label: string, value: string, act = "", cls = "") =>
  `<div class="cf-row${cls ? ` ${cls}` : ""}"><span class="cf-lab">${h(label)}</span><span class="cf-val">${value}</span><span class="cf-act">${act}</span></div>`;

const copyBtn = (what: string, label: string) =>
  `<button class="btn xs icon ghost" type="button" data-cf-copy="${h(what)}" title="${tr`Copier ${h(label)}`}" aria-label="${tr`Copier ${h(label)}`}">${ico("copy", "xs")}</button>`;

const revealBtn = (part: string, shown: boolean, label = "") =>
  `<button class="btn xs icon ghost" type="button" data-cf-reveal="${h(part)}" title="${shown ? tr("Masquer") : tr`Révéler${label ? ` ${label}` : ""} (30 s)`}" aria-label="${shown ? tr("Masquer") : tr("Révéler")}">${ico(shown ? "eye-off" : "eye", "xs")}</button>`;

export interface SheetView {
  route: CoffreRoute;
  entry: VaultSheet | VaultCardSheet;
  /** Ses partages (la tienne, partagée) : les noms de l'étiquette « Partagée avec… ». */
  shares: EntryShares | null;
  shown: ShownOf;
  code: CodeOf;
  hideAfter: number;
  now: number;
  /** Une clé SSH : les comptes des machines qui s'en servent (Paramètres › Serveurs les dit) ; `null` : pas encore
   *  lus. */
  sshUse?: ReadonlyArray<{ machine: { id: number; name: string }; account: { id: number; user: string } }> | null;
}

/** Une clé SSH (ADR 0332) : sa clé publique et son empreinte, à copier ; sa clé privée reste scellée — ni ce navigateur
 *  ni Mika ne la voient, l'écran ne l'offre jamais —, et les machines qui s'en servent. */
function sshRows(x: VaultSheet | VaultCardSheet, use: SheetView["sshUse"]): string[] {
  const k = x.ssh;
  if (!k) return [];
  const machines = use === undefined || use === null
    ? '<span class="muted small">…</span>'
    : use.length ? use.map((u) => `<a class="cf-site" href="#serveurs/machines/${u.machine.id}/acces">${ico("server", "xs")}${h(u.machine.name)} · ${h(u.account.user)}</a>`).join("")
      : `<span class="muted small">${tr`aucune encore : pose sa clé publique sur une machine, puis déclare son compte dans Serveurs`}</span>`;
  return [
    rowOf(tr("Clé publique"), `<code class="sv-pub-inline">${h(k.public_key)}</code>`, `<button class="btn xs" type="button" data-cf-copy="ssh-pub">${ico("copy", "xs")}${tr`Copier`}</button>`, "haut"),
    rowOf(tr("Empreinte"), `<span class="mono">${h(k.fingerprint)}</span>`, copyBtn("ssh-fp", tr("l'empreinte"))),
    rowOf(tr("Clé privée"), `<span class="sv-scelle">${ico("lock", "xs")}${tr`scellée · ne sort jamais du serveur, ni vers ton navigateur ni vers Mika`}</span>`),
    rowOf(tr("Phrase de passe"), k.has_passphrase ? `<span class="sv-scelle">${ico("lock", "xs")}${tr`scellée avec la clé`}</span>` : `<span class="muted small">${tr`aucune : la clé ne quitte pas le serveur`}</span>`),
    rowOf(tr("Machines"), machines),
  ];
}

/** La sorte d'une clé SSH, en mots : « Ed25519 », « RSA », « ECDSA ». */
export function sshTypeWords(type: string): string {
  if (type === "ssh-ed25519") return tr("Ed25519");
  if (type === "ssh-rsa") return "RSA";
  if (type.startsWith("ecdsa-")) return "ECDSA";
  return type;
}

function isCard(x: VaultSheet | VaultCardSheet): x is VaultCardSheet {
  return x.access === "carte";
}

function tags(v: SheetView): string {
  const x = v.entry;
  const out: string[] = [];
  if (!x.mine) {
    const who = firstName(x.owner_name) || tr("quelqu'un");
    if (x.card) out.push(`<span class="tag warn">${ico("clock", "xs")}${h(x.card.code ? tr`Carte du code 2FA ${ofName(who)}` : trc("accès limité", "Carte {0}", ofName(who)))} · ${h(expiresWords(x.card.expires, v.now))}</span>`);
    else out.push(`<span class="tag accent">${ico("users", "xs")}${h(ofName(who))} · ${x.access === "modifier" ? tr("Modifier") : tr("Utiliser")}</span>`);
  }
  if (x.mine && x.shared) {
    const names = sharedWith(v.shares, "recipients" in x ? x.recipients : undefined);
    out.push(`<a class="tag accent" href="${coffreHash(v.route.filter, rowKey(x), "partages")}">${ico("users", "xs")}${names ? tr`Partagée avec ${h(names)}` : tr("Partagée")}</a>`);
  }
  if (x.has_totp) out.push(`<span class="tag">${ico("shield-check", "xs")}${tr`2FA`}</span>`);
  for (const k of healthOf(x.health)) out.push(`<span class="tag ${HEALTH[k][1]}">${h(HEALTH[k][0])}</span>`);
  return out.join("");
}

function alerts(x: VaultSheet | VaultCardSheet): string {
  if (!x.mine) return "";
  const flags = healthOf(x.health);
  const value = flags.filter((k) => k === "faible" || k === "reutilise" || k === "ancien");
  const say = (k: keyof typeof HEALTH) => {
    const also = k === "reutilise" && "reused_with" in x && x.reused_with.length
      ? tr` Aussi : ${x.reused_with.map((r) => `<a href="${coffreHash("tout", r.id)}">« ${h(r.name)} »</a>`).join(", ")}.`
      : "";
    return `<span><b>${h(HEALTH[k][0])}.</b> ${h(HEALTH[k][2])}${also}</span>`;
  };
  let out = "";
  if (value.length) {
    out += `<div class="cf-alerte ${value.includes("faible") ? "danger" : "warn"}">${ico("alert", "sm")}<span class="grow cf-alerte-l">${value.map(say).join("")}</span>
      ${"can" in x && x.can.edit ? `<button class="btn xs" type="button" data-cf-edit="generate">${tr`Changer le mot de passe`}</button>` : ""}</div>`;
  }
  if (flags.includes("2fa")) {
    out += `<div class="cf-alerte info">${ico("shield-check", "sm")}<span class="grow">${say("2fa")}</span>
      ${"can" in x && x.can.edit ? `<button class="btn xs" type="button" data-cf-edit="totp">${tr`Ajouter le code 2FA`}</button>` : ""}</div>`;
  }
  if (flags.includes("doublon") && x.twin) {
    out += `<div class="cf-alerte warn">${ico("copy", "sm")}<span class="grow">${tr`<b>Doublon.</b> Un import l'a laissée : <a href="${coffreHash("tout", x.twin.id)}">« ${h(x.twin.name)} »</a> était déjà dans ton coffre.`}</span>
      <button class="btn xs" type="button" data-cf-twin-keep>${tr`Garder les deux`}</button></div>`;
  }
  return out;
}

function mikaBlock(x: VaultSheet | VaultCardSheet): string {
  const l = levelOf(x.level);
  if (!x.mine) {
    const who = firstName(x.owner_name) || tr("Son propriétaire");
    return `<section class="cf-mika"><h4 class="cf-h4">${ico("sparkle", "sm")}${tr`Pour Mika`}</h4>
      <p class="small">${tr`Réglé par ${h(who)} :`} <span class="cf-niv-txt n-${l.code}">${ico(l.icon, "xs")}${h(l.label)}</span>. ${h(l.says)}</p>
      <p class="small muted">${tr`C'est ${h(who)} qui décide ce que Mika fait de ses entrées, même pour toi.`}</p></section>`;
  }
  const can = "can" in x ? x.can.level : false;
  return `<section class="cf-mika"><h4 class="cf-h4">${ico("sparkle", "sm")}${tr`Pour Mika`}</h4>
    <div class="seg mika cf-seg" data-seg="cf-mika" role="group" aria-label="${tr`Ce que Mika en fait`}">${LEVELS.map((lv) =>
      `<button type="button" data-v="${lv.code}" aria-pressed="${lv.code === l.code}"${can ? "" : " disabled"}>${ico(lv.icon, "xs")}${h(lv.label)}</button>`).join("")}</div>
    <p class="small cf-explique">${h(l.says)}</p>${x.kind === "ssh" ? `<p class="small muted">${tr`Pour se connecter, le serveur s'en sert selon le niveau de Mika sur chaque machine (Serveurs › une machine › Accès).`}</p>` : ""}</section>`;
}

/** Le code 2FA : montré (ses chiffres, l'anneau des secondes), sinon le bouton qui le demande. */
export function codeMarkup(code: ReturnType<CodeOf>, key: string, button = "data-cf-code"): string {
  if (!code) return `<button class="btn xs" type="button" ${button}>${ico("shield-check", "xs")}${tr`Afficher le code`}</button>`;
  const p = Math.max(0, Math.min(1, code.remaining / code.period));
  return `<span class="cf-totp">${h(codeWords(code.code))}</span><span class="cf-ring" data-cf-ring="${h(key)}" style="--p:${p.toFixed(3)}"><b>${code.remaining}</b></span>`;
}

export function sheetMarkup(v: SheetView): string {
  const x = v.entry;
  const can = x.can;
  const card = isCard(x);
  const codeOnly = !!x.card?.code;
  const strength = x.strength ? STRENGTH[x.strength] : null;
  const secretShown = v.shown("secret");
  const rows: string[] = x.kind === "ssh" ? sshRows(x, v.sshUse) : [];
  if (x.kind === "login" && !codeOnly) rows.push(rowOf(tr("Identifiant"), x.login ? `<span class="cf-login">${h(x.login)}</span>` : `<span class="muted small">${tr`aucun`}</span>`, x.login ? copyBtn("login", tr("l'identifiant")) : ""));
  if (x.kind !== "note" && x.kind !== "ssh" && x.has_secret && can.reveal) {
    rows.push(rowOf(x.kind === "cle" ? tr("Clé") : tr("Mot de passe"),
      `<span class="mono cf-secret${secretShown !== undefined ? " on" : ""}">${secretShown !== undefined ? colored(secretShown) : DOTS}</span>`,
      `${revealBtn("secret", secretShown !== undefined)}${copyBtn("secret", x.kind === "cle" ? tr("la clé") : tr("le mot de passe"))}`));
    if (strength || x.changed) {
      const versions = can.versions && x.versions
        ? ` · <button class="lienbtn" type="button" data-cf-versions>${tr`${x.versions} version${many(x.versions) ? "s" : ""} précédente${many(x.versions) ? "s" : ""}`}</button>`
        : "";
      rows.push(`<div class="cf-force">${strength ? `<span class="cf-bar ${strength[1]}"><i style="width:${strength[2]}%"></i></span>` : ""}<span class="small muted">${strength ? `${h(strength[0])} · ` : ""}${tr`changé ${h(since(x.changed, v.now))}${versions}`}</span></div>`);
    }
  }
  if (x.has_totp && can.code) rows.push(rowOf(tr("Code 2FA"), codeMarkup(v.code(), rowKey(x)), copyBtn("code", tr("le code"))));
  if (x.kind !== "note" && x.kind !== "ssh" && !codeOnly) {
    rows.push(rowOf(tr("Sites"), x.sites.length ? x.sites.map(siteChip).join("") : `<span class=\"muted small\">${tr`aucun : elle ne peut l'envoyer nulle part`}</span>`));
  }
  for (const f of x.fields) {
    const part = `field:${f.id}`;
    const shown = f.sealed ? v.shown(part) : f.value;
    rows.push(rowOf(f.name, shown !== undefined ? `<span class="mono">${h(shown)}</span>` : '<span class="mono cf-secret">••••</span>',
      `${f.sealed ? revealBtn(part, shown !== undefined) : ""}${copyBtn(f.sealed ? part : `plain:${f.id}`, f.name)}`));
  }
  if (x.kind === "note" && x.has_secret && can.reveal) {
    rows.push(rowOf(tr("Note"), secretShown !== undefined ? `<span class="cf-note">${h(secretShown)}</span>` : '<span class="mono cf-secret">•••• •••• ••••</span>',
      `${revealBtn("secret", secretShown !== undefined)}${copyBtn("secret", tr("la note"))}`, "haut"));
  }
  if (x.has_notes && can.notes) {
    const notes = v.shown("notes");
    rows.push(rowOf(tr("Notes"), notes !== undefined ? `<span class="cf-note">${h(notes)}</span>` : `<span class="muted small">${tr`scellées · Révéler pour les lire`}</span>`,
      `${revealBtn("notes", notes !== undefined, tr("les notes"))}${notes !== undefined ? copyBtn("notes", tr("les notes")) : ""}`, "haut"));
  }
  const cat = x.mine && x.category ? `<a href="${coffreHash(`cat-${x.category}`)}"><span class="cf-dot sm" style="--c:var(--cf-${colorOf(x.category_color)})"></span>${h(x.category_name)}</a> · ` : "";
  const star = can.favorite
    ? `<button class="btn xs icon ghost cf-star${x.favorite ? " on" : ""}" type="button" data-cf-fav title="${x.favorite ? tr("Retirer des favoris") : tr("Mettre en favori")}" aria-pressed="${x.favorite}">${ico("star", "sm")}</button>`
    : "";
  const more = !card && (can.card || can.move || can.versions || can.delete || can.quit)
    ? `<button class="btn sm icon" type="button" data-cf-plus title="${tr`Plus`}" aria-label="${tr`Plus`}">${ico("more", "sm")}</button>`
    : "";
  const t = tags(v);
  const meta = card
    ? tr`Tendue par ${h(x.owner_name || tr("son propriétaire"))} : tu peux la révéler et la copier jusqu'à son échéance.`
    : x.mine ? tr`Créée le ${h(shortDate(x.created, v.now))} · modifiée le ${h(shortDate(x.updated, v.now))}`
      : tr`À ${h(x.owner_name)} · modifiée le ${h(shortDate(x.updated, v.now))}`;
  // l'icône se change d'un clic sur le grand rond, par qui peut la modifier (ADR 0330)
  const avatar = can.edit && !card
    ? `<button class="cf-av-btn" type="button" data-cf-icon title="${tr`Changer l'icône`}" aria-label="${tr`Changer l'icône`}" aria-haspopup="dialog">${entryAvatar(x, "xl")}<span class="cf-av-pen">${ico("pen", "xs")}</span></button>`
    : entryAvatar(x, "xl");
  return `<div class="cf-fiche">
    <div class="cf-head">${avatar}<div class="grow"><h2><span class="cf-name">${h(x.name)}</span>${star}</h2>
      <p class="text-2 small">${cat}${h(codeOnly ? tr("Code 2FA") : x.kind_label)}${x.kind === "ssh" && x.ssh ? ` · ${h(sshTypeWords(x.ssh.type))}` : ""}</p>
      ${t ? `<div class="row wrap cf-tags">${t}</div>` : ""}</div>
      <div class="cf-head-act">${can.edit && !card ? `<button class="btn sm" type="button" data-cf-edit>${ico("pen", "sm")}${tr`Modifier`}</button>` : ""}${more}</div></div>
    ${alerts(x)}
    <div class="cf-rows">${rows.join("")}</div>
    ${mikaBlock(x)}
    <p class="small muted cf-meta">${meta}</p></div>`;
}

// ── Les onglets ───────────────────────────────────────────────────────

export function tabsMarkup(route: CoffreRoute, x: VaultSheet | VaultCardSheet | null): string {
  const key = route.entry;
  const back = `<a class="btn sm ghost mobile-back" href="${coffreHash(route.filter)}" data-cf-back>${ico("chev-left", "sm")}${tr`Liste`}</a>`;
  if (!key) return `<div class="cf-tabs">${back}</div>`;
  const n: Partial<Record<Tab, number>> = x && "counts" in x ? { partages: x.counts.shares, historique: x.counts.history } : {};
  const tab = (t: Tab, label: string) =>
    `<a href="${coffreHash(route.filter, key, t)}"${route.tab === t ? ' aria-current="page"' : ""}>${h(label)}${n[t] ? `<span class="cnt">${n[t]}</span>` : ""}</a>`;
  const card = x?.access === "carte";
  return `<div class="cf-tabs">${back}<nav class="subtabs">${tab("fiche", tr("Fiche"))}${card ? "" : `${tab("partages", tr("Partages"))}${x?.can.history !== false ? tab("historique", tr("Historique")) : ""}`}</nav></div>`;
}

// ── Partages ──────────────────────────────────────────────────────────

const SHARE_WORDS = { utiliser: tr("Utiliser"), modifier: tr("Modifier") } as const;

export function sharesMarkup(x: VaultSheet, s: EntryShares, now: number, cardHours: number): string {
  if (!s.mine) {
    const owner = s.owner?.name ?? x.owner_name;
    const level = x.access === "modifier" ? "modifier" : "utiliser";
    return `<div class="cf-fiche"><h4 class="cf-h4">${tr`Partagée avec toi`}</h4><ul class="cf-people"><li>${personAvatar(owner, "sm")}<span class="grow"><b>${h(owner)}</b><small>${tr`propriétaire · te la partage`}</small></span>
      <span class="tag accent">${SHARE_WORDS[level]}</span></li></ul>
      <p class="small text-2">${tr`Tu peux ${level === "modifier" ? tr("la révéler, la copier, et changer sa valeur") : tr("la révéler et la copier")}. ${h(firstName(owner))} voit dans son historique quand tu t'en sers.`}</p>
      ${s.received.map((r) => `<div class="row"><button class="btn sm ghost danger" type="button" data-cf-quit="${r.id}">${ico("x", "sm")}${r.category ? tr`Ne plus recevoir la catégorie « ${h(r.category.name)} »` : tr("Ne plus la recevoir")}</button></div>`).join("")}</div>`;
  }
  const lines = s.shares.map((p) => `<li>${personAvatar(p.name, "sm")}<span class="grow"><b>${h(p.name)}</b><small>${p.category ? tr`par la catégorie « ${h(p.category.name)} »` : tr("directement")}</small></span>
      ${p.category
        ? `<span class="tag accent">${SHARE_WORDS[p.level] ?? h(p.level)}</span><button class="btn xs" type="button" data-cf-cat-set="${p.category.id}">${tr`Régler la catégorie`}</button>`
        : `<select class="sm-select" data-cf-share-level="${h(p.person)}" aria-label="${tr`Ce que ${h(p.name)} peut`}"><option value="utiliser"${p.level === "utiliser" ? " selected" : ""}>${tr`Utiliser`}</option><option value="modifier"${p.level === "modifier" ? " selected" : ""}>${tr`Modifier`}</option></select><button class="btn xs ghost danger" type="button" data-cf-unshare="${h(p.person)}">${tr`Retirer`}</button>`}</li>`).join("");
  const cards = s.cards.map((c) => `<li>${personAvatar(c.name, "sm")}<span class="grow"><b>${h(c.name)}</b><small>${c.code ? tr("le code 2FA seul · ") : ""}${tr`tendue le ${h(shortDate(c.created ?? 0, now))}`}</small></span>
      <span class="tag warn">${ico("clock", "xs")}${h(expiresWords(c.expires, now))}</span><button class="btn xs ghost danger" type="button" data-cf-dropcard="${h(c.ref)}">${tr`Retirer`}</button></li>`).join("");
  const links = s.links.map((l) => `<li><span class="cf-qui-srv">${ico(l.kind === "app" ? "apps" : "server", "sm")}</span>
      <span class="grow"><b>${h(l.name)}</b><small>${l.kind === "app" ? tr("app de la Forge") : tr("service MCP")}${l.created ? tr` · acceptée le ${h(shortDate(l.created, now))}` : ""}</small></span><button class="btn xs ghost danger" type="button" data-cf-unlink="${l.id}" data-cf-unlink-name="${h(l.name)}">${tr`Retirer`}</button></li>`).join("");
  return `<div class="cf-fiche"><div class="row"><h4 class="cf-h4 grow">${tr`Partagée avec`}</h4>${x.can.share ? `<button class="btn sm" type="button" data-cf-share>${ico("user-plus", "sm")}${tr`Partager`}</button>` : ""}</div>
    ${lines ? `<ul class="cf-people">${lines}</ul>` : `<p class="small muted">${tr`Personne d'autre que toi.`}</p>`}
    <h4 class="cf-h4">${tr`Cartes à usage limité`}</h4>
    ${cards ? `<ul class="cf-people">${cards}</ul>` : `<p class="small muted">${tr`Aucune en cours.`}</p>`}
    ${links ? `<h4 class="cf-h4">${tr`Apps et services qui s'en servent`}</h4><ul class="cf-people">${links}</ul>` : ""}
    <div class="cf-aide small text-2"><p>${tr`<b>Utiliser</b> : la révéler, la copier, et plus tard la remplir depuis l'extension. <b>Modifier</b> : en plus, changer sa valeur.`}</p>
      <p>${tr`Une <b>carte à usage limité</b> donne l'entrée à quelqu'un pendant ${cardHours} h, sans partage durable : c'est ce que Mika propose quand tu lui demandes de « faire passer » un mot de passe.`}</p>
      <p>${tr`Pour une personne qui l'a en partage, Mika s'en sert au niveau que tu as réglé dans « Pour Mika ».`}</p></div></div>`;
}

// ── Historique ────────────────────────────────────────────────────────

function whoAvatar(line: HistoryLine, me: string): string {
  if (line.who_kind === "elle") return mikaAvatar("sm");
  if (line.who_kind === "service") return `<span class="cf-qui-srv">${ico("server", "sm")}</span>`;
  // toi : ta couleur, celle du menu de ton compte (l'indigo, `shell.ts::paintAccount`)
  if (line.who_kind === "moi") return `<span class="av sm c0" title="${h(me)}">${h(initials(me))}</span>`;
  return personAvatar(line.who_name || line.who, "sm");
}

export function historyLineMarkup(line: HistoryLine, kind: string, me: string, now: number): string {
  const outcome = OUTCOMES[line.outcome];
  const where = viaWords(line);
  return `<li class="${line.who_kind === "elle" ? "her" : ""}"><span class="cf-h-t">${h(historyWhen(line.at, now))}</span>${whoAvatar(line, me)}
    <span class="grow"><b>${h(historyText(line, kind))}</b><small>${h(whoWords(line))}${where ? ` · ${h(where)}` : ""}</small></span>${outcome ? `<span class="tag ${outcome[0]}">${h(outcome[1])}</span>` : ""}</li>`;
}

export function historyMarkup(x: VaultSheet, page: HistoryPage | null, items: readonly HistoryLine[], filter: HistoryFilter, me: string, now: number, error: unknown,
  keptDays?: number): string {
  const seg = `<div class="seg" data-seg="cf-histo" role="group" aria-label="${tr`Filtrer l'historique`}">${HISTORY_FILTERS.map((f) =>
    `<button type="button" data-v="${f.code}" aria-pressed="${filter === f.code}">${h(f.label)}</button>`).join("")}</div>`;
  const head = `<div class="cf-h-tools">${seg}<span class="small muted">${x.mine ? keptWords(keptDays) : tr("tes seuls gestes")}</span></div>`;
  if (!page && error) return `<div class="cf-fiche">${head}${errorBlock(error, tr("Impossible de lire son historique"))}</div>`;
  if (!page) return `<div class="cf-fiche">${head}${loadingBlock()}</div>`;
  const body = items.length
    ? `<ol class="cf-histo">${items.map((l) => historyLineMarkup(l, x.kind, me, now)).join("")}</ol>`
    : `<div class="empty">${ico("history")}<b>${tr`Rien pour l'instant`}</b><p>${tr`Chaque usage s'inscrit ici : qui, par où, vers quel site, et ce qui s'est passé.`}</p></div>`;
  const more = page.more ? `<div class="cf-more"><button class="btn sm" type="button" data-cf-hmore>${tr`Afficher les suivantes (${page.total - items.length})`}</button></div>` : "";
  return `<div class="cf-fiche">${head}${body}${more}</div>`;
}

// ── Les attentes ──────────────────────────────────────────────────────

export function paneEmpty(kind: "none" | "loading" | "missing" | "error", err?: unknown): string {
  if (kind === "loading") return loadingBlock();
  if (kind === "error") return errorBlock(err, tr("Impossible de lire cette entrée"));
  if (kind === "missing") return `<div class="empty">${ico("key")}<b>${tr`Introuvable`}</b><p>${tr`Cette entrée n'est plus là, ou elle ne t'est plus partagée.`}</p></div>`;
  return `<div class="empty">${ico("key")}<b>${tr`Choisis une entrée`}</b></div>`;
}

/** L'icône d'une entrée dans la palette (Ctrl K). */
export function paletteIcon(x: Pick<VaultEntry, "kind">): IconName {
  return x.kind === "note" ? "file" : x.kind === "ssh" ? "terminal" : "key";
}
