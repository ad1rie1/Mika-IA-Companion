/**
 * Le dessin du chat du terminal (ADR 0343), pur : la forme de la maquette validée
 * (`maquette/ecrans/serveurs-terminal-chat.js`, ses classes `svc-…`). Le panneau « Mika » devient le fil de travail de
 * la machine : l'en-tête, la ligne d'état (« Ta présence suffit », « Coupée de ta session », « Pas encore de session »),
 * le fil — ses bulles et ses cartes « Son travail », par le balisage du chat (`screens/chat/markup.ts`) —, le bas (la
 * carte de sa commande, « Elle attend ton invite », un mot de passe que ton shell demande), puis le champ. Tout texte
 * venu du serveur passe par `h()` ; sa réponse pro, par `renderProMarkdown` (dans `mikaMessage`).
 */
import { many, tr } from "../../lang/tr";
import type { Accord, InjectEntry, ServerLevel, TerminalMika } from "../../api/servers";
import { API_BASE } from "../../network/api";
import { mikaAvatar } from "../../mika/face";
import { h } from "../../shell/dom";
import { ico } from "../../shell/icons";
import { ASLEEP_NOTE, asleepNoteShown, timeMarkers, type StoredMessage } from "../../ui/chatSync";
import { placeCards, type WorkCard } from "../../ui/toolActivity";
import { mikaMessage, typedText, userMessage, workCard, type ThreadView } from "../chat/markup";
import {
  commandStart,
  injectChoice,
  presenceWords,
  readQuote,
  sudoOfHers,
  waitingWhy,
  type PasswordPrompt,
  type Quote,
  type Typing,
} from "./strand";
import { accordCommand, hhmm, levelOf, machineHash } from "./words";

/** Ce que le panneau lit d'un onglet du terminal (`terminal.ts::Tab`). */
export interface PanelTab {
  id: number;
  machine: number;
  key: string;
  user: string;
  phase: "attente" | "cle" | "ouverte" | "fermee" | "echec";
  mika: TerminalMika | null;
  levelHint: ServerLevel | "";
  /** Le compte de la session est « réservé aux personnes » : elle lit ton écran, elle n'y tape rien. */
  peopleOnly: boolean;
  typing: Typing | null;
  password: PasswordPrompt | null;
  accords: readonly Accord[];
  deciding: ReadonlySet<number>;
  entries: readonly InjectEntry[] | null;
  /** La citation posée dans le champ de cet onglet (une sélection de son écran). */
  quote: Quote | null;
  /** Injecter depuis la carte du mot de passe : `sent` parti, `done` tapé (sans Entrée) ; vide sinon. */
  injecting: "" | "sent" | "done";
}

/** Ce que le panneau lit du fil de la machine (`strandPanel.ts::MachineThread`). */
export interface PanelThread {
  /** `""` : pas encore connu (le serveur le dit à `ready`). */
  strand: string;
  messages: readonly StoredMessage[];
  cards: readonly WorkCard[];
  /** « Mika écrit… » */
  writing: boolean;
  older: "none" | "more" | "loading";
  openWork: ReadonlySet<string>;
  /** Ses commandes refusées ici (l'instant du refus) : une ligne dans le fil, comme la maquette. */
  refusals: readonly number[];
  /** Le fil d'avant, quand un autre terminal ou appareil en a lié un autre à la machine ; vide sinon. */
  previous: string;
}

/** Sa commande est-elle sur une carte de ce terminal ? (`op: "taper"`) */
export function isTyped(a: Pick<Accord, "op">): boolean {
  return a.op === "taper";
}

function isSensitive(a: Accord): boolean {
  return a.capability === "bastion.sensitive" || (a.sensitive?.length ?? 0) > 0;
}

/** « Tout accepter » de cette session. */
export function trustOn(t: Pick<PanelTab, "mika">): boolean {
  return t.mika?.trust === true;
}

/** Ce qui attend un geste de toi, en bas du fil : ses cartes, son attente, un mot de passe. */
export function pendingCount(t: PanelTab): number {
  if (t.mika?.cut) return t.accords.length;
  const waiting = t.typing?.state === "waiting" ? 1 : 0;
  const password = t.password && t.typing?.state === "typing" ? 1 : 0;
  return t.accords.length + waiting + password;
}

