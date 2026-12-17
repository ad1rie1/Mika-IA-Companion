/**
 * Carte : ce qui se calcule sans DOM ni réseau — l'ordre des arrêts d'un voyage et où un geste les met (un geste qui ne
 * change rien, ce qu'en dit un lecteur d'écran), une note changée, ce dont son trajet dépend, le jour et la place d'un
 * lieu croisé le long du trajet, ce que la fenêtre d'un voyage envoie, tes choix d'itinéraire face à ceux d'un trajet
 * de Mika, jusqu'où une recherche est allée, la ville qu'un texte nomme et où la carte montre un lieu qu'on touche, la
 * fiche d'un lieu dans la route, les cuisines d'une liste, un itinéraire en GPX, les phrases qu'on prépare pour Mika,
 * le contrôle qui garde la main d'un dessin à l'autre, les icônes des catégories.
 */
import { tr } from "../../lang/tr";
import { AVOIDS, EVENT_REF, MODES, PLACE_REF, type Place, type Route, type Trip, type TripRoute, type TripStop, type TripValues } from "../../api/carte";
import { meters, validPoint } from "../../map/mapgeo";
import type { MapFocus } from "../../map/scene";
import { safeDecode, type LatLon } from "../../map/polyline";
import type { IconName } from "../../shell/icons";
import { duration, km, modeWords } from "../../map/words";

// ── Les arrêts d'un voyage ───────────────────────────────────────────

/** Ses arrêts dans l'ordre du voyage, avec leur jour et leur numéro (1, 2, 3… d'un bout à l'autre). */
export function orderedStops(trip: Trip): { stop: TripStop; day: number; n: number }[] {
  let n = 0;
  return trip.days.flatMap((d) => d.stops.map((stop) => ({ stop, day: d.n, n: ++n })));
}

/**
 * Où un arrêt déplacé atterrit : le jour `day`, posé avant l'arrêt `before` (ou à la fin du jour si `before` est vide)
 * — en `index`, sa place parmi les **autres** arrêts du jour, comme l'API la lit (`plugins/trips::place`).
 */
export function dropIndex(trip: Trip, moving: string, day: number, before: string | null): number {
  const others = (trip.days.find((d) => d.n === day)?.stops ?? []).filter((s) => s.id !== moving);
  if (!before) return -1;
  const at = others.findIndex((s) => s.id === before);
  return at < 0 ? -1 : at;
}

/** Le voyage tel qu'il sera une fois l'arrêt déplacé (pour le montrer avant que le serveur le dise). */
export function movedTrip(trip: Trip, moving: string, day: number, index: number): Trip {
  const stop = trip.days.flatMap((d) => d.stops).find((s) => s.id === moving);
  if (!stop) return trip;
  const lastDay = Math.max(day, ...trip.days.map((d) => d.n));
  const days = Array.from({ length: lastDay }, (_, i) => {
    const n = i + 1;
    const found = trip.days.find((d) => d.n === n);
    return { n, date: found?.date ?? "", stops: (found?.stops ?? []).filter((s) => s.id !== moving) };
  });
  const row = days[day - 1].stops;
  row.splice(index < 0 || index > row.length ? row.length : index, 0, stop);
  // un voyage va du jour 1 au dernier qui a un arrêt
  while (days.length > 1 && !days[days.length - 1].stops.length) days.pop();
  return { ...trip, days };
}

/** Les arrêts de chaque jour, dans l'ordre, sans les jours vides du bout : deux voyages rangés pareil se confondent. */
function arrangement(trip: Trip): string {
  const days = trip.days.map((d) => d.stops.map((s) => s.id).join(","));
  while (days.length && !days[days.length - 1]) days.pop();
  return days.join("|");
}

/** Le voyage sans cet arrêt (pour le montrer retiré avant que le serveur le dise). */
export function removedTrip(trip: Trip, stopId: string): Trip {
  const days = trip.days.map((d) => ({ ...d, stops: d.stops.filter((s) => s.id !== stopId) }));
  while (days.length > 1 && !days[days.length - 1].stops.length) days.pop();
  return { ...trip, days };
}

