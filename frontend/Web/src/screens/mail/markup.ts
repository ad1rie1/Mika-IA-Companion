/**
 * Le rendu de Mail, celui de la maquette (`frontend/Web/maquette/ecrans/mail.js`), nourri par l'API par personne :
 * la colonne des boîtes, la liste, la liseuse d'un mail ou d'un brouillon d'elle, la réponse en place, le formulaire
 * d'un mail. Pur : des chaînes HTML, tout texte venu d'ailleurs échappé.
 */
import { many, quoted, tr } from "../../lang/tr";
import { h } from "../../shell/dom";
import { ico, type IconName } from "../../shell/icons";
import { mikaAvatar } from "../../mika/face";
import { workLine, type Work } from "../../mika/work";
import { MAIL_LIMITS, PIECE_LIMITS, type DraftState, type MailAttachment, type MailBox, type MailDraft, type MailFolder, type MailFull, type MailRow, type MailState, type Person, type SentMail } from "../../api/mail";
import { correctButton, countSpan, markToFill } from "../../shared/compose";
import { dayAndClock, shortWhen } from "../../shared/dates";
import { caps, levelTag, type Caps } from "../../shared/levels";
import { ofName } from "../../shared/names";
import { avatar, firstName, parseAddresses, personName } from "../../shared/people";
import { chip } from "../../shared/recipients";
import { sizeLabel } from "../../shared/text";
import {
  bodyLead,
  boxTitle,
  answerable,
  draftSender,
  fromText,
  howLabel,
  triageLabel,
  replyTargets,
  sameAddress,
  shareSentence,
  textHtml,
  type Piece,
  type SendKey,
} from "./format";

// ── Les vues de la colonne de gauche ──────────────────────────────────

/** Ce que montre la liste : toutes les réceptions, les suivis, ce qui est parti, ses brouillons, ce qui attend une
 *  réponse selon elle, ou un dossier d'une boîte. « Où Mika est passée » est un filtre d'une réception ou d'un
 *  dossier, pas une vue de la colonne : un seul nom, un seul sens (ADR 0200). */
export type View =
  | { kind: "inbox" }
  | { kind: "flagged" }
  | { kind: "needs_reply" }
  | { kind: "sent"; box: string }
  | { kind: "drafts"; box: string }
  | { kind: "folder"; box: string; folder: string };

export function viewKey(v: View): string {
  switch (v.kind) {
    case "sent":
    case "drafts":
      return v.box ? `${v.kind}:${v.box}` : v.kind;
    case "folder":
      return `folder:${v.box}:${v.folder}`;
    default:
      return v.kind;
  }
}

export function parseView(key: string): View {
  if (key === "flagged" || key === "needs_reply" || key === "inbox") return { kind: key };
  const [kind, ...rest] = key.split(":");
  if (kind === "sent" || kind === "drafts") return { kind, box: rest.join(":") };
  if (kind === "folder" && rest.length >= 2) return { kind, box: rest[0], folder: rest.slice(1).join(":") };
  return { kind: "inbox" };
}

/** Une boîte, telle que la colonne la montre : ses dossiers, sa couleur, son nom (« Boîte de Léa »). */
export interface BoxView {
  box: MailBox;
  title: string;
  color: number;
  open: boolean;
}

const DOT_COLORS = [0, 7, 3, 1];

export function boxViews(boxes: readonly MailBox[], opened: ReadonlySet<string>): BoxView[] {
  const ordered = [...boxes.filter((b) => b.level === "proprietaire"), ...boxes.filter((b) => b.level !== "proprietaire")];
  return ordered.map((box, i) => ({ box, title: boxTitle(box, boxes), color: DOT_COLORS[i % DOT_COLORS.length], open: opened.has(box.key) }));
}

const ROLE_ICON: Record<string, IconName> = { inbox: "inbox", sent: "send", drafts: "file", archive: "archive", junk: "alert", trash: "trash" };
const ROLE_ORDER = ["inbox", "sent", "drafts", "archive", "junk", "trash"];

export function inboxOf(box: MailBox): MailFolder | undefined {
  return box.folders.find((f) => f.role === "inbox") ?? box.folders.find((f) => f.name === "INBOX");
}

/** Le dossier « Brouillons » d'une boîte montre ses brouillons à elle ; « Envoyés », ce qui en est parti. */
/** Ce dossier est-il la corbeille de sa boîte ? (On n'y offre pas « Corbeille ».) */
export function inTrashFolder(box: Pick<MailBox, "folders"> | null | undefined, folder: string): boolean {
  return !!box?.folders.some((f) => f.role === "trash" && f.name === folder);
}

export function folderView(box: MailBox, f: MailFolder): View {
  if (f.role === "sent") return { kind: "sent", box: box.key };
  if (f.role === "drafts") return { kind: "drafts", box: box.key };
  return { kind: "folder", box: box.key, folder: f.name };
}

function orderedFolders(box: MailBox): MailFolder[] {
  const rank = (f: MailFolder) => {
    const i = ROLE_ORDER.indexOf(f.role);
    return i < 0 ? ROLE_ORDER.length : i;
  };
  return [...box.folders].sort((a, b) => rank(a) - rank(b));
}

export function folderIcon(f: MailFolder): IconName {
  return ROLE_ICON[f.role] ?? "folder";
}

/** Où « Déplacer » range des mails d'une boîte (ADR 0200) : ses dossiers, dans l'ordre de la colonne, sauf celui où ils
 *  sont déjà, « Envoyés » et « Brouillons » (le client y montre ce qui est parti et ses brouillons à elle). */
export function moveTargets(box: MailBox, current: string): MailFolder[] {
  return orderedFolders(box).filter((f) => f.name !== current && f.role !== "sent" && f.role !== "drafts");
}

export interface BoxesPane {
  boxes: BoxView[];
  view: string;
  /** Les non-lus de toutes les réceptions — sans les boîtes qu'on ne te partage qu'en lecture (ADR 0200). */
  unseen: number;
  /** Ses brouillons qui attendent une décision que tu peux prendre. */
  waiting: number;
  plugged: boolean;
  error: string;
}

function navButton(view: string, current: string, label: string, icon: IconName, count: number | string, cls = "", title = ""): string {
  const classes = [view === current ? "on" : "", cls].filter(Boolean).join(" ");
  return `<button type="button"${classes ? ` class="${classes}"` : ""} data-vue="${h(view)}"${title ? ` title="${h(title)}"` : ""}>${ico(icon)}<span class="ellipsis">${h(label)}</span>${count ? `<span class="cnt">${h(count)}</span>` : ""}</button>`;
}