// ── L'en-tête, la ligne d'état ────────────────────────────────────────

function levelLabel(t: PanelTab): string {
  return t.mika?.level_label || levelOf(t.mika?.level ?? t.levelHint).label;
}

/** Ce qu'elle peut ici : une ligne sous l'en-tête. */
export function etatMarkup(t: PanelTab): string {
  if (t.mika?.cut) {
    return `<div class="svc-etat coupee" data-svc-etat>${ico("sv-ciseaux", "sm")}<div><b>${tr`Coupée de ta session`}</b><span>${tr`Elle ne lit plus ton écran et ne tape plus rien ; vous pouvez toujours parler.`}</span></div><button class="btn sm" type="button" data-svc-rendre="${t.id}">${tr`Lui rendre`}</button></div>`;
  }
  const line = (icon: "eye" | "sv-empreinte" | "terminal" | "history", title: string, text: string) =>
    `<div class="svc-etat" data-svc-etat>${ico(icon, "sm")}<div><b>${h(title)}</b><span>${text}</span></div></div>`;
  if (t.phase === "cle") return line("sv-empreinte", tr("Pas encore de session"), tr("La clé d'hôte attend ta confirmation : elle n'a ni écran à lire ni shell où taper. Vous pouvez parler."));
  if (t.phase === "attente") return line("terminal", tr("Pas encore de session"), tr("Connexion… : elle n'a pas encore d'écran à lire ni de shell où taper. Vous pouvez parler."));
  if (t.phase !== "ouverte") return line("history", tr("Plus de session"), tr("Ce terminal est fermé : elle n'a plus d'écran à lire ni de shell où taper. Vous pouvez parler."));
  const can = t.peopleOnly
    ? tr("Ici, elle lit ton écran ; ce compte est réservé aux personnes : elle n'y tape rien.")
    : tr("Ici, elle lit ton écran et tape dans ton shell.");
  return line("eye", tr("Ta présence suffit"), `${tr`${can} Sans toi, depuis le Chat : « ${h(levelLabel(t))} ». <a href="${machineHash(t.machine, "acces")}">Son niveau</a>`}`);
}

/** L'en-tête : Mika, le fil de la machine, « Ce fil dans le Chat », le menu du fil, replier. */
export function headMarkup(t: PanelTab, known: boolean): string {
  const off = known ? "" : " disabled";
  return `<div class="sv-mp-head">${mikaAvatar("sm", "on")}<div class="grow"><b>${tr`Mika`}</b><small>${tr`fil de travail de ${h(t.key)} · mode pro`}</small></div>
      <button class="btn icon ghost sm" type="button" data-svc-chat title="${tr`Ce fil dans le Chat`}"${off}>${ico("chat", "sm")}</button>
      <button class="btn icon ghost sm" type="button" data-svc-menu="${t.id}" title="${tr`Le fil`}"${off}>${ico("more", "sm")}</button>
      <button class="btn icon ghost sm" type="button" data-sv-panel title="${tr`Replier`}">${ico("chev-right", "sm")}</button></div>`;
}

// ── Le fil ────────────────────────────────────────────────────────────

/** Les bulles de la personne et les siennes, comme dans le chat ; sans 👍/👎 ni fichiers (ils sont dans le Chat). */
const VIEW: Pick<ThreadView, "api" | "operator"> = { api: API_BASE, operator: false };

function bare(msg: StoredMessage): StoredMessage {
  if (!msg.files && !msg.attachments) return msg;
  const { files: _files, attachments: _attachments, ...rest } = msg;
  return rest;
}

