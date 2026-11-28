import { describe, expect, it } from "vitest";
import type { AppItem, AppScreen } from "../../api/apps";
import { field, filters, form } from "./forms";
import type { KitCtx } from "./kit";
import { appRoute, parseAppRoute } from "./route";
import { appMarkup, backOf, headMarkup, homeMarkup, panelMarkup, rootOf, titleGestures, type AppView } from "./view";

function app(over: Partial<AppItem> = {}): AppItem {
  return {
    name: "potager", title: "Potager", description: "Ce qui pousse.", icon: "leaf", color: "green", nav: "tabs", first: "accueil",
    screens: [
      { key: "accueil", label: "Accueil", icon: "home" },
      { key: "listes", label: "Listes", group: "Le jardin" },
      { key: "plant", label: "Plant", parent: "listes" },
    ],
    mine: true, owner: "", project: { id: 12, title: "Maison" }, can: { act: true }, state: "ok", why: "", version: 3, ...over,
  };
}

function ctx(over: Partial<KitCtx> = {}): KitCtx {
  return { app: "potager", screen: "accueil", params: {}, actions: {}, canAct: true, compact: false, now: 0, ...over };
}

function shown(over: Partial<AppScreen> = {}): AppScreen {
  return { app: "potager", screen: "accueil", page: { ui: 1, blocks: [] }, params: [], actions: {}, notes: [], can: { act: true }, ...over };
}

function view(over: Partial<AppView> = {}): AppView {
  const a = over.app ?? app();
  return { app: a, screen: a.screens[0], shown: shown(), error: "", stopped: false, panel: null, ctx: ctx(), ...over };
}

