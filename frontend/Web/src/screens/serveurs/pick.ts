/**
 * Le choix de l'entrée du coffre d'un compte de machine. L'entrée dit tout le compte (ADR 0342) : son identifiant et
 * sa façon de se connecter (un mot de passe, une clé SSH) ; changés dans le coffre, le compte suit. Le champ montre
 * l'entrée choisie et son identifiant ; il ouvre une liste qu'on cherche (son nom, son identifiant, ses sites, sa
 * catégorie, à qui elle est) et qu'on filtre par sorte et par catégorie. Celles qui vont avec la machine (un site à
 * son adresse, son nom) viennent d'abord ; une entrée sans identifiant ne se choisit pas.
 */
import { tr } from "../../lang/tr";
import type { VaultEntry } from "../../api/vault";
import { $, $$, h } from "../../shell/dom";
import { ico } from "../../shell/icons";
import { entryAvatar } from "../coffre/view";
import { colorOf } from "../coffre/words";

// ── Ce qui se calcule (pur : il se teste) ────────────────────────────

/** Les sortes d'entrée dont un compte se sert, dans l'ordre du filtre. */
export const PICK_KINDS = [["login", tr("Mots de passe"), tr("mot de passe")], ["ssh", tr("Clés SSH"), tr("clé SSH")], ["cle", tr("Clés d'API"), tr("clé d'API")]] as const;
export type PickKind = (typeof PICK_KINDS)[number][0];

/** Le filtre de la liste : une sorte (vide : toutes) et une catégorie (`c<n>` : une des tiennes, `recues` : celles
 *  qu'on te partage ; vide : toutes). */
export interface PickFilter {
  q: string;
  kind: PickKind | "";
  category: string;
}

/** Ce qui dit qu'une entrée va avec la machine : son adresse et son nom. */
export interface PickNear {
  host: string;
  name: string;
}

export function kindWords(kind: string): string {
  return PICK_KINDS.find(([k]) => k === kind)?.[2] ?? tr("entrée");
}

