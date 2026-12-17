/**
 * Mail (ADR 0187, 0188, 0191) : ses boîtes à gauche, la liste, la liseuse à côté ; ses brouillons à elle se relisent
 * là, à côté de leur mail ; « Préremplir avec Mika » lui demande une réponse, que la saisie reprend. Ce qu'un niveau
 * de partage ne permet pas n'est pas offert (le serveur refuserait de toute façon). Le contrat :
 * `backend/docs/protocole-moi.md` § 3 ; le rendu : `markup.ts`. Rien ne se relit à intervalles : le direct dit ce
 * qui a changé (ADR 0308, § 2 bis ; ce qu'il fait relire : `live.ts`), et l'écran au second plan se relit à son retour.
 */
import { many, tr } from "../../lang/tr";
import {
  editDraft,
  fetchBoxes,
  fetchDrafts,
  fetchMailWork,
  fetchMessage,
  fetchMessages,
  fetchSent,
  fileUrl,
  forwardMail,
  frameServed,
  frameUrl,
  pollBox,
  prefill,
  redoDraft,
  refuseDraft,
  replyMail,
  sendDraft,
  sendMail,
  showImages,
  tidy,
  MAIL_LIMITS,
  type Gesture,
  type MailBox,
  type MailDraft,
  type MailFull,
  type MailRow,
  type MailWork,
  type MailState,
  type MessagesQuery,
  type Outgoing,
  type Person,
  type ReadOnOpen,
  type SentMail,
} from "../../api/mail";
import { ApiError, type Done } from "../../api/moi";
import { refreshCounts } from "../../shell/counts";
import { $, $$, h, isMobile, norm, on } from "../../shell/dom";
import { modalOpen, openMenu, toast, type MenuItem } from "../../shell/float";
import { ico, type IconName } from "../../shell/icons";
import type { PaletteEntry } from "../../shell/palette";
import type { ScreenContext, ScreenDef, ScreenTab, Shell } from "../../shell/shell";
import { bindCounts, canCorrect, correctField, errorText, openAsk, toFill } from "../../shared/compose";
import { dayAndClock } from "../../shared/dates";
import { caps, type Caps } from "../../shared/levels";
import { parseAddresses, personName, splitAddresses } from "../../shared/people";
import { bindRecipients, chipsOf, notAnAddress, typedOf } from "../../shared/recipients";
import { tickWork } from "../../mika/work";
import { Freshness, live, names, OneAtATime, pageShown, type Changed } from "../../live/live";
import * as store from "../../shared/store";
import { bindPieces, openCompose, paintPieces, unsentWriting, type ComposeValues } from "./compose";
import { openGone, openShows, pageShows, readerChange, viewGone } from "./live";
import {
  answerable,
  clip,
  deleteTargets,
  draftNotWaiting,
  keptRows,
  draftReply,
  draftSender,
  filesSaid,
  forwardSubject,
  legacyContactsHash,
  newNonce,
  outgoingText,
  parseMailto,
  refusedForSure,
  replySubject,
  replyTargets,
  sendErrorText,
  SendKey,
  textHtml,
  uniquePeople,
  writeToRoute,
} from "./format";
import {
  boxesPane,
  boxViews,
  draftRow,
  emptyList,
  filtersApply,
  folderIcon,
  inboxOf,
  inTrashFolder,
  inlineReply,
  listFilters,
  listFoot,
  listHead,
  listHolds,
  listTools,
  mailRow,
  moveTargets,
  parseView,
  readerDraft,
  readerEmpty,
  readerMail,
  readerTidy,
  readerWork,
  sentRow,
  spansFolders,
  viewHolds,
  viewKey,
  viewTitle,
  type BoxView,
  type InlineReply,
  type RowView,
  type Shown,
  type View,
} from "./markup";

type Open = { kind: "mail"; ref: string } | { kind: "draft"; id: string } | null;

/** Quand un mail ouvert devient lu (ADR 0175) ; `null` : jamais. */
const READ_DELAY: Record<ReadOnOpen, number | null> = { jamais: null, aussitot: 0, "3s": 3000, "10s": 10_000 };
const PAGE_SIZE = 25;

const GESTURE_ICON: Record<Gesture, IconName> = { read: "check", unread: "mail", archive: "archive", flag: "star", unflag: "star", trash: "trash", move: "folder" };

export function mailHash(ref: string): string {
  return `#mail/messages/${encodeURIComponent(ref)}`;
}

export function draftHash(id: string): string {
  return `#mail/messages/brouillon/${encodeURIComponent(id)}`;
}

const MESSAGES_SKELETON = `<div class="split mail-split" data-mail-root="messages"><aside class="pane mb-pane" data-boxes></aside>
  <section class="pane ml-pane" data-list></section><section class="pane rd-pane"><div class="pane-scroll" data-rd></div></section></div>`;

export class MailScreen {
  private section: HTMLElement | null = null;
  private body: HTMLElement | null = null;
  private mounted: "messages" | null = null;
  private started = false;
  /** Ses boîtes, lues une première fois : le niveau d'une boîte décide de ce que la liseuse offre. */
  private boxesReady: Promise<void> = Promise.resolve();
  private draftsLoaded = false;

  /** Ses correspondants sont dans l'écran Contacts (ADR 0298) : `#mail/contacts` y mène (`legacyContactsHash`). */
  private readonly tabs: ScreenTab[] = [{ id: "messages", title: tr("Messages") }];

  // ses boîtes
  private boxes: MailBox[] = [];
  private plugged = true;
  private readOnOpen: ReadOnOpen = "aussitot";
  private boxesError = "";
  private readonly opened = new Set<string>();
  private openedOnce = false;

  // la liste
  private view: View = { kind: "inbox" };
  private filter: MailState = "";
  private q = "";
  private page = 1;
  private rows: MailRow[] = [];
  private sentRows: SentMail[] = [];
  private total = 0;
  private size = PAGE_SIZE;
  private listLoading = true;
  private listError = "";
  private listSeq = 0;
  private readonly checked = new Set<string>();
  /** Les mails rangés hors de la vue dont le serveur n'a pas encore dit le rangement à toutes les lectures (`keptRows`). */
  private readonly leaving = new Map<string, number>();

  // ses brouillons
  private drafts: MailDraft[] = [];

  // la liseuse
  private open: Open = null;
  private mail: MailFull | null = null;
  private mailError = "";
  private mailSeq = 0;
  private reading = false;
  private readonly imagesOnce = new Set<string>();
  private reply: InlineReply | null = null;
  /** La réponse que la liseuse montre en ce moment (son `[data-reply]`) : ce qu'on y tape revient à elle seule, même
   *  quand `reply` vient de changer (une réponse nouvelle, son brouillon repris, une autre rouverte). */
  private shownReply: InlineReply | null = null;
  /** Les réponses commencées, mail par mail : quitter un mail ne perd pas ce qu'on y écrivait, ni une réponse dont
   *  l'envoi a échoué une fois le mail quitté ; le rouvrir la rouvre. */
  private readonly parked = new Map<string, InlineReply>();
  /** Les mails pour lesquels on lui a demandé une réponse (et depuis quand). */
  private readonly asked = new Map<string, number>();
  private readTimer = 0;
  /** Le mail dont le « lu à l'ouverture » a passé son délai onglet caché ou écran au second plan : il ne se lit pas
   *  sans toi, son délai reprend à ton retour (`resumeRead`). */
  private readPending = "";
  private searchTimer = 0;
  /** Ses brouillons dont l'envoi est en route : « Envoyer » attend. */
  private readonly draftsSending = new Set<string>();
  /** La clé d'envoi d'un brouillon (son identifiant et l'empreinte de ce qui partira) : la même tant qu'on ne sait pas
   *  s'il est parti, neuve après un refus (`refusedForSure`). */
  private readonly draftNonces = new Map<string, string>();

  /** Le direct (ADR 0308) : montré, l'écran relit ce qu'un changement touche ; sinon il se relit à son retour. */
  private readonly fresh = new Freshness(() => this.started && this.visible(), () => void this.refresh());
  /** La liste n'a pas été relue parce que des mails y étaient cochés : elle le sera quand plus rien ne l'est. */
  private listStale = false;
  // une lecture à la fois par route : une rafale de trames n'en lance pas dix
  private readonly boxesRead = new OneAtATime(() => this.loadBoxes());
  private readonly draftsRead = new OneAtATime(() => this.reloadDrafts());
  private readonly listRead = new OneAtATime(() => this.rereadList());
  private readonly mailRead = new OneAtATime(() => this.rereadOpen());
  private readonly workRead = new OneAtATime(() => this.rereadWork());

  constructor(private readonly shell: Shell) {
    live.onChange("mail", (boxes) => this.fresh.touch(() => this.mailChanged(boxes)));
    live.onChange("mail.drafts", () => this.fresh.touch(() => void this.draftsRead.run()));
    live.onChange("mail.work", (refs) => this.fresh.touch(() => this.workChanged(refs)));
    live.onVisible(() => this.resumeRead());
  }

  screen(): ScreenDef {
    return {
      id: "mail",
      title: tr("Mail"),
      icon: "mail",
      tabs: this.tabs,
      actions: () => this.actions(),
      mount: (section) => this.mount(section),
      render: (body, ctx) => this.render(body, ctx),
      search: () => this.searchEntries(),
    };
  }

  // ── Ce qu'on sait ──────────────────────────────────────────────────

  private boxViewList(): BoxView[] {
    if (!this.openedOnce && this.boxes.length) {
      // au premier affichage, la première de ses boîtes est dépliée, comme dans la maquette
      this.openedOnce = true;
      const first = this.boxes.find((b) => b.level === "proprietaire") ?? this.boxes[0];
      if (first) this.opened.add(first.key);
    }
    return boxViews(this.boxes, this.opened);
  }

  private boxMap(): Map<string, BoxView> {
    return new Map(this.boxViewList().map((b) => [b.box.key, b]));
  }

  private boxOf(key: string): MailBox | undefined {
    return this.boxes.find((b) => b.key === key);
  }

  private capsOf(key: string): Caps {
    return caps(this.boxOf(key)?.level ?? "lire");
  }