/** Le voyage avec cette note sur cet arrêt (vide : sans note), pour la montrer avant que le serveur le dise. */
export function notedTrip(trip: Trip, stopId: string, note: string): Trip {
  return { ...trip, days: trip.days.map((d) => ({ ...d, stops: d.stops.map((s) => (s.id === stopId ? { ...s, note } : s)) })) };
}

/** Un geste qui ne change rien (une poignée lâchée où elle était, un tremblement) : rien à envoyer. */
export function noopMove(trip: Trip, moving: string, day: number, index: number): boolean {
  return arrangement(movedTrip(trip, moving, day, index)) === arrangement(trip);
}

/** Ce qu'un lecteur d'écran dit d'un arrêt déplacé au clavier : « Reims : jour 1, arrêt 2 sur 3. » */
export function movedWords(trip: Trip, stopId: string): string {
  const day = trip.days.find((d) => d.stops.some((s) => s.id === stopId));
  if (!day) return "";
  const at = day.stops.findIndex((s) => s.id === stopId);
  return tr`${day.stops[at].name || tr("L'arrêt")} : jour ${day.n}, arrêt ${at + 1} sur ${day.stops.length}.`;
}

/** Combien de ses arrêts ont des coordonnées : sous deux, un voyage n'a pas de trajet. */
export function routableStops(trip: Trip): number {
  return trip.days.reduce((a, d) => a + d.stops.filter((s) => validPoint(s.lat, s.lon)).length, 0);
}

/**
 * Ce dont le trajet d'un voyage dépend (`GET …/trajet`) : ses arrêts dans l'ordre, avec leur jour et leurs
 * coordonnées, son mode, ce qu'il évite. La même clé : le trajet calculé vaut encore ; une autre : il se recalcule. Une
 * note, un titre, une date n'y sont pas.
 */
export function tripRouteKey(trip: Trip): string {
  return JSON.stringify([trip.id, trip.mode, [...trip.avoid].sort(), trip.days.flatMap((d) => d.stops.map((s) => [s.id, d.n, s.lat, s.lon]))]);
}

/** Monter ou descendre un arrêt d'une place (au clavier), d'un jour à l'autre au besoin : `[jour, index]`, ou `null`. */
export function stepMove(trip: Trip, moving: string, delta: -1 | 1): [number, number] | null {
  const day = trip.days.find((d) => d.stops.some((s) => s.id === moving));
  if (!day) return null;
  const at = day.stops.findIndex((s) => s.id === moving);
  const next = at + delta;
  if (next >= 0 && next < day.stops.length) return [day.n, next];
  // au bord du jour : au bout du jour voisin
  const neighbour = day.n + delta;
  if (neighbour < 1 || (delta > 0 && neighbour > trip.days.length && day.stops.length === 1)) return null;
  if (delta < 0) return [neighbour, -1];
  return [neighbour, 0];
}

/** Ses arrêts qu'elle a ajoutés. */
export function hersCount(trip: Trip): number {
  return trip.days.reduce((a, d) => a + d.stops.filter((s) => s.by === "mika").length, 0);
}

/** Le titre d'un jour : « Lille → Dijon », un seul arrêt : son nom ; aucun : vide. */
export function dayTitle(stops: readonly TripStop[]): string {
  if (!stops.length) return "";
  const first = stops[0].name;
  const last = stops[stops.length - 1].name;
  return stops.length === 1 || first === last ? first : `${first} → ${last}`;
}

/** Le tronçon qui arrive à chaque arrêt (« 2 h 15 · 207 km »), par l'identifiant de l'arrêt. */
export function legsByStop(route: TripRoute | null): Map<string, { distance_m: number; duration_s: number }> {
  const out = new Map<string, { distance_m: number; duration_s: number }>();
  for (const d of route?.days ?? []) for (const leg of d.legs) out.set(leg.to, { distance_m: leg.distance_m, duration_s: leg.duration_s });
  return out;
}

/** Le tracé d'un voyage, tronçon par tronçon (ce que le serveur d'itinéraires a calculé), en points. */
export function tripLines(route: TripRoute | null): LatLon[][] {
  return (route?.days ?? []).flatMap((d) => d.legs.map((l) => safeDecode(l.shape))).filter((p) => p.length >= 2);
}

