# Configurer les données touristiques et les avis de la carte

Ces deux services sont facultatifs. Le moteur de Mika fait les demandes depuis le serveur.
Le [fond de carte et l’index OpenStreetMap](cartes.md) se règlent séparément.

| Pour obtenir… | Clé à demander | Où la coller dans **Réglages › Carte et téléphone** |
|---|---|---|
| Les lieux et les événements des offices de tourisme | [DATAtourisme](#datatourisme) | **Données touristiques (DATAtourisme)** |
| Les notes, avis et photos de lieux, si ton contrat l’autorise | [Google Places](#google-places) | **Avis (Google)** |

**Pour une installation en France, commence avec DATAtourisme et laisse Google Places sans clé.**
Les conditions européennes de Google posent un problème pour l’affichage des avis avec la carte et leur
conservation par Mika. Lis les [limites de l’intégration](#google-places) avant d’activer cette option.
Tu peux utiliser [Google Agenda](google.md) et les [notifications Android](telephone.md) sans Places.

## DATAtourisme

### Demander la clé

1. Ouvre [Utiliser les données](https://www.datatourisme.fr/utiliser-les-donnees/) et descends jusqu’à
   **Recevoir votre clé API**. La demande est gratuite. Le compte de la plateforme Diffuseur est indépendant.
2. Saisis ton nom, ton prénom et une adresse e-mail que tu consultes. Choisis ton profil et le type d’usage.
   Indique ta structure si le formulaire la demande. Pour un usage personnel, tu peux préciser que Mika
   affiche les lieux touristiques et les événements à proximité.
3. Lis les conditions, accepte-les si elles te conviennent et clique sur **Envoyer**.
   Si le formulaire reste bloqué, active JavaScript pour la vérification antispam.
4. Une fois la clé reçue, conserve-la dans ton gestionnaire de secrets. Si elle tarde, vérifie les courriers
   indésirables, puis contacte le [support DATAtourisme](https://support.datatourisme.fr/).

### Activer et vérifier dans Mika

1. Avec un compte opérateur, ouvre **Réglages › Carte et téléphone › Données touristiques (DATAtourisme)**
   (`/admin/reglages/tourisme`). Colle la clé seule dans **Clé d’API** et clique sur **Enregistrer**.
   Laisse **Départements tenus en entier** vide pour ce premier essai.
2. Vérifie que la ligne **Clé** indique **réglée ici**. Cela confirme l’enregistrement.
   Il faut encore réussir une demande auprès du fournisseur.
3. Ouvre **Réchauffage des caches** (`/admin/reglages/rechauffage`). Dans **Points fixes**, ajoute
   une ligne de coordonnées, par exemple `47.2184, -1.5536` pour Nantes. Les coordonnées fonctionnent
   même sans index des villes. Pour limiter le test aux points fixes, décoche **Autour des personnes**.
4. Enregistre, puis clique sur **Réchauffer maintenant**. Ce bouton lance les sources configurées,
   y compris Google si sa clé est renseignée et son réchauffage activé. Recharge la page et regarde
   **Dernier passage**. Dans **Données touristiques**, vérifie **Demandes**, **Base**, **Cache** et
   l’éventuelle **Dernière erreur**.
5. Sur le Web, cadre la ville dans **Carte › Événements**, choisis **Dans cette zone** et élargis les dates.
   Vérifie la source et la date d’une fiche. Tu peux ensuite retirer le point de test et rétablir tes réglages.

Mika utilise [l’API v1](https://api.datatourisme.fr/v1/docs) sur `api.datatourisme.fr` et transmet la clé
dans l’en-tête `X-API-Key`. Une demande concerne une zone géographique ou un département, des filtres et
des dates. Le moteur garde les fiches dans `cartes/tourisme.db` sous le dossier de données.
Conserve l’auteur et la date de mise à jour des données, ainsi que les crédits et les droits des photos
lors d’une réutilisation. Voir la [FAQ de DATAtourisme](https://www.datatourisme.fr/faq/).

### Ajuster les volumes

| Réglage initial | Effet |
|---|---|
| 900 demandes par heure glissante, 8 par seconde | Marge sous les limites annoncées de 1 000 par heure et environ 10 par seconde en continu. |
| 20 % de réserve | 180 demandes par heure restent disponibles pour les consultations directes. |
| Cases de 10 km de côté | Mika interroge la zone de la position et conserve les résultats pour les prochaines consultations. |
| Lieux de 7 jours, événements de 1 jour, horizon de 90 jours | Le serveur rafraîchit plus souvent les événements et limite les dates qu’il recherche. |
| Réchauffage à 22 h, heure de Paris | Le serveur traite les événements puis les lieux autour des points fixes et, si autorisé, des dernières positions connues depuis moins de 30 jours. |

Le soir, les cases les plus anciennes passent en premier. En journée, ouvrir une fiche ou chercher des
événements peut déclencher une première lecture de la zone. La réserve et les quotas limitent ces demandes.
Le moteur conserve les compteurs dans `cartes/quotas.db` après redémarrage.

### Copier des départements entiers, en option

Pour des consultations régulières hors des zones habituelles, indique les départements voulus dans
**Départements tenus en entier**, par exemple `59,62` ou `85`. Enregistre puis clique sur
**Synchroniser maintenant** pour lancer la copie. Ce bouton agit sur les départements.
Pour tester une ville, utilise **Réchauffer maintenant** dans l’autre onglet.

Le serveur reprend une copie interrompue, relit les changements chaque nuit à 4 h, heure de Paris par défaut,
et refait une copie complète chaque semaine. Le choix `France` peut nécessiter plusieurs milliers de demandes
et de nombreuses heures. Commence par un département et surveille **Dernière synchronisation**.
Le verrou `cartes/tourisme.lock` empêche deux synchronisations simultanées dans un même dossier.

Tu peux aussi préparer la base sur un autre PC. Depuis `backend/`, dans Bash, utilise un dossier de données
distinct. L’exemple limite l’exécution à neuf heures avec le script du dépôt sur Linux avec systemd.

```bash
(
  set -e
  read -r -s -p "Clé DATAtourisme : " MIKA_DATATOURISME_API_KEY
  printf '\n'
  export MIKA_DATATOURISME_API_KEY
  BORNE_TEMPS=9h ../scripts/borne.sh .venv/bin/python -m mika --data data/carte carte tourisme --zones 59,62 \
    > tourisme.log 2>&1
)
tail -n 1 tourisme.log
```

Vérifie que la dernière ligne contient `"ok": true` et les totaux de lieux, d’événements et de demandes.
Pour reprendre après une interruption, relance la même commande. Utilise `--complete` pour demander une
nouvelle lecture complète ou `--horizon 60` pour limiter les événements aux 60 prochains jours.
Les appels effectués depuis un autre PC avec la même clé partagent le quota du fournisseur.

Pour transférer la base, adapte l’hôte SSH et le [dossier du service](../README.md) à ton installation.

```bash
rsync -a data/carte/cartes/tourisme.db compte@serveur.example.org:tourisme.db.neuf
```

Sur le serveur, attends la fin de toute tâche `mika-cartes.service`, puis arrête `mika.service`.
Conserve une copie de la base précédente avec ses éventuels fichiers de journal SQLite.
Installe la nouvelle base sous `/var/lib/mika/cartes/tourisme.db` avec le propriétaire `mika:mika`
et les droits `0600`, puis relance `mika.service`. Renseigne aussi la clé et les mêmes départements dans
la console du serveur pour les mises à jour. L’index `cartes/lieux.db`, s’il est disponible, permet
à Mika de rapprocher les fiches des lieux OpenStreetMap sur le PC ou sur le serveur.

## Google Places

### Vérifier les conditions avant activation

Mika associe les avis et les photos aux lieux de sa carte OpenStreetMap. Son lecteur utilise les services web
Places API (New) et garde des données dans `cartes/avis.db`. Le délai de sept jours par défaut fixe le moment
où il peut les relire. Des fiches plus anciennes peuvent donc rester en base. Le serveur conserve aussi des
images. Voir la [décision 0256](../../docs/decisions/0256.md).

Pour un compte de facturation de l’Espace économique européen, dont la France, les
[conditions spécifiques EEE, section 15](https://cloud.google.com/terms/maps-platform/eea/maps-service-terms?hl=fr)
restreignent l’association de ces contenus à une carte. Les exceptions concernent les coordonnées,
l’identifiant du lieu et un composant distinct, Places UI Kit, que Mika n’utilise pas.
Les [règles de stockage et d’attribution](https://developers.google.com/maps/documentation/places/web-service/policies?hl=fr)
limitent aussi la mise en cache. Conserver les identifiants de lieu et, dans les limites prévues, les coordonnées
pendant 30 jours ne donne pas le droit de conserver les avis pendant sept jours.
Préserve aussi la mention Google Maps, le lien du lieu et les crédits des auteurs des avis et des photos.

**Laisse cette option désactivée tant que ton contrat et l’intégration ne permettent pas ces usages.**
Si l’instance a déjà servi, retirer la clé coupe les nouvelles demandes d’API mais laisse le cache accessible.
Vérifie aussi les données déjà présentes avant de publier le site. Les étapes suivantes décrivent le réglage
technique pour une installation autorisée.

### Créer et restreindre la clé dans Google Cloud

1. Ouvre [Google Cloud](https://console.cloud.google.com/), sélectionne ou crée le projet du serveur et
   associe-lui un compte de facturation. Une clé de démonstration exclut notamment les avis et les photos.
2. Dans **API et services › Bibliothèque**, recherche **Places API (New)**, ouvre sa fiche et clique sur
   **Activer**. Vérifie que le sélecteur de projet affiche toujours le bon projet.
3. Ouvre **Google Maps Platform › Clés et identifiants › Créer des identifiants › Clé API**.
   Donne-lui un nom qui identifie ce serveur. Dans les restrictions d’API, sélectionne uniquement
   **Places API (New)**. Crée la clé et conserve sa valeur dans ton gestionnaire de secrets.
4. Ouvre la clé et, sous **Restrictions relatives aux applications**, choisis **Adresses IP**.
   Autorise l’IPv4 ou l’IPv6 publique de sortie que Google voit pour le serveur, puis enregistre.
   En cas de NAT, utilise l’adresse publique de la passerelle. Si elle change, prévois une sortie stable
   ou actualise la restriction. Les restrictions de navigateur et d’application Android ne conviennent
   pas aux appels du serveur.
5. Dans Google Cloud, vérifie les quotas des méthodes utilisées et configure une alerte de budget.
   Une alerte t’avertit sans interrompre automatiquement les appels.

Consulte [la procédure Google](https://developers.google.com/maps/documentation/places/web-service/get-api-key?hl=fr),
[la protection des clés](https://developers.google.com/maps/api-security-best-practices)
et [la maîtrise des coûts](https://developers.google.com/maps/billing-and-pricing/manage-costs).

### Activer et vérifier les avis

1. Dans **Réglages › Carte et téléphone › Avis (Google)** (`/admin/reglages/avis`), fixe d’abord tes trois
   plafonds mensuels. Pour un essai limité, tu peux choisir 10 recherches, 5 fiches et 0 photo.
   Dans les réglages avancés, décoche **Précharger autour de la position** et **Réchauffer chaque soir**.
   Enregistre ces limites avant de fournir la clé.
2. Colle la clé seule dans **Clé d’API**, enregistre et vérifie que **Clé** indique **réglée ici**.
   Le moteur la transmet à `places.googleapis.com` dans l’en-tête `X-Goog-Api-Key`.
3. Dans **Carte**, ouvre la fiche d’un restaurant encore absent du cache des avis. Une simple liste
   lit le cache existant. Une fiche peut déclencher une recherche près du lieu puis la lecture de ses avis.
4. Recharge **Avis (Google)**. Vérifie les compteurs de recherches et de fiches, **Cache** et
   **Dernière erreur**. Une recherche peut réussir sans trouver de correspondance. Compare aussi la
   consommation avec Google Cloud. Réajuste les plafonds après l’essai si nécessaire.

### Comprendre la consommation

Le [barème général de Google](https://developers.google.com/maps/billing-and-pricing/pricing) consulté le
17 décembre 2026 donne les montants suivants en dollars américains, au premier palier payant.
Les champs demandés par le moteur déterminent la catégorie facturée, appelée SKU.

| Appel | SKU | Franchise mensuelle | Prix des 1 000 appels suivants |
|---|---|---:|---:|
| Recherche autour d’un lieu ou d’une zone | Nearby Search Enterprise | 1 000 | 35 $ |
| Fiche avec avis | Place Details Enterprise + Atmosphere | 1 000 | 25 $ |
| Chargement d’une photo | Place Details Photos | 1 000 | 7 $ |

Mika fixe initialement chaque plafond à 1 000 appels par mois. La valeur `0` bloque la catégorie concernée.
Le serveur compte chaque appel dès son départ, y compris les erreurs. Il limite aussi le total à 5 appels par
seconde et 500 sur 24 heures glissantes, dont 20 % réservés aux consultations directes. Le compteur mensuel
repart le premier jour du mois à minuit, heure du Pacifique.

**La ligne « Facturé ce mois » est une estimation locale.** Chaque dossier de données possède ses compteurs.
Google regroupe les projets du même compte de facturation. Des clés distinctes pour le développement et
la production facilitent le suivi, mais ne doublent pas les franchises. Répartis les plafonds entre les
installations et vérifie le relevé Google Cloud.

Par défaut, une case de 3 km coûte une recherche par catégorie. Si Google renvoie le maximum de 20 lieux,
Mika demande les quatre quarts de la case. Neuf cases neuves et trois catégories peuvent donc coûter
de 27 à 135 recherches. Le réchauffage traite les restaurants, les lieux à voir, les hébergements puis les
fiches consultées au cours du dernier mois. Pour une recherche autour d’une personne, Mika transmet
à Google le centre et le rayon des zones. Pour retrouver un lieu et ouvrir sa fiche, le moteur peut
transmettre les coordonnées du lieu, son identifiant Google et une référence de photo.

**Actualiser** sur une fiche respecte un délai de dix minutes par source et un plafond partagé de
20 actualisations sur 24 heures pour le serveur. Seules comptent les actualisations qui déclenchent un appel.
Les compteurs de `cartes/quotas.db` persistent au redémarrage. La sauvegarde Mika conserve ce fichier,
mais exclut `cartes/tourisme.db` et `cartes/avis.db`.

## Utiliser les variables du serveur

Pour chaque service, tu peux remplacer la saisie dans la console par une variable d’environnement.
Ajoute seulement les lignes nécessaires, en remplaçant les valeurs d’exemple.

```ini
MIKA_DATATOURISME_API_KEY=REMPLACER_PAR_LA_CLE_DATATOURISME
MIKA_GOOGLE_PLACES_API_KEY=REMPLACER_PAR_LA_CLE_PLACES
```

- **Installation locale** — Lance Mika depuis `backend/` avec les variables dans `backend/.env`
  (droits `0600`). La commande lit le fichier du répertoire courant. `MIKA_ENV_FILE` permet d’en choisir
  un autre et une valeur vide désactive cette lecture. Une variable déjà définie conserve sa valeur.
- **Service systemd** — Modifie `/etc/mika/mika.env` avec `sudoedit`, réserve le fichier à root
  (`sudo chmod 600 /etc/mika/mika.env`), puis lance `sudo systemctl restart mika.service`.
  Garde le fichier local hors du répertoire de déploiement.

Une clé enregistrée dans Mika est chiffrée et prioritaire. Laisser le champ vide conserve la valeur précédente.
Coche **effacer** puis enregistre pour reprendre la variable d’environnement. Vérifie la source indiquée à
la ligne **Clé**. Pour arrêter les appels, retire aussi la variable et redémarre le processus qui la lisait.
La ligne doit indiquer **aucune**. Garde les clés hors de Git, des variables `VITE_*` et de l’application Android.

## Dépannage

| Symptôme | Vérification |
|---|---|
| La console indique « aucune » | Vérifie la rubrique, le dossier de lancement, le fichier lu et le redémarrage du service après modification de l’environnement. |
| Clé refusée ou erreur 401 | Colle uniquement la valeur de la clé du bon service, sans nom de variable, en-tête ou guillemets. Vérifie si une ancienne clé de la console est prioritaire. |
| DATAtourisme ne récupère rien | Vérifie le nombre de points dans **Dernier passage**. Remplace la ville par ses coordonnées si l’index local manque. Une case encore fraîche peut déjà être en cache. |
| « Aucun département » | Pour une seule ville, utilise **Réchauffer maintenant**. Pour une copie départementale, enregistre les codes avant de lancer **Synchroniser maintenant**. |
| Google renvoie 403 | Vérifie le projet, la facturation, l’activation de Places API (New), l’API autorisée sur la clé et les adresses publiques de sortie. |
| Erreur 429 ou plafond atteint | Consulte les compteurs et l’heure de reprise. Attends avant de relancer. Vérifie les autres usages de la clé et du compte de facturation. |
| Aucun avis ou aucune photo | Essaie un restaurant connu. Vérifie les plafonds mensuels et la présence d’une fiche correspondante. Une photo nécessite son propre budget d’appels. |
