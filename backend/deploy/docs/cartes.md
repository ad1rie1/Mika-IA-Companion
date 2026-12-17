# Charger OpenStreetMap dans Mika

**Aucune clé d’API n’est nécessaire** pour afficher la carte et rechercher des lieux en local.
Le serveur prépare trois éléments que partagent le Web et Android.

| Besoin | Source | Fichier dans le dossier de données |
|---|---|---|
| Dessiner les rues et les bâtiments | Tuiles OpenStreetMap fournies par Protomaps | `cartes/france.pmtiles` |
| Afficher les noms et les icônes | Polices et symboles de Protomaps | `cartes/assets` |
| Trouver une ville, un restaurant ou un musée et lire sa fiche | Extrait OpenStreetMap de Geofabrik | `cartes/lieux.db` |

Les [événements DATAtourisme et les avis Google Places](cartes-tourisme-avis.md) sont indépendants.
Tu peux aussi [activer les adresses et les itinéraires](#adresses-et-itinéraires) séparément.

## Premier chargement

Choisis **une** des méthodes ci-dessous, puis [active la carte dans la console](#activer-et-vérifier-la-carte).
Prévois une connexion Internet pendant le chargement. Pour la France métropolitaine, réserve de la place
pour les tuiles, l’extrait de plusieurs Go, l’index et leurs remplaçants temporaires lors des mises à jour.
Si tu filtres les sorties HTTPS, autorise `build-metadata.protomaps.dev`, `build.protomaps.com` et
`raw.githubusercontent.com` pour le fond et ses polices, ainsi que `download.geofabrik.de` pour l’extrait.

### Serveur installé avec systemd

Le [guide de déploiement](../README.md) installe déjà l’option Python `cartes`, curl et les unités systemd.
Le [service de chargement](../mika-cartes.service) utilise le compte `mika` et le dossier `/var/lib/mika`.
Il prépare le fond et les polices, télécharge l’extrait France, construit l’index, puis synchronise
les départements DATAtourisme si tu les as configurés. Le premier passage peut être long.

```bash
sudo df -h /var/lib/mika
sudo install -d -o mika -g mika -m 0700 /var/lib/mika/cartes
sudo systemctl start --no-block mika-cartes.service
sudo journalctl -fu mika-cartes.service
```

Ferme le suivi avec Ctrl+C. Le service continue. Une fois le chargement terminé, contrôle les fichiers.
Le service poursuit l’indexation même si la récupération des tuiles ou des polices échoue.

```bash
sudo journalctl -u mika-cartes.service -n 40 --no-pager
sudo ls -lh /var/lib/mika/cartes/
sudo du -sh /var/lib/mika/cartes/assets/
```

Pour actualiser ensuite la France le 1er et le 15 du mois entre 4 h 15 et 4 h 45, heure du serveur,
active le [minuteur](../mika-cartes.timer). Il rattrape une exécution manquée au redémarrage.

```bash
sudo systemctl enable --now mika-cartes.timer
systemctl list-timers mika-cartes.timer
```

### Installation locale ou zone personnalisée

Après [l’installation locale](../../README.md), ouvre un terminal dans `backend/`. Ces commandes supposent
que Mika utilise le dossier par défaut `data/v2`. Si tu as changé `--data`, adapte aussi le chemin de
téléchargement. Les options `--depuis` de la commande `lieux` et `--sortie` prennent des chemins relatifs
au dossier de données.

```bash
.venv/bin/pip install -e ".[llm,memory,cartes]"
mkdir -p data/v2/cartes
df -h data/v2
.venv/bin/python -m mika --data data/v2 carte polices
```

**Essai sur Nantes** — Pour valider rapidement l’installation, limite le fond de carte à une ville.
Les limites sont dans l’ordre ouest, sud, est, nord. Le signe `=` permet de commencer par une longitude
négative. Ces deux commandes extraient le fond puis créent un index simplifié à partir des tuiles.

```bash
.venv/bin/python -m mika --data data/v2 carte extraire --zone=-1.66,47.16,-1.47,47.29 --zoom 15 \
  --sortie cartes/nantes.pmtiles
.venv/bin/python -m mika --data data/v2 carte lieux --depuis cartes/nantes.pmtiles --sortie cartes/nantes.db
```

Lors de l’essai du 17 décembre 2026, Mika a téléchargé 482 tuiles (16 Mo) et indexé 5 749 lieux.
Les chiffres varient selon la date de l’extrait. Cet index ne contient pas les horaires ni les détails
des fiches. Pour vérifier le résultat, [sélectionne les fichiers de Nantes](#activer-et-vérifier-la-carte).

**France métropolitaine** — Pour charger tout le fond de carte, lance la commande suivante.

```bash
.venv/bin/python -m mika --data data/v2 carte extraire --zone france --zoom 15
```

Pour obtenir les fiches détaillées de la France, télécharge [l’extrait de Geofabrik](https://download.geofabrik.de/europe/france.html)
et construis l’index. Garde le suffixe `.osm.pbf`. Tu peux aussi choisir un extrait régional et adapter le nom
du fichier dans les trois commandes. Pour actualiser les données en local, renouvelle le téléchargement et l’import.

```bash
curl -fSL --retry 3 -o data/v2/cartes/france-latest.osm.pbf.part \
  https://download.geofabrik.de/europe/france-latest.osm.pbf &&
mv data/v2/cartes/france-latest.osm.pbf.part data/v2/cartes/france-latest.osm.pbf &&
.venv/bin/python -m mika --data data/v2 carte lieux --depuis cartes/france-latest.osm.pbf
```

Vérifie que la dernière ligne indique `"ok": true` et un nombre de lieux non nul. L’index existant est
remplacé une fois le nouveau prêt. Sans `--depuis`, la commande cherche d’abord `cartes/france-latest.osm.pbf`,
puis `cartes/france.pmtiles` si l’extrait manque.

## Activer et vérifier la carte

1. Avec un compte opérateur, ouvre **Réglages › Tous les réglages › Carte et téléphone**.
2. Dans **Carte de sa position**, choisis **Un fichier PMTiles sur ce serveur** et indique
   `cartes/france.pmtiles` ou `cartes/nantes.pmtiles`. Garde `cartes/assets` pour les polices et icônes.
   Enregistre et vérifie la zone, la taille et les niveaux de zoom.
3. Dans **Lieux et adresses**, vérifie **Index des lieux** et choisis `cartes/lieux.db` ou
   `cartes/nantes.db`. Enregistre.
4. Dans l’écran **Carte**, recherche Nantes, zoome sur le centre et ouvre la fiche d’un lieu.
   Vérifie les rues, les noms et les résultats de recherche. Garde le crédit [© OpenStreetMap](https://www.openstreetmap.org/copyright) visible.

| Symptôme | À vérifier |
|---|---|
| Le plan dessiné persiste | Vérifie la zone, la source PMTiles et les droits de lecture du compte qui lance Mika. |
| Les rues apparaissent sans noms ni icônes | Relance `carte polices` avec le même dossier de données. Vérifie `cartes/assets/fonts` et `cartes/assets/sprites`. |
| La recherche ne trouve rien | Contrôle le chemin de l’index et le nombre de lieux importés. Les tuiles seules ne créent pas l’index. |
| Les fiches manquent de détails | Reconstruis l’index depuis un extrait Geofabrik. Chaque fiche dépend des informations saisies dans OpenStreetMap. |
| La carte manque après restauration | Relance le chargement. La sauvegarde exclut le dossier `cartes` sauf les compteurs `cartes/quotas.db`. |

### Utiliser un serveur de tuiles existant

Dans **Carte de sa position**, tu peux aussi choisir un serveur distant. Mika relaie les tuiles au client.
Pour une archive PMTiles, le serveur distant doit accepter les requêtes HTTP par plages (`Range`).
Pour une URL `{z}/{x}/{y}`, choisis des tuiles vectorielles au schéma Protomaps ou des images.
L’index des lieux reste à construire séparément.

### Construire l’index sur une autre machine

Si le serveur manque de mémoire, exécute l’import Geofabrik sur un autre PC puis transfère seulement l’index.
Remplace `compte@serveur.example.org` par ta destination SSH. Vérifie que le dossier du serveur existe
et qu’aucune mise à jour des cartes n’est en cours.

```bash
rsync -a data/v2/cartes/lieux.db compte@serveur.example.org:lieux.db.neuf
ssh -t compte@serveur.example.org 'sudo install -o mika -g mika -m 0600 lieux.db.neuf /var/lib/mika/cartes/lieux.db.neuf &&
  sudo mv /var/lib/mika/cartes/lieux.db.neuf /var/lib/mika/cartes/lieux.db && rm lieux.db.neuf'
```

## Adresses et itinéraires

Les deux services sont désactivés par défaut. Sous **Réglages › Carte et téléphone**, choisis ceux dont tu as besoin.

- Dans **Lieux et adresses**, sélectionne **La Géoplateforme de l’IGN** pour trouver un numéro et une rue.
  Mika lui transmet le texte de la recherche. Teste avec une adresse publique.
- Dans **Itinéraires**, choisis **Le Valhalla public de FOSSGIS** pour un essai ou configure ton propre serveur.
  Mika transmet les points du trajet. Le client FOSSGIS se limite à une demande par seconde pour toute
  l’instance et garde chaque trajet un jour. Teste avec deux lieux proches.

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
# Remplace la destination SSH par celle du serveur. Le fichier .pbf reste sur ce PC.
rsync -a --exclude '*.pbf' ~/valhalla/custom_files/ compte@serveur.example.org:valhalla-tuiles/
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