/**
 * Où ajouter un lieu croisé le long du trajet (`along_m` : sa distance depuis le départ) : avant l'arrêt qu'on atteint
 * juste après lui, dans le jour de cet arrêt. Les distances d'un arrêt au suivant viennent des tronçons calculés, sinon
 * du vol d'oiseau (le long d'une ligne droite, comme le serveur sans itinéraires). Rend `[jour, index]` (−1 : à la fin).
 */
export function alongPlace(trip: Trip, route: TripRoute | null, along: number | null): [number, number] {
  const order = orderedStops(trip).filter((o) => validPoint(o.stop.lat, o.stop.lon));
  const lastDay = trip.days.length ? trip.days[trip.days.length - 1].n : 1;
  if (order.length < 2 || typeof along !== "number") return [lastDay, -1];
  const legs = legsByStop(route);
  let walked = 0;
  for (let i = 1; i < order.length; i++) {
    const prev = order[i - 1].stop;
    const cur = order[i].stop;
    walked += legs.get(cur.id)?.distance_m ?? meters([prev.lat as number, prev.lon as number], [cur.lat as number, cur.lon as number]);
    if (along <= walked) {
      const day = trip.days.find((d) => d.n === order[i].day)!;
      return [order[i].day, day.stops.findIndex((s) => s.id === cur.id)];
    }
  }
  return [lastDay, -1];
}

// ── Les choix d'un itinéraire ────────────────────────────────────────

/** Le mode d'un itinéraire et ce qu'il évite (en voiture seulement). */
export interface RouteChoices {
  mode: string;
  avoid: string[];
}

/** Un geste de la personne : un mode, ou une case cochée ou décochée. */
export type RouteChoice = { mode: string } | { avoid: string; on: boolean };

/**
 * Le mode et ce qu'évite le trajet montré : ceux du trajet de Mika qu'on ouvre (`regard`, tel qu'elle l'a gardé), sinon
 * les tiens (`own`). Ce qu'un regard ne dit pas (un regard d'avant ne dit pas ce qu'il évitait), ce sont les tiens. Rien
 * n'écrit `own` ici : son trajet se montre sans devenir ton choix (un trajet que tu commences reprend `own`).
 */
export function routeChoices(own: RouteChoices, regard: { mode?: string | null; avoid?: readonly string[] | null } | null): RouteChoices {
  const mode = regard?.mode && (MODES as readonly string[]).includes(regard.mode) ? regard.mode : own.mode;
  const said = regard?.avoid;
  const avoid = Array.isArray(said) ? AVOIDS.filter((a) => said.includes(a)) : [...own.avoid];
  return { mode, avoid };
}

/**
 * Des choix après un geste (un mode, une case) : seul ce que le geste touche change. Il s'applique au trajet montré
 * comme à tes choix — un clic sur une case du trajet de Mika ne fait pas tiennes les autres cases qu'il avait cochées.
 */
export function withChoice(choices: RouteChoices, choice: RouteChoice): RouteChoices {
  if ("mode" in choice) {
    return (MODES as readonly string[]).includes(choice.mode) ? { mode: choice.mode, avoid: [...choices.avoid] } : choices;
  }
  if (!(AVOIDS as readonly string[]).includes(choice.avoid)) return choices;
  return { mode: choices.mode, avoid: AVOIDS.filter((a) => (a === choice.avoid ? choice.on : choices.avoid.includes(a))) };
}

// ── Ce que la fenêtre d'un voyage envoie ─────────────────────────────

/** Ce que disent les fenêtres « Nouveau voyage » et « Le voyage » (`avoid` : les cases cochées, cachées ou non). */
export interface TripForm {
  title: string;
  start: string;
  mode: string;
  avoid: readonly string[];
}

/** Ce qu'un trajet évite pour ce mode : en voiture, les cases cochées (dans l'ordre de l'API) ; à vélo, à pied, rien. */
function avoidFor(mode: string, avoid: readonly string[]): string[] {
  return mode === "voiture" ? AVOIDS.filter((a) => avoid.includes(a)) : [];
}

