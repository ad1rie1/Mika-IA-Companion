/**
 * Paramètres › Agendas (ADR 0309, lot 6 ; la maquette validée `maquette/ecrans/agenda-parametres.js`) : ses comptes
 * d'agenda — son agenda du système, ceux qu'elle branche —, ce qu'on lui partage et l'agenda de Mika ; la fiche d'un
 * compte (le compte, ses agendas, leurs partages) ; « Brancher un agenda » avec un parcours par sorte : un agenda de ce
 * serveur, Google (l'adresse de retour collée, ou le retour direct), Outlook.com / Microsoft 365 (un code, sa fin
 * poussée par le direct), CalDAV (essayé, puis choisi), un abonnement iCal. Les données : `protocole-moi.md` § 13.
 *
 * Adresses : `#parametres/agendas`, `#parametres/agendas/<compte>`, `#parametres/agendas/brancher[/<sorte>[/<compte>]]`
 * (le compte : se reconnecter, ou un parcours repris). Un réglage d'agenda (son nom, « À quoi il sert », sa couleur,
 * « Dans l'Agenda », « Mika te le rappelle ») part tout de suite ; le nom d'un compte, son serveur, par la barre
 * d'enregistrement. « À quoi il sert » (ADR 0328, la maquette `maquette/ecrans/agenda-description.js`) : ce que son
 * propriétaire écrit pour Mika, sous le nom de chaque agenda ; « Modifier » du menu d'un agenda y mène (`aboutRoute`).
 */
import { locale, many, quoted, tr } from "../../lang/tr";
import type { AgendaAccount, AgendaCalendar, Accounts, TriedCalendar } from "../../api/agenda";
import {
  ABOUT_MAX,
  disconnectAccount,
  googleFinish,
  googleStart,
  microsoftStart,
  newCalendar,
  removeAccount,
  saveAccount,
  saveCalendar,
  syncAccount,
  tryCaldav,
} from "../../api/agenda";
import { ApiError } from "../../api/moi";
import { mikaAvatar } from "../../mika/face";
import { $, $$, h } from "../../shell/dom";
import { closeModal, openMenu, openModal, toast } from "../../shell/float";
import { ico, type IconName } from "../../shell/icons";
import { ago, confirmModal, failureText, newNonce, toastFailure } from "../../shared/kit";
import * as store from "../../shared/store";
import { hiddenHere, setShown } from "./display";
import { colorOf, mikaReminderWords, MIKA_REMINDERS, PALETTE, rightsSummary, withShownNames } from "./model";
import { backLink, fieldErrors, password, row, section, showRefusal, subTabs, text } from "../../shared/settings";
import type { FormValue, Host, Page } from "../../shared/settings";

const TAB = "#parametres/agendas";
const KINDS: Record<string, { long: string; icon: IconName; help: string }> = {
  systeme: { long: tr("Agenda du système"), icon: "server", help: tr("Sur ce serveur : rien ne sort d'ici. Chaque personne qui a un compte a déjà « Mon agenda ».") },
  google: { long: tr("Google Agenda"), icon: "globe", help: tr("Autorise Mika chez Google, puis colle l’adresse de retour si Mika te la demande.") },
  microsoft: { long: tr("Outlook.com / Microsoft 365"), icon: "key", help: tr("Code pour un compte personnel. Pour Microsoft 365, configure d’abord l’annuaire via l’API de Mika.") },
  caldav: { long: tr("CalDAV"), icon: "server", help: tr("Une adresse, un identifiant, un mot de passe d'application. Outlook pro par DavMail, iCloud, Nextcloud, Fastmail.") },
  ical: { long: tr("Abonnement iCal"), icon: "link", help: tr("Une adresse .ics, en lecture seule : jours fériés, adresse secrète d'un agenda.") },
};
const ORDER = ["systeme", "google", "microsoft", "caldav", "ical"] as const;

/** Où en est un parcours « Brancher » (il survit aux dessins, pas à un autre parcours). */
interface Flow {
  key: string;
  kind: string;
  account: string;
  step: number;
  url: string;
  direct: boolean;
  code: string;
  until: number;
  service: string;
  tried: TriedCalendar[];
  values: { url: string; username: string; password: string; label: string; address: string; name: string; color: string; reminder: string };
  error: string;
  synced: boolean;
}

let flow: Flow | null = null;
/** Le corps de la page, déjà écouté (`after` vient après chaque dessin : une seule fois par corps). */
const listened = new WeakSet<HTMLElement>();

/** Les champs d'un agenda qui partent quand on les quitte : son nom, « À quoi il sert ». */
const TYPED = "[data-agnom], [data-agdesc]";
type Typed = HTMLInputElement | HTMLTextAreaElement;
/** Le champ d'un agenda où l'on écrit, ce qu'on y a tapé et le curseur : l'envoi d'un champ voisin, ou le direct,
 *  redessinent la page, qui le lui rend tel quel. */
let typing: { account: string; attr: "agnom" | "agdesc"; calendar: string; value: string; start: number; end: number } | null = null;
/** « Modifier » du menu d'un agenda (l'écran Agenda) : la fiche de son compte s'ouvre sur « Ses agendas », le curseur
 *  dans son « À quoi il sert ». */
let wanted: { account: string; calendar: string } | null = null;

const ABOUT_HELP = tr("« À quoi il sert » est écrit pour Mika : elle s'en sert pour comprendre tes rendez-vous et choisir "
  + "où en ajouter. Il reste ici, rien ne part chez le fournisseur. Elle le lit aussi avec ceux à qui tu partages "
  + "l'agenda, qui le voient sans pouvoir le changer. Si tu y nommes quelqu'un, l'oublier ne retire pas son nom d'ici.");

/** L'adresse de « Modifier », dans le menu ⋯ d'un agenda de l'écran Agenda (ADR 0328) : la fiche de son compte, qui
 *  s'ouvrira sur « Ses agendas », le curseur dans son « À quoi il sert ». */
export function aboutRoute(cal: Pick<AgendaCalendar, "account" | "key">): string {
  wanted = { account: cal.account, calendar: cal.key };
  return `${TAB}/${encodeURIComponent(cal.account)}`;
}

function accounts(): Accounts | null {
  return store.agendaAccounts.value;
}

function accountOf(key: string): AgendaAccount | undefined {
  return accounts()?.accounts.find((a) => a.key === key);
}

function kindLong(a: AgendaAccount): string {
  return KINDS[a.kind]?.long ?? a.kind_label;
}

function kindIcon(kind: string): string {
  return `<span class="acc-ico ag-acc-ico s-${h(kind)}">${ico(KINDS[kind]?.icon ?? "agenda")}</span>`;
}

/** Ce que Mika fait d'un agenda, en une ligne (son tableau, lu à part). */
function summaryOf(c: AgendaCalendar): string {
  const t = store.agendaRights.get(c.key).value;
  return t ? rightsSummary(t, store.me.value?.person ?? "", c.shares ?? [], c.writable) : "";
}

function swatch(color: string, cls = ""): string {
  return `<span class="ag-sw${cls ? ` ${cls}` : ""}" style="--c:var(--ag-${h(color)})"></span>`;
}

/** L'état d'un compte en mots : `[ton, mots]`. */
function stateOf(a: AgendaAccount): [string, string] {
  if (a.system) return ["ok", tr("à jour")];
  if (!a.enabled) return ["", tr("décoché")];
  if ((a.kind === "google" || a.kind === "microsoft") && a.signin?.state !== "connectee") return ["warn", tr("à connecter")];
  if (a.error) return ["warn", tr("en panne")];
  if (!a.synced_at) return ["", tr("pas encore synchronisé")];
  return ["ok", a.kind === "ical" ? "relu" : tr("synchronisé")];
}

function syncWords(a: AgendaAccount, now: number): string {
  if (a.system) return tr("Toujours à jour : il est sur ce serveur.");
  if (!a.synced_at) return a.tried_at ? tr`Dernier essai ${ago(a.tried_at, now)}` : tr("Pas encore synchronisé.");
  return `${a.kind === "ical" ? tr("Relu") : tr("Synchronisé")} ${ago(a.synced_at, now)}.`;
}

