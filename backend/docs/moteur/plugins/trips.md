# Le plugin `trips` : les voyages et la carte

Les voyages qu'une personne prépare dans l'écran Carte, et ce qu'elle cherche ou montre sur la carte pour elle, en
conversation, quand on le lui demande.

| | |
|---|---|
| Plugin | `plugins/trips/` (`actions.py` : les gestes de la personne ; `tools.py` : les siens) |
| Port | `ports/maps.py` (le port `maps`) |
| Adaptateur | `adapters/maps/` (tuiles, lieux, itinéraires, données touristiques, avis) |
| Domaine | `app/domains/maps/` (réglages, API par personne, console, `mika carte`) |
| Protocole | `docs/protocole-moi.md` (§ 10) |
| Décisions | 0193, 0194, 0195, 0196, 0204, 0229, 0259 |

## Les règles à ne pas casser

- **Un voyage est à la personne qui l'a créé.** Chaque action vérifie qu'il est à qui agit ; un geste sur un voyage
  relu porte sa garde (`trips.stamp`). Le seul passe-droit : `trips.supprimer` par un opérateur, depuis la fiche de
  la personne (ADR 0204).
- **Il vit au journal** (`trips.created`, `trips.stop_added`…), ses textes en contenus, la personne pour sujet ;
  l'identifiant d'un voyage ou d'un arrêt est le `seq` de sa création. Oublier la personne efface ses voyages et ses
  regards.
- **Ce qu'elle ajoute porte `by` = elle** (`contracts.trips.BY_HER`) : rose dans l'écran, retirable d'un geste.
- **Le fond de carte vient du serveur seul** (ADR 0229) : jamais une adresse du dehors donnée au navigateur.
- **Un regard ne garde que le lieu ou l'événement**, jamais le texte d'un avis ; tout texte du dehors arrive inerte.

## Ses outils (ADR 0259)

- En tête-à-tête avec une personne qui a un compte, `REPLY` seulement, jamais en salon : `places_search`,
  `place_read`, `events_search`, `route_plan`, `trip_suggest`… (par le port `maps`, offerts s'il est là),
  `trip_list`, `trip_create`, `trip_edit`, `map_show`.
- Un point est un lieu qu'elle a trouvé, sous chaque forme que ses outils montrent (« l123 », « t:… », son objet
  d'OpenStreetMap « n456 », une adresse « a:1 », un événement situé « e:… ») et seulement tant qu'un de ses regards
  le garde ; ou « ici » (`location.fix`, `docs/moteur/plugins/location.md`), des coordonnées, un nom.
- Chaque recherche s'écrit (`trips.looked`), chaque carte montrée aussi (`trips.shown`) ; son message en emporte la
  note, une carte miniature dans le fil.