/** « Nouveau voyage » : son titre, sa date, son mode, et ce qu'il évite s'il se fait en voiture (sinon rien). */
export function newTripValues(form: TripForm): TripValues & { title: string } {
  return { title: form.title.trim(), start: form.start, mode: form.mode, ...(form.mode === "voiture" ? { avoid: avoidFor(form.mode, form.avoid) } : {}) };
}

/**
 * « Le voyage » : ce qui a changé, seulement (un corps vide : rien à envoyer). Ce qu'il évite ne part qu'en voiture
 * — les cases, cachées hors voiture, ne disent rien d'un voyage qui la quitte —, et seulement s'il a changé.
 */
export function tripChanges(trip: Pick<Trip, "title" | "start" | "mode" | "avoid">, form: TripForm): TripValues {
  const values: TripValues = {};
  const title = form.title.trim();
  if (title !== trip.title) values.title = title;
  if (form.start !== trip.start) values.start = form.start;
  if (form.mode !== trip.mode) values.mode = form.mode;
  if (form.mode === "voiture") {
    const avoid = avoidFor(form.mode, form.avoid);
    if (avoid.join(",") !== AVOIDS.filter((a) => trip.avoid.includes(a)).join(",")) values.avoid = avoid;
  }
  return values;
}

// ── Jusqu'où une recherche est allée ─────────────────────────────────

/**
 * Le rayon (en mètres) jusqu'où une recherche autour de toi se dit « autour de ta position » : le deuxième cercle où
 * l'index cherche un texte (`TEXT_RADII_KM`, `backend/src/mika/adapters/maps/places.py`). Au-delà, il s'est élargi.
 */
export const NEARBY_M = 20_000;

/**
 * Ce que la légende dit de la portée d'une recherche, depuis ses lieux reçus (`distance_m`). Autour de toi, l'index
 * élargit ses cercles jusqu'à trouver, puis cherche partout : tant que le plus loin est à `NEARBY_M` au plus, c'est
 * « autour de ta position » ; sinon, ce sont les plus proches qu'il connaisse, jusqu'où ils vont. Le classement mêle
 * pertinence et distance : la phrase ne promet pas un ordre par distance. Une zone ne s'élargit pas : « dans cette
 * zone ». `near` : la recherche est partie de ta position (inconnue, elle cherche dans la zone de la carte).
 */
export function searchReach(near: boolean, places: readonly Pick<Place, "distance_m">[]): string {
  if (!near) return tr("dans cette zone");
  const far = Math.max(0, ...places.map((p) => (typeof p.distance_m === "number" && Number.isFinite(p.distance_m) ? p.distance_m : 0)));
  return far <= NEARBY_M ? tr("autour de ta position") : tr`les plus proches que l'index connaisse · jusqu'à ${km(far)}`;
}

// ── Une ville qu'on nomme, un lieu qu'on montre (ADR 0337) ───────────

/** Ce qu'il faut au moins pour nommer une ville ; les communes, et celles qu'un début de leur nom suffit à nommer. */
const TOWN_NAME_MIN = 3;
const COMMUNES = ["city", "town", "village"];
const CITIES = ["city", "town"];

/**
 * Un nom de ville tel qu'on le compare (comme le serveur, `adapters/maps/places.py::town_key`) : sans accents ni casse,
 * la ponctuation en espaces, sans son article de tête (« Le Mans » → « mans », « Saint-Malo » → « saint malo »).
 */
export function townKey(text: string): string {
  const key = text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const article = ["le ", "la ", "les ", "l "].find((a) => key.startsWith(a));
  return article ? key.slice(article.length) : key;
}

/**
 * Ce lieu est-il une commune que ce texte nomme (comme le serveur, `places.py::names_town`) : son nom même, ou, pour une
 * ville, son début ? Le serveur la met en tête de la liste, où qu'elle soit.
 */
export function namesTown(p: Pick<Place, "category" | "kind" | "name">, q: string): boolean {
  const key = townKey(q);
  if (p.category !== "villes" || !COMMUNES.includes(p.kind) || key.length < TOWN_NAME_MIN) return false;
  const name = townKey(p.name);
  return name === key || (CITIES.includes(p.kind) && name.startsWith(key));
}