function boxBlock(v: BoxView, current: string): string {
  const b = v.box;
  const shared = b.level !== "proprietaire";
  const inbox = inboxOf(b);
  const unseen = inbox?.unseen ?? 0;
  const why = b.error || (!b.ready ? tr("Sa connexion n'est pas prête.") : "");
  // une boîte partagée dit son niveau, et son non-lu à côté (le sien, pas le tien : il ne compte pas dans tes
  // réceptions quand on ne te la partage qu'en lecture, ADR 0200)
  // une boîte partagée en panne le dit aussi, sans lien : ses réglages sont à son propriétaire
  const mark = shared
    ? `<span class="tag" title="${tr`Partagée avec toi par ${h(b.owner_name)}`}">${ico("lock", "xs")}${h(levelTag(b.level))}</span>${why ? `<span class="mb-err" title="${h(why)}">${ico("alert", "xs")}</span>` : unseen ? `<span class="cnt" title="${tr`Non lus dans sa réception`}">${unseen}</span>` : ""}`
    : why
      ? `<a class="mb-err" href="#parametres/comptes-mail" title="${h(why)}">${ico("alert", "xs")}</a>`
      : unseen
        ? `<span class="cnt">${unseen}</span>`
        : "";
  const title = shared ? tr`${b.name} <${b.address}>, partagée avec toi par ${b.owner_name}` : `${b.name} <${b.address}>`;
  const folders = v.open
    ? `<div class="nav-list">${orderedFolders(b)
        .map((f) => {
          const fv = viewKey(folderView(b, f));
          const count = f.role === "drafts" ? b.drafts_waiting : f.unseen;
          const off = !f.polled && f.role !== "sent" && f.role !== "drafts";
          return navButton(fv, current, f.label || f.name, ROLE_ICON[f.role] ?? "folder", count, off ? "unpolled" : "", off ? tr("Pas relevé par Mika") : "");
        })
        .join("")}</div>`
    : "";
  return `<div class="mb-box${v.open ? " open" : ""}"><button type="button" class="mb-name" data-boite="${h(b.key)}" title="${h(title)}">${ico(v.open ? "chev-down" : "chev-right", "xs")}<span class="dot c${v.color}"></span><b class="ellipsis">${h(v.title)}</b>${mark}</button>${folders}</div>`;
}

export function boxesPane(p: BoxesPane): string {
  if (!p.plugged) {
    return `<div class="empty">${ico("mail")}<b>${tr`Le courrier n'est pas branché`}</b><p>${tr`Ce serveur n'a pas de courrier.`}</p></div>`;
  }
  const own = p.boxes.filter((b) => b.box.level === "proprietaire");
  const shared = p.boxes.filter((b) => b.box.level !== "proprietaire");
  return `<div class="pane-scroll mb-scroll">
    <div class="nav-list">${navButton("inbox", p.view, tr("Toutes les réceptions"), "inbox", p.unseen)}${navButton("flagged", p.view, tr("Suivis"), "star", 0)}${navButton("sent", p.view, tr("Envoyés"), "send", 0)}</div>
    <div class="group-label">${tr`Mika`}</div>
    <div class="nav-list">${navButton("drafts", p.view, tr("Ses brouillons"), "pen", p.waiting, "mika-link")}${navButton("needs_reply", p.view, tr("Réponse attendue"), "reply", 0, "mika-link", tr("Ce qu'elle juge appeler une réponse, dans toutes tes boîtes, tant que ce n'est pas lu"))}</div>
    ${p.error ? `<p class="small mb-note">${ico("alert", "xs")}${h(p.error)}</p>` : ""}
    <div class="group-label">${tr`Tes boîtes`}<span class="cnt">${own.length}</span></div>
    ${own.length ? own.map((b) => boxBlock(b, p.view)).join("") : `<p class="small muted mb-note">${tr`Aucune boîte à toi.`}</p>`}
    ${shared.length ? `<div class="group-label">${tr`Partagée${many(shared.length) ? "s" : ""} avec toi`}</div>${shared.map((b) => boxBlock(b, p.view)).join("")}` : ""}
    <a class="mb-add" href="#parametres/comptes-mail">${ico("plus", "sm")}${tr`Ajouter un compte`}</a>
  </div>`;
}

// ── La liste ──────────────────────────────────────────────────────────

export const FILTERS: readonly (readonly [MailState, string])[] = [
  ["", tr("Tout")],
  ["unread", tr("Non lus")],
  ["noticed", tr("Où Mika est passée")],
];

/** Le seul filtre d'une vue qui l'accepte (une réception, un dossier) : l'état est un seul paramètre de l'API. */
export function filtersApply(v: View): boolean {
  return v.kind === "inbox" || v.kind === "folder";
}

export function viewTitle(v: View, boxes: readonly BoxView[]): string {
  const box = "box" in v && v.box ? boxes.find((b) => b.box.key === v.box) : undefined;
  switch (v.kind) {
    case "inbox":
      return tr("Toutes les réceptions");
    case "flagged":
      return tr("Suivis");
    case "needs_reply":
      return tr("Réponse attendue");
    case "sent":
      return box ? tr`${box.title} · Envoyés` : tr("Envoyés");
    case "drafts":
      return box ? tr`${box.title} · Ses brouillons` : tr("Ses brouillons");
    case "folder": {
      const f = box?.box.folders.find((x) => x.name === v.folder);
      return `${box?.title ?? v.box} · ${f?.label || v.folder}`;
    }
  }
}

/** Ce que la liseuse montre : un de ses brouillons (sa boîte, s'il est chargé), ou un mail (`null` tant qu'il se
 *  charge ; `common` : sa boîte compte dans les vues communes, ce qu'une boîte partagée en lecture ne fait pas). */
export type Shown =
  | { kind: "draft"; box: string | null }
  | { kind: "mail"; mail: Pick<MailFull, "box" | "folder" | "seen" | "flagged" | "sent" | "her"> | null; common: boolean };

/** Ce que la liseuse montre est-il de la liste de cette vue, avec son filtre ? Sinon, changer de vue ou de filtre la
 *  ferme : à droite, rien qui ne soit à gauche ni dans l'adresse. Un mail encore en chargement ne se garde pas.
 *  Jugé avant que la nouvelle liste arrive, sur ce que l'API dit du mail ; ensuite, la liste chargée tranche
 *  (`listHolds`). */