function needsSignin(a: AgendaAccount): boolean {
  return (a.kind === "google" || a.kind === "microsoft") && a.signin?.state !== "connectee";
}

// ── la liste ─────────────────────────────────────────────────────────

function accountCard(a: AgendaAccount, now: number): string {
  const [tone, words] = stateOf(a);
  const calChips = a.calendars.map((c) => `<span class="ag-acc-cal${c.hidden ? " off" : ""}" title="${c.hidden ? tr("Pas dans l'Agenda : Mika ne s'en sert pas") : tr("Dans l'Agenda")}">${swatch(colorOf(c))}${h(c.name)}${c.hidden ? ` <i>${tr`masqué`}</i>` : ""}${c.reminder !== "non" ? `<span class="ag-acc-r" title="${tr`Mika te le rappelle`}">${ico("bell", "xs")}${h(mikaReminderWords(c.reminder))}</span>` : ""}</span>`).join("");
  const err = a.error && !a.system ? `<p class="small warn-txt ag-acc-err">${ico("alert", "xs")}${h(a.error)}</p>` : `<p class="small muted">${h(syncWords(a, now))}</p>`;
  const first = a.calendars.find((c) => !c.hidden && c.can.rights);
  return `<div class="acc-card ag-acc">${kindIcon(a.kind)}
    <div class="grow"><div class="row wrap"><b>${h(a.label)}</b>${a.address ? `<span class="muted ellipsis ag-acc-adr">${h(a.address)}</span>` : ""}</div>
      <div class="row wrap acc-tags"><span class="tag ${tone}">${h(words)}</span><span class="tag">${h(kindLong(a))}</span><span class="tag accent">${tr`à toi`}</span></div>
      ${calChips ? `<div class="ag-acc-cals">${calChips}</div>` : ""}
      ${err}
      ${first ? `<p class="small ag-acc-mika">${ico("sparkle", "xs")}<span>${h(summaryOf(first) || tr`Ce que Mika fait de « ${first.name} » se règle dans son tableau`)}${a.calendars.filter((c) => !c.hidden).length > 1 ? ` (${quoted(h(first.name))})` : ""} · <a href="#outils/droits/${encodeURIComponent(`ag:${first.key}`)}">${tr`Ses droits`}</a></span></p>` : ""}</div>
    ${needsSignin(a) ? `<a class="btn sm primary" href="${TAB}/brancher/${a.kind}/${encodeURIComponent(a.key)}">${ico("key", "sm")}${a.signin?.state === "a_faire" && !a.synced_at ? tr("Se connecter") : tr("Se reconnecter")}</a>` : ""}
    <a class="btn sm" href="${TAB}/${encodeURIComponent(a.key)}">${tr`Régler`}</a>
    <button class="btn sm icon ghost" type="button" data-act="ag-cptmenu" data-account="${h(a.key)}" title="${tr`Plus`}" aria-label="${tr`Plus pour « ${h(a.label)} »`}">${ico("more", "sm")}</button></div>`;
}

function listView(now: number): string {
  const acc = accounts();
  const cals = store.agendaCalendars.value?.calendars ?? [];
  const shared = withShownNames(cals.filter((c) => c.group === "shared"));
  const zone = store.agendaCalendars.value?.zone ?? "";
  const off = hiddenHere();
  const sharedCards = shared.map((c) => `<div class="acc-card">${swatch(colorOf(c), "lg")}<div class="grow"><div class="row"><b>${h(c.name)}</b><span class="tag">${h(c.level === "lire" ? tr("lire") : c.level === "preparer" ? tr("lire et préparer") : tr("s'en servir"))}</span></div>
      <p class="small muted">${tr`${h(c.owner_name || tr("Son propriétaire"))} te l'a ouvert. Tu le vois dans l'Agenda${c.level === "servir" ? tr(" et tu t'en sers") : tr(" ; tu n'y changes rien")}.`}</p></div>
    <a class="btn sm" href="#agenda/semaine">${tr`Ouvrir`}</a><label class="row small ag-vis"><span class="switch"><input type="checkbox" data-agvis="${h(c.key)}"${off.has(c.key) ? "" : " checked"}><i></i></span>${tr`Dans l'Agenda`}</label></div>`).join("");
  return `<div class="set-page">
    <p class="lede">${tr`Tes agendas, d'où qu'ils viennent : celui de ce serveur, Google, Outlook, un serveur CalDAV, un abonnement. Tu les vois tous dans l'Agenda ; Mika s'en sert selon ce que tu règles ici et dans Outils › Droits. Un compte n'est qu'à toi, sauf si tu partages ses agendas.`}</p>
    <h2 class="section-title">${tr`Tes comptes`} <span class="cnt">${acc?.accounts.length ?? 0}</span></h2>
    <div class="acc-cards">${(acc?.accounts ?? []).map((a) => accountCard(a, now)).join("")}</div>
    ${shared.length ? `<h2 class="section-title shared-title">${tr`Partagé avec toi`} <span class="cnt">${shared.length}</span></h2><div class="acc-cards">${sharedCards}</div>` : ""}
    <h2 class="section-title shared-title">${tr`L'agenda de Mika`}</h2>
    <div class="acc-cards"><div class="acc-card ag-mika-card">${mikaAvatar("lg")}<div class="grow"><b>${tr`L'agenda de Mika`}</b>
      <p class="small text-2">${tr`Ce qu'elle t'a promis pour une date, et ce qu'elle retient de ta vie à venir, montrés comme un agenda, en lecture seule. Rien n'y est recopié : c'est sa mémoire. On le corrige en le lui disant.`}</p>
      <p class="small muted">${tr`Elle ne te montre que ce qui te concerne : ce que d'autres lui confient n'y paraît jamais.`}</p></div>
      <label class="row small ag-vis"><span class="switch"><input type="checkbox" data-agvis="mika"${off.has("mika") ? "" : " checked"}><i></i></span>${tr`Dans l'Agenda`}</label></div></div>
    <section class="set-sec"><div class="set-sec-head"><h2>${tr`Pour tous tes agendas`}</h2></div><div class="set-grid two">
      ${row(tr("Fuseau horaire"), tr("Celui de ce serveur : l'Agenda s'y lit, et ce que tu écris s'y dit, sauf un autre choisi pour un événement."), `<span class="tag">${h(zone || "—")}</span>`)}
      ${row(tr("Ce qui se synchronise"), tr("Les 90 derniers jours et l'année qui vient."), `<span class="tag">${tr`90 jours derrière · 1 an devant`}</span>`)}
      ${acc?.max !== null && acc?.max !== undefined ? row(tr("Combien de comptes"), tr("Ceux que tu branches, en plus de ton agenda du système."), `<span class="tag">${tr`${acc.max} au plus`}</span>`) : ""}
    </div></section>
  </div>`;
}

// ── la fiche d'un compte ─────────────────────────────────────────────

function connection(a: AgendaAccount): string {
  if (a.system) return row(tr("Connexion"), tr("Rien à brancher : il est sur ce serveur."), `<span class="tag ok">${tr`sur ce serveur`}</span><span class="small muted">${tr`rien ne sort d'ici`}</span>`);
  if (a.kind === "google" || a.kind === "microsoft") {
    const signed = a.signin?.state === "connectee";
    const who = a.kind === "google" ? tr("Compte Google") : tr("Compte Microsoft");
    const help = a.kind === "google" ? tr("Par l'application Google de ce serveur (OAuth 2), réglée par l'opérateur.") : tr("Par un code à entrer chez Microsoft, avec l'application Microsoft de ce serveur.");
    return row(who, help, `<span class="tag ${signed ? "ok" : "warn"}">${signed ? tr("connecté") : a.signin?.state === "en_attente" ? tr("en attente") : tr("à connecter")}</span>
      <a class="btn xs${signed ? "" : " primary"}" href="${TAB}/brancher/${a.kind}/${encodeURIComponent(a.key)}">${signed ? tr("Se reconnecter") : tr`${ico("key", "xs")}Se connecter`}</a>
      ${signed ? `<button class="btn xs ghost danger" type="button" data-act="ag-deco" data-account="${h(a.key)}">${tr`Déconnecter`}</button>` : ""}`);
  }
  if (a.kind === "ical") {
    return row(tr("Adresse .ics"), tr("Lue telle quelle, en lecture seule. Une adresse secrète donne à lire tout l'agenda : elle ne se relit pas ici."), text("url", "", `class="mono" placeholder="${a.url_set ? tr("gardée — laisse vide pour ne pas la changer") : "https://…/basic.ics"}"`));
  }
  return row(tr("Adresse du serveur"), "", text("url", a.url, 'class="mono"'))
    + row(tr("Identifiant"), "", text("username", a.username))
    + row(tr("Mot de passe d'application"), tr("Scellé : il ne se relit plus. Le serveur ou l'identifiant changent : redonne-le."), `${password("password", a.secrets.password)}<button class="btn xs" type="button" data-act="ag-essai" data-account="${h(a.key)}">${ico("refresh", "xs")}${tr`Essayer`}</button>`);
}

