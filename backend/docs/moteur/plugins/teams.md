# Le plugin `teams` : les conversations Teams

Les conversations Teams de chaque compte (le tien, le sien, celui d'une personne), apportées par l'extension de
navigateur. Elle trie ce qui arrive, prépare des réponses à la place de la personne, et l'extension les fait partir.

| | |
|---|---|
| Plugin | `plugins/teams/` (`triage.py`, `tasks.py`, `sending.py`, `images.py`, `reactions.py`, `tools.py`) |
| Port | `ports/teams.py` (`TeamsPort`) |
| Adaptateur | `adapters/teams/` (`teams.db`) |
| Domaine | `app/domains/teams/` (`desk.py` : la porte de l'extension) |
| L'extension | `frontend/ExtensionChromeTeams/` (ses routes `/api/teams/…` : son `README.md`) |
| Protocole | `docs/protocole-moi.md` (§ 4) |
| Décisions | 0069, 0132, 0147, 0153, 0186, 0199, 0231, 0251, 0258, 0298, 0300, 0305, 0308, 0323, 0365, 0366, 0374 |

## Les règles à ne pas casser

- **Rien ne parle à Microsoft depuis le serveur.** L'extension pousse ce que Teams web reçoit, avec la clé `mtk_…` de
  son compte (seule l'empreinte est gardée), et relève ce qu'elle doit écrire (ADR 0251).
- **Le monde est dans `teams.db`, hors du journal**, chaque ligne sous son compte ; l'oubli atteint le cache.
- **Un compte sert à son propriétaire** ou à qui on le partage (`accounts_here`, la règle de `vocab/ownership.py`).
  D'elle-même, elle ne prépare que chez toi et chez elle. Un compte décoché est refusé à la porte.
- **Elle écrit à la place de la personne**, avec le fil et ses consignes, jamais avec sa mémoire. L'accord d'un envoi
  va à la personne du compte (`decider`). La signature est ajoutée par le serveur.
- **Ce qui ne change rien ne fait rien** : l'historique d'une mise en service se range déjà lu ; un même message
  sous un autre identifiant est laissé de côté (`maybe_same_message`) ; des réactions seules ne refont pas de tri.
- **Un message qui attend ses images** n'est remarqué qu'une fois qu'elles sont lues (`teams.images`, ADR 0258).
- **D'elle-même, elle ne regarde que l'image d'un message de moins de 24 h** (ADR 0323). C'est l'adaptateur qui
  tranche, à l'arrivée de l'image : une plus ancienne est gardée déjà réglée, sans appel au modèle ni rien au journal.
  Elle la regarde par `teams_image` si elle en a besoin, et ce qu'elle y voit est gardé.
- **Le message que lit son tri part cité**, comme le mail.
- **Ce que la personne du compte écrit aux autres** se dit à l'attention (`teams.wrote_elsewhere`, la forme
  `WroteElsewhere` : qui, quand ; ADR 0365) : seulement ce qu'elle a écrit elle-même dans Teams (`Stored.wrote` :
  ni l'écho d'un brouillon, même accusé parti avant de revenir, ni l'historique), hors d'un tête-à-tête avec un
  compte de Mika (`to_her`) ; la personne d'un compte « à toi » seulement s'il n'a qu'une propriétaire. Ce qu'on
  écrit depuis le web ou la console (`ecrire`) le dit au nom de qui l'a écrit.

## Trier, préparer, partir (ADR 0132, 0153, 0305)

- Chaque message reçu est trié (`teams.triage`) : son importance, s'il pose une question où elle peut aider, ce qu'il
  lui fait. Il devient un signal (`teams.noticed`), lu pour quelqu'un quand le compte n'est pas à elle
  (`errand`, ADR 0366), et il dit pour qui (`read_for`, ADR 0374).
- Un tel message appelle une tâche (`task:teams:<réf>`, le lot `teams` seul) si la ligne de la conversation le veut
  (`triage.rule_of`, `docs/moteur/canaux.md`).
- Ses outils : `teams_conversations`, `teams_read`, `teams_search`, `teams_image`, `teams_draft`, réduits aux
  comptes qu'elle sert ici. Un fil relu tient chaque message sur une ligne, coupée au-delà d'une borne, et dit
  lesquels l'ont été ; `teams_read` avec `whole` lit un seul message en entier, ses lignes gardées et citées, page
  par page.
- `teams_search` cherche des mots dans le texte des messages et par qui les a écrits. Le texte n'est pas gardé
  replié : la recherche lit les messages les plus récents (une borne) et les replie à la lecture, puis dit si elle a
  tout lu ou jusqu'à quelle date.
- La capacité `teams.send` ne fait que mettre en file : l'extension pose un brouillon, envoie après une carte
  d'accord, ou seule, puis accuse (`teams.settled`). Une réponse à un message précis le cite (ADR 0305).
- Les profils joints aux messages (ADR 0298, 0300) nourrissent l'annuaire (`docs/moteur/plugins/contacts.md`).

## Répondu autrement (ADR 0199, 0231)

- Quand la personne du compte répond elle-même (le web, la console par `teams.ecrire`, ou Teams), ses réponses qui
  attendaient un accord sont marquées dans le même ajout (`DraftSeen.answered`) ; `teams.answered` les refuse.
- Un opérateur écrit aussi dans le compte d'une autre personne, sous son nom (ADR 0231).
