/**
 * Les serveurs, par l'API par personne (`backend/docs/protocole-moi/serveurs.md`, § 17 ; ADR 0331–0334) : tes machines
 * et celles qu'on te partage, leurs comptes (sans secret), leur clé d'hôte, les commandes sensibles, les procédures,
 * les sessions et leurs écrans enregistrés, les demandes d'accord de Mika ; le terminal (un WebSocket à lui,
 * `serveurs/terminal.md`). Aucune réponse ne porte un secret : un compte nomme son entrée du coffre, une commande et un
 * écran sont rangés masqués. Les numéros sont ceux de la base ; les instants, en millisecondes.
 */
import { tr } from "../lang/tr";
import { API_BASE } from "../network/api";
import { query } from "./mail";
import { getJson, MOI, sendJson, type Done } from "./moi";

/** Ce que Mika peut faire d'une machine : rien, la connaître, agir sur une carte, agir seule. */
export type ServerLevel = "invisible" | "connait" | "accord" | "seule";
/** Ce qu'un partage donne : s'y connecter ; en plus, la régler. */
export type ServerShareLevel = "connecter" | "administrer";
export type ServerAccess = "proprietaire" | ServerShareLevel;
export type HostKeyState = "a_confirmer" | "confirmee" | "changee" | "remplacee";
/** `agent:<point>` : un agent à qui ses outils sont prêtés (ADR 0394). */
export type SessionOrigin = "terminal" | "chat" | "pro" | "procedure" | "rebond" | "agent" | `agent:${string}`;
export type ProcedureState = "proposee" | "validee";

/** Qui : une personne (`key`, `name`), elle, ou une personne oubliée. */
export interface Who {
  kind: "mika" | "personne" | "oubliee" | "";
  key: string;
  name: string;
  /** La personne connectée : l'écran dit « Toi ». */
  me?: boolean;
}

export interface CodeLabel<T extends string = string> {
  level: T;
  label: string;
}

export interface RouteInfo {
  /** `serveur`, `rebond:<machine>`, `relais:<relais>` (ADR 0392). */
  route: string;
  kind: "serveur" | "rebond" | "relais" | string;
  label: string;
  via: { id: number; name: string } | null;
}

/** Un de tes relais (« Mika relaie », ADR 0392) : on ne fait que le choisir ; il se règle dans la console. */
export interface Relay {
  id: number;
  key: string;
  name: string;
  purpose: string;
  connected: boolean;
  since: number;
  /** Son dernier branchement ; 0 : jamais. */
  seen: number;
  /** Les réseaux où il se trouve, d'après lui. */
  networks: string[];
  machines: Array<{ id: number; name: string }>;
}

export interface HostKey {
  id: number;
  algorithm: string;
  fingerprint: string;
  state: HostKeyState;
  state_label: string;
  seen: number;
  last_seen: number;
  decided_by: Who | null;
  decided_at: number;
}

export interface MachineCan {
  connect: boolean;
  edit: boolean;
  /** Son adresse, son port, ses routes : à son propriétaire seul (ADR 0331). */
  address: boolean;
  accounts: boolean;
  /** « Réservé aux personnes » sur un compte : à son propriétaire seul. */
  people_only: boolean;
  /** Confirmer ou oublier sa clé d'hôte : à son propriétaire seul (ADR 0331). */
  host_key: boolean;
  procedures: boolean;
  delete: boolean;
  level: boolean;
  sensitive: boolean;
  share: boolean;
  validate: boolean;
  sessions_all: boolean;
  decide: boolean;
  close_sessions: boolean;
}

/** Une session ouverte, tenue par un terminal : qui, quel compte, depuis quand. */
export interface OpenedSession {
  session: number;
  who: Who;
  user: string;
  since: number;
  mika_cut: boolean;
}

export interface ProcedureItem {
  id: number;
  name: string;
  state: ProcedureState;
  daily_at: number | null;
  proposed_by: Who | null;
}

