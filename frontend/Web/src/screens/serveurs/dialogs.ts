/**
 * Les fenêtres de Serveurs, celles de la maquette validée (`maquette/ecrans/serveurs.js`, `formMachine`, `genererCle`,
 * `partager`) : déclarer ou modifier une machine (avec ses comptes), générer ou importer une clé SSH, partager une
 * machine ; et celles que la maquette laissait à un toast : un compte, une procédure, son heure, une commande sensible.
 *
 * Aucun secret n'y passe, sauf la clé privée qu'on importe : tapée ou collée ici, elle part dans le corps d'une seule
 * requête (en https ou sur le réseau local), puis la fenêtre efface ce qu'elle a tenu. Une clé générée ne quitte jamais
 * le serveur ; on n'en voit que la clé publique.
 */
import { tr } from "../../lang/tr";
import {
  addSensitive,
  createAccount,
  createMachine,
  createProcedure,
  deleteAccount,
  editAccount,
  editMachine,
  editProcedure,
  SERVER_LIMITS,
  setMachineLevel,
  setProcedureHour,
  shareMachine,
  type Machine,
  type MachineDetail,
  type Procedure,
  type Relay,
  type ServerAccount,
  type ServerLevel,
  type ServerShareLevel,
} from "../../api/servers";
import { ApiError } from "../../api/moi";
import { fetchPeople, type Person } from "../../api/shares";
import { fetchEntries, generateSshKey, importSshKey, type SshKeyKind, type VaultEntry } from "../../api/vault";
import { $, $$, h, on } from "../../shell/dom";
import { closeModal, openModal, toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { copyText, failureText, newNonce, personAvatar } from "../../shared/kit";
import { sshTypeWords } from "../coffre/view";
import { relayOptions } from "./view";
import { bindEntryPicker, entryField, hasLogin, refreshEntryFields } from "./pick";
import { authorizedKeysLine, dailyWords, LEVELS, levelOf, readDaily, relayOf, relayRoute, routesToSave, stepsOf, tagsOf } from "./words";

// ── Les petites pièces ───────────────────────────────────────────────

/** Les pages d'une vue du coffre, jusqu'à la dernière (un coffre importé dépasse vite une page) ; en échec, rien. */
async function allEntries(view: "tout" | "recus"): Promise<VaultEntry[]> {
  const out: VaultEntry[] = [];
  try {
    for (let offset = 0, pages = 0; pages < 25; pages++) {
      const page = await fetchEntries({ view, offset, limit: 200 });
      out.push(...page.items);
      if (!page.more || !page.items.length) break;
      offset += page.items.length;
    }
  } catch {
    // le coffre ne se lit pas : la liste le dit vide, le serveur refuse ensuite l'entrée qu'on ne voit pas
  }
  return out;
}

/** Les entrées du coffre dont un compte peut se servir : un identifiant, une clé d'API, une clé SSH — les tiennes et
 *  celles qu'on te partage (une carte qu'on te tend ne sert pas). */
export async function accountEntries(): Promise<VaultEntry[]> {
  const [mine, received] = await Promise.all([allEntries("tout"), allEntries("recus")]);
  const out = new Map<number, VaultEntry>();
  for (const e of [...mine, ...received]) {
    if (e.access === "carte" || !["login", "cle", "ssh"].includes(e.kind)) continue;
    if (!out.has(e.id)) out.set(e.id, e);
  }
  return [...out.values()].sort((a, b) => a.name.localeCompare(b.name, "fr"));
}

/** Ce qui manque à une entrée choisie pour faire un compte (ADR 0342 : son identifiant est celui du coffre) ; vide :
 *  rien, ou une entrée qu'on ne voit pas (le serveur en juge). */
function loginMissing(entries: readonly VaultEntry[] | null, entry: number): string {
  const e = entries?.find((x) => x.id === entry);
  return e && !hasLogin(e) ? tr`« ${e.name} » n'a pas d'identifiant : ajoute-le dans le coffre, le compte le prend là.` : "";
}

function showError(el: HTMLElement, err: unknown): void {
  const box = $<HTMLElement>("[data-sv-err]", el);
  if (!box) return;
  box.textContent = typeof err === "string" ? err : failureText(err);
  box.hidden = false;
}

function busy(el: HTMLElement, on: boolean): void {
  for (const b of $$<HTMLButtonElement>("[data-sv-f-ok], [data-sv-g-ok]", el)) b.disabled = on;
}

/** Une adresse privée ou locale (IPv4, IPv6, `localhost`, `.local`) : ce que le serveur ne joint par sa route que
 *  pour un opérateur, sauf réglage contraire. */
export function looksLocal(host: string): boolean {
  const x = host.trim().toLowerCase().replace(/^\[|\]$/g, "");
  if (!x) return false;
  if (x === "localhost" || x.endsWith(".local") || x.endsWith(".lan") || x.endsWith(".home")) return true;
  const v4 = /^(\d{1,3})\.(\d{1,3})\.\d{1,3}\.\d{1,3}$/.exec(x);
  if (v4) {
    const a = Number(v4[1]);
    const b = Number(v4[2]);
    return a === 10 || a === 127 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31) || (a === 169 && b === 254) || (a === 100 && b >= 64 && b <= 127);
  }
  return x === "::1" || x.startsWith("fe80:") || x.startsWith("fc") || x.startsWith("fd");
}

/** Ce qu'une note du formulaire dit d'une adresse locale, selon le réglage du serveur et qui la déclare. */
export function localNote(host: string, operator: boolean, mode: string): string {
  if (!looksLocal(host)) return "";
  if (mode === "ferme") return tr("Une adresse locale par la route « serveur » est fermée à tous sur ce serveur : passe par un rebond.");
  if (operator) return tr("Une adresse locale (192.168…, 10…) par la route « serveur » est réservée aux opérateurs : tu l'es.");
  if (mode === "tous") return tr("Une adresse locale par la route « serveur » est ouverte à tous les comptes sur ce serveur (le serveur lui-même excepté).");
  return tr("Une adresse locale (192.168…, 10…) par la route « serveur » est réservée aux opérateurs : un opérateur peut l'ouvrir, sinon passe par un rebond.");
}

