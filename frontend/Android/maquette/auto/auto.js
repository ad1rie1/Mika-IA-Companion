"use strict";
/* La maquette Android Auto : un écran par route (`#fiche`), à la lumière choisie (`#fiche/nuit`). Les
   restaurants, leurs notes et leurs avis sont inventés ; les lieux du voyage, les distances et les durées sont de vrais
   trajets, comme les manœuvres, les limitations de vitesse et les stations du mode GPS. */
const etat = { ecran: "accueil", theme: "jour" };
const i = (n, c = "") => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const va = (e) => `data-va="${e}"`;

const ligne = (puce, t, d, vers, o = {}) =>
  `<button class="ligne" ${vers ? va(vers) : ""}>${puce}<span class="txt"><span class="t">${t}</span>${d ? `<span class="d ${o.cl || ""}">${d}</span>` : ""}</span>${o.fleche === false ? "" : i("chev-right")}</button>`;
const puce = (n, c = "") => `<span class="puce ${c}">${i(n)}</span>`;
const num = (n, elle) => `<span class="puce num ${elle ? "elle" : ""}">${n}</span>`;
const panneau = (titre, retour, corps, pied = "") =>
  `<div class="panneau"><div class="entete ${retour ? "retour" : ""}">${retour ? `<button class="rond" ${va(retour)} aria-label="Retour">${i("back")}</button>` : ""}<b>${titre}</b></div><div class="lignes">${corps}</div>${pied}</div>`;
const fond = (n) => `<div class="fond" style="background-image:url(fonds/${n}-${etat.theme}.webp)"></div><div class="mention">© OpenStreetMap</div>`;
const outils = `<div class="outils"><button class="b" aria-label="Déplacer la carte">${i("pan")}</button><button class="b" aria-label="Me retrouver">${i("locate")}</button><button class="b" aria-label="Zoomer">${i("plus")}</button><button class="b" aria-label="Dézoomer">${i("minus")}</button></div>`;
const bande = (...b) => `<div class="bande">${b.join("")}</div>`;
const chercher = `<button class="b" ${va("chercher")} aria-label="Chercher">${i("search")}</button>`;
const mot = (ic, t, vers) => `<button class="b mot" ${vers ? va(vers) : ""}>${i(ic)}<span>${t}</span></button>`;
const etoile = (n) => `${n} <span class="et">${i("star-fill")}</span>`;
const outilsGps = outils.replace('aria-label="Me retrouver">' + i("locate"), 'aria-label="Voir tout le trajet">' + i("ensemble"));
const virage = (ic, m, rue, suite) => `<div class="virage"><div class="gros">${i(ic)}<div><div class="m">${m}</div><div class="r">${rue}</div></div></div>${suite ? `<div class="suite">${i(suite[0])}${suite[1]}</div>` : ""}</div>`;
const arrivee = (h, d) => `<div class="arrivee"><b>${h}</b><span>${d}</span></div>`;
const vitesse = (v, lim) => `<div class="vitesse ${lim && v > lim ? "trop" : ""} ${lim ? "" : "sans"}">${lim ? `<i>${lim}</i>` : ""}<span><b>${v}</b><small>km/h</small></span></div>`;
const rue = (n) => `<div class="rue">${n}</div>`;
const bandeGps = () => bande(`<button class="b" aria-label="Couper la voix">${i("son")}</button>`, `<button class="b" ${va("surroute")} aria-label="Chercher sur la route">${i("search")}</button>`, mot("x", "Arrêter", "accueil"));

