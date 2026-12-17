/**
 * Partager une de ses ressources (ADR 0188) — une boîte, un compte Teams, un service — avec une personne qui a un
 * compte : les niveaux d'un partage et leurs mots, ce que la personne pourra, ce qu'un partage enregistre, à qui le
 * partager, ce qu'elle peut partager, et la fenêtre « Partager » que Paramètres › Partages et les réglages d'une boîte
 * ou d'un service ouvrent. Seul le propriétaire partage, et seulement avec une personne qui a un compte
 * (`app/me/sharing.py`) ; les codes sont ceux du moteur (`vocab/access.py`).
 */
import { quoted, tr, trc } from "../lang/tr";
import { ApiError } from "../api/moi";
import { setShare, type ShareKind, type ShareLevel } from "../api/shares";
import { h } from "../shell/dom";
import { closeModal, openModal, toast } from "../shell/float";
import { ico } from "../shell/icons";
import { failureText, toastFailure } from "./kit";
import { seg, type Host } from "./settings";
import * as store from "./store";

// ── Les partages (ADR 0188) ──────────────────────────────────────────

export const SHARE_LEVELS: readonly [ShareLevel, string][] = [
  ["lire", tr("Lire")],
  ["preparer", tr("Lire et préparer")],
  ["servir", tr("S'en servir")],
];

/** Les niveaux d'une entrée ou d'une catégorie du coffre (ADR 0329) : s'en servir (révéler, copier, le code 2FA), et
 *  en plus la changer. */
export const VAULT_SHARE_LEVELS: readonly [ShareLevel, string][] = [
  ["utiliser", tr("Utiliser")],
  ["modifier", tr("Modifier")],
];

/** Les niveaux d'une machine du bastion (ADR 0331) : s'y connecter sans voir aucun secret, et en plus la régler. */
export const MACHINE_SHARE_LEVELS: readonly [ShareLevel, string][] = [
  ["connecter", trc("machine", "Se connecter")],
  ["administrer", tr("Administrer")],
];

/** Les niveaux d'un partage : ceux que le serveur dit pour lui (`levels`), sinon ceux de sa sorte — un service se
 *  partage pour lire ou pour s'en servir, jamais « préparer » ; le coffre, pour l'utiliser ou le modifier ; une
 *  machine, pour s'y connecter ou l'administrer. */
export function shareLevelsFor(kind: ShareKind, said?: readonly { code: ShareLevel; label: string }[]): [ShareLevel, string][] {
  if (said?.length) return said.map((l) => [l.code, l.label]);
  if (kind === "coffre") return [...VAULT_SHARE_LEVELS];
  if (kind === "serveurs") return [...MACHINE_SHARE_LEVELS];
  return SHARE_LEVELS.filter(([k]) => kind !== "mcp" || k !== "preparer");
}

/** « Lire », « Lire et préparer », « S'en servir », « Utiliser », « Modifier », « Se connecter », « Administrer » ;
 *  « Propriétaire » pour la sienne. */
export function shareWords(level: string): string {
  if (level === "proprietaire") return tr("Propriétaire");
  return [...SHARE_LEVELS, ...VAULT_SHARE_LEVELS, ...MACHINE_SHARE_LEVELS].find(([k]) => k === level)?.[1] ?? level;
}

/** Ce que la personne pourra, dit en une phrase (la fenêtre « Partager »). */
export function sharePhrase(kind: ShareKind, title: string, person: string, level: ShareLevel): string {
  const first = person.split(/\s+/)[0] || person;
  if (kind === "coffre") {
    return tr`${first} verra « ${title} » dans son Coffre (Partagées avec moi), pour s'en servir : révéler, copier, le code 2FA${
      level === "modifier" ? tr(", et la changer") : ""}. Mika s'en sert pour elle ou lui à ton réglage.`;
  }
  if (kind === "serveurs") {
    return tr`${first} verra « ${title} » dans ses Serveurs, pour s'y connecter sans jamais voir un secret${
      level === "administrer" ? tr(", et la régler : comptes, procédures") : ""}. Ses sessions s'enregistrent.`;
  }
  const where = kind === "mcp" ? tr("dans ses Outils") : kind === "teams" ? tr("dans son Teams") : kind === "agenda" ? tr("dans son Agenda") : tr("dans son Mail");
  const can =
    level === "lire"
      ? kind === "mcp"
        ? tr("pour que Mika s'en serve pour lire, en tête-à-tête avec elle ou lui")
        : tr("en lecture seule : ni répondre ni ranger")
      : level === "preparer"
        ? tr("en lecture, et Mika pourra lui préparer des réponses que tu approuveras")
        : kind === "mcp"
          ? tr("pour que Mika s'en serve pour elle ou lui, sur son accord pour ce qui agit")
          : tr("pour que Mika s'en serve pour elle ou lui, en tête-à-tête, comme pour toi");
  return tr`${first} verra « ${title} » ${where}, ${can}.`;
}