// ── Déclarer ou modifier une machine ─────────────────────────────────

interface AccountRow {
  id: number;
  /** Ce que le serveur dit de son identifiant (celui de l'entrée, ADR 0342) : montré seulement. */
  user: string;
  entry: number;
  people_only: boolean;
  note: string;
}

export interface MachineFormOptions {
  /** La machine à modifier ; absente : en déclarer une. */
  machine?: MachineDetail;
  /** Tes machines, pour le rebond. */
  owned: readonly Machine[];
  /** Tes relais (ADR 0392), à choisir comme route ; vide : la ligne n'apparaît pas. */
  relays: readonly Relay[];
  operator: boolean;
  /** Le réglage du réseau local (Paramètres › Serveurs, réglé dans la console). */
  localMode: string;
  /** Faux : en http hors du réseau local (pas de phrase de passe à la clé générée). */
  secure?: boolean;
  done: (id: number) => void;
}

interface MachineDraft {
  name: string;
  key: string;
  host: string;
  port: string;
  purpose: string;
  tags: string[];
  accounts: AccountRow[];
  server: boolean;
  jump: boolean;
  jumpTo: number;
  relay: boolean;
  relayTo: number;
  level: ServerLevel;
}

function draftOf(m: MachineDetail | undefined): MachineDraft {
  const jump = m?.routes.find((r) => r.kind === "rebond");
  const relay = relayOf(m);
  return {
    name: m?.name ?? "", key: m?.key ?? "", host: m?.host ?? "", port: String(m?.port ?? 22), purpose: m?.purpose ?? "", tags: [...(m?.tags ?? [])],
    accounts: m ? m.accounts.map((a) => ({ id: a.id, user: a.user, entry: a.entry.id, people_only: a.people_only, note: a.note })) : [{ id: 0, user: "", entry: 0, people_only: false, note: "" }],
    server: m ? m.routes.some((r) => r.kind === "serveur") : true, jump: !!jump, jumpTo: jump?.via?.id ?? 0, relay: !!relay, relayTo: relay?.via?.id ?? 0, level: m?.level ?? "connait",
  };
}

