# La carte de sa position (ADR 0193)

Téléphone › Position montre une vraie carte, dont les tuiles passent toujours par ce serveur : le navigateur ne joint
aucune adresse du dehors. Sans réglage, la position garde son plan dessiné. Pour une carte servie depuis la machine
(rien ne sort de la maison), on extrait une zone de la carte Protomaps de la planète (OpenStreetMap, refaite chaque
jour) — seule la zone se télécharge, puis ses polices et icônes :

```bash
df -h /var/lib/mika                                # la France jusqu'au zoom 15 : quelques Go
mika carte extraire --zone france --zoom 15        # → cartes/france.pmtiles
mika carte polices                                  # → cartes/assets (fonts/, sprites/v4/)
```

Serveur en marche, sans risque : l'archive neuve ne remplace l'ancienne qu'entière, et le serveur la rouvre de
lui-même. Une autre zone : `--zone ouest,sud,est,nord` (en degrés) et `--sortie cartes/<nom>.pmtiles` ; chaque zoom de
moins divise la taille par quatre environ. Puis, dans la console, Réglages › Carte et téléphone › Carte de sa
position : « Un fichier PMTiles sur ce serveur », `cartes/france.pmtiles` ; la page dit sa taille, ses zooms et sa
zone. Le serveur la refait de lui-même toutes les deux semaines, avec ses polices, l'index des lieux et les données
touristiques (`mika-cartes.timer`, ADR 0295 ; ci-dessous) ; tout de suite : `sudo systemctl start mika-cartes.service`.
`cartes/` n'entre dans aucune sauvegarde, sauf ses compteurs (`cartes/quotas.db`, ci-dessous).

Un serveur de carte à part (un `pmtiles serve`, une archive sur un stockage, un serveur `{z}/{x}/{y}` au schéma
Protomaps ou d'images) se règle au même endroit : ce serveur le joint seul, sans rien de la personne, et en relaie
les tuiles. Il doit servir l'archive par plages (`Range`) ; s'il ne répond pas, ou si l'archive change à la même
adresse, la carte le voit en une minute au plus (elle se rouvre, ou garde son plan dessiné).

## Les lieux, les adresses et les itinéraires de l'écran Carte (ADR 0194, 0244)

Les lieux (restaurants, campings, sommets, musées, villes et lieux-dits) se cherchent dans un index de la machine —
rien ne sort. Il se tire de l'extrait OpenStreetMap de Geofabrik, qui garde ce qu'en dit une fiche (cuisine, horaires,
téléphone, site, terrasse, végétarien, vegan, accessibilité, à emporter, étoiles…) : les filtres de l'écran et la
fiche d'un lieu en viennent. **Le serveur le fait lui-même** (pyosmium, l'extra `cartes`) : `mika-cartes.service`
télécharge l'extrait du jour (~5 Go, gardé sous `cartes/france-latest.osm.pbf`) et reconstruit l'index, le 1er et le 15
du mois (`mika-cartes.timer`, ADR 0295), après les tuiles et avant les données touristiques. Il tourne à côté de Mika,
borné (`MemoryMax`), au plus bas de la machine ; ce qu'il a fait se lit par `journalctl -u mika-cartes`. Pour le faire
tout de suite : `sudo systemctl start mika-cartes.service`.

Sur un serveur trop juste en mémoire, l'index se construit sur un PC, puis se copie seul sur le serveur :

```bash
# sur le PC, dans backend : un dossier de données à part, pour la carte seulement
.venv/bin/pip install -e ".[cartes]"                         # pyosmium
mkdir -p data/carte/cartes
curl -L -o data/carte/cartes/france-latest.osm.pbf \
  https://download.geofabrik.de/europe/france-latest.osm.pbf  # la métropole, ~4,8 Go, refait chaque nuit
../scripts/borne.sh .venv/bin/python -m mika --data data/carte carte lieux --depuis cartes/france-latest.osm.pbf
# puis sur le portable : à côté de l'ancien, qu'il remplace d'un seul coup
rsync -a data/carte/cartes/lieux.db mika-portable:lieux.db.neuf
ssh -t mika-portable 'sudo install -o mika -g mika -m 0644 lieux.db.neuf /var/lib/mika/cartes/lieux.db.neuf \
  && sudo mv /var/lib/mika/cartes/lieux.db.neuf /var/lib/mika/cartes/lieux.db && rm lieux.db.neuf'
```

