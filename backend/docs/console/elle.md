# La console : sa rubrique

La rubrique à son nom (`MenuGroup("Elle", her=True)`, le nom lu dans sa persona, ADR 0070) : comment va-t-elle, à
quoi pense-t-elle, que retient-elle. Deux pages seules et trois destinations.

| | |
|---|---|
| Adresses | `/admin/maintenant`, `/admin/constellation` ; `/admin/vie/<onglet>`, `/admin/pensees/<onglet>`, `/admin/memoire/<onglet>` (`/admin/souvenirs` y mène, ADR 0237) |
| Dessin | `app/handmade/now.py`, `app/handmade/tabs/life.py`, `app/handmade/tabs/thoughts.py`, `app/handmade/tabs/memory.py`, `app/constellation.py` |
| Moteur | `docs/moteur/facultes/` : `affect.md`, `needs.md`, `body.md`, `self.md`, `attention.md`, `memory.md`, `attachments.md`, `shares.md` |
| Décisions | 0103, 0177, 0182, 0205, 0224, 0230, 0363 |

## Les règles à ne pas casser

- **On y lit, on n'y règle pas** : sa persona et son tempérament se règlent dans Réglages › Personnage.
- **Les gestes de correction de la mémoire** (ADR 0230, `faculties/memory/actions.py`) sont confirmés, audités, et
  ajoutent un événement : rien n'efface un texte, l'élément corrigé change de colonne ou s'estompe. Ils ne paraissent
  que là où ils ont un sens.
- **Retirer un fichier** (`shares.retirer`, `attachments.retirer`, ADR 0205) efface ses octets ; sa ligne reste,
  « retiré par un opérateur », et ce qu'elle en a lu reste.
- Ce qu'elle remarque nomme la source et la sorte de chaque signal : l'onglet les nomme, l'attention n'en connaît aucune.

## En ce moment (`app/handmade/now.py`)

- Comment va-t-elle et pourquoi, ses facultés croisées au même instant que son prompt : son humeur, ses 24 dernières
  heures sur un axe, son corps, ses besoins, ses pensées, les gens, ce qu'elle entreprend. Elle se relit seule.

## Humeur et corps (`app/handmade/tabs/life.py`)

- Humeur (`humeur`) : son humeur, le plan plaisir × éveil, ses dernières balises. Postures (`postures`) : une carte par
  personne (chaleur et hostilité, attachement et amour, deux par deux), un bandeau si elle en veut à quelqu'un, un
  autre si elle est amoureuse (ADR 0363 : de qui, depuis quand). La jauge de l'amour marque son seuil ; envers qui il
  ne peut pas naître, elle dit ce que permet son tempérament (« sa propriétaire seulement »). Besoins (`needs`),
  Sommeil et rythme (`rythme`).
- Estime et récit (`soi`), Qui elle devient (`devenir`) : en sous-onglets, son estime, son récit, sa persona, son
  tempérament par famille, ce qui la passionne, ses changements d'avis. Dans « Qui elle devient », l'onglet
  « Comment ses goûts évoluent » montre par centre d'intérêt ses observations, ses questions, ses hypothèses,
  ses réflexions sur sa démarche et ses changements de goût. La suite indique la durée choisie et le poids
  initial de son envie de poursuivre, quand ils sont connus. Le numéro de la dernière lecture mène à son événement.
- « Vue d’ensemble » relie les aspirations actives, les expériences récentes et les bilans à intégrer au récit.
  La carte « Son regard sur elle-même » apparaît quand une lecture de son parcours est encore accessible.
  Chaque date indique l’origine du passage retenu, souvenir, écrits, lecture ou bilan d’objectif réalisé ou bloqué.
  Une influence possible et un souhait peuvent s’y ajouter. La frise reprend
  la dernière lecture disponible dans « Vie intérieure », sans afficher les extraits privés.
  Les compteurs mènent à leur détail. Le lien vers les projets personnels applique le filtre d’origine.
