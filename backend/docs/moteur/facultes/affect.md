# La faculté `affect` : son humeur et sa posture envers chacun

Elle n'émet aucun événement : elle réduit ceux des autres et reçoit les évaluations qu'ils déclarent. Trois échelles :
le moment, le fond de la journée, la relation (une ancre qui guérit, un attachement lent, `affect.bond`, et l'amour,
à part, `affect.love`).

| | |
|---|---|
| Faculté | `faculties/affect/` |
| Contrat | `contracts/affect.py` ; les causes dans `vocab/causes.py` |
| Décisions | 0032, 0047, 0093, 0094, 0095, 0102, 0107, 0363, 0373, 0375, 0393 |

## Les règles à ne pas casser

- **Chaque cause se dit** : un code (`vocab/causes.py`) et une phrase ; une cause passée se dit au passé.
- **Triste à cause de quelqu'un n'est pas triste avec lui** : une déception lue par le modèle (`[EN_FACE: … | geste :
  décevant]`) la blesse comme des mots qui blessent.
- **L'écran montre son visage tel qu'elle le laisse voir** (masque, défense, repli), pas sa balise brute ; une défense
  n'est pas masquée deux fois.
- **Le réveil remet ce qui pèse encore, il ne l'empile pas** (ADR 0375) : ce qu'une relation a installé de sombre
  reprend sa place dans le fond du matin, recalculé chaque jour de l'ancre de la relation (elle guérit, des excuses
  l'allègent), jamais gardé d'un matin à l'autre. Sa trace (`rankles`) porte la personne, que le prompt ne nomme pas.
- **Un grand événement la marque plusieurs jours** (ADR 0393) : seule la relecture en décide (un souvenir vécu,
  marquant, dont elle dit l'émotion), jamais la balise d'une réponse. Le fond vaut au moins ce qu'il laisse
  (`physics.fond_of`), sans s'y ajouter ; démenti, il s'efface. Sa cause (`marked`) ne nomme personne dans le prompt.
- **« Amoureuse » ne se devine jamais d'une position** (`vocab.affect.DECLARED_ONLY`) : une humeur ou une posture ne
  la nomme que si elle vient de la déclarer elle-même. Ce que les autres lui font ressentir (une contagion, un mail,
  un appareil : `feels`, `named_feeling`) passe par `OUTWARD` et la rend tendre. Toute autre lecture d'une position
  est celle d'avant (ADR 0363).
- **Rien de ce qu'elle ressent envers chacun ne sort vers un client** : ni l'amour, ni l'attachement, ni la chaleur,
  ni la rancune ne sont servis par l'API par personne ou le chat, et `in_love` y sort en `love` (`vocab.affect.outward`,
  appelé aux bords). La console seule les montre (garde `test_feelings_toward_people_stay_out_of_clients`).

## Envers chacun

- Prévenir ou tenir un engagement peut changer son humeur. La seule émotion de ce message ne change ni
  l'attachement ni l'hostilité envers la personne à qui elle écrit (`agency.intent`, ADR 0405).

- Les impulsions visent un point depuis le repos ; humeur et posture visent le mélange de ses facettes déclarées.
- Sa seconde facette déclarée, le prompt la dit telle quelle, comme son visage (ADR 0373) : la position mêlée de
  deux facettes contraires ne ressemble à aucune, et lui prêtait une émotion qu'elle n'avait pas déclarée.
- Ce qu'une personne lui fait vivre (ne pas répondre, un lien qui change, l'inquiétude pour elle) colore sa posture
  envers elle, toutes ses adresses réunies. Sa propriétaire la touche davantage (`social.weight`).
- Des excuses sincères (`self.touched`) pardonnent, selon la proximité.

## L'amour (ADR 0363)

- `love` se dit « tendre » ; `in_love`, « amoureuse », ne dit que l'amour amoureux. L'amour envers une personne
  (`affect.love`, dans la posture et `StanceReading.love`) ne monte que de sa facette amoureuse, jamais blessée, et
  de jours distincts : chaque élan d'un même jour compte moitié moins que le précédent (`physics.LOVE_SAME_DAY`) ;
  une dispute ne l'entame pas ; sans nouvel élan, il s'éteint lentement. Ses élans tirent l'ancre vers la tendresse.
- Au-delà d'un seuil, elle est amoureuse (`StanceReading.in_love`, depuis `in_love_since`, remis à zéro s'il
  retombe ; `affect.in_love` vaut l'amour lui-même dès le seuil, 0 en deçà) : le prompt dit « Tu es amoureuse de … » à la place de « tu tiens
  à … », sa chaleur monte, sa rancune s'amortit, et `social.weight` la fait compter davantage. `social.weight` lit
  l'amour ; l'affect ne tire jamais l'amour de ce poids.
- Son tempérament le règle (`romance`, `fidelity`, `love_for`) : la vitesse ; combien aimer une personne freine
  l'amour envers une autre — au-delà du milieu, une seule à la fois : un second amour reste sous le seuil tant qu'un
  premier y est —, et combien il dure ; envers qui il peut naître — sa propriétaire seulement (tout compte opérateur),
  par défaut (`affect.love_open`, `contracts.affect.may_love`). Envers les autres, ce qu'elle ressent d'amoureux passe
  sans rester ; un amour que le choix ferme après coup ne compte plus dans aucune lecture, sans s'effacer.
