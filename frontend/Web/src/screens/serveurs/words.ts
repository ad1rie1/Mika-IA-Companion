/**
 * Serveurs : les routes, les mots et les petits calculs, purs (sans DOM). La forme vient de la maquette validée
 * (`maquette/ecrans/serveurs.js`, `serveurs-terminal.js`) ; les données, de `protocole-moi/serveurs.md` (§ 17).
 *
 * Routes : `#serveurs/machines[/<n>[/<onglet>[/<procédure>]]]` — onglet `apercu` (par défaut), `sessions`,
 * `procedures`, `acces` ; `#serveurs/sessions[/<s>[/<seconde>]]` (le lecteur) ; `#serveurs/terminal[/<n>[/<k>]]` (le
 * k-ième terminal ouvert sur la machine n, le premier par défaut).
 */
import { decimal, tr } from "../../lang/tr";
import type { IconName } from "../../shell/icons";
import type { Machine, RouteInfo, ServerLevel, Session, SessionOrigin, Who } from "../../api/servers";

export const ID = "serveurs";

export type MachineTab = "apercu" | "sessions" | "procedures" | "acces";
export const MACHINE_TABS: ReadonlyArray<readonly [MachineTab, string]> = [
  ["apercu", tr("Aperçu")], ["sessions", tr("Sessions")], ["procedures", tr("Procédures")], ["acces", tr("Accès")],
];

export interface ServersRoute {
  view: "machines" | "sessions" | "terminal";
  /** La machine ouverte (Machines), ou celle du terminal. */
  machine: number | null;
  tab: MachineTab;
  procedure: number | null;
  /** La session rejouée (Sessions). */
  session: number | null;
  /** Le moment voulu, en secondes depuis son début ; ou l'instant (ms) d'une commande trouvée (`t<ms>`). */
  at: number | null;
  atMs: number | null;
  /** Le k-ième terminal de la machine (1 : le premier). */
  nth: number;
}

function int(raw: string | undefined): number | null {
  if (!raw || !/^\d{1,15}$/.test(raw)) return null;
  const n = Number(raw);
  return n > 0 ? n : null;
}

/** La route d'un onglet et de son objet ; un objet illisible retombe sur la liste, un onglet de fiche inconnu sur
 *  l'Aperçu. */
export function readRoute(tab: string | null, item: string | null): ServersRoute {
  const view = tab === "sessions" || tab === "terminal" ? tab : "machines";
  const parts = (item ?? "").split("/");
  const out: ServersRoute = { view, machine: null, tab: "apercu", procedure: null, session: null, at: null, atMs: null, nth: 1 };
  if (view === "machines") {
    out.machine = int(parts[0]);
    if (out.machine !== null) {
      const t = parts[1] as MachineTab;
      out.tab = MACHINE_TABS.some(([k]) => k === t) ? t : "apercu";
      if (out.tab === "procedures") out.procedure = int(parts[2]);
    }
  } else if (view === "sessions") {
    out.session = int(parts[0]);
    const at = parts[1] ?? "";
    if (out.session !== null && /^\d{1,9}(\.\d+)?$/.test(at)) out.at = Number(at);
    if (out.session !== null && /^t\d{1,15}$/.test(at)) out.atMs = Number(at.slice(1));
  } else {
    out.machine = int(parts[0]);
    out.nth = int(parts[1]) ?? 1;
  }
  return out;
}

export function machineHash(id?: number | null, tab?: MachineTab | null, procedure?: number | null): string {
  if (!id) return `#${ID}/machines`;
  const t = tab && tab !== "apercu" ? tab : null;
  const parts: Array<string | number> = [id];
  if (t ?? procedure) parts.push(t ?? "procedures");
  if (procedure) parts.push(procedure);
  return `#${ID}/machines/${parts.join("/")}`;
}

export function sessionHash(id?: number | null, at?: number | null): string {
  if (!id) return `#${ID}/sessions`;
  return `#${ID}/sessions/${id}${at !== null && at !== undefined ? `/${Math.max(0, Math.floor(at))}` : ""}`;
}

/** Le lecteur d'une session, au moment d'une commande (son instant, en ms). */
export function sessionAtHash(id: number, atMs: number): string {
  return `#${ID}/sessions/${id}/t${Math.max(0, Math.floor(atMs))}`;
}

export function terminalHash(machine?: number | null, nth = 1): string {
  if (!machine) return `#${ID}/terminal`;
  return `#${ID}/terminal/${machine}${nth > 1 ? `/${nth}` : ""}`;
}

