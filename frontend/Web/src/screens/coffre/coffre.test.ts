import { describe, expect, it } from "vitest";
import { entriesQuery, openBody, type EntryShares, type HistoryLine, type ImportPreview, type VaultCardSheet, type VaultEntry, type VaultSheet, type VaultSummary } from "../../api/vault";
import { decisionFrame, resultMessage, resultMessageFor } from "../../ui/approvals";
import { cardKinds } from "../chat/markup";
import { cardRoute, noteLineMarkup, vaultApprovalCard, vaultCardMarkup, vaultNotes } from "./chat";
import { defaultChoice, importCount, importPlan } from "./dialogs";
import { entryChange, entryDraft, parseSites, type FormState } from "./form";
import { Codes, Shown, type Timers } from "./secrets";
import { ICONS } from "../../shell/icons";
import {
  codeMarkup,
  dropIsIdle,
  dropTargetOf,
  dropWords,
  entryAvatar,
  historyMarkup,
  iconPicker,
  INSECURE_SAID,
  insecureStrip,
  listBody,
  navMarkup,
  rowMarkup,
  sharedWith,
  sharesMarkup,
  sheetMarkup,
  siteChip,
  type SheetView,
} from "./view";
import {
  coffreHash,
  colorOf,
  codeWords,
  ENTRY_ICONS,
  entryIconOf,
  expiresWords,
  historyFilterOf,
  HISTORY_FILTERS,
  historyText,
  historyWhen,
  iconOf,
  keptWords,
  readRoute,
  since,
  viaWords,
  whoWords,
} from "./words";

const NOW = new Date(2026, 11, 1, 14, 20).getTime();
const SECRET = "Kq7!vR2m#Lx9wT";

function entry(extra: Partial<VaultEntry> = {}): VaultEntry {
  return {
    id: 1, key: "edf", kind: "login", kind_label: "Identifiant", name: "EDF", category: 1, category_name: "Personnel",
    category_icon: "user", category_color: "indigo", login: "adrien.moreau@outlook.fr", sites: ["edf.fr", "*.edf.fr"],
    has_totp: false, has_secret: true, has_notes: true, favorite: true, level: "seule", level_label: "S'en sert seule",
    level_own: "seule", strength: "forte", created: NOW - 600 * 86_400_000, updated: NOW - 21 * 86_400_000,
    changed: NOW - 21 * 86_400_000, revision: 4, versions: 3, health: [], twin: null, mine: true, access: "proprietaire",
    shared: false, owner: "", owner_name: "", card: null, ...extra,
  };
}

const CAN_OWNER = { reveal: true, notes: true, code: false, edit: true, delete: true, favorite: true, move: true, level: true, share: true, card: true, versions: true, restore: true, history: true, quit: false };
const CAN_USE = { ...CAN_OWNER, edit: false, delete: false, favorite: false, move: false, level: false, share: false, card: false, versions: false, restore: false, quit: true };

function sheet(extra: Partial<VaultSheet> = {}): VaultSheet {
  return {
    ...entry(),
    fields: [{ id: 5, name: "N° de client", sealed: false, value: "6012 345 678" }, { id: 6, name: "Code confidentiel", sealed: true, value: "" }],
    versions_list: [{ id: 9, number: 3, set_at: NOW - 200 * 86_400_000, replaced_at: NOW - 21 * 86_400_000 }],
    reused_with: [], can: CAN_OWNER, counts: { shares: 1, history: 9 }, ...extra,
  };
}

function view(x: VaultSheet | VaultCardSheet, shown: Record<string, string> = {}, extra: Partial<SheetView> = {}): SheetView {
  return { route: readRoute("tout/1"), entry: x, shares: null, shown: (p) => shown[p], code: () => null, hideAfter: 30, now: NOW, ...extra };
}

function fakeTimers(): Timers & { run: (ms: number) => void; pending: () => number } {
  let now = 0;
  let next = 1;
  const queue = new Map<number, { at: number; run: () => void }>();
  return {
    set: (run, ms) => {
      const id = next++;
      queue.set(id, { at: now + ms, run });
      return id;
    },
    clear: (id) => void queue.delete(id),
    run: (ms) => {
      now += ms;
      for (const [id, t] of [...queue]) {
        if (t.at <= now) {
          queue.delete(id);
          t.run();
        }
      }
    },
    pending: () => queue.size,
  };
}

