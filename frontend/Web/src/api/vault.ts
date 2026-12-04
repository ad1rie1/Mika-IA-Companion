/**
 * Le coffre, par l'API par personne (`backend/docs/protocole-moi/coffre.md`, § 16 ; ADR 0329) : tes mots de passe, tes
 * clés d'API et tes notes sécurisées, rangés par catégorie, et ce qu'on te partage. Aucune lecture (`GET`) ne porte une
 * valeur : ni le mot de passe, ni les notes, ni la graine du code 2FA, ni un champ scellé, ni une ancienne valeur. Une
 * valeur ne sort que par un `POST` (`revealValue`, `totpCode`, `revealCard`, `cardCode`), à ta session, et s'inscrit à
 * l'historique de l'entrée ; l'écran la masque de nouveau après `hide_after_s` et ne la garde nulle part
 * (`screens/coffre/secrets.ts`). Les numéros sont ceux de la base ; les instants, en millisecondes.
 */
import { query } from "./mail";
import { getJson, MOI, sendForm, sendJson, type Done } from "./moi";

/** Ce que Mika fait d'une entrée : rien, la connaître, s'en servir sur ton accord, s'en servir seule. */
export type VaultLevel = "invisible" | "connait" | "accord" | "seule";
/** `ssh` : une clé SSH (ADR 0332), générée ou importée, jamais tapée ; sa clé privée reste scellée. */
export type VaultKind = "login" | "cle" | "note" | "ssh";
/** Ce qu'un partage permet : s'en servir (révéler, copier, le code 2FA), en plus la changer. */
export type VaultShareLevel = "utiliser" | "modifier";
/** Ce que tu as d'une entrée : la tienne, un partage, une carte qu'on te tend. */
export type VaultAccess = "proprietaire" | VaultShareLevel | "carte";
/** Ce que la santé signale ; `doublon` : laissé par un import, à revoir. */
export type VaultHealth = "faible" | "reutilise" | "ancien" | "2fa" | "doublon";
export type VaultStrength = "faible" | "moyenne" | "forte" | "";
/** Les vues de la liste. */
export type VaultView = "tout" | "favoris" | "categorie" | "recus" | "partages" | "sante";
/** Les filtres de l'historique : tout (vide), elle et les services, les personnes, les changements. */
export type HistoryFilter = "" | "elle" | "personnes" | "changements";

/** Les bornes que l'API applique (`app/domains/vault/api/`, en caractères). */
export const VAULT_LIMITS = {
  search: 120,
  name: 200,
  key: 60,
  login: 400,
  secret: 20_000,
  sites: 20,
  site: 300,
  fields: 30,
  fieldName: 100,
  categoryName: 80,
  totp: 2000,
  page: 200,
} as const;

export interface CategoryShare {
  id: number;
  person: string;
  name: string;
  level: VaultShareLevel;
}

export interface VaultCategory {
  id: number;
  name: string;
  icon: string;
  color: string;
  level: VaultLevel;
  level_label: string;
  position: number;
  count: number;
  shares: CategoryShare[];
}

export interface CodeLabel<T extends string = string> {
  code: T;
  label: string;
}

export interface VaultSummary {
  plugged: boolean;
  categories: VaultCategory[];
  counts: { all: number; favorites: number; uncategorized: number; received: number; sharing: number; review: number };
  health: Record<VaultHealth, number>;
  levels: CodeLabel<VaultLevel>[];
  share_levels: CodeLabel<VaultShareLevel>[];
  kinds: CodeLabel<VaultKind>[];
  /** Les sources d'import que le serveur permet. */
  sources: CodeLabel[];
  /** Le serveur lit un `.kdbx`. */
  keepass: boolean;
  generator: { kinds: string[]; length: [number, number]; words: [number, number] };
  hide_after_s: number;
  card_hours: number;
  reveals_per_h: number;
  /** Ce que l'historique d'une entrée garde, en jours (un an par défaut). */
  history_days?: number;
  /** Faux : ce transport (http hors du réseau local) ne porte aucune valeur — révéler, copier, un code, créer ou
   *  modifier une valeur, importer répondent 403 `insecure_transport`. */
  secure?: boolean;
}

/** À qui une de tes entrées est partagée (directement, ou par sa catégorie), ou tendue par une carte en cours. */
export interface VaultRecipient {
  person: string;
  name: string;
  card: boolean;
}

