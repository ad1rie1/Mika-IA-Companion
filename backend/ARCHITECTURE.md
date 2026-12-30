# Architecture de Mika

Mika est une psyché à **journal d'événements** : tout ce qui lui arrive (un message, une décision, une pensée, un rêve)
s'ajoute au journal, et l'état de chaque faculté s'en déduit par des fonctions pures. On peut donc rejouer sa vie,
l'expliquer et la simuler.

Cette page est la **carte** du moteur : elle se lit en entier. Le détail de chaque sujet est dans sa **fiche**, sous
`docs/moteur/` : n'ouvrir que celle du sujet qu'on touche. Le pourquoi est dans `docs/decisions/` (les « ADR » cités
par numéro, leur index : `docs/decisions.md`).

## Couches

```
app                  composition et processus : serveur, CLI, port d'entrée, console dessinée, /api/moi ;
                     app/domains : un dossier par domaine
inspector | sim      la console, le simulateur
runtime              le Mind générique : ajouts, épisodes, voies, arbitre, ordonnanceur, effets, projections, santé
faculties | plugins | adapters
contracts            le contrat public de chaque propriétaire, ses fonctions pures, le port d'entrée : rien qui agit
ports                ce que le cœur demande au dehors, les portes du transport web, les bases du cœur
vocab                types de valeur partagés par au moins trois propriétaires, ou lus sans nommer le leur
kernel               machinerie générique, sans un mot du domaine
```

- `contracts` : ce que les autres lisent d'un propriétaire (ses événements publics, ses clés de faits, ses codes de
  raison, les fonctions pures que ses lecteurs partagent), et les événements qu'il y déclare sans les rendre publics.
  Le port d'entrée y vit aussi (`contracts/entry.py::MindPort`, implémenté par `app/mindport.py`).
- `ports` : ce que les adaptateurs implémentent (le magasin, les modèles, le courrier, la Forge…) ; les portes que le
  transport web appelle et qu'`app` implémente (`ports/gate.py`, ADR 0213) ; les bases du cœur et leurs entités les
  plus partagées. Un port déclare dans son Protocol ce qu'on lui demande (ADR 0222).
- `vocab` : ce que le runtime, un port, un adaptateur ou le cadre doit lire sans nommer un propriétaire. Le runtime ne
  lit d'autre contrat que le sien (`contracts/runtime.py`).

**Ce qui fait échouer un changement.** `lint-imports` (configuré dans `pyproject.toml`) :

- une couche n'importe que celles du dessous, et deux voisines d'une même couche ne s'importent pas ;
- une faculté n'importe ni une autre faculté ni un plugin, et l'inverse non plus : la liste d'indépendance les nomme un
  à un, et `test_composition` la compare aux dossiers (tout dossier neuf de `faculties/` ou de `plugins/` s'y inscrit) ;
- les adaptateurs n'importent ni facultés, ni plugins, ni runtime ; facultés et plugins n'importent ni adaptateurs ni
  runtime ;
- ni le runtime ni l'inspecteur n'importent une faculté ou un plugin ; le runtime n'importe aucun adaptateur (la
  composition les lui donne par ses ports) ; l'inspecteur n'importe pas le simulateur.

Ce que les imports ne voient pas : l'inspecteur lit cinq facultés par leur contrat (`identity`, `self_`, `memory`,
`expression`, `transcript`) ; le runtime nomme `forge_write` et `start_project` (`runtime/tool_offer.py::means`).

`ruff` :

- pas d'import dans une fonction (`PLC0415`) ;
- pas de `except Exception` aveugle (`BLE001`) hors de `runtime/boundary.py`, des adaptateurs et du simulateur ;
  ailleurs, `# noqa: BLE001` et sa raison sur la ligne ;
- ni l'heure, ni le hasard, ni un identifiant lus directement (`TID251`) hors des adaptateurs, du simulateur, de
  `plugins/web/server.py` (ADR 0066) et des deux modules d'`app` que nomme `pyproject.toml` ; ailleurs dans `app`,
  `# noqa: TID251` et sa raison. Le temps vient de `kernel.clock`, le hasard d'un tirage dérivé de l'événement, les
  identifiants de l'`IdGen` injecté.

Les autres gardes (`tests/architecture/`) : `docs/moteur/gardes.md`.

## Le noyau en bref

- **Le journal.** `Mind.append` est le seul point d'écriture. Une charge utile porte des observations et des tirages,
  jamais un état recalculé : rejouer le journal redonne l'état vivant (`docs/moteur/noyau.md`).
- **Les tranches.** Une par faculté, réduite par des fonctions pures et totales ; les facultés ne se lisent que par
  des faits déclarés.
- **Les textes.** Tout texte gardé est un `Content` qui déclare ses `subjects=` : l'oubli l'atteint partout
  (`docs/moteur/persistance.md`).