/** Ta bulle : une citation de ton écran en tête devient sa pastille (« Ton écran · 4 lignes »), le reste la bulle. */
function mineMarkup(msg: StoredMessage, answered: boolean): string {
  const shown = bare(msg);
  const q = readQuote(typedText(msg));
  if (!q) return userMessage(shown, answered, VIEW);
  const html = userMessage({ ...shown, text: q.rest, matchText: undefined }, answered, VIEW);
  const chip = `<div class="svc-cit" title="${h(q.body)}">${ico("terminal", "xs")}<span>${tr`Ton écran · ${q.lines} ligne${many(q.lines) ? "s" : ""}`}</span></div>`;
  return html.replace(/^(<div class="msg me[^>]*>)/, `$1${chip}`);
}

/** Un fil encore vide : ce que la maquette y dit. */
export function emptyMarkup(t: PanelTab): string {
  const type = t.peopleOnly
    ? tr("Ce compte est réservé aux personnes : elle lit ton écran, elle n'y tape rien.")
    : tr`Ce que tu lui demandes, elle le tape dans ton shell${trustOn(t) ? "" : tr(", sur ta carte")}.`;
  return `<div class="svc-vide">${mikaAvatar("lg")}<b>${tr`Le fil de ${h(t.key)}`}</b>
      <p>${tr`Une conversation en mode pro, rien que sur cette machine : tu la retrouves à chaque terminal ouvert ici, et dans le Chat.`}</p>
      <ul><li>${ico("eye", "xs")}<span>${tr`Elle lit ton écran quand ta question l'exige, et le dit.`}</span></li><li>${ico("terminal", "xs")}<span>${h(type)}</span></li><li>${ico("shield", "xs")}<span>${tr`Une commande sensible attend toujours ta carte.`}</span></li></ul></div>`;
}

function writingRow(on: boolean): string {
  return `<div class="msg her typing-row" data-svc-writing${on ? "" : " hidden"}>${mikaAvatar("sm")}<div class="bubble typing" aria-label="${tr`Mika écrit…`}"><i></i><i></i><i></i></div></div>`;
}

/** « Refusé à 14:20 : rien n'est tapé dans ton shell. » */
function refusalMarkup(at: number): string {
  return `<div class="approval done svc-refus">${ico("x")}<span>${tr`Refusé à ${h(hhmm(at))} : rien n'est tapé dans ton shell.`}</span></div>`;
}

/** Le fil a changé sous nos yeux (lié ailleurs) : l'ancien reste dans le Chat. */
function previousMarkup(previous: string): string {
  if (!previous) return "";
  return `<div class="msg-sys svc-ancien">${ico("threads", "xs")}<span>${tr`Le fil de cette machine a changé (un autre terminal ou appareil en a lié un autre) : l'ancien reste dans le Chat.`}</span><button class="btn xs ghost" type="button" data-svc-ancien="${h(previous)}">${tr`Ouvrir l'ancien fil`}</button></div>`;
}

/** Le fil de la machine : repères de temps, bulles, cartes « Son travail » à leur place, refus, « Mika écrit… ». */
export function threadMarkup(thread: PanelThread, t: PanelTab, now: number): string {
  const all = thread.messages;
  if (!all.length && !thread.cards.length && !thread.refusals.length) return previousMarkup(thread.previous) + emptyMarkup(t) + writingRow(thread.writing);
  const out: string[] = [previousMarkup(thread.previous)];
  const refusals = [...thread.refusals].sort((a, b) => a - b);
  if (thread.older !== "none") {
    const loading = thread.older === "loading";
    out.push(`<div class="chat-older"><button class="btn xs ghost" type="button" data-svc-older${loading ? " disabled" : ""}>${ico("history", "xs")}${loading ? tr("Chargement…") : tr("Messages plus anciens")}</button></div>`);
  }
  const before = new Map<number, string[]>();
  const after = new Map<number, string[]>();
  const end: string[] = [];
  const cards = new Map(thread.cards.map((c) => [c.key, c]));
  for (const place of placeCards(all, thread.cards)) {
    const card = cards.get(place.key);
    if (!card) continue;
    const html = workCard(card, place.collapsed, thread.openWork.has(card.key));
    if (place.where === "end") end.push(html);
    else {
      const at = place.where === "before" ? before : after;
      at.set(place.index, [...(at.get(place.index) ?? []), html]);
    }
  }
  const view: ThreadView = {
    messages: [...all], cards: thread.cards, operator: false, pro: true, shown: (_m, total) => total, split: (text) => [text],
    typing: thread.writing, openWork: thread.openWork, verdictErrors: new Map(), older: "none", now, api: API_BASE,
  };
  const markers = timeMarkers([...all], now);
  let lastHers = -1;
  all.forEach((m, i) => {
    if (m.sender === "vtuber" && !m.inner) lastHers = i;
  });
  all.forEach((msg, index) => {
    while (refusals.length && refusals[0] < msg.ts) out.push(refusalMarkup(refusals.shift() as number));
    const marker = markers[index];
    if (marker) out.push(`<div class="day"><span>${h(marker.label)}</span></div>`);
    out.push(...(before.get(index) ?? []));
    if (msg.sender === "user") {
      out.push(mineMarkup(msg, index < lastHers));
      if (!msg.replyNote && asleepNoteShown([...all], index)) out.push(`<div class="msg-sys me">${ico("moon-z", "xs")}<span>${h(ASLEEP_NOTE)}</span></div>`);
    } else out.push(mikaMessage(bare(msg), view, before.has(index)));
    out.push(...(after.get(index) ?? []));
  });
  out.push(...end, ...refusals.map(refusalMarkup), writingRow(thread.writing));
  return out.join("");
}

// ── Le bas : ce qui attend un geste de toi ────────────────────────────

/** Sa carte : la commande qu'elle voudrait taper dans ton shell (`op: "taper"`). Seuls ses boutons décident. */
export function typedCard(t: PanelTab, a: Accord): string {
  const sensitive = isSensitive(a);
  const busy = t.deciding.has(a.id);
  const off = busy ? " disabled" : "";
  const rule = (a.sensitive ?? []).join(", ");
  const meta = sensitive
    ? `<span class="tag danger">${h(rule || tr("sensible"))}</span> ${tr`toujours sur ta carte, même en « Tout accepter »`} · <span class="ap-exp">${tr`la boucle attend`}</span>`
    : `${tr`${h(t.key)} · ${h(t.user)} · à ton invite`} · <span class="ap-exp">${tr`la boucle attend`}</span>`;
  const blocked = a.blocked ? `<span class="ap-meta ap-ko">${h(a.blocked)}</span>` : "";
  const buttons = a.mine
    ? `<div class="svc-ap-btns"><button class="btn sm" type="button" data-sv-accord="refuse" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${off}>${tr`Refuser`}</button>${a.blocked ? ""
      : `<button class="btn sm primary" type="button" data-sv-accord="accept" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${off}>${ico("terminal", "sm")}${tr`Taper la commande`}</button>`}</div>`
    : `<p class="small muted svc-ap-who">${tr`C'est la personne dont c'est le shell qui décide.`}</p>`;
  const help = tr`Elle la tape à ton invite, comme si c'était toi, puis lit la sortie sur ton écran. Tu la vois s'écrire dans ton terminal ; l'enregistrement marque ses frappes « Mika ». ${sensitive
    ? tr("C'est une commande sensible (la liste de la console) : « Tout accepter » ne la laisse jamais passer seule.")
    : tr("« Tout accepter », en bas, laisse partir les suivantes sans carte, sauf les commandes sensibles.")} Seuls ces boutons décident : un « oui » tapé dans le fil ne vaut pas accord.`;
  return `<div class="approval svc-ap${sensitive ? " sensible" : ""}"><div class="ap-line">${ico("shield")}<div class="ap-main"><b>${sensitive ? tr("Mika voudrait taper une commande sensible") : tr("Mika voudrait taper dans ton shell")}</b>
        <code class="svc-ap-cmd">${h(a.command || accordCommand(a.text))}</code>
        <span class="ap-meta">${meta}</span>${blocked}</div></div>
      ${buttons}
      <details class="ap-more"><summary>${ico("chev-right", "xs")}${tr`Ce qui se passera`}</summary><p class="ap-help">${h(help)}</p></details></div>`;
}

/** Elle attend ton invite pour taper sa commande (une commande tourne, tu tapes, un programme plein écran). */
export function waitingCard(t: PanelTab, typing: Typing): string {
  const words = waitingWhy(typing.why);
  return `<div class="approval svc-wait"><div class="ap-line">${ico("clock")}<div class="ap-main"><b>${tr`Elle attend ton invite`}</b>
        <span class="ap-meta">${h(words.before)} <code>${h(commandStart(typing.command))}</code> ${h(words.after)}</span></div>
        <button class="btn sm" type="button" data-svc-annuler="${t.id}" data-svc-proposal="${typing.proposal}">${tr`Annuler sa commande`}</button></div></div>`;
}

/**
 * Ton shell demande un mot de passe pendant sa commande : c'est toi qui l'injectes. Le `sudo` de **sa** commande, pour
 * le compte de la session : Injecter d'un geste (l'entrée de ce compte s'il n'y en a qu'une). Toute autre invite (un
 * `ssh` vers ailleurs, un `read -p`) : la ligne telle quelle et sa commande, avec le menu Injecter, sans bouton
 * primaire. Une fois injecté (sans Entrée) : appuie sur Entrée — un bouton l'envoie quand l'écran est masqué.
 */
export function passwordCard(t: PanelTab, prompt: PasswordPrompt, command: string): string {
  const cancel = `<button class="btn sm" type="button" data-svc-ctrlc="${t.id}">${tr`Annuler (Ctrl C)`}</button>`;
  if (t.injecting === "done") {
    return `<div class="approval svc-wait svc-injecte"><div class="ap-line">${ico("key")}<div class="ap-main"><b>${tr`Injecté · appuie sur Entrée`}</b>
        <span class="ap-meta">${tr`La valeur est tapée à l'invite, sans Entrée : appuie sur Entrée dans ton terminal pour que sa commande continue.`}</span></div>
        ${cancel}<button class="btn sm primary svc-enter" type="button" data-svc-entree="${t.id}">${ico("arrow-right", "sm")}${tr`Entrée`}</button></div></div>`;
  }
  const busy = t.injecting === "sent" ? " disabled" : "";
  if (sudoOfHers(command, prompt, t.user)) {
    const one = injectChoice(t.entries, t.user);
    const label = busy ? tr("Injection…") : one ? tr`Injecter « ${h(one.name)} »` : tr("Injecter");
    return `<div class="approval svc-wait"><div class="ap-line">${ico("key")}<div class="ap-main"><b>${tr`sudo demande le mot de passe de ${h(t.user)}`}</b>
        <span class="ap-meta">${tr`Elle ne tape jamais un secret dans ton shell : l'injecter est ton geste.`}</span></div>
        ${cancel}<button class="btn sm primary" type="button" data-svc-injecter="${t.id}"${one ? ` data-svc-entry="${one.id}"` : ""}${busy}>${ico("key", "sm")}${label}</button></div></div>`;
  }
  return `<div class="approval svc-wait svc-pwd"><div class="ap-line">${ico("key")}<div class="ap-main"><b>${tr`Une invite demande un mot de passe`}</b>
        <code class="svc-ap-cmd">${h(prompt.line)}</code>
        <span class="ap-meta">${tr`Pendant sa commande <code>${h(command)}</code>. Ce n'est pas le <code>sudo</code> de sa commande : regarde qui le demande avant d'injecter quoi que ce soit.`}</span></div>
        ${cancel}<button class="btn sm" type="button" data-svc-injecter="${t.id}"${busy}>${ico("key", "sm")}${tr`Injecter…`}</button></div></div>`;
}

/** Le bas du fil : son attente ou un mot de passe, ses cartes, puis les autres demandes (`others`, déjà dessinées). */
export function dockCardsMarkup(t: PanelTab, others: string): string {
  if (t.mika?.cut) return others;
  const out: string[] = [];
  if (t.typing?.state === "waiting") out.push(waitingCard(t, t.typing));
  else if (t.typing?.state === "typing" && t.password) out.push(passwordCard(t, t.password, t.typing.command));
  for (const a of t.accords) if (isTyped(a)) out.push(typedCard(t, a));
  return out.join("") + others;
}

// ── Le champ ──────────────────────────────────────────────────────────

/** La citation posée dans le champ, qu'on peut retirer. */
export function quoteChip(quote: Quote | null): string {
  if (!quote) return "";
  return `<div class="svc-cit-chip">${ico("terminal", "xs")}<span title="${h(quote.text)}"><b>${tr`Ton écran · ${quote.lines} ligne${many(quote.lines) ? "s" : ""}`}</b>${quote.label ? ` <span class="muted">${h(quote.label)}</span>` : ""}</span><button class="btn icon ghost xs" type="button" data-svc-sans-cit title="${tr`Retirer`}">${ico("x", "xs")}</button></div>`;
}

/** La pastille « Un par un » / « Tout accepter » de cette session. */
export function trustPill(t: PanelTab): string {
  const on = trustOn(t);
  const off = t.phase !== "ouverte" || !t.mika || t.mika.cut || t.peopleOnly;
  const title = t.peopleOnly
    ? tr("Ce compte est réservé aux personnes : elle n'y tape rien")
    : on ? tr("Ses commandes partent dans ton shell sans carte, sauf les commandes sensibles (pour cette session)")
      : tr("Chaque commande qu'elle voudrait taper attend ta carte");
  return `<button class="pill-toggle${on ? " bolt" : ""}" type="button" data-svc-mode="${t.id}" aria-pressed="${on}" title="${h(title)}"${off ? " disabled" : ""}>${ico(on ? "bolt" : "shield", "sm")}<span>${on ? tr("Tout accepter") : tr("Un par un")}</span></button>`;
}

/** L'invite du champ. */
export function placeholderOf(t: PanelTab, known: boolean): string {
  if (!known) return t.phase === "cle" ? tr("La session attend ta confirmation…") : tr("Le fil s'ouvre avec la session…");
  return t.phase === "cle" ? tr("La session attend ta confirmation…") : tr`Demande à Mika, sur ${t.key}…`;
}

function composerMarkup(t: PanelTab, thread: PanelThread, maxLength: number): string {
  const known = !!thread.strand;
  return `<div class="composer pro svc-composer"><div class="svc-cit-slot" data-svc-cit>${quoteChip(t.quote)}</div>
      <textarea data-svc-input rows="1" maxlength="${maxLength}" aria-label="${tr`Ton message à Mika`}" placeholder="${h(placeholderOf(t, known))}"${known ? "" : " disabled"}></textarea>
      <div class="cmp-bar"><span class="svc-pill-slot" data-svc-pill>${trustPill(t)}</span><span class="grow"></span><button class="btn primary sm" type="button" data-svc-envoyer${known ? "" : " disabled"}>${ico("send", "sm")}<span class="lbl">${tr`Envoyer`}</span></button></div></div>`;
}

// ── Le panneau ────────────────────────────────────────────────────────

/** Le panneau entier : replié, son rail ; sinon l'en-tête, l'état, le fil, le bas et le champ. */
export function panelMarkup(t: PanelTab, thread: PanelThread, opts: { open: boolean; others: string; now: number; maxLength: number }): string {
  if (!opts.open) {
    const n = pendingCount(t);
    return `<aside class="sv-mpanel replie"><button class="sv-mp-rail" type="button" data-sv-panel title="${tr`Ouvrir le fil de Mika`}">${mikaAvatar("sm", t.mika?.cut ? undefined : "on")}${n ? `<b class="badge mika">${n}</b>` : ""}<span>${tr`Mika · fil de ${h(t.key)}`}</span>${ico("chev-left", "xs")}</button></aside>`;
  }
  return `<aside class="sv-mpanel svc">${headMarkup(t, !!thread.strand)}
      ${etatMarkup(t)}
      <div class="sv-mp-scroll svc-scroll" data-sv-mp-scroll data-svc-scroll><div class="chat-thread svc-thread" data-svc-thread>${threadMarkup(thread, t, opts.now)}</div></div>
      <div class="svc-dock"><div class="svc-cards" data-svc-cards>${dockCardsMarkup(t, opts.others)}</div>${composerMarkup(t, thread, opts.maxLength)}</div></aside>`;
}

/** La pastille « Mika » de l'en-tête du terminal, quand le fil est là. */
export function presenceMarkup(t: PanelTab, panelOpen: boolean): string {
  if (t.mika?.cut) return `<button class="sv-th-mika off" type="button" data-sv-panel data-sv-presence title="${tr`Elle ne lit plus ton écran et ne tape plus rien`}">${mikaAvatar("xs")}<span>${tr`Mika coupée`}</span></button>`;
  const n = pendingCount(t);
  return `<button class="sv-th-mika" type="button" data-sv-panel data-sv-presence aria-pressed="${panelOpen}" title="${tr`Le fil de Mika sur cette machine`}">${mikaAvatar("xs", "on")}<span>${tr`Mika · ${h(presenceWords(t.key, t.typing, t.password))}`}</span>${n ? `<b class="badge mika">${n}</b>` : ""}</button>`;
}

/** « Mika a lu ton écran à 14:09 », dans la barre d'état. */
export function readMarkup(at: number): string {
  return `<span class="svc-lu">${ico("eye", "xs")}${tr`Mika a lu ton écran à ${h(hhmm(at))}`}</span>`;
}