/** Le code du refus d'une valeur en clair sur Internet (`protocole-moi/coffre.md`). */
export const INSECURE = "insecure_transport";

/** Une carte qu'on te tend (`recus`) : sa référence, jusqu'à quand, si elle ne tend que le code 2FA. */
export interface ReceivedCard {
  ref: string;
  expires: number;
  code: boolean;
}

/** Une entrée dans une liste : ce qu'elle est et ce que Mika en fait, sans aucune valeur. */
export interface VaultEntry {
  id: number;
  key: string;
  kind: VaultKind;
  kind_label: string;
  name: string;
  /** Le nom de son icône (vide : ses initiales ; un nom inconnu aussi, ADR 0330). Un serveur d'avant ne le dit pas. */
  icon?: string;
  /** 0 pour une entrée d'un autre (sa catégorie n'est pas à toi). */
  category: number;
  category_name: string;
  category_icon: string;
  category_color: string;
  login: string;
  sites: string[];
  has_totp: boolean;
  has_secret: boolean;
  has_notes: boolean;
  favorite: boolean;
  /** Ce que Mika en fait (celui de son propriétaire, même pour toi). */
  level: VaultLevel;
  level_label: string;
  /** Son niveau à elle ; vide : celui de sa catégorie. */
  level_own: VaultLevel | "";
  strength: VaultStrength;
  created: number;
  updated: number;
  /** Quand sa valeur a changé. */
  changed: number;
  revision: number;
  versions: number;
  health: VaultHealth[];
  twin: { id: number; name: string } | null;
  mine: boolean;
  access: VaultAccess;
  /** Tu la partages, ou une carte est en cours. */
  shared: boolean;
  owner: string;
  owner_name: string;
  card: ReceivedCard | null;
  /** La tienne : à qui elle est partagée ou tendue (vide sinon, ou d'un serveur qui ne le dit pas). */
  recipients?: VaultRecipient[];
  /** Une clé SSH : sa clé publique (une ligne d'`authorized_keys`), son empreinte, sa sorte ; `null` sinon. Un serveur
   *  d'avant ne le dit pas. */
  ssh?: VaultSsh | null;
}

export interface VaultSsh {
  public_key: string;
  /** `SHA256:…`. */
  fingerprint: string;
  has_passphrase: boolean;
  /** `ssh-ed25519`, `ssh-rsa`, `ecdsa-sha2-nistp256`… */
  type: string;
}

export interface VaultField {
  id: number;
  name: string;
  sealed: boolean;
  /** La valeur des seuls champs non scellés ; vide pour un champ scellé. */
  value: string;
}

export interface VaultVersion {
  id: number;
  number: number;
  set_at: number;
  replaced_at: number;
}

export interface VaultCan {
  reveal: boolean;
  notes: boolean;
  code: boolean;
  edit: boolean;
  delete: boolean;
  favorite: boolean;
  move: boolean;
  level: boolean;
  share: boolean;
  card: boolean;
  versions: boolean;
  restore: boolean;
  history: boolean;
  quit: boolean;
}

/** Une entrée ouverte : la même forme, plus ses champs, ses versions, ce que tu peux en faire, ses onglets. */
export interface VaultSheet extends VaultEntry {
  fields: VaultField[];
  versions_list: VaultVersion[];
  reused_with: { id: number; name: string }[];
  can: VaultCan;
  counts: { shares: number; history: number };
}

/** Une carte du chat (`e<n>`, `c<n>`), ouverte sans valeur. */
export interface VaultCardSheet extends VaultEntry {
  ref: string;
  fields: VaultField[];
  can: VaultCan;
}

export interface EntriesPage {
  view: VaultView;
  items: VaultEntry[];
  total: number;
  offset: number;
  limit: number;
  more: boolean;
}

export interface EntryShare {
  id: number;
  person: string;
  name: string;
  level: VaultShareLevel;
  level_label?: string;
  /** Le partage vient de sa catégorie. */
  category: { id: number; name: string } | null;
  created?: number;
}

export interface GivenCard {
  ref: string;
  id?: number;
  entry?: number;
  entry_name?: string;
  person: string;
  name: string;
  expires: number;
  created?: number;
  code: boolean;
}

export interface EntryLink {
  id: number;
  kind: "app" | "mcp" | string;
  name: string;
  created?: number;
}

export interface ReceivedShare {
  id: number;
  level: VaultShareLevel;
  level_label?: string;
  category: { id: number; name: string } | null;
}

