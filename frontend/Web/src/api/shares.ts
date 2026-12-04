/**
 * Ses partages (ADR 0188 ; `backend/src/mika/app/me/sharing.py`) : ce qu'elle partage — ses boîtes, ses comptes
 * Teams, ses services — avec qui et à quel niveau, ce qu'on lui partage, et les personnes à qui elle peut partager
 * (chaque compte actif, sauf elle). Seul le propriétaire partage, et seulement avec une personne qui a un compte.
 */
import { getJson, MOI, sendJson, type Done } from "./moi";

/** Une boîte, un compte Teams, un service, un agenda (ADR 0309 : il se partage depuis l'Agenda), une entrée ou une
 *  catégorie du coffre (ADR 0329 : `entree:<n>`, `categorie:<n>` ; elle se partage depuis le Coffre), une machine du
 *  bastion (ADR 0331 : `machine:<n>` ; elle se partage depuis sa fiche, onglet Accès). */
export type ShareKind = "mail" | "teams" | "mcp" | "agenda" | "coffre" | "serveurs";
/** Lire ; lire et préparer ; s'en servir — pour le coffre : l'utiliser, la modifier ; pour une machine : s'y
 *  connecter, l'administrer. */
export type ShareLevel = "lire" | "preparer" | "servir" | "utiliser" | "modifier" | "connecter" | "administrer";

/** Un niveau que la sorte d'un partage permet, tel que le serveur le dit (`levels`). */
export interface LevelChoice {
  code: ShareLevel;
  label: string;
}

export interface GivenShare {
  kind: ShareKind;
  key: string;
  title: string;
  /** La clé de la personne. */
  person: string;
  name: string;
  level: ShareLevel;
  /** Son niveau en mots, et ceux que sa sorte permet (absents d'un serveur plus ancien). */
  level_label?: string;
  levels?: LevelChoice[];
}

export interface ReceivedShare {
  kind: ShareKind;
  key: string;
  title: string;
  level: ShareLevel;
  owner_name: string;
  level_label?: string;
  levels?: LevelChoice[];
}

export interface Shares {
  given: GivenShare[];
  received: ReceivedShare[];
}

export interface Person {
  person: string;
  name: string;
  /** Une de ses propriétaires : ce qui est « à toi » est déjà à elle (un partage lui serait refusé). */
  owner?: boolean;
}

export function fetchShares(): Promise<Shares> {
  return getJson(`${MOI}/shares`);
}

export function fetchPeople(): Promise<{ items: Person[] }> {
  return getJson(`${MOI}/people`);
}

/** Partager une de ses ressources avec une personne, à un niveau ; un niveau vide retire le partage. */
export function setShare(kind: ShareKind, key: string, person: string, level: ShareLevel | ""): Promise<Done> {
  return sendJson(`${MOI}/shares/set`, { kind, key, person, level });
}
