/**
 * Les gestes d'un écran d'une app (ADR 0322) : les clics, les cases, les formulaires, les filtres et les onglets de ce
 * que le kit a dessiné, branchés une fois sur la section de l'écran (des écouteurs délégués). Ce module touche au DOM ;
 * le rendu (`blocks.ts`, `forms.ts`) est pur.
 */
import type { AppField } from "../../api/apps";
import type { MenuEntry } from "./kit";

export interface KitGestures {
  /** Une action : l'exécuter, ou ouvrir son formulaire (`openForm`, ou s'il lui manque quelque chose). */
  act(action: string, args: Record<string, unknown>, openForm: boolean): void;
  /** Une case cochée ou décochée : son action, ses args et son nouvel état. */
  check(action: string, args: Record<string, unknown>, on: boolean, box: HTMLInputElement): void;
  /** Un formulaire envoyé : ses valeurs, ses args fixés compris. */
  submit(action: string, values: Record<string, unknown>, form: HTMLFormElement): void;
  close(): void;
  /** Les filtres de l'écran ont changé. */
  filter(values: Record<string, string>): void;
  /** Le chat s'ouvre, ce texte dans son champ (rien n'est envoyé). */
  chat(text: string): void;
  /** Les gestes d'une ligne, rangés sous ⋯ (un téléphone). */
  menu(anchor: HTMLElement, entries: MenuEntry[]): void;
  /** Les champs d'une action, pour lire un formulaire selon leurs types. */
  fields(action: string): readonly AppField[];
}