describe("les adresses du Coffre", () => {
  it("lit une vue, une entrée, une carte, un onglet ; l'inconnu mène à « Tout » et à la fiche", () => {
    expect(readRoute("cat-3/12/historique")).toEqual({ filter: "cat-3", entry: "12", tab: "historique" });
    expect(readRoute("recus/c4")).toEqual({ filter: "recus", entry: "c4", tab: "fiche" });
    expect(readRoute("n-importe/abc/partages")).toEqual({ filter: "tout", entry: null, tab: "fiche" });
    expect(readRoute(null)).toEqual({ filter: "tout", entry: null, tab: "fiche" });
    expect(coffreHash("cat-2", 4, "partages")).toBe("#coffre/cat-2/4/partages");
    expect(coffreHash("tout", 4, "fiche")).toBe("#coffre/tout/4");
    expect(coffreHash("sante")).toBe("#coffre/sante");
  });

  it("garde l'icône et la couleur qu'envoie le serveur : une inconnue a la sienne", () => {
    expect(iconOf("heart")).toBe("heart");
    expect(iconOf("<script>")).toBe("folder");
    expect(colorOf("vert")).toBe("vert");
    expect(colorOf("red;background:url(x)")).toBe("ardoise");
  });
});

describe("les formes de l'API", () => {
  it("une vue de la liste : la catégorie seulement pour `categorie`, le tri seulement s'il change", () => {
    expect(entriesQuery({ view: "categorie", category: 0, q: "edf", sort: "change", limit: 200 })).toBe("?vue=categorie&categorie=0&q=edf&tri=change&limit=200");
    expect(entriesQuery({ view: "tout", category: 3, sort: "nom" })).toBe("?vue=tout");
    expect(entriesQuery({ view: "recus", q: "x".repeat(300) })).toBe(`?vue=recus&q=${"x".repeat(120)}`);
  });

  it("ouvrir une part : la valeur, un champ, une version — révéler ou copier", () => {
    expect(openBody({ part: "secret" }, "revelee")).toEqual({ part: "secret", action: "revelee" });
    expect(openBody({ part: "field", field: 6 }, "copiee")).toEqual({ part: "field", action: "copiee", field: "6" });
    expect(openBody({ part: "version", version: 9 }, "revelee")).toEqual({ part: "version", action: "revelee", version: "9" });
  });
});

describe("révéler : 30 s, puis masqué de nouveau", () => {
  it("la valeur se montre son délai, puis s'oublie et l'écran se redessine", () => {
    const t = fakeTimers();
    const hidden: string[] = [];
    const s = new Shown((k) => hidden.push(k), t);
    s.show("1|secret", SECRET, 30);
    expect(s.get("1|secret")).toBe(SECRET);
    t.run(29_999);
    expect(s.get("1|secret")).toBe(SECRET);
    t.run(1);
    expect(s.get("1|secret")).toBeUndefined();
    expect(hidden).toEqual(["1|secret"]);
  });

  it("révéler de nouveau repart pour un délai entier ; masquer tout de suite n'attend pas", () => {
    const t = fakeTimers();
    const s = new Shown(() => undefined, t);
    s.show("1|notes", "a", 30);
    t.run(20_000);
    s.show("1|notes", "a", 30);
    t.run(20_000);
    expect(s.has("1|notes")).toBe(true);
    expect(t.pending()).toBe(1);
    s.hide("1|notes");
    expect(s.has("1|notes")).toBe(false);
    expect(t.pending()).toBe(0);
    s.show("1|x", "a", 0); // au moins une seconde
    t.run(999);
    expect(s.has("1|x")).toBe(true);
  });

  it("un code 2FA vaut le temps que le serveur lui donne", () => {
    const c = new Codes();
    c.set("17", { code: "482913", remaining: 12, period: 30 }, NOW);
    expect(c.get("17", NOW + 2_000)).toEqual({ code: "482913", remaining: 10, period: 30 });
    expect(c.sweep(NOW + 11_000)).toBe(false);
    expect(c.sweep(NOW + 12_000)).toBe(true);
    expect(c.get("17", NOW + 12_000)).toBeNull();
    expect(codeWords("482913")).toBe("482 913");
    expect(codeMarkup({ code: "482913", remaining: 15, period: 30 }, "17")).toContain('style="--p:0.500"');
  });
});

describe("la fiche ne montre jamais une valeur qu'on n'a pas ouverte", () => {
  it("le mot de passe, les notes et un champ scellé sont masqués ; un champ en clair se lit", () => {
    const html = sheetMarkup(view(sheet()));
    expect(html).not.toContain(SECRET);
    expect(html).toContain("••••••••••••");
    expect(html).toContain("scellées · Révéler pour les lire");
    expect(html).toContain("6012 345 678");
    expect(html).toContain('data-cf-reveal="field:6"');
  });

  it("révélée, la valeur se montre, teintée, échappée", () => {
    const html = sheetMarkup(view(sheet(), { secret: "a<b>1" }));
    expect(html).toContain('cf-secret on');
    expect(html).toContain("a&lt;b&gt;<i class=\"d\">1</i>".replace("&lt;b&gt;", '<i class="s">&lt;</i>b<i class="s">&gt;</i>'));
  });

  it("« Pour Mika » : les quatre niveaux et la phrase du sien, rien d'autre", () => {
    const html = sheetMarkup(view(sheet()));
    const block = html.slice(html.indexOf('class="cf-mika"'), html.indexOf("</section>"));
    expect(block.match(/data-v=/g)?.length).toBe(4);
    expect(block).toContain("sans demander, par les apps que tu as acceptées");
    for (const gone of ["api.password", "Qui s'en sert", "extension", "Outils", "edf"]) expect(block).not.toContain(gone);
  });
});

