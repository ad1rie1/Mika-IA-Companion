/**
 * Ce que le Coffre dit en mots, et ses routes : les quatre niveaux de Mika et leur phrase, la santé, la force, une
 * ligne d'historique, les dates, l'adresse d'une vue, d'une entrée et de son onglet. Les mots sont ceux de la maquette
 * validée (`maquette/ecrans/coffre-donnees.js`, `coffre.js`) ; les codes, ceux de l'API (`protocole-moi/coffre.md`).
 * Pur : il se teste.
 */
import { labelled, many, quoted, tr } from "../../lang/tr";
import type { HistoryFilter, HistoryLine, VaultHealth, VaultLevel, VaultStrength } from "../../api/vault";
import { ICONS, type IconName } from "../../shell/icons";

export const ID = "coffre";

// ── Les niveaux de Mika ───────────────────────────────────────────────

/** Les quatre niveaux, dans leur ordre : libellé (celui du serveur, s'il le dit), icône, ce que ça veut dire. */
export const LEVELS: readonly { code: VaultLevel; label: string; icon: IconName; says: string }[] = [
  { code: "invisible", label: tr("Invisible"), icon: "eye-off", says: tr("Elle ignore que cette entrée existe. Une app qui la demande reçoit « introuvable ».") },
  { code: "connait", label: tr("Le connaît"), icon: "eye", says: tr("Elle voit le nom, les sites et l'identifiant, et peut te la faire passer. Elle ne s'en sert pas.") },
  { code: "accord", label: tr("Sur ton accord"), icon: "shield", says: tr("Elle s'en sert après ton accord, à chaque fois : une carte dans le chat.") },
  { code: "seule", label: tr("S'en sert seule"), icon: "bolt", says: tr("Elle s'en sert sans demander, par les apps que tu as acceptées et vers les sites de l'entrée seulement.") },
];

export function levelOf(code: string): (typeof LEVELS)[number] {
  return LEVELS.find((l) => l.code === code) ?? LEVELS[0];
}

// ── La santé, la force ────────────────────────────────────────────────

/** Ce que « À revoir » signale, dans l'ordre de gravité du serveur : libellé, ton, phrase. */
export const HEALTH: Readonly<Record<VaultHealth, readonly [string, "danger" | "warn" | "info", string]>> = {
  faible: [tr("Faible"), "danger", tr("Il se devine en quelques minutes.")],
  reutilise: [tr("Réutilisé"), "warn", tr("Le même mot de passe sert ailleurs dans ton coffre.")],
  ancien: [tr("Ancien"), "warn", tr("Pas changé depuis plus d'un an.")],
  "2fa": [tr("2FA possible"), "info", tr("Le site propose un code 2FA, et l'entrée n'en a pas.")],
  doublon: [tr("Doublon"), "warn", tr("Un import l'a laissée à revoir : une entrée semblable était déjà dans ton coffre.")],
};
export const HEALTH_ORDER: readonly VaultHealth[] = ["faible", "reutilise", "ancien", "2fa", "doublon"];

export function healthOf(flags: readonly string[]): VaultHealth[] {
  return HEALTH_ORDER.filter((k) => flags.includes(k));
}

export const STRENGTH: Readonly<Record<Exclude<VaultStrength, "">, readonly [string, "ok" | "warn" | "danger", number]>> = {
  forte: [tr("Fort"), "ok", 100],
  moyenne: [tr("Moyen"), "warn", 55],
  faible: [tr("Faible"), "danger", 20],
};

// ── Les catégories : leur icône et leur couleur, gardées ─────────────

/** Les couleurs d'une catégorie (les variables `--cf-<couleur>` de la feuille). */
export const COLORS = ["indigo", "bleu", "sarcelle", "vert", "ambre", "orange", "violet", "ardoise"] as const;
/** Les icônes qu'on choisit pour une catégorie. */
export const CATEGORY_ICONS: readonly IconName[] = ["user", "heart", "teams", "shield", "tag", "at", "code", "wifi", "globe", "server", "book", "star"];

/** Une couleur venue du serveur, gardée : une inconnue devient l'ardoise. */
export function colorOf(color: string | undefined | null): string {
  return (COLORS as readonly string[]).includes(color ?? "") ? String(color) : "ardoise";
}

