# La carte : les données touristiques et les avis

## Les données touristiques et les événements (DATAtourisme, ADR 0245)

Les fiches des offices de tourisme (musées, sites, restaurants, hébergements) et leurs événements à venir (concerts,
spectacles, expositions, marchés…) viennent de l'API de DATAtourisme, gardées dans `cartes/tourisme.db` : un cache
**par cases** (une dizaine de kilomètres), où l'écran Carte cherche sans que rien ne sorte. Seule une case part vers
DATAtourisme, jamais la position d'une personne. Il faut une clé personnelle de leur API (www.datatourisme.fr,
« Utiliser les données »). Elle se colle dans la console, **Réglages › Carte et téléphone › Données touristiques
(DATAtourisme)** : chiffrée, jamais réaffichée, jamais écrite au journal. À défaut, le serveur prend la variable
`MIKA_DATATOURISME_API_KEY` de son environnement (`/etc/mika/mika.env`) ; la page dit laquelle sert, jamais sa
valeur. On y règle aussi les bornes des demandes (900 par heure et 8 par seconde par défaut ; leur API en permet 1 000
et une dizaine), la réserve gardée à ce qu'une personne ouvre (20 %), la taille d'une case, combien de temps on garde
ses lieux (7 jours) et ses événements (1 jour), et jusqu'où voir les événements.

Avec une clé, rien d'autre à faire :

- **Chaque soir** (22:00 par défaut, **Réglages › Carte et téléphone › Réchauffage des caches**), le serveur relit les
  cases autour de la dernière position que le téléphone de chacun a donnée (s'il l'a permis) et des points fixes qu'on y
  ajoute (« Lille », « 45.90, 6.13 ») : les événements d'abord, puis les lieux, les cases les plus vieilles d'abord, sur
  ce qui reste du quota — la réserve gardée. « Réchauffer maintenant » lance un passage. La page dit le dernier, les
  cases rafraîchies, le budget consommé et restant, le prochain.
- **En direct** : une case jamais vue qu'une personne ouvre (les événements autour d'elle, la fiche d'un lieu) se lit
  tout de suite, quelques pages, si le quota le permet ; sinon l'écran montre ce qu'on a, et dit pourquoi.

Les compteurs des demandes sont dans `cartes/quotas.db` : un redémarrage ne les oublie pas.

**En option**, des départements copiés en entier (le réglage « Départements tenus en entier » ; « France » : tous),
une fois par semaine et ce qui y change chaque nuit. Toute la France, c'est environ 6 000 demandes, **plus de six
heures** au rythme permis : la première se fait mieux **sur le PC**, puis la base se copie (une synchronisation à la
fois : un verrou, `cartes/tourisme.lock`) :

```bash
# sur le PC, dans backend : le dossier de la carte (il n'a pas besoin d'être celui d'un Mika)
read -rs MIKA_DATATOURISME_API_KEY && export MIKA_DATATOURISME_API_KEY   # tapée, jamais sur la ligne de commande
BORNE_TEMPS=9h ../scripts/borne.sh .venv/bin/python -m mika --data data/carte carte tourisme --zones 59,62 \
  > tourisme.log 2>&1
tail -1 tourisme.log      # {"ok": true, "lieux": …, "événements": …, "demandes": …}
# interrompue (Ctrl-C, une erreur, la borne) : la même commande reprend là où elle s'est arrêtée
# puis sur le portable, serveur arrêté le temps de la copie
rsync -a data/carte/cartes/tourisme.db mika-portable:tourisme.db.neuf
ssh -t mika-portable 'sudo systemctl stop mika \
  && sudo install -o mika -g mika -m 0644 tourisme.db.neuf /var/lib/mika/cartes/tourisme.db \
  && sudo rm -f /var/lib/mika/cartes/tourisme.db-journal && rm tourisme.db.neuf && sudo systemctl start mika'
```

Puis, dans la console, les mêmes départements dans « Départements tenus en entier » : le serveur prend la suite
(chaque nuit, et une complète par semaine). Si `data/carte/cartes/lieux.db` est là, la commande rapproche aussi chaque
fiche de son lieu d'OpenStreetMap ; sinon, le portable le fait de lui-même, avec son index. `--complete` pour tout
refaire, `--horizon 60` pour les événements des 60 prochains jours. `cartes/tourisme.db` n'entre dans aucune
sauvegarde : la base se relit.

## Les avis (Google Places, ADR 0256)

Les notes, le nombre d'avis, le prix, les horaires, les avis en français, le résumé et les photos des restaurants, de
ce qui est à voir et des hébergements viennent de l'**API officielle Places (New)** de Google — rien d'autre n'est lu
de Google —, gardés dans `cartes/avis.db` : un cache **par cases** (3 km par défaut), où l'écran Carte lit sans que
rien ne sorte. Vers Google ne part que le cercle qui couvre une case (son centre et son rayon), jamais la position
d'une personne. Ses conditions ne permettent de garder que l'identifiant d'un lieu (et ses coordonnées trente jours) :
l'opérateur a choisi de garder ce cache sept jours et de le faire lire par Mika, sous sa responsabilité (ADR 0256) ; la
mention « Google Maps », le lien vers la page du lieu, le nom et le lien de l'auteur de chaque avis et de chaque photo
restent toujours avec.