Serveur en marche, sans risque : l'index neuf ne remplace l'ancien qu'entier, et le serveur le lit à la recherche
suivante (celles en cours finissent sur l'ancien). Sans
`--depuis`, la commande prend `cartes/france-latest.osm.pbf` s'il est là, sinon `cartes/france.pmtiles` ; une autre
région de Geofabrik se construit de même (`--depuis cartes/<nom>.osm.pbf`, `--sortie cartes/<nom>.db`). La mémoire ne
dépend presque pas de la taille de l'extrait : seule la position des nœuds utiles se garde, par tranches
d'identifiants. Mesuré le 2026-11-17 sur le PC, sur l'extrait Nord-Pas-de-Calais (241 Mo, 24,5 millions de nœuds) :
35 725 lieux en 13 s, 1,05 Go de mémoire au plus (dont 280 Mo pour charger la commande), un index de 12 Mo, 98,8 % des
horaires compris. La France (vingt fois plus de données) n'est pas encore mesurée : compter quelques minutes, la même
mémoire, un index de quelques centaines de Mo. La fin de la sortie dit combien de lieux par catégorie, combien sans
nom, sans position (hors de l'extrait) ou comptés deux fois.

Sans extrait, l'index se tire encore des tuiles de l'archive (`mika carte lieux --depuis cartes/france.pmtiles`, à
refaire après chaque `mika carte extraire`) : sans détails — ni horaires, ni filtres, ni fiche. Mesuré sur la France
(2026-11-05, 1,84 million de tuiles au zoom 15) : 2 978 370 lieux en 2 min 10 s, 467 Mo de mémoire au plus, un index
de 522 Mo. Un tel index reste lisible jusqu'à ce qu'on le refasse depuis l'extrait.

Puis, dans la console, Réglages › Carte et téléphone :

- **Lieux et adresses** : l'index (`cartes/lieux.db` par défaut) et les adresses — « La Géoplateforme de l'IGN »
  (la Base Adresse Nationale) : ce serveur ne lui envoie que le texte cherché, jamais la position de la personne.
- **Itinéraires** : « Le Valhalla public de FOSSGIS » (celui d'openstreetmap.org : ses conditions demandent au plus
  une demande par seconde, pour tout ce serveur, et il ne garantit pas de répondre ; chaque trajet est gardé un
  jour), ou « Un Valhalla à toi » (ci-dessous). Vers lui ne partent que les points du trajet.

Par défaut, ni adresses ni itinéraires : rien ne sort sans ce choix. Sans index ou sans itinéraires, l'écran Carte
le dit.

## Un Valhalla à toi, sur le portable

Le serveur de FOSSGIS suffit pour un usage personnel ; un Valhalla à soi n'a ni sa limite ni ses pannes. Ses tuiles
se construisent **sur le PC** (pour la France, plusieurs Go de mémoire et une heure ou plus), puis se copient : le
portable ne fait que les servir. Avec Podman et l'image officielle (`ghcr.io/valhalla/valhalla-scripted`), sur le
fichier France de Geofabrik :

```bash
# sur le PC : construire (le fichier .osm.pbf se télécharge dans le dossier, ~4,5 Go)
mkdir -p ~/valhalla/custom_files
podman run --rm --name valhalla-construit --memory 12g \
  -v ~/valhalla/custom_files:/custom_files:Z,U \
  -e tile_urls=https://download.geofabrik.de/europe/france-latest.osm.pbf \
  -e serve_tiles=False -e build_elevation=False -e server_threads=4 \
  ghcr.io/valhalla/valhalla-scripted:latest
ls -lah ~/valhalla/custom_files     # valhalla_tiles.tar, valhalla.json, .file_hashes.txt, les bases admin et fuseaux
# puis copier sur le portable, sans le .pbf
rsync -a --exclude '*.pbf' ~/valhalla/custom_files/ mika-portable:valhalla-tuiles/
# « :U » donne le dossier à l'utilisateur du conteneur : pour l'effacer, podman unshare rm -rf ~/valhalla
```

Sur le portable, le dossier en place, puis le service (une unité Quadlet de Podman,
`/etc/containers/systemd/valhalla.container`), qui sert sur la seule boucle locale :

```bash
sudo install -d -m 0755 /var/lib/valhalla
sudo rsync -a ~/valhalla-tuiles/ /var/lib/valhalla/custom_files/
sudo podman pull ghcr.io/valhalla/valhalla-scripted:latest
```

```ini
[Unit]
Description=Valhalla, les itinéraires de l'écran Carte (ADR 0194)
After=network-online.target

[Container]
Image=ghcr.io/valhalla/valhalla-scripted:latest
ContainerName=valhalla
PublishPort=127.0.0.1:8002:8002
Volume=/var/lib/valhalla/custom_files:/custom_files:Z,U
# les tuiles construites sur le PC, sans rien reconstruire ici
Environment=use_tiles_ignore_pbf=True
Environment=force_rebuild=False
Environment=serve_tiles=True
Environment=server_threads=2

[Service]
Restart=on-failure
# le portable a peu de mémoire libre : les tuiles sont lues dans le fichier, au besoin
MemoryMax=2G

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl start valhalla
curl -s http://127.0.0.1:8002/status                # sa version : il répond
```

Puis, dans la console, Réglages › Carte et téléphone › Itinéraires : « Un Valhalla à toi », `http://127.0.0.1:8002`,
et son débit (10 demandes par seconde par défaut). Pour le mettre à jour : reconstruire sur le PC de temps en temps, recopier,
`sudo systemctl restart valhalla`.