export const KIND_WORDS: Record<ShareKind, string> = { mail: tr("Boîte"), teams: tr("Compte Teams"), mcp: tr("Service"), agenda: tr("Agenda"), coffre: tr("Entrée du coffre"), serveurs: tr("Machine") };

export interface ShareTarget {
  kind: ShareKind;
  key: string;
  person: string;
  /** Un partage qu'on change (la fenêtre a été ouverte sur lui). */
  editing: boolean;
  /** Sa personne n'a plus de compte actif (désactivé, relié depuis à une autre personne) : il ne se change plus, il
   *  se retire. */
  gone: boolean;
}

/**
 * Ce qu'un partage enregistre. En modification, la ressource et la personne du partage même — jamais ce que montrent
 * les listes de la fenêtre (désactivées, elles retombent sur leur premier choix quand le sien n'y est plus : le
 * partage partirait à une autre personne). Sinon, ce qu'on a choisi.
 */
export function shareTarget(
  preset: { kind?: ShareKind; key?: string; person?: string },
  picked: { kind: ShareKind; key: string; person: string },
  people: readonly { person: string }[],
): ShareTarget {
  if (preset.kind && preset.key && preset.person) {
    const gone = !people.some((p) => p.person === preset.person);
    return { kind: preset.kind, key: preset.key, person: preset.person, editing: true, gone };
  }
  return { ...picked, editing: false, gone: false };
}

/** À qui partager : tout le monde, sauf, pour une ressource « à toi » (`common`), ses propriétaires — elle est déjà
 *  à elles (l'API refuserait, 400). */
export function sharePeople<P extends { owner?: boolean }>(thing: { common?: boolean } | undefined, people: readonly P[]): P[] {
  return thing?.common ? people.filter((p) => !p.owner) : [...people];
}

// ── Ce qu'elle peut partager ─────────────────────────────────────────

/** Ce qu'elle peut partager : ses boîtes, ses comptes Teams, ses services. */
export interface Shareable {
  kind: ShareKind;
  key: string;
  title: string;
  sub: string;
  /** « À toi » : déjà à chacune de ses propriétaires, qui ne se la partagent pas. */
  common?: boolean;
}

export function shareables(): Shareable[] {
  const out: Shareable[] = [];
  for (const b of store.boxes.value?.boxes ?? []) {
    if (b.level === "proprietaire") out.push({ kind: "mail", key: b.key, title: b.name, sub: b.address, common: b.common });
  }
  for (const a of store.teamsAccounts.value?.accounts ?? []) {
    if (a.level === "proprietaire") out.push({ kind: "teams", key: a.key, title: a.name, sub: a.self_name ? tr`ton nom dans Teams : ${a.self_name}` : "", common: a.common });
  }
  for (const s of store.services.value?.items ?? []) {
    out.push({ kind: "mcp", key: s.name, title: s.name, sub: s.purpose });
  }
  return out;
}

export function whatLabel(kind: ShareKind, title: string, key = ""): string {
  // une catégorie du coffre (`categorie:<id>`) : son titre la nomme déjà (« catégorie « Famille » »)
  if (kind === "coffre" && key.startsWith("categorie:")) return tr`Coffre : ${title}`;
  return `${KIND_WORDS[kind] ?? tr("Partage")} ${quoted(title)}`;
}

// ── La fenêtre « Partager » ──────────────────────────────────────────