function args(el: Element): Record<string, unknown> {
  try {
    const got: unknown = JSON.parse(el.getAttribute("data-k-args") || "{}");
    return got && typeof got === "object" && !Array.isArray(got) ? (got as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** Les valeurs d'un formulaire : une case vaut vrai ou faux, le reste son texte (le serveur vérifie les types). */
export function formValues(form: HTMLFormElement, fields: readonly AppField[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    const els = Array.from(form.elements).filter((el): el is HTMLInputElement => (el as HTMLInputElement).name === f.key);
    if (!els.length) continue;
    if (f.type === "bool") out[f.key] = els.some((el) => el.checked);
    else if (els[0].type === "radio") {
      const on = els.find((el) => el.checked);
      if (on) out[f.key] = on.value;
    } else out[f.key] = els[0].value;
  }
  return out;
}

/** Ce qui manque d'abord dans un formulaire (un champ requis vide, la confirmation pas cochée) : il prend le focus. */
function missing(form: HTMLFormElement): HTMLElement | null {
  for (const el of Array.from(form.querySelectorAll<HTMLInputElement>("[required]"))) {
    if (el.type === "checkbox" ? !el.checked : !String(el.value).trim()) return el;
  }
  return null;
}

function selectTab(box: Element, key: string): boolean {
  const tabs = Array.from(box.querySelectorAll(":scope > .k-tabs-nav > [data-k-tab]"));
  if (!tabs.some((x) => x.getAttribute("data-k-tab") === key)) return false;
  tabs.forEach((x) => x.setAttribute("aria-selected", String(x.getAttribute("data-k-tab") === key)));
  box.querySelectorAll<HTMLElement>(":scope > [data-k-panel]").forEach((p) => {
    p.hidden = p.getAttribute("data-k-panel") !== key;
  });
  return true;
}

/** Les onglets choisis des blocs `tabs` d'un écran, dans l'ordre des blocs : un état du client, que l'écran relu (un
 *  geste, le direct) garde (`reopenTabs`). */
export function openTabs(root: ParentNode): string[] {
  return Array.from(root.querySelectorAll(".k-tabs"), (box) => box.querySelector(':scope > .k-tabs-nav > [aria-selected="true"]')?.getAttribute("data-k-tab") ?? "");
}

export function reopenTabs(root: ParentNode, keys: readonly string[]): void {
  Array.from(root.querySelectorAll(".k-tabs")).forEach((box, i) => {
    if (keys[i]) selectTab(box, keys[i]);
  });
}

export function wireKit(root: HTMLElement, g: KitGestures): void {
  root.addEventListener("click", (e) => {
    const t = (e.target as Element).closest?.("[data-k-act], [data-k-tab], [data-k-close], [data-k-menu], [data-k-chat]") as HTMLElement | null;
    if (!t || !root.contains(t)) return;
    if (t.hasAttribute("data-k-menu")) {
      e.preventDefault();
      e.stopPropagation();
      let entries: MenuEntry[] = [];
      try {
        entries = JSON.parse(t.getAttribute("data-k-menu") || "[]");
      } catch {
        entries = [];
      }
      g.menu(t, entries);
      return;
    }
    if (t.hasAttribute("data-k-tab")) {
      // un onglet d'un bloc `tabs` : chez le client seul, sans aller-retour
      const box = t.closest(".k-tabs");
      if (box) selectTab(box, t.getAttribute("data-k-tab") ?? "");
      return;
    }
    e.preventDefault();
    if (t.hasAttribute("data-k-close")) g.close();
    else if (t.hasAttribute("data-k-chat")) g.chat(t.getAttribute("data-k-chat") ?? "");
    else g.act(t.getAttribute("data-k-act") ?? "", args(t), t.hasAttribute("data-k-form"));
  });
  root.addEventListener("change", (e) => {
    const target = e.target as HTMLElement;
    const box = target.closest?.("[data-k-check]") as HTMLInputElement | null;
    if (box) {
      box.closest(".k-row")?.classList.toggle("fait", box.checked);
      g.check(box.getAttribute("data-k-check") ?? "", args(box), box.checked, box);
      return;
    }
    const f = target.closest?.("[data-k-filters]") as HTMLFormElement | null;
    if (f) {
      const values: Record<string, string> = {};
      for (const el of Array.from(f.elements) as HTMLInputElement[]) {
        if (!el.name) continue;
        if (el.type === "checkbox") {
          if (el.checked) values[el.name] = "true";
        } else if (el.type === "radio") {
          if (el.checked && el.value) values[el.name] = el.value;
        } else if (el.value.trim()) values[el.name] = el.value.trim();
      }
      g.filter(values);
    }
  });
  root.addEventListener("submit", (e) => {
    const f = (e.target as Element).closest?.("[data-k-submit]") as HTMLFormElement | null;
    if (!f) {
      if ((e.target as Element).closest?.("[data-k-filters]")) e.preventDefault();
      return;
    }
    e.preventDefault();
    const gap = missing(f);
    if (gap) {
      gap.focus();
      gap.closest(".k-field")?.classList.add("erreur");
      return;
    }
    const action = f.getAttribute("data-k-submit") ?? "";
    const confirm = f.querySelector<HTMLInputElement>('input[name="confirmer"]');
    g.submit(action, { ...args(f), ...formValues(f, g.fields(action)), ...(confirm ? { confirmer: confirm.checked } : {}) }, f);
  });
}

/** Les refus du serveur, champ par champ, posés dans le formulaire (le reste en tête de son pied). */
export function showFieldErrors(form: HTMLFormElement, fields: Record<string, string>, message: string): void {
  form.querySelectorAll(".k-ferr").forEach((el) => el.remove());
  form.querySelectorAll(".k-field.erreur").forEach((el) => el.classList.remove("erreur"));
  let placed = false;
  for (const [key, said] of Object.entries(fields)) {
    const box = form.querySelector<HTMLElement>(`[data-k-field="${CSS.escape(key)}"]`);
    if (!box) continue;
    box.classList.add("erreur");
    const small = document.createElement("small");
    small.className = "k-ferr";
    small.textContent = said;
    box.appendChild(small);
    placed = true;
  }
  const err = form.querySelector<HTMLElement>("[data-k-err]");
  if (err) {
    err.textContent = placed ? "" : message;
    err.hidden = placed || !message;
  }
}