export function openMachineForm(opts: MachineFormOptions, keep?: { draft: MachineDraft; entries: VaultEntry[] }): void {
  const m = opts.machine;
  const d = keep?.draft ?? draftOf(m);
  let entries: VaultEntry[] | null = keep?.entries ?? null;
  const jumps = m ? m.jumps : opts.owned.filter((x) => x.mine).map((x) => ({ id: x.id, name: x.name }));
  // le relais qu'elle a, absent de la liste (elle vient d'ailleurs) : on ne le montre pas, il reste (`routesToSave`)
  const relays = opts.relays.length && (!relayOf(m) || opts.relays.some((r) => r.id === relayOf(m)?.via?.id)) ? opts.relays : [];
  // Son adresse, son port, ses routes et « réservé aux personnes » d'un compte existant : à son propriétaire seul
  // (ADR 0331 : ses secrets ne partent que vers l'hôte qu'il a confirmé).
  const fixed = m && !m.can.address ? " disabled" : "";
  const pinned = (a: AccountRow) => (m && a.id && !m.can.people_only ? " disabled" : "");
  const levelSays = (code: string) => levelOf(code).says;
  const accountRow = (a: AccountRow, i: number) => `<div class="sv-f-cpt" data-row="${i}">${entryField(entries ?? [], a.entry, 'data-a="entry"', a.user)}
      <label class="row small" title="${pinned(a) ? tr("Seul son propriétaire le change") : tr("Mika ne s'en sert jamais")}"><span class="switch"><input type="checkbox" data-a="people_only"${a.people_only ? " checked" : ""}${pinned(a)}><i></i></span>${tr`réservé aux personnes`}</label>
      <button class="btn xs icon ghost" type="button" data-a-drop title="${tr`Retirer`}" aria-label="${tr`Retirer ce compte`}">${ico("x", "xs")}</button></div>`;
  const el = openModal({
    title: m ? tr`Modifier « ${m.name} »` : tr("Déclarer une machine"),
    size: "wide",
    body: `<div class="cf-form sv-form"><div class="sv-form-grid">
      <div class="sv-form-col">
        <label class="field"><span>${tr`Nom`}</span><input data-f="name" value="${h(d.name)}" placeholder="${tr`Le NAS, le VPS du site…`}" maxlength="${SERVER_LIMITS.name}"></label>
        <label class="field"><span>${tr`Clé pour le code`} <small class="muted">· ${tr`courte, sans espace : Mika et les apps la nomment ainsi`}</small></span><input class="mono" data-f="key" value="${h(d.key)}" placeholder="${tr`prod, nas`}" maxlength="40" autocomplete="off" spellcheck="false"></label>
        <div class="sv-form-adr"><label class="field"><span>${tr`Adresse`}</span><input class="mono" data-f="host" value="${h(d.host)}" placeholder="${tr`vps.exemple.net ou 192.168.1.20`}" maxlength="${SERVER_LIMITS.host}" autocomplete="off" spellcheck="false"${fixed}></label><label class="field"><span>${tr`Port`}</span><input class="mono" data-f="port" value="${h(d.port)}" inputmode="numeric" maxlength="5"${fixed}></label></div>
        ${fixed ? `<p class="small muted sv-form-note">${ico("lock", "xs")}<span>${tr`Son adresse, son port et ses routes, seul ${h(m!.owner.name)} les change : ses secrets ne partent que vers l'hôte qu'il a confirmé.`}</span></p>` : ""}
        <p class="small muted sv-form-note" data-f-local hidden>${ico("info", "xs")}<span></span></p>
        <label class="field"><span>${tr`À quoi elle sert`} <small class="muted">· ${tr`ce que Mika en lit, ${SERVER_LIMITS.purpose} caractères`}</small></span><textarea rows="3" data-f="purpose" maxlength="${SERVER_LIMITS.purpose}" placeholder="${tr`Héberge le site ; ne jamais toucher à /srv/photos…`}">${h(d.purpose)}</textarea></label>
        <div class="field"><span>${tr`Étiquettes`}</span><div class="sv-tags-in" data-f-tags></div></div>
      </div>
      <div class="sv-form-col">
        <div class="field"><span>${tr`Comptes`} <small class="muted">· ${tr`une entrée du coffre chacun : son identifiant et son secret`}</small></span>
          <div class="sv-f-comptes"><div data-f-accounts></div>
          <div class="row"><button class="btn xs" type="button" data-f-account>${ico("plus", "xs")}${tr`Un compte`}</button><button class="btn xs" type="button" data-f-generate>${ico("key", "xs")}${tr`Générer une clé SSH`}</button></div></div></div>
        <div class="field"><span>${tr`Routes permises`}</span>
          <label class="row small"><input type="checkbox" data-f="server"${d.server ? " checked" : ""}${fixed}> ${tr`Par le serveur de Mika`}</label>
          ${jumps.length ? `<label class="row small"><input type="checkbox" data-f="jump"${d.jump ? " checked" : ""}${fixed}> ${tr`Rebond par`} <select class="sm-select" data-f="jumpTo"${fixed}>${jumps.filter((x) => x.id !== m?.id).map((x) => `<option value="${x.id}"${x.id === d.jumpTo ? " selected" : ""}>${h(x.name)}</option>`).join("")}</select></label>` : ""}
          ${relays.length ? `<label class="row small"><input type="checkbox" data-f="relay"${d.relay ? " checked" : ""}${fixed}> ${tr`Par le relais`} <select class="sm-select" data-f="relayTo"${fixed}>${relayOptions(relays, d.relayTo)}</select></label>` : ""}</div>
        ${!m || m.can.level ? `<div class="cf-form-mika"><b class="small">${ico("sparkle", "xs")}${tr`Ce que Mika peut y faire`}</b>
          <div class="seg mika" data-seg="sv-f-mika" role="group">${LEVELS.map((l) => `<button type="button" data-v="${l.code}" aria-pressed="${l.code === d.level}">${ico(l.icon, "xs")}${h(l.label)}</button>`).join("")}</div>
          <p class="small" data-sv-f-explain>${h(levelSays(d.level))}</p></div>` : ""}
      </div></div>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="small muted grow">${m ? tr("Changer un compte ou une route vaut pour les prochaines connexions.") : tr("La clé d'hôte se confirme à la première connexion.")}</span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-f-ok>${m ? tr("Enregistrer") : tr("Déclarer")}</button>`,
  });
  const scrim = el.parentElement!;
  const q = <T extends HTMLElement = HTMLInputElement>(sel: string) => el.querySelector<T>(sel);
  const read = (): MachineDraft => {
    readAccounts();
    return {
      ...d,
      name: q('[data-f="name"]')!.value, key: q('[data-f="key"]')!.value, host: q('[data-f="host"]')!.value, port: q('[data-f="port"]')!.value,
      purpose: q<HTMLTextAreaElement>('[data-f="purpose"]')!.value,
      server: q('[data-f="server"]')!.checked, jump: !!q('[data-f="jump"]')?.checked, jumpTo: Number(q<HTMLSelectElement>('[data-f="jumpTo"]')?.value ?? 0),
      relay: !!q('[data-f="relay"]')?.checked, relayTo: Number(q<HTMLSelectElement>('[data-f="relayTo"]')?.value ?? 0),
    };
  };
  const readAccounts = () => {
    for (const row of $$<HTMLElement>("[data-row]", el)) {
      const a = d.accounts[Number(row.dataset.row)];
      if (!a) continue;
      a.entry = Number(row.querySelector<HTMLInputElement>('[data-a="entry"]')!.value);
      a.people_only = row.querySelector<HTMLInputElement>('[data-a="people_only"]')!.checked;
    }
  };
  const paintAccounts = () => {
    const box = q<HTMLElement>("[data-f-accounts]")!;
    box.innerHTML = d.accounts.length ? d.accounts.map(accountRow).join("") : `<p class="small muted">${tr`Aucun compte : ajoute celui avec lequel le serveur s'y connecte.`}</p>`;
  };
  const paintTags = () => {
    const box = q<HTMLElement>("[data-f-tags]")!;
    const input = box.querySelector<HTMLInputElement>("input");
    const typed = input?.value ?? "";
    box.innerHTML = `${d.tags.map((t, i) => `<span class="chip">${h(t)}<button type="button" data-tag-drop="${i}" title="${tr`Retirer`}">${ico("x", "xs")}</button></span>`).join("")}<input placeholder="${tr`prod, maison…`}" data-f-tag value="${h(typed)}" maxlength="40">`;
  };
  const paintLocal = () => {
    const note = q<HTMLElement>("[data-f-local]")!;
    const text = localNote(q('[data-f="host"]')!.value, opts.operator, opts.localMode);
    note.hidden = !text;
    note.querySelector("span")!.textContent = text;
  };
  paintAccounts();
  paintTags();
  paintLocal();
  bindEntryPicker(el, {
    entries: () => entries,
    near: () => ({ host: q('[data-f="host"]')!.value, name: q('[data-f="name"]')!.value }),
    picked: (field, e) => {
      const a = d.accounts[Number(field.closest<HTMLElement>("[data-row]")?.dataset.row)];
      if (a) a.user = e.login.trim();
    },
  });
  if (!keep) {
    void accountEntries().then((got) => {
      entries = got;
      refreshEntryFields(el, got);
    });
  }
  const addTag = (raw: string) => {
    for (const t of tagsOf(raw)) if (!d.tags.includes(t) && d.tags.length < 12) d.tags.push(t);
    const input = q<HTMLInputElement>("[data-f-tag]");
    if (input) input.value = "";
    paintTags();
    q<HTMLInputElement>("[data-f-tag]")?.focus();
  };
  el.addEventListener("keydown", (e) => {
    const t = e.target as HTMLInputElement;
    if (!t.matches("[data-f-tag]")) return;
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      if (t.value.trim()) addTag(t.value);
    } else if (e.key === "Backspace" && !t.value && d.tags.length) {
      d.tags.pop();
      paintTags();
      q<HTMLInputElement>("[data-f-tag]")?.focus();
    }
  });
  el.addEventListener("focusout", (e) => {
    const t = e.target as HTMLInputElement;
    if (t.matches("[data-f-tag]") && t.value.trim()) addTag(t.value);
  });
  el.addEventListener("input", (e) => {
    if ((e.target as HTMLElement).matches('[data-f="host"]')) paintLocal();
  });
  // choisir un relais, c'est vouloir passer par lui
  q<HTMLSelectElement>('[data-f="relayTo"]')?.addEventListener("change", () => {
    q('[data-f="relay"]')!.checked = true;
  });
  el.addEventListener("mika:seg", (ev) => {
    const det = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (det.name !== "sv-f-mika") return;
    d.level = det.value as ServerLevel;
    const p = q<HTMLElement>("[data-sv-f-explain]");
    if (p) p.textContent = levelSays(det.value);
  });
  on(scrim, "[data-tag-drop]", "click", (_e, b) => {
    d.tags.splice(Number(b.dataset.tagDrop), 1);
    paintTags();
  });
  on(scrim, "[data-f-account]", "click", () => {
    readAccounts();
    d.accounts.push({ id: 0, user: "", entry: 0, people_only: false, note: "" });
    paintAccounts();
    $$<HTMLButtonElement>("[data-pick-open]", el).pop()?.click();  // l'entrée d'abord : elle dit tout le compte
  });
  on(scrim, "[data-a-drop]", "click", (_e, b) => {
    readAccounts();
    const i = Number(b.closest<HTMLElement>("[data-row]")?.dataset.row);
    d.accounts.splice(i, 1);
    paintAccounts();
  });
  on(scrim, "[data-f-generate]", "click", () => {
    const draft = read();
    openGenerateKey({
      secure: opts.secure,
      needsLogin: true,
      then: (entry) => {
        const list = [...(entries ?? []).filter((e) => e.id !== entry.id), entry].sort((a, b) => a.name.localeCompare(b.name, "fr"));
        const empty = draft.accounts.find((a) => !a.entry);
        if (empty) Object.assign(empty, { entry: entry.id, user: entry.login });
        else draft.accounts.push({ id: 0, user: entry.login, entry: entry.id, people_only: false, note: "" });
        openMachineForm(opts, { draft, entries: list });
      },
    });
  });
  on(scrim, "[data-sv-f-ok]", "click", () => void submit());

  async function submit(): Promise<void> {
    const x = read();
    const port = Number(x.port.trim() || "22");
    if (!x.name.trim()) return showError(el, tr("Donne-lui un nom."));
    if (!x.host.trim()) return showError(el, tr("Son adresse manque."));
    if (!Number.isInteger(port) || port < 1 || port > 65535) return showError(el, tr("Le port est un nombre de 1 à 65535."));
    const routes = routesToSave(m, [...(x.server ? ["serveur"] : []), ...(x.jump && x.jumpTo ? [`rebond:${x.jumpTo}`] : []), ...(x.relay && x.relayTo ? [relayRoute(x.relayTo)] : [])], relays.length > 0);
    if (!routes.length) return showError(el, tr("Choisis au moins une route."));
    const rows = x.accounts.filter((a) => a.entry);
    const missing = rows.map((a) => loginMissing(entries, a.entry)).find(Boolean);
    if (missing) return showError(el, missing);
    busy(el, true);
    try {
      let id: number;
      if (!m) {
        const got = await createMachine({ name: x.name.trim(), key: x.key.trim(), host: x.host.trim(), port, purpose: x.purpose.trim(), tags: x.tags, routes, level: x.level }, newNonce());
        id = got.machine.id;
        for (const a of rows) await createAccount(id, { entry: a.entry, people_only: a.people_only }, newNonce());
        toast(tr("Machine déclarée : connecte-toi pour confirmer sa clé d'hôte"), { ico: "server" });
      } else {
        id = m.id;
        const change: Parameters<typeof editMachine>[1] = {};
        if (x.name.trim() !== m.name) change.name = x.name.trim();
        if (x.key.trim() && x.key.trim() !== m.key) change.key = x.key.trim();
        if (m.can.address && x.host.trim() !== m.host) change.host = x.host.trim();
        if (m.can.address && port !== m.port) change.port = port;
        if (x.purpose.trim() !== m.purpose) change.purpose = x.purpose.trim();
        if (x.tags.join("\n") !== m.tags.join("\n")) change.tags = x.tags;
        if (m.can.address && routes.join(" ") !== m.routes.map((r) => r.route).join(" ")) change.routes = routes;
        if (Object.keys(change).length) await editMachine(id, change);
        if (m.can.level && x.level !== m.level) await setMachineLevel(id, x.level);
        if (m.can.accounts) {
          for (const old of m.accounts) if (!rows.some((a) => a.id === old.id)) await deleteAccount(id, old.id);
          for (const a of rows) {
            const old = m.accounts.find((y) => y.id === a.id);
            if (!old) await createAccount(id, { entry: a.entry, people_only: a.people_only }, newNonce());
            else if (old.entry.id !== a.entry || (m.can.people_only && old.people_only !== a.people_only)) {
              await editAccount(id, old.id, { ...(old.entry.id !== a.entry ? { entry: a.entry } : {}), ...(m.can.people_only ? { people_only: a.people_only } : {}) });
            }
          }
        }
        toast(tr`« ${x.name.trim()} » enregistrée`, { ico: "server" });
      }
      closeModal(el);
      opts.done(id);
    } catch (err) {
      busy(el, false);
      showError(el, err);
    }
  }
}