- **Les épisodes.** Une réponse, une initiative, un pas de travail : admis par l'arbitre, composés, écrits sous garde.
  Un épisode supplanté ne livre rien ; une rafale de messages n'a qu'une réponse.
- **L'arbitre.** Des preuves en log-odds, des modulations, des vetos, un déclenchement de Poisson : c'est lui qui
  décide qu'elle parle d'elle-même ; un plugin ne lui fait jamais dire un texte.
- **Le prompt.** Des sections déclarées, dans un seul ordre (`READING`) ; ce qui vient d'ailleurs est cité
  (`docs/moteur/prompt.md`).
- **Les outils.** Une seule boucle, une seule porte qui les offre, sous les droits (`docs/moteur/droits.md`).
- **Les effets.** Ce qui sort de la machine est une capacité, partie après le commit, sur accord s'il le faut.
- **Les modèles.** Routés par rôle ; jamais de repli d'un fournisseur sur un autre (`docs/moteur/modeles.md`).
- **Sa voix.** Toutes ses phrases sont dans `persona/voix.yaml`, et son nom vient de sa persona
  (`docs/moteur/voix.md`).
- **La composition.** `app/composition.py` nomme les facultés, les plugins, les politiques d'épisode ; le cadre
  d'`app` ne nomme aucun domaine (`docs/moteur/app.md`, `docs/moteur/ecrire-un-domaine.md`).

## Le moteur, sujet par sujet

| Sujet | Ce que c'est | Fiche |
|---|---|---|
| Le noyau | Le journal, les tranches, l'arbitre, les épisodes, les voies, le temps, les effets, les gestes | `docs/moteur/noyau.md` |
| Le prompt et les outils | Le composeur, l'ordre de lecture, ce qui est cité, la boucle et l'offre d'outils | `docs/moteur/prompt.md` |
| Les modèles | La passerelle LLM (rôles, créneaux, délais, budget, fournisseurs) et celle des images | `docs/moteur/modeles.md` |
| La persistance | Les bases (SQLite, MariaDB), les migrations, les projections, la sauvegarde, l'oubli | `docs/moteur/persistance.md` |
| Le démarrage | L'ordre du démarrage, le dossier de données, les variables d'environnement | `docs/moteur/demarrage.md` |
| Le chat | Le transport web : comptes, sessions, `/ws`, portes à clé, notifications du téléphone | `docs/moteur/chat.md` |
| L'API par personne | `/api/moi`, côté moteur : qui demande, à qui est quoi, les gestes, le direct | `docs/moteur/api-moi.md` |
| La carte | Tuiles, lieux, adresses, itinéraires, données touristiques, avis, le limiteur des services | `docs/moteur/carte.md` |
| La cage | Bubblewrap pour l'atelier, l'établi, la Forge et les serveurs MCP ; Internet seulement | `docs/moteur/cage.md` |
| Le bastion SSH | Les routes, le client SSH, la clé d'hôte, le masque, les commandes sensibles, l'enregistreur, la base `bastion`, le terminal web et le direct | `docs/moteur/bastion.md` |
| Les relais | « Mika relaie », un programme posé sur un autre réseau : la route `relais:<n>`, les pings et les scans, son protocole | `docs/moteur/relais.md` |
| Le navigateur | L'extension du Chrome d'une personne : sa porte, sa clé, la main à distance, son protocole | `docs/moteur/navigateur.md` |
| La console | `/admin/` : ce que déclarent les facultés, les pages dessinées, les réglages, la console en MCP | `docs/moteur/console.md` |
| Les droits | Qui peut quoi : un moteur de lignes, deux portes, un plafond ; les tableaux des canaux | `docs/moteur/droits.md`, `docs/moteur/canaux.md` |
| Sa voix | `persona/voix.yaml`, ses clés, ce qui reste en dur exprès | `docs/moteur/voix.md` |
| Santé, genèse, simulateur | `/health`, une vie importée (le jumeau), le simulateur et la sonde | `docs/moteur/sante-genese-simulateur.md` |
| Le paquet `app` | La composition et le processus, module par module ; ce qu'un domaine y met | `docs/moteur/app.md` |

## Les facultés

Dix-sept facultés, composées dans cet ordre (`app/composition.py::faculties()`) : `presence`, `identity`,
`transcript`, `memory`, `body`, `affect`, `needs`, `others`, `attention`, `self`, `expression`, `social`, `agency`,
`goals`, `projects`, `shares`, `attachments`. Neuf dérivent leurs paramètres du tempérament (`derive=`) : `body`,
`affect`, `needs`, `others`, `attention`, `self`, `social`, `agency`, `goals`. `affect` et `agency`
n'émettent aucun événement. `projects` a une fiche d'entrée et une fiche par sous-sujet.