/** En minuscules et sans accents : « clé » se trouve en tapant « cle ». */
export function fold(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** La catégorie d'une entrée dans le filtre. */
export function categoryOf(e: Pick<VaultEntry, "mine" | "category">): string {
  return e.mine ? `c${e.category}` : "recues";
}

/** L'hôte d'un site rangé dans le coffre (`https://user@mail.exemple.net:8443/x` → `mail.exemple.net`). */
export function siteHost(site: string): string {
  let s = site.trim().toLowerCase().replace(/^[a-z][a-z0-9+.-]*:\/\//, "");
  s = s.split(/[/?#]/)[0] ?? "";
  s = s.replace(/^[^@]*@/, "");
  s = s.startsWith("[") ? s.slice(1, s.indexOf("]") > 0 ? s.indexOf("]") : undefined) : s.replace(/:\d+$/, "");
  return s.replace(/^www\./, "");
}

/** L'entrée va avec la machine : un de ses sites est son adresse (ou son domaine), ou son nom est celui de la machine. */
export function fitsMachine(e: Pick<VaultEntry, "sites" | "name">, near: PickNear): boolean {
  const host = siteHost(near.host);
  if (host && e.sites.some((s) => {
    const site = siteHost(s);
    return !!site && (site === host || host.endsWith(`.${site}`) || site.endsWith(`.${host}`));
  })) return true;
  const name = fold(near.name.trim());
  return name.length >= 3 && fold(e.name).includes(name);
}

function haystack(e: VaultEntry): string {
  return fold([e.name, e.login, e.sites.join(" "), e.mine ? e.category_name : "", e.mine ? "" : e.owner_name, kindWords(e.kind)].join(" "));
}

/** Les entrées que garde le filtre, celles qui vont avec la machine d'abord (puis par nom, comme le coffre). */
export function pickEntries(entries: readonly VaultEntry[], f: PickFilter, near: PickNear): { near: VaultEntry[]; rest: VaultEntry[] } {
  const words = fold(f.q).split(/\s+/).filter(Boolean);
  const kept = entries.filter((e) => (!f.kind || e.kind === f.kind) && (!f.category || categoryOf(e) === f.category)
    && (!words.length || words.every((w) => haystack(e).includes(w))));
  return { near: kept.filter((e) => fitsMachine(e, near)), rest: kept.filter((e) => !fitsMachine(e, near)) };
}

/** Les catégories du filtre : les tiennes qui ont une entrée ici (dans l'ordre de leur nom, « sans catégorie » en
 *  dernier), puis celles qu'on te partage. */
export function pickCategories(entries: readonly VaultEntry[]): { key: string; name: string; color: string; count: number }[] {
  const out = new Map<string, { key: string; name: string; color: string; count: number }>();
  for (const e of entries) {
    const key = categoryOf(e);
    const got = out.get(key) ?? { key, name: !e.mine ? tr("Partagées avec toi") : e.category ? e.category_name : tr("Sans catégorie"), color: e.mine ? colorOf(e.category_color) : "ardoise", count: 0 };
    got.count++;
    out.set(key, got);
  }
  const rank = (k: string) => (k === "recues" ? 2 : k === "c0" ? 1 : 0);
  return [...out.values()].sort((a, b) => rank(a.key) - rank(b.key) || a.name.localeCompare(b.name, "fr"));
}

/** L'entrée peut faire un compte : elle porte un identifiant d'un mot, comme le veut une machine (ADR 0342). */
export function hasLogin(e: Pick<VaultEntry, "login">): boolean {
  return /^\S{1,64}$/.test(e.login.trim());
}

// ── Le champ ─────────────────────────────────────────────────────────

/** Ce que montre le champ : l'entrée, sa sorte et son identifiant. `user` : l'identifiant que le serveur dit du compte,
 *  pour une entrée qu'on ne voit pas (celle du propriétaire, à qui administre une machine partagée). */
function chosenMarkup(e: VaultEntry | undefined, id: number, user = ""): string {
  const chev = ico("chev-down", "sm");
  if (!id) return `<span class="sv-pick-ph">${tr`— une entrée du coffre —`}</span>${chev}`;
  if (!e) return `<span class="sv-pick-txt"><b class="muted">${tr`Une entrée du coffre (n° ${id})`}</b>${user ? `<small><code>${h(user)}</code></small>` : ""}</span>${chev}`;
  const login = hasLogin(e) ? `<code>${h(e.login.trim())}</code>` : `<span class="sv-pick-warn">${tr`sans identifiant`}</span>`;
  const more = [kindWords(e.kind), e.mine ? "" : tr`de ${h(e.owner_name)}`].filter(Boolean).join(" · ");
  return `${entryAvatar(e)}<span class="sv-pick-txt"><b>${h(e.name)}</b><small>${login} · ${more}</small></span>${chev}`;
}

/** Le champ d'une entrée du coffre : `attrs` va sur la valeur (un `<input type="hidden">`, lu par `.value`) ; `user` :
 *  l'identifiant que le serveur dit du compte (voir `chosenMarkup`). */
export function entryField(entries: readonly VaultEntry[], chosen: number, attrs: string, user = ""): string {
  return `<div class="sv-pick" data-pick-field data-user="${h(user)}"><input type="hidden" ${attrs} value="${chosen || 0}"><button type="button" class="sv-pick-btn" data-pick-open aria-haspopup="listbox" aria-expanded="false" aria-label="${tr`Son entrée du coffre : son identifiant et son secret`}">${chosenMarkup(entries.find((e) => e.id === chosen), chosen, user)}</button></div>`;
}

/** Redessine les champs sous `root` quand les entrées arrivent (le choix fait reste), et la liste s'il en est une
 *  d'ouverte : elle attendait le coffre. */
export function refreshEntryFields(root: ParentNode, entries: readonly VaultEntry[]): void {
  for (const field of $$<HTMLElement>("[data-pick-field]", root)) {
    const id = Number(field.querySelector<HTMLInputElement>("input")?.value ?? 0);
    const btn = field.querySelector<HTMLElement>("[data-pick-open]");
    if (btn) btn.innerHTML = chosenMarkup(entries.find((e) => e.id === id), id, field.dataset.user ?? "");
  }
  openPop?.repaint();
}

// ── La liste ─────────────────────────────────────────────────────────

export interface PickerOptions {
  /** Les entrées ; `null` : le coffre se lit encore. */
  entries: () => readonly VaultEntry[] | null;
  near: () => PickNear;
  /** Après un choix : `field` est le champ. */
  picked?: (field: HTMLElement, e: VaultEntry) => void;
}

function itemMarkup(e: VaultEntry, chosen: number, sel: boolean): string {
  const ok = hasLogin(e);
  const login = ok ? `<code>${h(e.login.trim())}</code>` : `<span class="sv-pick-warn">${tr`sans identifiant : ajoute-le dans le coffre`}</span>`;
  const bits = [login, kindWords(e.kind), e.mine ? (e.category ? h(e.category_name) : "") : tr`de ${h(e.owner_name)}`, e.sites[0] ? h(siteHost(e.sites[0])) : ""].filter(Boolean);
  return `<button type="button" class="sv-pick-it${sel ? " on" : ""}${ok ? "" : " off"}" role="option" aria-selected="${e.id === chosen}"${ok ? "" : ' aria-disabled="true"'} data-pick-id="${e.id}">${entryAvatar(e)}
    <span class="sv-pick-txt"><b>${h(e.name)}</b><small>${bits.join(" · ")}</small></span>${e.id === chosen ? ico("check", "sm") : ""}</button>`;
}

let openPop: { el: HTMLElement; close: () => void; repaint: () => void } | null = null;

/** Ferme la liste ouverte (la fenêtre qui la porte se ferme, ou un autre champ s'ouvre). */
export function closeEntryPicker(): void {
  openPop?.close();
}

/** Les champs d'entrée sous `root` (délégués : ils survivent aux rendus). */
export function bindEntryPicker(root: HTMLElement, opts: PickerOptions): void {
  root.addEventListener("click", (ev) => {
    const btn = (ev.target as Element).closest?.<HTMLElement>("[data-pick-open]");
    const field = btn?.closest<HTMLElement>("[data-pick-field]");
    if (!btn || !field || !root.contains(btn)) return;
    if (openPop && btn.getAttribute("aria-expanded") === "true") return closeEntryPicker();
    open(field, btn, opts);
  });
}

function open(field: HTMLElement, btn: HTMLElement, opts: PickerOptions): void {
  closeEntryPicker();
  const value = field.querySelector<HTMLInputElement>("input")!;
  const chosen = Number(value.value) || 0;
  const f: PickFilter = { q: "", kind: "", category: "" };
  let sel = 0;
  let shown: VaultEntry[] = [];
  const el = document.createElement("div");
  el.className = "sv-pick-pop";
  el.setAttribute("role", "dialog");
  el.setAttribute("aria-label", tr("Une entrée du coffre"));
  document.body.appendChild(el);
  btn.setAttribute("aria-expanded", "true");

  const paintList = () => {
    const box = $<HTMLElement>("[data-pick-list]", el);
    if (!box) return;
    const all = opts.entries();
    if (!all) {
      box.innerHTML = `<p class="sv-pick-none">${tr`Lecture du coffre…`}</p>`;
      return;
    }
    if (!all.length) {
      box.innerHTML = `<p class="sv-pick-none">${tr`Ton coffre n'a ni mot de passe, ni clé SSH, ni clé d'API dont un compte puisse se servir (une carte qu'on te tend ne sert pas). Génère une clé SSH, ou range l'entrée dans le coffre.`}</p>`;
      return;
    }
    const got = pickEntries(all, f, opts.near());
    shown = [...got.near, ...got.rest];
    sel = Math.max(0, Math.min(sel, shown.length - 1));
    if (shown[sel] && !hasLogin(shown[sel])) sel = Math.max(0, shown.findIndex(hasLogin));  // la surbrillance va à ce qui se choisit
    if (!shown.length) {
      box.innerHTML = `<p class="sv-pick-none">${tr`Aucune entrée ne correspond${f.q.trim() ? tr` à « ${h(f.q.trim())} »` : ""}.`}</p>`;
      return;
    }
    let i = 0;
    const part = (title: string, list: VaultEntry[]) => (list.length ? `${title ? `<div class="sv-pick-h">${h(title)}</div>` : ""}${list.map((e) => itemMarkup(e, chosen, i++ === sel)).join("")}` : "");
    box.innerHTML = got.near.length ? part(tr("Pour cette machine"), got.near) + part(got.rest.length ? tr("Les autres") : "", got.rest) : part("", got.rest);
    box.querySelector(".sv-pick-it.on")?.scrollIntoView({ block: "nearest" });
  };

  const paintFilters = () => {
    const box = $<HTMLElement>("[data-pick-filters]", el);
    const all = opts.entries();
    if (!box) return;
    if (!all?.length) {
      box.innerHTML = "";
      return;
    }
    const kinds = PICK_KINDS.filter(([k]) => all.some((e) => e.kind === k));
    const cats = pickCategories(all);
    box.innerHTML = `${kinds.length > 1 ? `<div class="seg" data-seg="sv-pick-kind" role="group" aria-label="${tr`Sa sorte`}"><button type="button" data-v="" aria-pressed="${!f.kind}">${tr`Toutes`}</button>${kinds.map(([k, label]) =>
      `<button type="button" data-v="${k}" aria-pressed="${f.kind === k}">${h(label)} <span class="cnt">${all.filter((e) => e.kind === k).length}</span></button>`).join("")}</div>` : ""}
      ${cats.length > 1 ? `<div class="sv-pick-cats" role="group" aria-label="${tr`Sa catégorie`}">${cats.map((c) =>
        `<button type="button" class="sv-pick-cat" data-pick-cat="${h(c.key)}" aria-pressed="${f.category === c.key}" style="--c:var(--cf-${c.color})">${c.key === "recues" ? ico("users", "xs") : "<i></i>"}${h(c.name)} <span class="cnt">${c.count}</span></button>`).join("")}</div>` : ""}`;
  };

  el.innerHTML = `<label class="search sv-pick-q">${ico("search", "sm")}<input type="search" placeholder="${tr`Un nom, un identifiant, un site…`}" data-pick-q maxlength="120" autocomplete="off" spellcheck="false"></label>
    <div class="sv-pick-filters" data-pick-filters></div><div class="sv-pick-list" role="listbox" data-pick-list></div>`;
  paintFilters();
  paintList();

  const place = () => {
    const r = btn.getBoundingClientRect();
    const w = Math.max(r.width, Math.min(420, innerWidth - 16));
    el.style.width = `${w}px`;
    el.style.left = `${Math.max(8, Math.min(r.left, innerWidth - w - 8))}px`;
    const below = innerHeight - r.bottom - 14;
    const above = r.top - 14;
    const up = below < 280 && above > below;
    el.style.maxHeight = `${Math.min(440, up ? above : below)}px`;
    el.style.top = up ? "" : `${r.bottom + 4}px`;
    el.style.bottom = up ? `${innerHeight - r.top + 4}px` : "";
  };
  place();
  const search = $<HTMLInputElement>("[data-pick-q]", el)!;
  search.focus();

  const choose = (e: VaultEntry | undefined) => {
    if (!e || !hasLogin(e)) return;
    value.value = String(e.id);
    btn.innerHTML = chosenMarkup(e, e.id);
    close();
    btn.focus();
    opts.picked?.(field, e);
  };
  const outside = (ev: Event) => {
    const t = ev.target as Node;
    if (!el.contains(t) && !btn.contains(t)) close();
  };
  const moved = (ev: Event) => {
    if (!el.contains(ev.target as Node)) close();
  };
  function close(): void {
    el.remove();
    btn.setAttribute("aria-expanded", "false");
    document.removeEventListener("mousedown", outside, true);
    window.removeEventListener("scroll", moved, true);
    window.removeEventListener("resize", close);
    if (openPop?.el === el) openPop = null;
  }
  // le coffre arrive après l'ouverture : `refreshEntryFields` la redessine
  openPop = { el, close, repaint: () => { paintFilters(); paintList(); } };
  document.addEventListener("mousedown", outside, true);
  window.addEventListener("scroll", moved, true);
  window.addEventListener("resize", close);

  search.addEventListener("input", () => {
    f.q = search.value;
    sel = 0;
    paintList();
  });
  el.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopPropagation();  // la fenêtre qui porte le champ reste ouverte
      close();
      btn.focus();
    } else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      if (!shown.some(hasLogin)) return;
      ev.preventDefault();
      do sel = (sel + (ev.key === "ArrowDown" ? 1 : shown.length - 1)) % shown.length;
      while (!hasLogin(shown[sel]!));
      paintList();
    } else if (ev.key === "Enter" && ev.target === search) {
      ev.preventDefault();
      choose(shown[sel]);
    }
  });
  el.addEventListener("mika:seg", (ev) => {
    const det = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (det.name !== "sv-pick-kind") return;
    f.kind = det.value as PickFilter["kind"];
    sel = 0;
    paintList();
  });
  el.addEventListener("click", (ev) => {
    const t = ev.target as Element;
    const cat = t.closest<HTMLElement>("[data-pick-cat]");
    if (cat) {
      f.category = f.category === cat.dataset.pickCat ? "" : cat.dataset.pickCat ?? "";
      sel = 0;
      paintFilters();
      paintList();
      search.focus();
      return;
    }
    const it = t.closest<HTMLElement>("[data-pick-id]");
    if (it) choose(shown.find((e) => e.id === Number(it.dataset.pickId)));
  });
}