describe("ce que voit un partage", () => {
  const shared = sheet({ mine: false, access: "utiliser", owner: "user_1", owner_name: "Adrien Moreau", category: 0, favorite: false, level_own: "", versions: 0, versions_list: [], can: CAN_USE });

  it("« Utiliser » : révéler et copier, ni Modifier, ni favori, ni niveau de Mika ; c'est le propriétaire qui règle", () => {
    const html = sheetMarkup(view(shared));
    expect(html).toContain('data-cf-reveal="secret"');
    expect(html).toContain('data-cf-copy="secret"');
    expect(html).not.toContain("data-cf-edit");
    expect(html).not.toContain("data-cf-fav");
    expect(html).not.toContain('data-seg="cf-mika"');
    expect(html).toContain("Réglé par Adrien");
    expect(html).toContain("d&#39;Adrien · Utiliser");
  });

  it("« Modifier » : le bouton Modifier paraît", () => {
    const html = sheetMarkup(view({ ...shared, access: "modifier", can: { ...CAN_USE, edit: true } }));
    expect(html).toContain("data-cf-edit");
  });

  it("l'onglet Partages d'une entrée reçue : son propriétaire, et de quoi la quitter", () => {
    const s: EntryShares = { mine: false, owner: { person: "user_1", name: "Adrien Moreau" }, level: "utiliser", level_label: "Utiliser", received: [{ id: 7, level: "utiliser", category: { id: 2, name: "Famille" } }], shares: [], cards: [], links: [] };
    const html = sharesMarkup(shared, s, NOW, 24);
    expect(html).toContain("Adrien Moreau");
    expect(html).toContain('data-cf-quit="7"');
    expect(html).toContain("Ne plus recevoir la catégorie « Famille »");
    expect(html).not.toContain("data-cf-share");
  });

  it("l'onglet Partages de la sienne : à qui, par la catégorie ou directement, ses cartes, ses apps", () => {
    const s: EntryShares = {
      mine: true, owner: null, level: "proprietaire", level_label: "", received: [],
      shares: [{ id: 1, person: "user_2", name: "Léa Moreau", level: "utiliser", category: { id: 2, name: "Famille" } }, { id: 2, person: "user_3", name: "Julien Roux", level: "modifier", category: null }],
      cards: [{ ref: "c3", person: "user_3", name: "Julien Roux", expires: NOW + 23 * 3_600_000, created: NOW, code: false }],
      links: [{ id: 4, kind: "app", name: "Relevés EDF", created: NOW }],
    };
    const html = sharesMarkup(sheet(), s, NOW, 24);
    expect(html).toContain("par la catégorie « Famille »");
    expect(html).toContain('data-cf-share-level="user_3"');
    expect(html).toContain('data-cf-dropcard="c3"');
    expect(html).toContain("expire dans 23 h");
    expect(html).toContain('data-cf-unlink="4"');
    expect(html).toContain("Apps et services qui s'en servent");
  });
});