function reminderSelect(c: AgendaCalendar): string {
  const def = c.reminder_set ? "" : ` (${mikaReminderWords(c.reminder)})`;
  return `<select class="sm-select ag-mika-sel" data-agrapp="${h(c.key)}" aria-label="${tr`Mika te le rappelle`}"><option value=""${c.reminder_set ? "" : " selected"}>${tr`Par défaut${h(def)}`}</option>${MIKA_REMINDERS.map(([k, l]) => `<option value="${k}"${c.reminder_set === k ? " selected" : ""}>${h(l)}</option>`).join("")}</select>`;
}

function aboutCount(text: string): string {
  return `${text.length} / ${ABOUT_MAX}`;
}

/** « À quoi il sert », sous le nom d'un agenda (ADR 0328) : il grandit avec son texte, son compte de caractères se
 *  montre quand il a le curseur ; il part quand on le quitte, comme le nom. Son propriétaire seul l'écrit
 *  (`can.describe`) : sinon, il se lit. */
function aboutField(c: AgendaCalendar): string {
  const about = c.about ?? "";
  const label = `aria-label="${tr`À quoi sert « ${h(c.name)} », pour Mika`}"`;
  if (!c.can.describe) {
    return `<div class="ag-desc-wrap"><textarea class="ag-desc-in" rows="1" readonly data-agdesc="${h(c.key)}" placeholder="${tr`Rien d'écrit.`}" ${label}>${h(about)}</textarea></div>`;
  }
  return `<div class="ag-desc-wrap"><textarea class="ag-desc-in" rows="1" maxlength="${ABOUT_MAX}" data-agdesc="${h(c.key)}" placeholder="${tr`À quoi il sert, pour Mika…`}" ${label}>${h(about)}</textarea><span class="ag-desc-n">${aboutCount(about)}</span></div>`;
}