// ── Un compte ────────────────────────────────────────────────────────

export function openAccountForm(m: MachineDetail, account: ServerAccount | null, done: () => void): void {
  let entries: VaultEntry[] | null = null;
  const a = account;
  const el = openModal({
    title: a ? tr`Le compte « ${a.user} »` : tr`Un compte sur « ${m.name} »`,
    size: "narrow",
    body: `<div class="cf-form"><div class="field"><span>${tr`Son entrée du coffre`} <small class="muted">· ${tr`la tienne, ou qu'on te partage`}</small></span>${entryField([], a?.entry.id ?? 0, 'data-f="entry"', a?.user ?? "")}
        <small class="muted">${tr`Son identifiant et sa façon de se connecter (mot de passe, clé SSH) sont ceux de l'entrée : changés dans le coffre, le compte suit.`}</small></div>
      <label class="row small" title="${a && !m.can.people_only ? tr`Seul ${h(m.owner.name)} le change` : tr("Mika ne s'en sert jamais")}"><span class="switch"><input type="checkbox" data-f="people_only"${a?.people_only ? " checked" : ""}${a && !m.can.people_only ? " disabled" : ""}><i></i></span>${tr`Réservé aux personnes : Mika ne s'en sert jamais`}</label>
      <label class="field"><span>${tr`Une note`} <small class="muted">· ${tr`facultative`}</small></span><input data-f="note" value="${h(a?.note ?? "")}" maxlength="${SERVER_LIMITS.note}" placeholder="${tr`sudo limité aux services…`}"></label>
      <p class="small muted">${ico("lock", "xs")}${tr`Le serveur s'authentifie avec ce secret ; personne ne le tape, et le navigateur ne le reçoit jamais.`}</p>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-f-ok>${a ? tr("Enregistrer") : tr("Ajouter")}</button>`,
  });
  const q = <T extends HTMLElement = HTMLInputElement>(sel: string) => el.querySelector<T>(sel);
  bindEntryPicker(el, {
    entries: () => entries,
    near: () => ({ host: m.host, name: m.name }),
  });
  void accountEntries().then((got) => {
    entries = got;
    refreshEntryFields(el, got);
  });
  on(el.parentElement!, "[data-sv-f-ok]", "click", () => void (async () => {
    const entry = Number(q('[data-f="entry"]')!.value);
    const people_only = q('[data-f="people_only"]')!.checked;
    const note = q('[data-f="note"]')!.value.trim();
    if (!entry) return showError(el, tr("Choisis son entrée du coffre."));
    const missing = loginMissing(entries, entry);
    if (missing) return showError(el, missing);
    busy(el, true);
    try {
      if (a) await editAccount(m.id, a.id, { ...(entry !== a.entry.id ? { entry } : {}), note, ...(m.can.people_only ? { people_only } : {}) });
      else await createAccount(m.id, { entry, people_only, note }, newNonce());
      toast(a ? tr("Compte enregistré") : tr("Compte ajouté"), { ico: "user" });
      closeModal(el);
      done();
    } catch (err) {
      busy(el, false);
      showError(el, err);
    }
  })());
}

