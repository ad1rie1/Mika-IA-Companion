/**
 * Serveurs : le dessin, pur (sans DOM) — la liste des machines et « À voir », la fiche d'une machine en quatre onglets
 * (Aperçu · Sessions · Procédures · Accès), les sessions et la recherche dans les commandes. La forme et les classes
 * sont celles de la maquette validée (`maquette/ecrans/serveurs.js`) ; tout texte venu du serveur passe par `h()`.
 *
 * Écarts à la maquette, voulus par les ADR : la session ouverte d'une autre personne se relit jusqu'à sa dernière
 * minute enregistrée (pas « une fois fermée ») ; une commande sensible n'a jamais « Accorder 30 min ».
 */
import { labelled, many, tr, trc } from "../../lang/tr";
import type {
  Accord,
  Command,
  Machine,
  MachineDetail,
  OpenedSession,
  Procedure,
  ProcedureRun,
  Relay,
  ServersSummary,
  Session,
  ServerAccount,
  TodoItem,
  Who,
} from "../../api/servers";
import { mikaAvatar } from "../../mika/face";
import { h } from "../../shell/dom";
import { ico, type IconName } from "../../shell/icons";
import { dayAndClock } from "../../shared/dates";
import { ago, dateWords, dayWords, personAvatar } from "../../shared/kit";
import {
  accordCommand,
  connects,
  dailyWords,
  durationWords,
  exitOf,
  hhmm,
  isHer,
  LEVELS,
  levelOf,
  MACHINE_TABS,
  machineHash,
  machineRoute,
  originWords,
  relayOf,
  relayRoute,
  routeWords,
  runTag,
  searchWords,
  sessionAtHash,
  sessionHash,
  terminalHash,
  whoInline,
  whoName,
  type MachineTab,
} from "./words";

export type MachineFilter = "toutes" | "miennes" | "partagees";
export type WhoFilter = string; // "tous", "moi", "mika", ou la clé d'une personne

// ── Petits morceaux ──────────────────────────────────────────────────

export function whoAvatar(who: Who | null | undefined, size: "xs" | "sm" | "lg" = "xs"): string {
  if (isHer(who)) return mikaAvatar(size);
  return personAvatar(who?.name || (who?.kind === "oubliee" ? "?" : who?.key || "?"), size);
}

export function levelChip(code: string, cls = ""): string {
  const l = levelOf(code);
  return `<span class="sv-lvl n-${l.code}${cls ? ` ${cls}` : ""}">${ico(l.icon, "xs")}${h(l.label)}</span>`;
}

/** La clé d'hôte n'est pas (ou plus) confirmée : à confirmer, ou changée. */
export function hostKeyPending(m: Pick<Machine, "host_key">): boolean {
  return !m.host_key || m.host_key.state === "a_confirmer" || m.host_key.state === "changee";
}

export function machineIcon(m: Pick<Machine, "host_key">, size = ""): string {
  return `<span class="sv-mico${hostKeyPending(m) ? " cle" : ""}${size ? ` ${size}` : ""}">${ico("server", size === "xl" ? "lg" : "sm")}</span>`;
}

/** Dans une colonne : « 14:02 » aujourd'hui, sinon « hier 14:02 », « lun. 08:12 », « 28 nov. 13:31 ». Dans une
 *  phrase, `ago` (« il y a 3 min », « le 12 novembre »). */
export function whenWords(ms: number, now: number): string {
  if (!ms) return "";
  const day = dayAndClock(ms, now);
  return day.startsWith(tr("aujourd'hui ")) ? hhmm(ms) : day;
}

function shareWords(access: string): string {
  return access === "administrer" ? tr("tu l'administres") : tr("tu t'y connectes");
}

function ownerName(m: Pick<Machine, "owner">): string {
  return whoName(m.owner);
}

// ── La liste des machines ────────────────────────────────────────────

/** Les sessions ouvertes que la personne connectée tient elle-même, par machine. */
function mineOpen(summary: ServersSummary, machine: number): boolean {
  return summary.open.some((o) => o.machine.id === machine);
}

export function connectButton(m: Machine | MachineDetail, mine: boolean, cls = ""): string {
  if (!m.can.connect) return "";
  if (mine) return `<a class="btn sm${cls ? ` ${cls}` : ""}" href="${terminalHash(m.id)}">${ico("terminal", "sm")}<span class="lbl">${tr`Ouvrir le terminal`}</span></a>`;
  return `<button class="btn sm${cls ? ` ${cls}` : ""}" type="button" data-sv-connect="${m.id}">${ico("terminal", "sm")}<span class="lbl">${tr`Se connecter`}</span></button>`;
}

/** La colonne « Sessions » : qui est connecté en ce moment, puis la dernière session fermée. */
function liveColumn(m: Machine, now: number): string {
  if (hostKeyPending(m) && !m.opened.length && !m.last_session) {
    const changed = m.host_key?.state === "changee";
    return `<span class="sv-chip warn">${ico("sv-empreinte", "xs")}${changed ? tr("Clé d'hôte changée") : tr("Clé d'hôte à confirmer")}</span><span class="small muted">${tr`déclarée ${h(dateWords(m.created, now))}, jamais jointe`}</span>`;
  }
  const open = m.opened.length
    ? m.opened.map((o) => `<span class="sv-live">${whoAvatar(o.who)}<span>${tr`<b>${h(whoName(o.who))}</b> · ${h(o.user)} · depuis ${h(hhmm(o.since))}`}</span></span>`).join("")
    : `<span class="small muted">${tr`aucune ouverte`}</span>`;
  const waiting = m.accords ? `<span class="sv-live her">${mikaAvatar("xs")}<span>${tr`Mika · <b>${m.accords} accord${many(m.accords) ? "s" : ""} en attente</b>`}</span></span>` : "";
  const last = m.last_session;
  const lastLink = last
    ? `<a class="sv-der small" href="${sessionHash(last.id)}" title="${tr`${h(originWords(last.origin))} · rejouer cette session`}">${tr`dernière : ${h(whenWords(last.started, now))} · ${h(whoInline(last.who))}`}</a>`
    : "";
  return open + waiting + lastLink;
}

/** La colonne « Procédures » : celles à valider d'abord, puis les validées. */
function procColumn(m: Machine): string {
  if (!m.procedure_items.length) return `<span class="small muted">${tr`aucune`}</span>`;
  const sorted = [...m.procedure_items.filter((p) => p.state === "proposee"), ...m.procedure_items.filter((p) => p.state !== "proposee")];
  return sorted.map((p) => (p.state === "proposee"
    ? `<a class="sv-proc${isHer(p.proposed_by) ? " her" : ""}" href="${machineHash(m.id, "procedures", p.id)}" title="${tr`Proposée par ${h(whoName(p.proposed_by))}`}">${ico("sparkle", "xs")}<span><b>${tr`À valider`}</b> · ${h(p.name)}</span></a>`
    : `<a class="sv-proc" href="${machineHash(m.id, "procedures", p.id)}" title="${h(p.daily_at !== null ? tr`chaque jour à ${dailyWords(p.daily_at)}` : tr("à la demande"))}">${ico("list-check", "xs")}<span>${h(p.name)}</span></a>`)).join("");
}

function accessColumn(m: Machine): string {
  if (!m.mine) return `<span class="sv-acc">${whoAvatar(m.owner)}<span>${tr`de ${h(ownerName(m))} · <b>${shareWords(m.access)}</b>`}</span></span>`;
  const shared = m.shares.map((s) => `${h(whoName(s.person))} (${h(s.level_label)})`).join(", ");
  return `<span class="sv-acc"><span>${tr`à toi${shared ? tr` · partagée à ${shared}` : ""}`}</span></span>`;
}

/** Où elle est jointe : l'hôte, l'adresse jointe s'il est un nom (« vps.exemple.net (203.0.113.10) »), le port. */
function addressWords(m: Pick<Machine, "host" | "address" | "port">): string {
  return `${m.host}${m.address ? ` (${m.address})` : ""}:${m.port}`;
}