/** Le zoom d'un lieu habité qu'on montre : une ville en entier, un village, un quartier ou un hameau. */
const TOWN_ZOOM: Readonly<Record<string, number>> = { city: 12, town: 13, village: 14 };
/** Le zoom d'une adresse, selon ce qu'elle est (`kind_fr`, dans la langue du serveur : `adapters/maps/words.py`) : une
 *  commune, un lieu-dit, une rue. */
const ADDRESS_ZOOM: Readonly<Record<string, number>> = { Commune: 13, Town: 13, "Lieu-dit": 15, Locality: 15, Rue: 16, Street: 16 };
const TOWN_KINDS: ReadonlySet<string> = new Set(["Commune", "Town"]);
/** Un lieu, un numéro : à l'échelle de sa rue. */
const POINT_ZOOM = 16;
const NUMBER_ZOOM = 17;

/**
 * Où et à quel zoom la carte montre un lieu qu'on touche : une ville en entier (même si l'on était plus près), un
 * lieu ou une adresse à l'échelle de sa rue (sans dézoomer si l'on était plus près). Sans position : `null`.
 */
export function placeFocus(p: Pick<Place, "lat" | "lon" | "kind" | "kind_fr" | "category">): MapFocus | null {
  if (!validPoint(p.lat, p.lon)) return null;
  if (p.category === "villes") return { lat: p.lat, lon: p.lon, zoom: TOWN_ZOOM[p.kind] ?? 15, keepCloser: false };
  if (p.category === "adresse") {
    const zoom = ADDRESS_ZOOM[p.kind_fr] ?? NUMBER_ZOOM;
    return { lat: p.lat, lon: p.lon, zoom, keepCloser: !TOWN_KINDS.has(p.kind_fr) };
  }
  return { lat: p.lat, lon: p.lon, zoom: POINT_ZOOM, keepCloser: true };
}

// ── La main d'un dessin à l'autre ────────────────────────────────────

/** Les attributs qui désignent un contrôle de l'écran d'un dessin à l'autre, du plus sûr au moins sûr. */
const FOCUS_KEYS = ["q", "pt", "cat", "where", "lieu", "mode", "avoid", "itiAdd", "itiSwap", "itiRemove", "itiCompute", "itiTrip",
  "itiGpx", "itiAsk", "pick", "goRoute", "addTrip", "askPlace", "grip", "noteInput", "noteSave", "noteCancel", "noteStop", "retirer",
  "addStop", "onroute", "addAlong", "editTrip", "newTrip", "retry",
  // les filtres et la fiche d'un lieu, l'onglet Événements et la fiche d'un événement
  "flt", "cuisine", "sort", "refresh", "ficheRetry", "ficheBack", "photo", "plan", "evq", "when", "evStart", "evEnd", "theme", "free",
  "evWhere", "ev", "evRoute", "evTrip", "evAsk"] as const;

/**
 * Le sélecteur qui retrouve, après un dessin, le contrôle qui avait la main (ses `data-*`, tels que `dataset` les
 * donne) : `[data-cat="dormir"]`, `[data-iti-swap]` ; aucun de ceux-là : `null`.
 */
export function focusSelector(data: Readonly<Record<string, string | undefined>>): string | null {
  for (const key of FOCUS_KEYS) {
    const value = data[key];
    if (value === undefined) continue;
    const attr = `data-${key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}`;
    return value ? `[${attr}="${value.replace(/["\\]/g, "\\$&")}"]` : `[${attr}]`;
  }
  return null;
}

// ── La fiche d'un lieu, dans la route ────────────────────────────────

/** L'objet d'une route d'Explorer qui ouvre la fiche d'un lieu : `lieu-<id>`. */
export function lieuItem(id: string): string {
  return `lieu-${id}`;
}

/** L'identifiant du lieu dont une route ouvre la fiche (`lieu-n4021153781`), s'il a la forme que l'API lit ; sinon `null`. */
export function lieuOf(item: string | null | undefined): string | null {
  const m = /^lieu-(.+)$/.exec(item ?? "");
  return m && PLACE_REF.test(m[1]) ? m[1] : null;
}