// ── Générer ou importer une clé SSH ──────────────────────────────────

export interface KeyOptions {
  /** Le compte qui s'en servira (son nom dans le coffre, son commentaire). */
  login?: string;
  /** Pour un compte de machine : son identifiant est requis (le compte le prend dans le coffre, ADR 0342). */
  needsLogin?: boolean;
  /** Après « Fini » (la clé rangée) : la fenêtre d'avant, rouverte. */
  then?: (entry: VaultEntry) => void;
  /** La clé rangée : relire ce qui la montre. */
  done?: () => void;
  /** Faux : en http hors du réseau local, rien de secret ne part (pas d'import, pas de phrase de passe). */
  secure?: boolean;
}

/** Ce que dit l'écran au lieu d'envoyer une clé privée ou une phrase de passe en clair (ADR 0329). */
export const KEY_INSECURE_SAID = tr("Connexion non chiffrée : une clé privée ou une phrase de passe ne part pas d'ici. "
  + "Ouvre ton serveur par son adresse en https, ou depuis ton réseau local.");

/** La seconde étape, commune : la clé est dans le coffre, voici sa clé publique et comment la poser. */
function keyReady(entry: VaultEntry, opts: KeyOptions, title: string): void {
  const k = entry.ssh;
  const pub = k?.public_key ?? "";
  const line = authorizedKeysLine(pub);
  const el = openModal({
    title,
    size: "narrow",
    body: `<div class="cf-form"><div class="sv-gen-ok">${ico("check-circle", "lg")}<div><b>${tr`« ${h(entry.name)} » est dans ton coffre`}</b><small>${h(k ? sshTypeWords(k.type) : "")} · ${h(k?.fingerprint ?? "")}</small></div></div>
      <div class="field"><span>${tr`Sa clé publique, à poser sur la machine`}</span><pre class="sv-code sv-pub">${h(pub)}</pre>
        <div class="row"><button class="btn sm" type="button" data-sv-g-copy="pub">${ico("copy", "sm")}${tr`Copier la clé publique`}</button></div></div>
      <div class="field"><span>${tr`Pour la poser, sur la machine, avec le compte voulu`}</span><pre class="sv-code sv-pub"><span class="st-d">$ </span>${h(line)}</pre>
        <div class="row"><button class="btn sm" type="button" data-sv-g-copy="line">${ico("copy", "sm")}${tr`Copier la commande`}</button></div></div></div>`,
    foot: `<a class="btn" href="#coffre/tout/${entry.id}" data-close>${ico("key", "sm")}${tr`Dans le coffre`}</a><span class="grow"></span><button class="btn primary" type="button" data-sv-g-done>${opts.then ? tr("Revenir à la machine") : tr("Fini")}</button>`,
  });
  on(el.parentElement!, "[data-sv-g-copy]", "click", (_e, b) => void (async () => {
    const what = b.dataset.svGCopy === "pub";
    const ok = await copyText(what ? pub : line);
    toast(ok ? tr`Copié : ${what ? tr("la clé publique") : tr("la commande")}` : tr("Le navigateur n'a pas permis de copier."), { ico: ok ? "copy" : "alert" });
  })());
  on(el.parentElement!, "[data-sv-g-done]", "click", () => {
    closeModal(el);
    opts.then?.(entry);
  });
}

