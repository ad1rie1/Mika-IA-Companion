import { HAIR_COLORS } from "./hairPalette";
import { ZONES, segments, modelMass, newProfile, neutralTissue, setTissue, type ProfilMika, type Zone, type Side, type Tissu } from "./profile";
import type { Frame } from "./preview";

const SKIN = ["#ffe8de", "#fbd3bb", "#e2b299", "#c1886b", "#965e4a", "#704334"];
const EYES = ["#d38792", "#d59645", "#529b68", "#558dd9", "#9167c8", "#735043"];
const COATS = ["#ad544f", "#fab38a", "#ffe8bd", "#80bfa1", "#458785", "#5c8fc2",
  "#3b5282", "#524a6b", "#9e82c7", "#e399ad", "#c7cce0", "#f7f7f7"];
const STYLES = ["Lisse", "Ondulée", "Queue haute", "Couettes", "Tresse", "Chignon"];
const SECTIONS: Record<string, Frame> = { Silhouette: "Entier", Visage: "Visage", Cheveux: "Visage", Tenue: "Buste" };
const SYMBOLS = [
  "M9 5a3 3 0 1 1 6 0 3 3 0 1 1-6 0M3 10l9 1 9-1M12 11v4l-4 7m4-7 4 7",
  "M2 12Q12 -1 22 12Q12 25 2 12M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
  "M3 12C3 1 19 0 20 9c1 7 0 8 2 10M3 20c1-8 9-6 11-14 3 9-5 9-5 14M15 19l1-3",
  "M8 3 2 7l3 5 2-1v10h10V11l2 1 3-5-6-4c0 5-8 5-8 0Z",
];

export function button(text: string, run: () => void, className = "") {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  if (className) b.className = className;
  b.onclick = run;
  return b;
}