  /** Les boîtes d'où elle peut écrire elle-même. */
  private writable(): MailBox[] {
    return this.boxes.filter((b) => caps(b.level).write && b.can_send);
  }

  private draftFor(ref: string): MailDraft | null {
    return this.drafts.find((d) => d.in_reply_to === ref && d.state === "attend") ?? null;
  }

  private visible(): boolean {
    return !!this.section && !this.section.hidden && pageShown();
  }

  private onMessages(): boolean {
    return this.mounted === "messages" && !!this.body;
  }

  // ── Le cadre ───────────────────────────────────────────────────────

  private actions(): string {
    if (!this.writable().length) return "";
    return `<button class="btn primary" type="button" data-nouveau>${ico("plus", "sm")}<span class="lbl">${tr`Nouveau message`}</span></button>`;
  }

  private render(body: HTMLElement, ctx: ScreenContext): void {
    const moved = legacyContactsHash(location.hash);
    if (moved) {
      // l'ancien onglet Contacts : ses correspondants sont dans l'écran Contacts
      location.replace(moved);
      return;
    }
    this.body = body;
    if (this.mounted !== "messages" || !$("[data-mail-root]", body)) {
      body.innerHTML = MESSAGES_SKELETON;
      this.mounted = "messages";
      this.paintMessages();
    }
    if (!this.started) {
      this.started = true;
      // ses boîtes (leur niveau) et qui elle est (une de ses propriétaires ?) décident de ce que la liseuse offre
      this.boxesReady = Promise.all([this.loadBoxes(), store.me.load()]).then(() => undefined);
      this.fresh.fresh();
      void this.start();
    } else this.fresh.back();
    this.route(ctx.item);
    this.resumeRead();
  }

  private async start(): Promise<void> {
    await Promise.all([this.boxesReady, this.loadDrafts()]);
    await this.loadList();
  }

  /** Tout ce qu'il montre, relu : revenu sur l'écran (ou l'onglet) après un changement manqué, ou à une ouverture de
   *  la connexion (ADR 0308 : rien n'est rattrapé) — ses boîtes, ses brouillons, la liste (sauf sous une sélection), le
   *  mail ouvert. */
  private async refresh(): Promise<void> {
    await Promise.all([this.boxesRead.run(), this.draftsRead.run()]);
    await Promise.all([this.listRead.run(), this.mailRead.run()]);
  }

  // ── Le direct (ADR 0308) ───────────────────────────────────────────

  /** `mail` : ses boîtes ; la page affichée si elle montre une de ces boîtes ; le mail ouvert s'il est dans l'une
   *  d'elles. */
  private mailChanged(boxes: Changed): void {
    void this.boxesRead.run();
    if (this.onMessages() && pageShows(this.view, boxes)) void this.listRead.run();
    if (this.open?.kind === "mail" && openShows(this.mail, boxes)) void this.mailRead.run();
  }

  /** `mail.work` : où elle en est d'une réponse au mail ouvert, s'il est nommé. */
  private workChanged(refs: Changed): void {
    if (this.open?.kind === "mail" && this.mail?.ref === this.open.ref && names(refs, this.open.ref)) void this.workRead.run();
  }

  /** La liste, relue sans bruit — sauf sous une sélection (ce qu'on a coché ne bouge pas sous les doigts) : elle le
   *  sera quand plus rien n'est coché. */
  private async rereadList(): Promise<void> {
    if (!this.onMessages()) return;
    if (this.checked.size) {
      this.listStale = true;
      return;
    }
    await this.loadList({ quiet: true });
  }

  /** Plus rien n'est coché : une relecture de la liste qui attendait se fait. */
  private afterChecked(): void {
    if (!this.checked.size && this.listStale) void this.listRead.run();
  }

  /** Ses brouillons relus ; le mail ouvert suit si son brouillon a changé (arrivé, décidé), sans perdre ta réponse. */
  private async reloadDrafts(): Promise<void> {
    const ref = this.open?.kind === "mail" ? this.open.ref : "";
    const before = ref ? JSON.stringify(this.draftFor(ref)) : "";
    await this.loadDrafts();
    if (ref && this.open?.kind === "mail" && this.open.ref === ref && this.mail?.ref === ref && JSON.stringify(this.draftFor(ref)) !== before) {
      this.paintReader(true);
    }
  }

  /** Le mail ouvert, relu sans bruit : ses marques et où elle en est se repeignent en place ; ce qui change d'autre
   *  redessine la liseuse, ta réponse commencée et le défilement gardés (`readerChange`). */
  private async rereadOpen(): Promise<void> {
    const open = this.open;
    if (open?.kind !== "mail" || this.mail?.ref !== open.ref) return;
    const ref = open.ref;
    const seq = this.mailSeq;
    let fresh: MailFull;
    try {
      fresh = await fetchMessage(ref);
    } catch (err) {
      // plus là (rangé ou supprimé ailleurs, plus partagé) : on le dit ; une autre panne le laisse tel qu'on l'a lu
      if (err instanceof ApiError && err.status === 404 && seq === this.mailSeq && this.open?.kind === "mail" && this.open.ref === ref) this.mailVanished();
      return;
    }
    const before = this.mail;
    if (seq !== this.mailSeq || this.open?.kind !== "mail" || this.open.ref !== ref || !before || before.ref !== ref) return;
    const how = readerChange(before, fresh);
    if (how === "same") return;
    this.mail = fresh;
    this.syncRow(fresh);
    if (how === "parts") {
      this.paintReaderTidy();
      this.paintWork();
    } else this.paintReader(true);
  }

  /** Le mail ouvert n'est plus sur le serveur : la liseuse se ferme et le dit — sauf une réponse commencée, qu'on
   *  garde sous les yeux (elle ne partira pas, mais on peut encore la copier). */
  private mailVanished(): void {
    this.captureReply();
    const r = this.reply;
    if (r && (r.sending || r.body.trim() || r.files.length)) {
      toast(tr("Ce mail n'est plus là : il a été rangé ou supprimé ailleurs. Ta réponse ne pourra pas partir ; copie-la si tu veux la garder."), { ico: "alert", duration: 8000 });
      return;
    }
    this.closeReader();
    toast(tr("Ce mail n'est plus là : il a été rangé ou supprimé ailleurs."), { ico: "alert" });
  }

  // ── Charger ────────────────────────────────────────────────────────

  private async loadBoxes(): Promise<void> {
    let read = false;
    try {
      const got = await fetchBoxes();
      this.boxes = got.boxes;
      this.plugged = got.plugged;
      this.readOnOpen = got.read_on_open;
      this.boxesError = "";
      read = true;
    } catch (err) {
      this.boxesError = errorText(err);
      if (err instanceof ApiError && err.status === 503) this.plugged = false;
    }
    this.paintBoxes();
    this.shell.refreshHead();
    if (read) this.dropGone();
  }

  /** Ses boîtes relues : la boîte (ou le dossier) que la vue montre n'est plus à toi — retirée, plus partagée —, la vue
   *  revient à « Toutes les réceptions » ; le mail ouvert d'une boîte partie se ferme. Sans un mot de « Introuvable ». */
  private dropGone(): void {
    if (this.open?.kind === "mail" && this.mail?.ref === this.open.ref && openGone(this.mail, this.boxes)) this.closeReader();
    if (viewGone(this.view, this.boxes)) this.setView({ kind: "inbox" });
  }

  private async loadDrafts(): Promise<void> {
    try {
      this.drafts = await fetchDrafts();
      this.draftsLoaded = true;
    } catch {
      // la liste garde ce qu'elle avait ; une vue « Ses brouillons » le dira
      return;
    }
    this.paintBoxes();
    if (this.view.kind === "drafts" && this.onMessages()) {
      this.total = this.visibleDrafts().length;
      this.paintRows();
    }
    if (this.open?.kind === "draft") this.paintReader();
  }

  private queryOf(v: View): MessagesQuery {
    const base = { q: this.q.trim(), page: this.page, size: PAGE_SIZE };
    switch (v.kind) {
      case "flagged":
        return { ...base, state: "flagged" };
      case "needs_reply":
        return { ...base, state: "needs_reply" };
      case "folder":
        return { ...base, box: v.box, folder: v.folder, state: this.filter };
      default:
        return { ...base, folder: "INBOX", state: this.filter };
    }
  }

  /** Rend `true` quand la liste demandée est là : ni dépassée par une autre demande, ni en erreur. */
  private async loadList(opts: { quiet?: boolean } = {}): Promise<boolean> {
    const seq = ++this.listSeq;
    this.listStale = false; // celle-ci dira la liste telle qu'elle est
    const v = this.view;
    if (!opts.quiet) {
      this.listLoading = true;
      this.listError = "";
      this.paintRows();
    }
    try {
      if (v.kind === "drafts") {
        await this.loadDrafts();
        if (seq !== this.listSeq) return false;
        this.total = this.visibleDrafts().length;
      } else if (v.kind === "sent") {
        const items = await fetchSent(v.box);
        if (seq !== this.listSeq) return false;
        this.sentRows = items;
        this.total = this.visibleSent().length;
      } else {
        const got = await fetchMessages(this.queryOf(v));
        if (seq !== this.listSeq) return false;
        // un mail qu'on vient de ranger ne revient pas d'une lecture qui ne le sait pas encore
        const items = keptRows(got.items, this.leaving, seq);
        const total = Math.max(items.length, got.total - (got.items.length - items.length));
        const same = opts.quiet && JSON.stringify(items) === JSON.stringify(this.rows) && total === this.total;
        this.rows = items;
        this.total = total;
        this.page = got.page;
        this.size = got.size;
        if (same && !this.listLoading) return true;
      }
      this.listLoading = false;
      this.listError = "";
    } catch (err) {
      if (seq !== this.listSeq) return false;
      if (opts.quiet && err instanceof ApiError && err.status === 404 && "box" in v && v.box) {
        // la boîte de la vue n'est peut-être plus à toi : ses boîtes relues le diront (et la vue y reviendra)
        await this.boxesRead.run();
        if (seq !== this.listSeq) return false;
      }
      this.listLoading = false;
      this.listError = errorText(err);
    }
    this.paintRows();
    return !this.listError;
  }