**La clé.** Dans [Google Cloud](https://console.cloud.google.com/) : un projet, **un compte de facturation** lié (Google
le demande, même pour ne rien payer), l'API **Places API (New)** activée, puis une clé (« API et services ›
Identifiants »). Le même projet peut porter le client OAuth des agendas (« Les agendas Google et Outlook », plus bas). **Restreins-la** : « Restrictions relatives aux API » → *Places API (New)* seule ; et, si l'adresse
du portable est fixe, « Restrictions relatives aux applications » → *Adresses IP* (son IPv6). Elle se pose :

- **sur le portable** : dans la console, **Réglages › Carte et téléphone › Avis (Google)** (chiffrée, jamais
  réaffichée, jamais écrite au journal), ou dans `/etc/mika/mika.env` (`MIKA_GOOGLE_PLACES_API_KEY=…`, droits 0600,
  puis `sudo systemctl restart mika`) — la console passe en premier, et sa page dit laquelle sert, jamais sa valeur ;
- **en local** : dans `backend/.env` (`MIKA_GOOGLE_PLACES_API_KEY=…`, droits 0600, ignoré par git) : la commande
  `mika` lit le `.env` du dossier où on la lance, sans jamais écraser une variable déjà posée (`MIKA_ENV_FILE` en
  nomme un autre ; vide, aucun). Ne le copie pas dans `/opt/mika/backend` : il y serait lu aussi. **Une clé à
  part**, d'un autre projet Google (ou, à défaut, des plafonds bas dans la console de chaque dossier local, 50 par
  SKU) : les plafonds ci-dessous comptent par dossier de données (`cartes/quotas.db`), et Google par compte de
  facturation — la même clé dans `backend/.env` et sur le portable, c'est un seul quota offert chez Google, que
  chaque dossier local (`data/v2`, la démo, une sonde) croit avoir à lui seul.

**Ce que ça coûte.** Google facture **chaque appel**, au niveau des champs qu'il demande (prix et quotas vérifiés le
2026-11-20) :

| Appel | SKU | Offerts chaque mois | Puis |
|---|---|---|---|
| une recherche pour une liste (vingt lieux au plus) | Nearby Search Enterprise | 1 000 | 35 $ les 1 000 |
| la fiche d'un lieu, avec ses avis | Place Details Enterprise + Atmosphere | 1 000 | 25 $ les 1 000 |
| une photo, la première fois qu'on la montre | Place Details Photos | 1 000 | 7 $ les 1 000 |

Une case coûte, par sorte, une recherche (un cercle qui la couvre), ou cinq quand elle est dense (ce cercle rend vingt
lieux : ses quatre quarts sont redemandés) ; un réchauffage autour d'une personne (neuf cases, trois sortes), de 27 à
135 recherches, une fois par semaine. La fiche d'un lieu jamais vu coûte une recherche (le chercher tout près de lui)
et une fiche ; relue, une fiche. Le mois de Google commence le 1er à minuit, **heure du Pacifique** (9 h à Paris).
D'où, réglés sur la même page et relus à chaque appel :

- **un plafond par mois et par SKU**, par défaut **le quota offert** (1 000 recherches, 1 000 fiches, 1 000 photos) :
  sans rien toucher, rien n'est facturé **tant que cette clé ne sert qu'à ce serveur** (ces comptes sont ceux de son
  dossier de données) ; chaque appel compte dès qu'il part, même en erreur ;
- 5 appels par seconde, 500 sur 24 heures glissantes (tous niveaux : un garde-fou) ;
- la réserve gardée au direct (20 %) : le réchauffage et le préchargement ne prennent que le reste ;
- la durée du cache (7 jours) : d'ici là, rien ne repart ; la taille d'une case et son découpage.

Avec une clé, rien d'autre à faire : **chaque soir** (Réchauffage des caches), les restaurants autour de la dernière
position de chacun et des points fixes, puis ce qui est à voir, puis les hébergements, les cases les plus vieilles
d'abord, puis la fiche des lieux ouverts depuis un mois ; **en direct**, la fiche d'un lieu lit ce qui lui manque, et
« Actualiser » la relit (vingt qui partent par 24 heures pour tout le serveur ; un refus qui ne fait rien partir, le
mois de Google atteint, ne compte pas). Les compteurs sont dans `cartes/quotas.db` (un redémarrage ne les oublie pas) :
seul fichier de `cartes/` que prend la sauvegarde ; restaurés là où il n'y en a pas (une machine neuve), ceux du
dossier restent sur une restauration sur place. La page dit les appels du mois de chaque SKU, ce qui serait facturé
au-delà des quotas offerts, ce que tient le cache, la dernière erreur.