describe("l'historique", () => {
  const line = (extra: Partial<HistoryLine>): HistoryLine => ({ at: NOW - 3_600_000, who: "user_1", who_kind: "moi", who_name: "Adrien Moreau", via: "web", app: "", action: "revelee", host: "", outcome: "", detail: "", group: "personnes", about: "", ...extra });

  it("ses filtres : la valeur de l'écran est celle de l'API ; une inconnue vaut « Tout »", () => {
    expect(HISTORY_FILTERS.map((f) => f.code)).toEqual(["", "elle", "personnes", "changements"]);
    expect(historyFilterOf("elle")).toBe("elle");
    expect(historyFilterOf("n'importe")).toBe("");
  });

  it("dit chaque geste en mots, jamais une valeur", () => {
    expect(historyText(line({ action: "revelee" }))).toBe("Révélé");
    expect(historyText(line({ action: "copiee", detail: "Code confidentiel" }))).toBe("« Code confidentiel » : copié");
    expect(historyText(line({ action: "valeur", detail: "version 3" }))).toBe("Mot de passe changé (version 3)");
    expect(historyText(line({ action: "valeur", detail: "version 2" }), "cle")).toBe("Clé changée (version 2)");
    expect(historyText(line({ action: "envoyee", who_kind: "elle", via: "app:Relevés EDF", app: "Relevés EDF", host: "espace-client.edf.fr", outcome: "ok" }))).toBe("Envoyé par l'app « Relevés EDF »");
    expect(historyText(line({ action: "partagee", detail: "user_2 utiliser", about: "Léa Moreau" }))).toBe("Partagée avec Léa Moreau (Utiliser)");
    expect(historyText(line({ action: "carte", detail: "user_3 code2fa", about: "Julien Roux" }))).toBe("Carte du code 2FA tendue à Julien Roux");
    expect(historyText(line({ action: "lien", detail: "mcp:Factures" }))).toBe("Accepté : le service « Factures » peut s'en servir");
    expect(historyText(line({ action: "niveau", detail: "categorie" }))).toBe("Pour Mika : comme sa catégorie");
    expect(historyText(line({ action: "modifiee", detail: "nom,notes" }))).toBe("Modifiée : le nom, les notes");
  });

  it("qui, par où : toi, Mika, un service ; le site visé", () => {
    expect(whoWords(line({}))).toBe("Toi");
    expect(whoWords(line({ who_kind: "elle", who_name: "" }))).toBe("Mika");
    expect(whoWords(line({ who_kind: "service", who_name: "Factures" }))).toBe("Service « Factures »");
    expect(viaWords(line({ via: "app:Relevés EDF", host: "edf.fr" }))).toBe("vers edf.fr");
    expect(viaWords(line({ via: "android" }))).toBe("Android");
    expect(historyWhen(NOW - 3_600_000, NOW)).toBe("Aujourd'hui 13:20");
    expect(historyWhen(new Date(2025, 2, 14, 9, 0).getTime(), NOW)).toBe("14 mars 2025");
  });

  it("le rendu : le filtre choisi pressé, l'issue en étiquette, « Afficher les suivantes »", () => {
    const items = [line({ action: "envoyee", who_kind: "elle", outcome: "refuse", host: "edf-releves.app", via: "app:Relevés EDF", app: "Relevés EDF" })];
    const html = historyMarkup(sheet(), { items, total: 3, offset: 0, limit: 50, more: true }, items, "elle", "Adrien Moreau", NOW, null);
    expect(html).toContain('data-v="elle" aria-pressed="true"');
    expect(html).toContain("refusé");
    expect(html).toContain("data-cf-hmore");
  });
});

describe("la liste et la colonne", () => {
  it("une entrée reçue par une carte se désigne par sa carte", () => {
    const x = entry({ id: 4, mine: false, access: "carte", owner_name: "Adrien Moreau", card: { ref: "c2", expires: NOW + 3_600_000, code: false } });
    expect(rowMarkup(x, readRoute("recus"), "c2")).toContain('href="#coffre/recus/c2"');
    expect(rowMarkup(x, readRoute("recus"), "c2")).toContain('aria-selected="true"');
  });

  it("« À revoir » range par le premier signal ; la colonne compte chaque vue", () => {
    const items = [entry({ id: 2, name: "leboncoin", health: ["faible", "ancien"] }), entry({ id: 3, name: "Fnac", health: ["reutilise"] })];
    const html = listBody({ summary: null, route: readRoute("sante"), page: { view: "sante", items, total: 2, offset: 0, limit: 200, more: false }, items, selected: null, loading: false, error: null, q: "", now: NOW });
    expect(html.indexOf("Faible")).toBeLessThan(html.indexOf("Réutilisé"));
    expect(html).toContain("2 entrées à revoir");
  });

  it("un site s'ouvre dans un autre onglet sans référent ; un motif `*.` ne s'ouvre pas", () => {
    expect(siteChip("edf.fr")).toContain('href="https://edf.fr" target="_blank" rel="noopener noreferrer"');
    expect(siteChip("*.edf.fr")).not.toContain("<a ");
    expect(siteChip("javascript:alert(1)")).not.toContain("<a ");
  });

  it("la colonne : chaque catégorie, son niveau pour Mika, ses partages", () => {
    const html = navMarkup({
      plugged: true, categories: [{ id: 2, name: "Famille", icon: "heart", color: "orange", level: "connait", level_label: "Le connaît", position: 1, count: 3, shares: [{ id: 1, person: "user_2", name: "Léa Moreau", level: "utiliser" }] }],
      counts: { all: 20, favorites: 3, uncategorized: 1, received: 2, sharing: 3, review: 8 }, health: { faible: 0, reutilise: 0, ancien: 0, "2fa": 0, doublon: 0 },
      levels: [], share_levels: [], kinds: [], sources: [], keepass: true, generator: { kinds: [], length: [8, 128], words: [3, 12] }, hide_after_s: 30, card_hours: 24, reveals_per_h: 20,
    }, "cat-2");
    expect(html).toContain('href="#coffre/cat-2" aria-current="page"');
    expect(html).toContain("Partagée avec Léa");
    expect(html).toContain("Hors catégorie");
  });
});

