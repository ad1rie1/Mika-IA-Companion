/**
 * Les autres fenêtres du Coffre, celles de la maquette validée (`maquette/ecrans/coffre.js` : `regCategorie`,
 * `partager`, `versions`, `importer`) : régler une catégorie (et la partager), partager une entrée ou la tendre pour un
 * temps, ses versions précédentes, importer un export en deux temps (l'aperçu, puis le plan). Chaque geste passe par
 * l'API et se dit avec ses mots ; ce qu'il change revient par le direct (`coffre`).
 */
import { many, tr } from "../../lang/tr";
import type { Person } from "../../api/shares";
import {
  createCategory,
  deleteCategory,
  editCategory,
  giveCard,
  importApply,
  importPreview,
  shareCategory,
  shareEntry,
  type GroupFate,
  type ImportPlan,
  type ImportPreview,
  type VaultCategory,
  type VaultLevel,
  type VaultShareLevel,
  type VaultSheet,
  type VaultSummary,
} from "../../api/vault";
import { h } from "../../shell/dom";
import { closeModal, openModal, toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { confirmModal, failureText, newNonce, personAvatar } from "../../shared/kit";
import { colored } from "./view";
import { CATEGORY_ICONS, COLORS, iconOf, LEVELS, shortDate } from "./words";

const SHARE_LEVELS: readonly [VaultShareLevel, string][] = [["utiliser", tr("Utiliser")], ["modifier", tr("Modifier")]];

function levelSelect(attr: string, value: VaultShareLevel, label: string): string {
  return `<select class="sm-select" ${attr} aria-label="${h(label)}">${SHARE_LEVELS.map(([k, l]) => `<option value="${k}"${k === value ? " selected" : ""}>${l}</option>`).join("")}</select>`;
}

// ── Une catégorie ─────────────────────────────────────────────────────

export interface CategoryHooks {
  /** Après une écriture : relire le coffre. */
  changed: () => void;
  /** La catégorie supprimée : quitter sa vue. */
  deleted: (id: number) => void;
}

/** Régler une catégorie (son nom, son icône, sa couleur, ce que Mika fait de ses entrées), la partager tout entière,
 *  la supprimer ; ou en créer une. */
export function openCategory(cat: VaultCategory | null, people: readonly Person[], hooks: CategoryHooks): void {
  let icon = cat ? iconOf(cat.icon) : "folder";
  let color = cat?.color && (COLORS as readonly string[]).includes(cat.color) ? cat.color : "indigo";
  let level: VaultLevel = cat?.level ?? "connait";
  let shares = [...(cat?.shares ?? [])].map((s) => ({ person: s.person, name: s.name, level: s.level }));
  const candidates = () => people.filter((p) => !shares.some((s) => s.person === p.person));
  const icons = [...new Set([...(cat && !CATEGORY_ICONS.includes(iconOf(cat.icon)) ? [iconOf(cat.icon)] : []), ...CATEGORY_ICONS])];
  const shareLines = () => shares.map((s) => `<div class="row cf-cat-p">${personAvatar(s.name, "xs")}<span class="grow">${h(s.name)}</span>${levelSelect(`data-c-level="${h(s.person)}"`, s.level, tr`Ce que ${s.name} peut`)}<button class="btn xs ghost danger" type="button" data-c-unshare="${h(s.person)}">${tr`Retirer`}</button></div>`).join("");
  const addLine = () => {
    const c = candidates();
    return c.length
      ? `<div class="row cf-cat-add"><select class="sm-select" data-c-who aria-label="${tr`Avec qui`}">${c.map((p) => `<option value="${h(p.person)}">${h(p.name)}</option>`).join("")}</select>${levelSelect("data-c-newlevel", "utiliser", tr("Ce que la personne peut"))}<button class="btn xs" type="button" data-c-share>${ico("user-plus", "xs")}${tr`Partager avec cette personne`}</button></div>`
      : `<small class="muted">${people.length ? tr("Elle est partagée avec chacune des personnes qui ont un compte.") : tr("Personne d'autre n'a de compte sur ce serveur.")}</small>`;
  };
  const el = openModal({
    title: cat ? tr`Catégorie « ${cat.name} »` : tr("Nouvelle catégorie"),
    body: `<div class="cf-form"><label class="field"><span>${tr`Nom`}</span><input data-c-name value="${h(cat?.name ?? "")}" maxlength="80" placeholder="${tr`Maison, Jeux…`}" autocomplete="off"></label>
      <div class="field"><span>${tr`Icône`}</span><div class="cf-pick" data-c-icons>${icons.map((i) => `<button type="button" class="${i === icon ? "on" : ""}" data-pick-icon="${i}" title="${i}">${ico(i, "sm")}</button>`).join("")}</div></div>
      <div class="field"><span>${tr`Couleur`}</span><div class="cf-pick" data-c-colors>${COLORS.map((k) => `<button type="button" class="cf-swatch${k === color ? " on" : ""}" style="--c:var(--cf-${k})" data-pick-color="${k}" title="${k}"></button>`).join("")}</div></div>
      <div class="field"><span>${ico("sparkle", "xs")}${tr`Pour Mika, par défaut`}</span><div class="seg mika" data-seg="cf-c-mika" role="group" aria-label="${tr`Ce que Mika fait de ses entrées`}">${LEVELS.map((l) => `<button type="button" data-v="${l.code}" aria-pressed="${l.code === level}">${ico(l.icon, "xs")}${h(l.label)}</button>`).join("")}</div>
        <small class="muted">${tr`Les entrées qui ont leur propre niveau le gardent.`}</small></div>
      <div class="field"><span>${tr`Partager toute la catégorie`}</span><div data-c-shares>${shareLines()}</div><div data-c-add>${addLine()}</div>
        <small class="muted">${tr`Ce que tu y ranges ensuite leur est partagé aussi.${cat ? "" : tr(" Le partage se fait à l'enregistrement.")}`}</small></div>
      <p class="cf-err" data-c-error hidden></p></div>`,
    foot: `${cat ? `<button class="btn ghost danger" type="button" data-c-delete>${tr`Supprimer`}</button>` : ""}<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-c-ok>${tr`Enregistrer`}</button>`,
  });
  el.classList.add("cf-modal");
  const scrim = el.parentElement!;
  const error = el.querySelector<HTMLElement>("[data-c-error]")!;
  const fail = (err: unknown) => {
    error.hidden = false;
    error.textContent = typeof err === "string" ? err : failureText(err);
  };
  const paintShares = () => {
    el.querySelector<HTMLElement>("[data-c-shares]")!.innerHTML = shareLines();
    el.querySelector<HTMLElement>("[data-c-add]")!.innerHTML = addLine();
  };
  /** Une catégorie qui existe : chaque partage part tout de suite ; une neuve, à l'enregistrement. */
  const sendShare = async (person: string, lv: VaultShareLevel | "") => {
    if (!cat) return true;
    try {
      const done = await shareCategory(cat.id, person, lv);
      toast(done.message, { ico: lv ? "user-plus" : "x" });
      hooks.changed();
      return true;
    } catch (err) {
      fail(err);
      return false;
    }
  };
  el.addEventListener("click", async (ev) => {
    const t = ev.target as Element;
    const pi = t.closest<HTMLElement>("[data-pick-icon]");
    if (pi) {
      icon = iconOf(pi.dataset.pickIcon);
      el.querySelectorAll("[data-pick-icon]").forEach((b) => b.classList.toggle("on", b === pi));
    }
    const pc = t.closest<HTMLElement>("[data-pick-color]");
    if (pc) {
      color = pc.dataset.pickColor ?? color;
      el.querySelectorAll("[data-pick-color]").forEach((b) => b.classList.toggle("on", b === pc));
    }
    const un = t.closest<HTMLElement>("[data-c-unshare]");
    if (un) {
      const person = un.dataset.cUnshare ?? "";
      if (await sendShare(person, "")) {
        shares = shares.filter((s) => s.person !== person);
        paintShares();
      }
    }
    if (t.closest("[data-c-share]")) {
      const who = el.querySelector<HTMLSelectElement>("[data-c-who]");
      const lv = (el.querySelector<HTMLSelectElement>("[data-c-newlevel]")?.value ?? "utiliser") as VaultShareLevel;
      const p = people.find((x) => x.person === who?.value);
      if (p && (await sendShare(p.person, lv))) {
        shares.push({ person: p.person, name: p.name, level: lv });
        paintShares();
      }
    }
  });
  el.addEventListener("change", async (ev) => {
    const t = ev.target as HTMLSelectElement;
    const person = t.dataset.cLevel;
    if (!person) return;
    const lv = t.value as VaultShareLevel;
    if (await sendShare(person, lv)) shares = shares.map((s) => (s.person === person ? { ...s, level: lv } : s));
  });
  el.addEventListener("mika:seg", (ev) => {
    const d = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (d.name === "cf-c-mika") level = d.value as VaultLevel;
  });
  const nonce = newNonce();
  let busy = false;
  scrim.querySelector("[data-c-ok]")?.addEventListener("click", async () => {
    if (busy) return;
    const name = el.querySelector<HTMLInputElement>("[data-c-name]")!.value.trim();
    if (!name) return fail(tr("Donne-lui un nom."));
    busy = true;
    try {
      if (cat) {
        const draft: Record<string, string> = {};
        if (name !== cat.name) draft.name = name;
        if (icon !== cat.icon) draft.icon = icon;
        if (color !== cat.color) draft.color = color;
        if (level !== cat.level) draft.level = level;
        if (Object.keys(draft).length) toast((await editCategory(cat.id, draft)).message, { ico: "check" });
      } else {
        const done = await createCategory({ name, icon, color, level }, nonce);
        for (const s of shares) await shareCategory(done.category.id, s.person, s.level);
        toast(done.message, { ico: "check" });
      }
      closeModal(el);
      hooks.changed();
    } catch (err) {
      busy = false;
      fail(err);
    }
  });
  scrim.querySelector("[data-c-delete]")?.addEventListener("click", async () => {
    if (!cat) return;
    const sure = await confirmModal({
      title: tr`Supprimer « ${cat.name} » ?`,
      text: tr`Ses ${cat.count} entrée${many(cat.count) ? "s restent" : " reste"} dans ton coffre, hors catégorie : invisibles à Mika si elles n'ont pas leur propre niveau. Ses partages sont retirés.`,
      ok: tr("Supprimer"),
      danger: true,
    });
    if (!sure) return;
    try {
      toast((await deleteCategory(cat.id)).message, { ico: "trash" });
      hooks.deleted(cat.id);
    } catch (err) {
      toast(failureText(err), { ico: "alert", duration: 5000 });
    }
  });
}

// ── Partager une entrée, la tendre ────────────────────────────────────

export interface ShareHooks {
  changed: () => void;
}

/** « Partager » : avec une personne qui a un compte, pour un temps (une carte) ou durablement (Utiliser, Modifier). */
export function openShare(x: VaultSheet, people: readonly Person[], cardHours: number, hooks: ShareHooks): void {
  if (!people.length) {
    openModal({
      title: tr`Partager « ${x.name} »`,
      size: "narrow",
      body: `<p>${tr`Personne d'autre n'a de compte sur ce serveur : il n'y a personne avec qui la partager.`}</p>`,
      foot: `<span class="grow"></span><button class="btn primary" type="button" data-close>${tr`Compris`}</button>`,
    });
    return;
  }
  let how: "carte" | VaultShareLevel = "carte";
  const el = openModal({
    title: tr`Partager « ${x.name} »`,
    size: "narrow",
    body: `<div class="cf-form"><div class="field"><span>${tr`Avec`}</span><div class="cf-qui-choix">${people.map((p, i) => `<label class="row"><input type="radio" name="cfq" value="${h(p.person)}"${i === 0 ? " checked" : ""}>${personAvatar(p.name, "xs")}${h(p.name)}</label>`).join("")}</div>
        <small class="muted">${tr`Seulement les personnes qui ont un compte.`}</small></div>
      <div class="field"><span>${tr`Comment`}</span><div class="seg" data-seg="cf-p-comment" role="group"><button type="button" data-v="carte" aria-pressed="true">${ico("clock", "xs")}${tr`Carte ${cardHours} h`}</button><button type="button" data-v="utiliser" aria-pressed="false">${tr`Utiliser`}</button><button type="button" data-v="modifier" aria-pressed="false">${tr`Modifier`}</button></div>
        <small class="muted">${tr`Une carte à usage limité paraît dans « Partagées avec moi » de la personne, et s'éteint au bout de ${cardHours} h. Un partage dure jusqu'à ce que tu le retires.`}</small></div>
      <p class="cf-err" data-p-error hidden></p></div>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-p-ok>${tr`Partager`}</button>`,
  });
  el.classList.add("cf-modal");
  el.addEventListener("mika:seg", (ev) => {
    const d = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (d.name === "cf-p-comment") how = d.value as typeof how;
  });
  let busy = false;
  el.parentElement!.querySelector("[data-p-ok]")?.addEventListener("click", async () => {
    if (busy) return;
    const person = el.querySelector<HTMLInputElement>('input[name="cfq"]:checked')?.value ?? "";
    if (!person) return;
    busy = true;
    try {
      const done = how === "carte" ? await giveCard(x.id, person) : await shareEntry(x.id, person, how);
      closeModal(el);
      toast(done.message, { ico: how === "carte" ? "clock" : "user-plus" });
      hooks.changed();
    } catch (err) {
      busy = false;
      const e = el.querySelector<HTMLElement>("[data-p-error]")!;
      e.hidden = false;
      e.textContent = failureText(err);
    }
  });
}

// ── Les versions ──────────────────────────────────────────────────────

export interface VersionsHooks {
  /** Une version révélée (sa valeur, le temps de la montrer), ou `undefined`. */
  shown: (version: number) => string | undefined;
  reveal: (version: number) => Promise<void>;
  restore: (version: number) => Promise<boolean>;
}

/** Ses dernières valeurs, scellées : en révéler une (inscrit à l'historique), en restaurer une. Rend de quoi la
 *  redessiner (une valeur masquée de nouveau). */
export function openVersions(x: VaultSheet, now: number, hooks: VersionsHooks): () => void {
  const list = () => x.versions_list.length
    ? `<ul class="cf-people">${x.versions_list.map((v) => {
      const shown = hooks.shown(v.id);
      return `<li><span class="cf-qui-srv">${ico("history", "sm")}</span><span class="grow"><b>${tr`Version ${v.number}`}</b><small>${shown !== undefined ? `<span class="mono cf-secret on">${colored(shown)}</span>` : tr`posée le ${h(shortDate(v.set_at, now))} · remplacée le ${h(shortDate(v.replaced_at, now))}`}</small></span>
        ${x.can.versions ? `<button class="btn xs icon ghost" type="button" data-v-reveal="${v.id}" title="${shown !== undefined ? tr("Masquer") : tr("Révéler (30 s)")}" aria-label="${tr`Révéler`}">${ico(shown !== undefined ? "eye-off" : "eye", "xs")}</button>` : ""}
        ${x.can.restore ? `<button class="btn xs" type="button" data-v-restore="${v.id}">${tr`Restaurer`}</button>` : ""}</li>`;
    }).join("")}</ul>`
    : `<p class="small muted">${tr`Aucune version précédente.`}</p>`;
  const el = openModal({
    title: tr`Versions précédentes · ${x.name}`,
    size: "narrow",
    body: `<div data-v-list>${list()}</div><p class="small muted">${tr`Les dix dernières valeurs restent scellées. Restaurer en fait la valeur courante ; celle d'aujourd'hui devient une version.`}</p>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Fermer`}</button>`,
  });
  el.classList.add("cf-modal");
  const paint = () => {
    const box = el.querySelector<HTMLElement>("[data-v-list]");
    if (box && el.isConnected) box.innerHTML = list();
  };
  el.addEventListener("click", async (ev) => {
    const t = ev.target as Element;
    const r = t.closest<HTMLElement>("[data-v-reveal]");
    if (r) {
      await hooks.reveal(Number(r.dataset.vReveal));
      paint();
    }
    const s = t.closest<HTMLElement>("[data-v-restore]");
    if (s) {
      const v = x.versions_list.find((y) => y.id === Number(s.dataset.vRestore));
      if (!v) return;
      const sure = await confirmModal({ title: tr`Restaurer la version ${v.number} ?`, text: tr("Elle redevient la valeur ; celle d'aujourd'hui va dans les versions."), ok: tr("Restaurer") });
      // restaurée : sa fenêtre se ferme, jamais une autre ouverte depuis par-dessus
      if (sure && (await hooks.restore(v.id))) closeModal(el);
    }
  });
  return paint;
}

// ── Importer ──────────────────────────────────────────────────────────

/** Les sources que l'écran propose (la maquette) ; le serveur reconnaît le fichier à son contenu. */
const SOURCES: readonly { id: string; title: string; says: string; codes: readonly string[]; accept: string }[] = [
  { id: "kdbx", title: tr("KeePass"), says: tr(".kdbx, avec son mot de passe"), codes: ["keepass"], accept: ".kdbx" },
  { id: "bitwarden", title: tr("Bitwarden"), says: tr("export .json non chiffré"), codes: ["bitwarden", "bitwarden_csv"], accept: ".json,.csv" },
  { id: "nav", title: tr("Un navigateur"), says: tr(".csv de Chrome, Firefox ou Edge"), codes: ["chrome", "firefox"], accept: ".csv" },
  { id: "csv", title: tr("Un autre gestionnaire"), says: tr(".csv de 1Password, KeePassXC…"), codes: ["1password", "keepassxc"], accept: ".csv" },
];

/** Le plan que l'écran envoie (pur) : chaque groupe vers une de tes catégories, une neuve, hors catégorie, ou nulle
 *  part ; le sort des doublons ; ce que Mika fait de ce qui arrive. `choices` : le choix de chaque groupe, par son
 *  nom (`cat:<n>`, `new`, `none`, `skip`). */
export function importPlan(preview: ImportPreview, choices: Readonly<Record<string, string>>, duplicates: ImportPlan["duplicates"], level: VaultLevel): ImportPlan {
  const groups: Record<string, GroupFate> = {};
  for (const g of preview.groups) {
    const c = choices[g.name] ?? defaultChoice(g);
    if (c === "skip") groups[g.name] = { skip: true };
    else if (c === "new") groups[g.name] = { create: g.name.split("/").pop() || g.name };
    else if (c.startsWith("cat:") && Number(c.slice(4)) > 0) groups[g.name] = { category: Number(c.slice(4)) };
    // « hors catégorie » : le groupe n'est pas nommé
  }
  return { groups, duplicates, level };
}

/** Ce que le serveur suggère pour un groupe : une de tes catégories au même nom, sinon une neuve (la racine : hors
 *  catégorie). */
export function defaultChoice(g: ImportPreview["groups"][number]): string {
  if ("category" in g.suggestion) return g.suggestion.category > 0 ? `cat:${g.suggestion.category}` : "none";
  return "new";
}

/** Combien d'entrées l'import créera, d'après le plan (pur). */
export function importCount(preview: ImportPreview, plan: ImportPlan): number {
  const skipped = preview.groups.filter((g) => "skip" in (plan.groups[g.name] ?? {})).reduce((n, g) => n + g.count, 0);
  const twins = plan.duplicates === "ignorer" ? preview.duplicates.length : 0;
  return Math.max(0, preview.total - skipped - twins);
}

export interface ImportHooks {
  done: () => void;
}

export function openImport(summary: VaultSummary, hooks: ImportHooks): void {
  const allowed = new Set(summary.sources.map((s) => s.code));
  const usable = SOURCES.filter((s) => s.codes.some((c) => allowed.has(c)) && (s.id !== "kdbx" || summary.keepass));
  let source = usable[0]?.id ?? "csv";
  let file: File | null = null;
  let preview: ImportPreview | null = null;
  const choices: Record<string, string> = {};
  let duplicates: ImportPlan["duplicates"] = "montrer";
  let level: VaultLevel = "invisible";
  const el = openModal({
    title: tr("Importer des mots de passe"),
    size: "wide",
    body: `<div class="cf-import" data-imp-1><div class="cf-sources">${SOURCES.map((s) => {
      const off = !usable.includes(s);
      return `<label class="cf-source${off ? " off" : ""}"><input type="radio" name="cfsrc" value="${s.id}"${s.id === source ? " checked" : ""}${off ? " disabled" : ""}><b>${h(s.title)}</b><small>${h(off ? (s.id === "kdbx" && !summary.keepass ? tr("ce serveur ne lit pas les .kdbx") : tr("pas sur ce serveur")) : s.says)}</small></label>`;
    }).join("")}</div>
      <label class="cf-drop" data-imp-drop>${ico("upload")}<b>${tr`Dépose le fichier ici`}</b><span class="small muted">${tr`ou`} <span class="lienbtn">${tr`choisis-le`}</span> · <span data-imp-name>${tr`aucun fichier`}</span></span><input type="file" data-imp-file hidden></label>
      <label class="field" data-imp-pw><span>${tr`Mot de passe du fichier KeePass`}</span><input type="password" data-imp-password autocomplete="off"></label>
      <p class="small muted">${tr`Le fichier est lu sur le serveur, puis oublié : il n'est pas gardé. Tu le renvoies au second temps.`}</p></div>
    <div class="cf-import" data-imp-2 hidden></div>
    <p class="cf-err" data-imp-error hidden></p>`,
    foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-imp-next disabled>${tr`Lire le fichier`}</button>`,
  });
  el.classList.add("cf-modal");
  const scrim = el.parentElement!;
  const next = scrim.querySelector<HTMLButtonElement>("[data-imp-next]")!;
  const error = el.querySelector<HTMLElement>("[data-imp-error]")!;
  const input = el.querySelector<HTMLInputElement>("[data-imp-file]")!;
  const pw = el.querySelector<HTMLElement>("[data-imp-pw]")!;
  const sync = () => {
    const accept = SOURCES.find((s) => s.id === source)?.accept ?? "";
    input.accept = accept;
    pw.hidden = !(source === "kdbx" || /\.kdbx$/i.test(file?.name ?? ""));
    next.disabled = !file;
  };
  sync();
  el.addEventListener("change", (ev) => {
    const t = ev.target as HTMLInputElement;
    if (t.name === "cfsrc") source = t.value;
    if (t === input) {
      file = input.files?.[0] ?? null;
      el.querySelector<HTMLElement>("[data-imp-name]")!.textContent = file ? file.name : tr("aucun fichier");
    }
    sync();
  });
  const drop = el.querySelector<HTMLElement>("[data-imp-drop]")!;
  drop.addEventListener("dragover", (ev) => {
    ev.preventDefault();
    drop.classList.add("over");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (ev) => {
    ev.preventDefault();
    drop.classList.remove("over");
    const f = ev.dataTransfer?.files?.[0];
    if (!f) return;
    file = f;
    el.querySelector<HTMLElement>("[data-imp-name]")!.textContent = f.name;
    sync();
  });
  const password = () => el.querySelector<HTMLInputElement>("[data-imp-password]")?.value ?? "";
  const plan = () => importPlan(preview!, choices, duplicates, level);
  const paintPlan = () => {
    const p = preview!;
    const cats = summary.categories;
    const options = (g: ImportPreview["groups"][number]) => {
      const c = choices[g.name] ?? defaultChoice(g);
      const o = (v: string, label: string) => `<option value="${h(v)}"${v === c ? " selected" : ""}>${h(label)}</option>`;
      const leaf = g.name.split("/").pop() || g.name;
      return `${cats.map((k) => o(`cat:${k.id}`, k.name)).join("")}${g.name && !cats.some((k) => k.name.toLowerCase() === leaf.toLowerCase()) ? o("new", tr`Nouvelle : « ${leaf} »`) : ""}${o("none", tr("Hors catégorie"))}${o("skip", tr("Ne pas importer"))}`;
    };
    const box = el.querySelector<HTMLElement>("[data-imp-2]")!;
    box.innerHTML = `<div class="facts"><span>${tr`<b>${p.total}</b>&nbsp;entrée${many(p.total) ? "s" : ""}`}</span><span>${tr`<b>${p.groups.length}</b>&nbsp;groupe${many(p.groups.length) ? "s" : ""}`}</span><span>${tr`<b>${p.totp}</b>&nbsp;avec un code 2FA`}</span>${p.duplicates.length ? `<span class="cf-warn-txt">${tr`<b>${p.duplicates.length}</b>&nbsp;déjà dans ton coffre`}</span>` : ""}${p.skipped ? `<span>${tr`<b>${p.skipped}</b>&nbsp;laissée${many(p.skipped) ? "s" : ""} de côté`}</span>` : ""}</div>
      <p class="small muted">${h(p.source_label)}${p.skipped ? tr(" · ce qui n'est pas un mot de passe (une carte bancaire, une ligne illisible) reste de côté") : ""}</p>
      ${p.groups.length ? `<h4 class="cf-h4">${tr`Les groupes deviennent des catégories`}</h4>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>${tr`Groupe dans ${h(p.source_label)}`}</th><th class="num">${tr`Entrées`}</th><th>${tr`Va dans`}</th></tr></thead><tbody>
        ${p.groups.map((g) => `<tr><td>${h(g.name || tr("(la racine)"))}</td><td class="num">${g.count}</td><td><select class="sm-select" data-imp-group="${h(g.name)}" aria-label="${tr`Où va « ${h(g.name)} »`}">${options(g)}</select></td></tr>`).join("")}</tbody></table></div>` : ""}
      ${p.duplicates.length ? `<div class="cf-imp-row"><b class="small">${tr`Les ${p.duplicates.length} déjà dans ton coffre`}</b><div class="seg" data-seg="cf-doublons" role="group"><button type="button" data-v="montrer" aria-pressed="${duplicates === "montrer"}">${tr`Les montrer après`}</button><button type="button" data-v="ignorer" aria-pressed="${duplicates === "ignorer"}">${tr`Les ignorer`}</button><button type="button" data-v="garder" aria-pressed="${duplicates === "garder"}">${tr`Garder les deux`}</button></div></div>` : ""}
      <div class="cf-imp-row"><b class="small">${ico("sparkle", "xs")}${tr`Pour Mika, ce qui arrive est`}</b><div class="seg mika" data-seg="cf-imp-mika" role="group">${LEVELS.map((l) => `<button type="button" data-v="${l.code}" aria-pressed="${l.code === level}">${ico(l.icon, "xs")}${h(l.label)}</button>`).join("")}</div></div>
      <p class="small muted">${tr`Invisible par défaut : tu ouvres ensuite à Mika ce que tu veux, catégorie par catégorie.`}</p>`;
    label();
  };
  const label = () => {
    const n = importCount(preview!, plan());
    next.textContent = tr`Importer ${n} entrée${many(n) ? "s" : ""}`;
    next.disabled = n === 0;
  };
  el.addEventListener("change", (ev) => {
    const t = ev.target as HTMLSelectElement;
    const g = t.dataset.impGroup;
    if (g === undefined || !preview) return;
    choices[g] = t.value;
    label();
  });
  el.addEventListener("mika:seg", (ev) => {
    const d = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (d.name === "cf-doublons") duplicates = d.value as ImportPlan["duplicates"];
    if (d.name === "cf-imp-mika") level = d.value as VaultLevel;
    if (preview) label();
  });
  let busy = false;
  next.addEventListener("click", async () => {
    if (busy || !file) return;
    busy = true;
    next.disabled = true;
    error.hidden = true;
    try {
      if (!preview) {
        preview = await importPreview(file, password());
        el.querySelector<HTMLElement>("[data-imp-1]")!.hidden = true;
        el.querySelector<HTMLElement>("[data-imp-2]")!.hidden = false;
        paintPlan();
      } else {
        const done = await importApply(file, password(), plan());
        closeModal(el);
        toast(`${done.message}${done.duplicates ? tr` ${done.duplicates} doublon${many(done.duplicates) ? "s" : ""} à revoir.` : ""}`, { ico: "upload", duration: 5000 });
        hooks.done();
      }
    } catch (err) {
      error.hidden = false;
      error.textContent = failureText(err);
    }
    busy = false;
    if (preview) label();
    else next.disabled = !file;
  });
}