// ── Les niveaux de Mika ──────────────────────────────────────────────

export interface LevelWords {
  code: ServerLevel;
  label: string;
  icon: IconName;
  says: string;
}

/** Ses quatre niveaux, leurs mots et leur icône (la maquette). */
export const LEVELS: readonly LevelWords[] = [
  { code: "invisible", label: tr("Invisible"), icon: "eye-off", says: tr("Elle ignore que cette machine existe : ni son nom, ni ses procédures, ni ses sessions. Elle ne s'y connecte jamais.") },
  { code: "connait", label: tr("La connaît"), icon: "eye", says: tr("Le nom, à quoi elle sert, ses procédures, l'historique des sessions. Elle t'en parle ; elle ne s'y connecte pas.") },
  { code: "accord", label: tr("Sur ton accord"), icon: "shield", says: tr("Chaque commande qu'elle voudrait lancer passe par une carte, dans le chat ou dans ton terminal ; tu peux lui accorder 30 min d'un coup.") },
  { code: "seule", label: tr("Seule"), icon: "bolt", says: tr("Elle lance ses commandes et tes procédures validées sans demander. Les commandes sensibles passent toujours par ta carte, et elle ne confirme jamais une clé d'hôte.") },
];

export function levelOf(code: string): LevelWords {
  return LEVELS.find((l) => l.code === code) ?? LEVELS[0];
}

/** Elle se connecte à la machine (« Sur ton accord » ou « Seule »). */
export function connects(level: string): boolean {
  return level === "accord" || level === "seule";
}

// ── Qui ──────────────────────────────────────────────────────────────

/** Le prénom d'un nom complet. */
export function firstName(full: string): string {
  return (full || "").trim().split(/\s+/)[0] ?? "";
}

/** « Toi », « Mika », « Léa », « Une personne oubliée ». */
export function whoName(who: Who | null | undefined, full = false): string {
  if (!who || !who.kind) return tr("Personne");
  if (who.kind === "mika") return tr("Mika");
  if (who.kind === "oubliee") return tr("Une personne oubliée");
  if (who.me) return tr("Toi");
  return (full ? who.name : firstName(who.name)) || who.key;
}

/** En minuscules au fil d'une phrase : « toi », « Léa ». */
export function whoInline(who: Who | null | undefined): string {
  const n = whoName(who);
  return n === tr("Toi") ? tr("toi") : n;
}

export function isHer(who: Who | null | undefined): boolean {
  return who?.kind === "mika";
}

// ── Les sessions ─────────────────────────────────────────────────────

const ORIGIN_SHORT: Record<string, string> = {
  terminal: tr("terminal web"), chat: "chat", pro: tr("mode pro"), procedure: tr("procédure"), rebond: tr("rebond sur ta session"),
};

/** D'où vient une session, en mots courts (« terminal web », « procédure », « agent claude-code »). */
export function originWords(origin: SessionOrigin | string): string {
  if (origin.startsWith("agent:")) return tr`agent ${origin.slice("agent:".length)}`;
  return ORIGIN_SHORT[origin] ?? origin;
}

/** Par où elle passe : « par le serveur », « rebond via vps ». */
export function routeWords(route: RouteInfo | null | undefined): string {
  if (!route) return tr("par le serveur");
  if (route.kind === "rebond") return tr`rebond via ${route.via?.name || tr("une autre machine")}`;
  return route.label || tr("par le serveur");
}

/** Par où passe un terminal ouvert (la trame `ready`) : le rebond, sinon le relais (ADR 0392), sinon le serveur. */
export function terminalWay(ready: { via: { name: string } | null; relay?: { name: string } | null } | null | undefined): string {
  if (ready?.via) return tr`par rebond via ${ready.via.name}`;
  return ready?.relay ? tr`par le relais « ${ready.relay.name} »` : tr("par le serveur");
}

/** La route d'une machine (sa première), comme l'en-tête de sa fiche la dit. */
export function machineRoute(m: Pick<Machine, "routes">): string {
  const r = m.routes[0];
  if (!r) return tr("par le serveur");
  if (r.kind === "rebond") return tr`rebond par ${r.via?.name || tr("une autre machine")}`;
  return r.label || tr("par le serveur");
}

/** La route par un relais, comme l'API la nomme (ADR 0392). */
export function relayRoute(id: number): string {
  return `relais:${id}`;
}