/** Une machine dans la liste. */
export interface Machine {
  id: number;
  key: string;
  name: string;
  host: string;
  port: number;
  purpose: string;
  /** Ce qu'elle a dit d'elle-même à sa dernière connexion, sa clé d'hôte confirmée — rien n'est lancé pour le savoir
   *  (ADR 0333) : son système tiré de sa bannière (« Debian 12 » ; vide : jamais jointe), sa bannière SSH, l'adresse
   *  jointe par la route serveur (vide : la même que l'hôte, ou par un rebond). */
  system: string;
  banner: string;
  address: string;
  tags: string[];
  routes: RouteInfo[];
  level: ServerLevel;
  level_label: string;
  owner: Who;
  mine: boolean;
  access: ServerAccess;
  access_label: string;
  can: MachineCan;
  local: { open: boolean; by: Who | null; at: number };
  /** La clé qui compte : à confirmer d'abord ; `null` : jamais jointe. */
  host_key: HostKey | null;
  created: number;
  updated: number;
  accounts: number;
  open_sessions: number;
  open_by: Who[];
  opened: OpenedSession[];
  /** La dernière session fermée que tu peux relire. */
  last_session: { id: number; who: Who; started: number; ended: number; origin: SessionOrigin } | null;
  procedures: number;
  to_validate: number;
  procedure_items: ProcedureItem[];
  accords: number;
  /** À son propriétaire : à qui elle est partagée ; aux autres, vide. */
  shares: MachineShare[];
  /** Le partage qui te la donne (« Ne plus la recevoir ») ; 0 : la tienne. */
  my_share: number;
}

export interface TodoItem {
  kind: "cle_hote" | "procedure" | "accord";
  machine: number;
  machine_name: string;
  id: number;
  name?: string;
  state?: HostKeyState;
  mine?: boolean;
  at: number;
}

export interface ServersSummary {
  machines: Machine[];
  todo: TodoItem[];
  /** Tes sessions ouvertes. */
  open: Array<{ session: number; machine: { id: number; name: string }; user: string; since: number; mika_cut: boolean }>;
  levels: CodeLabel<ServerLevel>[];
  shares: CodeLabel<ServerShareLevel>[];
  /** Faux : en http hors du réseau local, le terminal sera refusé (403 `insecure_transport`). */
  secure: boolean;
}

export interface ServerAccount {
  id: number;
  user: string;
  /** Réservé aux personnes : jamais à Mika. */
  people_only: boolean;
  note: string;
  entry: { id: number; name: string; kind: string; seen: boolean; missing: boolean };
  created: number;
  used: number;
  /** Tu t'en sers au terminal. */
  usable: boolean;
}

export interface MachineShare {
  id: number;
  person: Who;
  level: ServerShareLevel;
  level_label: string;
  account: { id: number; user: string } | null;
  created: number;
  by: Who | null;
}

export interface SensitiveDefault {
  key: string;
  label: string;
  why: string;
  /** Cette machine la retire de la liste, par la règle `rule`. */
  removed: boolean;
  rule: number;
}

export interface SensitiveAdded {
  id: number;
  pattern: string;
  why: string;
  created: number;
  by: Who | null;
}

export interface Procedure {
  id: number;
  machine: number;
  name: string;
  steps: string[];
  state: ProcedureState;
  account: { id: number; user: string } | null;
  /** Le compte sur lequel elle partirait : le sien, sinon le premier dont Mika peut se servir. */
  runs_as: { id: number; user: string } | null;
  /** L'empreinte de ce qu'on lit (ses commandes et ce compte), à renvoyer pour la valider. */
  seen: string;
  proposed_by: Who | null;
  validated_by: Who | null;
  validated_at: number;
  /** Minutes après minuit ; `null` : à la demande. */
  daily_at: number | null;
  why: string;
  created: number;
  updated: number;
}

/** La fiche d'une machine (`GET machines/<n>`) : la même forme, où ses comptes, ses procédures, ses partages et ses
 *  sessions ouvertes sont des listes. */
export interface MachineDetail extends Omit<Machine, "accounts" | "procedures" | "open_sessions"> {
  accounts: ServerAccount[];
  /** À qui l'administre. */
  host_keys: HostKey[];
  sensitive: { defaults: SensitiveDefault[]; added: SensitiveAdded[] };
  procedures: Procedure[];
  open_sessions: OpenedSession[];
  /** Les machines par où elle peut rebondir (à son propriétaire, qui seul règle ses routes). */
  jumps: Array<{ id: number; name: string }>;
}

export interface ProcedureRun {
  proposal: number;
  at: number;
  done_at: number;
  /** À son heure, lancée par son propriétaire, sur une carte, par elle seule. */
  how: "heure" | "lancee" | "carte" | "seule";
  by: Who | null;
  status: string;
  status_label: string;
  ok: boolean;
  why: string;
  /** 0 : tu ne la relis pas. */
  session: number;
  exit_status: number | null;
}