describe("l'icône d'une entrée et le glisser-déposer (ADR 0330)", () => {
  const famille = { id: 2, name: "Famille", icon: "heart", color: "orange", level: "connait" as const, level_label: "Le connaît", position: 1, count: 3,
    shares: [{ id: 1, person: "user_2", name: "Léa Moreau", level: "utiliser" as const }] };
  const banque = { ...famille, id: 4, name: "Banque", level: "invisible" as const, level_label: "Invisible", position: 2, shares: [] };
  const perso = { ...famille, id: 1, name: "Personnel", level: "connait" as const, position: 0, shares: [{ id: 2, person: "user_3", name: "Julien Petit", level: "modifier" as const }] };
  const summary = (uncategorized = 0): VaultSummary => ({
    plugged: true, categories: [perso, famille, banque],
    counts: { all: 20, favorites: 3, uncategorized, received: 2, sharing: 3, review: 8 }, health: { faible: 0, reutilise: 0, ancien: 0, "2fa": 0, doublon: 0 },
    levels: [], share_levels: [], kinds: [], sources: [], keepass: true, generator: { kinds: [], length: [8, 128], words: [3, 12] }, hide_after_s: 30, card_hours: 24, reveals_per_h: 20,
  });

  it("le jeu est fermé, chaque nom y est une icône ; un nom inconnu redonne les initiales", () => {
    const names = ENTRY_ICONS.flatMap(([, list]) => list.map(([n]) => n));
    expect(new Set(names).size).toBe(names.length);
    for (const n of names) expect(Object.prototype.hasOwnProperty.call(ICONS, n)).toBe(true);
    expect(entryIconOf("wallet")).toBe("wallet");
    expect(entryIconOf("folder")).toBeNull(); // une icône du client, pas du jeu
    expect(entryIconOf('"><img src=x>')).toBeNull();
    expect(entryAvatar(entry({ icon: "wallet" }))).toContain("#i-wallet");
    expect(entryAvatar(entry({ icon: "inconnue" }))).toContain(">E<");
    expect(entryAvatar(entry({ icon: "inconnue" }))).not.toContain("<svg");
  });

  it("le choix marque l'icône qu'elle a, ou « Aucune »", () => {
    expect(iconPicker(entry(), "wallet")).toContain('data-pick-ico="wallet" title="Banque" aria-label="Banque" aria-pressed="true"');
    expect(iconPicker(entry(), "")).toContain('class="cf-ico-sans on"');
    expect(iconPicker(entry({ mine: false }), "")).toContain("--cf-ardoise");
  });

  it("seule une entrée à soi se glisse ; la fiche offre le choix de l'icône à qui peut la modifier", () => {
    expect(rowMarkup(entry(), readRoute("tout"), null)).toContain('draggable="true" data-cf-drag="1"');
    expect(rowMarkup(entry({ mine: false, access: "utiliser" }), readRoute("recus"), null)).toContain('draggable="false"');
    expect(rowMarkup(entry({ mine: false, access: "carte", card: { ref: "c2", expires: NOW, code: false } }), readRoute("recus"), null)).not.toContain("data-cf-drag");
    expect(sheetMarkup(view(sheet()))).toContain("data-cf-icon");
    expect(sheetMarkup(view(sheet({ mine: false, access: "utiliser", can: CAN_USE })))).not.toContain("data-cf-icon");
  });

  it("la colonne : chaque catégorie est une cible qui se range ; « Hors catégorie » toujours une cible, cachée si vide", () => {
    const html = navMarkup(summary(), "tout");
    expect(html).toContain('data-cf-target="2" data-cf-cat="2" draggable="true"');
    expect(html).toContain('data-cf-target="favoris"');
    expect(html).toContain('data-cf-target="0" class="cf-hors"');
    expect(navMarkup(summary(2), "tout")).not.toContain("cf-hors");
    expect(html).toContain("data-cf-depot");
  });

  it("une cible : un numéro, « favoris » ; rien ne change à la déposer où elle est", () => {
    expect([dropTargetOf("2"), dropTargetOf("0"), dropTargetOf("favoris"), dropTargetOf("x"), dropTargetOf(undefined)]).toEqual([2, 0, "favoris", null, null]);
    expect(dropIsIdle(entry({ category: 2 }), 2)).toBe(true);
    expect(dropIsIdle(entry({ favorite: true }), "favoris")).toBe(true);
    expect(dropIsIdle(entry({ favorite: false, category: 2 }), "favoris")).toBe(false);
  });

  it("le pied dit ce que le dépôt change : ce que Mika en fera, qui la verra, qui ne la verra plus", () => {
    const x = entry({ name: "EDF", category: 1, level_own: "" });
    const s = summary();
    const toFamille = dropWords(x, 2, s, []);
    expect(toFamille).toContain("Ranger « EDF » dans « Famille »");
    expect(toFamille).toContain("Mika : toujours");
    expect(toFamille).toContain("Léa la verra (Utiliser)");
    expect(toFamille).toContain("Julien ne la verra plus");
    const toBanque = dropWords(x, 4, s, ["user_3"]); // Julien l'a aussi directement : il la garde
    expect(toBanque).toContain("<s>Le connaît</s> → <b class=\"cf-niv-txt n-invisible\">Invisible</b>");
    expect(toBanque).not.toContain("Julien");
    expect(dropWords(x, 0, s, [])).toContain("dans « Hors catégorie »");
    expect(dropWords(entry({ level_own: "seule", category: 1 }), 4, s, [])).toContain("garde son niveau à elle");
    expect(dropWords(entry({ category: 2 }), 2, s, [])).toContain("Elle y est déjà.");
    expect(dropWords(entry({ favorite: false }), "favoris", s, [])).toContain("Mettre « EDF » en favori");
    expect(dropWords(x, null, s, null)).toContain("Dépose-la sur une catégorie");
    expect(dropWords(entry({ name: "<b>" , category: 1, level_own: "" }), 2, s, [])).toContain("« &lt;b&gt; »");
  });
});