/** Une icône venue du serveur, gardée : une inconnue devient le dossier. */
export function iconOf(name: string | undefined | null): IconName {
  return name && Object.prototype.hasOwnProperty.call(ICONS, name) ? (name as IconName) : "folder";
}

// ── L'icône d'une entrée (ADR 0330) ──────────────────────────────────

/** Le jeu fermé des icônes d'une entrée, par thème : son nom (celui que garde le serveur) et ce qu'elle dit. La
 *  maquette validée (`maquette/ecrans/coffre.js`, `ICONES_ENTREE`) ; Android lit les mêmes noms. */
export const ENTRY_ICONS: readonly (readonly [string, readonly (readonly [IconName, string])[]])[] = [
  [tr("Comptes et web"), [["globe", tr("Site web")], ["at", tr("Adresse")], ["mail", tr("Courrier")], ["chat", tr("Messagerie")], ["user", tr("Compte")], ["users", tr("Compte partagé")],
    ["key", tr("Clé")], ["lock", tr("Cadenas")], ["shield", tr("Bouclier")], ["link", tr("Lien")], ["cloud", tr("Nuage")], ["wifi", tr("Wi-Fi")]]],
  [tr("Argent et achats"), [["wallet", tr("Banque")], ["card", tr("Carte bancaire")], ["euro", tr("Argent")], ["receipt", tr("Facture")], ["chart-line", tr("Placements")],
    ["cart", tr("Boutique")], ["bag", tr("Achats")], ["basket", tr("Courses")], ["package", tr("Colis")], ["gift", tr("Cadeau")], ["tag", tr("Étiquette")]]],
  [tr("Travail et papiers"), [["briefcase", tr("Travail")], ["building", tr("Administration")], ["teams", tr("Équipe")], ["grad-cap", tr("Études")], ["book", tr("Livre")],
    ["calendar", tr("Agenda")], ["file", tr("Document")], ["newspaper", tr("Presse")], ["phone", tr("Téléphone")], ["video", tr("Visio")]]],
  [tr("Maison et santé"), [["home", tr("Maison")], ["heart", tr("Famille")], ["paw", tr("Animaux")], ["tree", tr("Jardin")], ["bulb", tr("Énergie")], ["bolt", tr("Électricité")],
    ["heart-pulse", tr("Santé")], ["pill", tr("Pharmacie")], ["bed", tr("Hôtel")], ["utensils", tr("Restaurant")], ["coffee", tr("Café")]]],
  [tr("Sorties et voyages"), [["plane", tr("Avion")], ["car", tr("Voiture")], ["bike", tr("Vélo")], ["compass", tr("Voyage")], ["pin", tr("Lieu")], ["film", tr("Films")],
    ["tv", tr("Télévision")], ["music", tr("Musique")], ["gamepad", tr("Jeux")], ["camera", tr("Photo")], ["trophy", tr("Sport")], ["dumbbell", tr("Salle de sport")]]],
  [tr("Technique"), [["code", tr("Code")], ["terminal", tr("Terminal")], ["server", tr("Serveur")], ["monitor", tr("Ordinateur")], ["plug", tr("Service")], ["wrench", tr("Outil")],
    ["puzzle", tr("Extension")], ["qr", tr("QR code")], ["rss", tr("Flux")], ["mic", tr("Micro")], ["star", tr("Étoile")], ["sparkle", tr("Autre")]]],
];

const ENTRY_ICON_WORDS: ReadonlyMap<string, string> = new Map(ENTRY_ICONS.flatMap(([, list]) => list.map(([n, w]) => [n, w] as const)));

/** L'icône d'une entrée, gardée : un nom du jeu, sinon `null` (ses initiales). */
export function entryIconOf(name: string | undefined | null): IconName | null {
  return name && ENTRY_ICON_WORDS.has(name) ? (name as IconName) : null;
}

/** Ce que dit une icône du jeu (« Banque ») ; vide pour une inconnue. */
export function entryIconWords(name: string): string {
  return ENTRY_ICON_WORDS.get(name) ?? "";
}

// ── Les routes : #coffre/<vue>/<entrée>/<onglet> ─────────────────────