/** L'onglet Partages : la tienne (à qui, ses cartes, ses apps et services), ou ce qui te la donne. */
export interface EntryShares {
  mine: boolean;
  owner: { person: string; name: string } | null;
  level: VaultAccess;
  level_label: string;
  received: ReceivedShare[];
  shares: EntryShare[];
  cards: GivenCard[];
  links: EntryLink[];
}

export interface HistoryLine {
  id?: number;
  at: number;
  who: string;
  who_kind: "moi" | "personne" | "elle" | "service" | "oubliee";
  who_name: string;
  via: string;
  /** L'app, quand le geste passe par une app de la Forge (`via` = `app:<nom>`). */
  app: string;
  action: string;
  host: string;
  outcome: "" | "ok" | "refuse" | "attente";
  detail: string;
  group: string;
  /** La personne dont parle un partage ou une carte, par son nom. */
  about: string;
}

export interface HistoryPage {
  items: HistoryLine[];
  total: number;
  offset: number;
  limit: number;
  more: boolean;
}

export interface CardsList {
  given: GivenCard[];
  received: VaultEntry[];
}

/** Une valeur ouverte : à ne garder que le temps de la montrer (`hide_after_s`). */
export interface OpenedValue {
  value: string;
  hide_after_s: number;
}

/** Le code 2FA du moment, et les secondes qui lui restent. */
export interface TotpCode {
  code: string;
  remaining: number;
  period: number;
}

/** La part d'une entrée qu'on ouvre : sa valeur, ses notes, un champ en plus, une ancienne version. */
export type OpenPart =
  | { part: "secret" }
  | { part: "notes" }
  | { part: "field"; field: number }
  | { part: "version"; version: number };

export type OpenAction = "revelee" | "copiee";

export interface Recipe {
  kind: "caracteres" | "phrase";
  length?: number;
  upper?: boolean;
  digits?: boolean;
  symbols?: boolean;
  words?: number;
  separator?: string;
}

export interface Generated {
  value: string;
  strength: VaultStrength;
}

export interface FieldDraft {
  /** Un champ déjà là (en modifiant) ; sans `value`, il garde la sienne. */
  id?: number;
  name: string;
  value?: string;
  sealed: boolean;
}

/** Une entrée à créer ; en modifiant, seuls les champs présents changent. */
export interface EntryDraft {
  kind?: VaultKind;
  name?: string;
  key?: string;
  category?: number;
  login?: string;
  secret?: string;
  generate?: true | Recipe;
  sites?: string[];
  notes?: string;
  totp?: string;
  fields?: FieldDraft[];
  favorite?: boolean;
  level?: VaultLevel | "";
  twin?: 0;
  /** Son icône ; vide : ses initiales. */
  icon?: string;
}

export interface CategoryDraft {
  name?: string;
  icon?: string;
  color?: string;
  level?: VaultLevel;
  position?: number;
}

export interface ImportGroup {
  name: string;
  count: number;
  totp: number;
  suggestion: { category: number } | { create: string };
}

export interface ImportPreview {
  source: string;
  source_label: string;
  total: number;
  groups: ImportGroup[];
  duplicates: { index: number; entry: number; name: string; imported: string }[];
  totp: number;
  skipped: number;
}

export type GroupFate = { category: number } | { create: string } | { skip: true };

export interface ImportPlan {
  groups: Record<string, GroupFate>;
  duplicates: "montrer" | "ignorer" | "garder";
  level: VaultLevel;
}

export interface ImportDone extends Done {
  created: number;
  categories: number[];
  duplicates: number;
  skipped: number;
}

export interface EntriesQuery {
  view: VaultView;
  /** `categorie` : son numéro (0 : hors catégorie). */
  category?: number;
  q?: string;
  sort?: "nom" | "change";
  offset?: number;
  limit?: number;
}

const V = `${MOI}/coffre`;
const E = (id: number) => `${V}/entrees/${id}`;
const C = (ref: string) => `${V}/cartes/${encodeURIComponent(ref)}`;

// ── Lire ──────────────────────────────────────────────────────────────

export function fetchVault(): Promise<VaultSummary> {
  return getJson<VaultSummary>(V);
}

/** Les paramètres d'une vue de la liste (pur : il se teste). */
export function entriesQuery(q: EntriesQuery): string {
  return query({
    vue: q.view,
    categorie: q.view === "categorie" ? String(q.category ?? 0) : undefined,
    q: q.q ? q.q.slice(0, VAULT_LIMITS.search) : undefined,
    tri: q.sort && q.sort !== "nom" ? q.sort : undefined,
    offset: q.offset || undefined,
    limit: q.limit,
  });
}