function tagsMarkup(m: Machine | MachineDetail): string {
  const jump = m.routes.find((r) => r.kind === "rebond");
  const relay = relayOf(m)?.via?.name;
  return `${m.tags.map((t) => `<span class="tag">${ico("tag", "xs")}${h(t)}</span>`).join("")}${jump ? `<span class="tag">${ico("link", "xs")}${tr`rebond par ${h(jump.via?.name || "")}`}</span>` : ""}${relay ? `<span class="tag">${ico("sv-relais", "xs")}${tr`relais : ${h(relay)}`}</span>` : ""}`;
}

function machineRow(m: Machine, summary: ServersSummary, now: number): string {
  const href = machineHash(m.id);
  return `<div class="sv-mrow" role="link" tabindex="0" data-sv-href="${href}">
    <div class="sv-c-id">${machineIcon(m)}<div class="sv-id-txt"><div class="row"><b class="ellipsis">${h(m.name)}</b><code class="sv-key">${h(m.key)}</code></div>
      <span class="sv-adr">${h(addressWords(m))}${m.system ? ` · ${h(m.system)}` : ""}</span>
      <span class="sv-tags">${tagsMarkup(m)}</span></div></div>
    <div class="sv-c-sert" title="${h(m.purpose)}">${m.purpose ? h(m.purpose) : '<span class="muted">—</span>'}</div>
    <div class="sv-c-live">${liveColumn(m, now)}</div>
    <div class="sv-c-proc">${procColumn(m)}</div>
    <div class="sv-c-mika">${levelChip(m.level)}${!m.mine ? `<small class="muted">${tr`réglé par ${h(ownerName(m))}`}</small>` : ""}</div>
    <div class="sv-c-acc">${accessColumn(m)}</div>
    <div class="sv-c-act">${connectButton(m, mineOpen(summary, m.id))}</div></div>`;
}

/** Ce qui attend de toi : ce que le serveur dit (`todo`), et chaque machine à toi jamais jointe — sa clé
 *  d'hôte n'est pas encore vue, mais elle sera à confirmer avant que Mika puisse la joindre (la maquette). */
export function todoList(summary: ServersSummary): TodoItem[] {
  const listed = new Set(summary.todo.filter((t) => t.kind === "cle_hote").map((t) => t.machine));
  const never = summary.machines
    .filter((m) => !m.host_key && m.can.host_key && !listed.has(m.id))
    .map((m): TodoItem => ({ kind: "cle_hote", machine: m.id, machine_name: m.name, id: 0, state: "a_confirmer", at: m.created }));
  return [...summary.todo, ...never];
}

/** « À voir » : un accord qui attend, une procédure proposée, une clé d'hôte à confirmer. */
export function todoMarkup(summary: ServersSummary, accords: readonly Accord[], now: number): string {
  const todo = todoList(summary);
  if (!todo.length) return "";
  const byId = new Map(summary.machines.map((m) => [m.id, m]));
  const rows = todo.map((t) => {
    const m = byId.get(t.machine);
    const link = `<a href="${machineHash(t.machine)}">${h(t.machine_name || m?.name || "")}</a>`;
    if (t.kind === "accord") {
      const a = accords.find((x) => x.id === t.id);
      // une commande à taper dans ton shell (ADR 0343) : pas son canal, ta session même
      const typed = a?.op === "taper";
      const cmd = a ? a.command || accordCommand(a.text) : "";
      const viaMine = !!a?.via_session && summary.open.some((o) => o.session === a.via_session);
      const who = a && !a.mine ? tr`c'est ${h(whoName(a.owner))} qui décide` : typed ? tr("la même carte est dans ton terminal et le chat") : tr("la même carte est dans le chat");
      const btn = viaMine
        ? `<a class="btn sm" href="${terminalHash(t.machine)}">${ico("terminal", "sm")}<span class="lbl">${tr`Ouvrir le terminal`}</span></a>`
        : `<a class="btn sm" href="#chat">${ico("chat", "sm")}<span class="lbl">${tr`Dans le chat`}</span></a>`;
      const how = typed ? tr("à taper dans ton shell, à ton invite · ") : viaMine ? tr("par ta session ouverte (rebond) · ") : "";
      return `<div class="sv-todo-row">${ico("shield", "sm")}<span class="grow">${tr`<b>${typed ? tr`Mika voudrait taper dans ${a.mine ? tr("ton") : tr("un")} shell` : tr`Mika attend ${a && !a.mine ? tr("un accord") : tr("ton accord")}`}</b>${cmd ? ` ${typed ? "" : tr("pour ")}<code>${h(cmd)}</code>` : ""} sur ${link}`}<small>${how}${h(hhmm(t.at))} · ${who}</small></span>
        ${btn}</div>`;
    }
    if (t.kind === "procedure") {
      const p = m?.procedure_items.find((x) => x.id === t.id);
      const her = !p || isHer(p.proposed_by);
      return `<div class="sv-todo-row${her ? " her" : ""}">${ico("sparkle", "sm")}<span class="grow">${tr`<b>${h(whoName(p?.proposed_by ?? { kind: "mika", key: "", name: "" }))} propose une procédure</b> « ${h(t.name ?? p?.name ?? "")} » sur ${link}`}<small>${tr`${h(whenWords(t.at, now))} · à valider`}</small></span>
        <a class="btn sm" href="${machineHash(t.machine, "procedures", t.id)}">${tr`Voir`}</a></div>`;
    }
    const changed = t.state === "changee";
    return `<div class="sv-todo-row">${ico("sv-empreinte", "sm")}<span class="grow">${tr`<b>${changed ? tr("Clé d'hôte changée") : tr("Clé d'hôte à confirmer")}</b> sur ${link}`}<small>${changed ? tr("la connexion est refusée tant que tu n'as pas vérifié la nouvelle empreinte") : tr`${m && !m.last_session ? tr("jamais jointe · ") : ""}Mika ne peut pas la joindre avant`}</small></span>
      ${m ? connectButton(m, false) : ""}</div>`;
  });
  return `<section class="sv-todo"><div class="sv-todo-h">${ico("bell", "sm")}<b>${tr`À voir`}</b><span class="cnt">${todo.length}</span></div>${rows.join("")}</section>`;
}