/** Le relais d'une machine (sa première route qui en est un) ; `undefined` : aucun. */
export function relayOf(m: Pick<Machine, "routes"> | undefined): RouteInfo | undefined {
  return m?.routes.find((r) => r.kind === "relais");
}

/** Les routes à enregistrer : celles de la machine qui restent, dans leur ordre (la première sert d'abord), puis les
 *  neuves. Un relais neuf (ADR 0392) passe devant le serveur : débranché, il lui cède la place, l'inverse n'arrive
 *  jamais. Une route que l'écran ne montre pas reste, l'enregistrer ne la retire jamais : un relais quand `relayShown`
 *  est faux (ses relais ne se sont pas lus), tout autre relais que le premier. */
export function routesToSave(m: Pick<Machine, "routes"> | undefined, chosen: string[], relayShown = false): string[] {
  const shown = relayShown ? relayOf(m)?.route : undefined;
  const settable = (r: RouteInfo) => r.kind === "serveur" || r.kind === "rebond" || r.route === shown;
  const had = (m?.routes ?? []).filter((r) => !settable(r) || chosen.includes(r.route)).map((r) => r.route);
  const fresh = chosen.filter((r) => !had.includes(r));
  const relays = fresh.filter((r) => r.startsWith("relais:"));
  const out = [...had, ...fresh.filter((r) => !relays.includes(r))];
  const server = out.indexOf("serveur");
  out.splice(server < 0 ? out.length : server, 0, ...relays);
  return out;
}

/** Un poids, en base 1024 : « 812 o », « 1,3 Ko », « 41 Mo », « 1,4 Go ». */
export function bytesWords(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  const units = [tr("o"), tr("Ko"), tr("Mo"), tr("Go")];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const shown = unit === 0 || value >= 10 ? String(Math.round(value)) : decimal((Math.round(value * 10) / 10).toString());
  return `${shown} ${units[unit]}`;
}

/** Une durée : « 42 s », « 18 min », « 1 h 05 ». */
export function durationWords(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
}

