# La console : Décisions, épisodes, paroles

Pourquoi elle parle ou se tait : la destination Décisions, puis les pages qui expliquent un moment — un épisode, un
événement, une parole.

| | |
|---|---|
| Adresses | `/admin/decisions/<onglet>` ; `/admin/episode/<corrélation>`, `/admin/evenement/<n>`, `/admin/parole/<n>` ; `POST /admin/rejouer` |
| Dessin | `app/handmade/tabs/decisions.py` sur `inspector/pages/decisions.py` ; un épisode `inspector/pages/episode_drawn.py`, `inspector/pages/episode_overview.py` ; une parole `inspector/pages/why.py` ; leurs gabarits sous `handmade/episode/`, `handmade/evenement/`, `handmade/parole/` |
| Moteur | `docs/moteur/noyau.md` (le journal, l'arbitre, les épisodes, les effets), `docs/moteur/facultes/agency.md` |
| Décisions | 0042, 0113, 0177 |

## Les règles à ne pas casser

- **Une ligne de l'arbitre se lit partout de la même façon et se tire de la vue seule** : chaque ligne porte son calcul
  pas à pas (preuves, modulations, seuils, vetos) ; ni l'arbitre ni le journal ne sont relus à côté. Un taux s'écrit à
  trois chiffres significatifs, pour qu'un taux faible ne se lise pas zéro.
- **Un épisode se lit dans le journal sans rien lancer** ; ses onglets disent leur compte, lus une fois par page
  (`episode_drawn.tally`, `episode_overview.summary`).
- **Les départs d'un événement se disent comme dans la File de sortie** (`inspector/pages/system.py::departures`).
- **« Rejouer avec… » ne livre rien** : un seul appel, au rôle à part `trial` (`Gateway.try_on`) ; un appel d'outil est
  affiché, jamais exécuté ; rien n'entre au fil ni dans sa mémoire. Seule une ligne `runtime.operated`
  (`console.rejouer`) entre au journal, avant l'envoi.

## Décisions (`/admin/decisions`)

- **Table de l'arbitre** (`maintenant`) : quand elle agirait, ou pourquoi rien ; ses lignes de la plus probable à la
  plus bloquée. **Que ferait-elle ?** (`envers`) : pour une personne, son verdict et ses lignes.
- **En cours** (`en_cours`) : ce qu'elle fait, ce qui tourne, ce qui attend (voies, questions, actions à autoriser,
  ressources réservées). **Initiatives** (`initiatives`) : son budget du jour, sa période de recul, ce qui les retient.
- **Ses choix** (`selections`) : chaque initiative décidée et le tirage. **Épisodes** (`episodes`, filtres sorte,
  issue, cible). **Échéances** (`echeances`) : ce qui échoue d'affilée, puis par horizon.

## Un épisode

- Ses onglets : Résumé, Déroulé, Ce qu'elle a dit, Prompt (ses sections, le contexte complet, ses outils, sa réponse
  pas à pas jusqu'à l'autrice ; « Rejouer avec… »), Outils, Appels de modèle, Décision.

- Dans **Prompt**, « Son attention avant de parler » indique les lignes retenues, ce qui subsiste
  des échanges précédents et ce qu’elle souhaite garder ou laisser retomber. Le pourcentage indique la
  part d’attention restante selon le temps écoulé. Les choix affichés sont ceux de la lecture préparatoire.
  Un épisode interrompu peut les afficher sans avoir modifié son attention.

## Un événement

- Ses repères dans l'en-tête (quand, émis par, son origine, son épisode) ; ses textes titrés en mots
  (`inspector/names.py`, `CONTENT_FIELDS`), son parcours dans la machine, qui il concerne, les épisodes déclenchés, ses
  données brutes repliées. **Ses départs**, s'il en a : un départ à traiter porte Relancer / Marquer comme vu.

## Pourquoi a-t-elle dit ça ? (ADR 0042)

- Une page par parole, liée du fil, des Échanges, des épisodes et des événements : ce qu'elle a dit et ressentait, ce
  qui l'a fait parler (le message, ou la ligne de l'arbitre), sa réponse pas à pas (premier jet, relecture, autrice),
  son humeur, ses outils, ses souvenirs, son prompt section par section ; « Ton avis » (ADR 0113).
- **« Rejouer avec… »**, ici et dans l'onglet Prompt d'un épisode : le prompt gardé, renvoyé tel quel à un fournisseur
  déclaré, côte à côte avec ce qu'elle a dit. Une trace tronquée ou expirée désactive les boutons ; un prompt servi en
  local qui partirait vers un service hébergé est signalé avant l'envoi.
- Avec le numéro d'un message resté sans réponse, la même adresse répond à « Pourquoi n'a-t-elle pas répondu ? » : la
  fin d'épisode qui l'a réglé, sa cause, ce qu'elle avait sous les yeux.