export interface ProcedureReply {
  procedure: Procedure;
  runs: ProcedureRun[];
}

export interface Session {
  id: number;
  /** `key` : sa clé pour le code (`nas`). */
  machine: { id: number; name: string; key: string };
  who: Who;
  /** Pour qui Mika l'a ouverte. */
  for: Who | null;
  account: number;
  user: string;
  route: RouteInfo;
  origin: SessionOrigin;
  origin_label: string;
  via_session: number;
  started: number;
  ended: number;
  open: boolean;
  /** Un terminal la tient. */
  held: boolean;
  mika_cut: boolean;
  exits: number[];
  /** Son écran est enregistré. */
  screen: boolean;
  /** `null` dans une liste : seule la session ouverte (`SessionSheet`) donne ses commandes. */
  commands: number | null;
  closed_by: Who | null;
  reason: string;
}

export interface Command {
  id: number;
  session: number;
  machine: number;
  /** Dans une recherche : la machine (son nom, sa clé pour le code) et le compte de la session. */
  machine_name?: string;
  machine_key?: string;
  user?: string;
  who: Who;
  at: number;
  text: string;
  /** `ecrite` : elle l'a écrite ; `reperee` : vue à l'écran d'un terminal. */
  source: "ecrite" | "reperee" | string;
  exit_status: number | null;
  duration_ms: number;
  output: string;
  output_cut: boolean;
  sensitive: string[];
  granted_by: Who | null;
  /** Comment elle a été accordée : une carte, une procédure validée, les 30 min accordées (`trente`), « Tout
   *  accepter » d'un terminal (`confiance`, ADR 0343) ; vide : sans accord. */
  grant: CommandGrant;
}

export type CommandGrant = "" | "carte" | "procedure" | "trente" | "confiance";

export interface SessionSheet extends Omit<Session, "commands"> {
  commands: Command[];
  can_close: boolean;
}

export interface SessionsPage {
  items: Session[];
  more: boolean;
  offset: number;
}

export interface CommandsPage {
  items: Command[];
  more: boolean;
  offset: number;
  q: string;
}

/** Un événement de l'écran : `[secondes, sorte, données]` — `o` ce qu'elle a affiché, `r` une taille, `m` un repère. */
export type CastEvent = [number, "o" | "r" | "m" | string, string];

export interface ScreenPage {
  header: { width: number; height: number; timestamp: number | null; title: string | null };
  events: CastEvent[];
  offset: number;
  next: number | null;
  total: number;
  duration: number;
  complete: boolean;
  open: boolean;
}

export interface Accord {
  id: number;
  capability: "bastion.run" | "bastion.sensitive" | string;
  label: string;
  op: string;
  machine: { id: number; name: string };
  owner: Who;
  for: Who | null;
  /** Exactement ce qui partirait. */
  text: string;
  /** À renvoyer pour l'accepter telle qu'elle a été lue. */
  digest: string;
  blocked: string;
  via_session: number;
  at: number;
  expires: number;
  mine: boolean;
  /** Au propriétaire : `accept`, `trente` (jamais pour une commande sensible), `refuse`. */
  choices: string[];
  /** Une commande à taper dans ton shell (`op: "taper"`, ADR 0343) : la commande, masquée. */
  command?: string;
  /** Les règles sensibles qu'elle touche (vide : aucune). */
  sensitive?: string[];
}

export type AccordDecision = "accept" | "trente" | "refuse";

export interface SshKeyLine {
  entry: number;
  name: string;
  fingerprint: string;
  public_key: string;
  has_passphrase: boolean;
  created: number;
  used_by: Array<{ machine: { id: number; name: string }; account: { id: number; user: string } }>;
}