  /** Une autre vue, un autre filtre : la liste qui arrive fait foi pour la liseuse (`listHolds`). Ce qui met un mail
   *  dans une vue du serveur n'est pas tout entier dans ce que l'API dit de lui (« Réponse attendue ») : le mail
   *  ouvert reste s'il est à gauche, se ferme s'il n'est pas dans une liste entière. */
  private async loadListAndHold(): Promise<void> {
    const v = this.view;
    const filter = this.filter;
    const ref = this.open?.kind === "mail" ? this.open.ref : null;
    const loaded = await this.loadList();
    if (!loaded || !ref || v.kind === "drafts" || v.kind === "sent" || this.view !== v || this.filter !== filter) return;
    if (this.open?.kind !== "mail" || this.open.ref !== ref) return; // on a ouvert autre chose entre-temps
    if (listHolds(ref, this.rows, this.total) === false) this.closeReader();
  }


  // ── Les routes ─────────────────────────────────────────────────────

  private route(item: string | null): void {
    if (!item) {
      // l'adresse ne nomme rien : la liseuse non plus (un rechargement montrerait « Choisis un mail »)
      if (this.open) this.closeReader();
      else if (this.reading) {
        this.reading = false;
        this.paintSplit();
      }
      return;
    }
    const to = writeToRoute(item);
    if (to) {
      // Contacts › « Écrire » : un mail nouveau, le destinataire posé ; la route revient à la liste
      history.replaceState(null, "", "#mail/messages");
      void this.boxesReady.then(() => this.newMail([to]));
      return;
    }
    if (item.startsWith("brouillon/")) this.openDraft(item.slice("brouillon/".length));
    else this.openMail(item);
  }


  /** La liseuse quitte son mail : une réponse commencée (ou qui part encore) y reste, pour quand on le rouvre. */
  private leaveReader(): void {
    window.clearTimeout(this.readTimer);
    this.readPending = "";
    this.captureReply();
    const r = this.reply;
    if (r && this.open?.kind === "mail" && (r.sending || r.error || r.fromDraft || r.body.trim() || r.files.length)) this.parked.set(this.open.ref, r);
    this.reply = null;
  }

  private openMail(ref: string): void {
    this.reading = true;
    if (this.open?.kind === "mail" && this.open.ref === ref && (this.mail || !this.mailError)) {
      this.paintSplit();
      return;
    }
    this.leaveReader();
    this.open = { kind: "mail", ref };
    // sa réponse commencée, si on l'avait quitté en l'écrivant
    this.reply = this.parked.get(ref) ?? null;
    this.parked.delete(ref);
    this.mail = null;
    this.mailError = "";
    this.paintSelection();
    this.paintReader();
    this.paintSplit();
    const seq = ++this.mailSeq;
    Promise.all([fetchMessage(ref), this.boxesReady])
      .then(([m]) => {
        if (seq !== this.mailSeq) return;
        this.mail = m;
        this.syncRow(m);
        this.paintReader();
        this.scheduleRead(m);
      })
      .catch((err) => {
        if (seq !== this.mailSeq) return;
        this.mailError = errorText(err);
        this.paintReader();
      });
  }

  private openDraft(id: string): void {
    this.reading = true;
    this.leaveReader();
    this.open = { kind: "draft", id };
    this.mail = null;
    if (this.view.kind !== "drafts") {
      this.setView({ kind: "drafts", box: "" }, false);
    }
    this.paintSelection();
    this.paintReader();
    this.paintSplit();
  }

  private go(hash: string): void {
    this.shell.go(hash);
  }

