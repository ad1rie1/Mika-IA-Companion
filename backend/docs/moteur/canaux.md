# Les tableaux de ses canaux

Ce n'est pas un plugin : une valeur (`vocab/canals.py`), que lisent le courrier, Teams, l'agenda et les projets. Un
canal dit par où arrive une demande (le chat web, l'app Android, Teams, le courrier, Internet, elle seule ; un type,
ou une instance `type:clé`), et son tableau ce qu'il laisse passer au plus. C'est la première porte d'une demande.

| | |
|---|---|
| Valeur | `vocab/canals.py` (`CanalRule`, `Canals`, `vital`, `designated`), sur le moteur commun `vocab/access.py` |
| Réglages | `app/settings.py` (`Settings.canals`, `save_canal`) |
| Console | `inspector/pages/canals.py` (Réglages › Canaux) |
| Décisions | 0132, 0134 |

## Les règles à ne pas casser

- **Ses colonnes sont des plafonds** : répondre, ce qu'elle fait d'un outil qui lit et d'un outil qui agit, piloter
  un projet, ses fichiers, ce qu'elle en garde. Le tableau de la ressource touchée se lit ensuite ; le plus strict
  gagne.
- **Un canal qu'on n'a pas réglé a son minimum vital** (`vital`), écrit dans `vocab/canals.py`.
- **Journalisés** : rangés dans les réglages, ils arrivent en paramètre (`canaux`) à qui en lit, pour que sa vie se
  rejoue.

## Sur tes comptes : écrire à ta place (ADR 0132)

- Sur une boîte ou un compte Teams, ses colonnes sont « préparer d'elle-même » et comment ça part (brouillon, ton
  accord, seule) ; « qui » y est tout le monde, une adresse ou un @domaine (`adresse:<motif>`), ou un morceau du nom
  d'une conversation.
- `designated` dit qui une ligne désigne, pour les deux. La ligne qui décide d'un envoi, chacun la lit chez lui :
  `plugins/email/sending.py::mail_rule`, `plugins/teams/sending.py::teams_rule`.
- Teams relit la ligne du jour quand elle écrit (`plugins/teams/triage.py`).