export interface ServersSettings {
  /** La liste par défaut des commandes sensibles (réglée par l'opérateur, dans la console). */
  sensitive: Array<{ key: string; label: string; why: string }>;
  /** Ce que chacune de tes machines y ajoute, et en retire (par sa clé dans la liste de départ). */
  by_machine: Array<{
    machine: { id: number; name: string; key: string };
    added: Array<{ id: number; pattern: string; why: string }>;
    removed: Array<{ id: number; key: string; label: string; why: string }>;
  }>;
  keep: { sessions_days: number; screens_days: number };
  /** La place que prennent tes machines : leurs sessions, leurs commandes, leurs écrans (et ce qu'ils pèsent). */
  footprint: { sessions: number; commands: number; screens: number; screens_bytes: number; rows_bytes: number };
  /** Une adresse locale par la route serveur, telle que l'opérateur l'a réglée. */
  local?: { mode: string; label: string };
  ssh_keys: SshKeyLine[];
  origins: Array<{ origin: SessionOrigin; label: string }>;
  /** Faux : en http hors du réseau local — ni clé privée ni phrase de passe ne partent de l'écran (le coffre les
   *  refuserait, une fois passées en clair). */
  secure: boolean;
}

/** Les bornes que l'API applique (`app/domains/bastion/api/`, en caractères). */
export const SERVER_LIMITS = { name: 120, host: 300, purpose: 300, search: 200, reason: 300, note: 300, pattern: 200, command: 4000 } as const;

const S = `${MOI}/serveurs`;

// ── Lire ─────────────────────────────────────────────────────────────

export function fetchServers(): Promise<ServersSummary> {
  return getJson<ServersSummary>(S);
}

export function fetchMachine(id: number): Promise<MachineDetail> {
  return getJson<MachineDetail>(`${S}/machines/${id}`);
}

export function fetchProcedure(id: number): Promise<ProcedureReply> {
  return getJson<ProcedureReply>(`${S}/procedures/${id}`);
}

export function fetchSessions(opts: { machine?: number; open?: boolean; offset?: number; limit?: number } = {}): Promise<SessionsPage> {
  const base = opts.machine ? `${S}/machines/${opts.machine}/sessions` : `${S}/sessions`;
  return getJson<SessionsPage>(base + query({ ouvertes: opts.open, offset: opts.offset || undefined, limit: opts.limit }));
}

export function fetchSession(id: number): Promise<SessionSheet> {
  return getJson<SessionSheet>(`${S}/sessions/${id}`);
}

export function fetchScreen(id: number, offset = 0, limit?: number): Promise<ScreenPage> {
  return getJson<ScreenPage>(`${S}/sessions/${id}/ecran` + query({ offset: offset || undefined, limit }));
}

export function searchCommands(q: string, opts: { machine?: number; offset?: number; limit?: number } = {}): Promise<CommandsPage> {
  return getJson<CommandsPage>(`${S}/commandes` + query({ q, machine: opts.machine, offset: opts.offset || undefined, limit: opts.limit }));
}

export function fetchAccords(session = 0): Promise<{ items: Accord[] }> {
  return getJson<{ items: Accord[] }>(`${S}/accords` + query({ session: session || undefined }));
}

export function fetchRelays(): Promise<{ items: Relay[] }> {
  return getJson(`${S}/relais`);
}

export function fetchServersSettings(): Promise<ServersSettings> {
  return getJson<ServersSettings>(`${S}/reglages`);
}

// ── Écrire ───────────────────────────────────────────────────────────

export interface MachineDraft {
  name?: string;
  key?: string;
  host?: string;
  port?: number;
  purpose?: string;
  tags?: string[];
  routes?: string[];
  level?: ServerLevel;
}

export type MachineDone = Done & { machine: MachineDetail };

export function createMachine(draft: MachineDraft, nonce: string): Promise<Done & { machine: Machine }> {
  return sendJson(`${S}/machines/creer`, { ...draft }, nonce);
}

/** Ce qui la décrit (sauf son niveau, à part) : seuls les champs donnés changent. */
export function editMachine(id: number, change: Omit<MachineDraft, "level">): Promise<MachineDone> {
  return sendJson(`${S}/machines/${id}/modifier`, { ...change });
}

export function setMachineLevel(id: number, level: ServerLevel): Promise<MachineDone> {
  return sendJson(`${S}/machines/${id}/niveau`, { level });
}

export function deleteMachine(id: number): Promise<Done> {
  return sendJson(`${S}/machines/${id}/supprimer`, {});
}

export interface AccountDraft {
  user?: string;
  entry?: number;
  people_only?: boolean;
  note?: string;
}

export function createAccount(machine: number, draft: AccountDraft, nonce: string): Promise<Done & { account: number }> {
  return sendJson(`${S}/machines/${machine}/comptes/creer`, { ...draft }, nonce);
}