describe("créer, modifier", () => {
  const state = (extra: Partial<FormState> = {}): FormState => ({
    kind: "login", name: "EDF", key: "edf", category: 1, login: "adrien.moreau@outlook.fr", secret: "", sites: "edf.fr, *.edf.fr",
    notes: "", dropNotes: false, totp: "", dropTotp: false,
    fields: [{ id: 5, name: "N° de client", sealed: false, value: "6012 345 678" }, { id: 6, name: "Code confidentiel", sealed: true }], level: "seule", icon: "", ...extra,
  });

  it("l'icône (ADR 0330) : envoyée si elle change, même par un partage « Modifier » ; vide, elle se retire", () => {
    expect(entryChange(sheet({ icon: "bolt" }), state({ icon: "bolt" }), true)).toEqual({});
    expect(entryChange(sheet({ icon: "bolt" }), state({ icon: "" }), true)).toEqual({ icon: "" });
    expect(entryChange(sheet({ mine: false, access: "modifier" }), state({ icon: "wallet" }), false)).toEqual({ icon: "wallet" });
    expect(entryDraft(state({ icon: "wallet", fields: [] })).icon).toBe("wallet");
    expect(entryDraft(state({ fields: [] })).icon).toBeUndefined();
  });

  it("une modification n'envoie que ce qui change : une valeur laissée vide reste celle d'avant", () => {
    expect(entryChange(sheet(), state(), true)).toEqual({});
    expect(entryChange(sheet(), state({ secret: "neuf" }), true)).toEqual({ secret: "neuf" });
    expect(entryChange(sheet(), state({ dropNotes: true }), true)).toEqual({ notes: "" });
    expect(entryChange(sheet(), state({ level: "cat" }), true)).toEqual({ level: "" });
    expect(entryChange(sheet(), state({ sites: "edf.fr" }), true)).toEqual({ sites: ["edf.fr"] });
  });

  it("un partage « Modifier » n'envoie jamais ce qui règle l'entrée", () => {
    const got = entryChange(sheet({ mine: false, access: "modifier" }), state({ key: "autre", category: 3, sites: "x.fr", level: "invisible", name: "EDF 2" }), false);
    expect(got).toEqual({ name: "EDF 2" });
  });

  it("un champ scellé gardé ne renvoie pas de valeur ; un champ retiré change la liste", () => {
    expect(entryChange(sheet(), state({ fields: [{ id: 5, name: "N° de client", sealed: false, value: "6012 345 678" }] }), true).fields).toEqual([{ id: 5, name: "N° de client", sealed: false, value: "6012 345 678" }]);
  });

  it("une entrée neuve : sa sorte, ses sites lus, son niveau (« comme la catégorie » : rien)", () => {
    expect(parseSites("edf.fr, *.edf.fr  edf.fr")).toEqual(["edf.fr", "*.edf.fr"]);
    expect(entryDraft(state({ secret: "s3cret", level: "cat", fields: [] }))).toEqual({ kind: "login", name: "EDF", key: "edf", category: 1, login: "adrien.moreau@outlook.fr", secret: "s3cret", sites: ["edf.fr", "*.edf.fr"] });
    expect(entryDraft(state({ kind: "note", secret: "texte", login: "x", sites: "a.fr", fields: [] })).sites).toBeUndefined();
  });
});

