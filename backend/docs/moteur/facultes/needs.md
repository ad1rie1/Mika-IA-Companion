# La faculté `needs` : ses besoins

La compagnie, s'exprimer, apprendre ; le vide ressenti quand plus rien ne se passe (processus `needs.empty`).

| | |
|---|---|
| Faculté | `faculties/needs/` |
| Contrat | `contracts/needs.py` |
| Décisions | 0047, 0094, 0098, 0150, 0160, 0360, 0401, 0418, 0422, 0425, 0450 |

## Les règles à ne pas casser

- Seule la curiosité commence à croître dès le premier démarrage. Sa progression, le seuil
  des buts et les sources disponibles déterminent si une exploration peut s’ouvrir (ADR 0450).

- Une pensée suggérée porte sa date de naissance. Elle peut revenir longtemps après le fait qui l’a
  éveillée. Sa date ne prouve aucun progrès de la recherche (ADR 0422).

- **La compagnie se comble selon qui la donne** : pleinement par une amie, peu par une inconnue, davantage par sa
  propriétaire ; l'envie de compagnie penche vers qui la comblerait parmi ceux qui sont là.
  Prévenir ou rendre un service satisfait le besoin de s'exprimer et laisse la solitude intacte (ADR 0405).
  Avec `absence_paused`, le temps hors ligne suspend ensemble les besoins, l'inactivité et la solitude.
- **Le vécu avec sa propriétaire peut infléchir une conversation libre** (ADR 0416). Le soi nuance
  les envies de compagnie et d'expression présentes au tirage, en gardant la mesure du besoin général
  indépendante de la personne. Voir [le soi](self.md).
- **Une séance de travail l'occupe** : pas de vide tant qu'elle dure. La solitude se compte depuis que personne ne
  lui a parlé.
- **Les sujets admissibles sont comparés ensemble** (ADR 0418). Leur force est pondérée par la part de
  compagnie ou d’expression dans les envies du moment, modulée par les préférences privées encore
  autorisées pour cette personne (ADR 0419). La proximité dans le temps départage les ex æquo.
  Une rêverie reste exclue. Un moment raconté par la personne peut concerner un proche (ADR 0360).
  Une confidence d’un tiers reste exclue.
  La relecture finale vérifie la suggestion réellement reprise. Écrire satisfait le besoin de s’exprimer.
  En privé, le reçu du canal compte pour la compagnie et date la reprise de la suggestion (ADR 0425).
  L’événement `needs.matter_mentioned` se relit dans les anciens journaux (ADR 0404).
- **Le fait `needs.talk_drive`** donne les contributions de la compagnie et de l’expression, et leur
  somme rapportée à la capacité configurée. Une découverte en tient déjà compte dans `goals`.
  Elle ne rejoint jamais la liste des réalisations à proposer une seconde fois.
- Les retrouvailles après un vide (`needs.reunited`) se ressentent au cran de leur lien.