export function editAccount(machine: number, account: number, change: AccountDraft): Promise<Done> {
  return sendJson(`${S}/machines/${machine}/comptes/${account}/modifier`, { ...change });
}

export function deleteAccount(machine: number, account: number): Promise<Done> {
  return sendJson(`${S}/machines/${machine}/comptes/${account}/supprimer`, {});
}

export function confirmHostKey(machine: number, fingerprint: string): Promise<Done & { host_key: HostKey }> {
  return sendJson(`${S}/machines/${machine}/cle-hote/confirmer`, { fingerprint });
}

export function forgetHostKey(machine: number): Promise<Done> {
  return sendJson(`${S}/machines/${machine}/cle-hote/oublier`, {});
}

export function addSensitive(machine: number, pattern: string, why: string): Promise<Done & { rule: number }> {
  return sendJson(`${S}/machines/${machine}/sensibles/ajouter`, { pattern, why });
}

/** Une commande de la liste par défaut qui ne vaut plus sur cette machine. */
export function removeSensitive(machine: number, key: string): Promise<Done & { rule: number }> {
  return sendJson(`${S}/machines/${machine}/sensibles/retirer`, { key });
}

/** Un ajout retiré, ou une commande par défaut rendue. */
export function dropSensitive(machine: number, rule: number): Promise<Done> {
  return sendJson(`${S}/machines/${machine}/sensibles/${rule}/supprimer`, {});
}

/** `level` vide : retirer le partage ; `account` 0 : tous ses comptes. */
export function shareMachine(machine: number, person: string, level: ServerShareLevel | "", account = 0): Promise<Done> {
  return sendJson(`${S}/machines/${machine}/partager`, { person, level, account });
}

export function unshareMachine(machine: number, share: number): Promise<Done> {
  return sendJson(`${S}/machines/${machine}/partages/${share}/retirer`, {});
}

export function quitMachine(share: number): Promise<Done> {
  return sendJson(`${S}/partages/${share}/quitter`, {});
}

export interface ProcedureDraft {
  name?: string;
  steps?: string[];
  account?: number;
  why?: string;
  daily_at?: number;
}

export type ProcedureDone = Done & { procedure: Procedure };

export function createProcedure(machine: number, draft: ProcedureDraft, nonce: string): Promise<ProcedureDone> {
  return sendJson(`${S}/machines/${machine}/procedures/creer`, { ...draft }, nonce);
}

export function editProcedure(id: number, change: Omit<ProcedureDraft, "daily_at">): Promise<ProcedureDone> {
  return sendJson(`${S}/procedures/${id}/modifier`, { ...change });
}

export function deleteProcedure(id: number): Promise<Done> {
  return sendJson(`${S}/procedures/${id}/supprimer`, {});
}

export type LaunchDone = Done & { proposal: number };

/** « Valider », ou « Valider et lancer » (`launch`). */
/** Telle que tu l'as lue (`seen`) : changée depuis, 409 et rien n'est validé. */
export function validateProcedure(id: number, seen: string, launch = false, nonce = ""): Promise<Done & Partial<LaunchDone>> {
  return sendJson(`${S}/procedures/${id}/valider`, launch ? { seen, lancer: true } : { seen }, nonce);
}

/** Son geste est l'accord : elle part par Mika, dans une session « procédure ». */
export function launchProcedure(id: number, nonce: string): Promise<LaunchDone> {
  return sendJson(`${S}/procedures/${id}/lancer`, {}, nonce);
}

/** `null` : à la demande seulement. */
export function setProcedureHour(id: number, dailyAt: number | null): Promise<Done> {
  return sendJson(`${S}/procedures/${id}/heure`, { daily_at: dailyAt ?? -1 });
}

export function withdrawProcedure(id: number): Promise<Done> {
  return sendJson(`${S}/procedures/${id}/retirer`, {});
}

/** `seen` : l'empreinte lue (`digest`), pour accorder. */
export function decideAccord(id: number, decision: AccordDecision, seen: string): Promise<Done & { status: string }> {
  return sendJson(`${S}/accords/${id}/decider`, decision === "refuse" ? { decision } : { decision, seen }, `accord-${id}-${decision}`);
}

export function closeSession(id: number, reason = ""): Promise<Done> {
  return sendJson(`${S}/sessions/${id}/fermer`, reason ? { reason } : {});
}