describe("importer : le plan", () => {
  const preview: ImportPreview = {
    source: "keepass", source_label: "KeePass", total: 10, totp: 1, skipped: 0,
    groups: [{ name: "Banque", count: 3, totp: 0, suggestion: { category: 4 } }, { name: "Racine/Jeux", count: 5, totp: 1, suggestion: { create: "Jeux" } }, { name: "", count: 2, totp: 0, suggestion: { category: 0 } }],
    duplicates: [{ index: 1, entry: 9, name: "Crédit Agricole", imported: "CA" }],
  };

  it("la suggestion du serveur par défaut ; « hors catégorie » ne nomme pas le groupe", () => {
    expect(preview.groups.map(defaultChoice)).toEqual(["cat:4", "new", "none"]);
    expect(importPlan(preview, {}, "montrer", "invisible")).toEqual({ groups: { Banque: { category: 4 }, "Racine/Jeux": { create: "Jeux" } }, duplicates: "montrer", level: "invisible" });
    expect(importPlan(preview, { Banque: "skip", "Racine/Jeux": "none" }, "ignorer", "connait").groups).toEqual({ Banque: { skip: true } });
  });

  it("compte ce qui arrivera", () => {
    expect(importCount(preview, importPlan(preview, {}, "montrer", "invisible"))).toBe(10);
    expect(importCount(preview, importPlan(preview, { Banque: "skip" }, "ignorer", "invisible"))).toBe(6);
  });
});

describe("le Coffre dans le chat", () => {
  it("lit les notes `vault` et `vault_code` ; une autre sorte s'ignore ; une référence illisible ne s'ouvre pas", () => {
    expect(vaultNotes([
      { kind: "vault", text: "Wi-Fi maison", at: NOW, ref: "e4" },
      { kind: "vault_code", text: "GitHub", at: NOW, ref: "c12" },
      { kind: "location", text: "Lille", at: NOW },
      { kind: "vault", text: "Échue", at: NOW },
      { kind: "vault", text: "Bizarre", ref: "../x" },
    ])).toEqual([
      { kind: "vault", text: "Wi-Fi maison", at: NOW, ref: "e4" },
      { kind: "vault_code", text: "GitHub", at: NOW, ref: "c12" },
      { kind: "vault", text: "Échue", at: NOW, ref: "" },
      { kind: "vault", text: "Bizarre", at: 0, ref: "" },
    ]);
    expect(vaultNotes("n'importe")).toEqual([]);
  });

  const card = (extra: Partial<VaultCardSheet> = {}): VaultCardSheet => ({ ...entry({ id: 4, name: "Wi-Fi maison", login: "Freebox-Moreau", sites: [], category_name: "Famille" }), ref: "e4", fields: [], can: { ...CAN_OWNER, code: true }, ...extra });

  it("la carte « mot de passe » : l'identifiant, la valeur masquée, Révéler, Copier, « Dans le Coffre »", () => {
    const html = vaultCardMarkup({ kind: "vault", text: "Wi-Fi maison", at: NOW, ref: "e4" }, card(), { now: NOW });
    expect(html).toContain("Freebox-Moreau");
    expect(html).toContain("••••••••••••");
    expect(html).toContain('data-cfc-reveal data-ref="e4"');
    expect(html).toContain('href="#coffre/tout/4"');
    expect(html).toContain("Famille · passé par Mika");
    expect(vaultCardMarkup({ kind: "vault", text: "Wi-Fi maison", at: NOW, ref: "e4" }, card(), { now: NOW, shown: "falaise-7" })).toContain('falaise<i class="s">-</i><i class="d">7</i>');
  });

  it("la carte du code : le bouton qui le demande, puis le code et son anneau", () => {
    const note = { kind: "vault_code" as const, text: "GitHub", at: NOW, ref: "c12" };
    const gh = card({ id: 17, name: "GitHub", login: "qwartz", mine: false, owner_name: "Léa Moreau", card: { ref: "c12", expires: NOW + 3_600_000, code: true } });
    expect(vaultCardMarkup(note, gh, { now: NOW })).toContain('data-cfc-code data-ref="c12"');
    expect(vaultCardMarkup(note, gh, { now: NOW, code: { code: "312552", remaining: 27, period: 30 } })).toContain("312 552");
    expect(cardRoute(gh, "c12")).toBe("#coffre/recus/c12");
    expect(noteLineMarkup(note, gh)).toContain("Mika t'a passé le code 2FA de « GitHub »");
    expect(noteLineMarkup({ ...note, ref: "" }, null)).toContain("la carte n'est plus valable");
  });

  it("une carte d'accord du coffre : ses boutons ; « Partager durablement » envoie `share` quand la carte le propose", () => {
    const state = { cards: [], sent: [], connected: true };
    const c = { id: 7, title: "Mika voudrait faire passer « Netflix » à Julien Roux", text: "Faire passer « Netflix » à Julien Roux.", digest: "ab12", blocked: "", expires_at: NOW + 7_200_000 };
    const html = vaultApprovalCard(state, c, NOW, false, "vault.pass", 24, ["share"]);
    expect(html).toContain("Faire passer · 24 h");
    expect(html).toMatch(/<button class="btn sm" type="button" data-ap="share" data-id="7"[^>]*>Partager durablement/);
    expect(html).toContain('data-ap="accept" data-id="7"');
    // un serveur qui ne le propose pas : pas de bouton (jamais un bouton qui feint) ; hors ligne, éteint comme accepter
    expect(vaultApprovalCard(state, c, NOW, false, "vault.pass")).not.toContain("Partager durablement");
    expect(vaultApprovalCard({ ...state, connected: false }, c, NOW, false, "vault.pass", 24, ["share"]))
      .toMatch(/data-ap="share" data-id="7" disabled/);
    expect(vaultApprovalCard(state, { ...c, title: "L'app « Suivi » demande à se servir de « Freebox »" }, NOW, false, "vault.link", 24, ["share"])).toContain("Première fois");
    expect(vaultApprovalCard(state, c, NOW, false, "vault.link", 24, ["share"])).not.toContain("Partager durablement");
    // la trame : la décision `share`, l'empreinte de la carte affichée ; pas sur une carte expirée
    const listed = { ...state, cards: [c] };
    expect(decisionFrame(listed, 7, "share", NOW)).toEqual({ type: "approval", id: 7, decision: "share", digest: "ab12" });
    expect(decisionFrame(listed, 7, "share", NOW + 8_000_000)).toBeNull();
    expect(cardKinds([{ id: 7, capability: "vault.pass", choices: ["share", 3] }]).get(7)?.choices).toEqual(["share"]);
    expect(resultMessage("invalid")).toContain("ne propose pas");
    expect(resultMessageFor("approved", "share")).toContain("Partagé durablement");
    expect(resultMessageFor("approved", "accept")).toBe(resultMessage("approved"));
  });
});

