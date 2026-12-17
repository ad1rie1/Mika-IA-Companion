/**
 * Les mots d'une carte, en français : distances, durées, modes, ce qu'un trajet peut éviter et ce qu'il évite, les
 * jours d'un voyage (en long, et en court pour un menu). Purs : le chat (ses miniatures) et l'écran Carte les partagent.
 */
import { decimal, locale, many, tr } from "../lang/tr";

/** « 14:05 » (comme `shared/dates.ts::clock`). */
function clock(ms: number): string {
  return new Date(ms).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
}

/** Un espace insécable entre les milliers : « 1 388 km » ne se coupe pas en fin de ligne. */
function grouped(n: number): string {
  return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}

/** « 850 m », « 5,8 km », « 47 km », « 1 388 km ». */
export function km(meters: number | null | undefined): string {
  if (typeof meters !== "number" || !Number.isFinite(meters) || meters < 0) return "";
  if (meters < 1000) return `${Math.max(0, Math.round(meters / 10) * 10)} m`;
  if (meters < 10_000) return `${decimal((meters / 1000).toFixed(1).replace(".0", ""))} km`;
  return `${grouped(meters / 1000)} km`;
}

/** « 1 min », « 45 min », « 7 h 05 », « 16 h ». */
export function duration(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "";
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} h ${String(rest).padStart(2, "0")}` : `${hours} h`;
}

export const MODE_LABELS: Record<string, string> = { voiture: tr("Voiture"), velo: tr("Vélo"), pied: tr("À pied") };
const MODE_WORDS: Record<string, string> = { voiture: tr("en voiture"), velo: tr("à vélo"), pied: tr("à pied") };

/** « en voiture », « à vélo », « à pied ». */
export function modeWords(mode: string): string {
  return MODE_WORDS[mode] ?? mode;
}

/**
 * Ce qu'un trajet en voiture peut éviter, dans l'ordre de l'écran (`AVOIDS`, `api/carte.ts`) : une seule table, que
 * lisent Itinéraire (« Éviter les péages ») et les fenêtres d'un voyage (« En voiture, éviter » : « les péages »).
 */
export const AVOID_LABELS: Readonly<Record<string, string>> = { peages: tr("les péages"), autoroutes: tr("les autoroutes"), ferries: tr("les ferries") };

/** Ce qu'un trajet évite, en mots : « sans péage ni autoroute », ou « péages acceptés » en voiture. */
export function avoidWords(avoid: readonly string[], mode = "voiture"): string {
  const parts = [
    ...(avoid.includes("peages") ? [tr("péage")] : []),
    ...(avoid.includes("autoroutes") ? [tr("autoroute")] : []),
    ...(avoid.includes("ferries") ? [tr("ferry")] : []),
  ];
  if (!parts.length) return mode === "voiture" ? tr("péages acceptés") : "";
  return tr`sans ${parts.length > 1 ? tr`${parts.slice(0, -1).join(", ")} ni ${parts[parts.length - 1]}` : parts[0]}`;
}

const WEEKDAYS = [tr("dim."), tr("lun."), tr("mar."), tr("mer."), tr("jeu."), tr("ven."), tr("sam.")];
const MONTHS = [tr("janvier"), tr("février"), tr("mars"), tr("avril"), tr("mai"), tr("juin"), tr("juillet"), tr("août"), tr("septembre"), tr("octobre"),
  tr("novembre"), tr("décembre")];

/** Une date `AAAA-MM-JJ` en date locale (minuit), sinon `null`. */
export function isoDay(text: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text.trim());
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return d.getMonth() === Number(m[2]) - 1 ? d : null;
}

/** `AAAA-MM-JJ` d'une date locale. */
export function isoOf(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function dayNumber(d: Date): string {
  return d.getDate() === 1 ? tr("1er") : String(d.getDate());
}

/** « sam. 3 avril » (et l'année, si ce n'est pas celle de `now`). */
export function dayLabel(iso: string, now: number): string {
  const d = isoDay(iso);
  if (!d) return "";
  const year = d.getFullYear() !== new Date(now).getFullYear() ? ` ${d.getFullYear()}` : "";
  return `${WEEKDAYS[d.getDay()]} ${dayNumber(d)} ${MONTHS[d.getMonth()]}${year}`;
}

/**
 * Les dates d'un voyage : « sam. 3 avril », « sam. 21 et dim. 22 novembre », « du sam. 3 au mer. 7 avril 2027 » ;
 * « · passé » quand son dernier jour l'est. Sans date de départ : vide.
 */
export function tripDates(start: string, days: number, now: number): string {
  const first = isoDay(start);
  if (!first) return "";
  const n = Math.max(1, days);
  const last = new Date(first.getFullYear(), first.getMonth(), first.getDate() + n - 1);
  const year = last.getFullYear() !== new Date(now).getFullYear() ? ` ${last.getFullYear()}` : "";
  const sameMonth = first.getMonth() === last.getMonth() && first.getFullYear() === last.getFullYear();
  const a = `${WEEKDAYS[first.getDay()]} ${dayNumber(first)}${sameMonth ? "" : ` ${MONTHS[first.getMonth()]}`}`;
  const b = `${WEEKDAYS[last.getDay()]} ${dayNumber(last)} ${MONTHS[last.getMonth()]}${year}`;
  const text = n === 1 ? b : n === 2 ? tr`${a} et ${b}` : tr`du ${a} au ${b}`;
  const today = new Date(now);
  const past = last.getTime() < new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
  return past ? tr`${text} · passé` : text;
}

const MONTHS_SHORT = [tr("janv."), tr("févr."), tr("mars"), tr("avr."), tr("mai"), tr("juin"), tr("juil."), tr("août"), tr("sept."), tr("oct."), tr("nov."), tr("déc.")];

/**
 * Les dates d'un voyage en court, là où la place manque (le menu « Ajouter au voyage », sur un téléphone) : « 3 avr. »,
 * « 3–7 avr. », « 30 mars–2 avr. 2027 » (l'année, si ce n'est pas celle de `now`). Sans date de départ : vide.
 */
export function tripSpan(start: string, days: number, now: number): string {
  const first = isoDay(start);
  if (!first) return "";
  const n = Math.max(1, days);
  const last = new Date(first.getFullYear(), first.getMonth(), first.getDate() + n - 1);
  const year = last.getFullYear() !== new Date(now).getFullYear() ? ` ${last.getFullYear()}` : "";
  const end = `${dayNumber(last)} ${MONTHS_SHORT[last.getMonth()]}${year}`;
  if (n === 1) return end;
  const sameMonth = first.getMonth() === last.getMonth() && first.getFullYear() === last.getFullYear();
  return `${dayNumber(first)}${sameMonth ? "" : ` ${MONTHS_SHORT[first.getMonth()]}`}–${end}`;
}

/** Le dernier jour d'un voyage est-il passé ? */
export function tripPast(start: string, days: number, now: number): boolean {
  return tripDates(start, days, now).endsWith(tr("· passé"));
}

/** « arrivée vers 15:35 si tu pars maintenant ». */
export function arrival(now: number, seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  return tr`arrivée vers ${clock(now + seconds * 1000)} si tu pars maintenant`;
}

/** « 3 jours », « 1 arrêt ». */
export function plural(n: number, one: string, several = `${one}s`): string {
  return `${n.toLocaleString(locale())} ${many(n) ? several : one}`;
}

/** Ce qu'est un lieu, en une ligne : « Camping · Sévrier ». */
export function placeWhat(p: { kind_fr?: string; town?: string; category?: string }): string {
  return [p.kind_fr || (p.category === "adresse" ? tr("Adresse") : ""), p.town].filter(Boolean).join(" · ");
}