export function buildControls(root: HTMLElement, draft: () => ProfilMika, edited: () => void, frame: (f: Frame) => void) {
  let tab = "Silhouette", zone: Zone = ZONES[0], side: Side = "both", traits = false;
  const tabs = document.createElement("div");
  tabs.className = "ap-tabs";
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "Personnaliser");
  const controls = document.createElement("div");
  controls.className = "ap-fields";
  root.append(tabs, controls);

  for (const [i, name] of Object.keys(SECTIONS).entries()) {
    const b = button(name, () => {
      tab = name;
      draw();
      controls.scrollTop = 0;
      frame(SECTIONS[name]);
    });
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", SYMBOLS[i]);
    svg.append(path);
    b.prepend(svg);
    tabs.append(b);
  }

  function draw() {
    const oldFocus = document.activeElement;
    const focused = oldFocus instanceof HTMLElement && controls.contains(oldFocus) ? oldFocus.dataset.key : undefined;
    const p = draft(), a = p.aspect, defaults = newProfile();
    controls.replaceChildren();
    Array.from(tabs.children).forEach((el, i) => el.setAttribute("aria-pressed", String(Object.keys(SECTIONS)[i] === tab)));
    function refresh() { edited(); draw(); }
    function title(label: string) {
      const t = document.createElement("h3");
      t.textContent = label;
      controls.append(t);
    }
    function choices(label: string, values: readonly string[], current: number, choose: (i: number) => void,
                     colors?: readonly string[], local = false) {
      if (label) title(label);
      const group = document.createElement("div");
      group.className = colors ? "ap-colors" : "ap-picks";
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", label || values.join(" ou "));
      values.forEach((v, i) => {
        const b = button(v, () => { choose(i); if (!local) edited(); draw(); });
        b.dataset.key = label + v;
        b.setAttribute("aria-pressed", String(i === current));
        if (colors) {
          b.title = v;
          b.setAttribute("aria-label", v);
          b.style.backgroundColor = colors[i];
        }
        group.append(b);
      });
      controls.append(group);
    }
    function toggle(label: string, value: boolean, update: (v: boolean) => void) {
      const b = button(label, () => { update(!value); refresh(); }, "ap-toggle");
      b.dataset.key = label;
      b.setAttribute("aria-pressed", String(value));
      controls.append(b);
    }
    function slide(label: string, get: () => number, set: (value: number) => void,
                   min = 0, max = 1, unit = " %", factor = 100) {
      const row = document.createElement("label");
      row.className = "ap-range";
      const caption = document.createElement("span");
      caption.textContent = label;
      const out = document.createElement("output");
      const input = document.createElement("input");
      input.type = "range";
      input.min = String(min * factor);
      input.max = String(max * factor);
      input.step = "1";
      input.setAttribute("aria-label", label);
      function sync() {
        input.value = String(Math.round(get() * factor));
        out.textContent = input.value + unit;
        input.setAttribute("aria-valuetext", out.textContent);
      }
      input.oninput = () => {
        set(input.valueAsNumber / factor);
        for (const syncOther of syncAll) syncOther();
        edited();
      };
      row.append(caption, out, input);
      controls.append(row);
      sync();
      syncAll.push(sync);
    }
    const syncAll: Array<() => void> = [];
    let reset: () => void;
    if (tab === "Silhouette") {
      const mass = document.createElement("div");
      mass.className = "ap-range";
      const result = document.createElement("output");
      mass.append("Masse du modèle", result);
      controls.append(mass);
      const weigh = () => { result.textContent = modelMass(p).toFixed(1).replace(".", ",") + " kg"; };
      syncAll.push(weigh);
      weigh();
      slide("Taille", () => a.taille, x => { a.taille = x; frame("Entier"); }, .88, 1.12);
      title("Zone du corps");
      const select = document.createElement("select");
      select.setAttribute("aria-label", "Zone du corps");
      select.dataset.key = "zone";
      for (const z of ZONES) select.add(new Option(z[0], z[0], false, z === zone));
      select.onchange = () => {
        zone = ZONES[select.selectedIndex];
        side = "both";
        frame(zone[1] >= 95 && zone[1] <= 105 ? "Jambes" : zone[1] === 10 ? "Visage" : zone[1] >= 95 || zone[1] < 4 ? "Entier" : "Buste");
        draw();
      };
      controls.append(select);
      if (zone[2]) choices("", ["Gauche", "Les deux", "Droite"], ["left", "both", "right"].indexOf(side),
        i => { side = (["left", "both", "right"] as const)[i]; }, undefined, true);
      const tissue = () => p.tissus[segments(zone, side)[0]];
      function adjust(key: keyof Tissu, label: string, min = 0, max = 1, unit = " %", factor = 100) {
        slide(label, () => tissue()[key], x => setTissue(p, zone, side, key, x), min, max, unit, factor);
      }
      adjust("volume", "Volume", .68, 1.58);
      adjust("muscle", "Muscle");
      adjust("graisse", "Graisse");
      if (zone[1] === 5) {
        adjust("hauteur", "Hauteur", -.01, .01, " mm", 1000);
        slide("Écartement", () => p.ecartPoitrine, x => p.ecartPoitrine = x, -.024, .024, " mm", 1000);
      } else adjust("souplesse", "Souplesse");
      reset = () => {
        for (const i of segments(zone, side)) p.tissus[i] = neutralTissue(zone);
        if (zone[1] === 5) p.ecartPoitrine = 0;
      };
    } else if (tab === "Visage") {
      choices("", ["Teint et yeux", "Nez et sourire"], +traits, i => traits = !!i, undefined, true);
      if (!traits) {
        choices("Teint", ["Porcelaine", "Pêche", "Doré", "Ambre", "Cuivré", "Brun"], a.teint, i => a.teint = i, SKIN);
        slide("Arrondi → Ovale", () => a.ovale, x => a.ovale = x, -1);
        toggle("Taches de rousseur", a.taches, v => a.taches = v);
        choices("Yeux", ["Rose", "Ambre", "Vert", "Bleu", "Violet", "Noisette"], a.iris, i => a.iris = i, EYES);
        slide("Ouverture", () => a.ouverture, x => a.ouverture = x, -1);
        slide("Espacement", () => a.ecart, x => a.ecart = x, -1);
      } else {
        choices("Nez", ["Mika", "Petit", "Droit", "Rond", "Retroussé", "Aquilin"], a.nez, i => a.nez = i);
        slide("Projection", () => a.projectionNez, x => a.projectionNez = x, -1);
        slide("Largeur", () => a.largeurNez, x => a.largeurNez = x, -1);
        choices("Sourire", ["Naturel", "Neutre", "Doux", "En coin", "Franc", "Rieur"], a.sourire, i => {
          a.sourire = i;
          a.intensiteSourire = i ? a.intensiteSourire || 1 : 0;
        });
        if (a.sourire) slide("Intensité", () => a.intensiteSourire, x => a.intensiteSourire = x);
        if (a.sourire === 3) toggle("Inverser le côté", a.inverserSourire, v => a.inverserSourire = v);
      }
      reset = () => Object.assign(a, { ovale: 1, ouverture: 0, ecart: 0, teint: 0, iris: 0, taches: false,
        nez: 0, sourire: 0, projectionNez: 0, largeurNez: 0, intensiteSourire: 0, inverserSourire: false });
    } else if (tab === "Cheveux") {
      choices("Coiffure", STYLES, a.coiffure, i => a.coiffure = i);
      choices("Couleur", ["Châtain", "Brun", "Noisette", "Cuivre", "Blond", "Argent", "Indigo", "Sarcelle",
        "Rose", "Mauve", "Carmin", "Ardoise"], a.cheveux, i => a.cheveux = i, HAIR_COLORS);
      slide(a.coiffure === 5 ? "Volume du chignon" : "Longueur", () => a.longueur, x => a.longueur = x);
      slide("Masse", () => p.cheveux, x => p.cheveux = x, .05, .4, " g", 1000);
      choices("Accessoire", ["Ruban", "Béret", "Canotier", "Barrettes", "Aucun"], a.parure, i => a.parure = i);
      reset = () => {
        p.cheveux = defaults.cheveux;
        Object.assign(a, { longueur: .18, cheveux: 0, coiffure: 0, parure: 3 });
      };
    } else {
      choices("Haut", ["Tablier", "Marinière", "Pois", "Galons"], a.motif, i => a.motif = i);
      choices("Couleur du haut", ["Brique", "Abricot", "Vanille", "Sauge", "Canard", "Bleu", "Marine", "Prune",
        "Lilas", "Rose", "Perle", "Blanc"], a.veste, i => a.veste = i, COATS);
      choices("Jupe et chaussettes", ["Sapin", "Carreaux", "Miel", "Minuit"], a.jupe, i => {
        a.jupe = i;
        frame("Entier");
      });
      slide("Maintien", () => 1 - p.liberte, x => p.liberte = +(1 - x).toFixed(2));
      reset = () => { Object.assign(a, { motif: 3, jupe: 3, veste: 0 }); p.liberte = 0; };
    }
    const label = tab === "Silhouette" ? "la zone" : tab === "Cheveux" ? "les cheveux" : tab === "Tenue" ? "la tenue" : "le visage";
    controls.append(button("Réinitialiser " + label, () => { reset(); refresh(); }, "ap-reset"));
    if (focused) Array.from(controls.querySelectorAll<HTMLElement>("[data-key]"))
      .find(el => el.dataset.key === focused)?.focus({ preventScroll: true });
  }
  draw();
  return draw;
}