describe("les mots", () => {
  it("depuis quand, jusqu'à quand", () => {
    expect(since(NOW - 21 * 86_400_000, NOW)).toBe("il y a 3 semaines");
    expect(since(NOW - 240 * 86_400_000, NOW)).toBe("il y a 7 mois");
    expect(since(NOW - 800 * 86_400_000, NOW)).toBe("il y a 2 ans");
    expect(expiresWords(NOW + 23 * 3_600_000 + 60_000, NOW)).toBe("expire dans 23 h");
    expect(expiresWords(NOW - 1, NOW)).toBe("échue");
  });
});

describe("la passe de corrections du lot G", () => {
  it("l'avatar d'une entrée : des lettres et des chiffres, jamais une parenthèse (une copie)", () => {
    expect(entryAvatar({ kind: "login", name: "GitHub (copie)", category_color: "teal", mine: true })).toContain(">GC</span>");
    expect(entryAvatar({ kind: "login", name: "Freebox · espace abonné", category_color: "teal", mine: true })).toContain(">FE</span>");
  });

  it("une personne oubliée : ses gestes restent, sans son nom", () => {
    const gone: HistoryLine = { at: NOW, who: "~oubliee", who_kind: "oubliee", who_name: "une personne oubliée", via: "web", app: "", action: "revelee", host: "", outcome: "", detail: "", group: "personnes", about: "" };
    expect(whoWords(gone)).toBe("Une personne oubliée");
  });

  it("l'historique dit ce qu'il garde, tel que le serveur le dit", () => {
    expect(keptWords(undefined)).toBe("gardé un an");
    expect(keptWords(365)).toBe("gardé un an");
    expect(keptWords(730)).toBe("gardé 2 ans");
    expect(keptWords(90)).toBe("gardé 3 mois");
    expect(keptWords(45)).toBe("gardé 45 jours");
  });

  it("« Partagée avec » vient des destinataires de la liste, sans relire ses partages", () => {
    const recipients = [{ person: "user_2", name: "Léa Moreau", card: false }, { person: "user_3", name: "Julien Roux", card: true }];
    expect(sharedWith(null, recipients)).toBe("Léa, Julien (carte)");
    const html = sheetMarkup(view(sheet({ shared: true, recipients })));
    expect(html).toContain("Partagée avec Léa, Julien (carte)");
    expect(rowMarkup(entry({ shared: true, recipients }), readRoute("tout"), null)).toContain('title="Partagée avec Léa, Julien (carte)"');
  });

  it("en http hors du réseau local, l'écran le dit d'avance ; en https, rien", () => {
    expect(insecureStrip(null)).toBe("");
    expect(insecureStrip({ secure: true } as VaultSummary)).toBe("");
    const said = insecureStrip({ secure: false } as VaultSummary);
    expect(said).toContain("Connexion non chiffrée");
    expect(said).toContain("https");
    expect(said).toContain(INSECURE_SAID.slice(0, 30));
  });
});