export function openGenerateKey(opts: KeyOptions = {}): void {
  const el = openModal({
    title: tr("Générer une clé SSH"),
    size: "narrow",
    body: `<div class="cf-form"><label class="field"><span>${tr`Son nom dans le coffre`}</span><input data-f="name" value="" placeholder="${tr`NAS · mika`}" maxlength="120"></label>
      <label class="field"><span>${tr`Son identifiant sur la machine`} <small class="muted">· ${tr`${opts.needsLogin ? tr("le compte le prend ici") : tr("le compte qui s'en sert le prend ici")} ; root la rend invisible à Mika`}</small></span><input class="mono" data-f="login" value="${h(opts.login ?? "")}" maxlength="64" autocomplete="off" spellcheck="false" placeholder="${tr`deploy, pi…`}"></label>
      <div class="field"><span>${tr`Sorte`}</span><div class="seg" data-seg="sv-g-type" role="group"><button type="button" data-v="ed25519" aria-pressed="true">${tr`Ed25519`}</button><button type="button" data-v="rsa" aria-pressed="false">${tr`RSA 4096`}</button></div><small class="muted">${tr`Ed25519, sauf pour une très vieille machine.`}</small></div>
      <div class="field"><label class="row small"><span class="switch"><input type="checkbox" data-f="with_passphrase"${opts.secure === false ? " disabled" : ""}><i></i></span>${tr`Une phrase de passe en plus`}</label><small class="muted">${opts.secure === false ? h(KEY_INSECURE_SAID) : tr("Rarement utile : la clé ne quitte jamais le serveur. Elle serait gardée avec la clé, dans le coffre.")}</small>
        <input type="password" data-f="passphrase" autocomplete="new-password" spellcheck="false" maxlength="1024" placeholder="${tr`Sa phrase de passe`}" hidden></div>
      <p class="small muted">${ico("lock", "xs")}${tr`Générée sur le serveur et rangée dans ton coffre (catégorie « Serveurs »). La clé privée n'en sort jamais : ni ton navigateur ni Mika ne la voient.`}</p>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-g-ok>${tr`Générer`}</button>`,
  });
  const nonce = newNonce();
  let kind: SshKeyKind = "ed25519";
  const withPass = el.querySelector<HTMLInputElement>('[data-f="with_passphrase"]')!;
  const pass = el.querySelector<HTMLInputElement>('[data-f="passphrase"]')!;
  el.addEventListener("mika:seg", (ev) => {
    const det = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (det.name === "sv-g-type") kind = det.value as SshKeyKind;
  });
  withPass.addEventListener("change", () => {
    pass.hidden = !withPass.checked;
    if (withPass.checked) pass.focus();
    else pass.value = "";
  });
  // fermée sans générer : la phrase de passe tapée ne reste pas dans la page
  const scrim = el.parentElement!;
  const watch = new MutationObserver(() => {
    if (!scrim.isConnected) {
      pass.value = "";
      watch.disconnect();
    }
  });
  if (scrim.parentElement) watch.observe(scrim.parentElement, { childList: true });
  on(scrim, "[data-sv-g-ok]", "click", () => void (async () => {
    const name = el.querySelector<HTMLInputElement>('[data-f="name"]')!.value.trim();
    const login = el.querySelector<HTMLInputElement>('[data-f="login"]')!.value.trim();
    const passphrase = withPass.checked && opts.secure !== false ? pass.value : "";
    if (!name) return showError(el, tr("Donne-lui un nom."));
    if (opts.needsLogin && !login) return showError(el, tr("Donne son identifiant sur la machine : le compte le prend dans le coffre."));
    if (/\s/.test(login)) return showError(el, tr("Un identifiant est un seul mot, sans espace."));
    if (withPass.checked && !passphrase) return showError(el, tr("Tape sa phrase de passe, ou décoche-la."));
    busy(el, true);
    try {
      const got = await generateSshKey({ name, kind, ...(passphrase ? { passphrase } : {}), ...(login ? { login, comment: tr`${login} (serveur de Mika)` } : {}) }, nonce);
      pass.value = "";
      opts.done?.();
      keyReady(got.entry, opts, tr("Générer une clé SSH"));
    } catch (err) {
      busy(el, false);
      showError(el, err);
    }
  })());
}