const ECRANS = {
  accueil: {
    nom: "Accueil", pas: 1,
    vue: () => fond("accueil") + panneau("Carte de Mika", "",
      ligne(puce("flag"), "Château de Menthon", "Prochain arrêt · 14,6 km · 40 min", "voyage") +
      ligne(puce("locate"), "Autour de moi", "Manger, dormir, faire le plein…", "autour") +
      ligne(puce("sparkle", "elle"), "Trouvé par Mika", "3 lieux autour du lac, ce matin", "mika", { cl: "elle-dit" }) +
      ligne(puce("route"), "Mes voyages", "Les Alpes en cinq jours…", "voyages")) + bande(mot("compass", "GPS", "libre"), chercher) + outils,
    note: ["« GPS » suit la voiture sans destination. Pour aller quelque part, choisis d'abord un lieu.",
      "Le prochain arrêt n'apparaît que si un de tes voyages a un jour daté d'aujourd'hui. Sinon la liste commence par « Autour de moi ».",
      "« Trouvé par Mika » reprend ce qu'elle a cherché ou montré dans le chat : tu lui demandes avant de partir, et c'est déjà dans la voiture."],
  },
  autour: {
    nom: "Autour de moi", pas: 2,
    vue: () => fond("accueil") + panneau("Autour de moi", "accueil",
      ligne(puce("utensils"), "Manger", "", "manger") + ligne(puce("car"), "En route", "Stations, bornes, aires, parkings") +
      ligne(puce("bed"), "Dormir", "") + ligne(puce("eye"), "À voir", "") + ligne(puce("cart"), "Courses", "") +
      ligne(puce("heart-pulse"), "Santé", "")) + bande(chercher) + outils,
    note: ["Ce sont les catégories du serveur, celles qui servent sur la route. Android Auto garantit six lignes ; au-delà, cela dépend de la voiture.",
      "Les événements restent sur le téléphone : ils demandent de lire, pas de conduire."],
  },
  manger: {
    nom: "Résultats", pas: 3,
    vue: () => fond("manger") + panneau("Manger", "autour",
      ligne(num(1), "Le Quai des Brumes", `150 m · ${etoile("4,4")} · <span class="ok">Ouvert</span>`, "") +
      ligne(num(2), "Chez Odile", `330 m · ${etoile("4,1")} · <span class="ok">Ouvert</span>`, "") +
      ligne(num(3), "La Table du Pâquier", `230 m · ${etoile("4,6")} · <span class="ok">Ouvert</span>`, "fiche") +
      ligne(num(4), "Bistrot Perrière", `445 m · ${etoile("3,9")} · <span class="non">Fermé</span>`, "") +
      ligne(num(5), "Les Trois Arcades", `360 m · ${etoile("4,3")} · <span class="ok">Ouvert</span>`, "") +
      ligne(num(6), "Pizzeria du Thiou", `700 m · ${etoile("4,5")} · <span class="ok">Ouvert</span>`, "")) +
      bande(mot("clock", "Ouverts"), chercher) + outils,
    note: ["Les épingles de la carte portent les numéros de la liste.",
      "« Ouverts » ne garde que ce qui est ouvert à l'instant, jugé par le serveur comme sur le téléphone."],
  },
  fiche: {
    nom: "Un lieu", pas: 4,
    vue: () => fond("fiche") + panneau("La Table du Pâquier", "manger",
      `<div class="ligne">${puce("star-fill")}<span class="txt"><span class="t">4,6 sur 5 · €€</span><span class="d">312 avis Google</span></span></div>` +
      `<div class="ligne">${puce("clock")}<span class="txt"><span class="t"><span class="ok">Ouvert</span> · ferme à 22:30</span><span class="d">Horaires d'OpenStreetMap</span></span></div>` +
      `<div class="ligne">${puce("pin")}<span class="txt"><span class="t">Avenue d'Albigny, Annecy</span><span class="d">Cuisine savoyarde · terrasse · 230 m</span></span></div>`,
      `<div class="actions"><button class="bouton fort" ${va("trajet")}>${i("route")}Y aller</button><button class="bouton">${i("phone")}Appeler</button></div>`) + outils,
    note: ["Quatre lignes et deux boutons au plus : c'est la limite du gabarit. Les photos et le texte des avis restent sur le téléphone.",
      "« Appeler » ouvre le composeur de la voiture, sans lancer l'appel."],
  },
  mika: {
    nom: "Trouvé par Mika", pas: 2,
    vue: () => fond("mika") + panneau("Trouvé par Mika", "accueil",
      ligne(num(1, 1), "Château de Menthon", "À 7,3 km · Château", "menthon") + ligne(num(2, 1), "Duingt", "À 9,4 km · Village au bord du lac", "") +
      ligne(num(3, 1), "Col de la Forclaz", "À 13 km · Point de vue", "")) + bande(chercher) + outils,
    note: ["En rose, comme partout : ce qu'elle a cherché, proposé ou ajouté.",
      "La dernière recherche s'ouvre d'abord."],
  },
  menthon: {
    nom: "Un lieu qu'elle a trouvé", pas: 3,
    vue: () => fond("mika") + panneau("Château de Menthon", "mika",
      `<div class="ligne">${puce("eye")}<span class="txt"><span class="t">Château</span><span class="d">Menthon-Saint-Bernard · à 7,3 km</span></span></div>` +
      `<div class="ligne">${puce("sparkle", "elle")}<span class="txt"><span class="t">Dans ton voyage, jour 3</span><span class="d elle-dit">Ajouté par Mika</span></span></div>`,
      `<div class="actions"><button class="bouton fort" ${va("trajet")}>${i("route")}Y aller</button></div>`) + outils,
    note: ["Ce que le serveur ne sait pas d'un lieu (note, horaires, téléphone) n'a pas de ligne ni de bouton."],
  },
  voyages: {
    nom: "Mes voyages", pas: 2,
    vue: () => fond("accueil") + panneau("Mes voyages", "accueil",
      ligne(puce("route"), "Les Alpes en cinq jours", "Aujourd'hui, jour 3 · préparé avec Mika", "voyage") +
      ligne(puce("route"), "Week-end à Bruges", "2 jours · 7 arrêts", "voyage") + ligne(puce("route"), "Côte d'Opale", "1 jour · 4 arrêts", "voyage")) + bande(chercher) + outils,
    note: ["Un voyage se prépare sur le téléphone, sur le web ou avec Mika. Dans la voiture, on le suit."],
  },
  voyage: {
    nom: "Le jour d'un voyage", pas: 3,
    vue: () => fond("voyage") + panneau("Jour 3 · Autour du lac", "voyages",
      ligne(num(1, 1), "Château de Menthon", "14,6 km · 40 min", "trajet") + ligne(num(2), "Baie de Talloires", "puis 6,5 km · 21 min", "trajet") +
      ligne(num(3, 1), "Col de la Forclaz", "puis 11,9 km · 24 min", "trajet") + ligne(num(4), "Camping de l'Horizon, Sévrier", "puis 27,2 km · 40 min", "trajet"),
      `<div class="actions"><button class="bouton fort" ${va("trajet")}>${i("route")}Arrêt suivant</button></div>`) + outils,
    note: ["Toucher un arrêt y mène ; « Arrêt suivant » prend le premier où tu n'es pas encore passé.",
      "Savoir qu'un arrêt est passé demande de garder ta position du trajet sur le téléphone. Elle n'irait pas chez Mika."],
  },
  chercher: {
    nom: "Chercher", pas: 2,
    vue: () => `<div class="plein"><div class="champ"><button class="rond" ${va("accueil")} aria-label="Retour">${i("back")}</button><div class="saisie">Une ville, une adresse, un lieu</div><button class="rond" aria-label="Dicter">${i("mic")}</button><button class="rond" aria-label="Clavier">${i("keyboard")}</button></div><div class="lignes">` +
      ligne(puce("history"), "Camping de l'Horizon, Sévrier", "Hier", "") + ligne(puce("history"), "Gare d'Annecy", "Hier", "") +
      ligne(puce("history"), "Baie de Talloires", "Lundi", "") + ligne(puce("history"), "12 rue Royale, Annecy", "Lundi", "") + `</div></div>`,
    note: ["Android Auto bloque le clavier quand la voiture roule : on dicte, ou on reprend une recherche récente.",
      "Les recherches récentes seraient gardées sur le téléphone seulement, et effacées à la déconnexion. L'app ne les garde pas aujourd'hui."],
  },
  libre: {
    nom: "Sans destination", gps: 1,
    vue: () => fond("libre") + rue("D 909") + vitesse(54, 50) + bande(`<button class="b" ${va("autour")} aria-label="Autour de moi">${i("pin")}</button>`, chercher, mot("x", "Quitter", "accueil")) + outils,
    note: ["La carte tourne avec toi, avec la rue, ta vitesse et la limitation. Au-dessus de la limite, ta vitesse passe en rouge, sans bip.",
      "La limitation vient d'OpenStreetMap. Là où elle n'y est pas, le panneau disparaît : sur le trajet d'essai, elle est connue sur 11,5 km des 14,6."],
  },
  trajet: {
    nom: "Départ", gps: 1, pas: 5,
    vue: () => fond("trajet") + panneau("Château de Menthon", "voyage",
      `<div class="ligne">${puce("clock")}<span class="txt"><span class="t">40 min · 14,6 km</span><span class="d">Arrivée 12:52, hors trafic</span></span></div>` +
      `<div class="ligne">${puce("route")}<span class="txt"><span class="t">Par la D 909</span><span class="d">Sans péage</span></span></div>`,
      `<div class="actions"><button class="bouton fort" ${va("rondpoint")}>${i("route")}Démarrer</button><button class="bouton" ${va("ailleurs")}>Autre GPS</button></div>`) + outils,
    note: ["« Démarrer » : Mika guide. « Autre GPS » : la destination part à Google Maps ou Waze, utile quand le trafic compte.",
      "Dans l'autre sens, une autre appli ou l'assistant de la voiture peut demander un trajet à Mika : Google l'exige d'un GPS.",
      "Dans cette maquette, tous les départs mènent au château."],
  },
  rondpoint: {
    nom: "Rond-point", gps: 1, heure: "12:17",
    vue: () => fond("rondpoint") + virage("rondpoint", "110 m", "3e sortie<br>Albertville", ["droite", "Puis Avenue du Rhône"]).replace(i("droite"), i("route")) + arrivee("12:52", "35 min · 13,9 km") + rue("Avenue de Chambéry") + vitesse(28, 30) + bandeGps() + outilsGps,
    note: ["La voix dit : « Entrez dans le rond-point et prenez la troisième sortie vers Albertville. »",
      "La même manœuvre s'affiche derrière le volant si la voiture a un écran à cet endroit."],
  },
  guidage: {
    nom: "Virage", gps: 1, heure: "12:38",
    vue: () => fond("guidage") + virage("droite", "300 m", "Route du Col de Bluffy<br>D 269", ["gauche-leger", "Puis serrez à gauche"]) + arrivee("12:52", "14 min · 2,2 km") + rue("Route de Thônes") + vitesse(66, 70) + bandeGps() + outilsGps,
    note: ["La voix dit : « Tournez à droite dans Route du Col de Bluffy. » C'est la voix du téléphone, pas celle de Mika.",
      "La carte a un style à part pour conduire : routes plus larges et contrastées, noms plus gros, sans commerces."],
  },
  autoroute: {
    nom: "Autoroute", gps: 1, heure: "08:30",
    vue: () => fond("autoroute") + virage("sortie", "1,5 km", "Sortie A 26<br>Cambrai, Reims", ["gauche-leger", "Puis gardez la gauche"]) + arrivee("15:40", "7 h 10 · 735 km") + rue("A 1") + vitesse(128, 130) + bandeGps() + outilsGps,
    note: ["La voix dit : « Prenez la sortie A 26 vers Cambrai, Reims. »",
      "Pas de dessin des voies à prendre : le serveur d'itinéraires public ne les donne pas."],
  },
  surroute: {
    nom: "Sur la route", gps: 1, heure: "08:30",
    vue: () => fond("surroute") + panneau("Stations sur la route", "autoroute",
      ligne(num(1), "BP · Baralle", "Dans 18,6 km", "autoroute") + ligne(num(2), "Relais Total d'Urvillers", "Dans 76 km", "autoroute") +
      ligne(num(3), "Avia · Juvincourt", "Dans 136 km", "autoroute") + ligne(num(4), "E. Leclerc · Champfleury", "Dans 166 km", "autoroute")) +
      bande(`<button class="b" aria-label="Manger">${i("utensils")}</button>`, `<button class="b" aria-label="Bornes de recharge">${i("bolt")}</button>`, chercher) + outils,
    note: ["Toucher une station l'ajoute comme étape ; le guidage reprend aussitôt.",
      "Une station de l'autre côté de l'autoroute paraît tout aussi proche : le vrai détour sera vérifié avant de la proposer.",
      "Ni prix ni disponibilité : aucune de nos sources ne les donne."],
  },
  recalcul: {
    nom: "Virage manqué", gps: 1, heure: "12:39",
    vue: () => fond("recalcul") + `<div class="virage"><div class="gros"><div class="tourne"></div><div class="r">Nouveau trajet…</div></div></div>` + rue("Route de Thônes") + vitesse(62, 70) + bandeGps() + outilsGps,
    note: ["L'ancien tracé passe en gris pendant que le nouveau se calcule sur ton serveur.",
      "Sans réseau, l'ancien trajet reste affiché avec « Pas de réseau », et le calcul repart dès qu'il revient."],
  },
  arrivee: {
    nom: "Arrivée", gps: 1, heure: "12:52",
    vue: () => fond("arrivee") + panneau("Tu es arrivé", "",
      `<div class="ligne">${puce("flag")}<span class="txt"><span class="t">Château de Menthon</span><span class="d">Sur la droite</span></span></div>` +
      `<div class="ligne">${num(2)}<span class="txt"><span class="t">Baie de Talloires</span><span class="d">Arrêt suivant · 6,5 km · 21 min</span></span></div>`,
      `<div class="actions"><button class="bouton fort" ${va("trajet")}>${i("route")}Arrêt suivant</button><button class="bouton" ${va("accueil")}>Terminer</button></div>`) + outils,
    note: ["Hors d'un voyage, il ne reste que « Terminer ».",
      "Le trajet suivi reste sur le téléphone et s'efface à l'arrivée. Mika n'en sait que ce que permet déjà « Lui dire où je suis »."],
  },
  ailleurs: {
    nom: "Autre GPS", part: 1,
    vue: () => `<div class="ailleurs">${i("external")}<div>Ton appli de navigation s'ouvre<br>avec la destination déjà posée</div><small>Google Maps, Waze ou une autre : celle que tu utilises dans la voiture. La carte de Mika reste dans la barre du bas pour choisir l'arrêt d'après.</small></div>`,
    note: ["Tu y gagnes le trafic et les radars. La destination part alors chez Google ou Waze."],
  },
  coupe: {
    nom: "Sans serveur", part: 1,
    vue: () => fond("accueil") + panneau("Carte de Mika", "",
      `<div class="message">Le serveur de Mika ne répond pas. La carte déjà vue reste affichée ; la recherche et les voyages reviendront avec le réseau.</div>`,
      `<div class="actions"><button class="bouton fort" ${va("accueil")}>${i("refresh")}Réessayer</button></div>`) + outils,
    note: ["Dans la voiture, le téléphone est en 4G ou en 5G : ton serveur doit répondre hors de chez toi, en https.",
      "Même gabarit quand tu n'es pas connecté, avec « Connecte-toi d'abord sur ton téléphone »."],
  },
};