export function emptyMarkup(): string {
  return `<div class="sv-vide"><span class="sv-vide-ico">${ico("server", "lg")}</span><div class="sv-vide-txt"><h2>${tr`Aucune machine pour l'instant`}</h2>
    <p>${tr`Déclare une machine : son adresse, ses comptes (le secret est pris dans ton coffre), et ce que Mika peut y faire. Tu t'y connectes ensuite depuis ce navigateur, sans jamais taper son mot de passe : c'est le serveur de Mika qui s'y connecte pour toi, et tout ce qui s'y passe s'enregistre.`}</p>
    <p class="muted">${tr`Une machine qu'une personne te partage apparaîtra ici aussi.`}</p>
    <div class="row"><button class="btn primary" type="button" data-sv-declare>${ico("plus", "sm")}${tr`Déclarer une machine`}</button><button class="btn" type="button" data-sv-generate>${ico("key", "sm")}${tr`Générer une clé SSH`}</button></div></div>
    <ol class="sv-vide-etapes"><li><b>1</b><span>${tr`Une clé SSH, générée ici et rangée dans ton coffre ; tu copies sa clé publique sur la machine.`}</span></li>
      <li><b>2</b><span>${tr`La machine : son adresse, son compte, « à quoi elle sert » pour Mika.`}</span></li>
      <li><b>3</b><span>${tr`La première connexion : tu confirmes l'empreinte de sa clé d'hôte.`}</span></li></ol></div>`;
}

/** Les machines qu'un filtre et une recherche gardent. */
export function filterMachines(list: readonly Machine[], filter: MachineFilter, q: string): Machine[] {
  const words = searchWords(q);
  return list
    .filter((m) => (filter === "miennes" ? m.mine : filter === "partagees" ? !m.mine : true))
    .filter((m) => {
      const text = [m.name, m.key, m.host, m.address, m.system, m.purpose, m.tags.join(" ")].join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    });
}

/** Le bandeau du terminal refusé d'avance : en http hors du réseau local. */
export function insecureStrip(): string {
  return `<div class="sv-alert warn sv-insecure">${ico("lock", "sm")}<div class="grow"><b>${tr`Le terminal est refusé sur cette connexion`}</b><span class="small">${tr`Tu passes par http hors du réseau local : le serveur n'ouvre un terminal qu'en https, ou depuis le réseau local. Le reste de Serveurs marche.`}</span></div></div>`;
}

export function machinesMarkup(summary: ServersSummary, accords: readonly Accord[], filter: MachineFilter, q: string, now: number): string {
  const all = summary.machines;
  if (!all.length) return emptyMarkup();
  const list = filterMachines(all, filter, q);
  const seg = ([["toutes", tr("Toutes"), all.length], ["miennes", tr("À toi"), all.filter((m) => m.mine).length], ["partagees", tr("Partagées avec toi"), all.filter((m) => !m.mine).length]] as const)
    .map(([k, label, n]) => `<button type="button" data-v="${k}" aria-pressed="${filter === k}">${h(label)} <span class="cnt">${n}</span></button>`).join("");
  return `<section class="pane sv-home"><div class="pane-head sv-toolbar">
      <label class="search sv-q">${ico("search", "sm")}<input type="search" placeholder="${tr`Un nom, une adresse, une étiquette…`}" data-sv-mq value="${h(q)}"></label>
      <div class="seg" data-seg="sv-filtre" role="group">${seg}</div>
      <span class="grow"></span><span class="small muted sv-home-note">${ico("lock", "xs")}${tr`Les secrets restent dans ton coffre : ni ton navigateur ni Mika ne les voient.`}</span></div>
    <div class="pane-scroll">${summary.secure ? "" : `<div class="sv-strip">${insecureStrip()}</div>`}${todoMarkup(summary, accords, now)}
      <div class="sv-mlist"><div class="sv-mhead"><span>${tr`Machine`}</span><span>${tr`À quoi elle sert`}</span><span>${tr`Sessions`}</span><span>${tr`Procédures`}</span><span>${tr`Mika`}</span><span>${tr`Accès`}</span><span></span></div>
        ${list.length ? list.map((m) => machineRow(m, summary, now)).join("") : `<div class="empty">${ico("search")}<b>${tr`Rien ici`}</b><p>${tr`Aucune machine ne correspond.`}</p></div>`}</div></div></section>`;
}

// ── La fiche d'une machine ───────────────────────────────────────────

export function sideMarkup(summary: ServersSummary, current: number): string {
  return `<aside class="pane sv-side"><div class="pane-head"><h2>${tr`Machines`}</h2><span class="cnt">${summary.machines.length}</span></div><div class="pane-scroll">
    ${summary.machines.map((x) => `<a class="li sv-side-li" href="${machineHash(x.id)}" aria-selected="${x.id === current}">${machineIcon(x)}<span class="li-main"><span class="li-top"><span class="li-title">${h(x.name)}</span></span>
      <span class="li-snip">${hostKeyPending(x) && !x.last_session ? tr("clé d'hôte à confirmer") : `<code>${h(x.key)}</code> · ${h(x.system || x.host)}`}</span></span>
      ${x.opened.length ? `<span class="sv-side-live" title="${tr`${x.opened.length} session${many(x.opened.length) ? "s" : ""} ouverte${many(x.opened.length) ? "s" : ""}`}">${x.opened.map((s) => whoAvatar(s.who)).join("")}</span>` : ""}</a>`).join("")}</div></aside>`;
}

export function ficheHead(m: MachineDetail, tab: MachineTab, mineOpenHere: boolean, sessionsCount: string): string {
  const n: Partial<Record<MachineTab, string>> = { sessions: sessionsCount, procedures: m.procedures.length ? String(m.procedures.length) : "" };
  const pending = hostKeyPending(m);
  const owner = m.mine ? tr("à toi") : tr`${whoAvatar(m.owner)} de ${h(ownerName(m))} · ${shareWords(m.access)}`;
  return `<div class="sv-fhead"><a class="btn sm ghost mobile-back" href="${machineHash()}">${ico("chev-left", "sm")}${tr`Machines`}</a>
      ${machineIcon(m, "xl")}<div class="grow sv-fh-txt"><h2>${h(m.name)}<code class="sv-key">${h(m.key)}</code>${pending ? `<span class="tag warn">${m.host_key?.state === "changee" ? tr("Clé d'hôte changée") : tr("Clé d'hôte à confirmer")}</span>` : ""}</h2>
        <div class="facts"><span class="mono"${m.banner ? ` title="${h(m.banner)}"` : ""}>${h(addressWords(m))}</span>${m.system ? `<span>${h(m.system)}</span>` : ""}<span>${h(machineRoute(m))}</span>
          <span>${owner}</span><span>${tr`Mika : ${levelChip(m.level)}`}</span></div></div>
      <div class="sv-fh-act">${connectButton(m, mineOpenHere, "primary")}${m.can.edit ? `<button class="btn sm" type="button" data-sv-edit="${m.id}">${ico("pen", "sm")}<span class="lbl">${tr`Modifier`}</span></button>` : ""}
        <button class="btn sm icon" type="button" data-sv-more="${m.id}" title="${tr`Plus`}" aria-label="${tr`Plus`}">${ico("more", "sm")}</button></div></div>
    <nav class="subtabs sv-ftabs">${MACHINE_TABS.map(([k, label]) => `<a href="${machineHash(m.id, k)}"${k === tab ? ' aria-current="page"' : ""}>${h(label)}${n[k] ? `<span class="cnt">${h(n[k])}</span>` : ""}</a>`).join("")}</nav>`;
}

/** La ligne d'une session ouverte (Aperçu). */
function openRow(m: MachineDetail, s: OpenedSession): string {
  const mine = !!s.who.me;
  const note = s.mika_cut
    ? `<small class="muted">${tr`Mika est coupée de cette session.`}</small>`
    : mine ? `<small class="muted">${tr`Mika peut y passer, sur son propre canal, à son niveau : ${h(levelOf(m.level).label)}.`}</small>`
      : `<small class="muted">${tr`Tu la relis jusqu'à sa dernière minute enregistrée : la machine est à toi.`}</small>`;
  const act = mine
    ? `<a class="btn sm" href="${terminalHash(m.id)}">${ico("terminal", "sm")}${tr`Ouvrir`}</a>`
    : `<a class="btn sm" href="${sessionHash(s.session)}">${ico("play", "sm")}${tr`Relire`}</a>${m.can.close_sessions ? `<button class="btn sm ghost danger" type="button" data-sv-close-session="${s.session}" data-sv-who="${h(whoName(s.who))}">${tr`Fermer sa session`}</button>` : ""}`;
  return `<div class="sv-open-row">${whoAvatar(s.who, "sm")}<span class="grow">${tr`<b>${h(whoName(s.who, true))}</b> · terminal web · compte <code>${h(s.user)}</code> · depuis ${h(hhmm(s.since))}
      ${note}`}</span>
      <span class="tag ok">${tr`<i class="dot ok"></i>en cours`}</span>${act}</div>`;
}

function lastRow(m: MachineDetail, now: number): string {
  const s = m.last_session;
  if (!s) return "";
  const end = s.ended && hhmm(s.ended) !== hhmm(s.started) ? `–${hhmm(s.ended)}` : "";
  return `<div class="sv-open-row${isHer(s.who) ? " her" : ""}">${whoAvatar(s.who, "sm")}<span class="grow"><b>${h(whoName(s.who))}</b> · ${h(originWords(s.origin))} · ${h(whenWords(s.started, now))}${h(end)}</span>
      <span class="tag">${tr`dernière`}</span><a class="btn sm" href="${sessionHash(s.id)}">${ico("play", "sm")}${tr`Rejouer`}</a></div>`;
}

/** Ce qui s'y passe, commande par commande (les plus récentes d'abord). */
export function activityMarkup(commands: readonly Command[] | null, now: number, never: boolean): string {
  if (commands === null) return `<div class="empty sv-empty-sm">${ico("refresh")}<p>${tr`Chargement…`}</p></div>`;
  if (!commands.length) return `<div class="empty sv-empty-sm">${ico("history")}<b>${tr`Rien encore`}</b><p>${never ? tr("Personne ne s'y est encore connecté.") : tr("Chaque commande lancée sur cette machine s'inscrira ici.")}</p></div>`;
  return `<div class="sv-act">${commands.map((c) => {
    const out = c.output.split("\n").map((l) => l.trim()).filter(Boolean).pop() ?? "";
    const tag = c.sensitive.length ? ["warn", "shield", tr("sensible")] as const
      : c.exit_status === null ? null : c.exit_status === 0 ? ["ok", "check", tr("fait")] as const : ["danger", "x", tr`code ${c.exit_status}`] as const;
    // « Tout accepter » ne vaut que dans un terminal : sa commande y est tapée dans le shell (ADR 0343)
    const how = c.source === "reperee" ? tr("repérée à l'écran") : c.grant === "confiance" ? tr("tapée dans le shell, en « Tout accepter »")
      : c.granted_by ? tr`accordée par ${whoInline(c.granted_by)}${c.grant === "trente" ? tr(" pour 30 min") : ""}` : tr("son canal");
    return `<div class="sv-act-row${isHer(c.who) ? " her" : ""}">
      <time>${h(whenWords(c.at, now))}</time><span class="sv-act-qui">${whoAvatar(c.who)}<span><b>${h(whoName(c.who))}</b><small>${h(how)}</small></span></span>
      <span class="sv-act-cmd"><code>${h(c.text)}</code>${out ? `<small>${h(out.slice(0, 160))}</small>` : ""}</span>
      <span class="sv-act-is">${tag ? `<span class="tag ${tag[0]}">${ico(tag[1], "xs")}${h(tag[2])}</span>` : ""}</span>
      <span class="sv-act-go"><a class="btn xs ghost" href="${sessionAtHash(c.session, c.at)}">${ico("play", "xs")}${tr`Rejouer`}</a></span></div>`;
  }).join("")}</div>`;
}

export function overviewMarkup(m: MachineDetail, commands: readonly Command[] | null, now: number): string {
  const proposals = m.procedures.filter((p) => p.state === "proposee").map((p) => {
    const her = isHer(p.proposed_by);
    return `<div class="sv-alert${her ? " her" : ""}">${ico("sparkle", "sm")}<div class="grow"><b>${tr`${h(whoName(p.proposed_by))} propose une procédure : « ${h(p.name)} »`}</b>
      <span class="small">${tr`${p.why ? labelled(tr`Proposée ${h(ago(p.updated, now))}`, h(p.why)) : tr`Proposée ${h(ago(p.updated, now))}`} ; rien ne part avant ${m.mine ? tr("ta validation") : tr`la validation de ${h(ownerName(m))}`}.`}</span></div>
      <a class="btn sm" href="${machineHash(m.id, "procedures", p.id)}">${tr`Voir la procédure`}</a>${her ? `<a class="btn sm" href="#chat">${ico("chat", "sm")}${tr`Son message`}</a>` : ""}</div>`;
  }).join("");
  const key = hostKeyPending(m)
    ? `<div class="sv-alert warn">${ico("sv-empreinte", "sm")}<div class="grow"><b>${m.host_key?.state === "changee" ? tr("Clé d'hôte changée") : tr("Clé d'hôte à confirmer")}</b><span class="small">${m.host_key?.state === "changee"
      ? tr`La machine présente une autre clé que celle confirmée : la connexion est refusée tant que ${m.mine ? tr("tu n'as") : tr`${h(ownerName(m))}, son propriétaire, n'a`} pas vérifié la nouvelle empreinte. Mika ne le fait jamais à sa place.`
      : `${m.last_session ? "" : tr("Jamais jointe. ")}${m.mine ? tr("À ta première connexion, tu vérifies l'empreinte de sa clé d'hôte ; Mika ne le fait jamais à ta place.") : tr`Sa clé d'hôte est à confirmer par ${h(ownerName(m))}, son propriétaire : ses secrets ne partent que vers l'hôte qu'il a confirmé.`}`}</span></div>
      ${m.can.connect ? `<button class="btn sm primary" type="button" data-sv-connect="${m.id}">${ico("terminal", "sm")}${tr`Se connecter`}</button>` : ""}</div>`
    : "";
  const open = m.open_sessions;
  const never = !m.last_session && !open.length;
  const sessions = open.length || m.last_session
    ? `<section><h3 class="sv-h3">${tr`Sessions${open.length ? ` <span class="cnt">${tr`${open.length} ouverte${many(open.length) ? "s" : ""}`}</span>` : ""}<a class="sv-h3-a" href="${machineHash(m.id, "sessions")}">Toutes</a>`}</h3>
      <div class="sv-open">${open.map((s) => openRow(m, s)).join("")}${lastRow(m, now)}</div></section>`
    : "";
  return `<div class="sv-body">${proposals}${key}
    <section class="sv-sert"><span class="sv-sert-l">${ico("sparkle", "xs")}${tr`À quoi elle sert`} <small>· ${tr`ce que Mika en lit`}</small></span><p>${m.purpose ? h(m.purpose) : `<span class="muted">${tr`Rien encore : dis-lui à quoi elle sert, ce qu'il ne faut pas toucher.`}</span>`}</p>${m.can.edit ? `<button class="btn xs ghost" type="button" data-sv-edit="${m.id}">${ico("pen", "xs")}${tr`Modifier`}</button>` : ""}</section>
    ${sessions}
    <section><h3 class="sv-h3">${tr`Ce qui s'y passe`}${sessions ? "" : `<a class="sv-h3-a" href="${machineHash(m.id, "sessions")}">${tr`Les sessions`}</a>`}</h3>${activityMarkup(commands, now, never)}</section></div>`;
}

// ── Les sessions ─────────────────────────────────────────────────────

export function sessionTools(q: string, who: WhoFilter, choices: ReadonlyArray<readonly [string, string]>): string {
  const tries = ["apt upgrade", "systemctl restart", "rm -rf", "sudo"];
  return `<div class="sv-stools"><label class="search sv-sq">${ico("search", "sm")}<input type="search" placeholder="${tr`Qui a lancé… ? une commande : apt upgrade, restart forgejo, rm -rf`}" data-sv-q value="${h(q)}" maxlength="200"></label>
    <div class="seg" data-seg="sv-qui" role="group">${choices.map(([k, l]) => `<button type="button" data-v="${h(k)}" aria-pressed="${who === k}">${h(l)}</button>`).join("")}</div>
    <div class="sv-suggest small muted">${tr`Essaie :`} ${tries.map((x) => `<button class="lienbtn" type="button" data-sv-try="${h(x)}">${h(x)}</button>`).join(" · ")}</div></div>`;
}

/** Les choix du filtre « qui » : tout le monde, toi, Mika, puis les personnes vues dans ces sessions. */
export function whoChoices(sessions: readonly Session[], ownerView: boolean): Array<readonly [string, string]> {
  if (!ownerView) return [["tous", tr("Toutes")], ["moi", tr("Toi")]];
  const out: Array<readonly [string, string]> = [["tous", tr("Tout le monde")], ["moi", tr("Toi")]];
  const seen = new Set<string>();
  for (const s of sessions) {
    if (s.who.kind === "personne" && !s.who.me && !seen.has(s.who.key)) {
      seen.add(s.who.key);
      out.push([s.who.key, whoName(s.who)]);
    }
  }
  out.push(["mika", tr("Mika")]);
  return out;
}

export function whoMatches(who: Who, filter: WhoFilter): boolean {
  if (filter === "tous") return true;
  if (filter === "moi") return !!who.me;
  if (filter === "mika") return who.kind === "mika";
  return who.kind === "personne" && who.key === filter;
}

function sessionRow(s: Session, withMachine: boolean, canClose: boolean): string {
  const end = !s.open && s.ended && hhmm(s.ended) !== hhmm(s.started) ? `–${hhmm(s.ended)}` : "";
  const code = exitOf(s);
  const issue = s.open
    ? `<span class="tag ok">${tr`<i class="dot ok"></i>en cours`}</span>`
    : code === null ? `<span class="tag">${ico("check", "xs")}${tr`fermée`}</span>`
      : `<span class="tag${code === 0 ? "" : " danger"}">${ico(code === 0 ? "check" : "x", "xs")}${tr`code ${code}`}</span>`;
  const mineHeld = s.open && s.held && !!s.who.me && s.origin === "terminal";
  const go = mineHeld
    ? `<a class="btn xs" href="${terminalHash(s.machine.id)}">${ico("terminal", "xs")}${tr`Terminal`}</a>`
    : s.open
      ? `<a class="btn xs" href="${sessionHash(s.id)}" title="${tr`Jusqu'à sa dernière minute enregistrée`}">${ico("play", "xs")}${tr`Relire`}</a>`
      : `<a class="btn xs" href="${sessionHash(s.id)}">${ico("play", "xs")}${tr`Rejouer`}</a>`;
  // la liste ne compte pas les commandes (la session ouverte les donne) : rien n'est dit qu'on ne sait pas
  const closedBySelf = !!s.closed_by && s.closed_by.kind === s.who.kind && s.closed_by.key === s.who.key;
  const parts = [
    ...(typeof s.commands === "number" ? [s.commands ? tr`${s.commands} commande${many(s.commands) ? "s" : ""}` : tr("aucune commande repérée")] : []),
    ...(s.for && !s.for.me ? [tr`pour ${whoName(s.for)}`] : []),
    ...(s.closed_by && !s.closed_by.me && !closedBySelf ? [tr`fermée par ${whoName(s.closed_by)}`] : []),
    ...(s.reason && !s.open ? [s.reason] : []),
    ...(s.screen ? [] : [tr("sans écran enregistré : ses commandes seulement")]),
  ];
  const what = (parts.length ? parts : [s.open ? tr("écran enregistré au fil de la session") : tr("écran enregistré")]).join(" · ");
  const cut = s.open && s.mika_cut ? `<small class="muted">${tr`Mika coupée de cette session`}</small>` : "";
  const dur = s.open ? "" : durationWords((s.ended || s.started) - s.started);
  return `<div class="sv-srow${isHer(s.who) ? " her" : ""}${s.open ? " live" : ""}">
    <time>${h(hhmm(s.started))}${h(end)}</time>
    <span class="sv-act-qui">${whoAvatar(s.who)}<span><b>${h(whoName(s.who))}</b><small>${h(originWords(s.origin))}</small></span></span>
    ${withMachine ? `<a class="sv-s-m" href="${machineHash(s.machine.id)}">${machineIcon({ host_key: { state: "confirmee" } as never })}<span><b class="ellipsis">${h(s.machine.name)}</b><small>${s.machine.key ? `<code>${h(s.machine.key)}</code> · ` : ""}${h(s.user)}</small></span></a>` : `<span class="sv-s-c"><code>${h(s.user)}</code></span>`}
    <span class="sv-s-r small">${h(routeWords(s.route))}</span>
    <span class="sv-s-txt">${h(what)}${cut}</span>
    <span class="sv-s-d small muted num">${h(dur)}</span><span class="sv-s-is">${issue}</span><span class="sv-s-go">${go}${s.open && canClose && !s.who.me && s.origin === "terminal" ? `<button class="btn xs ghost danger" type="button" data-sv-close-session="${s.id}" data-sv-who="${h(whoName(s.who))}" title="${tr`Fermer sa session`}">${ico("x", "xs")}</button>` : ""}</span></div>`;
}

/** Les sessions, regroupées : ouvertes en ce moment, puis par jour. */
export function sessionsListMarkup(items: readonly Session[], who: WhoFilter, now: number, opts: { withMachine: boolean; canClose: (s: Session) => boolean; never?: boolean }): string {
  const list = items.filter((s) => whoMatches(s.who, who));
  const groups: Array<[string, Session[]]> = [];
  const live = list.filter((s) => s.open);
  if (live.length) groups.push([tr("Ouvertes en ce moment"), live]);
  for (const s of list.filter((x) => !x.open)) {
    const day = dayWords(s.started, now);
    const g = groups.find(([d]) => d === day);
    if (g) g[1].push(s);
    else groups.push([day, [s]]);
  }
  return groups.map(([day, g]) => `<div class="group-label">${h(day)}<span class="cnt">${g.length}</span></div>${g.map((s) => sessionRow(s, opts.withMachine, opts.canClose(s))).join("")}`).join("")
    || `<div class="empty sv-empty-sm">${ico("history")}<b>${tr`Aucune session`}</b><p>${opts.never ? tr("Personne ne s'y est encore connecté.") : tr("Rien pour ce filtre.")}</p></div>`;
}

/** Surligne les mots cherchés : le texte brut est coupé d'un seul passage, puis chaque morceau échappé (marquer après
 *  avoir échappé couperait une entité, `&a<mark>mp</mark>;`, ou glisserait un mot dans une marque déjà posée). */
export function highlight(text: string, q: string): string {
  const words = [...new Set(searchWords(q))].sort((a, b) => b.length - a.length);
  if (!words.length) return h(text);
  const find = new RegExp(words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi");
  let out = "";
  let at = 0;
  for (const m of text.matchAll(find)) {
    if (!m[0]) continue;
    out += `${h(text.slice(at, m.index))}<mark>${h(m[0])}</mark>`;
    at = m.index + m[0].length;
  }
  return out + h(text.slice(at));
}

export function foundMarkup(items: readonly Command[] | null, q: string, who: WhoFilter, now: number, scoped: boolean, keepDays: { sessions: number; screens: number } | null): string {
  if (items === null) return `<div class="sv-found-h"><span class="small muted">${tr`Recherche…`}</span></div>`;
  const list = items.filter((c) => whoMatches(c.who, who));
  const kept = keepDays ? tr`dans les enregistrements gardés : les écrans ${keepDays.screens} jours, les commandes ${keepDays.sessions >= 365 && keepDays.sessions % 365 === 0 ? `${keepDays.sessions / 365 === 1 ? tr("un an") : tr`${keepDays.sessions / 365} ans`}` : tr`${keepDays.sessions} jours`}` : tr("dans les commandes gardées");
  return `<div class="sv-found-h">${list.length ? `${tr`<b>${list.length} commande${many(list.length) ? "s" : ""}</b> trouvée${many(list.length) ? "s" : ""} pour « ${h(q)} »`}` : tr`Personne n'a lancé « ${h(q)} »${scoped ? tr(" sur cette machine") : ""}.`}<span class="small muted">${h(kept)}</span></div>
    ${list.map((c) => `<div class="sv-frow${isHer(c.who) ? " her" : ""}"><time>${h(whenWords(c.at, now))}</time><span class="sv-act-qui">${whoAvatar(c.who)}<span><b>${h(whoName(c.who))}</b><small>${h(c.source === "reperee" ? tr("terminal web") : c.grant === "confiance" ? tr("tapée dans le shell") : tr("son canal"))}</small></span></span>
      <a class="sv-s-m" href="${machineHash(c.machine)}">${machineIcon({ host_key: { state: "confirmee" } as never })}<span><b class="ellipsis">${h(c.machine_name ?? "")}</b><small>${c.machine_key ? `<code>${h(c.machine_key)}</code> · ${h(c.user || tr`session ${c.session}`)}` : tr`session ${c.session}`}</small></span></a>
      <span class="sv-f-cmd"><code>${highlight(c.text, q)}</code>${c.sensitive.length ? `<small>${ico("shield", "xs")}${tr`commande sensible${c.granted_by ? tr`, accordée par ${h(whoInline(c.granted_by))}` : ""}`}</small>` : ""}</span>
      <a class="btn xs" href="${sessionAtHash(c.session, c.at)}">${ico("play", "xs")}${tr`Rejouer à ce moment`}</a></div>`).join("")}`;
}

/** La garde en mots, pour les pieds de liste : « un an », « 90 jours ». */
function keptWords(days: number): string {
  if (days >= 365 && days % 365 === 0) return days === 365 ? tr("un an") : tr`${days / 365} ans`;
  return tr`${days} jours`;
}

/** « Plus » au bas d'une liste paginée. */
function moreMarkup(more: boolean): string {
  return more ? `<div class="sv-more"><button class="btn sm ghost" type="button" data-sv-more-sessions>${ico("chev-down", "sm")}${tr`Plus anciennes`}</button></div>` : "";
}

/** L'onglet Sessions d'une machine : la recherche, le filtre, la liste (ou ce qui est trouvé). */
export function machineSessionsMarkup(m: MachineDetail, tools: string, list: string, more: boolean): string {
  const note = m.mine ? "" : `<p class="sv-p small muted">${ico("info", "xs")}${tr`Tu vois tes sessions sur cette machine ; ${h(ownerName(m))}, à qui elle est, voit toutes celles qui y ont eu lieu.`}</p>`;
  return `<div class="sv-body">${tools}${note}<div class="sv-slist" data-sv-slist>${list}</div>${moreMarkup(more)}</div>`;
}

/** La vue Sessions : toutes celles que tu peux relire. */
export function sessionsPaneMarkup(tools: string, list: string, more: boolean, keep: { sessions: number; screens: number } | null): string {
  const kept = keep ? tr` Sessions et commandes sont gardées ${keptWords(keep.sessions)}, les écrans ${keptWords(keep.screens)}.` : "";
  return `<section class="pane sv-sessions"><div class="pane-head sv-toolbar">${tools}</div>
    <div class="pane-scroll"><div class="sv-slist" data-sv-slist>${list}</div>${moreMarkup(more)}
    <p class="sv-p small muted sv-sessions-pied">${ico("info", "xs")}${tr`Tu vois tes sessions, et toutes celles qui ont eu lieu sur tes machines : les tiennes, celles de Mika, celles des personnes à qui tu les partages.${h(kept)}`}</p></div></section>`;
}

// ── Les procédures ───────────────────────────────────────────────────

function procWhen(p: Procedure, now: number): string {
  if (p.state === "proposee") return tr`proposée par ${whoInline(p.proposed_by)} ${ago(p.updated, now)}`;
  return p.daily_at !== null ? tr`chaque jour à ${dailyWords(p.daily_at)}` : tr("à la demande");
}

const HOW_WORDS: Record<string, string> = { heure: tr("À son heure"), lancee: tr("Lancée"), carte: tr("Demandée par Mika, accordée"), seule: tr("Lancée par Mika, seule") };

function runRow(r: ProcedureRun, now: number): string {
  const [cls, label] = runTag(r.ok, r.status, r.exit_status);
  const who = r.how === "lancee" && r.by ? tr`${HOW_WORDS.lancee} par ${whoInline(r.by)}` : HOW_WORDS[r.how] ?? r.how;
  const avatar = r.how === "lancee" && r.by ? whoAvatar(r.by) : mikaAvatar("xs");
  return `<li><time>${h(whenWords(r.at, now))}</time>${avatar}<span class="grow">${h(who)}${r.why ? ` · <span class="muted">${h(r.why)}</span>` : ""}</span><span class="tag ${h(cls)}">${h(label)}</span><span class="sv-mes-go">${r.session ? `<a class="btn xs ghost" href="${sessionHash(r.session)}">${ico("play", "xs")}${tr`Rejouer`}</a>` : ""}</span></li>`;
}

export function procedureDetail(m: MachineDetail, p: Procedure, runs: readonly ProcedureRun[] | null, now: number): string {
  const proposed = p.state === "proposee";
  const by = proposed ? tr`proposée par ${whoInline(p.proposed_by)} ${ago(p.updated, now)}`
    : tr`écrite par ${whoInline(p.proposed_by)}, validée ${ago(p.validated_at, now)}${p.validated_by && !p.validated_by.me ? tr` par ${whoInline(p.validated_by)}` : ""}`;
  const account = p.account ? ` · ${tr`compte <code>${h(p.account.user)}</code>`}`
    : p.runs_as ? ` · ${tr`compte <code>${h(p.runs_as.user)}</code> (le premier dont Mika peut se servir)`}` : tr(" · aucun compte dont Mika peut se servir");
  const why = p.why
    ? isHer(p.proposed_by)
      ? `<div class="mika-note">${mikaAvatar("sm")}<div class="mn-body"><span class="mn-title">${ico("sparkle", "xs")}${tr`Pourquoi elle la propose`}</span><span class="small">${h(p.why)}</span></div></div>`
      : `<p class="small text-2">${h(p.why)}</p>`
    : "";
  const canLaunch = connects(m.level);
  const launchTitle = canLaunch ? tr("Elle part par Mika, sur ton geste : sa session paraît dans Sessions") : tr`Mika est « ${levelOf(m.level).label} » ici : une procédure part par elle, à partir de « Sur ton accord » (Accès)`;
  const note = proposed
    ? tr`Une fois validée, elle se lance d'un geste ici, ou sur un seul accord quand Mika la demande${p.daily_at !== null ? tr`, et chaque jour à ${dailyWords(p.daily_at)}` : ""}. Si tu la modifies, c'est ta version qu'on valide.`
    : tr`${p.daily_at !== null ? tr`Chaque jour à ${dailyWords(p.daily_at)}, sans carte` : tr("À la demande")}. Une procédure validée part comme un tout : tu ne valides pas chaque commande ; elle s'arrête à la première qui échoue.`;
  const edit = m.can.procedures ? `<button class="btn sm" type="button" data-sv-proc-edit="${p.id}">${ico("pen", "sm")}${tr`Modifier`}</button>` : "";
  const more = m.can.validate || m.can.procedures ? `<button class="btn sm icon" type="button" data-sv-proc-more="${p.id}" title="${tr`Plus`}" aria-label="${tr`Plus`}">${ico("more", "sm")}</button>` : "";
  const buttons = m.can.validate
    ? proposed
      ? `<button class="btn primary sm" type="button" data-sv-proc-validate="${p.id}">${ico("check", "sm")}${tr`Valider`}</button><button class="btn sm" type="button" data-sv-proc-validate-launch="${p.id}"${canLaunch ? "" : ` disabled title="${h(launchTitle)}"`}>${ico("play", "sm")}${tr`Valider et lancer`}</button>${edit}<button class="btn sm ghost danger" type="button" data-sv-proc-refuse="${p.id}">${tr`Refuser`}</button>${more}`
      : `<button class="btn primary sm" type="button" data-sv-proc-launch="${p.id}"${canLaunch ? ` title="${h(launchTitle)}"` : ` disabled title="${h(launchTitle)}"`}>${ico("play", "sm")}${tr`Lancer`}</button>${edit}${more}`
    : `${edit}${m.can.procedures ? more : ""}${!m.can.procedures ? `<span class="small muted">${proposed ? tr`À valider par ${h(ownerName(m))}.` : tr`Validée par ${h(ownerName(m))} : elle la lance.`}</span>` : ""}`;
  const history = runs === null ? `<p class="small muted">${tr`Chargement…`}</p>`
    : runs.length ? `<ol>${runs.map((r) => runRow(r, now)).join("")}</ol>` : `<p class="small muted">${tr`Jamais lancée.`}</p>`;
  return `<div class="sv-vd"><div class="sv-vd-h"><div class="grow"><h3>${h(p.name)}</h3><p class="small muted">${h(by)}${account}</p></div>
      ${proposed ? `<span class="tag${isHer(p.proposed_by) ? " mika" : " warn"}">${tr`à valider`}</span>` : `<span class="tag ok">${tr`validée`}</span>`}${p.daily_at !== null ? `<span class="tag">${ico("clock", "xs")}${h(dailyWords(p.daily_at))}</span>` : ""}</div>
    ${why}
    <ol class="sv-steps">${p.steps.map((c, i) => `<li><span class="sv-step-n">${i + 1}</span><pre class="sv-code"><span class="st-d">$ </span>${h(c)}</pre></li>`).join("")}</ol>
    <p class="small text-2">${h(note)}</p>
    <div class="row wrap">${buttons}</div>
    <div class="sv-mes"><b class="small">${tr`Historique`}</b>${history}</div></div>`;
}

export function proceduresMarkup(m: MachineDetail, chosen: number | null, runs: readonly ProcedureRun[] | null, now: number): string {
  if (!m.procedures.length) {
    return `<div class="sv-body"><div class="empty sv-empty-sm">${ico("list-check")}<b>${tr`Aucune procédure`}</b><p>${tr`Une procédure est une suite de commandes nommée (« Mettre à jour », « Redémarrer nginx »), écrite par toi ou proposée par Mika, puis validée.`}</p>${m.can.procedures ? `<button class="btn sm" type="button" data-sv-proc-new>${ico("plus", "sm")}${tr`Nouvelle procédure`}</button>` : ""}</div></div>`;
  }
  const p = m.procedures.find((y) => y.id === chosen) ?? m.procedures.find((y) => y.state === "proposee") ?? m.procedures[0];
  return `<div class="sv-two${chosen ? " choisi" : ""}"><div class="sv-two-l"><div class="sv-two-h"><b>${tr`Ses procédures`}</b>${m.can.procedures ? `<button class="btn xs" type="button" data-sv-proc-new>${ico("plus", "xs")}${tr`Nouvelle`}</button>` : ""}</div>
      ${m.procedures.map((y) => `<a class="sv-vli ${y.state}${y === p ? " on" : ""}" href="${machineHash(m.id, "procedures", y.id)}"><span class="sv-vli-dot">${y.state === "proposee" ? ico("sparkle", "xs") : ico("list-check", "xs")}</span>
        <span class="grow"><b>${h(y.name)}</b><small>${h(procWhen(y, now))}</small></span><span class="sv-vli-v small">${tr`${y.steps.length} étape${many(y.steps.length) ? "s" : ""}`}</span></a>`).join("")}</div>
    <div class="sv-two-r"><a class="btn sm ghost sv-two-back" href="${machineHash(m.id, "procedures")}">${ico("chev-left", "sm")}${tr`Ses procédures`}</a>${procedureDetail(m, p, runs, now)}</div></div>`;
}

/** La procédure que montre l'onglet : celle de la route, sinon la première à valider, sinon la première. */
export function shownProcedure(m: MachineDetail, chosen: number | null): Procedure | null {
  return m.procedures.find((y) => y.id === chosen) ?? m.procedures.find((y) => y.state === "proposee") ?? m.procedures[0] ?? null;
}

// ── Accès ────────────────────────────────────────────────────────────

const KIND_WORDS: Record<string, [string, IconName]> = {
  ssh: [tr("clé SSH"), "terminal"], login: [tr("mot de passe"), "key"], cle: [tr("clé d'API"), "key"],
};

function accountRow(m: MachineDetail, a: ServerAccount, now: number): string {
  const [kindLabel, kindIcon] = KIND_WORDS[a.entry.kind] ?? [tr("entrée du coffre"), "key"];
  const secret = a.entry.missing
    ? `<span class="tag warn">${ico("alert", "xs")}${tr`son entrée n'est plus dans le coffre`}</span>`
    : a.entry.seen
      ? `<a href="#coffre/tout/${a.entry.id}" title="${tr`Dans le coffre`}">${ico(kindIcon, "xs")}${h(a.entry.name)}</a><span class="small muted">${h(kindLabel)}</span>`
      : `${ico("lock", "xs")}<span class="muted">${tr`une entrée du coffre de ${h(ownerName(m))}`}</span>`;
  const forHer = !a.people_only && connects(m.level);
  const actions = m.can.accounts
    ? `<span class="sv-cpt-act"><button class="btn xs ghost" type="button" data-sv-account-edit="${a.id}">${ico("pen", "xs")}${tr`Modifier`}</button><button class="btn xs ghost danger" type="button" data-sv-account-drop="${a.id}" data-sv-user="${h(a.user)}">${tr`Retirer`}</button></span>`
    : "";
  return `<div class="sv-compte"><span class="sv-cpt-id"><code>${h(a.user)}</code>${a.people_only ? `<span class="tag warn" title="${tr`Mika ne s'en sert jamais`}">${ico("user", "xs")}${tr`réservé aux personnes`}</span>` : ""}${forHer ? `<span class="tag mika">${tr`Mika s'en sert`}</span>` : ""}</span>
      <span class="sv-cpt-sec">${secret}</span>
      <span class="small muted sv-cpt-note">${a.note ? `${h(a.note)} · ` : ""}${tr`dernier usage : ${a.used ? h(whenWords(a.used, now)) : tr("jamais")}${actions}`}</span></div>`;
}

/** Où en est un relais : branché, sur quels réseaux ; sinon depuis quand on ne l'a pas vu. */
export function relayWords(r: Pick<Relay, "connected" | "seen" | "networks">, now: number): string {
  if (r.connected) return r.networks.length ? tr`branché, sur ${r.networks.slice(0, 3).join(", ")}` : tr("branché");
  return r.seen ? tr`débranché, vu ${dayAndClock(r.seen, now)} : rien ne passe par lui tant qu'il n'est pas revenu` : tr("jamais branché : rien ne passe par lui d'ici là");
}

/** Les relais à choisir (la fiche et le formulaire d'une machine). */
export function relayOptions(relays: readonly Relay[], chosen: number): string {
  return relays.map((r) => `<option value="${r.id}"${r.id === chosen ? " selected" : ""}>${h(r.connected ? r.name : tr`${r.name} (débranché)`)}</option>`).join("");
}

/** La route par un relais (ADR 0392) : son propriétaire choisit lequel des siens ; les autres le lisent, comme lui tant
 *  que ses relais ne sont pas lus. Rien sans relais. */
function relayRouteMarkup(m: MachineDetail, relays: Relay[] | null, now: number): string {
  const on = relayOf(m);
  const mine = m.mine && m.can.address ? relays ?? [] : [];
  const picked = on ? mine.find((r) => r.id === on.via?.id) : mine[0];
  if (picked) {
    return `<div class="sv-route"><input type="checkbox" id="sv-r-relais"${on ? " checked" : ""} data-sv-route="${relayRoute(picked.id)}"><span>${ico("sv-relais", "sm")}<span class="sv-route-l"><label for="sv-r-relais"><b>${tr`Par un relais`}</b></label><select class="sm-select" data-sv-relay aria-label="${tr`Le relais`}">${relayOptions(mine, picked.id)}</select></span><small data-sv-relay-says>${h(relayWords(picked, now))}</small></span></div>`;
  }
  return on ? `<label class="sv-route"><input type="checkbox" checked disabled><span>${ico("sv-relais", "sm")}<b>${tr`Par le relais « ${h(on.via?.name || "")} »`}</b></span></label>` : "";
}

export function accessMarkup(m: MachineDetail, now: number, relays: Relay[] | null = null): string {
  const owner = m.mine;
  const ownerShort = ownerName(m);
  const level = levelOf(m.level);
  const accounts = `<section class="sv-acc-sec"><h3 class="sv-h3">${tr`Comptes`} <span class="cnt">${m.accounts.length}</span>${m.can.accounts ? `<button class="btn xs sv-h3-b" type="button" data-sv-account-new>${ico("plus", "xs")}${tr`Ajouter`}</button>` : ""}</h3>
      ${m.accounts.length ? `<div class="sv-comptes">${m.accounts.map((a) => accountRow(m, a, now)).join("")}</div>` : `<p class="small muted">${m.can.accounts ? tr("Aucun compte : ajoute celui avec lequel le serveur s'y connecte.") : tr("Aucun compte ne t'est ouvert ici.")}</p>`}
      <p class="small muted">${ico("lock", "xs")}${tr`Le secret vient du coffre${owner ? "" : tr` de ${h(ownerShort)}`} : le serveur s'authentifie, personne ne le tape${owner ? "" : tr(", et tu ne le vois jamais")}.`}</p></section>`;
  const server = m.routes.some((r) => r.kind === "serveur");
  const jumps = m.routes.filter((r) => r.kind === "rebond");
  const local = m.local.open ? tr` · ${h(m.host)} est une adresse locale : ouverte${m.local.by ? tr` par ${h(whoInline(m.local.by))}` : ""}` : "";
  const routes = `<section class="sv-acc-sec"><h3 class="sv-h3">${tr`Routes`}</h3>
      <div class="sv-routes">${jumps.map((r) => `<label class="sv-route"><input type="checkbox" checked data-sv-route="${h(r.route)}"${m.can.address ? "" : " disabled"}><span>${ico("link", "sm")}<b>${tr`Rebond par ${h(r.via?.name || "")}`}</b><small>${tr`à travers la connexion à « ${h(r.via?.name || "")} » : comme <code>ssh -J</code>`}</small></span></label>`).join("")}
        <label class="sv-route"><input type="checkbox"${server ? " checked" : ""} data-sv-route="serveur"${m.can.address ? "" : " disabled"}><span>${ico("server", "sm")}<b>${tr`Par le serveur`}</b><small>${tr`une connexion directe depuis le serveur de Mika${local}`}</small></span></label>
        ${relayRouteMarkup(m, relays, now)}</div>
      <p class="small muted">${tr`D'elle-même, Mika ne part que par ces routes, ou par une session que tu as ouverte, tant qu'elle reste ouverte.${owner ? "" : tr` Ses routes, son adresse et sa clé d'hôte, seul ${h(ownerShort)} les change.`}`}</p></section>`;
  const k = m.host_key;
  const hostKey = `<section class="sv-acc-sec"><h3 class="sv-h3">${tr`Clé d'hôte`}</h3>
      ${k && k.state === "confirmee"
    ? `<div class="sv-fp"><span class="tag">${h(k.algorithm)}</span><code>${h(k.fingerprint)}</code><button class="btn xs icon ghost" type="button" data-sv-copy="${h(k.fingerprint)}" data-sv-copy-what="l'empreinte" title="${tr`Copier`}">${ico("copy", "xs")}</button></div>
        <p class="small muted">${ico("shield-check", "xs")}${tr`Confirmée ${h(ago(k.decided_at, now))}${k.decided_by ? tr` par ${h(whoInline(k.decided_by))}` : ""}. Si elle change, la connexion est refusée et ${owner ? tr("tu es prévenu") : tr`${h(ownerShort)} est prévenu·e`} ; Mika ne la confirme jamais.`}</p>${m.can.host_key ? `<div><button class="btn xs ghost danger" type="button" data-sv-forget-key>${tr`Oublier cette clé`}</button></div>` : ""}`
    : `<div class="sv-alert warn">${ico("sv-empreinte", "sm")}<div class="grow"><b>${k?.state === "changee" ? tr("Changée : la connexion est refusée") : tr("Pas encore confirmée")}</b><span class="small">${k?.state === "changee" ? tr`Vue : ${h(k.fingerprint)}. ${owner ? tr("Vérifie-la sur la machine avant de l'accepter, à la connexion.") : tr`À confirmer par ${h(ownerShort)}, son propriétaire.`}` : owner ? tr("Elle le sera à ta première connexion.") : tr`À confirmer par ${h(ownerShort)}, son propriétaire, à sa première connexion.`}</span></div>${m.can.connect && owner ? `<button class="btn sm" type="button" data-sv-connect="${m.id}">${tr`Se connecter`}</button>` : ""}</div>`}</section>`;
  const mika = `<section class="sv-acc-sec"><h3 class="sv-h3">${ico("sparkle", "sm")}${tr`Ce que Mika peut y faire`}</h3>
      ${m.can.level
    ? `<div class="seg mika sv-seg" data-seg="sv-mika" role="group" aria-label="${tr`Le niveau de Mika`}">${LEVELS.map((l) => `<button type="button" data-v="${l.code}" aria-pressed="${l.code === m.level}">${ico(l.icon, "xs")}${h(l.label)}</button>`).join("")}</div>
        <p class="sv-explique">${h(level.says)}</p>`
    : `<p class="small">${tr`Réglé par ${h(ownerShort)} : ${levelChip(m.level)}`}</p><p class="small">${h(level.says)}</p><p class="small muted">${tr`C'est ${h(ownerShort)} qui décide ce que Mika fait de cette machine, même quand tu l'administres.`}</p>`}
      ${sensitiveBlock(m)}</section>`;
  const shares = owner
    ? `<section class="sv-acc-sec"><h3 class="sv-h3">${tr`Partages`} <span class="cnt">${m.shares.length}</span><button class="btn xs sv-h3-b" type="button" data-sv-share>${ico("user-plus", "xs")}${tr`Partager`}</button></h3>
      ${m.shares.length ? `<ul class="cf-people">${m.shares.map((s) => `<li>${whoAvatar(s.person, "sm")}<span class="grow"><b>${h(whoName(s.person, true))}</b><small>${s.account ? tr`compte ${h(s.account.user)}` : tr("tous ses comptes")}</small></span>
        <div class="seg" data-seg="sv-share-level" data-sv-share-id="${s.id}" data-sv-person="${h(s.person.key)}" data-sv-account="${s.account?.id ?? 0}" role="group"><button type="button" data-v="connecter" aria-pressed="${s.level === "connecter"}">${tr`Se connecter`}</button><button type="button" data-v="administrer" aria-pressed="${s.level === "administrer"}">${tr`Administrer`}</button></div><button class="btn xs ghost danger" type="button" data-sv-unshare="${s.id}" data-sv-who="${h(whoName(s.person))}">${tr`Retirer`}</button></li>`).join("")}</ul>`
    : `<p class="small muted">${tr`Personne d'autre que toi.`}</p>`}
      <p class="small muted">${tr`Se connecter : ouvrir un terminal sur le compte partagé, sans jamais voir son secret. Administrer : en plus, régler ses comptes et ses procédures ; son adresse, ses routes et sa clé d'hôte restent à toi.`}</p></section>`
    : `<section class="sv-acc-sec"><h3 class="sv-h3">${tr`Partage`}</h3>
      <ul class="cf-people"><li>${whoAvatar(m.owner, "sm")}<span class="grow"><b>${h(whoName(m.owner, true))}</b><small>${tr`propriétaire · te la partage`}</small></span><span class="tag accent">${m.access === "administrer" ? tr("Administrer") : trc("machine", "Se connecter")}</span></li></ul>
      <p class="small muted">${m.access === "administrer" ? tr("Tu t'y connectes et tu la règles (comptes, procédures) ; son adresse, ses routes, sa clé d'hôte et les sessions des autres restent à ") + h(ownerShort) + "." : tr("Tu t'y connectes sans jamais voir le secret du compte ; tes sessions s'enregistrent, et ") + h(ownerShort) + tr(" peut les relire.")}</p>
      ${m.my_share ? `<div><button class="btn sm ghost danger" type="button" data-sv-quit="${m.my_share}">${ico("x", "sm")}${tr`Ne plus la recevoir`}</button></div>` : ""}</section>`;
  return `<div class="sv-body sv-acces"><div class="sv-acc-col">${accounts}${routes}${hostKey}</div><div class="sv-acc-col">${mika}${shares}</div></div>`;
}

function sensitiveBlock(m: MachineDetail): string {
  const owner = m.can.sensitive;
  const chips = [
    ...m.sensitive.defaults.filter((d) => !d.removed).map((d) => `<span class="sv-sens-c" title="${tr`${h(d.why)} · par défaut`}"><code>${h(d.label)}</code>${owner ? `<button type="button" data-sv-sens-remove="${h(d.key)}" title="${tr`Retirer pour cette machine`}">${ico("x", "xs")}</button>` : ""}</span>`),
    ...m.sensitive.added.map((a) => `<span class="sv-sens-c ici" title="${tr`${h(a.why || a.pattern)} · ajoutée pour cette machine`}"><code>${h(a.pattern)}</code><small>${tr`ici`}</small>${owner ? `<button type="button" data-sv-sens-drop="${a.id}" title="${tr`Retirer`}">${ico("x", "xs")}</button>` : ""}</span>`),
  ];
  const removed = m.sensitive.defaults.filter((d) => d.removed);
  return `<div class="sv-sens"><div class="row"><b class="small grow">${tr`Commandes sensibles · toujours sur ${owner ? tr("ton accord") : tr`l'accord de ${h(ownerName(m))}`}`}</b>${owner ? `<button class="btn xs" type="button" data-sv-sens-add>${ico("plus", "xs")}${tr`Ajouter`}</button>` : ""}</div>
      <div class="sv-sens-l">${chips.join("")}</div>
      ${removed.length ? `<p class="small muted sv-sens-off">${tr`Retirées pour cette machine :`} ${removed.map((d) => `<span class="sv-sens-c off" title="${h(d.why)}"><code>${h(d.label)}</code>${owner && d.rule ? `<button type="button" data-sv-sens-drop="${d.rule}" title="${tr`La remettre`}">${ico("history", "xs")}</button>` : ""}</span>`).join(" ")}</p>` : ""}
      <p class="small muted">${tr`Même au niveau « Seule », et même pendant 30 min accordées. C'est un filet, pas une garantie : la vraie limite est le compte que ${owner ? tr("tu lui donnes") : tr`${h(ownerName(m))} lui donne`}. La liste par défaut est dans <a href="#parametres/serveurs">Paramètres › Serveurs</a>.`}</p></div>`;
}