- « Frise d’évolution » (`/admin/vie/devenir#devenir-frise`) couvre la semaine locale en cours et les sept
  précédentes. Choisir une colonne isole une semaine. Un second clic rétablit la période entière.
  Le filtre Atelier, Vie intérieure ou Projets s’applique à la fois au graphique et au fil paginé.
  Les compteurs portent sur toute la sélection, y compris les pages suivantes.
- Les reprises affichent les formulations successives encore accessibles. Un lien « Bilan relu dans ce récit »
  indique que le récit a consulté cet essai. La proximité de deux événements ne suffit pas à établir un lien.
  Les motivations et hypothèses restent visibles tant que le moteur les garde. Les avis secrets sont masqués
  dans les deux versions. Les découvertes liées à une autre personne restent hors de la frise.
- Pour chaque projet personnel actif ou en pause, la frise peut montrer la création, la dernière exécution et
  les objectifs terminés ou bloqués. Le titre actuel mène à la fiche. Les recherches sont limitées aux 200
  dernières clôtures d’objectif et aux 80 dernières révisions d’avis. Une mention signale une coupe sur la période.
  La frise ne crée aucune archive de son côté.
- « Atelier personnel » présente la question, l’échéance, le budget de la version actuelle et ses transferts,
  les trois derniers essais aboutis du fil, les impressions et les bilans. Quand un essai lui a inspiré
  une nouvelle aspiration, son origine indique le numéro du bilan. Pour une idée née avec le recul,
  elle indique aussi le numéro de la relecture, les bilans rapprochés et celui qui l’a inspirée.
  La mention « Souhait relu avant de choisir » atteste la consultation, même sans décision.
  Une tentative réservée peut rester
  sans résultat. La version gardée peut être antérieure à la dernière réécriture (ADR 0436).
- « Élans et hypothèses » montre les motivations acquises avec leur élan et leur retenue au départ et au
  moment de la consultation. Les hypothèses portent le nombre de réactions sur lesquelles elles reposent.
- Ces vues relisent les sources admissibles du fil actuel. Elles laissent les manuscrits, les ébauches et les
  messages à l’origine du bilan dans l’atelier. Un récit suspendu ou lié à une autre personne de référence
  est également masqué dans « Estime et récit ».

## Pensées et nuits (`app/handmade/tabs/thoughts.py`)

- Pensées (`pensees`), Ce qu'elle remarque (`remarque` : chaque signal, sa pertinence annoncée et retenue), Attentes
  (`attentes`), Journal et rêves (`nuits`, lus comme des documents). Chacun en sous-onglets : maintenant,
  l'historique, les règles.

## Mémoire (`app/handmade/tabs/memory.py`)

- Souvenirs, Croyances, Promesses, La vie des autres (`moments`), Voir venir (`voir-venir`) : chaque élément met en avant
  ce qui le distingue (la confiance d'une croyance, l'échéance d'une promesse, la date d'un moment) ; un élément d'avant
  (remplacé, fondu, démenti) s'estompe.
- Les gestes de chaque carte : « Marquer tenue », « Abandonner » (`memory.tenir`, `memory.abandonner`), « C'est fini »
  (`memory.finir`), « Comment ça a tourné » (`memory.issue`), « Ce n'est pas vrai » (`memory.dementir`, sous « ⋯ »).
- Pièces reçues (`recues`, ADR 0182, la vue d'`attachments`) : les pièces et leur place par personne ; Fichiers envoyés
  (`envoyes`, ADR 0205, la vue de `shares`). Télécharger, retirer. Un PDF qu'elle a lu sur le web y est une pièce
  trouvée (ADR 0347) : sa fiche dit pour qui elle l'a lu et où.
- Consolidation : où en est la relecture ; les passages à reprendre (ADR 0224), ses relectures, les tris et les
  lectures relues de la nuit (`memory.reread`).

## Constellation (ADR 0103)

- Sa mémoire en une boule de points, chacun près de ses voisins de sens, et ce qui la parcourt en direct. Ses données
  en JSON sous la même adresse (`/carte`, `/flux`, `/rejeu`, `/cherche`, `/point/<n>`).