/**
 * L'identifiant par lequel ouvrir la fiche d'un lieu : son objet d'OpenStreetMap (stable d'un index à l'autre), sinon sa
 * ligne de l'index ou son lieu des données touristiques ; une adresse, un point nommé : `null` (pas de fiche).
 */
export function ficheId(p: Pick<Place, "id" | "osm">): string | null {
  if (p.osm && PLACE_REF.test(p.osm)) return p.osm;
  return p.id && PLACE_REF.test(p.id) ? p.id : null;
}

/** Ce qu'un regard garde d'un lieu, en plus de ses champs de toujours (`plugins/trips/tools.py::HIT_KEPT`). */
const KEPT = ["osm", "rating", "reviews", "price", "cuisine", "photo", "tags"] as const;

/**
 * Un lieu tel que la liste l'attend, depuis ce qu'un regard a gardé : ses champs de toujours (un point nommé n'a ni
 * sorte ni distance), et ce qu'elle a vu de lui — sa note Google, son nombre d'avis, son prix, sa cuisine, sa photo
 * (R2-W08). Un regard ne garde ni ses horaires (ils ne valaient qu'à l'instant) ni le crédit de sa photo : sa vignette
 * ne se montre pas (`sources.ts::listThumb`).
 */
export function regardPlace(p: Partial<Place>): Place {
  const out: Place = {
    id: p.id ?? "", name: p.name ?? "", kind: p.kind ?? "", kind_fr: p.kind_fr ?? "", category: p.category ?? "",
    lat: p.lat ?? NaN, lon: p.lon ?? NaN, town: p.town ?? "", distance_m: p.distance_m ?? null, along_m: p.along_m ?? null,
  };
  const known = out as unknown as Record<string, unknown>;
  for (const k of KEPT) {
    const v = p[k];
    if (v !== undefined && v !== null && v !== "") known[k] = v;
  }
  return out;
}

/**
 * La liste après « Actualiser » (R2-W07) : la ligne du lieu relu (même fiche) prend ce que la fiche relue en dit — sa
 * note, son nombre d'avis, sa photo… —, en gardant sa distance et sa place le long d'un trajet, que la fiche ne sait pas.
 */
export function withRefreshed(places: readonly Place[], id: string, fresh: Place): Place[] {
  return places.map((p) => (ficheId(p) === id ? { ...fresh, distance_m: p.distance_m, along_m: p.along_m } : p));
}

/** Où revenir d'une fiche : la fiche d'où elle s'est ouverte (`href`), en mots (`label`). */
export interface Origin {
  href: string;
  label: string;
}

/**
 * Une fiche ouverte par un lien d'une fiche de l'autre onglet (« Bientôt, tout près » d'un lieu, le lieu d'un
 * événement) : où revenir (R2-W06). `before` et `now` : l'onglet et l'objet de la route d'avant et de maintenant
 * (`explorer/lieu-w84451082`, `evenements/e:…`) ; une autre transition (depuis une liste, le même onglet) : `null`.
 */
export function crossOrigin(before: string, now: string): Origin | null {
  const [fromTab, fromItem = ""] = splitKey(before);
  const [toTab, toItem = ""] = splitKey(now);
  const place = (item: string) => item.startsWith("lieu-") && PLACE_REF.test(item.slice(5));
  const event = (item: string) => EVENT_REF.test(item);
  if (fromTab === "explorer" && place(fromItem) && toTab === "evenements" && event(toItem)) {
    return { href: `#carte/explorer/${lieuItem(encodeURIComponent(fromItem.slice(5)))}`, label: tr("Retour au lieu") };
  }
  if (fromTab === "evenements" && event(fromItem) && toTab === "explorer" && place(toItem)) {
    return { href: `#carte/evenements/${encodeURIComponent(fromItem)}`, label: tr("Retour à l'événement") };
  }
  return null;
}

function splitKey(key: string): [string, string] {
  const at = key.indexOf("/");
  return at < 0 ? [key, ""] : [key.slice(0, at), key.slice(at + 1)];
}

// ── Les filtres d'une liste ──────────────────────────────────────────

/**
 * Les cuisines qu'on propose au filtre : celles de la liste montrée (« Italienne, pizza » en donne deux), les plus
 * fréquentes d'abord (douze au plus), et celle qu'on a choisie, toujours.
 */
