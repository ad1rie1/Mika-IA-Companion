/**
 * Créer ou modifier une entrée, et le générateur — les fenêtres de la maquette validée (`maquette/ecrans/coffre.js` :
 * `formEntree`, `generateur`). Une modification n'envoie que ce qui a changé (`entryChange`, pur) : une valeur laissée
 * vide reste celle d'avant, scellée sur le serveur — le formulaire n'en reçoit aucune. Ce qui règle l'entrée (sa clé
 * pour le code, sa catégorie, ses sites, le niveau de Mika) n'est offert qu'à son propriétaire. Les champs secrets ne
 * se proposent pas au gestionnaire de mots de passe du navigateur (`autocomplete="new-password"`).
 */
import { tr } from "../../lang/tr";
import { ApiError } from "../../api/moi";
import {
  createEntry,
  editEntry,
  generatePassword,
  VAULT_LIMITS,
  type EntryDraft,
  type FieldDraft,
  type Recipe,
  type VaultEntry,
  type VaultKind,
  type VaultLevel,
  type VaultSheet,
  type VaultSummary,
} from "../../api/vault";
import { h } from "../../shell/dom";
import { closeModal, openModal, toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { failureText, newNonce } from "../../shared/kit";
import { copyPlain } from "./secrets";
import { colored, entryAvatar, iconPicker } from "./view";
import { LEVELS, STRENGTH } from "./words";

/** Les sortes qu'on tape : une clé SSH se génère ou s'importe (Serveurs, Paramètres › Serveurs), jamais ici. */
type TypedKind = Exclude<VaultKind, "ssh">;
const KIND_ICONS: Record<TypedKind, "user" | "key" | "file"> = { login: "user", cle: "key", note: "file" };
const KIND_LABELS: Record<TypedKind, string> = { login: tr("Identifiant"), cle: tr("Clé d'API"), note: tr("Note sécurisée") };

/** Les sites tapés (« edf.fr, *.edf.fr ») : séparés par des virgules ou des espaces, sans doublon. */
export function parseSites(raw: string): string[] {
  const out: string[] = [];
  for (const s of raw.split(/[\s,;]+/)) {
    const t = s.trim();
    if (t && !out.includes(t)) out.push(t);
  }
  return out;
}

/** Ce que le formulaire tient au moment d'enregistrer. */
export interface FormState {
  kind: VaultKind;
  name: string;
  key: string;
  category: number;
  login: string;
  /** Vide : la valeur ne change pas (en modifiant). */
  secret: string;
  sites: string;
  /** Vide : les notes ne changent pas (en modifiant) ; `dropNotes` les retire. */
  notes: string;
  dropNotes: boolean;
  totp: string;
  dropTotp: boolean;
  fields: FieldDraft[];
  /** `cat` : celui de sa catégorie. */
  level: VaultLevel | "cat";
  /** Son icône (ADR 0330) ; vide : ses initiales. */
  icon: string;
}

/** Ce qu'une entrée neuve envoie (pur). */
export function entryDraft(s: FormState): EntryDraft {
  const d: EntryDraft = { kind: s.kind, name: s.name.trim(), category: s.category };
  if (s.key.trim()) d.key = s.key.trim().toLowerCase();
  if (s.kind === "login" && s.login.trim()) d.login = s.login.trim();
  if (s.secret) d.secret = s.secret;
  if (s.kind !== "note") {
    const sites = parseSites(s.sites);
    if (sites.length) d.sites = sites;
  }
  if (s.notes.trim()) d.notes = s.notes;
  if (s.kind === "login" && s.totp.trim()) d.totp = s.totp.trim();
  const fields = s.fields.filter((f) => f.name.trim());
  if (fields.length) d.fields = fields.map((f) => ({ name: f.name.trim(), value: f.value ?? "", sealed: f.sealed }));
  if (s.level !== "cat") d.level = s.level;
  if (s.icon) d.icon = s.icon;
  return d;
}

/** La signature des champs en plus, pour savoir s'ils ont changé. */
function fieldsSig(fields: readonly FieldDraft[]): string {
  return JSON.stringify(fields.map((f) => [f.id ?? 0, f.name.trim(), f.sealed, f.value ?? null]));
}

/** Ce qu'une modification envoie : seulement ce qui a changé ; ce qui règle l'entrée, seulement à son propriétaire
 *  (pur). */
export function entryChange(before: VaultSheet, s: FormState, owner: boolean): EntryDraft {
  const d: EntryDraft = {};
  if (s.name.trim() !== before.name) d.name = s.name.trim();
  if (before.kind === "login" && s.login.trim() !== before.login) d.login = s.login.trim();
  if (s.secret) d.secret = s.secret;
  if (s.dropNotes) d.notes = "";
  else if (s.notes.trim()) d.notes = s.notes;
  if (before.kind === "login") {
    if (s.dropTotp) d.totp = "";
    else if (s.totp.trim()) d.totp = s.totp.trim();
  }
  const kept: FieldDraft[] = before.fields.map((f) => ({ id: f.id, name: f.name, sealed: f.sealed, ...(f.sealed ? {} : { value: f.value }) }));
  const fields = s.fields.filter((f) => f.name.trim()).map((f) => ({ ...f, name: f.name.trim() }));
  if (fieldsSig(fields) !== fieldsSig(kept)) d.fields = fields;
  // l'icône, comme le nom : à qui peut la modifier
  if (s.icon !== (before.icon ?? "")) d.icon = s.icon;
  if (owner) {
    if (s.key.trim().toLowerCase() !== before.key) d.key = s.key.trim().toLowerCase();
    if (s.category !== before.category) d.category = s.category;
    if (before.kind !== "note" && parseSites(s.sites).join(" ") !== before.sites.join(" ")) d.sites = parseSites(s.sites);
    const level = s.level === "cat" ? "" : s.level;
    if (level !== before.level_own) d.level = level;
  }
  return d;
}

// ── Le générateur ─────────────────────────────────────────────────────

const GEN_DEFAULT: Required<Pick<Recipe, "kind" | "length" | "upper" | "digits" | "symbols" | "words">> = {
  kind: "caracteres", length: 20, upper: true, digits: true, symbols: true, words: 5,
};

/** Un mot de passe neuf, tiré par le serveur, avec la recette par défaut (20 caractères). */
export async function drawDefault(): Promise<string> {
  return (await generatePassword({ ...GEN_DEFAULT })).value;
}

/**
 * Le générateur (« Générer » de la barre de titre, ou depuis une entrée) : chaque réglage tire une valeur neuve sur le
 * serveur (rien n'en est gardé) ; « Copier » la copie (le presse-papier se vide après `hideAfter`) ; « Utiliser » la
 * pose dans le formulaire qui l'a ouvert.
 */
export function openGenerator(summary: VaultSummary | null, use?: (value: string) => void): void {
  const o = { ...GEN_DEFAULT };
  const [lenMin, lenMax] = summary?.generator.length ?? [8, 128];
  const [wMin, wMax] = summary?.generator.words ?? [3, 12];
  const hideAfter = summary?.hide_after_s ?? 30;
  const sw = (k: "upper" | "digits" | "symbols", label: string) =>
    `<label class="row cf-sw"><span class="switch"><input type="checkbox" data-g="${k}"${o[k] ? " checked" : ""}><i></i></span>${h(label)}</label>`;
  const el = openModal({
    title: tr("Générer un mot de passe"),
    size: "narrow",
    body: `<div class="cf-gen"><div class="seg" data-seg="cf-gen-mode" role="group"><button type="button" data-v="caracteres" aria-pressed="true">${tr`Caractères`}</button><button type="button" data-v="phrase" aria-pressed="false">${tr`Phrase de passe`}</button></div>
      <div class="cf-gen-out mono" data-gen-out aria-live="polite"></div><div class="cf-force"><span class="cf-bar ok" data-gen-bar><i style="width:100%"></i></span><span class="small muted" data-gen-force></span></div>
      <div data-gen-car><label class="field"><span>${tr`Longueur · <b data-gen-long>${o.length}</b>`}</span><input type="range" min="${lenMin}" max="${Math.min(lenMax, 64)}" value="${o.length}" data-g="length"></label>
        <div class="cf-gen-sw">${sw("upper", tr("Majuscules"))}${sw("digits", tr("Chiffres"))}${sw("symbols", tr("Symboles"))}</div></div>
      <div data-gen-phrase hidden><label class="field"><span>${tr`Mots · <b data-gen-mots>${o.words}</b>`}</span><input type="range" min="${wMin}" max="${wMax}" value="${o.words}" data-g="words"></label>
        <div class="cf-gen-sw">${sw("upper", tr("Une majuscule"))}${sw("digits", tr("Un nombre"))}</div></div>
      <p class="small muted">${tr`Tiré sur le serveur ; rien n'en est gardé tant que tu ne l'enregistres pas. Quand Mika en range un, elle ne le voit pas.`}</p></div>`,
    foot: `<button class="btn" type="button" data-g-again>${ico("refresh", "sm")}${tr`Un autre`}</button><span class="grow"></span><button class="btn" type="button" data-g-copy>${ico("copy", "sm")}${tr`Copier`}</button>${use ? `<button class="btn primary" type="button" data-g-use>${tr`Utiliser`}</button>` : ""}`,
  });
  const scrim = el.parentElement!;
  let value = "";
  let seq = 0;
  let pause = 0;
  const out = el.querySelector<HTMLElement>("[data-gen-out]")!;
  const loadDraw = async () => {
    const mine = ++seq;
    try {
      const got = await generatePassword({ ...o });
      if (mine !== seq || !scrim.isConnected) return;
      value = got.value;
      out.innerHTML = colored(got.value);
      const s = got.strength ? STRENGTH[got.strength] : null;
      const bar = el.querySelector<HTMLElement>("[data-gen-bar]")!;
      bar.className = `cf-bar ${s ? s[1] : "ok"}`;
      bar.querySelector("i")!.setAttribute("style", `width:${s ? s[2] : 100}%`);
      el.querySelector<HTMLElement>("[data-gen-force]")!.textContent = `${s ? s[0] : "—"} · ${o.kind === "phrase" ? tr`${o.words} mots` : tr`${o.length} caractères`}`;
    } catch (err) {
      if (mine !== seq) return;
      value = "";
      out.textContent = failureText(err);
    }
  };
  el.addEventListener("input", (e) => {
    const t = e.target as HTMLInputElement;
    const k = t.dataset.g as keyof typeof o | undefined;
    if (!k) return;
    if (t.type === "checkbox") (o as Record<string, unknown>)[k] = t.checked;
    else (o as Record<string, unknown>)[k] = Number(t.value);
    el.querySelector<HTMLElement>("[data-gen-long]")!.textContent = String(o.length);
    el.querySelector<HTMLElement>("[data-gen-mots]")!.textContent = String(o.words);
    // les deux jeux d'interrupteurs disent les mêmes réglages
    el.querySelectorAll<HTMLInputElement>(`input[data-g="${k}"][type="checkbox"]`).forEach((x) => { x.checked = !!o[k]; });
    window.clearTimeout(pause);
    pause = window.setTimeout(() => void loadDraw(), 180);
  });
  el.addEventListener("mika:seg", (e) => {
    const d = (e as CustomEvent<{ name: string; value: string }>).detail;
    if (d.name !== "cf-gen-mode") return;
    o.kind = d.value === "phrase" ? "phrase" : "caracteres";
    el.querySelector<HTMLElement>("[data-gen-car]")!.hidden = o.kind !== "caracteres";
    el.querySelector<HTMLElement>("[data-gen-phrase]")!.hidden = o.kind === "caracteres";
    void loadDraw();
  });
  scrim.querySelector("[data-g-again]")?.addEventListener("click", () => void loadDraw());
  scrim.querySelector("[data-g-copy]")?.addEventListener("click", async () => {
    if (!value) return;
    const ok = await copyPlain(value, hideAfter);
    toast(ok ? tr`Copié · le presse-papier se vide dans ${hideAfter} s` : tr("Le navigateur n'a pas permis de copier."), { ico: ok ? "copy" : "alert" });
  });
  scrim.querySelector("[data-g-use]")?.addEventListener("click", () => {
    if (!value || !use) return;
    const v = value;
    closeModal(el);
    use(v);
  });
  void loadDraw();
}

// ── Créer, modifier ───────────────────────────────────────────────────

export interface EntryFormOptions {
  summary: VaultSummary;
  /** L'entrée à modifier ; `null` : une neuve. */
  entry: VaultSheet | null;
  /** La catégorie d'une entrée neuve (celle de la vue). */
  category?: number;
  /** Ouvrir sur un mot de passe neuf (« Changer le mot de passe »), ou sur le code 2FA (« Ajouter le code 2FA »). */
  focus?: "generate" | "totp";
  saved: (entry: VaultEntry, message: string) => void;
}

interface FieldRow extends FieldDraft {
  /** Une ligne neuve, ou un champ déjà là dont on n'a pas la valeur (scellé). */
  hasValue: boolean;
}

/** Un QR code d'une capture (le code 2FA d'un site) : lu par le navigateur, quand il sait le faire. */
async function readQr(file: File): Promise<string> {
  const Detector = (globalThis as { BarcodeDetector?: new (o: { formats: string[] }) => { detect(i: ImageBitmapSource): Promise<{ rawValue: string }[]> } }).BarcodeDetector;
  if (!Detector) throw new Error(tr("Ce navigateur ne lit pas les QR codes : colle la clé secrète, ou l'adresse otpauth:// que le site donne sous le QR code."));
  const bitmap = await createImageBitmap(file);
  const found = await new Detector({ formats: ["qr_code"] }).detect(bitmap);
  const raw = found.find((f) => f.rawValue)?.rawValue ?? "";
  if (!raw) throw new Error(tr("Aucun QR code lisible sur cette image."));
  return raw;
}

export function openEntryForm(opts: EntryFormOptions): void {
  const x = opts.entry;
  const owner = !x || x.mine;
  const cats = opts.summary.categories;
  let kind: VaultKind = x?.kind ?? "login";
  let level: VaultLevel | "cat" = x ? (x.level_own || "cat") : "cat";
  let icon = x?.icon ?? "";
  const firstCat = opts.category !== undefined && (opts.category === 0 || cats.some((c) => c.id === opts.category)) ? opts.category : cats[0]?.id ?? 0;
  const rows: FieldRow[] = (x?.fields ?? []).map((f) => ({ id: f.id, name: f.name, sealed: f.sealed, value: f.sealed ? undefined : f.value, hasValue: !f.sealed }));
  
  const option = (v: number, label: string, on: boolean) => `<option value="${v}"${on ? " selected" : ""}>${h(label)}</option>`;
  const catSelect = `<select data-f="category">${cats.map((c) => option(c.id, c.name, (x ? x.category : firstCat) === c.id)).join("")}${option(0, tr("Hors catégorie"), (x ? x.category : firstCat) === 0)}</select>`;
  const el = openModal({
    title: x ? tr`Modifier « ${x.name} »` : tr("Nouvelle entrée"),
    size: "wide",
    body: `<form class="cf-form" autocomplete="off" data-cf-form novalidate>
      ${x ? "" : `<div class="seg" data-seg="cf-sorte" role="group" aria-label="${tr`Sorte`}">${(Object.keys(KIND_LABELS) as TypedKind[]).map((k) =>
        `<button type="button" data-v="${k}" aria-pressed="${k === kind}">${ico(KIND_ICONS[k], "xs")}${h(KIND_LABELS[k])}</button>`).join("")}</div>`}
      <div class="cf-form-grid">
        <div class="field"><span>${tr`Nom`}</span><span class="cf-nom-ico"><button type="button" class="cf-av-btn" data-f-icon title="${tr`Choisir son icône`}" aria-label="${tr`Choisir son icône`}" aria-expanded="false"><span data-f-avatar></span><span class="cf-av-pen">${ico("chev-down", "xs")}</span></button>
          <input class="grow" data-f="name" value="${h(x?.name ?? "")}" maxlength="${VAULT_LIMITS.name}" placeholder="${tr`EDF, le Wi-Fi de la maison…`}" autocomplete="off" aria-label="${tr`Nom`}" required></span></div>
        ${owner ? `<label class="field"><span>${tr`Catégorie`}</span>${catSelect}</label>` : '<span></span>'}
        <div class="field span2" data-f-icons hidden><span>${tr`Icône`} <small class="muted">· ${tr`dans la couleur de sa catégorie`}</small></span><div data-f-picker></div></div>
        <label class="field" data-pour="login"><span>${tr`Identifiant`}</span><input data-f="login" value="${h(x?.login ?? "")}" maxlength="${VAULT_LIMITS.login}" placeholder="${tr`adresse e-mail, nom d'utilisateur…`}" autocomplete="off"></label>
        <label class="field" data-pour="login cle"><span data-f-secret-label>${kind === "cle" ? tr("Clé") : tr("Mot de passe")}</span><span class="unit"><input type="password" class="mono" data-f="secret" maxlength="${VAULT_LIMITS.secret}" autocomplete="new-password" spellcheck="false" placeholder="${x && x.has_secret ? h(tr("Inchangé — écris pour remplacer")) : ""}">
          <button class="btn xs icon ghost" type="button" data-f-see title="${tr`Voir`}" aria-label="${tr`Voir ce que tu tapes`}">${ico("eye", "xs")}</button><button class="btn xs ghost" type="button" data-f-generate>${ico("refresh", "xs")}${tr`Générer`}</button></span></label>
        ${owner ? `<label class="field span2" data-pour="login cle"><span>${tr`Sites où il peut partir`}</span><input class="mono" data-f="sites" value="${h((x?.sites ?? []).join(", "))}" placeholder="${tr`edf.fr, *.edf.fr`}" autocomplete="off" spellcheck="false"><small class="muted">${tr`Une app ne l'envoie que là. L'extension ne le remplira que là.`}</small></label>` : ""}
        <div class="field span2" data-pour="login"><span>${tr`Code 2FA`}</span><span class="row"><input class="mono grow" type="password" data-f="totp" maxlength="${VAULT_LIMITS.totp}" autocomplete="new-password" spellcheck="false" placeholder="${x?.has_totp ? h(tr("Inchangé (scellé) — écris pour remplacer")) : tr("la clé secrète, ou l'adresse otpauth://…")}">
          <button class="btn sm" type="button" data-f-qr>${ico("qr", "sm")}${tr`Lire un QR code`}</button><input type="file" accept="image/*" data-f-qr-file hidden></span>
          ${x?.has_totp ? `<label class="row small cf-sw"><span class="switch"><input type="checkbox" data-f="dropTotp"><i></i></span>${tr`Retirer le code 2FA`}</label>` : ""}</div>
        <label class="field span2" data-pour="note"><span>${tr`Note`}</span><textarea rows="5" data-f="noteText" maxlength="${VAULT_LIMITS.secret}" placeholder="${x && x.kind === "note" ? h(tr("Inchangée (scellée) — écris pour remplacer")) : tr("Scellée, comme un mot de passe.")}"></textarea></label>
        <div class="field span2" data-pour="login cle"><span>${tr`Notes`}</span><textarea rows="2" data-f="notes" maxlength="${VAULT_LIMITS.secret}" placeholder="${x?.has_notes ? h(tr("Inchangées (scellées) — écris pour remplacer")) : tr("Scellées.")}"></textarea>
          ${x?.has_notes ? `<label class="row small cf-sw"><span class="switch"><input type="checkbox" data-f="dropNotes"><i></i></span>${tr`Retirer les notes`}</label>` : ""}</div>
      </div>
      <div class="cf-champs" data-pour="login cle"><div class="row"><b class="small grow">${tr`Champs en plus`}</b><button class="btn xs" type="button" data-f-field>${ico("plus", "xs")}${tr`Ajouter un champ`}</button></div><div data-f-fields></div></div>
      ${owner ? `<div class="cf-form-mika"><b class="small">${ico("sparkle", "xs")}${tr`Pour Mika`}</b>
        <div class="seg mika" data-seg="cf-f-mika" role="group" aria-label="${tr`Ce que Mika en fait`}"><button type="button" data-v="cat" aria-pressed="${level === "cat"}">${tr`Comme la catégorie`}</button>${LEVELS.map((l) =>
          `<button type="button" data-v="${l.code}" aria-pressed="${l.code === level}">${ico(l.icon, "xs")}${h(l.label)}</button>`).join("")}</div>
        <label class="field"><span>${tr`Sa clé dans le code`}</span><span class="row"><code class="cf-code-pre">api.password("</code><input class="mono cf-cle" data-f="key" value="${h(x?.key ?? "")}" maxlength="${VAULT_LIMITS.key}" placeholder="${tr`tirée du nom`}" autocomplete="off" spellcheck="false"><code class="cf-code-pre">")</code></span></label></div>` : ""}
      <p class="cf-err" data-f-error hidden></p>
    </form>`,
    foot: `<span class="small muted grow">${x ? (x.has_secret ? tr("L'ancienne valeur reste dans ses versions.") : tr("Ce que tu laisses vide ne change pas.")) : tr("Tout est scellé dès l'enregistrement.")}</span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-f-ok>${tr`Enregistrer`}</button>`,
  });
  el.classList.add("cf-modal");
  const scrim = el.parentElement!;
  const q = <T extends HTMLElement = HTMLInputElement>(sel: string) => el.querySelector<T>(sel);
  const showKind = (k: VaultKind) => {
    kind = k;
    el.querySelectorAll<HTMLElement>("[data-pour]").forEach((n) => { n.hidden = !(n.dataset.pour ?? "").split(" ").includes(k); });
    const label = q<HTMLElement>("[data-f-secret-label]");
    if (label) label.textContent = k === "cle" ? tr("Clé") : tr("Mot de passe");
  };
  const paintFields = () => {
    const box = q<HTMLElement>("[data-f-fields]")!;
    box.innerHTML = rows.length
      ? rows.map((f, i) => `<div class="cf-champ" data-row="${i}"><input value="${h(f.name)}" data-fr="name" maxlength="${VAULT_LIMITS.fieldName}" placeholder="${tr`Code PIN, n° de client…`}" aria-label="${tr`Nom du champ`}" autocomplete="off">
          <input class="mono" type="${f.sealed ? "password" : "text"}" data-fr="value" value="${h(f.hasValue ? f.value ?? "" : "")}" placeholder="${f.hasValue ? "" : tr("inchangé (scellé)")}" aria-label="${tr`Valeur`}" autocomplete="${f.sealed ? "new-password" : "off"}" spellcheck="false">
          <label class="row small"><span class="switch"><input type="checkbox" data-fr="sealed"${f.sealed ? " checked" : ""}><i></i></span>${tr`scellé`}</label>
          <button class="btn xs icon ghost" type="button" data-fr-drop title="${tr`Retirer`}" aria-label="${tr`Retirer ce champ`}">${ico("x", "xs")}</button></div>`).join("")
      : `<p class="small muted">${tr`Un code PIN, un numéro de client, une question secrète…`}</p>`;
  };
  // l'icône : le rond à gauche du nom ouvre le jeu ; le nom, la sorte et la catégorie redessinent son aperçu
  const preview = () => {
    const cat = Number(q<HTMLSelectElement>('[data-f="category"]')?.value ?? x?.category ?? 0);
    return { kind, name: q('[data-f="name"]')?.value.trim() || "?", mine: owner, category_color: cats.find((c) => c.id === cat)?.color ?? "", icon };
  };
  const paintIcon = (picker: boolean) => {
    const p = preview();
    const avatar = q<HTMLElement>("[data-f-avatar]");
    if (avatar) avatar.innerHTML = entryAvatar(p);
    const box = q<HTMLElement>("[data-f-picker]");
    if (box && (picker || box.firstElementChild)) box.innerHTML = iconPicker(p, icon);
  };
  q<HTMLElement>("[data-f-icon]")?.addEventListener("click", (ev) => {
    const panel = q<HTMLElement>("[data-f-icons]")!;
    panel.hidden = !panel.hidden;
    (ev.currentTarget as HTMLElement).setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) paintIcon(true);
  });
  scrim.addEventListener("click", (ev) => {
    const b = (ev.target as Element).closest<HTMLElement>("[data-pick-ico]");
    if (!b || !el.contains(b)) return;
    icon = b.dataset.pickIco ?? "";
    paintIcon(true);
  });
  el.addEventListener("change", (ev) => { if ((ev.target as HTMLElement).matches('[data-f="category"]')) paintIcon(false); });
  el.addEventListener("input", (ev) => { if ((ev.target as HTMLElement).matches('[data-f="name"]')) paintIcon(false); });
  showKind(kind);
  paintFields();
  paintIcon(false);
  el.addEventListener("mika:seg", (ev) => {
    const d = (ev as CustomEvent<{ name: string; value: string }>).detail;
    if (d.name === "cf-sorte") {
      showKind(d.value as VaultKind);
      paintIcon(false);
    }
    if (d.name === "cf-f-mika") level = d.value as VaultLevel | "cat";
  });
  el.addEventListener("input", (ev) => {
    const t = ev.target as HTMLInputElement;
    const row = t.closest<HTMLElement>("[data-row]");
    if (!row || !t.dataset.fr) return;
    const f = rows[Number(row.dataset.row)];
    if (t.dataset.fr === "name") f.name = t.value;
    if (t.dataset.fr === "value") {
      f.value = t.value;
      f.hasValue = f.hasValue || t.value !== "";
      if (!f.hasValue) delete f.value;
    }
    if (t.dataset.fr === "sealed") {
      f.sealed = t.checked;
      const v = row.querySelector<HTMLInputElement>('[data-fr="value"]');
      if (v) v.type = t.checked ? "password" : "text";
    }
  });
  scrim.addEventListener("click", (ev) => {
    const b = (ev.target as Element).closest<HTMLElement>("[data-fr-drop]");
    if (!b) return;
    rows.splice(Number(b.closest<HTMLElement>("[data-row]")?.dataset.row), 1);
    paintFields();
  });
  q<HTMLElement>("[data-f-field]")?.addEventListener("click", () => {
    if (rows.length >= VAULT_LIMITS.fields) return;
    rows.push({ name: "", value: "", sealed: false, hasValue: true });
    paintFields();
    el.querySelector<HTMLInputElement>(`[data-row="${rows.length - 1}"] [data-fr="name"]`)?.focus();
  });
  const secret = q('[data-f="secret"]')!;
  q<HTMLElement>("[data-f-see]")?.addEventListener("click", () => { secret.type = secret.type === "password" ? "text" : "password"; });
  const generate = async (said: boolean) => {
    try {
      secret.value = await drawDefault();
      secret.type = "text";
      if (said) toast(tr("Un mot de passe neuf : enregistre pour le garder"), { ico: "refresh" });
    } catch (err) {
      toast(failureText(err), { ico: "alert" });
    }
  };
  q<HTMLElement>("[data-f-generate]")?.addEventListener("click", () => void generate(true));
  const qrFile = q('[data-f-qr-file]')!;
  q<HTMLElement>("[data-f-qr]")?.addEventListener("click", () => qrFile.click());
  qrFile.addEventListener("change", async () => {
    const file = qrFile.files?.[0];
    qrFile.value = "";
    if (!file) return;
    try {
      q('[data-f="totp"]')!.value = await readQr(file);
      toast(tr("QR code lu : enregistre pour garder le code 2FA"), { ico: "qr" });
    } catch (err) {
      toast(err instanceof Error ? err.message : tr("Ce QR code ne se lit pas."), { ico: "alert", duration: 6000 });
    }
  });
  const state = (): FormState => ({
    kind,
    name: q('[data-f="name"]')!.value,
    key: q('[data-f="key"]')?.value ?? x?.key ?? "",
    category: Number(q<HTMLSelectElement>('[data-f="category"]')?.value ?? x?.category ?? 0),
    login: q('[data-f="login"]')!.value,
    secret: kind === "note" ? q<HTMLTextAreaElement>('[data-f="noteText"]')!.value : secret.value,
    sites: q('[data-f="sites"]')?.value ?? (x?.sites ?? []).join(", "),
    notes: kind === "note" ? "" : q<HTMLTextAreaElement>('[data-f="notes"]')!.value,
    dropNotes: !!q('[data-f="dropNotes"]')?.checked,
    totp: q('[data-f="totp"]')!.value,
    dropTotp: !!q('[data-f="dropTotp"]')?.checked,
    fields: kind === "note" ? [] : rows.map((f) => ({ ...(f.id ? { id: f.id } : {}), name: f.name, sealed: f.sealed, ...(f.hasValue ? { value: f.value ?? "" } : {}) })),
    level,
    icon,
  });
  const error = q<HTMLElement>("[data-f-error]")!;
  const nonce = newNonce();
  let busy = false;
  el.querySelector("[data-f-ok]")?.addEventListener("click", async () => {
    if (busy) return;
    const s = state();
    if (!s.name.trim()) {
      error.hidden = false;
      error.textContent = tr("Donne-lui un nom.");
      q('[data-f="name"]')!.focus();
      return;
    }
    const body = x ? entryChange(x, s, owner) : entryDraft(s);
    if (x && !Object.keys(body).length) {
      closeModal(el);
      return;
    }
    busy = true;
    error.hidden = true;
    try {
      const done = x ? await editEntry(x.id, body) : await createEntry(body, nonce);
      closeModal(el);
      opts.saved(done.entry, done.message);
    } catch (err) {
      busy = false;
      error.hidden = false;
      const fields = err instanceof ApiError ? Object.values(err.fields).filter(Boolean) : [];
      error.textContent = err instanceof ApiError && err.status === 400 && fields.length && !err.message ? fields.join(" ") : failureText(err);
    }
  });
  if (opts.focus === "generate") void generate(false);
  if (opts.focus === "totp") window.setTimeout(() => q('[data-f="totp"]')?.focus(), 40);
}