### Être là, savoir à qui l'on parle

| Faculté | Ce qu'elle fait | Fiche |
|---|---|---|
| `presence` | Les connexions vivantes, qui est en train d'écrire (volatile) | `docs/moteur/facultes/presence.md` |
| `identity` | Qui est qui : celles qui lui parlent (adresses, preuves, liaisons) et celles qu'elle connaît seulement (alias de sa mémoire) ; noms présumés ; la divulgation ; l'oubli d'une inconnue | `docs/moteur/facultes/identity.md` |
| `transcript` | Le fil et ses résumés ; l'avis de l'opératrice, les fils de travail du mode pro, l'effort de réflexion | `docs/moteur/facultes/transcript.md` |

### Sa mémoire

| Faculté | Ce qu'elle fait | Fiche |
|---|---|---|
| `memory` | Souvenirs, croyances et témoins, vie des autres, ressenti, promesses, lectures relues la nuit ; une seule porte, les secrets, ce qui dérive suit ses sources | `docs/moteur/facultes/memory.md` |

### Son corps et ses besoins

| Faculté | Ce qu'elle fait | Fiche |
|---|---|---|
| `body` | Rythme circadien et sommeil ; qui la réveille la nuit, qui attend son réveil | `docs/moteur/facultes/body.md` |
| `needs` | Compagnie, s'exprimer, apprendre ; le vide, les retrouvailles | `docs/moteur/facultes/needs.md` |

### Sa vie intérieure

| Faculté | Ce qu'elle fait | Fiche |
|---|---|---|
| `affect` | Humeur, fond de la journée, posture envers chacun, causes dites, visage montré | `docs/moteur/facultes/affect.md` |
| `attention` | Signaux remarqués, pensées, attentes par personne, ce qu'elle voit venir, jalousie | `docs/moteur/facultes/attention.md` |
| `others` | Ce que le modèle lit des gens (`[EN_FACE]`), leurs heures, l'inquiétude, les motifs de leur écrire | `docs/moteur/facultes/others.md` |
| `self` | Persona, matrice de tempérament, caractère écrit par le modèle, estime, récit, intérêts, journal et rêves | `docs/moteur/facultes/self.md` |
| `expression` | Balises retirées du texte, style, redites, seconde passe, murmure, livraison | `docs/moteur/facultes/expression.md` |

### Ses liens et ce qu'elle entreprend

[De l'envie à l'action](docs/moteur/autonomie.md) suit une aspiration, une lecture et un projet
jusqu'à ce que Mika en retient ou en raconte.

| Faculté | Ce qu'elle fait | Fiche |
|---|---|---|
| `social` | Proximité, cercle, profils, réciprocité ; le lien dit dans le prompt | `docs/moteur/facultes/social.md` |
| `agency` | Quand elle prend la parole : budget, vetos, ne pas harceler, motifs déclarés | `docs/moteur/facultes/agency.md` |
| `goals` | Rappels, explorations, rêveries, réflexions ; « fini » exige une preuve | `docs/moteur/facultes/goals.md` |
| `projects` | Ses projets : cadrage, atelier git, accès, liens entre projets, tickets, jalons, pull requests, issues, relecture, le fil pro dans un projet | `docs/moteur/facultes/projects.md` |
| `shares` | Les fichiers qu'elle envoie, en privé ; les octets hors du journal | `docs/moteur/facultes/shares.md` |
| `attachments` | Ce qu'on lui envoie : gardé, lu de près, relié à ce qu'elle sait | `docs/moteur/facultes/attachments.md` |

## Les plugins

Même forme que les facultés, confiance restreinte : des signaux, des preuves, des sections en zone volatile où ce
qui vient du dehors est cité (ADR 0022, gardé par `test_composition`). Un plugin ne lui fait jamais dire un texte :
il peut proposer une initiative due, que l'arbitre juge comme les autres et qu'elle compose elle-même. Leur monde
vit hors du journal, sauf `location`, `phone` et `trips`, qui y sont en contenus. Dix-neuf sont composés, dans cet
ordre (`app/composition.py`) :