export interface SharePreset {
  kind?: ShareKind;
  key?: string;
  person?: string;
  level?: ShareLevel;
  /** Un partage qu'on change : le nom de sa ressource et de sa personne, tels que `given` les dit (elles peuvent ne
   *  plus être dans les listes : un compte désactivé, une ressource que les listes n'ont pas encore relue). */
  title?: string;
  name?: string;
  /** Les niveaux que le serveur dit permis pour ce partage (`levels`) : la fenêtre ne propose qu'eux. */
  levels?: readonly { code: ShareLevel; label: string }[];
}

/** Partager une de ses ressources (ou changer un partage) : quoi, avec qui, à quel niveau. */
export async function openShareModal(host: Host, preset: SharePreset = {}): Promise<void> {
  await Promise.all([store.boxes.load(), store.teamsAccounts.load(), store.services.load(), store.people.load()]);
  if (store.people.value === null && store.people.error !== null) {
    toastFailure(store.people.error);
    return;
  }
  const things = shareables();
  const people = store.people.value?.items ?? [];
  // en modification, toujours la ressource et la personne du partage même (jamais ce que montrent les listes, qui
  // retombent sur leur premier choix quand le sien n'y est plus)
  const fixed = shareTarget(preset, { kind: "mail", key: "", person: "" }, people);
  const editing = fixed.editing;
  if (!editing && (!things.length || !people.length)) {
    openModal({
      title: tr("Partager"),
      size: "narrow",
      body: `<p>${h(!things.length
        ? tr("Tu n'as rien à partager : branche d'abord une boîte, un compte Teams ou un service.")
        : tr("Personne d'autre n'a de compte : un partage va à une personne qui a un compte."))}</p>`,
      foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Fermer`}</button>`,
    });
    return;
  }
  // ce qu'on change n'est plus dans les listes : sa propre option, pour que la fenêtre dise le vrai
  const listed = things.find((t) => t.kind === preset.kind && t.key === preset.key);
  const options: Shareable[] = editing && !listed
    ? [{ kind: fixed.kind, key: fixed.key, title: preset.title || fixed.key, sub: "" }, ...things]
    : things;
  // la ressource demandée (« Partager… » depuis sa fiche, ou le partage qu'on change), sinon la première
  const chosen = listed ?? options[0];
  // un partage resté à une de ses propriétaires sur ce qui est « à toi » : elle l'a déjà, il ne se retire plus que
  const owns = editing && !!chosen?.common && people.some((p) => p.person === fixed.person && p.owner);
  const whom = editing && (fixed.gone || owns)
    ? [{ person: fixed.person, name: preset.name || fixed.person }, ...people.filter((p) => p.person !== fixed.person)]
    : people;
  const gone = fixed.gone || owns;
  const goneName = preset.name || fixed.person;
  const goneWhy = owns
    ? tr`${goneName} est une de ses propriétaires : elle l'a déjà. Ce partage ne sert plus ; tu peux le retirer.`
    : tr`${goneName} n'a plus de compte actif : ce partage ne se change plus. Tu peux le retirer.`;
  const el = openModal({
    title: editing ? tr("Changer ce partage") : tr("Partager"),
    size: "narrow",
    body: `<div class="stack">
      <label class="field"><span>${tr`Quoi`}</span><select data-quoi${editing ? " disabled" : ""}>${options
        .map((t) => `<option value="${t.kind}:${h(t.key)}"${t === chosen ? " selected" : ""}>${h(whatLabel(t.kind, t.title, t.key))}</option>`)
        .join("")}</select></label>
      <label class="field"><span>${tr`Avec qui`}</span><select data-qui${editing ? " disabled" : ""}>${(editing ? whom : sharePeople(chosen, whom))
        .map((p) => `<option value="${h(p.person)}"${editing && p.person === fixed.person ? " selected" : ""}>${h(p.name)}</option>`)
        .join("")}</select></label>
      <div class="info-line small" data-nobody hidden>${ico("info", "sm")}<span>${tr`Les autres personnes sont ses propriétaires : ce qui est « à toi » est déjà à elles.`}</span></div>
      ${gone
        ? `<div class="info-line small warn-line">${ico("alert", "sm")}<span>${h(goneWhy)}</span></div>`
        : `<div class="field"><span>${tr`Ce que la personne peut`}</span><div data-levels></div></div>
      <div class="info-line small" data-phrase>${ico("info", "sm")}<span></span></div>`}</div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button>
      ${gone
        ? `<button class="btn danger" type="button" data-ok>${ico("x", "sm")}${tr`Retirer ce partage`}</button>`
        : `<button class="btn primary" type="button" data-ok>${ico("users", "sm")}${editing ? tr("Enregistrer") : tr("Partager")}</button>`}`,
  });
  const quoi = el.querySelector<HTMLSelectElement>("[data-quoi]")!;
  const qui = el.querySelector<HTMLSelectElement>("[data-qui]")!;
  const levels = el.querySelector<HTMLElement>("[data-levels]");
  const phrase = el.querySelector<HTMLElement>("[data-phrase] span");
  let level: ShareLevel = preset.level ?? "lire";
  const picked = () => {
    const [kind, ...rest] = quoi.value.split(":");
    const thing = options.find((t) => t.kind === kind && t.key === rest.join(":")) ?? options[0];
    return { thing, target: shareTarget(preset, { kind: thing.kind, key: thing.key, person: qui.value }, people) };
  };
  const nobody = el.querySelector<HTMLElement>("[data-nobody]");
  const ok = el.querySelector<HTMLButtonElement>("[data-ok]")!;
  /** « Avec qui » suit « Quoi » : une ressource « à toi » ne se partage pas à ses propriétaires. */
  const fillWhom = () => {
    if (editing) return;
    const [kind, ...rest] = quoi.value.split(":");
    const thing = options.find((t) => t.kind === kind && t.key === rest.join(":")) ?? options[0];
    const choices = sharePeople(thing, people);
    const before = qui.value;
    qui.innerHTML = choices.map((p) => `<option value="${h(p.person)}"${p.person === before ? " selected" : ""}>${h(p.name)}</option>`).join("");
    if (nobody) nobody.hidden = choices.length > 0;
    qui.disabled = !choices.length;
    ok.disabled = !choices.length;
  };
  const levelsField = levels?.closest<HTMLElement>(".field") ?? null;
  const phraseLine = el.querySelector<HTMLElement>("[data-phrase]");
  const paint = () => {
    if (!levels || !phrase) return;
    // personne à qui le partager (les autres en sont propriétaires) : ni niveau à choisir, ni phrase sans sujet
    const none = !qui.value;
    if (levelsField) levelsField.hidden = none;
    if (phraseLine) phraseLine.hidden = none;
    if (none) return;
    const { thing, target } = picked();
    const allowed = shareLevelsFor(target.kind, target.editing ? preset.levels : undefined);
    if (!allowed.some(([k]) => k === level)) level = allowed[0][0];
    levels.innerHTML = seg("niveau", allowed, level);
    const person = whom.find((p) => p.person === target.person)?.name ?? "";
    phrase.textContent = sharePhrase(target.kind, thing.title, person, level);
  };
  quoi.addEventListener("change", () => {
    fillWhom();
    paint();
  });
  qui.addEventListener("change", paint);
  el.addEventListener("mika:seg", (e) => {
    const v = (e as CustomEvent<{ value?: string }>).detail.value as ShareLevel | undefined;
    if (v) level = v;
    paint();
  });
  fillWhom();
  paint();
  ok.addEventListener("click", async () => {
    const { target } = picked();
    ok.disabled = true;
    try {
      // une personne qui n'a plus de compte actif, ou qui en est devenue propriétaire : son partage se retire
      // seulement (un niveau vide)
      const removing = gone || target.gone;
      const done = await setShare(target.kind, target.key, target.person, removing ? "" : level);
      closeModal(el);
      toast(done.message || (removing ? tr("Partage retiré.") : tr("Partagé.")), { ico: removing ? "x" : "users" });
      await host.reload(store.shares, store.boxes, store.teamsAccounts, store.services, store.rights);
    } catch (err) {
      ok.disabled = false;
      toast(err instanceof ApiError && err.fields.person ? `${err.message}` : failureText(err), { ico: "alert", duration: 4200 });
    }
  });
}