export function fetchEntries(q: EntriesQuery): Promise<EntriesPage> {
  return getJson<EntriesPage>(`${V}/entrees${entriesQuery(q)}`);
}

export function fetchEntry(id: number): Promise<VaultSheet> {
  return getJson<VaultSheet>(E(id));
}

export function fetchEntryShares(id: number): Promise<EntryShares> {
  return getJson<EntryShares>(`${E(id)}/partages`);
}

export function fetchHistory(id: number, filter: HistoryFilter, offset = 0, limit = 50): Promise<HistoryPage> {
  return getJson<HistoryPage>(`${E(id)}/historique${query({ filtre: filter || undefined, offset: offset || undefined, limit })}`);
}

export function fetchCards(): Promise<CardsList> {
  return getJson<CardsList>(`${V}/cartes`);
}

/** Une carte du chat (`e<n>` : une entrée que tu as ; `c<n>` : une carte qu'on te tend), sans valeur. */
export function fetchCard(ref: string): Promise<VaultCardSheet> {
  return getJson<VaultCardSheet>(C(ref));
}

/** Un mot de passe neuf, tiré par le serveur ; rien n'en est gardé. */
export function generatePassword(r: Recipe): Promise<Generated> {
  const flag = (b: boolean | undefined) => (b === undefined ? undefined : b ? "1" : "0");
  return getJson<Generated>(`${V}/generer${query({
    kind: r.kind,
    length: r.kind === "caracteres" && r.length ? String(r.length) : undefined,
    upper: flag(r.upper),
    digits: flag(r.digits),
    symbols: r.kind === "caracteres" ? flag(r.symbols) : undefined,
    words: r.kind === "phrase" && r.words ? String(r.words) : undefined,
    separator: r.kind === "phrase" ? r.separator : undefined,
  })}`);
}

// ── Ouvrir : la seule porte qui rend une valeur ───────────────────────

/** Le corps d'une ouverture (pur). */
export function openBody(part: OpenPart, action: OpenAction): Record<string, unknown> {
  const body: Record<string, unknown> = { part: part.part, action };
  if (part.part === "field") body.field = String(part.field);
  if (part.part === "version") body.version = String(part.version);
  return body;
}

export function revealValue(id: number, part: OpenPart, action: OpenAction): Promise<OpenedValue> {
  return sendJson<OpenedValue>(`${E(id)}/reveler`, openBody(part, action));
}

export function totpCode(id: number): Promise<TotpCode> {
  return sendJson<TotpCode>(`${E(id)}/code`, {});
}

export function revealCard(ref: string, part: OpenPart, action: OpenAction): Promise<OpenedValue> {
  return sendJson<OpenedValue>(`${C(ref)}/reveler`, openBody(part, action));
}

export function cardCode(ref: string): Promise<TotpCode> {
  return sendJson<TotpCode>(`${C(ref)}/code`, {});
}

// ── Écrire ────────────────────────────────────────────────────────────

export type EntryDone = Done & { entry: VaultEntry };

export function createEntry(draft: EntryDraft, nonce: string): Promise<EntryDone> {
  return sendJson<EntryDone>(`${V}/entrees/creer`, { ...draft }, nonce);
}

/** Une clé SSH neuve, générée par le serveur et rangée dans le coffre (catégorie « Serveurs » quand `category`
 *  manque) : la réponse a sa clé publique (`entry.ssh`), jamais sa clé privée ni sa phrase de passe. */
export interface SshKeyDraft {
  name: string;
  key?: string;
  /** 0 : hors catégorie ; absente : « Serveurs ». */
  category?: number;
  /** Le compte qui s'en sert (`root` : invisible à Mika). */
  login?: string;
  /** Le commentaire de sa clé publique. */
  comment?: string;
  level?: VaultLevel;
}

/** La sorte d'une clé générée : Ed25519, ou RSA 4096 pour une très vieille machine. */
export type SshKeyKind = "ed25519" | "rsa";

/** `passphrase` (facultative) chiffre la clé privée ; scellée à côté d'elle, jamais rendue. Dans le corps seul, en
 *  https ou sur le réseau local (403 `insecure_transport`). */