  private closeReader(): void {
    this.leaveReader();
    this.open = null;
    this.mail = null;
    this.reading = false;
    if (/^#mail\/messages\/./.test(location.hash)) history.replaceState(null, "", "#mail/messages");
    this.paintSelection();
    this.paintReader();
    this.paintSplit();
  }

  // ── Les vues ───────────────────────────────────────────────────────

  private setView(v: View, load = true): void {
    this.view = v;
    this.page = 1;
    this.checked.clear();
    if ("box" in v && v.box) this.opened.add(v.box);
    this.keepReaderInList();
    if (!this.onMessages()) return;
    this.paintBoxes();
    this.paintListPane();
    if (load) void this.loadListAndHold();
    else if (v.kind === "drafts") {
      this.total = this.visibleDrafts().length;
      this.listLoading = false;
      this.paintRows();
    }
  }

  /** Ce que la liseuse montre, pour savoir si la liste le tient encore. */
  private shown(): Shown {
    const open = this.open;
    if (open?.kind === "draft") return { kind: "draft", box: this.drafts.find((d) => d.id === open.id)?.box ?? null };
    const m = open?.kind === "mail" && this.mail?.ref === open.ref ? this.mail : null;
    return { kind: "mail", mail: m, common: !!m && this.boxOf(m.box)?.level !== "lire" };
  }

  /** À droite, rien qui ne soit de la liste de gauche (la vue et son filtre) : sinon la liseuse se ferme, et l'adresse
   *  avec elle (on décidait d'un brouillon en croyant regarder ses envois). */
  private keepReaderInList(): void {
    if (this.open && !viewHolds(this.view, filtersApply(this.view) ? this.filter : "", this.shown())) this.closeReader();
  }

  private visibleDrafts(): MailDraft[] {
    const v = this.view;
    const q = norm(this.q.trim());
    const list = this.drafts.filter((d) => (v.kind === "drafts" && v.box ? d.box === v.box : true));
    const found = q ? list.filter((d) => norm(`${d.subject} ${d.to} ${d.cc} ${d.body}`).includes(q)) : list;
    return [...found.filter((d) => d.state === "attend"), ...found.filter((d) => d.state !== "attend")];
  }

  private visibleSent(): SentMail[] {
    const q = norm(this.q.trim());
    return q ? this.sentRows.filter((s) => norm(`${s.subject} ${s.snippet} ${s.to.map((p) => `${p.name} ${p.address}`).join(" ")}`).includes(q)) : this.sentRows;
  }

  /** Plusieurs boîtes dans la vue : chaque ligne dit la sienne. */
  private many(): boolean {
    const v = this.view;
    return this.boxes.length > 1 && !(v.kind === "folder" || (("box" in v) && !!v.box));
  }

  // ── Peindre ────────────────────────────────────────────────────────

  private paintMessages(): void {
    this.paintBoxes();
    this.paintListPane();
    this.paintReader();
    this.paintSplit();
  }

  private paintSplit(): void {
    if (!this.onMessages()) return;
    $(".mail-split", this.body!)?.classList.toggle("lire", this.reading);
  }

  private paintBoxes(): void {
    if (!this.onMessages()) return;
    const host = $("[data-boxes]", this.body!);
    if (!host) return;
    const scroll = $(".pane-scroll", host)?.scrollTop ?? 0;
    // « Toutes les réceptions » : tes boîtes, sans celles qu'on ne te partage qu'en lecture (ADR 0200), comme sa liste
    const unseen = this.boxes.reduce((n, b) => n + (b.level === "lire" ? 0 : inboxOf(b)?.unseen ?? 0), 0);
    const waiting = this.drafts.filter((d) => d.state === "attend" && this.capsOf(d.box).decide).length;
    host.innerHTML = boxesPane({
      boxes: this.boxViewList(),
      view: viewKey(this.view),
      unseen,
      waiting,
      plugged: this.plugged,
      error: this.boxesError,
    });
    const s = $(".pane-scroll", host);
    if (s) s.scrollTop = scroll;
  }

  private placeholder(): string {
    if (this.view.kind === "drafts") return tr("Chercher dans ses brouillons…");
    if (this.view.kind === "sent") return tr("Chercher dans ce qui est parti…");
    return tr("Chercher dans tes mails : des mots, un expéditeur…");
  }

  private paintListPane(): void {
    if (!this.onMessages()) return;
    const pane = $("[data-list]", this.body!);
    if (!pane) return;
    const filters = filtersApply(this.view);
    pane.innerHTML = `<div class="pane-head ml-head" data-list-head></div>
      <div class="ml-tools${filters ? "" : " last"}">${listTools(this.q, this.placeholder())}</div>
      ${filters ? `<div class="ml-filters">${listFilters(this.filter)}</div>` : ""}
      <div class="pane-scroll" data-liste></div>
      <div class="pane-foot ml-foot" data-foot hidden></div>`;
    this.paintListHead();
    this.paintRows();
  }

  private paintListHead(): void {
    if (!this.onMessages()) return;
    const head = $("[data-list-head]", this.body!);
    if (head) head.innerHTML = listHead(viewTitle(this.view, this.boxViewList()), this.total, this.checked.size, this.viewInTrash());
  }

  /** La vue est la corbeille d'une boîte : on n'y offre pas d'y mettre. */
  private viewInTrash(): boolean {
    return this.view.kind === "folder" && inTrashFolder(this.boxOf(this.view.box), this.view.folder);
  }

  /** Le mail est dans la corbeille de sa boîte. */
  private mailInTrash(m: Pick<MailFull, "box" | "folder">): boolean {
    return inTrashFolder(this.boxOf(m.box), m.folder);
  }

  private rowView(): RowView {
    const selected = this.open?.kind === "mail" ? this.open.ref : this.open?.kind === "draft" ? `brouillon/${this.open.id}` : "";
    return { now: Date.now(), selected, checked: this.checked, many: this.many(), boxes: this.boxMap() };
  }

  private rowsMarkup(): string {
    const v = this.view;
    if (!this.plugged) return emptyList("mail", tr("Le courrier n'est pas branché"), tr("Ce serveur n'a pas de courrier."));
    if (this.listError) {
      return `<div class="empty">${ico("alert")}<b>${tr`La liste n'a pas pu se charger`}</b><p>${h(this.listError)}</p><button class="btn sm" type="button" data-recharger>${ico("refresh", "sm")}${tr`Réessayer`}</button></div>`;
    }
    const rv = this.rowView();
    if (v.kind === "drafts") {
      const list = this.visibleDrafts();
      if (!list.length && !this.draftsLoaded) return emptyList("refresh", tr("Chargement…"), tr("Ses brouillons se lisent."));
      if (!list.length) {
        return this.q
          ? emptyList("search", tr("Rien trouvé"), tr`Aucun de ses brouillons ne contient « ${this.q} ».`)
          : emptyList("pen", tr("Aucun brouillon d'elle"), tr("Ce qu'elle prépare pour toi arrive ici : tu le relis, tu le retouches, tu l'envoies."));
      }
      const waiting = list.filter((d) => d.state === "attend");
      const decided = list.filter((d) => d.state !== "attend");
      return `${waiting.map((d) => draftRow(d, rv)).join("")}${decided.length ? `<div class="group-label">${tr`Décidés`}<span class="cnt">${decided.length}</span></div>${decided.map((d) => draftRow(d, rv)).join("")}` : ""}`;
    }
    if (this.listLoading && !this.rows.length && !this.sentRows.length) return emptyList("refresh", tr("Chargement…"), tr("Ses boîtes se lisent."));
    if (v.kind === "sent") {
      const list = this.visibleSent();
      if (!list.length) return this.q ? emptyList("search", tr("Rien trouvé"), tr`Rien de parti ne contient « ${this.q} ».`) : emptyList("send", tr("Rien n'est parti"), tr("Ce qui part de tes boîtes, de toi ou d'elle, se retrouve ici."));
      return list.map((s) => sentRow(s, rv)).join("");
    }
    if (!this.rows.length) {
      if (this.q) return emptyList("search", tr("Rien trouvé"), tr`Aucun mail ne contient « ${this.q} ».`);
      if (v.kind === "folder") {
        const f = this.boxOf(v.box)?.folders.find((x) => x.name === v.folder);
        if (f && !f.polled) return emptyList("folder", tr("Ce dossier n'est pas relevé"), tr("Mika ne relève pas ce dossier : choisis-le dans Paramètres › Comptes mail pour qu'il arrive ici."));
      }
      if (v.kind === "needs_reply") return emptyList("reply", tr("Rien n'attend de réponse"), tr("Les mails qu'elle juge appeler une réponse arrivent ici, tant qu'ils ne sont pas lus."));
      if (v.kind === "flagged") return emptyList("star", tr("Aucun mail suivi"), tr("Suis un mail (l'étoile) pour le retrouver ici."));
      return emptyList("inbox", tr("Rien ici"), this.filter ? tr("Aucun mail pour ce filtre.") : tr("Aucun mail dans ce dossier."));
    }
    return this.rows.map((r) => mailRow(r, rv, this.capsOf(r.box).write)).join("");
  }

  private paintRows(): void {
    if (!this.onMessages()) return;
    const host = $("[data-liste]", this.body!);
    if (!host) return;
    host.innerHTML = this.rowsMarkup();
    const foot = $<HTMLElement>("[data-foot]", this.body!);
    const message = this.view.kind !== "drafts" && this.view.kind !== "sent";
    const pages = message ? listFoot(this.total, this.page, this.size) : "";
    if (foot) {
      foot.innerHTML = pages;
      foot.hidden = !pages;
    }
    const cnt = $(".ml-head .cnt", this.body!);
    if (cnt) cnt.textContent = String(this.total);
  }

  private paintSelection(): void {
    if (!this.onMessages()) return;
    const key = this.rowView().selected;
    for (const el of $$<HTMLElement>("[data-mail], [data-draft]", $("[data-liste]", this.body!) ?? this.body!)) {
      const k = el.dataset.mail ?? `brouillon/${el.dataset.draft}`;
      el.setAttribute("aria-selected", String(k === key));
    }
  }

  /** `keep` : redessinée par le direct (ADR 0308), la liseuse garde où elle avait défilé — le cadre d'un mail HTML,
   *  qui prend sa hauteur une fois chargé, aussi. */
  private paintReader(keep = false): void {
    if (!this.onMessages()) return;
    const host = $<HTMLElement>("[data-rd]", this.body!);
    if (!host) return;
    const active = document.activeElement as HTMLElement | null;
    const typing = active?.matches?.("[data-rd-txt]") ? (active as HTMLTextAreaElement) : null;
    const caret = typing ? [typing.selectionStart, typing.selectionEnd] : null;
    // un destinataire qu'on tapait : le champ le retrouve (`typed`), et le curseur aussi
    const rcpt = active?.matches?.("[data-reply] [data-rcpt] [data-ac]") ? (active as HTMLInputElement) : null;
    const rcptField = rcpt?.closest<HTMLElement>("[data-rcpt]")?.dataset.rcpt ?? "";
    const rcptCaret = rcpt ? [rcpt.selectionStart, rcpt.selectionEnd] : null;
    const top = keep ? host.scrollTop : null;
    this.captureReply();
    host.innerHTML = this.readerMarkup();
    this.shownReply = $("[data-reply]", host) ? this.reply : null;
    if ($("[data-work-since]", host)) tickWork();
    if (caret) {
      const t = $<HTMLTextAreaElement>("[data-rd-txt]", host);
      if (t) {
        t.focus({ preventScroll: keep });
        t.setSelectionRange(caret[0] ?? t.value.length, caret[1] ?? t.value.length);
      }
    }
    if (rcptCaret && /^(to|cc|bcc)$/.test(rcptField)) {
      const i = $<HTMLInputElement>(`[data-reply] [data-rcpt="${rcptField}"] [data-ac]`, host);
      if (i) {
        i.focus({ preventScroll: keep });
        i.setSelectionRange(rcptCaret[0] ?? i.value.length, rcptCaret[1] ?? i.value.length);
      }
    }
    if (top !== null) host.scrollTop = top;
    this.sizeFrame(host, top);
  }

  private readerMarkup(): string {
    const mobile = isMobile();
    const back = mobile ? `<button class="btn sm ghost rd-back" type="button" data-retour>${ico("chev-left", "sm")}${tr`Retour`}</button>` : "";
    if (this.open?.kind === "draft") {
      const id = this.open.id;
      const d = this.drafts.find((x) => x.id === id);
      if (!d && !this.draftsLoaded) return `${back}${readerEmpty("pen", tr("Chargement…"), tr("Ses brouillons se lisent."))}`;
      if (!d) return `${back}${readerEmpty("pen", tr("Ce brouillon n'est plus là"), tr("Il a peut-être été décidé ailleurs. Choisis-en un autre dans la liste."))}`;
      const box = this.boxMap().get(d.box) ?? null;
      return `${back}${readerDraft(d, { now: Date.now(), box, caps: this.capsOf(d.box), mobile, sending: this.draftsSending.has(d.id) })}`;
    }
    if (this.open?.kind === "mail") {
      if (this.mailError) return `${back}${readerEmpty("alert", tr("Ce mail ne s'ouvre pas"), this.mailError)}`;
      const m = this.mail;
      if (!m) return `${back}${readerEmpty("mail", tr("Chargement…"), tr("Le mail s'ouvre."))}`;
      const bv = this.boxMap().get(m.box) ?? null;
      const c = this.capsOf(m.box);
      const draft = this.draftFor(m.ref) ?? (m.her?.draft ? this.drafts.find((d) => d.id === m.her!.draft && d.state === "attend") ?? null : null);
      const asked = this.asked.has(m.ref) || !!m.her?.asked;
      return back + readerMail(
        m,
        {
          now: Date.now(),
          box: bv,
          caps: c,
          frame: frameUrl(m.ref, this.imagesOnce.has(m.ref)),
          imagesOnce: this.imagesOnce.has(m.ref),
          draft,
          asked,
          work: m.work ?? null,
          composer: this.reply ? inlineReply(this.reply, bv, c.prepare && !m.sent, canCorrect()) : "",
          taken: !!this.reply?.fromDraft,
          mobile,
          owner: store.me.value?.owner === true,
        },
        (part) => fileUrl(m.ref, part),
      );
    }
    return readerEmpty("mail", tr("Choisis un mail"), tr("Il s'ouvre ici, à côté de la liste."));
  }

  /** Un mail HTML : son cadre à la hauteur de son contenu quand on peut la lire (même origine), sinon sa hauteur fixe.
   *  `top` : où la liseuse doit rester (redessinée par le direct), reposé une fois le cadre à sa hauteur — sauf si l'on a
   *  défilé entre-temps. */
  private sizeFrame(host: HTMLElement, top: number | null = null): void {
    const frame = $<HTMLIFrameElement>("[data-frame]", host);
    const m = this.mail;
    if (!frame || !m) return;
    const landed = host.scrollTop;
    frame.addEventListener("load", () => {
      let doc: Document | null = null;
      try {
        doc = frame.contentDocument;
      } catch {
        doc = null;
      }
      if (doc) {
        // même origine : une erreur du serveur (sa réponse JSON) n'est pas une page de mail
        if (doc.contentType !== "text/html") return this.frameFailed(frame, m);
        this.mailtoInFrame(doc);
        const height = doc.documentElement?.scrollHeight ?? 0;
        if (height > 0) frame.style.height = `${Math.min(6000, Math.max(160, height + 8))}px`;
      } else {
        // une autre origine (le moteur ailleurs que la page) : le cadre garde sa hauteur et défile ; sa page ne se lit
        // pas d'ici, le serveur dit seulement s'il l'a servie
        void frameServed(frame.src).then((ok) => {
          if (!ok) this.frameFailed(frame, m);
        });
      }
      if (top !== null && Math.abs(host.scrollTop - landed) < 2) host.scrollTop = top;
    });
  }

  /** Le cadre d'un mail HTML ne s'est pas servi : son texte à la place, comme un mail sans HTML, et pourquoi. */
  private frameFailed(frame: HTMLIFrameElement, m: MailFull): void {
    const wrap = frame.closest<HTMLElement>(".rd-frame");
    if (!wrap || !frame.isConnected || this.mail?.ref !== m.ref) return;
    wrap.classList.remove("framed");
    wrap.removeAttribute("title");
    wrap.innerHTML = textHtml(m.body) || `<p class="muted">${tr`(ce mail n'a pas de texte)`}</p>`;
    wrap.insertAdjacentHTML("beforebegin", `<p class="small muted">${ico("info", "xs")} ${tr`Sa mise en page n'a pas pu s'afficher : voici son texte.`}</p>`);
  }

  /** Un lien `mailto:` du mail ouvre ta fenêtre d'écriture ici, ses destinataires posés — si une de tes boîtes peut
   *  envoyer ; sinon il suit son cours (l'application de courrier de l'appareil). Seulement un cadre de même origine :
   *  d'une autre, sa page ne s'écoute pas d'ici. */
  private mailtoInFrame(doc: Document): void {
    doc.addEventListener("click", (e) => {
      const link = (e.target as Element | null)?.closest?.("a[href]");
      const href = link?.getAttribute("href") ?? "";
      if (!/^\s*mailto:/i.test(href) || !this.writable().length) return;
      const wanted = parseMailto(href);
      if (!wanted) return;
      e.preventDefault();
      this.newMail(wanted.to, wanted);
    });
  }

  /** Ce que la réponse en place contient maintenant (avant de la redessiner), rendu à la réponse qu'elle montre. */
  private captureReply(): void {
    const r = this.shownReply;
    const host = this.body && $<HTMLElement>("[data-reply]", this.body);
    if (!r || !host) return;
    // les puces, et ce qu'on tapait à côté tel quel : un repeint (le direct) ne l'efface pas
    for (const f of ["to", "cc", "bcc"] as const) {
      if (!$(`[data-rcpt="${f}"]`, host)) continue;
      r[f] = chipsOf(host, f);
      r.typed[f] = typedOf(host, f);
    }
    r.body = $<HTMLTextAreaElement>("[data-rd-txt]", host)?.value ?? r.body;
    r.quote = !!$<HTMLInputElement>("[data-quote]", host)?.checked;
  }

  // ── Lire, ranger ───────────────────────────────────────────────────

  /** Ce que le mail ouvert dit de lui, reporté sur sa ligne (lu, suivi, répondu). */
  private syncRow(m: MailFull): void {
    const row = this.rows.find((r) => r.ref === m.ref);
    if (!row) return;
    const changed = row.seen !== m.seen || row.flagged !== m.flagged || row.answered !== m.answered;
    Object.assign(row, { seen: m.seen, flagged: m.flagged, answered: m.answered, her: m.her ? { ...m.her } : null });
    if (changed) this.paintRows();
  }

  private scheduleRead(m: MailFull): void {
    window.clearTimeout(this.readTimer);
    this.readPending = "";
    const delay = READ_DELAY[this.readOnOpen];
    if (m.seen || !answerable(m) || delay === null || !this.capsOf(m.box).write) return;
    const ref = m.ref;
    this.readTimer = window.setTimeout(() => {
      if (this.open?.kind !== "mail" || this.open.ref !== ref) return;
      // l'onglet caché, l'écran au second plan : tu ne l'as pas lu ; son délai reprend à ton retour
      if (!this.visible()) {
        this.readPending = ref;
        return;
      }
      void this.gesture([ref], "read", true);
    }, delay);
  }

  /** De retour (l'onglet, l'écran) sur un mail dont le « lu à l'ouverture » attendait : son délai reprend. */
  private resumeRead(): void {
    const ref = this.readPending;
    const m = this.mail;
    if (!ref || !this.visible()) return;
    this.readPending = "";
    if (m && m.ref === ref && this.open?.kind === "mail" && this.open.ref === ref) this.scheduleRead(m);
  }

  /** Un geste se voit aussitôt (ADR 0302) : le serveur range ensuite (une session IMAP par boîte, parfois derrière un
   *  relevé), et ce qu'il refuse revient. */
  private async gesture(refs: string[], g: Gesture, quiet = false, folder = ""): Promise<void> {
    const leaves = g === "archive" || g === "trash" || g === "move";
    // une vue qui traverse les dossiers (les suivis, ce qui attend une réponse) le garde : rangé ailleurs, il y est
    // encore — sa ligne ne part pas pour revenir à la relecture
    const gone = leaves && !spansFolders(this.view);
    const undo = leaves ? null : this.mark(refs, g);
    if (gone) {
      for (const r of refs) this.leaving.set(r, Infinity);
      const before = this.rows.length;
      this.rows = this.rows.filter((r) => !refs.includes(r.ref));
      this.total = Math.max(0, this.total - (before - this.rows.length));
    }
    if (leaves && this.open?.kind === "mail" && refs.includes(this.open.ref)) this.closeReader();
    for (const r of refs) this.checked.delete(r);
    this.paintListHead();
    this.paintRows();
    if (this.mail && refs.includes(this.mail.ref)) this.paintReaderTidy();
    this.afterChecked();
    try {
      const done = await tidy(refs, g, folder);
      if (gone) {
        // les lectures parties d'ici diront vrai ; celles déjà parties le gardaient peut-être encore
        for (const r of refs) if (this.leaving.has(r)) this.leaving.set(r, this.listSeq);
      } else if (!leaves) {
        // une lecture arrivée pendant ce temps a pu remettre l'état d'avant
        this.mark(refs, g);
        this.paintRows();
        if (this.mail && refs.includes(this.mail.ref)) this.paintReaderTidy();
      }
      if (!quiet) toast(done.message, { ico: GESTURE_ICON[g] });
      void this.loadBoxes();
      void refreshCounts();
      // ce que la vue montre a pu changer (un suivi retiré, un lu dans « non lus », une page à compléter, un mail que
      // le serveur a refusé de ranger avec les autres) : la relire sans bruit
      if (leaves || (!quiet && (this.view.kind === "flagged" || this.filter === "unread"))) void this.loadList({ quiet: true });
    } catch (err) {
      if (gone) {
        for (const r of refs) this.leaving.delete(r);
        void this.loadList({ quiet: true });
      } else undo?.();
      // le « lu » posé de lui-même à l'ouverture échoue sans bruit ; un geste de toi dit pourquoi
      if (!quiet) toast(errorText(err), { ico: "alert" });
    }
  }

  /** Lu, non lu, suivi, plus suivi : posé sur les lignes et la liseuse (sans les repeindre) ; rend de quoi le défaire,
   *  qui les repeint. */
  private mark(refs: string[], g: Gesture): () => void {
    const field = g === "read" || g === "unread" ? "seen" : "flagged";
    const value = g === "read" || g === "flag";
    const before = new Map<string, boolean>();
    for (const r of this.rows) {
      if (!refs.includes(r.ref)) continue;
      before.set(r.ref, r[field]);
      r[field] = value;
    }
    const m = this.mail && refs.includes(this.mail.ref) ? this.mail : null;
    const was = m ? m[field] : value;
    if (m) m[field] = value;
    return () => {
      for (const r of this.rows) {
        const b = before.get(r.ref);
        if (b !== undefined) r[field] = b;
      }
      if (m && this.mail === m) m[field] = was;
      this.paintRows();
      if (m && this.mail === m) this.paintReaderTidy();
    };
  }

  /** Les seuls gestes de la liseuse (sans la redessiner : une réponse peut être en cours). */
  private paintReaderTidy(): void {
    const m = this.mail;
    const bar = this.body && $<HTMLElement>("[data-rd-actions]", this.body);
    if (!m || !bar) return;
    for (const el of $$("[data-act='archiver'], [data-act='lu'], [data-act='suivre'], [data-act='deplacer'], [data-act='corbeille']", bar)) el.remove();
    bar.insertAdjacentHTML("beforeend", readerTidy(m, this.mailInTrash(m)));
    const head = $("[data-rd-tags]", this.body!);
    if (head) {
      const star = $(".tag.accent", head);
      if (m.flagged && !star) head.insertAdjacentHTML("beforeend", `<span class="tag accent">${tr`★ suivi`}</span>`);
      if (!m.flagged) star?.remove();
    }
  }

  // ── Répondre ───────────────────────────────────────────────────────

  private startReply(all: boolean): void {
    const m = this.mail;
    // un mail parti de sa boîte, sans copie reçue, ne se répond pas (l'API refuse) : il se transfère
    if (!m || !answerable(m)) return;
    const box = this.boxOf(m.box);
    const { to, cc } = replyTargets(m, box?.address ?? "", all);
    this.reply = {
      all,
      to,
      cc,
      showCc: cc.length > 0,
      bcc: [],
      showBcc: false,
      files: [],
      // un objet qu'on ne voit ni ne tape ici : dans sa borne, sinon l'envoi serait refusé sans qu'on sache pourquoi
      subject: clip(replySubject(m.subject), MAIL_LIMITS.subject),
      body: "",
      quote: true,
      fromDraft: "",
      filled: "",
      sending: false,
      error: "",
      typed: { to: "", cc: "", bcc: "" },
      sender: "",
      key: new SendKey(),
    };
    this.paintReader();
    this.focusReply();
  }

  private focusReply(): void {
    const t = this.body && $<HTMLTextAreaElement>("[data-rd-txt]", this.body);
    if (!t) return;
    t.focus();
    t.scrollIntoView({ block: "nearest" });
  }

  /** Son brouillon, repris dans ta réponse : il partira de là, et elle apprendra ce que tu y as changé. */
  private takeDraft(d: MailDraft): void {
    const m = this.mail;
    if (!m || !answerable(m)) return;
    const to = parseAddresses(d.to);
    const cc = parseAddresses(d.cc);
    this.captureReply();
    const before = this.reply; // ce que tu y avais joint, et ta copie cachée, ne se perdent pas
    this.reply = {
      all: cc.length > 0,
      to: to.length ? to : replyTargets(m, this.boxOf(m.box)?.address ?? "", false).to,
      cc,
      showCc: cc.length > 0,
      bcc: before?.bcc ?? [],
      showBcc: before?.showBcc ?? false,
      files: before?.files ?? [],
      subject: clip(d.subject || replySubject(m.subject), MAIL_LIMITS.subject),
      body: d.body,
      quote: d.quote,
      fromDraft: d.id,
      filled: tr("Son brouillon, repris ici"),
      sending: false,
      error: "",
      typed: before?.typed ?? { to: "", cc: "", bcc: "" },
      // par son brouillon, elle part dans sa voix : seulement si tu décides de ses brouillons ici (`sendReply`)
      sender: this.capsOf(m.box).decide ? draftSender(d) : "",
      key: new SendKey(),
    };
    this.paintReader();
    this.focusReply();
  }

  private async prefillMail(): Promise<void> {
    const m = this.mail;
    if (!m) return;
    const c = this.capsOf(m.box);
    try {
      const got = await prefill(m.ref);
      if (got.draft) {
        await this.loadDrafts();
        const d = this.drafts.find((x) => x.id === got.draft);
        if (d && c.write && this.mail?.ref === m.ref) {
          this.takeDraft(d);
          toast(tr("Son brouillon est repris dans ta réponse : relis-le avant d'envoyer."), { mika: true });
        } else {
          toast(c.write ? got.message : tr`${got.message} Il attend l'accord de ${this.boxOf(m.box)?.owner_name || tr("son propriétaire")}.`, { mika: true });
          this.paintReader();
        }
        return;
      }
      const now = Date.now();
      this.asked.set(m.ref, now);
      // elle s'y met tout de suite (ADR 0306) : sa ligne paraît sans attendre que le direct dise son étape (ADR 0308)
      m.work ??= { step: "waiting", label: "", since: now, started: now };
      toast(got.message && got.message !== "Elle y travaille déjà." ? tr("Demandé : elle s'y met tout de suite ; sa réponse arrivera ici.") : got.message, { mika: true });
      this.paintReader();
    } catch (err) {
      toast(errorText(err), { ico: "alert" });
    }
  }

  /** Où elle en est d'une réponse au mail ouvert, demandée ou d'elle-même (ADR 0306) : le direct pousse chaque étape
   *  qui commence (`mail.work`, ADR 0308), on relit alors `work`, sans relire le mail. Son brouillon arrivé : la
   *  liseuse le montre, et on le dit si on l'attendait ici. */
  private async rereadWork(): Promise<void> {
    const ref = this.open?.kind === "mail" && this.mail?.ref === this.open.ref ? this.open.ref : "";
    if (!ref) return;
    const here = () => this.open?.kind === "mail" && this.open.ref === ref && this.mail?.ref === ref;
    // ce qu'on attendait ici avant de relire (une relecture du mail, partie en même temps, a pu l'effacer)
    const waited = this.asked.has(ref) || !!this.mail?.work || !!this.mail?.her?.asked;
    let got: MailWork;
    try {
      got = await fetchMailWork(ref);
    } catch {
      return; // le prochain changement relira
    }
    if (!here() || !this.mail) return;
    if (got.draft) {
      await this.loadDrafts();
      if (!here() || !this.mail) return;
      this.asked.delete(ref);
      this.mail.work = null;
      if (waited) toast(tr("Sa réponse est arrivée : elle t'attend ici."), { mika: true });
      this.paintReader(true);
      return;
    }
    this.mail.work = got.work;
    if (!got.asked && !got.work) {
      // elle a fini sans en rendre, ou y a renoncé : plus rien n'est en cours ici
      this.asked.delete(ref);
      if (this.mail.her) this.mail.her.asked = false;
    }
    this.paintWork();
  }

  /** Où elle en est (ADR 0306), dans sa case de « Ce qu'elle en sait » : repeinte quand l'étape change, sans
   *  redessiner la liseuse (le mail, son cadre) ; son chrono court seul. Sans case encore, la liseuse entière. */
  private paintWork(): void {
    const m = this.mail;
    if (!m) return;
    const asked = this.asked.has(m.ref) || !!m.her?.asked;
    const draft = this.draftFor(m.ref);
    const slot = this.body && $<HTMLElement>("[data-rd-work]", this.body);
    if (!slot) {
      if (!draft && (asked || m.work)) this.paintReader(true);
      return;
    }
    const work = m.work ?? null;
    const sig = JSON.stringify([work, asked, !!draft]);
    if (slot.dataset.sig === sig) return;
    slot.dataset.sig = sig;
    slot.innerHTML = readerWork({ draft, asked, work, now: Date.now() });
    if (work && !draft) tickWork();
  }

  private async sendReply(): Promise<void> {
    const m = this.mail;
    const r = this.reply;
    if (!m || !r || r.sending) return;
    this.captureReply();
    const fail = (text: string) => {
      r.error = text;
      this.paintReader();
    };
    if (!answerable(m)) return fail(tr("On ne répond pas à un mail parti de ta boîte : transfère-le."));
    // les puces, et ce qui est tapé à côté : une adresse part avec elles, une entrée qui n'en est pas une se dit
    const typed = { to: splitAddresses(r.typed.to), cc: splitAddresses(r.typed.cc), bcc: splitAddresses(r.typed.bcc) };
    const bad = [...typed.to.bad, ...typed.cc.bad, ...typed.bcc.bad];
    if (bad.length) return fail(tr`${notAnAddress(bad)} Corrige-la ou retire-la.`);
    const to = uniquePeople([...r.to, ...typed.to.people]);
    const cc = uniquePeople([...r.cc, ...typed.cc.people]);
    const bcc = uniquePeople([...r.bcc, ...typed.bcc.people]);
    if (!to.length) return fail(tr("À qui ? Ajoute au moins un destinataire."));
    if (!r.body.trim()) return fail(tr("Ta réponse est vide."));
    if (toFill(r.subject, r.body)) return fail(tr("Il reste des passages [À COMPLÉTER] à remplir."));
    const fits = outgoingText({ to, cc, bcc, subject: r.subject, body: r.body });
    if (!fits.mail) return fail(fits.problem);
    r.sending = true;
    r.error = "";
    this.paintReader();
    const ref = m.ref;
    // l'envoi peut durer : la liseuse a pu passer à un autre mail, ou à une autre réponse ; son issue ne touche
    // qu'à celle-ci
    const here = () => this.reply === r && this.open?.kind === "mail" && this.open.ref === ref;
    const mail = { ...fits.mail, quote: r.quote };
    try {
      // un brouillon part tel qu'il est lu : avec des pièces ou une copie cachée, c'est ta réponse qui part (le sien est retiré)
      const asDraft = r.fromDraft && !r.files.length && !mail.bcc && this.capsOf(m.box).decide;
      // la clé de cette réponse : la même à chaque essai du même texte tant qu'on ne sait pas si elle est partie ;
      // retouchée, c'est une autre réponse
      const nonce = r.key.of([ref, mail, asDraft ? r.fromDraft : "", filesSaid(r.files)]);
      const done = asDraft ? await this.sendThroughDraft(r.fromDraft, mail, m, nonce) : await replyMail(ref, mail, nonce, r.files);
      if (this.parked.get(ref) === r) this.parked.delete(ref);
      if (here()) {
        this.reply = null;
        this.paintReader();
      }
      toast(done.message, { ico: "send" });
      void this.afterSend(ref);
    } catch (err) {
      r.sending = false;
      r.key.settled(err);
      r.error = sendErrorText(err, r.files.length);
      const shown = here();
      if (shown) this.paintReader();
      // on a quitté ce mail : sa réponse, avec ce qui l'a refusée, l'y attend
      else if (!this.parked.has(ref)) this.parked.set(ref, r);
      toast(
        shown
          ? tr`Ta réponse n'est pas partie : ${r.error}`
          : tr`Ta réponse à « ${m.subject || tr("(sans objet)")} » n'est pas partie : ${r.error} Elle t'attend dans ce mail.`,
        { ico: "alert", duration: 6000 },
      );
    }
  }

  /** Ta réponse, partie de son brouillon : ta version d'abord (elle l'apprendra), puis l'envoi tel qu'il se lit. Son
   *  brouillon se relit tel qu'il est : refusé ou plus là, ta réponse part comme une autre ; parti, approuvé ou en
   *  échec, rien de plus ne part ; une lecture en panne lève, et rien ne part. */
  private async sendThroughDraft(id: string, mail: Outgoing & { quote: boolean }, m: MailFull, nonce: string): Promise<Done> {
    const w = draftReply(await fetchDrafts(), id);
    if (w.via === "reply") return replyMail(m.ref, mail, nonce);
    if (w.via === "stop") throw new Error(w.why);
    const d = w.draft;
    const same = (a: string, b: string) =>
      parseAddresses(a).map((p) => p.address).join(",") === parseAddresses(b).map((p) => p.address).join(",");
    const changed = !same(d.to, mail.to) || !same(d.cc, mail.cc ?? "") || d.subject !== mail.subject || d.body !== mail.body || d.quote !== mail.quote;
    if (changed) await editDraft(id, mail);
    const now = (await fetchDrafts()).find((x) => x.id === id);
    if (!now?.preview || now.state !== "attend") throw new Error(draftNotWaiting(now?.state ?? ""));
    if (now.preview.blocked) throw new Error(tr`Il ne peut pas partir tel quel : ${now.preview.blocked}.`);
    return sendDraft(id, now.preview.digest, nonce);
  }

  private async afterSend(ref: string): Promise<void> {
    await this.loadDrafts();
    void refreshCounts();
    if (this.open?.kind === "mail" && this.open.ref === ref) {
      try {
        const fresh = await fetchMessage(ref);
        if (this.open?.kind === "mail" && this.open.ref === ref) {
          this.mail = fresh;
          this.syncRow(fresh);
          this.paintReader();
        }
      } catch {
        // le mail reste tel qu'on l'a lu
      }
    }
    if (this.view.kind === "sent") void this.loadList({ quiet: true });
  }

  // ── Écrire (la fenêtre) ────────────────────────────────────────────

  /** `more` : ce qu'un lien `mailto:` propose aussi (sa copie, son objet, son texte). */
  private newMail(to: Person[] = [], more: { cc?: Person[]; subject?: string; body?: string } = {}): void {
    const boxes = this.writable();
    if (!boxes.length) {
      toast(tr("Aucune de tes boîtes ne peut envoyer : sa connexion n'est pas prête (Paramètres › Comptes mail)."), { ico: "alert" });
      return;
    }
    const views = boxViews(boxes, new Set());
    const open = this.mail && boxes.some((b) => b.key === this.mail!.box) ? this.mail.box : boxes[0].key;
    openCompose({
      title: tr("Nouveau message"),
      kind: "new",
      boxes: views,
      box: open,
      to,
      cc: more.cc ?? [],
      subject: more.subject ?? "",
      body: more.body ?? "",
      attachments: 0,
      quote: null,
      submitLabel: tr("Envoyer"),
      submit: async (v: ComposeValues) => {
        const done = await sendMail(v.box, v.mail, v.nonce, v.files);
        if (toFill(v.subject, v.body)) return done.message;
        if (this.view.kind === "sent") void this.loadList({ quiet: true });
        return done.message;
      },
    });
  }

  private forward(m: MailFull): void {
    const views = this.boxViewList();
    openCompose({
      title: tr("Transférer"),
      kind: "forward",
      boxes: views,
      box: m.box,
      to: [],
      cc: [],
      subject: clip(forwardSubject(m.subject), MAIL_LIMITS.subject),
      body: "",
      attachments: m.attachments.length,
      carried: m.attachments,
      quote: null,
      emptyBody: true,
      submitLabel: tr("Transférer"),
      submit: async (v) => {
        const done = await forwardMail(m.ref, { ...v.mail, attachments: v.pieces }, v.nonce, v.files);
        return done.message;
      },
    });
  }

  // ── Ses brouillons : décider ───────────────────────────────────────

  private openedDraft(): MailDraft | null {
    return this.open?.kind === "draft" ? this.drafts.find((d) => d.id === (this.open as { id: string }).id) ?? null : null;
  }

  private async decide(kind: string, d: MailDraft): Promise<void> {
    if (kind === "envoyer") {
      if (!d.preview || d.preview.blocked || this.draftsSending.has(d.id)) return;
      // la même clé pour ce même brouillon tant qu'on ne sait pas s'il est parti (un 504, une coupure)
      const key = `${d.id}:${d.preview.digest}`;
      const nonce = this.draftNonces.get(key) ?? newNonce();
      this.draftNonces.set(key, nonce);
      this.draftsSending.add(d.id);
      if (this.open?.kind === "draft") this.paintReader();
      try {
        const done = await sendDraft(d.id, d.preview.digest, nonce);
        this.draftNonces.delete(key);
        toast(done.message, { ico: "send" });
      } catch (err) {
        if (refusedForSure(err)) this.draftNonces.delete(key);
        toast(sendErrorText(err), { ico: "alert" });
      } finally {
        this.draftsSending.delete(d.id);
      }
      if (this.open?.kind === "draft") this.paintReader();
      await this.loadDrafts();
      void refreshCounts();
      return;
    }
    if (kind === "retoucher") {
      const views = this.boxViewList();
      openCompose({
        title: tr("Retoucher son brouillon"),
        kind: "edit",
        boxes: views,
        box: d.box,
        to: parseAddresses(d.to),
        cc: parseAddresses(d.cc),
        subject: d.subject,
        body: d.body,
        attachments: 0,
        quote: d.in_reply_to ? d.quote : null,
        sender: draftSender(d),
        submitLabel: tr("Enregistrer ta version"),
        submit: async (v) => {
          const done = await editDraft(d.id, { ...v.mail, quote: d.in_reply_to ? v.quote : false });
          await this.loadDrafts();
          return done.message;
        },
      });
      return;
    }
    if (kind === "refuser") {
      openAsk({
        title: tr("Refuser son brouillon"),
        lede: tr`« ${d.subject} » ne partira pas ; elle le saura. Dis-lui pourquoi, si tu veux : elle en tiendra compte.`,
        label: tr("Pourquoi (facultatif)"),
        placeholder: tr("« trop long », « je préfère répondre moi-même »…"),
        required: false,
        max: MAIL_LIMITS.note,
        submitLabel: tr("Refuser"),
        danger: true,
        submit: async (note) => {
          const done = await refuseDraft(d.id, note);
          await this.loadDrafts();
          void refreshCounts();
          return done.message;
        },
      });
      return;
    }
    if (kind === "reprendre") {
      openAsk({
        title: tr("Lui demander de le reprendre"),
        lede: tr`Celui-ci est refusé ; elle en écrit un autre tout de suite, en tenant compte de ce que tu dis. Tu le reliras avant qu'il parte.`,
        label: tr("Ce qu'il faut changer"),
        placeholder: tr("« plus court », « dis-lui oui pour jeudi »…"),
        required: true,
        max: MAIL_LIMITS.instruction,
        submitLabel: tr("Lui demander"),
        mika: true,
        submit: async (instruction) => {
          const done = await redoDraft(d.id, instruction);
          if (d.in_reply_to) this.asked.set(d.in_reply_to, Date.now());
          await this.loadDrafts();
          void refreshCounts();
          return done.message;
        },
      });
    }
  }

  // ── Les gestes ─────────────────────────────────────────────────────

  private mount(section: HTMLElement): void {
    this.section = section;
    // quitter la page perdrait ce qu'on écrit, ou un envoi en route : le navigateur demande d'abord
    addEventListener("beforeunload", (e) => {
      if (this.unsent()) {
        e.preventDefault();
        e.returnValue = "";
      }
    });
    bindRecipients(section);
    bindCounts(section);
    bindPieces(section, {
      pieces: () => this.reply?.files ?? [],
      replace: (next) => {
        if (!this.reply) return;
        this.reply.files = next;
        const host = this.body && $<HTMLElement>("[data-reply]", this.body);
        if (host) paintPieces(host, next);
      },
      say: (problem) => {
        if (problem) toast(problem, { ico: "alert" });
      },
    });
    on(section, "[data-nouveau]", "click", () => this.newMail());
    on(section, "[data-vue]", "click", (_e, b) => {
      const v = parseView(b.dataset.vue ?? "inbox");
      if (viewKey(v) === viewKey(this.view) && !this.reading) {
        void this.loadList();
        return;
      }
      this.reading = false;
      this.paintSplit();
      this.setView(v);
    });
    on(section, "[data-boite]", "click", (_e, b) => {
      const key = b.dataset.boite ?? "";
      if (this.opened.has(key)) this.opened.delete(key);
      else this.opened.add(key);
      this.paintBoxes();
    });
    on(section, "[data-mail]", "click", (e, b) => {
      if ((e.target as Element).closest(".mrow-check")) return;
      this.go(mailHash(b.dataset.mail ?? ""));
    });
    on<KeyboardEvent>(section, "[data-mail]", "keydown", (e, b) => {
      if (e.key === "Enter" && !(e.target as Element).closest("input")) this.go(mailHash(b.dataset.mail ?? ""));
    });
    on(section, "[data-draft]", "click", (_e, b) => this.go(draftHash(b.dataset.draft ?? "")));
    on(section, "[data-ouvrir-brouillon]", "click", (_e, b) => this.go(draftHash(b.dataset.ouvrirBrouillon ?? "")));
    on(section, "[data-ouvrir-mail]", "click", (_e, b) => this.go(mailHash(b.dataset.ouvrirMail ?? "")));
    on(section, "[data-coche]", "change", (_e, b) => {
      const ref = b.dataset.coche ?? "";
      if ((b as HTMLInputElement).checked) this.checked.add(ref);
      else this.checked.delete(ref);
      this.paintListHead();
      this.afterChecked();
    });
    on(section, "[data-groupe]", "click", (_e, b) => {
      const g = b.dataset.groupe as Gesture | "none";
      if (g === "none") {
        this.checked.clear();
        this.paintListHead();
        this.paintRows();
        this.afterChecked();
        return;
      }
      if (g === "move") {
        this.moveMenu(b, [...this.checked]);
        return;
      }
      void this.gesture([...this.checked], g);
    });
    on(section, "[data-filtre]", "click", (_e, b) => {
      this.filter = (b.dataset.filtre ?? "") as MailState;
      this.page = 1;
      for (const x of $$("[data-filtre]", section)) x.setAttribute("aria-pressed", String(x === b));
      this.keepReaderInList();
      void this.loadListAndHold();
    });
    on(section, "[data-page]", "click", (_e, b) => {
      const p = Number(b.dataset.page);
      if (!Number.isFinite(p) || p < 1) return;
      this.page = p;
      void this.loadList().then(() => $("[data-liste]", section)?.scrollTo({ top: 0 }));
    });
    on(section, "[data-recharger]", "click", () => void this.loadList());
    on(section, "[data-relever]", "click", () => void this.poll());
    on(section, "[data-dossiers]", "click", (_e, b) => this.foldersMenu(b));
    on(section, "[data-retour]", "click", () => {
      this.reading = false;
      this.paintSplit();
      if (/^#mail\/messages\/./.test(location.hash)) history.replaceState(null, "", "#mail/messages");
    });
    on(section, "[data-images]", "click", (_e, b) => void this.images(b.dataset.images ?? ""));
    on(section, "[data-act]", "click", (_e, b) => this.act(b.dataset.act ?? "", b));
    on(section, "[data-decide]", "click", (_e, b) => {
      const d = this.openedDraft();
      if (d) void this.decide(b.dataset.decide ?? "", d);
    });
    section.addEventListener("input", (e) => {
      const t = e.target as HTMLInputElement;
      if (t.matches("[data-mq]")) {
        window.clearTimeout(this.searchTimer);
        this.q = t.value;
        this.searchTimer = window.setTimeout(() => {
          this.page = 1;
          if (this.view.kind === "drafts") {
            this.total = this.visibleDrafts().length;
            this.paintRows();
          } else if (this.view.kind === "sent") {
            this.total = this.visibleSent().length;
            this.paintRows();
          } else void this.loadList({ quiet: false });
        }, 280);
      }
    });
    section.addEventListener("keydown", (e) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable]") || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key !== "j" && e.key !== "k") return;
      this.step(e.key === "j" ? 1 : -1);
    });
    // Suppr : à la corbeille. Écoutée sur la page : après un clic dans la liseuse ou une liste repeinte, le focus
    // n'est plus dans l'écran, mais la touche vaut tant qu'il est affiché.
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Delete" || e.defaultPrevented || !this.visible() || !this.onMessages() || modalOpen()) return;
      const t = e.target as HTMLElement;
      const m = this.mail;
      // dans la corbeille, Suppr n'y remet pas
      const open = m && this.open?.kind === "mail" && this.open.ref === m.ref ? { ref: m.ref, tidy: this.capsOf(m.box).write && !this.mailInTrash(m) } : null;
      const refs = deleteTargets(
        { key: e.key, ctrl: e.ctrlKey || e.metaKey || e.altKey || e.shiftKey, target: { tag: t.tagName, type: (t as HTMLInputElement).type, editable: !!t.closest("[contenteditable]") } },
        this.view.kind === "drafts" || this.view.kind === "sent" || this.viewInTrash() ? [] : [...this.checked],
        open,
      );
      if (!refs.length) return;
      e.preventDefault();
      void this.gesture(refs, "trash");
    });
  }

  /** Quitter la page perdrait-il quelque chose ? Une réponse commencée (montrée, ou laissée dans un mail), un envoi en
   *  route (une réponse, un de ses brouillons), une fenêtre d'écriture. Une réponse partie de son brouillon et pas
   *  retouchée ne perd rien : son brouillon reste. */
  private unsent(): boolean {
    this.captureReply();
    const started = (r: InlineReply) =>
      r.sending || r.files.length > 0 || Object.values(r.typed).some((t) => t.trim())
      || (r.fromDraft ? this.drafts.find((d) => d.id === r.fromDraft)?.body !== r.body : !!r.body.trim());
    return (!!this.reply && started(this.reply)) || [...this.parked.values()].some(started) || this.draftsSending.size > 0 || unsentWriting();
  }

  /** j/k : le mail suivant ou précédent de la liste. */
  private step(delta: number): void {
    const keys = $$<HTMLElement>("[data-mail], [data-draft]", $("[data-liste]", this.body!) ?? this.body!).map((el) =>
      el.dataset.mail !== undefined ? mailHash(el.dataset.mail) : draftHash(el.dataset.draft ?? ""),
    );
    if (!keys.length) return;
    const current = this.rowView().selected;
    const at = keys.findIndex((k) => k === (current.startsWith("brouillon/") ? draftHash(current.slice(10)) : mailHash(current)));
    const next = keys[Math.max(0, Math.min(keys.length - 1, at < 0 ? 0 : at + delta))];
    if (next) this.go(next);
  }

  private act(kind: string, b: HTMLElement): void {
    const m = this.mail;
    switch (kind) {
      case "repondre":
      case "tous":
        if (m && answerable(m)) this.startReply(kind === "tous");
        return;
      case "transferer":
        if (m) this.forward(m);
        return;
      case "preremplir":
        if (m && !m.sent) void this.prefillMail();
        return;
      case "corriger":
        // ADR 0307 : les fautes de ta réponse, sans changer ses mots (le champ tel qu'il est à l'écran à la fin)
        void correctField(() => (this.body ? $<HTMLTextAreaElement>("[data-rd-txt]", this.body) : null),
          b instanceof HTMLButtonElement ? b : null, () => (this.open?.kind === "mail" ? this.open.ref : ""));
        return;
      case "reprendre-brouillon": {
        const d = m ? this.draftFor(m.ref) ?? this.drafts.find((x) => x.id === m.her?.draft) : null;
        if (d) this.takeDraft(d);
        return;
      }
      case "autre-version": {
        const d = m ? this.draftFor(m.ref) : null;
        if (d) void this.decide("reprendre", d);
        return;
      }
      case "cc":
        if (this.reply) {
          this.captureReply();
          this.reply.showCc = true;
          this.paintReader();
          $<HTMLInputElement>('[data-reply] [data-rcpt="cc"] [data-ac]', this.body!)?.focus();
        }
        return;
      case "cci":
        if (this.reply) {
          this.captureReply();
          this.reply.showBcc = true;
          this.paintReader();
          $<HTMLInputElement>('[data-reply] [data-rcpt="bcc"] [data-ac]', this.body!)?.focus();
        }
        return;
      case "vider":
        if (this.reply) {
          this.captureReply();
          Object.assign(this.reply, { body: "", fromDraft: "", sender: "", filled: "", error: "" });
          this.paintReader();
          this.focusReply();
        }
        return;
      case "fermer-rep":
        this.reply = null;
        this.paintReader();
        return;
      case "envoyer":
        void this.sendReply();
        return;
      case "archiver":
        if (m) void this.gesture([m.ref], "archive");
        return;
      case "corbeille":
        if (m && !this.mailInTrash(m)) void this.gesture([m.ref], "trash");
        return;
      case "lu":
        if (m) void this.gesture([m.ref], m.seen ? "unread" : "read");
        return;
      case "suivre":
        if (m) void this.gesture([m.ref], m.flagged ? "unflag" : "flag");
        return;
      case "deplacer":
        if (m) this.moveMenu(b, [m.ref]);
        return;
      default:
        void b;
    }
  }

  private async images(kind: string): Promise<void> {
    const m = this.mail;
    if (!m) return;
    if (kind === "fois") {
      this.imagesOnce.add(m.ref);
      this.paintReader();
      return;
    }
    const shown = kind === "toujours";
    try {
      const done = await showImages(m.ref, shown);
      m.images.shown = shown;
      if (!shown) this.imagesOnce.delete(m.ref);
      this.paintReader();
      toast(done.message || (shown ? tr("Ses images s'afficheront désormais pour cet expéditeur.") : tr("Ses images resteront masquées.")), { ico: "image" });
    } catch (err) {
      toast(errorText(err), { ico: "alert" });
    }
  }

  /** « Relever maintenant » : une relève passe sur toutes les boîtes (le moteur n'en relève pas une à part), une
   *  demande suffit — par la boîte de la vue si tu peux la relever (pas prête, le refus du serveur est la vraie
   *  réponse : la relève ne la touche pas), sinon la première prête que tu peux relever (une boîte qu'on te partage
   *  pour lire est relevée avec les autres). Chaque demande compte dans tes essais (trente par minute,
   *  `protocole-moi.md` § 1). */
  private async poll(): Promise<void> {
    const v = this.view;
    const writable = this.boxes.filter((b) => this.capsOf(b.key).write);
    const viewBox = "box" in v && v.box && this.capsOf(v.box).write ? v.box : "";
    const key = viewBox || ((writable.find((b) => b.ready) ?? writable[0])?.key ?? "");
    if (!key) {
      void this.loadList();
      return;
    }
    try {
      // ce que la relève apporte arrive par le direct (ADR 0308) : rien à relire d'ici
      toast((await pollBox(key)).message || tr("Relève demandée."), { ico: "refresh" });
    } catch (err) {
      toast(errorText(err), { ico: "alert", duration: 4200 });
    }
  }

  /** « Déplacer » (ADR 0200) : les dossiers de leur boîte, un seul geste pour tous ; des mails de plusieurs boîtes ne se
   *  déplacent pas ensemble (chacune a ses dossiers). */
  private moveMenu(anchor: HTMLElement, refs: string[]): void {
    const found = refs.map((ref) => this.rows.find((r) => r.ref === ref) ?? (this.mail?.ref === ref ? this.mail : null));
    const keys = new Set(found.map((r) => r?.box ?? ""));
    const box = keys.size === 1 ? this.boxOf([...keys][0]) : undefined;
    if (!box || !refs.length) {
      toast(tr("Choisis des mails d'une seule boîte : chacune a ses dossiers."), { ico: "alert" });
      return;
    }
    const here = new Set(found.map((r) => r?.folder ?? ""));
    const targets = moveTargets(box, here.size === 1 ? [...here][0] : "");
    if (!targets.length) {
      toast(tr("Cette boîte n'a pas d'autre dossier où les ranger."), { ico: "folder" });
      return;
    }
    const items: MenuItem[] = [
      { header: many(refs.length) ? tr`Déplacer ${refs.length} mails vers` : tr("Déplacer vers") },
      ...targets.map((f): MenuItem => ({ label: f.label || f.name, icon: folderIcon(f), action: () => void this.gesture(refs, "move", false, f.name) })),
    ];
    openMenu(anchor, items, { align: "right" });
  }

  private foldersMenu(anchor: HTMLElement): void {
    const views = this.boxViewList();
    const pick = (v: View) => () => {
      this.reading = false;
      this.paintSplit();
      this.setView(v);
    };
    const items: MenuItem[] = [
      { header: tr("Mika") },
      { label: tr("Ses brouillons"), icon: "pen", action: pick({ kind: "drafts", box: "" }) },
      { label: tr("Réponse attendue"), icon: "reply", action: pick({ kind: "needs_reply" }) },
      { header: tr("Réceptions") },
      { label: tr("Toutes les réceptions"), icon: "inbox", action: pick({ kind: "inbox" }) },
      { label: tr("Suivis"), icon: "star", action: pick({ kind: "flagged" }) },
      { label: tr("Envoyés"), icon: "send", action: pick({ kind: "sent", box: "" }) },
      ...views.map((b): MenuItem => {
        const inbox = inboxOf(b.box);
        return { label: tr`${b.title} · Réception`, icon: b.box.level === "proprietaire" ? "mail" : "lock", action: pick({ kind: "folder", box: b.box.key, folder: inbox?.name ?? "INBOX" }) };
      }),
    ];
    openMenu(anchor, items, { align: "left" });
  }

  // ── La palette ─────────────────────────────────────────────────────

  private searchEntries(): PaletteEntry[] {
    const now = Date.now();
    const boxes = this.boxMap();
    const out: PaletteEntry[] = this.rows.slice(0, 30).map((r) => ({
      group: tr("Mails"),
      title: r.subject || tr("(sans objet)"),
      sub: `${personName(r.from)} · ${boxes.get(r.box)?.title ?? r.box} · ${dayAndClock(r.date, now)}`,
      icon: "mail",
      route: mailHash(r.ref),
    }));
    for (const d of this.drafts.filter((x) => x.state === "attend")) {
      out.push({ group: tr("Ses brouillons"), title: d.subject || tr("(sans objet)"), sub: tr`à ${d.to} · attend ton accord`, icon: "pen", route: draftHash(d.id) });
    }
    return out;
  }
}