| Plugin | Ce qu'il apporte | Fiche |
|---|---|---|
| `email` | Des boîtes IMAP/SMTP, chacune à quelqu'un : relever (IDLE), trier, lire, ranger, préparer, envoyer | `docs/moteur/plugins/email.md` |
| `rss` | Ses flux, en arrière-plan ; un titre qui touche une amie la fait penser à elle | `docs/moteur/plugins/rss.md` |
| `camera` | Ce qu'elle voit de la pièce, `camera_look`, `/ws/camera` (opérateurs) | `docs/moteur/plugins/camera.md` |
| `forge` | Ses apps, écrites et lancées sous bubblewrap, leur base, leurs outils sous les accès du projet, leurs écrans pour les personnes (le kit, ADR 0322) | `docs/moteur/plugins/forge.md` |
| `sensors` | `POST /api/perceptions` : les signaux des appareils | `docs/moteur/plugins/sensors.md` |
| `imaging` | Elle dessine, en tête-à-tête, sous un plancher légal | `docs/moteur/plugins/imaging.md` |
| `mcp` | Les outils des serveurs MCP, approuvés un par un, leurs lignes d'accès, l'appel sur accord | `docs/moteur/plugins/mcp.md` |
| `web` | Plugin système : son propre serveur MCP pour chercher et lire des pages (un PDF se garde comme une pièce reçue) | `docs/moteur/plugins/web.md` |
| `wakeup` | Les réveils par API et les webhooks : un texte cité, un travail, un compte rendu | `docs/moteur/plugins/wakeup.md` |
| `teams` | Les conversations Teams de chaque compte, par l'extension : trier, préparer, envoyer | `docs/moteur/plugins/teams.md` |
| `location` | Où est la personne, d'après son téléphone, regardé seulement à sa demande | `docs/moteur/plugins/location.md` |
| `phone` | Les messages WhatsApp, Messenger et SMS du téléphone ; répondre à sa place | `docs/moteur/plugins/phone.md` |
| `trips` | Les voyages d'une personne ; lieux, trajets et cartes qu'elle cherche ou montre | `docs/moteur/plugins/trips.md` |
| `contacts` | L'annuaire de tous ceux qu'elle connaît, ses portraits, le juge des rapprochements | `docs/moteur/plugins/contacts.md` |
| `agenda` | Les agendas (système, Google, Microsoft, CalDAV, iCal) : droits, écrire, rappels, invitations | `docs/moteur/plugins/agenda.md` |
| `vault` | Le coffre de mots de passe : ce qu'elle en connaît, faire passer une entrée ou un code 2FA, ranger un mot de passe généré, les accords — sans jamais voir une valeur | `docs/moteur/plugins/vault.md` |
| `bastion` | Les machines de chacun : les connaître à son niveau, y lancer une commande, lire ou écrire un fichier, rebondir sur une session ouverte, proposer des procédures, pinger et scanner par un relais — sur l'accord du propriétaire, sans jamais voir un secret | `docs/moteur/plugins/bastion.md` |
| `bench` | Son établi : un dossier en cage par personne où elle pose une pièce reçue (un mail, le chat) et l'ouvre elle-même ; le réseau sur la carte de la personne | `docs/moteur/plugins/bench.md` |
| `browser` | Des pages ouvertes, lues et remplies sur accord dans le Chrome de la personne, avec ses connexions, sur les sites qu'elle a permis | `docs/moteur/plugins/browser.md` |

Les tableaux de ses canaux (par où arrive une demande, ce qu'il laisse passer, comment ça part de tes comptes) ne
sont pas un plugin : `docs/moteur/canaux.md`.

## Écrire, vérifier, lancer

| Pour | Fiche |
|---|---|
| Écrire ou ajouter une faculté ou un plugin : ses décorateurs, les sept points que les gardes exigent | `docs/moteur/ecrire-une-faculte.md` |
| Ajouter un domaine : son dossier dans `app/domains/`, sa fiche, ses parts | `docs/moteur/ecrire-un-domaine.md` |
| Ce que garde chaque test d'architecture | `docs/moteur/gardes.md` |
| Les commandes, et toutes les sous-commandes de `mika` | `docs/moteur/commandes.md` |
| Mesurer le vrai modèle : les bancs (`tools/`) et la sonde | `docs/moteur/bancs.md` |

## Invariants

- Rejouer le journal redonne l'état vivant ; instantané + queue = rejeu complet ; une archive restaurée rejoue au
  même état.
- Même graine → même journal, quel que soit `PYTHONHASHSEED`.
- Aucun épisode supplanté n'est livré ; aucun effet ne part avant son commit.
- Tout texte gardé dit qui il concerne : l'oubli l'atteint.

## Glossaire

tranche = *slice* · bail = *lease* · supplanté = *superseded* · divulgation = *disclosure* · posture = *stance* ·
adresse (dans la console : moyen de communication) = *handle* · revendication = *claim* · liaison = *binding* ·
proximité = *closeness* · salon = *room* · but = *goal* · pas = *step* · projet = *project* · objectif = *objective* ·
exécution = *run* · atelier = *workshop* · capacité = *capability* · fichiers envoyés = *shares* (la faculté) ·
partage = *share* (une ressource prêtée à une personne : une boîte, un compte Teams, un service) ·
citation = *untrusted section* · pensée = *thought* · souvenir = *episode memory* · croyance = *belief* ·
murmure = *murmur* · vue = *inspection view* · seconde passe = *polish* · autrice = *author*