export function openImportKey(opts: KeyOptions = {}): void {
  if (opts.secure === false) {
    toast(KEY_INSECURE_SAID, { ico: "lock", duration: 6000 });
    return;
  }
  const el = openModal({
    title: tr("Importer une clé SSH"),
    size: "narrow",
    body: `<div class="cf-form"><label class="field"><span>${tr`Son nom dans le coffre`}</span><input data-f="name" value="" placeholder="${tr`VPS · deploy`}" maxlength="120"></label>
      <label class="field"><span>${tr`La clé privée`} <small class="muted">· ${tr`le texte de son fichier (id_ed25519…)`}</small></span><textarea class="mono" rows="6" data-f="private" spellcheck="false" autocomplete="off" placeholder="-----BEGIN OPENSSH PRIVATE KEY-----"></textarea></label>
      <div class="row"><button class="btn sm" type="button" data-f-file>${ico("upload", "sm")}${tr`Choisir le fichier`}</button><input type="file" data-f-file-in hidden><small class="muted">${tr`lu dans cette page, jamais envoyé ailleurs`}</small></div>
      <label class="field"><span>${tr`Sa phrase de passe`} <small class="muted">· ${tr`s'il en faut une`}</small></span><input type="password" data-f="passphrase" autocomplete="new-password" spellcheck="false"></label>
      <label class="field"><span>${tr`Son identifiant sur la machine`} <small class="muted">· ${tr`le compte qui s'en sert le prend ici ; root la rend invisible à Mika`}</small></span><input class="mono" data-f="login" value="${h(opts.login ?? "")}" maxlength="64" autocomplete="off" spellcheck="false"></label>
      <p class="small muted">${ico("lock", "xs")}${tr`Rangée dans ton coffre (catégorie « Serveurs »), scellée avec sa phrase de passe, puis effacée de cette page. Elle n'en ressort jamais vers ton navigateur ni vers Mika. Ed25519, RSA (2048 bits au moins) ou ECDSA.`}</p>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-g-ok>${tr`Importer`}</button>`,
  });
  const nonce = newNonce();
  const area = el.querySelector<HTMLTextAreaElement>('[data-f="private"]')!;
  const pass = el.querySelector<HTMLInputElement>('[data-f="passphrase"]')!;
  const fileIn = el.querySelector<HTMLInputElement>("[data-f-file-in]")!;
  on(el.parentElement!, "[data-f-file]", "click", () => fileIn.click());
  fileIn.addEventListener("change", () => void (async () => {
    const f = fileIn.files?.[0];
    fileIn.value = "";
    if (!f) return;
    if (f.size > 64_000) return showError(el, tr("Ce fichier est trop gros pour une clé privée."));
    area.value = (await f.text()).trim();
  })());
  const wipe = () => {
    area.value = "";
    pass.value = "";
  };
  // fermée sans importer : rien de ce qu'elle tenait ne reste dans la page
  const scrim = el.parentElement!;
  const watch = new MutationObserver(() => {
    if (!scrim.isConnected) {
      watch.disconnect();
      wipe();
    }
  });
  if (scrim.parentElement) watch.observe(scrim.parentElement, { childList: true });
  on(scrim, "[data-sv-g-ok]", "click", () => void (async () => {
    const name = el.querySelector<HTMLInputElement>('[data-f="name"]')!.value.trim();
    const login = el.querySelector<HTMLInputElement>('[data-f="login"]')!.value.trim();
    if (!name) return showError(el, tr("Donne-lui un nom."));
    if (!area.value.trim()) return showError(el, tr("Colle le texte de la clé privée, ou choisis son fichier."));
    busy(el, true);
    try {
      const got = await importSshKey({ name, private_key: area.value, ...(pass.value ? { passphrase: pass.value } : {}), ...(login ? { login } : {}) }, nonce);
      wipe();
      opts.done?.();
      keyReady(got.entry, opts, tr("Importer une clé SSH"));
    } catch (err) {
      busy(el, false);
      if (err instanceof ApiError && err.status === 403) showError(el, tr("Refusée : cette connexion n'est pas chiffrée (https, ou le réseau local). Si la clé a traversé Internet en clair, tiens-la pour exposée : génères-en une autre."));
      else showError(el, err);
    }
  })());
}

// ── Partager ─────────────────────────────────────────────────────────

export function openShare(m: MachineDetail, done: () => void): void {
  let people: Person[] = [];
  let level: ServerShareLevel = "connecter";
  const accounts = m.accounts;
  const el = openModal({
    title: tr`Partager « ${m.name} »`,
    size: "narrow",
    body: `<div class="cf-form"><div class="field"><span>${tr`Avec`}</span><div class="cf-qui-choix" data-f-people><p class="small muted">${tr`Chargement…`}</p></div><small class="muted">${tr`Seulement les personnes qui ont un compte.`}</small></div>
      <label class="field"><span>${tr`Sur le compte`}</span><select data-f="account"><option value="0">${tr`Tous ses comptes`}</option>${accounts.map((a) => `<option value="${a.id}">${h(a.user)}${a.people_only ? tr(" · réservé aux personnes") : ""}</option>`).join("")}</select><small class="muted">${tr`Le plus sûr : un compte à elle ou à lui sur la machine, déclaré d'abord dans Comptes.`}</small></label>
      <div class="field"><span>${tr`Ce qu'elle ou il peut`}</span><div class="seg" data-seg="sv-p-new" role="group"><button type="button" data-v="connecter" aria-pressed="true">${tr`Se connecter`}</button><button type="button" data-v="administrer" aria-pressed="false">${tr`Administrer`}</button></div>
        <small class="muted">${tr`Se connecter sans jamais voir le secret du compte. Ses sessions s'enregistrent ; tu peux les relire, la machine est à toi. Administrer : en plus, régler ses comptes et ses procédures ; son adresse et sa clé d'hôte restent à toi.`}</small></div>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-f-ok>${tr`Partager`}</button>`,
  });
  void fetchPeople().then((got) => {
    people = got.items;
    const box = el.querySelector<HTMLElement>("[data-f-people]");
    if (!box) return;
    const already = new Map(m.shares.map((s) => [s.person.key, s]));
    const list = people.filter((p) => !already.has(p.person));
    box.innerHTML = people.length
      ? people.map((p) => {
        const s = already.get(p.person);
        return `<label class="row${s ? " muted" : ""}"><input type="radio" name="svq" value="${h(p.person)}"${s ? " disabled" : ""}${!s && p === list[0] ? " checked" : ""}>${personAvatar(p.name, "xs")}${h(p.name)}${s ? ` <small>· ${tr`déjà, ${h(s.level_label)}`}</small>` : ""}</label>`;
      }).join("")
      : `<p class="small muted">${tr`Personne d'autre n'a de compte ici.`}</p>`;
  }).catch((err) => showError(el, err));
  el.addEventListener("mika:seg", (ev) => {
    const det = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (det.name === "sv-p-new") level = det.value as ServerShareLevel;
  });
  on(el.parentElement!, "[data-sv-f-ok]", "click", () => void (async () => {
    const person = el.querySelector<HTMLInputElement>('input[name="svq"]:checked')?.value ?? "";
    const account = Number(el.querySelector<HTMLSelectElement>('[data-f="account"]')!.value);
    if (!person) return showError(el, tr("Choisis avec qui."));
    busy(el, true);
    try {
      await shareMachine(m.id, person, level, account);
      toast(tr`Partagée avec ${people.find((p) => p.person === person)?.name ?? tr("elle")}`, { ico: "user-plus" });
      closeModal(el);
      done();
    } catch (err) {
      busy(el, false);
      showError(el, err);
    }
  })());
}

// ── Une procédure, son heure ─────────────────────────────────────────

export function openProcedureForm(m: MachineDetail, p: Procedure | null, done: (id: number) => void): void {
  const owner = m.mine;
  const el = openModal({
    title: p ? tr`Modifier « ${p.name} »` : tr`Une procédure sur « ${m.name} »`,
    size: "wide",
    body: `<div class="cf-form"><label class="field"><span>${tr`Son nom`}</span><input data-f="name" value="${h(p?.name ?? "")}" maxlength="${SERVER_LIMITS.name}" placeholder="${tr`Mettre à jour, Redémarrer nginx…`}"></label>
      <label class="field"><span>${tr`Ses commandes`} <small class="muted">· ${tr`une par ligne, dans l'ordre ; elle s'arrête à la première qui échoue`}</small></span><textarea class="mono" rows="7" data-f="steps" spellcheck="false" placeholder="${tr`sudo apt update&#10;sudo apt upgrade -y`}">${h((p?.steps ?? []).join("\n"))}</textarea></label>
      <label class="field"><span>${tr`Le compte`}</span><select data-f="account"><option value="0">${tr`Le premier dont Mika peut se servir`}</option>${m.accounts.filter((a) => !a.people_only).map((a) => `<option value="${a.id}"${p?.account?.id === a.id ? " selected" : ""}>${h(a.user)}</option>`).join("")}</select><small class="muted">${tr`Une procédure part par Mika : jamais sur un compte réservé aux personnes.`}</small></label>
      <label class="field"><span>${tr`Pourquoi`} <small class="muted">· ${tr`facultatif`}</small></span><textarea rows="2" data-f="why" maxlength="${SERVER_LIMITS.reason}">${h(p?.why ?? "")}</textarea></label>
      <p class="small muted">${ico("shield", "xs")}${tr`Écrite ou changée, elle attend ${owner ? tr("ta validation") : tr("la validation de son propriétaire")} : rien ne part avant.`}</p>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-f-ok>${tr`Enregistrer`}</button>`,
  });
  const nonce = newNonce();
  on(el.parentElement!, "[data-sv-f-ok]", "click", () => void (async () => {
    const name = el.querySelector<HTMLInputElement>('[data-f="name"]')!.value.trim();
    const steps = stepsOf(el.querySelector<HTMLTextAreaElement>('[data-f="steps"]')!.value);
    const account = Number(el.querySelector<HTMLSelectElement>('[data-f="account"]')!.value);
    const why = el.querySelector<HTMLTextAreaElement>('[data-f="why"]')!.value.trim();
    if (!name) return showError(el, tr("Donne-lui un nom."));
    if (!steps.length) return showError(el, tr("Écris au moins une commande."));
    if (steps.some((s) => s.length > SERVER_LIMITS.command)) return showError(el, tr("Une commande est trop longue."));
    busy(el, true);
    try {
      const got = p ? await editProcedure(p.id, { name, steps, account, why }) : await createProcedure(m.id, { name, steps, account, why }, nonce);
      toast(got.procedure.state === "proposee" ? tr`Enregistrée : elle attend ${owner ? tr("ta validation") : tr("sa validation")}` : tr("Enregistrée"), { ico: "list-check" });
      closeModal(el);
      done(got.procedure.id);
    } catch (err) {
      busy(el, false);
      showError(el, err);
    }
  })());
}

export function openProcedureHour(p: Procedure, done: () => void): void {
  const el = openModal({
    title: tr`L'heure de « ${p.name} »`,
    size: "narrow",
    body: `<div class="cf-form"><label class="field"><span>${tr`Chaque jour à`}</span><input class="mono" data-f="hour" value="${h(dailyWords(p.daily_at))}" placeholder="03:30" maxlength="5" inputmode="numeric"><small class="muted">${tr`Vide : à la demande seulement. À son heure, elle part sans carte (elle est validée).`}</small></label>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-f-ok>${tr`Enregistrer`}</button>`,
  });
  on(el.parentElement!, "[data-sv-f-ok]", "click", () => void (async () => {
    const at = readDaily(el.querySelector<HTMLInputElement>('[data-f="hour"]')!.value);
    if (at === undefined) return showError(el, tr("Une heure comme 03:30, ou rien."));
    busy(el, true);
    try {
      await setProcedureHour(p.id, at);
      toast(at === null ? tr("À la demande seulement") : tr`Chaque jour à ${dailyWords(at)}`, { ico: "clock" });
      closeModal(el);
      done();
    } catch (err) {
      busy(el, false);
      showError(el, err);
    }
  })());
}

