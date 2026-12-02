# Qui peut quoi : les droits

Un seul moteur de règles pour tout ce qu'elle fait pour quelqu'un : des tableaux de lignes, une sorte par
ressource, et deux portes. Les tableaux des canaux (par où arrive une demande) ont leur fiche :
`docs/moteur/canaux.md`.

| | |
|---|---|
| Moteur | `vocab/access.py` (`decide`, `Verdict`, `facing`, `ceiling`, `tighten`, `canal_of`) |
| Les deux portes | `vocab/rights.py` (`Rights`, `tool_allowance`, `project_allowance`, `here_allowed`) |
| L'offre d'outils | `runtime/tool_offer.py` (`offer`, `gate_of`) |
| Une sorte d'un domaine | son contrat et son plugin : `contracts/agenda.py` et `plugins/agenda/rights.py`, `contracts/vault.py` et `plugins/vault/rights.py` |
| Console | `inspector/pages/rights.py` (dessinée par `app/handmade/rights.py`), `inspector/pages/rights_tables.py`, `app/handmade/access.py` |
| Décisions | 0122, 0131, 0133, 0134, 0148, 0184, 0309, 0316, 0329 |

## Les règles à ne pas casser

- **Une ligne dit qui, par où et quand** : toi, tes proches, une personne, tout le monde, elle (`SELF`, ADR 0184),
  une adresse ; un canal ; un moment. Lues de haut en bas, la première qui correspond décide, sinon la ligne par
  défaut ; la décision dit sa ligne.
- **Deux portes** (ADR 0134) : le tableau du canal, puis celui de la ressource. La plus stricte gagne (`tighten`), et
  la réponse dit les deux lignes (`why`).
- **Sous un plafond** (`ceiling`, `CEILINGS`) : une inconnue comme un salon lit au plus, n'agit jamais, ne garde
  rien, n'a ni fichier ni plus qu'un projet en lecture seule ; à plusieurs, en plus, rien de ce qui vient d'ailleurs ;
  sans personne hors du travail, rien.
- **Une seule porte offre les outils** (`runtime.tool_offer.offer`) ; qui gère un outil revérifie par la même règle
  (`here_allowed`).
- **Les droits d'une ressource sont à son propriétaire** (ADR 0316) : son type de ligne au contrat, son calcul dans
  son plugin ou sa faculté, ses tableaux dans ses réglages. Rien de cela ne retouche `vocab/access.py` ni
  `vocab/rights.py` (`docs/moteur/ecrire-un-domaine.md`, point 10).
- **Les tableaux de la console ne devinent rien des plugins** : la composition leur donne qui une ligne peut nommer
  (jamais une propriétaire) et les instances de chaque canal (`app/handmade/access.py`).

## Les sortes et d'où elles viennent

- Les canaux et tes comptes (`docs/moteur/canaux.md`) ; « elle seule » est le canal `interne` (`alone`). Ses outils
  par famille (sans tableau réglé, ce qu'ils déclarent : `vital_family`). Les services MCP (ADR 0131), les apps sans
  projet, les projets (ADR 0133), les agendas (ADR 0309), les coffres (ADR 0329). Chaque propriétaire déclare son
  type (`@f.rights`).
- **Les coffres** (la sorte `coffres`) : un tableau par entrée (`entree:<id>`) ou par catégorie (`categorie:<id>`),
  rangé par `app/domains/vault/settings.py`. Ses lignes disent ce que Mika fait de l'entrée (invisible, la connaître,
  sur ton accord, seule) ; sa ligne par défaut est le niveau rangé dans la base, pas celui du tableau, et chaque ligne
  y est ramenée au calcul (un niveau baissé après coup l'emporte). Une entrée ne sert qu'à son propriétaire ou à qui
  l'a en partage, une app de la Forge qui tourne pour une personne comprise (`plugins/vault/rights.py`).
- Les tableaux réglés arrivent par le registre (`Registry.access_tables`) ; ceux d'un domaine se lisent par
  `Rights.sort`. Réglages › Droits les lit tous ; ce qu'une personne en voit : `docs/moteur/api-moi.md`.
