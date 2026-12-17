# L'écran Carte : lieux, événements, itinéraires et voyages

Chercher un lieu ou une adresse et ouvrir sa fiche, voir ce qui se passe autour, calculer un itinéraire, préparer un
voyage jour par jour, à deux : ce que Mika a cherché, proposé ou ajouté se voit en rose. Sur la carte du serveur, ou
sur son plan dessiné quand elle ne se dessine pas (`docs/map.md`).

Pour préparer le serveur, commence par [charger OpenStreetMap](../../../backend/deploy/docs/cartes.md).
Les [événements DATAtourisme](../../../backend/deploy/docs/cartes-tourisme-avis.md#datatourisme) et
les [avis Google Places](../../../backend/deploy/docs/cartes-tourisme-avis.md#google-places) ont chacun
leur clé et leurs conditions d’utilisation. Les clés restent sur le serveur.

| | |
|---|---|
| Code | `src/screens/carte/` : `index.ts` (le cadre : les onglets, les lectures communes, la carte gardée et son cadrage, les photos) ; un contrôleur par onglet, `explorer.ts`, `events.ts`, `itinerary.ts`, `trip.ts` ; `view.ts`, `fiche.ts`, `sources.ts`, `format.ts` (purs) ; `requests.ts` (sans DOM) |
| API | `src/api/carte.ts` |
| Protocole | `backend/docs/protocole-moi/carte.md` (§ 10) et ses sous-fiches (`fond.md`, `lieux.md`, `fiches.md`, `voyages.md`) |
| Maquette | `maquette/ecrans/carte.js` ; les fiches et les événements : `frontend/Android/maquette/ecrans/carte-avis.js` (Google Maps à la place de Tripadvisor) |
| Décisions | 0194, 0195, 0196, 0244, 0245, 0259, 0269, 0308, 0337 |

## Les règles à ne pas casser

- **Un contrôleur par onglet** : il porte son état et ses gestes, et reçoit du cadre ce qu'il lui faut (`CarteFrame`
  et son hôte), jamais l'état d'un autre onglet.
- **Ce qui sort du serveur est borné par compte** (429, dit à l'endroit qui l'a reçu) ; l'écran le ménage
  (`requests.ts`). Une adresse ne se demande que si le texte en a l'air (`asksAddress` : un numéro, une sorte de
  voie en tête, un texte que l'index ne connaît pas ; jamais une ville qu'il a trouvée), après une pause de la saisie,
  une fois par texte (`AddressBook`) ; le trajet d'un voyage se garde pour ses arrêts et se relit après le dernier geste
  (`TripRoutes`) ; « Sur la route » ne se recherche que si le trajet a changé.
- **Ce qui n'est pas branché répond 503** (l'index des lieux, les adresses, les itinéraires) : l'endroit qui en a
  besoin dit le message du serveur, et le reste marche.
- **Les gestes sur un voyage se font l'un après l'autre** (`GestureQueue`), montrés avant que le serveur les dise ;
  chaque ajout a sa clé d'envoi, un arrêt lâché à sa place n'envoie rien. Après des gestes aboutis, une relecture en
  panne garde ce qu'ils ont posé ; après un refus, le dernier voyage lu fait foi.
- **Ses choix ne deviennent pas les tiens** : son trajet se montre tel qu'elle l'a gardé et ne se recalcule qu'au
  premier changement ; tes choix ne viennent que de tes gestes (`own`).
- **Une photo ne se charge que quand elle paraît** (`photos.ts`) : la première relève d'une photo de Google coûte un
  appel compté. Une photo dont on ne sait pas l'auteur n'a pas de vignette (ADR 0269).
- **La carte ne bouge que quand on lui montre quelque chose** (ADR 0337) : ni une recherche, ni une catégorie, ni un
  filtre, ni un autre onglet ne la recadrent. Un lieu touché (la liste, une épingle, une adresse, la tuile « Plan »)
  la centre sur lui (`focusOn`, `placeFocus`) ; ce qu'on ouvre (un voyage, un trajet, un regard de Mika, un lieu venu
  d'ailleurs) la cadre (`fitNext`).