/** Une vue de la liste : `tout`, `favoris`, `cat-<n>` (0 : hors catégorie), `recus`, `partages`, `sante`. */
export type Filter = "tout" | "favoris" | "recus" | "partages" | "sante" | `cat-${number}`;
export type Tab = "fiche" | "partages" | "historique";

export interface CoffreRoute {
  filter: Filter;
  /** Une entrée (son numéro), ou une carte qu'on te tend (`c<n>`) ; `null` : rien d'ouvert. */
  entry: string | null;
  tab: Tab;
}

const PLAIN: readonly string[] = ["tout", "favoris", "recus", "partages", "sante"];

/** Lire l'objet d'une route : une vue inconnue mène à « Tout », un onglet inconnu à la fiche. */
export function readRoute(item: string | null | undefined): CoffreRoute {
  const [f = "", e = "", o = ""] = String(item ?? "").split("/");
  const filter: Filter = PLAIN.includes(f) ? (f as Filter) : /^cat-\d{1,9}$/.test(f) ? (f as Filter) : "tout";
  const entry = /^c?[1-9]\d{0,17}$/.test(e) ? e : null;
  const tab: Tab = entry && (o === "partages" || o === "historique") ? o : "fiche";
  return { filter, entry, tab };
}

/** L'adresse d'une vue, d'une entrée, de son onglet. */
export function coffreHash(filter: Filter, entry?: string | number | null, tab?: Tab | null): string {
  return `#${ID}/${[filter, entry != null && entry !== "" ? String(entry) : null, entry != null && tab && tab !== "fiche" ? tab : null].filter(Boolean).join("/")}`;
}

/** La catégorie d'une vue `cat-<n>`, sinon `null`. */
export function categoryOfFilter(filter: Filter): number | null {
  const m = /^cat-(\d+)$/.exec(filter);
  return m ? Number(m[1]) : null;
}

/** Une carte qu'on te tend s'ouvre par sa référence (`c<n>`), jamais par les routes d'une entrée. */
export function isCardRef(entry: string | null): boolean {
  return !!entry && entry.startsWith("c");
}

// ── Les dates ─────────────────────────────────────────────────────────

const MONTHS = [tr("janv."), tr("févr."), tr("mars"), tr("avr."), tr("mai"), tr("juin"), tr("juil."), tr("août"), tr("sept."), tr("oct."), tr("nov."), tr("déc.")];