export function viewHolds(v: View, filter: MailState, shown: Shown): boolean {
  if (shown.kind === "draft") return v.kind === "drafts" && (!v.box || v.box === shown.box);
  const m = shown.mail;
  if (!m) return false;
  const kept = filter === "unread" ? !m.seen : filter === "noticed" ? !!m.her?.noticed : true;
  switch (v.kind) {
    case "inbox":
      return shown.common && m.folder === "INBOX" && kept;
    case "folder":
      return v.box === m.box && v.folder === m.folder && kept;
    case "flagged":
      return shown.common && m.flagged;
    case "needs_reply":
      // la liste (`state=needs_reply`) : jugé appeler une réponse et pas encore lu — par elle, par toi ou ailleurs.
      // L'API ne dit que « lu par elle » (`her.read`) ; le drapeau du serveur (`seen`) n'est pas ce « lu » (lu dans
      // un autre client, le serveur ne le sait qu'à la relève ; remis en non-lu, il reste lu). Seul ce qui en sort
      // à coup sûr ferme ici ; le reste, la liste chargée le dit.
      return shown.common && !!m.her?.needs_reply && !m.her.read;
    case "sent":
      return m.sent && (v.box ? v.box === m.box : shown.common);
    case "drafts":
      return false;
  }
}

/** La liste d'une vue du serveur vient d'arriver : elle fait foi pour la liseuse. Un mail qu'elle montre reste
 *  ouvert ; absent d'une liste entière (toute sur cette page), il se ferme ; d'une liste en plusieurs pages, on ne
 *  sait pas (`null`) : `viewHolds` a jugé. */
export function listHolds(ref: string, rows: readonly { ref: string }[], total: number): boolean | null {
  if (rows.some((r) => r.ref === ref)) return true;
  return rows.length >= total ? false : null;
}

/** Une vue qui traverse les dossiers (les suivis, ce qui attend une réponse) : un mail rangé ailleurs y reste, sa
 *  ligne ne s'en va pas. */
export function spansFolders(v: View): boolean {
  return v.kind === "flagged" || v.kind === "needs_reply";
}

/** `inTrash` : la liste est la corbeille, on n'y offre pas d'y mettre. */
export function listHead(title: string, total: number, checked: number, inTrash = false): string {
  if (checked) {
    return `<b>${checked} ${tr`choisi`}${many(checked) ? "s" : ""}</b><span class="grow"></span>
      <button class="btn xs" type="button" data-groupe="read">${ico("check", "xs")}${tr`Lu`}</button>
      <button class="btn xs icon" type="button" data-groupe="unread" title="${tr`Marquer non lus`}">${ico("mail", "xs")}</button>
      <button class="btn xs" type="button" data-groupe="archive">${ico("archive", "xs")}${tr`Archiver`}</button>
      <button class="btn xs icon" type="button" data-groupe="move" title="${tr`Déplacer dans un dossier`}">${ico("folder", "xs")}</button>
      ${inTrash ? "" : `<button class="btn xs" type="button" data-groupe="trash" title="${tr`Corbeille`}">${ico("trash", "xs")}</button>`}
      <button class="btn xs ghost" type="button" data-groupe="none">${tr`Annuler`}</button>`;
  }
  return `<button class="btn sm ghost folder-pick" type="button" data-dossiers title="${tr`Boîtes et dossiers`}">${ico("folder", "sm")}</button>
    <h2 class="ellipsis">${h(title)}</h2><span class="cnt">${total}</span><span class="grow"></span>
    <button class="btn icon ghost sm" type="button" title="${tr`Relever maintenant`}" data-relever>${ico("refresh", "sm")}</button>`;
}

export function listTools(q: string, placeholder: string): string {
  return `<label class="search grow">${ico("search", "sm")}<input type="search" placeholder="${h(placeholder)}" data-mq value="${h(q)}" aria-label="${tr`Chercher`}" maxlength="${MAIL_LIMITS.search}"></label>`;
}

export function listFilters(filter: MailState): string {
  return `<div class="seg" role="group" aria-label="${tr`Filtrer`}">${FILTERS.map(([k, label]) => `<button type="button" data-filtre="${k}" aria-pressed="${filter === k}">${h(label)}</button>`).join("")}</div>`;
}

export interface RowView {
  now: number;
  selected: string;
  checked: ReadonlySet<string>;
  /** Plusieurs boîtes dans la vue : chaque ligne dit la sienne. */
  many: boolean;
  boxes: ReadonlyMap<string, BoxView>;
}

function boxMark(b: BoxView | undefined): string {
  return b ? `<span class="box-mark"><span class="dot c${b.color}"></span>${h(b.title)}</span>` : "";
}