- **Chaque source est nommée là où elle parle**, avec son auteur et sa licence (`sources.ts`) : OpenStreetMap
  (l'index de ce serveur), l'office de tourisme (DATAtourisme), Google Maps (le cache des notes et des avis).

## Explorer et la fiche d'un lieu (`explorer.ts`, `fiche.ts`, ADR 0244, 0259)

- Chercher dans l'index des lieux du serveur (rien ne sort) : un nom, une catégorie, « Autour de moi » ou « Dans
  cette zone », et une adresse (Géoplateforme, relayée : seul le texte part). Les filtres et l'ordre ; chaque ligne
  dit la note, le prix, la cuisine, ouvert ou fermé. La commune que le texte nomme vient en tête, où qu'elle soit (le
  serveur la range ainsi) ; la légende dit jusqu'où la recherche est allée sans elle.
- « Autour de moi » (`near=ici`) : la dernière position de ton téléphone, que le serveur connaît ; il précharge les
  notes de ta case, et la liste se relit une fois un peu plus tard. Une position oubliée (409) : la zone de la carte
  prend le relais.
- La fiche (`#carte/explorer/lieu-<id>`), à la place de la liste : les photos, le bloc Google Maps (la note, les avis,
  la date du cache, « Actualiser »), les infos d'OpenStreetMap (« Corriger sur OpenStreetMap »), ce qu'en dit l'office
  de tourisme, les événements tout près ; « Itinéraire jusqu'ici », « Ajouter au voyage », « En parler à Mika ».
- Ce qu'elle a cherché ou montré s'ouvre ici (`#carte/explorer/regard-<n>`, `#carte/itineraire/regard-<n>`), ses
  lieux en rose ; oublié (404), l'écran le dit.

## Événements (`events.ts`, ADR 0245)

- Quand (des jours de Paris, quel que soit le fuseau du navigateur), quoi, un texte, autour de moi ou dans la zone ; la
  liste groupée par jour (`agenda.ts`), la couverture de la zone.
- La fiche (`#carte/evenements/e:<uuid>`) : son lieu ouvre sa fiche ; « Ajouter au voyage » le pose au jour du voyage
  où il tombe. Ce que Mika a trouvé est en rose (`#carte/evenements/regard-<n>`).

## Itinéraire et Voyages (`itinerary.ts`, `trip.ts`, ADR 0195)

- Itinéraire : ses points (un lieu, une adresse, « Ma position »), le mode et ce qu'il évite, les consignes, un GPX
  fait dans le navigateur, « En faire un voyage », « Envoyer à Mika ». Un point retapé rend le trajet montré passé.
- Voyages : la liste, « Nouveau voyage », l'éditeur jour par jour (glisser un arrêt, ou ses flèches au clavier :
  `drag.ts`) ; ses arrêts en rose, retirables comme les tiens ; « Noter » un arrêt en place ; « Sur la route », des
  lieux le long du trajet ajoutés au bon jour, en épingles secondaires qui ne recadrent pas la carte.
- Dans la barre de titre, une fois le voyage lu : « Optimiser l'ordre », le GPX du serveur, « Demander à Mika ».
- Le direct : `trips` relit tes voyages et le voyage ouvert, sauf pendant tes gestes sur lui (leur relecture suit).

## La carte de l'écran

- Elle se cadre sur ce qu'on ouvre, une fois ; ce que Mika avait cherché, s'il ne se lit pas, la ramène sur le fond.
  Un lieu touché : elle glisse jusqu'à lui s'il est en vue, y vole sinon ; une ville se montre en entier, un lieu ou
  une adresse à l'échelle de sa rue, sans dézoomer si l'on était plus près (`MapView.focus`).
- La main reste sur le contrôle qu'on touchait d'un dessin à l'autre ; un arrêt déplacé au clavier se dit à un
  lecteur d'écran.
