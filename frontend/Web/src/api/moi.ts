/**
 * L'API par personne (`/api/moi/…`, ADR 0187 ; le contrat : `backend/docs/protocole-moi.md`) : ce que montrent
 * Outils, Mail, Teams, Téléphone et Paramètres — ses boîtes, ses comptes Teams, ses téléphones, ses services, ses
 * partages et ses droits, tels que le moteur les calcule pour elle. Sous la session du navigateur ; une écriture
 * passe par `sendJson` ou `sendForm` (et `postJson`, `postForm` de `network/api.ts` dessous), les seuls chemins qui portent
 * le jeton CSRF. Chaque
 * domaine a son client typé à côté (`mail.ts`, `teams.ts`, `phone.ts`, `contacts.ts`, `rights.ts`, `settings.ts`,
 * `shares.ts`, `mcp.ts`).
 */
import { tr } from "../lang/tr";
import { API_BASE, BackendUnreachableError, postForm, postJson } from "../network/api";

export { postJson };

/** Un refus du serveur : il a répondu, il dit non (`{"error": "…"}` en français quand il le dit) ; ``fields`` : un
 * message par champ d'un formulaire refusé. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly fields: Record<string, string> = {},
    /** Un mot stable qu'un écran reconnaît sans lire la phrase (`insecure_transport` : le coffre en http hors du
     *  réseau local, `protocole-moi.md`) ; vide sinon. */
    readonly code: string = "",
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Le refus d'une réponse qui n'est pas `ok` : sa phrase, ses champs, son code. */
function refusal(resp: Response, got: unknown): ApiError {
  const o = got && typeof got === "object" ? (got as { error?: unknown; fields?: unknown; code?: unknown }) : {};
  // ce que chaque paramètre refusé demande (un 400, un 409 de `near=ici`)
  const fields = o.fields && typeof o.fields === "object" ? (o.fields as Record<string, string>) : {};
  return new ApiError(resp.status, typeof o.error === "string" && o.error ? o.error : statusMessage(resp.status), fields,
    typeof o.code === "string" ? o.code.slice(0, 40) : "");
}

/** Le texte qu'on montre pour un statut sans message. */
export function statusMessage(status: number): string {
  if (status === 401) return tr("Ta session a expiré : reconnecte-toi.");
  if (status === 403) return tr("Ce n'est pas à toi.");
  if (status === 404) return tr("Introuvable.");
  if (status === 429) return tr("Trop de demandes d'affilée : attends un instant.");
  if (status >= 500) return tr("Le serveur n'a pas pu répondre.");
  return tr`Refusé (HTTP ${status}).`;
}

/**
 * Lire une ressource de l'API, en JSON, avec la session (`credentials: "include"`). Jamais depuis le cache du
 * navigateur : ce sont les données de la personne, et le moteur peut les changer à tout moment.
 */
export async function getJson<T = unknown>(path: string): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      credentials: "include",
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
  } catch (err) {
    throw new BackendUnreachableError(err);
  }
  const body: unknown = await resp.json().catch(() => null);
  if (!resp.ok) throw refusal(resp, body);
  return body as T;
}

/** Les adresses de l'API par personne, pour qu'aucun écran ne les écrive à la main. */
export const MOI = "/api/moi";

/** Ce que rend une écriture réussie (`protocole-moi.md` § 1), plus ce que chaque route ajoute. */
export interface Done {
  ok: true;
  message: string;
  deduped?: boolean;
}

/**
 * Écrire par l'API (`POST`, corps JSON, jeton CSRF : `postJson` de `network/api.ts`). ``nonce`` : la clé d'un envoi (un
 * double clic ne refait rien). Un refus lève `ApiError`, avec ses messages par champ.
 */
export async function sendJson<T = Done>(path: string, body: Record<string, unknown>, nonce = ""): Promise<T> {
  let resp: Response;
  try {
    resp = await postJson(path, nonce ? { ...body, nonce } : body);
  } catch (err) {
    if (err instanceof BackendUnreachableError) throw err;
    throw new BackendUnreachableError(err);
  }
  return answer<T>(resp);
}

/**
 * Écrire avec des fichiers (`POST`, `multipart/form-data`, jeton CSRF) : les mêmes champs qu'en JSON (un booléen faux,
 * une chaîne vide sont absents), chaque fichier sous `files`. Un refus lève `ApiError`, comme `sendJson`.
 */
export async function sendForm<T = Done>(path: string, fields: Record<string, unknown>, files: readonly File[], nonce = ""): Promise<T> {
  const form = new FormData();
  for (const [key, value] of Object.entries(nonce ? { ...fields, nonce } : fields)) {
    if (value === undefined || value === null || value === "" || value === false) continue;
    form.set(key, value === true ? "1" : String(value));
  }
  for (const file of files) form.append("files", file, file.name);
  return answer<T>(await postForm(path, form));
}

/** Ce qu'une écriture a donné, ou le refus qu'elle a dit. */
async function answer<T>(resp: Response): Promise<T> {
  const got: unknown = await resp.json().catch(() => null);
  if (!resp.ok) throw refusal(resp, got);
  return got as T;
}

/** Une adresse de l'API à ouvrir telle quelle (un fichier à télécharger, un cadre) : sur le serveur, pas sur Vite. */
export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}
