/**
 * Les lectures que Téléphone, Carte, Outils et Paramètres partagent : une seule copie de chaque ressource de l'API par
 * personne, que chaque écran relit à son ouverture et qu'un geste invalide (une boîte ajoutée se voit aussi dans
 * Outils, un téléphone révoqué dans Téléphone). Ta dernière position est la même pour la Position du Téléphone et pour
 * la Carte (« Autour de moi », « Ma position » d'un itinéraire). Le direct (ADR 0308) les invalide aussi
 * (`followChanges`) : la prochaine lecture d'un écran repart du serveur.
 */
import { fetchAccounts, fetchAgendaRights, fetchCalendars } from "../api/agenda";
import { fetchBrowser } from "../api/browser";
import { fetchMe } from "../api/me";
import { fetchServices } from "../api/mcp";
import { fetchPhones, fetchPosition } from "../api/phone";
import { fetchServersSettings } from "../api/servers";
import { fetchRights } from "../api/rights";
import { fetchBox, fetchBoxes, fetchTeamsAccount, fetchTeamsAccounts } from "../api/settings";
import { fetchPeople, fetchShares } from "../api/shares";
import type { Live, Topic } from "../live/live";
import { Cached, CachedMap } from "./kit";

type Copy = Cached<unknown> | CachedMap<unknown>;

/** Toutes les copies de ce module, dans l'ordre où elles naissent : chaque ouverture de la connexion les invalide. */
const COPIES: Copy[] = [];

/** Une copie partagée, inscrite à sa création parmi celles que la resynchronisation invalide (`store.test.ts` échoue
 *  sur une copie exportée qui ne l'est pas). */
function shared<C extends Copy>(copy: C): C {
  COPIES.push(copy);
  return copy;
}

export const me = shared(new Cached(fetchMe, 30_000));
export const boxes = shared(new Cached(fetchBoxes, 15_000));
export const boxSettings = shared(new CachedMap(fetchBox, 10_000));
export const teamsAccounts = shared(new Cached(fetchTeamsAccounts, 15_000));
export const teamsSettings = shared(new CachedMap(fetchTeamsAccount, 10_000));
/** Son navigateur (ADR 0402), ses sites, ce qui y arrête Mika : Paramètres › Navigateur, et les cartes du Chat. */
export const browser = shared(new Cached(fetchBrowser, 10_000));
export const phones = shared(new Cached(fetchPhones, 15_000));
export const position = shared(new Cached(fetchPosition, 15_000));
export const services = shared(new Cached(fetchServices, 10_000));
export const shares = shared(new Cached(fetchShares, 15_000));
export const people = shared(new Cached(fetchPeople, 60_000));
export const rights = shared(new Cached(fetchRights, 20_000));
/** Ses agendas et ses comptes d'agenda (ADR 0309) : l'Agenda, Paramètres › Agendas et Outils › Droits les partagent. */
export const agendaCalendars = shared(new Cached(fetchCalendars, 20_000));
export const agendaAccounts = shared(new Cached(fetchAccounts, 15_000));
/** Le tableau de droits de chacun de ses agendas (Outils › Droits le règle, Paramètres › Agendas le résume). */
export const agendaRights = shared(new CachedMap(fetchAgendaRights, 20_000));
/** Ce qui vaut pour toutes ses machines (ADR 0331–0334) : Paramètres › Serveurs, la garde que Serveurs dit, les
 *  machines d'une clé SSH que le Coffre montre. */
export const serversSettings = shared(new Cached(fetchServersSettings, 60_000));

/**
 * Ce que chaque sujet du direct rend périmé ici (`protocole-moi.md`, § 2 bis) : `settings`, ce que règle Paramètres
 * (boîtes, comptes Teams, services, partages, droits) ; `mail` et `teams`, l'état d'une boîte ou d'un compte que
 * Paramètres montre (sa dernière relève, sa panne, le dernier lot de son extension). Le reste n'a pas de copie ici.
 */
export const STALE_ON: Readonly<Partial<Record<Topic, readonly Copy[]>>> = {
  me: [me],
  mail: [boxes, boxSettings],
  teams: [teamsAccounts, teamsSettings],
  "phone.position": [position],
  "phone.phones": [phones],
  settings: [boxes, boxSettings, teamsAccounts, teamsSettings, services, shares, people, rights],
  agenda: [agendaCalendars, agendaAccounts, agendaRights, shares],
  serveurs: [serversSettings],
  navigateur: [browser],
  coffre: [serversSettings],
};

/** Le direct : chaque sujet invalide ses copies ; chaque ouverture de la connexion, toutes (`COPIES` : rien n'est
 *  rattrapé). À brancher avant les écrans, pour qu'une lecture qu'ils lancent sur le même sujet reparte bien du
 *  serveur. */
export function followChanges(service: Live): void {
  for (const [topic, copies] of Object.entries(STALE_ON) as [Topic, readonly Copy[]][]) {
    service.onChange(topic, () => {
      for (const c of copies) c.invalidate();
    });
  }
  service.onResync(() => {
    for (const c of COPIES) c.invalidate();
  });
}
