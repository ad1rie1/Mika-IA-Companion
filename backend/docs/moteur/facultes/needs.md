# La faculté `needs` : ses besoins

La compagnie, s'exprimer, apprendre ; le vide ressenti quand plus rien ne se passe (processus `needs.empty`).

| | |
|---|---|
| Faculté | `faculties/needs/` |
| Contrat | `contracts/needs.py` |
| Décisions | 0047, 0094, 0098, 0150, 0160, 0360, 0401 |

## Les règles à ne pas casser

- **La compagnie se comble selon qui la donne** : pleinement par une amie, peu par une inconnue, davantage par sa
  propriétaire ; l'envie de compagnie penche vers qui la comblerait parmi ceux qui sont là.
  Prévenir ou rendre un service satisfait le besoin de s'exprimer et laisse la solitude intacte (ADR 0405).
  Avec `absence_paused`, le temps hors ligne suspend ensemble les besoins, l'inactivité et la solitude.
- **Le vécu avec sa propriétaire peut infléchir une conversation libre** (ADR 0416). Le soi nuance
  les envies de compagnie et d'expression présentes au tirage, en gardant la mesure du besoin général
  indépendante de la personne. Voir [le soi](self.md).
- **Une séance de travail l'occupe** : pas de vide tant qu'elle dure. La solitude se compte depuis que personne ne
  lui a parlé.
- **La matière d'une initiative est la personne d'abord**, jamais une rêverie. Un moment qu'elle a raconté elle-même
  en est une, celui d'un proche compris (ADR 0360) ; jamais ce qu'un tiers en a dit.
  Une suggestion personnelle reste disponible tant que ses mots n'ont pas été repris dans une initiative visible
  (`needs.matter_mentioned`, ADR 0404).
- **Son envie d'aller vers quelqu'un est un fait** (`needs.wants_company`, de 0 à 1) : ce qui ne presse pas, une lecture
  à raconter, pèse à sa mesure (ADR 0401).
- Les retrouvailles après un vide (`needs.reunited`) se ressentent au cran de leur lien.