/** Ce qu'elle a fait d'un mail, en marques roses (et ce que le serveur en dit). */
export function herMarks(r: Pick<MailRow, "her" | "answered" | "triage">): string {
  const her = r.her;
  const out: string[] = [];
  const triage = triageLabel(r.triage);
  if (triage?.row) out.push(`<span class="mk${triage.quiet ? " quiet" : ""}" title="${h(triage.note || triage.text)}">${ico(triage.icon)}${h(triage.text)}</span>`);
  if (her?.important) out.push(`<span class="tag danger">${tr`important`}</span>`);
  if (her?.needs_reply) out.push(`<span class="tag warn">${tr`réponse attendue`}</span>`);
  if (her?.read) {
    const how = howLabel(her.how);
    out.push(`<span class="mk${how.icon === "eye" ? "" : " quiet"}">${ico(how.icon)}${h(how.text)}</span>`);
  }
  if (her?.draft) out.push(`<span class="mk">${ico("pen")}${tr`brouillon prêt`}</span>`);
  else if (her?.asked) out.push(`<span class="mk quiet">${ico("sparkle")}${tr`elle s'y met`}</span>`);
  if (r.answered) out.push(`<span class="tag">${tr`répondu`}</span>`);
  return out.join("");
}

export function mailRow(r: MailRow, v: RowView, canTidy: boolean): string {
  const b = v.boxes.get(r.box);
  const marks = `${v.many ? boxMark(b) : ""}${herMarks(r)}`;
  const from = personName(r.from) || tr("(sans expéditeur)");
  return `<div class="li mrow${r.seen ? "" : " unread"}" role="button" tabindex="0" data-mail="${h(r.ref)}" aria-selected="${v.selected === r.ref}">
    ${canTidy ? `<label class="mrow-check" title="${tr`Choisir`}"><input type="checkbox" data-coche="${h(r.ref)}"${v.checked.has(r.ref) ? " checked" : ""}></label>` : '<span class="mrow-check"></span>'}
    <span class="mrow-av">${avatar(from, "sm", r.from.address || from)}</span>
    <span class="li-main"><span class="li-top"><span class="li-title">${h(from)}</span>${r.attachments ? ico("clip", "xs") : ""}${r.flagged ? `<span class="star">${ico("star", "xs")}</span>` : ""}<time>${h(shortWhen(r.date, v.now))}</time></span>
      <span class="li-sub">${h(r.subject || tr("(sans objet)"))}</span><span class="li-snip">${h(r.snippet)}</span>
      ${marks ? `<span class="li-marks">${marks}</span>` : ""}</span></div>`;
}

function recipients(people: readonly Person[]): string {
  if (!people.length) return tr("(personne)");
  const names = people.map(personName);
  return names.length > 2 ? `${names.slice(0, 2).join(", ")} +${names.length - 2}` : names.join(", ");
}

/** « À … » d'une ligne : leurs noms, quand la boîte les connaît ; leurs adresses au survol. */
function toTitle(people: readonly Person[]): string {
  const addresses = people.map((p) => p.address).filter(Boolean).join(", ");
  return `<span class="li-title"${addresses ? ` title="${h(addresses)}"` : ""}>${tr`À ${h(recipients(people))}`}</span>`;
}

export function sentRow(s: SentMail, v: RowView): string {
  const b = v.boxes.get(s.box);
  const first = s.to[0];
  const marks = `${v.many ? boxMark(b) : ""}${s.by ? "" : `<span class="mk">${ico("pen")}${tr`envoyé par elle`}</span>`}`;
  return `<button class="li mrow" type="button" data-mail="${h(s.ref)}" aria-selected="${v.selected === s.ref}">
    <span class="mrow-check"></span><span class="mrow-av">${first ? avatar(personName(first), "sm", first.address) : avatar("?", "sm")}</span>
    <span class="li-main"><span class="li-top">${toTitle(s.to)}${s.attachments ? ico("clip", "xs") : ""}<time>${h(shortWhen(s.date, v.now))}</time></span>
      <span class="li-sub">${h(s.subject || tr("(sans objet)"))}</span><span class="li-snip">${h(s.snippet)}</span>
      ${marks ? `<span class="li-marks">${marks}</span>` : ""}</span></button>`;
}

/** L'état d'un de ses brouillons, en mots, et son ton. */
export function draftState(d: Pick<MailDraft, "state" | "edited">): [string, string] {
  const states: Record<DraftState, [string, string]> = {
    attend: ["warn", tr("attend ton accord")],
    approuve: ["info", tr("approuvé, en partance")],
    parti: ["ok", tr("parti")],
    refuse: ["", tr("refusé")],
    echec: ["danger", tr("échec de l'envoi")],
  };
  const [tone, label] = states[d.state] ?? ["", d.state];
  return [tone, d.edited && (d.state === "parti" || d.state === "approuve") ? tr`${label} · retouché par toi` : label];
}

function draftBlocked(d: MailDraft): boolean {
  return !!(d.preview?.blocked || d.to_fill);
}

export function draftRow(d: MailDraft, v: RowView): string {
  const [tone, label] = draftState(d);
  const parsed = parseAddresses(d.preview?.to || d.to);
  const to = d.to_people?.length ? d.to_people : parsed.length ? parsed : [{ name: d.to, address: d.to }];
  const b = v.boxes.get(d.box);
  return `<button class="li mrow draft" type="button" data-draft="${h(d.id)}" aria-selected="${v.selected === `brouillon/${d.id}`}">
    <span class="mrow-check"></span><span class="mrow-av">${mikaAvatar("sm")}</span>
    <span class="li-main"><span class="li-top">${toTitle(to)}<time>${h(shortWhen(d.at, v.now))}</time></span>
      <span class="li-sub">${h(d.subject || tr("(sans objet)"))}</span><span class="li-snip">${h(bodyLead(d.body))}</span>
      <span class="li-marks">${v.many ? boxMark(b) : ""}<span class="tag ${tone}">${h(label)}</span>${draftBlocked(d) && d.state === "attend" ? `<span class="tag danger">${tr`à compléter`}</span>` : ""}</span></span></button>`;
}

export function emptyList(icon: IconName, title: string, text: string): string {
  return `<div class="empty">${ico(icon)}<b>${h(title)}</b><p>${h(text)}</p></div>`;
}

export function listFoot(total: number, page: number, size: number): string {
  if (total <= size) return "";
  const from = (page - 1) * size + 1;
  const to = Math.min(total, page * size);
  return `<button class="btn xs icon ghost" type="button" data-page="${page - 1}" title="${tr`Plus récents`}"${page <= 1 ? " disabled" : ""}>${ico("chev-left", "xs")}</button>
    <span class="small muted">${tr`${from}–${to} sur ${total}`}</span>
    <button class="btn xs icon ghost" type="button" data-page="${page + 1}" title="${tr`Plus anciens`}"${to >= total ? " disabled" : ""}>${ico("chev-right", "xs")}</button>`;
}

// ── La liseuse ────────────────────────────────────────────────────────

export interface ReaderView {
  now: number;
  box: BoxView | null;
  caps: Caps;
  /** L'adresse de son cadre (un mail HTML). */
  frame: string;
  /** Ses images distantes, montrées cette fois. */
  imagesOnce: boolean;
  /** Son brouillon qui attend pour ce mail (dans « Ses brouillons »). */
  draft: MailDraft | null;
  /** Une réponse demandée, pas encore écrite (« Elle s'y met… »). */
  asked: boolean;
  /** Où elle en est, en direct (ADR 0306) : l'étape et son chrono, sur une ligne ; `null` : rien en cours. */
  work?: Work | null;
  /** La réponse en place, déjà rendue (vide : la bande « Répondre à … »). */
  composer: string;
  /** Son brouillon est déjà repris dans la réponse en place. */
  taken?: boolean;
  mobile: boolean;
  /** Une de ses propriétaires (`GET /api/moi` → `owner`) : seule elle règle les images d'un expéditeur « toujours »
   *  — ce choix vaut pour tout le serveur ; les autres les affichent cette fois. */
  owner?: boolean;
}

function sharedBanner(box: MailBox): string {
  return `<div class="rd-shared">${ico("lock", "sm")}<span><b>${tr`Boîte ${h(ofName(box.owner_name || tr("son propriétaire")))}`}</b>, ${h(shareSentence(box.level, box.owner_name))}</span></div>`;
}

function toLine(m: MailFull, box: BoxView | null): string {
  const own = box?.box.level === "proprietaire";
  const mine = (p: Person) => !!box && sameAddress(p.address, box.box.address);
  const who = (p: Person) => (mine(p) ? (own ? tr("toi") : firstName(box!.box.owner_name) || personName(p)) : personName(p));
  const people = m.to.length ? m.to : box ? [{ name: "", address: box.box.address }] : [];
  const shown = people.slice(0, 3).map((p) => `${h(who(p))} &lt;${h(p.address)}&gt;`);
  const more = people.length > 3 ? ` +${people.length - 3}` : "";
  return tr`à ${shown.join(", ")}${more}`;
}

export function attachmentKind(a: Pick<MailAttachment, "name" | "mime">): string {
  const ext = /\.([a-z0-9]{1,5})$/i.exec(a.name)?.[1];
  if (ext) return ext.toUpperCase();
  const sub = a.mime.split("/")[1] ?? "";
  return (sub.split(/[.+;-]/)[0] || "FICHIER").slice(0, 5).toUpperCase();
}

function pieces(m: MailFull, url: (part: string) => string): string {
  if (!m.attachments.length) return "";
  return `<div class="rd-pieces"><h4>${tr`Pièces jointes`} <span class="cnt">${m.attachments.length}</span></h4><div class="row wrap">${m.attachments
    .map((a) => {
      const kind = attachmentKind(a);
      return `<div class="piece"><span class="piece-ico">${h(kind)}</span><span class="piece-main"><b class="ellipsis" title="${h(a.name)}">${h(a.name)}</b><small>${h(kind)}${a.size ? ` · ${h(sizeLabel(a.size))}` : ""}</small></span>
        <a class="btn xs icon ghost" href="${h(url(a.part))}" target="_blank" rel="noopener" download="${h(a.name)}" title="${tr`Télécharger`}">${ico("download", "xs")}</a></div>`;
    })
    .join("")}</div></div>`;
}

/** Où elle en est d'une réponse à ce mail (ADR 0306) : sa ligne seule, que l'écran repeint dans sa case
 *  (`data-rd-work`) à chaque étape sans redessiner la liseuse ; un moteur qui ne le dit pas : « elle s'y met ». */
export function readerWork(v: Pick<ReaderView, "draft" | "asked" | "work" | "now">): string {
  if (v.draft) return "";
  if (v.work) return workLine(v.work, v.now, "rd-asked", ico("sparkle", "xs"));
  return v.asked ? `<span class="rd-asked">${ico("sparkle", "xs")}${tr`Elle s'y met… sa réponse arrivera dans « Ses brouillons », et ici.`}</span>` : "";
}

export function readerMail(m: MailFull, v: ReaderView, fileUrl: (part: string) => string): string {
  const box = v.box?.box ?? null;
  const shared = !!box && box.level !== "proprietaire";
  const c = v.caps;
  const her = m.her;
  const from = personName(m.from) || tr("(sans expéditeur)");
  const tags = [
    her?.important ? `<span class="tag danger">${tr`important`}</span>` : "",
    her?.needs_reply ? `<span class="tag warn">${tr`réponse attendue`}</span>` : "",
    m.flagged ? `<span class="tag accent">${tr`★ suivi`}</span>` : "",
    m.answered ? `<span class="tag">${tr`répondu`}</span>` : "",
    m.sent ? `<span class="tag">${ico("send", "xs")}${tr`parti de ta boîte`}</span>` : "",
  ].join("");
  // un mail parti de sa boîte, sans copie reçue, ne se répond pas (l'API refuse, 409) : il se transfère ; et elle
  // ne prépare jamais de réponse à un mail parti de ta boîte, même revenu en copie (409 aussi)
  const canAnswer = c.write && answerable(m);
  const actions =
    c.write || c.prepare
      ? `<div class="rd-actions" data-rd-actions>
        ${canAnswer ? `<button class="btn sm" type="button" data-act="repondre">${ico("reply", "sm")}${tr`Répondre`}</button>
        <button class="btn sm rd-sec" type="button" data-act="tous" title="${tr`Répondre à tous`}">${ico("reply-all", "sm")}<span class="lbl">${tr`Répondre à tous`}</span></button>` : ""}
        ${c.write ? `<button class="btn sm${canAnswer ? " rd-sec" : ""}" type="button" data-act="transferer" title="${tr`Transférer`}">${ico("forward", "sm")}<span class="lbl">${tr`Transférer`}</span></button>` : ""}
        ${c.prepare && !m.sent && !v.composer ? `<button class="btn sm mika" type="button" data-act="preremplir">${ico("sparkle", "sm")}${tr`Préremplir avec Mika`}</button>` : ""}
        <span class="grow"></span>
        ${c.write ? readerTidy(m, inTrashFolder(v.box?.box, m.folder)) : ""}</div>`
      : "";
  const summary = her?.summary ? `<span>${quoted(h(her.summary))}</span>` : "";
  const draftActions = v.draft
    ? `<div class="mn-actions"><button class="btn xs mika" type="button" data-ouvrir-brouillon="${h(v.draft.id)}">${ico("pen", "xs")}${tr`Relire son brouillon`}</button>
        ${canAnswer && !v.taken ? `<button class="btn xs ghost" type="button" data-act="reprendre-brouillon">${ico("reply", "xs")}${tr`Le reprendre dans ta réponse`}</button>` : ""}
        ${c.decide && v.draft.in_reply_to ? `<button class="btn xs ghost" type="button" data-act="autre-version">${tr`Lui demander une autre version`}</button>` : ""}</div>`
    : "";
  const asked = !v.draft && (v.asked || v.work) ? `<div class="rd-work" data-rd-work role="status">${readerWork(v)}</div>` : "";
  // son tri (ADR 0240), puis sa lecture à elle : « lu par son tri · archivé par elle »
  const triage = triageLabel(m.triage);
  const seenBy = [triage?.text ?? "", her?.read ? howLabel(her.how).text : ""].filter(Boolean).join(" · ") || (her?.noticed ? tr("remarqué") : "");
  const triageNote = triage?.note ? `<span class="small muted">${h(triage.note)}</span>` : "";
  // ce que tes consignes de tri en ont fait (ADR 0243)
  const rules = [
    her?.alert ? tr("Tes consignes de tri demandent de te prévenir de ce mail.") : "",
    her?.filed ? tr`Rangé dans « ${her.filed} » selon tes consignes de tri.` : "",
  ].filter(Boolean).map((line) => `<span class="small">${h(line)}</span>`).join("");
  const knows = her?.noticed || her?.read || summary || v.draft || v.asked || v.work || triage?.note || rules;
  const note = knows
    ? `<div class="mika-note rd-note">${mikaAvatar("sm")}<div class="mn-body"><div class="mn-title">${ico("eye", "xs")}${tr`Ce qu'elle en sait${seenBy ? ` · ${h(seenBy)}` : ""}`}</div>
        ${summary}${triageNote}${rules}${asked}${draftActions}</div></div>`
    : "";
  const masked = m.html && m.images.remote && !m.images.shown && !v.imagesOnce;
  // « toujours pour cet expéditeur » vaut pour tout le serveur : une de ses propriétaires seulement (l'API : 403 sinon)
  const always = c.write && !!v.owner;
  const images = masked
    ? `<div class="rd-images">${ico("image", "sm")}<span>${tr`Ses images distantes sont masquées : les charger dit à l'expéditeur que tu as ouvert ce mail.`}</span>
        <button class="btn xs" type="button" data-images="fois">${tr`Les afficher cette fois`}</button>${always ? `<button class="btn xs ghost" type="button" data-images="toujours">${tr`Toujours pour cet expéditeur`}</button>` : ""}</div>`
    : m.html && m.images.shown && always
      ? `<p class="small muted rd-images-on">${ico("image", "xs")}${tr`Ses images s'affichent pour cet expéditeur.`} <button class="linkish" type="button" data-images="jamais">${tr`Ne plus les afficher`}</button></p>`
      : "";
  const frame = m.html
    ? `<div class="rd-frame framed" title="${tr`Le mail s'affiche dans un cadre isolé (ADR 0169)`}"><iframe data-frame sandbox="allow-popups allow-popups-to-escape-sandbox allow-same-origin" src="${h(v.frame)}" title="${h(m.subject || tr("Le mail"))}" referrerpolicy="no-referrer"></iframe></div>`
    : `<div class="rd-frame">${textHtml(m.body) || `<p class="muted">${tr`(ce mail n'a pas de texte)`}</p>`}</div>`;
  const partial = m.complete ? "" : `<p class="small muted">${ico("info", "xs")} ${tr`Ce mail n'est relevé qu'en partie : son texte complet n'a pas encore été lu sur le serveur.`}</p>`;
  // à qui ira la réponse : l'expéditeur — ou, pour une copie revenue de ton propre mail, ses destinataires
  const answered = m.sent ? replyTargets(m, box?.address ?? "", false).to[0] : undefined;
  const answeredName = answered ? personName(answered) : from;
  const reply = canAnswer ? v.composer || `<button class="rd-reply-stub" type="button" data-act="repondre">${ico("reply", "sm")}${tr`Répondre à ${h(firstName(answeredName) || answeredName)}…`}</button>` : "";
  return `<div class="rd">
    ${shared && box ? sharedBanner(box) : ""}
    <div class="rd-head"><h2>${h(m.subject || tr("(sans objet)"))}</h2><div class="row wrap" data-rd-tags>${tags}</div></div>
    <div class="rd-from">${avatar(from, "lg", m.from.address || from)}<div class="grow"><b>${h(from)}</b>${m.from.address && m.from.address !== from ? ` <span class="muted">&lt;${h(m.from.address)}&gt;</span>` : ""}
      <div class="small muted">${toLine(m, v.box)}${m.cc.length ? ` · cc ${h(m.cc.map(personName).join(", "))}` : ""} · ${boxMark(v.box ?? undefined)} · ${h(dayAndClock(m.date, v.now))}</div></div></div>
    ${actions}${note}${images}${frame}${partial}${pieces(m, fileUrl)}${reply}
  </div>`;
}

/** Les gestes de « ranger » de la liseuse (repeints seuls quand un drapeau change) ; dans la corbeille, pas
 *  « Corbeille ». */
export function readerTidy(m: Pick<MailFull, "seen" | "flagged">, inTrash = false): string {
  return `<button class="btn sm icon ghost" type="button" data-act="archiver" title="${tr`Archiver`}">${ico("archive", "sm")}</button>
    <button class="btn sm icon ghost" type="button" data-act="lu" title="${m.seen ? tr("Marquer non lu") : tr("Marquer comme lu")}">${ico(m.seen ? "mail" : "check", "sm")}</button>
    <button class="btn sm icon ghost${m.flagged ? " on" : ""}" type="button" data-act="suivre" title="${m.flagged ? tr("Ne plus suivre") : tr("Suivre")}" aria-pressed="${m.flagged}">${ico("star", "sm")}</button>
    <button class="btn sm icon ghost" type="button" data-act="deplacer" title="${tr`Déplacer dans un dossier`}">${ico("folder", "sm")}</button>
    ${inTrash ? "" : `<button class="btn sm icon ghost" type="button" data-act="corbeille" title="${tr`Corbeille`}">${ico("trash", "sm")}</button>`}`;
}

export interface DraftReaderView {
  now: number;
  box: BoxView | null;
  caps: Caps;
  mobile: boolean;
  /** Son envoi est en route : « Envoyer » attend. */
  sending?: boolean;
}

export function readerDraft(d: MailDraft, v: DraftReaderView): string {
  const [tone, label] = draftState(d);
  const box = v.box?.box ?? null;
  const waiting = d.state === "attend";
  const blocked = d.preview?.blocked || (waiting && d.to_fill ? tr("il reste des passages à compléter") : "");
  const text = d.preview?.text ?? d.body;
  // l'expéditeur tel qu'il partira (sa voix) ; un serveur d'avant ne le dit que par l'aperçu : sinon, la boîte seule
  const from = draftSender(d);
  const original = d.original
    ? `<button class="linkish" type="button" data-ouvrir-mail="${h(d.in_reply_to)}">${h(d.original.subject || tr("(sans objet)"))}</button><span class="muted"> · ${h(d.original.from)}</span>`
    : d.in_reply_to
      ? `<button class="linkish" type="button" data-ouvrir-mail="${h(d.in_reply_to)}">${tr`le mail d'origine`}</button>`
      : "";
  const owner = box?.owner_name || tr("son propriétaire");
  const decide = waiting && v.caps.decide
    ? `<div class="rd-decide"><button class="btn sm ghost danger" type="button" data-decide="refuser">${tr`Refuser`}</button>
        ${d.in_reply_to ? `<button class="btn sm" type="button" data-decide="reprendre">${ico("refresh", "sm")}<span class="lbl">${tr`Lui demander de le reprendre`}</span></button>` : ""}
        <button class="btn sm" type="button" data-decide="retoucher">${ico("pen", "sm")}${tr`Retoucher`}</button><span class="grow"></span>
        <button class="btn sm primary" type="button" data-decide="envoyer"${blocked || !d.preview || v.sending ? " disabled" : ""}>${ico("send", "sm")}${v.sending ? tr("Envoi…") : tr("Envoyer")}</button></div>
      <p class="small muted">${tr`Rien ne part sans toi. Ce que tu changes, elle l'apprend : sa version et la tienne.`}</p>`
    : waiting
      ? `<div class="rd-shared">${ico("lock", "sm")}<span>${tr`Ce brouillon attend la décision de <b>${h(owner)}</b> : c'est le propriétaire de la boîte qui décide de ce qui en part.`}</span></div>`
      : `<p class="small muted">${h(label.charAt(0).toUpperCase() + label.slice(1))}${d.decided_at ? ` · ${h(dayAndClock(d.decided_at, v.now))}` : ""}.${d.note ? tr` Note : « ${h(d.note)} ».` : ""}</p>`;
  return `<div class="rd">
    <div class="rd-head"><h2>${h(d.subject || tr("(sans objet)"))}</h2><div class="row wrap"><span class="tag ${tone}">${h(label)}</span>${blocked && waiting ? `<span class="tag danger">${tr`à compléter`}</span>` : ""}<span class="mk">${ico("pen")}${tr`rédigé par Mika`}</span></div></div>
    <h4 class="rd-h4">${waiting ? tr("Ce qui partira") : d.state === "parti" ? tr("Ce qui est parti") : tr("Son brouillon")}</h4>
    <dl class="kv rd-kv">${from ? `<dt>${tr`De`}</dt><dd>${h(from)}</dd>` : ""}<dt>${tr`À`}</dt><dd>${h(d.preview?.to || d.to || "—")}</dd>
      ${(d.preview?.cc || d.cc) ? `<dt>${tr`Cc`}</dt><dd>${h(d.preview?.cc || d.cc)}</dd>` : ""}<dt>${tr`Objet`}</dt><dd>${h(d.preview?.subject || d.subject)}</dd>
      ${original ? `<dt>${tr`En réponse à`}</dt><dd>${original}</dd>` : ""}${box ? `<dt>${tr`Boîte`}</dt><dd>${boxMark(v.box ?? undefined)}</dd>` : ""}</dl>
    <pre class="rd-exact">${markToFill(h(text))}</pre>
    ${blocked && waiting ? `<div class="rd-block">${ico("alert", "sm")}${tr`Il ne peut pas partir tel quel : ${h(blocked)}. Retouche-le.`}</div>` : ""}
    ${decide}
  </div>`;
}

export function readerEmpty(icon: IconName, title: string, text: string): string {
  return `<div class="empty">${ico(icon)}<b>${h(title)}</b><p>${h(text)}</p></div>`;
}

// ── Écrire ────────────────────────────────────────────────────────────

const RECIPIENT_LABEL = { to: tr("Destinataires"), cc: tr("Copie"), bcc: tr("Copie cachée") } as const;

/** `typed` : ce qu'on tapait dans le champ et qui n'est pas encore une puce (repeint, il reste). */
export function recipientField(field: "to" | "cc" | "bcc", people: readonly Person[], placeholder: string, typed = ""): string {
  return `<div class="rcpt" data-rcpt="${field}">${people.map(chip).join("")}<input data-ac placeholder="${h(placeholder)}" autocomplete="off" aria-label="${RECIPIENT_LABEL[field]}"${typed ? ` value="${h(typed)}"` : ""}></div>`;
}

/** Les pièces d'un mail qu'on écrit : une puce par fichier, qu'on retire tant qu'il n'est pas parti. */
export function pieceChips(pieces: readonly Piece[]): string {
  return pieces
    .map((p, i) => `<span class="chip piece-chip" title="${h(p.name)}">${ico("clip", "xs")}<span class="ellipsis">${h(p.name)}</span><small>${h(sizeLabel(p.size))}</small><button type="button" title="${tr`Retirer ${h(p.name)}`}" aria-label="${tr`Retirer ${h(p.name)}`}" data-retirer-piece="${i}">${ico("x", "xs")}</button></span>`)
    .join("");
}

/** Le champ qu'on déclenche pour choisir des fichiers (invisible : un bouton ou un dépôt le montre). */
const FILE_INPUT = `<input type="file" multiple hidden data-fichiers aria-label="${tr`Joindre des fichiers`}">`;

/** Joindre, dans la fenêtre d'un mail : glisser ou choisir, puis la liste de ce qui partira. */
function piecesPicker(): string {
  return `<div class="cf-pieces">
      <div class="dropzone" data-depot>${ico("upload", "sm")}<span>${tr`Glisse des fichiers ici, ou`} <button class="linkish" type="button" data-joindre>${tr`choisis-les`}</button> · ${tr`${PIECE_LIMITS.each / (1024 * 1024)} Mo par pièce`}</span></div>
      ${FILE_INPUT}
      <div class="cf-pieces-list" data-jointes></div>
    </div>`;
}

export interface InlineReply {
  all: boolean;
  to: Person[];
  /** L'objet : « Re: … », ou celui de son brouillon repris. */
  subject: string;
  cc: Person[];
  showCc: boolean;
  /** Ses copies cachées (ADR 0214). */
  bcc: Person[];
  showBcc: boolean;
  /** Ce qui part avec elle (ADR 0214). */
  files: File[];
  body: string;
  quote: boolean;
  /** Le brouillon d'elle repris ici (son identifiant). */
  fromDraft: string;
  filled: string;
  sending: boolean;
  error: string;
  /** Ce qu'on tapait dans un champ de destinataires, pas encore en puce : un repeint ne l'efface pas. */
  typed: { to: string; cc: string; bcc: string };
  /** Qui signe son brouillon repris (`draftSender`), quand c'est par lui qu'elle part (tu décides de ses
   *  brouillons) ; vide : ta réponse, à ton nom. */
  sender: string;
  /** La clé de cet envoi, liée à ce qui part : gardée pour le même mail tant qu'on ne sait pas s'il est parti. */
  key: SendKey;
}

export function inlineReply(c: InlineReply, box: BoxView | null, canPrepare: boolean, canCorrect = false): string {
  // par son brouillon (sans pièce ni copie cachée), elle part dans sa voix ; sinon c'est ta réponse, à ton nom
  const viaDraft = !!c.sender && !c.files.length && !c.bcc.length;
  const from = viaDraft ? c.sender : box ? fromText(box.box) : "";
  return `<div class="composer rd-reply${c.filled ? " filled" : ""}" data-reply data-depot>
    <div class="rd-reply-head"><span class="small muted">${tr`De`}</span><span class="small rd-reply-from" title="${h(from)}">${h(from)}</span>
      <span class="small muted">${tr`À`}</span>${recipientField("to", c.to, tr("Ajouter…"), c.typed.to)}${c.showCc ? "" : `<button class="btn xs ghost" type="button" data-act="cc">${tr`Cc`}</button>`}${c.showBcc ? "" : `<button class="btn xs ghost" type="button" data-act="cci">${tr`Cci`}</button>`}</div>
    ${c.showCc ? `<div class="rd-reply-head"><span class="small muted">${tr`Cc`}</span>${recipientField("cc", c.cc, tr("Copie…"), c.typed.cc)}</div>` : ""}
    ${c.showBcc ? `<div class="rd-reply-head"><span class="small muted">${tr`Cci`}</span>${recipientField("bcc", c.bcc, tr("Copie cachée…"), c.typed.bcc)}</div>` : ""}
    <div class="ac-pop" data-acpop hidden></div>
    ${c.filled ? `<div class="tm-filled">${ico("sparkle", "xs")}${tr`${h(c.filled)} — relis avant d'envoyer`}<button type="button" class="btn xs ghost" data-act="vider">${tr`Effacer`}</button></div>` : ""}
    <textarea rows="5" data-rd-txt placeholder="${tr`Ta réponse…`}" aria-label="${tr`Ta réponse`}" maxlength="${MAIL_LIMITS.body}">${h(c.body)}</textarea>
    <div class="cf-pieces-list" data-jointes>${pieceChips(c.files)}</div>
    ${c.error ? `<p class="small rd-reply-error">${ico("alert", "xs")}${h(c.error)}</p>` : ""}
    <div class="cmp-bar"><button class="btn icon ghost sm" type="button" data-joindre title="${tr`Joindre des fichiers (${PIECE_LIMITS.each / (1024 * 1024)} Mo par pièce)`}" aria-label="${tr`Joindre des fichiers`}">${ico("clip")}</button>${FILE_INPUT}${canPrepare ? `<button class="btn sm mika" type="button" data-act="preremplir">${ico("sparkle", "sm")}<span class="lbl">${tr`Préremplir avec Mika`}</span></button>` : ""}${correctButton('data-act="corriger"', canCorrect)}
      <label class="small muted row cite" title="${tr`Citer le mail auquel tu réponds`}"><input type="checkbox" data-quote${c.quote ? " checked" : ""}><span class="lbl">${tr`citer le mail`}</span></label><span class="grow"></span>
      ${countSpan(c.body, MAIL_LIMITS.body)}
      <button class="btn sm ghost" type="button" data-act="fermer-rep">${tr`Annuler`}</button>
      <button class="btn sm primary" type="button" data-act="envoyer"${c.sending ? " disabled" : ""}>${ico("send", "sm")}<span class="lbl">${c.sending ? tr("Envoi…") : tr("Envoyer")}</span></button></div></div>`;
}

export interface ComposeForm {
  kind: "new" | "forward" | "edit";
  /** Les boîtes d'où l'on peut écrire (un mail nouveau) ; sinon la boîte imposée. */
  boxes: readonly BoxView[];
  box: string;
  to: readonly Person[];
  cc: readonly Person[];
  subject: string;
  body: string;
  /** Un transfert : ses pièces (0 : rien à joindre). */
  attachments: number;
  /** Un brouillon qui répond à un mail : citer ou non. */
  quote: boolean | null;
  /** La retouche d'un brouillon d'elle : l'expéditeur que son aperçu annonce (sa voix), s'il le dit. */
  sender?: string;
}

export function composeForm(f: ComposeForm): string {
  // ce que porte un mail écrit à la main depuis la boîte (`from`, quelle que soit sa voix) ; un brouillon d'elle
  // retouché part tel que son aperçu l'a dit (`sender`)
  const fixed = f.boxes.find((b) => b.box.key === f.box);
  const from = f.kind === "new"
    ? `<select data-de aria-label="${tr`De`}">${f.boxes.map((b) => `<option value="${h(b.box.key)}"${b.box.key === f.box ? " selected" : ""}>${h(fromText(b.box))}</option>`).join("")}</select>`
    : `<span class="cf-fixed">${h(f.sender || (fixed ? fromText(fixed.box) : f.box))}</span>`;
  const showCc = f.cc.length > 0;
  // un brouillon d'elle se retouche : il part tel qu'il est lu, sans pièce ni copie cachée
  const whole = f.kind !== "edit";
  return `<div class="cmp-form" data-compose>
    <div class="cf-row"><span>${tr`De`}</span>${from}<span></span></div>
    <div class="cf-row"><span>${tr`À`}</span>${recipientField("to", f.to, tr("Un nom ou une adresse…"))}<span class="row">${showCc ? "" : `<button class="btn xs ghost" type="button" data-cc>${tr`Cc`}</button>`}${whole ? `<button class="btn xs ghost" type="button" data-bcc>${tr`Cci`}</button>` : ""}</span></div>
    <div class="cf-row" data-ccrow${showCc ? "" : " hidden"}><span>${tr`Cc`}</span>${recipientField("cc", f.cc, tr("Copie…"))}<span></span></div>
    ${whole ? `<div class="cf-row" data-bccrow hidden><span>${tr`Cci`}</span>${recipientField("bcc", [], tr("Copie cachée…"))}<span></span></div>` : ""}
    <div class="ac-pop" data-acpop hidden></div>
    <label class="cf-row"><span>${tr`Objet`}</span><input data-objet value="${h(f.subject)}" placeholder="${tr`Objet`}" maxlength="${MAIL_LIMITS.subject}"></label>
    <textarea rows="10" data-corps placeholder="${f.kind === "forward" ? tr("Un mot d'accompagnement (facultatif)…") : tr("Ton message…")}" aria-label="${tr`Le message`}" maxlength="${MAIL_LIMITS.body}">${h(f.body)}</textarea>
    ${countSpan(f.body, MAIL_LIMITS.body, "cf-count")}
    ${whole ? piecesPicker() : ""}
    ${f.kind === "forward" && f.attachments ? `<label class="small row cf-check"><input type="checkbox" data-pieces checked>${many(f.attachments) ? tr`Joindre ses ${f.attachments} pièces jointes` : tr("Joindre sa pièce jointe")}</label>` : ""}
    ${f.kind === "forward" ? `<p class="small muted">${tr`Le message d'origine complet suit ton texte.`}</p>` : ""}
    ${f.quote !== null ? `<label class="small row cf-check"><input type="checkbox" data-citer${f.quote ? " checked" : ""}>${tr`Citer le mail auquel il répond`}</label>` : ""}
    <p class="small cf-error" data-erreur hidden></p>
  </div>`;
}

/** Les capacités d'une boîte (sa boîte, ou celle d'un partage). */
export function boxCaps(box: MailBox | null | undefined): Caps {
  return caps(box?.level ?? "lire");
}

