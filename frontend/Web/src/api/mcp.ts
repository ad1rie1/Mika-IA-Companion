/**
 * Ses services MCP (ADR 0192 ; `protocole-moi.md` § 8) : ceux qu'elle a branchés, à elle — distants, par une adresse
 * https —, leur état, leurs outils (coupés tant qu'on ne les a pas choisis, ADR 0129) et leurs lignes d'accès ; et ceux
 * qu'on lui partage (ADR 0188), en lecture. Ce que Mika en offre reste dans la matrice des droits (`rights.ts`).
 */
import { getJson, MOI, sendJson, type Done } from "./moi";

/** `jamais`, `connecte`, `erreur`, `panne`, `incomplet`, `inactif` */
export type ServiceState = "jamais" | "connecte" | "erreur" | "panne" | "incomplet" | "inactif";
/** Ce qu'on choisit pour un outil : coupé, servi en lecture, servi en action ; vide : jamais choisi. */
export type ToolChoice = "non" | "lecture" | "action";

export interface ServiceTool {
  remote: string;
  /** Son nom chez Mika (vide : jamais regardé). */
  name: string;
  description: string;
  choice: ToolChoice | "";
  new: boolean;
  changed: boolean;
}

/** Une ligne d'accès, en codes et en mots. */
export interface AccessLine {
  who: string;
  when: string;
  /** Elle ne désigne que toi : ta ligne, pas un partage (jamais déduit d'un nom : deux personnes peuvent le porter). */
  mine: boolean;
  read: string;
  act: string;
  keep: string;
  read_words: string;
  act_words: string;
  keep_words: string;
  tools: string[];
}

/** Ce qu'un service prend dans ton coffre (ADR 0329) : `target` (`entete:<Nom>` ; la console règle aussi `jeton`
 *  et `variable:<NOM>`), l'entrée (son numéro, son nom), ce qui précède la valeur (`Bearer `), et si l'entrée est
 *  encore dans ton coffre et accepte le service (`ok`). Jamais une valeur. */
export interface ServiceVault {
  target: string;
  entry: number;
  name: string;
  prefix: string;
  ok: boolean;
}

/** Ce qu'on envoie : la liste entière de ce qu'il prend dans ton coffre (`[]` : plus rien). */
export interface ServiceVaultIn {
  target: string;
  entry: number;
  prefix?: string;
}

export interface Service {
  name: string;
  purpose: string;
  when_to_use: string;
  enabled: boolean;
  url: string;
  /** Des en-têtes sont gardés (jamais rendus). */
  headers: boolean;
  /** Ce qu'il prend dans ton coffre (absent d'un serveur sans coffre). */
  vault?: ServiceVault[];
  state: ServiceState | string;
  detail: string;
  tools: ServiceTool[];
  access: AccessLine[];
  default: AccessLine | null;
}

/** Un outil d'un service qu'on te partage, servi par son propriétaire (ni coupé, ni changé depuis son choix). */
export interface SharedTool {
  remote: string;
  name: string;
  description: string;
  /** `lecture` : il lit ; `action` : il agit. */
  choice: "lecture" | "action" | string;
}

/** Un service qu'une autre personne te partage, en lecture : ni son adresse, ni ses en-têtes, ni le détail d'une panne. */
export interface ReceivedService {
  name: string;
  purpose: string;
  enabled: boolean;
  state: ServiceState | string;
  tools: SharedTool[];
  /** `lire` : ses outils qui lisent ; `servir` : aussi ceux qui agissent. */
  level: "lire" | "servir" | string;
  /** Ta ligne : ce que Mika fait pour toi d'un outil qui lit, d'un outil qui agit, et ce qu'elle en garde. */
  line: AccessLine;
  owner_name: string;
}

export interface Services {
  plugged: boolean;
  items: Service[];
  /** Ceux qu'on te partage (ADR 0188). */
  received: ReceivedService[];
}

export interface PlugForm {
  name: string;
  purpose: string;
  url: string;
  headers?: string;
  when_to_use?: string;
}

export interface ServiceValues {
  purpose: string;
  when_to_use: string;
  enabled: boolean;
  url: string;
  /** Laissés vides, les en-têtes gardés restent ; une adresse qui mène ailleurs les redemande (ADR 0236). */
  secret_headers: string;
  /** Vrai : les en-têtes gardés sont retirés. */
  clear_headers: boolean;
  /** La liste entière de ce qu'il prend dans ton coffre ; une adresse qui mène ailleurs la redemande. */
  vault: ServiceVaultIn[];
}

export function fetchServices(): Promise<Services> {
  return getJson(`${MOI}/mcp/services`);
}

export function plugService(form: PlugForm, nonce = ""): Promise<Done & { name: string }> {
  return sendJson(`${MOI}/mcp/plug`, { ...form }, nonce);
}

/** Rouvrir une session et relire ses outils : `ok` faux quand le service ne répond pas. */
export function testService(name: string): Promise<{ ok: boolean; message: string }> {
  return sendJson(`${MOI}/mcp/test`, { name });
}

export function chooseTools(name: string, choices: Record<string, ToolChoice>): Promise<Done & { decided?: unknown }> {
  return sendJson(`${MOI}/mcp/tools`, { name, choices });
}

export function saveService(name: string, values: Partial<ServiceValues>): Promise<Done> {
  return sendJson(`${MOI}/mcp/save`, { name, values });
}

export function removeService(name: string): Promise<Done> {
  return sendJson(`${MOI}/mcp/remove`, { name });
}