/** Le temps d'un lecteur : « 01:23 ». */
export function mmss(t: number): string {
  const s = Math.max(0, Math.floor(t));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/** L'heure d'un instant (ms) : « 14:02 ». */
export function hhmm(ms: number): string {
  const d = new Date(ms);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** L'heure d'un instant à la seconde : « 14:02:31 ». */
export function hhmmss(ms: number): string {
  const d = new Date(ms);
  return `${hhmm(ms)}:${String(d.getSeconds()).padStart(2, "0")}`;
}

/** Ce que dit l'issue d'une session fermée : son dernier code de sortie. */
export function exitOf(s: Pick<Session, "exits" | "open">): number | null {
  if (s.open || !s.exits.length) return null;
  return s.exits[s.exits.length - 1];
}

/** Une heure de procédure (minutes après minuit) : « 03:30 ». */
export function dailyWords(minutes: number | null): string {
  if (minutes === null || minutes < 0) return "";
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

/** « 03:30 » → 210 ; vide → `null` (à la demande) ; illisible → `undefined`. */
export function readDaily(text: string): number | null | undefined {
  const t = text.trim();
  if (!t) return null;
  const m = /^(\d{1,2})[:h](\d{2})$/.exec(t);
  if (!m) return undefined;
  const hours = Number(m[1]);
  const minutes = Number(m[2]);
  if (hours > 23 || minutes > 59) return undefined;
  return hours * 60 + minutes;
}

/** Les commandes d'une procédure, telles qu'on les écrit : une par ligne, sans les lignes vides. */
export function stepsOf(text: string): string[] {
  return text.split("\n").map((l) => l.replace(/\s+$/, "")).filter((l) => l.trim());
}

/** Les étiquettes saisies : séparées par des virgules, sans doublon. */
export function tagsOf(text: string): string[] {
  const out: string[] = [];
  for (const t of text.split(",").map((x) => x.trim()).filter(Boolean)) if (!out.includes(t)) out.push(t);
  return out;
}

/** Une commande à surligner : chaque mot cherché, sans casse (le texte reste échappé par l'appelant). */
export function searchWords(q: string): string[] {
  return q.toLowerCase().split(/\s+/).filter(Boolean);
}

/** Une ligne du serveur de Mika dans l'écran du terminal, en gris (ou jaune, ou rouge). Ses textes viennent d'autres
 *  personnes (un nom de machine, une raison de fermeture) : aucun caractère de contrôle n'y passe, qui effacerait ou
 *  réécrirait l'écran (une fausse « clé d'hôte vérifiée »). */
export function sysLine(text: string, tone: "sys" | "warn" | "bad" = "sys"): string {
  const color = tone === "warn" ? "33" : tone === "bad" ? "31" : "90";
  return `\x1b[3;${color}m${text.replace(/[\x00-\x1f\x7f-\x9f]/g, "")}\x1b[0m\r\n`;
}

/** La commande qui pose une clé publique sur la machine. */
export function authorizedKeysLine(publicKey: string): string {
  const safe = publicKey.replace(/'/g, "");
  return `mkdir -p ~/.ssh && echo '${safe}' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys`;
}

/** L'issue d'un lancement de procédure (`runs[].status`, les mots du runtime) : sa classe d'étiquette, son mot. */
export function runTag(ok: boolean, status: string, exit: number | null): readonly [string, string] {
  if (status === "attend") return ["warn", tr("attend un accord")];
  if (status === "acceptée") return ["accent", tr("en cours")];
  if (ok) return ["ok", tr`code ${exit ?? 0}`];
  if (status === "refusée") return ["danger", tr("refusée")];
  if (status === "expirée") return ["", tr("sans réponse")];
  return ["danger", exit !== null && exit !== undefined ? tr`code ${exit}` : tr("échec")];
}

// ── L'écran enregistré ───────────────────────────────────────────────

/** Un repère de l'enregistrement : une commande repérée (`c`), une commande de Mika en rebond (`k`), une injection
 *  (`i`), autre chose (`x`). */
export interface Mark {
  t: number;
  kind: "c" | "k" | "i" | "x";
  text: string;
}

/** Ce que dit un repère (`adapters/ssh/recorder.py` : « commande repérée : … », « Mika (rebond) : … », « injection
 *  de … », « Mika (tapé) : … ») : écrit en français dans l'enregistrement, quelle que soit la langue. */
export function markOf(t: number, data: string): Mark {
  const spotted = /^commande repérée : ([\s\S]*)$/.exec(data);
  if (spotted) return { t, kind: "c", text: spotted[1] };
  const injected = /^injection de ([\s\S]*)$/.exec(data);
  if (injected) return { t, kind: "i", text: injected[1] };
  const rebound = /^(?:[^:]*\(rebond\)|rebond) : ([\s\S]*)$/.exec(data);
  if (rebound) return { t, kind: "k", text: rebound[1] };
  // une commande qu'elle a tapée dans le terminal d'une personne (ADR 0343)
  const typed = /^(?:([^:]*) \(tapé\)|tapé) : ([\s\S]*)$/.exec(data);
  if (typed) return { t, kind: "x", text: typed[1] ? tr`${typed[1]} (tapé) : ${typed[2]}` : tr`tapé : ${typed[2]}` };
  return { t, kind: "x", text: data };
}

/** Ce que repère la frise : une commande `exit` ne compte pas. */
export function marksOf(events: ReadonlyArray<readonly [number, string, string]>): Mark[] {
  return events.filter((e) => e[1] === "m").map((e) => markOf(e[0], e[2])).filter((m) => !(m.kind === "c" && m.text.trim() === "exit"));
}

/** Le prochain moment où l'écran change, après `t` ; `null` : plus rien. */
export function nextEventAfter(events: ReadonlyArray<readonly [number, string, string]>, t: number): number | null {
  for (const e of events) if (e[0] > t + 0.01) return e[0];
  return null;
}

/** Ce qu'un lecteur qui saute les silences fait d'un temps : au-delà de 2 s sans rien, il va 1,5 s avant la suite. */
export function skipSilence(events: ReadonlyArray<readonly [number, string, string]>, t: number): number {
  const next = nextEventAfter(events, t);
  return next !== null && next - t > 2 ? next - 1.5 : t;
}

// ── Les demandes d'accord ────────────────────────────────────────────

/** La commande d'une demande : la ligne qui suit « elle lancera : » (`bastion.cards.what_*`), sinon la première. */
export function accordCommand(text: string): string {
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  return (lines.length > 1 ? lines[1] : lines[0]) ?? "";
}

/** Ce que Mika voudrait faire, d'après l'opération de la demande. */
export function accordVerb(op: string): string {
  if (op === "lire") return tr("Mika voudrait lire");
  if (op === "ecrire") return tr("Mika voudrait écrire");
  if (op === "procedure") return tr("Mika voudrait lancer la procédure");
  return tr("Mika voudrait lancer");
}
