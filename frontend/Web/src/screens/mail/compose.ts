/**
 * Écrire un mail : ses pièces jointes, et la fenêtre d'un mail (nouveau, transfert, retouche d'un de ses brouillons).
 * Les destinataires en puces viennent de `shared/recipients.ts` (l'Agenda s'en sert aussi), le compte d'un texte borné
 * et « Corriger » (ADR 0307) de `shared/compose.ts` (Teams aussi).
 *
 * Ce qu'on y écrit ne se perd pas sans qu'on l'ait voulu : la fermer d'un geste (Échap, le fond, « Annuler », ×)
 * demande d'abord ; fermée pendant l'envoi, elle revient si l'envoi est refusé ; la page qu'on quitte prévient
 * (`unsentWriting`). Une fenêtre a sa clé d'envoi, gardée tant qu'on ne sait pas si le mail est parti.
 */
import { tr } from "../../lang/tr";
import type { Person } from "../../api/mail";
import { bindCounts, canCorrect, correctButton, correctField } from "../../shared/compose";
import { confirmModal } from "../../shared/kit";
import { bindRecipients, notAnAddress, recipientsOf, typedOf } from "../../shared/recipients";
import { $, h } from "../../shell/dom";
import { closeModal, dismissModal, openModal, restoreModal, toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { addPieces, filesSaid, outgoingText, sendErrorText, SendKey, type OutgoingText, type Piece } from "./format";
import { composeForm, pieceChips, type ComposeForm } from "./markup";

// ── Les pièces ───────────────────────────────────────────────────────

/** Qui garde les pièces d'un mail qu'on écrit (la fenêtre, la réponse en place). */
export interface PiecesHost {
  pieces(): File[];
  /** Les pièces, changées : qui les garde repeint sa liste (`[data-jointes]`). */
  replace(next: File[]): void;
  /** Ce qui n'a pas pu être joint ; vide : plus rien à dire. */
  say(problem: string): void;
  /** Un transfert : les pièces d'origine qui repartent avec lui, comptées dans les bornes. */
  carried?(): readonly Piece[];
}

/** Repeint la liste des pièces sous `root`. */
export function paintPieces(root: ParentNode, files: readonly File[]): void {
  const list = $<HTMLElement>("[data-jointes]", root);
  if (list) list.innerHTML = pieceChips(files);
}

/** Joindre sous `root` (délégué : survit aux rendus) : le bouton et son choix de fichiers, le dépôt (`[data-depot]`), retirer une pièce. */
export function bindPieces(root: HTMLElement, host: PiecesHost): void {
  const add = (picked: readonly File[]) => {
    const got = addPieces(host.pieces(), picked, host.carried?.());
    host.replace(got.pieces);
    host.say(got.problem);
  };
  const zoneOf = (e: Event) => (e.target as Element).closest?.<HTMLElement>("[data-depot]") ?? null;
  root.addEventListener("click", (e) => {
    const t = e.target as Element;
    const button = t.closest?.<HTMLElement>("[data-joindre]");
    if (button) {
      $<HTMLInputElement>("[data-fichiers]", button.closest("[data-reply], [data-compose]") ?? root)?.click();
      return;
    }
    const gone = t.closest?.<HTMLElement>("[data-retirer-piece]");
    if (gone) {
      const at = Number(gone.dataset.retirerPiece);
      host.replace(host.pieces().filter((_, k) => k !== at));
      host.say("");
    }
  });
  root.addEventListener("change", (e) => {
    const input = e.target as HTMLInputElement;
    if (!input.matches?.("[data-fichiers]")) return;
    add([...(input.files ?? [])]);
    input.value = ""; // le même fichier, retiré, se choisit à nouveau
  });
  root.addEventListener("dragover", (e) => {
    const zone = zoneOf(e);
    if (!zone || !e.dataTransfer?.types.includes("Files")) return;
    e.preventDefault();
    zone.classList.add("over");
  });
  root.addEventListener("dragleave", (e) => zoneOf(e)?.classList.remove("over"));
  root.addEventListener("drop", (e) => {
    const zone = zoneOf(e);
    if (!zone) return;
    zone.classList.remove("over");
    if (!e.dataTransfer?.files.length) return;
    e.preventDefault();
    add([...e.dataTransfer.files]);
  });
}

// ── La fenêtre d'un mail ─────────────────────────────────────────────

export interface ComposeValues {
  box: string;
  to: Person[];
  cc: Person[];
  /** Les fichiers joints (jamais pour la retouche d'un brouillon). */
  files: File[];
  subject: string;
  body: string;
  /** Un transfert : joindre ses pièces. */
  pieces: boolean;
  /** Un brouillon qui répond : citer le mail. */
  quote: boolean;
  /** Ce qui part au serveur, dans ses bornes (`outgoingText`) : les destinataires en en-têtes, l'objet, le corps. */
  mail: OutgoingText;
  /** La clé d'envoi de ce qui part (`SendKey`) : la même à chaque essai du même mail tant qu'on ne sait pas s'il est
   *  parti (un 504, une coupure) — le serveur ne le refait pas ; neuve s'il a été retouché, ou après un refus. */
  nonce: string;
}

export interface ComposeOptions extends ComposeForm {
  title: string;
  submitLabel: string;
  /** Le corps peut-il être vide (un transfert) ? */
  emptyBody?: boolean;
  /** Un transfert : ses pièces d'origine. */
  carried?: readonly Piece[];
  submit: (v: ComposeValues) => Promise<string>;
}

/** Les fenêtres d'un mail ouvertes ou en route : chacune dit si quitter la page perdrait quelque chose. */
const writing = new Set<() => boolean>();

/** Quitter la page perdrait-il un mail commencé dans une fenêtre, ou un envoi en route ? (`beforeunload`.) */
export function unsentWriting(): boolean {
  return [...writing].some((lost) => lost());
}

/** Ce que la fenêtre tient, pour savoir si on y a écrit quelque chose. */
function signature(form: HTMLElement, files: readonly File[]): string {
  const field = (f: "to" | "cc" | "bcc") => [recipientsOf(form, f).people.map((p) => p.address), typedOf(form, f).trim()];
  return JSON.stringify([
    field("to"), field("cc"), field("bcc"),
    $<HTMLInputElement>("[data-objet]", form)?.value ?? "",
    $<HTMLTextAreaElement>("[data-corps]", form)?.value ?? "",
    files.map((f) => [f.name, f.size]),
    $<HTMLInputElement>("[data-pieces]", form)?.checked ?? null,
    $<HTMLInputElement>("[data-citer]", form)?.checked ?? null,
  ]);
}

/** Ouvre la fenêtre ; `submit` rend le message à dire (un toast), ou lève le refus du serveur. */
export function openCompose(opts: ComposeOptions): HTMLElement {
  let files: File[] = [];
  let sending = false;
  const key = new SendKey();
  // le formulaire et ce qu'il tenait à l'ouverture : on n'y a rien écrit, la fermer ne demande rien
  let form: HTMLElement | null = null;
  let initial = "";
  const dirty = () => !!form && signature(form, files) !== initial;
  const el = openModal({
    title: opts.title,
    size: "wide",
    body: composeForm(opts),
    foot: `${correctButton("data-corriger", canCorrect())}<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button>
      <button class="btn primary" type="button" data-envoyer-mail>${ico(opts.kind === "edit" ? "check" : "send", "sm")}${h(opts.submitLabel)}</button>`,
    // pendant l'envoi, elle se ferme : l'envoi va au bout, et revient s'il est refusé
    closing: () => {
      if (sending || !dirty()) return true;
      void askLeave();
      return false;
    },
  });
  const scrim = el.parentElement as HTMLElement;
  form = $<HTMLElement>("[data-compose]", el)!;
  bindRecipients(el);
  bindCounts(el);
  const error = $<HTMLElement>("[data-erreur]", el)!;
  const say = (text: string) => {
    error.innerHTML = text ? `${ico("alert", "xs")}${h(text)}` : "";
    error.hidden = !text;
  };
  const lost = () => (el.isConnected ? dirty() : sending);
  writing.add(lost);
  const forget = () => writing.delete(lost);
  /** Fermer ce qui est écrit : mise de côté le temps de la question, la fenêtre revient telle quelle si l'on continue. */
  const askLeave = async () => {
    scrim.remove();
    const leave = await confirmModal({ title: tr("Abandonner ce message ?"), text: tr("Ce que tu as écrit ici sera perdu."), ok: tr("Abandonner"), danger: true });
    if (leave) forget();
    else if (restoreModal(scrim)) $<HTMLTextAreaElement>("[data-corps]", form!)?.focus();
    else forget();
  };
  el.addEventListener("click", (e) => {
    const t = e.target as Element;
    const fix = t.closest<HTMLButtonElement>("[data-corriger]");
    if (fix) void correctField(() => (el.isConnected ? $<HTMLTextAreaElement>("[data-corps]", form!) : null), fix);
    if (t.closest("[data-cc]")) {
      $<HTMLElement>("[data-ccrow]", el)!.hidden = false;
      t.closest("[data-cc]")!.remove();
      $<HTMLInputElement>('[data-rcpt="cc"] [data-ac]', el)?.focus();
    }
    if (t.closest("[data-bcc]")) {
      $<HTMLElement>("[data-bccrow]", el)!.hidden = false;
      t.closest("[data-bcc]")!.remove();
      $<HTMLInputElement>('[data-rcpt="bcc"] [data-ac]', el)?.focus();
    }
  });
  bindPieces(el, {
    pieces: () => files,
    replace: (next) => {
      files = next;
      paintPieces(el, files);
    },
    say,
    carried: () => ($<HTMLInputElement>("[data-pieces]", form!)?.checked ? opts.carried ?? [] : []),
  });
  initial = signature(form, files);
  const button = $<HTMLButtonElement>("[data-envoyer-mail]", el)!;
  button.addEventListener("click", async () => {
    if (sending) return;
    const f = form!;
    const to = recipientsOf(f, "to");
    const cc = recipientsOf(f, "cc");
    const bcc = recipientsOf(f, "bcc");
    // une entrée qui n'est pas une adresse se dit : écartée en silence, le mail partirait sans elle
    const bad = [...to.bad, ...cc.bad, ...bcc.bad];
    if (bad.length) return say(tr`${notAnAddress(bad)} Corrige-la ou retire-la.`);
    const subject = $<HTMLInputElement>("[data-objet]", f)!.value.trim();
    const body = $<HTMLTextAreaElement>("[data-corps]", f)!.value;
    if (!to.people.length) return say(tr("À qui ? Ajoute au moins un destinataire."));
    if (!subject) return say(tr("Il lui faut un objet."));
    if (!body.trim() && !opts.emptyBody) return say(tr("Le message est vide."));
    // dans les bornes de l'API, sinon rien ne part (le serveur refuserait : rien ne part coupé)
    const fits = outgoingText({ to: to.people, cc: cc.people, bcc: bcc.people, subject, body });
    if (!fits.mail) return say(fits.problem);
    const box = $<HTMLSelectElement>("[data-de]", f)?.value ?? opts.box;
    const pieces = !!$<HTMLInputElement>("[data-pieces]", f)?.checked;
    const quote = !!$<HTMLInputElement>("[data-citer]", f)?.checked;
    const values: ComposeValues = {
      box,
      to: to.people,
      cc: cc.people,
      files,
      subject,
      body,
      pieces,
      quote,
      mail: fits.mail,
      nonce: key.of([box, fits.mail, filesSaid(files), pieces, quote]),
    };
    say("");
    sending = true;
    button.disabled = true;
    try {
      const message = await opts.submit(values);
      sending = false;
      forget();
      // la sienne seulement : une fenêtre ouverte depuis par-dessus reste
      closeModal(scrim);
      if (message) toast(message, { ico: opts.kind === "edit" ? "check" : "send" });
    } catch (err) {
      sending = false;
      button.disabled = false;
      key.settled(err);
      const why = sendErrorText(err, files.length);
      say(why);
      // fermée pendant l'envoi : elle revient, avec ce qui l'a refusée ; une autre fenêtre ouverte depuis, un toast
      // la rouvre
      if (!el.isConnected && !restoreModal(scrim)) {
        toast(tr`Ton message n'est pas parti : ${why}`, {
          ico: "alert",
          duration: 8000,
          action: { label: tr("Le rouvrir"), run: () => {
            dismissModal();
            restoreModal(scrim);
          } },
        });
      }
    }
  });
  if (opts.to.length) window.setTimeout(() => $<HTMLTextAreaElement>(opts.subject ? "[data-corps]" : "[data-objet]", form!)?.focus(), 40);
  return el;
}