export function cuisineChoices(places: readonly Pick<Place, "cuisine">[], current = ""): string[] {
  const counts = new Map<string, { label: string; n: number }>();
  for (const p of places) {
    for (const raw of (p.cuisine ?? "").split(/[,;]/)) {
      const label = raw.trim();
      if (!label || label.length > 40) continue;
      const key = label.toLowerCase();
      const seen = counts.get(key);
      if (seen) seen.n += 1;
      else counts.set(key, { label: label[0].toUpperCase() + label.slice(1), n: 1 });
    }
  }
  const out = [...counts.values()].sort((a, b) => b.n - a.n || a.label.localeCompare(b.label, "fr")).slice(0, 12).map((c) => c.label);
  const chosen = current.trim();
  if (chosen && !out.some((c) => c.toLowerCase() === chosen.toLowerCase())) out.unshift(chosen);
  return out;
}

// ── Les catégories ───────────────────────────────────────────────────

const CATEGORY_ICONS: Record<string, IconName> = {
  manger: "smile", dormir: "moon", voir: "eye", nature: "sun", route: "bolt", courses: "tag", sante: "heart",
  sortir: "star", services: "info", villes: "pin", adresse: "pin",
};

export function categoryIcon(category: string): IconName {
  return CATEGORY_ICONS[category] ?? "pin";
}

// ── Pour Mika ────────────────────────────────────────────────────────

/** « En parler à Mika » : la phrase qu'on lui prépare, qu'on complète avant de l'envoyer. */
export function askAboutPlace(p: Pick<Place, "name" | "kind_fr" | "town">): string {
  const what = [p.kind_fr, p.town].filter(Boolean).join(", ");
  return tr`Tu connais « ${p.name} »${what ? ` (${what})` : ""} ? `;
}

/** « Demander à Mika », d'un voyage. */
export function askAboutTrip(t: Pick<Trip, "title">): string {
  return tr`Tu peux m'aider à préparer notre voyage « ${t.title} » ? `;
}

/** « Envoyer à Mika », d'un itinéraire. */
export function askAboutRoute(names: readonly string[], route: Pick<Route, "distance_m" | "duration_s"> | null, mode: string): string {
  const facts = route ? ` (${[duration(route.duration_s), km(route.distance_m)].filter(Boolean).join(", ")} ${modeWords(mode)})` : "";
  return tr`Regarde ce trajet : ${names.join(" → ")}${facts}. `;
}

// ── Le GPX d'un itinéraire ───────────────────────────────────────────

/** L'espace de noms de GPX 1.1 : un nom que le format exige, jamais une adresse que le navigateur joindrait. */
const GPX_NS = "http://www.topografix.com/GPX/1/1";

function xml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" })[c] ?? c);
}

/**
 * Un itinéraire en GPX 1.1, fait dans le navigateur (un itinéraire n'est pas encore un voyage : le serveur ne garde que
 * le GPX d'un voyage) : ses points nommés en route (`<rte>`), son tracé en trace (`<trk>`), tout texte échappé.
 */
export function routeGpx(name: string, points: readonly { name: string; lat: number; lon: number }[], track: readonly LatLon[]): string {
  const rte = points.map((p) => `    <rtept lat="${p.lat.toFixed(6)}" lon="${p.lon.toFixed(6)}"><name>${xml(p.name)}</name></rtept>`).join("\n");
  const trk = track.map(([la, lo]) => `      <trkpt lat="${la.toFixed(6)}" lon="${lo.toFixed(6)}"/>`).join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="Mika" xmlns="${GPX_NS}">
  <metadata><name>${xml(name)}</name></metadata>
  <rte>
    <name>${xml(name)}</name>
${rte}
  </rte>${track.length ? `
  <trk>
    <name>${xml(name)}</name>
    <trkseg>
${trk}
    </trkseg>
  </trk>` : ""}
</gpx>
`;
}

/** Le nom d'un fichier : sans ce qu'un système refuse. */
export function fileName(title: string, ext: string): string {
  const base = title.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^\w.-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  return `${base || "itineraire"}.${ext}`;
}