/**
 * Lier un fil de travail à la machine, pour toi (ADR 0343) : le fil du terminal. Refus : la machine pas à toi (404),
 * Invisible pour Mika (409 `invisible`), pas opératrice (403 `pro_only`), un identifiant de fil invalide (400).
 */
export function bindStrand(machine: number, strand: string): Promise<{ strand: string }> {
  return sendJson(`${S}/machines/${machine}/fil`, { strand });
}

// ── Le terminal ──────────────────────────────────────────────────────

/** L'adresse du WebSocket du terminal, sur le serveur (pas sur Vite). */
export function terminalUrl(): string {
  return `${API_BASE.replace(/^http/, "ws")}${S}/terminal`;
}

/** Ce que le client envoie au terminal (`serveurs/terminal.md`). */
export type TerminalOut =
  | { type: "open"; machine: number; account?: number; route?: string; cols: number; rows: number }
  | { type: "host_key"; machine: number; fingerprint: string }
  | { type: "input"; data: string }
  | { type: "resize"; cols: number; rows: number }
  | { type: "entries" }
  | { type: "inject"; entry: number }
  | { type: "mika"; cut: boolean }
  | { type: "close" }
  /** « Tout accepter » de cette session (ADR 0343) : ses commandes tapées partent sans carte, sauf les sensibles. */
  | { type: "trust"; on: boolean }
  /** Retirer la commande qu'elle attend de taper (l'invite n'est pas libre) : rien n'est tapé. */
  /** Retirer la commande qu'elle attend de taper ; sans effet si `proposal` n'est pas celle qui attend. */
  | { type: "cancel_typing"; proposal: number };

export interface InjectEntry {
  id: number;
  name: string;
  kind: string;
  kind_label: string;
  login: string;
  mine: boolean;
  owner: string;
}

export interface PanelLine {
  session: number;
  machine: number;
  command: number;
  text: string;
  done: boolean;
  exit_status: number | null;
  output: string;
  /** Comment elle a été accordée (`trente` : pendant les 30 min accordées). */
  grant: CommandGrant;
}

/** Ce que le terminal dit de Mika : son niveau, coupée ou non, « Tout accepter » (ADR 0343 ; absent d'un serveur d'avant). */
export interface TerminalMika {
  level: ServerLevel;
  level_label: string;
  cut: boolean;
  trust?: boolean;
}

/**
 * Sa commande dans ton shell (ADR 0343) : elle attend l'invite (`why` : `busy` une commande tourne, `typing` tu tapes,
 * `alt` un programme plein écran), elle la tape, c'est fini, ou c'est retiré. `command` est masqué.
 */
export type TypingState = "waiting" | "typing" | "done" | "cancelled";
export type TypingWhy = "busy" | "typing" | "alt" | "";

/** Ce que le serveur envoie au terminal. */
export type TerminalIn =
  | { type: "host_key"; machine: number; state: HostKeyState; state_label: string; algorithm: string; fingerprint: string; expected: string; can_confirm: boolean; owner: { key: string; name: string } }
  /** `strand` (ADR 0343) : le fil lié à cette machine pour toi (`""` : aucun) ; absent d'un serveur qui ne le connaît pas. */
  | { type: "ready"; session: number; machine: number; account: { id: number; user: string }; route: string; via: { id: number; name: string } | null; relay?: { id: number; name: string } | null; cols: number; rows: number; host_key: HostKey | null; mika: TerminalMika; strand?: string }
  | { type: "output"; data: string }
  | { type: "entries"; items: InjectEntry[] }
  | { type: "injected"; entry: number; name: string }
  | { type: "panel"; line: PanelLine }
  | { type: "accords"; items: Accord[] }
  | ({ type: "mika" } & TerminalMika)
  | { type: "typing"; state: TypingState; proposal: number; command: string; why: TypingWhy }
  /** Elle vient de lire ton écran : `at` en microsecondes. */
  | { type: "read"; at: number; lines: number }
  | { type: "error"; code: string; message: string }
  | { type: "closed"; session: number; reason: string; by: { key: string; name: string } | null; exit_status: number | null };

/** Une trame reçue, lisible — ou `null`. */
export function terminalFrame(raw: unknown): TerminalIn | null {
  if (typeof raw !== "string") return null;
  try {
    const got = JSON.parse(raw) as unknown;
    if (!got || typeof got !== "object" || typeof (got as { type?: unknown }).type !== "string") return null;
    return got as TerminalIn;
  } catch {
    return null;
  }
}
