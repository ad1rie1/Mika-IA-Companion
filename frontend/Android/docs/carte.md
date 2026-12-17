# L'écran Carte : lieux, événements, itinéraires et voyages

Une rubrique du tiroir, quatre onglets sous la barre du haut (Explorer · Événements · Itinéraire · Voyages) qui se
remplacent sans s'empiler. Ce que Mika a cherché, proposé ou ajouté se voit en rose. La carte est celle que sert ce
serveur, et lui seul ; sans elle, un plan dessiné, dont la note dit pourquoi : `docs/carte-maplibre.md`.

Pour préparer le serveur, commence par [charger OpenStreetMap](../../../backend/deploy/docs/cartes.md).
Les [événements DATAtourisme](../../../backend/deploy/docs/cartes-tourisme-avis.md#datatourisme) et
les [avis Google Places](../../../backend/deploy/docs/cartes-tourisme-avis.md#google-places) ont chacun
leur clé et leurs conditions d’utilisation. Les clés restent sur le serveur.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/carte/` : `CarteScreen.kt` (les onglets), `CarteStore.kt` (ce que les onglets partagent : la position, les regards, les voyages lus), un onglet et son modèle par fichier (`ExplorerTab.kt`, `EventsTab.kt`, `ItineraryTab.kt`, `TripsTab.kt`), `PlaceFicheScreen.kt`, `EventFicheScreen.kt`, `TripScreen.kt` et `TripViewModel.kt`, `CartePhotos.kt` |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/carte/` : `CarteApi`, `TripsApi`, les règles pures (`FicheRules`, `EventRules`, `RouteRules`, `TripRules`, `TripRequests`), `GpxDownloads` |
| Les routes | `Route.Carte(tab, look, to)`, `Route.PlaceFiche`, `Route.EventFiche`, `Route.Trip` |
| Protocole | `backend/docs/protocole-moi/carte.md` (§ 10) et ses sous-fiches (`lieux.md`, `fiches.md`, `voyages.md`, `fond.md`) |
| Le web | `frontend/Web/docs/carte.md` |
| Maquette | `maquette/ecrans/carte-avis.js` (les fiches et les événements), `maquette/ecrans/carte.js` |
| Décisions | 0193, 0194, 0195, 0196, 0235, 0256, 0259 |

## Les règles à ne pas casser

- **Chaque source est nommée là où elle parle**, avec son auteur et sa licence : OpenStreetMap (l'index de ce
  serveur), Google Maps (la note et les avis, un cache de ce serveur), les offices de tourisme (DATAtourisme, Licence
  Ouverte).
- **Ce qui sort du serveur est borné par compte** (429, en mots, à l'endroit qui l'a reçu). Une adresse ne se demande
  que si le texte en a l'air, après une pause de frappe, une fois par texte ; le trajet se calcule quand tous ses
  points sont choisis, et pas deux fois le même ; « Sur la route » ne se recherche que si le trajet a changé, jamais
  pour un panneau fermé.
- **Ce qui n'est pas branché répond 503** (l'index, les adresses) : l'endroit qui en a besoin dit le message du
  serveur, le reste marche.
- **Une photo ne vient que de ce serveur** : son adresse se refait depuis sa référence (`p:<hash>`), jamais depuis le
  `path` d'une réponse ; son chargeur (Coil, `CartePhotos`) passe par `MapHttp`. Elle ne se demande que quand elle
  paraît (la première relève d'une photo de Google coûte un appel compté).
- **Une photo se garde le temps que dit le serveur** (`max-age`) : Coil 3 ne lit pas `Cache-Control`, d'où
  `MaxAgeCacheStrategy` ; la clé du cache mémoire change chaque heure (`photoMemoryKey`). Le cache disque se vide à la
  déconnexion.
- **Les gestes sur un voyage se font l'un après l'autre** (`GestureQueue`, `TripViewModel`), montrés avant que le
  serveur les dise ; un refus (409 compris) annule ceux qui attendaient, et le voyage relu fait foi. Chaque ajout a sa
  clé d'envoi ; un arrêt lâché à sa place n'envoie rien ; glisser retrouve la ligne par sa clé.
- **Le voyage se relit après le dernier geste fini** : une lecture partie avant est suivie d'une autre (`TripReads`) ;
  une relecture en panne après des gestes aboutis garde ce qu'ils ont posé.
- **Ses choix ne deviennent pas les tiens** : son trajet se pose tel qu'elle l'a gardé et ne se recalcule qu'au
  premier changement ; un trajet que tu commences reprend tes réglages.
- **Les liens du dehors** (Google Maps, un auteur, un site, OpenStreetMap, l'office) s'ouvrent dans le navigateur, en
  http ou https seulement ; « Appeler » ouvre le composeur, jamais un appel lancé.

## Explorer et la fiche d'un lieu (ADR 0259)

- La carte prend l'écran, la recherche flotte dessus : « Autour de moi » (ta dernière position, envoyée avec
  `here=1` : le serveur précharge les notes de ta case, la liste se relit une fois un peu plus tard), sinon « Dans
  cette zone » ; un point de la carte n'est jamais `here`. Les résultats montent dans une feuille.
- Les filtres et l'ordre sont jugés par le serveur ; d'où viennent les notes se dit (`ratingsLine`). Une vignette
  n'est une photo que si l'on sait son auteur (`listThumb`).
- Un lieu touché ouvre **sa fiche** par-dessus (`Route.PlaceFiche`, `PlaceFicheViewModel`) ; une adresse, ou un point
  sans fiche, se choisit à la place de la liste : Itinéraire, Au voyage, En parler (une phrase dans le champ du chat).
- La fiche : la bande du plan et des photos (la visionneuse en plein écran), le bloc Google Maps et « Actualiser »
  (ce qui n'a pas pu se relire se dit ; sa ligne de la liste se refait, `CarteStore.refreshed`), les infos
  d'OpenStreetMap, l'office de tourisme, les événements tout près. Elle se relit au retour après un moment.
- **Au voyage** : une feuille de tes voyages ; un toucher ajoute le lieu à la fin du dernier jour, « Nouveau
  voyage… » le prend pour premier arrêt.

## Événements et regards

- Événements (ADR 0259) : quand en puces, quoi dans la feuille, la liste par jour en jours de Paris, quel que soit le
  fuseau du téléphone ; ce que la base sait de la zone, tel quel. La fiche (`Route.EventFiche`) : « Au voyage » le
  pose au jour du voyage où il tombe.
- **Ce que Mika a cherché ou montré** (un regard, `Route.Carte(tab, look = "<seq>")`, qu'ouvrent les miniatures du
  chat) : ses lieux en rose à la place des résultats, son tracé, « Ouvrir dans Itinéraire » ; ses événements dans
  Événements ; ouverts dans Explorer, ils y partent en remplaçant la route (`regardTab`). Un lieu des données
  touristiques (`t:<uuid>`) garde son identifiant entier. Oublié (404), l'écran le dit et revient au fond.

## Itinéraire et Voyages (ADR 0195)

- Itinéraire : ses points (un lieu, une adresse, « Ma position »), le mode et ce qu'il évite. Un point retapé rend le
  trajet montré passé : ni tracé, ni voyage, ni GPX avant de le choisir. **En faire un voyage** (une clé par
  intention ; fini ailleurs, un toast « Voyage créé » avec Ouvrir, rien n'emmène tout seul), le GPX fait sur le
  téléphone (dans Téléchargements/Mika), **À Mika**.
- Voyages : tes voyages en cartes, leur miniature (`docs/carte-maplibre.md`), « Nouveau voyage » en bouton flottant.
- **Un voyage** (`Route.Trip`) : la carte en haut (ses tronçons quand le trajet se calcule, d'ici là ses arrêts reliés
  en pointillés, jamais le trajet d'avant), puis l'éditeur jour par jour. Chaque arrêt a sa poignée : la glisser d'un
  jour à l'autre, ou la toucher pour « Monter / Descendre d'une place », aussi en actions d'accessibilité.
- Sa barre, une fois lu : ✦ « Demander à Mika », ⋮ « Optimiser l'ordre », le GPX du serveur (demandé après les gestes
  en cours), « Le voyage… », « Sur la route », « Supprimer le voyage » (confirmé).

## Ce qui diffère du web et de la maquette

- Comme le web pour la recherche, les fiches, l'itinéraire et l'éditeur : `frontend/Web/docs/carte.md`. Le GPX d'un
  itinéraire est fait sur le téléphone et rangé dans Téléchargements/Mika.
- Pas de boutons de zoom comme sur le web (on pince), ni de bouton « Distance » (l'index classe déjà).
- Comme le web, Google Maps remplace Tripadvisor de la maquette (ADR 0256) ; ici la puce « € » devient le menu des
  cuisines, et le tri par note est l'ordre de la liste.
- Ni « Partager » ni « Agenda » d'un événement ; ce que Mika pense d'un lieu ne s'écrit pas sur sa fiche (aucune route
  ne le rend : on lui demande).
- « Sur la route » est un panneau en tête de l'éditeur plutôt qu'une feuille (ses épingles restent visibles) ; la
  carte d'un voyage de la liste dit ses jours et ses arrêts, pas ses kilomètres ; la date d'un voyage est un départ,
  pas un intervalle.