// ── Une commande sensible de plus ────────────────────────────────────

export function openSensitiveAdd(m: MachineDetail, done: () => void): void {
  const el = openModal({
    title: tr`Une commande sensible sur « ${m.name} »`,
    size: "narrow",
    body: `<div class="cf-form"><label class="field"><span>${tr`Le motif`}</span><input class="mono" data-f="pattern" maxlength="${SERVER_LIMITS.pattern}" placeholder="${tr`chown -R, DROP TABLE, systemctl stop…`}" spellcheck="false" autocomplete="off"><small class="muted">${tr`Une commande qui le contient passe par ta carte, même quand Mika est « Seule » ici.`}</small></label>
      <label class="field"><span>${tr`Pourquoi`} <small class="muted">· ${tr`facultatif`}</small></span><input data-f="why" maxlength="${SERVER_LIMITS.reason}"></label>
      <p class="cf-err" data-sv-err hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-sv-f-ok>${tr`Ajouter`}</button>`,
  });
  on(el.parentElement!, "[data-sv-f-ok]", "click", () => void (async () => {
    const pattern = el.querySelector<HTMLInputElement>('[data-f="pattern"]')!.value.trim();
    const why = el.querySelector<HTMLInputElement>('[data-f="why"]')!.value.trim();
    if (!pattern) return showError(el, tr("Écris le motif."));
    busy(el, true);
    try {
      await addSensitive(m.id, pattern, why);
      toast(tr`« ${pattern} » passe désormais par ta carte sur ${m.key}`, { ico: "shield" });
      closeModal(el);
      done();
    } catch (err) {
      busy(el, false);
      showError(el, err);
    }
  })());
}