const TRANCHER = `<div><h2>À trancher</h2><ul>
<li><b>La voix</b> : celle du téléphone, allumée d'office, coupée d'un bouton. D'accord ?</li>
<li><b>« Démarrer »</b> lance le GPS de Mika, « Autre GPS » passe la main. Ou l'inverse ?</li>
<li><b>L'accueil</b> commence par le prochain arrêt, puis « Autour de moi ». Autre ordre ?</li></ul></div>`;

const GROUPES = [["Choisir", (x) => !x.gps && !x.part], ["Mode GPS", (x) => x.gps], ["À part", (x) => x.part]];

function dessiner() {
  const e = ECRANS[etat.ecran];
  const fine = (t) => t.replace(/ ([?!:;»])/g, "\u00a0$1").replace(/« /g, "«\u00a0");
  const v = document.getElementById("voiture");
  v.className = `voiture ${etat.theme}`;
  v.innerHTML = e.vue() + `<div class="rail"><span class="app"></span><span class="app moi">M</span><span class="app"></span><span class="app"></span><span class="heure">${e.heure || "12:12"}</span></div>`;
  document.querySelector(".ecrans").innerHTML = GROUPES.map(([titre, dans]) => `<div><span>${titre}</span>${Object.entries(ECRANS).filter(([, x]) => dans(x))
    .map(([id, x]) => `<button ${va(id)} ${id === etat.ecran ? 'aria-current="page"' : ""}>${x.nom}</button>`).join("")}</div>`).join("");
  document.getElementById("notes").innerHTML = `<div><h2>${e.nom}${e.pas ? ` · étape ${e.pas} sur les 5 qu'Android Auto permet d'enchaîner` : ""}</h2><ul>${e.note.map((n) => `<li>${fine(n)}</li>`).join("")}</ul></div>${fine(TRANCHER)}`;
  for (const b of document.querySelectorAll("[data-theme-choix]")) b.setAttribute("aria-pressed", b.dataset.themeChoix === etat.theme);
}
function lire() {
  const [ecran, ...reste] = location.hash.slice(1).split("/");
  if (reste.includes("nuit")) etat.theme = "nuit"; else if (reste.includes("jour")) etat.theme = "jour";
  etat.ecran = ECRANS[ecran] ? ecran : "accueil";
  dessiner();
}
const aller = (ecran) => { location.hash = `${ecran}/${etat.theme}`; };
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("button");
  if (!b) return;
  if (b.dataset.va) aller(b.dataset.va);
  if (b.dataset.themeChoix) { etat.theme = b.dataset.themeChoix; aller(etat.ecran); }
});
const ajuster = () => {
  const c = document.querySelector(".cadre"), v = document.getElementById("voiture");
  const k = Math.min(1, (c.clientWidth - 32) / 1280);
  v.style.transform = `scale(${k})`;
  c.style.height = `${720 * k + 32}px`;
};
addEventListener("hashchange", lire);
addEventListener("resize", ajuster);
lire();
ajuster();