describe("les routes des apps", () => {
  it("une valeur qui porte & = ou / revient telle quelle", () => {
    const hash = appRoute("potager", "listes", { q: "a&b=c/d", page: "2" });
    // le routeur du cadre décode chaque segment une fois
    const item = hash.replace(/^#apps\//, "").split("/").map(decodeURIComponent).join("/");
    expect(parseAppRoute(item)).toEqual({ app: "potager", screen: "listes", params: { q: "a&b=c/d", page: "2" } });
  });

  it("l'accueil, une app, un écran", () => {
    expect(appRoute()).toBe("#apps");
    expect(appRoute("potager")).toBe("#apps/potager");
    expect(parseAppRoute(null)).toBeNull();
    expect(parseAppRoute("potager")).toEqual({ app: "potager", screen: "", params: {} });
  });
});

describe("l'accueil des apps", () => {
  it("les tiennes, puis celles qu'on t'ouvre, avec qui et ce que tu peux", () => {
    const html = homeMarkup([app(), app({ name: "rando", title: "Rando", mine: false, owner: "Léa", can: { act: false } })], "");
    expect(html.indexOf("Tes apps")).toBeLessThan(html.indexOf("Partagées avec toi"));
    expect(html).toContain("de Léa · lecture seule");
    expect(html).toContain('href="#apps/rando/accueil"'); // son premier écran : « Retour » ne bute pas sur une redirection
    expect(html).toContain("Accueil · Listes"); // les écrans de sa navigation, pas ceux de détail
    expect(html).not.toContain("Plant");
  });

  it("une app en panne le dit sur sa tuile", () => {
    expect(homeMarkup([app({ state: "broken", why: "elle a raté 5 battements" })], "")).toContain("En panne");
  });

  it("sans app, l'invitation à en demander une", () => {
    expect(homeMarkup([], "")).toContain("Pas encore d'app");
  });
});

describe("une app ouverte", () => {
  it("ses écrans de navigation en onglets ; un écran de détail allume son ancêtre", () => {
    expect(rootOf(app(), "plant")).toBe("listes");
    const head = headMarkup(view({ screen: app().screens[2] }));
    expect(head).toContain('href="#apps/potager/listes" aria-current="page"');
    expect(head).not.toContain("Plant");
  });

  it("un écran de détail a son retour : celui que dit la page, sinon son parent", () => {
    expect(backOf(view({ screen: app().screens[2] }))).toEqual({ key: "listes", label: "Listes", params: {} });
    const back = backOf(view({ screen: app().screens[2], shown: shown({ page: { ui: 1, blocks: [], back: { screen: "accueil", params: { tri: "nom" }, label: "Revenir" } } }) }));
    expect(back).toEqual({ key: "accueil", label: "Revenir", params: { tri: "nom" } });
  });

  it("plus de trois gestes dans la barre de titre : deux restent, les autres vont sous ⋯", () => {
    const page = shown({ page: { ui: 1, blocks: [], actions: ["a", "b", "c", "d"].map((k) => ({ label: k, href: { screen: k } })) } });
    const got = titleGestures(page, ctx());
    expect(got.shown.map((b) => b.label)).toEqual(["a", "b"]);
    expect(got.more.map((b) => b.label)).toEqual(["c", "d"]);
  });

  it("une app d'une autre le dit dans la barre de titre ; une app arrêtée dit pourquoi, sans écran", () => {
    expect(headMarkup(view({ app: app({ mine: false, owner: "Léa", can: { act: false } }) }))).toContain("Lecture seule · Léa");
    const html = appMarkup(view({ app: app({ state: "disabled", why: "elle est éteinte" }), stopped: true }));
    expect(html).toContain("ne tourne pas en ce moment");
    expect(html).toContain("elle est éteinte");
    expect(html).toContain('href="#projets/projets/12"');
  });
});

describe("les formulaires et les filtres d'une app", () => {
  it("chaque sorte de champ a sa commande", () => {
    expect(field({ key: "n", type: "int", label: "N", min: 0, max: 3 }, undefined, false)).toContain('type="number" name="n" value="" placeholder="" min="0" max="3"');
    expect(field({ key: "d", type: "date", label: "Jour" }, undefined, false)).toContain('type="date"');
    expect(field({ key: "b", type: "bool", label: "Oui", default: true }, undefined, false)).toContain("checked");
    // une case ne manque jamais, même requise : décochée, elle dit « non »
    expect(field({ key: "r", type: "bool", label: "Oui", required: true }, undefined, false)).not.toContain("required");
    expect(field({ key: "s", type: "select", label: "S", choices: [["a", "A"], ["b", "B"]] }, { s: "b" }, false)).toContain('value="b" checked');
    expect(field({ key: "l", type: "lines", label: "L" }, { l: ["un", "deux"] }, false)).toContain(">un\ndeux</textarea>");
    expect(field({ key: "p", type: "number", label: "Poids", unit: "kg" }, undefined, false)).toContain('<span class="k-unit">');
  });

  it("une action à confirmer demande sa case ; ce qu'un geste fixe ne se redemande pas", () => {
    const def = { key: "vider", label: "Vider", confirm: "Tout retirer ?", danger: true, fields: [{ key: "id", type: "int", label: "Id" }, { key: "note", type: "text", label: "Note" }] };
    const html = form("vider", def, { args: { id: 3 } });
    expect(html).toContain('name="confirmer" required');
    expect(html).toContain("Tout retirer ?");
    expect(html).not.toContain('name="id"');
    expect(html).toContain('data-k-args="{&quot;id&quot;:3}"');
    expect(html).toContain("danger fill");
  });

  it("le formulaire qu'ouvre un bouton ne redemande pas ce que le bouton fixe", () => {
    const def = { key: "inscrire", label: "S'inscrire", fields: [{ key: "id", type: "select", label: "Sortie", choices: [["monts", "Les monts"]] as [string, string][] }, { key: "invites", type: "int", label: "Invités" }] };
    const html = panelMarkup({ key: "inscrire", def, args: { id: "monts" } });
    expect(html).not.toContain('name="id"');
    expect(html).toContain('name="invites"');
    expect(html).toContain('data-k-args="{&quot;id&quot;:&quot;monts&quot;}"');
  });

  it("les filtres d'un écran ; sur un téléphone, une recherche puis des puces, et « Effacer »", () => {
    const params = [
      { key: "q", label: "Chercher", kind: "search", choices: [], default: "", value: "" },
      { key: "rayon", label: "Rayon", kind: "select", choices: [["frais", "Frais"], ["sec", "Sec"]] as [string, string][], default: "", value: "frais" },
    ];
    expect(filters(params, {}, false, "#apps/x/y")).toContain('value="frais" checked');
    const phone = filters(params, { rayon: "frais" }, true, "#apps/x/y");
    expect(phone).toContain("k-fchip on");
    expect(phone).toContain('href="#apps/x/y"');
  });
});