function dayStart(ms: number): number {
  const d = new Date(ms);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

function hhmm(ms: number): string {
  const d = new Date(ms);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** « 14 mars 2025 », « 10 nov. » (cette année). */
export function shortDate(ms: number, now: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "";
  const d = new Date(ms);
  const label = `${d.getDate()} ${MONTHS[d.getMonth()]}`;
  return d.getFullYear() === new Date(now).getFullYear() ? label : `${label} ${d.getFullYear()}`;
}

/** Quand, dans l'historique : « Aujourd'hui 06:00 », « Hier 06:00 », « 28 nov. 21:14 », « 14 mars 2025 ». */
export function historyWhen(ms: number, now: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "";
  const days = Math.round((dayStart(now) - dayStart(ms)) / 86_400_000);
  if (days <= 0) return tr`Aujourd'hui ${hhmm(ms)}`;
  if (days === 1) return tr`Hier ${hhmm(ms)}`;
  const d = new Date(ms);
  return d.getFullYear() === new Date(now).getFullYear() ? `${shortDate(ms, now)} ${hhmm(ms)}` : shortDate(ms, now);
}

/** Depuis quand : « à l'instant », « il y a 3 semaines », « il y a 8 mois », « il y a 2 ans ». */
export function since(ms: number, now: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "";
  const minutes = Math.floor((now - ms) / 60_000);
  if (minutes < 1) return tr("à l'instant");
  if (minutes < 60) return tr`il y a ${minutes} min`;
  const days = Math.round((dayStart(now) - dayStart(ms)) / 86_400_000);
  if (days <= 0) return tr`il y a ${Math.floor(minutes / 60)} h`;
  if (days === 1) return tr("hier");
  if (days < 14) return tr`il y a ${days} jours`;
  if (days < 60) return tr`il y a ${Math.floor(days / 7)} semaines`;
  if (days < 365) return tr`il y a ${Math.floor(days / 30.44)} mois`;
  const years = Math.floor(days / 365.25);
  return tr`il y a ${years} an${many(years) ? "s" : ""}`;
}

/** Jusqu'à quand vaut une carte : « expire dans 23 h », « expire dans 12 min », « échue ». */
export function expiresWords(until: number, now: number): string {
  const minutes = Math.ceil((until - now) / 60_000);
  if (!Number.isFinite(minutes) || minutes <= 0) return tr("échue");
  if (minutes < 60) return tr`expire dans ${minutes} min`;
  return tr`expire dans ${Math.floor(minutes / 60)} h`;
}

// ── L'historique ──────────────────────────────────────────────────────

/** Les filtres de l'historique : la valeur de l'écran → celle de l'API. */
export const HISTORY_FILTERS: readonly { code: HistoryFilter; label: string }[] = [
  { code: "", label: tr("Tout") },
  { code: "elle", label: tr("Mika et les services") },
  { code: "personnes", label: tr("Personnes") },
  { code: "changements", label: tr("Changements") },
];

export function historyFilterOf(value: string | undefined): HistoryFilter {
  return HISTORY_FILTERS.some((f) => f.code === value) ? (value as HistoryFilter) : "";
}

/** L'issue d'un usage : son ton et son mot. */
export const OUTCOMES: Readonly<Record<string, readonly [string, string]>> = {
  ok: ["ok", tr("fait")],
  refuse: ["danger", tr("refusé")],
  attente: ["warn", tr("accord demandé")],
};

const PARTS: Readonly<Record<string, string>> = {
  nom: tr("le nom"),
  name: tr("le nom"),
  cle: tr("la clé pour le code"),
  key: tr("la clé pour le code"),
  identifiant: tr("l'identifiant"),
  login: tr("l'identifiant"),
  sites: tr("les sites"),
  notes: tr("les notes"),
  code2fa: tr("le code 2FA"),
  totp: tr("le code 2FA"),
  champs: tr("les champs en plus"),
  categorie: tr("la catégorie"),
  favori: tr("le favori"),
  icone: tr("l'icône"),
};

/** Ce qu'une app ou un service est, d'après `app:<nom>` ou `mcp:<nom>` (le `detail` d'un lien, ou `via`). */
function linkWords(raw: string): string {
  if (raw.startsWith("app:")) return tr`l'app ${quoted(raw.slice(4))}`;
  if (raw.startsWith("mcp:")) return tr`le service ${quoted(raw.slice(4))}`;
  return raw ? quoted(raw) : tr("une app");
}

/** La part ouverte dite par le `detail` d'une ouverture : la valeur (vide), les notes, une version, un champ. */
function openedWhat(detail: string, verb: string): string {
  if (!detail) return verb;
  if (detail === "notes") return tr`Notes : ${verb.toLowerCase()}`;
  const v = /^version (\d+)$/.exec(detail);
  if (v) return tr`Version ${v[1]} : ${verb.toLowerCase()}`;
  return labelled(quoted(detail), verb.toLowerCase());
}

/** Ce qui s'est passé, en mots (jamais une valeur : le serveur n'en met aucune dans une ligne). */
export function historyText(line: HistoryLine, kind = "login"): string {
  const app = line.app || (line.via.startsWith("app:") ? line.via.slice(4) : "");
  const by = app ? tr` par l'app ${quoted(app)}` : line.via.startsWith("mcp:") ? tr` par le service ${quoted(line.via.slice(4))}` : "";
  const about = line.about || line.detail.split(" ")[0] || "";
  const value = kind === "cle" ? tr("Clé changée") : kind === "note" ? tr("Note changée") : tr("Mot de passe changé");
  switch (line.action) {
    case "creee":
      return tr("Créée");
    case "importee":
      return line.detail ? tr`Importée (${line.detail})` : tr("Importée");
    case "modifiee": {
      const parts = line.detail.split(",").map((p) => PARTS[p.trim()] ?? "").filter(Boolean);
      return parts.length ? tr`Modifiée : ${parts.join(", ")}` : tr("Modifiée");
    }
    case "valeur": {
      const v = /version (\d+)/.exec(line.detail);
      return v ? tr`${value} (version ${v[1]})` : value;
    }
    case "restauree": {
      const v = /version (\d+)/.exec(line.detail);
      return v ? tr`Version ${v[1]} restaurée` : tr("Ancienne version restaurée");
    }
    case "niveau":
      return line.detail && line.detail !== "categorie" ? tr`Pour Mika : ${levelOf(line.detail).label}` : tr("Pour Mika : comme sa catégorie");
    case "partagee": {
      const lv = line.detail.split(" ")[1];
      return tr`Partagée avec ${about}${lv === "modifier" ? ` (${tr("Modifier")})` : lv === "utiliser" ? ` (${tr("Utiliser")})` : ""}`;
    }
    case "partage_retire":
      return tr`Partage retiré : ${about}`;
    case "carte":
      return line.detail.endsWith(" code2fa") ? tr`Carte du code 2FA tendue à ${about}` : tr`Carte à usage limité tendue à ${about}`;
    case "carte_retiree":
      return tr`Carte retirée : ${about}`;
    case "lien":
      return tr`Accepté : ${linkWords(line.detail)} peut s'en servir`;
    case "lien_retire":
      return tr`Retiré : ${linkWords(line.detail)} ne peut plus s'en servir`;
    case "revelee":
      return openedWhat(line.detail, tr("Révélé"));
    case "copiee":
      return openedWhat(line.detail, tr("Copié"));
    case "code":
      return tr("Code 2FA montré");
    case "envoyee":
      if (line.outcome === "refuse") return tr`Refusé${by ? tr` : envoyé${by}` : ""}${line.detail ? ` (${line.detail})` : ""}`;
      return tr`Envoyé${by}`;
    case "passee": {
      const code = line.detail.endsWith(" code");
      return tr`${code ? tr("Code 2FA passé") : tr("Passé")} par Mika`;
    }
    case "accord_demande":
      if (line.outcome === "refuse") return tr`Accord refusé${by ? tr` pour ${by.replace(/^ par /, "")}` : ""}`;
      if (line.outcome === "ok") return tr`Accepté cette fois${by}`;
      return tr`Accord demandé${by ? tr` pour ${by.replace(/^ par /, "")}` : ""}`;
    case "remplie":
      return tr("Rempli par l'extension");
    default:
      return line.action;
  }
}

/** Qui l'a fait : « Toi », « Mika », « Léa », « Service « Factures » ». */
export function whoWords(line: HistoryLine): string {
  if (line.who_kind === "moi") return tr("Toi");
  if (line.who_kind === "elle") return tr("Mika");
  if (line.who_kind === "service") return tr`Service ${quoted(line.who_name)}`;
  if (line.who_kind === "oubliee") return tr("Une personne oubliée");
  return line.who_name || line.who;
}

const VIA: Readonly<Record<string, string>> = {
  web: "web",
  android: tr("Android"),
  chat: tr("carte du chat"),
  import: "import",
  console: "console",
};

/** Par où, vers quoi : « web », « Android », « vers espace-client.edf.fr ». */
export function viaWords(line: HistoryLine): string {
  const parts: string[] = [];
  if (line.via && !line.via.startsWith("app:") && !line.via.startsWith("mcp:")) parts.push(VIA[line.via] ?? line.via);
  if (line.host) parts.push(tr`vers ${line.host}`);
  return parts.join(" · ");
}

/** Ce que garde l'historique, en mots : « gardé un an », « gardé 90 jours ». */
export function keptWords(days: number | undefined): string {
  const d = Math.max(1, Math.round(days ?? 365));
  if (d % 365 === 0) return d === 365 ? tr("gardé un an") : tr`gardé ${d / 365} ans`;
  if (d % 30 === 0 && d >= 60) return tr`gardé ${d / 30} mois`;
  return d === 1 ? tr("gardé un jour") : tr`gardé ${d} jours`;
}

/** Un code 2FA en deux groupes de chiffres : « 482 913 ». */
export function codeWords(code: string): string {
  const c = String(code).replace(/\s+/g, "");
  return c.length === 6 ? `${c.slice(0, 3)} ${c.slice(3)}` : c.length === 8 ? `${c.slice(0, 4)} ${c.slice(4)}` : c;
}