export function generateSshKey(draft: SshKeyDraft & { kind?: SshKeyKind; passphrase?: string }, nonce: string): Promise<EntryDone> {
  return sendJson<EntryDone>(`${V}/cles-ssh/generer`, { ...draft }, nonce);
}

/** Une clé existante : le texte de son fichier (et sa phrase de passe), dans le corps seul ; en https ou sur le réseau
 *  local (403 `insecure_transport`). L'écran efface ensuite ce qu'il a tenu. */
export function importSshKey(draft: SshKeyDraft & { private_key: string; passphrase?: string }, nonce: string): Promise<EntryDone> {
  return sendJson<EntryDone>(`${V}/cles-ssh/importer`, { ...draft }, nonce);
}

export function editEntry(id: number, change: EntryDraft): Promise<EntryDone> {
  return sendJson<EntryDone>(`${E(id)}/modifier`, { ...change });
}

export function deleteEntry(id: number): Promise<Done> {
  return sendJson(`${E(id)}/supprimer`, {});
}

/** Une copie dans ton coffre (« … (copie) ») : le serveur copie ses valeurs scellé à scellé, aucune ne passe ici. */
export function duplicateEntry(id: number, nonce: string): Promise<EntryDone> {
  return sendJson<EntryDone>(`${E(id)}/dupliquer`, {}, nonce);
}

export function setFavorite(id: number, favorite: boolean): Promise<EntryDone> {
  return sendJson<EntryDone>(`${E(id)}/favori`, { favorite });
}

export function moveEntry(id: number, category: number): Promise<EntryDone> {
  return sendJson<EntryDone>(`${E(id)}/deplacer`, { category: String(category) });
}

/** Ce que Mika en fait ; vide : celui de sa catégorie. */
export function setEntryLevel(id: number, level: VaultLevel | ""): Promise<EntryDone> {
  return sendJson<EntryDone>(`${E(id)}/niveau`, { level });
}

export function restoreVersion(id: number, version: number): Promise<EntryDone> {
  return sendJson<EntryDone>(`${E(id)}/restaurer`, { version: String(version) });
}

/** Partager une entrée (`utiliser`, `modifier`) ; un niveau vide retire le partage. */
export function shareEntry(id: number, person: string, level: VaultShareLevel | ""): Promise<Done> {
  return sendJson(`${E(id)}/partager`, { person, level });
}

/** La tendre à quelqu'un pour `card_hours`, sans partage durable. */
export function giveCard(id: number, person: string, code = false): Promise<Done & { ref: string }> {
  return sendJson<Done & { ref: string }>(`${E(id)}/carte`, { person, code });
}

export function dropLink(id: number, link: number): Promise<Done> {
  return sendJson(`${E(id)}/liens/${link}/retirer`, {});
}

export function dropCard(ref: string): Promise<Done> {
  return sendJson(`${C(ref)}/retirer`, {});
}

export function quitShare(share: number): Promise<Done> {
  return sendJson(`${V}/partages/${share}/quitter`, {});
}

export type CategoryDone = Done & { category: VaultCategory };

export function createCategory(draft: CategoryDraft, nonce: string): Promise<CategoryDone> {
  return sendJson<CategoryDone>(`${V}/categories/creer`, { ...draft }, nonce);
}

export function editCategory(id: number, draft: CategoryDraft): Promise<CategoryDone> {
  return sendJson<CategoryDone>(`${V}/categories/${id}/regler`, { ...draft });
}

/** Ranger ses catégories : leurs numéros dans l'ordre voulu ; celles qu'on ne nomme pas suivent. */
export function orderCategories(order: number[]): Promise<Done & { categories: VaultCategory[] }> {
  return sendJson<Done & { categories: VaultCategory[] }>(`${V}/categories/ordre`, { order });
}

export function deleteCategory(id: number): Promise<Done> {
  return sendJson(`${V}/categories/${id}/supprimer`, {});
}

export function shareCategory(id: number, person: string, level: VaultShareLevel | ""): Promise<Done> {
  return sendJson(`${V}/categories/${id}/partager`, { person, level });
}

// ── Importer : deux envois du même fichier ────────────────────────────

export function importPreview(file: File, password: string): Promise<ImportPreview> {
  return sendForm<ImportPreview>(`${V}/import/apercu`, { password }, [file]);
}

export function importApply(file: File, password: string, plan: ImportPlan): Promise<ImportDone> {
  return sendForm<ImportDone>(`${V}/import/appliquer`, { password, plan: JSON.stringify(plan) }, [file]);
}