function calendarsTable(a: AgendaAccount): string {
  const rows = a.calendars.map((c) => `<tr><td><button class="ag-swbtn" type="button" data-act="ag-couleur" data-calendar="${h(c.key)}" title="${tr`Changer la couleur`}" aria-label="${tr`La couleur de « ${h(c.name)} »`}">${swatch(colorOf(c))}${ico("chev-down", "xs")}</button></td>
      <td><input value="${h(c.name)}" class="ag-nom-in" data-agnom="${h(c.key)}" aria-label="${tr`Le nom de l'agenda`}" maxlength="200">${c.primary ? ` <span class="tag">${tr`par défaut`}</span>` : ""}${c.provider_name ? `<div class="tiny muted">${tr`chez son fournisseur : ${h(c.provider_name)}`}</div>` : ""}${aboutField(c)}</td>
      <td><span class="switch"><input type="checkbox" data-agmasque="${h(c.key)}"${c.hidden ? "" : " checked"} aria-label="${tr`Dans l'Agenda`}"><i></i></span></td>
      <td>${reminderSelect(c)}</td>
      <td><span class="tag">${c.writable ? tr("lire et écrire") : tr("lire seulement")}</span></td>
      <td class="small">${c.can.rights ? `${h(summaryOf(c))}${summaryOf(c) ? " · " : ""}<a href="#outils/droits/${encodeURIComponent(`ag:${c.key}`)}">${tr`Ses droits`}</a>` : ""}${c.hidden ? ` <span class="muted">· ${tr`Pas dans l'Agenda : Mika ne s'en sert pas.`}</span>` : ""}</td></tr>`).join("");
  const create = a.system
    ? `<a class="btn xs" href="${TAB}/brancher/systeme">${ico("plus", "xs")}${tr`Créer un agenda`}</a>`
    : `${a.kind === "ical" ? "" : `<button class="btn xs" type="button" data-act="ag-sync" data-account="${h(a.key)}">${ico("refresh", "xs")}${tr`Chercher d'autres agendas sur ce compte`}</button>`}${a.abilities.calendars ? `<button class="btn xs" type="button" data-act="ag-nouvel" data-account="${h(a.key)}">${ico("plus", "xs")}${tr`Créer un agenda`}</button>` : ""}`;
  return `<div class="set-row full" data-ignore><div class="tbl-wrap"><table class="tbl ag-tbl"><thead><tr><th>${tr`Couleur`}</th><th>${tr`Agenda`}</th><th>${tr`Dans l'Agenda`}</th><th>${tr`Mika te le rappelle`}</th><th>${tr`On peut`}</th><th>${tr`Ce que Mika en fait`}</th></tr></thead><tbody>
    ${rows || `<tr><td colspan="6" class="muted small">${tr`Pas encore d'agenda : la synchronisation les apporte.`}</td></tr>`}</tbody></table></div>
    <div class="row tbl-help">${create}<span class="small muted">${tr`Un agenda masqué reste branché : il ne s'affiche plus, et Mika ne s'en sert plus. Renommer un agenda branché ne change son nom qu'ici.`}</span></div>
    <p class="small muted ag-desc-aide">${ico("sparkle", "xs")}<span>${h(ABOUT_HELP)}</span></p></div>`;
}

function sharesOf(a: AgendaAccount): string {
  const provider = a.kind === "google" ? tr("Google") : a.kind === "microsoft" ? tr("Microsoft") : a.kind === "caldav" ? tr("le serveur CalDAV") : "";
  const list = a.calendars.filter((c) => !c.hidden).map((c) => `<div class="ag-part">${swatch(colorOf(c))}<b>${h(c.name)}</b>
      <span class="grow row wrap">${(c.shares ?? []).length ? (c.shares ?? []).map((s) => `<span class="chip">${h(s.name)} · ${h(s.level === "lire" ? tr("lire") : s.level === "preparer" ? tr("lire et préparer") : tr("s'en servir"))}</span>`).join("") : `<span class="small muted">${tr`Personne`}</span>`}</span>
      ${c.can.share ? `<a class="btn xs" href="#agenda/partager/${encodeURIComponent(c.key)}">${ico("user-plus", "xs")}${tr`Partager…`}</a>` : ""}</div>`).join("");
  return `<div class="set-row full">${provider ? `<div class="info-line small">${ico("info", "sm")}<span>${tr`Un agenda se partage ici, dans Mika, avec une personne qui a un compte : elle le voit dans son Agenda de Mika. Ça ne change rien chez ${h(provider)}, et un partage fait chez ${h(provider)} ne se voit pas ici.`}</span></div>` : ""}
    <div class="ag-part-list">${list || `<div class="ag-part"><span class="small muted">${tr`Aucun agenda à partager.`}</span></div>`}</div></div>`;
}

function accountView(a: AgendaAccount, host: Host, now: number): string {
  const active = host.sub(`agenda:${a.key}`, "compte");
  const [tone, words] = stateOf(a);
  const tabs = subTabs(`agenda:${a.key}`, [["compte", tr("Le compte")], ["agendas", tr`Ses agendas (${a.calendars.length})`], ["partage", tr("Partage")]], active);
  const err = a.error && !a.system
    ? `<div class="ag-err">${ico("alert", "sm")}<span><b>${h(a.error)}</b><small>${h(syncWords(a, now))}</small></span>${needsSignin(a) ? `<a class="btn sm primary" href="${TAB}/brancher/${a.kind}/${encodeURIComponent(a.key)}">${ico("key", "sm")}${tr`Se reconnecter`}</a>` : ""}</div>`
    : `<p class="small muted ag-sync">${ico("refresh", "xs")}${h(syncWords(a, now))}</p>`;
  const compte = row(tr("Nom"), tr("Comme tu l'appelles, et comme elle l'appelle."), text("label", a.label, a.system ? "" : 'maxlength="200"'))
    + row(tr("À qui"), tr("Un compte est à toi : ses outils ne voient que les agendas de qui est en face."), `<span class="tag accent">${tr`à toi`}</span>`)
    + connection(a)
    + row(tr("Synchronisation"), a.kind === "ical" ? tr("Un abonnement se relit à son rythme.") : a.system ? "" : tr("Elle relit ce qui a changé de lui-même ; une modification part tout de suite."), `<span class="small text-2">${h(syncWords(a, now))}</span>${a.system ? "" : `<button class="btn xs" type="button" data-act="ag-sync" data-account="${h(a.key)}">${ico("refresh", "xs")}${tr`Synchroniser`}</button>`}`)
    + (a.system ? "" : row(tr("Retirer ce compte"), tr("Ses agendas disparaissent de ton Agenda et de ce que Mika voit ; rien n'est effacé chez le fournisseur."), `<button class="btn sm danger" type="button" data-act="ag-retirer" data-account="${h(a.key)}">${ico("trash", "sm")}${tr`Retirer`}</button>`));
  return `<form class="set-page" data-form data-agfiche="${h(a.key)}">
    ${backLink(TAB, tr("Agendas"))}
    <div class="fiche-head">${kindIcon(a.kind)}<div class="grow"><h2>${h(a.label)}</h2><p class="muted">${h([a.address, kindLong(a)].filter(Boolean).join(" · "))}</p></div>
      <span class="tag ${tone}">${h(words)}</span><span class="tag accent">${tr`à toi`}</span></div>
    ${err}
    ${tabs}
    ${section(tr("Le compte"), compte, { sub: "compte", hidden: active !== "compte" })}
    ${section(tr("Ses agendas"), calendarsTable(a), { sub: "agendas", hidden: active !== "agendas", single: true })}
    ${section(tr("Partage"), sharesOf(a), { sub: "partage", hidden: active !== "partage", single: true })}
  </form>`;
}

// ── brancher un agenda ───────────────────────────────────────────────

function flowFor(kind: string, account: string): Flow {
  const key = `${kind}/${account}`;
  if (flow?.key === key) return flow;
  const a = account ? accountOf(account) : undefined;
  const signedIn = a?.signin?.state === "connectee";
  flow = {
    key, kind, account, step: account && signedIn ? 3 : 1, url: "", direct: false, code: "", until: 0, service: "", tried: [],
    values: { url: "", username: "", password: "", label: a?.label ?? "", address: a?.address ?? "", name: "", color: "sarcelle", reminder: "30" },
    error: "", synced: false,
  };
  return flow;
}

function steps(list: readonly (readonly [string, string])[], at: number): string {
  return `<ol class="ag-steps">${list.map(([title, body], i) => {
    const n = i + 1;
    const st = at > n ? "fait" : at === n ? "actif" : "avenir";
    return `<li class="ag-step ${st}"><span class="ag-step-n">${st === "fait" ? ico("check", "sm") : n}</span><div class="ag-step-body"><h3>${h(title)}${st === "fait" ? `<button class="linkish" type="button" data-act="ag-etape" data-step="${n}">${tr`Modifier`}</button>` : ""}</h3>${st === "avenir" ? `<div class="ag-step-avenir">${body}</div>` : body}</div></li>`;
  }).join("")}</ol>`;
}

function palette(selected: string): string {
  return `<div class="ag-swatches inline">${PALETTE.map((k) => `<button type="button" class="ag-swatch${k === selected ? " on" : ""}" style="--c:var(--ag-${k})" data-act="ag-pal" data-color="${k}" title="${k}" aria-label="${k}"></button>`).join("")}</div>`;
}

/** Les agendas d'un compte qu'on vient de brancher : « Dans l'Agenda », un par un (la synchronisation les apporte). */
function chosen(account: string): string {
  const a = accountOf(account);
  const cals = a?.calendars ?? [];
  if (!cals.length) return `<p class="small text-2"><span class="ag-attente">${tr`<i class="spin"></i>Synchronisation…`}</span> ${tr`Ses agendas arrivent ici dès qu'ils sont lus.`}</p>`;
  return `<p class="small text-2">${tr`${h(a?.address || a?.label || "")} · ${cals.length} agenda${many(cals.length) ? "s" : ""} trouvé${many(cals.length) ? "s" : ""}. Ceux que tu décoches restent branchés, sans s'afficher : Mika ne s'en sert pas.`}</p>
    <div class="ag-found">${cals.map((c) => `<label class="ag-found-row"><input type="checkbox" data-agmasque="${h(c.key)}"${c.hidden ? "" : " checked"}>${swatch(colorOf(c))}<b>${h(c.name)}</b><span class="small muted">${c.writable ? "" : tr("lecture seule")}</span></label>`).join("")}</div>
    <div class="row wrap"><a class="btn primary" href="${TAB}/${encodeURIComponent(account)}">${ico("check", "sm")}${tr`Terminé`}</a><span class="small muted">${tr`Mika s'en sert selon son tableau, que tu règles ensuite dans Outils › Droits.`}</span></div>`;
}

function parcours(f: Flow, acc: Accounts): string {
  const v = f.values;
  const err = f.error ? `<p class="small ag-acc-err warn-txt">${ico("alert", "xs")}${h(f.error)}</p>` : "";
  if (f.kind === "systeme") {
    return steps([[tr("Un agenda de ce serveur"), `<p class="small text-2">${tr`Chaque personne qui a un compte a déjà « Mon agenda ». Crée-en d'autres pour ranger ta vie (« Sport », « Maison »…). Il vit sur ce serveur : rien ne sort d'ici, et tu le partages avec qui a un compte.`}</p>
      <div class="set-grid">${row(tr("Nom"), "", `<input data-agf="name" placeholder="${tr`Sport`}" value="${h(v.name)}" maxlength="200">`)}${row(tr("Couleur"), "", palette(v.color))}
        ${row(tr("Mika te le rappelle"), tr("Le réglage de départ de ses événements."), `<select data-agf="reminder">${MIKA_REMINDERS.map(([k, l]) => `<option value="${k}"${k === v.reminder ? " selected" : ""}>${h(l)}</option>`).join("")}</select>`)}</div>${err}
      <div class="row wrap"><button class="btn primary" type="button" data-act="ag-systeme">${ico("check", "sm")}${tr`Créer l'agenda`}</button><span class="small muted">${tr`Il sera à toi. Mika s'en sert selon son tableau, que tu règles ensuite dans Outils › Droits.`}</span></div>`]], 1);
  }
  if (f.kind === "google") {
    const one = !acc.google.app
      ? `<div class="ag-err warn">${ico("alert", "sm")}<span><b>${tr`L'application Google de ce serveur n'est pas réglée : demande-le à qui s'occupe d'elle.`}</b><small>${tr`Dans la console, ouvre Agendas › Paramètres › Application Google. Choisis un client de bureau pour un essai local ou un client Web pour le retour direct en HTTPS.`}</small></span></div>
        <p class="small text-2">${tr`En attendant, tu peux t'abonner à l'adresse secrète iCal de ton agenda Google : en lecture seule. <a href="${TAB}/brancher/ical">Un abonnement iCal</a>`}</p>`
      : `<p class="small text-2">${tr`Une page Google s'ouvre dans un nouvel onglet : choisis ton compte, puis accepte que Mika lise et modifie tes agendas.`}</p>
        <div class="row wrap"><button class="btn primary" type="button" data-act="ag-google">${ico("globe", "sm")}${tr`Se connecter à Google`}</button><span class="small muted">${tr`Avec l'application Google de ce serveur, réglée par l'opérateur.`}</span></div>${f.step === 1 ? err : ""}`;
    const two = f.direct
      ? `<p class="small text-2">${tr`Google revient tout seul vers ce serveur : finis sur sa page, puis reviens ici.`} <span class="ag-attente">${tr`<i class="spin"></i>En attente…`}</span></p>${f.url ? `<p class="small"><a href="${h(f.url)}" target="_blank" rel="noopener noreferrer">${tr`Rouvrir la page de Google`}</a></p>` : ""}`
      : `<p class="small text-2">${tr`Après ton accord, Google te renvoie vers une adresse qui commence par <code>http://127.0.0.1</code>. La page ne s'ouvre pas, c'est normal : son adresse porte le code qui prouve ton accord. Copie-la dans la barre d'adresse, et colle-la ici.`}</p>
        <div class="ag-faux"><div class="ag-faux-barre">${ico("lock", "xs")}<span class="mono">${tr`http://127.0.0.1/?state=…&amp;<b>code=4/0Aan…</b>&amp;scope=…calendar`}</span></div><div class="ag-faux-page">${ico("alert")}<b>${tr`Ce site est inaccessible`}</b><span>${tr`127.0.0.1 n'autorise pas la connexion.`}</span></div></div>
        <div class="row"><input class="grow mono" data-agf="colle" placeholder="${tr`http://127.0.0.1/?state=…&amp;code=…`}" aria-label="${tr`L'adresse de la page qui n'a pas pu s'ouvrir`}"><button class="btn primary" type="button" data-act="ag-coller">${tr`Valider`}</button></div>
        ${f.url ? `<p class="small muted">${tr`La page de Google ne s'est pas ouverte ? <a href="${h(f.url)}" target="_blank" rel="noopener noreferrer">L'ouvrir</a>. Le retour direct nécessite un client Google « Application Web » configuré sur le serveur et une adresse HTTPS.`}</p>` : ""}${f.step === 2 ? err : ""}`;
    return steps([[tr("Se connecter à Google"), one], [f.direct ? tr("Finir chez Google") : tr("Colle ici l'adresse de la page qui n'a pas pu s'ouvrir"), two], [tr("Choisis tes agendas"), f.account ? chosen(f.account) : ""]], f.step);
  }
  if (f.kind === "microsoft") {
    const one = !acc.microsoft_app
      ? `<div class="ag-err warn">${ico("alert", "sm")}<span><b>${tr`L'application Microsoft de ce serveur n'est pas réglée : demande-le à qui s'occupe d'elle.`}</b><small>${tr`Un Outlook pro passe aussi par <a href="${TAB}/brancher/caldav">CalDAV avec DavMail</a>.`}</small></span></div>`
      : `<p class="small text-2">${tr`Cet assistant crée un compte personnel Outlook.com, Hotmail ou Live. Pour un agenda professionnel Microsoft 365, configure d’abord l’annuaire du compte via l’API de Mika, puis ouvre sa fiche pour obtenir le code. Autre possibilité, <a href="${TAB}/brancher/caldav">CalDAV avec DavMail</a>.`}</p>
        <div class="row wrap"><input data-agf="address" placeholder="${tr`prenom.nom@outlook.fr`}" value="${h(v.address)}" class="grow" aria-label="${tr`Ton adresse Microsoft`}"${f.account ? " disabled" : ""}><button class="btn primary" type="button" data-act="ag-code">${ico("key", "sm")}${tr`Obtenir un code`}</button></div>${f.step === 1 ? err : ""}`;
    const two = f.code
      ? `<div class="device ag-device">${ico("key")}<div><b>${tr`Ouvre <a href="${h(f.url || "https://microsoft.com/devicelogin")}" target="_blank" rel="noopener noreferrer">${h((f.url || "https://microsoft.com/devicelogin").replace(/^https?:\/\//, ""))}</a> et entre ce code`}</b><div class="code">${h(f.code)}</div>
          <span class="small muted">${f.until ? tr`Valable jusqu'à ${h(new Date(f.until).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }))}. ` : ""}${tr`Mika se connecte dès que c'est fait : rien à coller ici.`}</span></div><span class="ag-attente">${tr`<i class="spin"></i>En attente…`}</span></div>${f.step === 2 ? err : ""}`
      : `<p class=\"small text-2\">${tr`Le code s'affiche ici.`}</p>`;
    return steps([[tr("Ton compte Microsoft"), one], [tr("Entre le code chez Microsoft"), two], [tr("Choisis tes agendas"), f.account ? chosen(f.account) : ""]], f.step);
  }
  if (f.kind === "caldav") {
    const services = acc.services;
    const svc = services.find((s) => s.key === f.service) ?? services[0];
    const seg = services.length ? `<div class="row wrap ag-services"><span class="small text-2">${tr`Une aide pour :`}</span><div class="seg" data-seg="agservice">${services.map((s) => `<button type="button" data-v="${h(s.key)}" aria-pressed="${s.key === svc?.key}">${h(s.name)}</button>`).join("")}</div></div>
      ${svc ? `<div class="info-line small">${ico("info", "sm")}<span><b>${h(svc.name)}</b> · ${h(svc.help)}</span></div>` : ""}` : "";
    const one = `${seg}<div class="set-grid">${row(tr("Adresse du serveur"), "", `<input class="mono" data-agf="url" placeholder="${h(svc?.url ?? "https://…")}" value="${h(v.url)}">`)}
        ${row(tr("Identifiant"), "", `<input data-agf="username" placeholder="${tr`ton identifiant`}" value="${h(v.username)}" autocomplete="off">`)}
        ${row(tr("Mot de passe d'application"), tr("Pas celui de ton compte : un mot de passe fait pour une application."), `<input type="password" data-agf="password" value="${h(v.password)}" autocomplete="new-password">`)}</div>${f.step === 1 ? err : ""}
      <div class="row"><button class="btn primary" type="button" data-act="ag-essayer">${ico("refresh", "sm")}${tr`Essayer`}</button></div>`;
    const two = f.step < 2 ? `<p class="small text-2">${tr`Les agendas que le serveur propose s'affichent ici, une fois la connexion essayée.`}</p>` : `<p class="ag-ok">${ico("check", "sm")}${tr`Connexion réussie : ${f.tried.length} agenda${many(f.tried.length) ? "s" : ""} trouvé${many(f.tried.length) ? "s" : ""}.`}</p>
      <div class="ag-found">${f.tried.map((c) => `<div class="ag-found-row">${swatch(colorOf({ key: c.local, color: "", provider_color: c.color, kind: "caldav" }))}<b>${h(c.name || c.local)}</b><span class="small muted">${c.writable ? "" : tr("lecture seule")}${c.primary ? tr(" · principal") : ""}</span></div>`).join("")}</div>
      <div class="set-grid">${row(tr("Nom"), tr("Comme tu l'appelles, et comme elle l'appelle."), `<input data-agf="label" value="${h(v.label || svc?.name || tr("CalDAV"))}" maxlength="200">`)}</div>${f.step === 2 ? err : ""}
      <div class="row wrap"><button class="btn primary" type="button" data-act="ag-brancher-caldav">${ico("check", "sm")}${tr`Brancher`}</button><span class="small muted">${tr`Il sera à toi. Tu choisis ensuite ceux de ses agendas que tu vois, dans sa fiche.`}</span></div>`;
    return steps([[tr("Le serveur"), one], [tr("Les agendas trouvés"), two]], f.step);
  }
  return steps([[tr("L'adresse de l'abonnement"), `<p class="small text-2">${tr`Une adresse .ics : les jours fériés, le calendrier d'un club, ou l'adresse secrète d'un agenda Google ou Outlook. <b>Lecture seule</b> : ni toi ni Mika n'y écrivez.`}</p>
    <div class="set-grid">${row(tr("Adresse .ics"), tr("Une adresse secrète donne à lire tout l'agenda : garde-la pour toi."), `<input class="mono" data-agf="url" placeholder="${tr`https://…/basic.ics`}" value="${h(v.url)}">`)}
      ${row(tr("Nom"), "", `<input data-agf="label" value="${h(v.label)}" placeholder="${tr`Jours fériés`}" maxlength="200">`)}</div>${err}
    <div class="row wrap"><button class="btn primary" type="button" data-act="ag-ical">${ico("check", "sm")}${tr`S'abonner`}</button><span class="small muted">${tr`Il se relit aussitôt, puis à son rythme. Sa couleur se choisit ensuite, dans sa fiche.`}</span></div>`]], 1);
}

function brancherView(kind: string | null, account: string): string {
  const acc = accounts();
  if (!acc) return "";
  const f = kind ? flowFor(kind, account) : null;
  const providers = ORDER.map((k) => `<a class="provider${k === kind ? " on" : ""}" href="${TAB}/brancher/${k}">${ico(KINDS[k].icon, "lg")}<b>${h(KINDS[k].long)}</b><span>${h(KINDS[k].help)}</span></a>`).join("");
  return `<div class="set-page ag-brancher">
    ${backLink(TAB, tr("Agendas"))}
    <div class="fiche-head"><div><h2>${account ? tr("Reconnecter un agenda") : tr("Brancher un agenda")}</h2><p class="muted">${tr`Il sera à toi. Tu choisis ceux de ses agendas que tu vois ; ce que Mika en fait se règle ensuite dans Outils › Droits.`}</p></div></div>
    ${account ? "" : `<div class="providers ag-providers">${providers}</div>`}
    ${f ? `<div class="ag-parcours">${parcours(f, acc)}</div>` : `<p class="small muted">${tr`Choisis d'où vient ton agenda.`}</p>`}
  </div>`;
}

// ── la page ──────────────────────────────────────────────────────────

function parse(item: string | null): { kind: "list" | "fiche" | "brancher"; account: string; sort: string | null } {
  const parts = (item ?? "").split("/").filter(Boolean);
  if (!parts.length) return { kind: "list", account: "", sort: null };
  if (parts[0] === "brancher") {
    const sort = ORDER.includes(parts[1] as (typeof ORDER)[number]) ? parts[1] : null;
    return { kind: "brancher", account: parts[2] ?? "", sort };
  }
  return { kind: "fiche", account: parts[0], sort: null };
}

/** Le direct a relu les comptes : un parcours qui attendait une connexion avance. */
function advance(host: Host): void {
  const f = flow;
  if (!f || !f.account) return;
  const a = accountOf(f.account);
  if (!a) return;
  if ((f.kind === "google" || f.kind === "microsoft") && f.step === 2 && a.signin?.state === "connectee") {
    f.step = 3;
    f.error = "";
    if (!f.synced) {
      f.synced = true;
      // la connexion faite : son adresse retrouvée, il se synchronise (`…/account/sync`)
      void syncAccount(f.account).catch(() => undefined).then(() => host.reload(store.agendaAccounts, store.agendaCalendars));
    }
  }
  if (f.kind === "microsoft" && f.step === 2 && a.signin?.error) f.error = a.signin.error;
}

async function act(name: string, el: HTMLElement, item: string | null, host: Host): Promise<void> {
  const account = el.dataset.account ?? "";
  const route = parse(item);
  const f = flow;
  const reload = () => host.reload(store.agendaAccounts, store.agendaCalendars);
  const value = (n: string) => ($<HTMLInputElement>(`[data-agf="${n}"]`, el.closest(".set-page") ?? document)?.value ?? "").trim();
  try {
    if (name === "ag-cptmenu") {
      const a = accountOf(account);
      if (!a) return;
      openMenu(el, [
        ...(a.system ? [] : [{ label: tr("Synchroniser maintenant"), icon: "refresh" as IconName, action: () => void act("ag-sync", el, item, host) }]),
        { label: tr("Régler"), icon: "settings", action: () => host.go(`${TAB}/${encodeURIComponent(a.key)}`) },
        ...(a.calendars.some((c) => c.can.rights) ? [{ label: tr("Ses droits"), icon: "shield" as IconName, action: () => host.go(`#outils/droits/${encodeURIComponent(`ag:${a.calendars.find((c) => c.can.rights)!.key}`)}`) }] : []),
        ...(a.system ? [] : ["sep" as const, { label: tr("Retirer ce compte"), icon: "trash" as IconName, danger: true, action: () => void act("ag-retirer", el, item, host) }]),
      ]);
      return;
    }
    if (name === "ag-sync") {
      const done = await syncAccount(account);
      toast(done.message || tr("Synchronisation demandée."), { ico: "refresh" });
      void reload();
      return;
    }
    if (name === "ag-retirer") {
      const a = accountOf(account);
      if (!a) return;
      const sure = await confirmModal({ title: tr("Retirer ce compte"), text: tr`Retirer « ${a.label} »${a.address ? ` (${a.address})` : ""} ? Ses agendas disparaissent de ton Agenda et de ce que Mika voit. Rien n'est effacé chez le fournisseur ; ses partages dans Mika s'arrêtent.`, ok: tr("Retirer"), danger: true });
      if (!sure) return;
      const done = await removeAccount(account);
      toast(done.message, { ico: "trash" });
      host.go(TAB);
      void reload();
      return;
    }
    if (name === "ag-deco") {
      const sure = await confirmModal({ title: tr("Déconnecter ce compte"), text: tr("Sa connexion est retirée (chez Google aussi) et oubliée. Le compte reste, à reconnecter ; ses agendas ne se relisent plus en attendant."), ok: tr("Déconnecter"), danger: true });
      if (!sure) return;
      const done = await disconnectAccount(account);
      toast(done.message, { ico: "logout" });
      void reload();
      return;
    }
    if (name === "ag-essai") {
      const form = el.closest<HTMLElement>("[data-form]");
      const url = (form && $<HTMLInputElement>('[name="url"]', form)?.value.trim()) || "";
      const user = (form && $<HTMLInputElement>('[name="username"]', form)?.value.trim()) || "";
      const pass = (form && $<HTMLInputElement>('[name="password"]', form)?.value) || "";
      const got = await tryCaldav(url, user, pass, account);
      toast(got.ok ? tr`Connexion réussie : ${got.message}` : got.message, { ico: got.ok ? "check" : "alert", duration: 5000 });
      return;
    }
    if (name === "ag-couleur") {
      const key = el.dataset.calendar ?? "";
      const menu = openMenu(el, [{ header: tr("Couleur") }, { html: `<div class="ag-swatches">${PALETTE.map((k) => `<button type="button" class="ag-swatch" style="--c:var(--ag-${k})" data-agcoul="${k}" title="${k}" aria-label="${k}"></button>`).join("")}</div>` }], { align: "left" });
      menu.addEventListener("click", (e) => {
        const b = (e.target as Element).closest<HTMLElement>("[data-agcoul]");
        if (!b) return;
        menu.remove();
        void saveCalendar(key, { color: b.dataset.agcoul ?? "" }).then(() => reload(), toastFailure);
      });
      return;
    }
    if (name === "ag-nouvel") {
      const el2 = openModal({
        title: tr("Créer un agenda"),
        size: "narrow",
        body: `<label class="field"><span>${tr`Son nom`}</span><input data-agnouveau maxlength="200" placeholder="${tr`Sport`}"></label><p class="small muted">${tr`Il se crée chez le fournisseur de ce compte.`}</p>`,
        foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-ok>${tr`Créer`}</button>`,
      });
      el2.querySelector("[data-ok]")?.addEventListener("click", () => {
        const n = el2.querySelector<HTMLInputElement>("[data-agnouveau]")?.value.trim() ?? "";
        if (!n) return;
        closeModal(el2);
        void newCalendar(n, account, newNonce()).then((d) => {
          toast(d.message, { ico: "check" });
          void reload();
        }, toastFailure);
      });
      return;
    }
    if (name === "ag-etape" && f) {
      f.step = Number(el.dataset.step) || 1;
      f.error = "";
      host.repaint();
      return;
    }
    if (name === "ag-pal" && f) {
      f.values.color = el.dataset.color ?? f.values.color;
      for (const x of $$<HTMLElement>(".ag-swatches.inline .ag-swatch", el.closest(".set-page") ?? document)) x.classList.toggle("on", x === el);
      return;
    }
    if (!f) return;
    f.error = "";
    if (name === "ag-systeme") {
      f.values.name = value("name");
      f.values.reminder = ($<HTMLSelectElement>('[data-agf="reminder"]')?.value ?? "30");
      if (!f.values.name) {
        f.error = tr("Donne-lui un nom.");
        host.repaint();
        return;
      }
      const made = await newCalendar(f.values.name, "", newNonce());
      const key = made.made?.calendar;
      if (key) await saveCalendar(key, { color: f.values.color, reminder: f.values.reminder as "30" });
      toast(made.message, { ico: "check" });
      flow = null;
      host.go(TAB);
      void reload();
      return;
    }
    if (name === "ag-google") {
      if (!f.account) {
        const saved = await saveAccount("google", "", { label: tr("Google") }, newNonce());
        f.account = saved.account;
        f.key = `google/${f.account}`;
      }
      const got = await googleStart(f.account);
      f.url = got.url;
      f.direct = got.direct;
      f.step = 2;
      window.open(got.url, "_blank", "noopener");
      host.repaint();
      void reload();
      return;
    }
    if (name === "ag-coller") {
      const text2 = value("colle");
      if (!text2) {
        f.error = tr("Colle l'adresse de la page qui n'a pas pu s'ouvrir.");
        host.repaint();
        return;
      }
      const done = await googleFinish(f.account, text2);
      toast(done.message, { ico: "check" });
      f.step = 3;
      f.synced = true;
      await reload();
      return;
    }
    if (name === "ag-code") {
      f.values.address = value("address") || f.values.address;
      if (!f.account) {
        const saved = await saveAccount("microsoft", "", { label: f.values.address ? f.values.address.split("@")[0] : tr("Outlook"), address: f.values.address }, newNonce());
        f.account = saved.account;
        f.key = `microsoft/${f.account}`;
      }
      const got = await microsoftStart(f.account);
      f.code = got.code;
      f.url = got.url;
      f.until = got.until;
      f.step = got.state === "connectee" ? 3 : 2;
      if (got.error) f.error = got.error;
      host.repaint();
      void reload();
      return;
    }
    if (name === "ag-essayer") {
      f.values.url = value("url");
      f.values.username = value("username");
      f.values.password = ($<HTMLInputElement>('[data-agf="password"]')?.value ?? "");
      const got = await tryCaldav(f.values.url, f.values.username, f.values.password);
      if (!got.ok) {
        f.error = got.message;
        host.repaint();
        return;
      }
      f.tried = got.calendars;
      f.step = 2;
      host.repaint();
      return;
    }
    if (name === "ag-brancher-caldav") {
      f.values.label = value("label") || f.values.label;
      const saved = await saveAccount("caldav", "", { label: f.values.label, url: f.values.url, username: f.values.username, password: f.values.password }, newNonce());
      toast(saved.message, { ico: "check" });
      flow = null;
      host.setSub(`agenda:${saved.account}`, "agendas");
      host.go(`${TAB}/${encodeURIComponent(saved.account)}`);
      void reload();
      return;
    }
    if (name === "ag-ical") {
      f.values.url = value("url");
      f.values.label = value("label");
      const saved = await saveAccount("ical", "", { label: f.values.label || tr("Abonnement"), url: f.values.url }, newNonce());
      toast(saved.message, { ico: "check" });
      flow = null;
      host.setSub(`agenda:${saved.account}`, "agendas");
      host.go(`${TAB}/${encodeURIComponent(saved.account)}`);
      void reload();
      return;
    }
  } catch (err) {
    if (f && route.kind === "brancher") {
      f.error = failureText(err);
      host.repaint();
    } else toastFailure(err);
  }
}

// ── le nom et « À quoi il sert », qui partent quand on les quitte ──────

/** Un « À quoi il sert » à la hauteur de son texte (un sous-onglet caché ne mesure rien : on remesure en l'ouvrant). */
function fit(t: HTMLTextAreaElement): void {
  if (!t.getClientRects().length) return;
  t.style.height = "auto";
  t.style.height = `${t.scrollHeight + 2}px`;
}

function fitAll(root: HTMLElement): void {
  requestAnimationFrame(() => {
    for (const t of $$<HTMLTextAreaElement>("[data-agdesc]", root)) fit(t);
  });
}

function attrOf(el: Typed): "agnom" | "agdesc" {
  return el.dataset.agdesc !== undefined ? "agdesc" : "agnom";
}

function noteTyping(el: Typed): void {
  const attr = attrOf(el);
  const account = el.closest<HTMLElement>("[data-agfiche]")?.dataset.agfiche ?? "";
  typing = { account, attr, calendar: el.dataset[attr] ?? "", value: el.value, start: el.selectionStart ?? el.value.length, end: el.selectionEnd ?? el.value.length };
}

/** Après un dessin, le champ où l'on écrivait reprend ce qu'on y avait tapé et le curseur ; ce qui diffère de ce qui
 *  est gardé partira quand on le quittera, même sans y retoucher (`data-unsent`). */
function giveBack(root: HTMLElement): void {
  const t = typing;
  const active = document.activeElement;
  if (!t || (active && active !== document.body)) return;
  const el = $<Typed>(`[data-${t.attr}="${CSS.escape(t.calendar)}"]`, root);
  if (!el || el.readOnly || !el.getClientRects().length) return;
  el.value = t.value;
  if (t.value.trim() !== el.defaultValue.trim()) el.dataset.unsent = "";
  el.focus();
  el.setSelectionRange(t.start, t.end);
  typing = t;
  if (el instanceof HTMLTextAreaElement) aboutTyped(el);
}

/** Après chaque dessin : la hauteur des « À quoi il sert », puis le curseur rendu — au champ où l'on écrivait, ou à
 *  celui que « Modifier » du menu d'un agenda a demandé (`aboutRoute`). */
function settle(root: HTMLElement, item: string | null): void {
  // ailleurs que sur la fiche de leur compte, ils ne valent plus
  const r = parse(item);
  const here = r.kind === "fiche" ? r.account : null;
  if (wanted && wanted.account !== here) wanted = null;
  if (typing && typing.account !== here) typing = null;
  const asked = wanted && $<HTMLTextAreaElement>(`[data-agdesc="${CSS.escape(wanted.calendar)}"]`, root);
  if (wanted && asked && !asked.readOnly) {
    const end = asked.value.length;
    typing = { account: wanted.account, attr: "agdesc", calendar: wanted.calendar, value: asked.value, start: end, end };
    wanted = null;
  }
  fitAll(root);
  giveBack(root);
}

function aboutTyped(t: HTMLTextAreaElement): void {
  fit(t);
  const n = t.parentElement?.querySelector(".ag-desc-n");
  if (n) n.textContent = aboutCount(t.value);
}

/** Le nom ou « À quoi il sert » d'un agenda, enregistrés (`…/calendar/save`). Un « À quoi il sert » refusé se dit sous
 *  son champ, avec les mots du serveur, et son texte y reste. */
function send(el: Typed, reload: () => Promise<void>): void {
  delete el.dataset.unsent;
  if (el.readOnly) return;
  const value = el.value.trim();
  if (attrOf(el) === "agnom") {
    void saveCalendar(el.dataset.agnom ?? "", { name: value }).then((d) => {
      toast(d.message, { ico: "check" });
      void reload();
    }, toastFailure);
    return;
  }
  const cell = el.closest("td");
  cell?.querySelector(".set-err")?.remove();
  void saveCalendar(el.dataset.agdesc ?? "", { about: value }).then((d) => {
    toast(d.message || tr("Enregistré."), { ico: "check" });
    void reload();
  }, (err: unknown) => {
    const said = err instanceof ApiError ? fieldErrors(err.fields).about : undefined;
    if (!said || !cell?.isConnected) {
      toastFailure(err);
      return;
    }
    cell.insertAdjacentHTML("beforeend", `<p class="set-err">${ico("alert", "xs")}${h(said)}</p>`);
  });
}

export const agendasPage: Page = {
  id: "agendas",
  needs: () => [store.agendaAccounts, store.agendaCalendars],
  // ce que Mika fait de chacun, en une ligne : son tableau, une fois ses agendas lus
  extras: () => [store.me, ...(store.agendaCalendars.value?.calendars ?? []).filter((c) => c.level === "proprietaire" && c.can.rights && !c.hidden).map((c) => store.agendaRights.get(c.key))],
  view: (item, host) => {
    const r = parse(item);
    const now = Date.now();
    if (r.kind === "brancher") {
      advance(host);
      return brancherView(r.sort, r.account);
    }
    if (r.kind === "fiche") {
      const a = accountOf(r.account);
      if (!a) wanted = null;
      else if (wanted?.account === a.key) host.setSub(`agenda:${a.key}`, "agendas");
      if (!a) return `<div class="set-page">${backLink(TAB, tr("Agendas"))}<div class="empty">${ico("agenda")}<b>${tr`Ce compte n'existe plus`}</b><p>${tr`Il a été retiré, ou il n'est pas à toi.`}</p></div></div>`;
      return accountView(a, host, now);
    }
    return listView(now);
  },
  actions: (item) => {
    const r = parse(item);
    if (r.kind === "brancher") return "";
    if (r.kind === "fiche") {
      const a = accountOf(r.account);
      return a && !a.system ? `<button class="btn" type="button" data-act="ag-sync" data-account="${h(a.key)}">${ico("refresh", "sm")}<span class="lbl">${tr`Synchroniser`}</span></button>` : "";
    }
    return `<a class="btn primary" href="${TAB}/brancher">${ico("plus", "sm")}<span class="lbl">${tr`Brancher un agenda`}</span></a>`;
  },
  act: (name, el, item, host) => void act(name, el, item, host),
  save: async (form, changes, _values, item, host) => {
    const r = parse(item);
    const a = accountOf(r.account);
    if (!a) return true;
    const out: Record<string, string> = {};
    for (const k of ["label", "url", "username", "password"]) {
      const v = changes[k] as FormValue | undefined;
      if (typeof v === "string" && (v || k === "label")) out[k] = v.trim();
    }
    // le serveur CalDAV ou l'identifiant changent : son mot de passe se redonne avec eux (le serveur le dit, 400)
    try {
      const done = await saveAccount(a.kind, a.key, out);
      toast(done.message, { ico: "check" });
      void host.reload(store.agendaAccounts, store.agendaCalendars);
      return true;
    } catch (err) {
      showRefusal(form, err);
      return false;
    }
  },
  after: (root, item, host) => {
    settle(root, item);
    if (listened.has(root)) return;
    listened.add(root);
    const reload = () => host.reload(store.agendaAccounts, store.agendaCalendars);
    // le nom et « À quoi il sert » : ce qu'on y tape, et le curseur, survivent à un dessin (`giveBack`)
    const typed = (e: Event): Typed | null => (e.target as Element).closest?.<Typed>(TYPED) ?? null;
    for (const name of ["focusin", "keyup", "mouseup"]) {
      root.addEventListener(name, (e) => {
        const el = typed(e);
        if (!el) return;
        noteTyping(el);
        if (name === "focusin" && el instanceof HTMLTextAreaElement) fit(el);
      });
    }
    root.addEventListener("input", (e) => {
      const el = typed(e);
      if (!el) return;
      noteTyping(el);
      if (el instanceof HTMLTextAreaElement) aboutTyped(el);
    });
    root.addEventListener("focusout", (e) => {
      const el = typed(e);
      if (!el) return;
      // après l'évènement : un champ qu'un dessin vient de remplacer n'est plus là, et le suivant lui rend le curseur
      queueMicrotask(() => {
        if (!el.isConnected) return;
        if (typing?.attr === attrOf(el) && typing.calendar === el.dataset[typing.attr]) typing = null;
        if (el instanceof HTMLTextAreaElement) fit(el);
        if (el.dataset.unsent !== undefined) send(el, reload);
      });
    });
    // un sous-onglet caché ne mesure rien : « Ses agendas » ouvert, ou la fenêtre élargie, on remesure
    root.addEventListener("click", (e) => {
      if ((e.target as Element).closest?.("[data-sousv]")) fitAll(root);
    });
    addEventListener("resize", () => fitAll(root));
    // les réglages d'un agenda partent tout de suite (le nom, « À quoi il sert », quand on quitte son champ)
    root.addEventListener("change", (e) => {
      const t = e.target as HTMLElement;
      const vis = t.closest<HTMLInputElement>("[data-agvis]");
      if (vis) {
        setShown(vis.dataset.agvis ?? "", vis.checked);
        toast(vis.checked ? tr("Il s'affiche dans ton Agenda.") : tr("Il ne s'affiche plus dans ton Agenda (ce navigateur)."), { ico: vis.checked ? "eye" : "eye-off" });
        return;
      }
      const masque = t.closest<HTMLInputElement>("[data-agmasque]");
      if (masque) {
        void saveCalendar(masque.dataset.agmasque ?? "", { hidden: !masque.checked }).then(() => {
          toast(masque.checked ? tr("Dans l'Agenda : Mika s'en sert de nouveau.") : tr("Masqué : il ne s'affiche plus, et Mika ne s'en sert plus."), { ico: masque.checked ? "eye" : "eye-off" });
          void reload();
        }, toastFailure);
        return;
      }
      const rapp = t.closest<HTMLSelectElement>("[data-agrapp]");
      if (rapp) {
        void saveCalendar(rapp.dataset.agrapp ?? "", { reminder: rapp.value as "" }).then(() => {
          toast(rapp.value === "non" ? tr("Elle ne te rappellera pas ses rendez-vous.") : tr("Rappel réglé."), { mika: true, ico: "bell" });
          void reload();
        }, toastFailure);
        return;
      }
      const field = t.closest<Typed>(TYPED);
      if (field) send(field, reload);
    });
    root.addEventListener("mika:seg", (e) => {
      const d = (e as CustomEvent<{ name?: string; value?: string }>).detail;
      if (d.name !== "agservice" || !flow) return;
      flow.service = d.value ?? "";
      const page = root.querySelector(".set-page");
      flow.values.url = ($<HTMLInputElement>('[data-agf="url"]', page ?? root)?.value ?? "").trim();
      flow.values.username = ($<HTMLInputElement>('[data-agf="username"]', page ?? root)?.value ?? "").trim();
      host.repaint();
    });
  },
  search: () => [
    { group: tr("Paramètres"), title: tr("Agendas"), sub: tr("tes comptes d'agenda"), icon: "agenda", route: TAB },
    { group: tr("Paramètres"), title: tr("Brancher un agenda"), sub: tr("Google, Outlook, CalDAV, iCal, ce serveur"), icon: "plus", route: `${TAB}/brancher` },
    ...(accounts()?.accounts ?? []).map((a) => ({ group: tr("Paramètres"), title: tr`Compte d'agenda « ${a.label} »`, sub: a.address || kindLong(a), icon: "agenda" as IconName, route: `${TAB}/${encodeURIComponent(a.key)}` })),
  ],
};

